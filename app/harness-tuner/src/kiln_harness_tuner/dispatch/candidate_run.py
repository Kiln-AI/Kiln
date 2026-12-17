"""Trusted lifetime of an role-bound Kiln MCP dispatch."""

from __future__ import annotations

import asyncio
import json
import re
import tempfile
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from kiln_server.access.drive_attribution import PROBE_SESSION_HEADER
from mcp import ClientSession
from mcp.types import TextContent

from kiln_harness_tuner import __version__
from kiln_harness_tuner.comparison_evidence import JOB_PROFILES, record_session
from kiln_harness_tuner.dispatch.gate_evidence import candidate_evidence
from kiln_harness_tuner.dispatch.role_evidence import RoleEvidence
from kiln_harness_tuner.model_policy import load_policy
from kiln_harness_tuner.paths import VAL_SUMMARY_FILE
from kiln_harness_tuner.restrictions import load_tool_lock
from kiln_harness_tuner.schemas import CandidateValTable, TargetBlock, Usage

JOB_TOOLS = ("kiln_skill", "call_kiln_api")
OFFLINE_JOBS = frozenset({"integrity_review", "generality_review"})
PROCEDURE_ROOT = "references/client_guidance/harness_tuner"


def procedure(job: str) -> str:
    return f"{PROCEDURE_ROOT}/{job}.md"


class CandidateUnavailable(RuntimeError):
    """The Kiln installation or agent CLI cannot provide this session."""


@dataclass(frozen=True)
class RoleConnection:
    profile: str
    saved_files_dir: Path


@dataclass(frozen=True)
class CandidateSession:
    job: str
    private_dir: Path
    cwd: Path
    scratch: Path
    host: str
    connection: RoleConnection | None
    run_context: dict = field(default_factory=dict)
    evidence: RoleEvidence = field(default_factory=RoleEvidence)
    trial_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def probe_headers(self) -> dict[str, str]:
        return {PROBE_SESSION_HEADER: self.trial_id} if self.job == "probe" else {}

    @property
    def endpoint(self) -> str:
        if self.connection is None:
            raise CandidateUnavailable("This offline job has no Kiln connection.")
        return f"{self.host}/mcp/{self.connection.profile}"

    def record(
        self, run_dir: Path, label: str, status: str, usage: Usage | None
    ) -> None:
        record_session(
            run_dir,
            self.job,
            label,
            status,
            usage,
            trial_id=self.trial_id,
            connection="kiln-mcp",
            profile=self.connection.profile if self.connection else None,
            **self.evidence.record(),
        )


@dataclass(frozen=True)
class CandidateRun:
    target: TargetBlock
    roles: dict[str, RoleConnection]

    @classmethod
    async def discover(
        cls,
        target: TargetBlock,
    ) -> CandidateRun:
        if not target.is_local_origin:
            raise CandidateUnavailable(
                "Tuner role connections require a local Kiln origin."
            )
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as http:
                info = await http.get(target.kiln_host.rstrip("/") + "/api/mcp/info")
                info.raise_for_status()
                body = info.json()
            profiles = set(JOB_PROFILES.values())
            roles = {}
            for row in body["roles"]:
                name = row["role"]
                if name not in profiles:
                    continue
                folder = Path(row["saved_files_folder_real"])
                if (
                    name in roles
                    or row["url_path"] != f"/mcp/{name}"
                    or not folder.is_absolute()
                    or folder.name != name
                    or folder.resolve() != folder
                    or not folder.is_dir()
                ):
                    raise CandidateUnavailable(
                        "Kiln advertised an invalid MCP role or saved-files directory."
                    )
                roles[name] = RoleConnection(name, folder)
            if (
                set(roles) != profiles
                or len({r.saved_files_dir.parent for r in roles.values()}) != 1
            ):
                raise CandidateUnavailable(
                    "Kiln did not advertise the four tuner roles with separate saved-files directories."
                )
        except (httpx.HTTPError, ValueError, KeyError, TypeError, OSError) as exc:
            raise CandidateUnavailable(
                "Could not read the local Kiln MCP role information."
            ) from exc
        return cls(target, roles)

    @asynccontextmanager
    async def session(self, run_dir: Path, job: str) -> AsyncIterator[CandidateSession]:
        if job not in JOB_PROFILES and job not in OFFLINE_JOBS:
            raise CandidateUnavailable(f"Unknown Kiln role for {job!r}.")
        root = run_dir.resolve()
        # The client discovers project settings by walking up from its cwd.
        # Keep it outside both the agent-writable scratch and the user's project.
        with tempfile.TemporaryDirectory(prefix="kiln-agent-") as tmp:
            private = Path(tmp).resolve()
            cwd = private / "work"
            cwd.mkdir()
            scratch = private / "scratch"
            scratch.mkdir()
            host = self.target.kiln_host.rstrip("/")
            connection = None if job in OFFLINE_JOBS else self.roles[JOB_PROFILES[job]]
            if connection is not None:
                answers = connection.saved_files_dir
                protected = (
                    Path(self.target.project_path).expanduser().resolve(),
                    root,
                    private,
                )
                if (
                    answers.resolve() != answers
                    or not answers.is_dir()
                    or any(
                        answers.is_relative_to(p) or p.is_relative_to(answers)
                        for p in protected
                    )
                ):
                    raise CandidateUnavailable(
                        "Kiln's saved-files directory overlaps a protected path or is unavailable."
                    )
            context = {}
            if job in {"create_experiment_rc", "probe"}:
                lock = load_tool_lock(root)
                if lock.broken:
                    raise CandidateUnavailable("Cannot read the run's tool locks.")
                policy = load_policy(root)
                context = {
                    "locked_tools": list(lock.locked),
                    "model_policy": policy.summary() if policy else None,
                }
            if (
                job == "report_writer"
                and (summary := root / VAL_SUMMARY_FILE).is_file()
            ):
                text = summary.read_text(encoding="utf-8")
                tables = json.loads(text)["candidates"] if text.strip() else []
                context["candidates"] = [
                    candidate_evidence(CandidateValTable.model_validate(row))
                    for row in tables
                ]
            yield CandidateSession(
                job, private, cwd, scratch, host, connection, context
            )


async def verify_candidate(session: CandidateSession) -> dict[str, str]:
    """Check the installed tool contract and role files before the first CLI call."""
    try:
        return await _verify_candidate(session)
    except ExceptionGroup as exc:
        # The SDK's transports use task groups, including for errors raised by a tool response.
        cause = exc.exceptions[0]
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        if isinstance(cause, CandidateUnavailable):
            raise cause from None
        raise CandidateUnavailable(
            "Kiln could not complete its role MCP preflight."
        ) from None
    except (httpx.HTTPError, OSError, ValueError) as exc:
        raise CandidateUnavailable(
            "Kiln could not complete its role MCP preflight."
        ) from exc


async def _verify_candidate(session: CandidateSession) -> dict[str, str]:
    try:
        from mcp.client.streamable_http import streamable_http_client
    except ImportError as exc:
        raise CandidateUnavailable(
            "Install the MCP SDK from the Kiln candidate release lockfile."
        ) from exc
    if session.connection is None:
        raise CandidateUnavailable("Preflight requires a connected Kiln role.")
    async with (
        asyncio.timeout(60),
        httpx.AsyncClient(
            timeout=15,
            trust_env=False,
        ) as http,
        streamable_http_client(session.endpoint, http_client=http) as (
            reader,
            writer,
            _,
        ),
        ClientSession(reader, writer) as client,
    ):
        server_version = (await client.initialize()).serverInfo.version
        if server_version != __version__:
            raise CandidateUnavailable(
                f"Harness tuner {__version__} requires Kiln {__version__}. "
                f"The server at {session.host} reports {server_version}. "
                "Start the matching Kiln app, or select its port with --kiln-host."
            )
        names = {tool.name for tool in (await client.list_tools()).tools}
        if names != set(JOB_TOOLS):
            raise CandidateUnavailable(
                "Kiln's role connection has an unexpected tool list."
            )
        files = [procedure(job) for job in JOB_PROFILES]
        offline_paths = {procedure(job): job for job in OFFLINE_JOBS}
        offline = {}
        files += list(offline_paths)
        files += [
            f"{PROCEDURE_ROOT}/api_calls.md",
            "references/knowledge/api_docs/get_ping.md",
        ]
        roles = set(files)
        for path in files:
            page = await client.call_tool("kiln_skill", {"path": path})
            text = "\n".join(c.text for c in page.content if isinstance(c, TextContent))
            if page.isError or not text.strip():
                raise CandidateUnavailable(
                    f"Kiln could not serve the job procedure {path}."
                )
            if path in roles:
                for ref in re.findall(r"(?<![\w/])(references/[\w./-]+\.md)\b", text):
                    if ref not in files:
                        files.append(ref)
            if path in offline_paths:
                offline[offline_paths[path]] = text
        result = await client.call_tool(
            "call_kiln_api", {"method": "GET", "url_path": "/ping"}
        )
        if result.isError or not any(
            isinstance(c, TextContent)
            and json.loads(c.text) == {"status_code": 200, "body": "pong"}
            for c in result.content
        ):
            raise CandidateUnavailable("Kiln did not answer the role preflight ping.")
        return offline

"""Trusted lifetime of an opt-in, role-bound Kiln MCP dispatch."""

from __future__ import annotations

import asyncio
import json
import re
import sys
import tempfile
import uuid
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.types import TextContent
from pydantic import BaseModel

from kiln_harness_tuner.gateway.trace_files import traces_dir
from kiln_harness_tuner.job_connection import (
    JOB_PROFILES,
    JobConnectionError,
    JobEvidence,
    JobGrant,
    JobRegistration,
    JobScope,
    bind_job,
)
from kiln_harness_tuner.schemas import TargetBlock, Usage

JOB_TOOLS = ("kiln_skill", "call_kiln_api")
OFFLINE_JOBS = frozenset({"integrity_review", "generality_review"})
PROCEDURE_ROOT = "references/client_guidance/harness_tuner"


def procedure(job: str) -> str:
    return f"{PROCEDURE_ROOT}/{job}.md"


class CandidateUnavailable(RuntimeError):
    """The Kiln installation or agent CLI cannot provide this session."""


@dataclass(frozen=True)
class CandidateSession:
    job: str
    private_dir: Path
    cwd: Path
    scratch: Path
    host: str
    grant: JobGrant | None

    @property
    def endpoint(self) -> str:
        if self.grant is None:
            raise CandidateUnavailable("This offline job has no Kiln connection.")
        return self.host + self.grant.endpoint

    def record(
        self, run_dir: Path, label: str, status: str, usage: Usage | None
    ) -> None:
        evidence = self.grant.evidence if self.grant else JobEvidence()
        folder = run_dir / "job_evidence"
        folder.mkdir(exist_ok=True)
        (folder / f"{uuid.uuid4().hex}.json").write_text(
            json.dumps(
                {
                    "job": self.job,
                    "label": label,
                    "status": status,
                    "profile": self.grant.profile if self.grant else None,
                    **evidence.model_dump(),
                    # A real CLI session consumed tokens. Zero without an accounting
                    # record is missing evidence for the comparison.
                    "tokens": usage.tokens if usage and usage.tokens else None,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )


@dataclass(frozen=True)
class CandidateRun:
    control_socket: Path
    target: TargetBlock
    max_concurrent_evals: int | None
    eval_build_enabled: bool

    @classmethod
    async def discover(
        cls,
        target: TargetBlock,
        max_concurrent_evals: int | None,
        eval_build_enabled: bool,
    ) -> CandidateRun:
        url = urlsplit(target.kiln_host)
        if (
            url.scheme not in {"http", "https"}
            or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None
            or url.password is not None
            or url.path.strip("/")
            or url.query
            or url.fragment
        ):
            raise CandidateUnavailable(
                "Kiln job connections require a local Kiln origin."
            )
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as http:
                info = await http.get(target.kiln_host.rstrip("/") + "/api/mcp/info")
                info.raise_for_status()
                body = info.json()
            facts = body["tuner_jobs"]
            profiles = {r["role"]: r["url_path"] for r in body["roles"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise CandidateUnavailable(
                "Could not read the local Kiln job connection information."
            ) from exc
        if (
            not isinstance(facts, dict)
            or type(facts.get("version")) is not int
            or facts.get("version") != 1
            or not isinstance(facts.get("control_socket"), str)
            or not all(profiles.get(p) == f"/mcp/{p}" for p in JOB_PROFILES.values())
        ):
            raise CandidateUnavailable(
                "Kiln did not advertise job connections version 1 and the tuner profiles."
            )
        socket = Path(facts["control_socket"])
        if not socket.is_absolute() or not socket.is_socket():
            raise CandidateUnavailable(
                "The advertised Kiln job control socket is unavailable."
            )
        return cls(socket, target, max_concurrent_evals, eval_build_enabled)

    @asynccontextmanager
    async def session(
        self, run_dir: Path, job: str, request: BaseModel | None
    ) -> AsyncIterator[CandidateSession]:
        if job not in JOB_PROFILES and job not in OFFLINE_JOBS:
            raise CandidateUnavailable(f"Unknown Kiln job {job!r}.")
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
            if job in OFFLINE_JOBS:
                yield CandidateSession(job, private, cwd, scratch, host, None)
                return
            traces = traces_dir(root)
            traces.mkdir(parents=True, exist_ok=True)
            reg = JobRegistration(
                job=job,
                project_id=self.target.project_id,
                task_id=self.target.task_id,
                project_path=Path(self.target.project_path).expanduser().resolve(),
                run_dir=root,
                traces_dir=traces,
                scratch_dir=scratch,
                max_concurrent_evals=self.max_concurrent_evals,
                eval_build_enabled=self.eval_build_enabled,
                scope=JobScope.from_dispatch(job, request),
            )
            lease = AsyncExitStack()
            try:
                grant = await lease.enter_async_context(
                    bind_job(self.control_socket, reg)
                )
            except (JobConnectionError, OSError, ValueError) as exc:
                raise CandidateUnavailable(
                    f"Kiln could not bind the {job} job. Check the local server and its job control socket."
                ) from exc
            try:
                answers = grant.saved_files_dir.resolve()
                protected = (
                    self.control_socket.parent.resolve(),
                    reg.project_path,
                    reg.run_dir,
                    private,
                )
                if not answers.is_dir() or any(
                    answers.is_relative_to(p) or p.is_relative_to(answers)
                    for p in protected
                ):
                    raise CandidateUnavailable(
                        "Kiln returned a saved-answer directory that overlaps a protected path."
                    )
                yield CandidateSession(job, private, cwd, scratch, host, grant)
            finally:
                cancelled = isinstance(sys.exc_info()[1], asyncio.CancelledError)
                try:
                    await lease.aclose()
                except (JobConnectionError, OSError, ValueError) as exc:
                    if not cancelled:
                        raise CandidateUnavailable(
                            f"Kiln did not confirm revocation of the {job} job. Check the local server before retrying."
                        ) from exc


async def verify_candidate(
    session: CandidateSession, *, eval_build_enabled: bool
) -> dict[str, str]:
    """Check the installed tool contract and role files before the first CLI call."""
    try:
        return await _verify_candidate(session, eval_build_enabled)
    except ExceptionGroup as exc:
        # The SDK's transports use task groups, including for errors raised by a tool response.
        cause = exc.exceptions[0]
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        if isinstance(cause, CandidateUnavailable):
            raise cause from None
        raise CandidateUnavailable(
            "Kiln could not complete its bound MCP preflight."
        ) from None
    except (httpx.HTTPError, OSError, ValueError) as exc:
        raise CandidateUnavailable(
            "Kiln could not complete its bound MCP preflight."
        ) from exc


async def _verify_candidate(
    session: CandidateSession, eval_build_enabled: bool
) -> dict[str, str]:
    try:
        from mcp.client.streamable_http import streamable_http_client
    except ImportError as exc:
        raise CandidateUnavailable(
            "Install the MCP SDK from the Kiln candidate release lockfile."
        ) from exc
    if session.grant is None:
        raise CandidateUnavailable("Preflight requires a bound Kiln job.")
    async with (
        asyncio.timeout(60),
        httpx.AsyncClient(
            headers={"Authorization": "Bearer " + session.grant.token},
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
        await client.initialize()
        names = {tool.name for tool in (await client.list_tools()).tools}
        if names != set(JOB_TOOLS):
            raise CandidateUnavailable(
                "Kiln's job connection has an unexpected tool list."
            )
        files = [
            procedure(job)
            for job in JOB_PROFILES
            if job != "eval_build" or eval_build_enabled
        ]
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
            raise CandidateUnavailable("Kiln did not answer the bound preflight ping.")
        return offline

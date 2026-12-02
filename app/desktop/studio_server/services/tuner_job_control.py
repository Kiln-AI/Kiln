"""Kiln's private, same-machine issuer for short-lived tuner job connections."""

import asyncio
import dataclasses
import json
import os
import secrets
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
from kiln_ai.datamodel import Task
from kiln_ai.utils.project_utils import project_from_id
from kiln_mcp_server.api_tool.route_index import RouteIndex
from kiln_mcp_server.api_tool.tmp_files import TmpFileStore
from kiln_mcp_server.api_tool.tool import ApiToolDeps
from kiln_server.access.guard import ROLE_HEADER
from pydantic import JsonValue, ValidationError

from app.desktop.studio_server.services.tuner_job_actions import (
    NATIVE,
    UNAVAILABLE_ACTIONS,
    JobActions,
    job_api,
)
from kiln_harness_tuner.gateway.models import AnswerPart
from kiln_harness_tuner.gateway.ops import ROLE_OPS
from kiln_harness_tuner.gateway.server import load_job_state
from kiln_harness_tuner.job_connection import (
    JOB_PROFILES,
    JobEvidence,
    JobGrant,
    JobRegistration,
)
from kiln_harness_tuner.kiln import KilnClient


def _is_answer_part(body: JsonValue) -> bool:
    if not isinstance(body, dict) or body.get("truncated") is not True:
        return False
    try:
        AnswerPart.model_validate(body, strict=True)
    except ValidationError:
        return False
    return True


@dataclass
class ActiveJob:
    profile: str
    deps: ApiToolDeps
    actions: JobActions
    idle: asyncio.Event
    requests: int = 0


def _check_project(reg: JobRegistration) -> None:
    project = project_from_id(reg.project_id)
    if (
        project is None
        or project.path is None
        or project.path.resolve().parent != reg.project_path
    ):
        raise ValueError("The registered project must match the open Kiln project.")
    if Task.from_id_and_parent_path(reg.task_id, project.path, readonly=True) is None:
        raise ValueError("The assigned task must belong to the registered project.")


class TunerJobControl:
    def __init__(self, api_url: str, transport: httpx.AsyncBaseTransport) -> None:
        self.api_url = api_url
        self.transport = transport
        self.socket: Path | None = None
        self._jobs: dict[str, ActiveJob] = {}
        self._connections: set[asyncio.Task] = set()

    @asynccontextmanager
    async def connection(
        self, profile: str, authorization: str
    ) -> AsyncIterator[ApiToolDeps | None]:
        job = (
            self._jobs.get(authorization.removeprefix("Bearer "))
            if authorization.startswith("Bearer kj_")
            else None
        )
        if job is None or job.profile != profile or job.actions.revoked:
            yield None
            return
        job.requests += 1
        job.idle.clear()
        try:
            yield job.deps
        finally:
            job.requests -= 1
            if not job.requests:
                job.idle.set()

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        with tempfile.TemporaryDirectory(prefix="kiln-job-") as tmp:
            root = Path(tmp).resolve()
            key = secrets.token_urlsafe(32)
            fd = os.open(
                root / "owner.key", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
            with os.fdopen(fd, "w") as target:
                target.write(key)

            def accepted(
                reader: asyncio.StreamReader, writer: asyncio.StreamWriter
            ) -> None:
                task = asyncio.create_task(self._serve(reader, writer, key))
                self._connections.add(task)
                task.add_done_callback(self._connections.discard)

            path = root / "control.sock"
            server = await asyncio.start_unix_server(accepted, str(path))
            async with server:
                self.socket = path
                try:
                    yield
                finally:
                    self.socket = None
                    server.close()
                    await server.wait_closed()
                    pending = list(self._connections)
                    for task in pending:
                        task.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, key: str
    ) -> None:
        try:
            message = json.loads(await asyncio.wait_for(reader.readline(), 10))
            if (
                not isinstance(message, dict)
                or not isinstance(message.get("key"), str)
                or not secrets.compare_digest(message["key"], key)
            ):
                raise ValueError("Invalid owner credential.")
            registration = JobRegistration.model_validate(message.get("registration"))
            async with self._bind(registration) as grant:
                writer.write(grant.model_dump_json().encode() + b"\n")
                await writer.drain()
                await reader.read(1)
            writer.write(
                json.dumps({"closed": grant.evidence.model_dump()}).encode() + b"\n"
            )
            await writer.drain()
        except (ValueError, OSError, RuntimeError) as exc:
            if not writer.is_closing():
                writer.write(json.dumps({"error": str(exc)}).encode() + b"\n")
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    @asynccontextmanager
    async def _bind(self, reg: JobRegistration) -> AsyncIterator[JobGrant]:
        for path in (reg.project_path, reg.run_dir, reg.scratch_dir, reg.traces_dir):
            if not path.is_dir() or path != path.resolve():
                raise ValueError(
                    "Job directories must be existing canonical directories."
                )
        if (
            reg.run_dir.is_relative_to(reg.scratch_dir)
            or reg.project_path.is_relative_to(reg.scratch_dir)
            or reg.scratch_dir.is_relative_to(reg.project_path)
            or reg.traces_dir.is_relative_to(reg.scratch_dir)
            or reg.scratch_dir.is_relative_to(reg.traces_dir)
        ):
            raise ValueError("Job scratch must be separate from protected files.")
        await asyncio.to_thread(_check_project, reg)
        profile = JOB_PROFILES[reg.job]
        state = await asyncio.to_thread(
            load_job_state,
            role=reg.job,
            run_dir=reg.run_dir,
            project_path=reg.project_path,
            project_id=reg.project_id,
            task_id=reg.task_id,
            max_concurrent_evals=reg.max_concurrent_evals,
            traces_dir=reg.traces_dir,
        )
        async with (
            httpx.AsyncClient(
                transport=self.transport, timeout=60, trust_env=False
            ) as trusted,
            httpx.AsyncClient(
                transport=self.transport,
                timeout=60,
                headers={ROLE_HEADER: profile},
                trust_env=False,
            ) as native,
        ):
            for job in self._jobs.values():
                other = job.actions.registration.scratch_dir
                if reg.scratch_dir.is_relative_to(other) or other.is_relative_to(
                    reg.scratch_dir
                ):
                    raise ValueError("Each concurrent job requires private scratch.")
            run_lock = (
                next(
                    (
                        job.actions.lock
                        for job in self._jobs.values()
                        if job.actions.registration.run_dir == reg.run_dir
                    ),
                    None,
                )
                or asyncio.Lock()
            )
            actions = JobActions(
                reg,
                state,
                KilnClient(self.api_url, client=trusted),
                KilnClient(self.api_url, client=native),
                run_lock,
            )
            private_api = job_api(actions)
            with tempfile.TemporaryDirectory(prefix="kiln-job-answers-") as tmp:
                saved = Path(tmp).resolve()
                if any(
                    saved.is_relative_to(protected) or protected.is_relative_to(saved)
                    for protected in (
                        reg.project_path,
                        reg.run_dir,
                        reg.scratch_dir,
                        reg.traces_dir,
                    )
                ):
                    raise ValueError(
                        "Job answers require private temporary storage outside the project and run."
                    )
                files = TmpFileStore(saved)
                files.ensure_folders([profile])
                state.traces_dir = saved / profile / "traces"
                state.archive_traces_dir = reg.traces_dir
                state.hide_judgment = reg.job == "baseline_review"
                if reg.scope.items is not None:
                    state.assigned_items = frozenset(reg.scope.items)
                if reg.scope.samples is not None:
                    state.assigned_samples = reg.scope.samples
                    train = state.train
                    state.train = dataclasses.replace(
                        train,
                        per_eval={
                            key: items.intersection(reg.scope.samples.get(key, []))
                            for key, items in train.per_eval.items()
                        },
                    )
                evidence = JobEvidence(call_observer_version=1)
                deps = ApiToolDeps(
                    audit=evidence,
                    is_continuation=_is_answer_part,
                    api_base_url=self.api_url,
                    route_index=RouteIndex.from_app(private_api),
                    transport=httpx.ASGITransport(app=private_api),
                    tmp_files=files,
                )
                token = "kj_" + secrets.token_urlsafe(32)
                job = ActiveJob(profile, deps, actions, asyncio.Event())
                job.idle.set()
                self._jobs[token] = job
                try:
                    yield JobGrant(
                        evidence=evidence,
                        endpoint=f"/mcp/{profile}/job",
                        profile=profile,
                        token=token,
                        actions=actions.allowed,
                        native_routes={
                            op: (
                                verb,
                                route.format(
                                    project_id=reg.project_id,
                                    task_id=reg.task_id,
                                    id="{id}",
                                ),
                            )
                            for op, (verb, route) in NATIVE.items()
                            if op in actions.allowed
                        },
                        unavailable_actions=sorted(
                            UNAVAILABLE_ACTIONS.intersection(ROLE_OPS[reg.job])
                        ),
                        saved_files_dir=saved / profile,
                    )
                finally:
                    actions.revoked = True
                    try:
                        await job.idle.wait()
                    finally:
                        self._jobs.pop(token, None)

"""The local dispatcher holds a job's private control connection until its CLI exits."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

JOB_PROFILES = {
    "preflight": "tuner_review",
    "describe_eval": "tuner_review",
    "baseline_review": "tuner_review",
    "batch_plan": "tuner_plan",
    "analyze_experiment_results": "tuner_plan",
    "create_experiment_rc": "tuner_build",
    "probe": "tuner_build",
    "promote_best": "tuner_val",
    "report_writer": "tuner_val",
    "eval_build": "tuner_build",
}

ResourceId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]+$", max_length=200)]


class JobScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    item_key: str | None = None
    baseline_config_id: str | None = None
    parents: list[str] = []
    configs: list[str] | None = None
    evals: list[str] | None = None
    specs: list[str] | None = None
    items: list[str] | None = None
    samples: dict[str, list[str]] | None = None
    max_drives: int | None = Field(default=None, ge=1, le=6)

    @classmethod
    def from_dispatch(cls, job: str, request: BaseModel | None) -> JobScope:
        from kiln_harness_tuner import schemas as s

        if job == "preflight" and request is None:
            return cls()
        if job == "describe_eval" and isinstance(request, s.DescribeEvalInput):
            return cls(
                evals=[request.eval_id],
                specs=[request.spec_id] if request.spec_id else [],
            )
        if job == "probe" and isinstance(request, s.ProbeInput):
            parent = request.item.parent_rc_id or request.baseline.rc_id
            return cls(
                item_key=request.item.id,
                baseline_config_id=request.baseline.rc_id,
                parents=[parent],
                configs=[parent],
                items=[item.id for item in request.train_inputs],
                max_drives=request.item.max_drives,
            )
        if job == "baseline_review" and isinstance(request, s.BaselineReviewInput):
            samples = {sample.eval_id: sample.item_ids for sample in request.samples}
            return cls(
                configs=[request.baseline.rc_id],
                samples=samples,
                evals=list(samples),
                items=sorted({item for ids in samples.values() for item in ids}),
            )
        if job == "create_experiment_rc" and isinstance(request, s.RcBuildInput):
            work = request.item.work
            parents = (
                [work.parent_rc_id or request.baseline.rc_id]
                if isinstance(work, s.FixWork)
                else [request.baseline.rc_id, *[win.rc_id for win in work.wins]]
            )
            return cls(
                item_key=request.item.id,
                baseline_config_id=request.baseline.rc_id,
                parents=parents,
                configs=[
                    *parents,
                    *([request.rejected_rc_id] if request.rejected_rc_id else []),
                ],
                evals=[target.eval_id for target in request.item.evaluation_target],
            )
        if job == "analyze_experiment_results" and isinstance(request, s.AnalysisInput):
            return cls(
                configs=[
                    request.rc_id,
                    *{row.baseline_rc_id for row in request.bundle.per_eval},
                ],
                evals=[target.eval_id for target in request.item.evaluation_target],
            )
        if job == "promote_best" and isinstance(request, s.PromotionInput):
            return cls(
                configs=[
                    request.baseline.rc_id,
                    *[candidate.rc_id for candidate in request.candidates],
                ]
            )
        if job == "batch_plan" and isinstance(request, s.BatchPlanInput):
            return cls()
        if job == "eval_build" and isinstance(request, s.EvalBuildInput):
            return cls(
                item_key=request.issue_memory_id, configs=[request.baseline.rc_id]
            )
        if job == "report_writer" and isinstance(request, s.ReportInput):
            return cls()
        raise ValueError("Dispatch input does not match the requested job.")


class JobRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job: str
    scope: JobScope
    project_id: ResourceId
    task_id: ResourceId
    project_path: Path
    run_dir: Path
    scratch_dir: Path
    traces_dir: Path
    max_concurrent_evals: int | None = Field(default=None, gt=0)
    eval_build_enabled: bool = False

    @model_validator(mode="after")
    def validate_job(self) -> JobRegistration:
        if self.job not in JOB_PROFILES:
            raise ValueError("This job has no Kiln MCP grant.")
        if self.job == "eval_build" and not self.eval_build_enabled:
            raise ValueError("Eval building requires the run's explicit opt-in.")
        scope = self.scope
        if self.job in {"probe", "create_experiment_rc"} and (
            not scope.item_key
            or not scope.parents
            or not scope.configs
            or not scope.baseline_config_id
        ):
            raise ValueError(
                "Build and probe jobs require their assigned item and parent run configs."
            )
        if self.job == "probe" and (scope.items is None or scope.max_drives is None):
            raise ValueError("A probe requires assigned inputs and a drive budget.")
        if self.job == "describe_eval" and (
            scope.evals is None or len(scope.evals) != 1 or scope.specs is None
        ):
            raise ValueError("An eval description requires exactly one assigned eval.")
        if self.job == "baseline_review" and (
            scope.samples is None or scope.items is None or not scope.configs
        ):
            raise ValueError(
                "Baseline review requires the baseline and its train samples."
            )
        if self.job == "eval_build" and (not scope.item_key or not scope.configs):
            raise ValueError("Eval building requires an assigned issue and baseline.")
        if (
            self.job in {"analyze_experiment_results", "promote_best"}
            and not scope.configs
        ):
            raise ValueError("Assessment requires assigned run configs.")
        if not all(
            p.is_absolute()
            for p in (
                self.run_dir,
                self.project_path,
                self.scratch_dir,
                self.traces_dir,
            )
        ):
            raise ValueError("Registration requires absolute local paths.")
        return self


class JobEvidence(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    # Older receivers counted only calls that reached a typed tool handler.
    call_observer_version: int | None = None
    skill_reads: list[str] = []
    api_calls: list[dict[str, str]] = []
    failed_calls: int = 0
    total_calls: int = 0
    truncated: bool = False

    def tool_failure(self) -> None:
        self.total_calls += 1
        self.failed_calls += 1

    def skill_result(self, path: str, success: bool) -> None:
        self.total_calls += 1
        if not success:
            self.failed_calls += 1
        elif path not in self.skill_reads:
            if len(self.skill_reads) < 64 and len(path) <= 300:
                self.skill_reads.append(path)
            else:
                self.truncated = True

    def api_result(self, method: str, path: str, success: bool) -> None:
        self.total_calls += 1
        if not success:
            self.failed_calls += 1
            return
        route = {"method": method.upper(), "url_path": path}
        if route not in self.api_calls:
            if len(self.api_calls) < 64 and len(path) <= 300:
                self.api_calls.append(route)
            else:
                self.truncated = True


class JobGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    evidence: JobEvidence = Field(default_factory=JobEvidence)

    endpoint: str
    profile: str
    token: str = Field(repr=False)
    actions: list[str]
    native_routes: dict[str, tuple[str, str]] = {}
    unavailable_actions: list[str] = []
    saved_files_dir: Path


class JobConnectionError(RuntimeError):
    """The server could not bind or revoke the requested job."""


def _owner_key(socket: Path) -> str:
    folder = socket.parent
    mode = folder.lstat()
    if (
        not socket.is_absolute()
        or socket.name != "control.sock"
        or not stat.S_ISDIR(mode.st_mode)
        or mode.st_uid != os.getuid()
        or mode.st_mode & 0o077
    ):
        raise JobConnectionError("Expected Kiln's private local control directory.")
    if not stat.S_ISSOCK(socket.lstat().st_mode):
        raise JobConnectionError("Kiln has no local control socket.")
    fd = os.open(folder / "owner.key", os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, encoding="ascii") as handle:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or info.st_size > 128
        ):
            raise JobConnectionError("Kiln has no private owner credential.")
        return handle.read()


@asynccontextmanager
async def bind_job(
    control_socket: Path, registration: JobRegistration
) -> AsyncIterator[JobGrant]:
    """Authenticate on Kiln's owner-only socket. EOF revokes the grant after a crash."""
    secret = await asyncio.to_thread(_owner_key, control_socket)
    reader, writer = await asyncio.wait_for(
        asyncio.open_unix_connection(str(control_socket)), 10
    )
    try:
        writer.write(
            json.dumps(
                {"key": secret, "registration": registration.model_dump(mode="json")}
            ).encode()
            + b"\n"
        )
        await writer.drain()
        reply = json.loads(await asyncio.wait_for(reader.readline(), 30))
        if "error" in reply:
            raise JobConnectionError(reply["error"])
        grant = JobGrant.model_validate(reply)
        profile = JOB_PROFILES[registration.job]
        if grant.profile != profile or grant.endpoint != f"/mcp/{profile}/job":
            raise JobConnectionError("Kiln returned a different job profile.")
        try:
            yield grant
        finally:
            writer.write(b"close\n")
            await writer.drain()
            receipt = json.loads(await asyncio.wait_for(reader.readline(), 30))
            if "closed" not in receipt:
                raise JobConnectionError("Kiln did not acknowledge job revocation.")
            grant.evidence = JobEvidence.model_validate(receipt["closed"])
    finally:
        writer.close()
        await writer.wait_closed()

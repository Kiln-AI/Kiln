"""Receipts for newly executed subject runs whose retrieval policy is known."""

from typing import Any

from kiln_ai.tools.retrieval_guard import RagSearchGuardFactory
from pydantic import BaseModel, ConfigDict, ValidationError

from app.desktop.studio_server.jobs.registry import job_registry
from app.desktop.studio_server.services.tuner_job_prompts import JobPromptExamples
from kiln_harness_tuner.gateway import models, ops


class CheckedDrive(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    project: str
    task: str
    run_config: str
    item: str
    run: str
    job_id: str | None
    attempt_id: str | None
    prompt_fingerprints: list[tuple[str, str]] | None = None

    def store(self, state: ops.State) -> None:
        state.record(
            f"checked_drive_v2:{self.run}",
            "checked_drive_v2",
            "train",
            self.model_dump_json(),
        )

    @classmethod
    def read(cls, state: ops.State, run: dict[str, Any]) -> "CheckedDrive | None":
        entry = state.created.get(f"checked_drive_v2:{run.get('id')}")
        if not entry or entry[:2] != ("checked_drive_v2", "train"):
            return None
        try:
            receipt = cls.model_validate_json(entry[2])
        except ValidationError:
            return None
        output = run.get("output")
        source = output.get("source") if isinstance(output, dict) else None
        source = source if isinstance(source, dict) else {}
        origin = run.get("eval_source")
        item = origin.get("source_id") if isinstance(origin, dict) else None
        if (
            bool(receipt.job_id) == bool(receipt.attempt_id)
            and receipt.project == state.project_id
            and receipt.task == state.task_id
            and receipt.run == run.get("id")
            and bool(receipt.item and receipt.run_config)
            and source.get("run_config_id") in (None, receipt.run_config)
            and item in (None, receipt.item)
        ):
            return receipt
        return None


class DriveExecution:
    def __init__(
        self,
        request: models.RunTaskRequest,
        examples: JobPromptExamples,
        guard: RagSearchGuardFactory,
    ):
        self.guard = guard
        self.examples = examples
        self.request = request
        self.job_id: str | None = None
        self.eval: tuple[str, str] | None = None

    def observe(
        self,
        state: ops.State,
        guard: RagSearchGuardFactory,
        path: str,
        body: Any,
        response: Any,
    ) -> None:
        """Record only a direct run or the exact fresh item returned by a drive-only worker."""
        item, rc = self.request.item_id, self.request.run_config_id
        run_id = attempt = None
        if not isinstance(body, dict):
            return
        if (
            path == state.base + "/run"
            and body.get("task_run_config_id") == rc
            and isinstance(response, dict)
        ):
            run_id = response.get("id")
        elif (
            path == "/api/jobs/evals/run"
            and body.get("judge") is False
            and isinstance(response, dict)
        ):
            if (
                body.get("project_id") == state.project_id
                and body.get("task_id") == state.task_id
                and body.get("item_ids") == [item]
                and body.get("run_config_id") == rc
                and body.get("split") == "train"
            ):
                self.job_id = response.get("job_id")
                self.eval = (body.get("eval_id"), body.get("eval_config_id"))
        elif (
            path == "/api/jobs/wait"
            and self.job_id
            and body.get("ids") == [self.job_id]
        ):
            job = job_registry.result_under_guard(self.job_id, guard)
            if job is None or job.type != "eval" or not job.result or not job.run_id:
                return
            params = job.params
            if (
                self.eval != (params.get("eval_id"), params.get("eval_config_id"))
                or params.get("judge") is not False
                or params.get("project_id") != state.project_id
                or params.get("task_id") != state.task_id
                or params.get("split") != "train"
                or params.get("run_config_id") != rc
                or params.get("item_ids") != [item]
            ):
                return
            if not isinstance(response, list) or len(response) != 1:
                return
            record = response[0]
            if (
                not isinstance(record, dict)
                or record.get("id") != job.id
                or record.get("run_id") != job.run_id
                or record.get("result") != job.result
            ):
                return
            driven = job.result.get("driven_runs")
            if not isinstance(driven, list) or len(driven) != 1:
                return
            row = driven[0]
            if row.get("item_id") == item and row.get("item_source") == "eval_input":
                run_id = row.get("task_run_id")
                attempt = job.run_id
        if isinstance(run_id, str) and run_id:
            CheckedDrive(
                prompt_fingerprints=sorted(self.examples.observed),
                project=state.project_id,
                task=state.task_id,
                run_config=rc,
                item=item,
                run=run_id,
                job_id=self.job_id if attempt else None,
                attempt_id=attempt,
            ).store(state)

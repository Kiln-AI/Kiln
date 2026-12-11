from __future__ import annotations

import asyncio
import logging
import os
import secrets
import traceback
import uuid
from collections.abc import Hashable
from contextvars import copy_context
from datetime import datetime
from typing import Any

from kiln_ai.datamodel import Task, TaskRun
from kiln_ai.tools.retrieval_guard import RagSearchGuardFactory, rag_search_guard
from kiln_server.access import Role
from kiln_server.access.eval_access import SubjectAccessFactory
from pydantic import BaseModel

from . import error_log
from .events import JobEventBus
from .models import (
    BackgroundJobStatus,
    JobContext,
    JobDerivedState,
    JobError,
    JobProgress,
    JobProgressUpdate,
    JobRecord,
    JobWorker,
    _utc_now,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_CONCURRENT = 10
MAX_CONCURRENT_ENV_VAR = "KILN_JOBS_MAX_CONCURRENT"

# Static path segments under POST /api/jobs/ that are not job types. A type with
# one of these names could never be reached through POST /api/jobs/{type}.
RESERVED_JOB_TYPE_NAMES = frozenset({"wait", "evals"})

_JOB_ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"
_JOB_ID_LENGTH = 12


class JobNotFoundError(Exception):
    pass


class JobOperationError(Exception):
    """Raised for invalid lifecycle operations (e.g. pause a non-running job).

    The jobs API maps these to 409 Conflict.
    """


def _new_job_id() -> str:
    suffix = "".join(secrets.choice(_JOB_ID_ALPHABET) for _ in range(_JOB_ID_LENGTH))
    return f"j_{suffix}"


def _resolve_max_concurrent(explicit: int | None) -> int:
    if explicit is not None:
        return explicit
    raw = os.environ.get(MAX_CONCURRENT_ENV_VAR)
    if raw:
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return DEFAULT_MAX_CONCURRENT


class JobRegistry:
    """In-memory registry owning job lifecycle, concurrency, and reconciliation.

    Singleton per process. The in-memory index is the only store — no disk
    persistence of state. Supervising tasks are owned here and decoupled from any
    HTTP connection.
    """

    def __init__(self, max_concurrent: int | None = None) -> None:
        self._max_concurrent = _resolve_max_concurrent(max_concurrent)
        self._workers: dict[str, JobWorker] = {}
        self._jobs: dict[str, JobRecord] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._pending_ids: list[str] = []
        self._attempts: dict[str, set[str]] = {}
        self._cancel_intent: set[str] = set()
        self._pause_intent: set[str] = set()
        # Job ids whose supervising task received a real (delivered-to-a-live-
        # task) cancellation. Distinguishes "worker swallowed a cancel" from
        # "worker finished before any cancel landed" when the worker returns
        # normally — the former must transition to paused/cancelled, the latter
        # must keep its succeeded result.
        self._cancel_delivered: set[str] = set()
        # Per-job completion events for awaiters (registry.wait). Created lazily
        # by wait(); set by _emit() on the terminal transition; reclaimed in
        # delete(). Bounded to one event per waited job, tracking the same
        # lifecycle as the JobRecord. Shared across all awaiters of a job so one
        # awaiter cancelling its wait() leaves the event (and the task) untouched.
        self._completion_events: dict[str, asyncio.Event] = {}
        # Dedupe key per job (JobWorker.dedupe_key), for jobs whose worker defines one.
        self._dedupe_keys: dict[str, Hashable] = {}
        self._retrieval_guards: dict[str, RagSearchGuardFactory] = {}
        self._running_count = 0
        self.events = JobEventBus(snapshot_provider=self._snapshot)

    # -- registration --------------------------------------------------------

    def register_type(self, worker_cls: type[JobWorker]) -> None:
        if worker_cls.type_name in RESERVED_JOB_TYPE_NAMES:
            raise ValueError(
                f"Job type name '{worker_cls.type_name}' is reserved by a jobs route"
            )
        worker = worker_cls()
        self._workers[worker_cls.type_name] = worker

    def type_names(self) -> list[str]:
        """The registered job type names, sorted."""
        return sorted(self._workers)

    def worker_for(self, type_name: str) -> JobWorker:
        worker = self._workers.get(type_name)
        if worker is None:
            raise JobOperationError(f"Unknown job type: {type_name}")
        return worker

    # -- snapshots / reads ---------------------------------------------------

    def _snapshot(self) -> list[JobRecord]:
        return list(self._jobs.values())

    def _require(self, job_id: str) -> JobRecord:
        job = self._jobs.get(job_id)
        if job is None:
            raise JobNotFoundError(job_id)
        return job

    async def get(self, job_id: str) -> JobRecord | None:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        await self._reconcile(job, emit_on_change=True)
        return job

    def error_attempt(
        self, job_id: str, run_id: str | None
    ) -> tuple[JobRecord, str] | None:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        attempt = run_id or job.run_id
        if attempt is None or attempt not in self._attempts.get(job_id, set()):
            return None
        return job, attempt

    def list_jobs(
        self,
        status: BackgroundJobStatus | None = None,
        type_name: str | None = None,
        project_id: str | None = None,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> list[JobRecord]:
        records = list(self._jobs.values())
        if status is not None:
            records = [r for r in records if r.status == status]
        if type_name is not None:
            records = [r for r in records if r.type == type_name]
        if project_id is not None:
            records = [r for r in records if r.project_id == project_id]
        if since is not None:
            records = [r for r in records if r.created_at >= since]
        records.sort(key=lambda r: r.created_at, reverse=True)
        if limit is not None:
            records = records[:limit]
        return records

    # -- create --------------------------------------------------------------

    async def create(
        self,
        type_name: str,
        params: dict[str, Any] | BaseModel,
        project_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> JobRecord:
        worker = self.worker_for(type_name)
        validated = self._validate_params(worker, params)
        guard = rag_search_guard.get()
        dedupe_key = worker.dedupe_key(validated)
        properties = await self._describe(worker, validated)
        # No await from here to the insertion below, so two concurrent creates
        # cannot both miss each other's job.
        if dedupe_key is not None:
            existing = self._unfinished_job_with_key(type_name, dedupe_key, guard)
            if existing is not None:
                return existing
        job_id = self._fresh_job_id()
        job = JobRecord(
            id=job_id,
            type=type_name,
            status=BackgroundJobStatus.PENDING,
            params=validated.model_dump(mode="json"),
            properties=properties,
            metadata=metadata or {},
            project_id=project_id,
            supports_pause=worker.pausable(validated),
        )
        self._jobs[job_id] = job
        if guard is not None:
            self._retrieval_guards[job_id] = guard
        if dedupe_key is not None:
            self._dedupe_keys[job_id] = dedupe_key
        self._pending_ids.append(job_id)
        self._emit(job)
        self._dispatch_pending()
        return job

    def verified_eval_drive(self, task: Task, run: TaskRun, role: Role) -> bool:
        """Only a completed, guarded, drive-only worker records fresh task run IDs."""
        if (
            run.eval_source is None
            or not run.eval_source.drive_job_id
            or not run.output.source
            or not run.output.source.run_config_id
        ):
            return False
        job_id = run.eval_source.drive_job_id
        guard = self._retrieval_guards.get(job_id)
        if not isinstance(
            guard, SubjectAccessFactory
        ) or not role.withheld_item_splits.issubset(guard.role.withheld_item_splits):
            return False
        job = self._jobs.get(job_id)
        if (
            not job
            or job.type != "eval"
            or job.status != BackgroundJobStatus.SUCCEEDED
            or not job.result
            or not job.run_id
        ):
            return False
        project = task.parent_project()
        if project is None:
            return False
        params = job.params
        if (
            params.get("project_id"),
            params.get("task_id"),
            params.get("run_config_id"),
            params.get("split"),
            params.get("judge"),
        ) != (project.id, task.id, run.output.source.run_config_id, "train", False):
            return False
        for row in job.result.get("driven_runs") or ():
            if (row["task_run_id"], row["item_source"], row["item_id"]) == (
                run.id,
                run.eval_source.source_type,
                run.eval_source.source_id,
            ):
                return guard.sources_still_visible()
        return False

    def _unfinished_job_with_key(
        self, type_name: str, dedupe_key: Hashable, guard: RagSearchGuardFactory | None
    ) -> JobRecord | None:
        """An unfinished (pending, running or paused) job of this type with this key."""
        for job_id, key in self._dedupe_keys.items():
            job = self._jobs.get(job_id)
            if (
                job is not None
                and job.type == type_name
                and key == dedupe_key
                and self._retrieval_guards.get(job_id) == guard
                and not job.status.is_terminal
            ):
                return job
        return None

    def _fresh_job_id(self) -> str:
        job_id = _new_job_id()
        while job_id in self._jobs:
            job_id = _new_job_id()
        return job_id

    def _validate_params(
        self, worker: JobWorker, params: dict[str, Any] | BaseModel
    ) -> BaseModel:
        if isinstance(params, worker.params_model):
            return params
        if isinstance(params, BaseModel):
            params = params.model_dump()
        return worker.params_model.model_validate(params)

    async def _describe(
        self, worker: JobWorker, params: BaseModel
    ) -> dict[str, Any] | None:
        """Compute a worker's static display properties, guarded and serialized.

        describe() is a pure read that may touch on-disk entities (project/task/
        eval) that could be deleted or transiently unavailable — a failure here
        must never break job creation, so we fall back to no properties. Also
        guards the worker's contract: the result must be the model the worker
        declared (so properties' shape is predictable for the frontend), and the
        whole path — describe(), the type check, and serialization — is wrapped
        so a bad payload or a model_dump failure can never break create().
        """
        try:
            detail = await worker.describe(params)
            if detail is None:
                return None
            expected = worker.properties_model
            if expected is None:
                logger.error(
                    "describe() for job type %s returned properties but no "
                    "properties_model is declared",
                    worker.type_name,
                )
                return None
            if not isinstance(detail, expected):
                logger.error(
                    "describe() for job type %s returned %s, expected %s",
                    worker.type_name,
                    type(detail).__name__,
                    expected.__name__,
                )
                return None
            return detail.model_dump(mode="json")
        except Exception:
            logger.exception("Failed to describe job of type %s", worker.type_name)
            return None

    # -- dispatch / supervision ---------------------------------------------

    def _dispatch_pending(self) -> None:
        while self._running_count < self._max_concurrent and self._pending_ids:
            job_id = self._pending_ids.pop(0)
            job = self._jobs.get(job_id)
            if job is None or job.status != BackgroundJobStatus.PENDING:
                continue
            self._launch(job)

    def _launch(self, job: JobRecord) -> None:
        worker = self.worker_for(job.type)
        run_id = str(uuid.uuid4())
        self._attempts.setdefault(job.id, set()).add(run_id)
        job.run_id = run_id
        job.status = BackgroundJobStatus.RUNNING
        job.started_at = _utc_now()
        self._touch(job)
        self._running_count += 1
        self._emit(job)
        # The task releasing a slot or resuming a job need not be its creator.
        context = copy_context()
        context.run(rag_search_guard.set, self._retrieval_guards.get(job.id))
        task = asyncio.create_task(
            self._supervise(job.id, worker, run_id), context=context
        )
        self._tasks[job.id] = task

    async def _supervise(self, job_id: str, worker: JobWorker, run_id: str) -> None:
        job = self._jobs.get(job_id)
        if job is None:
            return
        params = worker.params_model.model_validate(job.params)
        ctx = self._build_context(job_id, run_id, worker)
        try:
            try:
                await self._reconcile(job, emit_on_change=True, from_supervisor=True)
                if job.status == BackgroundJobStatus.SUCCEEDED:
                    return
                result = await worker.run(params, ctx)
                # The cancellation transition is unconditional: a worker that
                # catches CancelledError and returns normally (even after
                # task.uncancel()) must still land in paused/cancelled. The
                # registry checks its own delivery record rather than trusting
                # the worker to re-raise; a worker that finished before any
                # cancel landed has no delivery recorded, so its result stands.
                if job_id in self._cancel_delivered:
                    self._finish_cancelled_or_paused(job)
                else:
                    self._finish_succeeded(job, result)
            except asyncio.CancelledError:
                self._finish_cancelled_or_paused(job)
                raise
            except Exception as exc:
                self._finish_failed(job, run_id, exc)
        finally:
            self._release_slot(job_id)

    def _build_context(self, job_id: str, run_id: str, worker: JobWorker) -> JobContext:
        async def report_progress(update: JobProgressUpdate) -> None:
            job = self._jobs.get(job_id)
            if job is None or job.run_id != run_id:
                return
            job.progress = JobProgress(
                total=update.total if update.total is not None else job.progress.total,
                success=update.success,
                error=update.error,
                message=update.message
                if update.message is not None
                else job.progress.message,
            )
            self._touch(job)
            self._emit(job)

        async def report_progress_detail(detail: BaseModel) -> None:
            job = self._jobs.get(job_id)
            if job is None or job.run_id != run_id:
                return
            # Guard the worker's contract: the detail must be the model the
            # worker declared, so progress_detail's shape is predictable for
            # the frontend that casts it.
            expected = worker.progress_model
            if expected is not None and not isinstance(detail, expected):
                raise TypeError(
                    f"report_progress_detail expected {expected.__name__}, "
                    f"got {type(detail).__name__}"
                )
            job.progress_detail = detail.model_dump(mode="json")
            self._touch(job)
            self._emit(job)

        async def report_error(message: str, extra: dict[str, Any]) -> None:
            await asyncio.to_thread(
                error_log.append_error,
                run_id,
                {"error_message": message, **extra},
                job_id=job_id,
                job_type=worker.type_name,
            )

        return JobContext(
            job_id,
            run_id,
            report_progress,
            report_progress_detail,
            report_error,
            probe_session=self._jobs[job_id].metadata.get("probe_session"),
        )

    def _finish_succeeded(self, job: JobRecord, result: BaseModel) -> None:
        job.status = BackgroundJobStatus.SUCCEEDED
        job.result = result.model_dump(mode="json")
        job.ended_at = _utc_now()
        self._touch(job)
        self._emit(job)

    def _finish_failed(self, job: JobRecord, run_id: str, exc: Exception) -> None:
        job.status = BackgroundJobStatus.FAILED
        job.error = JobError(error=str(exc) or exc.__class__.__name__)
        job.ended_at = _utc_now()
        self._touch(job)
        error_log.append_error(
            run_id,
            {
                "error_message": str(exc) or exc.__class__.__name__,
                "traceback": "".join(
                    traceback.format_exception(type(exc), exc, exc.__traceback__)
                ),
                "fatal": True,
            },
            job_id=job.id,
            job_type=job.type,
        )
        self._emit(job)

    def _finish_cancelled_or_paused(self, job: JobRecord) -> None:
        if job.id in self._pause_intent:
            job.status = BackgroundJobStatus.PAUSED
        else:
            job.status = BackgroundJobStatus.CANCELLED
            job.ended_at = _utc_now()
        self._touch(job)
        self._emit(job)

    # -- lifecycle controls --------------------------------------------------

    async def pause(self, job_id: str) -> JobRecord:
        job = self._require(job_id)
        if not job.supports_pause:
            raise JobOperationError(f"Job type '{job.type}' does not support pause")
        if job.status != BackgroundJobStatus.RUNNING:
            raise JobOperationError(
                f"Cannot pause a job in status '{job.status.value}'"
            )
        self._pause_intent.add(job_id)
        await self._cancel_task(job_id)
        # If run() completed naturally during the cancel await, the job is
        # already terminal — leave that state intact rather than forcing paused.
        if job.status.is_terminal:
            return job
        if job.status != BackgroundJobStatus.PAUSED:
            job.status = BackgroundJobStatus.PAUSED
            self._touch(job)
        worker = self.worker_for(job.type)
        params = worker.params_model.model_validate(job.params)
        derived = await worker.compute_state(params)
        self._apply_derived(job, derived)
        self._emit(job)
        return job

    async def resume(self, job_id: str) -> JobRecord:
        job = self._require(job_id)
        if job.status != BackgroundJobStatus.PAUSED:
            raise JobOperationError(
                f"Cannot resume a job in status '{job.status.value}'"
            )
        worker = self.worker_for(job.type)
        params = worker.params_model.model_validate(job.params)
        derived = await worker.compute_state(params)
        if derived is not None and derived.is_complete:
            self._apply_derived(job, derived)
            job.status = BackgroundJobStatus.SUCCEEDED
            job.ended_at = _utc_now()
            self._touch(job)
            self._emit(job)
            return job
        self._apply_derived(job, derived)
        job.status = BackgroundJobStatus.PENDING
        self._touch(job)
        self._pending_ids.append(job_id)
        self._emit(job)
        self._dispatch_pending()
        return job

    async def cancel(self, job_id: str) -> JobRecord:
        job = self._require(job_id)
        if job.status.is_terminal:
            raise JobOperationError(
                f"Cannot cancel a job in status '{job.status.value}'"
            )
        if job.status == BackgroundJobStatus.PENDING:
            self._remove_pending(job_id)
            job.status = BackgroundJobStatus.CANCELLED
            job.ended_at = _utc_now()
            self._touch(job)
            self._emit(job)
            return job
        if job.status == BackgroundJobStatus.PAUSED:
            job.status = BackgroundJobStatus.CANCELLED
            job.ended_at = _utc_now()
            self._touch(job)
            self._emit(job)
            return job
        self._cancel_intent.add(job_id)
        await self._cancel_task(job_id)
        if not job.status.is_terminal:
            job.status = BackgroundJobStatus.CANCELLED
            job.ended_at = _utc_now()
            self._touch(job)
            self._emit(job)
        return self._jobs[job_id]

    async def delete(self, job_id: str) -> None:
        job = self._require(job_id)
        if not job.status.is_terminal:
            raise JobOperationError(
                f"Cannot delete a job in status '{job.status.value}'"
            )
        self._jobs.pop(job_id, None)
        self._remove_pending(job_id)
        self._completion_events.pop(job_id, None)
        self._dedupe_keys.pop(job_id, None)
        self._retrieval_guards.pop(job_id, None)
        for attempt_id in self._attempts.pop(job_id, set()):
            error_log.delete_errors(attempt_id)
        self.events.publish_deleted(job_id, job.type, job.project_id)

    async def _cancel_task(self, job_id: str) -> None:
        task = self._tasks.get(job_id)
        if task is None:
            return
        # cancel() returns True only if the request landed on a not-yet-done
        # task — i.e. the cancellation is actually delivered to the worker. If
        # it returns False the worker already finished naturally; we must not
        # override that terminal result.
        if task.cancel():
            self._cancel_delivered.add(job_id)
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:
            # The worker raised while we awaited its cancellation. _supervise
            # already routed this to the failed/terminal state and logged it;
            # we only debug-log here so it isn't silently discarded.
            logger.debug(
                "Worker for job %s raised during cancel await", job_id, exc_info=True
            )
        # If the task was cancelled before its coroutine body ever ran, its own
        # finally never executed, so reclaim the slot here. Idempotent: whoever
        # pops job_id from _tasks first owns the single decrement.
        self._release_slot(job_id)

    def _release_slot(self, job_id: str) -> None:
        if self._tasks.pop(job_id, None) is None:
            return
        self._cancel_intent.discard(job_id)
        self._pause_intent.discard(job_id)
        self._cancel_delivered.discard(job_id)
        self._running_count -= 1
        self._dispatch_pending()

    def _remove_pending(self, job_id: str) -> None:
        try:
            self._pending_ids.remove(job_id)
        except ValueError:
            pass

    # -- reconciliation ------------------------------------------------------

    async def _reconcile(
        self, job: JobRecord, emit_on_change: bool, from_supervisor: bool = False
    ) -> bool:
        """Apply the worker's derived state to the job.

        Progress always follows the derived state. The status moves to succeeded
        only when no live supervising task owns the job, or when that task asks
        (its check before run()). A task that runs owns its own transition: only
        it has the worker's result, and cancel and pause need it to stop the
        worker. The derived state says complete before run() returns, for example
        after the last item is on disk, or when another job scored the items.
        """
        worker = self._workers.get(job.type)
        if worker is None:
            return False
        params = worker.params_model.model_validate(job.params)
        try:
            token = rag_search_guard.set(self._retrieval_guards.get(job.id))
            try:
                derived = await worker.compute_state(params)
            finally:
                rag_search_guard.reset(token)
        except Exception:
            # compute_state may touch on-disk entities (project/task/eval) that
            # could be deleted or transiently unavailable. A failure here must
            # not 500 the GET /api/jobs/{id} read or crash _supervise's initial
            # reconcile — fall back to the last known in-memory state.
            logger.exception("Failed to compute state for job %s", job.id)
            return False
        if derived is None:
            return False
        changed = self._apply_derived(job, derived)
        owns_status = from_supervisor or job.id not in self._tasks
        if derived.is_complete and not job.status.is_terminal and owns_status:
            job.status = BackgroundJobStatus.SUCCEEDED
            job.ended_at = _utc_now()
            self._touch(job)
            changed = True
        if changed and emit_on_change:
            self._emit(job)
        return changed

    def _apply_derived(self, job: JobRecord, derived: JobDerivedState | None) -> bool:
        if derived is None:
            return False
        new_progress = JobProgress(
            total=derived.total if derived.total is not None else job.progress.total,
            success=derived.success,
            error=derived.error if derived.error is not None else job.progress.error,
            message=derived.message
            if derived.message is not None
            else job.progress.message,
        )
        before = job.progress.model_dump(exclude={"updated_at"})
        after = new_progress.model_dump(exclude={"updated_at"})
        if before == after:
            return False
        job.progress = new_progress
        self._touch(job)
        return True

    # -- helpers -------------------------------------------------------------

    def _touch(self, job: JobRecord) -> None:
        job.updated_at = _utc_now()

    def _emit(self, job: JobRecord) -> None:
        # A deleted job already sent its `deleted` event. A late transition of its
        # record must not bring it back for subscribers.
        if self._jobs.get(job.id) is not job:
            return
        self.events.publish_job(job)
        if job.status.is_terminal:
            ev = self._completion_events.get(job.id)
            if ev is not None:
                ev.set()

    # -- await completion ----------------------------------------------------

    async def wait(self, job_id: str, timeout: float | None = None) -> JobRecord:
        """Observe a job until it reaches a terminal state, then return its record.

        A pure observer, mirroring the SSE stream's decoupling: cancelling this
        await (caller drops off / client disconnects) tears down only the awaiter
        — the job's supervising task is owned by the registry and keeps running.
        Multi-waiter safe: all awaiters of a job share one Event. timeout=None
        waits indefinitely; on timeout asyncio.wait_for raises
        asyncio.TimeoutError, which propagates to the caller.
        """
        job = self._require(job_id)
        # Create the event before the terminal check so there's no race window:
        # single-threaded asyncio guarantees no await between setdefault and the
        # check, and _emit only sets the event if it already exists here.
        ev = self._completion_events.setdefault(job_id, asyncio.Event())
        if job.status.is_terminal:
            return job
        await asyncio.wait_for(ev.wait(), timeout)
        return job

    async def wait_many(
        self, job_ids: list[str], timeout: float | None = None
    ) -> list[JobRecord]:
        """Observe several jobs until ALL reach a terminal state, then return
        their records in the order given.

        Same pure-observer semantics as wait(): cancelling this await tears down
        only the awaiter, never the jobs. The single shared `timeout` bounds the
        whole set — on timeout asyncio.wait_for raises asyncio.TimeoutError even
        if some jobs already finished. Raises JobNotFoundError if any id is
        unknown (validated up front, before any waiting). Duplicate ids are fine.
        """
        # Validate every id and register its event up front, with no await in
        # between, so no job can go terminal before it is observed (mirrors
        # wait()). The records are captured too: a terminal job in the set can be
        # deleted while the rest are awaited, and the captured records, which the
        # registry mutates in place, still show the final state.
        records: dict[str, JobRecord] = {}
        pending_events: list[asyncio.Event] = []
        for job_id in job_ids:
            job = self._require(job_id)
            records[job_id] = job
            ev = self._completion_events.setdefault(job_id, asyncio.Event())
            if not job.status.is_terminal:
                pending_events.append(ev)
        if pending_events:
            await asyncio.wait_for(
                asyncio.gather(*(ev.wait() for ev in pending_events)), timeout
            )
        return [records[job_id] for job_id in job_ids]


job_registry = JobRegistry()

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Annotated, Any, AsyncGenerator, Literal

from fastapi import FastAPI, HTTPException, Path, Query, Request, Response
from kiln_ai.adapters.eval.eval_runner import DEFAULT_EVAL_CONCURRENCY, EvalRunner
from kiln_ai.datamodel.datamodel_enums import EvalStatus
from kiln_ai.datamodel.eval import Eval, EvalConfig, EvalSplitName
from kiln_ai.datamodel.eval_splits import ResolvedSplit, resolve_split
from kiln_ai.datamodel.spec import Spec
from kiln_ai.datamodel.task import TaskRunConfig
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read
from kiln_server.access.drive_attribution import (
    PROBE_SESSION_HEADER,
    probe_session_fingerprint,
)
from kiln_server.access.eval_access import EvalAccess, EvalAccessDep
from kiln_server.access.roles import NO_ROLE
from kiln_server.cancellable_streaming_response import CancellableStreamingResponse
from kiln_server.custom_errors import not_found_error, validation_error_message
from kiln_server.task_api import task_from_id
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    NO_MCP,
    TUNER_BUILD,
    agent_policy_require_approval,
    roles,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.desktop.studio_server.eval_api import (
    eval_config_from_id,
    eval_from_id,
    require_dataset_run_items_or_400,
    resolved_split_or_422,
    task_run_config_from_id,
)
from app.desktop.studio_server.services.eval_measurement import (
    SplitCache,
    cached_split,
    cases_run,
    specs_by_eval_id,
    summary_eval_config,
)

from . import error_log
from .events import JobEvent
from .models import (
    JOB_MAX_CONCURRENCY,
    BackgroundJobStatus,
    JobRecord,
    WaitTimeoutBounds,
)
from .registry import JobNotFoundError, JobOperationError, job_registry
from .workers.eval import EvalJobParams, EvalJobResult, EvalJobWorker
from .workers.noop import NoopJobWorker

logger = logging.getLogger(__name__)

KEEPALIVE_SECONDS = 15.0

_JOB_MUTATION_APPROVAL = agent_policy_require_approval(
    "Allow agent to control background jobs (pause, resume, cancel, delete)?"
)

_EVAL_JOB_APPROVAL = agent_policy_require_approval(
    "Run an eval in the background? This runs LLM calls across the eval's dataset split and uses AI credits."
)

_EVAL_BATCH_APPROVAL = agent_policy_require_approval(
    "Run several evals in the background? This runs LLM calls across each eval's dataset split and uses AI credits."
)

_WITHHELD_START_ERROR = (
    "Kiln could not start this eval with the supplied configuration and item IDs."
)


def _visible_job(job: JobRecord, access: EvalAccess) -> JobRecord:
    if not access.withholds_item_data:
        return job
    if job.type != EvalJobWorker.type_name:
        if access.protects_subject_evidence:
            raise HTTPException(403, "This role can read only eval jobs.")
        return job
    safe = job.model_copy(
        update={
            "params": {},
            "metadata": {},
            "properties": None,
            "progress_detail": None,
            "error": None,
            "result": None,
            "progress": job.progress.model_copy(update={"message": None}),
        }
    )
    try:
        return _visible_eval_result(job, safe, access)
    except HTTPException:
        if access.protects_subject_evidence:
            raise
        return safe


def _visible_eval_result(
    job: JobRecord, safe: JobRecord, access: EvalAccess
) -> JobRecord:
    params = EvalJobParams.model_validate(job.params)
    access.require_rows(params.split)
    result = (
        EvalJobResult.model_validate(job.result) if job.result is not None else None
    )
    task = task_from_id(params.project_id, params.task_id)
    evaluation = eval_from_id(params.project_id, params.task_id, params.eval_id)
    resolved = resolve_split(task, evaluation, params.split)
    if resolved is None:
        raise HTTPException(403, "The split used by this job is unavailable.")
    ids = set(params.item_ids) if params.item_ids is not None else None
    selected = [item for item in resolved.items if ids is None or item.id in ids]
    if ids and {item.id for item in selected} != ids:
        raise HTTPException(403, "Some items in this job are outside its split.")
    access.require_items(task, selected)
    if result and result.driven_runs:
        for driven in result.driven_runs:
            if (driven.item_source, driven.item_id) not in resolved or (
                ids is not None and driven.item_id not in ids
            ):
                raise HTTPException(403, "A drive result is outside the visible split.")
    return safe.model_copy(
        update={
            "params": params.model_dump(mode="json"),
            "result": result.model_dump(mode="json") if result is not None else None,
        }
    )


class CreateJobRequest(BaseModel):
    """Request body for creating a job. Params are validated per job type."""

    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Type-specific job parameters, validated against the type's params model.",
    )
    project_id: str | None = Field(
        default=None,
        description="Project to scope this job to (for filtering/visibility). "
        "Falls back to the params' project_id when omitted.",
    )
    metadata: dict[str, Any] | None = Field(
        default=None,
        description="Free-form pass-through attribution, stored verbatim.",
    )


class CreateJobResponse(BaseModel):
    """Response returned when a job is created."""

    job_id: str = Field(
        description="The id of the job: a new job, or an existing identical job."
    )
    status: BackgroundJobStatus = Field(
        description="The job's status immediately after creation. When the request "
        "returns an existing identical job, this is that job's status, which can be "
        "'paused'."
    )


class EvalBatchParams(BaseModel):
    """Which evals of a task to run, against which run config, on which split."""

    project_id: str = Field(description="Id of the project the evals belong to.")
    task_id: str = Field(description="Id of the task the evals belong to.")
    run_config_id: str = Field(
        description="Id of the task run config whose outputs are being evaluated."
    )
    eval_ids: list[str] = Field(
        min_length=1,
        description="Ids of the evals to run. To run the evals with a tag, list the "
        "task's evals and send the ids of the ones whose `tags` include it.",
    )
    split: EvalSplitName = Field(
        description="Which dataset split of each eval to run: train, val, or test. "
        "Required, so a caller never runs the test split by omission. An eval without "
        "this split isn't started.",
    )
    concurrency: int | None = Field(
        default=None,
        ge=1,
        le=JOB_MAX_CONCURRENCY,
        description="Max dataset items each job evaluates in parallel, from 1 to "
        f"{JOB_MAX_CONCURRENCY}. Leave null to use the default "
        f"({DEFAULT_EVAL_CONCURRENCY}).",
    )


NotStarted = Literal[
    "not_active",
    "no_default_judge",
    "no_split",
    "empty_split",
    "cannot_run",
    "nothing_to_run",
]


class EvalBatchItem(BaseModel):
    """What happened to one eval of a batch: its job, or why it has none."""

    eval_id: str = Field(description="Id of the eval.")
    eval_name: str = Field(description="Name of the eval.")
    job_id: str | None = Field(
        description="Id of the eval's job: a new job, or an existing identical job. "
        "Null when the eval wasn't started."
    )
    job_status: BackgroundJobStatus | None = Field(
        description="The job's status. An existing identical job can be 'paused'. "
        "Null when the eval wasn't started."
    )
    not_started: NotStarted | None = Field(
        description="Why the eval has no job. Null when it has one. "
        "`not_active`: the eval is future, deprecated or archived. "
        "`no_default_judge`: it has no judge, or several and no default. "
        "`no_split`: it doesn't have the requested split. "
        "`empty_split`: the split has no dataset items. "
        "`cannot_run`: the run config or the judge can't run the split's items, a file "
        "the eval needs can't be read, or the job couldn't be created. "
        "`nothing_to_run`: every item of the split already has a stored run for this "
        "judge and run config."
    )
    detail: str | None = Field(
        description="More about `not_started`: the eval's status for `not_active`, the "
        "problem for `cannot_run`. Null for the other reasons."
    )


class EvalBatchResponse(BaseModel):
    """What happened to each eval of a batch."""

    items: list[EvalBatchItem] = Field(
        description="One entry for each eval, sorted by the eval's name."
    )


def _project_id_from_params(validated_params: BaseModel) -> str | None:
    return getattr(validated_params, "project_id", None)


class WaitForJobsRequest(BaseModel):
    """Request body for waiting on a set of jobs."""

    # A misspelt field would otherwise leave `ids` empty, and the wait would
    # return at once as if every job were done.
    model_config = ConfigDict(extra="forbid")

    ids: list[str] = Field(
        default_factory=list,
        description="Job ids to wait for. All must reach a terminal state.",
    )
    timeout: float = Field(
        default=WaitTimeoutBounds.DEFAULT,
        ge=0,
        le=WaitTimeoutBounds.MAX,
        description="Seconds to wait before giving up (504 on timeout; jobs keep "
        f"running — re-issue the wait to keep waiting). Defaults to "
        f"{WaitTimeoutBounds.DEFAULT:.0f}s, capped at {WaitTimeoutBounds.MAX:.0f}s: "
        "the wait is always bounded, since a job that never terminates (e.g. "
        "paused by the user) would otherwise hang the caller indefinitely.",
    )


def _check_eval_job_request(params: EvalJobParams) -> None:
    """Raise unless the job can run: 404 if the eval, the eval config or the run config
    is missing, 422 if the eval has no such split or if `item_ids` names an item that is
    not in the split, and 400 for the checks of `_require_runnable_or_400`.

    Deliberately discards what it resolved. The worker resolves the split again when the
    job actually runs, because a job runs the items as they are then, not as they were
    when it was requested.
    """
    eval = eval_from_id(params.project_id, params.task_id, params.eval_id)
    eval_config = eval_config_from_id(
        params.project_id, params.task_id, params.eval_id, params.eval_config_id
    )
    run_config = task_run_config_from_id(
        params.project_id, params.task_id, params.run_config_id
    )
    task = task_from_id(params.project_id, params.task_id)
    split = resolved_split_or_422(task, eval, params.split)
    if params.item_ids is not None:
        split_ids = {item.id for item in split.items}
        outside = [item_id for item_id in params.item_ids if item_id not in split_ids]
        if outside:
            raise HTTPException(
                status_code=422,
                detail=f"Items not in the '{params.split}' split of eval '{eval.id}': "
                + ", ".join(outside),
            )
    _require_runnable_or_400(
        eval, eval_config, run_config, split, params.item_ids, params.judge
    )


def _require_runnable_or_400(
    eval: Eval,
    eval_config: EvalConfig,
    run_config: TaskRunConfig,
    split: ResolvedSplit,
    item_ids: list[str] | None = None,
    judge: bool = True,
) -> None:
    """400 for the checks the run_comparison endpoint also makes before it runs (a V1
    judge on items it can't score, multi-turn items that can't be driven), and for the
    environment checks that need no running server (see
    `EvalRunner.validate_openenv_readiness`). Without those, the job would start and fail
    every item one by one.
    """
    if judge:
        require_dataset_run_items_or_400(eval, eval_config.config_type, split)
    try:
        runner = EvalRunner(
            eval_configs=[eval_config],
            run_configs=[run_config],
            eval_run_type="task_run_eval",
            split=split,
            item_ids=set(item_ids) if item_ids is not None else None,
            judge=judge,
        )
        runner.validate_multi_turn_drive_readiness()
        runner.validate_openenv_readiness()
    except json.JSONDecodeError:
        # A ValueError too, but a torn read of a file, not a bad request.
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@dataclass(frozen=True)
class _NoJob:
    """Why an eval of a batch gets no job."""

    reason: NotStarted
    detail: str | None = None


@dataclass(frozen=True)
class _PlannedEval:
    """One eval of a batch, with the job to create for it or why it gets none."""

    eval_id: str
    eval_name: str
    plan: EvalJobParams | _NoJob


def _cannot_run_detail(exc: Exception) -> str:
    """The exception's message, on one readable line if it's pydantic's.

    A ValidationError here is a saved file that this version of Kiln can't load. Its own
    text has a line for each error, with pydantic's terms and a link to its docs.
    """
    if not isinstance(exc, ValidationError):
        return str(exc)
    problems = "; ".join(
        validation_error_message(error, whole=exc.title) for error in exc.errors()
    )
    message = f"A saved file could not be read. You may need to update Kiln. {problems}"
    return " ".join(message.split())


def _plan_eval_batch(params: EvalBatchParams) -> list[_PlannedEval]:
    """What to do with each eval of the batch, in name order. Creates no job.

    Raises 404 if the task, the run config or one of the evals is missing.
    """
    task = task_from_id(params.project_id, params.task_id)
    run_config = task_run_config_from_id(
        params.project_id, params.task_id, params.run_config_id
    )
    evals = Eval.from_ids_and_parent_path(
        set(params.eval_ids), task.path, readonly=True
    )
    missing_ids = [
        eval_id for eval_id in dict.fromkeys(params.eval_ids) if eval_id not in evals
    ]
    if missing_ids:
        raise not_found_error("Eval", ", ".join(missing_ids), "task's evals")

    specs = specs_by_eval_id(task)
    split_cache = SplitCache(task)
    batch: list[_PlannedEval] = []
    for eval_id, eval in sorted(
        evals.items(), key=lambda item: (item[1].name.casefold(), item[0])
    ):
        try:
            plan = _plan_eval(
                eval_id, eval, specs.get(eval_id), run_config, params, split_cache
            )
        except json.JSONDecodeError:
            # A ValueError too, but a torn read of a file: the caller reads it again.
            raise
        except ValueError as exc:
            # A file the eval needs can't be read, for example a judge saved by a
            # newer version of Kiln.
            logger.warning("Failed to plan the job of eval %s", eval_id, exc_info=True)
            plan = _NoJob("cannot_run", _cannot_run_detail(exc))
        batch.append(_PlannedEval(eval_id=eval_id, eval_name=eval.name, plan=plan))
    return batch


def _plan_eval(
    eval_id: str,
    eval: Eval,
    spec: Spec | None,
    run_config: TaskRunConfig,
    params: EvalBatchParams,
    split_cache: SplitCache,
) -> EvalJobParams | _NoJob:
    """The job that runs the eval, or the first reason it gets none."""
    status = eval.resolved_status(spec)
    if status != EvalStatus.active:
        return _NoJob("not_active", status.value)
    judge = summary_eval_config(eval)
    if judge is None or judge.id is None:
        return _NoJob("no_default_judge")
    split = cached_split(eval, split_cache, params.split)
    if split is None:
        return _NoJob("no_split")
    if len(split) == 0:
        return _NoJob("empty_split")
    try:
        _require_runnable_or_400(eval, judge, run_config, split)
    except HTTPException as exc:
        return _NoJob("cannot_run", exc.detail)
    if split.item_keys() <= cases_run(judge.runs(readonly=True), params.run_config_id):
        return _NoJob("nothing_to_run")
    return EvalJobParams(
        project_id=params.project_id,
        task_id=params.task_id,
        eval_id=eval_id,
        eval_config_id=judge.id,
        run_config_id=params.run_config_id,
        split=params.split,
        concurrency=params.concurrency,
    )


async def _start_planned_eval(
    planned: _PlannedEval, access: EvalAccess
) -> EvalBatchItem:
    """Create the eval's job if it gets one. A job that can't be created is reported on
    its item, so it doesn't stop the rest of the batch."""
    plan = planned.plan
    if isinstance(plan, EvalJobParams):
        try:
            job = await job_registry.create(
                type_name=EvalJobWorker.type_name,
                params=plan,
                project_id=plan.project_id,
            )
            return EvalBatchItem(
                eval_id=planned.eval_id,
                eval_name=planned.eval_name,
                job_id=job.id,
                job_status=job.status,
                not_started=None,
                detail=None,
            )
        except Exception as exc:
            logger.exception("Failed to create the job of eval %s", planned.eval_id)
            plan = _NoJob("cannot_run", _cannot_run_detail(exc))
    detail = plan.detail
    if plan.reason == "cannot_run" and access.withholds_item_data:
        detail = _WITHHELD_START_ERROR
    return EvalBatchItem(
        eval_id=planned.eval_id,
        eval_name=planned.eval_name,
        job_id=None,
        job_status=None,
        not_started=plan.reason,
        detail=detail,
    )


def _unreadable_file_error() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="A project file was not readable. Another process can be "
        "writing it. Please try again.",
        headers={"Retry-After": "1"},
    )


def _format_sse(event: JobEvent) -> str:
    return (
        f"event: {event.event}\ndata: {json.dumps(event.data, ensure_ascii=False)}\n\n"
    )


async def _event_stream(
    job_id: str | None,
    type_name: str | None,
    project_id: str | None,
):
    """Pure-observer SSE generator.

    Subscribes to the registry event bus and forwards snapshot/job/deleted
    events, injecting a keepalive comment between events. Closing this generator
    (client disconnect, via CancellableStreamingResponse) only unsubscribes from
    the bus — it never touches any job's supervising task. Jobs keep running.
    """
    # subscribe() handles the keepalive itself, yielding a "ping" event after
    # `timeout` idle seconds.
    subscription: AsyncGenerator[JobEvent, None] = job_registry.events.subscribe(
        job_id=job_id,
        type_name=type_name,
        project_id=project_id,
        timeout=KEEPALIVE_SECONDS,
    )
    try:
        async for event in subscription:
            if event.event == "ping":
                yield ": ping\n\n"
            else:
                yield _format_sse(event)
    finally:
        await subscription.aclose()


def connect_jobs_api(app: FastAPI) -> None:
    # Register the workers this server exposes. register_type overwrites by
    # type_name, so repeated calls (e.g. multiple make_app() in tests) are safe.
    job_registry.register_type(NoopJobWorker)
    job_registry.register_type(EvalJobWorker)

    app.state.verified_eval_drive = job_registry.verified_eval_drive

    @app.get(
        "/api/jobs/events",
        summary="Stream Job Events",
        tags=["Jobs"],
        openapi_extra=roles(ALLOW_AGENT, NO_MCP),
    )
    async def stream_job_events(
        job_id: Annotated[
            str | None, Query(description="Only stream events for this job id.")
        ] = None,
        type: Annotated[
            str | None, Query(description="Only stream events for this job type.")
        ] = None,
        project_id: Annotated[
            str | None, Query(description="Only stream events for this project id.")
        ] = None,
    ) -> CancellableStreamingResponse:
        """Server-sent events for jobs. Emits an initial `snapshot`, then per-job
        `job` and `deleted` events. A pure observer: disconnecting never stops a job."""
        return CancellableStreamingResponse(
            content=_event_stream(job_id, type, project_id),
            media_type="text/event-stream",
        )

    @app.get(
        "/api/jobs",
        summary="List Jobs",
        tags=["Jobs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def list_jobs(
        access: EvalAccessDep,
        status: Annotated[
            BackgroundJobStatus | None, Query(description="Filter by job status.")
        ] = None,
        type: Annotated[str | None, Query(description="Filter by job type.")] = None,
        project_id: Annotated[
            str | None, Query(description="Filter by project id.")
        ] = None,
        since: Annotated[
            datetime | None,
            Query(description="Only jobs created at or after this ISO-8601 time."),
        ] = None,
        limit: Annotated[
            int | None, Query(description="Maximum number of jobs to return.")
        ] = None,
    ) -> list[JobRecord]:
        """List background jobs, newest first, with filters for status, type, project
        and time."""
        jobs = job_registry.list_jobs(
            status=status,
            type_name=type,
            project_id=project_id,
            since=since,
            limit=limit,
        )
        return await asyncio.to_thread(
            lambda: [_visible_job(job, access) for job in jobs]
        )

    # Registered before POST /api/jobs/{type}: routes match in registration order,
    # and "wait" is a single segment that the generic route would otherwise take.
    # The registry also reserves "wait" and "evals" as job type names.
    @app.post(
        "/api/jobs/wait",
        summary="Wait For Jobs",
        tags=["Jobs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD),
    )
    async def wait_for_jobs(
        request: WaitForJobsRequest, access: EvalAccessDep
    ) -> list[JobRecord]:
        """Block until ALL the given jobs reach a terminal state, then return
        their records in the order given. A pure observer: disconnecting never
        stops a job. The timeout covers the whole set. Empty `ids` returns an
        empty list. A paused job is not terminal, so a wait on one runs out
        the timeout (504)."""
        if not request.ids:
            return []
        try:
            records = await job_registry.wait_many(request.ids, timeout=request.timeout)
            return await asyncio.to_thread(
                lambda: [_visible_job(record, access) for record in records]
            )
        except JobNotFoundError as exc:
            raise not_found_error("Job", str(exc), "jobs")
        except asyncio.TimeoutError:
            raise HTTPException(
                status_code=504,
                detail="Not all jobs completed within the timeout.",
            )

    @app.post(
        "/api/jobs/evals/run",
        summary="Run Eval Job",
        tags=["Jobs"],
        status_code=201,
        response_model=CreateJobResponse,
        openapi_extra=roles(_EVAL_JOB_APPROVAL, CHAT, TUNER_BUILD),
    )
    async def run_eval_job(
        params: EvalJobParams, access: EvalAccessDep, request: Request
    ) -> CreateJobResponse:
        """Start a background job that runs one split of an eval against one run
        config, and return at once. Items that already have a score for this eval
        config and run config are skipped. If an identical job (same eval, judge,
        run config, split and items) is still pending, running or paused, returns
        that job instead of starting a second one that would score the same items
        again. A paused job is returned as it is, with `status` `paused`: the
        request does not resume it. A wait on a paused job times out (504) until
        someone resumes it, so check `status` and call
        `POST /api/jobs/{id}/resume` if the job must run. Poll
        `GET /api/jobs/{id}` or `POST /api/jobs/wait` for progress and the
        result. An item with an `openenv_reset` runs in a fresh episode of its environment
        when the run config lists that environment's tools. A 404 means that the eval,
        the eval config or the run config does not exist. A 422 means that the
        eval has no such split, or that `item_ids` names an item outside it. A 400
        means that the job cannot run as requested: a V1 judge on items it cannot
        score or multi-turn items that cannot be driven. A drive-only job or a job with a
        V2 judge also returns 400 for items the run config's environment tools cannot run,
        or an environment missing from the project when the run config lists tools. Problems that need
        the running server fail item by item, in `GET /api/jobs/{id}/errors`:
        an environment that cannot be reached or refuses a reset, and a run config
        that lists the project's own version of a tool that the environment serves. A
        503 means that a project file was not readable, for example while another
        job wrote it. Send the request again.

        A caller that cannot read a split's results can still start a job on that split.
        The user can see the result of a test split in the Kiln app, in the compare view.

        With `judge` false the job drives every selected item again and judges
        nothing: read `result.driven_runs` for the task runs, and each task run's
        `usage` for the agent's cost and latency. For a multi-turn item, add the task
        run's `synthetic_user_usage` for the drive's full model cost. Such a job is never
        deduplicated and cannot be paused. Any kind of eval config can be used because
        its judge is not run."""
        # Entity loads are blocking IO, so run them off the event loop. In the thread,
        # they can read a file that a running job is saving: read it again once.
        try:
            await to_thread_retrying_torn_read(partial(_check_eval_job_request, params))
        except HTTPException as exc:
            if access.withholds_item_data:
                raise HTTPException(exc.status_code, _WITHHELD_START_ERROR) from None
            raise
        except json.JSONDecodeError:
            raise _unreadable_file_error()
        fingerprint = None
        if (
            not params.judge
            and getattr(request.state, "role", NO_ROLE).attribute_probe_jobs
        ):
            fingerprint = probe_session_fingerprint(
                request.headers.get(PROBE_SESSION_HEADER)
            )
        job = await job_registry.create(
            type_name=EvalJobWorker.type_name,
            params=params,
            project_id=params.project_id,
            metadata={"probe_session": fingerprint} if fingerprint else None,
        )
        return CreateJobResponse(job_id=job.id, status=job.status)

    @app.post(
        "/api/jobs/evals/run_batch",
        summary="Run Eval Batch",
        tags=["Jobs"],
        status_code=201,
        response_model=EvalBatchResponse,
        responses={
            200: {
                "model": EvalBatchResponse,
                "description": "No new job was created",
            }
        },
        openapi_extra=roles(_EVAL_BATCH_APPROVAL, CHAT, TUNER_BUILD),
    )
    async def run_eval_batch(
        params: EvalBatchParams, access: EvalAccessDep, response: Response
    ) -> EvalBatchResponse:
        """Start a background job for each of several evals, all on one run config.
        Returns at once, with one entry in `items` for each eval. Each job runs the
        eval's `split` with its default judge, the same way as
        `POST /api/jobs/evals/run`: it skips the dataset items that already have a
        stored run for this judge and run config. If an identical job is still
        pending, running or paused, the eval gets that job instead of a new one.

        Each entry has a `job_id`, or says in `not_started` why the eval has no job. An
        eval that can't be started doesn't stop the others. Pass the job ids to
        `POST /api/jobs/wait` to wait for all of them. A wait on a `paused` job times
        out until someone resumes it with `POST /api/jobs/{id}/resume`.

        The status is 201 if a job was created, and 200 if none was. A 404 means that
        the task, the run config or one of the evals does not exist. A 503 means that
        a project file was not readable, for example while another job wrote it: send
        the request again. No job is started in either case.

        A caller that cannot read a split's results can still start jobs on that split.
        """
        # Entity loads are blocking IO, so run them off the event loop. In the thread,
        # they can read a file that a running job is saving: read it again once.
        try:
            batch = await to_thread_retrying_torn_read(
                partial(_plan_eval_batch, params)
            )
        except json.JSONDecodeError:
            raise _unreadable_file_error()
        existing_job_ids = {job.id for job in job_registry.list_jobs()}
        items = [await _start_planned_eval(planned, access) for planned in batch]
        if not {item.job_id for item in items if item.job_id} - existing_job_ids:
            response.status_code = 200
        return EvalBatchResponse(items=items)

    @app.post(
        "/api/jobs/{type}",
        summary="Create Job",
        tags=["Jobs"],
        status_code=201,
        response_model=CreateJobResponse | JobRecord,
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_job(
        access: EvalAccessDep,
        type: Annotated[str, Path(description="The registered job type to run.")],
        request: CreateJobRequest,
        wait: Annotated[
            bool,
            Query(
                description="When true, block until the job reaches a terminal "
                "state and return the full JobRecord instead of CreateJobResponse."
            ),
        ] = False,
        timeout: Annotated[
            float | None,
            Query(
                ge=0,
                description="Seconds to wait when wait=true (504 on timeout). "
                "Omit to wait indefinitely.",
            ),
        ] = None,
    ) -> CreateJobResponse | JobRecord:
        """Start a background job of a registered type. Returns at once, or with
        wait=true when the job ends."""
        try:
            worker = job_registry.worker_for(type)
        except JobOperationError:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Unknown job type: {type}. Registered job types: "
                    f"{', '.join(job_registry.type_names())}."
                ),
            )
        if worker.create_path is not None:
            raise HTTPException(
                status_code=400,
                detail=f"Create '{type}' jobs with POST {worker.create_path}.",
            )
        if not worker.generic_create_allowed:
            raise HTTPException(
                status_code=400,
                detail=f"'{type}' jobs cannot be created with this endpoint.",
            )

        try:
            validated = worker.params_model.model_validate(request.params)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.errors())

        job = await job_registry.create(
            type_name=type,
            params=validated,
            project_id=request.project_id or _project_id_from_params(validated),
            metadata=request.metadata,
        )
        if not wait:
            return CreateJobResponse(job_id=job.id, status=job.status)
        try:
            record = await job_registry.wait(job.id, timeout=timeout)
            return await asyncio.to_thread(_visible_job, record, access)
        except asyncio.TimeoutError:
            raise HTTPException(
                status_code=504, detail="Job did not complete within the timeout."
            )

    @app.get(
        "/api/jobs/{id}",
        summary="Get Job",
        tags=["Jobs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD),
    )
    async def get_job(
        access: EvalAccessDep,
        id: Annotated[str, Path(description="The job id.")],
    ) -> JobRecord:
        """Get a background job's record: status, progress and result."""
        job = await job_registry.get(id)
        if job is None:
            raise not_found_error("Job", id, "jobs")
        return await asyncio.to_thread(_visible_job, job, access)

    @app.get(
        "/api/jobs/{id}/result",
        summary="Get Job Result",
        tags=["Jobs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_job_result(
        access: EvalAccessDep,
        id: Annotated[str, Path(description="The job id.")],
    ) -> dict[str, Any]:
        """Get the result of a finished background job."""
        job = await job_registry.get(id)
        if job is None:
            raise not_found_error("Job", id, "jobs")
        job = await asyncio.to_thread(_visible_job, job, access)
        if not job.status.is_terminal or job.result is None:
            raise HTTPException(
                status_code=404, detail="No result available for this job."
            )
        return job.result

    @app.get(
        "/api/jobs/{id}/wait",
        summary="Wait For Job",
        tags=["Jobs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def wait_for_job(
        access: EvalAccessDep,
        id: Annotated[str, Path(description="The job id.")],
        timeout: Annotated[
            float | None,
            Query(
                ge=0,
                description="Seconds to wait before giving up (504 on timeout). "
                "Omit to wait indefinitely.",
            ),
        ] = None,
    ) -> JobRecord:
        """Block until the job reaches a terminal state, then return its record.

        A pure observer: waiting never stops the job. A client that disconnects
        does not cancel this handler, so a wait without a timeout on a job that
        never ends (for example a paused one) lasts until that job ends."""
        try:
            record = await job_registry.wait(id, timeout=timeout)
            return await asyncio.to_thread(_visible_job, record, access)
        except JobNotFoundError:
            raise not_found_error("Job", id, "jobs")
        except asyncio.TimeoutError:
            raise HTTPException(
                status_code=504, detail="Job did not complete within the timeout."
            )

    @app.get(
        "/api/jobs/{id}/errors",
        summary="Get Job Errors",
        tags=["Jobs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_job_errors(
        access: EvalAccessDep,
        id: Annotated[str, Path(description="The job id.")],
        run_id: Annotated[
            str | None,
            Query(description="Read the error log for a specific past run id."),
        ] = None,
    ) -> list[dict[str, Any]]:
        """Get the errors a background job logged for its items. Pass the run ID to read a
        retained attempt after a server restart. Returns an empty list when the caller
        cannot read the log or the attempt has no recorded errors."""
        # Tuner roles can only inspect eval jobs, whose logs may quote held-out items.
        if access.protects_subject_evidence:
            return []
        attempt = job_registry.error_attempt(id, run_id)
        if attempt is not None:
            job, run_id = attempt
            if access.withholds_item_data and job.type == EvalJobWorker.type_name:
                return []
        if run_id is None:
            return []
        return await asyncio.to_thread(
            error_log.read_errors,
            run_id,
            job_id=id,
            hide_eval=access.withholds_item_data,
        )

    @app.post(
        "/api/jobs/{id}/pause",
        summary="Pause Job",
        tags=["Jobs"],
        status_code=202,
        openapi_extra=roles(_JOB_MUTATION_APPROVAL, CHAT),
    )
    async def pause_job(
        id: Annotated[str, Path(description="The job id.")],
    ) -> Response:
        """Pause a running background job. Resume it later with Resume Job."""
        await _run_lifecycle(job_registry.pause, id)
        return Response(status_code=202)

    @app.post(
        "/api/jobs/{id}/resume",
        summary="Resume Job",
        tags=["Jobs"],
        status_code=202,
        openapi_extra=roles(_JOB_MUTATION_APPROVAL, CHAT),
    )
    async def resume_job(
        id: Annotated[str, Path(description="The job id.")],
    ) -> Response:
        """Resume a paused background job."""
        await _run_lifecycle(job_registry.resume, id)
        return Response(status_code=202)

    @app.post(
        "/api/jobs/{id}/cancel",
        summary="Cancel Job",
        tags=["Jobs"],
        status_code=202,
        openapi_extra=roles(_JOB_MUTATION_APPROVAL, CHAT),
    )
    async def cancel_job(
        id: Annotated[str, Path(description="The job id.")],
    ) -> Response:
        """Cancel a background job."""
        await _run_lifecycle(job_registry.cancel, id)
        return Response(status_code=202)

    @app.delete(
        "/api/jobs/{id}",
        summary="Delete Job",
        tags=["Jobs"],
        status_code=204,
        openapi_extra=roles(_JOB_MUTATION_APPROVAL, CHAT),
    )
    async def delete_job(
        id: Annotated[str, Path(description="The job id.")],
    ) -> Response:
        """Delete the record of a background job that has ended (succeeded, failed or
        cancelled)."""
        await _run_lifecycle(job_registry.delete, id)
        return Response(status_code=204)


async def _run_lifecycle(operation, job_id: str) -> Any:
    """Invoke a registry lifecycle op, mapping its exceptions to HTTP status.

    JobNotFoundError -> 404, JobOperationError (invalid transition / unsupported
    pause / delete in-flight) -> 409.
    """
    try:
        return await operation(job_id)
    except JobNotFoundError:
        raise not_found_error("Job", job_id, "jobs")
    except JobOperationError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

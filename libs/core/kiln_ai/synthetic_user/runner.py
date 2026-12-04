"""Batch runner — fans drive_case out across N cases, streams BatchEvents.

`run_cases_batch` is an async generator yielding typed events. Cases run
through a shared AsyncJobRunner worker pool (the same fan-out engine the
eval runner uses): transient provider failures retry up to DRIVE_MAX_RETRIES,
and a per-case failure surfaces as ONE `CaseFailedEvent` — after the last
attempt — without affecting other in-flight cases.
"""

import asyncio
import contextlib
import functools
import json
import logging
import uuid
from dataclasses import dataclass
from typing import AsyncIterator

from kiln_ai.adapters.adapter_registry import adapter_for_task, load_skills_for_task
from kiln_ai.adapters.errors import FailureFacts
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig, SkillsDict
from kiln_ai.adapters.retry_classification import (
    is_retryable_error,
    is_transient_openenv_error,
    unwrap_kiln_run_error,
)
from kiln_ai.datamodel.basemodel import generate_model_id
from kiln_ai.datamodel.openenv import OpenEnvEpisode, OpenEnvServer, OpenEnvTool
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.task import Task
from kiln_ai.datamodel.task_output import DataSource, DataSourceType
from kiln_ai.datamodel.task_run import TaskRun
from kiln_ai.openenv.episode_scope import EpisodeScope, openenv_episode_scope
from kiln_ai.openenv.session_manager import (
    OpenEnvError,
    OpenEnvSessionManager,
    OpenEnvTransientError,
    shared_session_manager,
)
from kiln_ai.synthetic_user.case import SyntheticUserCase
from kiln_ai.synthetic_user.drive_loop import (
    CallHook,
    DriveRole,
    TargetInvoker,
    drive_case,
)
from kiln_ai.synthetic_user.driver import SyntheticUserDriver
from kiln_ai.synthetic_user.models import (
    TAG_SU_ENDED_CONVERSATION,
    SyntheticUserDriverConfig,
)
from kiln_ai.synthetic_user.parser import (
    SyntheticUserInfoParseError,
    parse_synthetic_user_info,
)
from kiln_ai.tools.openenv_reach import OpenEnvReachError, single_openenv_server_id
from kiln_ai.utils.async_job_runner import (
    AsyncJobRunner,
    AsyncJobRunnerObserver,
    RetryableError,
)
from kiln_ai.utils.git_sync_protocols import SaveContext, default_save_context
from kiln_ai.utils.open_ai_types import ChatCompletionMessageParam
from kiln_ai.utils.slow_operation import log_if_slow

logger = logging.getLogger(__name__)

# Module constants.
# Largest supported batch size. The runner itself doesn't enforce it: it's the
# shared limit callers validate against, and it's mirrored anywhere a batch
# size is chosen, so this is the one place to change it. Each case is a full
# multi-turn conversation, so the cap bounds worst-case fan-out cost and wall
# time.
NUM_CASES_MAX = 200
MAX_TURNS_DEFAULT = 5
CONCURRENCY = 4
# Transient drive failures (see kiln_ai.adapters.retry_classification) retry
# up to this many times before the case is declared failed — the same retry
# posture as the eval runner. Deterministic input problems are never retried.
DRIVE_MAX_RETRIES = 2
# Base of the job runner's exponential-backoff-with-jitter window, not a flat wait.
DRIVE_RETRY_DELAY_SECONDS = 1.0

# Tag scheme. `_TAG_SU_CASE` lets consumers filter to all SU-generated
# leaves; `_TAG_PREFIX_SU_BATCH` (+ batch_tag) groups one batch for review.
_TAG_SU_CASE = "synthetic_user_case"
_TAG_PREFIX_SU_BATCH = "synthetic_user_batch:"

# Identifies this code path in `input_source.properties.adapter_name` so a
# reader looking at a TaskRun can tell who created it.
_RUNNER_ADAPTER_NAME = "kiln_synthetic_user_runner"


# ───────────────────────── BatchEvent dataclasses ─────────────────────────


@dataclass(frozen=True)
class BatchStartedEvent:
    batch_tag: str
    num_cases: int


@dataclass(frozen=True)
class TurnCompletedEvent:
    case_index: int
    # 1-based turn number within the CURRENT drive attempt. Consumers must
    # read this rather than count events — a retried case restarts at 1.
    turn_index: int
    assistant_run_id: str
    # The SU reply that seeds the next turn. None on the case's last turn:
    # either the drive loop hit the turn ceiling and skipped the SU call
    # because no target turn would consume it, or the SU ended the
    # conversation and there is no next message to seed.
    su_next_message: str | None
    cumulative_cost: float
    # Cumulative OpenAI-format trace at this point (system + all turns so far).
    # Lets consumers observe the live conversation without reloading the run.
    trace: list[ChatCompletionMessageParam]


@dataclass(frozen=True)
class CaseCompletedEvent:
    case_index: int
    chain_run_ids: list[str]
    leaf_run_id: str
    total_turns: int
    # Target adapter cost + SU driver cost for THIS conversation (the
    # surviving chain only).
    total_cost: float
    # Real provider spend of this case's earlier failed attempts — their
    # chains were discarded, but the billing happened. Add to total_cost for
    # what the case actually cost end to end.
    discarded_attempts_cost: float = 0.0
    # The ended episode a grounded case ran in, with its final state, as saved on
    # the leaf. None for a case driven without one.
    openenv_episode: OpenEnvEpisode | None = None


@dataclass(frozen=True)
class CaseFailedEvent:
    case_index: int
    error_code: str
    message: str
    # Actual provider spend across ALL of this case's attempts. Nothing
    # survives on disk, but the billing was real.
    total_cost: float = 0.0
    # Class name of the provider or unexpected exception behind the failure, so
    # consumers can group failures by kind instead of parsing `message`. None on
    # deterministic failures — `error_code` already names those, even the ones an
    # exception triggered.
    error_type: str | None = None
    # Whose call raised on the last attempt; None when the failure wasn't a
    # model call (a bad persona, an episode that couldn't start, an OpenEnv
    # server error inside a turn).
    role: DriveRole | None = None
    # Characters of the input the failing call was given: the conversation so
    # far as JSON, plus the new user message for an agent call.
    input_chars: int | None = None
    # HTTP status of the provider error behind the failure, when it had one.
    http_status: int | None = None
    # The provider's finish reason when the failure was unparseable output.
    finish_reason: str | None = None


@dataclass(frozen=True)
class BatchCompletedEvent:
    successful: int
    failed: int
    batch_tag: str
    # Actual provider spend for the batch: successful conversations plus
    # every failed or retried attempt's discarded spend.
    total_cost: float


BatchEvent = (
    BatchStartedEvent
    | TurnCompletedEvent
    | CaseCompletedEvent
    | CaseFailedEvent
    | BatchCompletedEvent
)


# ───────────────────────── public entry point ─────────────────────────


async def run_cases_batch(
    *,
    cases: list[SyntheticUserCase],
    target_task: Task,
    target_run_config: KilnAgentRunConfigProperties,
    su_driver_config: SyntheticUserDriverConfig,
    turns: int = MAX_TURNS_DEFAULT,
    concurrency: int = CONCURRENCY,
    batch_tag: str | None = None,
    save_context: SaveContext | None = None,
    task_run_config_id: str | None = None,
    openenv_session_manager: OpenEnvSessionManager | None = None,
    on_call: CallHook | None = None,
) -> AsyncIterator[BatchEvent]:
    """Drive `cases` concurrently against `target_task`, streaming progress.

    Cases run through an AsyncJobRunner worker pool bounded by `concurrency`,
    so the target-task LLM and the SU LLM aren't both hammered at unbounded
    fan-out. Events from different cases interleave; ordering WITHIN a case
    is `turn_completed`* → `case_completed | case_failed`.

    A case's drive has no time budget: termination is guaranteed by
    structural bounds — the turn ceiling, the adapter's per-turn tool-call
    cap, and the model client's per-request timeout — and a case running
    past a soft threshold logs a warning rather than being killed.

    Transient provider failures retry the whole case (up to
    DRIVE_MAX_RETRIES) — its turn events restart at 1; deterministic
    failures fail immediately.

    A case with `openenv_reset` runs every turn in one episode on that
    OpenEnv server, started from its reset. A case without one, whose run
    config's tools reach an OpenEnv server, runs every turn in one episode
    on that server with no reset arguments. Either way its leaf run records
    the ended episode. `openenv_session_manager` defaults to the shared one.

    `on_call`, when given, is called after every agent and synthetic-user model
    call of every attempt, with its role and duration.

    Yields:
      BatchStartedEvent — once, before any case runs.
      TurnCompletedEvent — one per assistant turn within a case (attempt).
      CaseCompletedEvent — one per case that ran to completion.
      CaseFailedEvent — one per case whose last attempt failed.
      BatchCompletedEvent — once, after all cases finish.
    """
    if not cases:
        raise ValueError("cases cannot be empty")
    if turns < 1:
        raise ValueError("turns must be >= 1")
    if concurrency < 1:
        raise ValueError("concurrency must be >= 1")

    resolved_batch_tag = batch_tag or _new_batch_tag()
    # Skills referenced by the run config must be pre-loaded at the
    # orchestration layer and injected via AdapterConfig — the adapter
    # raises if it meets a skill tool id with no injected dict. One
    # directory scan covers the whole batch.
    skills = load_skills_for_task(target_task, target_run_config)
    save_ctx: SaveContext = save_context or default_save_context
    # `None` is the end-of-stream sentinel pushed when all cases finish.
    queue: asyncio.Queue[BatchEvent | None] = asyncio.Queue()
    # Real spend of failed attempts, keyed by case index. Outlives retries
    # (each attempt banks its spend before its chain is discarded) so the
    # case's completion/failure event can report what was actually billed.
    failed_attempt_spend: dict[int, float] = {}
    # The call that raised in each case's latest attempt.
    failed_calls: dict[int, _FailedCall] = {}
    openenv_targets = _OpenEnvTargets(
        target_task,
        target_run_config,
        openenv_session_manager or shared_session_manager(),
    )

    async def _drive_job(job: tuple[int, SyntheticUserCase]) -> bool:
        case_index, case = job
        await _drive_one_case_and_emit(
            case_index=case_index,
            case=case,
            target_task=target_task,
            target_run_config=target_run_config,
            su_driver_config=su_driver_config,
            turns=turns,
            batch_tag=resolved_batch_tag,
            queue=queue,
            save_ctx=save_ctx,
            skills=skills,
            task_run_config_id=task_run_config_id,
            failed_attempt_spend=failed_attempt_spend,
            failed_calls=failed_calls,
            openenv_targets=openenv_targets,
            on_call=on_call,
        )
        return True

    class _EmitCaseFailed(AsyncJobRunnerObserver[tuple[int, SyntheticUserCase]]):
        """Emits case_failed exactly once per dead case — the job runner
        calls on_error only after retries are exhausted (or immediately
        for non-retryable failures)."""

        async def on_error(
            self, job: tuple[int, SyntheticUserCase], error: Exception
        ) -> None:
            case_index, _case = job
            code, message, error_type = _failure_details(error)
            root = _failure_root(error)
            facts = FailureFacts.from_error(root) if root is not None else None
            failed_call = (
                None if isinstance(root, OpenEnvError) else failed_calls.get(case_index)
            )
            await queue.put(
                CaseFailedEvent(
                    case_index=case_index,
                    error_code=code,
                    message=message,
                    total_cost=failed_attempt_spend.get(case_index, 0.0),
                    error_type=error_type,
                    role=failed_call.role if failed_call else None,
                    input_chars=failed_call.input_chars if failed_call else None,
                    http_status=facts.http_status if facts else None,
                    finish_reason=facts.finish_reason if facts else None,
                )
            )

    # AsyncJobRunner is the shared fan-out engine (same as the eval runner):
    # a worker pool bounded by `concurrency`, retrying cases whose drive
    # raised RetryableError (transient provider failures, classified inside
    # _drive_one_case_and_emit) before declaring them dead.
    runner = AsyncJobRunner(
        jobs=list(enumerate(cases)),
        run_job_fn=_drive_job,
        concurrency=concurrency,
        max_retries=DRIVE_MAX_RETRIES,
        retry_delay=DRIVE_RETRY_DELAY_SECONDS,
        observers=[_EmitCaseFailed()],
    )

    async def _run_jobs() -> None:
        # The runner's coarse Progress stream goes unused — this generator's
        # protocol is the typed BatchEvents the jobs put on `queue`; draining
        # it is what drives the workers. The sentinel closes the stream once
        # every case has completed or exhausted its attempts.
        try:
            async for _progress in runner.run():
                pass
        finally:
            queue.put_nowait(None)

    # Kick the batch off BEFORE the first yield so cases start running
    # concurrently with consumer setup; the `finally` below still tears it
    # down if the consumer disconnects immediately. Named so asyncio debug
    # dumps point at this code path.
    jobs_task = asyncio.create_task(
        _run_jobs(), name=f"su_batch_{resolved_batch_tag[:6]}"
    )

    successful = 0
    failed = 0
    total_cost = 0.0
    try:
        yield BatchStartedEvent(batch_tag=resolved_batch_tag, num_cases=len(cases))

        while True:
            event = await queue.get()
            if event is None:
                break
            yield event
            if isinstance(event, CaseCompletedEvent):
                successful += 1
                total_cost += event.total_cost + event.discarded_attempts_cost
            elif isinstance(event, CaseFailedEvent):
                failed += 1
                total_cost += event.total_cost

        yield BatchCompletedEvent(
            successful=successful,
            failed=failed,
            batch_tag=resolved_batch_tag,
            total_cost=total_cost,
        )
    finally:
        # If the consumer stops iterating the generator early, cancel the job
        # runner — its own teardown cancels in-flight case workers, so
        # abandoned drives stop spending.
        jobs_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await jobs_task


# ───────────────────────── OpenEnv episodes ─────────────────────────


@dataclass(frozen=True)
class _OpenEnvTarget:
    server: OpenEnvServer
    tools: dict[str, OpenEnvTool]


class _OpenEnvTargets:
    """The OpenEnv servers one batch's cases run on, each read once, on first use.
    A failed read is not kept, so a retried case reads the server again. Which
    server the run config's tools reach is worked out once per batch."""

    def __init__(
        self,
        task: Task,
        run_config: KilnAgentRunConfigProperties,
        manager: OpenEnvSessionManager,
    ) -> None:
        self._task = task
        self._run_config = run_config
        self.manager = manager
        self._targets: dict[str, _OpenEnvTarget] = {}
        self._lock = asyncio.Lock()

    async def get(self, openenv_server_id: str) -> _OpenEnvTarget:
        async with self._lock:
            target = self._targets.get(openenv_server_id)
            if target is None:
                target = await self._load(openenv_server_id)
                self._targets[openenv_server_id] = target
            return target

    def run_config_server_id(self) -> str | None:
        """The one OpenEnv server the run config's tools reach, or None if they
        reach none. Raises `_CaseFailure` when they reach more than one."""
        reach = self._run_config_reach
        if isinstance(reach, OpenEnvReachError):
            raise _CaseFailure("openenv_reach", reach.message) from reach
        return reach

    @functools.cached_property
    def _run_config_reach(self) -> str | OpenEnvReachError | None:
        tools_config = self._run_config.tools_config
        tool_ids = list(tools_config.tools) if tools_config is not None else []
        project = self._task.parent_project() if tool_ids else None
        if project is None:
            return None
        try:
            return single_openenv_server_id(project, tool_ids)
        except OpenEnvReachError as e:
            return e

    async def _load(self, openenv_server_id: str) -> _OpenEnvTarget:
        project = self._task.parent_project()
        server = (
            OpenEnvServer.from_id_and_parent_path(openenv_server_id, project.path)
            if project is not None and project.path is not None
            else None
        )
        if server is None:
            raise _CaseFailure(
                "openenv_server_not_found",
                f"OpenEnv server {openenv_server_id} wasn't found in the task's project.",
            )
        await self.manager.refresh(server)
        tools = {tool.name: tool for tool in await self.manager.list_tools(server)}
        return _OpenEnvTarget(server=server, tools=tools)


@contextlib.asynccontextmanager
async def _case_episode(
    case: SyntheticUserCase, openenv_targets: _OpenEnvTargets
) -> AsyncIterator[EpisodeScope | None]:
    """The episode a case runs in, bound for the whole drive. A grounded case
    starts from its `openenv_reset`, which must name the server the run config's
    tools reach. Any other case starts on that server with no reset arguments:
    the adapter can't hold an unsaved run's session from one turn to the next.
    None when the case isn't grounded and the run config reaches no server."""
    run_config_server_id = openenv_targets.run_config_server_id()
    if case.openenv_reset is not None:
        openenv_server_id = _grounded_server_id(
            case.openenv_reset.openenv_server_id, run_config_server_id
        )
        reset_kwargs = case.openenv_reset.reset_kwargs
    elif run_config_server_id is None:
        yield None
        return
    else:
        openenv_server_id = run_config_server_id
        reset_kwargs = {}
    target = await openenv_targets.get(openenv_server_id)
    async with openenv_episode_scope(
        openenv_targets.manager,
        target.server,
        reset_kwargs,
        target.tools,
    ) as scope:
        yield scope


def _grounded_server_id(case_server_id: str, run_config_server_id: str | None) -> str:
    """The server a grounded case runs on. Fails the case when its OpenEnv server isn't
    the one the run config's tools reach: its episode would hold state the model's
    tools never touch."""
    if run_config_server_id is None:
        raise _CaseFailure(
            "openenv_server_mismatch",
            f"This case is grounded on OpenEnv server {case_server_id}, but the run "
            "config's tools don't reach an OpenEnv server.",
        )
    if case_server_id != run_config_server_id:
        raise _CaseFailure(
            "openenv_server_mismatch",
            f"This case is grounded on OpenEnv server {case_server_id}, but the run "
            f"config's tools reach OpenEnv server {run_config_server_id}.",
        )
    return case_server_id


# ───────────────────────── per-case orchestration ─────────────────────────


class _CaseFailure(Exception):
    """A terminal per-case failure — never retried.

    Deterministic input problems and provider errors the shared classifier
    calls permanent. `code` and `error_type` are surfaced on CaseFailedEvent.
    """

    def __init__(self, code: str, message: str, error_type: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        # Class name of the provider or unexpected exception behind this
        # failure; None on deterministic failures, whose `code` already names
        # them.
        self.error_type = error_type


def _failure_details(error: Exception) -> tuple[str, str, str | None]:
    """Map a case's terminal exception to CaseFailedEvent's code, message and
    error type."""
    if isinstance(error, _CaseFailure):
        return error.code, str(error), error.error_type
    # A RetryableError whose attempts ran out (or an unexpected
    # orchestration error surfaced by the job runner). The retryable wrapper
    # is always raised `from` the provider error it classified, so its cause
    # names the real failure; an error that carries no cause falls back to None.
    cause = error.__cause__
    error_type = (
        type(unwrap_kiln_run_error(cause)).__name__ if cause is not None else None
    )
    return "unexpected_error", str(error), error_type


@dataclass(frozen=True)
class _FailedCall:
    role: DriveRole
    input_chars: int | None


def _conversation_chars(trace: list[ChatCompletionMessageParam] | None) -> int:
    if not trace:
        return 0
    return len(json.dumps(trace, ensure_ascii=False, default=str))


def _failure_root(error: Exception) -> BaseException | None:
    """The provider or unexpected exception behind a case's terminal failure.
    Both `_CaseFailure` and `RetryableError` are raised `from` it; None when
    the failure had no underlying exception."""
    cause = error.__cause__
    return unwrap_kiln_run_error(cause) if cause is not None else None


async def _drive_one_case_and_emit(
    *,
    case_index: int,
    case: SyntheticUserCase,
    target_task: Task,
    target_run_config: KilnAgentRunConfigProperties,
    su_driver_config: SyntheticUserDriverConfig,
    turns: int,
    batch_tag: str,
    queue: asyncio.Queue[BatchEvent | None],
    save_ctx: SaveContext,
    skills: SkillsDict,
    task_run_config_id: str | None,
    failed_attempt_spend: dict[int, float],
    failed_calls: dict[int, _FailedCall],
    openenv_targets: _OpenEnvTargets,
    on_call: CallHook | None,
) -> None:
    """Run drive_case for one case (one ATTEMPT), emitting turn/completion
    events on `queue`.

    Failures RAISE instead of emitting: transient provider errors become
    RetryableError (the job runner re-runs the case), everything else
    becomes _CaseFailure, and case_failed is emitted once — by the runner's
    on_error observer, after the last attempt. A failed or cancelled
    attempt leaves nothing on disk. Its spend is still banked in
    `failed_attempt_spend`.
    """
    # Turns stay in memory until the drive ends. The chain is then saved in
    # one save_ctx block.
    driven_runs: dict[str, TaskRun] = {}
    saved_runs: list[TaskRun] = []
    # SU spend of THIS attempt, accumulated per turn via the hook —
    # drive_case's own total is lost when it raises mid-case.
    attempt_su_cost = 0.0
    failed_calls.pop(case_index, None)
    # Size of the input the next call is given. Calls alternate agent, then
    # synthetic user: an agent call reads the conversation so far plus the new
    # message, and the SU call after it reads the agent's returned trace.
    next_call_chars: int | None = None

    def _on_call(*, role: DriveRole, duration_ms: int, failed: bool) -> None:
        if failed:
            failed_calls[case_index] = _FailedCall(role, next_call_chars)
        if on_call is not None:
            on_call(role=role, duration_ms=duration_ms, failed=failed)

    try:
        # Malformed blob fails this case without affecting others. Parsing
        # happens here — the wire boundary — so the driver only ever sees
        # the typed persona.
        try:
            su_info = parse_synthetic_user_info(case.synthetic_user_info)
        except SyntheticUserInfoParseError as e:
            # Deterministic: retrying replays the same parse on the same bytes.
            raise _CaseFailure("bad_synthetic_user_info", str(e)) from e
        su_driver = SyntheticUserDriver(
            su_info, su_driver_config, grounded=case.judge_guidance is not None
        )

        adapter_invoker = _make_target_invoker(
            case=case,
            target_task=target_task,
            target_run_config=target_run_config,
            su_driver_config=su_driver_config,
            batch_tag=batch_tag,
            skills=skills,
            task_run_config_id=task_run_config_id,
        )

        async def _target_invoker(
            *,
            input: str,
            prior_trace: list[ChatCompletionMessageParam] | None,
            parent_task_run: TaskRun | None,
        ) -> TaskRun:
            nonlocal next_call_chars
            next_call_chars = _conversation_chars(prior_trace) + len(input)
            # Record each turn now: spend banking needs it if the SU reply fails.
            run = await adapter_invoker(
                input=input,
                prior_trace=prior_trace,
                parent_task_run=parent_task_run,
            )
            if run.id is not None:
                driven_runs[str(run.id)] = run
            next_call_chars = _conversation_chars(run.trace)
            return run

        turns_completed = 0

        async def _on_turn(
            *, run: TaskRun, su_message: str | None, su_cost: float
        ) -> None:
            nonlocal turns_completed, attempt_su_cost
            turns_completed += 1
            attempt_su_cost += su_cost
            await queue.put(
                TurnCompletedEvent(
                    case_index=case_index,
                    turn_index=turns_completed,
                    assistant_run_id=str(run.id) if run.id is not None else "",
                    su_next_message=su_message,
                    cumulative_cost=_cumulative_cost(run),
                    # Snapshot the cumulative trace so consumers see the
                    # conversation as of this turn.
                    trace=list(run.trace) if run.trace else [],
                )
            )

        # A hung provider call is bounded by the model client's per-request
        # timeout, and the drive terminates structurally (turn ceiling,
        # per-turn tool-call cap); the watchdog makes a pathologically slow
        # case visible in logs without killing a healthy run.
        async with (
            log_if_slow(f"synthetic_user runner: case {case_index}"),
            _case_episode(case, openenv_targets) as episode_scope,
        ):
            result = await drive_case(
                seed_prompt=case.seed_prompt,
                target_invoker=_target_invoker,
                su_driver=su_driver,
                turns=turns,
                on_turn=_on_turn,
                on_call=_on_call,
            )

        ended_by_su = result.ended_early(turns)
        if len(result.chain) == 1 and turns > 1:
            # Not enforced: killing a paid drive over a rule the prompt states
            # but cannot guarantee would cost more than it saves. Logged
            # because a one-turn conversation is a single-turn trace wearing a
            # multi-turn label, which is worth knowing about when reading
            # results back.
            logger.warning(
                "synthetic_user runner: case %d ended on its first turn — the "
                "synthetic user ended the conversation before the target had "
                "answered a second message",
                case_index,
            )

        # Tag the leaf so loaders can find it, then save the chain root first.
        leaf = result.chain[-1]
        _tag_leaf(leaf, batch_tag, ended_by_su=ended_by_su)
        ended: OpenEnvEpisode | None = None
        if episode_scope is not None:
            ended = episode_scope.ended
            if ended.final_state is None:
                # The session was gone before its state could be read. A judge
                # would grade the conversation without the end state, so the case
                # is driven again in a fresh episode.
                raise OpenEnvTransientError(
                    f"Episode {ended.episode_id} ended without a final state, so "
                    "the conversation was not saved"
                )
            leaf.openenv_episode = ended
        async with save_ctx():
            for run in result.chain:
                run.save_to_file()
                saved_runs.append(run)

        await queue.put(
            CaseCompletedEvent(
                case_index=case_index,
                chain_run_ids=[
                    str(r.id) if r.id is not None else "" for r in result.chain
                ],
                leaf_run_id=str(leaf.id) if leaf.id is not None else "",
                total_turns=len(result.chain),
                total_cost=_cumulative_cost(leaf) + result.su_total_cost,
                discarded_attempts_cost=failed_attempt_spend.get(case_index, 0.0),
                openenv_episode=ended,
            )
        )
    except _CaseFailure:
        # Raised before anything persisted (a bad blob, a missing OpenEnv server) — pass through.
        raise
    except asyncio.CancelledError:
        # Delete what the final write saved, shielded so the cancel can't
        # interrupt it. Then re-raise.
        _bank_attempt_spend(
            failed_attempt_spend, case_index, driven_runs, attempt_su_cost
        )
        await asyncio.shield(_delete_partial_chain(saved_runs, save_ctx))
        raise
    except Exception as e:
        # Log, delete what the final write saved, then classify: transient
        # errors retry, the rest fail the case.
        logger.exception(
            "synthetic_user runner: unexpected error in case %d", case_index
        )
        _bank_attempt_spend(
            failed_attempt_spend, case_index, driven_runs, attempt_su_cost
        )
        await _delete_partial_chain(saved_runs, save_ctx)
        # The adapter's KilnRunError message is genericized user-facing
        # text — unwrap so failure events name the real provider failure
        # instead of the generic wrapper text.
        cause = unwrap_kiln_run_error(e)
        if is_retryable_error(e) or is_transient_openenv_error(e):
            raise RetryableError(f"{type(cause).__name__}: {cause}") from e
        raise _CaseFailure(
            "unexpected_error",
            f"{type(cause).__name__}: {cause}",
            type(cause).__name__,
        ) from e


def _bank_attempt_spend(
    failed_attempt_spend: dict[int, float],
    case_index: int,
    driven_runs: dict[str, TaskRun],
    attempt_su_cost: float,
) -> None:
    """Bank a failed attempt's real spend before its chain is discarded.

    The deepest driven run's `cumulative_usage` holds the chain's target cost.
    The caller adds the SU cost.
    """
    target_cost = 0.0
    if driven_runs:
        target_cost = _cumulative_cost(next(reversed(driven_runs.values())))
    failed_attempt_spend[case_index] = (
        failed_attempt_spend.get(case_index, 0.0) + target_cost + attempt_su_cost
    )


async def _delete_partial_chain(
    saved_runs: list[TaskRun], save_ctx: SaveContext
) -> None:
    """Delete the runs a failed chain write already saved. Never raises.

    Runs no longer on disk are skipped: a save context that rolls back its
    failed write has already removed them.
    """
    on_disk = [run for run in saved_runs if run.path is not None and run.path.exists()]
    if not on_disk:
        return
    try:
        async with save_ctx():
            # Newest first: remove the dangling end of the chain before its
            # ancestors so an interrupted cleanup can't orphan a child run.
            for run in reversed(on_disk):
                run.delete()
    except Exception:
        logger.exception(
            "synthetic_user runner: failed to clean up a failed case's "
            "partial chain (%d runs)",
            len(on_disk),
        )


# ───────────────────────── target invoker construction ─────────────────────


def _make_target_invoker(
    *,
    case: SyntheticUserCase,
    target_task: Task,
    target_run_config: KilnAgentRunConfigProperties,
    su_driver_config: SyntheticUserDriverConfig,
    batch_tag: str,
    skills: SkillsDict,
    task_run_config_id: str | None,
) -> TargetInvoker:
    """Build a per-case TargetInvoker over the real adapter.

    The closure tracks `turn_index` so the root run carries the full SU
    attribution context in `input_source.properties` while subsequent
    runs carry only the slim `{batch_tag, turn_index}` — the case is
    recoverable by walking `parent_task_run_id` to the root.

    Concurrency: the returned closure is NOT safe to invoke concurrently.
    `nonlocal turn_index` is incremented per call; concurrent callers
    would race on the increment and the resulting `is_root` flag.
    `drive_case` calls it sequentially within a single case (the per-turn
    loop), which is the contract; cases are isolated by having their own
    closure with their own `turn_index`.
    """
    adapter = adapter_for_task(
        target_task,
        target_run_config,
        # task_run_config_id stamps each run's output source with the saved
        # config it came from, exactly as a manual run of that config would.
        # allow_saving=False: the caller saves the finished chain.
        base_adapter_config=AdapterConfig(
            allow_saving=False,
            skills=skills,
            task_run_config_id=task_run_config_id,
            # Each turn re-sends the conversation so far: cache it (Anthropic needs the hint).
            automatic_prompt_caching=True,
            # Every turn runs in the episode the runner binds for the whole
            # drive; the adapter must not open one per turn.
            open_openenv_session=False,
        ),
    )
    turn_index = 0

    async def _invoker(
        *,
        input: str,
        prior_trace: list[ChatCompletionMessageParam] | None,
        parent_task_run: TaskRun | None,
    ) -> TaskRun:
        nonlocal turn_index
        turn_index += 1
        input_source = _build_input_source(
            case=case,
            su_driver_config=su_driver_config,
            batch_tag=batch_tag,
            turn_index=turn_index,
            is_root=(turn_index == 1),
        )
        run = await adapter.invoke(
            input=input,
            input_source=input_source,
            prior_trace=prior_trace,
            parent_task_run=parent_task_run,
        )
        # The adapter clears an unsaved run's id. The next turn needs it as
        # its parent id.
        if run.id is None:
            run.id = generate_model_id()
        return run

    return _invoker


def _build_input_source(
    *,
    case: SyntheticUserCase,
    su_driver_config: SyntheticUserDriverConfig,
    batch_tag: str,
    turn_index: int,
    is_root: bool,
) -> DataSource:
    """Attribute the user-side input on this turn to the SU driver model.

    Root run carries the decomposed case context (persona / goal /
    behavior_guidance / seed_prompt). Subsequent runs carry only the slim
    batch_tag/turn_index pair — full context is recoverable by walking
    parent_task_run_id to the root.
    """
    props: dict[str, str | int | float] = {
        "model_name": su_driver_config.model_name,
        "model_provider": su_driver_config.model_provider_name.value,
        "adapter_name": _RUNNER_ADAPTER_NAME,
        "batch_tag": batch_tag,
        "turn_index": turn_index,
    }
    if is_root:
        # Parse is cheap (regex on a short string) and was already
        # validated when the SU driver was built — re-parsing here can't
        # surface a new error class.
        info = parse_synthetic_user_info(case.synthetic_user_info)
        props["persona"] = info.persona
        props["goal"] = info.goal
        if info.behavior_guidance:
            props["behavior_guidance"] = info.behavior_guidance
        props["seed_prompt"] = case.seed_prompt

    return DataSource(type=DataSourceType.synthetic, properties=props)


# ───────────────────────── small utilities ─────────────────────────


def _new_batch_tag() -> str:
    """12-char hex tag from uuid4 — short enough to read; long enough to
    avoid collisions across batches a user runs in the same session.
    """
    return uuid.uuid4().hex[:12]


def _cumulative_cost(run: TaskRun) -> float:
    """Read the rolled-up cost from a TaskRun, defaulting to 0 if usage is
    missing (defensive against fakes in unit tests that don't populate it).
    """
    usage = getattr(run, "cumulative_usage", None)
    if usage is None:
        return 0.0
    return float(getattr(usage, "cost", None) or 0.0)


def _tag_leaf(leaf: TaskRun, batch_tag: str, *, ended_by_su: bool) -> None:
    """Add the runner's discovery tags to the leaf TaskRun, in memory.

    `ended_by_su` says the synthetic user ended this conversation before the
    turn ceiling, which earns the leaf TAG_SU_ENDED_CONVERSATION. The caller
    decides — a short chain is the only evidence, and only the drive knows why
    it is short.
    """
    tags = set(leaf.tags or [])
    tags.add(_TAG_SU_CASE)
    tags.add(f"{_TAG_PREFIX_SU_BATCH}{batch_tag}")
    if ended_by_su:
        tags.add(TAG_SU_ENDED_CONVERSATION)
    leaf.tags = sorted(tags)

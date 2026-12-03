"""execute_plan_item — one BatchPlan item from planned to measured ItemOutcome
(docs/architecture.md section 4). One-crack and eval-freeze are visible in its shape:
the builder returns before results exist; the analyzer gets data and ids, never an
edit surface.

Three item types: `experiment` (build → measure → analyze), `eval_only`
(commission a NEW eval), and `measure_issue_baseline` (run an
EXISTING eval against the baseline to settle an `UNMEASURED:` issue). The last
is the only one that dispatches no agent at all: pure code, one eval run, one
memory PATCH.

Also home of the agent-dispatch retry ladder shared with the loop-level
dispatches (orchestrator): backoff 30s/60s/120s for wave items, plus one extra
5-min attempt for the singular load-bearing calls (batch_plan / promote_best /
report_writer). Only `failed_infra` retries, and never `parse_failure` — that
class already spent its one in-session repair inside the dispatcher and is
terminal.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from kiln_harness_tuner import input_transform, rag_lever, tie, unmeasured
from kiln_harness_tuner.analysis import (
    AnalysisError,
    MeasurementFailed,
    ModelPolicyRefused,
    SuccessVerdict,
    expand_targets,
    pairable_item_count,
    partial_measurement_error,
    reproduction_verdict,
    runs_cost,
    speed_rule_text,
    success_by_rule,
    success_by_speed_rule,
)
from kiln_harness_tuner.failure_notes import append_notes
from kiln_harness_tuner.generality import GeneralityCheck, check_generality
from kiln_harness_tuner.growth import GrowthCheck, check_growth
from kiln_harness_tuner.judge_copy import JudgeCopyCheck, check_judge_copies
from kiln_harness_tuner.kiln import KilnAPIError, KilnError
from kiln_harness_tuner.label_spread import load_setup, log_spreads, run_config_spreads
from kiln_harness_tuner.latency import latency_line, sample_inputs, split_inputs
from kiln_harness_tuner.levers import LeverVerdict
from kiln_harness_tuner.measure import (
    Candidate,
    Measured,
    MeasureSpec,
    arm_estimates,
    measure,
)
from kiln_harness_tuner.memory import (
    IssueWriteRefused,
    MemoryRecordNotFoundError,
    MemoryWriteRefused,
)
from kiln_harness_tuner.memory_schema import RecordKindError
from kiln_harness_tuner.objective import decisive, is_efficiency
from kiln_harness_tuner.owner_questions import policy_item_refused
from kiln_harness_tuner.predictions import grade_predictions
from kiln_harness_tuner.probes import rc_props, run_code_probe
from kiln_harness_tuner.provider_errors import ProviderQuotaError
from kiln_harness_tuner.reference_check import ReferenceCheck, check_references
from kiln_harness_tuner.schemas import (
    PROVIDER_LANE,
    SUBSCRIPTION_LANE,
    AgentResult,
    AnalysisBundle,
    AnalysisInput,
    BaselineRef,
    BatchItem,
    ErrorInfo,
    EvalBuildInput,
    EvalBuildReport,
    EvalOnlyItem,
    EvalTarget,
    ExperimentItem,
    ExternalDefect,
    FailureNote,
    FixWork,
    ItemOutcome,
    LabelSpread,
    LatencyComparison,
    MeasureIssueBaselineItem,
    MeasurementSummary,
    PredictionGrade,
    ProbeAnswer,
    ProbeInput,
    ProbeItem,
    ProbeResult,
    ProbeTrainInput,
    RcBuildInput,
    RcBuildResult,
    RemeasureItem,
    RepeatItem,
    RepeatResult,
    ResidualMiss,
    Usage,
    dump_or_none,
)
from kiln_harness_tuner.snapshots import snapshot_memory
from kiln_harness_tuner.status import item_kind
from kiln_harness_tuner.stop_rules import (
    default_stop_rules,
    merge_rules,
    noise_flip_rate,
)
from kiln_harness_tuner.sub_agents import (
    read_sub_agent_reach,
    sub_agent_tool_ids,
    tool_ids_of,
)
from kiln_harness_tuner.trainset import TrainSet
from kiln_harness_tuner.trainset import compute as compute_train_set

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from kiln_harness_tuner.orchestrator import Ctx, EventLog

T = TypeVar("T")

# Three retries, one per listed backoff (30s/60s/120s = 4 calls total);
# loop-level dispatches add one extra long-backoff attempt (5 min) — they are
# singular and load-bearing, no wave of siblings absorbs the loss.
ITEM_DISPATCH_BACKOFFS: tuple[float, ...] = (30.0, 60.0, 120.0)
LOOP_DISPATCH_BACKOFFS: tuple[float, ...] = (30.0, 60.0, 120.0, 300.0)
# The analyzer's content room never goes below this: a record whose carried
# lines fill the cap still gets a room for the table and `next:`, and the
# verdict clamp keeps the carried lines.
MIN_ANALYZER_ROOM = 1500
# The room when the record cannot be read before the dispatch: the cap less
# the most the code lines take on a typical record.
FALLBACK_ANALYZER_ROOM = 2500


def _sum_usage(a: Usage, b: Usage) -> Usage:
    return Usage(
        cost_usd=a.cost_usd + b.cost_usd,
        tokens=a.tokens + b.tokens,
        wall_secs=a.wall_secs + b.wall_secs,
    )


async def call_with_retries(
    fn: Callable[..., Awaitable[AgentResult[T]]],
    req: object,
    *,
    backoffs: tuple[float, ...],
    sleep: Callable[[float], Awaitable[None]],
    log: EventLog | None = None,
    source: str = "",
    item_id: str | None = None,
    terminal_errors: Collection[str] = ("parse_failure",),
) -> AgentResult[T]:
    """Retry ladder. The returned result's `usage` covers EVERY attempt
    — failed tries cost real money and must reach the spend accounting
    — and its `attempts` says how many there were; a copy keeps
    scripted/shared results unmutated.

    `attempts` is reported rather than left to callers to infer, because the
    ladder's terminal cases (a non-`failed_infra` status, and an error class in
    `terminal_errors`, `parse_failure` by default) return without retrying: a
    caller re-deriving "was this retried?" from `status` gets the second one
    wrong, and setup's fatal message did exactly that. The ladder owns its
    own arithmetic.

    With `log` set, each retry emits a `dispatch_retry` event before its
    backoff sleep (a ladder can sit silent
    for 30s–5min per rung — the audit trail and the UI must see it)."""
    total = Usage()
    attempts = 0

    async def attempt_once() -> AgentResult[T]:
        # The circuit breaker carries the spend of the session that hit the
        # wall; add every earlier rung's, so the exit books the whole ladder.
        nonlocal total, attempts
        attempts += 1
        try:
            result = await fn(req)
        except ProviderQuotaError as exc:
            exc.usage = _sum_usage(total, exc.usage or Usage())
            raise
        total = _sum_usage(total, result.usage)
        return result

    result = await attempt_once()
    for attempt, backoff in enumerate(backoffs, start=1):
        if result.status != "failed_infra":
            break
        if result.error and result.error.error_class in terminal_errors:
            # Terminal: `parse_failure` — the in-session repair already ran;
            # a caller can name more (a session on the run's clock that hit
            # its cap is not tried again).
            break
        if log is not None:
            log.event(
                "dispatch_retry",
                source=source,
                item_id=item_id,
                attempt=attempt,
                backoff_secs=backoff,
                error_class=result.error.error_class if result.error else "?",
            )
        await sleep(backoff)
        result = await attempt_once()
    # Always stamped, so `attempts` is meaningful on every laddered result —
    # not just the retried ones (a dispatcher's own result defaults to 1).
    return result.model_copy(update={"usage": total, "attempts": attempts})


def _error_of(result: AgentResult) -> ErrorInfo:
    """The infra error for a data-less result. Any `data is None` is treated as
    an infra outcome; a `failed_expected` envelope with null data carries no
    `error`, so the envelope's own prose becomes the detail."""
    if result.error is not None:
        return result.error
    return ErrorInfo(
        error_class="provider_error",
        detail=result.detail or "agent returned no data",
    )


def _outcome(
    item: BatchItem,
    status: str,
    *,
    rc_id: str | None = None,
    experiment_memory_id: str | None = None,
    result=None,
    infra_error: ErrorInfo | None = None,
    probe: ProbeResult | None = None,
    repeat: RepeatResult | None = None,
    speed: LatencyComparison | None = None,
    speed_verdict: str | None = None,
) -> ItemOutcome:
    return ItemOutcome(
        item=item,
        status=status,  # type: ignore[arg-type]
        rc_id=rc_id,
        experiment_memory_id=experiment_memory_id,
        result=result,
        infra_error=infra_error,
        probe=probe,
        repeat=repeat,
        speed=speed,
        speed_verdict=speed_verdict,
    )


async def _experiment_write(
    ctx: Ctx, item_id: str, write: str, pending: Awaitable[None]
) -> None:
    """One lifecycle write on the item's own experiment record.
    A REFUSED write (`MemoryWriteRefused`, e.g. `ExperimentStateError`: the
    record's state does not allow the move) is logged as
    `memory_write_failed`, and the item keeps its outcome. The refusal is
    deterministic and concerns one record. Before, it left the item, the
    wave cancelled every sibling (`fatal_cancel`) and the run ended. A
    transport error after its retries is still raised."""
    try:
        await pending
    except MemoryWriteRefused as exc:
        ctx.log.event(
            "memory_write_failed",
            write=write,
            what="the experiment record's state",
            item_id=item_id,
            error=repr(exc),
        )


async def _infra_outcome(
    ctx: Ctx,
    item: BatchItem,
    failed: AgentResult,
    exp_mem_id: str | None = None,
    rc_id: str | None = None,
) -> ItemOutcome:
    """Terminal failed_infra: code stamps the open experiment memory
    `— FAILED (infra: <class>)` at this moment — the startup janitor
    is for crash debris only, never a live run's cleanup."""
    error = _error_of(failed)
    if exp_mem_id is not None:
        await _experiment_write(
            ctx, item.id, "mark_failed", ctx.memory.mark_failed(exp_mem_id, error)
        )
    return _outcome(
        item,
        "failed_infra",
        rc_id=rc_id,
        experiment_memory_id=exp_mem_id,
        infra_error=error,
    )


def eval_build_issue(item: BatchItem) -> str | None:
    """The issue an item would dispatch the eval-build agent for — an
    `eval_only` item, or a fix with `needs_eval: true` — else None."""
    if isinstance(item, EvalOnlyItem):
        return item.issue_memory_id
    if (
        isinstance(item, ExperimentItem)
        and isinstance(item.work, FixWork)
        and item.work.needs_eval
    ):
        return item.work.issue_memory_id
    return None


def store_failure_notes(
    ctx: Ctx,
    notes: list[FailureNote],
    *,
    run_config_id: str,
    by: str,
    source: str,
    also_read: Collection[str] = (),
) -> int:
    """Store a reader's failure notes in the run folder
    (`kiln_harness_tuner.failure_notes`) and log one `failure_notes` event.
    The gateway joins them to the planner's failure cards. A note names
    the run config whose trace was read: `run_config_id`, or its own
    `run_config_id` when that is in `also_read` (the analyzer reads the
    parent's traces too); any other value falls back to `run_config_id`. A
    file that cannot be written loses the notes only: the item goes on."""
    if not notes:
        return 0
    allowed = {run_config_id, *also_read}
    notes = [
        n
        if n.run_config_id in allowed
        else n.model_copy(update={"run_config_id": run_config_id})
        for n in notes
    ]
    try:
        written = append_notes(
            ctx.run_dir, notes, run_config_id=run_config_id, by=by, source=source
        )
    except OSError as exc:
        ctx.log.event("failure_notes_unavailable", source=source, error=repr(exc)[:200])
        return 0
    kinds: dict[str, int] = {}
    for note in notes:
        kinds[note.kind] = kinds.get(note.kind, 0) + 1
    ctx.log.event(
        "failure_notes",
        source=source,
        by=by,
        run_config_id=run_config_id,
        notes=len(notes),
        written=written,
        kinds=dict(sorted(kinds.items())),
    )
    return written


def drop_eval_building_items(ctx: Ctx, items: list, wave: int) -> list:
    """The eval-building guard: eval building is experimental and off
    unless `--experimental-eval-building` turns it on. While it is off,
    every item that would reach `_run_eval_build` is dropped here, before
    any dispatch, with one `eval_item_dropped` event (and log line) each;
    the rest of the wave runs as planned. The planner is told the setting,
    so a dropped item is a planner error, not a normal outcome."""
    if ctx.eval_building:
        return list(items)
    kept = []
    for item in items:
        issue_id = eval_build_issue(item)
        if issue_id is None:
            kept.append(item)
            continue
        line = (
            f"dropped {item.id}: it builds a new eval for issue {issue_id},"
            " and eval building is off (experimental:"
            " --experimental-eval-building turns it on)"
        )
        ctx.log.event(
            "eval_item_dropped",
            wave=wave,
            item_id=item.id,
            item_kind=item_kind(item),
            issue_memory_id=issue_id,
            line=line,
        )
        logger.warning("%s", line)
        ctx.dropped_eval_lines.append(line)
    return kept


def _ids(ids: Collection[str]) -> str:
    return ", ".join(sorted(ids))


def _train_ids(ctx: Ctx) -> frozenset[str] | None:
    """The run's train item ids (`train_set.json`), or None when the run
    has no train set file."""
    path = ctx.train_set_path
    if path is None or not path.is_file():
        return None
    return TrainSet.load(path).ids


def _resolve_id(item_id: str, train_ids: frozenset[str]) -> tuple[str | None, str]:
    """One planned item id against the train ids: the full id, and why.

    A train id stays. An id that is the end of exactly one train id becomes
    that id: a planner can shorten the ids of a task whose ids share a long
    prefix. Any other id gives None."""
    if item_id in train_ids:
        return item_id, "train"
    ends = sorted(t for t in train_ids if item_id and t.endswith(item_id))
    if len(ends) == 1:
        return ends[0], "resolved"
    if ends:
        return None, f"it is the end of {len(ends)} train ids"
    return None, "it is not a train item id"


def resolve_item_ids(ctx: Ctx, items: list, wave: int) -> list:
    """Check the item ids that a fix arm names against the run's train set.

    The planner writes ids in `target_items` and `at_risk_items`. Code uses
    them as given: the targets lead the measurement queue and drive the
    `targets` stop rule, the defect guard matches them, and the prediction
    grade looks them up. An id that is not a train id matches nothing, and
    nothing says so. So, for each fix arm:

    - an id that is a train id stays;
    - an id that is the end of exactly one train id becomes that full id
      (one `item_ids` event, no line);
    - any other id is dropped, with one `item_ids` event and a warning line
      that names the item, the id and the reason.

    The plan is never refused for this. Runs before the defect guard, so a
    shortened id cannot pass the guard. With no train set file, the items
    are returned as they are."""
    train_ids = _train_ids(ctx)
    if train_ids is None:
        return list(items)
    out = []
    for item in items:
        if not (isinstance(item, ExperimentItem) and isinstance(item.work, FixWork)):
            out.append(item)
            continue
        work = item.work
        update: dict[str, list[str]] = {}
        for field_name in ("target_items", "at_risk_items"):
            ids: list[str] = getattr(work, field_name)
            kept: list[str] = []
            for item_id in ids:
                full, why = _resolve_id(item_id, train_ids)
                if full is not None and why == "resolved":
                    ctx.log.event(
                        "item_ids",
                        wave=wave,
                        item_id=item.id,
                        field=field_name,
                        action="resolved",
                        planned_id=item_id,
                        resolved_id=full,
                    )
                if full is None:
                    line = f"{item.id}: dropped {item_id!r} from {field_name}: {why}"
                    ctx.log.event(
                        "item_ids",
                        wave=wave,
                        item_id=item.id,
                        field=field_name,
                        action="dropped",
                        planned_id=item_id,
                        reason=why,
                        line=line,
                    )
                    logger.warning("%s", line)
                elif full not in kept:
                    kept.append(full)
            if kept != ids:
                update[field_name] = kept
        if update:
            item = item.model_copy(update={"work": work.model_copy(update=update)})
        out.append(item)
    return out


def apply_defect_guard(
    ctx: Ctx, items: list, wave: int, defects: list[ExternalDefect]
) -> list:
    """The defect guard: no experiment can fix a defect outside the harness
    (a broken tool, stale data, a quota), so no fix arm is spent on the
    train items that an open defect record blocks. For each fix arm:

    - the blocked items are removed from its `target_items`. The `targets`
      stop rule would end the arm NOT LANDED on an item that cannot pass;
    - an arm whose targets were all blocked is dropped;
    - an arm with no target, on an issue that a record with blocked items
      names, is dropped. The planner plans that issue again only with
      target items that no record blocks.

    Each action is one `defect_guard` event and one line. Every later
    planner reads the lines (`BatchPlanInput.defect_guard_lines`). A merge,
    a probe, a measurement and a screening candidate are left as they are.
    The blocked items stay in every measurement: the guard changes what an
    arm targets, never what is measured."""
    blocked: dict[str, list[str]] = {}
    issues: dict[str, list[str]] = {}
    for defect in defects:
        for item_id in defect.blocked_item_ids:
            blocked.setdefault(item_id, []).append(defect.memory_id)
        if defect.blocked_item_ids:
            for issue_id in defect.issue_ids:
                issues.setdefault(issue_id, []).append(defect.memory_id)
    if not blocked:
        return list(items)
    kept = []
    for item in items:
        if not (isinstance(item, ExperimentItem) and isinstance(item.work, FixWork)):
            kept.append(item)
            continue
        work = item.work
        hit = [t for t in work.target_items if t in blocked]
        left = [t for t in work.target_items if t not in blocked]
        if hit:
            defect_ids = sorted({d for t in hit for d in blocked[t]})
            if left:
                action = "targets_removed"
                line = (
                    f"{item.id}: removed the target item(s) {_ids(hit)}: the"
                    f" defect record(s) {_ids(defect_ids)} say that no harness"
                    " change can make them pass"
                )
                kept.append(
                    item.model_copy(
                        update={"work": work.model_copy(update={"target_items": left})}
                    )
                )
            else:
                action = "dropped"
                line = (
                    f"dropped {item.id}: the defect record(s) {_ids(defect_ids)}"
                    f" block every target item ({_ids(hit)}), so no harness"
                    " change can make them pass"
                )
        elif not work.target_items and work.issue_memory_id in issues:
            defect_ids = sorted(set(issues[work.issue_memory_id]))
            action = "dropped"
            line = (
                f"dropped {item.id}: the defect record(s) {_ids(defect_ids)} name"
                f" issue {work.issue_memory_id}, and the item names no target"
                " item. Plan a fix on this issue only with target items that no"
                " defect record blocks"
            )
        else:
            kept.append(item)
            continue
        ctx.log.event(
            "defect_guard",
            wave=wave,
            item_id=item.id,
            action=action,
            issue_memory_id=work.issue_memory_id,
            item_ids=sorted(hit),
            defect_ids=defect_ids,
            line=line,
        )
        logger.warning("%s", line)
        ctx.defect_guard_lines.append(line)
    return kept


async def _run_eval_build(
    ctx: Ctx, item_id: str, issue_memory_id: str, baseline: BaselineRef
) -> AgentResult:
    if not ctx.eval_building:
        # The boundary refuses too, whatever path brought the item here: the
        # wave runner drops these items, but `execute_plan_item` is public.
        detail = (
            f"eval building is off: {item_id} was not dispatched"
            " (--experimental-eval-building turns it on)"
        )
        logger.error("%s", detail)
        return AgentResult[EvalBuildReport](
            status="failed_infra",
            error=ErrorInfo(error_class="provider_error", detail=detail),
        )
    # The eval-build boundary — issue id + baseline ONLY
    # (hypothesis/technique never cross; the eval measures the issue, not the
    # planned fix).
    _set_state(ctx, item_id, "building_eval")
    rep = await call_with_retries(
        ctx.dispatch.eval_build,
        EvalBuildInput(issue_memory_id=issue_memory_id, baseline=baseline),
        backoffs=ITEM_DISPATCH_BACKOFFS,
        sleep=ctx.sleep,
        log=ctx.log,
        source="eval_build",
        item_id=item_id,
    )
    ctx.log.event(
        "spend",
        item_id=item_id,
        source="eval_build",
        lane=SUBSCRIPTION_LANE,
        tokens=rep.usage.tokens,
    )
    return rep


async def execute_plan_item(
    ctx: Ctx,
    item: BatchItem,
    baseline: BaselineRef,
    baseline_lineage: list[str],
    wave: int,
) -> ItemOutcome:
    """Instrumentation wrapper: every path lands exactly one
    `item_outcome` event (the UI's "replace running status with finding")."""
    outcome = await _execute_plan_item(ctx, item, baseline, baseline_lineage, wave)
    # What the reference check found on the run config this
    # item ended with (`kiln_harness_tuner.reference_check`), for the report.
    outcome.reference_findings = ctx.reference_findings.pop(item.id, [])
    ctx.log.event("item_outcome", item_id=item.id, outcome=outcome)
    return outcome


def _measurement_error(exc: MeasurementFailed | AnalysisError) -> ErrorInfo:
    """`MeasurementFailed` already carries a classified `ErrorInfo`; the
    analysis-error family is a data-shape condition, and `ErrorClass` has no
    literal for that — `provider_error` is the same nearest fit
    `compare_rows` uses for its holes."""
    if isinstance(exc, MeasurementFailed):
        return exc.error
    return ErrorInfo(error_class="provider_error", detail=str(exc))


async def _measure_issue_baseline(
    ctx: Ctx, item: MeasureIssueBaselineItem, baseline: BaselineRef
) -> ItemOutcome:
    """Settle an `UNMEASURED:` issue against the current baseline
    — **pure code, no agent dispatch**: run the issue's EXISTING eval on
    the train split, apply the any-headroom rule, PATCH the issue.

    Cheap by construction: this reuses `ensure_measured`, and an (eval,
    config, rc, train) pair the loop already measured re-scores nothing
    server-side (measured once, read forever) — so the routine case is
    one eval-job round trip and one memory write, with no builder, no
    analyzer and no new run config.

    Failure policy: an eval-shape or measurement
    error fails THIS ITEM `failed_infra` and leaves the issue record
    untouched — its state stays `UNMEASURED:` and a later wave can retry for
    free. `AnalysisError` covers the shape family (an all-informational eval
    raising `TargetExpansionError` is the named case, a missing default
    eval config, an unmappable score type, and — narrowly, unlike the
    experiment lane — a missing direction flag: this item writes one line and
    is re-runnable, so failing it beats killing a wave, and `failed_infra`
    carries the error's own detail, never silence). A `KilnAPIError` is NOT
    caught: a 422 from a missing train/val split is the no-degradation
    rule and stays fatal, exactly as in the experiment lane.

    **An incomplete measurement is one of those eval errors.** The experiment
    lane may ship a partial side because a partial side is still *evidence*
    the analyzer weighs beside its coverage fields; this lane writes TERMINAL
    issue state from it, so a job that ended with errored items is refused
    outright. Otherwise a split where 21 of 24 items failed would settle the
    issue `WONT_FIX:` off the 3 that happened to pass, and the summary line
    (`n=3`) would read like a small eval rather than a broken run."""
    _set_state(ctx, item.id, "measuring")
    try:
        eval_def = await ctx.analyzer.fetch_eval(item.eval_id)
        eval_config_id = ctx.analyzer.default_eval_config_id(eval_def)
        # `model_construct`: the item is already schema-validated, and a
        # plain `EvalTarget(...)` would raise `pydantic.ValidationError` for
        # an unvalidated `scores=[]` — neither AnalysisError nor
        # MeasurementFailed, so it would escape this `try` and kill the run
        # through the wave gather. Constructing without validation lets
        # `expand_targets`' documented guard be the one that fires.
        specs = expand_targets(
            eval_def,
            EvalTarget.model_construct(eval_id=item.eval_id, scores=item.scores),
        )
        runs, health = await ctx.analyzer.ensure_measured(
            item.eval_id, eval_config_id, baseline.rc_id, "train"
        )
    except (MeasurementFailed, AnalysisError) as exc:
        return _outcome(item, "failed_infra", infra_error=_measurement_error(exc))
    # Logged the moment the measurement lands, before any verdict can fail:
    # a job that ran cost real money whatever happens next (items.py's rule).
    ctx.log.event(
        "spend",
        item_id=item.id,
        source="eval_jobs",
        lane=PROVIDER_LANE,
        cost_usd=ctx.analyzer.fresh_runs_cost(runs),
        evidence_cost_usd=runs_cost(runs),
    )
    if not health.clean:
        return _outcome(
            item,
            "failed_infra",
            infra_error=partial_measurement_error(
                item.eval_id, baseline.rc_id, "train", health
            ),
        )
    try:
        # `n_expected` is the job's own view of the split size — the last
        # denominator that would otherwise be taken on faith.
        verdict = reproduction_verdict(runs, specs, n_expected=health.n_expected)
    except (MeasurementFailed, AnalysisError) as exc:
        return _outcome(item, "failed_infra", infra_error=_measurement_error(exc))
    try:
        await ctx.memory.record_baseline_measurement(
            item.issue_memory_id,
            reproduced=verdict.reproduced,
            rc_id=baseline.rc_id,
            summary=verdict.summary,
            # The writer's own preconditions: refuses when the issue is bound
            # to a DIFFERENT eval, and when it is already closed. Both ids
            # arrive from the planner independently.
            expected_eval_id=item.eval_id,
        )
    except (IssueWriteRefused, MemoryRecordNotFoundError, RecordKindError) as exc:
        # Planner-supplied-id faults, all of which leave every record
        # untouched — the item fails, the wave lives. `MemoryRecordNotFound`
        # is `_get`'s not-found specifically, NOT any `KeyError` from deeper
        # in the write: a real bug in `_patch`/`_append_content` must not be
        # laundered into a "bad id" report.
        return _outcome(
            item,
            "failed_infra",
            infra_error=ErrorInfo(error_class="provider_error", detail=str(exc)),
        )
    # The completed row cannot carry the verdict (result=None
    # and BOTH verdicts end `completed`), so the wave log gets it here — the
    # audit trail answers "did it reproduce?" without opening memory. Emitted
    # AFTER the write, so it only ever describes state that actually landed.
    ctx.log.event(
        "item_detail",
        item_id=item.id,
        detail=f"{'reproduced' if verdict.reproduced else 'not reproduced'}"
        f" on baseline {baseline.rc_id} ({verdict.summary})",
    )
    # As for a successful eval_only item: result=None, so
    # it is never a promotion candidate and never enters maybe_promote.
    return _outcome(item, "completed")


async def _remeasure(ctx: Ctx, item: RemeasureItem) -> ItemOutcome:
    """Complete an EXISTING rc's measurement on `item.eval_ids`
    — **pure code, no agent dispatch**. Kiln's
    item-grained cache means each `ensure_measured` re-drives only the items
    that never stored a row, so a rate-limit-wiped measurement gets finished
    without a duplicate rc build. Coverage lands in the wave log per eval
    (`item_detail`); a fill that still stores nothing fails the item
    `failed_infra` and a later wave can retry. A 4xx (e.g. the 422 missing-
    split answer) propagates unchanged — hard, never a hole."""
    _set_state(ctx, item.id, "measuring")
    for eval_id in item.eval_ids:
        try:
            eval_def = await ctx.analyzer.fetch_eval(eval_id)
            eval_config_id = ctx.analyzer.default_eval_config_id(eval_def)
            runs, health = await ctx.analyzer.ensure_measured(
                eval_id, eval_config_id, item.rc_id, item.split
            )
        except (MeasurementFailed, AnalysisError) as exc:
            return _outcome(
                item,
                "failed_infra",
                rc_id=item.rc_id,
                infra_error=_measurement_error(exc),
            )
        ctx.log.event(
            "spend",
            item_id=item.id,
            source="eval_jobs",
            lane=PROVIDER_LANE,
            cost_usd=ctx.analyzer.fresh_runs_cost(runs),
            evidence_cost_usd=runs_cost(runs),
        )
        stored = pairable_item_count(runs)
        total = max(health.n_expected or 0, stored)
        detail = f"{eval_id}: {stored}/{total} stored"
        if not health.clean:
            detail += f", {len(health.missing_item_ids)} still dark"
        ctx.log.event("item_detail", item_id=item.id, detail=detail)
    # Result=None, like the other pure-code items: never a promotion
    # candidate, never enters maybe_promote.
    return _outcome(item, "completed", rc_id=item.rc_id)


async def _repeat(
    ctx: Ctx, item: RepeatItem, baseline: BaselineRef, wave: int
) -> ItemOutcome:
    """Measure an EXISTING rc again on train items it has stored rows for
    (`kiln_harness_tuner.repeats`) — **pure code, no agent dispatch**. The
    measurement runs on a clone, so each sampled item is driven and judged
    again. `completed` with result=None: evidence about noise, never an
    arm, never a promotion candidate. An estimate that does not fit the
    budget ends the item `capped`, with nothing spent. An item that code
    refuses (the rc is unknown, is itself a clone, is outside the model
    policy, or has no stored train row) or whose jobs store nothing ends
    `failed_infra` with the reason."""
    # Imported here: `repeats` reads `detectability`, which reads `setup`,
    # which reads this module.
    from kiln_harness_tuner.repeats import repeat_line, run_repeat

    _set_state(ctx, item.id, "measuring")
    result = await run_repeat(ctx, item, baseline.rc_id, wave)
    if result.skipped is not None and result.over_budget:
        status = "capped"
    elif result.skipped is not None or not result.rows:
        status = "failed_infra"
    else:
        status = "completed"
    detail = result.skipped or "; ".join(repeat_line(row) for row in result.rows)
    if status == "failed_infra" and result.skipped is None:
        detail = "; ".join(result.notes) or "the repeat stored no row"
    ctx.log.event("item_detail", item_id=item.id, detail=detail[:600])
    return _outcome(
        item,
        status,
        rc_id=item.rc_id,
        repeat=result,
        infra_error=(
            ErrorInfo(error_class="provider_error", detail=f"repeat: {detail}"[:600])
            if status == "failed_infra"
            else None
        ),
    )


async def _clone_refusal(ctx: Ctx, item: ExperimentItem) -> str | None:
    """Why an experiment may not run, when it names a clone or a fork that
    code made to measure or to probe (`repeats.clone_refusal`) as its
    parent or as the run config to measure again. None otherwise."""
    from kiln_harness_tuner.repeats import clone_refusal

    work = item.work
    named = [
        getattr(work, "parent_rc_id", None),
        getattr(work, "existing_rc_id", None),
    ]
    for rc_id in dict.fromkeys(r for r in named if r):
        refusal = await clone_refusal(ctx, rc_id)
        if refusal is not None:
            return refusal
    return None


async def _probe(ctx: Ctx, item: ProbeItem, baseline: BaselineRef) -> ItemOutcome:
    """A viability probe: one `claude -p` session answers one
    yes/no question about a mechanism by forking an ephemeral run config and
    reading a few train traces. No judge, no measurement, no experiment
    record. CODE writes the answer to memory as a `probe`-tagged lesson so
    the next planner finds it, and the wave log carries it for the UIs.

    An agent that could not run the probe (`failed_expected`) still ends the
    item `completed` with answer `unclear` and the agent's reason as the
    evidence — an unanswered probe is information the planner needs, not an
    infra retry. Only a dispatcher failure is `failed_infra`."""
    from kiln_harness_tuner.repeats import clone_refusal

    _set_state(ctx, item.id, "probing")
    if (
        item.parent_rc_id
        and (made := await clone_refusal(ctx, item.parent_rc_id)) is not None
    ):
        # Answered like any probe that cannot run: `unclear`, with the reason.
        result = ProbeResult(answer="unclear", evidence=made)
        ctx.log.event("item_probe", item_id=item.id, probe=result.model_dump())
        ctx.log.event("item_detail", item_id=item.id, detail=f"probe → UNCLEAR: {made}")
        return _outcome(item, "completed", probe=result)
    await snapshot_memory(ctx, f"{item.id}-probe-before")
    if item.check is not None:
        # A CODE probe: no agent — fork, drive,
        # count (`kiln_harness_tuner.probes`). Provider-lane spend: the drives are Kiln
        # runs.
        result, cost = await run_code_probe(ctx, item, baseline)
        ctx.log.event(
            "spend",
            item_id=item.id,
            source="probe",
            lane=PROVIDER_LANE,
            cost_usd=cost,
            evidence_cost_usd=cost,
        )
    else:
        rep = await call_with_retries(
            ctx.dispatch.probe,
            ProbeInput(
                item=item, baseline=baseline, train_inputs=probe_train_inputs(ctx)
            ),
            backoffs=ITEM_DISPATCH_BACKOFFS,
            sleep=ctx.sleep,
            log=ctx.log,
            source="probe",
            item_id=item.id,
        )
        ctx.log.event(
            "spend",
            item_id=item.id,
            source="probe",
            lane=SUBSCRIPTION_LANE,
            tokens=rep.usage.tokens,
        )
        if rep.data is None:
            if rep.status != "failed_expected":
                return _outcome(item, "failed_infra", infra_error=_error_of(rep))
            result = ProbeResult(
                answer="unclear",
                evidence=rep.detail or "the probe agent could not run the probe",
            )
        else:
            # A probe answers a mechanism question only: its
            # fork is never timed — speed is measured by the engine, on a
            # screening candidate or an arm, never read off a probe.
            result = rep.data
    await snapshot_memory(ctx, f"{item.id}-probe-after")
    ctx.log.event("item_probe", item_id=item.id, probe=result.model_dump())
    ctx.probe_answers.append(
        ProbeAnswer(
            item_id=item.id,
            question=item.question,
            answer=result.answer,
            evidence=result.evidence[:600],
            for_idea=item.for_idea,
        )
    )
    ctx.log.event(
        "item_detail",
        item_id=item.id,
        detail=f"probe → {result.answer.upper()}: {result.evidence[:160]}",
    )
    try:
        await ctx.memory.record_probe(item, result)
    except Exception as exc:  # the answer is in the wave log; memory is best-effort
        ctx.log.event(
            "memory_write_failed",
            write="probe",
            what="the probe's answer as a lesson",
            item_id=item.id,
            error=repr(exc),
        )
    return _outcome(item, "completed", probe=result)


# How many train items a probe agent is handed to choose its drives from.
PROBE_TRAIN_INPUTS = 12


def probe_train_inputs(ctx: Ctx) -> list[ProbeTrainInput]:
    """Train items for the probe agent, read from disk by CODE:
    the agents read no project file, and no item outside train reaches them.
    A fixed sample across the active evals' train splits."""
    try:
        if ctx.shared_tuner_roles:
            train = compute_train_set(Path(ctx.target.project_path), ctx.target.task_id)
            samples: dict[str, ProbeTrainInput] = {}
            for eval_id, item_ids in sorted(train.per_eval.items()):
                for item_id in item_ids & train.eval_inputs:
                    samples.setdefault(
                        item_id, ProbeTrainInput(id=item_id, eval_id=eval_id)
                    )
            return sample_inputs(list(samples.values()), PROBE_TRAIN_INPUTS)
        inputs = split_inputs(ctx.target.project_path, ctx.target.task_id, "train")
    except Exception as exc:  # the probe then says it had nothing to drive
        ctx.log.event("probe_inputs_unavailable", error=repr(exc))
        return []
    return [
        ProbeTrainInput(
            id=i.id, structured_input=i.structured, plaintext_input=i.plaintext
        )
        for i in sample_inputs(inputs, PROBE_TRAIN_INPUTS)
    ]


# Run-config properties whose change makes an arm a MODEL-LEVEL swap: its
# lever is checked on timing drives, and the residual block does not gate it
# (a swap moves every item a little, not the parent's failures).
SWAP_KEYS = (
    "model_name",
    "model_provider_name",
    "thinking_level",
    "temperature",
    "top_p",
    "structured_output_mode",
)


async def _is_model_swap(ctx: Ctx, parent_rc_id: str, rc_id: str) -> bool:
    """Does the arm change the model, the provider or a sampling parameter
    against its parent? A config that cannot be read cannot be compared: it
    is logged and treated as no swap (the full measurement still runs)."""
    try:
        parent = await rc_props(ctx, parent_rc_id)
        child = await rc_props(ctx, rc_id)
    except Exception as exc:
        ctx.log.event("swap_check_unavailable", rc_id=rc_id, error=repr(exc)[:200])
        return False
    return any(parent.get(k) != child.get(k) for k in SWAP_KEYS)


# What an arm's record says when it has no timing drives and its run
# config, or its parent's, attaches a sub-agent. The latency of a run never
# holds a sub-agent's time, and its cost holds a sub-agent's only when Kiln
# wrote that usage in the run (`kiln_harness_tuner.sub_agents`).
SUB_AGENT_NOT_MEASURED_NOTE = (
    unmeasured.SUB_AGENT.line.replace("{", "{{").replace("}", "}}")
    + ": a run config of this comparison attaches the sub-agent tool(s)"
    " {tools}. A row has a cost only when each of its runs holds the usage"
    " of each sub-agent call: with no cost on a row, the cost is not"
    " measured either"
)


async def _sub_agent_tools(ctx: Ctx, rc_id: str) -> tuple[str, ...]:
    """The `kiln_task::` tool ids the run config attaches. A config that
    cannot be read reads as none, and is logged."""
    try:
        return tuple(dict.fromkeys(sub_agent_tool_ids(await rc_props(ctx, rc_id))))
    except Exception as exc:
        ctx.log.event("sub_agent_check_unavailable", rc_id=rc_id, error=repr(exc)[:200])
        return ()


async def adds_sub_agent(ctx: Ctx, parent_rc_id: str, rc_id: str) -> bool:
    """Can the arm call a sub-agent that its parent cannot: a new
    `kiln_task::` tool, or a new code tool whose allowlist reaches one
    (`sub_agents.read_sub_agent_reach`)? A run config whose tools cannot be
    read counts as yes when the arm adds a tool: the rule then fails
    closed."""
    try:
        parent_props = await rc_props(ctx, parent_rc_id)
        child_props = await rc_props(ctx, rc_id)
        parent = await read_sub_agent_reach(
            ctx.kiln.call, ctx.target.project_id, parent_props
        )
        child = await read_sub_agent_reach(
            ctx.kiln.call, ctx.target.project_id, child_props
        )
    except Exception as exc:
        ctx.log.event("sub_agent_check_unavailable", rc_id=rc_id, error=repr(exc)[:200])
        return True
    if not child.known:
        return bool(set(tool_ids_of(child_props)) - set(tool_ids_of(parent_props)))
    return bool(child.names - parent.names) or bool(
        set(child.direct.values()) - set(parent.direct.values())
    )


async def _changes_sub_agents(ctx: Ctx, parent_rc_id: str, rc_id: str) -> bool:
    """Does the arm attach, drop or replace a sub-agent against its parent?
    Such an arm gets timing drives under every objective: the lever check
    reads their traces for a call of the new tool, before any judge is
    paid for, and the usage of the sub-agent's own runs is read from them
    for information."""
    parent = await _sub_agent_tools(ctx, parent_rc_id)
    child = await _sub_agent_tools(ctx, rc_id)
    return set(parent) != set(child)


def _set_state(ctx: Ctx, item_id: str, state: str) -> None:
    """One `item_state` event."""
    ctx.log.event("item_state", item_id=item_id, state=state)


async def _link_eval(
    ctx: Ctx, item: BatchItem, issue_id: str, rep: EvalBuildReport
) -> ItemOutcome | None:
    """The eval link after a reproduced eval build. The issue id is the
    planner's, so the same planner-supplied-id faults as
    `_measure_issue_baseline` (not found, wrong kind, terminal state) end
    the ITEM as `failed_infra` — never the wave. None when the link landed."""
    try:
        await ctx.memory.link_eval(issue_id, rep)
    except (IssueWriteRefused, MemoryRecordNotFoundError, RecordKindError) as exc:
        return _outcome(
            item,
            "failed_infra",
            infra_error=ErrorInfo(error_class="provider_error", detail=str(exc)),
        )
    return None


async def _mark_not_reproduced(
    ctx: Ctx, item: BatchItem, issue_id: str, rep: AgentResult
) -> ItemOutcome:
    """The eval-build agent could not reproduce the issue on the baseline:
    record it and stop. A CLOSED issue is refused instead — the same
    `ISSUE_TERMINAL_STATES` doctrine `measure_issue_baseline` enforces, at
    the loop's other `WONT_FIX:` writer. Enforcing it at one of two writers
    and not the other is worse than either extreme: the planner supplies the
    issue id at both, and `mark_wont_fix` would relabel a landed `FIXED:` as
    a decision and lose the citing rc.

    Both call sites sit BEFORE `open_experiment`, so the refusal is a plain
    `failed_infra` with no experiment memory to stamp and nothing written."""
    # Both call sites reach here only through `if not rep.data.reproduced` —
    # data exists by construction; stated for the type checker.
    assert rep.data is not None
    try:
        await ctx.memory.mark_wont_fix(
            issue_id, rep.data.not_reproduced_reason or "not reproduced at eval build"
        )
    except (IssueWriteRefused, MemoryRecordNotFoundError, RecordKindError) as exc:
        return _outcome(
            item,
            "failed_infra",
            infra_error=ErrorInfo(error_class="provider_error", detail=str(exc)),
        )
    return _outcome(item, "skipped_not_reproduced")


async def _execute_plan_item(
    ctx: Ctx,
    item: BatchItem,
    baseline: BaselineRef,
    baseline_lineage: list[str],
    wave: int,
) -> ItemOutcome:
    if policy_item_refused(ctx, baseline.rc_id, item, wave):
        return _outcome(item, "abandoned")
    if isinstance(item, MeasureIssueBaselineItem):
        return await _measure_issue_baseline(ctx, item, baseline)

    if isinstance(item, RemeasureItem):
        return await _remeasure(ctx, item)

    if isinstance(item, RepeatItem):
        return await _repeat(ctx, item, baseline, wave)

    if isinstance(item, ProbeItem):
        return await _probe(ctx, item, baseline)

    if isinstance(item, EvalOnlyItem):
        rep = await _run_eval_build(ctx, item.id, item.issue_memory_id, baseline)
        if rep.data is None:
            return _outcome(item, "failed_infra", infra_error=_error_of(rep))
        if not rep.data.reproduced:
            return await _mark_not_reproduced(ctx, item, item.issue_memory_id, rep)
        if (
            refused := await _link_eval(ctx, item, item.issue_memory_id, rep.data)
        ) is not None:
            return refused
        # A successful eval_only item ends "completed" with result=None.
        return _outcome(item, "completed")

    # Before any session or spend, and before the experiment record opens:
    # a clone that code made to measure is never built on.
    if (refusal := await _clone_refusal(ctx, item)) is not None:
        ctx.log.event("item_detail", item_id=item.id, detail=refusal)
        return _outcome(
            item,
            "failed_infra",
            infra_error=ErrorInfo(error_class="provider_error", detail=refusal),
        )

    if isinstance(item.work, FixWork) and item.work.needs_eval:
        rep = await _run_eval_build(ctx, item.id, item.work.issue_memory_id, baseline)
        if rep.data is None:
            return _outcome(item, "failed_infra", infra_error=_error_of(rep))
        if not rep.data.reproduced:
            return await _mark_not_reproduced(ctx, item, item.work.issue_memory_id, rep)
        item.work.eval_id = rep.data.eval_id
        if (
            refused := await _link_eval(ctx, item, item.work.issue_memory_id, rep.data)
        ) is not None:
            return refused
        # An item that commissions its own eval must actually MEASURE it. A
        # planner might not list the new eval in evaluation_target, and the item
        # would produce no primary number because the eval did not exist at plan
        # time. So the commissioned eval always joins the target list.
        if not any(t.eval_id == rep.data.eval_id for t in item.evaluation_target):
            item.evaluation_target.append(EvalTarget(eval_id=rep.data.eval_id))

    exp_mem = await ctx.memory.open_experiment(item, wave, baseline)

    reused = getattr(item.work, "existing_rc_id", None)
    if not reused and _names_transform_lever(item) and await _task_is_multi_turn(ctx):
        # The lever does not apply to this task: no build session is paid
        # for. This comes after an item's own eval build (with
        # `--experimental-eval-building`): the record needs the eval's id,
        # and an item with no record is planned again. That eval measures
        # the issue, not the fix, so it stays linked to the issue.
        return await _transform_dead_end(
            ctx, item, exp_mem, input_transform.MULTI_TURN_REFUSAL, status="refused"
        )
    _set_state(ctx, item.id, "building_rc")
    if reused:
        # The run config already exists (a prior run built and
        # measured it and lost only the analysis when that run stopped) — no build
        # session, no build spend; the item measures and analyzes it.
        rc = AgentResult[RcBuildResult](
            status="ok",
            data=RcBuildResult(
                rc_id=reused, build_notes=f"reused existing run config {reused}"
            ),
            usage=Usage(),
        )
        ctx.log.event("item_detail", item_id=item.id, detail=f"reusing rc {reused}")
    else:
        rc = await _build_rc(ctx, item, RcBuildInput(item=item, baseline=baseline))
    if rc.data is None:
        if rc.status == "failed_expected":
            # The builder PROVED the lever is a product dead-end (for example,
            # an inert provider knob) — filing it failed_infra
            # ("retryable" per the skill taxonomy) invites a later wave to
            # retry a disproven lever. It gets its own terminal status and
            # its own memory stamp.
            reason = rc.detail or "builder reported a dead end"
            await _experiment_write(
                ctx, item.id, "mark_dead_end", ctx.memory.mark_dead_end(exp_mem, reason)
            )
            ctx.log.event("item_detail", item_id=item.id, detail=f"dead end: {reason}")
            return _outcome(item, "dead_end", experiment_memory_id=exp_mem)
        return await _infra_outcome(ctx, item, rc, exp_mem)
    await _record_build(ctx, item, exp_mem, rc.data)

    parent_rc_id = baseline.rc_id
    if isinstance(item.work, FixWork) and item.work.parent_rc_id:
        parent_rc_id = item.work.parent_rc_id
    refused = await _check_built_rc(ctx, item, exp_mem, parent_rc_id, rc.data.rc_id)
    if refused is not None:
        return refused
    # The RAG lever (`kiln_harness_tuner.rag_lever`): an arm that names it
    # must attach a RAG tool its parent does not, and no arm attaches a new
    # RAG tool whose documents hold an eval item. Code reads the two run
    # configs and the documents, before any review and any train spend.
    rag = await _check_rag(ctx, item, exp_mem, parent_rc_id, rc.data.rc_id)
    if isinstance(rag, ItemOutcome):
        return rag
    # The input transform lever (`kiln_harness_tuner.input_transform`): an
    # arm that names it must change the transform, and no arm changes it on
    # a multi-turn task. Code reads the two run configs, before any review.
    transform = await _check_transform(ctx, item, exp_mem, parent_rc_id, rc.data.rc_id)
    if isinstance(transform, ItemOutcome):
        return transform
    # What the build added is checked for train-set memorisation
    # BEFORE any train budget is spent on it (`kiln_harness_tuner.generality`), and
    # its whole text for eval text (`kiln_harness_tuner.judge_copy`),
    # and for names it does not attach
    # (`kiln_harness_tuner.reference_check`), and its size against its
    # parent's (`kiln_harness_tuner.growth`).
    reviewed = await _review_build(
        ctx, item, baseline, exp_mem, parent_rc_id, rc.data, reused=bool(reused)
    )
    if isinstance(reviewed, ItemOutcome):
        return reviewed
    rc_id = reviewed.rc_id
    if rc_id != rc.data.rc_id:
        # The one rebuild is a new run config: the same check on it.
        transform = await _check_transform(ctx, item, exp_mem, parent_rc_id, rc_id)
        if isinstance(transform, ItemOutcome):
            return transform
        rag = await _check_rag(ctx, item, exp_mem, parent_rc_id, rc_id)
        if isinstance(rag, ItemOutcome):
            return rag

    # A lever whose work a run's usage leaves out (`unmeasured`): RAG
    # (cost and latency) and a sub-agent (latency). Under speed or cost an
    # arm that adds or replaces one, and whose lever leaves out the
    # objective's metric, cannot win: it ends before any train spend.
    if is_efficiency(ctx.objective):
        left_out = [
            *([unmeasured.RAG] if rag is not None else []),
            *(
                [unmeasured.SUB_AGENT]
                if await adds_sub_agent(ctx, parent_rc_id, rc_id)
                else []
            ),
        ]
        ends = unmeasured.ends_arm(ctx.objective, left_out)
        if ends is not None:
            return await _not_measured_end(ctx, item, exp_mem, ends, rc_id=rc_id)
    # Promotion on a tie (`kiln_harness_tuner.tie`): the technique document
    # that the plan and the build named, read by code. An arm whose technique
    # says "Keep it." need not show a gain to reach the val gate.
    keep = _keep_arm(ctx, item, reviewed, reused=bool(reused))

    _set_state(ctx, item.id, "measuring")
    # One measurement path (`kiln_harness_tuner.measure`): the arm is
    # judged chunk by chunk on a queue drawn from its parent's stored train
    # results — the parent's failures and a few passes first, then the
    # rest — with the objective's stop rules after every chunk. A measurement
    # that completes IS the train measurement: the analysis below reads its stored rows.
    efficiency = is_efficiency(ctx.objective)
    measurement = await _measure_arm(
        ctx, item, rc_id, parent_rc_id, baseline, keep=keep is not None
    )
    # The plan's named items graded on the rows just judged, and the fix
    # check (`kiln_harness_tuner.predictions`): caution on the record, for
    # the analyzer and for the next planner. It changes no rule below.
    grade = _grade_arm(ctx, item, rc_id, measurement)
    stopped = await _stopped_arm(ctx, item, rc_id, exp_mem, measurement, grade)
    if stopped is not None:
        return stopped
    rag_line = None
    if rag is not None:
        # The arm attached a new RAG tool: is its search called? Read from
        # the train rows the measurement just stored, at no cost.
        applied = await _rag_applied(ctx, item, rc_id, rag)
        if applied.status == "not_applied":
            out = await _rag_dead_end(
                ctx, item, exp_mem, applied.reason, rc_id=rc_id, status="not_applied"
            )
            out.measurement = measurement_summary(measurement)
            return out
        rag_line = f"rag: {rag.line}; {applied.reason}"
        ctx.log.event(
            "rag",
            item_id=item.id,
            rc_id=rc_id,
            status=applied.status,
            line=f"rag {rc_id}: {applied.reason}",
        )
    transform_line = None
    if transform is not None:
        # The arm changed the transform: did it reach the calls? Read from
        # the train rows the measurement just stored, at no cost.
        applied = await _transform_applied(ctx, item, rc_id, parent_rc_id)
        # Only an arm of this lever ends on it. Another arm can change the
        # transform by accident (a copy with one more blank line): its own
        # lever is what the measurement is about, so its verdict is a note.
        if applied.status == "not_applied" and _names_transform_lever(item):
            out = await _transform_dead_end(
                ctx, item, exp_mem, applied.reason, rc_id=rc_id, status="not_applied"
            )
            out.measurement = measurement_summary(measurement)
            return out
        transform_line = f"input transform: {transform}; {applied.reason}"
        ctx.log.event(
            "input_transform",
            item_id=item.id,
            rc_id=rc_id,
            status=applied.status,
            line=f"input transform {rc_id}: {applied.reason}",
        )
        ctx.log.event(
            "item_detail", item_id=item.id, detail=f"input transform: {applied.reason}"
        )
    try:
        bundle = await ctx.analyzer.run_experiment_analysis(
            item,
            rc_id,
            baseline,
            baseline_lineage,
            progress=lambda detail: ctx.log.event(
                "item_detail", item_id=item.id, detail=detail
            ),
        )
    except AnalysisError as exc:
        # A data-shape condition on this item's own targets (an eval with no
        # comparable score, a missing default config) is this ITEM's
        # failure, not the run's: the gate skips such evals, and the train
        # side must not kill the wave for one.
        ctx.log.event("item_detail", item_id=item.id, detail=f"analysis failed: {exc}")
        error = _measurement_error(exc)
        await _experiment_write(
            ctx, item.id, "mark_failed", ctx.memory.mark_failed(exp_mem, error)
        )
        return _outcome(
            item,
            "failed_infra",
            rc_id=rc_id,
            experiment_memory_id=exp_mem,
            infra_error=error,
        )
    ctx.log.event(
        "spend",
        item_id=item.id,
        source="eval_jobs",
        lane=PROVIDER_LANE,
        cost_usd=bundle.spend_total_usd,
        evidence_cost_usd=bundle.evidence_spend_usd,
    )
    if measurement.latency is not None or measurement.cost is not None:
        bundle.latency = measurement.latency  # the engine's paired timing
        bundle.cost = measurement.cost
    bundle.label_spreads = await _label_spreads(ctx, item, rc_id, parent_rc_id, bundle)
    ctx.log.event(
        "arm_results",
        item_id=item.id,
        rc_id=rc_id,
        parent_rc_id=parent_rc_id,
        per_eval=[row.model_dump(mode="json") for row in bundle.per_eval],
        latency=dump_or_none(bundle.latency),
        cost=dump_or_none(bundle.cost),
        errors=[error.model_dump(mode="json") for error in bundle.errors],
        label_spreads=[row.model_dump(mode="json") for row in bundle.label_spreads],
    )

    if not bundle.per_eval and bundle.errors:
        # Total measurement hole: every targeted pair came back with zero rows —
        # there is nothing to analyze, and a paid analysis agent on an empty
        # table buys only "no verdict possible". The item
        # fails on the first hole's own error; partial bundles (some rows +
        # some holes) still ship to the analyzer under the holes doctrine.
        failed = AgentResult(status="failed_infra", data=None, error=bundle.errors[0])
        return await _infra_outcome(ctx, item, failed, exp_mem, rc_id=rc_id)

    # What is not measured for this arm, and why. A timed arm says it
    # itself (`Evidence.unmeasured`). An arm with no timing drives has, at
    # most, the passive numbers of stored eval runs, and those are withheld
    # when a run calls a sub-agent (`Analyzer`). The analyzer and the
    # record are told, so nobody reads a delegating arm as a cheap arm.
    measurement_notes = list(dict.fromkeys(measurement.evidence.unmeasured.values()))
    timed = measurement.latency is not None or measurement.cost is not None
    if not timed and not measurement_notes:
        sub_tools = dict.fromkeys(
            [
                *await _sub_agent_tools(ctx, rc_id),
                *await _sub_agent_tools(ctx, parent_rc_id),
            ]
        )
        if sub_tools:
            measurement_notes.append(
                SUB_AGENT_NOT_MEASURED_NOTE.format(tools=", ".join(sub_tools))
            )
    if rag is not None:
        # The joined rule (`unmeasured`), under quality: the arm adds or
        # replaces a RAG tool, so its cost and latency leave out each
        # search. The rows and the bundle carry no such number, as for a
        # sub-agent, and the record says why.
        bundle.latency = bundle.cost = None
        for row in bundle.per_eval:
            row.latency = row.cost = None
        measurement_notes.append(
            f"{unmeasured.RAG.line}: the arm adds or replaces a RAG tool"
        )

    # `successful` is the ticket into the val gate, and the code
    # rule is its floor — the analyzer keeps its interpretation and may veto,
    # never promote past the numbers (`successful` = analyzer AND rule). The
    # rule reads only the measured rows, so code applies it now: its
    # `verdict:` line is then in `code_lines` before the room is sized.
    from kiln_harness_tuner.orchestrator import (
        eval_weights,
    )  # the orchestrator imports us

    verdict = (
        success_by_speed_rule(
            bundle, ctx.coverage_floor, ctx.objective, await eval_weights(ctx)
        )
        if efficiency
        else success_by_rule(item, bundle, ctx.coverage_floor)
    )
    on_tie = False
    if keep is not None and not verdict.ok:
        # No gain on train is not a failure for this arm. It must not be
        # worse: the same test the val gate applies, on the train rows.
        tie_verdict = tie.train_verdict(
            item,
            bundle.per_eval,
            ctx.coverage_floor,
            await eval_weights(ctx),
            getattr(ctx, "train_noise", []),
        )
        ctx.log.event(
            "tie_train_rule",
            item_id=item.id,
            technique_id=keep.technique_id,
            gain_rule_reasons=verdict.reasons,
            rule_ok=tie_verdict.ok,
            reasons=tie_verdict.reasons,
        )
        # Tie wins: the arm is judged by "not worse", so a thin gain is not
        # "unverified" for it (`SuccessVerdict.unverified` stays None).
        if tie_verdict.ok:
            verdict, on_tie = tie_verdict, True
        else:
            # The arm was held to "not worse", not to a gain: its record
            # gives the reasons of that rule first.
            verdict = SuccessVerdict(
                False,
                [f"not worse on train: no — {r}" for r in tie_verdict.reasons]
                + [f"no gain either: {r}" for r in verdict.reasons],
            )

    # The code-composed lines on the record the planner reads. They are
    # known now, so the analyzer is told the room they leave it.
    code_lines = [f"measurement: {measurement.line}"]
    # Too few items differ for a win or a loss
    # (`kiln_harness_tuner.thin_evidence`). Dropped below when the analyzer
    # vetoes for a reason of its own: dropping a line only frees room.
    verdict_line = (
        f"verdict: {verdict.unverified}" if verdict.unverified is not None else None
    )
    if verdict_line is not None:
        code_lines.append(verdict_line)
    if transform_line is not None:
        code_lines.append(transform_line)
    if rag_line is not None:
        code_lines.append(rag_line)
    if bundle.latency is not None or bundle.cost is not None:
        code_lines += [
            latency_line("latency", bundle.latency),
            latency_line("cost", bundle.cost),
        ]
    else:
        code_lines += passive_lines(bundle)
    # The graded prediction and the fix check are code's lines too: they are
    # in the room that the analyzer is told, and the clamp keeps them.
    if grade is not None:
        code_lines += grade.lines
    # The notes on what is not measured are code's lines too: they are known
    # now, before the analysis, so they count in the analyzer's room.
    code_lines += measurement_notes
    try:
        room = await ctx.memory.analyzer_room(exp_mem, code_lines)
    except Exception:
        logger.warning(
            "item %s: could not read the record to size the analyzer's room",
            item.id,
            exc_info=True,
        )
        room = FALLBACK_ANALYZER_ROOM
    content_budget = max(room, MIN_ANALYZER_ROOM)

    _set_state(ctx, item.id, "analyzing")
    from kiln_harness_tuner.repeats import rows_for as repeat_rows_for

    await snapshot_memory(ctx, f"{item.id}-analysis-before")
    res = await call_with_retries(
        ctx.dispatch.analyze_experiment_results,
        AnalysisInput(
            parent_rc_id=parent_rc_id,
            item=item,
            rc_id=rc_id,
            bundle=bundle,
            experiment_memory_id=exp_mem,
            speed_rule=speed_rule_text(ctx.objective) if efficiency else None,
            tie_rule=(
                tie.tie_rule_text(keep.technique_id or "") if keep is not None else None
            ),
            reference_findings=list(ctx.reference_findings.get(item.id, [])),
            train_repeats=repeat_rows_for(
                list(ctx.train_repeats),
                {rc_id, parent_rc_id, baseline.rc_id},
                {row.eval_id for row in bundle.per_eval},
            ),
            prediction=grade,
            content_budget=content_budget,
            measurement_notes=measurement_notes,
        ),
        backoffs=ITEM_DISPATCH_BACKOFFS,
        sleep=ctx.sleep,
        log=ctx.log,
        source="analyze_experiment_results",
        item_id=item.id,
    )
    await snapshot_memory(ctx, f"{item.id}-analysis-after")
    ctx.log.event(
        "spend",
        item_id=item.id,
        source="analyze_experiment_results",
        lane=SUBSCRIPTION_LANE,
        tokens=res.usage.tokens,
    )
    if res.data is None:
        return await _infra_outcome(ctx, item, res, exp_mem, rc_id=rc_id)
    store_failure_notes(
        ctx,
        res.data.failure_notes,
        run_config_id=rc_id,
        by="analyze_experiment_results",
        source=item.id,
        also_read=[
            rc
            for rc in (
                getattr(item.work, "parent_rc_id", None),
                baseline.rc_id,
            )
            if rc
        ],
    )

    ctx.log.event(
        "success_rule",
        item_id=item.id,
        analyzer_successful=res.data.successful,
        rule_ok=verdict.ok,
        reasons=verdict.reasons,
        on_tie=on_tie,
        unverified=verdict.unverified,
    )
    # Too few items differ for a win or a loss
    # (`kiln_harness_tuner.thin_evidence`). Code owns this field: whatever the
    # analyzer returned in it is replaced. The record gets `— UNVERIFIED`,
    # not `— REFUTED`, and the reason on a `verdict:` line. An analyzer veto
    # for a reason of its own (a regression, holes, a dominated merge) stays
    # a refutation: only a veto with no reason, or a prediction miss, is
    # about the size of the gain.
    own_veto = not res.data.successful and res.data.veto_reason not in (
        None,
        "prediction_miss",
    )
    res.data.unverified_reason = None if own_veto else verdict.unverified
    if own_veto and verdict_line is not None:
        code_lines.remove(verdict_line)
    if res.data.successful and not verdict.ok:
        logger.warning(
            "item %s: analyzer said successful, code rule says no — %s",
            item.id,
            "; ".join(verdict.reasons),
        )
        res.data.successful = False
        res.data.findings = (
            res.data.findings.rstrip()
            + "\n\n[code rule] not successful: "
            + "; ".join(verdict.reasons)
        )
    elif (
        not res.data.successful
        and verdict.ok
        and res.data.veto_reason == "prediction_miss"
        and not efficiency
    ):
        # An analyzer can veto a real +3.3pp win because the item had predicted
        # +15pp on a baseline with 11.7pp of headroom. A prediction sets the
        # caution, never the verdict: when
        # the code floor passes and the only ground for the veto is the
        # missed magnitude, the arm stays successful and goes to the val
        # gate, which is the filter with more data. Any other veto reason
        # (dominated by its own ingredient, holes, a secondary regression)
        # still stands.
        logger.warning(
            "item %s: analyzer vetoed on a prediction miss; code rule passed —"
            " restoring successful (the miss stays in findings as caution)",
            item.id,
        )
        res.data.successful = True
        res.data.findings = res.data.findings.rstrip() + (
            "\n\n[code rule] successful: the arm's technique says 'Keep it.',"
            " and it is not worse on train; a missed prediction is caution,"
            " not a verdict."
            if on_tie
            else "\n\n[code rule] successful: the primary target improved and"
            " the code floor passed; the analyzer's veto was a prediction miss,"
            " which is caution, not a verdict. Read the magnitude against"
            " the row's headroom, not the item's prediction."
        )
        ctx.log.event("veto_overridden", item_id=item.id, veto_reason="prediction_miss")
    elif (
        not res.data.successful
        and verdict.ok
        and res.data.veto_reason is None
        and not efficiency
    ):
        # The analysis skill says that every veto of a passing rule carries
        # a `veto_reason`. A veto with no reason is not a judgment that code
        # can read: the arm stays successful and goes to the val gate. The
        # analyzer's findings stay, and one warning line names the arm.
        line = (
            f"{item.id}: the analyzer said not successful and gave no"
            " veto_reason, but the code rule passed — the arm stays successful"
            " and goes to the val gate"
        )
        logger.warning("%s", line)
        res.data.successful = True
        res.data.findings = res.data.findings.rstrip() + (
            "\n\n[code rule] successful: the code rule passed, and the"
            " analyzer's veto gave no veto_reason. A veto of a passing rule"
            " needs one; the findings above are caution, not a verdict."
        )
        ctx.log.event("veto_overridden", item_id=item.id, veto_reason=None, line=line)

    if (
        res.data.unverified_reason is not None
        and not res.data.findings.rstrip().endswith(res.data.unverified_reason)
    ):
        # The analyzer already said "not successful": the override above did
        # not run, so the reason is not in the findings yet.
        res.data.findings = (
            res.data.findings.rstrip() + "\n\n[code rule] " + res.data.unverified_reason
        )
    res.data.memory_content = (
        res.data.memory_content.rstrip() + "\n" + "\n".join(code_lines)
    )
    await _experiment_write(
        ctx,
        item.id,
        "record_verdict",
        ctx.memory.record_verdict(exp_mem, res.data, code_lines),
    )
    done = _outcome(
        item,
        "completed",
        rc_id=rc_id,
        experiment_memory_id=exp_mem,
        result=res.data,
    )
    done.measurement = measurement_summary(measurement)
    done.prediction = grade
    return done


@dataclass(frozen=True)
class RagChange:
    """The RAG tools an arm attaches and its parent does not: one line for
    the record, and the names the model calls the search tools by."""

    line: str
    tool_names: frozenset[str]


def _names_rag_lever(item: ExperimentItem) -> bool:
    return (
        isinstance(item.work, FixWork)
        and item.work.technique.strip().lower() == rag_lever.LEVER
    )


async def _rag_dead_end(
    ctx: Ctx,
    item: ExperimentItem,
    exp_mem: str,
    reason: str,
    *,
    status: str,
    rc_id: str | None = None,
) -> ItemOutcome:
    """End an arm on the RAG lever's own rules: a dead end, with the reason
    on the record, in the wave log and on the item."""
    if status != "not_applied":
        reason = f"rag: {reason}"
    elif not reason.startswith("lever not applied: "):
        reason = f"lever not applied: {reason}"
    await _experiment_write(
        ctx, item.id, "mark_dead_end", ctx.memory.mark_dead_end(exp_mem, reason[:200])
    )
    ctx.log.event(
        "rag",
        item_id=item.id,
        rc_id=rc_id,
        status=status,
        line=f"rag {rc_id or item.id}: {reason}",
    )
    ctx.log.event("item_detail", item_id=item.id, detail=f"dead end: {reason}")
    return _outcome(item, "dead_end", rc_id=rc_id, experiment_memory_id=exp_mem)


async def _check_built_rc(
    ctx: Ctx, item: ExperimentItem, exp_mem: str, parent_rc_id: str, rc_id: str
) -> ItemOutcome | None:
    if not ctx.shared_tuner_roles:
        return None
    from kiln_harness_tuner.orchestrator import require_built_rc

    try:
        await require_built_rc(ctx, item.id, rc_id, parent_rc_id)
    except ModelPolicyRefused as exc:
        error = _measurement_error(exc)
        await _experiment_write(
            ctx, item.id, "mark_failed", ctx.memory.mark_failed(exp_mem, error)
        )
        return _outcome(
            item,
            "failed_infra",
            rc_id=rc_id,
            experiment_memory_id=exp_mem,
            infra_error=error,
        )
    return None


async def _not_measured_end(
    ctx: Ctx,
    item: ExperimentItem,
    exp_mem: str,
    lever: unmeasured.Unmeasured,
    *,
    rc_id: str,
) -> ItemOutcome:
    """End an arm on the joined "not measured" rule (`unmeasured`): a dead
    end before any train spend, with the same wording for each lever. One
    `not_measured` event names the lever. The RAG lever also keeps its own
    `rag` event."""
    reason = f"{lever.end_reason} (objective {ctx.objective})"
    ctx.log.event(
        "not_measured",
        item_id=item.id,
        rc_id=rc_id,
        lever=lever.lever,
        objective=ctx.objective,
        line=f"{lever.lever} {rc_id}: {reason}",
    )
    if lever is unmeasured.RAG:
        return await _rag_dead_end(
            ctx, item, exp_mem, reason, rc_id=rc_id, status="not_measured"
        )
    reason = f"sub-agent: {reason}"
    await _experiment_write(
        ctx, item.id, "mark_dead_end", ctx.memory.mark_dead_end(exp_mem, reason[:200])
    )
    ctx.log.event("item_detail", item_id=item.id, detail=f"dead end: {reason}")
    return _outcome(item, "dead_end", rc_id=rc_id, experiment_memory_id=exp_mem)


async def _rag_unchecked(
    ctx: Ctx, item: ExperimentItem, exp_mem: str, rc_id: str, exc: Exception
) -> ItemOutcome:
    """The RAG check could not read what it checks: the item fails as
    infra, before any train spend, and a later wave can try again."""
    ctx.log.event("rag_check_unavailable", rc_id=rc_id, error=repr(exc)[:200])
    error = ErrorInfo(
        error_class="provider_error",
        detail=f"the RAG check could not read run config {rc_id}: {exc!r}"[:500],
    )
    await _experiment_write(
        ctx, item.id, "mark_failed", ctx.memory.mark_failed(exp_mem, error)
    )
    return _outcome(
        item,
        "failed_infra",
        rc_id=rc_id,
        experiment_memory_id=exp_mem,
        infra_error=error,
    )


async def _check_rag(
    ctx: Ctx, item: ExperimentItem, exp_mem: str, parent_rc_id: str, rc_id: str
) -> ItemOutcome | RagChange | None:
    """The RAG lever's rules on a built run config, read by code from the
    two run configs and from the documents on disk.

    - The item names the lever (`technique: rag`) and the run config
      attaches no RAG tool that its parent does not: a dead end, "lever not
      applied".
    - A new RAG tool is not a RAG config of the project: a dead end.
    - A document that a new RAG tool searches holds the whole input of an
      eval item (`rag_lever.scan_documents`): a dead end, before any train
      spend. The reason names documents, never an item.
    - Else, for an arm that attaches a new RAG tool: the change in one
      line, with the document check's line. The caller checks the traces
      after the measurement.
    - No new RAG tool, and the item names another lever: None.

    The check runs for every lever, so an arm that attaches an existing
    RAG tool under `tool_config` is held to the same rule. When Kiln cannot
    list the run configs or read a RAG config, the item fails as infra:
    the check fails closed. A parent that the listing does not hold counts
    as one with no RAG tool."""
    from kiln_harness_tuner.probes import task_run_configs

    try:
        rows = {str(r.get("id")): r for r in await task_run_configs(ctx)}
    except KilnError as exc:
        # Fail closed: an arm whose RAG tools cannot be read could search
        # a document that holds an eval item.
        return await _rag_unchecked(ctx, item, exp_mem, rc_id, exc)
    if rc_id not in rows:
        # A run config the listing does not hold cannot be measured either:
        # the measurement reports it.
        ctx.log.event("rag_check_unavailable", rc_id=rc_id, error="not listed")
        return None
    parent_row = rows.get(parent_rc_id) or {}
    parent = parent_row.get("run_config_properties")
    child = rows[rc_id].get("run_config_properties")
    added = rag_lever.added_tools(parent, child)
    if not added:
        if not _names_rag_lever(item):
            return None
        return await _rag_dead_end(
            ctx,
            item,
            exp_mem,
            f"the item's technique is {rag_lever.LEVER}, but {rc_id} attaches no"
            f" RAG tool that its parent ({parent_rc_id}) does not attach",
            rc_id=rc_id,
            status="not_applied",
        )
    project = f"/api/projects/{ctx.target.project_id}"
    root = Path(ctx.target.project_path).expanduser().resolve()
    lines: list[str] = []
    names: set[str] = set()
    for tool_id in added:
        rag_id = rag_lever.rag_config_id(tool_id)
        try:
            config = await ctx.kiln.call("GET", f"{project}/rag_configs/{rag_id}")
        except KilnError as exc:
            if not (isinstance(exc, KilnAPIError) and exc.status_code == 404):
                return await _rag_unchecked(ctx, item, exp_mem, rc_id, exc)
            config = None
        if not isinstance(config, dict):
            return await _rag_dead_end(
                ctx,
                item,
                exp_mem,
                f"{tool_id} is not a RAG config of the project",
                rc_id=rc_id,
                status="refused",
            )
        extractor = config.get("extractor_config")
        extractor_id = (
            extractor.get("id") if isinstance(extractor, dict) else None
        ) or config.get("extractor_config_id")
        findings = await asyncio.to_thread(
            rag_lever.check_documents,
            root,
            ctx.target.task_id,
            str(extractor_id or ""),
            config.get("tags"),
        )
        if findings.block is not None:
            return await _rag_dead_end(
                ctx,
                item,
                exp_mem,
                f"{tool_id}: {findings.block}",
                rc_id=rc_id,
                status="blocked",
            )
        names.add(str(config.get("tool_name") or ""))
        lines.append(f"{rag_lever.describe(config)}; {findings.line}")
        if findings.flag is not None:
            # From held-out items too: the wave log only, never a record.
            ctx.log.event(
                "rag_reference_flag",
                item_id=item.id,
                rc_id=rc_id,
                tool_id=tool_id,
                line=f"rag {rc_id}: {findings.flag}",
            )
    line = "adds " + " | ".join(lines)
    ctx.log.event(
        "rag",
        item_id=item.id,
        rc_id=rc_id,
        parent_rc_id=parent_rc_id,
        status="changed",
        tool_ids=list(added),
        line=f"rag {rc_id}: {line}",
    )
    ctx.log.event("item_detail", item_id=item.id, detail=f"rag: {line}")
    return RagChange(line=line, tool_names=frozenset(n for n in names if n))


async def _rag_applied(
    ctx: Ctx, item: ExperimentItem, rc_id: str, change: RagChange
) -> LeverVerdict:
    """Is the new search tool called? The trace of each stored train row of
    the arm, over the evals the item targets (`rag_lever.applied_verdict`).
    Rows that cannot be read leave the lever unverified."""
    from kiln_harness_tuner.analysis import _runs_by_item
    from kiln_harness_tuner.orchestrator import _active_evals

    wanted = {t.eval_id for t in item.evaluation_target}
    runs: dict[str, dict] = {}
    try:
        for eval_def, config_id in await _active_evals(ctx):
            eval_id = str(eval_def["id"])
            if wanted and eval_id not in wanted:
                continue
            rows = await ctx.analyzer.stored_results(eval_id, config_id, rc_id, "train")
            for item_id, run in _runs_by_item(rows).items():
                runs[f"{eval_id}:{item_id}"] = run
    except Exception as exc:  # the verdict is then "unverified", never a stop
        ctx.log.event("rag_check_unavailable", rc_id=rc_id, error=repr(exc)[:200])
    return rag_lever.applied_verdict(runs, set(change.tool_names))


def _names_transform_lever(item: ExperimentItem) -> bool:
    return (
        isinstance(item.work, FixWork)
        and item.work.technique.strip().lower() == input_transform.LEVER
    )


async def _task_is_multi_turn(ctx: Ctx) -> bool:
    from kiln_harness_tuner.job_drives import driver_for

    return await driver_for(ctx).multi_turn()


async def _transform_dead_end(
    ctx: Ctx,
    item: ExperimentItem,
    exp_mem: str,
    reason: str,
    *,
    status: str,
    rc_id: str | None = None,
) -> ItemOutcome:
    """End an arm on the input transform lever's own rules: a dead end, with
    the reason on the record, in the wave log and on the item."""
    reason = reason.removeprefix("lever not applied: ")
    if status == "not_applied":
        reason = f"lever not applied: {reason}"
    else:
        reason = f"input transform: {reason}"
    await _experiment_write(
        ctx, item.id, "mark_dead_end", ctx.memory.mark_dead_end(exp_mem, reason[:200])
    )
    ctx.log.event(
        "input_transform",
        item_id=item.id,
        rc_id=rc_id,
        status=status,
        line=f"input transform {rc_id or item.id}: {reason}",
    )
    ctx.log.event("item_detail", item_id=item.id, detail=f"dead end: {reason}")
    return _outcome(item, "dead_end", rc_id=rc_id, experiment_memory_id=exp_mem)


async def _check_transform(
    ctx: Ctx, item: ExperimentItem, exp_mem: str, parent_rc_id: str, rc_id: str
) -> ItemOutcome | str | None:
    """The input transform lever's rules on a built run config, read by
    code from the two run configs.

    - The arm changes the transform and the task is multi-turn: a dead end.
      The lever applies to single-turn tasks only.
    - The item names the lever (`technique: input_transform`) and the
      transform is the parent's: a dead end, "lever not applied".
    - The arm changes the transform: the change, in one line (the parent's
      template size and the arm's). The caller checks the drives later.
    - No change, and the item names another lever: None.

    A run config that cannot be read is logged, and the item goes on: the
    gateway made the same checks when the run config was created."""
    try:
        parent = await rc_props(ctx, parent_rc_id)
        child = await rc_props(ctx, rc_id)
    except Exception as exc:
        ctx.log.event(
            "input_transform_check_unavailable", rc_id=rc_id, error=repr(exc)[:200]
        )
        return None
    if not input_transform.changed(parent, child):
        if not _names_transform_lever(item):
            return None
        return await _transform_dead_end(
            ctx,
            item,
            exp_mem,
            f"the item's technique is {input_transform.LEVER}, but the input"
            f" transform of {rc_id} is its parent's ({parent_rc_id})",
            rc_id=rc_id,
            status="not_applied",
        )
    if await _task_is_multi_turn(ctx):
        return await _transform_dead_end(
            ctx,
            item,
            exp_mem,
            f"{input_transform.MULTI_TURN_REFUSAL}; {rc_id} changes the transform"
            f" of its parent ({parent_rc_id})",
            rc_id=rc_id,
            status="refused",
        )
    line = input_transform.change_line(parent, child)
    ctx.log.event(
        "input_transform",
        item_id=item.id,
        rc_id=rc_id,
        parent_rc_id=parent_rc_id,
        status="changed",
        line=f"input transform {rc_id}: changed — {line}",
    )
    ctx.log.event(
        "item_detail", item_id=item.id, detail=f"input transform: changed — {line}"
    )
    return line


async def _transform_applied(
    ctx: Ctx, item: ExperimentItem, rc_id: str, parent_rc_id: str
) -> LeverVerdict:
    """Did the changed transform reach the calls? The first user message of
    each stored train row of the arm against its parent's on the same item,
    over the evals the item targets (`input_transform.applied_verdict`).
    Rows that cannot be read leave the lever unverified."""
    from kiln_harness_tuner.analysis import _runs_by_item
    from kiln_harness_tuner.orchestrator import _active_evals

    wanted = {t.eval_id for t in item.evaluation_target}
    mine: dict[str, str] = {}
    parents: dict[str, str] = {}
    try:
        for eval_def, config_id in await _active_evals(ctx):
            eval_id = str(eval_def["id"])
            if wanted and eval_id not in wanted:
                continue
            for rc, found in ((rc_id, mine), (parent_rc_id, parents)):
                rows = await ctx.analyzer.stored_results(
                    eval_id, config_id, rc, "train"
                )
                found.update(input_transform.user_messages(_runs_by_item(rows).items()))
    except Exception as exc:  # the verdict is then "unverified", never a stop
        ctx.log.event(
            "input_transform_check_unavailable", rc_id=rc_id, error=repr(exc)[:200]
        )
    return input_transform.applied_verdict(parents, mine)


async def _build_rc(
    ctx: Ctx, item: ExperimentItem, req: RcBuildInput, phase: str = "build"
) -> AgentResult[RcBuildResult]:
    """One `create_experiment_rc` dispatch on the item ladder, with its spend
    event, its memory snapshots and its build sample. `phase` is "rebuild"
    for the one rebuild after a generality leak."""
    build_started = ctx.clock()
    await snapshot_memory(ctx, f"{item.id}-{phase}-before")
    rc = await call_with_retries(
        ctx.dispatch.create_experiment_rc,
        req,
        backoffs=ITEM_DISPATCH_BACKOFFS,
        sleep=ctx.sleep,
        log=ctx.log,
        source="create_experiment_rc",
        item_id=item.id,
    )
    ctx.log.event(
        "spend",
        item_id=item.id,
        source="create_experiment_rc",
        lane=SUBSCRIPTION_LANE,
        tokens=rc.usage.tokens,
    )
    # One (tokens, secs) sample per build, by technique — the planner's
    # `lever_costs`. A merge is its own class.
    await snapshot_memory(ctx, f"{item.id}-{phase}-after")
    technique = getattr(item.work, "technique", None) or "merge"
    ctx.build_samples.setdefault(technique, []).append(
        (rc.usage.tokens, ctx.clock() - build_started)
    )
    return rc


async def _record_build(
    ctx: Ctx,
    item: ExperimentItem,
    exp_mem: str,
    built: RcBuildResult,
    *,
    rebuild: bool = False,
) -> None:
    """The rc id goes on the experiment record NOW, not at the verdict: a
    record abandoned between build and analysis must name what it built,
    or the next run cannot reuse it.
    A `rebuild` replaces the refused build's lines instead of adding to them."""
    write = ctx.memory.record_rc_rebuilt if rebuild else ctx.memory.record_rc_built
    try:
        await write(exp_mem, built.rc_id, built.change)
    except Exception as exc:  # bookkeeping for a FUTURE run — never fatal now
        ctx.log.event(
            "memory_write_failed",
            write="rc_rebuilt" if rebuild else "rc_built",
            what="rc id on the experiment record",
            exp_mem_id=exp_mem,
            rc_id=built.rc_id,
            error=repr(exc),
        )
    if built.change is not None:
        ctx.log.event("item_change", item_id=item.id, change=built.change.model_dump())


async def _note_generality(ctx: Ctx, exp_mem: str, finding: str) -> None:
    try:
        await ctx.memory.record_generality(exp_mem, finding)
    except Exception as exc:  # the finding is in the wave log either way
        ctx.log.event(
            "memory_write_failed",
            write="generality",
            what="the generality check's finding",
            exp_mem_id=exp_mem,
            error=repr(exc),
        )


async def _check(
    ctx: Ctx,
    item: ExperimentItem,
    rc_id: str,
    parent_rc_id: str,
    review: bool = True,
) -> GeneralityCheck:
    """One generality check, logged: a `generality` event per check, and a
    detail line on the item when there was something to review. The item
    is REVIEWING only while a review session runs. `review=False`: the
    free pre-checks only."""
    check = await check_generality(
        ctx,
        item,
        rc_id,
        parent_rc_id,
        before_review=lambda: _set_state(ctx, item.id, "reviewing"),
        review=review,
    )
    ctx.log.event(
        "generality",
        item_id=item.id,
        rc_id=rc_id,
        status=check.status,
        leaks=list(check.leaks),
        notes=check.review_notes,
        line=f"generality {rc_id}: {check.status}"
        + (
            f" — {check.summary}"
            if check.status in ("leaked", "unchecked") or check.note
            else ""
        ),
    )
    if check.status != "unchanged":
        ctx.log.event(
            "item_detail",
            item_id=item.id,
            detail=f"generality: {check.status}"
            + (f" — {check.summary}" if check.status != "clean" or check.note else ""),
        )
    return check


async def _note_judge_copy(ctx: Ctx, exp_mem: str, finding: str) -> None:
    try:
        await ctx.memory.record_judge_copy(exp_mem, finding)
    except Exception as exc:  # the finding is in the wave log either way
        ctx.log.event(
            "memory_write_failed",
            write="judge_copy",
            what="the judge-copy check's finding",
            exp_mem_id=exp_mem,
            error=repr(exc),
        )


async def _check_copies(
    ctx: Ctx, item: ExperimentItem, rc_id: str, baseline_rc_id: str
) -> JudgeCopyCheck:
    """One judge-copy check, logged like the generality check:
    a `judge_copy` event per check, and a `judge copy:` detail line on the
    item when it found a copy or could not read something."""
    check = await check_judge_copies(ctx, rc_id, baseline_rc_id)
    told = check.status != "clean" or bool(check.note)
    ctx.log.event(
        "judge_copy",
        item_id=item.id,
        rc_id=rc_id,
        status=check.status,
        findings=list(check.findings),
        note=check.note,
        unread_evals=list(check.unread_evals),
        line=f"judge copy {rc_id}: {check.status}"
        + (f" — {check.summary}" if told else ""),
    )
    if told:
        ctx.log.event(
            "item_detail",
            item_id=item.id,
            detail=f"judge copy: {check.status} — {check.summary}",
        )
    return check


async def _note_growth(ctx: Ctx, exp_mem: str, finding: str) -> None:
    try:
        await ctx.memory.record_growth(exp_mem, finding)
    except Exception as exc:  # the finding is in the wave log either way
        ctx.log.event(
            "memory_write_failed",
            write="growth",
            what="the growth limit's finding",
            exp_mem_id=exp_mem,
            error=repr(exc),
        )


async def _check_growth(
    ctx: Ctx, item: ExperimentItem, rc_id: str, parent_rc_id: str
) -> GrowthCheck:
    """One growth check, logged like the judge-copy check: a `growth` event
    per check, and a `growth:` detail line on the item when the build is
    over the limit or the check could not read something."""
    check = await check_growth(ctx, rc_id, parent_rc_id)
    told = check.status != "within"
    ctx.log.event(
        "growth",
        item_id=item.id,
        rc_id=rc_id,
        status=check.status,
        added_chars=check.added_chars,
        findings=list(check.findings),
        note=check.note,
        line=f"growth {rc_id}: {check.status}"
        + (f" — {check.summary}" if told else ""),
    )
    if told:
        ctx.log.event(
            "item_detail",
            item_id=item.id,
            detail=f"growth: {check.status} — {check.summary}",
        )
    return check


async def _note_references(ctx: Ctx, exp_mem: str, finding: str) -> None:
    try:
        await ctx.memory.record_reference_check(exp_mem, finding)
    except Exception as exc:  # the finding is in the wave log either way
        ctx.log.event(
            "memory_write_failed",
            write="reference_check",
            what="the reference check's finding",
            exp_mem_id=exp_mem,
            error=repr(exc),
        )


async def _check_references(
    ctx: Ctx, item: ExperimentItem, rc_id: str, parent_rc_id: str
) -> ReferenceCheck | None:
    """One reference check, logged like the judge-copy check:
    a `reference_check` event per check, and a `reference check:` detail
    line on the item when it found something or could not read something.
    None under `--reference-check off`. The findings for the latest checked
    run config are kept for the item's outcome and its analysis."""
    if ctx.reference_check == "off":
        return None
    check = await check_references(ctx, rc_id, parent_rc_id)
    if check.status == "found":
        ctx.reference_findings[item.id] = list(check.findings)
    else:
        ctx.reference_findings.pop(item.id, None)
    told = check.status != "clean" or bool(check.note)
    ctx.log.event(
        "reference_check",
        item_id=item.id,
        rc_id=rc_id,
        mode=ctx.reference_check,
        status=check.status,
        findings=list(check.findings),
        note=check.note,
        line=f"reference check {rc_id}: {check.status}"
        + (f" — {check.summary}" if told else ""),
    )
    if told:
        ctx.log.event(
            "item_detail",
            item_id=item.id,
            detail=f"reference check: {check.status} — {check.summary}",
        )
    return check


def _found(check: ReferenceCheck | None) -> bool:
    return check is not None and check.status == "found"


def _references_after(check: ReferenceCheck) -> str:
    """What a rebuild's reference check says, for the record."""
    if check.status == "unchecked":
        return check.note
    return f"clean ({check.note})" if check.note else "clean"


def _generality_after(check: GeneralityCheck) -> str:
    """What a rebuild's generality check says, for the record."""
    if check.status == "unchecked":
        return check.note
    if check.status == "unchanged":
        return "its instructions now match the parent's"
    return f"clean ({check.note})" if check.note else "clean"


def _copies_after(check: JudgeCopyCheck) -> str:
    """What a rebuild's judge-copy check says, for the record."""
    if check.status == "unchecked":
        return check.note
    return f"clean ({check.note})" if check.note else "clean"


async def _review_build(
    ctx: Ctx,
    item: ExperimentItem,
    baseline: BaselineRef,
    exp_mem: str,
    parent_rc_id: str,
    built: RcBuildResult,
    *,
    reused: bool = False,
) -> RcBuildResult | ItemOutcome:
    """The step between the build and the train measurement.
    Returns the run config to measure — the build, or its one rebuild — or
    the item's outcome when the experiment ends here.

    Two checks, both before any train spend:

    - the generality review: every build that changed the
      instructions — the prompt, the attached skills' or code tools' text —
      is checked for train-set memorisation;
    - the judge-copy check (`kiln_harness_tuner.judge_copy`): the WHOLE
      text of every build — prompt, skills, code tools — is searched for
      text copied from the active evals, with the baseline's text exempt.

    A finding from either gets ONE rebuild with every finding, then both
    checks again. A rebuild that still has a finding ends the item a dead
    end, before any train spend. Merges go through the same path.

    A third check (`kiln_harness_tuner.reference_check`) looks for names
    the build does not attach: a skill, or a tool the parent attached.
    Under `--reference-check warn` (the default) a finding is a `reference
    check:` line and the item goes on; under
    `refuse` it joins the one rebuild like the other two; under `off` the
    check does not run.

    A fourth check (`kiln_harness_tuner.growth`) compares the size of the
    build's harness text with its parent's. A build over the limit joins
    the one rebuild like the first two.

    A `reused` run config (`existing_rc_id`) is checked too: a check cut by
    a stopped run can leave one unchecked. It is never rebuilt — reuse means
    "measure this exact run config", and a rebuild has none of the stored
    rows it was reused for — so a finding ends the item a dead end."""
    # The free checks first. A build over the growth limit is rebuilt
    # whatever the review says, so the review session is not paid for it:
    # the generality check runs its free pre-checks only.
    growth = await _check_growth(ctx, item, built.rc_id, parent_rc_id)
    copies = await _check_copies(ctx, item, built.rc_id, baseline.rc_id)
    first = await _check(
        ctx, item, built.rc_id, parent_rc_id, review=growth.status != "over"
    )
    refs = await _check_references(ctx, item, built.rc_id, parent_rc_id)
    refuse = ctx.reference_check == "refuse"
    if first.note and first.status != "leaked":
        await _note_generality(ctx, exp_mem, first.note)
    if copies.note and copies.status != "copied":
        await _note_judge_copy(ctx, exp_mem, copies.note)
    if refs is not None and refs.note and refs.status != "found":
        await _note_references(ctx, exp_mem, refs.note)
    if growth.note and growth.status != "over":
        await _note_growth(ctx, exp_mem, growth.note)
    leaked_first = first.status == "leaked"
    copied_first = copies.status == "copied"
    grew_first = growth.status == "over"
    refused_first = refuse and _found(refs)
    # Under `warn` the line waits for the outcome: a rebuild for another
    # check replaces the run config, and the one line must say what the
    # measured one does.
    warned_first = not refuse and _found(refs)
    which = "reused run config" if reused else "first build"
    dangling = ""
    if refs is not None and _found(refs):
        dangling = (
            f"{which} {built.rc_id} names what it does not attach ({refs.summary})"
        )
        if refs.note:
            dangling += f" ({refs.note})"
        if warned_first:
            dangling += "; a warning, not a refusal"
    if not (leaked_first or copied_first or refused_first or grew_first):
        if warned_first:
            await _note_references(ctx, exp_mem, dangling)
        return built
    leaked = f"{which} {built.rc_id} leaked train specifics ({first.summary})"
    if first.note:
        leaked += f" ({first.note})"
    copied = f"{which} {built.rc_id} copies eval text ({copies.summary})"
    if copies.note:
        copied += f" ({copies.note})"
    grew = f"{which} {built.rc_id} is over the growth limit ({growth.summary})"

    async def note_first(suffix: str) -> None:
        if leaked_first:
            await _note_generality(ctx, exp_mem, f"{leaked}; {suffix}")
        if copied_first:
            await _note_judge_copy(ctx, exp_mem, f"{copied}; {suffix}")
        if grew_first:
            await _note_growth(ctx, exp_mem, f"{grew}; {suffix}")
        if refused_first or warned_first:
            await _note_references(ctx, exp_mem, f"{dangling}; {suffix}")

    if reused:
        await note_first("a reused run config is not rebuilt")
        reason = "; ".join(
            r
            for r, hit in (
                (
                    "generality: the reused run config leaks train specifics",
                    leaked_first,
                ),
                ("judge copy: the reused run config copies eval text", copied_first),
                (
                    "growth: the reused run config is over the growth limit",
                    grew_first,
                ),
                (
                    "reference check: the reused run config names what it does"
                    " not attach",
                    refused_first,
                ),
            )
            if hit
        )
        await _experiment_write(
            ctx, item.id, "mark_dead_end", ctx.memory.mark_dead_end(exp_mem, reason)
        )
        ctx.log.event("item_detail", item_id=item.id, detail=f"dead end: {reason}")
        return _outcome(
            item, "dead_end", rc_id=built.rc_id, experiment_memory_id=exp_mem
        )
    _set_state(ctx, item.id, "building_rc")
    rebuilt = await _build_rc(
        ctx,
        item,
        RcBuildInput(
            item=item,
            baseline=baseline,
            rejected_rc_id=built.rc_id,
            generality_findings=list(first.leaks) if leaked_first else [],
            judge_copy_findings=list(copies.findings) if copied_first else [],
            growth_findings=list(growth.findings) if grew_first else [],
            reference_findings=list(refs.findings)
            if refs is not None and refused_first
            else [],
        ),
        phase="rebuild",
    )
    if rebuilt.data is None:
        await note_first("the rebuild did not land")
        if rebuilt.status == "failed_expected":
            why = rebuilt.detail or "the rebuild reported a dead end"
            check = (
                "generality"
                if leaked_first
                else "judge copy"
                if copied_first
                else "growth"
                if grew_first
                else "reference check"
            )
            await _experiment_write(
                ctx,
                item.id,
                "mark_dead_end",
                ctx.memory.mark_dead_end(exp_mem, f"{check}: {why}"),
            )
            ctx.log.event(
                "item_detail", item_id=item.id, detail=f"dead end: {check}: {why}"
            )
            return _outcome(
                item, "dead_end", rc_id=built.rc_id, experiment_memory_id=exp_mem
            )
        return await _infra_outcome(ctx, item, rebuilt, exp_mem, rc_id=built.rc_id)
    await _record_build(ctx, item, exp_mem, rebuilt.data, rebuild=True)
    new_rc = rebuilt.data.rc_id
    refused = await _check_built_rc(ctx, item, exp_mem, parent_rc_id, new_rc)
    if refused is not None:
        return refused
    growth2 = await _check_growth(ctx, item, new_rc, parent_rc_id)
    copies2 = await _check_copies(ctx, item, new_rc, baseline.rc_id)
    second = await _check(
        ctx, item, new_rc, parent_rc_id, review=growth2.status != "over"
    )
    refs2 = await _check_references(ctx, item, new_rc, parent_rc_id)
    leaked_again = second.status == "leaked"
    copied_again = copies2.status == "copied"
    grew_again = growth2.status == "over"
    refused_again = refuse and _found(refs2)
    # The record: what each check found on the first build, and what it
    # found on the rebuild.
    if leaked_first and leaked_again:
        await _note_generality(
            ctx,
            exp_mem,
            f"{leaked}; the rebuild {new_rc} still leaked ({second.summary})"
            + (f" ({second.note})" if second.note else ""),
        )
    elif leaked_first:
        await _note_generality(
            ctx,
            exp_mem,
            f"{leaked}; rebuilt once as {new_rc} — " + _generality_after(second),
        )
    elif leaked_again:
        await _note_generality(
            ctx,
            exp_mem,
            f"the rebuild {new_rc} leaked train specifics ({second.summary})",
        )
    elif second.note:
        await _note_generality(ctx, exp_mem, second.note)
    if copied_first and copied_again:
        await _note_judge_copy(
            ctx,
            exp_mem,
            f"{copied}; the rebuild {new_rc} still copies eval text"
            f" ({copies2.summary})",
        )
    elif copied_first:
        await _note_judge_copy(
            ctx,
            exp_mem,
            f"{copied}; rebuilt once as {new_rc} — " + _copies_after(copies2),
        )
    elif copied_again:
        await _note_judge_copy(
            ctx,
            exp_mem,
            f"the rebuild {new_rc} copies eval text ({copies2.summary})",
        )
    elif copies2.note:
        await _note_judge_copy(ctx, exp_mem, copies2.note)
    if grew_first and grew_again:
        await _note_growth(
            ctx,
            exp_mem,
            f"{grew}; the rebuild {new_rc} is still over the limit ({growth2.summary})",
        )
    elif grew_first:
        await _note_growth(
            ctx,
            exp_mem,
            f"{grew}; rebuilt once as {new_rc} — "
            + (growth2.note if growth2.status == "unchecked" else "within the limit"),
        )
    elif grew_again:
        await _note_growth(
            ctx,
            exp_mem,
            f"the rebuild {new_rc} is over the growth limit ({growth2.summary})",
        )
    elif growth2.note:
        await _note_growth(ctx, exp_mem, growth2.note)
    if refs2 is not None:
        dangling2 = f"the rebuild {new_rc} names what it does not attach"
        if (refused_first and refused_again) or (warned_first and _found(refs2)):
            await _note_references(
                ctx,
                exp_mem,
                f"{dangling}; the rebuild {new_rc} still names what it does not"
                f" attach ({refs2.summary})",
            )
        elif refused_first or warned_first:
            # Under `warn` the rebuild was for another check; the line says
            # the measured run config is clean, as its analysis input does.
            await _note_references(
                ctx,
                exp_mem,
                f"{dangling}; rebuilt once as {new_rc} — " + _references_after(refs2),
            )
        elif refused_again:
            await _note_references(ctx, exp_mem, f"{dangling2} ({refs2.summary})")
        elif _found(refs2):
            await _note_references(
                ctx,
                exp_mem,
                f"{dangling2} ({refs2.summary}); a warning, not a refusal",
            )
        elif refs2.note:
            await _note_references(ctx, exp_mem, refs2.note)
    reasons = []
    if leaked_again:
        reasons.append(
            "generality: still leaks train specifics after one rebuild"
            if leaked_first
            else "generality: the rebuild leaks train specifics"
        )
    if copied_again:
        reasons.append(
            "judge copy: still copies eval text after one rebuild"
            if copied_first
            else "judge copy: the rebuild copies eval text"
        )
    if grew_again:
        reasons.append(
            "growth: still over the growth limit after one rebuild"
            if grew_first
            else "growth: the rebuild is over the growth limit"
        )
    if refused_again:
        reasons.append(
            "reference check: still names what it does not attach after one rebuild"
            if refused_first
            else "reference check: the rebuild names what it does not attach"
        )
    if reasons:
        reason = "; ".join(reasons)
        await _experiment_write(
            ctx, item.id, "mark_dead_end", ctx.memory.mark_dead_end(exp_mem, reason)
        )
        ctx.log.event("item_detail", item_id=item.id, detail=f"dead end: {reason}")
        return _outcome(item, "dead_end", rc_id=new_rc, experiment_memory_id=exp_mem)
    return rebuilt.data


def passive_lines(bundle: AnalysisBundle) -> list[str]:
    """An untimed arm's per-request latency and cost against its
    parent, one line each per eval, from the rows' passive `latency` and
    `cost` (the stored eval runs). The rows of one eval share one
    comparison. Empty when no row has one."""
    seen: dict[tuple[str, str], str] = {}
    for row in bundle.per_eval:
        for name, comparison in (("latency", row.latency), ("cost", row.cost)):
            key = (name, row.eval_id)
            if comparison is not None and key not in seen:
                seen[key] = latency_line(f"{name} {row.eval_id}", comparison)
    return list(seen.values())


# ---- An arm through the measurement engine


def measurement_summary(m: Measured) -> MeasurementSummary:
    est = m.estimate
    lo, hi = est.ci() if est is not None else (None, None)
    judged: dict[str, int] = {}
    for row in m.evidence.judged:
        judged[row.eval_id] = judged.get(row.eval_id, 0) + 1
    return MeasurementSummary(
        status=m.status,  # type: ignore[arg-type]
        stop_kind=m.stop_kind,
        stop_line=m.stop_line,
        line=m.line,
        judged=m.evidence.judged_n,
        chunks=m.chunks,
        planned_chunks=m.planned_chunks,
        net=est.net if est is not None else None,
        net_ci_low=lo,
        net_ci_high=hi,
        spend_usd=m.spend_usd,
        budget_usd=m.budget.usd if m.budget is not None else None,
        budget_line=m.budget.line if m.budget is not None else "",
        judged_per_eval=judged,
        planned_per_eval=dict(m.planned_per_eval),
    )


def _keep_arm(
    ctx: Ctx, item: ExperimentItem, built: RcBuildResult, *, reused: bool
) -> tie.TechniqueStance | None:
    """The stance of the technique that the plan and the build both named,
    when it makes the arm a candidate for a promotion on a tie: the quality
    objective, a fix item that is a promotion candidate, a technique whose
    document says "Keep it.", and a run that has not used its tie
    promotions. Else None, and the arm is held to a gain as before.

    Code keeps the stance by run config id (`ctx.tie_stances`), for the gate.
    A reused run config has no build session: it keeps the stance that its
    build in this run gave it, and has none when a prior run built it."""
    stances = getattr(ctx, "tie_stances", None)
    if stances is None or is_efficiency(ctx.objective):
        return None
    if not isinstance(item.work, FixWork):
        return None  # a merge names no technique
    if reused:
        stance = stances.get(built.rc_id)
    else:
        stance = tie.agreed_stance(
            tie.knowledge_of(ctx),
            item.work.technique_id,
            built.technique_id,
            item.work.technique,
        )
        stances[built.rc_id] = stance
        ctx.log.event(
            "technique_named",
            item_id=item.id,
            rc_id=built.rc_id,
            technique_id=stance.technique_id,
            stance=stance.stance,
            note=stance.note,
        )
    if stance is None or not stance.keep or not item.promotion_candidate:
        return None
    if getattr(ctx, "tie_promotions", 0) >= tie.MAX_TIE_PROMOTIONS:
        return None
    return stance


async def _label_spreads(
    ctx: Ctx,
    item: ExperimentItem,
    rc_id: str,
    parent_rc_id: str,
    bundle: AnalysisBundle,
) -> list[LabelSpread]:
    """The analysis table's `label_spreads`, for a classifier task
    (`kiln_harness_tuner.label_spread`): the spread of the labels that the
    candidate gave on the train items of the evals of this table, then the
    spread that its parent gave. Train only. Empty, with no read of the
    server, for a task that is not a classifier. Advisory: a failure gives
    no row and an event, and the item goes on to its analysis."""
    try:
        if not load_setup(ctx).fields:
            return []
        evals: list[tuple[str, str]] = []
        for eval_id in dict.fromkeys(row.eval_id for row in bundle.per_eval):
            eval_def = await ctx.analyzer.fetch_eval(eval_id)
            evals.append((eval_id, ctx.analyzer.default_eval_config_id(eval_def)))
        rows: list[LabelSpread] = []
        for rc, role in ((rc_id, "candidate"), (parent_rc_id, "parent")):
            found = await run_config_spreads(ctx, rc, role, evals)
            if role == "candidate":
                log_spreads(ctx, rc, "candidate", found, load_setup(ctx).note)
            rows += found
        return rows
    except ProviderQuotaError:
        raise
    except Exception as exc:
        ctx.log.event(
            "label_spread_failed", item_id=item.id, rc=rc_id, error=str(exc)[:300]
        )
        return []


async def _measure_arm(
    ctx: Ctx,
    item: ExperimentItem,
    rc_id: str,
    parent_rc_id: str,
    baseline: BaselineRef,
    *,
    keep: bool = False,
) -> Measured:
    """The arm through the engine: every item of its targeted evals' train
    split, the objective's rules merged with the planner's for this arm.
    Timing drives run when speed or cost decide, when the arm is a
    model-level swap (its lever is checked on them), or when the arm adds,
    drops or replaces a sub-agent (its lever is checked on them too). Under
    quality any other
    arm is not timed: no reference or parent re-drives. Its
    latency and cost stay visible from the stored eval runs (each row's
    passive `latency` and `cost`)."""
    from kiln_harness_tuner.viability import screen_seed

    swap = await _is_model_swap(ctx, parent_rc_id, rc_id)
    sub_agent = await _changes_sub_agents(ctx, parent_rc_id, rc_id)
    named = list(getattr(item.work, "target_items", None) or [])
    residual = (
        isinstance(item.work, FixWork)
        and item.work.residual_gate
        and not swap
        and not named
    )
    defaults = default_stop_rules(
        ctx.objective,
        full=True,
        residual=residual,
        targets=bool(named),
        noise_rate=noise_flip_rate(
            getattr(ctx, "train_noise", []),
            [t.eval_id for t in item.evaluation_target],
        ),
    )
    if keep:
        # Its technique says "Keep it.": the rules that demand a gain
        # (`futility`, `residual`) would end the arm before the gate.
        defaults = tie.keep_arm_rules(defaults)
    rules = merge_rules(defaults, getattr(item.work, "stop_rules", None) or [])
    spec = MeasureSpec(
        targets=list(item.evaluation_target),
        rules=rules,
        seed=f"{screen_seed(ctx)}:{item.id}",
        queue_parent_rc_id=parent_rc_id,
        reference_rc_id=baseline.rc_id,
        objective=ctx.objective,
        full=True,
        named=named,
        timing=is_efficiency(ctx.objective) or swap or sub_agent,
        source="measurement",
        item_id=item.id,
        progress=lambda _rc, line: ctx.log.event(
            "item_detail", item_id=item.id, detail=line
        ),
    )
    (measured,) = await measure(
        ctx,
        [
            Candidate(
                rc_id=rc_id,
                label=item.id,
                parent_rc_id=parent_rc_id,
                max_usd=item.max_usd,
                budget_reason=item.budget_reason,
            )
        ],
        spec,
    )
    ctx.log.event(
        "measurement",
        item_id=item.id,
        rc_id=rc_id,
        status=measured.status,
        stop_kind=measured.stop_kind,
        # The measured line starts with its label, which is usually the id.
        line=(
            measured.line
            if measured.line.startswith(f"{item.id}:")
            else f"{item.id}: {measured.line}"
        ),
    )
    ctx.log.event("arm_estimates", **arm_estimates(measured, item.id, parent_rc_id))
    return measured


def _grade_arm(
    ctx: Ctx, item: ExperimentItem, rc_id: str, m: Measured
) -> PredictionGrade | None:
    """The arm's graded prediction and fix check on the rows the engine
    judged, logged (`prediction_grade`) and kept for the next planner
    (`BatchPlanInput.graded_predictions`). None when the candidate has no
    row."""
    grade = grade_predictions(
        m.evidence.judged,
        item_id=item.id,
        rc_id=rc_id,
        target_items=getattr(item.work, "target_items", None) or (),
        at_risk_items=getattr(item.work, "at_risk_items", None) or (),
        complete=m.status == "completed",
        noise_rate=noise_flip_rate(
            getattr(ctx, "train_noise", []),
            [t.eval_id for t in item.evaluation_target],
        ),
    )
    if grade is None:
        return None
    ctx.log.event(
        "prediction_grade",
        item_id=item.id,
        rc_id=rc_id,
        flagged=grade.flagged,
        grade=grade.model_dump(mode="json"),
    )
    ctx.graded_predictions.append(grade)
    return grade


async def _stopped_arm(
    ctx: Ctx,
    item: ExperimentItem,
    rc_id: str,
    exp_mem: str,
    m: Measured,
    grade: PredictionGrade | None = None,
) -> ItemOutcome | None:
    """The outcome of an arm the engine did not complete, or None to go on
    to the analysis. A lever that never reached the call is a DEAD END (the
    lever is disproven for this config); any other stop is NOT LANDED (this
    build missed the bar — another build may not); a measurement that
    stored nothing is infra."""
    if m.status == "completed":
        return None
    summary = measurement_summary(m)
    if grade is not None and m.status != "failed":
        # No verdict will carry the grade of a stopped arm: its lines go on
        # the record now, while it is RUNNING.
        try:
            await ctx.memory.record_prediction(exp_mem, grade.lines)
        except Exception as exc:  # the grade is in the wave log either way
            ctx.log.event(
                "memory_write_failed",
                write="prediction",
                what="the graded prediction's lines",
                exp_mem_id=exp_mem,
                error=repr(exc),
            )
    if m.status == "capped":
        # The spending cap (`kiln_harness_tuner.budget`): inconclusive — never a dead
        # end or a failure. The rows stay stored; a later arm on this rc
        # with a larger cap goes on from them.
        await _experiment_write(
            ctx,
            item.id,
            "mark_capped",
            ctx.memory.mark_capped(exp_mem, m.overview_detail),
        )
        out = _outcome(item, "capped", rc_id=rc_id, experiment_memory_id=exp_mem)
        out.measurement = summary
        out.prediction = grade
        return out
    if m.status == "failed":
        error = m.error or ErrorInfo(
            error_class="provider_error", detail="the measurement stored no row"
        )
        await _experiment_write(
            ctx, item.id, "mark_failed", ctx.memory.mark_failed(exp_mem, error)
        )
        return _outcome(
            item,
            "failed_infra",
            rc_id=rc_id,
            experiment_memory_id=exp_mem,
            infra_error=error,
        )
    speed = decisive(m, ctx.objective) or m.latency
    if m.stop_kind == "lever_not_applied":
        await _experiment_write(
            ctx,
            item.id,
            "mark_dead_end",
            ctx.memory.mark_dead_end(exp_mem, f"not viable: {m.stop_line}"[:200]),
        )
        out = _outcome(
            item,
            "dead_end",
            rc_id=rc_id,
            experiment_memory_id=exp_mem,
            speed=speed,
            speed_verdict=m.stop_line,
        )
        out.measurement = summary
        out.prediction = grade
        return out
    detail = m.overview_detail
    if m.stop_kind == "residual" and m.residual is not None:
        gate = m.residual
        detail = gate.summary
        try:
            await ctx.memory.record_residual(exp_mem, gate)
        except Exception as exc:  # the lines are in the wave log either way
            ctx.log.event(
                "memory_write_failed",
                write="residual",
                what="the residual block's lines",
                error=repr(exc),
            )
        ctx.residual_misses.append(
            ResidualMiss(
                item_id=item.id,
                rc_id=rc_id,
                summary=gate.summary,
                still_failing=gate.still_failing,
                broken_guards=gate.broken_guards,
            )
        )
    await _experiment_write(
        ctx, item.id, "mark_not_landed", ctx.memory.mark_not_landed(exp_mem, detail)
    )
    out = _outcome(
        item,
        "not_landed",
        rc_id=rc_id,
        experiment_memory_id=exp_mem,
        speed=speed
        if m.stop_kind in ("not_better", "latency_ratio", "cost_ratio")
        else None,
        speed_verdict=m.stop_line,
    )
    out.measurement = summary
    out.prediction = grade
    if m.stop_kind == "residual":
        out.residual = m.residual
    return out

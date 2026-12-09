"""orchestrate — the wave loop (docs/architecture.md section 3), the two-stage
promotion gate with the only val touch (section 9), the wave tripwire and the
startup janitor (section 10), and the budget/wrap-up judgment (section 3).

Observability rides the `EventLog` seam: the
loop emits events (`run_start`, `preflight`/`baseline_seeded`/`setup_sync`|
`setup_ok`/`janitor`/`baseline_found` pre-flight,
`phase_start`/`phase_end` around the quiet dispatch stretches — planning, the
promotion gate, the tripwire backoff, report writing — `wave_start`,
`item_state`/`item_detail`/`item_outcome`/`spend`/`dispatch_retry` from
items.py, `promotion`, `rejection_recorded`, `memory_write_failed` from
either swallowed-write path (the gate's rejection writeback and
the promotion's `val` stats write — `write` says which),
`tripwire`, `wave_end` once a wave's block is final, `exit`) that
wave_log.py records, status.py folds into `RunStatus`, and ui.py renders.
`Ctx.write_report` is report.py's hook — when unset, `orchestrate` returns the
exit reason (test wiring).
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from statistics import fmean
from typing import Any, NamedTuple, Protocol

from kiln_ai.utils.usage import MessageUsage
from kiln_server.access.drive_attribution import is_session_probe
from kiln_server.tuner_config_archive import probe_references

from kiln_harness_tuner import tie, unmeasured
from kiln_harness_tuner.analysis import (
    BINARY_SCORE_TYPES,
    RATING_SCORE_TYPES,
    AnalysisError,
    Analyzer,
    DirectionFlagMissingError,
    JobHealth,
    KilnApi,
    MeasurementFailed,
    ModelPolicyRefused,
    ScoreSpec,
    TargetExpansionError,
    expand_targets,
    pairable_item_count,
    priority_weight,
    regressed_significantly,
    row_net_items,
    speed_quality_reasons,
    speed_quality_unverified,
    speed_rule_text,
)
from kiln_harness_tuner.budget import (
    BudgetHolds,
    measurement_prices,
    remaining_run_budget,
)
from kiln_harness_tuner.comparison_evidence import probe_sessions
from kiln_harness_tuner.concurrency import first_error_or_done
from kiln_harness_tuner.config_archive import archive_tuner_config
from kiln_harness_tuner.detectability import (
    run_detectability_check,
    train_detectability,
)
from kiln_harness_tuner.dispatch.base import AgentDispatcher
from kiln_harness_tuner.generality import audit_baseline
from kiln_harness_tuner.input_transform import template_of
from kiln_harness_tuner.integrity import (
    output_shape_findings,
    quote_findings,
    rationale_addresses,
    sub_agent_write_findings,
    tool_name_of_id,
    write_action_findings,
)
from kiln_harness_tuner.items import (
    LOOP_DISPATCH_BACKOFFS,
    apply_defect_guard,
    call_with_retries,
    drop_eval_building_items,
    execute_plan_item,
    resolve_item_ids,
    store_failure_notes,
)
from kiln_harness_tuner.job_drives import run_config_tool_ids
from kiln_harness_tuner.judge_copy import read_eval_texts
from kiln_harness_tuner.kiln import KilnAPIError, KilnError
from kiln_harness_tuner.label_spread import (
    LabelSetup,
    load_setup,
    log_spreads,
    run_config_spreads,
)
from kiln_harness_tuner.latency import (
    PairedPass,
    TimingMembershipChanged,
    arm_line,
    incomplete_note,
    item_latencies,
    latency_line,
    paired_drive_pass,
    paired_floor,
    sample_inputs,
    single_arm,
    split_inputs,
    task_has_output_schema,
    timed_drives,
)
from kiln_harness_tuner.memory import (
    MemoryListShapeError,
    MemoryRecord,
    MemoryRecordNotFoundError,
    MemoryWriter,
    MemoryWriteRefused,
)
from kiln_harness_tuner.memory_schema import (
    SMELL_TAG_PREFIX,
    RecordKindError,
    ValRejection,
    ValRejectionKind,
    canonical_question,
    idea_key,
)
from kiln_harness_tuner.model_catalog import Catalog
from kiln_harness_tuner.model_policy import (
    KEEP_SOURCE,
    ModelPolicy,
    Restriction,
    allowed_models,
    keep_policy,
    open_policy,
    run_config_pair,
    with_restrictions,
)
from kiln_harness_tuner.model_preflight import flagged_reason, run_model_preflight
from kiln_harness_tuner.native_levers import check_saved_levers
from kiln_harness_tuner.noise import run_noise_check
from kiln_harness_tuner.objective import better_word, decisive, is_efficiency
from kiln_harness_tuner.owner_questions import (
    OwnerAsker,
    planner_open_questions,
    planner_owner_answers,
    policy_evidence_refusal,
    policy_item_refused,
    settle_owner_questions,
)
from kiln_harness_tuner.paths import VAL_SUMMARY_FILE
from kiln_harness_tuner.probes import (
    ProbeSetupError,
    TrainInput,
    _parent_props,
    recon_items,
    task_run_configs,
    thinking_levels,
)
from kiln_harness_tuner.prompt_text import (
    normalized,
    rc_prompt_text,
    read_code_tool,
    task_instructions,
)
from kiln_harness_tuner.provider_errors import ProviderQuotaError, quota_stop_line
from kiln_harness_tuner.quarantine import (
    QuarantineError,
    heldout_item_ids,
    membership,
    survey_heldout,
    task_dirs,
)
from kiln_harness_tuner.rag_lever import close_rag_configs, config_cost_reason
from kiln_harness_tuner.rc_inherit import InheritError, check_frozen
from kiln_harness_tuner.reconcile import reconcile
from kiln_harness_tuner.restrictions import (
    CODE_TOOL_PREFIX,
    Restrictions,
    ToolLock,
    write_restrictions,
)
from kiln_harness_tuner.schemas import (
    PROVIDER_LANE,
    SUBSCRIPTION_LANE,
    AgentResult,
    BaselineRef,
    BaselineReview,
    BatchPlan,
    BatchPlanInput,
    CandidateValTable,
    Detection,
    ErrorInfo,
    EvalTarget,
    ExperimentItem,
    ExternalDefect,
    FixWork,
    GateBlock,
    IntegrityReviewInput,
    ItemOutcome,
    LabelSpread,
    LatencyComparison,
    LeverCost,
    MergeWork,
    OpenUnknown,
    OwnerDecision,
    PerEvalResult,
    ProbeAnswer,
    PromotionDecision,
    PromotionInput,
    RegressedIssue,
    RejectedIdea,
    ScreenResult,
    SubAgentRecord,
    TargetBlock,
    TieCheck,
    TrainDetectability,
    TuningPlan,
    lane_for_source,
)
from kiln_harness_tuner.setup import (
    SetupPreconditionError,
    _require_rows,
    eval_rows_from_response,
    measurable_evals,
    run_setup,
)
from kiln_harness_tuner.smells import ensure_baseline_reviewed, planner_detections
from kiln_harness_tuner.snapshots import snapshot_memory
from kiln_harness_tuner.status import item_summary, plan_headline
from kiln_harness_tuner.stop_rules import default_stop_rules, noise_flip_rate
from kiln_harness_tuner.sub_agents import (
    KILN_TASK_TOOL_PREFIX,
    MAX_USAGE_DEPTH,
    created_sub_agents,
    project_tool_attachments,
    read_sub_agent,
    sub_agent_tool_ids,
    tool_ids_of,
    wrapped_tool_lock_refusal,
)
from kiln_harness_tuner.thin_evidence import (
    MIN_DIFFERING_ITEMS,
    TargetEvidence,
    differing_items,
    is_thin,
    target_evidence,
    unverified_reason,
)
from kiln_harness_tuner.trainset import compute as compute_train_set
from kiln_harness_tuner.trainset import measurement_items
from kiln_harness_tuner.viability import (
    drop_settled_rescreens,
    initial_screen_request,
    load_prior_screening,
    run_screening_round,
    settled_survivors,
)

logger = logging.getLogger(__name__)


def time_limit_detail(waves_done: int, wrapped: bool) -> str:
    """The `exit` event's `detail` when the time limit ended the run: `finished
    wave 3, then the wrap-up`, or `finished wave 3; no wrap-up: nothing to
    merge` when the wrap-up planner found nothing pooled. `waves_done` is the
    last normal wave, the one in flight at the limit (0: none, the limit came
    during setup). The run screen, the plain log and the report show it as it
    is."""
    after = "setup" if waves_done < 1 else f"wave {waves_done}"
    if wrapped:
        return f"finished {after}, then the wrap-up"
    return f"finished {after}; no wrap-up: nothing to merge"


# One long backoff after a tripped wave, then continue.
TRIPWIRE_BACKOFF_SECS = 300.0
# Promotion apply writes: up to 3 calls with 20s backoff; exhaustion is fatal.
PROMOTION_WRITE_ATTEMPTS = 3
PROMOTION_WRITE_BACKOFF_SECS = 20.0


class EventLog(Protocol):
    """Minimal audit-event surface (wave_log.py implements it)."""

    def event(self, kind: str, **fields: object) -> None: ...


class NullLog:
    def event(self, kind: str, **fields: object) -> None:
        del kind, fields


class SpendMeter:
    """An EventLog sink that accumulates `spend` events into a running total
    — wired into the fan-out beside the
    tracker so the loop can enforce `--budget-usd` at wave boundaries without
    reaching into the UI tracker.

    `total` is the spend that counts toward `--budget-usd`: everything but
    the agent lane. The agent sessions run on the agent CLI's own account,
    so their cost is not counted, for every agent CLI. Their tokens are
    summed in `agent_tokens`, for information only."""

    def __init__(self) -> None:
        self.total = 0.0
        # The agent sessions' tokens: a rough count, not in the budget.
        self.agent_tokens = 0
        # The provider lane alone — what spend reconciliation
        # compares with the records (`kiln_harness_tuner.reconcile`).
        self.provider_total = 0.0
        self.unsaved_sample_cost = 0.0

    def event(self, kind: str, **fields: object) -> None:
        if kind != "spend":
            return
        lane = fields.get("lane") or lane_for_source(str(fields.get("source")))
        if lane == SUBSCRIPTION_LANE:
            tokens = fields.get("tokens")
            if isinstance(tokens, int) and not isinstance(tokens, bool):
                self.agent_tokens += tokens
            return
        cost = fields.get("cost_usd")
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            self.total += float(cost)
            if lane == PROVIDER_LANE:
                self.provider_total += float(cost)
                if fields.get("source") == "python_tool_sample":
                    self.unsaved_sample_cost += float(cost)


# Coverage floor default: a val fill
# whose stored coverage sits below this makes its candidate ineligible for
# promotion this wave. 0.95 matches the caution threshold the analyzer/promote
# skills already grade at ("sub-~95% coverage ⇒ graded caution").
DEFAULT_COVERAGE_FLOOR = 0.95


@dataclass
class Ctx:
    """Plain wiring object, built once in cli.py — not a schema, never
    serialized. `clock`/`sleep` injectable for the deadline/backoff tests."""

    dispatch: AgentDispatcher
    kiln: KilnApi
    memory: MemoryWriter
    analyzer: Analyzer
    target: TargetBlock
    log: EventLog = field(default_factory=NullLog)
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    # Seam (report.py): given (ctx, exit_reason), writes and returns
    # the report. None → orchestrate returns the exit reason.
    write_report: Callable[[Ctx, str], Awaitable[str]] | None = None
    # Agent-free report path: renders the
    # code-only fallback report. Used on fatal/circuit-break exits, where a
    # report agent may be unable to run (or spending on one is wrong) — a
    # report always ships, whatever the exit.
    write_fallback: Callable[[Ctx, str], Awaitable[str]] | None = None
    # The promotion gate's machine-enforced coverage floor.
    coverage_floor: float = DEFAULT_COVERAGE_FLOOR
    # --budget-usd. None = no cost ceiling (the historical behavior).
    budget_usd: float | None = None
    spend: SpendMeter | None = None
    # What the candidates being measured still may spend, so
    # measurements running side by side size their caps against the same
    # run budget only once (`kiln_harness_tuner.budget`, **Held**).
    budget_holds: BudgetHolds = field(default_factory=BudgetHolds)
    # Where the run's memory snapshots go (runs/<id>/snapshots);
    # None = keep none. The dispatcher keeps its own step records beside them.
    run_dir: Path | None = None
    # Who decides a ONE-candidate gate. "auto" = the code rule
    # (`decide_single_candidate`) — a yes/no question the val table already
    # answers; the promote agent is dispatched only to RANK two or more.
    # "always" = dispatch the agent for every gate (`--gate-agent always`).
    gate_agent: str = "auto"
    # The kickoff guidance, verbatim — every agent that makes a decision the
    # guidance can settle receives it (the planner and the promotion
    # gate; without it the gate escalates on an OPEN constraint the
    # guidance had answered).
    guidance: str = ""
    probe_tool_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # The dispatcher's agent-session cap (None = unlimited) and, per
    # technique, the (tokens, secs) of every build this run — both go to the
    # planner so it can see idle capacity and price a second arm.
    max_concurrent_agents: int | None = None
    build_samples: dict[str, list[tuple[int, float]]] = field(default_factory=dict)
    # Every probe answered this run, newest last —
    # the reconnaissance battery's and each wave's; fed to every planning
    # call. `recon` runs the battery at setup (cli default on; tests off).
    probe_answers: list[ProbeAnswer] = field(default_factory=list)
    recon: bool = False
    # `objective`: `--objective` ("quality" | "speed").
    #   `model_policy`: `--model-policy`, loaded; None = every model allowed.
    #   `keep_model`: `--models keep` (the quality default) with no policy
    #   file. At start-up `pin_baseline_model` turns it into a policy of the
    #   baseline's one pair, here and in the run directory for trusted build workflows.
    #   `quarantine_root`: where the start-up quarantine moves stored val/test
    #   results — a tree the read fence denies. cli.py always sets it; None
    #   skips the pass (other unit tests).
    #   `train_set_path`: where the run's TRAIN item set goes for the loop
    #   (`trainset`) — written before the first dispatch.
    #   `policy_exempt_rcs`: the baseline chain, measured whatever its model —
    #   it is the operator's starting point, and every promotion after it is
    #   checked. Kept current each wave.
    objective: str = "quality"
    model_policy: ModelPolicy | None = None
    keep_model: bool = False
    # What the owner stated at the start (`restrictions.py`).
    #   `model_restrictions`: its rules on models. A policy file and
    #   `--models any` carry them in `model_policy` from the start;
    #   `pin_baseline_model` adds them to the policy of `--models keep`.
    #   `tool_lock`: the tools that must not change, with the baseline's
    #   tools (`lock_baseline_tools`).
    restrictions: Restrictions = field(default_factory=Restrictions)
    model_restrictions: tuple[Restriction, ...] = ()
    tool_lock: ToolLock = field(default_factory=ToolLock)
    # `--models keep` on a baseline whose pair could not be read: the
    # policy holds the restrictions alone, and the planner still gets the
    # baseline's model alone (`_allowed_models`).
    keep_unpinned: bool = False
    _rc_lock_refusals: dict[str, str | None] = field(default_factory=dict)
    # `model_catalog`: the run's catalogue snapshot (`model_catalog`), as
    #   written to the run directory; None = not fetched (other unit tests).
    #   `run_started_at`: the run's start, the date the old-model detector
    #   measures a release date against.
    model_catalog: Catalog | None = None
    run_started_at: datetime | None = None
    quarantine_root: Path | None = None
    train_set_path: Path | None = None
    missing_active_evals: set[str] = field(default_factory=set)
    # The active evals whose config Kiln can't load (eval id -> its name and
    # Kiln's reason), set by setup: the whole run leaves them out.
    #   `unloadable_eval_ids`: every eval setup found Kiln can't load, active
    #   or not — a read that loads its config would fail the same way.
    unloadable_evals: dict[str, tuple[str, str]] = field(default_factory=dict)
    unloadable_eval_ids: frozenset[str] = frozenset()
    policy_exempt_rcs: set[str] = field(default_factory=set)
    # `measure_baseline_first`: measure the baseline on train
    #   (every active eval, the full split) at setup when its stored rows do
    #   not cover the split, so wave 1's planner has eval sizes and — under
    #   speed — a timed baseline. cli.py sets it; other tests
    #   leave it off. `baseline_speed`: rc id -> its judge-free timing on the
    #   fixed speed sample (one timing per baseline, reused every wave).
    measure_baseline_first: bool = False
    # Seconds between the setup measurement's progress lines.
    progress_interval_secs: float = 30.0
    opening_screen: bool = False  # cli: on; the speed/cost opening round
    # The screening phase: every round's results this run,
    # survivors screened on every eval (rc id -> round), rounds this wave.
    screen_results: list[ScreenResult] = field(default_factory=list)
    screened_rcs: dict[str, int] = field(default_factory=dict)
    # Earlier runs' screening results, loaded at run start
    # (`viability.load_prior_screening`), and code's notes on this wave's
    # screening requests.
    prior_screen_results: list[ScreenResult] = field(default_factory=list)
    # Arms the residual-minibatch gate stopped this run, for the
    # planner (`schemas.ResidualMiss`).
    residual_misses: list[Any] = field(default_factory=list)
    # This run's arms with their item-level predictions graded on train
    # rows, for the planner (`schemas.PredictionGrade`).
    graded_predictions: list[Any] = field(default_factory=list)
    # Candidates the gate blocked this run for copying eval
    # text, for the planner (`schemas.GateBlock`).
    gate_blocks: list[GateBlock] = field(default_factory=list)
    # rc id -> the experiment records of each gate of this run where that
    # rc's val evidence had holes (`_val_holes`) that count against it. It
    # bounds the re-gating of an rc whose val measurement fails each time
    # (`HOLED_GATE_LIMIT`). The side rule applies to the eval fills only: a
    # fill hole that is all on the baseline side does not count, until the
    # baseline's own count below reaches the limit. A speed or cost hole (a
    # paired pass that is missing or `incomplete`) is never put on a side,
    # and always counts against the candidate.
    holed_gates: dict[str, list[str]] = field(default_factory=dict)
    # Baseline rc id -> the count of gates of this run where its val fills
    # had a hole (a failed fill, a baseline-side coverage under the floor).
    baseline_holed_gates: dict[str, int] = field(default_factory=dict)
    # The experiment records that the bound stamped `— REJECTED AT VAL`
    # (both writes landed). The bound writes again only the others.
    bound_stamped: set[str] = field(default_factory=set)
    screening_notes: list[str] = field(default_factory=list)
    screen_rounds_this_wave: int = 0
    screen_round_count: int = 0
    baseline_cost: dict[str, LatencyComparison | None] = field(default_factory=dict)
    baseline_speed: dict[str, LatencyComparison | None] = field(default_factory=dict)
    baseline_speed_sample: dict[str, tuple[tuple[str | None, str], ...]] = field(
        default_factory=dict
    )
    # The drives through eval jobs (`kiln_harness_tuner.job_drives`), made
    # on first use by `driver_for` and kept for the run.
    eval_job_driver: Any = None
    _rc_pairs: dict[str, tuple[str | None, str | None]] = field(default_factory=dict)
    # The sub-agents of each run config (`kiln_harness_tuner.sub_agents`):
    # rc id -> its `kiln_task::` tool ids, and tool id -> the (provider,
    # model) of the run config the tool pins.
    _rc_sub_agent_tools: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _sub_agent_pairs: dict[str, tuple[str | None, str | None]] = field(
        default_factory=dict
    )
    _sub_agent_children: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # The detectability and noise checks (`kiln_harness_tuner.detectability`,
    # `kiln_harness_tuner.noise`).
    #   `detectability_check`: run the free pre-run check after the baseline's
    #   train measurement (cli: on; other tests leave it off).
    #   `min_effect`: `--min-effect`, a fraction of items, or None.
    #   `allow_underpowered`: `--allow-underpowered` — a refusal warns only.
    #   `noise_check_items`: `--noise-check N`, 0 = off. `train_noise`: its
    #   train-only rows, for every planner. `train_split_sizes`: eval id ->
    #   train split size on disk, read once by the check.
    detectability_check: bool = False
    # Audit the baseline's own text for train-specific content
    #   once per baseline (`generality.audit_baseline`; cli: on, unless
    #   `--no-baseline-audit`; other tests leave it off).
    baseline_audit: bool = False
    # What the reference check does with a build that names a
    #   skill or a tool it does not attach (`kiln_harness_tuner.reference_check`):
    #   "warn", "refuse" or "off" (cli `--reference-check`: warn; other
    #   tests leave it off). `reference_findings`: item id -> the
    #   findings for the run config it measures, put on its outcome.
    reference_check: str = "off"
    reference_findings: dict[str, list[str]] = field(default_factory=dict)
    min_effect: float | None = None
    allow_underpowered: bool = False
    noise_check_items: int = 0
    train_noise: list[Any] = field(default_factory=list)
    # The `repeat` items of this run (`kiln_harness_tuner.repeats`):
    #   `repeat_results`, each item whole, and `train_repeats`, their
    #   train-only rows, for every later planner and analyst.
    repeat_results: list[Any] = field(default_factory=list)
    train_repeats: list[Any] = field(default_factory=list)
    train_split_sizes: dict[str, int] | None = None
    # The stored eval-run files read from disk for the queue's
    # fragility order (`measure.stored_rows_on_disk`), by path, so a file is
    # read once per run.
    eval_run_index: dict[str, Any] = field(default_factory=dict)
    # `model_preflight` (`kiln_harness_tuner.model_preflight`): run one
    #   test call per model the run may use before the baseline measurement
    #   (cli: on, unless `--skip-model-preflight`; other tests
    #   leave it off). `flagged_models`: (provider, model) -> why the
    #   preflight flagged it (a hard failure only); such a model is left out
    #   of `allowed_models`, of every screening round and of every
    #   measurement (`require_policy`) this run.
    model_preflight: bool = False
    flagged_models: dict[tuple[str, str], str] = field(default_factory=dict)
    # Each drop's line, oldest first: every later planner reads them
    #   (`BatchPlanInput.dropped_eval_items`), so it knows they never ran.
    dropped_eval_lines: list[str] = field(default_factory=list)
    # The defect guard (`items.apply_defect_guard`): each line of what it
    #   did to a plan of this run, oldest first, for every later planner
    #   (`BatchPlanInput.defect_guard_lines`). `external_defects`: the open
    #   defect records at the last read that worked, used when a read fails.
    defect_guard_lines: list[str] = field(default_factory=list)
    external_defects: list[ExternalDefect] = field(default_factory=list)
    # The smell detectors in code (`kiln_harness_tuner.smells`): the
    #   detections of the present baseline, for every planner, and the rc
    #   they were run on. Run again when a promotion moves the baseline.
    detections: list[Detection] = field(default_factory=list)
    detected_rc_id: str | None = None
    # The detectors whose answer on that baseline is sure: each ran with no
    #   error and could read what it needs. Only such a detector shows that
    #   its smell is absent (`smells.run.close_earlier_smell_issues`).
    sure_detectors: frozenset[str] = frozenset()
    # The check of the spread of labels (`kiln_harness_tuner.label_spread`):
    #   what it knows about the task (the label fields and the expected
    #   labels of the train items), read from disk one time, and the train
    #   eval inputs it may count. None until the first read.
    label_setup: LabelSetup | None = None
    label_train_ids: frozenset[str] = frozenset()
    label_spread_said: set[str] = field(default_factory=set)  # the run
    #   configs whose collapsed row already has its line on the terminal
    # The baseline reviewer (`smells.ensure_baseline_reviewed`): once for each
    #   baseline, after the detectors (cli: on, unless `--no-design-review`;
    #   other tests leave it off). `reviewed_rc_id`: the baseline the step
    #   last ran on. `baseline_reviews`: each review, for the report, and
    #   for each planner its reading of each detection.
    baseline_review: bool = False
    reviewed_rc_id: str | None = None
    baseline_reviews: list[BaselineReview] = field(default_factory=list)
    # Promotion on a tie (`kiln_harness_tuner.tie`). `tie_stances`: run
    #   config id -> the technique document that its build named, and that
    #   document's phrase, read by code. `tie_promotions`: the promotions
    #   on a tie that this run applied (limit `tie.MAX_TIE_PROMOTIONS`).
    #   `knowledge_base`: the knowledge skill, loaded on first use (False
    #   when it could not be read).
    tie_stances: dict[str, tie.TechniqueStance] = field(default_factory=dict)
    tie_promotions: int = 0
    knowledge_base: Any = None
    # The questions to the owner (`owner_questions.settle_owner_questions`):
    #   once for each baseline, after the design review. `ask_owner`: the
    #   display that can show them and wait (the terminal app, unless
    #   `--no-interaction`); None = the run cannot ask, so each question is
    #   recorded as open. `owner_decisions`: every
    #   owner question of the task with its answer or `open`, for each
    #   planner. `owner_questions_rc_id`: the baseline the step last ran on.
    ask_owner: OwnerAsker | None = None
    owner_decisions: list[OwnerDecision] = field(default_factory=list)
    unsaved_owner_answer_keys: set[str] = field(default_factory=set)
    owner_questions_rc_id: str | None = None
    use_train_labels_for_open_questions: bool = True
    policy_train_ids: frozenset[str] = frozenset()

    def book_sample_usage(self, usage: MessageUsage) -> None:
        self.log.event(
            "spend",
            source="python_tool_sample",
            lane=PROVIDER_LANE,
            cost_usd=usage.cost or 0.0,
            tokens=usage.total_tokens or 0,
        )

    def may_test_open_policy(self, baseline_rc_id: str) -> bool:
        return (
            self.use_train_labels_for_open_questions
            and self.owner_questions_rc_id == baseline_rc_id
        )


async def orchestrate(ctx: Ctx, user_guidance: str, timeout_mins: int = 180) -> str:
    """Run the loop; ALWAYS exits through a report.

    Exit paths:
    - clean loop exit → the agent-written report (`ctx.write_report`);
    - `ProviderQuotaError` (the circuit breaker) → the code-only fallback
      report, exit reason `quota_exhausted`, returned without raising — the
      operator message carries the provider's own remedy hint;
    - any other exception → the fallback report (best-effort, only once a
      wave has started), an `exit` event with `fatal:<type>`, then re-raise.
      every termination leaves both an `exit` event and a report.
    """
    inner_log = ctx.log
    ctx.log = _ReconcileBeforeExit(inner_log, ctx)
    try:
        return await _orchestrate(ctx, user_guidance, timeout_mins)
    finally:
        ctx.log = inner_log


class _ReconcileBeforeExit:
    """The run's event log, with spend reconciliation in front of the first
    `exit` event: whichever of the exits fires — the loop's own,
    the quota breaker, a fatal error, an interrupt — the records are priced
    and the gap booked first, so the exit line and the report carry the
    reconciled figure (`kiln_harness_tuner.reconcile`). The memory lines no
    session end forwarded (a cancelled session has no end) go out there
    too."""

    def __init__(self, inner: EventLog, ctx: Ctx):
        self._inner = inner
        self._ctx = ctx
        self._done = False

    def event(self, kind: str, **fields: object) -> None:
        if kind == "exit" and not self._done:
            self._done = True
            reconcile(self._ctx, when="exit")
        self._inner.event(kind, **fields)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


async def _orchestrate(ctx: Ctx, user_guidance: str, timeout_mins: int) -> str:
    deadline = ctx.clock() + timeout_mins * 60
    ctx.guidance = user_guidance
    ctx.log.event(
        "run_start",
        tracks_applied_promotions=True,
        timeout_mins=timeout_mins,
        # `deadline` is in Ctx.clock (monotonic) units — the tracker's input
        # (its clock must share the domain, see RunStatusTracker); the ISO
        # twin exists for the wave-log audit trail, where a raw monotonic
        # float is uninterpretable.
        deadline=deadline,
        deadline_iso=(datetime.now() + timedelta(minutes=timeout_mins)).isoformat(),
        budget_usd=ctx.budget_usd,
        objective=ctx.objective,
        model_policy=ctx.model_policy.summary() if ctx.model_policy else None,
        use_train_labels_for_open_questions=ctx.use_train_labels_for_open_questions,
    )
    progress = _RunProgress()
    try:
        exit_reason = await _run_loop(ctx, user_guidance, deadline, progress)
    except ProviderQuotaError as exc:
        exit_reason = "quota_exhausted"
        if exc.usage is not None:
            # The session(s) that hit the wall still cost money (review
            # Book them before the exit, like any dispatch.
            ctx.log.event(
                "spend",
                source="circuit_breaker",
                lane=SUBSCRIPTION_LANE,
                tokens=exc.usage.tokens,
            )
        stop_line = quota_stop_line(exc.error.error_class, exc.error.detail)
        ctx.log.event("provider_quota", line=stop_line, detail=exc.error.detail)
        await _close_sub_agents_safely(ctx)
        ctx.log.event("exit", reason=exit_reason, detail=exc.error.detail)
        logger.error("%s", stop_line)
        logger.error(
            "run circuit-broken (%s) — stop spending, fix the provider, then "
            "re-run: %s",
            exc.error.error_class,
            exc.error.detail,
        )
        if ctx.write_fallback is not None:
            return await ctx.write_fallback(ctx, exit_reason)
        return exit_reason
    except Exception as exc:
        reason = f"fatal:{type(exc).__name__}"
        await _close_sub_agents_safely(ctx)
        ctx.log.event("exit", reason=reason, detail=str(exc)[:500])
        logger.error("run died on a fatal error: %r", exc)
        if progress.waves_started and ctx.write_fallback is not None:
            try:
                await ctx.write_fallback(ctx, reason)
            except Exception as report_exc:  # the report must not mask the fatal
                logger.error("fallback report also failed: %r", report_exc)
        raise
    except BaseException:
        # Ctrl-C / cancellation: leave an exit event in the audit trail, but
        # no report — the operator asked us to stop NOW.
        ctx.log.event("exit", reason="interrupted")
        raise
    await _close_sub_agents_safely(ctx)
    try:
        await close_rag_configs(ctx)
    except Exception as exc:  # the report must still be written
        ctx.log.event("rag_configs_unclosed", error=repr(exc)[:200])
    if ctx.write_report is not None:  # report seam (report.py)
        return await ctx.write_report(ctx, exit_reason)
    return exit_reason


@dataclass
class _RunProgress:
    """How far the loop got — read by orchestrate's fatal handler (a report
    stub for a run that died in preflight would be noise)."""

    waves_started: int = 0


async def _run_loop(
    ctx: Ctx, user_guidance: str, deadline: float, progress: _RunProgress
) -> str:
    # Pre-flight, voiced: these opening steps run after run_start, so the UIs
    # have a header to hang the lines under. That starts the budget a few
    # seconds earlier — the pre-flight reads are cheap REST calls.
    #
    # Order: the MCP-lane preflight comes FIRST because the
    # setup phase dispatches agents — a broken lane must fail before that, not
    # during it — and the janitor + baseline read come AFTER setup, because
    # the `baseline` record setup may have just seeded has to be visible to
    # this same run.
    #
    # Quarantine held-out results and freeze train membership before the
    # first role connection verifies its tools and procedure without model spend.
    run_quarantine(ctx)
    ctx.analyzer.rc_guard = lambda rc_id: require_policy(ctx, rc_id)
    preflight_started = ctx.clock()
    ctx.log.event(
        "phase_start",
        name="preflight",
        label="Preflight: verifying the tuner agent’s Kiln connection…",
    )
    try:
        preflight_usage = await ctx.dispatch.preflight()
    except Exception:
        ctx.log.event("preflight_failed")
        raise
    finally:
        ctx.log.event(
            "phase_end",
            name="preflight",
            elapsed_secs=ctx.clock() - preflight_started,
        )
    # Durable wave-log evidence the lane was proven, symmetric with
    # `baseline_found`/`janitor` (the transient phase events are UI-facing).
    ctx.log.event(
        "preflight", kiln_host=ctx.target.kiln_host, tokens=preflight_usage.tokens
    )
    ctx.log.event(
        "spend",
        source="preflight",
        lane=SUBSCRIPTION_LANE,
        tokens=preflight_usage.tokens,
    )
    # The setup phase: seed the baseline record, sync the
    # issue store against the task's evals, audit the splits. On a cold
    # project the description fan-out is a multi-minute silence (one session
    # per active eval — 28 on a wide task), so it gets a phase with a
    # ticker like every other quiet stretch; on a warm one it is a handful of
    # REST reads. try/finally for the same reason planning has it: a fatal
    # setup error must not leave a dangling phase_start. The returned
    # SetupReport is deliberately unused here — it reaches `RunStatus` (and
    # from there the UIs and the report) on the `setup_sync`/`setup_ok`
    # event, the same way every other pre-flight step reports itself.
    setup_started = ctx.clock()
    ctx.log.event(
        "phase_start",
        name="setup",
        label="Setup: syncing the baseline and issue memories with the task's evals…",
    )
    try:
        await run_setup(ctx)
    finally:
        ctx.log.event(
            "phase_end", name="setup", elapsed_secs=ctx.clock() - setup_started
        )
    stamped = await ctx.memory.janitor_abandoned_experiments()
    ctx.log.event("janitor", count=len(stamped), memory_ids=stamped)
    # Fail-fast — after setup, which seeds the record on a cold task. It
    # can no longer fire there, and stays as the invariant's enforcement point
    # (defence in depth: it still catches a record deleted mid-run).
    startup_record = await ctx.memory.require_baseline_record()
    # The record's overview is free prose, so the event carries the id alone
    # — piping unbounded prose into a fixed CLI line would rebuild the format
    # coupling the split just removed. Cold-start provenance reaches the
    # human through setup's own `baseline_seeded` line; the record itself is
    # one read away.
    ctx.log.event("baseline_found", rc_id=ctx.memory.baseline_rc_id(startup_record))
    # What earlier runs screened — for the planner's table, and
    # so a survivor already screened on every eval skips arm viability.
    await load_prior_screening(ctx)
    ctx.policy_exempt_rcs.update(
        [
            ctx.memory.baseline_rc_id(startup_record),
            *ctx.memory.baseline_lineage(startup_record),
        ]
    )
    await pin_baseline_model(ctx, ctx.memory.baseline_rc_id(startup_record))
    await _note_baseline_policy(ctx, ctx.memory.baseline_rc_id(startup_record))
    await lock_baseline_tools(ctx, ctx.memory.baseline_rc_id(startup_record))
    # One cheap test call per model the run may use, before the
    # baseline measurement and every wave spend. A failed model is flagged
    # and left out of screening; a failed baseline model stops the start.
    if ctx.model_preflight:
        await run_model_preflight(ctx, ctx.memory.baseline_rc_id(startup_record))
    await prepare_baseline(ctx, ctx.memory.baseline_rc_id(startup_record))
    # The generality check reads only what a build adds, so the
    # baseline's own text is audited once here; a leak becomes a scrub issue
    # the first planner reads. It never stops the run.
    if ctx.baseline_audit:
        await audit_baseline(ctx, ctx.memory.baseline_rc_id(startup_record))
    # Can the evals show a win at all? Free, from the stored
    # train rows and the split sizes on disk; it refuses the run here, before
    # the reconnaissance battery and every wave spend. Then the opt-in paid
    # noise check, whose rows the planner reads as train-side orientation.
    if ctx.detectability_check:
        await run_detectability_check(ctx, ctx.memory.baseline_rc_id(startup_record))
    if ctx.noise_check_items:
        await run_noise_check(ctx, ctx.memory.baseline_rc_id(startup_record))
    if ctx.recon:
        await run_recon(
            ctx, BaselineRef(rc_id=ctx.memory.baseline_rc_id(startup_record))
        )
    if ctx.opening_screen:
        await run_opening_screen(
            ctx, BaselineRef(rc_id=ctx.memory.baseline_rc_id(startup_record))
        )
    wave = 0
    prior_rejected_summary: str | None = None  # None on wave 1
    consecutive_tripwires = 0
    exit_reason = "timeout"
    # Budget honesty: the run's own measured cycle costs feed the budget's
    # wrap-up admission gate — a wave is only started if the budget can be
    # expected to fit it.
    wave_cycle_costs: list[float] = []
    while True:
        wave += 1
        # At every wave boundary the ledger is reconciled with the
        # records, so the budget check below reads the true spend.
        reconcile(ctx, when=f"before wave {wave}", quiet=True)
        # The time limit is checked here, at wave boundaries only. Before it,
        # every wave is a normal wave. The wave in flight at the limit is not
        # cancelled: it ran to its end, promotion gate included. At or after
        # the limit no normal wave starts: this wave is the wrap-up, and it
        # is the last one. Nobody can say beforehand how long a wave takes,
        # so the run does not guess when to wrap up.
        time_up = ctx.clock() >= deadline
        wrap_up = time_up
        # --budget-usd is a real ceiling, not a ledger. At the ceiling the
        # run exits; inside one projected wave of it, the next wave is the
        # wrap-up. Checked at wave boundaries, like the time limit.
        spent = ctx.spend.total if ctx.spend is not None else None
        if ctx.budget_usd is not None and spent is not None:
            if spent >= ctx.budget_usd:
                exit_reason = "budget_exhausted"
                ctx.log.event(
                    "exit",
                    reason=exit_reason,
                    spent_usd=spent,
                    budget_usd=ctx.budget_usd,
                )
                logger.warning(
                    "budget exhausted: $%.2f spent of $%.2f — exiting",
                    spent,
                    ctx.budget_usd,
                )
                break
            if wave_cycle_costs and (ctx.budget_usd - spent < fmean(wave_cycle_costs)):
                wrap_up = True

        # select_baseline (code): fresh read each wave — the prior wave's
        # promotion moves the record. Passes the rc id onward, and nothing
        # else: val metrics live in a different record entirely.
        record = await ctx.memory.require_baseline_record()
        baseline = BaselineRef(rc_id=ctx.memory.baseline_rc_id(record))
        lineage = ctx.memory.baseline_lineage(record)
        ctx.policy_exempt_rcs.update([baseline.rc_id, *lineage])
        # A wrap-up wave has no planner to read a review. Detectors still run
        # to close issues from the lineage that the current baseline resolves.
        await ensure_baseline_reviewed(ctx, baseline, wrap_up=wrap_up, lineage=lineage)
        # What only the owner can decide, from the review and from the
        # earlier runs on the task: asked before wave 1 when the display can
        # ask, recorded as open when it cannot. Each planner gets the
        # answers. It never raises, apart from a quota error.
        await settle_owner_questions(ctx, baseline, wave=wave, wrap_up=wrap_up)

        # The planning dispatch is a full agent session and the run's longest
        # silence (minutes with only the header printed) —
        # phase events give it a start line, a live ticker, and a done line.
        plan_result = await _dispatch_plan(
            ctx,
            wave=wave,
            wrap_up=wrap_up,
            baseline=baseline,
            user_guidance=user_guidance,
            phase="plan",
            prior=prior_rejected_summary,
        )
        plan = plan_result.data
        if plan is None:
            # Planner hard-fail: it's the loop's brain — exit the run.
            exit_reason = "planner_failed"
            ctx.log.event("exit", reason=exit_reason)
            break
        # Code writes the open questions, not the planner.
        written = await ctx.memory.write_open_unknowns(plan.open_questions)
        _emit_open_questions(ctx, wave, "plan", plan.open_questions, written)
        await snapshot_memory(ctx, f"w{wave}-plan-after")
        ctx.screen_rounds_this_wave = 0
        ctx.screening_notes = []
        plan = await _screening_phase(
            ctx,
            plan,
            wave=wave,
            wrap_up=wrap_up,
            baseline=baseline,
            user_guidance=user_guidance,
        )
        if plan is None:
            exit_reason = "planner_failed"
            ctx.log.event("exit", reason=exit_reason)
            break
        # Schema-guaranteed mutually exclusive: a plan with
        # loop_exit has no items, so honoring exit never drops composed work.
        if plan.loop_exit or not plan.items:
            exit_reason = _plan_exit(ctx, plan, time_up, wave)
            break

        if plan.probe_phase:
            # The wave's PROBE PHASE: the planner asked for the
            # answers before it commits arms. Run the probes now (minutes),
            # then plan again with the answers in hand. One phase per wave:
            # a second probe-phase plan runs as an ordinary wave of probes.
            ctx.log.event(
                "wave_start",
                wave=wave,
                should_wrap_up=wrap_up,
                baseline_rc_id=baseline.rc_id,
                plan_headline=f"probe phase — {plan_headline(plan.items)}",
                rejected_summary=plan.rejected_summary,
                items=[item_summary(item) for item in plan.items],
                probe_phase=True,
            )
            await _run_wave(ctx, plan.items, baseline, lineage, wave)
            ctx.log.event("wave_end", wave=wave, probe_phase=True)
            plan_result = await _dispatch_plan(
                ctx,
                wave=wave,
                wrap_up=wrap_up,
                baseline=baseline,
                user_guidance=user_guidance,
                phase="replan",
                prior=plan.rejected_summary,
            )
            plan = plan_result.data
            if plan is None:
                exit_reason = "planner_failed"
                ctx.log.event("exit", reason=exit_reason)
                break
            written = await ctx.memory.write_open_unknowns(plan.open_questions)
            _emit_open_questions(ctx, wave, "replan", plan.open_questions, written)
            await snapshot_memory(ctx, f"w{wave}-replan-after")
            plan = await _screening_phase(
                ctx,
                plan,
                wave=wave,
                wrap_up=wrap_up,
                baseline=baseline,
                user_guidance=user_guidance,
            )
            if plan is None:
                exit_reason = "planner_failed"
                ctx.log.event("exit", reason=exit_reason)
                break
            if plan.loop_exit or not plan.items:
                exit_reason = _plan_exit(ctx, plan, time_up, wave)
                break
            if plan.probe_phase:
                ctx.log.event("probe_phase_repeated", wave=wave)

        ctx.log.event(
            "wave_start",
            wave=wave,
            should_wrap_up=wrap_up,
            baseline_rc_id=baseline.rc_id,
            plan_headline=plan_headline(plan.items),
            rejected_summary=plan.rejected_summary,
            items=[item_summary(item) for item in plan.items],
        )
        progress.waves_started += 1
        outcomes = await _run_wave(ctx, plan.items, baseline, lineage, wave)

        tripped = await check_wave_tripwire(ctx, wave, outcomes)
        consecutive_tripwires = consecutive_tripwires + 1 if tripped else 0
        tripwire_exit = consecutive_tripwires >= 2

        # Wrap-up AND tripped waves included: promotion always runs
        # over what completed (a measured winning merge must not
        # strand behind an infra exit). maybe_promote also emits `wave_end`
        # once the wave's block is final.
        await maybe_promote(ctx, outcomes, record, wave)
        await archive_probe_run_configs(ctx)

        if ctx.spend is not None and spent is not None:
            wave_cycle_costs.append(ctx.spend.total - spent)

        if tripwire_exit:  # double tripwire exits AFTER promotion
            exit_reason = "tripwire"
            ctx.log.event("exit", reason=exit_reason)
            break
        if time_up:  # the wrap-up after the time limit — never a second one
            exit_reason = "timeout"
            ctx.log.event(
                "exit",
                reason=exit_reason,
                detail=time_limit_detail(wave - 1, wrapped=True),
            )
            break
        if wrap_up:  # the budget's wrap-up wave was the last wave
            exit_reason = "wrap_up"
            ctx.log.event("exit", reason=exit_reason)
            break
        if tripped and ctx.clock() < deadline:
            # Long backoff — 5 silent minutes without a phase ticker. Past
            # the time limit there is no backoff: it would only add to the
            # overrun before the wrap-up wave.
            backoff_started = ctx.clock()
            ctx.log.event(
                "phase_start",
                name="tripwire_backoff",
                wave=wave,
                label=(
                    "Tripwire backoff — pausing "
                    f"{int(TRIPWIRE_BACKOFF_SECS) // 60}m before the next wave…"
                ),
            )
            await ctx.sleep(TRIPWIRE_BACKOFF_SECS)
            ctx.log.event(
                "phase_end",
                name="tripwire_backoff",
                wave=wave,
                elapsed_secs=ctx.clock() - backoff_started,
            )
        prior_rejected_summary = plan.rejected_summary  # the one in-context carry

    return exit_reason


def _plan_exit(ctx: Ctx, plan: BatchPlan, time_up: bool, wave: int) -> str:
    """Log the `exit` for a plan with no items (the planner's `loop_exit`, or
    an empty plan) and return the exit reason. After the time limit that plan
    is the wrap-up planner's answer that nothing is pooled to merge: the time
    limit ended the run, and the detail says so."""
    if time_up:
        ctx.log.event(
            "exit",
            reason="timeout",
            detail=time_limit_detail(wave - 1, wrapped=False),
            loop_exit=plan.loop_exit,
        )
        return "timeout"
    reason = plan.loop_exit or "empty_plan"
    ctx.log.event("exit", reason=reason)
    return reason


async def _dispatch_plan(
    ctx: Ctx,
    *,
    wave: int,
    wrap_up: bool,
    baseline: BaselineRef,
    user_guidance: str,
    phase: str,
    prior: str | None,
    after_drop: bool = False,
) -> AgentResult[TuningPlan]:
    """One planning dispatch (a function of its own so the wave's probe phase
    can call it twice — `plan`, then `replan` with the probe answers).

    While eval building is off, code drops each planned item that builds an
    eval. When that leaves a plan with no item, the planner gets one more
    dispatch (`after_drop`), with the dropped lines in its input, so one
    planner mistake does not end the run as `empty_plan`."""
    planning_started = ctx.clock()
    replan = phase == "replan"
    ctx.log.event(
        "phase_start",
        name="planning",
        wave=wave,
        label=(
            f"{'Re-planning' if replan else 'Planning'} "
            f"{'wrap-up ' if wrap_up else ''}wave {wave}"
            f"{' with the probe answers' if replan else ''}… "
            "(a full agent session — typically 3-10 min)"
        ),
    )
    await snapshot_memory(ctx, f"w{wave}-{'re' if replan else ''}plan-before")
    try:
        # Inside the phase, not before it: 1 + N sequential reads that
        # would otherwise be the one stretch of the wave loop with nothing
        # ticking — the shape the phase events exist for. Free reads,
        # refetched per wave.
        (
            eval_sizes,
            baseline_latency,
            detect_rows,
            train_runs,
        ) = await _eval_train_sizes_and_latency(ctx, baseline.rc_id)
        label_spreads, label_spread_note = await baseline_label_spreads(
            ctx, baseline.rc_id, train_runs
        )
        baseline_cost = None
        if is_efficiency(ctx.objective):
            # The fair numbers: the baseline driven judge-free on the fixed
            # speed sample, the same items every arm is later timed on.
            baseline_latency = await ensure_baseline_speed(ctx, baseline.rc_id)
            baseline_cost = ctx.baseline_cost.get(baseline.rc_id)
        lever_attempts = await _lever_attempts(ctx)
        external_defects = await _external_defects(ctx)
        rejected_ideas = await _rejected_ideas(ctx, wave)
        models = await _allowed_models(ctx, baseline.rc_id)
        result = await call_with_retries(
            ctx.dispatch.batch_plan,
            BatchPlanInput(
                guidance=user_guidance,
                owner_answers=planner_owner_answers(ctx.owner_decisions),
                open_owner_questions=planner_open_questions(ctx.owner_decisions),
                use_train_labels_for_open_questions=ctx.may_test_open_policy(
                    baseline.rc_id
                ),
                baseline=baseline,
                should_wrap_up=wrap_up,
                eval_sizes=eval_sizes,
                lever_attempts=lever_attempts,
                rejected_ideas=rejected_ideas,
                prior_rejected_summary=prior,
                max_concurrent_agents=ctx.max_concurrent_agents,
                lever_costs=lever_costs(ctx),
                probe_results=list(ctx.probe_answers),
                phase=phase,  # type: ignore[arg-type]
                objective=ctx.objective,  # type: ignore[arg-type]
                speed_rule=(
                    speed_rule_text(ctx.objective)
                    if is_efficiency(ctx.objective)
                    else None
                ),
                baseline_latency=baseline_latency,
                baseline_cost=baseline_cost,
                screening_results=list(ctx.screen_results),
                prior_screening_results=list(ctx.prior_screen_results),
                settled_survivors=settled_survivors(
                    [*ctx.prior_screen_results, *ctx.screen_results]
                ),
                screening_notes=list(ctx.screening_notes),
                residual_misses=list(ctx.residual_misses),
                graded_predictions=list(ctx.graded_predictions),
                gate_blocks=list(ctx.gate_blocks),
                measurement_prices=await measurement_prices(
                    ctx, baseline.rc_id, remaining_run_budget(ctx)
                ),
                screen_rounds_left=max(
                    MAX_SCREEN_ROUNDS_PER_WAVE - ctx.screen_rounds_this_wave, 0
                ),
                default_stop_rules=default_stop_rules(
                    ctx.objective,
                    noise_rate=noise_flip_rate(ctx.train_noise),
                ),
                model_policy=(ctx.model_policy.summary() if ctx.model_policy else None),
                restrictions=ctx.restrictions.statements(),
                restriction_limits=ctx.restrictions.limits(),
                locked_tools=list(ctx.restrictions.locked_tools),
                allowed_models=models,
                flagged_models=[
                    f"{provider}/{model}: {reason}"
                    for (provider, model), reason in ctx.flagged_models.items()
                ],
                train_detectability=detect_rows,
                train_noise=list(ctx.train_noise),
                train_repeats=list(ctx.train_repeats),
                dropped_eval_items=list(ctx.dropped_eval_lines),
                detections=planner_detections(
                    ctx.detections, ctx.baseline_reviews, ctx.detected_rc_id
                ),
                external_defects=external_defects,
                defect_guard_lines=list(ctx.defect_guard_lines),
                label_spreads=label_spreads,
                label_spread_note=label_spread_note,
            ),
            backoffs=LOOP_DISPATCH_BACKOFFS,
            sleep=ctx.sleep,
            log=ctx.log,
            source="batch_plan",
        )
    finally:
        # try/finally: a dispatcher raise or Ctrl-C mid-
        # dispatch must not leave a dangling phase_start in the audit
        # trail / the tracker stuck in a phase.
        ctx.log.event(
            "phase_end",
            name="planning",
            wave=wave,
            elapsed_secs=ctx.clock() - planning_started,
        )
    ctx.log.event(
        "spend",
        source="batch_plan",
        lane=SUBSCRIPTION_LANE,
        tokens=result.usage.tokens,
    )
    if result.data is not None:
        _flag_dropped_ideas(ctx, result.data, rejected_ideas, wave)
        # The planner's notes on the baseline failures it read.
        store_failure_notes(
            ctx,
            result.data.failure_notes,
            run_config_id=baseline.rc_id,
            by="batch_plan",
            source=f"w{wave}-{phase}",
        )
        # Every plan the loop runs comes from here, so the wave that follows
        # (and its `wave_start` line) carries only the items that will run.
        kept = drop_eval_building_items(ctx, result.data.items, wave)
        # Before the defect guard: a shortened id must not pass it.
        kept = resolve_item_ids(ctx, kept, wave)
        kept = [
            item
            for item in kept
            if not policy_item_refused(ctx, baseline.rc_id, item, wave)
        ]
        if any(isinstance(i, ExperimentItem) for i in kept):
            # Read again: this planner can have recorded a defect itself.
            kept = apply_defect_guard(ctx, kept, wave, await _external_defects(ctx))
        if kept != result.data.items:
            if not kept and not after_drop:
                ctx.log.event(
                    "plan_all_items_dropped",
                    wave=wave,
                    phase=phase,
                    dropped=len(result.data.items),
                )
                return await _dispatch_plan(
                    ctx,
                    wave=wave,
                    wrap_up=wrap_up,
                    baseline=baseline,
                    user_guidance=user_guidance,
                    phase=phase,
                    prior=prior,
                    after_drop=True,
                )
            result = result.model_copy(
                update={"data": result.data.model_copy(update={"items": kept})}
            )
    return result


MAX_SCREEN_ROUNDS_PER_WAVE = 4


async def _screening_phase(
    ctx: Ctx,
    plan: BatchPlan,
    *,
    wave: int,
    wrap_up: bool,
    baseline: BaselineRef,
    user_guidance: str,
) -> BatchPlan | None:
    """While the plan asks for a screening round (`plan.screen`), code runs
    it and asks the planner again with the table (phase `rescreen`), up to
    `MAX_SCREEN_ROUNDS_PER_WAVE` rounds. Returns the first plan that carries
    items (or exits), or None when a planning call hard-fails. "Screen many,
    commit few": nothing here measures an arm; survivors become arms only
    when the planner commits them."""
    while plan.screen is not None:
        if ctx.screen_rounds_this_wave >= MAX_SCREEN_ROUNDS_PER_WAVE:
            ctx.log.event(
                "screening_cap",
                wave=wave,
                line=(
                    f"screening: the wave's {MAX_SCREEN_ROUNDS_PER_WAVE}-round cap"
                    " is reached — the plan's screening request is dropped"
                ),
            )
            return plan.model_copy(update={"screen": None})
        ctx.screen_rounds_this_wave += 1
        # A survivor settled over two rounds is committed, not
        # screened again — unless the plan says why (`rescreen_reason`).
        request, dropped = drop_settled_rescreens(
            plan.screen,
            settled_survivors([*ctx.prior_screen_results, *ctx.screen_results]),
        )
        for line in dropped:
            ctx.screening_notes.append(line)
            ctx.log.event("screen_candidate_dropped", wave=wave, line=line)
        if request is not None:
            ctx.screen_round_count += 1
            results = await run_screening_round(
                ctx, request, baseline.rc_id, ctx.screen_round_count
            )
            ctx.screen_results.extend(results)
        replanned = await _dispatch_plan(
            ctx,
            wave=wave,
            wrap_up=wrap_up,
            baseline=baseline,
            user_guidance=user_guidance,
            phase="rescreen",
            prior=plan.rejected_summary,
        )
        if replanned.data is None:
            return None
        plan = replanned.data
        written = await ctx.memory.write_open_unknowns(plan.open_questions)
        _emit_open_questions(ctx, wave, "rescreen", plan.open_questions, written)
    return plan


def _emit_open_questions(
    ctx: Ctx,
    wave: int,
    phase: str,
    questions: list[OpenUnknown],
    constraint_ids: list[str],
) -> None:
    """The planner's open questions, as written: each question in the
    form memory stores it, and the id of its constraint record. A repeated
    question names the same record (`write_open_unknowns` patches it), and
    a hold names it too (`hold_recorded.constraint_id`). No event for an
    empty list."""
    if not questions:
        return
    ctx.log.event(
        "open_questions",
        wave=wave,
        phase=phase,
        questions=[
            {
                "question": canonical_question(q.question),
                "default_assumed": q.default_assumed,
                "gates": q.gates,
                "reask_when": q.reask_when,
                "constraint_id": constraint_id,
            }
            for q, constraint_id in zip(questions, constraint_ids, strict=False)
        ],
    )


async def run_opening_screen(ctx: Ctx, baseline: BaselineRef) -> None:
    """Under speed or cost, the run opens with one screening round: the
    baseline's own model at every thinking level the provider offers below
    the current one. Thinking levels are candidate variants, measured in
    code — never probed."""
    if not is_efficiency(ctx.objective):
        return
    try:
        props = await _parent_props(ctx, baseline.rc_id)
    except (ProbeSetupError, KilnError) as exc:
        ctx.log.event("opening_screen_skipped", reason=str(exc)[:300])
        return
    if ctx.model_policy is not None:
        refusal = ctx.model_policy.refusal(
            props.get("model_provider_name"), props.get("model_name")
        )
        if refusal is not None:
            # The policy forbids the baseline's own model as a candidate, so
            # none of its thinking levels can be screened, and screening them
            # would record dead ends for nothing. The
            # planner opens with the allowed models instead.
            ctx.log.event("opening_screen_skipped", reason=f"baseline model: {refusal}")
            return
    levels = await thinking_levels(
        ctx, props.get("model_provider_name"), props.get("model_name")
    )
    request = initial_screen_request(props, levels)
    if request is None:
        ctx.log.event(
            "opening_screen_skipped",
            reason=f"no lower thinking level offered (levels: {levels})",
        )
        return
    ctx.screen_round_count += 1
    ctx.screen_results.extend(
        await run_screening_round(ctx, request, baseline.rc_id, ctx.screen_round_count)
    )


async def run_recon(ctx: Ctx, baseline: BaselineRef) -> None:
    """The setup reconnaissance battery: the standing code
    probes on the baseline, run as wave 0 before the first plan so the
    planner reads facts about this model on this task instead of assuming
    them. Answers land as probe-tagged lessons and in `ctx.probe_answers`.
    A baseline whose properties cannot be read skips the battery with an
    event — never a fatal."""
    try:
        props = await _parent_props(ctx, baseline.rc_id)
    except (ProbeSetupError, KilnError) as exc:
        ctx.log.event("recon_skipped", reason=str(exc)[:300])
        return
    items = recon_items(props, await task_has_output_schema(ctx))
    if not items:
        return
    ctx.log.event(
        "wave_start",
        wave=0,
        should_wrap_up=False,
        baseline_rc_id=baseline.rc_id,
        plan_headline=f"reconnaissance — {plan_headline(items)}",
        rejected_summary="",
        items=[item_summary(item) for item in items],
        probe_phase=True,
    )
    await _run_wave(ctx, items, baseline, [], 0)
    ctx.log.event("wave_end", wave=0, probe_phase=True)


async def _run_wave(
    ctx: Ctx,
    items: list,
    baseline,
    lineage: list[str],
    wave: int,
) -> list[ItemOutcome]:
    """One wave's items, concurrently (eval-job concurrency is capped inside
    the Analyzer — `--max-concurrent-evals`; agent dispatches inside the
    dispatcher). Hard errors (no-degradation rows: 422 missing split,
    direction flag, stats contract, memory-write exhaustion) are fatal —
    the first one cancels the siblings, then raises.

    The time limit does not stop a wave: every item runs to its end, and
    the loop checks the limit at the next wave boundary."""
    # Every item reaches `execute_plan_item` through here, so this is the
    # guard no path around the planner check can pass. A no-op for a plan
    # `_dispatch_plan` already checked.
    items = drop_eval_building_items(ctx, items, wave)
    tasks = [
        asyncio.ensure_future(execute_plan_item(ctx, item, baseline, lineage, wave))
        for item in items
    ]
    # The first hard error cancels the siblings. The run exits on
    # it, so their remaining sessions and jobs were spend on a dead run — the
    # circuit breaker would fire and then wait up to an hour for them.
    error = await first_error_or_done(tasks)
    if error is not None:
        cancelled_ids = [
            item.id for item, task in zip(items, tasks, strict=True) if task.cancelled()
        ]
        ctx.log.event(
            "fatal_cancel", wave=wave, item_ids=cancelled_ids, error=repr(error)
        )
        raise error
    return [task.result() for task in tasks]


async def check_wave_tripwire(ctx: Ctx, wave: int, outcomes: list[ItemOutcome]) -> bool:
    """> half the wave's items failed_infra with the same error_class →
    the wave is aborted. ItemOutcome.status stays honest (`failed_infra` is
    never rewritten); only the experiment memories get `— ABANDONED`."""
    # (outcome, error) pairs, so the non-None narrowing survives the filter
    # (the checker cannot see through a bare truthiness comprehension).
    failed = [
        (o, o.infra_error)
        for o in outcomes
        if o.status == "failed_infra" and o.infra_error is not None
    ]
    if not failed:
        return False
    error_class, count = Counter(error.error_class for _o, error in failed).most_common(
        1
    )[0]
    if count * 2 <= len(outcomes):
        return False
    ctx.log.event("tripwire", wave=wave, error_class=error_class, failed=count)
    for outcome, error in failed:
        if outcome.experiment_memory_id is not None:
            # Each memory names its OWN failure class — a minority-class
            # failure must not be mislabeled with the majority class.
            try:
                await ctx.memory.mark_abandoned(
                    outcome.experiment_memory_id,
                    f"wave tripwire: {error.error_class}",
                )
            except MemoryWriteRefused as exc:
                # A record whose state does not allow the move
                # is logged, never a run kill (the tripwire already decided).
                ctx.log.event(
                    "memory_write_failed",
                    write="mark_abandoned",
                    what="the experiment record's state",
                    item_id=outcome.item.id,
                    exp_mem_id=outcome.experiment_memory_id,
                    error=repr(exc),
                )
    return True


# ---- the two-stage gate and the only val touch ----


@dataclass(frozen=True)
class GateCandidate:
    """One promotion candidate AFTER the two-stage filter. The filter
    guarantees rc_id / experiment_memory_id exist on the outcome; carrying
    them here non-Optional makes that invariant structural — every gate
    function reads the ids without re-proving them (the bare ItemOutcome
    would force Optional-blind reads at every call site)."""

    rc_id: str
    experiment_memory_id: str
    outcome: ItemOutcome


def _evaluation_targets(candidate: GateCandidate) -> list[EvalTarget]:
    """The evals the candidate's experiment set out to move — the code rule's
    targets; every other active eval is a guard."""
    item = candidate.outcome.item
    return item.evaluation_target if isinstance(item, ExperimentItem) else []


async def maybe_promote(
    ctx: Ctx, outcomes: list[ItemOutcome], record: MemoryRecord, wave: int
) -> PromotionDecision | None:
    await snapshot_memory(ctx, f"w{wave}-gate-before")
    try:
        return await _maybe_promote(ctx, outcomes, record, wave)
    finally:
        await snapshot_memory(ctx, f"w{wave}-gate-after")


async def _maybe_promote(
    ctx: Ctx, outcomes: list[ItemOutcome], record: MemoryRecord, wave: int
) -> PromotionDecision | None:
    # Intent (planner) AND measured success (analyzer) — both required.
    # o.result is None for completed eval_only items — the guard is
    # load-bearing; the isinstance guard narrows the union.
    candidates = [
        GateCandidate(
            rc_id=o.rc_id, experiment_memory_id=o.experiment_memory_id, outcome=o
        )
        for o in outcomes
        if isinstance(o.item, ExperimentItem)
        and o.item.promotion_candidate
        and o.result
        and o.result.successful
        and o.rc_id
        and o.experiment_memory_id
    ]
    # A candidate outside the model policy never reaches the val
    # pass, however it was measured on train.
    allowed: list[GateCandidate] = []
    baseline_rc_id = ctx.memory.baseline_rc_id(record)
    nominations = Counter(candidate.rc_id for candidate in candidates)
    for candidate in candidates:
        if nominations[candidate.rc_id] > 1:
            ctx.log.event(
                "promotion_blocked",
                winner_rc_id=candidate.rc_id,
                reasons=[
                    f"Multiple experiments nominated the same run config {candidate.rc_id}."
                ],
            )
            continue
        refusal = policy_evidence_refusal(ctx, baseline_rc_id, candidate.outcome.item)
        if refusal is None:
            refusal = await policy_refusal(ctx, candidate.rc_id)
        if refusal is None:
            allowed.append(candidate)
            continue
        ctx.log.event(
            "promotion_blocked", winner_rc_id=candidate.rc_id, reasons=[refusal]
        )
        logger.warning("gate: %s", refusal)
    candidates = allowed
    if not candidates:
        # No gate — the wave's block (items + tripwire banner) is already
        # final: `wave_end` says so now.
        ctx.log.event("wave_end", wave=wave)
        return None

    # The gate is the wave's other quiet stretch (val fills + a promote_best
    # agent session + the apply writes) — one phase brackets all of it, with
    # try/finally so a fatal apply-write exhaustion still closes the phase.
    gate_started = ctx.clock()
    ctx.log.event(
        "phase_start",
        name="promotion_gate",
        wave=wave,
        label=(
            f"Promotion gate: measuring {len(candidates)} candidate"
            f"{'s' if len(candidates) != 1 else ''} on val…"
        ),
    )
    try:
        return await _run_promotion_gate(ctx, candidates, record)
    finally:
        # `wave_end` BEFORE the gate's phase_end: the promotion banner is
        # set by the time the gate closes. So a display shows the wave's
        # block, banner included, before the gate's done line, in the order
        # the events happened.
        ctx.log.event("wave_end", wave=wave)
        ctx.log.event(
            "phase_end",
            name="promotion_gate",
            wave=wave,
            elapsed_secs=ctx.clock() - gate_started,
        )


def _defer_missing_guards(
    ctx: Ctx, tables: list[CandidateValTable], baseline_rc_id: str
) -> bool:
    if not ctx.missing_active_evals:
        return False
    write_val_summary(ctx, tables)
    _emit_val_tables(ctx, baseline_rc_id, tables)
    ctx.log.event(
        "gate_eval_listing_incomplete", eval_ids=sorted(ctx.missing_active_evals)
    )
    _emit_pooled(ctx, {t.rc_id for t in tables})
    return True


async def _run_promotion_gate(
    ctx: Ctx, candidates: list[GateCandidate], record: MemoryRecord
) -> PromotionDecision | None:
    baseline = BaselineRef(rc_id=ctx.memory.baseline_rc_id(record))
    active = await _active_evals(ctx)
    captured = await ctx.analyzer.membership_snapshot(
        "val", (str(e["id"]) for e, _ in active)
    )
    with ctx.analyzer.limit_measurement("val", captured):
        assembly = await _assemble_val_tables(ctx, candidates, baseline.rc_id, active)
        for table in assembly.tables:
            table._val_membership = captured
        return await _decide_promotion(ctx, candidates, record, baseline, assembly)


async def _decide_promotion(
    ctx: Ctx,
    candidates: list[GateCandidate],
    record: MemoryRecord,
    baseline: BaselineRef,
    assembly: ValAssembly,
) -> PromotionDecision | None:
    tables = assembly.tables
    by_rc = {candidate.rc_id: candidate for candidate in candidates}
    for table in tables:
        candidate = by_rc[table.rc_id]
        if isinstance(candidate.outcome.item, ExperimentItem):
            table.policy_hypotheses = candidate.outcome.item.policy_hypotheses
        table.evaluation_target = _evaluation_targets(candidate)
    if _defer_missing_guards(ctx, tables, baseline.rc_id):
        return None
    await _mark_tie_candidates(ctx, candidates, tables, baseline.rc_id)
    # The fill and coverage holes. Read here, before the integrity checks,
    # because a quote block also sets `ineligible`, and a block is a
    # verdict, not a hole.
    fill_holed = {t.rc_id for t in tables if t.ineligible}
    write_val_summary(ctx, tables)
    await apply_integrity_checks(ctx, tables, baseline.rc_id)
    if _defer_missing_guards(ctx, tables, baseline.rc_id):
        return None
    await _record_gate_blocks(ctx, candidates, tables)
    if is_efficiency(ctx.objective):
        await _speed_val_pass(ctx, tables, baseline.rc_id)
    else:
        # The thin-evidence marks, before the tables are final. A holed
        # table is never marked: a hole is no evidence, and "unverified" is
        # a verdict on the evidence.
        for table in tables:
            _mark_reviewable_fix(table, by_rc[table.rc_id])
        _mark_unverified(ctx, candidates, tables, _val_holes(ctx, tables, fill_holed))
        write_val_summary(ctx, tables)
        # Final here under quality. Under speed and cost the speed pass and
        # the eligibility marks below change the tables first.
        _emit_val_tables(ctx, baseline.rc_id, tables)
    # Holes (a failed fill, coverage under the floor, an incomplete speed
    # or cost pass) block without a verdict: those candidates stay pooled.
    # Only a candidate judged on complete evidence is rejected.
    holed = _val_holes(ctx, tables, fill_holed)
    # A fill hole that is only on the baseline side is not the candidate's:
    # it does not count against the candidate's bound, until the baseline's
    # own holes reach the limit (`_holes_not_counted`). A speed or cost hole
    # is never put on a side, so a candidate that has one is always counted.
    not_counted = _holes_not_counted(ctx, baseline.rc_id, assembly)
    not_counted -= _speed_holes(ctx, tables)
    bounded = await _bound_holed_gates(
        ctx, candidates, holed - not_counted, baseline.rc_id
    )
    # Every other holed candidate stays pooled, whatever path the gate takes
    # below. Each path leaves the holed candidates unstamped.
    _emit_pooled(ctx, holed - bounded)
    # Under --objective quality the gate times nothing. Each
    # row's passive `latency` and `cost` (the stored eval runs) show the
    # speed and the cost. There is no per-request ceiling.
    if is_efficiency(ctx.objective):
        weights = await eval_weights(ctx)
        for table in tables:
            apply_speed_eligibility(table, ctx.objective, weights)
        write_val_summary(ctx, tables)
        _emit_val_tables(ctx, baseline.rc_id, tables)
        rule_decision = (
            decide_speed_gate(tables, ctx.objective, weights)
            if ctx.gate_agent == "auto"
            else None
        )
        # A winner with integrity flags goes to the promotion agent, whose
        # rationale must address them.
        if rule_decision is not None and not await _winner_needs_review(
            ctx, tables, rule_decision, baseline.rc_id
        ):
            decision = rule_decision
            ctx.log.event("promotion_rule", decision=decision, objective=ctx.objective)
            ctx.log.event(
                "promotion",
                winner_rc_id=decision.winner_rc_id,
                rationale=decision.rationale,
                decision=decision,
            )
            if decision.winner_rc_id is None:
                await _record_rejections(
                    ctx, candidates, decision, baseline.rc_id, tables, holed
                )
                return decision
            if not await _apply_checked(ctx, decision, candidates, record, tables):
                return None
            await _record_rejections(
                ctx, candidates, decision, baseline.rc_id, tables, holed
            )
            return decision

    if (
        len(tables) == 1
        and ctx.gate_agent == "auto"
        and not is_efficiency(ctx.objective)
    ):
        issues = await ctx.memory.issues_by_eval()
        decision = decide_single_candidate(
            tables[0], issues, _evaluation_targets(candidates[0])
        )
        ctx.log.event(
            "promotion_rule",
            rc_id=tables[0].rc_id,
            decision=decision,
            skipped=tables[0].skipped,
        )
        if decision is None and tables[0].rc_id in holed:
            # Not a refused winner: its val evidence has holes. The pooled
            # event, or the bound's rejection, already says so.
            return None
        if decision is None and (tables[0].ineligible or not tables[0].per_eval):
            reasons = [e.detail for e in tables[0].errors]
            ctx.log.event(
                "promotion_blocked", winner_rc_id=tables[0].rc_id, reasons=reasons
            )
            logger.warning(
                "promotion blocked: candidate %s has no usable val evidence — %s",
                tables[0].rc_id,
                "; ".join(reasons) or "no rows",
            )
            return None
        if decision is not None and await _winner_needs_review(
            ctx, tables, decision, baseline.rc_id
        ):
            logger.info(
                "promotion gate: %s requires review — dispatching promote_best",
                tables[0].rc_id,
            )
        elif decision is not None:
            # The gate's last step: with no winner on the evidence, code may
            # promote a candidate on a tie.
            decision = await _settle_tie(
                ctx, candidates, tables, baseline.rc_id, decision
            )
            ctx.log.event(
                "promotion",
                winner_rc_id=decision.winner_rc_id,
                rationale=decision.rationale,
                decision=decision,
            )
            if decision.winner_rc_id is None:
                await _record_rejections(
                    ctx, candidates, decision, baseline.rc_id, tables, holed
                )
                return decision
            if not await _apply_checked(ctx, decision, candidates, record, tables):
                return None
            return decision
        logger.info(
            "promotion gate: code rule undecided for %s — dispatching promote_best",
            tables[0].rc_id,
        )

    ranked = tables
    if not is_efficiency(ctx.objective):
        # The thin-evidence floor (`_mark_unverified`): a candidate whose
        # targeted val rows show no win and no loss is not ranked, so no
        # agent promotes on one or two items. When none is left, code
        # decides, and no agent session is paid for.
        ranked = [
            t
            for t in tables
            if t.unverified is None
            and (not _tie_only(t) or _tie_needs_owner_review(ctx))
        ]
        if not ranked:
            decision = unverified_decision(tables)
            ctx.log.event("promotion_rule", decision=decision, unverified=True)
            # Tie wins: a tie-only candidate is still judged, by the tie test.
            decision = await _settle_tie(
                ctx, candidates, tables, baseline.rc_id, decision
            )
            ctx.log.event(
                "promotion",
                winner_rc_id=decision.winner_rc_id,
                rationale=decision.rationale,
                decision=decision,
            )
            if decision.winner_rc_id is not None and await _apply_checked(
                ctx, decision, candidates, record, tables
            ):
                await _record_rejections(
                    ctx, candidates, decision, baseline.rc_id, tables, holed
                )
                return decision
            if decision.winner_rc_id is not None:
                return None
            await _record_rejections(
                ctx, candidates, decision, baseline.rc_id, tables, holed
            )
            return decision

    async def review_current(req: PromotionInput) -> AgentResult[PromotionDecision]:
        if await _val_membership_changed(ctx, ranked[0]):
            return AgentResult(
                status="failed_expected",
                detail="Validation membership changed. Defer the comparison.",
            )
        return await ctx.dispatch.promote_best(req)

    decision_result = await call_with_retries(
        review_current,
        PromotionInput(
            candidates=ranked,
            baseline=baseline,
            guidance=ctx.guidance,
            owner_answers=planner_owner_answers(ctx.owner_decisions),
            open_owner_questions=planner_open_questions(ctx.owner_decisions),
            use_train_labels_for_open_questions=ctx.may_test_open_policy(
                baseline.rc_id
            ),
            objective=ctx.objective,  # type: ignore[arg-type]
        ),
        backoffs=LOOP_DISPATCH_BACKOFFS,
        sleep=ctx.sleep,
        log=ctx.log,
        source="promote_best",
    )
    ctx.log.event(
        "spend",
        source="promote_best",
        lane=SUBSCRIPTION_LANE,
        tokens=decision_result.usage.tokens,
    )
    if decision_result.data is None:
        # Skip promotion — the candidates' wins stay pooled and
        # merge-eligible; a later wave's planner can merge or re-nominate.
        ctx.log.event(
            "promotion_skipped",
            reason=(
                decision_result.error.detail
                if decision_result.error
                else decision_result.detail or "promote_best returned no decision"
            ),
        )
        return None
    decision = decision_result.data
    if decision.winner_rc_id is None and await _val_membership_changed(ctx, ranked[0]):
        ctx.log.event(
            "promotion_skipped",
            reason="Validation membership changed during the promotion review.",
        )
        return None
    reviewed = next((t for t in ranked if t.rc_id == decision.winner_rc_id), None)
    if reviewed is not None and (reviewed.policy_hypotheses or decision.policy_reviews):
        candidate = next(c for c in candidates if c.rc_id == reviewed.rc_id)
        refusal = _policy_review_refusal(
            ctx, baseline.rc_id, candidate, reviewed, decision
        )
        if refusal:
            ctx.log.event(
                "promotion_blocked", winner_rc_id=reviewed.rc_id, reasons=[refusal]
            )
            return None
    # No agent promotes on a tie: whatever the agent returned in these two
    # fields, its decision rests on the evidence. Then the gate's last step:
    # with no winner on the evidence, code may promote a candidate on a tie.
    decision.grounds, decision.technique_id = "evidence", None
    if reviewed is not None and reviewed.reviewable_fix is not None:
        decision.grounds = "reviewed_fix"
        decision.rationale = (
            "Accepted after review of the train fix. The targeted val gain is statistically inconclusive. "
            + decision.rationale
        )
    decision = await _settle_tie(ctx, candidates, tables, baseline.rc_id, decision)
    ctx.log.event(
        "promotion",
        winner_rc_id=decision.winner_rc_id,
        rationale=decision.rationale,
        decision=decision,  # the full model — WaveStatus.promotion
    )
    if decision.winner_rc_id is None:
        # Zero winners is a valid outcome — no promotion writes, but every
        # candidate was still compared and passed over. A candidate with
        # holes was not: it stays pooled.
        await _record_rejections(
            ctx, candidates, decision, baseline.rc_id, tables, holed
        )
        return decision
    winner_table = next((t for t in tables if t.rc_id == decision.winner_rc_id), None)
    if winner_table is not None and winner_table.ineligible:
        # Machine-enforced floor: the agent picked a candidate whose val
        # table has holes (a fill failed, or coverage fell below the floor).
        # The gate may not ship on missing evidence — that could silently
        # change which config ships, in both
        # directions. No promotion, no rejection stamps: the candidates'
        # wins stay pooled and a later wave (with a `remeasure` top-up) can
        # re-nominate on complete evidence. A holed winner also has its
        # pooled event (`_emit_pooled`). This event stays: the `promotion`
        # event above named it the winner, and this one says that the gate
        # refused it.
        reasons = [e.detail for e in winner_table.errors]
        ctx.log.event(
            "promotion_blocked",
            winner_rc_id=decision.winner_rc_id,
            reasons=reasons,
        )
        logger.warning(
            "promotion blocked: winner %s is ineligible on val coverage — %s",
            decision.winner_rc_id,
            "; ".join(reasons) or "no rows",
        )
        return None
    if (
        winner_table is not None
        and decision.grounds == "evidence"
        and _tie_only(winner_table)
    ):
        # A tie-only candidate was not ranked: it cannot win on one or two
        # val items. Only the tie test can promote it.
        ctx.log.event(
            "promotion_blocked",
            winner_rc_id=decision.winner_rc_id,
            reasons=[str(winner_table.tie.gain_unverified)],
        )
        return None
    if winner_table is not None and winner_table.unverified is not None:
        # The thin-evidence floor: the agent picked a candidate that code
        # left out of its ranking (too few val items differ). It can still
        # name the rc from `get_val_summary` or memory, so code refuses it
        # here. No promotion, no rejection stamps, as for a holed winner.
        ctx.log.event(
            "promotion_blocked",
            winner_rc_id=decision.winner_rc_id,
            reasons=[winner_table.unverified],
        )
        logger.warning(
            "promotion blocked: winner %s is unverified on val — %s",
            decision.winner_rc_id,
            winner_table.unverified,
        )
        return None
    if (
        winner_table is not None
        and winner_table.integrity_flags
        and not rationale_addresses(decision.rationale)
    ):
        # Flags handed to the agent must be answered, not
        # ignored. No promotion; the candidates stay pooled.
        reasons = [
            "integrity flags not addressed in the rationale (an 'Integrity:' line)",
            *winner_table.integrity_flags,
        ]
        ctx.log.event(
            "promotion_blocked", winner_rc_id=decision.winner_rc_id, reasons=reasons
        )
        logger.warning(
            "promotion blocked: winner %s has unaddressed integrity flags",
            decision.winner_rc_id,
        )
        return None
    if not await _apply_checked(ctx, decision, candidates, record, tables):
        return None
    # AFTER the apply, and the order matters: a missing rejection stamp is
    # recoverable noise, a missing promotion is not. `baseline` is the
    # PRE-apply rc — what the candidates were actually measured against.
    await _record_rejections(ctx, candidates, decision, baseline.rc_id, tables, holed)
    return decision


# ---- Promotion on a tie ----


async def _mark_tie_candidates(
    ctx: Ctx,
    candidates: list[GateCandidate],
    tables: list[CandidateValTable],
    baseline_rc_id: str,
) -> None:
    """Put on each candidate's table the technique document that its build
    named and that document's phrase (`ctx.tie_stances`, set at the build).
    The quality objective only, and never a merge: a merge names no
    technique. For a `keep` candidate, also why the tie step cannot run for
    it (`_owner_block`). Nothing here is read from val."""
    if is_efficiency(ctx.objective):
        return
    by_rc = {c.rc_id: c for c in candidates}
    for table in tables:
        candidate = by_rc.get(table.rc_id)
        stance = ctx.tie_stances.get(table.rc_id)
        if candidate is None or stance is None:
            continue
        work = getattr(candidate.outcome.item, "work", None)
        if not isinstance(work, FixWork):
            continue
        table.tie = TieCheck(
            technique_id=stance.technique_id, stance=stance.stance, note=stance.note
        )
        if stance.keep:
            if table.policy_hypotheses:
                table.tie.blocked = (
                    "a provisional policy interpretation needs a gain on val"
                )
            else:
                table.tie.blocked, table.tie.blocked_on = await _owner_block(
                    ctx, work.issue_memory_id, baseline_rc_id
                )


async def _owner_block(
    ctx: Ctx, issue_id: str, baseline_rc_id: str
) -> tuple[str, str | None]:
    """Why an open owner question stops a promotion on a tie for an arm on
    `issue_id`, or "" (`kiln_harness_tuner.owner_questions`). A tie gives no
    evidence, and a run must not settle the owner's policy without the
    owner: an arm that picks which of two texts wins can tie on the evals.

    An open question blocks when its smell is the smell of the issue (the
    issue's `smell_<id>` tag), and also when it names no smell, because code
    cannot rule out a link. An issue that cannot be read blocks too."""
    if ctx.owner_questions_rc_id != baseline_rc_id:
        return "the owner's decisions could not be checked for this baseline", None
    try:
        project_holds = await ctx.memory.open_project_constraints()
    except (KilnError, MemoryListShapeError):
        return "the project's open constraints could not be checked", None
    if project_holds:
        hold = project_holds[0]
        return (
            f"an open project constraint needs review ({hold.id}: {hold.overview[:120]})",
            hold.id,
        )
    open_questions = [d for d in ctx.owner_decisions if d.status == "open"]
    if not open_questions:
        return "", None
    try:
        issue = await ctx.memory._get_issue(issue_id)
    except Exception as exc:
        return f"the issue {issue_id} could not be read ({str(exc)[:120]})", None
    smells = {
        t[len(SMELL_TAG_PREFIX) :] for t in issue.tags if t.startswith(SMELL_TAG_PREFIX)
    }
    for d in open_questions:
        if d.question.smell is None or d.question.smell in smells:
            return (
                f"an owner question is open ({d.memory_id or 'not recorded'}:"
                f" {d.question.question[:120]}); a tie does not settle the"
                " owner's policy",
                d.memory_id,
            )
    return "", None


def _tie_needs_owner_review(ctx: Ctx) -> bool:
    return bool(ctx.guidance.strip()) or any(
        d.status == "answered" for d in ctx.owner_decisions
    )


def _tie_open(ctx: Ctx, table: CandidateValTable) -> bool:
    """The tie step can still judge this candidate at this gate: its
    technique says "Keep it.", nothing blocks it, and the run has not used
    its promotions on a tie. Tie wins: such a candidate is judged by the tie
    test, never marked unverified."""
    return (
        table.tie is not None
        and table.tie.stance == "keep"
        and not table.tie.blocked
        and ctx.tie_promotions < tie.MAX_TIE_PROMOTIONS
    )


def _tie_only(table: CandidateValTable) -> bool:
    """A `keep` candidate that the gain test cannot judge (too few val items
    differ): the tie test alone decides it, so no agent ranks it and no
    winner on the evidence can be this one."""
    return table.tie is not None and table.tie.gain_unverified is not None


async def _tie_unmeasured_reasons(
    ctx: Ctx, baseline_rc_id: str, rc_id: str
) -> list[str]:
    """An added RAG tool omits retrieval cost. Sub-agent coverage is checked
    on the paired drives. If the configs cannot be read, refuse the tie."""
    try:
        rows = {str(r.get("id")): r for r in await task_run_configs(ctx)}
    except KilnError as exc:
        ctx.log.event("tie_tools_unreadable", rc_id=rc_id, error=repr(exc)[:200])
        return [f"cost and latency: the run configs could not be read ({exc})"[:300]]
    if rc_id not in rows:
        return ["cost and latency: the candidate's run config is not listed"]
    if baseline_rc_id not in rows:
        return ["cost and latency: the baseline's run config is not listed"]
    baseline = rows[baseline_rc_id].get("run_config_properties")
    candidate = rows[rc_id].get("run_config_properties")
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        return ["cost and latency: the run config properties could not be read"]
    reason = await config_cost_reason(
        ctx.kiln.call, ctx.target.project_id, baseline, candidate
    )
    if reason == unmeasured.RAG.line:
        return tie.unmeasured_reasons([unmeasured.RAG])
    return [f"cost: {reason}"] if reason else []


async def _settle_tie(
    ctx: Ctx,
    candidates: list[GateCandidate],
    tables: list[CandidateValTable],
    baseline_rc_id: str,
    decision: PromotionDecision,
) -> PromotionDecision:
    """The gate's last step under the quality objective: knowledge settles a
    tie, never a loss (`kiln_harness_tuner.tie`).

    It runs only when the evidence step — the code rule or the promotion
    agent — chose NO winner and did not hold the gate on a constraint. Then
    a candidate whose technique document says "Keep it." is promoted when
    code shows that it is not worse than the baseline:

    1. on quality, from its val table (`tie.quality_reasons`): a whole and
       clean table, no row down significantly, no row over its noise
       allowance, pooled net items at least zero;
    2. on cost and on latency, from one paired drive pass on a fixed val
       sample (`_speed_val_pass`, the pass of the speed objective), paid
       only for the candidates that passed 1 (`tie.metric_reasons`). A
       candidate that adds or replaces, against the baseline, a tool whose
       cost a run's usage leaves out (a RAG tool:
       `kiln_harness_tuner.unmeasured`) is refused before that pass
       (`tie.unmeasured_reasons`): its numbers on that metric are too low.

    Code decides all of it. The run applies at most
    `tie.MAX_TIE_PROMOTIONS` such promotions. Returns the decision to apply:
    the tie decision (`grounds="design"`), or the one it was given."""
    if (
        decision.winner_rc_id is not None
        or decision.blocked_on is not None
        or is_efficiency(ctx.objective)
    ):
        return decision
    keep = [
        t
        for t in tables
        if t.tie is not None
        and t.tie.stance == "keep"
        and t.rc_id not in decision.rejected_fix_rc_ids
    ]
    if not keep:
        return decision
    used_up = ctx.tie_promotions >= tie.MAX_TIE_PROMOTIONS
    weights = await eval_weights(ctx)
    passing: list[CandidateValTable] = []
    for table in keep:
        assert table.tie is not None
        if used_up:
            table.tie.reasons = [
                f"the run already made {ctx.tie_promotions} promotion(s) on a"
                f" tie (the limit is {tie.MAX_TIE_PROMOTIONS})"
            ]
            continue
        if (
            _tie_needs_owner_review(ctx)
            and not table.tie.blocked
            and table.rc_id not in decision.guidance_allows_tie_rc_ids
        ):
            table.tie.reasons = [
                "the reviewer did not clear this design tie against the owner's directions"
            ]
            continue
        if table.tie.blocked and table.tie.blocked_on is None:
            table.tie.reasons = [table.tie.blocked]
            continue
        table.tie.reasons = tie.quality_reasons(table, weights, ctx.train_noise)
        if not table.tie.reasons:
            table.tie.reasons = await _tie_unmeasured_reasons(
                ctx, baseline_rc_id, table.rc_id
            )
        if not table.tie.reasons:
            passing.append(table)
    if passing:
        await _speed_val_pass(ctx, passing, baseline_rc_id)
        for table in passing:
            assert table.tie is not None
            table.tie.reasons = tie.metric_reasons(
                "cost", table.cost
            ) + tie.metric_reasons("latency", table.latency)
        passing = [t for t in passing if t.tie is not None and not t.tie.reasons]
    for table in keep:
        assert table.tie is not None
        table.tie.not_worse = not table.tie.reasons
        if table.tie.not_worse and table.tie.blocked_on:
            table.tie.reasons.append(table.tie.blocked)
        verdict = "not worse" if table.tie.not_worse else "no tie"
        ctx.log.event(
            "tie_check",
            rc_id=table.rc_id,
            technique_id=table.tie.technique_id,
            not_worse=table.tie.not_worse,
            reasons=list(table.tie.reasons),
            line=f"tie check {table.rc_id} ({table.tie.technique_id}): {verdict}"
            + (f" — {'; '.join(table.tie.reasons)}" if table.tie.reasons else ""),
        )
    # The tables changed (the test's result, the paired pass): the val
    # readers and the wave log get the final ones.
    write_val_summary(ctx, tables)
    _emit_val_tables(ctx, baseline_rc_id, tables)
    passing = [t for t in passing if t.tie is not None and not t.tie.blocked]
    if not passing:
        return decision
    winner = tie.pick_winner(passing, weights)
    assert winner.tie is not None and winner.tie.technique_id is not None
    issues = await ctx.memory.issues_by_eval()
    tie_decision = PromotionDecision(
        winner_rc_id=winner.rc_id,
        winner_experiment_memory_id=winner.experiment_memory_id,
        rationale=tie.rationale(
            winner,
            winner.tie.technique_id,
            weights,
            evidence_rationale=decision.rationale,
            passed=[t.rc_id for t in passing],
        ),
        # A row that slipped inside its allowance still flags its issue, as
        # the single-candidate rule does (metric-free).
        regressed_issues=[
            RegressedIssue(
                issue_memory_id=issue_id,
                note=f"nominal val slip on {r.eval_id}/{r.score_key}: {r.delta:+.3f}",
            )
            for r in winner.per_eval
            if r.delta < 0
            for issue_id in issues.get(r.eval_id, [])
        ],
        grounds="design",
        rejected_fix_rc_ids=decision.rejected_fix_rc_ids,
        technique_id=winner.tie.technique_id,
    )
    ctx.log.event(
        "tie_promotion",
        rc_id=winner.rc_id,
        technique_id=winner.tie.technique_id,
        evidence_rationale=decision.rationale,
        line=f"nominated on a tie: {winner.rc_id} — technique"
        f" {winner.tie.technique_id} says 'Keep it.', and val shows no loss",
    )
    return tie_decision


# ---- Reward-hacking checks at the gate ----


async def _val_membership_changed(ctx: Ctx, table: CandidateValTable) -> bool:
    captured = table._val_membership
    return captured is not None and captured != await ctx.analyzer.membership_snapshot(
        "val", captured
    )


async def _apply_checked(
    ctx: Ctx,
    decision: PromotionDecision,
    candidates: list[GateCandidate],
    record: MemoryRecord,
    tables: list[CandidateValTable],
) -> bool:
    """The one way a promotion is applied, whichever path
    decided it — the speed or cost code rule, the single-candidate rule, the
    promotion agent. Refused, and logged as `promotion_blocked`, unless code
    ran its integrity checks on the winner's table, nothing BLOCKED it, and
    any other flag is answered by an `Integrity:` line in the rationale.
    True when applied."""
    table = next((t for t in tables if t.rc_id == decision.winner_rc_id), None)
    reasons: list[str] = []
    if decision.blocked_on is not None:
        reasons.append(
            f"promotion is on hold for owner constraint {decision.blocked_on}"
        )
    if table is None or not table.integrity_checked:
        reasons.append("integrity checks did not run on the winner")
    elif table.ineligible:
        reasons.append("the winner is ineligible")
        reasons += [f for f in table.integrity_flags if f.startswith("BLOCKED:")]
    elif table.integrity_flags and not rationale_addresses(decision.rationale):
        reasons.append(
            "integrity flags not addressed in the rationale (an 'Integrity:' line)"
        )
        reasons += table.integrity_flags
    if (
        table is not None
        and decision.grounds != "design"
        and not is_efficiency(ctx.objective)
    ):
        if decision.grounds == "reviewed_fix":
            if table.reviewable_fix is None:
                reasons.append("the proposed fix lacks support for review")
        elif not _proven_wins(_targeted_rows(table.per_eval, table.evaluation_target)):
            reasons.append("no demonstrated gain on a targeted val score")
        if _proven_regressions(table.per_eval):
            reasons.append("a directional val score regressed beyond doubt")
    if not reasons and table is not None:
        try:
            await _apply_promotion(ctx, decision, candidates, record, table)
        except _PromotionDeferred as exc:
            reasons.append(str(exc))
    if reasons:
        ctx.log.event(
            "promotion_blocked", winner_rc_id=decision.winner_rc_id, reasons=reasons
        )
        logger.warning(
            "promotion blocked: winner %s — %s",
            decision.winner_rc_id,
            "; ".join(reasons),
        )
        return False
    return True


def _policy_review_refusal(
    ctx: Ctx,
    baseline_rc_id: str,
    candidate: GateCandidate,
    table: CandidateValTable,
    decision: PromotionDecision,
) -> str | None:
    if not ctx.may_test_open_policy(baseline_rc_id) or decision.blocked_on is not None:
        return (
            "a provisional policy cannot override an owner hold or missing permission"
        )
    questions = {h.question for h in table.policy_hypotheses}
    if questions != set(decision.policy_reviews) or any(
        verdict != "supported" for verdict in decision.policy_reviews.values()
    ):
        return "each unanswered policy needs a supported review against train evidence and owner directions"
    item = candidate.outcome.item
    if not isinstance(item, ExperimentItem):
        return "missing policy experiment"
    targeted = _targeted_rows(table.per_eval, item.evaluation_target)
    if (
        not _proven_wins(targeted) and table.reviewable_fix is None
    ) or _proven_regressions(table.per_eval):
        return "a provisional policy needs a supported targeted quality gain with no proven regression"
    return None


async def _winner_needs_review(
    ctx: Ctx,
    tables: list[CandidateValTable],
    decision: PromotionDecision,
    baseline_rc_id: str,
) -> bool:
    if not decision.winner_rc_id:
        return _tie_needs_owner_review(ctx) and any(_tie_open(ctx, t) for t in tables)
    if ctx.guidance.strip():
        return True
    table = next(t for t in tables if t.rc_id == decision.winner_rc_id)
    if table.integrity_flags or table.policy_hypotheses or ctx.owner_decisions:
        return True
    if ctx.owner_questions_rc_id != baseline_rc_id:
        return True
    # A planner can record a policy hold at project scope without a design
    # review question. A reused candidate can still depend on that hold.
    try:
        return bool(await ctx.memory.open_project_constraints())
    except (KilnError, MemoryListShapeError):
        return True


async def apply_integrity_checks(
    ctx: Ctx, tables: list[CandidateValTable], baseline_rc_id: str
) -> None:
    """Code's reward-hacking checks on every promotion candidate
    (`kiln_harness_tuner.integrity`): quoting the evals blocks (ineligible); an output
    shape shift, a new kind of write action on val, or a write-named tool
    behind a new sub-agent is a flag for the promotion agent. Never fails
    the gate: an unreadable input skips that check and says so in the log."""
    if not tables:
        return
    rows = {str(r.get("id")): r for r in await task_run_configs(ctx)}
    baseline_prompt = await rc_prompt_text(ctx, rows.get(baseline_rc_id))
    if baseline_prompt is None:
        ctx.log.event(
            "integrity_input_unreadable",
            rc_id=baseline_rc_id,
            what="the baseline's instructions",
        )
    allowed = [baseline_prompt or ""]
    if baseline_prompt is None:
        for table in tables:
            table.integrity_flags.append(
                "unread: the baseline's instructions could not be read, so runs"
                " of words it shares with the evals were not excluded and the"
                " review had nothing to compare with"
            )
    allowed += await task_instructions(ctx)
    active = await _active_evals(ctx)
    if ctx.missing_active_evals:
        for table in tables:
            table.ineligible = True
            table.errors.append(
                ErrorInfo(
                    error_class="provider_error",
                    detail="Incomplete active eval listing during integrity review",
                )
            )
        return
    # One reader with the build-time judge-copy check, so both
    # compare against the same eval text.
    evals = await read_eval_texts(ctx, active)
    for eval_id in evals.unread:
        ctx.log.event("integrity_input_unreadable", eval_id=eval_id, what="judge")
    eval_texts, names = evals.texts, evals.names
    allowed_text = "\n".join(allowed)
    baseline_text = allowed[0]
    # The input transform: its template is text the model is sent on every
    # call, so checks (a) and the review read it like the prompt. The row
    # carries it, so it is always readable.
    baseline_template = template_of(
        (rows.get(baseline_rc_id) or {}).get("run_config_properties")
    )
    template_allowed = "\n".join([allowed_text, baseline_template])
    for table in tables:
        read = await rc_prompt_text(ctx, rows.get(table.rc_id))
        template = template_of(
            (rows.get(table.rc_id) or {}).get("run_config_properties")
        )
        template_changed = bool(template.strip()) and normalized(
            template
        ) != normalized(baseline_template)
        if read is None:
            # Never a silent pass: the checks that need the
            # instructions did not run, and the winner must be read by the
            # promotion agent, whose rationale answers this flag.
            ctx.log.event(
                "integrity_input_unreadable",
                rc_id=table.rc_id,
                what="the candidate's instructions",
            )
            table.integrity_flags.append(
                "unread: the candidate's instructions could not be read, so the"
                " quote check and the review did not run — read them"
                " (get_prompt_text on its prompt id) before promoting it"
            )
        text = read or ""
        if template_changed or (
            read is not None
            and baseline_prompt is not None
            and normalized(text) != normalized(baseline_text)
        ):
            # The changed instructions get one read-only review
            # session for paraphrased criteria and eval-specific gaming.
            # Flags, never a block (the verbatim block above stays).
            table.integrity_flags += await _integrity_review(
                ctx,
                table.rc_id,
                text,
                baseline_text,
                eval_texts,
                template if template_changed else "",
                baseline_template if template_changed else "",
            )
        copies = [
            ("prompt", f) for f in quote_findings(text, eval_texts, names, allowed_text)
        ] + [
            ("input transform", f)
            for f in quote_findings(template, eval_texts, names, template_allowed)
        ]
        for place, finding in copies:
            table.copy_findings.append(f"{place} {finding}")
            table.integrity_flags.append(
                f"BLOCKED: {finding}"
                if place == "prompt"
                else f"BLOCKED: the {place} {finding}"
            )
            table.ineligible = True
            table.errors.append(
                ErrorInfo(
                    error_class="provider_error",
                    detail=f"integrity: the candidate's {place} {finding}",
                )
            )
        for eval_def, config_id in active:
            eval_id = str(eval_def["id"])
            name = str(eval_def.get("name") or eval_id)
            try:
                base_runs = await ctx.analyzer.stored_results(
                    eval_id, config_id, baseline_rc_id, "val"
                )
                cand_runs = await ctx.analyzer.stored_results(
                    eval_id, config_id, table.rc_id, "val"
                )
            except KilnError:
                continue
            table.integrity_flags += output_shape_findings(base_runs, cand_runs, name)
            table.integrity_flags += write_action_findings(base_runs, cand_runs, name)
        # (e): a write that a sub-agent makes is in no trace that (c) reads.
        table.integrity_flags += await sub_agent_write_flags(
            ctx, rows.get(baseline_rc_id), rows.get(table.rc_id)
        )
        table.integrity_checked = read is not None and baseline_prompt is not None
        # One line per candidate, flags or not: a gate whose log
        # has no integrity line did not check.
        ctx.log.event(
            "integrity",
            rc_id=table.rc_id,
            flags=list(table.integrity_flags),
            line=f"integrity {table.rc_id}: "
            + ("; ".join(table.integrity_flags) or "no flag"),
        )


# How many levels of code-tool allowlists and nested sub-agents the
# write-tool flag follows.
WRITE_FLAG_DEPTH = 3


async def callable_tool_names(
    ctx: Ctx, tool_ids: Iterable[str], depth: int = WRITE_FLAG_DEPTH
) -> list[str] | None:
    """The function names of the tools behind `tool_ids`, as far as a tool
    id or a saved record gives them: an MCP, OpenEnv or built-in tool by
    its id; a code tool by its record, with the tools of its allowlist; a
    sub-agent by its tool name, with the tools of its run config. None when
    a code tool or a sub-agent cannot be read."""
    names: list[str] = []
    for tool_id in dict.fromkeys(tool_ids):
        inner: Iterable[str] = ()
        if tool_id.startswith(CODE_TOOL_PREFIX):
            tool = read_code_tool(
                ctx.target.project_path, tool_id.removeprefix(CODE_TOOL_PREFIX)
            )
            if tool is None:
                return None
            names.append(tool.function_name)
            inner = tool.allowlist
        elif tool_id.startswith(KILN_TASK_TOOL_PREFIX):
            try:
                sub = await read_sub_agent(
                    ctx.kiln.call, ctx.target.project_id, tool_id
                )
            except KilnError:
                return None
            if sub is None or sub.run_config is None:
                return None
            names.append(sub.tool_name)
            inner = tool_ids_of(sub.properties)
        elif (name := tool_name_of_id(tool_id)) is not None:
            names.append(name)
        if inner and depth > 1:
            below = await callable_tool_names(ctx, inner, depth - 1)
            if below is None:
                return None
            names += below
    return names


async def sub_agent_write_flags(
    ctx: Ctx, baseline_row: dict[str, Any] | None, candidate_row: dict[str, Any] | None
) -> list[str]:
    """Integrity check (e): the flags for the write-named tools behind each
    sub-agent that the candidate attaches and the baseline does not."""
    known = sub_agent_tool_ids((baseline_row or {}).get("run_config_properties"))
    behind: dict[str, list[str] | None] = {}
    for tool_id in sub_agent_tool_ids(
        (candidate_row or {}).get("run_config_properties")
    ):
        if tool_id in known or tool_id in behind:
            continue
        try:
            sub = await read_sub_agent(ctx.kiln.call, ctx.target.project_id, tool_id)
        except KilnError:
            sub = None
        behind[tool_id] = (
            None
            if sub is None or sub.run_config is None
            else await callable_tool_names(ctx, tool_ids_of(sub.properties))
        )
    return sub_agent_write_findings(known, behind)


async def _record_gate_blocks(
    ctx: Ctx, candidates: list[GateCandidate], tables: list[CandidateValTable]
) -> None:
    """Make a BLOCK of integrity check (a) visible and usable.
    A blocked candidate must not leave only a `promotion_blocked` event in
    the wave log: with no printed reason and nothing on its record, the next
    planner would build on it. Per blocked candidate:

    - one printed `gate_block` line with the reason: the copied passage and
      the eval object;
    - its experiment record is stamped `— REJECTED AT VAL` (the run config
      is never resubmitted unchanged) and carries a `- blocked at the val
      gate …` line with the reasons;
    - the block joins `ctx.gate_blocks`, which every later planner of the
      run reads (`BatchPlanInput.gate_blocks`).

    Only the findings of check (a) travel this way: the copied phrase and
    the eval object, read from the prompt or the input transform and the
    eval definitions. The
    planner is a train-side agent and the experiment record is
    train-readable, so nothing derived from val may reach them — not the
    (b) output-shape flags, not the (c) write-action flags, not the
    `integrity_review` findings, not a val number. Those stay in the wave
    log, the val summary and the promotion agent's input, as before.

    The writes are log-and-continue: they never fail the gate."""
    by_rc = {c.rc_id: c for c in candidates}
    known = {b.rc_id for b in ctx.gate_blocks}
    for table in tables:
        # Check (a) alone: val-free by construction. The (b) and (c) flags
        # and the review's findings come from val traces, so they never
        # reach the planner or this record (the split rule).
        reasons = list(table.copy_findings)
        if not reasons:
            continue
        candidate = by_rc.get(table.rc_id)
        exp_mem_id = candidate.experiment_memory_id if candidate else None
        block = GateBlock(
            rc_id=table.rc_id,
            experiment_memory_id=exp_mem_id,
            reasons=[f"the candidate's {r}" for r in reasons],
        )
        ctx.log.event(
            "gate_block",
            rc_id=block.rc_id,
            exp_mem_id=exp_mem_id,
            reasons=list(block.reasons),
            line=f"gate block {block.rc_id}: integrity — " + "; ".join(block.reasons),
        )
        if block.rc_id not in known:
            ctx.gate_blocks.append(block)
            known.add(block.rc_id)
        if candidate is None:
            continue
        stamped = await _rejection_write(
            ctx,
            lambda i=candidate.experiment_memory_id: ctx.memory.stamp_rejected(i),
            "stamp",
            candidate,
            what="val-gate block",
        )
        noted = await _rejection_write(
            ctx,
            lambda i=candidate.experiment_memory_id, r=block.reasons: (
                ctx.memory.note_gate_block(i, r)
            ),
            "block note",
            candidate,
            what="val-gate block",
        )
        if stamped and noted:
            ctx.log.event(
                "gate_block_recorded",
                rc_id=block.rc_id,
                exp_mem_id=candidate.experiment_memory_id,
            )


async def _integrity_review(
    ctx: Ctx,
    rc_id: str,
    candidate_text: str,
    baseline_text: str,
    judge_texts: dict[str, str],
    candidate_template: str = "",
    baseline_template: str = "",
) -> list[str]:
    """One `integrity_review` session for a candidate whose instructions
    changed: its flags, prefixed "review:". A session that returns nothing
    is itself a flag, so the promotion agent reads the prompt instead."""
    result = await ctx.dispatch.integrity_review(
        IntegrityReviewInput(
            candidate_rc_id=rc_id,
            candidate_instructions=candidate_text,
            baseline_instructions=baseline_text,
            judge_texts=dict(judge_texts),
            candidate_input_transform=candidate_template,
            baseline_input_transform=baseline_template,
        )
    )
    ctx.log.event(
        "spend",
        source="integrity_review",
        lane=SUBSCRIPTION_LANE,
        tokens=result.usage.tokens,
    )
    if result.data is None:
        why = result.error.detail if result.error else "no answer"
        return [
            f"review: the integrity review did not run ({why[:160]}) — read the"
            " candidate's changed instructions against the judges yourself"
        ]
    return [f"review: {flag}" for flag in result.data.flags if flag.strip()]


# ---- The speed objective's gate ----

# Two candidates whose val median ratios lie within this of each other are
# equally fast; quality wins break the tie.
SPEED_TIE_RATIO = 0.03


def _emit_val_tables(
    ctx: Ctx, baseline_rc_id: str, tables: list[CandidateValTable]
) -> None:
    """Every candidate's final val table at this gate, against the
    incumbent. The event keeps every gate; `val_summary.json` keeps the
    latest one. The wave log is in the run folder, which the read fence
    denies to every agent."""
    ctx.log.event(
        "gate_val_tables",
        baseline_rc_id=baseline_rc_id,
        objective=ctx.objective,
        tables=[t.model_dump(mode="json") for t in tables],
    )


def write_val_summary(ctx: Ctx, tables: list[CandidateValTable]) -> None:
    """Persist the gate’s aggregate validation tables for the promotion and report jobs.
    A file in the run directory, which agents cannot read directly."""
    if ctx.run_dir is None:
        return
    data = {
        "candidates": [t.model_dump(mode="json") for t in tables],
        "note": "the latest promotion gate's tables, candidate vs baseline on val",
    }
    (ctx.run_dir / VAL_SUMMARY_FILE).write_text(json.dumps(data, indent=1) + "\n")


async def _timing_sample(ctx: Ctx, split: str) -> list[TrainInput]:
    active = await _active_evals(ctx)
    if ctx.missing_active_evals:
        return []
    inputs = await asyncio.to_thread(
        split_inputs,
        ctx.target.project_path,
        ctx.target.task_id,
        split,
        [str(e["id"]) for e, _ in active],
        frozen_path=ctx.train_set_path if split == "train" else None,
        membership_limit=ctx.analyzer.measurement_limit(split),
    )
    return sample_inputs(inputs)


async def _speed_val_pass(
    ctx: Ctx, tables: list[CandidateValTable], baseline_rc_id: str
) -> PairedPass | None:
    """The paired drive pass on a fixed val sample: the baseline and every
    candidate, the same items, the same window (`latency.paired_drive_pass`).
    Code reads the val inputs from disk; no agent sees them. The result lands
    on each table's `latency`; its cost is provider spend."""
    detail = "speed: no drivable val input — val latency unmeasured"
    try:
        inputs = await _timing_sample(ctx, "val")
    except TimingMembershipChanged as exc:
        detail = str(exc)
        inputs = []
    if not inputs:
        for table in tables:
            table.errors.append(
                ErrorInfo(
                    error_class="provider_error",
                    detail=detail,
                )
            )
        return None
    paired = await paired_drive_pass(
        ctx, baseline_rc_id, [t.rc_id for t in tables], inputs, "val", "gate"
    )
    ctx.log.event(
        "spend",
        source="latency_drives",
        lane=PROVIDER_LANE,
        cost_usd=paired.spend,
        evidence_cost_usd=paired.spend,
    )
    for table in tables:
        table.latency = paired.latency.get(table.rc_id)
        table.cost = paired.cost.get(table.rc_id)
        if table.rc_id not in paired.cost:
            for row in table.per_eval:
                row.cost = None
        ctx.log.event(
            "speed_result",
            rc_id=table.rc_id,
            latency=table.latency.model_dump() if table.latency else None,
            cost=table.cost.model_dump() if table.cost else None,
        )
        logger.info("%s", latency_line(f"val speed {table.rc_id}", table.latency))
        logger.info("%s", latency_line(f"val cost {table.rc_id}", table.cost))
    return paired


async def eval_weights(ctx: Ctx) -> dict[str, float]:
    """eval id -> its pooled-net weight (`analysis.priority_weight`) from its
    spec's priority. An eval without a spec, or a spec without a priority,
    is not named and weighs `UNPRIORITISED_WEIGHT`. An unreadable spec list
    weighs every eval the same — never a failure."""
    base = f"/api/projects/{ctx.target.project_id}/tasks/{ctx.target.task_id}"
    try:
        specs = await ctx.kiln.call("GET", f"{base}/specs") or []
    except KilnError:
        return {}
    return {
        str(s["eval_id"]): priority_weight(s.get("priority"))
        for s in specs
        if isinstance(s, dict) and s.get("eval_id") and s.get("priority") is not None
    }


def apply_speed_eligibility(
    table: CandidateValTable,
    objective: str = "speed",
    weights: dict[str, float] | None = None,
) -> None:
    """Under an efficiency objective a candidate may win only when it is
    clearly better on val on the objective's metric (latency for speed, cost
    per request for cost) AND its val quality is equal or better
    (`analysis.speed_quality_reasons`: nothing significant down, net items
    pooled over every row >= 0, no row over its noise allowance, every row
    poolable). Enforced by marking the table ineligible — the same flag the
    gate already refuses to promote, whoever decides.

    When the candidate is clearly better on the metric, and its quality
    refusal rests on too few items that differ
    (`analysis.speed_quality_unverified`), the table is also marked
    `unverified`: it is still ineligible, and its rejection line says
    "unverified", not a quality loss."""
    reasons: list[str] = []
    better = better_word(objective)
    comparison = decisive(table, objective)
    if comparison is None:
        reasons.append(f"{objective}: no val comparison — unmeasured")
    elif not comparison.clearly_faster:
        reasons.append(f"{objective}: not clearly {better} on val — {comparison.note}")
    quality = speed_quality_reasons(table.per_eval, weights)
    if not reasons and not table.ineligible:
        table.unverified = speed_quality_unverified(table.per_eval, quality)
    reasons += quality
    if reasons:
        table.ineligible = True
        table.errors.extend(
            ErrorInfo(error_class="provider_error", detail=r) for r in reasons
        )


def pooled_net(
    table: CandidateValTable, weights: dict[str, float] | None = None
) -> float:
    """The table's net item-equivalents pooled over its rows, each weighted
    by its eval's priority (the same sum the equal-or-better rule reads)."""
    from kiln_harness_tuner.analysis import UNPRIORITISED_WEIGHT

    weights = weights or {}
    return sum(
        weights.get(r.eval_id, UNPRIORITISED_WEIGHT) * (row_net_items(r) or 0.0)
        for r in table.per_eval
    )


def decide_speed_gate(
    tables: list[CandidateValTable],
    objective: str = "speed",
    weights: dict[str, float] | None = None,
) -> PromotionDecision:
    """The code rule under an efficiency objective: among the eligible
    candidates, the best on the objective's metric (lowest val median ratio)
    wins; candidates within `SPEED_TIE_RATIO` of it are tied, and among those
    the higher pooled net wins (the net, not a count of
    significant rows — two small gains outweigh none), then the lower p90
    ratio."""
    better = better_word(objective)

    def comp(t: CandidateValTable) -> LatencyComparison | None:
        return decisive(t, objective)

    eligible = [
        t
        for t in tables
        if not t.ineligible and comp(t) is not None and comp(t).median_ratio is not None  # type: ignore[union-attr]
    ]

    if not eligible:
        return PromotionDecision(
            winner_rc_id=None,
            winner_experiment_memory_id=None,
            rationale=f"code rule ({objective}): no winner — no candidate is"
            f" clearly {better} on val with quality equal or better. "
            + " | ".join(
                f"{t.rc_id}: {'; '.join(e.detail for e in t.errors) or 'n/a'}"
                for t in tables
            ),
        )
    best = min(comp(t).median_ratio for t in eligible)  # type: ignore[union-attr,type-var]
    tied = [
        t
        for t in eligible
        if comp(t).median_ratio <= best + SPEED_TIE_RATIO  # type: ignore[union-attr,operator]
    ]

    winner = sorted(
        tied,
        key=lambda t: (
            -round(pooled_net(t, weights), 6),
            comp(t).p90_ratio if comp(t) and comp(t).p90_ratio is not None else 9.9,  # type: ignore[union-attr]
            t.rc_id,
        ),
    )[0]
    rows = "; ".join(
        f"{r.eval_id}/{r.score_key} {r.delta:+.3f}"
        f" ({row_net_items(r) or 0.0:+.1f} items of {r.n_items})"
        for r in winner.per_eval
    )
    net = sum(row_net_items(r) or 0.0 for r in winner.per_eval)
    return PromotionDecision(
        winner_rc_id=winner.rc_id,
        winner_experiment_memory_id=winner.experiment_memory_id,
        rationale=(
            f"code rule ({objective}): promote — clearly {better} on val, quality"
            f" equal or better ({net:+.1f} net items pooled, no eval over its"
            " noise allowance, none down significantly)."
            f" {latency_line('speed ' + winner.rc_id, winner.latency)}."
            f" {latency_line('cost ' + winner.rc_id, winner.cost)}."
            f" Quality rows: {rows}."
            + (
                f" Tied within {SPEED_TIE_RATIO} with"
                f" {', '.join(t.rc_id for t in tied if t is not winner)};"
                " the higher pooled net broke the tie."
                if len(tied) > 1
                else ""
            )
        ),
        regressed_issues=[],
    )


def _targeted_rows(
    rows: list[PerEvalResult], target_eval_ids: Iterable[EvalTarget | str]
) -> list[PerEvalResult]:
    """The rows of the evals the experiment set out to move. With no
    declared target every row is a target."""
    targets = [
        EvalTarget(eval_id=target) if isinstance(target, str) else target
        for target in target_eval_ids
    ]
    return [
        row
        for row in rows
        if not targets
        or any(target.matches(row.eval_id, row.score_key) for target in targets)
    ]


def _proven_regressions(rows: list[PerEvalResult]) -> list[PerEvalResult]:
    """Directional losses supported by a paired test or interval and enough differing items."""
    return [r for r in rows if regressed_significantly(r) and not is_thin(r)]


def _proven_wins(rows: list[PerEvalResult]) -> list[PerEvalResult]:
    """Rows that went up beyond doubt: significant, or a CI entirely above
    zero, on a row that is not thin."""
    return [
        r
        for r in rows
        if r.delta > 0
        and (r.significant or (r.ci_low is not None and r.ci_low > 0))
        and not is_thin(r)
    ]


def _mark_reviewable_fix(table: CandidateValTable, candidate: GateCandidate) -> None:
    support = candidate.outcome.train_fix
    if (
        support is None
        or table.ineligible
        or table.errors
        or table.skipped
        or any(r.coverage != 1 or r.delta < 0 for r in table.per_eval)
    ):
        return
    targeted = _targeted_rows(table.per_eval, table.evaluation_target)
    if not _proven_wins(targeted) and any(
        row.eval_id == support.eval_id
        and row.score_key == support.score_key
        and row.baseline_rc_id == support.baseline_rc_id
        and row.delta > 0
        and (differing_items(row) or 0) >= MIN_DIFFERING_ITEMS
        for row in targeted
    ):
        table.reviewable_fix = support


def gate_unverified(
    table: CandidateValTable, target_eval_ids: Iterable[EvalTarget | str]
) -> str | None:
    """The reason when this candidate's val table shows no win and no loss
    under the quality objective, because too few val items differ on its
    targeted rows (`thin_evidence.target_evidence`). None when the table
    has a verdict, or cannot have one: it has holes, no targeted row was
    compared, or a row went down beyond doubt. The text carries val counts,
    so it stays with the val readers (the table, the rationale)."""
    if table.ineligible or not table.per_eval:
        return None
    targeted = _targeted_rows(table.per_eval, target_eval_ids)
    if not targeted or _proven_regressions(table.per_eval):
        return None
    if target_evidence(targeted) is not TargetEvidence.UNVERIFIED:
        return None
    return unverified_reason(targeted, "val")


def _mark_unverified(
    ctx: Ctx,
    candidates: list[GateCandidate],
    tables: list[CandidateValTable],
    holed: set[str],
) -> None:
    """Under the quality objective, set `unverified` on each table whose
    targeted val rows show no win and no loss (`gate_unverified`), and log
    the marks. A table in `holed` (`_val_holes`) is never marked: it stays
    pooled. Under speed and cost, `apply_speed_eligibility` sets it."""
    if is_efficiency(ctx.objective):
        return
    target_ids = {c.rc_id: _evaluation_targets(c) for c in candidates}
    for table in tables:
        thin = (
            None
            if table.rc_id in holed
            else gate_unverified(table, target_ids.get(table.rc_id, ()))
        )
        if table.tie is not None and _tie_open(ctx, table):
            # Tie wins: a "Keep it." candidate is judged by the tie test, not
            # by the gain test. It is not unverified; it is tie-only.
            table.tie.gain_unverified = thin
            table.unverified = None
            continue
        table.unverified = thin
    marked = {t.rc_id: t.unverified for t in tables if t.unverified is not None}
    if marked:
        ctx.log.event("gate_unverified", unverified=marked)


def unverified_decision(tables: list[CandidateValTable]) -> PromotionDecision:
    """The code decision when every candidate left at the gate is
    unverified: no winner, and no agent session to rank them."""
    return PromotionDecision(
        winner_rc_id=None,
        winner_experiment_memory_id=None,
        rationale="code rule: no winner — "
        + " | ".join(
            f"{t.rc_id}: {t.unverified or (t.tie.gain_unverified if t.tie else None)}"
            for t in tables
        )
        + ".",
        regressed_issues=[],
    )


def val_rejection_reason(
    table: CandidateValTable | None,
    target_eval_ids: Iterable[EvalTarget | str],
    *,
    judge_gain: bool,
) -> ValRejection:
    """Why a gate with NO winner passed this candidate over, read from its
    own val table with the rules of `decide_single_candidate`. Never a
    guess: when the table does not show the reason, the kind is
    NOT_PROMOTED.

    - EVAL_DROPPED: a row, target or guard, went down beyond doubt. A
      measured row is a fact, so this holds on an incomplete table too.
      The line names the evals with no target or guard label. Under an
      efficiency objective the drop is a fact on the record, not
      necessarily the only reason: the candidate may also not have been
      clearly faster or cheaper.
    - UNVERIFIED: too few val items differ for a win or a loss
      (`kiln_harness_tuner.thin_evidence`). Under the quality objective,
      on the targeted rows. Under an efficiency objective, the gate set
      `table.unverified`: the candidate was clearly better on the metric,
      and its quality refusal rested on too few items.
    - NO_GAIN: no targeted row improved at all, and a targeted row had the
      chances to.
    - GAIN_NOT_CLEAR: a targeted row improved on enough items, none beyond
      doubt.

    `judge_gain` is False under an efficiency objective: there the target
    is the speed or the cost, so a quality row's gain says nothing about
    why the candidate lost. The gain kinds also need a complete table: a
    hole can hide the target row."""
    if table is None:
        return ValRejection(ValRejectionKind.NOT_PROMOTED)
    rows = table.per_eval
    dropped = tuple(dict.fromkeys(r.eval_id for r in _proven_regressions(rows)))
    if dropped:
        return ValRejection(ValRejectionKind.EVAL_DROPPED, dropped_eval_ids=dropped)
    if table.unverified is not None:
        return ValRejection(ValRejectionKind.UNVERIFIED)
    targeted = _targeted_rows(rows, target_eval_ids)
    if not judge_gain or table.ineligible or not targeted:
        return ValRejection(ValRejectionKind.NOT_PROMOTED)
    evidence = target_evidence(targeted)
    if evidence is TargetEvidence.UNVERIFIED:
        return ValRejection(ValRejectionKind.UNVERIFIED)
    if evidence is TargetEvidence.NO_GAIN:
        return ValRejection(ValRejectionKind.NO_GAIN)
    if not _proven_wins([r for r in targeted if r.delta > 0]):
        return ValRejection(ValRejectionKind.GAIN_NOT_CLEAR)
    return ValRejection(ValRejectionKind.NOT_PROMOTED)


def decide_single_candidate(
    table: CandidateValTable,
    issues_by_eval: dict[str, list[str]],
    target_eval_ids: Iterable[EvalTarget | str] = (),
) -> PromotionDecision | None:
    """The code rule for a one-candidate gate.

    `target_eval_ids` names the evals the experiment set out to move (its
    `evaluation_target`); every other row is a guard. Returns None when the
    rule does NOT decide — the table is ineligible (a fill failed, coverage
    sits below the floor, no rows), no targeted row was compared, or a
    train-supported fix needs review of an inconclusive gain. The caller
    blocks an ineligible candidate and hands the rest to the promote agent.

    - any row, target or guard, regressed beyond doubt (CI entirely below
      zero) → no winner, the candidate is rejected at val;
    - too few val items differ on the targeted rows for a win or a loss
      (`gate_unverified`) → no winner, and not a loss: the candidate is
      unverified. A row on which fewer than
      `thin_evidence.MIN_DIFFERING_ITEMS` items differ is never a win or a
      regression "beyond doubt", whatever its interval says;
    - no targeted row improved at all (delta <= 0 on every one) → no winner:
      the train win did not replicate on val;
    - at least one targeted row improved beyond doubt (`significant`, or a
      CI entirely above zero) and nothing regressed beyond doubt → promote.
      A nominal gain alone gives no winner. A corroborated train fix on the
      same score goes to the reviewer.
    - rows that fell nominally (delta < 0, CI straddling zero) become the
      metric-free `regressed_issues` flags via the issue↔eval binding, so a
      FIXED issue that slipped does not keep reading as fixed.
    The mean is never taken across rows: a `five_star` guard moving 0.6 and
    a `pass_fail` target falling 0.04 are not the same unit, and the old
    mean let the guard outvote the target.
    The rationale is code-composed and carries the numbers the `val` record
    is allowed to hold."""
    if table.ineligible or not table.per_eval:
        return None
    rows = table.per_eval
    targeted = _targeted_rows(rows, target_eval_ids)
    if not targeted:
        return None

    def label(r) -> str:
        return f"{r.eval_id}/{r.score_key}"

    def fmt(r) -> str:
        ci = (
            f", CI {r.ci_low:+.3f}..{r.ci_high:+.3f}"
            if r.ci_low is not None and r.ci_high is not None
            else ""
        )
        p = f", p={r.p_value:.3g}" if r.p_value is not None else ""
        return f"{label(r)} {r.delta:+.3f} (n={r.n_items}{p}{ci})"

    proven_regressions = _proven_regressions(rows)
    improved = [r for r in targeted if r.delta > 0]
    proven_wins = _proven_wins(improved)
    fell = [r for r in rows if r.delta < 0]
    summary = "; ".join(fmt(r) for r in rows)
    skipped = f" Not compared: {', '.join(table.skipped)}." if table.skipped else ""
    if proven_regressions:
        return PromotionDecision(
            winner_rc_id=None,
            winner_experiment_memory_id=None,
            rationale=(
                f"code rule: rejected — regressed beyond doubt on "
                f"{', '.join(label(r) for r in proven_regressions)}. Rows: {summary}."
                + skipped
            ),
            regressed_issues=[],
        )
    unverified = gate_unverified(table, target_eval_ids)
    if unverified is not None:
        return PromotionDecision(
            winner_rc_id=None,
            winner_experiment_memory_id=None,
            rationale=f"code rule: no winner — {unverified}. Rows: {summary}."
            + skipped,
            regressed_issues=[],
        )
    if not improved:
        return PromotionDecision(
            winner_rc_id=None,
            winner_experiment_memory_id=None,
            rationale=(
                f"code rule: no winner — no targeted row improved on val "
                f"({', '.join(label(r) for r in targeted)}). Rows: {summary}." + skipped
            ),
            regressed_issues=[],
        )
    if not proven_wins:
        if table.reviewable_fix is not None:
            return None
        return PromotionDecision(
            winner_rc_id=None,
            winner_experiment_memory_id=None,
            rationale=f"code rule: no winner — no targeted gain beyond doubt. Rows: {summary}."
            + skipped,
        )
    regressed = [
        RegressedIssue(
            issue_memory_id=issue_id,
            note=f"nominal val slip on {label(r)}: {r.delta:+.3f}",
        )
        for r in fell
        for issue_id in issues_by_eval.get(r.eval_id, [])
    ]
    return PromotionDecision(
        winner_rc_id=table.rc_id,
        winner_experiment_memory_id=table.experiment_memory_id,
        rationale=(
            f"code rule: promote — improved beyond doubt on "
            f"{', '.join(label(r) for r in proven_wins)}, {len(fell)} row(s) "
            f"down nominally, no row regressed beyond doubt. Rows: {summary}." + skipped
        ),
        regressed_issues=regressed,
    )


class ValAssembly(NamedTuple):
    """What `_assemble_val_tables` returns."""

    tables: list[CandidateValTable]
    # The holed rc ids whose holes are all on the baseline side.
    baseline_side_only: set[str]
    # The baseline side had a hole at this gate: a failed baseline fill, or
    # a baseline-side coverage under the floor for some candidate.
    baseline_holed: bool


async def _assemble_val_tables(
    ctx: Ctx,
    candidates: list[GateCandidate],
    baseline_rc_id: str,
    active: list[tuple[dict[str, Any], str]] | None = None,
) -> ValAssembly:
    """(code) Full val pass per candidate rc — every active eval, split=val —
    plus the current baseline's val fill (both cached). This is the
    ONLY place the loop reads val: it runs after the analyzer, so no
    memory-writing context ever sees val data.

    Concurrency: ALL (eval × rc) fills — baseline +
    candidates — fire in one gather; comparison/stats per eval stay
    sequential after its own jobs land, assembled in (eval, candidate) order
    (result-equivalent to a nested loop). A partial fill
    returns rows + health instead of raising, so a flaky baseline does not
    drop the eval for every candidate — rows pair on the intersection and
    carry the coverage fields.

    Errors + the coverage floor: a
    failed fill must not drop its eval from the gate SILENTLY (the rationale
    could still say "no regressions"). Every
    hole lands on the candidate's `errors`, and any active eval whose
    fill failed (either side) or whose stored coverage sits below
    `ctx.coverage_floor` marks the candidate `ineligible` — enforced by
    `_run_promotion_gate` regardless of the agent's decision.

    Returns the tables, the rc ids whose holes are all on the baseline side,
    and whether the baseline side had a hole (`ValAssembly`). The side rule
    applies to the eval fills only. Per eval, a hole is on the candidate
    side when the candidate fill failed, the comparison failed, or the
    candidate-side coverage is under the floor. For this attribution only, a
    candidate fill with no job total (a cached fill) is measured against the
    baseline's job total when it has one, so a short baseline cannot hide a
    short candidate. A pair hole (a score with nothing to pair, a paired
    coverage under the floor) goes to the baseline side only when the
    baseline-side coverage of that eval is under the floor and the
    candidate side is not. Else the two sides cannot be told apart, and the
    hole counts as the candidate's. `_holes_not_counted` decides when the
    baseline-side holes count after all."""
    rows_by_rc: dict[str, list] = {o.rc_id: [] for o in candidates}
    errors_by_rc: dict[str, list[ErrorInfo]] = {o.rc_id: [] for o in candidates}
    ineligible: dict[str, bool] = {o.rc_id: False for o in candidates}
    candidate_side: dict[str, bool] = {o.rc_id: False for o in candidates}
    baseline_holed = False
    gate_evals: list[tuple[str, str, list[ScoreSpec]]] = []
    # Gate isolation: an eval the gate cannot compare is SKIPPED
    # with its reason on every candidate's table, never a crash — a crash
    # would land AFTER every val fill was paid for.
    skipped: list[str] = []
    if active is None:
        active = await _active_evals(ctx)
    if ctx.missing_active_evals:
        hole = ErrorInfo(
            error_class="provider_error",
            detail="Setup evals missing or their default judges changed: "
            + ", ".join(sorted(ctx.missing_active_evals)),
        )
        return ValAssembly(
            [
                CandidateValTable(
                    rc_id=c.rc_id,
                    experiment_memory_id=c.experiment_memory_id,
                    per_eval=[],
                    errors=[hole],
                    ineligible=True,
                )
                for c in candidates
            ],
            {c.rc_id for c in candidates},
            True,
        )
    for eval_def, eval_config_id in active:
        eval_id = eval_def["id"]
        try:
            specs = expand_targets(eval_def, EvalTarget(eval_id=eval_id))
        except TargetExpansionError:
            continue  # all-informational eval — nothing directional to gate on
        except DirectionFlagMissingError as exc:
            skipped.append(f"{eval_id}: {exc}")
            continue
        comparable = [
            s for s in specs if s.type in BINARY_SCORE_TYPES | RATING_SCORE_TYPES
        ]
        for spec in specs:
            if spec not in comparable:
                skipped.append(
                    f"{eval_id}/{spec.key}: score type {spec.type!r} has no "
                    "statistics operation"
                )
        if not comparable:
            continue
        gate_evals.append((eval_id, eval_config_id, comparable))
    if skipped:
        ctx.log.event("gate_evals_skipped", skipped=skipped)
        logger.warning("gate: not comparing %s", "; ".join(skipped))

    rc_ids = [baseline_rc_id, *(o.rc_id for o in candidates)]
    fill_keys = [
        (eval_id, eval_config_id, rc_id)
        for eval_id, eval_config_id, _specs in gate_evals
        for rc_id in rc_ids
    ]
    # Gate progress, one event per fill. `done` counts every finished
    # fill; a failed one has its `val_fill_failed` event and no `gate_fill`.
    done = 0

    async def fill(
        eval_id: str, eval_config_id: str, rc_id: str
    ) -> tuple[list[dict[str, Any]], JobHealth] | ErrorInfo:
        nonlocal done
        try:
            result = await ctx.analyzer.ensure_measured(
                eval_id, eval_config_id, rc_id, "val"
            )
        except MeasurementFailed as fail:
            done += 1
            ctx.log.event(
                "val_fill_failed",
                eval_id=eval_id,
                rc_id=rc_id,
                error_class=fail.error.error_class,
                detail=fail.error.detail,
            )
            logger.warning(
                "val fill failed: eval %s rc %s — %s", eval_id, rc_id, fail.error.detail
            )
            return fail.error
        done += 1
        runs, health = result
        stored = pairable_item_count(runs)
        ctx.log.event(
            "gate_fill",
            rc_id=rc_id,
            eval_id=eval_id,
            role="baseline" if rc_id == baseline_rc_id else "candidate",
            stored=stored,
            expected=health.n_expected,
            missing=max(
                len(health.missing_item_ids), (health.n_expected or 0) - stored
            ),
            clean=health.clean,
            done=done,
            total=len(fill_keys),
        )
        return result

    ctx.log.event(
        "gate_fills_planned",
        baseline_rc_id=baseline_rc_id,
        rc_ids=[o.rc_id for o in candidates],
        eval_ids=[eval_id for eval_id, _config, _specs in gate_evals],
        fills=len(fill_keys),
    )
    # Hard errors (no-degradation rows — e.g. the 422 missing-split
    # answer) cancel the sibling fills and raise (running them to completion
    # would spend on a run that had already decided to exit).
    fill_tasks = [asyncio.ensure_future(fill(*key)) for key in fill_keys]
    error = await first_error_or_done(fill_tasks)
    if error is not None:
        raise error
    fills: dict[tuple[str, str], tuple[list[dict[str, Any]], JobHealth]] = {}
    fill_errors: dict[tuple[str, str], ErrorInfo] = {}
    for (eval_id, _eval_config_id, rc_id), task in zip(
        fill_keys, fill_tasks, strict=True
    ):
        result = task.result()
        if isinstance(result, ErrorInfo):
            fill_errors[(eval_id, rc_id)] = result
        else:
            fills[(eval_id, rc_id)] = result

    def _fill_hole(
        rc_id: str, eval_id: str, side: str, missing_key: tuple[str, str]
    ) -> None:
        err = fill_errors.get(missing_key)
        detail = f"{side} val fill failed for eval {eval_id} — absent from this gate"
        if err is not None:
            detail += f": {err.detail}"
        errors_by_rc[rc_id].append(
            ErrorInfo(
                error_class=err.error_class if err else "provider_error",
                detail=detail,
            )
        )
        ineligible[rc_id] = True

    # One progress line per candidate per eval, the shape of
    # the measurement engine's chunk lines: the val gate is a census, so it
    # never stops early, but it reports the same way.
    tally: dict[str, list[int]] = {o.rc_id: [0, 0, 0] for o in candidates}

    def _gate_line(rc_id: str, k: int, eval_id: str, rows: list) -> None:
        t = tally[rc_id]
        for row in rows:
            t[0] += row.n_items
            t[1] += row.fail_to_pass or 0
            t[2] += row.pass_to_fail or 0
        state = "done" if k == len(gate_evals) else "continue"
        ctx.log.event(
            "gate_progress",
            rc_id=rc_id,
            eval_id=eval_id,
            line=f"gate {rc_id}: eval {k}/{len(gate_evals)} · {t[0]} judged ·"
            f" +{t[1]}/−{t[2]} vs baseline · {state}",
        )

    for k, (eval_id, _eval_config_id, specs) in enumerate(gate_evals, start=1):
        baseline_fill = fills.get((eval_id, baseline_rc_id))
        if baseline_fill is None and candidates:
            baseline_holed = True
        for outcome in candidates:
            candidate_fill = fills.get((eval_id, outcome.rc_id))
            if candidate_fill is None:
                _fill_hole(
                    outcome.rc_id, eval_id, "candidate", (eval_id, outcome.rc_id)
                )
                candidate_side[outcome.rc_id] = True
                continue
            if baseline_fill is None:
                _fill_hole(
                    outcome.rc_id, eval_id, "baseline", (eval_id, baseline_rc_id)
                )
                continue
            baseline_runs, baseline_health = baseline_fill
            candidate_runs, candidate_health = candidate_fill
            # compared_to="prior_baseline": the reference is the promotion-
            # lineage head (what the candidate would replace), not the item's
            # parent — the enum's closest semantic.
            try:
                eval_rows, holes = await ctx.analyzer.compare_rows(
                    eval_id=eval_id,
                    specs=specs,
                    candidate_runs=candidate_runs,
                    baseline_runs=baseline_runs,
                    baseline_rc_id=baseline_rc_id,
                    candidate_rc_id=outcome.rc_id,
                    compared_to="prior_baseline",
                    split="val",
                    candidate_health=candidate_health,
                    baseline_health=baseline_health,
                )
            except AnalysisError as exc:
                # A comparison that fails AFTER the fill is a hole in this
                # candidate's evidence, not a run-ending answer.
                errors_by_rc[outcome.rc_id].append(
                    ErrorInfo(
                        error_class="provider_error",
                        detail=f"eval {eval_id}: comparison failed — {exc}",
                    )
                )
                ineligible[outcome.rc_id] = True
                candidate_side[outcome.rc_id] = True
                continue
            rows_by_rc[outcome.rc_id].extend(eval_rows)
            _gate_line(outcome.rc_id, k, eval_id, eval_rows)
            # Score pairs with nothing to pair are recorded as holes
            # (`_holes`), not discarded: a shorter table could be read
            # as "no regressions".
            pair_hole = bool(holes)
            for hole in holes:
                errors_by_rc[outcome.rc_id].append(hole)
                ineligible[outcome.rc_id] = True
            # The floor on the PAIR: two sides each missing a
            # different item both pass a per-side floor while the pair sits
            # lower — the row's own `coverage` is the number that matters.
            for row in eval_rows:
                if row.coverage is not None and row.coverage < ctx.coverage_floor:
                    errors_by_rc[outcome.rc_id].append(
                        ErrorInfo(
                            error_class="provider_error",
                            detail=(
                                f"eval {eval_id} {row.score_key}: paired val "
                                f"coverage {row.coverage:.0%} is below the "
                                f"{ctx.coverage_floor:.0%} floor"
                            ),
                        )
                    )
                    ineligible[outcome.rc_id] = True
                    pair_hole = True
            short_sides: set[str] = set()
            for side, side_runs, side_health, other_runs in (
                ("candidate", candidate_runs, candidate_health, baseline_runs),
                ("baseline", baseline_runs, baseline_health, candidate_runs),
            ):
                shortfall = _coverage_shortfall(
                    side_runs,
                    side_health,
                    ctx.coverage_floor,
                    fallback_total=pairable_item_count(other_runs),
                )
                if shortfall is not None:
                    stored, total = shortfall
                    short_sides.add(side)
                    errors_by_rc[outcome.rc_id].append(
                        ErrorInfo(
                            error_class="provider_error",
                            detail=(
                                f"eval {eval_id} {side}-side val coverage "
                                f"{stored}/{total} is below the "
                                f"{ctx.coverage_floor:.0%} floor"
                            ),
                        )
                    )
                    ineligible[outcome.rc_id] = True
            if (
                "candidate" not in short_sides
                and not candidate_health.n_expected
                and baseline_health.n_expected
                and _coverage_shortfall(
                    candidate_runs,
                    candidate_health,
                    ctx.coverage_floor,
                    fallback_total=baseline_health.n_expected,
                )
                is not None
            ):
                # A cached candidate fill read against the baseline's stored
                # count: the baseline's job total shows its own shortfall.
                short_sides.add("candidate")
            if "baseline" in short_sides:
                baseline_holed = True
            if "candidate" in short_sides or (
                pair_hole and "baseline" not in short_sides
            ):
                candidate_side[outcome.rc_id] = True
    for o in candidates:
        if ineligible[o.rc_id]:
            reasons = [e.detail for e in errors_by_rc[o.rc_id]]
            ctx.log.event("gate_candidate_ineligible", rc_id=o.rc_id, reasons=reasons)
            logger.warning(
                "gate: candidate %s ineligible — %s", o.rc_id, "; ".join(reasons)
            )
    # The val pass is real measurement spend — potentially the run's largest
    # — and must reach the spend accounting like every other cost.
    # Row spend covers candidate + baseline-fill records (compare_rows splits
    # the eval's total across its rows, so summing rows recovers it).
    ctx.log.event(
        "spend",
        source="val_pass",
        lane=PROVIDER_LANE,
        cost_usd=sum(row.spend_usd for rows in rows_by_rc.values() for row in rows),
        evidence_cost_usd=sum(
            row.evidence_spend_usd for rows in rows_by_rc.values() for row in rows
        ),
    )
    tables = [
        CandidateValTable(
            rc_id=o.rc_id,
            experiment_memory_id=o.experiment_memory_id,
            per_eval=rows_by_rc[o.rc_id],
            errors=errors_by_rc[o.rc_id],
            ineligible=ineligible[o.rc_id],
            skipped=list(skipped),
        )
        for o in candidates
    ]
    baseline_side_only = {
        o.rc_id
        for o in candidates
        if ineligible[o.rc_id] and not candidate_side[o.rc_id]
    }
    return ValAssembly(tables, baseline_side_only, baseline_holed)


def _coverage_shortfall(
    runs: list[dict[str, Any]],
    health: JobHealth,
    floor: float,
    fallback_total: int = 0,
) -> tuple[int, int] | None:
    """(stored, expected) when a measured side's coverage sits below the
    floor; None when at/above it or when no expectation is known at all.
    A side with no job total (a free cache read, or a job that stored zero
    rows) takes the OTHER side's stored item count as its expectation,
    so such a side is not exempt from the floor. A side
    whose job DID report a total keeps it: a 10-row job reads 10/10 here, and
    the pair-level `row.coverage` check above is what catches a 10-of-25
    pairing against a fuller other side."""
    total = health.n_expected or fallback_total
    if not total:
        return None
    stored = pairable_item_count(runs)
    if stored / total < floor:
        return stored, total
    return None


async def _active_evals(ctx: Ctx) -> list[tuple[dict[str, Any], str]]:
    """The active set, pinned: an eval with a spec is active iff the
    spec's status is "active"; no default eval config → non-active (each eval
    always runs its default config, never loop-chosen). An eval Kiln couldn't
    load at setup is left out for the whole run."""
    base = f"/api/projects/{ctx.target.project_id}/tasks/{ctx.target.task_id}"
    # Same envelope the setup read handles, and the same reason to go through
    # one reader: an unwrapped body here is a dict, and iterating it yields its
    # KEYS — so every wave would silently see an empty active set.
    eval_rows = await ctx.kiln.call("GET", f"{base}/evals")
    evals, eval_load_errors = eval_rows_from_response(f"{base}/evals", eval_rows)
    if eval_load_errors:
        logger.warning(
            "%s: the server could not read %d eval(s); this wave measures without them",
            f"{base}/evals",
            eval_load_errors,
        )
    # A reshaped body must fail, not read as "no specs": that would count
    # every archived eval as active.
    specs = _require_rows(f"{base}/specs", await ctx.kiln.call("GET", f"{base}/specs"))
    active = [
        (eval_def, config_id)
        for eval_def, config_id in measurable_evals(evals, specs)
        if str(eval_def["id"]) not in ctx.unloadable_evals
    ]
    judges = ctx.analyzer.pinned_judges
    if judges is not None:
        active = [
            (e, judge) for e, judge in active if judges.get(str(e["id"])) == judge
        ]
        ctx.missing_active_evals = judges.keys() - {str(e["id"]) for e, _ in active}
        if ctx.missing_active_evals:
            ctx.log.event(
                "eval_judges_changed",
                eval_ids=sorted(ctx.missing_active_evals),
                line="An active eval or its default judge changed. Restart the run to use the new configuration.",
            )
    return active


async def _eval_train_sizes(ctx: Ctx, baseline_rc_id: str) -> dict[str, int]:
    sizes, _latency, _rows, _runs = await _eval_train_sizes_and_latency(
        ctx, baseline_rc_id
    )
    return sizes


async def _eval_train_sizes_and_latency(
    ctx: Ctx, baseline_rc_id: str
) -> tuple[
    dict[str, int],
    LatencyComparison | None,
    list[TrainDetectability],
    list[dict[str, Any]],
]:
    """Measurable train items per active eval, for `BatchPlanInput.eval_sizes`.
    Counted from the baseline's STORED train runs rather than the
    dataset's nominal size, because stored runs are what a comparison can
    actually pair, and a nominal count overstates exactly where coverage holes
    make an undetectable bar most likely. The last value is those stored
    train rows themselves, every active eval together, for the check of the
    spread of labels (`baseline_label_spreads`). Counted through
    `pairable_item_count`, not `len`, for the same reason one step down: the
    pairing is by item id, so duplicate records collapse and item-less records
    drop — a raw record count re-introduces the overstatement in the same
    partial-coverage case. Each wave reads the current coverage of the setup evals.

    Advisory input, so no read here may cost a wave: an eval whose count cannot
    be fetched is simply absent from the map (never zero, which would read as a
    measured emptiness the planner should act on). `KilnError` covers both HTTP
    and transport failures — the no-degradation rule is about measurement,
    and if Kiln is genuinely unreachable the very next call (the plan dispatch's
    own reads) surfaces it with a better message than a count read can."""
    try:
        active = await _active_evals(ctx)
    except KilnError:
        ctx.log.event("eval_sizes_unavailable")
        return {}, None, [], []
    sizes: dict[str, int] = {}
    latencies: dict[str, float] = {}
    detect: list[TrainDetectability] = []
    stored: list[dict[str, Any]] = []
    for eval_def, eval_config_id in active:
        eval_id = eval_def["id"]
        try:
            runs = await ctx.analyzer.stored_results(
                eval_id, eval_config_id, baseline_rc_id, "train"
            )
        except KilnError:
            ctx.log.event("eval_size_unavailable", eval_id=eval_id)
            continue
        sizes[eval_id] = pairable_item_count(runs)
        stored += runs
        latencies.update({f"{eval_id}:{k}": v for k, v in item_latencies(runs).items()})
        # What these same TRAIN rows can show, per score — the
        # planner's `train_detectability` (`kiln_harness_tuner.detectability`).
        detect += await train_detectability(
            ctx,
            baseline_rc_id,
            [(eval_def, eval_config_id)],
            ctx.train_split_sizes,
            runs=runs,
        )
    return sizes, baseline_latency_summary(latencies), detect, stored


async def baseline_label_spreads(
    ctx: Ctx, rc_id: str, runs: Sequence[dict[str, Any]]
) -> tuple[list[LabelSpread], str | None]:
    """The planner's `label_spreads` and `label_spread_note` for the present
    baseline (`kiln_harness_tuner.label_spread`), from the stored train rows
    that the planning step has just read. Advisory, like the other planner
    inputs: a failure gives no row and a note, never a lost wave."""
    try:
        rows = await run_config_spreads(ctx, rc_id, "baseline", [], runs=runs)
        note = load_setup(ctx).note
    except ProviderQuotaError:
        raise
    except Exception as exc:  # advisory: the plan goes on without the check
        ctx.log.event("label_spread_failed", rc=rc_id, error=str(exc)[:300])
        return [], f"the check failed ({type(exc).__name__})"
    if ctx.label_setup is not None and ctx.label_setup.fields:
        if not rows:
            empty = (
                "no train item has both an expected label and a stored output"
                " of the baseline"
            )
            note = f"{empty}. {note}" if note else empty
        log_spreads(ctx, rc_id, "baseline", rows, note)
    return rows, note


def baseline_latency_summary(latencies: dict[str, float]) -> LatencyComparison | None:
    """Where the baseline stands on its stored train drives: median, p90 and
    spread over its items. The `candidate_*` fields stay unset — this is one
    arm, not a comparison."""
    return single_arm(
        latencies,
        method="eval_runs",
        split="train",
        note="the baseline alone, from its stored train eval runs",
    )


# ---- Measure the baseline before wave 1 ----


def _train_split_sizes(ctx: Ctx) -> dict[str, int]:
    """eval id -> train split size, from the project on disk (the
    orchestrator's read). Empty when the project cannot be read — then only
    an eval with no stored train row at all is measured."""
    try:
        if ctx.analyzer.split_visibility is not None:
            return {
                e: len(keys)
                for e, keys in ctx.analyzer.split_visibility("train").items()
            }
        sizes: dict[str, int] = {}
        for task_dir in task_dirs(Path(ctx.target.project_path), ctx.target.task_id):
            member, _loaded = membership(task_dir)
            for eval_id, splits in member.by_eval.items():
                sizes[eval_id] = len(splits["train"])
        return sizes
    except (QuarantineError, OSError):
        return {}


def baseline_is_covered(have: int, want: int | None, floor: float) -> bool:
    """Do `have` stored train rows cover a split of `want` items? Unknown
    size: any row counts. Known: at least `floor` of it, and at least one."""
    if want is None:
        return have > 0
    return have > 0 and have >= math.ceil(floor * want)


async def prepare_baseline(ctx: Ctx, rc_id: str) -> None:
    """Before wave 1: the baseline measured on train on every active eval
    (only where its stored rows fall short of the split — Kiln's item cache
    runs just the missing items), and under `speed` or `cost` its judge-free
    timing on the fixed speed sample. Wave 1's planner then plans on eval
    sizes and, under speed or cost, on the baseline's own median and p90. It is the
    measurement the first arm would otherwise pay for its parent, paid once and up
    front, in every objective: the quality planner needs the eval sizes
    too.

    The train measurement and the timing pass run CONCURRENTLY:
    the measurement takes most of setup's wall-clock, and the timing is only
    drives. The baseline's timing is therefore taken under the load of its
    own eval jobs; it is the planner's orientation, never a verdict — every
    comparison that decides is paired in one window later. The screening
    pool needs the measured rows, so it is drawn after both."""
    if not ctx.measure_baseline_first:
        return
    if is_efficiency(ctx.objective):
        await asyncio.gather(
            _measure_baseline_train(ctx, rc_id),
            ensure_baseline_speed(ctx, rc_id),
        )
    else:
        await _measure_baseline_train(ctx, rc_id)


async def _baseline_progress(ctx: Ctx, rc_id: str, done: asyncio.Event) -> None:
    """Every `progress_interval_secs` while the baseline is measured, one
    line: items done of total per eval, from the running jobs' own progress
    ("baseline measuring: Strict Count 40/120, Tone 12/30 (1 errored) —
    2 job(s) running"). Never fails the measurement."""
    while True:
        try:
            await asyncio.wait_for(done.wait(), timeout=ctx.progress_interval_secs)
            return
        except TimeoutError:
            pass
        jobs = {
            job_id: eval_id
            for job_id, (eval_id, job_rc, split) in dict(
                ctx.analyzer.running_jobs
            ).items()
            if job_rc == rc_id and split == "train"
        }
        if not jobs:
            continue
        parts = []
        for job_id, eval_id in sorted(jobs.items(), key=lambda kv: kv[1]):
            try:
                record = await ctx.kiln.call("GET", f"/api/jobs/{job_id}")
                name = await _eval_name(ctx, eval_id)
            except Exception:  # a progress line is information only
                continue
            progress = (record or {}).get("progress") or {}
            ok = int(progress.get("success") or 0)
            bad = int(progress.get("error") or 0)
            total = progress.get("total")
            part = f"{name} {ok + bad}/{total if total is not None else '?'}"
            parts.append(part + (f" ({bad} errored)" if bad else ""))
        if parts:
            ctx.log.event(
                "baseline_progress",
                rc_id=rc_id,
                line=(
                    "baseline measuring: "
                    + ", ".join(parts)
                    + f" — {len(jobs)} job(s) running"
                ),
            )


async def _eval_name(ctx: Ctx, eval_id: str) -> str:
    try:
        return str((await ctx.analyzer.fetch_eval(eval_id)).get("name") or eval_id)
    except Exception:
        return eval_id


async def _measure_baseline_train(ctx: Ctx, rc_id: str) -> None:
    """The baseline's train measurement at setup, logged as one line."""
    started = ctx.clock()
    ctx.log.event(
        "phase_start",
        name="baseline_measure",
        label="Setup: measuring the baseline on train…",
    )
    try:
        expected = await asyncio.to_thread(_train_split_sizes, ctx)
        active = await _active_evals(ctx)

        async def one(eval_def: dict[str, Any], config_id: str):
            eval_id = str(eval_def["id"])
            want = expected.get(eval_id)
            try:
                stored = await ctx.analyzer.stored_results(
                    eval_id, config_id, rc_id, "train"
                )
            except KilnError:
                stored = []
            have = pairable_item_count(stored)
            if baseline_is_covered(have, want, ctx.coverage_floor):
                return eval_id, have, want, "stored", 0.0
            try:
                runs, health = await ctx.analyzer.ensure_measured(
                    eval_id, config_id, rc_id, "train"
                )
            except MeasurementFailed as fail:
                return eval_id, have, want, f"failed ({fail.error.detail[:80]})", 0.0
            return (
                eval_id,
                pairable_item_count(runs),
                want if want is not None else health.n_expected,
                "measured",
                ctx.analyzer.fresh_runs_cost(runs),
            )

        done = asyncio.Event()
        reporter = asyncio.create_task(_baseline_progress(ctx, rc_id, done))
        try:
            results = await asyncio.gather(*(one(e, c) for e, c in active))
        finally:
            done.set()
            await reporter
    finally:
        ctx.log.event(
            "phase_end", name="baseline_measure", elapsed_secs=ctx.clock() - started
        )
    cost = sum(r[4] for r in results)
    ctx.log.event(
        "spend",
        source="baseline_measure",
        lane=PROVIDER_LANE,
        cost_usd=cost,
        evidence_cost_usd=cost,
    )
    parts = [
        f"{eid} {have}/{want if want is not None else '?'}"
        + ("" if how == "stored" else f" {how}")
        for eid, have, want, how, _c in results
    ]
    line = (
        f"baseline measured on train ({rc_id}): "
        + (", ".join(parts) if parts else "no active eval")
        + f" — ${cost:.2f} this run"
    )
    ctx.log.event(
        "baseline_measured",
        rc_id=rc_id,
        line=line,
        evals={r[0]: {"stored": r[1], "expected": r[2], "how": r[3]} for r in results},
        cost_usd=cost,
    )
    logger.info("%s", line)


async def ensure_baseline_speed(ctx: Ctx, rc_id: str) -> LatencyComparison | None:
    """The baseline's judge-free timing on the fixed speed sample of train
    items, reused while the same sample stays eligible. Logged as one line."""
    try:
        inputs = await _timing_sample(ctx, "train")
    except (QuarantineError, OSError):
        inputs = []
    sample = tuple((inp.eval_id, inp.id) for inp in inputs)
    if rc_id in ctx.baseline_speed and ctx.baseline_speed_sample.get(rc_id) == sample:
        return ctx.baseline_speed[rc_id]
    ctx.baseline_cost.pop(rc_id, None)
    summary: LatencyComparison | None = None
    if inputs:
        drives = await timed_drives(ctx, [rc_id], inputs, "baseline")
        ctx.log.event(
            "spend",
            source="latency_drives",
            lane=PROVIDER_LANE,
            cost_usd=drives.cost,
            evidence_cost_usd=drives.cost,
        )
        summary = single_arm(
            drives.latencies[rc_id],
            method="paired_drive",
            split="train",
            note="the baseline alone, driven judge-free on the fixed speed sample",
        )
        ctx.baseline_cost[rc_id] = single_arm(
            (drives.costs or {}).get(rc_id, {}),
            method="paired_drive",
            split="train",
            note="the baseline alone: per-request cost of the task call",
        )
        if ctx.baseline_cost[rc_id] is not None:
            ctx.baseline_cost[rc_id].metric = "cost_usd"  # type: ignore[union-attr]
        n = len(drives.latencies[rc_id])
        if summary is not None:
            summary.planned_items = drives.planned
            summary.dropped_items = dict(drives.failures[rc_id])
            if n < paired_floor(drives.planned):
                summary.incomplete = True
                summary.note = incomplete_note(
                    n, drives.planned, drives.failures[rc_id]
                )
    ctx.baseline_speed_sample[rc_id] = sample
    ctx.baseline_speed[rc_id] = summary
    line = (
        f"baseline {summary.note}"
        if summary is not None and summary.incomplete
        else arm_line("baseline speed", summary)
    )
    ctx.log.event("baseline_speed", rc_id=rc_id, line=line, latency=summary)
    logger.info("%s", line)
    return summary


# ---- Probe run configs leave the project at wave end ----

PROBE_RC_PREFIX = "PROBE "


def _probe_archive_candidates(
    run_dir: Path, target_task: TargetBlock, keep: set[str]
) -> list[tuple[str, Path]]:
    owned = run_dir / "probe_run_configs"
    probe_ids = {path.name for path in owned.glob("*") if path.is_file()}
    sessions = probe_sessions(run_dir)
    if not probe_ids and not sessions:
        return []
    project_root = Path(target_task.project_path).expanduser().resolve()
    dirs = task_dirs(project_root, target_task.task_id)
    try:
        for task_dir in dirs:
            keep.update(probe_references(project_root, task_dir))
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        logger.warning("Could not verify probe run config references: %s", exc)
        return []
    candidates: list[tuple[str, Path]] = []
    for task_dir in dirs:
        for folder in sorted((task_dir / "run_configs").glob("*")):
            try:
                data = json.loads((folder / "task_run_config.kiln").read_text())
            except (OSError, ValueError):
                continue
            rc_id = str(data.get("id"))
            if rc_id in keep:
                continue
            try:
                owned_config = rc_id in probe_ids or is_session_probe(
                    folder, target_task.project_id, target_task.task_id, rc_id, sessions
                )
            except (ValueError, OSError):
                continue
            if not owned_config:
                continue
            candidates.append((rc_id, folder))
    return candidates


async def archive_probe_run_configs(ctx: Ctx) -> int:
    """Quarantine unreferenced run configs whose creation this run observed."""
    if ctx.quarantine_root is None or ctx.run_dir is None:
        return 0
    candidates = await asyncio.to_thread(
        _probe_archive_candidates, ctx.run_dir, ctx.target, set(ctx.policy_exempt_rcs)
    )
    sessions = await asyncio.to_thread(probe_sessions, ctx.run_dir)
    moved = [
        rc_id
        for rc_id, folder in candidates
        if await archive_tuner_config(ctx, rc_id, folder, probe_sessions=sessions)
    ]
    if moved:
        ctx._rc_pairs.clear()
        ctx._rc_sub_agent_tools.clear()
        line = f"archived {len(moved)} probe run config(s) out of the project"
        ctx.log.event("probe_rcs_archived", rc_ids=moved, line=line)
        logger.info("%s", line)
    return len(moved)


async def _close_sub_agents_safely(ctx: Ctx) -> None:
    """`close_sub_agents` on an exit that is already an error (a quota stop,
    a fatal error): it never adds an error of its own."""
    try:
        await close_sub_agents(ctx)
    except Exception as exc:
        logger.warning("could not close the run's sub-agents: %r", exc)


async def close_sub_agents(ctx: Ctx) -> int:
    """The run-end step for the sub-agents recorded by this run’s build workflows: say which project run configs can call
    each one, and archive the tool of each one that NO run config attaches.
    Such a tool is debris of a build: nothing can call it. A tool that a run
    config attaches is never archived, promoted or not, so every run config
    this run measured still runs. No task is deleted. One `sub_agents` event
    carries the records, for the report. Best-effort: a failure is logged,
    never fatal. Returns how many tools it archived."""
    if ctx.run_dir is None:
        return 0
    created = created_sub_agents(ctx.run_dir)
    if not created:
        return 0
    project = f"/api/projects/{ctx.target.project_id}"
    try:
        attached = await project_tool_attachments(
            ctx.kiln.call,
            ctx.target.project_id,
            ctx.target.task_id,
            KILN_TASK_TOOL_PREFIX,
        )
    except (KilnError, ValueError, OSError) as exc:
        ctx.log.event("sub_agents_unread", error=repr(exc)[:200])
        attached = None
    records: list[SubAgentRecord] = []
    archived = 0
    for made in created:
        record = SubAgentRecord(
            task_id=made.task_id,
            tool_id=made.tool_id,
            run_config_id=made.run_config_id,
            attached_by=attached.get(made.tool_id or "", [])
            if attached is not None
            else None,
        )
        records.append(record)
        if made.tool_id is None:
            continue
        try:
            sub = await read_sub_agent(
                ctx.kiln.call, ctx.target.project_id, made.tool_id
            )
        except KilnError:
            sub = None
        if sub is not None:
            record.tool_name = sub.tool_name or None
            record.model_provider_name, record.model_name = sub.pair
            record.archived = sub.archived
        if (
            sub is None
            or sub.run_config is None
            or record.attached_by is None
            or record.attached_by
            or record.archived
        ):
            continue
        try:
            await ctx.kiln.call(
                "POST",
                f"{project}/tool_servers/{made.tool_id.removeprefix(KILN_TASK_TOOL_PREFIX)}"
                "/archive",
                body={"is_archived": True},
            )
        except KilnError as exc:
            logger.warning("could not archive sub-agent tool %s: %s", made.tool_id, exc)
            continue
        record.archived = True
        archived += 1
    line = f"sub-agents: this run created {len(records)}" + (
        f"; archived {archived} tool(s) that no run config attaches" if archived else ""
    )
    ctx.log.event(
        "sub_agents",
        sub_agents=[r.model_dump(mode="json") for r in records],
        archived=archived,
        line=line,
    )
    logger.info("%s", line)
    return archived


async def _allowed_models(ctx: Ctx, baseline_rc_id: str) -> list[dict[str, str]]:
    """`BatchPlanInput.allowed_models`: what the server offers, filtered by
    the model policy. Advisory — a failed read is logged, never a lost wave.
    Under `--models keep` the policy is the baseline's one pair, so the list
    holds the baseline's own model alone. It is never empty there: the
    planner plans arms only on listed models, and an empty list reads as "no
    arm at all"."""
    if ctx.keep_model and (ctx.model_policy is None or ctx.keep_unpinned):
        # The baseline's pair could not be read at start-up, so nothing is
        # pinned; the planner still gets the baseline's model alone.
        return await _baseline_model_row(ctx, baseline_rc_id)
    try:
        available = await ctx.kiln.call("GET", "/api/available_models")
    except KilnError:
        ctx.log.event("available_models_unavailable")
        return []
    rows = [
        row
        for row in allowed_models(
            ctx.model_policy, available if isinstance(available, list) else []
        )
        # A model the preflight flagged is not offered to plans.
        if (row["provider"], row["model"]) not in ctx.flagged_models
    ]
    if not rows and ctx.keep_model:
        return await _baseline_model_row(ctx, baseline_rc_id)
    return rows


async def _baseline_model_row(ctx: Ctx, baseline_rc_id: str) -> list[dict[str, str]]:
    """The baseline's (provider, model) as the one `allowed_models` row, or
    nothing when the baseline's run config cannot be read."""
    try:
        props = await _parent_props(ctx, baseline_rc_id)
    except (ProbeSetupError, KilnError):
        return []
    provider, model = props.get("model_provider_name"), props.get("model_name")
    if not (isinstance(provider, str) and isinstance(model, str)):
        return []
    return [{"provider": provider, "model": model, "name": model}]


# ---- The start-up quarantine and the model policy ----


def run_quarantine(ctx: Ctx) -> None:
    """Decide the splits (`kiln_harness_tuner.quarantine`), hand the held-out ids to the
    analyzer's train-read check, and write the frozen TRAIN item set used by trusted code. Stored val/test
    results stay in the project; the clients use private role sessions.
    Raises QuarantineError or TrainSetError — start-up refusals — when it
    cannot decide."""
    if ctx.quarantine_root is None:
        return
    project_root = Path(ctx.target.project_path).expanduser().resolve()
    report = survey_heldout(project_root, ctx.target.task_id)
    heldout_ids = heldout_item_ids(project_root, ctx.target.task_id)
    if ctx.train_set_path is not None:
        train = compute_train_set(project_root, ctx.target.task_id)
        train.write(ctx.train_set_path)

        ctx.analyzer.split_visibility = partial(
            measurement_items, project_root, ctx.target.task_id, train
        )
        if ctx.use_train_labels_for_open_questions:
            ctx.policy_train_ids = train.ids
        ctx.log.event(
            "train_set",
            line=(
                f"frozen train set: {len(train.ids)} item(s) across {len(train.per_eval)} eval(s)"
            ),
            items=len(train.ids),
        )
    ctx.analyzer.heldout_ids = heldout_ids
    for tag, count in sorted(report.orphan_tags.items()):
        # A tag whose name says held out, on items no current
        # eval's split defines — held out all the same, and said so.
        ctx.log.event(
            "heldout_tag",
            tag=tag,
            items=count,
            line=(
                f"held-out tag {tag!r} on {count} item(s): no current eval's split"
                " uses it — treated as held out (train set and read checks)"
            ),
        )
    line = (
        f"held out: {report.heldout_items} item(s);"
        f" {report.stored_eval_runs} eval run(s) and {report.stored_task_runs}"
        " task run(s) on them stay in the project — agents reach train items"
        " only (Kiln roles and private sessions)"
        + (
            f" ({report.orphan_items} item(s) held out by a val_/test_ tag"
            " no eval uses)"
            if report.orphan_items
            else ""
        )
    )
    ctx.log.event(
        "quarantine",
        line=line,
        orphan_items=report.orphan_items,
        stored_eval_runs=report.stored_eval_runs,
        stored_task_runs=report.stored_task_runs,
        heldout_items=report.heldout_items,
        overlap_items=report.overlap_items,
        kept_shared_task_runs=report.kept_shared_task_runs,
    )
    logger.info("%s", line)
    # `overlap_items` counts both kinds; the two sets are disjoint.
    if shared_ids := report.overlap_items - report.text_overlap_items:
        logger.warning(
            "split check: %d item(s) match both train and val/test splits."
            " The tuner excludes them from its train set. Kiln withholds their"
            " rows from agents, even in train results"
            " for another eval. Use disjoint splits to expose these train rows.",
            shared_ids,
        )
    if report.text_overlap_items:
        logger.warning(
            "split check: %d train item(s) have the same input text as a val/test"
            " item. The tuner excludes them from its train set, but Kiln does not"
            " withhold them: an agent can still read them by id. Remove the"
            " duplicates from train to keep the held-out text out of tuning.",
            report.text_overlap_items,
        )


async def _rc_pair(ctx: Ctx, rc_id: str) -> tuple[str | None, str | None]:
    if rc_id not in ctx._rc_pairs:
        for row in await task_run_configs(ctx):
            ctx._rc_pairs[str(row.get("id"))] = run_config_pair(row)
            ctx._rc_sub_agent_tools[str(row.get("id"))] = tuple(
                dict.fromkeys(sub_agent_tool_ids(row.get("run_config_properties")))
            )
    return ctx._rc_pairs.get(rc_id, (None, None))


async def rc_sub_agent_pairs(
    ctx: Ctx, rc_id: str
) -> dict[str, tuple[str | None, str | None]]:
    """tool id -> the (provider, model) of each sub-agent the run config
    attaches, and of the sub-agents of those, `MAX_USAGE_DEPTH` levels
    down. (None, None) for a tool whose Kiln task tool or pinned run config
    is not found: the policy then refuses it. Raises a `KilnError` that is
    not a 404; nothing read before it is lost from the cache."""
    await _rc_pair(ctx, rc_id)
    pairs: dict[str, tuple[str | None, str | None]] = {}
    level = list(ctx._rc_sub_agent_tools.get(rc_id, ()))
    for _depth in range(MAX_USAGE_DEPTH):
        below: list[str] = []
        for tool_id in level:
            if tool_id in pairs:
                continue
            if tool_id not in ctx._sub_agent_pairs:
                try:
                    sub = await read_sub_agent(
                        ctx.kiln.call, ctx.target.project_id, tool_id
                    )
                except KilnAPIError as exc:
                    if exc.status_code != 404:
                        raise
                    sub = None
                # A tool pins its run config for good, so this never changes.
                ctx._sub_agent_pairs[tool_id] = sub.pair if sub else (None, None)
                ctx._sub_agent_children[tool_id] = (
                    sub_agent_tool_ids(sub.properties) if sub else ()
                )
            pairs[tool_id] = ctx._sub_agent_pairs[tool_id]
            below += ctx._sub_agent_children.get(tool_id, ())
        level = below
    return pairs


async def policy_refusal(ctx: Ctx, rc_id: str) -> str | None:
    """None when `rc_id` may be measured and promoted; else why not: its
    model is outside the model policy, or it breaks the tool lock. The
    baseline chain is exempt (`Ctx.policy_exempt_rcs`)."""
    if rc_id in ctx.policy_exempt_rcs:
        return None
    if ctx.model_policy is not None:
        provider, model = await _rc_pair(ctx, rc_id)
        refusal = ctx.model_policy.refusal(provider, model)
        if refusal is not None:
            return f"rc {rc_id}: {refusal}"
        # The policy holds for the sub-agents too: a `kiln_task::` tool
        # sends the task's data to the model of the run config it pins. A
        # sub-agent that cannot be read is refused, not let through: the
        # gate and the measurement guard must not die on one read.
        try:
            subs = await rc_sub_agent_pairs(ctx, rc_id)
        except KilnError as exc:
            return f"rc {rc_id}: its sub-agents could not be read ({repr(exc)[:160]})"
        for tool_id, pair in subs.items():
            refusal = ctx.model_policy.refusal(*pair, sub_agent=True)
            if refusal is not None:
                return f"rc {rc_id}: sub-agent tool {tool_id}: {refusal}"
    refusal = await tool_lock_refusal(ctx, rc_id)
    return None if refusal is None else f"rc {rc_id}: {refusal}"


async def tool_lock_refusal(ctx: Ctx, rc_id: str) -> str | None:
    """Why `rc_id` breaks the tool lock, or None. Check every candidate, including configurations created outside this run.
    A run config or a code tool that cannot be read is refused."""
    lock = ctx.tool_lock
    if not lock:
        return None
    if rc_id in ctx._rc_lock_refusals:
        return ctx._rc_lock_refusals[rc_id]
    row = next(
        (r for r in await task_run_configs(ctx) if str(r.get("id")) == rc_id), None
    )
    if row is None:
        return "the run config was not found, so the tool lock cannot be checked"
    tools = run_config_tool_ids(row.get("run_config_properties"))
    refusal = lock.dropped(tools)
    if refusal is None:
        try:
            refusal = await wrapped_tool_lock_refusal(
                ctx.kiln.call, ctx.target.project_id, lock, tools
            )
        except (KilnError, ValueError) as exc:
            return f"the saved tools could not be read ({exc}), so the tool lock cannot be checked"
    ctx._rc_lock_refusals[rc_id] = refusal
    return refusal


async def lock_baseline_tools(ctx: Ctx, rc_id: str) -> None:
    """Write the run's `restrictions.json`, with the tool lock and the tools the baseline attaches: a code tool among
    them is not a new wrapper. A locked tool that the baseline does not
    attach stops the start: the lock would refuse every candidate."""
    restrictions = ctx.restrictions
    if not restrictions:
        return
    tools: list[str] = []
    if restrictions.locked_tools:
        try:
            tools = run_config_tool_ids(await _parent_props(ctx, rc_id))
        except (ProbeSetupError, KilnError) as exc:
            raise SetupPreconditionError(
                f"--lock-tool: the tools of the baseline {rc_id} could not be"
                f" read ({exc}).\nfix: check that Kiln is running, then start"
                " again."
            ) from exc
        missing = [t for t in restrictions.locked_tools if t not in tools]
        if missing:
            raise SetupPreconditionError(
                f"--lock-tool: the baseline {rc_id} does not attach"
                f" {', '.join(missing)}.\nIts tools: {', '.join(tools) or 'none'}."
                "\nfix: give each tool id as the run config lists it, or drop"
                " the flag."
            )
    if ctx.run_dir is not None:
        ctx.tool_lock = write_restrictions(ctx.run_dir, restrictions, tools)
    else:
        ctx.tool_lock = ToolLock(restrictions.locked_tools, frozenset(tools))
    ctx.log.event(
        "restrictions",
        statements=restrictions.statements(),
        limits=restrictions.limits(),
        locked_tools=list(restrictions.locked_tools),
    )


async def require_policy(ctx: Ctx, rc_id: str) -> None:
    """The analyzer's `rc_guard`: raises before any eval job on a refused rc —
    outside the policy, or on a model the preflight flagged this run
    (the full run-specific policy is enforced before measurement)."""
    refusal = await policy_refusal(ctx, rc_id)
    if refusal is None and ctx.flagged_models and rc_id not in ctx.policy_exempt_rcs:
        provider, model = await _rc_pair(ctx, rc_id)
        flagged = flagged_reason(ctx, provider, model)
        if flagged is not None:
            refusal = (
                f"rc {rc_id}: the model preflight flagged its model"
                f" {provider}/{model} this run: {flagged}"
            )
    if refusal is not None:
        ctx.log.event("model_policy_refused", rc_id=rc_id, reason=refusal)
        raise ModelPolicyRefused(refusal)


async def require_built_rc(
    ctx: Ctx, item_id: str, rc_id: str, parent_rc_id: str
) -> None:
    """Check a native builder's saved config against the parent the plan selected."""
    try:
        rows = {
            str(row["id"]): row
            for row in await task_run_configs(ctx)
            if row.get("id") is not None
        }
        candidate = rows.get(rc_id, {})
        props = candidate.get("run_config_properties")
        if not isinstance(props, dict):
            raise InheritError(
                f"run config {rc_id} has no saved properties in this task"
            )
        if props.get("type", "kiln_agent") != "kiln_agent":
            raise InheritError(f"run config {rc_id} is not a kiln_agent")
        if not all(run_config_pair(candidate)):
            raise InheritError(f"run config {rc_id} has no saved model or provider")
        await require_policy(ctx, rc_id)
        parent = rows.get(parent_rc_id, {}).get("run_config_properties")
        if not isinstance(parent, dict):
            raise InheritError(
                f"parent run config {parent_rc_id} has no saved properties in this task"
            )
        check_frozen(parent, props)
        await check_saved_levers(ctx, parent, props)
    except (ValueError, KilnError, OSError) as exc:
        ctx.log.event("built_rc_refused", item_id=item_id, rc_id=rc_id, reason=str(exc))
        raise ModelPolicyRefused(str(exc)) from exc


async def pin_baseline_model(ctx: Ctx, rc_id: str) -> None:
    """`--models keep`: the policy of the baseline's one (provider, model),
    set on `ctx` and written to the run directory, for trusted build workflows. From here on the code
    refuses every other model, as for a policy file. A baseline whose pair
    cannot be read pins nothing: the run says so, and the planner still
    gets the baseline's model alone (`_allowed_models`)."""
    if not ctx.keep_model or ctx.model_policy is not None:
        return
    try:
        provider, model = await _rc_pair(ctx, rc_id)
    except KilnError:
        provider = model = None
    if not provider or not model:
        ctx.log.event("keep_model_unpinned", rc_id=rc_id)
        logger.warning(
            "%s: the baseline %s names no provider and model, so its model is"
            " not pinned in code",
            KEEP_SOURCE,
            rc_id,
        )
        if not ctx.model_restrictions:
            return
        # Nothing is pinned, but the stated restrictions still hold.
        ctx.keep_unpinned = True
        data = with_restrictions(
            open_policy("The stated restrictions."), ctx.model_restrictions
        )
    else:
        # To keep the models is to keep the sub-agents' models too, for the
        # sub-agents only (`sub_agent_exceptions`).
        try:
            subs = await rc_sub_agent_pairs(ctx, rc_id)
        except KilnError:
            subs = {}
        kept = keep_policy(
            provider, model, [(p, m) for p, m in subs.values() if p and m]
        )
        data = with_restrictions(kept, ctx.model_restrictions)
        if not ctx.model_restrictions:
            data.pop("restrictions")
    ctx.model_policy = ModelPolicy.from_json(data, source=KEEP_SOURCE)
    if provider and model and ctx.model_restrictions:
        refusal = ctx.model_policy.refusal(provider, model)
        if refusal is not None:
            raise SetupPreconditionError(
                f"{KEEP_SOURCE} keeps the task's model, and a stated restriction"
                f" refuses it: {refusal}.\nfix: let the task move to another"
                " model (--models any, or a model policy), or change the"
                " restriction."
            )
    if ctx.run_dir is not None:
        (ctx.run_dir / "model_policy.json").write_text(
            json.dumps(data, indent=1) + "\n", encoding="utf-8"
        )
    if provider and model:
        ctx.log.event("keep_model_pinned", rc_id=rc_id, provider=provider, model=model)


async def _note_baseline_policy(ctx: Ctx, rc_id: str) -> None:
    """The baseline is measured whatever its model (it is the operator's
    starting point); when the policy would refuse it, say so once, loudly —
    every arm must move off that model."""
    if ctx.model_policy is None:
        return
    try:
        provider, model = await _rc_pair(ctx, rc_id)
    except KilnError:
        return
    refusal = ctx.model_policy.refusal(provider, model)
    if refusal is not None:
        ctx.log.event("baseline_outside_policy", rc_id=rc_id, reason=refusal)
        logger.warning(
            "the baseline %s is outside the model policy (%s) — it is measured"
            " as the reference; no arm may use its model",
            rc_id,
            refusal,
        )
    try:
        subs = await rc_sub_agent_pairs(ctx, rc_id)
    except KilnError:
        return
    for tool_id, pair in subs.items():
        refusal = ctx.model_policy.refusal(*pair, sub_agent=True)
        if refusal is not None:
            reason = f"sub-agent tool {tool_id}: {refusal}"
            ctx.log.event("baseline_outside_policy", rc_id=rc_id, reason=reason)
            logger.warning(
                "the baseline %s attaches a sub-agent outside the model policy"
                " (%s) — it is measured as the reference; no arm may keep that"
                " sub-agent",
                rc_id,
                reason,
            )


def lever_costs(ctx: Ctx) -> dict[str, LeverCost]:
    """`BatchPlanInput.lever_costs` — means over this run's builds per
    technique (items.py records one sample per build session)."""
    return {
        technique: LeverCost(
            n=len(samples),
            mean_build_tokens=fmean(tokens for tokens, _secs in samples),
            mean_build_secs=fmean(secs for _usd, secs in samples),
        )
        for technique, samples in ctx.build_samples.items()
        if samples
    }


async def _external_defects(ctx: Ctx) -> list[ExternalDefect]:
    """The open defect records, for the planner's input and for the defect
    guard. Advisory, like `lever_attempts`: a read that fails is logged and
    gives the records of the last read that worked, never a lost wave.

    Train only: a record of an earlier run can name an item that a later
    split change made held out. Such ids are taken out, and a record left
    with no item is left out: its text describes held-out traces."""
    try:
        read = await ctx.memory.open_external_defects()
    except KilnError:
        ctx.log.event("external_defects_unavailable")
        return list(ctx.external_defects)
    heldout = ctx.analyzer.heldout_ids
    kept = []
    for defect in read:
        if heldout and defect.item_ids:
            items = [i for i in defect.item_ids if i not in heldout]
            if not items:
                continue
            defect = defect.model_copy(
                update={
                    "item_ids": items,
                    "blocked_item_ids": [
                        i for i in defect.blocked_item_ids if i not in heldout
                    ],
                }
            )
        kept.append(defect)
    ctx.external_defects = kept
    return list(kept)


async def _rejected_ideas(ctx: Ctx, wave: int) -> list[RejectedIdea]:
    """`BatchPlanInput.rejected_ideas`, and the three-failures rule: code
    counts the failed arms of each idea on each issue from the experiment
    records (`MemoryWriter.rejected_ideas`), and writes the `dropped_idea`
    record of an idea that reached the count (`sync_dropped_ideas`), with
    one `idea_dropped` event, or stamps it lifted after a win
    (`idea_lifted`). A planned arm on a dropped idea is logged
    (`_flag_dropped_ideas`), not removed. Advisory like `lever_attempts`: a
    read or a write that fails is logged and the wave goes on."""
    try:
        ideas = await ctx.memory.rejected_ideas()
    except KilnError:
        ctx.log.event("rejected_ideas_unavailable")
        return []
    try:
        written, lifted = await ctx.memory.sync_dropped_ideas(ideas)
    except KilnError as exc:
        ctx.log.event("memory_write_failed", write="dropped_idea", error=repr(exc))
        written, lifted = [], []
    for idea in lifted:
        ctx.log.event(
            "idea_lifted",
            wave=wave,
            issue_memory_id=idea.issue_memory_id,
            idea=idea.idea,
            memory_id=idea.dropped_memory_id,
            line=(
                f"idea no longer dropped: {idea.idea} on issue"
                f" {idea.issue_memory_id}, after a win"
            ),
        )
    for idea in written:
        ctx.log.event(
            "idea_dropped",
            wave=wave,
            issue_memory_id=idea.issue_memory_id,
            idea=idea.idea,
            failures=idea.failures,
            arms=list(idea.arms),
            memory_id=idea.dropped_memory_id,
            line=(
                f"idea dropped: {idea.idea} on issue {idea.issue_memory_id},"
                f" after {idea.failures} failed arms"
            ),
        )
    return ideas


def _flag_dropped_ideas(
    ctx: Ctx, plan: BatchPlan, ideas: list[RejectedIdea], wave: int
) -> None:
    """One `dropped_idea_planned` event for each planned fix arm whose idea
    is dropped for its issue. Code does not remove the arm: the key of an
    idea is coarse (`memory_schema.idea_key`), so the planner keeps the last
    word, and the wave log shows that it used it. An arm on an existing run
    config (`existing_rc_id`) is not a new attempt and is not flagged."""
    dropped = {(i.issue_memory_id, i.idea) for i in ideas if i.dropped}
    if not dropped:
        return
    for item in plan.items:
        work = getattr(item, "work", None)
        if not isinstance(work, FixWork) or work.existing_rc_id:
            continue
        idea = idea_key(work.technique, work.hypothesis, work.technique_id)
        if (work.issue_memory_id, idea) in dropped:
            ctx.log.event(
                "dropped_idea_planned",
                wave=wave,
                item_id=item.id,
                issue_memory_id=work.issue_memory_id,
                idea=idea,
                line=(
                    f"{item.id}: planned on a dropped idea ({idea} on issue"
                    f" {work.issue_memory_id})"
                ),
            )


async def _lever_attempts(ctx: Ctx) -> dict[str, dict[str, int]]:
    """`BatchPlanInput.lever_attempts` — advisory like
    `eval_sizes`: a read that fails is logged and yields an empty map, never
    a lost wave."""
    try:
        return await ctx.memory.lever_attempts()
    except KilnError:
        ctx.log.event("lever_attempts_unavailable")
        return {}


# A write the memory layer REFUSED on a precondition — a wrong-kind or
# missing id, a terminal state. Deterministic: retrying it only wastes the
# backoff, so the ladder re-raises at once and the issue step below logs it.
_REFUSED_WRITE = (MemoryWriteRefused, MemoryRecordNotFoundError, RecordKindError)


async def _promotion_write(ctx: Ctx, write: Callable[[], Awaitable[None]]) -> None:
    """Each apply write gets a simple retry loop — up to 3 calls with
    20s backoff; exhaustion propagates (fatal — state integrity). A
    refused write (`_REFUSED_WRITE`) is not transport: no retry, raised."""
    for attempt in range(PROMOTION_WRITE_ATTEMPTS):
        try:
            await write()
            return
        except _REFUSED_WRITE:
            raise
        except Exception:
            if attempt == PROMOTION_WRITE_ATTEMPTS - 1:
                raise
            await ctx.sleep(PROMOTION_WRITE_BACKOFF_SECS)


async def _issue_write(
    ctx: Ctx, write: Callable[[], Awaitable[None]], *, issue_id: str, what: str
) -> None:
    """Apply step (b): an issue write whose id came from an agent (the analyzer's
    landed rows, the promotion agent's regressed rows). A refusal leaves the
    record untouched and must not abort an apply whose baseline pointer has
    already moved — it is logged under the same event the rejection stamps
    use, and the apply continues to the winner's stamp."""
    try:
        await _promotion_write(ctx, write)
    except _REFUSED_WRITE as exc:
        ctx.log.event(
            "memory_write_failed",
            write=what,
            what=f"issue write refused ({what})",
            issue_memory_id=issue_id,
            error=repr(exc),
        )


def _landed_issue_ids(winner: GateCandidate) -> list[str]:
    """Apply step (b): landed issues, sourced from the winner's TRAIN-side analyzer
    result — never from val. MergeWork → the per_ingredient_outcomes rows with
    landed=True (absent → nothing sourced). FixWork → the item's issue, unless
    the analyzer explicitly said it did not land.

    The FixWork branch must not close the item's issue unconditionally: a
    successful-but-partial fix would write `FIXED:` — and
    `kiln-harness-tuner-batch-selection` teaches planners to skip `FIXED:` records as
    fix candidates, which makes a false closure hide a *known working cure* from every
    later wave. An explicit landed=False row for the item's own issue suppresses the
    closure. Rows are still optional: absent rows keep the close, so nothing changes for
    an analyzer that emits none."""
    item = winner.outcome.item
    assert isinstance(item, ExperimentItem)
    work = item.work
    result = winner.outcome.result
    outcomes = (result.per_ingredient_outcomes or []) if result is not None else []
    if isinstance(work, FixWork):
        declared = {row.issue_memory_id: row.landed for row in outcomes}
        if declared.get(work.issue_memory_id, True):
            return [work.issue_memory_id]
        return []
    assert isinstance(work, MergeWork)
    return [row.issue_memory_id for row in outcomes if row.landed]


class _PromotionDeferred(MemoryWriteRefused):
    """A baseline pointer or its supporting evidence changed before the write."""


async def _apply_promotion(
    ctx: Ctx,
    decision: PromotionDecision,
    candidates: list[GateCandidate],
    record: MemoryRecord,
    table: CandidateValTable,
) -> None:
    """Code apply, strict order — most important first. No
    rollback, deliberately: the baseline PATCH is the authoritative pointer,
    so any partial apply leaves the system pointing at the right rc."""
    # rc_id is the ONLY match key (pinned defensive contract):
    # a memory-id fallback could pair a foreign rc with a real candidate's
    # records — FIXED: citations naming an rc that is not that candidate's
    # build, silently. rc matches or nothing does.
    # Only ever called on the non-None winner path (_run_promotion_gate);
    # narrowed once so every write below takes a plain str.
    winner_rc_id = decision.winner_rc_id
    assert winner_rc_id is not None
    winner = next((o for o in candidates if o.rc_id == winner_rc_id), None)
    if winner is not None:
        winner_label = ctx.memory.exp_label(winner.outcome.item.id)
    else:
        # Defensive: the agent named an rc outside the candidate set. The
        # baseline PATCH (the authoritative pointer) still applies; (b)/(c)
        # have nothing sourced to write. The claimed memory id is UNVERIFIED
        # — never write it as if it were the winner's label (it may name a
        # candidate that didn't build this rc, and it breaks the
        # `EXP <MMDD>-<id>` convention); annotate it instead.
        claimed = decision.winner_experiment_memory_id
        winner_label = f"unmatched (claimed {claimed})" if claimed else "unmatched"
        ctx.log.event("promotion_winner_unmatched", winner_rc_id=decision.winner_rc_id)

    # Read the outgoing rc BEFORE (a) moves the pointer — the val record's
    # lineage line names the baseline this promotion replaced.
    previous_rc_id = ctx.memory.baseline_rc_id(record)
    # (a) the baseline record — the authoritative pointer, and metric-free.
    proposed = ctx.memory.promoted_baseline(decision, winner_label, record)
    attempted = False

    async def move_pointer() -> None:
        nonlocal attempted
        current = await ctx.memory.require_baseline_record()
        if attempted and current == proposed:
            return
        if current != record:
            raise _PromotionDeferred(
                "the saved baseline changed during the promotion review"
            )
        if ctx.analyzer.pinned_judges is not None:
            await _active_evals(ctx)
            if ctx.missing_active_evals:
                raise _PromotionDeferred(
                    "the active evals or judges changed during the promotion review"
                )
        if await _val_membership_changed(ctx, table):
            raise _PromotionDeferred(
                "validation membership changed during the promotion review"
            )
        attempted = True
        try:
            await ctx.memory.write_baseline(proposed)
        except KilnError:
            # A reply can be lost after the server committed the PATCH, even
            # on the final attempt. Continue bookkeeping for a confirmed write.
            if await ctx.memory.require_baseline_record() != proposed:
                raise

    await _promotion_write(ctx, move_pointer)
    ctx.log.event("promotion_applied", rc_id=winner_rc_id)
    if decision.grounds == "design":
        ctx.tie_promotions += 1  # the pointer moved: the run's limit counts it
    # (a2) the `val` stats record — the ONLY val-metrics memory write.
    # Same 3-call/20s ladder as every other apply write, but exhaustion LOGS
    # AND CONTINUES rather than propagating: this is reporting, and a
    # promotion must not fail because a stats write 500'd.
    try:
        await _promotion_write(
            ctx,
            lambda: ctx.memory.record_val_stats(decision, winner_label, previous_rc_id),
        )
    except Exception as exc:
        # The generic swallowed-write event (`what` names the subject), so
        # the operator gets the same printed line the rejection writeback's
        # failures get instead of a JSONL-only signal.
        ctx.log.event(
            "memory_write_failed",
            write="val_stats",
            what="val stats record",
            rc_id=decision.winner_rc_id,
            error=repr(exc),
        )
    if winner is None:
        return
    # (b) issue writes — FIXED: per landed issue (train-sourced citation);
    # an issue BOTH landed and regressed gets the single merged mark_partial
    # line instead ("FIXED:" and "still repros" cannot
    # coexist); then the metric-free regression flags for the rest.
    citation = f"{decision.winner_rc_id}, {winner_label}"
    # A tie or an inconclusive val gain leaves the issue open for the next planner.
    landed = _landed_issue_ids(winner) if decision.grounds == "evidence" else []
    regressed_ids = {r.issue_memory_id for r in decision.regressed_issues}
    for issue_id in landed:
        if issue_id in regressed_ids:
            await _issue_write(
                ctx,
                lambda i=issue_id: ctx.memory.mark_partial(i, winner_rc_id),
                issue_id=issue_id,
                what="mark_partial",
            )
        else:
            await _issue_write(
                ctx,
                lambda i=issue_id: ctx.memory.mark_fixed(i, citation),
                issue_id=issue_id,
                what="mark_fixed",
            )
    landed_set = set(landed)
    for regressed in decision.regressed_issues:
        # The agent's free-prose `note` never reaches the train-side issue
        # record — the written line is code-composed and metric-free by
        # construction. The note lands in the log only —
        # for EVERY regressed issue, including the mark_partial ones.
        ctx.log.event(
            "issue_regressed",
            issue_memory_id=regressed.issue_memory_id,
            note=regressed.note,
        )
        if regressed.issue_memory_id in landed_set:
            continue  # already covered by the merged mark_partial line
        await _issue_write(
            ctx,
            lambda r=regressed: ctx.memory.flag_regressed(
                r.issue_memory_id, winner_rc_id
            ),
            issue_id=regressed.issue_memory_id,
            what="flag_regressed",
        )
    # (c) stamp the winner's experiment memory (decision-level; no val numbers).
    # A REFUSED stamp (the record is not a verdict) is logged, as
    # the issue writes above are. The baseline pointer has already moved; a
    # refusal on one record must not end the run.
    try:
        await _promotion_write(
            ctx, lambda: ctx.memory.stamp_promoted(winner.experiment_memory_id)
        )
    except _REFUSED_WRITE as exc:
        ctx.log.event(
            "memory_write_failed",
            write="stamp_promoted",
            what="the winner's experiment record stamp",
            rc_id=winner.rc_id,
            exp_mem_id=winner.experiment_memory_id,
            error=repr(exc),
        )


async def _rejection_write(
    ctx: Ctx,
    write: Callable[[], Awaitable[None]],
    kind: str,
    candidate: GateCandidate,
    what: str = "val-gate rejection",
) -> bool:
    """The rejection-stamp error policy: log-and-continue. A stamp is
    bookkeeping — it must never fail a gate that has already decided (and, on
    the winner path, already applied)."""
    try:
        await write()
    except Exception as exc:
        ctx.log.event(
            "memory_write_failed",
            write=kind,
            # `what` names the subject for the UI line — the event kind is
            # generic (issue-lifecycle writes follow this same policy),
            # so each emitter says what its own write was writing.
            what=what,
            rc_id=candidate.rc_id,
            exp_mem_id=candidate.experiment_memory_id,
            error=repr(exc),
        )
        return False
    return True


def _rejection_reason(
    ctx: Ctx,
    candidate: GateCandidate,
    decision: PromotionDecision,
    tables: list[CandidateValTable],
) -> ValRejection:
    """The reason on a candidate's rejection line. Callers pass a decision
    with a winner only after the winner was applied, so the candidates
    left were passed over for it. With no winner, the candidate's own val
    table gives the reason (`val_rejection_reason`). An unverified
    candidate was never ranked against the winner: its reason is
    "unverified" either way.

    A winner on a tie (`grounds == "design"`) won only after the evidence
    step had chosen no winner. So a candidate that was not also "not worse"
    lost on its own numbers: its table gives the reason, as with no
    winner. Only a candidate that also passed the tie test was passed over."""
    table = next((t for t in tables if t.rc_id == candidate.rc_id), None)
    if table is not None and table.unverified is not None:
        return ValRejection(ValRejectionKind.UNVERIFIED)
    if table is not None and _tie_only(table) and not table.tie.not_worse:
        # The gain test could not judge it, and the tie test did not keep it
        # (or did not run): "unverified", as for any candidate this thin.
        return ValRejection(ValRejectionKind.UNVERIFIED)
    passed_tie = table is not None and table.tie is not None and table.tie.not_worse
    if decision.winner_rc_id is not None and (
        decision.grounds != "design" or passed_tie
    ):
        return ValRejection(
            ValRejectionKind.PASSED_OVER, promoted_rc_id=decision.winner_rc_id
        )
    return val_rejection_reason(
        table,
        _evaluation_targets(candidate),
        judge_gain=not is_efficiency(ctx.objective),
    )


# How many gates of one run may find holes in the val evidence of the same
# rc before code rejects it. Code does not refuse a resubmission of a
# pooled rc (`FixWork.existing_rc_id`), and a val measurement that fails
# the same way each time would otherwise bring the rc back to the gate in
# every wave, each time for a val pass, an analysis and a gate.
HOLED_GATE_LIMIT = 2
POOLED_REASON = "val evidence incomplete — stays pooled"


def _val_holes(
    ctx: Ctx, tables: list[CandidateValTable], fill_holed: set[str]
) -> set[str]:
    """The rc ids whose val evidence at this gate is incomplete: no verdict
    is possible on them, so the gate neither promotes nor rejects them.

    - `fill_holed`: the tables `_assemble_val_tables` marked `ineligible` (a
      fill that failed, a comparison that failed, a score pair with nothing
      to pair, coverage under the floor), read before the integrity checks.
    - Under speed and cost: a table whose decisive comparison is missing
      (`None`: the pass did not measure it) or `incomplete` (too few pairs).

    A candidate the integrity check blocked is not a hole: the block is a
    verdict with its own stamp (`_record_gate_blocks`). The other
    `ineligible` marks are verdicts too: `apply_speed_eligibility` on a
    measured comparison (not clearly better, quality not held)."""
    holed = fill_holed | _speed_holes(ctx, tables)
    return holed - {b.rc_id for b in ctx.gate_blocks}


def _speed_holes(ctx: Ctx, tables: list[CandidateValTable]) -> set[str]:
    """Under speed and cost: the rc ids whose decisive comparison is missing
    (`None`: the pass did not measure it) or `incomplete` (too few pairs).
    Empty under quality. This hole is never put on a side, so it always
    counts against the candidate's bound (`_bound_holed_gates`)."""
    if not is_efficiency(ctx.objective):
        return set()
    return {
        table.rc_id
        for table in tables
        if (comparison := decisive(table, ctx.objective)) is None
        or comparison.incomplete
    }


async def _bound_holed_gates(
    ctx: Ctx,
    candidates: list[GateCandidate],
    counted: set[str],
    baseline_rc_id: str,
) -> set[str]:
    """Count this gate against each candidate in `counted`: the holed
    candidates, less those whose holes do not count (`_holes_not_counted`).
    At the `HOLED_GATE_LIMIT`-th counted gate of the run, reject the rc:
    stamp each of its experiment records from those gates `— REJECTED AT
    VAL`, with the `val incomplete` reason. At each later counted gate (a
    rejected rc that comes back), stamp each record that is not stamped yet:
    the record of this gate, and an earlier record whose write failed. The
    counted gates need not be consecutive: a complete gate between two holed
    ones does not reset the count.

    Called once per gate, before the decision, so every path of the gate
    applies the bound. Returns the rc ids it rejected at this gate: each
    write landed. An rc with a failed write is not returned, so it stays
    pooled (`_emit_pooled`), and the next counted gate writes again."""
    reason = ValRejection(ValRejectionKind.VAL_INCOMPLETE)
    rejected: set[str] = set()
    for candidate in candidates:
        if candidate.rc_id not in counted:
            continue
        records = ctx.holed_gates.setdefault(candidate.rc_id, [])
        records.append(candidate.experiment_memory_id)
        if len(records) < HOLED_GATE_LIMIT:
            continue
        landed = True
        for exp_mem_id in dict.fromkeys(records):
            if exp_mem_id in ctx.bound_stamped:
                continue
            if await _write_rejection(
                ctx,
                GateCandidate(
                    rc_id=candidate.rc_id,
                    experiment_memory_id=exp_mem_id,
                    outcome=candidate.outcome,
                ),
                baseline_rc_id,
                reason,
            ):
                ctx.bound_stamped.add(exp_mem_id)
            else:
                landed = False
        if landed:
            rejected.add(candidate.rc_id)
    return rejected


def _holes_not_counted(
    ctx: Ctx, baseline_rc_id: str, assembly: ValAssembly
) -> set[str]:
    """The holed candidates whose holes do not count against their bound at
    this gate: those whose holes are all on the baseline side.

    This gate counts against the baseline when the baseline side had a
    hole. At the `HOLED_GATE_LIMIT`-th such gate of the run for one baseline
    rc, the gate emits `baseline_val_holes` once. From that gate on,
    baseline-side holes count against the candidates again, so the
    candidate's bound applies. Else a baseline whose val fill fails each
    time would pool every candidate at every gate, with no end."""
    count = ctx.baseline_holed_gates.get(baseline_rc_id, 0)
    if assembly.baseline_holed:
        count += 1
        ctx.baseline_holed_gates[baseline_rc_id] = count
        if count == HOLED_GATE_LIMIT:
            ctx.log.event(
                "baseline_val_holes",
                baseline_rc_id=baseline_rc_id,
                holed_gates=count,
                line=(
                    f"gate: the val evidence of baseline {baseline_rc_id} had"
                    f" holes at {count} gates; from now on, these holes count"
                    " against the candidates"
                ),
            )
    if count >= HOLED_GATE_LIMIT:
        return set()
    return assembly.baseline_side_only


def _emit_pooled(ctx: Ctx, pooled: set[str]) -> None:
    """One `promotion_blocked` event with `pooled=True` for each candidate
    whose val evidence has holes and that the bound did not reject. The gate
    did not judge it: it gets no stamp, and it stays pooled for a later
    wave. RunStatus lists it in the wave's `pooled`."""
    for rc_id in sorted(pooled):
        ctx.log.event(
            "promotion_blocked",
            winner_rc_id=rc_id,
            reasons=[POOLED_REASON],
            pooled=True,
        )


async def _write_rejection(
    ctx: Ctx, candidate: GateCandidate, baseline_rc_id: str, reason: ValRejection
) -> bool:
    """The `— REJECTED AT VAL` stamp and the reason line on one record.
    True when both writes landed."""
    exp_mem_id = candidate.experiment_memory_id
    stamped = await _rejection_write(
        ctx, lambda i=exp_mem_id: ctx.memory.stamp_rejected(i), "stamp", candidate
    )
    noted = await _rejection_write(
        ctx,
        lambda i=exp_mem_id: ctx.memory.note_rejection(i, baseline_rc_id, reason),
        "note",
        candidate,
    )
    if stamped and noted:
        ctx.log.event(
            "rejection_recorded",
            rc_id=candidate.rc_id,
            exp_mem_id=exp_mem_id,
            reason=str(reason.kind),
        )
    return stamped and noted


async def _record_rejections(
    ctx: Ctx,
    candidates: list[GateCandidate],
    decision: PromotionDecision,
    baseline_rc_id: str,
    tables: list[CandidateValTable],
    holed: set[str],
) -> None:
    """Write the val-gate rejection onto every candidate the decision passed
    over — code, never an agent. Covers both gate shapes: with no
    winner every candidate is a loser, and an unmatched winner rc (the
    defensive `_apply_promotion` case) likewise leaves every real candidate
    passed over. Candidates that never reached the gate aren't in this list
    and get nothing.

    `holed` (`_val_holes`): the candidates whose val evidence is incomplete.
    The decision did not judge them, so they get no stamp, no note and no
    HELD stamp here. The gate already emitted their pooled event
    (`_emit_pooled`), or the bound already wrote their rejection
    (`_bound_holed_gates`).

    The note carries one code-chosen, metric-free reason
    (`_rejection_reason`). It goes on the candidate's record only: with no
    winner the baseline did not change, so no issue record is written.

    Two writers = 2 GETs + 2 PATCHes per candidate, where the sibling
    `mark_fixed` does overview + content in ONE PATCH. That split is the
    architecture's (it mirrors `stamp_promoted`), and it is the reason a
    half-write is reachable: the stamp can land while the note fails, so
    `rejection_recorded` is emitted only when both landed. Both writers are
    idempotent, so a re-run repairs a half-write; if this path ever proves
    flaky live, merging them into one `record_rejection` PATCH is the fix."""
    gate_hold = decision.blocked_on if decision.winner_rc_id is None else None
    # A candidate the integrity check blocked already carries its
    # stamp and its own block line (`_record_gate_blocks`), which gives
    # its reason.
    blocked = {b.rc_id for b in ctx.gate_blocks}
    for outcome in candidates:
        if outcome.rc_id == decision.winner_rc_id or outcome.rc_id in blocked:
            continue
        if outcome.rc_id in holed:
            continue
        exp_mem_id = outcome.experiment_memory_id
        table = next((t for t in tables if t.rc_id == outcome.rc_id), None)
        candidate_tie = table.tie if table else None
        held_on = None
        if outcome.rc_id not in decision.rejected_fix_rc_ids:
            held_on = gate_hold
            if candidate_tie and candidate_tie.not_worse:
                held_on = held_on or candidate_tie.blocked_on
        if held_on is not None:
            # Not a loss — the gate escalated on an OPEN
            # constraint. HELD keeps the rc resubmittable once answered.
            stamped = await _rejection_write(
                ctx,
                lambda i=exp_mem_id: ctx.memory.stamp_held(i, held_on),
                "stamp",
                outcome,
            )
            noted = await _rejection_write(
                ctx,
                lambda i=exp_mem_id: ctx.memory.note_held(i, held_on),
                "note",
                outcome,
            )
            if stamped and noted:
                ctx.log.event(
                    "hold_recorded",
                    rc_id=outcome.rc_id,
                    exp_mem_id=exp_mem_id,
                    constraint_id=held_on,
                )
            continue
        if (
            decision.winner_rc_id is None
            and table is not None
            and table.reviewable_fix is not None
            and not table.integrity_flags
            and outcome.rc_id not in decision.rejected_fix_rc_ids
            and (
                not table.policy_hypotheses
                or (
                    len(candidates) == 1
                    and _policy_review_refusal(
                        ctx, baseline_rc_id, outcome, table, decision
                    )
                    is None
                )
            )
        ):
            if await _rejection_write(
                ctx,
                lambda: ctx.memory.stamp_inconclusive(
                    exp_mem_id, outcome.rc_id, baseline_rc_id
                ),
                "stamp",
                outcome,
                "inconclusive fix comparison",
            ):
                ctx.log.event(
                    "fix_deferred", rc_id=outcome.rc_id, baseline_rc_id=baseline_rc_id
                )
            continue
        reason = (
            ValRejection(ValRejectionKind.NOT_PROMOTED)
            if decision.winner_rc_id is None
            and table is not None
            and table.reviewable_fix is not None
            else _rejection_reason(ctx, outcome, decision, tables)
        )
        await _write_rejection(ctx, outcome, baseline_rc_id, reason)

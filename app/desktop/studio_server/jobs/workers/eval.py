from __future__ import annotations

import asyncio
from collections.abc import Hashable
from functools import partial
from typing import Any, Set

from kiln_ai.adapters.errors import KilnRunError
from kiln_ai.adapters.eval.eval_runner import (
    DEFAULT_EVAL_CONCURRENCY,
    EvalJob,
    EvalRunner,
)
from kiln_ai.adapters.eval.trace_index import TraceIndexRegistry
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalConfigType,
    EvalInput,
    EvalSplitName,
)
from kiln_ai.datamodel.eval_splits import (
    ItemKey,
    ItemSource,
    ResolvedSplit,
    eval_run_item_key,
    resolve_split,
)
from kiln_ai.datamodel.prompt_type import generator_label
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.task import Task, TaskRunConfig
from kiln_ai.datamodel.task_run import TaskRun
from kiln_ai.datamodel.tool_id import SKILL_TOOL_ID_PREFIX
from kiln_ai.utils.async_job_runner import AsyncJobRunnerObserver
from kiln_ai.utils.git_sync_protocols import SaveContext
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read
from pydantic import BaseModel, Field

from app.desktop.git_sync.save_context import save_context_for_project
from app.desktop.studio_server.eval_api import (
    eval_config_from_id,
    task_run_config_from_id,
)
from app.desktop.studio_server.jobs.models import (
    JOB_MAX_CONCURRENCY,
    JOB_TRANSIENT_ERROR_MAX_RETRIES,
    JOB_TRANSIENT_ERROR_RETRY_DELAY_SECONDS,
    JobContext,
    JobDerivedState,
    JobWorker,
)


def _safe_str(exc: Exception) -> str:
    """str(exc), falling back to the class name when it's empty or __str__ raises.

    This runs in the error-logging path, which must never itself crash the run:
    AsyncJobRunner awaits the observer's on_error unguarded, so a buggy __str__
    here would take down the whole eval. Mirrors errors._safe_str, but prefers
    the class name over a generic message since this log is developer-facing.
    """
    try:
        result = str(exc)
    except Exception:
        return type(exc).__name__
    return result or type(exc).__name__


def _error_detail(error: Exception) -> str:
    """The most informative message for a failed dataset item's error log.

    The model adapter wraps failures in `KilnRunError`, whose own message is the
    user-friendly `format_error_message` text — often the generic "An unexpected
    error occurred." for exception types it doesn't recognize. The original
    exception survives on `.original`, so for the developer-facing eval error log
    we surface that underlying detail instead of the genericized wrapper message.
    """
    if isinstance(error, KilnRunError) and error.original is not None:
        return _safe_str(error.original)
    return _safe_str(error)


class _EvalErrorLogObserver(AsyncJobRunnerObserver[EvalJob]):
    """Writes each failed dataset item's exception to the job's error log.

    EvalRunner's Progress only carries an error COUNT; without this the
    /api/jobs/{id}/errors endpoint would report "no errors" even when every
    item failed. The observer fires once per item, only after retries are
    exhausted (a final failure), so it logs real failures, not transient retries.
    """

    def __init__(self, ctx: JobContext) -> None:
        self._ctx = ctx

    async def on_error(self, job: EvalJob, error: Exception) -> None:
        await self._ctx.report_error(
            _error_detail(error),
            dataset_id=job.item.id,
            # An EvalInput-backed split puts EvalInput ids in dataset_id, which is
            # named for TaskRuns. The key is kept — renaming it would fork the log's
            # shape for no reader's benefit — so the source is logged next to it
            # instead. Without this the id is source-blind, and ids collide across
            # the two stores.
            item_source=_item_source(job.item),
            run_config_id=job.task_run_config.id if job.task_run_config else None,
        )


def _item_source(item: TaskRun | EvalInput) -> ItemSource:
    """Which store a job's item came from, for the error log.

    An isinstance test rather than the split's own `source`, which is what the runner
    uses: this is a log label on a per-item callback that is handed only the item, and
    threading the split down to it would add plumbing whose sole consumer is a string in
    a JSONL file. The union is closed, so the two agree by construction.
    """
    return "eval_input" if isinstance(item, EvalInput) else "task_run"


class EvalJobParams(BaseModel):
    """Which split of an eval to run, against which run config, with which judge."""

    project_id: str = Field(description="Id of the project the eval belongs to.")
    task_id: str = Field(description="Id of the task the eval belongs to.")
    eval_id: str = Field(description="Id of the eval to run.")
    eval_config_id: str = Field(
        description="Id of the eval config (judge) to evaluate the run's output with."
    )
    run_config_id: str = Field(
        description="Id of the task run config whose outputs are being evaluated."
    )
    concurrency: int | None = Field(
        default=None,
        ge=1,
        le=JOB_MAX_CONCURRENCY,
        description="Max dataset items evaluated in parallel by the runner, from 1 to "
        f"{JOB_MAX_CONCURRENCY}. Leave null to use the runner's default "
        f"({DEFAULT_EVAL_CONCURRENCY}).",
    )
    split: EvalSplitName = Field(
        description="Which of the eval's dataset splits to run: train, val, or test. "
        "Required, so a caller never runs the test split by omission. Fails with 422 "
        "if the eval has no such split.",
    )
    item_ids: list[str] | None = Field(
        default=None,
        min_length=1,
        description="Restrict the job to these items of the split (EvalInput ids for an "
        "EvalInput-backed split, TaskRun ids for a TaskRun-backed one). Fails with 422 "
        "if an id is not in the split when the job is created. Progress and completion "
        "are measured over the subset. Leave null to run the whole split. Lets a caller "
        "trial a run config on a few named items before paying for the full split: the "
        "rows it stores are reused by a later full run, which skips scored items.",
    )
    judge: bool = Field(
        default=True,
        description="Whether to judge the items. False drives each item exactly as a "
        "judged job does (a fresh episode for an item with an openenv_reset, the synthetic "
        "user for a multi-turn item) and saves its trace as a task run with its usage, "
        "but runs no judge and stores no score. Every item is driven again, scored or "
        "not, so the usage is of this job. `result.driven_runs` names the task runs. A "
        "later V2 judge on the same items and run config reuses these traces instead "
        "of driving again. For an item in an environment, only while the item's openenv_reset "
        "and the environment's version are unchanged: a trace is reused only for the reset "
        "and version it ran with. Accepts any kind of eval config. A drive-only job is never "
        "deduplicated and cannot be paused: each one is a new measurement.",
    )


class DrivenTaskRun(BaseModel):
    """One item a drive-only job drove, and the task run that holds its trace."""

    item_source: ItemSource = Field(
        description="Which store the item is from: eval_input or task_run."
    )
    item_id: str = Field(description="Id of the dataset item that was driven.")
    task_run_id: str = Field(
        description="Id of the task run that holds the fresh trace. Its `usage` has "
        "the agent's cost and latency (for a multi-turn item, the whole "
        "conversation). For a multi-turn item, `synthetic_user_usage` has the "
        "synthetic user's spend: add both for the drive's full model cost."
    )


class EvalJobResult(BaseModel):
    total: int = Field(description="Total number of dataset items the eval processed.")
    success: int = Field(description="Number of dataset items evaluated successfully.")
    error: int = Field(description="Number of dataset items that failed to evaluate.")
    driven_runs: list[DrivenTaskRun] | None = Field(
        default=None,
        description="For a drive-only job (`judge` false), the task run of each item it "
        "drove, in the order the drives finished. Null for a judged job: each score "
        "names its task run as scored_run_id.",
    )


class EvalJobProperties(BaseModel):
    """Static, descriptive info about an eval job, for display in the jobs UI.

    Mirrors the run-config summary and judge info shown elsewhere in the app:
    which eval, the run config (name, model, prompt, tool/skill counts), and the
    judge (eval config) algorithm and model. Model/provider fields carry raw ids;
    the frontend resolves them to display names with its model-name helpers.
    """

    eval_name: str = Field(description="Display name of the eval being run.")
    run_config_name: str = Field(
        description="Display name of the run config whose outputs are being evaluated."
    )
    run_config_model_name: str = Field(
        description="Raw model id used by the run config. The frontend resolves it to a display name."
    )
    run_config_model_provider: str = Field(
        description="Raw model provider id used by the run config. The frontend resolves it to a display name."
    )
    run_config_prompt_name: str = Field(
        description="Display name of the prompt the run config uses."
    )
    run_config_tools_count: int = Field(
        description="Number of tools available to the run config."
    )
    run_config_skills_count: int = Field(
        description="Number of skills available to the run config."
    )
    judge_name: str = Field(
        description="Display name of the judge (eval config) doing the evaluation."
    )
    judge_algorithm: str = Field(
        description="Algorithm the judge (eval config) uses to score outputs."
    )
    judge_model_name: str = Field(
        description="Raw model id used by the judge. The frontend resolves it to a display name."
    )
    judge_model_provider: str = Field(
        description="Raw model provider id used by the judge. The frontend resolves it to a display name."
    )
    judge_v2_type: str | None = Field(
        default=None,
        description="For a V2 judge, its eval type (for example llm_judge or exact_match), "
        "so the UI can name the specific judge type instead of just 'V2'. Null for legacy judges.",
    )


def _scoped_item_keys(split: ResolvedSplit, params: EvalJobParams) -> Set[ItemKey]:
    """The split's item keys, narrowed to `params.item_ids` when the job names a
    subset. The same narrowing the runner applies, so progress and work agree."""
    keys = split.item_keys()
    if params.item_ids is None:
        return keys
    wanted = set(params.item_ids)
    return {key for key in keys if key[1] in wanted}


class EvalJobWorker(JobWorker[EvalJobParams, EvalJobResult]):
    """Background worker that runs one of an eval's splits against a single run config.

    Wraps the existing EvalRunner unchanged. Idempotent: EvalRunner excludes
    already-run (eval_config, run_config, item) triples, so a paused-then-
    resumed (or re-triggered) job skips completed items and writes no duplicate
    EvalRun entities — hence supports_pause = True.

    A drive-only job (`judge` false) is the exception: it drives every item again and
    stores no score, so it is neither idempotent nor pausable (see `pausable`).
    """

    type_name = "eval"
    params_model = EvalJobParams
    result_model = EvalJobResult
    properties_model = EvalJobProperties
    supports_pause = True
    create_path = "/api/jobs/evals/run"

    def __init__(self) -> None:
        # Eval jobs on one task reuse each other's traces. The registry requires every
        # job on the one event loop, which is where the job runner runs them.
        self._trace_index_registry = TraceIndexRegistry()

    def dedupe_key(self, params: EvalJobParams) -> Hashable | None:
        """Jobs that score the same items of the same split with the same judge and
        run config do the same work: a second one would pay for every unscored item
        again and store duplicate EvalRuns. Concurrency only changes how fast, so it
        is not part of the key.

        A drive-only job is never deduplicated: each one is a new measurement, and a
        caller handed another job's drives would read usage from the wrong window."""
        if not params.judge:
            return None
        return (
            params.project_id,
            params.task_id,
            params.eval_id,
            params.eval_config_id,
            params.run_config_id,
            params.split,
            frozenset(params.item_ids) if params.item_ids is not None else None,
        )

    async def describe(self, params: EvalJobParams) -> EvalJobProperties:
        # Loads entities off disk like _compute_state_sync; offload the blocking
        # IO to a thread so create() stays responsive.
        return await asyncio.to_thread(self._describe_sync, params)

    def _describe_sync(self, params: EvalJobParams) -> EvalJobProperties:
        eval_config = eval_config_from_id(
            params.project_id,
            params.task_id,
            params.eval_id,
            params.eval_config_id,
        )
        eval, task = self._eval_and_task(eval_config)
        run_config = task_run_config_from_id(
            params.project_id,
            params.task_id,
            params.run_config_id,
        )
        # Run configs are a union; only the kiln_agent variant carries a model,
        # prompt, and tools. MCP run configs have none, so leave those fields
        # blank rather than dropping the whole properties block (eval/judge info
        # still renders).
        run_config_properties = run_config.run_config_properties
        if isinstance(run_config_properties, KilnAgentRunConfigProperties):
            run_config_model_name = run_config_properties.model_name
            run_config_model_provider = run_config_properties.model_provider_name
            prompt_name = self._prompt_display_name(
                task, run_config, run_config_properties
            )
            tool_ids = (
                run_config_properties.tools_config.tools
                if run_config_properties.tools_config
                else []
            )
            skills_count = sum(
                1 for t in tool_ids if t.startswith(SKILL_TOOL_ID_PREFIX)
            )
            tools_count = len(tool_ids) - skills_count
        else:
            run_config_model_name = ""
            run_config_model_provider = ""
            prompt_name = ""
            tools_count = 0
            skills_count = 0

        judge_model_name, judge_model_provider, judge_v2_type = self._judge_details(
            eval_config
        )
        return EvalJobProperties(
            eval_name=eval.name,
            run_config_name=run_config.name,
            run_config_model_name=run_config_model_name,
            run_config_model_provider=run_config_model_provider,
            run_config_prompt_name=prompt_name,
            run_config_tools_count=tools_count,
            run_config_skills_count=skills_count,
            judge_name=eval_config.name,
            judge_algorithm=eval_config.config_type.value,
            judge_model_name=judge_model_name,
            judge_model_provider=judge_model_provider,
            judge_v2_type=judge_v2_type,
        )

    @staticmethod
    def _judge_details(eval_config: EvalConfig) -> tuple[str, str, str | None]:
        """The judge's model, provider and V2 eval type, for display.

        A legacy config keeps its model at the root. A V2 config has no root-level
        model: an LLM judge keeps it in its typed properties, and the other V2 types
        (exact match, code eval, ...) use no model, so the fields stay blank.
        """
        if (
            eval_config.config_type == EvalConfigType.v2
            and eval_config.properties is not None
        ):
            props = eval_config.properties

            def field(name: str) -> Any:
                # V2 properties are typed models; tolerate a dict for older files.
                if isinstance(props, dict):
                    return props.get(name)
                return getattr(props, name, None)

            raw_type = field("type")
            v2_type = getattr(raw_type, "value", raw_type)
            return (
                str(field("model_name") or ""),
                str(field("model_provider") or ""),
                str(v2_type) if v2_type else None,
            )
        return eval_config.model_name or "", eval_config.model_provider or "", None

    def _prompt_display_name(
        self,
        task: Task,
        run_config: TaskRunConfig,
        run_config_properties: KilnAgentRunConfigProperties,
    ) -> str:
        """Resolve a prompt id to a human name, mirroring the frontend's
        prompt_name_from_id: a run config's own frozen prompt carries its name;
        built-in generators map to a label; custom (id::) and reused frozen
        (task_run_config::) prompts resolve their name from the task. Falls back
        to the raw id only when nothing resolves."""
        # A frozen prompt stored on THIS run config carries its saved name.
        if run_config.prompt is not None and run_config.prompt.name:
            return run_config.prompt.name

        prompt_id = run_config_properties.prompt_id

        # Built-in generator (e.g. "few_shot_prompt_builder" -> "Few-Shot").
        label = generator_label(prompt_id)
        if label:
            return label

        if prompt_id.startswith("fine_tune_prompt::"):
            return "Fine-Tune Prompt"

        # Custom prompt saved under the task: "id::<prompt_id>".
        if prompt_id.startswith("id::"):
            target = prompt_id[len("id::") :]
            for prompt in task.prompts(readonly=True):
                if prompt.id == target:
                    return prompt.name

        # Reused frozen prompt referencing another run config's frozen copy:
        # "task_run_config::<project_id>::<task_id>::<run_config_id>".
        if prompt_id.startswith("task_run_config::"):
            target = prompt_id.split("::")[-1]
            for other in task.run_configs(readonly=True):
                if other.id == target and other.prompt is not None:
                    return other.prompt.name

        return prompt_id

    def pausable(self, params: EvalJobParams) -> bool:
        """A drive-only job cannot be resumed: it drives every item again, so a resume
        would pay for each item driven before the pause a second time."""
        return params.judge

    async def compute_state(self, params: EvalJobParams) -> JobDerivedState | None:
        if not params.judge:
            # A drive-only job leaves no score to count, and its traces cannot be told
            # from an earlier job's. The registry keeps the progress the job reports.
            return None
        return await self._scored_state(params)

    async def _scored_state(self, params: EvalJobParams) -> JobDerivedState:
        """The state of a judged job, read from the scores on disk."""
        # _compute_state_sync loads entities and enumerates runs/ directories
        # (os.scandir + open/read/json.loads per child) synchronously. The
        # registry awaits this on the event loop, so offload the blocking IO to
        # a thread to keep progress/SSE updates flowing for large eval sets. In the
        # thread, it can read a file that a running job is saving: read it again.
        return await to_thread_retrying_torn_read(
            partial(self._compute_state_sync, params)
        )

    def _compute_state_sync(self, params: EvalJobParams) -> JobDerivedState:
        eval_config = eval_config_from_id(
            params.project_id,
            params.task_id,
            params.eval_id,
            params.eval_config_id,
        )
        eval, task = self._eval_and_task(eval_config)

        # The split defines the universe of dataset items in scope. EvalRunner only
        # works items that are BOTH in the split AND lack a matching EvalRun, so
        # progress must be measured against the same split the runner is handed —
        # hence the shared _resolve_split rather than a second, independent one.
        split = self._resolve_split(eval, task, params)
        split_items = _scoped_item_keys(split, params)
        total = len(split_items)

        # Count only scored items that are still in the split. Items that were
        # scored but later drifted out of it must not be counted, or
        # success/is_complete would overcount and a resume could short-circuit to
        # succeeded while real work remains. Membership is keyed on (source, id),
        # never a bare id: both stores draw ids from one generator, so a bare id
        # could credit an EvalInput's result to a TaskRun.
        scored_items = {
            eval_run_item_key(run)
            for run in eval_config.runs(readonly=True)
            if run.task_run_config_id == params.run_config_id
        }
        success = len(scored_items & split_items)

        # error is left None: failed items leave no EvalRun to count, so they
        # are not derivable from disk. The registry keeps the live error count
        # reported during run() rather than resetting it to 0 on reconcile.
        return JobDerivedState(
            total=total,
            success=success,
            is_complete=success >= total,
        )

    def _resolve_split(
        self, eval: Eval, task: Task, params: EvalJobParams
    ) -> ResolvedSplit:
        """The items this job runs. The single rule both consumers of a split go through.

        `_build_eval_runner` hands these items to EvalRunner as its work, and
        `_compute_state_sync` measures progress against the same split. They still call
        this separately — compute_state is also invoked on its own by the registry, and
        caching would answer from a stale universe — but going through one rule is what
        stops them describing different splits. Two independent resolution *rules* is
        what let progress be computed over a different universe than the runner worked:
        the old code counted TaskRuns matching the eval-set filter, which is empty for an
        EvalInput-backed split, so such a job reported a zero total and a resume
        short-circuited to "complete" with nothing done.

        jobs/api.py resolves the split before it creates the job, so this raises only
        when the split is removed from the eval after that.
        """
        split = resolve_split(task, eval, params.split)
        if split is None:
            raise ValueError(f"Eval '{eval.id}' has no '{params.split}' split.")
        return split

    async def run(self, params: EvalJobParams, ctx: JobContext) -> EvalJobResult:
        if not params.judge:
            return await self._drive(params, ctx)
        # Baseline: items already scored (and still in the split) before this run.
        # EvalRunner only works the unfinished remainder, so its Progress counts
        # are relative to that remainder. We add the baseline back so progress
        # and the returned result are reported against the FULL split size, not
        # just the work left for this run. The arithmetic only holds because both
        # numbers come from the same resolution — see _resolve_split.
        baseline = await self._scored_state(params)
        baseline_success = baseline.success

        # save_context_for_project stays on the event loop: it wakes the git
        # background sync through an asyncio.Event, which is not thread-safe. The
        # entity loads and the split resolution in _build_eval_runner are blocking
        # IO, so they run in a thread like compute_state and describe.
        save_context = save_context_for_project(
            params.project_id,
            context=f"eval job {params.eval_id}/{params.run_config_id}",
        )
        eval_runner = await to_thread_retrying_torn_read(
            partial(self._build_eval_runner, params, save_context)
        )

        success = baseline_success
        total = baseline.total if baseline.total is not None else baseline_success
        error = 0
        async for progress in eval_runner.run(
            concurrency=params.concurrency,
            observers=[_EvalErrorLogObserver(ctx)],
            max_retries=JOB_TRANSIENT_ERROR_MAX_RETRIES,
            retry_delay=JOB_TRANSIENT_ERROR_RETRY_DELAY_SECONDS,
        ):
            # progress.total = full - baseline_success (the unfinished remainder),
            # so baseline_success + progress.total = the full split size.
            success = baseline_success + progress.complete
            total = baseline_success + progress.total
            error = progress.errors
            await ctx.report_progress(
                success=success,
                error=error,
                total=total,
            )

        return EvalJobResult(total=total, success=success, error=error)

    async def _drive(self, params: EvalJobParams, ctx: JobContext) -> EvalJobResult:
        """A drive-only job: every item of the scope, with no baseline to add back."""
        save_context = save_context_for_project(
            params.project_id,
            context=f"eval drive job {params.eval_id}/{params.run_config_id}",
        )
        eval_runner = await to_thread_retrying_torn_read(
            partial(self._build_eval_runner, params, save_context)
        )
        eval_runner.drive_job_id = ctx.job_id
        eval_runner.probe_session = ctx.probe_session
        success = 0
        total = 0
        error = 0
        async for progress in eval_runner.run(
            concurrency=params.concurrency,
            observers=[_EvalErrorLogObserver(ctx)],
            max_retries=JOB_TRANSIENT_ERROR_MAX_RETRIES,
            retry_delay=JOB_TRANSIENT_ERROR_RETRY_DELAY_SECONDS,
        ):
            success = progress.complete
            total = progress.total
            error = progress.errors
            await ctx.report_progress(success=success, error=error, total=total)

        return EvalJobResult(
            total=total,
            success=success,
            error=error,
            driven_runs=[
                DrivenTaskRun(
                    item_source=run.item_source,
                    item_id=run.item_id,
                    task_run_id=run.task_run_id,
                )
                for run in eval_runner.driven_runs
            ],
        )

    def _build_eval_runner(
        self, params: EvalJobParams, save_context: SaveContext | None
    ) -> EvalRunner:
        eval_config = eval_config_from_id(
            params.project_id,
            params.task_id,
            params.eval_id,
            params.eval_config_id,
        )
        run_config = task_run_config_from_id(
            params.project_id,
            params.task_id,
            params.run_config_id,
        )
        eval, task = self._eval_and_task(eval_config)
        return EvalRunner(
            eval_configs=[eval_config],
            run_configs=[run_config],
            eval_run_type="task_run_eval",
            split=self._resolve_split(eval, task, params),
            save_context=save_context,
            item_ids=set(params.item_ids) if params.item_ids is not None else None,
            judge=params.judge,
            trace_index_registry=self._trace_index_registry,
        )

    def _eval_and_task(self, eval_config: EvalConfig) -> tuple[Eval, Task]:
        eval = eval_config.parent_eval()
        if eval is None:
            raise ValueError("Eval config has no parent eval")
        task = eval.parent_task()
        if task is None:
            raise ValueError("Eval has no parent task")
        return eval, task

import asyncio
import logging
import threading
from dataclasses import dataclass
from typing import (
    Any,
    AsyncGenerator,
    Awaitable,
    Callable,
    Dict,
    Iterable,
    List,
    Literal,
    Set,
)

from kiln_ai.adapters.adapter_registry import load_skills_for_task
from kiln_ai.adapters.chat.chat_formatter import (
    chat_strategy_for_run,
    is_two_message_cot_strategy,
)
from kiln_ai.adapters.eval.base_eval import BaseEval, BaseV2EvalBridge, TaskRunGenerator
from kiln_ai.adapters.eval.openenv_fit import (
    reached_openenv_server_ids,
    run_config_tool_ids,
)
from kiln_ai.adapters.eval.registry import legacy_eval_adapter_from_type
from kiln_ai.adapters.eval.trace_index import (
    TraceIndex,
    TraceIndexRegistry,
    TraceKey,
    openenv_trace_tag,
    trace_key,
)
from kiln_ai.adapters.ml_model_list import built_in_models_from_provider
from kiln_ai.adapters.model_adapters.base_adapter import SkillsDict
from kiln_ai.adapters.prompt_builders import (
    PreparedSubjectPrompts,
    prompt_builder_from_id,
)
from kiln_ai.adapters.provider_tools import kiln_model_provider_from
from kiln_ai.adapters.retry_classification import (
    is_retryable_error,
    is_transient_openenv_error,
    unwrap_kiln_run_error,
)
from kiln_ai.datamodel.basemodel import ID_TYPE, generate_model_id
from kiln_ai.datamodel.datamodel_enums import ModelProviderName
from kiln_ai.datamodel.dataset_filters import (
    DatasetFilterId,
    dataset_filter_from_id,
)
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalConfigType,
    EvalDataType,
    EvalInput,
    EvalRun,
    EvalScores,
    EvalTaskInput,
    MultiTurnSyntheticEvalInputData,
    SkippedReason,
    V2EvalResult,
)
from kiln_ai.datamodel.eval_splits import (
    ItemKey,
    ItemSource,
    ResolvedSplit,
    eval_run_item_key,
    item_key,
)
from kiln_ai.datamodel.openenv import (
    OpenEnvReset,
    OpenEnvServer,
    OpenEnvTool,
)
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.run_config import (
    KilnAgentRunConfigProperties,
    as_kiln_agent_run_config,
)
from kiln_ai.datamodel.task import Task, TaskRunConfig
from kiln_ai.datamodel.task_run import EvalItemSource, TaskRun, Usage
from kiln_ai.datamodel.tool_id import (
    OPENENV_TOOL_ID_PREFIX,
    build_openenv_tool_id,
)
from kiln_ai.datamodel.usage import MessageUsage
from kiln_ai.eval_grounding.judge_guidance import is_grounded_input
from kiln_ai.openenv.episode_scope import openenv_episode_scope
from kiln_ai.openenv.session_manager import (
    OpenEnvError,
    OpenEnvSessionManager,
    OpenEnvTransientError,
    shared_session_manager,
)
from kiln_ai.synthetic_user import drive_case_for_eval
from kiln_ai.synthetic_user.drive_loop import DriveCaseResult
from kiln_ai.synthetic_user.models import (
    TAG_SU_ENDED_CONVERSATION,
    SyntheticUserDriverConfig,
)
from kiln_ai.tools.retrieval_guard import rag_search_guard
from kiln_ai.tools.tool_registry import project_tool_function_name
from kiln_ai.utils.async_job_runner import (
    AsyncJobRunner,
    AsyncJobRunnerObserver,
    Progress,
    RetryableError,
)
from kiln_ai.utils.git_sync_protocols import SaveContext, default_save_context
from kiln_ai.utils.lock import AsyncLockManager
from kiln_ai.utils.open_ai_types import ChatCompletionMessageParam, serialize_trace
from kiln_ai.utils.slow_operation import log_if_slow
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read

logger = logging.getLogger(__name__)


DEFAULT_EVAL_CONCURRENCY = 25
"""How many eval items `EvalRunner.run()` evaluates in parallel when the caller passes no `concurrency`."""

_MAX_LISTED_ITEMS = 10
"""How many item ids one problem of `validate_openenv_readiness` names before it counts the rest."""


@dataclass
class EvalJob:
    item: TaskRun | EvalInput
    type: Literal["task_run_eval", "eval_config_eval"]
    eval_config: EvalConfig
    task_run_config: TaskRunConfig | None = None


def _calibration_item(job: EvalJob) -> TaskRun | None:
    """The golden TaskRun a calibration job scores, or None if this isn't calibration.

    Calibration generates nothing: the human-rated dataset item *is* what gets scored.
    So the trace is known before the job starts, and stays known
    even for a job that is skipped before it reaches the judge — which is why both the
    scoring path and the skip path ask here rather than each deciding for themselves.
    """
    if job.type != "eval_config_eval":
        return None
    if not isinstance(job.item, TaskRun):
        raise ValueError("Calibration items are always TaskRuns")
    return job.item


def _has_text_content(content: Any) -> bool:
    """Whether a message's content carries any text.

    Content is either a plain string or a list of content parts, and both shapes reach
    here — traces are written by adapters and read back through pydantic.
    """
    if isinstance(content, str):
        return bool(content.strip())
    if isinstance(content, list):
        return any(
            isinstance(part, dict) and bool(str(part.get("text") or "").strip())
            for part in content
        )
    return False


def conversation_health_problem(
    trace: list[ChatCompletionMessageParam] | None,
    required_turns: int,
) -> str | None:
    """Why `trace` is not a complete conversation of `required_turns` turns, or None when
    it is complete.

    Structural completeness only, never error-freeness: a conversation whose tool calls
    failed is a legitimate thing to evaluate (judging how an agent handles errors is a
    first-class eval), so error-bearing tool messages say nothing about health here. What
    it does catch is a conversation that stopped short, which would otherwise be judged
    as if the agent had simply finished.
    """
    messages = trace or []
    user_turns = sum(1 for message in messages if message.get("role") == "user")
    if user_turns != required_turns:
        return f"expected {required_turns} user turns, found {user_turns}"
    if not messages:
        return "the conversation is empty"
    last_role = messages[-1].get("role")
    if last_role != "assistant":
        return f"the conversation ends with a '{last_role}' message, not an assistant reply"
    if not _final_turn_has_reply_text(messages):
        return "the final assistant message has no text content"
    return None


def _final_turn_has_reply_text(messages: list[ChatCompletionMessageParam]) -> bool:
    """Whether an assistant message after the last user message carries text.

    A tool loop can end with an empty assistant message when the reply came with
    the tool calls, so the reply is not always in the final message.
    """
    for message in reversed(messages):
        role = message.get("role")
        if role == "user":
            return False
        if role == "assistant" and _has_text_content(message.get("content")):
            return True
    return False


def _splits_a_turn_into_two_messages(
    properties: KilnAgentRunConfigProperties, task: Task
) -> bool:
    """Whether this run config answers one turn with two user-role messages.

    A chain of thought prompt on a model with no reasoning step of its own is served by
    asking the model to think, then sending a second user message asking for the final
    answer. That extra message is indistinguishable from a real user turn, so a driven
    conversation both miscounts its turns and feeds the injected message back to the
    synthetic user as if the user had written it.

    The strategy is resolved from the same prompt builder and model provider the adapter
    reads, so the answer here is the one the drive would get. Built-in models are read
    straight from the model table rather than through the credentialed provider lookup:
    this preflight runs before any paid call and must give the same answer on a machine
    with no provider keys, and the two fields it needs are static entries in that table.
    Custom, fine-tuned and litellm models are not in the table, so they keep the
    credentialed lookup. A config that cannot be resolved answers False: the drive
    fails on the identical lookup before it spends anything, and one unresolvable
    config must not block the run configs beside it.
    """
    try:
        cot_prompt = prompt_builder_from_id(
            properties.prompt_id, task
        ).chain_of_thought_prompt()
        provider = None
        if cot_prompt:
            provider = built_in_models_from_provider(
                properties.model_provider_name, properties.model_name
            ) or kiln_model_provider_from(
                properties.model_name, properties.model_provider_name
            )
    except Exception as error:
        logger.warning(
            "Could not resolve the chat strategy for model '%s' with prompt '%s' (%s); "
            "leaving its multi-turn compatibility to the per-job checks",
            properties.model_name,
            properties.prompt_id,
            error,
        )
        return False
    return is_two_message_cot_strategy(
        chat_strategy_for_run(
            cot_prompt=cot_prompt,
            tuned_chat_strategy=provider.tuned_chat_strategy if provider else None,
            reasoning_capable=provider.reasoning_capable if provider else False,
        )
    )


@dataclass(frozen=True)
class _OpenEnvTarget:
    """A resolved OpenEnv server: what a job needs to launch episodes and to key its traces.
    Resolved once per OpenEnv server per eval run, so every job in the run keys its traces by
    the same environment version."""

    openenv_server: OpenEnvServer
    session_manager: OpenEnvSessionManager
    tools: dict[str, OpenEnvTool]
    openenv_version: str


@dataclass(frozen=True)
class _Generation:
    """How a job produces its trace: the key it files under, and the call that makes
    it. `generate` returns the run stamped but unsaved, so the caller saves it exactly
    once, after anything else the trace must record (an environment's ended episode). Built
    per lane, run through the trace index by the caller."""

    key: TraceKey
    generate: Callable[[], Awaitable[TaskRun]]


@dataclass(frozen=True)
class DrivenRun:
    """One item a drive-only run drove: the TaskRun that holds its fresh trace and the
    trace's usage (cost, latency), for a caller that measures the generation itself."""

    item_source: ItemSource
    item_id: str
    run_config_id: str
    task_run_id: str


@dataclass(frozen=True)
class _Skip:
    reason: SkippedReason
    detail: str


def _openenv_reset_of(job: EvalJob) -> OpenEnvReset | None:
    """The environment reset a job's item declares, if it is an EvalInput with one."""
    item = getattr(job, "item", None)
    if isinstance(item, EvalInput):
        return item.openenv_reset
    return None


_OpenEnvToolMismatch = Literal["no_openenv_reset", "stored_task_run", "other_openenv"]
"""Why a run config's tools cannot run an item (see `_openenv_tool_mismatch`)."""


def _openenv_tool_mismatch(
    reached: list[str],
    item: EvalInput | TaskRun,
    openenv_reset: OpenEnvReset | None,
) -> _OpenEnvToolMismatch | None:
    """Why a run config reaching the *reached* OpenEnv servers cannot run this item, or
    None when it can. The one rule behind the per-job refusal (`_uses_openenv`) and the
    request-time check (`validate_openenv_readiness`).

    A run config that reaches no OpenEnv server runs any item against project tools,
    a grounded one included: the user chose to run the eval's cases without the
    server."""
    if not reached:
        return None
    if openenv_reset is None:
        # A stored TaskRun never carries an openenv_reset; only an EvalInput can.
        return "stored_task_run" if isinstance(item, TaskRun) else "no_openenv_reset"
    if set(reached) != {openenv_reset.openenv_server_id}:
        return "other_openenv"
    return None


def _uses_openenv(
    run_config: TaskRunConfig,
    reached: list[str],
    item: EvalInput | TaskRun,
    openenv_reset: OpenEnvReset | None,
) -> bool:
    """Whether this job runs in the input's environment: only when the run config's
    tools reach that environment (*reached*). A run config that reaches no environment runs
    the input against project tools and never launches an episode, environment or not.
    A run config that reaches an
    environment without an openenv_reset, or reaches a different environment, is an error
    rather than a silent run against the wrong tools. (Real versions of the environment's
    own tools are refused separately, once the environment's tools are known.)"""
    mismatch = _openenv_tool_mismatch(reached, item, openenv_reset)
    if mismatch == "no_openenv_reset":
        raise ValueError(
            f"Run config '{run_config.name}' uses OpenEnv server(s) {sorted(reached)} "
            f"but eval input {item.id} has no openenv_reset. Use a run config with "
            "project tools for this input, or give the input an openenv_reset."
        )
    if mismatch == "stored_task_run":
        raise ValueError(
            f"Run config '{run_config.name}' uses OpenEnv server(s) {sorted(reached)} "
            f"but task run {item.id} is a stored task run, which can't run in an "
            "OpenEnv server. Use a run config without OpenEnv tools."
        )
    if mismatch == "other_openenv":
        assert openenv_reset is not None
        raise ValueError(
            f"eval input {item.id} runs in OpenEnv server {openenv_reset.openenv_server_id}, but run "
            f"config '{run_config.name}' uses OpenEnv server(s) "
            f"{sorted(set(reached) - {openenv_reset.openenv_server_id})}. A job runs in one OpenEnv server."
        )
    return bool(reached)


def _resolves_openenv(
    run_config: TaskRunConfig,
    openenv_reset: OpenEnvReset | None,
    uses_openenv: bool,
) -> bool:
    """Whether a job loads its item's environment and lists the environment's tools: when it
    runs in the environment, and also when the run config lists project tools, to refuse the
    project's own version of a tool the environment serves. A run config with no tools never
    needs the environment."""
    if openenv_reset is None:
        return False
    return uses_openenv or any(
        not tool_id.startswith(OPENENV_TOOL_ID_PREFIX)
        for tool_id in run_config_tool_ids(run_config)
    )


def _openenv_server_not_found_message(
    openenv_server_id: str, project_id: ID_TYPE
) -> str:
    return f"OpenEnv server {openenv_server_id} not found in project {project_id}"


_NO_PROJECT_FOR_OPENENV_MESSAGE = (
    "OpenEnv resets require the task to belong to a project"
)


def _listed_ids(ids: list[str]) -> str:
    shown = ids[:_MAX_LISTED_ITEMS]
    more = len(ids) - len(shown)
    return ", ".join(shown) + (f" (and {more} more)" if more else "")


def _multi_turn_skip(data: MultiTurnSyntheticEvalInputData) -> _Skip | None:
    """Why a multi-turn synthetic input can't be driven, or None when it can. Checked
    before anything is resolved or launched: a skipped item never needs its environment's
    server, and never pays for a drive."""
    if data.drive_config is None:
        return _Skip(
            SkippedReason.missing_drive_config,
            "This item has no synthetic user configuration. "
            "Create a new batch to replace it.",
        )
    if not data.first_message or not data.first_message.text:
        return _Skip(
            SkippedReason.incompatible_input_shape,
            "Multi-turn synthetic input has no first_message to open the conversation",
        )
    return None


def _skip_before_openenv_lane(
    item: EvalInput | TaskRun, job_type: Literal["task_run_eval", "eval_config_eval"]
) -> _Skip | None:
    """Why a V2 job is skipped before its environment is resolved, or None. The one rule
    behind `_run_v2_job` and `validate_openenv_readiness`: a skipped item never needs
    its environment's server."""
    if job_type != "task_run_eval":
        return None
    if isinstance(item, EvalInput) and isinstance(
        item.data, MultiTurnSyntheticEvalInputData
    ):
        return _multi_turn_skip(item.data)
    if isinstance(item, TaskRun) and item.parent_task_run_id is not None:
        return _Skip(
            SkippedReason.incompatible_input_shape,
            "Stored multi-turn conversations can't be re-run for a run config",
        )
    return None


def _check_project_versions_of_served_tools(
    run_config: TaskRunConfig,
    item: EvalInput | TaskRun,
    openenv_server: OpenEnvServer,
    served: Iterable[str],
    project: Project | None,
) -> None:
    """An input with an environment may not meet the project's own version of any tool its
    environment serves: a run config listing one is refused before anything runs. Project
    tools the environment does not serve are fine. Names are compared offline.

    Only the tools the run config lists directly are checked. Tools reached through
    another tool (a Kiln task tool's run config, a code tool's allowlist) and the tools
    of an MCP-type run config are not."""
    served_names = set(served)
    clashes = [
        f"{tool_id} ({name})"
        for tool_id in run_config_tool_ids(run_config)
        if not tool_id.startswith(OPENENV_TOOL_ID_PREFIX)
        for name in [project_tool_function_name(tool_id, project)]
        if name is not None and name in served_names
    ]
    if clashes:
        raise ValueError(
            f"eval input {item.id} runs in OpenEnv server '{openenv_server.name}', but "
            f"run config '{run_config.name}' lists the project's own version of tools the "
            f"OpenEnv server serves: {', '.join(clashes)}. List the OpenEnv server's tools "
            f"({build_openenv_tool_id(openenv_server.id, '<tool_name>')}) instead, or use an "
            "input without an openenv_reset to run against the project tools."
        )


def _check_drive_only(
    eval_run_type: Literal["eval_config_eval", "task_run_eval"],
    eval_configs: List[EvalConfig],
) -> None:
    """Raise unless a runner with these settings can drive without judging."""
    if eval_run_type != "task_run_eval":
        raise ValueError("Only a task_run_eval can drive without judging")
    if len(eval_configs) != 1:
        raise ValueError(
            "A drive-only run drives each item once per run config, so it takes "
            "exactly one eval config"
        )


def no_golden_set_message(eval: Eval) -> str:
    """Why judge comparison can't run without a golden set. One wording, two raisers.

    Shared with the API layer so the 4xx a user sees and the ValueError a library caller
    sees say the same thing.
    """
    return (
        f"Eval '{eval.id}' has no golden set configured. Comparing judges scores them "
        "against a set of human-rated dataset items, so the eval needs one before a "
        "comparison can run."
    )


class EvalRunner:
    """
    Runs an eval. Async execution is supported to make it faster when using remote/fast model providers.

    Can run an eval in 2 modes:
    1) eval_config_eval: evaluate an eval config (judge quality) using existing dataset
       items. Scoped by the eval's golden filter, so its items are always TaskRuns.
    2) task_run_eval: evaluate a range of task run configs, generating new run output.
       Scoped by the `split` it is given, whose items may come from either store.
       Multi-turn synthetic EvalInputs are re-driven as a full conversation per run
       config using the drive config stamped on each item; stored multi-turn TaskRun
       chains are skipped.

    A task_run_eval runner made with `judge=False` drives without judging: each selected
    item gets a fresh generation (an environment episode and a synthetic user where the item
    has them), saved as a trace exactly as a judged run saves it, and nothing is scored.
    See `driven_runs`.
    """

    def __init__(
        self,
        eval_configs: List[EvalConfig],
        run_configs: List[TaskRunConfig] | None,
        eval_run_type: Literal["eval_config_eval", "task_run_eval"],
        split: ResolvedSplit | None = None,
        save_context: SaveContext | None = None,
        item_ids: Set[ID_TYPE] | None = None,
        openenv_session_manager: OpenEnvSessionManager | None = None,
        judge: bool = True,
        trace_index_registry: TraceIndexRegistry | None = None,
    ):
        """`item_ids` runs only these items of the split (task_run_eval mode only).
        Ids outside the split are ignored. None runs the whole split.

        `judge=False` drives each selected item once per run config and judges nothing
        (task_run_eval mode only). Every item is driven again, scored or not, and the
        new trace replaces the item's earlier one in the trace index, so a later V2
        judge reuses it instead of driving again (for an item in an environment, while its reset
        and the environment's version are unchanged, as for any trace). A drive takes one eval config of any kind and runs no judge.

        Runners given the same `trace_index_registry` reuse each other's eval traces and
        must run on the same event loop. None shares traces only within this runner."""
        if len(eval_configs) == 0:
            raise ValueError("Eval runner requires at least one eval config")
        target_eval = eval_configs[0].parent_eval()
        if target_eval is None:
            raise ValueError("Eval config requires a parent eval")
        for eval_config in eval_configs:
            parent_eval = eval_config.parent_eval()
            if parent_eval is None:
                raise ValueError("Eval config requires a parent eval")
            if parent_eval.id != target_eval.id:
                raise ValueError("All eval configs must have the same parent eval")

        target_task = target_eval.parent_task()
        if target_task is None:
            raise ValueError("Eval config requires a (grand)parent task")

        # Both modes settle *what defines* their item scope here rather than at collect
        # time, but to different depths, and the difference is deliberate. task_run_eval
        # takes a ResolvedSplit: the items themselves, fixed now, so a split cannot be
        # accepted and then quietly re-resolved to something else. eval_config_eval takes
        # the golden filter id and still applies it to self.task.runs() at collect time,
        # so items added after construction are picked up — golden is TaskRun-only by
        # definition, so there is no source ambiguity for that to hide.
        self.golden_filter_id: DatasetFilterId | None = None
        if eval_run_type == "task_run_eval":
            if run_configs is None or len(run_configs) == 0:
                raise ValueError("Task run eval requires run configs")
            for run_config in run_configs:
                parent_task = run_config.parent_task()
                if parent_task is None:
                    raise ValueError("All run configs must have a parent task")
                if parent_task.id != target_task.id:
                    raise ValueError(
                        "Run config is not for the same task as the eval configs"
                    )
            if split is None:
                raise ValueError("Task run eval requires a resolved split")
            if split.eval_id != target_eval.id:
                raise ValueError(
                    f"Split '{split.name}' was resolved from eval '{split.eval_id}', not from "
                    f"eval '{target_eval.id}' whose configs are being run"
                )
        else:
            if run_configs is not None:
                raise ValueError("Mode 'eval_config_eval' does not support run configs")
            if split is not None:
                raise ValueError(
                    "Mode 'eval_config_eval' does not support a split: it is scoped by the eval's golden filter"
                )
            if target_eval.eval_configs_filter_id is None:
                raise ValueError(no_golden_set_message(target_eval))
            self.golden_filter_id = target_eval.eval_configs_filter_id

        if item_ids is not None and eval_run_type != "task_run_eval":
            raise ValueError("item_ids narrows a task_run_eval split only")
        if not judge:
            _check_drive_only(eval_run_type, eval_configs)
        self.drive_job_id: str | None = None
        self.probe_session: str | None = None
        self.judge = judge
        # The items a drive-only run drove, in the order they finished. Empty for a
        # judged run, whose generations are named by each EvalRun's scored_run_id.
        self.driven_runs: list[DrivenRun] = []
        self.item_ids = item_ids
        self.eval_run_type = eval_run_type
        self.eval_configs = eval_configs
        self.run_configs = run_configs
        self.split = split
        self.task = target_task
        self.eval = target_eval
        self._skills: SkillsDict = self._preload_skills()
        self._save_context: SaveContext = save_context or default_save_context
        # Live, not precomputed like `already_run`: a trace persisted by one job has to be
        # visible to the next, whether that next job is running concurrently under a
        # different eval config or is this job's own retry.
        #
        # Seeded by `run()`, in a worker thread, and only when it has task_run_eval jobs:
        # seeding reads every TaskRun of the task, and a runner built only to validate a
        # request never looks a trace up.
        self._trace_index_registry = trace_index_registry
        self._trace_index_instance: TraceIndex | None = None
        self._trace_index_lock = threading.Lock()
        # A session manager passed in replaces the process-wide OpenEnv session manager
        # (tests pass their own).
        self._openenv_session_manager_override = openenv_session_manager
        # One resolution per environment per run: the first job re-reads the environment's
        # metadata, and every later job keys its traces by that same version.
        self._openenv_targets: dict[str, _OpenEnvTarget | Exception] = {}
        self._openenv_target_locks = AsyncLockManager()
        # Walked here, once per run config, so jobs don't read tools from disk.
        project = target_task.parent_project()
        self._reached_openenv_servers: dict[ID_TYPE, list[str]] = {
            run_config.id: reached_openenv_server_ids(run_config, project)
            for run_config in run_configs or []
        }

    async def _trace_index(self) -> TraceIndex:
        index = self._trace_index_instance
        if index is None:
            # Only a caller that runs a job without `run()` gets here.
            index = await asyncio.to_thread(self._seed_trace_index)
        return index

    def _seed_trace_index(self) -> TraceIndex:
        """Build the trace index if it is not built yet, and return it. Blocking: it
        reads every TaskRun of the task. Threads that call it at once share one index."""
        index = self._trace_index_instance
        if index is None:
            with self._trace_index_lock:
                index = self._trace_index_instance
                if index is None:
                    index = self._trace_index_instance = TraceIndex(
                        self.task, self._trace_index_registry, load_existing=self.judge
                    )
        return index

    def _collect_tasks_and_seed_trace_index(self) -> List[EvalJob]:
        jobs = self.collect_tasks()
        if (
            jobs
            and self.eval_run_type == "task_run_eval"
            and (
                not self.judge
                or any(c.config_type == EvalConfigType.v2 for c in self.eval_configs)
            )
        ):
            self._seed_trace_index()
        return jobs

    def collect_tasks(self) -> List[EvalJob]:
        if self.eval_run_type == "eval_config_eval":
            if self.golden_filter_id is None:
                raise ValueError(no_golden_set_message(self.eval))
            return self.collect_tasks_for_eval_config_eval(self.golden_filter_id)
        return self.collect_tasks_for_task_run_eval()

    def collect_tasks_for_eval_config_eval(
        self, eval_configs_filter_id: DatasetFilterId
    ) -> List[EvalJob]:
        """
        Collect all jobs for this run, excluding any that have already been run.

        This variant is used for mode "eval_config_eval", using existing dataset run data (input/output).

        The tasks:
        - should be in the eval config set filter
        - should not have already been run for this eval config + dataset item pair
        """
        filter = dataset_filter_from_id(eval_configs_filter_id)

        # already_run[eval_config_id][dataset_id]
        already_run: Dict[ID_TYPE, Set[ID_TYPE]] = {}
        for eval_config in self.eval_configs:
            already_run[eval_config.id] = set()
            for run in eval_config.runs(readonly=True):
                # Only calibration records mark a golden item done: the same eval
                # config also accumulates task_run_eval records, and a golden
                # TaskRun that was scored as a test item must still be calibrated.
                if not run.eval_config_eval:
                    continue
                already_run[eval_config.id].add(run.dataset_id)

        return [
            EvalJob(
                item=task_run,
                eval_config=eval_config,
                type="eval_config_eval",
            )
            for task_run in self.task.runs(readonly=True)
            if filter(task_run)
            for eval_config in self.eval_configs
            if task_run.id not in already_run[eval_config.id]
        ]

    def collect_tasks_for_task_run_eval(self) -> List[EvalJob]:
        """
        Collect all jobs for this run, excluding any that have already been run.

        This variant is used for mode "task_run_eval", generating new run output using existing dataset item input.

        The tasks:
        - are the items of the split this runner was given, from whichever store backs it
        - should not have already been run for this eval config + run config + dataset item
        """
        if self.split is None:
            raise ValueError("Task run eval requires a resolved split")

        # already_run[eval_config_id][run_config_id][item_key]
        already_run: Dict[ID_TYPE, Dict[ID_TYPE, Set[ItemKey]]] = {}
        for eval_config in self.eval_configs:
            already_run[eval_config.id] = {
                run_config.id: set() for run_config in self.run_configs or []
            }
            if not self.judge:
                # A drive-only run measures a fresh generation, so a scored item is
                # driven again: its score says nothing about this run's usage.
                continue
            for run in eval_config.runs(readonly=True):
                # Scopes the dedupe to the run configs actually being evaluated: an eval
                # config accumulates runs for every run config ever compared against it.
                # The `is not None` is not redundant with the membership test — ID_TYPE is
                # `str | None`, so a run config whose file carries a null id would make
                # None a real key and fold every calibration record into its set.
                if (
                    run.task_run_config_id is not None
                    and run.task_run_config_id in already_run[eval_config.id]
                ):
                    already_run[eval_config.id][run.task_run_config_id].add(
                        eval_run_item_key(run)
                    )

        return [
            EvalJob(
                item=item,
                task_run_config=run_config,
                type="task_run_eval",
                eval_config=eval_config,
            )
            for item in self.split.items
            if self.item_ids is None or item.id in self.item_ids
            for eval_config in self.eval_configs
            for run_config in self.run_configs or []
            if (self.split.source, item.id)
            not in already_run[eval_config.id][run_config.id]
        ]

    def validate_multi_turn_drive_readiness(
        self, check_run_configs: bool = True
    ) -> None:
        """Fail fast on config problems every multi-turn re-drive job would
        hit: no item carrying a synthetic-user drive config, a stamped
        config with an unknown model provider, run configs that aren't
        Kiln agent configs, or run configs that answer in two messages per
        turn. Callers can invoke this before starting a batch
        so the user gets one clear error up front instead of one opaque
        error per job. The per-job checks stay as the backstop for
        standalone runner use.

        A partially stamped split is NOT an error here: the stamped items
        can still run, and each unstamped item records a per-item skip
        naming the fix. Only an entirely unstamped split fails up front,
        because nothing could run and one clear error beats a page of
        identical skips.

        `check_run_configs=False` limits validation to the drive configs —
        for callers running a fleet the user didn't hand-pick, where one
        incompatible run config shouldn't block every other config's jobs.

        Raises ValueError listing every problem; no-op unless re-drive jobs
        can actually occur (task_run_eval over a split containing multi-turn
        synthetic items — stored-TaskRun sources never re-drive, and a
        single-turn split has nothing to drive).
        """
        if self.eval_run_type != "task_run_eval" or self.split is None:
            return
        # Only the items this runner will work: an `item_ids` subset must not be
        # blocked by multi-turn items it does not select.
        multi_turn_items = [
            item.data
            for item in self.split.items
            if (self.item_ids is None or item.id in self.item_ids)
            and isinstance(item, EvalInput)
            and isinstance(item.data, MultiTurnSyntheticEvalInputData)
        ]
        if not multi_turn_items:
            return
        problems: list[str] = []
        stamped_configs = [
            data.drive_config
            for data in multi_turn_items
            if data.drive_config is not None
        ]
        if not stamped_configs:
            problems.append(
                "none of this eval's multi-turn items has a synthetic user "
                "configuration (create a new batch to mint items that carry one)"
            )
        for provider in sorted({cfg.model_provider for cfg in stamped_configs}):
            try:
                ModelProviderName(provider)
            except ValueError:
                problems.append(
                    "a multi-turn item's synthetic-user drive config has "
                    f"unknown model provider '{provider}'"
                )
        if check_run_configs:
            for run_config in self.run_configs or []:
                try:
                    agent_properties = as_kiln_agent_run_config(
                        run_config.run_config_properties
                    )
                except ValueError:
                    problems.append(
                        f"run config '{run_config.name}' is not a Kiln agent "
                        "config, so it can't hold a multi-turn conversation"
                    )
                    continue
                if _splits_a_turn_into_two_messages(agent_properties, self.task):
                    problems.append(
                        f"run config '{run_config.name}' uses a chain of thought "
                        "prompt with a model that has no reasoning step of its own, "
                        "so it answers in two messages per turn and can't hold a "
                        "multi-turn conversation (pick a reasoning-capable model, or "
                        "a prompt without thinking instructions)"
                    )
        if problems:
            raise ValueError(
                "Cannot re-drive this eval's multi-turn conversations: "
                + "; ".join(problems)
                + "."
            )

    def validate_openenv_readiness(self) -> None:
        """Fail fast on the environment problems that every affected job would hit: a run
        config whose environment tools cannot run an item (the item has no openenv_reset, is a
        stored TaskRun, or runs in another environment), a run config with none of the tools of
        the server a grounded eval's items run in, and an openenv_reset that names an environment
        the project does not have. Callers can invoke this before starting a batch, so
        the user gets one clear error instead of one failed item per job. The per-job
        checks stay as the backstop for standalone runner use.

        It shares its rules with `_run_v2_job` (`_skip_before_openenv_lane`,
        `_openenv_tool_mismatch`, `_resolves_openenv`), and it applies them only where the
        runner does: drive-only runs and judged runs with a V2 adapter.

        It needs no running server, so it does not check the problems that do: an
        environment that cannot be reached or refuses a reset, and a run config that
        lists the project's own version of a tool the environment serves. Those stay per job.

        Like `validate_multi_turn_drive_readiness`, it checks every item the runner
        selects, scored or not, so it reads no EvalRun.

        Raises one ValueError with one sentence per problem: project-level problems
        first, then one per run config and kind, each naming its items.
        """
        checks = self._openenv_item_checks()
        if checks is None:
            return
        mismatched, items_by_openenv_server = checks
        run_configs = self.run_configs or []

        problems: list[str] = []
        if items_by_openenv_server:
            project = self.task.parent_project()
            if project is None:
                problems.append(_NO_PROJECT_FOR_OPENENV_MESSAGE)
            else:
                for openenv_server_id, ids in sorted(items_by_openenv_server.items()):
                    if (
                        OpenEnvServer.from_id_and_parent_path(
                            openenv_server_id, project.path
                        )
                        is None
                    ):
                        problems.append(
                            f"{_openenv_server_not_found_message(openenv_server_id, project.id)}, and "
                            f"these items run in it: {_listed_ids(list(ids))}"
                        )
        for (index, mismatch), ids in mismatched.items():
            run_config = run_configs[index]
            servers = ", ".join(self._reached_openenv_server_ids(run_config))
            listed = _listed_ids(ids)
            if mismatch == "no_openenv_reset":
                problems.append(
                    f"Run config '{run_config.name}' uses OpenEnv server(s) ({servers}), but "
                    f"these eval inputs have no openenv_reset: {listed}. Use a run "
                    "config with project tools for them, give them an openenv_reset, "
                    "or leave them out with item_ids"
                )
            elif mismatch == "stored_task_run":
                problems.append(
                    f"Run config '{run_config.name}' uses OpenEnv server(s) ({servers}), but "
                    "these items are stored task runs, which can't run in an OpenEnv server: "
                    f"{listed}. Use a run config without OpenEnv tools"
                )
            else:
                problems.append(
                    f"Run config '{run_config.name}' uses OpenEnv server(s) ({servers}), but "
                    f"these eval inputs run in another OpenEnv server: {listed}. A job runs in "
                    "one OpenEnv server: use a run config with that OpenEnv server's tools, or leave "
                    "them out with item_ids"
                )
        if problems:
            raise ValueError(
                "Cannot run this eval's items in their OpenEnv servers. "
                + " ".join(f"{problem}." for problem in problems)
            )

    def openenv_unrunnable_item_ids(self) -> list[str]:
        """The selected items that at least one run config can't run in an OpenEnv
        server, in split order: an item with no openenv_reset (a stored TaskRun
        included) or one whose openenv_reset names another server, given a run config
        whose tools reach an OpenEnv server. Leaving them out with `item_ids` lets every
        run config score the same items. Empty where `validate_openenv_readiness`
        checks nothing."""
        checks = self._openenv_item_checks()
        if checks is None:
            return []
        unrunnable = {item_id for ids in checks[0].values() for item_id in ids}
        assert self.split is not None
        return [str(item.id) for item in self.split.items if str(item.id) in unrunnable]

    def _openenv_item_checks(
        self,
    ) -> (
        tuple[
            dict[tuple[int, _OpenEnvToolMismatch], list[str]],
            dict[str, dict[str, None]],
        ]
        | None
    ):
        """For the selected items: the ones each run config can't run, by run config
        index and kind, and the ones each OpenEnv server will run. None when the runner
        never reaches the environment lane (not a task_run_eval, or judging without a V2 adapter)."""
        if self.eval_run_type != "task_run_eval" or self.split is None:
            return None
        from kiln_ai.adapters.eval.registry import has_v2_eval_adapter

        if self.judge and not any(
            has_v2_eval_adapter(config) for config in self.eval_configs
        ):
            return None

        run_configs = self.run_configs or []
        mismatched: dict[tuple[int, _OpenEnvToolMismatch], list[str]] = {}
        # An ordered set per environment: several run configs can name one item.
        items_by_openenv_server: dict[str, dict[str, None]] = {}
        for item in self.split.items:
            if self.item_ids is not None and item.id not in self.item_ids:
                continue
            if _skip_before_openenv_lane(item, "task_run_eval") is not None:
                continue
            openenv_reset = item.openenv_reset if isinstance(item, EvalInput) else None
            for index, run_config in enumerate(run_configs):
                reached = self._reached_openenv_server_ids(run_config)
                mismatch = _openenv_tool_mismatch(reached, item, openenv_reset)
                if mismatch is not None:
                    mismatched.setdefault((index, mismatch), []).append(str(item.id))
                    continue
                uses_openenv = bool(reached)
                if _resolves_openenv(run_config, openenv_reset, uses_openenv):
                    assert openenv_reset is not None
                    items_by_openenv_server.setdefault(
                        openenv_reset.openenv_server_id, {}
                    )[str(item.id)] = None
        return mismatched, items_by_openenv_server

    def _reached_openenv_server_ids(self, run_config: TaskRunConfig) -> list[str]:
        """The OpenEnv servers `run_config` reaches. Every job's run config is one the
        runner was given, so this was worked out in `__init__`."""
        return self._reached_openenv_servers[run_config.id]

    def _preload_skills(self) -> SkillsDict:
        """Collect all skill IDs from run configs and bulk-load them once."""
        if self.run_configs is None:
            return {}
        merged: SkillsDict = {}
        for rc in self.run_configs:
            skills = load_skills_for_task(self.task, rc.run_config_properties)
            merged.update(skills)
        return merged

    async def run(
        self,
        concurrency: int | None = None,
        observers: list[AsyncJobRunnerObserver[EvalJob]] | None = None,
        max_retries: int = 2,
        retry_delay: float = 1.0,
    ) -> AsyncGenerator[Progress, None]:
        """
        Runs the configured eval run with parallel workers and yields progress updates.

        `observers` are notified per item, for example to record the exception of a
        failed item: `Progress.errors` is only a count. `concurrency` bounds how many
        items run in parallel; None uses DEFAULT_EVAL_CONCURRENCY. `max_retries` and
        `retry_delay` set how often, and after what backoff, an item that fails with a
        transient error runs again before its error is reported.
        """
        if concurrency is None:
            concurrency = DEFAULT_EVAL_CONCURRENCY
        # Collecting reads every existing EvalRun of each eval config off disk, in a
        # thread, while another runner can be saving one.
        # The trace index is seeded in the same thread: it reads every TaskRun.
        jobs = await to_thread_retrying_torn_read(
            self._collect_tasks_and_seed_trace_index
        )

        run_job = self.run_job
        if jobs and (guard := rag_search_guard.get()) is not None:
            prompt_ids = {
                properties.prompt_id
                for job in jobs
                if job.task_run_config
                and isinstance(
                    properties := job.task_run_config.run_config_properties,
                    KilnAgentRunConfigProperties,
                )
            }
            prepared = await to_thread_retrying_torn_read(
                lambda: PreparedSubjectPrompts(guard, self.task, prompt_ids)
            )

            async def run_with_prompts(job: EvalJob) -> bool:
                token = rag_search_guard.set(prepared)
                try:
                    return await self.run_job(job)
                finally:
                    rag_search_guard.reset(token)

            run_job = run_with_prompts
        runner = AsyncJobRunner(
            concurrency=concurrency,
            jobs=jobs,
            run_job_fn=run_job,
            max_retries=max_retries,
            retry_delay=retry_delay,
            observers=observers,
        )
        async for progress in runner.run():
            yield progress

    async def run_job(self, job: EvalJob) -> bool:
        try:
            if not self.judge or job.eval_config.config_type == EvalConfigType.v2:
                return await self._run_v2_job(job)
            else:
                return await self._run_legacy_job(job)
        except RetryableError as e:
            # Already classified by whoever raised it: this is a deliberate, expected
            # ask for another attempt (an unusable generation the retry replaces), not a
            # failure. Re-raised untouched, and logged without a stacktrace so a
            # self-healing event doesn't read as a crash in the logs.
            logger.warning(f"Retrying eval job for dataset item {job.item.id}: {e}")
            raise
        except Exception as e:
            if is_retryable_error(e):
                logger.error(
                    f"Transient error running eval job for dataset item {job.item.id}: {e}",
                    exc_info=True,
                )
                # KilnRunError's own message is genericized user-facing text; keep
                # the underlying provider detail for the developer-facing error log.
                raise RetryableError(str(unwrap_kiln_run_error(e))) from e
            logger.error(
                f"Error running eval job for dataset item {job.item.id}: {e}",
                exc_info=True,
            )
            raise

    async def _run_legacy_job(self, job: EvalJob) -> bool:
        if not isinstance(job.item, TaskRun):
            raise ValueError("Legacy eval jobs require a TaskRun item")

        evaluator = legacy_eval_adapter_from_type(job.eval_config)(
            job.eval_config,
            job.task_run_config.run_config_properties if job.task_run_config else None,
            skills=self._skills,
        )
        if not isinstance(evaluator, BaseEval):
            raise ValueError("Not able to create evaluator from eval config")

        task_output: str | None = None
        reference_answer: str | None = None
        trace: str | None = None
        scores: EvalScores | None = None
        intermediate_outputs: Dict[str, str] | None = None
        task_run_usage: Usage | None = None
        if job.type == "eval_config_eval":
            scores, intermediate_outputs = await evaluator.run_eval(job.item)
            task_output = job.item.output.output
            task_run_usage = job.item.usage
        else:
            (
                result_task_run,
                scores,
                intermediate_outputs,
            ) = await evaluator.run_task_and_eval(job.item)
            task_output = result_task_run.output.output
            task_run_usage = result_task_run.usage

            parent_eval = job.eval_config.parent_eval()
            if (
                parent_eval
                and parent_eval.evaluation_data_type == EvalDataType.full_trace
                and result_task_run.trace
            ):
                trace = serialize_trace(result_task_run.trace)

            if (
                parent_eval
                and parent_eval.evaluation_data_type == EvalDataType.reference_answer
            ):
                reference_answer = job.item.output.output

        async with self._save_context():
            eval_run = EvalRun(
                parent=job.eval_config,
                task_run_config_id=job.task_run_config.id
                if job.task_run_config
                else None,
                dataset_id=job.item.id,
                eval_config_eval=job.type == "eval_config_eval",
                scores=scores,
                input=job.item.input,
                output=task_output,
                reference_answer=reference_answer,
                intermediate_outputs=intermediate_outputs,
                task_run_trace=trace,
                task_run_usage=task_run_usage,
            )
            eval_run.save_to_file()

        return True

    async def _run_v2_job(self, job: EvalJob) -> bool:
        from kiln_ai.adapters.eval.registry import v2_eval_adapter_from_config

        rc_props = (
            job.task_run_config.run_config_properties if job.task_run_config else None
        )
        evaluator = None
        if self.judge:
            try:
                evaluator = v2_eval_adapter_from_config(
                    job.eval_config, rc_props, self._skills
                )
            except NotImplementedError:
                return await self._persist_skip(
                    job,
                    SkippedReason.type_not_available,
                    "V2 eval type not yet implemented",
                )
            generator = evaluator
        else:
            generator = TaskRunGenerator(self.task, rc_props, self._skills)

        is_multi_turn_input = (
            isinstance(job.item, EvalInput)
            and isinstance(job.item.data, MultiTurnSyntheticEvalInputData)
            and job.type == "task_run_eval"
        )

        # Every skip comes before generation, so a job that can never be scored never
        # pays for one, and before the environment lane, so it never needs the environment.
        skip = _skip_before_openenv_lane(job.item, job.type)
        if skip is not None:
            return await self._persist_skip(job, skip.reason, skip.detail)

        # OpenEnv lane. After every skip (a skipped item must never need the environment
        # or create an episode) and before either generation lane, so single-turn and
        # multi-turn inputs share one lifecycle: the multi-turn drive runs with the
        # episode in context for every turn, and the leaf trace records it.
        openenv_reset = _openenv_reset_of(job)
        uses_openenv = job.task_run_config is not None and _uses_openenv(
            job.task_run_config,
            self._reached_openenv_server_ids(job.task_run_config),
            job.item,
            openenv_reset,
        )
        if job.task_run_config is not None and _resolves_openenv(
            job.task_run_config, openenv_reset, uses_openenv
        ):
            assert openenv_reset is not None
            # Checked whether or not the job uses the environment: a project-tools run config is
            # exactly what an input's environment reset must keep it away from. A run config
            # with no tools at all has nothing to check, and never needs the environment.
            target = await self._resolve_openenv_target(openenv_reset)
            _check_project_versions_of_served_tools(
                job.task_run_config,
                job.item,
                target.openenv_server,
                target.tools,
                self.task.parent_project(),
            )
            if uses_openenv:
                openenv_tag = openenv_trace_tag(target.openenv_version, openenv_reset)
                if is_multi_turn_input:
                    assert isinstance(job.item, EvalInput)
                    assert isinstance(job.item.data, MultiTurnSyntheticEvalInputData)
                    generation = self._multi_turn_generation(
                        job, job.item, job.item.data, openenv_tag=openenv_tag
                    )
                else:
                    generation = self._single_turn_generation(
                        job, generator, openenv_tag=openenv_tag
                    )
                return await self._run_v2_job_in_openenv(
                    job, evaluator, target, openenv_reset, generation
                )

        if is_multi_turn_input:
            # Multi-turn synthetic input: re-drive the conversation fresh
            # for this run config, then judge the new trace. The job.type
            # guard is defensive — collect_tasks never pairs eval_config_eval
            # with EvalInput items, because judge calibration is scoped by the
            # golden filter and golden filters only address TaskRuns. There is
            # no runtime handler for a hand-built job of that shape.
            assert isinstance(job.item, EvalInput)
            assert isinstance(job.item.data, MultiTurnSyntheticEvalInputData)
            generation = self._multi_turn_generation(job, job.item, job.item.data)
            # A raising drive persists nothing, so the job's retry re-drives; a
            # successful one is on disk before the judge sees it, so a scoring
            # failure re-scores without paying for the conversation again.
            trace = await self._trace(
                generation.key, lambda: self._generate_and_save(generation)
            )
            return await self._judge_trace(job, evaluator, trace)

        trace = await self._resolve_trace(job, generator)
        return await self._judge_trace(job, evaluator, trace)

    async def _trace(
        self, key: TraceKey, generate: Callable[[], Awaitable[TaskRun]]
    ) -> TaskRun:
        """The trace a job works on: the indexed one, generated only if the task has
        none, or for a drive-only run always a new one."""
        trace_index = await self._trace_index()
        if not self.judge:
            return await trace_index.create(key, generate)
        # `TraceIndex` logs both outcomes itself — debug on reuse, info on
        # generation — so the was_generated bool has no reader here.
        trace, _ = await trace_index.get_or_create(key, generate)
        return trace

    async def _judge_trace(
        self, job: EvalJob, evaluator: BaseV2EvalBridge | None, trace: TaskRun
    ) -> bool:
        """Score the trace and persist the score, or for a drive-only run record the
        drive and stop: the trace is already saved, and nothing is judged."""
        if evaluator is None:
            assert job.task_run_config is not None
            self.driven_runs.append(
                DrivenRun(
                    item_source=item_key(job.item)[0],
                    item_id=str(job.item.id),
                    run_config_id=str(job.task_run_config.id),
                    task_run_id=str(trace.id),
                )
            )
            return True
        eval_task_input = EvalTaskInput.from_trace(trace, job.item)
        result = await evaluator.evaluate(eval_task_input)
        return await self._persist_judgment(job, trace, result)

    async def _run_v2_job_in_openenv(
        self,
        job: EvalJob,
        evaluator: BaseV2EvalBridge | None,
        target: _OpenEnvTarget,
        openenv_reset: OpenEnvReset,
        generation: _Generation,
    ) -> bool:
        """One job against an episode, for either generation lane.

        Generation runs under the trace index's per-key lock with a freshly launched
        episode in context, so racing judges of one item share a single generation and
        a single episode, and every turn of a multi-turn drive sees the same episode.
        The context is reset in `finally`: worker tasks are reused across jobs.

        Still under that lock, the episode is ended (the environment's state is read and
        the session closed) and the trace is saved once, with the
        settled record: a trace on disk always carries its episode's final state, so an
        episode that fails to end leaves nothing for a later run to reuse. Graders read
        the episode from the trace — the same record for a reused trace — so they see
        the state the generation actually left. An environment failure that may not
        recur (a dropped connection, a timeout, a server at capacity) is retried.
        """

        async def generate() -> TaskRun:
            # The scope ends the episode before anyone grades: the session manager records
            # what graders will need (the final state) and the trace persists it, so a
            # concurrent judge reusing this generation sees the settled record.
            async with openenv_episode_scope(
                target.session_manager,
                target.openenv_server,
                openenv_reset.reset_kwargs,
                target.tools,
            ) as scope:
                run = await generation.generate()
            ended = scope.ended
            if ended.final_state is None:
                raise OpenEnvError(
                    f"Episode {ended.episode_id} in OpenEnv server '{target.openenv_server.name}' "
                    "ended without a final state, so its trace was not saved"
                )
            run.openenv_episode = ended
            return await self._save_trace(run)

        try:
            trace = await self._trace(generation.key, generate)
        except Exception as e:
            # The model adapter lets a tool call's transient environment failure
            # propagate, wrapped in KilnRunError, so classify the underlying error.
            if is_transient_openenv_error(e):
                raise RetryableError(str(unwrap_kiln_run_error(e))) from e
            raise
        return await self._judge_trace(job, evaluator, trace)

    async def _resolve_openenv_target(
        self, openenv_reset: OpenEnvReset
    ) -> _OpenEnvTarget:
        """The environment an input names, the tools its environment serves, and the trace
        openenv_version — or an error: never a silent fallback. The reset kwargs are the
        environment's to validate, which it does at reset.

        Resolved once per environment per run, re-reading the environment's metadata the
        first time: an environment restarted at a new version on the same URL keys
        this run's traces by its new version, never reusing the old version's. A
        failure is remembered for the run too, so an environment that is down or hangs
        costs one wait, not one per job. A transient failure is not: it asks the job
        runner for another attempt, which must reach the environment again."""
        openenv_server_id = openenv_reset.openenv_server_id
        async with self._openenv_target_locks.acquire(openenv_server_id):
            cached = self._openenv_targets.get(openenv_server_id)
            if isinstance(cached, BaseException):
                raise cached
            if cached is not None:
                return cached
            try:
                target = await self._load_openenv_target(openenv_server_id)
            except OpenEnvTransientError as e:
                raise RetryableError(str(e)) from e
            except Exception as e:
                self._openenv_targets[openenv_server_id] = e
                raise
            self._openenv_targets[openenv_server_id] = target
            return target

    async def _load_openenv_target(self, openenv_server_id: str) -> _OpenEnvTarget:
        project = self.task.parent_project()
        if project is None:
            raise ValueError(_NO_PROJECT_FOR_OPENENV_MESSAGE)
        openenv_server = OpenEnvServer.from_id_and_parent_path(
            openenv_server_id, project.path
        )
        if openenv_server is None:
            raise ValueError(
                _openenv_server_not_found_message(openenv_server_id, project.id)
            )
        session_manager = (
            self._openenv_session_manager_override or shared_session_manager()
        )
        await session_manager.refresh(openenv_server)
        tools = {
            tool.name: tool for tool in await session_manager.list_tools(openenv_server)
        }
        return _OpenEnvTarget(
            openenv_server=openenv_server,
            session_manager=session_manager,
            tools=tools,
            # Lives on a server, not in the project, so the trace key carries it: a
            # bump must not reuse traces made against the old code.
            openenv_version=await session_manager.openenv_version(openenv_server),
        )

    def _single_turn_generation(
        self,
        job: EvalJob,
        generator: TaskRunGenerator,
        openenv_tag: str | None = None,
    ) -> _Generation:
        if job.task_run_config is None:
            raise ValueError("A task_run_eval job requires a run config")
        key = trace_key(item_key(job.item), job.task_run_config.id, openenv_tag)
        return _Generation(
            key=key,
            generate=lambda: self._generate_trace(job, generator, key),
        )

    async def _generate_and_save(self, generation: _Generation) -> TaskRun:
        """Generate outside any environment, and make the result durable before scoring."""
        return await self._save_trace(await generation.generate())

    async def _save_trace(self, run: TaskRun) -> TaskRun:
        if not self.judge and run.eval_source is not None:
            run.eval_source.drive_job_id = self.drive_job_id
            run.eval_source.probe_session = self.probe_session
        async with self._save_context():
            run.save_to_file()
        return run

    async def _resolve_trace(
        self, job: EvalJob, generator: TaskRunGenerator
    ) -> TaskRun:
        """The TaskRun this job scores, generating it only if the task has none."""
        golden = _calibration_item(job)
        if golden is not None:
            return golden

        generation = self._single_turn_generation(job, generator)
        return await self._trace(
            generation.key, lambda: self._generate_and_save(generation)
        )

    async def _generate_trace(
        self, job: EvalJob, generator: TaskRunGenerator, key: TraceKey
    ) -> TaskRun:
        """Run the task for this job's item, stamped for the key but not yet saved.

        Stamped from `key` rather than re-derived from the job, so the run files itself
        under exactly the key the index filed it under. A run that disagrees is never
        found again, and the eval regenerates it on every future run.
        """
        source_type, source_id, run_config_id, _ = key
        trace = await generator.run_task(job.item, run_config_id=run_config_id)
        if trace.id is None:
            # `run_task` builds its adapter with allow_saving=False, and every adapter
            # clears the id of a run it did not persist (base_adapter.py:346). The caller
            # saves this run, so the runner mints the id — the same thing
            # data_gen_api.py:474 does with an unsaved adapter run.
            #
            # Deliberately not allow_saving=True instead: the adapter would persist the
            # run before `eval_source` is stamped on it, so a crash in that window would
            # leave an eval trace permanently indistinguishable from a curated dataset
            # row — the contamination Task.runs()' default-exclude exists to prevent.
            trace.id = generate_model_id()
        trace.eval_source = EvalItemSource(
            source_type=source_type,
            source_id=source_id,
        )
        return trace

    async def _persist_score(
        self,
        job: EvalJob,
        *,
        scored_run_id: ID_TYPE = None,
        scores: EvalScores | None = None,
        skipped_reason: str | None = None,
        skipped_detail: str | None = None,
        intermediate_outputs: Dict[str, str] | None = None,
        eval_usage: Usage | None = None,
        judge_trace: list[ChatCompletionMessageParam] | None = None,
    ) -> bool:
        """Write one V2 score record.

        The single place the item-identity fields are filled in, because `collect_tasks`
        dedupes on exactly those: a skip record and a score record that disagreed would
        be two identities for one job. No inline trace field is ever set — they are
        deprecated, and the trace lives on the TaskRun.
        """
        async with self._save_context():
            EvalRun(
                parent=job.eval_config,
                task_run_config_id=job.task_run_config.id
                if job.task_run_config
                else None,
                dataset_id=job.item.id if isinstance(job.item, TaskRun) else None,
                eval_input_id=job.item.id if isinstance(job.item, EvalInput) else None,
                eval_config_eval=job.type == "eval_config_eval",
                scored_run_id=scored_run_id,
                scores=scores or {},
                skipped_reason=skipped_reason,
                skipped_detail=skipped_detail,
                intermediate_outputs=intermediate_outputs,
                eval_usage=eval_usage,
                judge_trace=judge_trace,
            ).save_to_file()
        return True

    async def _persist_skip(
        self, job: EvalJob, reason: SkippedReason, detail: str
    ) -> bool:
        """A job skipped before it reached the judge.

        Calibration still names its trace: the golden item *is* what would have been
        scored, it is already on disk, and a skip that happens one step later — inside
        `evaluate()` — records it. Where the failure happened shouldn't change the
        record's shape, and the `migrate-eval-runs` command converts old calibration skips
        to exactly this.

        A scoring job genuinely has nothing to point at. Generating a trace for a job
        that can never be scored is the spend these early skips exist to avoid.

        A drive-only run stores no score, so it has no skip record either: the item
        fails with the reason instead, which the caller sees in its error log.
        """
        if not self.judge:
            raise ValueError(f"Item {job.item.id} can't be driven: {detail}")
        golden = _calibration_item(job)
        return await self._persist_score(
            job,
            scored_run_id=golden.id if golden is not None else None,
            skipped_reason=reason.value,
            skipped_detail=detail,
        )

    async def _persist_judgment(
        self,
        job: EvalJob,
        trace: TaskRun,
        result: V2EvalResult,
    ) -> bool:
        """The score for one item, pointing at the trace it was computed over.

        Also the home of a scoring-time skip: the trace exists and this judge could not
        score it, so the record carries both `scored_run_id` and `skipped_reason`.
        """
        return await self._persist_score(
            job,
            scored_run_id=trace.id,
            scores=result.scores,
            skipped_reason=result.skipped_reason.value
            if result.skipped_reason
            else None,
            skipped_detail=result.skipped_detail,
            intermediate_outputs=result.intermediate_outputs,
            eval_usage=result.usage,
            judge_trace=result.judge_trace,
        )

    def _multi_turn_generation(
        self,
        job: EvalJob,
        eval_input: EvalInput,
        data: MultiTurnSyntheticEvalInputData,
        openenv_tag: str | None = None,
    ) -> _Generation:
        """The generation for a task_run_eval over a multi-turn synthetic input that
        `_multi_turn_skip` has already cleared.

        The run config under evaluation drives the agent while the drive
        config stamped on the item plays the synthetic user, so each run
        config gets its own fresh conversation — the property that makes
        run-config comparison meaningful for multi-turn. The conversation
        persists as one standalone TaskRun through the trace index, exactly
        like single-turn generations: durable before scoring, and reusable
        by every other judge over the same item and run config.
        """
        seed = data.first_message.text if data.first_message else ""
        drive_config = data.drive_config
        if drive_config is None or not seed:
            raise ValueError(
                f"Eval item {eval_input.id} can't be driven; it should have been skipped"
            )

        if job.task_run_config is None:
            raise ValueError("Task run eval requires a run config")
        try:
            agent_run_config = as_kiln_agent_run_config(
                job.task_run_config.run_config_properties
            )
        except ValueError as e:
            raise ValueError(
                "Multi-turn re-drive requires a Kiln agent run config; "
                f"run config '{job.task_run_config.name}' is a different type"
            ) from e
        try:
            su_provider = ModelProviderName(drive_config.model_provider)
        except ValueError as e:
            raise ValueError(
                "Invalid synthetic-user model provider on this item's "
                f"drive config: {drive_config.model_provider}"
            ) from e

        key = trace_key(item_key(eval_input), job.task_run_config.id, openenv_tag)

        async def drive() -> TaskRun:
            # No app-level timeout on the re-drive: it terminates
            # structurally (the turn ceiling, the adapter's tool-call cap,
            # the model client's per-request timeout). This path runs as a
            # background job, so the watchdog log is how a pathologically
            # slow drive gets noticed.
            async with log_if_slow(f"eval re-drive for eval item {eval_input.id}"):
                drive_result = await drive_case_for_eval(
                    seed_prompt=seed,
                    synthetic_user_info=data.synthetic_user_info,
                    target_task=self.task,
                    target_run_config=agent_run_config,
                    su_driver_config=SyntheticUserDriverConfig(
                        model_name=drive_config.model_name,
                        model_provider_name=su_provider,
                    ),
                    turns=drive_config.turns,
                    skills=self._skills,
                    grounded=is_grounded_input(eval_input),
                )
            turns_run = len(drive_result.chain)
            ended_by_su = drive_result.ended_early(drive_config.turns)
            if turns_run == 1 and drive_config.turns > 1:
                # Not enforced: discarding a paid drive over a rule the synthetic
                # user's prompt states but cannot guarantee would cost more than it
                # saves. Logged because a one-turn conversation is a single-turn
                # trace wearing a multi-turn label.
                logger.warning(
                    "The driven conversation for eval item %s ended on its first "
                    "turn — the synthetic user ended it before the agent had "
                    "answered a second message",
                    eval_input.id,
                )
            leaf_trace = drive_result.chain[-1].trace if drive_result.chain else None
            # Gated on the turns that actually ran, not the item's ceiling: the drive
            # is still in hand, so its own chain is the exact count the leaf's trace
            # has to match. A conversation the synthetic user ended is shorter than
            # the ceiling and still complete, while one whose trace lost turns the
            # chain says it ran is a broken record either way.
            problem = conversation_health_problem(leaf_trace, turns_run)
            if problem is not None:
                # Persisting it would index an incomplete conversation that every judge
                # of this item reuses from then on, so it is a failed generation rather
                # than a cheap result. Retryable, so the job re-drives.
                raise RetryableError(
                    f"The driven conversation for eval item {eval_input.id} is "
                    f"incomplete ({problem}), so it was not saved."
                )
            return self._driven_conversation_run(
                key, drive_result, seed=seed, ended_by_su=ended_by_su
            )

        return _Generation(key=key, generate=drive)

    def _driven_conversation_run(
        self,
        key: TraceKey,
        drive_result: DriveCaseResult,
        *,
        seed: str,
        ended_by_su: bool,
    ) -> TaskRun:
        """One standalone TaskRun holding a freshly driven multi-turn conversation.

        The drive itself touches no disk, and its leaf's trace already holds the
        whole conversation — so a single childless run is the entire durable
        record. Persisting the chain's ancestors would store partial copies of
        the same conversation, and a child run would be invisible to the trace
        index's childless-only seed.

        Stamped from `key` rather than re-derived, for the same reason as
        `_generate_trace`: the run must file itself under exactly the key
        the index filed it under, or it is never found again. Returned unsaved;
        the caller saves it.
        """
        source_type, source_id, run_config_id, _ = key
        leaf = drive_result.chain[-1]
        if leaf.output.source is None:
            # Fail before the run is built: a run without an output source can't
            # carry the run_config_id half of its reuse key, so persisting it would
            # strand a paid conversation on disk that the index can never serve.
            raise ValueError(
                "Driven conversation has no output source; cannot stamp its reuse key"
            )
        # The drive's adapter runs detached from any TaskRunConfig, so the leaf's
        # output source has no run_config_id; the index requires it as half the key.
        output_source = leaf.output.source.model_copy(
            update={"run_config_id": run_config_id}
        )
        run = TaskRun(
            parent=self.task,
            # The seed, not the leaf's own input (the synthetic user's LAST message):
            # this run stands alone, so its input is what opened the conversation.
            input=seed,
            input_source=leaf.input_source,
            output=leaf.output.model_copy(update={"source": output_source}),
            trace=leaf.trace,
            usage=_conversation_usage(drive_result.chain),
            # The synthetic-user driver's spend rides its own field so `usage`
            # stays the agent's: its model calls and its sub-agents, which the
            # trace's tool messages carry. The whole Usage, not a cost-only
            # stub: the SU is usually a different model on a different provider
            # from the agent, so its tokens are the half that makes the figure
            # reconcilable. `drive_case` already returns None for a drive whose
            # provider reported nothing.
            synthetic_user_usage=drive_result.su_usage,
            cumulative_usage=leaf.cumulative_usage
            or MessageUsage.from_trace(leaf.trace),
            eval_source=EvalItemSource(
                source_type=source_type,
                source_id=source_id,
            ),
            tags=[TAG_SU_ENDED_CONVERSATION] if ended_by_su else [],
        )
        # The drive runs with allow_saving=False, so nothing touches disk before
        # this fully-stamped run is saved — no crash window in which a driven
        # conversation could persist without eval_source and pass for a curated
        # dataset row.
        return run


def _conversation_usage(chain: list[TaskRun]) -> Usage | None:
    """Conversation-total agent spend for one driven multi-turn conversation.

    The leaf's own `usage` covers only its final turn, so tokens and cost come
    from the cumulative recompute over the full trace (model calls and
    sub-agent tool messages), and latency sums each
    turn's in-flight accumulator. None when no turn reported anything — an
    all-None Usage would read as a report where there was none.
    """
    leaf = chain[-1]
    totals = leaf.cumulative_usage or MessageUsage.from_trace(leaf.trace)
    latencies = [
        run.usage.total_llm_latency_ms
        for run in chain
        if run.usage is not None and run.usage.total_llm_latency_ms is not None
    ]
    elapsed = [
        run.usage.subject_elapsed_ms
        for run in chain
        if run.usage is not None and run.usage.subject_elapsed_ms is not None
    ]
    usage = Usage(
        input_tokens=totals.input_tokens,
        output_tokens=totals.output_tokens,
        total_tokens=totals.total_tokens,
        cost=totals.cost,
        cached_tokens=totals.cached_tokens,
        subject_elapsed_ms=sum(elapsed) if len(elapsed) == len(chain) else None,
        total_llm_latency_ms=sum(latencies) if latencies else None,
    )
    if all(v is None for v in usage.model_dump().values()):
        return None
    return usage

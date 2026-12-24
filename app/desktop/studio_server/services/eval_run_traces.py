"""Joining stored eval runs to the task runs and dataset items they scored."""

import logging
from typing import Dict, List, Set, Type, TypeVar

from fastapi import HTTPException
from kiln_ai.datamodel import Task, TaskRun
from kiln_ai.datamodel.basemodel import KilnParentedModel
from kiln_ai.datamodel.eval import (
    EvalInput,
    EvalRun,
    MultiTurnSyntheticEvalInputData,
    SingleTurnEvalInputData,
)
from kiln_ai.datamodel.eval_splits import ItemKey, eval_run_item_key
from kiln_ai.datamodel.task import TaskRunConfig
from kiln_ai.datamodel.task_run import eval_item_key
from kiln_server.access.eval_access import EvalAccess

from app.desktop.studio_server.api_models.eval_run_models import EvalRunWithTrace

logger = logging.getLogger(__name__)

TaskChildT = TypeVar("TaskChildT", bound=KilnParentedModel)


def load_task_children_by_id(
    model_type: Type[TaskChildT], task: Task, ids: Set[str]
) -> Dict[str, TaskChildT]:
    """Bulk-load a task's children by id, without scanning the directory for nothing.

    The empty guard is not just a micro-optimization: `from_ids_and_parent_path` reads
    every child whose id isn't already cached in order to check it, so calling it with no
    ids to find would read the whole directory off disk. Every bulk load in this module
    goes through here so that guard can't be forgotten at one of them.

    Always readonly: callers must not change the loaded children. Readonly cache hits
    skip a deep copy per model - traces make those copies large.
    """
    if not ids:
        return {}
    return model_type.from_ids_and_parent_path(ids, task.path, readonly=True)


def eval_item_input_text(item: TaskRun | EvalInput) -> str | None:
    """What a dataset item's input reads as, for display. None when the item has no input text.

    This is what the item asked for, not exactly what was sent to the model: the
    adapter may reserialize a structured input on the way through.
    """
    if isinstance(item, TaskRun):
        return item.input
    if isinstance(item.data, SingleTurnEvalInputData):
        return item.data.user_message.text
    if isinstance(item.data, MultiTurnSyntheticEvalInputData):
        return item.data.first_message.text if item.data.first_message else None
    return None


def resolve_eval_run_traces(
    task: Task,
    eval_runs: List[EvalRun],
    *,
    access: EvalAccess | None = None,
    config: TaskRunConfig | None = None,
    visible_items: dict[ItemKey, TaskRun | EvalInput] | None = None,
) -> List[EvalRunWithTrace]:
    """Join each score record to the trace it was computed over.

    Pointer records name a TaskRun; legacy records carry the trace inline. A dangling
    `scored_run_id` degrades to nulls rather than raising - the score still renders and
    still aggregates, only the drill-through is unavailable.

    `input` gets one extra fallback the other three fields don't: the dataset item the
    score was recorded against. A run skipped before anything was generated has neither
    an inline input nor a trace to join to, so without this it would render blank
    forever. The source item is a true statement of what was asked either way, while
    nothing but the trace can say what the model produced.
    """
    scored_run_ids = {
        eval_run.scored_run_id
        for eval_run in eval_runs
        if eval_run.scored_run_id is not None
    }
    traces = load_task_children_by_id(TaskRun, task, scored_run_ids)
    if len(traces) < len(scored_run_ids):
        # Delete protection means a trace shouldn't go missing while its score exists, so
        # this is either data lost out-of-band or a project imported with
        # `package-project --exclude-task-runs`. Counted rather than
        # logged per record: one line says the same thing without a flood.
        logger.warning(
            f"{len(scored_run_ids) - len(traces)} of {len(scored_run_ids)} eval traces "
            f"referenced by task {task.id} are missing. Their scores still render, "
            "without the run that produced them."
        )

    sources: dict[ItemKey, TaskRun | EvalInput] | None = None
    if access and access.withholds_item_data:
        keys: set[ItemKey] = {eval_run_item_key(row) for row in eval_runs}
        keys.update(
            eval_item_key(trace.eval_source)
            for trace in traces.values()
            if trace.eval_source
        )
        sources = dict(visible_items or {})
        sources.update(_load_result_sources(task, keys.difference(sources)))

    resolved = []
    for row in eval_runs:
        trace = traces.get(row.scored_run_id) if row.scored_run_id else None
        result = (
            EvalRunWithTrace.from_scored_run(row, trace)
            if row.scored_run_id
            else EvalRunWithTrace.from_own_fields(row)
        )
        if access and sources is not None:
            try:
                if trace:
                    if trace.eval_source:
                        source_key = eval_item_key(trace.eval_source)
                        source = sources.get(source_key)
                        if (
                            source_key != eval_run_item_key(row)
                            or not trace.output.source
                            or trace.output.source.run_config_id
                            != row.task_run_config_id
                            or source is None
                            or (isinstance(source, TaskRun) and source.eval_source)
                        ):
                            raise HTTPException(
                                403, "Cannot verify the scored trace source."
                            )
                        access.require_item(task, source)
                    else:
                        if eval_run_item_key(row) != ("task_run", trace.id):
                            raise HTTPException(
                                403, "Cannot verify the scored trace source."
                            )
                        access.require_item(task, trace)
                    access.require_run_evidence(task, trace, config)
                else:
                    access.require_historical_config(task, config, [row.task_run_trace])
            except HTTPException as error:
                if error.status_code != 403:
                    raise
                # Scores belong to the selected split even when the subject's
                # original prompt or retrieved context cannot be verified.
                result.input = result.output = result.task_run_trace = None
                result.has_judge_trace = False
                result.subject_evidence_withheld = True
                result.eval_run = result.eval_run.model_copy(
                    update={
                        "input": None,
                        "output": None,
                        "task_run_trace": None,
                        "intermediate_outputs": None,
                        "reference_answer": None,
                        "skipped_detail": None,
                        "judge_trace": None,
                        "skipped_reason": "skipped"
                        if row.skipped_reason is not None
                        else None,
                    }
                )
        resolved.append(result)

    _fill_missing_inputs_from_source_items(task, resolved, sources)
    return resolved


def _load_result_sources(
    task: Task, keys: set[ItemKey]
) -> dict[ItemKey, TaskRun | EvalInput]:
    sources: dict[ItemKey, TaskRun | EvalInput] = {}
    for kind, model in (("task_run", TaskRun), ("eval_input", EvalInput)):
        ids = {
            item_id
            for source, item_id in keys
            if source == kind and item_id is not None
        }
        for item_id, record in load_task_children_by_id(model, task, ids).items():
            sources[(kind, item_id)] = record
    return sources


def _fill_missing_inputs_from_source_items(
    task: Task,
    resolved: List[EvalRunWithTrace],
    sources: dict[ItemKey, TaskRun | EvalInput] | None = None,
) -> None:
    """Fill in `input` for the records no trace could supply one for, in two bulk loads.

    Bulk rather than per record: each lookup scans the task's `runs/` directory, which
    holds every eval trace alongside the dataset corpus.
    """
    needs_input = [result for result in resolved if result.input is None]
    if not needs_input:
        return

    if sources is None:
        sources = _load_result_sources(
            task, {eval_run_item_key(result.eval_run) for result in needs_input}
        )
    for result in needs_input:
        source = sources.get(eval_run_item_key(result.eval_run))
        if source is not None:
            result.input = eval_item_input_text(source)

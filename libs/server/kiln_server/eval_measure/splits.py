from collections.abc import Collection, Iterable, Sequence

from kiln_ai.datamodel.dataset_filters import (
    DatasetFilter,
    EvalInputFilter,
    dataset_filter_from_id,
    eval_input_filter_from_id,
)
from kiln_ai.datamodel.eval import Eval, EvalInput, EvalInputSplit, TaskRunSplit
from kiln_ai.datamodel.task_run import TaskRun


def run_split_filters(
    evals: Iterable[Eval], split_names: Collection[str]
) -> list[DatasetFilter]:
    """Collect the distinct dataset filters. Eval input splits address a different store."""
    filter_ids = dict.fromkeys(
        split.filter_id
        for evaluation in evals
        for name in split_names
        if isinstance(split := evaluation.splits.get(name), TaskRunSplit)
    )
    return [dataset_filter_from_id(filter_id) for filter_id in filter_ids]


def run_in_splits(run: TaskRun, filters: Sequence[DatasetFilter]) -> bool:
    return any(matches(run) for matches in filters)


def eval_input_split_filters(
    evals: Iterable[Eval], split_names: Collection[str]
) -> list[EvalInputFilter]:
    filter_ids = dict.fromkeys(
        split.filter_id
        for evaluation in evals
        for name in split_names
        if isinstance(split := evaluation.splits.get(name), EvalInputSplit)
    )
    return [eval_input_filter_from_id(filter_id) for filter_id in filter_ids]


def eval_input_in_splits(item: EvalInput, filters: Sequence[EvalInputFilter]) -> bool:
    return any(matches(item) for matches in filters)

from collections.abc import Collection
from dataclasses import dataclass

from kiln_ai.datamodel import Task, TaskRun
from kiln_ai.datamodel.dataset_filters import DatasetFilter, EvalInputFilter
from kiln_ai.datamodel.eval import EvalInput, EvalRun
from kiln_ai.datamodel.eval_splits import ItemKey, eval_run_item_key
from kiln_ai.datamodel.task_run import eval_item_key

from kiln_server.eval_measure.splits import (
    eval_input_in_splits,
    eval_input_split_filters,
    run_in_splits,
    run_split_filters,
)

ItemRef = TaskRun | EvalInput | EvalRun | ItemKey


@dataclass
class WithheldItems:
    runs: list[DatasetFilter]
    inputs: list[EvalInputFilter]

    @classmethod
    def for_task(cls, task: Task, splits: Collection[str]) -> "WithheldItems":
        evals = task.evals(readonly=True)
        return cls(
            run_split_filters(evals, splits), eval_input_split_filters(evals, splits)
        )

    def matches_member(self, item: TaskRun | EvalInput) -> bool:
        if isinstance(item, TaskRun):
            return run_in_splits(item, self.runs)
        return eval_input_in_splits(item, self.inputs)

    def contains(self, task: Task, record: ItemRef) -> bool:
        if isinstance(record, TaskRun):
            if record.eval_source is None:
                return self.matches_member(record)
            key = eval_item_key(record.eval_source)
        elif isinstance(record, EvalInput):
            return self.matches_member(record)
        elif isinstance(record, EvalRun):
            key = eval_run_item_key(record)
        else:
            key = record
        source, item_id = key
        if item_id is None:
            return False
        if source == "task_run":
            run = TaskRun.from_id_and_parent_path(item_id, task.path, readonly=True)
            return run is not None and run_in_splits(run, self.runs)
        item = EvalInput.from_id_and_parent_path(item_id, task.path, readonly=True)
        return item is not None and eval_input_in_splits(item, self.inputs)

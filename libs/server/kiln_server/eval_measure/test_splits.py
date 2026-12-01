from unittest.mock import patch

from kiln_ai.datamodel.eval import Eval, EvalInputSplit, EvalOutputScore, TaskRunSplit
from kiln_ai.datamodel.eval_splits import resolve_split
from kiln_ai.datamodel.task import Task
from kiln_ai.datamodel.task_output import TaskOutput
from kiln_ai.datamodel.task_run import TaskRun

from kiln_server.eval_measure import run_in_splits, run_split_filters


def test_run_membership_matches_resolved_split_for_each_name():
    task = Task(name="Task", instruction="Answer")
    ev = Eval(
        name="First",
        output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
        splits={
            name: TaskRunSplit(filter_id=f"tag::{name}")
            for name in ("train", "val", "test")
        },
    )
    other = Eval(
        name="Second",
        output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
        splits={
            "val": TaskRunSplit(filter_id="tag::val"),
            "test": EvalInputSplit(filter_id="all"),
        },
    )
    missing = Eval(
        name="Third",
        output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
        splits={"test": EvalInputSplit(filter_id="all")},
    )
    runs = [
        TaskRun(input="input", output=TaskOutput(output="output"), tags=tags)
        for tags in (["train"], ["val", "test"], [])
    ]
    assert len(run_split_filters([ev, other, missing], {"val"})) == 1
    assert not run_split_filters([other, missing], {"train", "test"})
    with patch.object(Task, "runs", return_value=runs):
        for name in ("train", "val", "test"):
            filters = run_split_filters([ev], {name})
            resolved = resolve_split(task, ev, name)
            assert resolved is not None
            assert [run.id for run in runs if run_in_splits(run, filters)] == [
                item.id for item in resolved.items
            ]
    assert not run_in_splits(runs[0], [])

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


def test_eval_input_filters_match_resolved_splits_and_deduplicate():
    from kiln_ai.datamodel.eval import EvalInput, SingleTurnEvalInputData, UserMessage

    from kiln_server.eval_measure.splits import (
        eval_input_in_splits,
        eval_input_split_filters,
    )

    task = Task(name="Task", instruction="Answer")
    score = EvalOutputScore(name="Accuracy", type="pass_fail")
    evaluation = Eval(
        name="Eval",
        output_scores=[score],
        splits={
            name: EvalInputSplit(filter_id=f"tag::{name}_data")
            for name in ("train", "val", "test")
        },
    )
    other = Eval(
        name="Second",
        output_scores=[score],
        splits={
            "val": EvalInputSplit(filter_id="tag::val_data"),
            "test": TaskRunSplit(filter_id="all"),
        },
    )
    assert len(eval_input_split_filters([evaluation, other], {"val"})) == 1
    assert not eval_input_split_filters([other], {"test"})
    items = [
        EvalInput(
            data=SingleTurnEvalInputData(user_message=UserMessage(text="Test")),
            tags=tags,
        )
        for tags in (["train_data"], ["val_data", "test_data"], [])
    ]
    with patch.object(Task, "eval_inputs", return_value=items):
        for split in ("train", "val", "test"):
            filters = eval_input_split_filters([evaluation], {split})
            assert [
                it for it in items if eval_input_in_splits(it, filters)
            ] == resolve_split(task, evaluation, split).items

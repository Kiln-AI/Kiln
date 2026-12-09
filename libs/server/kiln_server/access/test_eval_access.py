from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from kiln_ai.datamodel import Task, TaskOutput, TaskRun
from kiln_ai.datamodel.eval import (
    Eval,
    EvalInput,
    EvalInputSplit,
    EvalOutputScore,
    EvalRun,
    SingleTurnEvalInputData,
    TaskRunSplit,
    UserMessage,
)
from kiln_ai.datamodel.spec import Spec, TaskSample
from kiln_ai.datamodel.spec_properties import SpecType, ToneProperties
from kiln_ai.datamodel.task_run import EvalItemSource

from kiln_server.access.eval_access import EvalAccess
from kiln_server.access.roles import NO_ROLE, ROLES


@pytest.mark.parametrize(
    "role", [NO_ROLE, *ROLES.values()], ids=lambda role: role.name or "raw"
)
def test_item_membership_and_request_cache(role, tmp_path):
    task = Task(name="t", instruction="Answer", path=tmp_path / "task.kiln")
    task.save_to_file()
    for splits in [
        {
            "train": EvalInputSplit(filter_id="all"),
            "test": EvalInputSplit(filter_id="tag::unused"),
        },
        {
            "val": EvalInputSplit(filter_id="tag::hidden"),
            "test": TaskRunSplit(filter_id="tag::hold"),
        },
    ]:
        Eval(
            name="Eval",
            parent=task,
            splits=splits,
            output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
        ).save_to_file()
    item = EvalInput(
        parent=task,
        data=SingleTurnEvalInputData(user_message=UserMessage(text="secret")),
        tags=["hidden"],
    )
    item.save_to_file()
    held = TaskRun(
        parent=task, input="secret", output=TaskOutput(output="secret"), tags=["hold"]
    )
    held.save_to_file()
    free = TaskRun(parent=task, input="public", output=TaskOutput(output="public"))
    free.save_to_file()
    trace = TaskRun(
        input="secret",
        output=TaskOutput(output="secret"),
        eval_source=EvalItemSource(source_type="eval_input", source_id=item.id),
    )
    records = [
        item,
        held,
        ("task_run", held.id),
        trace,
        EvalRun(
            task_run_config_id="rc",
            eval_input_id=item.id,
            scored_run_id=trace.id,
            scores={"accuracy": 1},
        ),
        EvalRun(
            task_run_config_id="rc",
            dataset_id=held.id,
            input="secret",
            output="secret",
            scores={"accuracy": 1},
        ),
    ]
    access = EvalAccess(role)
    with patch.object(Task, "evals", autospec=True, side_effect=Task.evals) as evals:
        for record in records:
            if role.withheld_item_splits:
                with pytest.raises(
                    HTTPException, match=r"train_val_test\.md"
                ) as refused:
                    access.require_item(task, record)
                assert (
                    refused.value.status_code == 403
                    and "secret" not in refused.value.detail
                )
            else:
                access.require_item(
                    Mock(side_effect=AssertionError("unexpected load")), record
                )
        access.require_item(task, free)
        access.require_item(task, ("eval_input", "deleted"))
        middle = free.model_copy(update={"parent_task_run_id": held.id})
        access.require_item(task, middle)
        if role.withheld_item_splits:
            with pytest.raises(HTTPException, match="2 of its 3"):
                access.require_items(task, [held, free, item])
        else:
            access.require_items(task, [item, held])
        assert evals.call_count == int(bool(role.withheld_item_splits))


@pytest.mark.parametrize(
    "role", [NO_ROLE, *ROLES.values()], ids=lambda role: role.name or "raw"
)
def test_aggregate_row_bulk_and_exclusion_rules(role):
    access = EvalAccess(role)
    for name in ("train", "val", "test"):
        for method, blocked in (
            (access.require_rows, role.withheld_item_splits),
            (access.require_numbers, role.withheld_number_splits),
        ):
            if name in blocked:
                with pytest.raises(
                    HTTPException, match=r"train_val_test\.md"
                ) as refused:
                    method(name)
                assert refused.value.status_code == 403
            else:
                method(name)
    access.require_excluded_splits(["train", "val", "test"])
    access.require_excluded_splits(role.withheld_item_splits)
    if role.withheld_item_splits:
        with pytest.raises(
            HTTPException, match="exclude_eval_sets=val&exclude_eval_sets=test"
        ):
            access.require_excluded_splits(None)
        with pytest.raises(HTTPException, match="exclude_eval_sets=test"):
            access.require_excluded_splits(["val"])
        with pytest.raises(HTTPException, match=r"train_val_test\.md"):
            access.require_no_withheld_items("export")
    else:
        access.require_excluded_splits(None)
        access.require_no_withheld_items("export")


@pytest.mark.parametrize(
    "role", [NO_ROLE, *ROLES.values()], ids=lambda role: role.name or "raw"
)
def test_visible_spec_keeps_only_samples_from_readable_runs(role, tmp_path):
    task = Task(name="t", instruction="Answer", path=tmp_path / "task.kiln")
    task.save_to_file()
    Eval(
        name="Eval",
        parent=task,
        splits={
            "val": EvalInputSplit(filter_id="tag::hidden"),
            "test": TaskRunSplit(filter_id="tag::hold"),
        },
        output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
    ).save_to_file()
    EvalInput(
        parent=task,
        data=SingleTurnEvalInputData(user_message=UserMessage(text="val text")),
        tags=["hidden"],
    ).save_to_file()
    for text, tags in [
        ("secret", ["hold"]),
        ("public", []),
        ("dup", []),
        ("dup", ["hold"]),
        ("val text", []),
    ]:
        TaskRun(
            parent=task, input=text, output=TaskOutput(output=text), tags=tags
        ).save_to_file()
    access = EvalAccess(role)
    for text, readable in [
        ("public", True),
        ("secret", False),
        ("dup", False),
        ("val text", False),
        ("typed by the user", False),
    ]:
        spec = Spec(
            name="s",
            definition="d",
            properties=ToneProperties(
                spec_type=SpecType.tone,
                core_requirement="c",
                tone_description="t",
            ),
            eval_id="1",
            task_sample=TaskSample(input=text, output="o"),
        )
        visible = access.visible_spec(task, spec)
        kept = readable or not role.withheld_item_splits
        assert (visible.task_sample is not None) is kept, text
        assert spec.task_sample is not None

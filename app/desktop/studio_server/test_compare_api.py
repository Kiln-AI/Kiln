import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import get_args
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from kiln_ai.datamodel import Priority, Project, Task, TaskOutput, TaskRun
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalConfigType,
    EvalInput,
    EvalInputSplit,
    EvalOutputScore,
    EvalRun,
    EvalSplitName,
    MultiTurnSyntheticEvalInputData,
    ScoreDirection,
    SingleTurnEvalInputData,
    SyntheticUserInfo,
    TaskRunSplit,
    UserMessage,
)
from kiln_ai.datamodel.eval_splits import resolve_split
from kiln_ai.datamodel.spec import Spec, SpecStatus
from kiln_ai.datamodel.spec_properties import DesiredBehaviourProperties, SpecType
from kiln_ai.datamodel.task import TaskRunConfig
from kiln_ai.datamodel.task_run import EvalItemSource
from kiln_server.access import ROLES
from kiln_server.access.eval_access import EvalAccess, eval_access
from kiln_server.custom_errors import connect_custom_errors

from app.desktop.studio_server.compare_api import connect_compare_api
from app.desktop.studio_server.eval_api import connect_evals_api
from app.desktop.studio_server.services.run_config_comparison import PREVIEW_LENGTH

TASK_URL = "/api/projects/project1/tasks/task1"
COMPARISON_URL = f"{TASK_URL}/run_configs/comparison"

ACCURACY = EvalOutputScore(name="Accuracy", type="pass_fail")
QUALITY = EvalOutputScore(name="Quality", type="five_star")


@dataclass
class SavedEval:
    """An eval on disk with one judge, and the cases in one of its sets."""

    eval: Eval
    judge: EvalConfig
    cases: list[EvalInput]

    def score(
        self, run_config_id: str, values: list[dict[str, float] | float | None]
    ) -> None:
        """Save a run for each case in order. A number scores Accuracy, None skips."""
        for case, value in zip(self.cases, values):
            self.save_run(run_config_id, case, value)

    def save_run(
        self,
        run_config_id: str,
        case: EvalInput,
        value: dict[str, float] | float | None,
        **fields,
    ) -> EvalRun:
        """Save one run, with its output on the record unless it has a scored_run_id."""
        scores = {"accuracy": value} if isinstance(value, int | float) else value
        if "scored_run_id" not in fields:
            fields = {"input": "secret input", "output": "secret output", **fields}
        eval_run = EvalRun(
            parent=self.judge,
            task_run_config_id=run_config_id,
            eval_input_id=case.id,
            scores=scores or {},
            skipped_reason=None if scores else "missing_reference_key",
            **fields,
        )
        eval_run.save_to_file()
        return eval_run

    def save_task_run(self, case: EvalInput, output: str, **fields) -> TaskRun:
        """Save the task run that a pointer record names with scored_run_id."""
        task_run = TaskRun(
            parent=self.eval.parent_task(),
            input="input sent",
            output=TaskOutput(output=output),
            eval_source=EvalItemSource(source_type="eval_input", source_id=case.id),
            **fields,
        )
        task_run.save_to_file()
        return task_run


@dataclass
class SavedTask:
    task: Task
    run_config_ids: list[str] = field(default_factory=lambda: ["base", "new", "other"])

    def add_eval(
        self,
        name: str,
        n_cases: int,
        output_scores: list[EvalOutputScore] | None = None,
        **eval_fields,
    ) -> SavedEval:
        tag = name.replace(" ", "_")
        eval = Eval(
            id=name,
            name=name,
            parent=self.task,
            output_scores=output_scores or [ACCURACY],
            splits={"test": EvalInputSplit(filter_id=f"tag::{tag}")},
            **eval_fields,
        )
        eval.save_to_file()
        judge = add_judge(eval, f"{name}_judge")
        return SavedEval(eval, judge, self.add_cases(tag, n_cases))

    def add_set(
        self, saved_eval: SavedEval, split: EvalSplitName, n_cases: int
    ) -> SavedEval:
        """Give an eval another set, and return the eval with that set's cases."""
        eval = saved_eval.eval
        tag = f"{eval.name}_{split}".replace(" ", "_")
        eval.splits = {**eval.splits, split: EvalInputSplit(filter_id=f"tag::{tag}")}
        eval.save_to_file()
        return SavedEval(eval, saved_eval.judge, self.add_cases(tag, n_cases))

    def add_cases(self, tag: str, n_cases: int) -> list[EvalInput]:
        cases = []
        for i in range(n_cases):
            case = EvalInput(
                parent=self.task,
                data=SingleTurnEvalInputData(user_message=UserMessage(text=f"{i}")),
                tags=[tag],
            )
            case.save_to_file()
            cases.append(case)
        return cases

    def add_dataset_runs(self, tag: str, n_runs: int) -> list[TaskRun]:
        runs = []
        for i in range(n_runs):
            run = TaskRun(
                parent=self.task,
                input=f"{i}",
                output=TaskOutput(output="output"),
                tags=[tag],
            )
            run.save_to_file()
            runs.append(run)
        return runs

    def add_spec(self, eval: Eval, **spec_fields) -> Spec:
        spec = Spec(
            name=f"{eval.name} spec",
            definition="definition",
            properties=DesiredBehaviourProperties(
                spec_type=SpecType.desired_behaviour,
                core_requirement="requirement",
                desired_behaviour_description="behaviour",
            ),
            eval_id=eval.id,
            parent=self.task,
            **spec_fields,
        )
        spec.save_to_file()
        return spec


def add_judge(eval: Eval, judge_id: str) -> EvalConfig:
    judge = EvalConfig(
        id=judge_id,
        name="Judge",
        config_type=EvalConfigType.g_eval,
        properties={"eval_steps": ["step"]},
        parent=eval,
        model_name="gpt-4",
        model_provider="openai",
    )
    judge.save_to_file()
    return judge


@pytest.fixture
def saved(tmp_path, monkeypatch, agent_run_config_properties) -> SavedTask:
    project = Project(id="project1", name="Project", path=tmp_path / "project.kiln")
    project.save_to_file()
    task = Task(id="task1", name="Task", instruction="Respond", parent=project)
    task.save_to_file()
    saved = SavedTask(task)
    for run_config_id in saved.run_config_ids:
        TaskRunConfig(
            id=run_config_id,
            name=run_config_id,
            run_config_properties=agent_run_config_properties(),
            parent=task,
        ).save_to_file()
    monkeypatch.setattr(
        "kiln_server.project_api.project_from_id_core", lambda _: project
    )
    return saved


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    connect_custom_errors(app)
    connect_evals_api(app, app_origin="http://kiln.test")
    connect_compare_api(app)
    return TestClient(app)


def compare(
    client: TestClient, *run_config_ids: str, baseline: str | None = "base"
) -> list[dict]:
    params: dict = {"run_config_ids": run_config_ids or ("base", "new")}
    if baseline is not None:
        params["baseline_run_config_id"] = baseline
    response = client.get(COMPARISON_URL, params=params)
    assert response.status_code == 200, response.text
    assert response.json()["baseline_run_config_id"] == baseline
    return response.json()["rows"]


def test_has_a_row_for_each_score_of_an_eval(client, saved):
    quality = QUALITY.model_copy(update={"display_name": "How good"})
    saved_eval = saved.add_eval("Refunds", 2, [ACCURACY, quality])
    spec = saved.add_spec(saved_eval.eval, priority=Priority.p0, tags=["core", "money"])
    saved_eval.score(
        "base", [{"accuracy": 1, "quality": 2}, {"accuracy": 0, "quality": 4}]
    )
    saved_eval.score(
        "new", [{"accuracy": 1, "quality": 4}, {"accuracy": 1, "quality": 5}]
    )

    accuracy, rating = compare(client)

    shared = {
        "eval_id": "Refunds",
        "eval_name": "Refunds",
        "spec_id": spec.id,
        "eval_config_id": "Refunds_judge",
        "priority": 0,
        "tags": ["core", "money"],
        "dataset_size": 2,
        "direction": "higher_is_better",
    }
    assert accuracy.items() >= shared.items()
    assert rating.items() >= shared.items()
    assert (accuracy["score_key"], accuracy["score_name"], accuracy["score_type"]) == (
        "accuracy",
        "Accuracy",
        "pass_fail",
    )
    assert (rating["score_key"], rating["score_name"], rating["score_type"]) == (
        "quality",
        "How good",
        "five_star",
    )
    assert accuracy["cells"]["base"]["level"]["value"] == 0.5
    assert accuracy["cells"]["new"]["level"]["value"] == 1
    assert rating["cells"]["base"]["level"]["value"] == 3
    assert rating["cells"]["new"]["level"]["value"] == 4.5
    assert rating["changes"] == {
        "new": {
            "n_paired": 2,
            "n_better": 2,
            "n_worse": 0,
            "direction": "better",
            "significant": {"medium": False, "high": False},
            "size": 0.375,
        }
    }


def test_an_eval_without_a_spec_uses_its_own_priority_and_has_no_tags(client, saved):
    saved.add_eval("Tone", 1, priority=Priority.p2)
    (row,) = compare(client)
    assert (row["spec_id"], row["priority"], row["tags"]) == (None, 2, [])


@pytest.mark.parametrize(
    "n_flips, medium, high", [(3, False, False), (4, True, False), (5, True, True)]
)
@pytest.mark.parametrize("direction", ["better", "worse"])
def test_says_at_which_confidence_a_change_counts(
    client, saved, n_flips, medium, high, direction
):
    saved_eval = saved.add_eval("Refunds", 6)
    before, after = (0, 1) if direction == "better" else (1, 0)
    saved_eval.score("base", [before] * 6)
    saved_eval.score("new", [after] * n_flips + [before] * (6 - n_flips))

    (row,) = compare(client)

    change = row["changes"]["new"]
    assert change["direction"] == direction
    assert change["significant"] == {"medium": medium, "high": high}


def test_compares_each_candidate_with_the_chosen_baseline(client, saved):
    saved_eval = saved.add_eval("Refunds", 5)
    saved_eval.score("base", [0] * 5)
    saved_eval.score("new", [1] * 5)
    saved_eval.score("other", [0] * 5)

    (row,) = compare(client, "base", "new", "other", baseline="new")

    assert set(row["cells"]) == {"base", "new", "other"}
    assert {id: change["direction"] for id, change in row["changes"].items()} == {
        "base": "worse",
        "other": "worse",
    }


def test_a_critical_score_is_a_pass_rate(client, saved):
    critical = EvalOutputScore(name="Accuracy", type="pass_fail_critical")
    saved_eval = saved.add_eval("Safety", 4, [critical])
    saved_eval.score("base", [-1, 0, 1, 1])
    (row,) = compare(client)
    assert row["cells"]["base"]["level"]["value"] == 0.5

    scores = client.get(f"{TASK_URL}/run_configs/eval_scores").json()
    (result,) = scores["base"]["eval_results"]
    assert result["eval_config_result"]["results"]["accuracy"]["pass_rate"] == 0.5


def test_an_informational_score_has_levels_and_no_change(client, saved):
    length = QUALITY.model_copy(update={"direction": ScoreDirection.informational})
    saved_eval = saved.add_eval("Length", 5, [length])
    saved_eval.score("base", [{"quality": 1}] * 5)
    saved_eval.score("new", [{"quality": 5}] * 5)
    (row,) = compare(client)
    assert row["direction"] == "informational"
    assert row["cells"]["new"]["level"]["value"] == 5
    assert row["changes"] == {}


def with_target(score: EvalOutputScore, target: dict) -> EvalOutputScore:
    return score.model_copy(update={"target": target})


def verdicts(row: dict) -> dict[str, bool | None]:
    return {id: cell["under_target"] for id, cell in row["cells"].items()}


def test_says_which_run_configs_are_under_target(client, saved):
    pass_rate = {"type": "min_pass_rate", "value": 0.75}
    mean_score = {"type": "min_mean_score", "value": 4}
    critical = EvalOutputScore(name="Safety", type="pass_fail_critical")
    saved_eval = saved.add_eval(
        "Refunds",
        4,
        [
            with_target(ACCURACY, pass_rate),
            with_target(QUALITY, mean_score),
            with_target(critical, {"type": "min_pass_rate", "value": 0.5}),
        ],
    )
    # The base's Safety passes half the cases with a mean of 0, so it is at its target.
    for run_config_id, accuracy, quality, safety in (
        ("base", [1, 1, 0, 0], [5, 4, 4, 4], [1, 1, -1, -1]),
        ("new", [1, 1, 1, 0], [4, 4, 4, 3], [1, 0, 0, 0]),
    ):
        saved_eval.score(
            run_config_id,
            [
                {"accuracy": a, "quality": q, "safety": s}
                for a, q, s in zip(accuracy, quality, safety)
            ],
        )

    accuracy_row, quality_row, safety_row = compare(client)

    assert accuracy_row["target"] == pass_rate
    assert verdicts(accuracy_row) == {"base": True, "new": False}
    assert quality_row["target"] == mean_score
    assert verdicts(quality_row) == {"base": False, "new": True}
    assert verdicts(safety_row) == {"base": False, "new": True}


def test_only_a_complete_result_has_a_target_verdict(client, saved):
    must_pass = with_target(ACCURACY, {"type": "min_pass_rate", "value": 1})
    saved_eval = saved.add_eval("Refunds", 2, [must_pass])
    saved_eval.score("base", [0])
    saved_eval.score("new", [None, None])

    (row,) = compare(client, "base", "new", "other")

    assert row["target"] == {"type": "min_pass_rate", "value": 1}
    assert row["cells"]["base"]["level"]["value"] == 0
    assert row["cells"]["new"]["percent_complete"] == 1
    assert verdicts(row) == {"base": None, "new": None, "other": None}


def test_skipped_cases_dont_count_against_a_target(client, saved):
    must_pass = with_target(ACCURACY, {"type": "min_pass_rate", "value": 1})
    saved_eval = saved.add_eval("Refunds", 3, [must_pass])
    saved_eval.score("base", [1, None, None])
    saved_eval.score("new", [1, 0, None])
    (row,) = compare(client)
    assert verdicts(row) == {"base": False, "new": True}


@pytest.mark.parametrize(
    "stored_target", [None, {"type": "some_future_type", "value": 3, "extra": "x"}]
)
def test_a_score_without_a_target_it_can_read_has_no_target_verdict(
    client, saved, stored_target
):
    score = ACCURACY.model_copy(update={"target": stored_target})
    saved_eval = saved.add_eval("Refunds", 1, [score])
    saved_eval.score("base", [0])
    (row,) = compare(client)
    assert row["target"] is None
    assert row["cells"]["base"]["level"]["value"] == 0
    assert verdicts(row) == {"base": None, "new": None}


def test_has_no_changes_without_a_baseline(client, saved):
    saved_eval = saved.add_eval("Refunds", 5)
    saved_eval.score("base", [0] * 5)
    saved_eval.score("new", [1] * 5)
    (row,) = compare(client, baseline=None)
    assert row["cells"]["new"]["level"]["value"] == 1
    assert row["changes"] == {}


@pytest.mark.parametrize("incomplete", ["base", "new"])
def test_an_incomplete_side_keeps_its_level_and_has_no_change(
    client, saved, incomplete
):
    saved_eval = saved.add_eval("Refunds", 6)
    for run_config_id, value in (("base", 0), ("new", 1)):
        n_scored = 5 if run_config_id == incomplete else 6
        saved_eval.score(run_config_id, [value] * n_scored)
    (row,) = compare(client)
    cell = row["cells"][incomplete]
    assert cell["percent_complete"] == pytest.approx(5 / 6)
    assert cell["level"]["n"] == 5
    assert row["changes"] == {}


def test_skipped_cases_dont_stop_a_comparison(client, saved):
    saved_eval = saved.add_eval("Refunds", 6)
    saved_eval.score("base", [0] * 6)
    saved_eval.score("new", [1] * 5 + [None])
    (row,) = compare(client)
    assert row["cells"]["new"]["percent_complete"] == 1
    assert row["cells"]["new"]["n_excluded"] == 1
    assert row["changes"]["new"]["n_paired"] == 5


def test_repeated_runs_of_a_case_count_once(client, saved):
    saved_eval = saved.add_eval("Quality", 2, [QUALITY])
    saved_eval.score("base", [{"quality": 1}, {"quality": 3}])
    saved_eval.score("base", [{"quality": 3}, {"quality": 3}])
    saved_eval.score("new", [{"quality": 4}, {"quality": 3}])
    (row,) = compare(client)
    level = row["cells"]["base"]["level"]
    assert (level["value"], level["n"]) == (2.5, 2)
    change = row["changes"]["new"]
    assert (change["n_paired"], change["n_better"], change["size"]) == (2, 1, 0.25)


def test_an_eval_without_a_default_judge_doesnt_affect_others(client, saved):
    undecided = saved.add_eval("Undecided", 1)
    undecided.score("base", [1])
    add_judge(undecided.eval, "second_judge")
    saved.add_eval("Refunds", 1).score("base", [1])

    rows = {row["eval_id"]: row for row in compare(client)}

    assert rows["Undecided"]["eval_config_id"] is None
    assert rows["Undecided"]["dataset_size"] == 1
    empty = {
        "level": None,
        "percent_complete": 0,
        "n_excluded": 0,
        "under_target": None,
    }
    assert rows["Undecided"]["cells"] == {"base": empty, "new": empty}
    assert rows["Refunds"]["cells"]["base"]["level"]["value"] == 1


def test_evals_without_results_or_cases_still_have_rows(client, saved):
    saved.add_eval("Never run", 3)
    saved.add_eval("No cases", 0)
    rows = {row["eval_id"]: row for row in compare(client)}
    assert {id: row["dataset_size"] for id, row in rows.items()} == {
        "Never run": 3,
        "No cases": 0,
    }
    for row in rows.values():
        assert row["changes"] == {}
        for cell in row["cells"].values():
            assert (cell["level"], cell["percent_complete"]) == (None, 0)


def test_leaves_out_archived_evals(client, saved):
    saved.add_eval("Archived", 1, status="archived")
    archived_by_spec = saved.add_eval("Archived by spec", 1)
    saved.add_spec(archived_by_spec.eval, status=SpecStatus.archived)
    saved.add_eval("Active", 1)
    assert [row["eval_id"] for row in compare(client)] == ["Active"]


def test_reads_a_test_set_of_task_runs(client, saved):
    eval = Eval(
        id="legacy",
        name="Legacy",
        parent=saved.task,
        output_scores=[ACCURACY],
        splits={"test": TaskRunSplit(filter_id="tag::legacy")},
    )
    eval.save_to_file()
    judge = add_judge(eval, "legacy_judge")
    case = TaskRun(
        input="input",
        output=TaskOutput(output="output"),
        tags=["legacy"],
        parent=saved.task,
    )
    case.save_to_file()
    for run_config_id, value in (("base", 0), ("new", 1)):
        EvalRun(
            parent=judge,
            task_run_config_id=run_config_id,
            dataset_id=case.id,
            input="input",
            output="output",
            scores={"accuracy": value},
        ).save_to_file()
    (row,) = compare(client)
    assert row["dataset_size"] == 1
    assert row["changes"]["new"]["direction"] == "better"


def test_completeness_matches_eval_scores(client, saved):
    finished = saved.add_eval("Finished", 3)
    finished.score("base", [1, 0, 1])
    finished.score("new", [1, None, 1])
    partial = saved.add_eval("Partial", 3)
    partial.score("base", [1, None])
    partial.score("base", [0, 1])
    saved.add_eval("Never run", 2)
    saved.add_eval("No cases", 0)

    rows = compare(client)
    eval_scores = client.get(f"{TASK_URL}/run_configs/eval_scores").json()

    for run_config_id in ("base", "new"):
        assert {
            row["eval_id"]: (
                row["dataset_size"],
                row["cells"][run_config_id]["percent_complete"],
                row["cells"][run_config_id]["n_excluded"],
            )
            for row in rows
        } == {
            result["eval_id"]: (
                result["dataset_size"],
                result["eval_config_result"]["percent_complete"],
                result["eval_config_result"]["n_excluded"],
            )
            for result in eval_scores[run_config_id]["eval_results"]
        }


def test_reads_eval_runs_once_per_eval(client, saved):
    for name in ("Refunds", "Tone"):
        saved.add_eval(name, 1, [ACCURACY, QUALITY])
    with patch.object(
        EvalConfig, "runs", autospec=True, side_effect=EvalConfig.runs
    ) as runs:
        compare(client, "base", "new", "other")
    assert runs.call_count == 2


def add_scored_eval(
    saved: SavedTask, name: str, split_type: type[EvalInputSplit] | type[TaskRunSplit]
) -> None:
    """Save an eval that has three scored cases in each of its sets."""
    eval = Eval(
        id=name,
        name=name,
        parent=saved.task,
        output_scores=[ACCURACY],
        splits={
            split: split_type(filter_id=f"tag::{name}_{split}")
            for split in get_args(EvalSplitName)
        },
        current_config_id=f"{name}_judge",
    )
    eval.save_to_file()
    judge = add_judge(eval, f"{name}_judge")
    for split in get_args(EvalSplitName):
        tag = f"{name}_{split}"
        if split_type is EvalInputSplit:
            case_ids = [{"eval_input_id": case.id} for case in saved.add_cases(tag, 3)]
        else:
            case_ids = [
                {"dataset_id": case.id} for case in saved.add_dataset_runs(tag, 3)
            ]
        for i, case_id in enumerate(case_ids):
            for run_config_id, passed in (("base", i == 0), ("new", True)):
                EvalRun(
                    parent=judge,
                    task_run_config_id=run_config_id,
                    input="input",
                    output="output",
                    scores={"accuracy": float(passed)},
                    **case_id,
                ).save_to_file()


@pytest.mark.parametrize(
    "path",
    [
        "run_configs/eval_scores",
        "run_configs/comparison?run_config_ids=base&run_config_ids=new&baseline_run_config_id=base",
        "eval_results_summary",
        "run_configs/base/eval_detectability",
    ],
)
def test_a_request_for_every_eval_reads_each_item_store_once(
    client, saved, monkeypatch, path
):
    evals = {
        "Refunds": EvalInputSplit,
        "Tone": EvalInputSplit,
        "Dates": TaskRunSplit,
        "Length": TaskRunSplit,
    }
    for name, split_type in evals.items():
        add_scored_eval(saved, name, split_type)

    with (
        patch.object(Task, "runs", autospec=True, side_effect=Task.runs) as runs,
        patch.object(
            Task, "eval_inputs", autospec=True, side_effect=Task.eval_inputs
        ) as eval_inputs,
    ):
        response = client.get(f"{TASK_URL}/{path}")
    assert response.status_code == 200, response.text
    assert all(name in response.text for name in evals)
    assert (runs.call_count, eval_inputs.call_count) == (1, 1)

    monkeypatch.setattr(
        "app.desktop.studio_server.services.eval_measurement.resolve_split",
        lambda task, eval, split, items: resolve_split(task, eval, split),
    )
    assert response.json() == client.get(f"{TASK_URL}/{path}").json()


def test_the_response_has_no_case_content(client, saved):
    saved_eval = saved.add_eval("Refunds", 1)
    saved_eval.score("base", [1])
    response = client.get(COMPARISON_URL, params={"run_config_ids": "base"})
    assert "secret" not in response.text
    assert saved_eval.cases[0].id not in response.text


def test_refuses_a_caller_that_may_not_read_test_scores(client, saved):
    saved.add_eval("Refunds", 1).score("base", [1])
    client.app.dependency_overrides[eval_access] = lambda: EvalAccess(ROLES["chat"])
    response = client.get(COMPARISON_URL, params={"run_config_ids": "base"})
    assert response.status_code == 403
    assert "Refunds" not in response.text


def test_compares_a_fine_tune(client, saved, save_finetune_run_config, monkeypatch):
    project = saved.task.parent_project()
    monkeypatch.setattr(
        "kiln_ai.adapters.provider_tools.project_from_id", lambda _: project
    )
    fine_tune = save_finetune_run_config(project, saved.task)
    saved_eval = saved.add_eval("Refunds", 1)
    saved_eval.score("base", [0])
    saved_eval.score(fine_tune, [1])
    (row,) = compare(client, "base", fine_tune)
    assert row["changes"][fine_tune]["direction"] == "better"


def test_a_repeated_run_config_counts_once(client, saved):
    saved.add_eval("Refunds", 1)
    assert compare(client, "base", "new", "new") == compare(client, "base", "new")


def test_an_unknown_run_config_is_a_404(client, saved):
    response = client.get(
        COMPARISON_URL, params={"run_config_ids": ["base", "missing"]}
    )
    assert response.status_code == 404
    assert "missing" in response.json()["message"]


@pytest.mark.parametrize(
    "params, message",
    [
        ({}, "Run_config_ids"),
        ({"run_config_ids": ["base"] * 11}, "at most 10"),
        (
            {"run_config_ids": ["base"], "baseline_run_config_id": "new"},
            "must be one of run_config_ids",
        ),
    ],
)
def test_rejects_an_invalid_selection(client, saved, params, message):
    response = client.get(COMPARISON_URL, params=params)
    assert response.status_code == 422
    assert message in response.json()["message"]


def changed_cases_url(saved_eval: SavedEval, run_config_id: str = "new") -> str:
    return f"{judge_url(saved_eval)}/run_config/{run_config_id}/changed_cases"


def judge_url(saved_eval: SavedEval) -> str:
    return f"{TASK_URL}/evals/{saved_eval.eval.id}/eval_config/{saved_eval.judge.id}"


def count_changes(
    client: TestClient, saved_eval: SavedEval, score_key: str = "accuracy"
) -> dict[str, dict]:
    response = client.get(
        f"{changed_cases_url(saved_eval)}/counts",
        params={"baseline_run_config_id": "base", "score_key": score_key},
    )
    assert response.status_code == 200, response.text
    assert "secret" not in response.text
    counts = response.json()
    assert [row["split"] for row in counts] == ["train", "val", "test"]
    return {row.pop("split"): row for row in counts}


def list_changes(
    client: TestClient,
    saved_eval: SavedEval,
    split: EvalSplitName = "test",
    score_key: str = "accuracy",
) -> list[dict]:
    response = client.get(
        changed_cases_url(saved_eval),
        params={
            "baseline_run_config_id": "base",
            "score_key": score_key,
            "split": split,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


NOTHING_COUNTED = {
    "dataset_size": 0,
    "n_baseline": 0,
    "n_candidate": 0,
    "n_baseline_to_run": 0,
    "n_candidate_to_run": 0,
    "n_paired": 0,
    "n_better": 0,
    "n_worse": 0,
    "baseline": None,
    "candidate": None,
}


def test_counts_changed_cases_in_each_set(client, saved):
    test_set = saved.add_eval("Refunds", 2)
    train_set = saved.add_set(test_set, "train", 6)
    train_set.score("base", [0, 0, 1, 1, None])
    train_set.score("new", [1, 1, 0, 1, 1, 1])
    train_set.score("other", [0] * 6)
    test_set.score("base", [0, 0])
    val_set = saved.add_set(test_set, "val", 3)
    val_set.score("base", [None] * 3)
    val_set.score("new", [None] * 3)

    counts = count_changes(client, test_set)

    levels = {side: counts["train"].pop(side) for side in ("baseline", "candidate")}
    assert counts["train"] == {
        "dataset_size": 6,
        "n_baseline": 4,
        "n_candidate": 6,
        # The baseline skipped the fifth case and never ran the sixth.
        "n_baseline_to_run": 1,
        "n_candidate_to_run": 0,
        "n_paired": 4,
        "n_better": 2,
        "n_worse": 1,
    }
    # Over the four paired cases, not all six that the candidate ran.
    assert {side: (level["value"], level["n"]) for side, level in levels.items()} == {
        "baseline": (0.5, 4),
        "candidate": (0.75, 4),
    }
    assert counts["val"] == {**NOTHING_COUNTED, "dataset_size": 3}
    assert counts["test"] == {
        **NOTHING_COUNTED,
        "dataset_size": 2,
        "n_baseline": 2,
        "n_candidate_to_run": 2,
    }


def test_counts_are_zero_for_a_set_the_eval_doesnt_have(client, saved):
    counts = count_changes(client, saved.add_eval("Refunds", 0))
    assert counts == {split: NOTHING_COUNTED for split in ("train", "val", "test")}


def test_counts_match_the_comparison_on_the_test_set(client, saved):
    saved_eval = saved.add_eval("Refunds", 4, [ACCURACY, QUALITY])
    for run_config_id, values in {
        "base": [(0, 2), (1, 2), (1, 5), (0, 3)],
        "new": [(1, 4), (0, 1), (1, 4), (1, 3)],
    }.items():
        saved_eval.score(
            run_config_id, [{"accuracy": a, "quality": q} for a, q in values]
        )

    for row in compare(client):
        change, score_key = row["changes"]["new"], row["score_key"]
        counts = count_changes(client, saved_eval, score_key)["test"]
        listed = [
            case["direction"]
            for case in list_changes(client, saved_eval, score_key=score_key)
        ]
        for key in ("n_paired", "n_better", "n_worse"):
            assert counts[key] == change[key]
        assert listed.count("better") == change["n_better"]
        assert listed.count("worse") == change["n_worse"]
        assert counts["baseline"] == row["cells"]["base"]["level"]
        assert counts["candidate"] == row["cells"]["new"]["level"]


def test_lists_the_changed_cases_of_the_chosen_set(client, saved):
    test_set = saved.add_eval("Refunds", 1)
    train_set = saved.add_set(test_set, "train", 5)
    test_set.score("base", [0])
    test_set.score("new", [1])
    baseline_run = train_set.save_run("base", train_set.cases[0], 1)
    candidate_run = train_set.save_run("new", train_set.cases[0], 0)
    unchanged, only_baseline, skipped, better = train_set.cases[1:]
    for run_config_id, case, value in [
        ("base", unchanged, 1),
        ("new", unchanged, 1),
        ("base", only_baseline, 1),
        ("base", skipped, 1),
        ("new", skipped, None),
        ("base", better, 0),
        ("new", better, 1),
        ("other", better, 0),
    ]:
        train_set.save_run(run_config_id, case, value)

    first, second = list_changes(client, train_set, "train")

    assert (first["item_id"], first["direction"]) == (better.id, "better")
    assert second == {
        "item_source": "eval_input",
        "item_id": train_set.cases[0].id,
        "input": "0",
        "baseline_score": 1,
        "candidate_score": 0,
        "direction": "worse",
        "snippet": "secret output",
        "snippet_source": "output",
        "baseline_eval_run_id": baseline_run.id,
        "candidate_eval_run_id": candidate_run.id,
    }


def test_lists_better_cases_first_then_the_biggest_difference(client, saved):
    saved_eval = saved.add_eval("Quality", 5, [QUALITY])
    saved_eval.score("base", [{"quality": q} for q in (3, 5, 1, 4, 3)])
    saved_eval.score("new", [{"quality": q} for q in (4, 1, 5, 3, 3)])
    cases = list_changes(client, saved_eval, score_key="quality")
    assert [
        (case["direction"], case["baseline_score"], case["candidate_score"])
        for case in cases
    ] == [("better", 1, 5), ("better", 3, 4), ("worse", 5, 1), ("worse", 4, 3)]


def test_a_critical_failure_that_still_fails_isnt_a_changed_case(client, saved):
    critical = EvalOutputScore(name="Accuracy", type="pass_fail_critical")
    saved_eval = saved.add_eval("Safety", 3, [critical])
    saved_eval.score("base", [-1, 0, -1])
    saved_eval.score("new", [0, 1, 1])
    cases = list_changes(client, saved_eval)
    assert [case["baseline_score"] for case in cases] == [-1, 0]
    assert count_changes(client, saved_eval)["test"]["n_better"] == 2


@pytest.mark.parametrize(
    "baseline_ratings, candidate_ratings, averages, shown",
    [
        pytest.param([2, 2, 5], [5, 4, 1, 5, 3], (3, 3.6), (1, 3), id="other_average"),
        pytest.param([1, 1, 4], [5, 5, 3], (2, 13 / 3), (1, 2), id="each_other"),
        pytest.param([4, 1, 1], [3, 5, 5], (2, 13 / 3), (2, 2), id="latest_agree"),
        pytest.param([5, 5, 2], [1, 1, 3], (4, 5 / 3), (1, 2), id="worse"),
    ],
)
def test_repeated_runs_show_the_latest_pair_that_agrees(
    client, saved, baseline_ratings, candidate_ratings, averages, shown
):
    saved_eval = saved.add_eval("Quality", 1, [QUALITY])
    (case,) = saved_eval.cases
    start = datetime(2026, 1, 1)

    def save_runs(run_config_id: str, ratings: list[int]) -> list[str | None]:
        return [
            saved_eval.save_run(
                run_config_id,
                case,
                {"quality": rating},
                created_at=start + timedelta(days=day),
            ).id
            for day, rating in enumerate(ratings)
        ]

    baseline_ids = save_runs("base", baseline_ratings)
    candidate_ids = save_runs("new", candidate_ratings)

    (changed,) = list_changes(client, saved_eval, score_key="quality")

    assert (changed["baseline_score"], changed["candidate_score"]) == averages
    assert (
        baseline_ids.index(changed["baseline_eval_run_id"]),
        candidate_ids.index(changed["candidate_eval_run_id"]),
    ) == shown


def test_snippets_are_the_candidates_judge_reasoning(client, saved):
    saved_eval = saved.add_eval("Refunds", 4)
    reasonings = [
        {"reasoning": "It refunded.", "chain_of_thought": "Step 1"},
        {"reasoning": "", "chain_of_thought": "Step 2"},
        {"chain_of_thought": "x" * (PREVIEW_LENGTH + 1)},
        None,
    ]
    for case, reasoning in zip(saved_eval.cases, reasonings):
        saved_eval.save_run(
            "base", case, 0, intermediate_outputs={"reasoning": "Baseline"}
        )
        saved_eval.save_run("new", case, 1, intermediate_outputs=reasoning)

    with patch.object(TaskRun, "from_ids_and_parent_path") as load_traces:
        cases = list_changes(client, saved_eval)

    load_traces.assert_not_called()
    snippets = {
        case["item_id"]: (case["snippet"], case["snippet_source"]) for case in cases
    }
    assert [snippets[case.id] for case in saved_eval.cases] == [
        ("It refunded.", "judge_reasoning"),
        ("Step 2", "judge_reasoning"),
        ("x" * PREVIEW_LENGTH + "…", "judge_reasoning"),
        (None, None),
    ]


def test_snippets_are_outputs_when_no_case_has_reasoning(client, saved):
    saved_eval = saved.add_eval("Refunds", 3)
    saved_eval.score("base", [0] * 3)
    inline, pointer, deleted = saved_eval.cases
    task_run = saved_eval.save_task_run(pointer, "pointer output")
    saved_eval.save_run("new", inline, 1, output="inline output")
    saved_eval.save_run("new", pointer, 1, scored_run_id=task_run.id)
    saved_eval.save_run("new", deleted, 1, scored_run_id="deleted")

    snippets = {
        case["item_id"]: (case["snippet"], case["snippet_source"])
        for case in list_changes(client, saved_eval)
    }

    assert snippets == {
        inline.id: ("inline output", "output"),
        pointer.id: ("pointer output", "output"),
        deleted.id: (None, None),
    }


def test_a_case_without_an_input_shows_the_candidates_first_user_message(client, saved):
    saved_eval = saved.add_eval("Support", 0)
    case = EvalInput(
        parent=saved.task,
        data=MultiTurnSyntheticEvalInputData(
            synthetic_user_info=SyntheticUserInfo(persona="p", goal="g")
        ),
        tags=["Support"],
    )
    case.save_to_file()
    task_run = saved_eval.save_task_run(
        case,
        "Bye",
        trace=[
            {"role": "system", "content": "Be kind"},
            {"role": "user", "content": "Where is my order?"},
            {"role": "assistant", "content": "On its way"},
            {"role": "user", "content": "Thanks"},
            {"role": "assistant", "content": "Bye"},
        ],
    )
    reasoning = {"intermediate_outputs": {"reasoning": "Polite"}}
    saved_eval.save_run("base", case, 0)
    saved_eval.save_run("new", case, 1, scored_run_id=task_run.id, **reasoning)

    (changed,) = list_changes(client, saved_eval)

    assert (changed["input"], changed["snippet"]) == ("Where is my order?", "Polite")


def test_lists_changed_cases_in_a_set_of_task_runs(client, saved):
    saved_eval = saved.add_eval("Legacy", 0)
    eval = saved_eval.eval
    eval.splits = {**eval.splits, "val": TaskRunSplit(filter_id="tag::legacy")}
    eval.save_to_file()
    case = TaskRun(
        input="x" * (PREVIEW_LENGTH + 1),
        output=TaskOutput(output="output"),
        tags=["legacy"],
        parent=saved.task,
    )
    case.save_to_file()
    for run_config_id, value in (("base", 1), ("new", 0)):
        EvalRun(
            parent=saved_eval.judge,
            task_run_config_id=run_config_id,
            dataset_id=case.id,
            input="input",
            output="output",
            scores={"accuracy": value},
        ).save_to_file()

    assert count_changes(client, saved_eval)["val"]["n_worse"] == 1
    (changed,) = list_changes(client, saved_eval, "val")
    assert (changed["item_source"], changed["item_id"]) == ("task_run", case.id)
    assert changed["input"] == "x" * PREVIEW_LENGTH + "…"


@pytest.mark.parametrize("endpoint", ["changed_cases", "changed_cases/counts"])
@pytest.mark.parametrize(
    "eval_id, judge_id, run_config_id, params, status, message",
    [
        ("missing", "Refunds_judge", "new", {}, 404, "Eval not found"),
        ("Refunds", "missing", "new", {}, 404, "Eval config not found"),
        ("Refunds", "Refunds_judge", "missing", {}, 404, "run config not found"),
        (
            "Refunds",
            "Refunds_judge",
            "new",
            {"baseline_run_config_id": "missing"},
            404,
            "run config not found",
        ),
        (
            "Refunds",
            "Refunds_judge",
            "new",
            {"score_key": "missing"},
            422,
            "can improve: accuracy",
        ),
        (
            "Refunds",
            "Refunds_judge",
            "new",
            {"score_key": "length"},
            422,
            "can improve: accuracy",
        ),
    ],
)
def test_changed_cases_reject_an_invalid_selection(
    client, saved, endpoint, eval_id, judge_id, run_config_id, params, status, message
):
    length = EvalOutputScore(
        name="Length", type="five_star", direction=ScoreDirection.informational
    )
    saved.add_eval("Refunds", 1, [ACCURACY, length])
    response = client.get(
        f"{TASK_URL}/evals/{eval_id}/eval_config/{judge_id}/run_config/{run_config_id}/{endpoint}",
        params={
            "baseline_run_config_id": "base",
            "score_key": "accuracy",
            "split": "test",
            **params,
        },
    )
    assert response.status_code == status
    assert message in response.json()["message"]


def test_listing_cases_of_a_set_the_eval_doesnt_have_is_a_422(client, saved):
    saved_eval = saved.add_eval("Refunds", 1)
    response = client.get(
        changed_cases_url(saved_eval),
        params={
            "baseline_run_config_id": "base",
            "score_key": "accuracy",
            "split": "val",
        },
    )
    assert response.status_code == 422
    assert "has no 'val' split" in response.json()["message"]


def test_gets_an_eval_run_with_its_trace(client, saved):
    saved_eval = saved.add_eval("Refunds", 3)
    inline, pointer, deleted = saved_eval.cases
    trace = [
        {"role": "user", "content": "Refund me"},
        {"role": "assistant", "content": "Done"},
    ]
    task_run = saved_eval.save_task_run(pointer, "Done", trace=trace)
    reasoning = {"reasoning": "It refunded."}

    def result(case: EvalInput, **fields) -> dict:
        eval_run = saved_eval.save_run(
            "new", case, 1, intermediate_outputs=reasoning, **fields
        )
        response = client.get(f"{judge_url(saved_eval)}/eval_run/{eval_run.id}/result")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["eval_run"]["id"] == eval_run.id
        assert body["eval_run"]["scores"] == {"accuracy": 1}
        assert body["eval_run"]["intermediate_outputs"] == reasoning
        return body

    from_pointer = result(pointer, scored_run_id=task_run.id)
    assert (from_pointer["input"], from_pointer["output"]) == ("input sent", "Done")
    assert json.loads(from_pointer["task_run_trace"]) == trace

    from_inline = result(inline, input="inline input", output="inline output")
    assert (from_inline["input"], from_inline["output"]) == (
        "inline input",
        "inline output",
    )

    from_deleted = result(deleted, scored_run_id="deleted")
    assert from_deleted["input"] == "2"
    assert (from_deleted["output"], from_deleted["task_run_trace"]) == (None, None)


def test_an_unknown_eval_run_is_a_404(client, saved):
    saved_eval = saved.add_eval("Refunds", 1)
    response = client.get(f"{judge_url(saved_eval)}/eval_run/missing/result")
    assert response.status_code == 404
    assert "Eval run not found" in response.json()["message"]


def test_score_types_and_directions_are_closed_sets_in_the_schema(client):
    row = client.app.openapi()["components"]["schemas"]["ComparisonRow"]["properties"]
    assert row["score_type"]["$ref"].endswith("/TaskOutputRatingType")
    assert row["direction"]["$ref"].endswith("/ScoreDirection")


def test_drill_down_refuses_a_caller_that_may_not_read_the_test_set(client, saved):
    saved_eval = saved.add_eval("Refunds", 1)
    eval_run = saved_eval.save_run("new", saved_eval.cases[0], 1)
    client.app.dependency_overrides[eval_access] = lambda: EvalAccess(ROLES["chat"])
    params = {"baseline_run_config_id": "base", "score_key": "accuracy"}
    for path in (
        f"{changed_cases_url(saved_eval)}/counts",
        f"{changed_cases_url(saved_eval)}?split=test",
        f"{judge_url(saved_eval)}/eval_run/{eval_run.id}/result",
    ):
        response = client.get(httpx.URL(path).copy_merge_params(params))
        assert response.status_code == 403, path
        assert "secret" not in response.text


def test_a_case_that_is_also_in_a_withheld_set_isnt_listed(client, saved):
    test_set = saved.add_eval("Refunds", 1)
    train_set = saved.add_set(test_set, "train", 2)
    shared, train_only = train_set.cases
    shared.tags = [*shared.tags, *test_set.cases[0].tags]
    shared.save_to_file()
    train_set.score("base", [0, 0])
    train_set.score("new", [1, 1])
    assert len(list_changes(client, train_set, "train")) == 2

    client.app.dependency_overrides[eval_access] = lambda: EvalAccess(ROLES["chat"])
    (listed,) = list_changes(client, train_set, "train")
    assert listed["item_id"] == train_only.id

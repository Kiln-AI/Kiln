from dataclasses import dataclass, field
from unittest.mock import patch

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
    ScoreDirection,
    SingleTurnEvalInputData,
    TaskRunSplit,
    UserMessage,
)
from kiln_ai.datamodel.spec import Spec, SpecStatus
from kiln_ai.datamodel.spec_properties import DesiredBehaviourProperties, SpecType
from kiln_ai.datamodel.task import TaskRunConfig
from kiln_server.access import ROLES
from kiln_server.access.eval_access import EvalAccess, eval_access
from kiln_server.custom_errors import connect_custom_errors

from app.desktop.studio_server.compare_api import connect_compare_api
from app.desktop.studio_server.eval_api import connect_evals_api

TASK_URL = "/api/projects/project1/tasks/task1"
COMPARISON_URL = f"{TASK_URL}/run_configs/comparison"

ACCURACY = EvalOutputScore(name="Accuracy", type="pass_fail")
QUALITY = EvalOutputScore(name="Quality", type="five_star")


@dataclass
class SavedEval:
    """An eval on disk with one judge, and the cases in its test set."""

    eval: Eval
    judge: EvalConfig
    cases: list[EvalInput]

    def score(
        self, run_config_id: str, values: list[dict[str, float] | float | None]
    ) -> None:
        """Save a run for each case in order. A number scores Accuracy, None skips."""
        for case, value in zip(self.cases, values):
            scores = {"accuracy": value} if isinstance(value, int | float) else value
            EvalRun(
                parent=self.judge,
                task_run_config_id=run_config_id,
                eval_input_id=case.id,
                input="secret input",
                output="secret output",
                scores=scores or {},
                skipped_reason=None if scores else "missing_reference_key",
            ).save_to_file()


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
        cases = []
        for i in range(n_cases):
            case = EvalInput(
                parent=self.task,
                data=SingleTurnEvalInputData(user_message=UserMessage(text=f"{i}")),
                tags=[tag],
            )
            case.save_to_file()
            cases.append(case)
        return SavedEval(eval, add_judge(eval, f"{name}_judge"), cases)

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


def test_an_informational_score_has_levels_and_no_change(client, saved):
    length = QUALITY.model_copy(update={"direction": ScoreDirection.informational})
    saved_eval = saved.add_eval("Length", 5, [length])
    saved_eval.score("base", [{"quality": 1}] * 5)
    saved_eval.score("new", [{"quality": 5}] * 5)
    (row,) = compare(client)
    assert row["direction"] == "informational"
    assert row["cells"]["new"]["level"]["value"] == 5
    assert row["changes"] == {}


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
    empty = {"level": None, "percent_complete": 0, "n_excluded": 0}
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

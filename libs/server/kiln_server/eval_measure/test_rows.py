from kiln_ai.datamodel.eval import (
    EvalInput,
    EvalRun,
    SingleTurnEvalInputData,
    UserMessage,
)
from kiln_ai.datamodel.eval_splits import ItemKey, ResolvedSplit

from kiln_server.eval_measure import (
    ItemScores,
    fold_replicates,
    paired_values,
    score_values,
    stored_rows,
)


def test_fold_replicates_preserves_missing_scores_and_distinct_items():
    records = [
        (("task_run", "same"), {"a": None, "b": 2.0, "c": None}),
        (("task_run", "same"), {"a": 4.0, "b": 4.0}),
        (("eval_input", "same"), {"b": 1.0}),
    ]
    rows = fold_replicates(records)
    assert rows == {
        ("task_run", "same"): ItemScores({"a": 4.0, "b": 3.0, "c": None}, 2),
        ("eval_input", "same"): ItemScores({"b": 1.0}, 1),
    }
    assert score_values(rows, "a") == [4.0]
    assert score_values(rows, "c") == []


def test_stored_rows_filters_on_source_config_and_skip():
    item = EvalInput(
        id="shared", data=SingleTurnEvalInputData(user_message=UserMessage(text="hi"))
    )
    split = ResolvedSplit("train", "eval_input", [item], "eval")
    run = EvalRun(
        task_run_config_id="baseline",
        eval_input_id="shared",
        scored_run_id="trace",
        scores={"score": 1},
    )
    assert stored_rows(
        [
            run,
            run.model_copy(update={"scores": {"score": 0}}),
            run.model_copy(update={"task_run_config_id": "other"}),
            run.model_copy(update={"skipped_reason": "extraction_failed"}),
            run.model_copy(update={"eval_input_id": None, "dataset_id": "shared"}),
            run.model_copy(update={"eval_input_id": "other"}),
        ],
        "baseline",
        split,
    ) == {("eval_input", "shared"): ItemScores({"score": 0.5}, 2)}


def test_paired_values_keeps_items_scored_on_both_sides():
    def rows(**scores: float | None) -> dict[ItemKey, ItemScores]:
        return {
            ("eval_input", item): ItemScores({"a": score}, 1)
            for item, score in scores.items()
        }

    baseline = rows(third=3.0, first=1.0, second=2.0, unscored=None, only_baseline=9.0)
    candidate = rows(first=4.0, second=None, third=5.0, unscored=1.0, only_candidate=9)

    assert paired_values(baseline, candidate, "a") == ([1.0, 3.0], [4.0, 5.0])
    assert paired_values(baseline, candidate, "other") == ([], [])

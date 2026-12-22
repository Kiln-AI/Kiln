import pytest
from kiln_ai.datamodel.datamodel_enums import TaskOutputRatingType
from kiln_ai.datamodel.eval import Eval, EvalOutputScore, ScoreDirection

from kiln_server.eval_measure import ScoreSpec, comparable_scores, score_spec


@pytest.mark.parametrize("only_informational", [False, True])
def test_comparable_scores_uses_storage_keys_in_definition_order(only_informational):
    scores = [
        EvalOutputScore(
            name="Notes",
            type=TaskOutputRatingType.five_star,
            direction=ScoreDirection.informational,
        ),
    ]
    if not only_informational:
        scores.extend(
            [
                EvalOutputScore(
                    name="Task Quality",
                    type=TaskOutputRatingType.five_star,
                    display_name="Rating",
                ),
                EvalOutputScore(name="Accuracy", type=TaskOutputRatingType.pass_fail),
            ]
        )
    eval = Eval(name="Quality", output_scores=scores, eval_set_filter_id="tag::test")
    expected = (
        []
        if only_informational
        else [
            ScoreSpec("task_quality", "five_star", "higher_is_better"),
            ScoreSpec("accuracy", "pass_fail", "higher_is_better"),
        ]
    )
    assert comparable_scores(eval) == expected


def test_score_spec_keeps_the_informational_direction():
    score = EvalOutputScore(
        name="Task Length",
        type=TaskOutputRatingType.five_star,
        direction=ScoreDirection.informational,
    )
    assert score_spec(score) == ScoreSpec("task_length", "five_star", "informational")

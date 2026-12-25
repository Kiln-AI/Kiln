import json
import math
from pathlib import Path

import pytest

from kiln_ai.datamodel.datamodel_enums import ScoreDirection, TaskOutputRatingType
from kiln_ai.datamodel.eval import EvalOutputScore
from kiln_ai.datamodel.score_target import (
    TARGET_TYPE_FOR_SCORE_TYPE,
    MinMeanScoreTarget,
    MinPassRateTarget,
    UnknownScoreTargetTypeError,
    parse_score_target,
    validate_target_for_score,
)

# The web app reads stored targets too, and its tests read the same cases.
SHARED_CASES = json.loads(
    (Path(__file__).parent / "score_target_cases.json").read_text(encoding="utf-8")
)

VALID_TARGETS = [
    MinPassRateTarget(type="min_pass_rate", value=0.9),
    MinMeanScoreTarget(type="min_mean_score", value=4.0),
]


@pytest.mark.parametrize("case", SHARED_CASES, ids=json.dumps)
def test_known_target_shared_cases(case):
    score = EvalOutputScore(
        name="Quality",
        type=case["score_type"],
        direction=case["direction"],
        target=case["target"],
    )
    assert score.known_target() == (case["target"] if case["readable"] else None)
    assert score.target == case["target"]


@pytest.mark.parametrize(
    "target_type, valid_values, invalid_values",
    [
        ("min_pass_rate", [0.0001, 0.999, 1], [0, -0.1, 1.0001, math.inf, math.nan]),
        ("min_mean_score", [1.0001, 3.96, 5], [1, 0, 5.0001, math.inf, math.nan]),
    ],
)
def test_parse_score_target_range(target_type, valid_values, invalid_values):
    for value in valid_values:
        parsed = parse_score_target({"type": target_type, "value": value})
        assert parsed == {"type": target_type, "value": value}
        assert isinstance(parsed["value"], float)
    for value in invalid_values:
        with pytest.raises(ValueError, match="must be above"):
            parse_score_target({"type": target_type, "value": value})


@pytest.mark.parametrize(
    "raw, expected_message",
    [
        ({"type": "min_pass_rate"}, "nothing else"),
        ({"type": "min_pass_rate", "value": 0.9, "extra": 1}, "nothing else"),
        ({"type": "min_pass_rate", "value": True}, "must be a number"),
        ({"type": "min_pass_rate", "value": "0.9"}, "must be a number"),
        ({"type": "min_pass_rate", "value": None}, "must be a number"),
        (None, "must be an object"),
        (0.9, "must be an object"),
        (["min_pass_rate", 0.9], "must be an object"),
    ],
)
def test_parse_score_target_malformed(raw, expected_message):
    with pytest.raises(ValueError, match=expected_message) as exc_info:
        parse_score_target(raw)
    assert not isinstance(exc_info.value, UnknownScoreTargetTypeError)


@pytest.mark.parametrize(
    "raw",
    [
        {"type": "some_future_type", "value": 3, "extra": "x"},
        {"type": ["min_pass_rate"], "value": 0.9},
        {"value": 0.9},
        {},
    ],
)
def test_parse_score_target_unknown_type(raw):
    with pytest.raises(UnknownScoreTargetTypeError):
        parse_score_target(raw)


@pytest.mark.parametrize("target", VALID_TARGETS, ids=lambda target: target["type"])
@pytest.mark.parametrize("score_type", list(TaskOutputRatingType))
def test_validate_target_for_score_type(score_type, target):
    if TARGET_TYPE_FOR_SCORE_TYPE.get(score_type) == target["type"]:
        validate_target_for_score(target, score_type, ScoreDirection.higher_is_better)
    else:
        with pytest.raises(ValueError, match=f"'{score_type.value}' score"):
            validate_target_for_score(
                target, score_type, ScoreDirection.higher_is_better
            )


def test_target_types_by_score_type():
    assert TARGET_TYPE_FOR_SCORE_TYPE == {
        TaskOutputRatingType.pass_fail: "min_pass_rate",
        TaskOutputRatingType.pass_fail_critical: "min_pass_rate",
        TaskOutputRatingType.five_star: "min_mean_score",
    }


@pytest.mark.parametrize(
    "direction", [ScoreDirection.informational, ScoreDirection.lower_is_better]
)
def test_validate_target_requires_higher_is_better(direction):
    with pytest.raises(ValueError, match="higher is better"):
        validate_target_for_score(
            VALID_TARGETS[0], TaskOutputRatingType.pass_fail, direction
        )

"""Targets for eval scores: the lowest value of a score that counts as good enough.

A target's type names the measure it is on, and the meaning of a type never changes: a
new meaning is a new type. Project files are shared between app versions, so changing a
type would change targets that are already set.
"""

from typing import Any, Literal

from typing_extensions import TypedDict

from kiln_ai.datamodel.datamodel_enums import ScoreDirection, TaskOutputRatingType


class MinPassRateTarget(TypedDict, total=True):
    """The score's pass rate should be at least 'value': above 0, up to 1."""

    type: Literal["min_pass_rate"]
    value: float


class MinMeanScoreTarget(TypedDict, total=True):
    """The score's mean should be at least 'value': above 1, up to 5."""

    type: Literal["min_mean_score"]
    value: float


ScoreTarget = MinPassRateTarget | MinMeanScoreTarget
ScoreTargetType = Literal["min_pass_rate", "min_mean_score"]

# A target is on the statistic Kiln reports for the score: the pass rate for the pass/fail
# types, the mean for five_star. Evals reject custom scores, so custom has no entry.
TARGET_TYPE_FOR_SCORE_TYPE: dict[TaskOutputRatingType, ScoreTargetType] = {
    TaskOutputRatingType.pass_fail: "min_pass_rate",
    TaskOutputRatingType.pass_fail_critical: "min_pass_rate",
    TaskOutputRatingType.five_star: "min_mean_score",
}


class UnknownScoreTargetTypeError(ValueError):
    """The target's type is missing, or is not one this version of Kiln knows."""


def parse_score_target(raw: Any) -> ScoreTarget:
    """Read an object as a target.

    Raises UnknownScoreTargetTypeError for a type this version does not know, and
    ValueError for anything else that is not exactly a type and a value in its range.
    """
    if not isinstance(raw, dict):
        raise ValueError(
            f"A target must be an object with a 'type' and a 'value'. Got: {raw!r}"
        )
    target_type = raw.get("type")
    match target_type:
        case "min_pass_rate":
            return MinPassRateTarget(
                type="min_pass_rate", value=_target_value(raw, above=0, up_to=1)
            )
        case "min_mean_score":
            return MinMeanScoreTarget(
                type="min_mean_score", value=_target_value(raw, above=1, up_to=5)
            )
        case _:
            raise UnknownScoreTargetTypeError(f"Unknown target type: {target_type!r}")


def _target_value(raw: dict[Any, Any], above: float, up_to: float) -> float:
    if set(raw) != {"type", "value"}:
        raise ValueError(
            f"A '{raw['type']}' target must have a 'type' and a 'value' and nothing else. Got: {raw!r}"
        )
    value = raw["value"]
    # bool is an int in Python, so True would otherwise read as 1.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            f"The value of a '{raw['type']}' target must be a number. Got: {value!r}"
        )
    if not above < value <= up_to:
        raise ValueError(
            f"The value of a '{raw['type']}' target must be above {above}, up to {up_to}. Got: {value!r}"
        )
    return float(value)


def validate_target_for_score(
    target: ScoreTarget,
    score_type: TaskOutputRatingType,
    direction: ScoreDirection,
) -> None:
    """Raise ValueError if a score of this type and direction cannot have the target."""
    if direction != ScoreDirection.higher_is_better:
        raise ValueError(
            f"Only a score where higher is better can have a target. This score is '{direction.value}'."
        )
    expected_type = TARGET_TYPE_FOR_SCORE_TYPE.get(score_type)
    if expected_type is None:
        raise ValueError(f"A '{score_type.value}' score cannot have a target.")
    if target["type"] != expected_type:
        raise ValueError(
            f"A '{score_type.value}' score takes a '{expected_type}' target, not '{target['type']}'."
        )

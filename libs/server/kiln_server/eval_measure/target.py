"""Whether a run config's score is good enough, by the target set on that score."""

from math import ceil

from kiln_ai.datamodel.score_target import ScoreTarget

from kiln_server.eval_measure.change import ScoreLevel
from kiln_server.statistics_lib import SCORE_EPSILON


def under_target(level: ScoreLevel, target: ScoreTarget) -> bool:
    """Whether a score is below its target.

    A plain comparison, not a statistical test: it says nothing about how likely the
    score is to stay on that side of the target.
    """
    return level.value < target["value"] - SCORE_EPSILON


def required_passes(target_value: float, n_cases: int) -> int:
    """How many of n_cases must pass to meet a min_pass_rate target."""
    # A product such as 0.55 * 100 can land just above the whole number it stands for,
    # and would round up to one case too many.
    return ceil(target_value * n_cases - SCORE_EPSILON)

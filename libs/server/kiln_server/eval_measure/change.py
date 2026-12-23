"""Whether a score changed between two run configs, and how a score reads on its own.

The tests and confidence levels behind "changed" are chosen here and nowhere else.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import sqrt
from statistics import fmean, stdev
from typing import Literal

from kiln_ai.datamodel.eval import ScoreDirection

from kiln_server.eval_measure.scores import (
    BINARY_SCORE_TYPES,
    RATING_SCORE_TYPES,
    ScoreSpec,
)
from kiln_server.statistics_lib import (
    SCORE_EPSILON,
    mcnemar_midp_p,
    signed_rank_balance,
    signed_rank_midp_p,
    wilson_ci,
)

ConfidenceLevel = Literal["medium", "high"]
CONFIDENCE: dict[ConfidenceLevel, float] = {"medium": 0.90, "high": 0.95}
ChangeDirection = Literal["better", "worse", "same"]

PASS_THRESHOLD = 0.5
RATING_MIN, RATING_MAX = 1.0, 5.0
LEVEL_RANGE_Z = 1.96


@dataclass(frozen=True)
class ScoreChange:
    """A candidate's change from the baseline, over the cases both have a score for.

    direction covers any difference in the paired average, however small. significant
    says at which confidence levels the difference passes the paired test. size is the
    difference as a share of the score's range, without a sign.
    """

    n_paired: int
    n_better: int
    n_worse: int
    direction: ChangeDirection
    significant: dict[ConfidenceLevel, bool]
    size: float


@dataclass(frozen=True)
class ScoreLevel:
    """One run config's score: a pass rate from 0 to 1, or a mean rating.

    low and high are the likely range of the score at 95%. They are None for a rating
    with one case, which has no spread to estimate a range from.
    """

    value: float
    low: float | None
    high: float | None
    n: int


def score_change(
    spec: ScoreSpec, baseline: Sequence[float], candidate: Sequence[float]
) -> ScoreChange | None:
    """Compare matched cases: baseline[i] and candidate[i] score the same case.

    Returns None when there is nothing to call better or worse: no cases, or an
    informational score.
    """
    if len(baseline) != len(candidate):
        raise ValueError("Paired scores must have equal lengths.")
    _require_supported(spec)
    if not baseline or spec.direction == ScoreDirection.informational.value:
        return None

    improvements = _improvements(spec, baseline, candidate)
    n_better = sum(change > SCORE_EPSILON for change in improvements)
    n_worse = sum(change < -SCORE_EPSILON for change in improvements)
    mean_improvement = fmean(improvements)
    direction = _direction(mean_improvement)

    if spec.type in BINARY_SCORE_TYPES:
        p = mcnemar_midp_p(n_worse, n_better)
        tested_direction = direction
        score_range = 1.0
    else:
        p = signed_rank_midp_p(improvements)
        # Many small rises can outrank a few large falls that pull the mean down. That
        # is evidence of a rise, so it mustn't make the fall significant.
        tested_direction = _direction(signed_rank_balance(improvements))
        score_range = RATING_MAX - RATING_MIN
    return ScoreChange(
        n_paired=len(improvements),
        n_better=n_better,
        n_worse=n_worse,
        direction=direction,
        significant={
            level: tested_direction == direction and p < 1 - confidence
            for level, confidence in CONFIDENCE.items()
        },
        size=abs(mean_improvement) / score_range,
    )


def case_direction(
    spec: ScoreSpec, baseline: float, candidate: float
) -> ChangeDirection:
    """How one case moved, by the same comparison score_change counts cases with.

    An informational score has no better or worse, so it is always "same".
    """
    _require_supported(spec)
    if spec.direction == ScoreDirection.informational.value:
        return "same"
    (improvement,) = _improvements(spec, [baseline], [candidate])
    return _direction(improvement)


def score_level(spec: ScoreSpec, values: Sequence[float]) -> ScoreLevel | None:
    """Summarize one run config's scores, one value per case. None without any."""
    _require_supported(spec)
    n = len(values)
    if n == 0:
        return None
    if spec.type in BINARY_SCORE_TYPES:
        low, high = wilson_ci(_n_passed(values), n, LEVEL_RANGE_Z)
        return ScoreLevel(value=pass_rate(values), low=low, high=high, n=n)
    mean = fmean(values)
    if n == 1:
        return ScoreLevel(value=mean, low=None, high=None, n=n)
    margin = LEVEL_RANGE_Z * stdev(values) / sqrt(n)
    return ScoreLevel(
        value=mean,
        low=max(RATING_MIN, mean - margin),
        high=min(RATING_MAX, mean + margin),
        n=n,
    )


def pass_rate(values: Sequence[float]) -> float:
    """The share of pass/fail or pass/fail/critical scores that passed, from 0 to 1."""
    return _n_passed(values) / len(values)


def _require_supported(spec: ScoreSpec) -> None:
    if spec.type not in BINARY_SCORE_TYPES and spec.type not in RATING_SCORE_TYPES:
        raise ValueError(f"Score {spec.key!r} has unsupported type {spec.type!r}.")


def _passed(value: float) -> bool:
    return value >= PASS_THRESHOLD


def _n_passed(values: Sequence[float]) -> int:
    return sum(_passed(value) for value in values)


def _improvements(
    spec: ScoreSpec, baseline: Sequence[float], candidate: Sequence[float]
) -> list[float]:
    """How much better the candidate did on each case. Pass/fail cases give -1, 0 or 1."""
    if spec.type in BINARY_SCORE_TYPES:
        baseline = [float(_passed(value)) for value in baseline]
        candidate = [float(_passed(value)) for value in candidate]
    sign = -1 if spec.direction == ScoreDirection.lower_is_better.value else 1
    return [sign * (b - a) for a, b in zip(baseline, candidate, strict=True)]


def _direction(improvement: float) -> ChangeDirection:
    if abs(improvement) <= SCORE_EPSILON:
        return "same"
    return "better" if improvement > 0 else "worse"

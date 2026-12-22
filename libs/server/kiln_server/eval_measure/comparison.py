from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from kiln_ai.datamodel.eval_splits import ItemKey

from kiln_server.eval_measure.detectability import score_room
from kiln_server.eval_measure.rows import ItemScores
from kiln_server.eval_measure.scores import (
    BINARY_SCORE_TYPES,
    RATING_SCORE_TYPES,
    ScoreSpec,
)
from kiln_server.statistics_lib import (
    SCORE_EPSILON,
    mcnemar_exact_p,
    paired_bootstrap_diff_ci,
    paired_proportion_diff_ci,
    wilcoxon_signed_rank_p,
    z_for_confidence,
)


@dataclass(frozen=True)
class ScoreComparison:
    score_key: str
    score_type: str
    direction: str
    n_items: int
    significant: bool = False
    baseline_score: float | None = None
    candidate_score: float | None = None
    delta: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    p_value: float | None = None
    n_differing: int | None = None
    n_room: int | None = None
    headroom: float | None = None
    fail_to_pass: int | None = None
    pass_to_fail: int | None = None


def compare_score(
    spec: ScoreSpec,
    values_a: Sequence[float],
    values_b: Sequence[float],
    confidence: float = 0.95,
) -> ScoreComparison:
    """Compare matched items, orienting the delta and interval toward improvement."""
    n = len(values_a)
    if n != len(values_b):
        raise ValueError("Paired scores must have equal lengths.")
    if spec.type not in BINARY_SCORE_TYPES and spec.type not in RATING_SCORE_TYPES:
        raise ValueError(
            f"Score {spec.key!r} has no paired test for type {spec.type!r}."
        )
    if n == 0:
        return ScoreComparison(spec.key, spec.type, spec.direction, n)
    headroom = fail_to_pass = pass_to_fail = None
    room = score_room(values_a, spec)
    if spec.type in BINARY_SCORE_TYPES:
        a = [v >= 0.5 for v in values_a]
        b = [v >= 0.5 for v in values_b]
        count_a, count_b = sum(a), sum(b)
        both_pass = sum(left and right for left, right in zip(a, b, strict=True))
        fail_to_pass, pass_to_fail = count_b - both_pass, count_a - both_pass
        differing = fail_to_pass + pass_to_fail
        both_fail = n - both_pass - differing
        p = mcnemar_exact_p(pass_to_fail, fail_to_pass)
        interval = paired_proportion_diff_ci(
            both_pass,
            pass_to_fail,
            fail_to_pass,
            both_fail,
            z_for_confidence(confidence),
        )
        baseline, candidate = count_a / n, count_b / n
        headroom = room / n
    else:
        diffs = [b - a for a, b in zip(values_a, values_b, strict=True)]
        differing = sum(abs(diff) > SCORE_EPSILON for diff in diffs)
        p = wilcoxon_signed_rank_p(diffs)
        interval = paired_bootstrap_diff_ci(values_a, values_b, confidence=confidence)
        baseline, candidate = sum(values_a) / n, sum(values_b) / n
    if interval is None:
        raise ValueError("Paired scores must contain usable values.")
    _, low, high = interval
    significant = p < 1 - confidence if p is not None else low > 0 or high < 0
    delta = candidate - baseline
    if spec.direction == "lower_is_better":
        delta, low, high = -delta, -high, -low
    return ScoreComparison(
        score_key=spec.key,
        score_type=spec.type,
        direction=spec.direction,
        n_items=n,
        significant=significant,
        baseline_score=baseline,
        candidate_score=candidate,
        delta=delta,
        ci_low=round(low, 4),
        ci_high=round(high, 4),
        p_value=p,
        n_differing=differing,
        n_room=room,
        headroom=headroom,
        fail_to_pass=fail_to_pass,
        pass_to_fail=pass_to_fail,
    )


def compare_rows(
    specs: Sequence[ScoreSpec],
    baseline: Mapping[ItemKey, ItemScores],
    candidate: Mapping[ItemKey, ItemScores],
    confidence: float = 0.95,
) -> list[ScoreComparison]:
    paired_items: list[ItemKey] = sorted(item for item in baseline if item in candidate)
    rows = []
    for spec in specs:
        values_a, values_b = [], []
        for item in paired_items:
            a, b = (
                baseline[item].scores.get(spec.key),
                candidate[item].scores.get(spec.key),
            )
            if a is not None and b is not None:
                values_a.append(a)
                values_b.append(b)
        rows.append(compare_score(spec, values_a, values_b, confidence))
    return rows

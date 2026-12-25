import json
from pathlib import Path

import pytest
from kiln_ai.datamodel.score_target import (
    MinMeanScoreTarget,
    MinPassRateTarget,
    ScoreTarget,
)

from kiln_server.eval_measure import (
    ScoreLevel,
    ScoreSpec,
    fold_replicates,
    required_passes,
    score_level,
    score_values,
    under_target,
)

# The web app states the required passes while a target is edited, and its tests read
# the same cases.
SHARED_CASES = json.loads(
    (Path(__file__).parent / "required_passes_cases.json").read_text(encoding="utf-8")
)

PASS_FAIL = ScoreSpec("s", "pass_fail", "higher_is_better")
CRITICAL = ScoreSpec("s", "pass_fail_critical", "higher_is_better")
FIVE_STAR = ScoreSpec("s", "five_star", "higher_is_better")


def pass_rate_target(value: float) -> MinPassRateTarget:
    return MinPassRateTarget(type="min_pass_rate", value=value)


def mean_target(value: float) -> MinMeanScoreTarget:
    return MinMeanScoreTarget(type="min_mean_score", value=value)


def level_of(spec: ScoreSpec, values: list[float]) -> ScoreLevel:
    level = score_level(spec, values)
    assert level is not None
    return level


@pytest.mark.parametrize(
    "spec, values, target, expected",
    [
        (PASS_FAIL, [1, 1, 1, 0], pass_rate_target(0.76), True),
        (PASS_FAIL, [1, 1, 1, 0], pass_rate_target(0.75), False),
        (PASS_FAIL, [1, 1, 1, 0], pass_rate_target(0.5), False),
        (PASS_FAIL, [1, 1, 1, 1], pass_rate_target(1), False),
        # The mean of these is 0.25. The target is on the pass rate, which is 0.5.
        (CRITICAL, [1, 1, 0, -1], pass_rate_target(0.5), False),
        (CRITICAL, [1, 1, 0, -1], pass_rate_target(0.51), True),
        (FIVE_STAR, [3, 4, 5], mean_target(4.1), True),
        (FIVE_STAR, [3, 4, 5], mean_target(4), False),
        (FIVE_STAR, [3, 4, 5], mean_target(3.9), False),
    ],
)
def test_under_target(
    spec: ScoreSpec, values: list[float], target: ScoreTarget, expected: bool
):
    assert under_target(level_of(spec, values), target) is expected


def test_float_error_in_a_score_doesnt_put_it_under_target():
    level = ScoreLevel(value=4.1 - 1e-15, low=None, high=None, n=1)
    assert level.value < 4.1
    assert not under_target(level, mean_target(4.1))


@pytest.mark.parametrize("case", SHARED_CASES, ids=json.dumps)
def test_required_passes_shared_cases(case):
    assert required_passes(case["target"], case["n"]) == case["expected"]


@pytest.mark.parametrize("n_cases", [1, 3, 7, 8, 40, 60, 100])
def test_a_pass_rate_is_under_target_when_fewer_than_the_required_passes(n_cases):
    for percent in range(1, 101):
        target = percent / 100
        required = required_passes(target, n_cases)
        for n_passed in range(n_cases + 1):
            level = ScoreLevel(value=n_passed / n_cases, low=0, high=1, n=n_cases)
            assert under_target(level, pass_rate_target(target)) == (
                n_passed < required
            ), f"{n_passed} of {n_cases} at {percent}%"


def test_a_case_that_passed_half_of_its_runs_meets_a_target_of_every_case():
    rows = fold_replicates([("a", {"s": 1}), ("a", {"s": 0}), ("b", {"s": 1})])
    level = level_of(PASS_FAIL, score_values(rows, "s"))
    assert not under_target(level, pass_rate_target(1))

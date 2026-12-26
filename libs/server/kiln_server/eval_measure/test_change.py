import pytest

from kiln_server.eval_measure import (
    CONFIDENCE,
    ScoreChange,
    ScoreLevel,
    ScoreSpec,
    case_direction,
    score_change,
    score_level,
)
from kiln_server.statistics_lib import signed_rank_midp_p

PASS_FAIL = ScoreSpec("s", "pass_fail", "higher_is_better")
CRITICAL = ScoreSpec("s", "pass_fail_critical", "higher_is_better")
FIVE_STAR = ScoreSpec("s", "five_star", "higher_is_better")


def changed(
    spec: ScoreSpec, baseline: list[float], candidate: list[float]
) -> ScoreChange:
    change = score_change(spec, baseline, candidate)
    assert change is not None
    return change


def test_confidence_levels():
    assert CONFIDENCE == {"medium": 0.90, "high": 0.95}


@pytest.mark.parametrize(
    "flips,medium,high", [(3, False, False), (4, True, False), (5, True, True)]
)
def test_pass_fail_needs_four_one_way_flips_at_medium_and_five_at_high(
    flips, medium, high
):
    before = [0.0] * 8
    after = [1.0] * flips + [0.0] * (8 - flips)
    significant = {"medium": medium, "high": high}
    assert changed(PASS_FAIL, before, after) == ScoreChange(
        n_paired=8,
        n_better=flips,
        n_worse=0,
        direction="better",
        significant=significant,
        size=flips / 8,
    )
    assert changed(PASS_FAIL, after, before) == ScoreChange(
        n_paired=8,
        n_better=0,
        n_worse=flips,
        direction="worse",
        significant=significant,
        size=flips / 8,
    )


@pytest.mark.parametrize(
    "ups,medium,high", [(3, False, False), (4, True, False), (5, True, True)]
)
def test_five_star_needs_the_same_one_way_counts(ups, medium, high):
    baseline = [2.0] * 8
    candidate = [4.0] * ups + [2.0] * (8 - ups)
    change = changed(FIVE_STAR, baseline, candidate)
    assert (change.n_paired, change.n_better, change.n_worse) == (8, ups, 0)
    assert change.direction == "better"
    assert change.significant == {"medium": medium, "high": high}
    # Two stars out of a range of four.
    assert change.size == pytest.approx(0.5 * ups / 8)


@pytest.mark.parametrize(
    "spec,baseline,candidate",
    [
        (PASS_FAIL, [1.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 1.0]),
        (FIVE_STAR, [4.0, 4.0, 2.0, 3.0], [3.0, 3.0, 4.0, 3.0]),
    ],
)
def test_changes_that_cancel_out_are_the_same(spec, baseline, candidate):
    change = changed(spec, baseline, candidate)
    assert change.n_better > 0 and change.n_worse > 0
    assert change.direction == "same"
    assert change.size == 0
    assert change.significant == {"medium": False, "high": False}


def test_one_changed_case_has_a_direction_without_being_significant():
    change = changed(PASS_FAIL, [1.0] * 5, [1.0] * 4 + [0.0])
    assert change.direction == "worse"
    assert not any(change.significant.values())


def test_critical_failures_count_as_plain_fails():
    change = changed(CRITICAL, [-1.0, 0.0, 1.0, -1.0], [0.0, -1.0, 1.0, 1.0])
    assert (change.n_better, change.n_worse, change.size) == (1, 0, 0.25)


def test_an_average_of_half_passes():
    change = changed(PASS_FAIL, [0.5, 0.4], [1.0, 0.5])
    assert (change.n_better, change.n_worse) == (1, 0)
    level = score_level(PASS_FAIL, [0.5, 0.4])
    assert level is not None
    assert level.value == 0.5


@pytest.mark.parametrize(
    "type,low,high", [("pass_fail", 0.0, 1.0), ("five_star", 2.0, 3.0)]
)
def test_lower_is_better_swaps_better_and_worse(type, low, high):
    spec = ScoreSpec("s", type, "lower_is_better")
    change = changed(spec, [high] * 5, [low] * 5)
    assert (change.n_better, change.n_worse, change.direction) == (5, 0, "better")
    assert change.significant["high"]
    assert changed(spec, [low] * 5, [high] * 5).direction == "worse"


@pytest.mark.parametrize(
    "small_rises,large_falls,direction", [(100, 26, "worse"), (100, 25, "same")]
)
def test_a_test_that_disagrees_with_the_mean_is_not_significant(
    small_rises, large_falls, direction
):
    assert signed_rank_midp_p([1.0] * small_rises + [-4.0] * large_falls) < 0.05
    baseline = [3.0] * small_rises + [5.0] * large_falls
    candidate = [4.0] * small_rises + [1.0] * large_falls
    change = changed(FIVE_STAR, baseline, candidate)
    assert change.n_better > change.n_worse
    assert change.direction == direction
    assert change.significant == {"medium": False, "high": False}


def test_no_change_to_report():
    informational = ScoreSpec("s", "five_star", "informational")
    assert score_change(informational, [1.0] * 9, [5.0] * 9) is None
    assert score_change(PASS_FAIL, [], []) is None


def test_invalid_inputs_raise():
    custom = ScoreSpec("s", "custom", "higher_is_better")
    with pytest.raises(ValueError, match="equal lengths"):
        score_change(PASS_FAIL, [1.0], [])
    with pytest.raises(ValueError, match="custom"):
        score_change(custom, [1.0], [2.0])
    with pytest.raises(ValueError, match="custom"):
        score_level(custom, [1.0])


def test_level_of_pass_fail_scores_is_a_pass_rate_with_a_wilson_range():
    assert score_level(PASS_FAIL, [1.0] * 6 + [0.0] * 2) == ScoreLevel(
        value=0.75, low=0.409, high=0.929, n=8
    )
    # The mean of these is 0.
    critical = score_level(CRITICAL, [1.0, 1.0, -1.0, -1.0])
    assert critical is not None
    assert critical.value == 0.5


def test_level_of_ratings_is_a_mean_with_a_standard_error_range():
    level = score_level(FIVE_STAR, [2.0, 3.0, 4.0, 3.0])
    assert level is not None
    assert (level.value, level.n) == (3.0, 4)
    # Sample variance 2/3 over four cases.
    margin = 1.96 * (2 / 3 / 4) ** 0.5
    assert level.low == pytest.approx(3.0 - margin)
    assert level.high == pytest.approx(3.0 + margin)


def test_rating_range_stays_on_the_scale():
    high = score_level(FIVE_STAR, [5.0, 5.0, 5.0, 4.0])
    low = score_level(FIVE_STAR, [1.0, 1.0, 1.0, 2.0])
    assert high is not None and low is not None
    assert high.high == 5.0
    assert low.low == 1.0


def test_level_with_one_case_or_none():
    assert score_level(FIVE_STAR, [4.0]) == ScoreLevel(4.0, None, None, 1)
    assert score_level(FIVE_STAR, []) is None
    assert score_level(PASS_FAIL, []) is None


@pytest.mark.parametrize(
    "spec,baseline,candidate,direction",
    [
        (PASS_FAIL, 0, 1, "better"),
        (PASS_FAIL, 1, 0, "worse"),
        # Averages of repeated runs: only crossing the pass threshold is a change.
        (PASS_FAIL, 0.5, 1, "same"),
        (PASS_FAIL, 1 / 3, 0.5, "better"),
        (CRITICAL, -1, 0, "same"),
        (FIVE_STAR, 3, 3.5, "better"),
        (FIVE_STAR, 4, 3, "worse"),
        (FIVE_STAR, 0.1 + 0.2, 0.3, "same"),
        (ScoreSpec("s", "five_star", "lower_is_better"), 4, 3, "better"),
        (ScoreSpec("s", "five_star", "informational"), 1, 5, "same"),
    ],
)
def test_case_direction(spec, baseline, candidate, direction):
    assert case_direction(spec, baseline, candidate) == direction

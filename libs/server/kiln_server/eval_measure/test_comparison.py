import pytest

from kiln_server.eval_measure import (
    ScoreSpec,
    compare_rows,
    compare_score,
    fold_replicates,
)
from kiln_server.statistics_lib import paired_bootstrap_diff_ci, wilcoxon_signed_rank_p


def test_replicates_get_one_vote_and_nulls_are_not_pairs():
    baseline = fold_replicates(
        [
            (("task_run", "one"), {"a": 1, "b": None}),
            (("task_run", "one"), {"a": 0}),
            (("task_run", "one"), {"a": 1}),
            (("task_run", "two"), {"a": 0, "b": 0}),
            (("task_run", "two"), {"a": 0}),
        ]
    )
    candidate = fold_replicates(
        [(("task_run", key), {"a": 1, "b": 1}) for key in ("one", "two")]
    )
    specs = [
        ScoreSpec(key, "pass_fail", "higher_is_better") for key in ("a", "b", "missing")
    ]
    a, b, missing = compare_rows(specs, baseline, candidate)
    assert (
        a.n_items,
        a.baseline_score,
        a.candidate_score,
        a.fail_to_pass,
        a.pass_to_fail,
    ) == (2, 0.5, 1, 1, 0)
    assert (b.n_items, b.delta) == (1, 1)
    assert (
        missing.n_items,
        missing.significant,
        missing.n_room,
        missing.n_differing,
        missing.p_value,
    ) == (0, False, None, None, None)
    same = compare_score(specs[0], [1], [1])
    assert same.n_room == same.n_differing == 0


def test_binary_comparison_uses_unrounded_probability():
    result = compare_score(
        ScoreSpec("s", "pass_fail", "higher_is_better"),
        [1] * 117 + [0] * 150,
        [0] * 117 + [1] * 150,
    )
    assert result.p_value == pytest.approx(0.04998317639678605)
    assert result.significant
    assert (result.n_room, result.n_differing) == (150, 267)


@pytest.mark.parametrize(
    "kind,a,b",
    [
        ("five_star", [4, 5, 5, 3, 4, 5], [1, 2, 2, 1, 2, 1]),
        ("pass_fail", [1] * 6, [0] * 6),
    ],
)
def test_lower_is_better_flips_delta_and_interval(kind, a, b):
    lower = compare_score(ScoreSpec("s", kind, "lower_is_better"), a, b)
    higher = compare_score(ScoreSpec("s", kind, "higher_is_better"), a, b)
    assert (
        higher.ci_high is not None
        and higher.ci_low is not None
        and higher.delta is not None
    )
    assert (lower.delta, lower.ci_low, lower.ci_high) == (
        -higher.delta,
        -higher.ci_high,
        -higher.ci_low,
    )
    assert lower.baseline_score == higher.baseline_score
    assert lower.n_room == lower.n_differing == 6
    if kind == "five_star":
        interval = paired_bootstrap_diff_ci(a, b)
        assert interval is not None
        assert (higher.ci_low, higher.ci_high) == (
            round(interval[1], 4),
            round(interval[2], 4),
        )
        assert higher.p_value == wilcoxon_signed_rank_p(
            [y - x for x, y in zip(a, b, strict=True)]
        )


def test_small_rating_sample_uses_interval_before_rounding():
    result = compare_score(
        ScoreSpec("s", "five_star", "higher_is_better"), [3], [3.00004]
    )
    assert result.p_value is None and result.significant
    assert result.ci_low == result.ci_high == 0

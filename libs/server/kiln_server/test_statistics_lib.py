"""Unit tests for the pure-stats helpers.

Regression anchors are known worked examples (e.g. McNemar discordant counts
b=13, c=6 -> exact two-sided p=0.1671).
"""

import itertools
import math

import pytest

from kiln_server.statistics_lib import (
    SCORE_EPSILON,
    SIGNED_RANK_EXACT_LIMIT,
    bootstrap_difference_ci,
    fewest_significant_wins,
    interval_best_case,
    interval_wins,
    mcnemar_chi2_cc,
    mcnemar_exact_p,
    mcnemar_midp_p,
    paired_bootstrap_diff_ci,
    paired_proportion_diff_ci,
    percentile,
    signed_rank_balance,
    signed_rank_midp_p,
    significance_floor,
    wilcoxon_signed_rank_p,
    wilson_ci,
    wilson_difference_ci,
    z_for_confidence,
)


class TestZForConfidence:
    @pytest.mark.parametrize(
        "confidence,expected",
        [(0.95, 1.95996), (0.99, 2.57583), (0.90, 1.64485), (0.80, 1.28155)],
    )
    def test_known_values(self, confidence: float, expected: float) -> None:
        assert z_for_confidence(confidence) == pytest.approx(expected, abs=1e-3)

    @pytest.mark.parametrize("bad", [0.0, 1.0, -0.1, 1.5])
    def test_out_of_range_raises(self, bad: float) -> None:
        with pytest.raises(ValueError):
            z_for_confidence(bad)


class TestWilson:
    def test_proportion_cell(self) -> None:
        # 127/147 ~= 86.4%; SE = sqrt(p(1-p)/n) ~= 2.83pp.
        low, high = wilson_ci(127, 147)
        assert 0.79 < low < 0.81
        assert 0.90 < high < 0.92
        p = 127 / 147
        assert math.sqrt(p * (1 - p) / 147) == pytest.approx(0.0283, abs=5e-4)

    def test_zero_total(self) -> None:
        assert wilson_ci(0, 0) == (0.0, 0.0)

    def test_difference_sign_and_none(self) -> None:
        # p_b > p_a -> positive delta.
        out = wilson_difference_ci(50, 100, 70, 100)
        assert out is not None
        delta, low, high = out
        assert delta == pytest.approx(0.2, abs=1e-9)
        assert low < high
        assert wilson_difference_ci(0, 0, 5, 10) is None


class TestPercentile:
    """Gold values are numpy.percentile's default (linear interpolation)."""

    def test_empty_is_none(self) -> None:
        # None, not 0.0 — a 0 would read downstream as a real datum.
        assert percentile([], 50) is None
        assert percentile([], 90) is None

    def test_single_value(self) -> None:
        assert percentile([7.5], 0) == 7.5
        assert percentile([7.5], 50) == 7.5
        assert percentile([7.5], 100) == 7.5

    def test_odd_length_median_is_middle(self) -> None:
        assert percentile([3.0, 1.0, 2.0], 50) == pytest.approx(2.0)

    def test_even_length_median_interpolates(self) -> None:
        # Average of the two middle values, not the lower one.
        assert percentile([1.0, 2.0, 3.0, 4.0], 50) == pytest.approx(2.5)

    def test_unsorted_input(self) -> None:
        assert percentile([5.0, 1.0, 4.0, 2.0, 3.0], 50) == pytest.approx(3.0)

    @pytest.mark.parametrize(
        "p,expected",
        [(0, 1.0), (25, 3.25), (50, 5.5), (75, 7.75), (90, 9.1), (100, 10.0)],
    )
    def test_matches_numpy_defaults(self, p: float, expected: float) -> None:
        values = [float(v) for v in range(1, 11)]
        assert percentile(values, p) == pytest.approx(expected)

    def test_all_equal(self) -> None:
        assert percentile([2.0, 2.0, 2.0], 90) == pytest.approx(2.0)

    @pytest.mark.parametrize("bad", [-1, 101, 150.0])
    def test_out_of_range_raises(self, bad: float) -> None:
        with pytest.raises(ValueError):
            percentile([1.0, 2.0], bad)


class TestMcNemar:
    @pytest.mark.parametrize(
        "b,c,expected_p",
        [(13, 6, 0.1671), (10, 4, 0.1796)],
    )
    def test_exact_matches_gold(self, b: int, c: int, expected_p: float) -> None:
        assert mcnemar_exact_p(b, c) == pytest.approx(expected_p, abs=1e-4)

    @pytest.mark.parametrize(
        "b,c,expected",
        [
            (0, 5, 0.0625),
            (0, 6, 0.03125),
            (3, 9, 0.14599609375),
            (10, 25, 0.01667384780012071),
            (100, 140, 0.011664092317677663),
            (515, 515, 1.0),
            (600, 700, 0.0060157938610449525),
        ],
    )
    def test_exact_binomial_tail(self, b: int, c: int, expected: float) -> None:
        assert mcnemar_exact_p(b, c) == pytest.approx(expected)

    def test_exact_symmetric(self) -> None:
        assert mcnemar_exact_p(13, 6) == mcnemar_exact_p(6, 13)

    def test_exact_no_discordant(self) -> None:
        assert mcnemar_exact_p(0, 0) == 1.0

    @pytest.mark.parametrize(
        "b,c,chi2,p",
        [(13, 6, 1.895, 0.1687), (10, 4, 1.786, 0.1814)],
    )
    def test_chi2_cc_matches_gold(self, b: int, c: int, chi2: float, p: float) -> None:
        got_chi2, got_p = mcnemar_chi2_cc(b, c)
        assert got_chi2 == pytest.approx(chi2, abs=1e-3)
        assert got_p == pytest.approx(p, abs=1e-3)

    def test_chi2_cc_no_discordant(self) -> None:
        assert mcnemar_chi2_cc(0, 0) == (0.0, 1.0)


class TestMcNemarMidP:
    @pytest.mark.parametrize(
        "b,c,expected",
        [
            (0, 0, 1.0),
            (4, 4, 1.0),
            (515, 515, 1.0),
            (0, 3, 0.125),
            (0, 4, 0.0625),
            (0, 5, 0.03125),
            (1, 6, 0.0703125),
            (600, 700, 0.005543558709501246),
        ],
    )
    def test_values(self, b: int, c: int, expected: float) -> None:
        assert mcnemar_midp_p(b, c) == pytest.approx(expected)
        assert mcnemar_midp_p(c, b) == mcnemar_midp_p(b, c)

    def test_drops_half_the_observed_probability_from_exact(self) -> None:
        for b, c in itertools.combinations(range(12), 2):
            observed = math.comb(b + c, b) / 2 ** (b + c)
            assert mcnemar_midp_p(b, c) == pytest.approx(
                mcnemar_exact_p(b, c) - observed
            )


class TestPairedProportionDiffCI:
    def test_paired_table(self) -> None:
        # 2x2: n11=51, n10=13, n01=6, n00=34 (n=104). delta = (6-13)/104 = -0.0673.
        out = paired_proportion_diff_ci(51, 13, 6, 34)
        assert out is not None
        delta, low, high = out
        assert delta == pytest.approx(-0.0673, abs=1e-4)
        # Not significant -> CI straddles zero (consistent with exact p=0.167).
        assert low < 0 < high

    def test_empty_table(self) -> None:
        assert paired_proportion_diff_ci(0, 0, 0, 0) is None


class TestWilcoxon:
    def test_too_few_nonzero(self) -> None:
        assert wilcoxon_signed_rank_p([1.0, 2.0, 3.0, 4.0]) is None

    def test_zeros_dropped_below_threshold(self) -> None:
        # Only 4 non-zero after dropping zeros -> None.
        assert wilcoxon_signed_rank_p([0, 0, 1.0, 2.0, 3.0, 4.0]) is None

    def test_consistent_shift_significant(self) -> None:
        p = wilcoxon_signed_rank_p([1.0, 1.0, 2.0, 1.5, 2.0, 1.0])
        assert p is not None
        assert p < 0.05

    def test_symmetric_sample_p_is_one(self) -> None:
        # Perfectly balanced ranks (w_plus == mu) must give z = 0 / p = 1.0,
        # not a spurious p < 1 from the continuity correction overshooting 0.
        p = wilcoxon_signed_rank_p([1.0, -1.0, 2.0, -2.0, 3.0, -3.0])
        assert p == 1.0


def _midp_by_listing_sign_patterns(diffs: list[float]) -> float:
    """Reference mid-p: rank the diffs, then try every assignment of signs."""
    sizes = [abs(d) for d in diffs if d != 0]
    ranks = [
        sum(other < size for other in sizes) + (sizes.count(size) + 1) / 2
        for size in sizes
    ]
    positive = sum(r for r, d in zip(ranks, (d for d in diffs if d != 0)) if d > 0)
    observed = min(positive, sum(ranks) - positive)
    sums = [
        sum(r for r, up in zip(ranks, signs) if up)
        for signs in itertools.product([False, True], repeat=len(ranks))
    ]
    below = sum(s < observed for s in sums)
    equal = sum(s == observed for s in sums)
    return 2 * (below + equal / 2) / len(sums)


class TestSignedRankMidP:
    @pytest.mark.parametrize(
        "diffs",
        [
            [1.0, 2.0, 3.0, 4.0],
            [1.0, -2.0, 3.0, 4.0, 5.0],
            [1.0, 1.0, -1.0, 2.0, 2.0, -3.0],
            [0.0, 1.0, 0.0, -1.0, 2.0, 0.5, 0.5],
            [-4.0, 1.0, 1.0, 1.0, 1.0, 1.0, 2.0, 2.0],
            [1.0, -1.0, 2.0, -2.0, 3.0, -3.0],
            [-1.0, -1.0, -2.0, -3.0, -3.0, -3.0, 0.25, -0.5, 4.0, 1.0],
        ],
    )
    def test_matches_every_sign_pattern(self, diffs: list[float]) -> None:
        expected = _midp_by_listing_sign_patterns(diffs)
        assert signed_rank_midp_p(diffs) == pytest.approx(expected)
        assert signed_rank_midp_p([-d for d in diffs]) == pytest.approx(expected)

    @pytest.mark.parametrize("ups,downs", [(4, 0), (5, 0), (7, 1), (9, 9), (18, 7)])
    def test_equal_sized_changes_match_mcnemar(self, ups: int, downs: int) -> None:
        diffs = [1.0] * ups + [-1.0] * downs
        assert signed_rank_midp_p(diffs) == mcnemar_midp_p(ups, downs)

    @pytest.mark.parametrize("diffs", [[], [0.0, 0.0], [SCORE_EPSILON / 2, -1e-12]])
    def test_no_difference(self, diffs: list[float]) -> None:
        assert signed_rank_midp_p(diffs) == 1.0
        assert signed_rank_balance(diffs) == 0

    def test_ignores_float_noise(self) -> None:
        third_up, same_third_up = 13 / 3 - 4, 3 - 8 / 3
        assert third_up != same_third_up
        noisy = [third_up, same_third_up, -third_up, 1.0, 1e-12]
        assert signed_rank_midp_p(noisy) == signed_rank_midp_p([1.0, 1.0, -1.0, 2.0])

    @pytest.mark.parametrize("alpha,fewest", [(0.1, 4), (0.05, 5)])
    def test_one_way_changes_stay_significant(self, alpha: float, fewest: int) -> None:
        significant = [signed_rank_midp_p([1.0] * n) < alpha for n in range(1, 60)]
        assert significant == [n >= fewest for n in range(1, 60)]

    def test_more_one_way_changes_lower_p_on_each_side_of_the_limit(self) -> None:
        p = [signed_rank_midp_p([1.0] * n) for n in range(1, 60)]
        exact, approximate = p[:SIGNED_RANK_EXACT_LIMIT], p[SIGNED_RANK_EXACT_LIMIT:]
        assert exact == sorted(exact, reverse=True)
        assert approximate == sorted(approximate, reverse=True)

    @pytest.mark.parametrize(
        "ups,downs", [(26, 0), (18, 8), (19, 8), (19, 9), (27, 13), (60, 40)]
    )
    def test_equal_sized_changes_stay_close_to_mcnemar_above_the_limit(
        self, ups: int, downs: int
    ) -> None:
        diffs = [1.0] * ups + [-1.0] * downs
        assert len(diffs) > SIGNED_RANK_EXACT_LIMIT
        assert signed_rank_midp_p(diffs) == pytest.approx(
            mcnemar_midp_p(ups, downs), abs=0.003
        )

    @pytest.mark.parametrize("n", [26, 27, 30, 40])
    @pytest.mark.parametrize("down_every", [3, 4, 5])
    def test_mixed_sizes_stay_close_to_exact_above_the_limit(
        self, n: int, down_every: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sizes = itertools.islice(
            itertools.cycle([1.0, 1.0, 1.0, 2.0, 2.0, 3.0, 4.0]), n
        )
        diffs = [-d if i % down_every == 0 else d for i, d in enumerate(sizes)]
        approximate = signed_rank_midp_p(diffs)
        monkeypatch.setattr("kiln_server.statistics_lib.SIGNED_RANK_EXACT_LIMIT", n)
        exact = signed_rank_midp_p(diffs)
        assert approximate != exact
        assert approximate == pytest.approx(exact, abs=0.005)

    @pytest.mark.parametrize("alpha", [0.1, 0.05])
    def test_one_more_improvement_keeps_significance_across_the_limit(
        self, alpha: float
    ) -> None:
        for downs in range(SIGNED_RANK_EXACT_LIMIT // 2 + 1):
            at_limit = [1.0] * (SIGNED_RANK_EXACT_LIMIT - downs) + [-1.0] * downs
            if signed_rank_midp_p(at_limit) < alpha:
                assert signed_rank_midp_p([*at_limit, 1.0]) < alpha

    @pytest.mark.parametrize(
        "diffs,expected",
        [
            ([1.0, 2.0, 3.0], 12),
            ([-1.0, 1.0, -2.0], -6),
            ([1.0, -1.0], 0),
            ([1.0] * 5 + [-4.0, -4.0], 4),
        ],
    )
    def test_balance_follows_the_larger_rank_sum(
        self, diffs: list[float], expected: int
    ) -> None:
        assert signed_rank_balance(diffs) == expected


class TestBootstrapDeterminism:
    def test_paired_bootstrap_deterministic(self) -> None:
        a = [1.0, 2.0, 3.0, 4.0, 5.0]
        b = [1.5, 2.4, 3.6, 4.1, 5.9]
        assert paired_bootstrap_diff_ci(a, b) == paired_bootstrap_diff_ci(a, b)

    def test_paired_bootstrap_length_mismatch(self) -> None:
        with pytest.raises(ValueError):
            paired_bootstrap_diff_ci([1.0, 2.0], [1.0])

    def test_diff_bootstrap_deterministic(self) -> None:
        assert bootstrap_difference_ci(60, 100, 70, 100) == bootstrap_difference_ci(
            60, 100, 70, 100
        )

    def test_diff_bootstrap_zero_total(self) -> None:
        assert bootstrap_difference_ci(0, 0, 5, 10) is None


@pytest.mark.parametrize(
    "test,alpha,expected",
    [
        ("mcnemar_paired", 0.05, 6),
        ("mcnemar_paired", 0.01, 8),
        ("mcnemar_paired", 0.1, 5),
        ("mcnemar_paired", 0.0625, 6),
        ("compare_paired", 0.05, 6),
        ("compare_paired", 0.01, 9),
    ],
)
def test_significance_floor(test, alpha, expected):
    assert significance_floor(test, alpha) == expected


def test_all_positive_wilcoxon_threshold():
    assert wilcoxon_signed_rank_p([1.0] * 4) is None
    assert wilcoxon_signed_rank_p([1.0] * 5) == pytest.approx(0.059058229, abs=1e-8)
    assert wilcoxon_signed_rank_p([1.0] * 6) == pytest.approx(0.036031686, abs=1e-8)


@pytest.mark.parametrize(
    "test,n,room,alpha,expected",
    [
        ("mcnemar_paired", 40, 5, 0.1, 5),
        ("mcnemar_paired", 40, 5, 0.05, None),
        ("mcnemar_paired", 30, 5, 0.05, None),
        ("mcnemar_paired", 30, 6, 0.05, 6),
        ("mcnemar_paired", 30, 30, 0.05, 6),
        ("mcnemar_paired", 0, 0, 0.05, None),
        ("compare_paired", 5, 5, 0.05, None),
    ],
)
def test_fewest_significant_wins(test, n, room, alpha, expected):
    assert fewest_significant_wins(test, n, room, alpha) == expected


@pytest.mark.parametrize(
    "table,expected",
    [
        ((5, 0, 3, 2), 0.0335),
        ((5, 0, 2, 3), -0.0493),
        ((15, 0, 5, 0), 0.0313),
        ((15, 0, 4, 1), -0.0171),
        ((0, 0, 1, 0), 1.0),
        ((50, 2, 6, 2), -0.0415),
    ],
)
def test_interval_lower_bound_for_detectability(
    table: tuple[int, int, int, int], expected: float
):
    interval = paired_proportion_diff_ci(*table, z_for_confidence(0.95))
    assert interval is not None
    assert interval[1] == expected


@pytest.mark.parametrize(
    "test,n,room,expected",
    [
        ("mcnemar_paired", 10, 5, 3),
        ("mcnemar_paired", 1, 1, 1),
        ("compare_paired", 20, 10, 4),
        ("compare_paired", 20, 3, None),
        ("compare_paired", 10**30, 10, 4),
        ("mcnemar_paired", 0, 0, None),
    ],
)
def test_interval_wins(test, n, room, expected, monkeypatch):
    def unexpected_bootstrap(*args, **kwargs):
        pytest.fail("The planning interval must use the closed-form probability")

    monkeypatch.setattr(
        "kiln_server.statistics_lib.paired_bootstrap_diff_ci", unexpected_bootstrap
    )
    assert interval_wins(test, n, room, 0.95) == expected


@pytest.mark.parametrize("test", ["mcnemar_paired", "compare_paired"])
def test_interval_best_case_matches_all_baselines(test):
    for n in range(1, 21):
        wins = [interval_wins(test, n, room, 0.95) for room in range(1, n + 1)]
        assert interval_best_case(test, n, 0.95) == min(
            k for k in wins if k is not None
        )


def test_z_at_highest_supported_confidence():
    assert 8 < z_for_confidence(math.nextafter(1.0, 0.0)) < 9

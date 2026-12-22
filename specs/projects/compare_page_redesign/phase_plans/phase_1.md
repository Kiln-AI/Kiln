---
status: complete
---

# Phase 1: Statistics

## Overview

Add the two paired tests the Compare page needs, and one module that turns paired scores into "better", "worse" or "same" at each confidence level. Nothing calls the new code until Phase 2. Existing tests of significance (`mcnemar_exact_p`, `wilcoxon_signed_rank_p`, `compare_score`, `significance_floor`) and their callers stay as they are.

## Steps

1. `libs/server/kiln_server/statistics_lib.py`
   - Move `SCORE_EPSILON` here from `eval_measure/detectability.py`, which then imports it. `signed_rank_midp_p` needs it, and `statistics_lib` can't import from `eval_measure` without a cycle.
   - `mcnemar_midp_p(b: int, c: int) -> float`, after `mcnemar_exact_p`. Sum the binomial coefficients as integers and divide once.
   - `signed_rank_midp_p(diffs: Sequence[float]) -> float`, after `wilcoxon_signed_rank_p`. Drop differences within `SCORE_EPSILON` of zero, give average ranks to ties, double the ranks so they're integers, and build the null distribution of the smaller rank sum by dynamic programming. Above `SIGNED_RANK_EXACT_LIMIT = 25` differences, use `wilcoxon_signed_rank_p`.
   - Averaged repeats leave float noise in the differences (4⅓ − 4 isn't exactly 3 − 2⅔), so snap them to multiples of `SCORE_EPSILON` before ranking. Otherwise equal changes don't tie.
   - `signed_rank_balance(diffs: Sequence[float]) -> int`: twice the signed rank sum, so its sign is the direction the test points in. It shares the ranking with `signed_rank_midp_p`.

2. `libs/server/kiln_server/eval_measure/change.py` (new)
   - `ConfidenceLevel`, `CONFIDENCE`, `ChangeDirection`, `ScoreChange` and `ScoreLevel`, as in `architecture.md`.
   - `score_change(spec, baseline, candidate) -> ScoreChange | None`. `None` when nothing is paired or the score is informational. `ValueError` for unequal lengths or an unsupported type, as `compare_score` does.
     - Pass/fail types: a value of at least 0.5 passes. `mcnemar_midp_p` on the flips.
     - Five star: `signed_rank_midp_p` on the differences.
     - `direction` is the sign of the mean paired difference, following the score's direction. `size` is its absolute value over the score's range.
     - Ranks and means can disagree when many small rises meet a few large falls. `significant` is then false, so a row is never called significantly worse on the strength of its rises.
   - `score_level(spec, values) -> ScoreLevel | None`. Pass rate with a Wilson range, or mean rating ± 1.96 standard errors clamped to 1 to 5.

3. `libs/server/kiln_server/eval_measure/__init__.py`: export the new names.

## Tests

`test_statistics_lib.py`

- `mcnemar_midp_p`: 0 and 4 flips = 0.0625, 0 and 5 = 0.03125, equal flips and no flips = 1.0, symmetric, large counts don't overflow, never above the exact p.
- `signed_rank_midp_p` matches listing every sign pattern, for small inputs with ties, zeros and mixed signs.
- `signed_rank_midp_p` equals `mcnemar_midp_p` when every change is the same size.
- Differences below `SCORE_EPSILON` are ignored, and equal changes with float noise tie.
- One-way changes: fewest needed is 4 at 90% and 5 at 95%, and more never loses significance, including across the 25 boundary.
- Above the boundary the result is `wilcoxon_signed_rank_p`.
- `signed_rank_balance`: sign follows the larger rank sum, and zero when balanced or empty.

`eval_measure/test_change.py` (new)

- Pass/fail: counts, direction, size and significance at each level, for 3, 4 and 5 one-way flips, both ways.
- `pass_fail_critical`: a move from -1 to 0 isn't a change, and the level is a pass rate, not a mean.
- Five star: counts, direction, size as a share of 4, and significance.
- Equal flips each way are "same" and never significant.
- Lower is better swaps better and worse.
- Ranks that disagree with the mean aren't significant.
- Informational and empty inputs give `None`. Unequal lengths and unsupported types raise.
- `score_level`: Wilson range, rating range, clamping, one case has no range for ratings, empty gives `None`.

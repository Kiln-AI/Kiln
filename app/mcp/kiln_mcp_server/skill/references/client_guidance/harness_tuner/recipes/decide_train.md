---
name: decide_train
description: Judge speed, ties, failure patterns and merge attribution.
---

# Judge speed, ties, failure patterns and merge attribution

The evidence boundary is in `references/knowledge/train_val_test.md`.

## Latency, and the speed objective

Every row carries `latency`: the per-item wall-clock latency
(`total_llm_latency_ms`) of the two sides of that eval's comparison, read off
the same eval runs (`method: "eval_runs"`). It is information only — the two
sides may have been driven hours apart, under different provider load.
Every row also carries `cost`: the per-request provider cost of
the task call on the same two sides, from the same eval runs (`metric:
"cost_usd"`; `median_ratio` below 1 is cheaper). It is information too.
Under the quality objective the arm is not timed (there is no per-request
limit), so `latency` and `cost` are how its speed and its
cost show. Quote a ratio in `findings` when it moved; never judge
`successful` on either under quality.

Under `--objective speed` the bundle also carries `latency` at the top
level: code drove the parent and the candidate on the same fixed train
sample in the same window (`method: "paired_drive"`). For an arm forked from
a parent that is not the baseline, `latency` is against the run's
BASELINE on the same items; the parent only had to be not
clearly slower. Read it as:
`median_ratio` (per-item candidate/parent; below 1 is faster), the sign test
(`faster_items`, `slower_items`, `sign_test_p`), the tail (`p90_ratio` with
its 95% interval), and the code's verdict `clearly_faster` — which already
requires the tail not to be worse beyond doubt. Then `successful` means:
clearly faster AND quality **equal or better** — your input's `speed_rule`
is the exact rule: nothing down significantly, the net items pooled over
every row at least zero (`fail_to_pass − pass_to_fail`, or the normalized
change × items for a rating; each eval weighted by its priority, p0 = 4 …
p3 = 1, none = 1), no row down more than max(1, round(0.10 ×
n_items)) net items, every row poolable. The quality evals are guards, not
targets. You only ever see an arm the measurement engine did not stop: its
timing pairs were in and not clearly worse, and its losses on the parent's
passes were not clearly above the noise flip rate at any look
(`guard_losses`: fixes of the parent's failures are not counted there). An
arm stopped earlier never reaches you. Code enforces that floor; you may
still veto, never promote past it. Put the speed numbers in `findings`
beside the quality rows; code appends a `latency:` line to your record.

The arm's `measurement:` line under speed and cost reads `lost k of n
baseline passes (no loss rate above X% at 95%) · fixed f of m baseline
failures (noise level)`. Read it as a bound: the arm can still lose up to
X% of what the parent passes. A fix of a parent failure is noise-level
evidence (an item that failed once often passes on a re-run): never set it
against a loss in your judgment, and never write that quality "held" or was
"neutral" from it — write "no loss rate above X%", or name the losses. A
split of a few hundred paired items or fewer cannot rule out a drop of a few
points.

## An arm whose technique says "Keep it."

When your input has **`tie_rule`**, the arm follows a technique whose
document says `Keep it.` when the change does not move the evals. That
text is the exact rule. The rule is only for an arm with no gain on its
target:

- **The arm improves its target.** Judge it as any other arm, with the
  rest of this skill. The "not worse" test below does not apply. Do not
  refuse a gain because a guard score lost a few items that are not
  significant: that is caution in `findings`, as for any arm.
- **The arm does not improve its target.** The arm need not improve it,
  and `successful` means "not worse on train": the targets measured at the
  coverage floor, no score down significantly, no score down by more net
  items than the noise the run measured on it, and the net items pooled
  over every score at zero or above.

Do not veto such an arm because it shows no gain, and do not set
`veto_reason: prediction_miss` for it. Veto it for any other reason that
you would veto an arm for, and give the `veto_reason`. A veto of a
passing rule with no `veto_reason` is not read: code keeps the arm
successful. A gain is still a gain: report it as usual. A tie on train is
not a promotion: the val gate tests the tie again, on cost and latency
too.

## The judgment: `successful` + graded caution

`successful` = **did the experiment meet its own targeted goals** (the
item's `evaluation_target` + predicted effect), on train. This gates the val
promotion pass together with the planner's `promotion_candidate` intent.

- The numbers are the verdict; you contribute interpretation. At the small n
  we run, p < .05 is rare — a **low-significance positive may be judged
  successful**: risk accepted during experimentation, the val promotion gate
  is the real filter. State *how much caution to adopt with* in `findings`
  rather than rounding to a binary.
- **Power call**: a well-powered null (decent n, a NARROW CI around zero —
  `ci_low`/`ci_high` both small) is a real "didn't work"; an eval too small
  to detect the plausible effect (a WIDE CI that straddles zero) is "can't
  tell" — put `next: enlarge the eval` and don't claim anything.
- **At ceiling, a perfect arm is `successful`**. When the baseline's headroom is at or under the noise floor
  (one or two items), p can never be small, so "inside noise" is not a
  verdict. An arm that scores 100% on the primary target with
  `pass_to_fail: 0`, and whose fail→pass items are the baseline's hard
  failures (they fail on every stored baseline row) with a traced mechanism,
  is `successful`: there is no evidence it is noise, a zero-mistake run is
  exactly what the val gate exists to test, and refusing it hides a working
  cure. Say the caution in `findings` (one item, judge flips on N inputs);
  do not round it to `false`. Refuse on p alone only when the arm also
  regressed something or the gain has no mechanism behind it.
- **Replicate rows are folded, never drawn from.** Code pairs on ONE record
  per item; when the baseline holds several stored rows for an input (a
  retried job, or concurrent items that each measured it) the record is the
  per-input MEAN of its rows, and `n_expected` counts items, not rows.
  `baseline_score` is therefore the replicate average — read it as such.
- **The code rule is the floor under `successful`**: code
  re-checks your `successful` against the bundle — the primary target
  (the item's first `evaluation_target`) measured and improved on at least
  one score, no row with `ci_high < 0`, every row's coverage at the gate's
  floor — and turns a `true` that fails it into `false`, appending the
  reasons to `findings`. You can veto a passing rule; you cannot talk past
  a failing one. Say so in `findings` when you expect the rule to fire.
- **No win and no loss on one or two items.** The floor counts the items
  that DIFFER between the arm and its parent: `fail_to_pass +
  pass_to_fail` on a binary row, the non-zero differences on a rating
  (`n_differing`; `n_room` is the items the parent side has not at the
  best value). A row on which fewer than 3 items differ shows no win
  and no regression beyond doubt, whatever its p or its CI says: two items
  can flip between two runs of the same config. When the primary target
  rests on such rows, code makes the verdict **unverified**: `successful`
  becomes false, the record ends `— UNVERIFIED` (not `— REFUTED`), and
  code adds a `verdict: unverified: …` line with the counts. A primary
  target with no gain and fewer than 3 items with room is unverified too:
  it could not show a gain. The exception is the ceiling case above: an
  arm that takes ALL the room of a row (fixes every item the parent fails,
  breaks none) keeps its ticket to the val gate. In `findings`, say what
  an unverified arm would need: a target eval with more items that fail,
  or a change with a larger effect. Do not call it a dead end. Under speed
  and cost, a quality refusal that rests on fewer than 3 differing items
  over every row is unverified in the same way.
- **A missed prediction is caution, never a verdict**. Every veto of a passing rule carries a `veto_reason`:
  `dominated_by_ingredient` (a merge scored below a strictly simpler config it
  contains), `measurement_holes`, `secondary_regression`, `other` — or
  `prediction_miss`, which code does NOT honour: when the primary target
  improved and the floor passed, the arm stays `successful` and the miss goes
  in `findings` as the caution to adopt with. Code does not honour a veto of
  a passing rule with no `veto_reason` either: the arm stays `successful`. Judge magnitude against the
  row's **`headroom`** (the largest delta the score can still show: `1 −
  baseline pass rate` on a binary score), not against the item's prediction:
  a prediction above the headroom was impossible by construction and says
  nothing about the arm. The same holds for the item-level prediction: the
  grade in `prediction` (a named item that did not do what the plan said,
  a `fix check: FLAG`) is caution in `findings`, never a verdict by itself.
- **Priority-weighted reasoning** across pairs: higher-priority evals
  dominate lower; magnitude matters, not just counts (2 targets up slightly
  while one collapses 95%→2% is probably a fail); cross-priority tradeoffs
  are judgment, weighing how hard a regression would be to re-fix.
  Mechanically, only significant deltas *register* as changes — but graded
  caution on the rest is exactly your job. Same procedure at every target
  size: one pair or many.
- Partial wins are wins when the misses are honest: say what moved, what
  didn't, and what that means for the hypothesis. For **merge items**, read
  `references/client_guidance/harness_tuner/merging.md`
  (attribution + partial-win framing) and fill `per_ingredient_outcomes` —
  one row per ingredient issue, `landed: false` when unconfirmed (promotion's
  `FIXED:` writes source from these rows).
- **`landed: false` on a fix item too.** A `FixWork` item's issue is closed
  `FIXED:` on promotion by default. When the experiment is `successful` but
  its issue did **not** actually close — a partial win, or the win came from
  somewhere other than the issue you targeted — emit one
  `per_ingredient_outcomes` row for that issue with `landed: false` and a
  `note` saying so, and promotion writes no closure. Say it, don't leave it
  implied in `findings`: planners skip `FIXED:` records as fix candidates, so
  a false closure hides a *known working cure* from every later wave. Omitting
  the rows keeps the default close, which is the right default — this is the
  exception, and only you can see it.

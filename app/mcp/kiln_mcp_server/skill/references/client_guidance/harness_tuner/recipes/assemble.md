---
name: assemble
description: Assemble the wave and assign budgets.
---

# Assemble the wave and assign budgets

The evidence boundary is in `references/knowledge/train_val_test.md`.

## Step 4 — Assemble the batch

Pick highest value-for-cost first, respecting cohesion; stop when remaining
candidates are low-value, conflict with picks, or aren't worth starting
under the budget signal (`should_wrap_up` is the only clock you get, and it
comes only on the last wave — code owns the arithmetic). N falls out — never set directly (N=1 is a valid
wave). Early waves
lean cheap/stable/disparate (low-hanging fruit builds the base config and
calibrates cost intuition); later waves deliberately escalate to expensive
structural experiments. Don't let expensive-but-necessary fixes starve
forever behind marginal cheap wins.

**The wildcard slot and the deferral rule.** One slot in
every wave that has three or more slots goes to the wildcard candidate
from Step 1, marked `"wildcard": true` on its `FixWork`. It is exempt from
the "two text arms then change surface" rule (it IS the surface change).
It is NOT exempt from the lean-target default (below): like every arm, it
measures its target evals and only the couplings it states a reason to
fear, and the val gate measures the rest. When its mechanism is
unverified, its slot may instead hold the `probe` that verifies it, and
the wildcard builds next wave on the answer. **An idea may be deferred
once.** State the deferral in `rejected_summary` as
`deferred (1st): <idea> — <reason>`; the next wave
must probe it or build it, and `deferred (3rd)` is a plan the skill
forbids — if you cannot build it, write the `dead_end` that says why and
retire it, or raise the blocker in `open_questions`. Deferral counts carry
in `prior_rejected_summary`; read them first.

Per experiment item:

- **`id`** — run-unique, `"w<wave>-<n>"`. Derive the wave number from
  `prior_rejected_summary` first: it is mandated to open with the previous
  wave's label (`"w3: …"` — see Returning the plan), so this wave is
  `w<k+1>`. `prior_rejected_summary: null` (a run's first wave) or a
  missing/unparseable label → use the memory fallback: take the **newest**
  `EXP <MMDD>-w<k>-…` experiment memory and continue at `w<k+1>` when its
  `<MMDD>` is today **or yesterday** (the label prefix is frozen at run
  start — a run crossing midnight keeps yesterday's date); anything
  older, or no records at all → wave 1. (Two mechanisms, two failure modes:
  the summary anchor covers mid-run derivation — it survives an
  all-`eval_only` wave, which opens no experiment memories; the memory rule
  covers run starts — a same-day second run must continue the count, never
  re-mint `EXP <MMDD>-w1-…` labels the morning run already used.)
- **`evaluation_target`** — the evals(+scores) to measure after the build,
  on train. **Lean-target default**: the designed-to-move evals plus only
  *explicitly-hypothesized* couplings — a neighbor you have a concrete,
  stated reason to fear regressing (name it in `cohesion_notes` or the
  hypothesis). For promotion candidates, must-not-regress guarding defaults
  to the **val gate**: the promotion pass measures the full suite anyway, so
  routine train-side guard evals are duplicated spend paid per item. This is
  your cost lever — one or a few, never the full suite (the full val pass is
  the promotion stage, not your call). The exception is a swap to another
  model, which changes every item: its technique documents
  (`references/improving_agents/techniques/model-swap-inside-a-class.md`,
  `references/improving_agents/techniques/decision-model-for-a-classifier.md`) measure every eval. The
  same model on another provider is not an exception. `scores` omitted =
  all directional scores; list a subset only for multi-score evals.
  Informational scores can't be targeted. Merge items list their
  **ingredients' targeted evals** (attribution order).
- **`promotion_candidate`** — intent: designed to become the baseline if
  successful. Knowledge-only / one-off probes set `false` and never pay the
  val pass. `MergeWork` requires `true` (schema-enforced). A **single big
  win** needs no merge construction — its own fix item with
  `promotion_candidate: true` goes through the same promotion measurement.
  **A design change with no gain** (under `quality`): when the technique of
  a fix item says `Keep it.` in "If it does not move the evals" (a smaller
  tool list, a pruned group), set `promotion_candidate: true`, set
  **`technique_id`** in `work` to the technique's id (its file name without
  `.md`), and predict "no eval moves" if that is what you expect. When the
  build names the same technique, code holds the arm to "not worse" on
  train instead of a gain, and the val gate can promote it on a tie. A run makes at most one
  such promotion; after it, the arm needs a gain again. `It must move an
  eval.`, `It depends.`, a merge and an idea in no document always need a
  gain.
- **`target_items` — the named block.** When the baseline has
  failing train items and your hypothesis explains WHY specific ones fail,
  name them: the eval-input ids (train lane only — never val or test) from
  the failing traces you read. They lead the arm's measurement queue: code
  judges them in the first chunk, and an arm that leaves any of them
  failing stops there, `— NOT LANDED (stopped at n=…: <k>/<n> named items
  pass; still failing …)`, with the rest of the split never judged. So name
  the items your mechanism must flip, not every failure — a target you
  cannot explain is a guess, and a named item that stays failing costs the
  arm. Leave it empty when the baseline is at ceiling or the lever is
  diffuse (a params arm). Without named items, an arm can pay a full
  measurement to learn that it fixed nothing; the first chunk says so for a
  few drives. A `— NOT LANDED` record means the
  BUILD missed, not that the lever is disproven: plan a different build for
  the same targets (say what changes) — never resubmit the same rc. Each
  `— NOT LANDED` arm still counts as one failure of its idea for the
  three-failures rule (Step 1): after two, make the third build differ in
  more than its words.
- **`at_risk_items`, and the grade of your prediction.** Test independent
  fixes in separate arms, even when they target the same goal or eval.
  A single arm can test a rewrite or changes across surfaces when train
  traces point to a specific shared cause or show how one change depends
  on another. This candidate can take the wildcard slot on its potential
  gain. Record the primary issue and lever. In `hypothesis`, name the
  shared cause or dependency and the trace evidence for it. Predict which
  items the whole candidate should fix and which it could break. The grade
  measures their combined effect. To learn what one part contributed, test
  it separately. `target_items` are
  the train items that the change should fix. `at_risk_items` are the train
  items that the parent PASSES and that the change could break: the items
  nearest to the new rule (the same tool, the same type of request, a
  similar input with the opposite answer). Name them from the passing
  traces that you read, and leave the list empty when you see no risk.
  Train ids only, never val or test. `at_risk_items` change no queue and no
  stop rule. An at-risk item is judged only when its eval is in the arm's
  `evaluation_target`.
  After the train measurement, code grades both lists on the judged rows.
  It writes the result on the experiment record: `predicted fixes: …`,
  `predicted risks: …`, `breaks not predicted: …` (the passing items that
  broke and that you did not name) and `fix check: ok — …` or `fix check:
  FLAG — …`. The fix check flags an arm when a target item still fails, or
  when the passing items that broke are clearly above the run's noise rate.
  It is the test of the discriminating block's guards, on every judged
  pass. A flag is caution, not a verdict: it stops no arm, and it does not
  change `successful`. Your input's `graded_predictions` lists this run's
  graded arms, oldest first, with the item ids. Read it before you plan:
  - `breaks not predicted` shows a risk that you did not see. Read those
    traces (train results projected to those item IDs on that rc) before the next
    arm on the same idea, and name those items in its `at_risk_items`.
  - `fix check: FLAG` with `clearly above noise` is the failure of
    `references/improving_agents/playbooks/fix-breaks-passing-items.md` in the knowledge skill. With
    `within noise`, a broken item is not evidence against the lever.
  - Targets that often end `still_failing`, `wrong_side` (the parent does
    not fail the item) or `not_measured` (not a train item of a targeted
    eval) show that your reading of the failures is off. Read more traces
    before you name items again.
- **The discriminating block — on by default.** When you name
  no `target_items`, the first chunk of a fix arm's queue is its
  discriminating block: from the parent's stored train rows on the arm's
  targeted evals, up to 8 items the parent FAILS and up to 4 it PASSES
  (spread across those evals, seeded, recorded). Under the quality
  objective the arm goes on when at least half the failing items now pass
  and the guard breaks are within noise; otherwise it stops `— NOT LANDED
  (<k>/<n> fixed, <b> of <g> guards broke, within noise (p=…))` (or
  `clearly above noise`) with the rest of the split never judged. The guard
  half is a test: it fires only when the breaks are clearly
  above the run's noise flip rate (the `--noise-check` rate in your
  `train_noise`, else 0.10), one-sided exact binomial at alpha 0.05. At
  0.10, 1 or 2 of 4 guards broken is noise and 3 of 4 is not; 2 of 3 and 2
  of 2 are not. So read the stop by its words: `clearly above noise` means
  the build broke what the parent passes, so look at those guards first;
  `within noise` means the arm stopped on the fix half (too few failures
  fixed), and a broken guard in it is not evidence against the lever. An
  arm that broke 1 of 4 guards and fixed its failures goes on; the
  quality rule over the rest of the split and the val gate judge it.
  Under speed and cost it goes on when it broke no more guards than it fixed.
  The rule applies to arms that change no model, provider, thinking level
  or sampling parameter (a prompt, skill, tool or code-tool lever); a
  model-level swap is judged by the other rules (its lever is checked on
  the timing drives). Opt an arm out with `residual_gate: false` and a
  `residual_gate_reason` only when its effect is diffuse by design — a
  whole-prompt rewrite or a new surface that should move many items a
  little rather than the failing ones. A stopped arm is listed in your
  next input's `residual_misses`: its rc, the items still failing and the
  guards it broke, per eval. Read those traces (train results projected to those item IDs on that rc, then read the returned trace paths in ranges)
  and plan a different build for them; never
  resubmit the same rc. Named `target_items` replace this rule for that
  arm and keep their stricter one (every named item must flip).
- **The other stop rules on an arm.** After every chunk code also stops an
  arm whose quality is clearly worse than its parent's (a one-sided test
  on the stratified estimate, alpha 0.05 split over looks at 12, 24, 48, …
  judged items), and — under the quality objective — an arm whose first
  targeted eval can no longer end better than its parent even if every
  item still to judge went its way (`futility`). Under speed and cost its
  timing rules apply as in screening. Under quality an arm is not timed
  (unless it swaps the model), so a timing rule you give it has no pairs
  to read. Its latency and cost per request still show on its record and
  its rows, read off the stored eval runs. An arm's own
  `stop_rules` (optional) are merged over these; set one only with a
  reason. A dollar cap is not a stop rule: it is the item's `max_usd`
  (below).
- **Every measured candidate has a spending cap.** Set
  `max_usd` on each experiment item and each screening candidate, with a
  one-line `budget_reason`: what finding is worth that much ("the p0 eval,
  two failure classes: worth a full split" — not "enough to finish").
  Price it from your input's `measurement_prices`: `drive_usd_per_request`
  (the baseline model's median cost per request on this task),
  `per_eval[].judge_usd_per_item` and `full_measurement_usd` (one full
  measurement of that eval: its train items × (drive + judge)), and
  `timing_usd` when timing applies. A candidate on another model costs its
  own model's price: a screened one carries `cost_per_item_usd` and
  `expected_full_usd` in its result. Without `max_usd`, code sets
  min(1.5 × the expected full measurement, $20, 10% of the remaining run
  budget), re-priced after each chunk at the candidate's own cost
  (`measurement_prices.default_budget_usd` is that default for a full
  measurement now). Code clamps any value to `hard_max_usd`: min($60, 25%
  of the remaining run budget). A candidate whose next chunk would pass its
  cap ends CAPPED — `— CAPPED (capped at $X after n items: inconclusive —
  net +a/−b so far)` on an arm's record, `SCREEN CAPPED: …` for a
  candidate. Capped is NOT a dead end and NOT a failure: nothing was
  refuted. Its judged rows are kept. To go on, plan the same rc again
  (`work.existing_rc_id`) with a larger `max_usd` and a reason that says
  what the capped rows showed; the stored rows are not paid again.
- **An arm can end `— UNVERIFIED`**: it was measured and analyzed, and
  fewer than 3 items differ between it and its parent on the primary
  target (or fewer than 3 had room), so train shows no win and no loss.
  Its `verdict: unverified: …` line gives the counts. It is not refuted
  and not a dead end: the idea is untested at this size. Do not plan the
  same change on the same items again. Plan it where more items can
  change: a target eval with more failing items, or a change with a
  larger predicted effect. An arm unverified on train is not a successful
  verdict, so it is not a merge ingredient.
  `references/improving_agents/playbooks/a-few-items-carry-the-signal.md` of the
  `references/improving_agents/index.md` skill has the order.

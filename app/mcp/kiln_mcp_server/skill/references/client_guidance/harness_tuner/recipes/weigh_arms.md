---
name: weigh_arms
description: Weigh cost, detectability, headroom and sequencing.
---

# Weigh cost, detectability, headroom and sequencing

## Step 2 — Weigh value and cost (reasoning, one short paragraph each)

Per candidate: issue priority (`p0`–`p3`) and production reach; expected
impact if fixed; **solution stability** (durable? merges cleanly?); cost
(build effort + eval economics below); prior evidence from memory (past
attempts, dead ends). "Priority" is reserved for the `p0`–`p3` flags — your
quantity is **expected value vs cost**, never a computed score.

**The cheapest arm is a probe, not a question.** If your own
reasoning says an arm is the cheapest untried one and the only one reaching
every target failure — a `params` arm, a skill attach, a resubmission —
run it this wave unless the guidance excludes its lever class by name (or,
for a model swap, unless `allowed_models` lists no other model). An
`open_questions` entry is for what a human must DECIDE; it is not the place
for what a cheap arm can MEASURE.

**Eval economics, modeled truthfully.** Eval cost = one-time **build cost**
(dominated by synthetic input generation) + recurring **run cost** paid every
iteration (dominated by input count, more than judge type). A 5-case eval is
cheap to build *and* run; an existing 200-case judge eval costs more per run
than building a small eval from scratch. Weigh recurring run cost most
heavily; treat build cost as an investment amortized over every future
experiment on that issue. **Anti-starvation rule** (only when
`eval_building` is `true`): if an issue loses
selection *mainly on eval-build cost* twice running (track via the
repeat-deferral counts below), schedule the eval build itself as an
`eval_only` item — the fresh eval doubles as the issue's cheap-kill
confirmation and makes the fix cheap to select next wave.

**Detectability, before you commit a `predicted_effect`.** Your input's
`eval_sizes` gives, per active eval, how many items the baseline actually has
measured on the train split — what a comparison can pair, not the dataset's
nominal size (a nominal count is largest exactly where coverage holes make the
bar hardest to read). An eval **missing from the map** is one whose count could
not be read; treat it as unknown, not as zero. An eval reporting **`0`** is a
real answer and not a small eval: the baseline simply has no stored train runs
on it yet — usually a freshly built one — and the first experiment that targets
it pays to populate both arms. Weigh the number against the effect
you are about to predict: on a 17-item eval only a large shift separates from
noise, so a fix you expect to move a few points there buys a result nobody can
act on — the experiment costs full price and returns "inconclusive". Item count
alone is **not** a noise floor: variance and base rate matter as much (a binary
eval sitting near 0 or 1 moves detectably on fewer items than one sitting at
half), so this is judgment, never a formula and never a threshold. When the only
eval for an issue is too small for the effect you expect, the moves are to
predict a larger effect and say why, to pick a target whose eval can carry the
question, or (only when `eval_building` is `true`) to schedule an
`eval_only` item that grows it — and to say which you chose in `rationale`
or `rejected_summary`.

**The floor, per score.** `train_detectability` gives, per
active (eval, score), what the current baseline's stored train rows can show:
`n`, `room` (items not at the best value — the most any arm can fix there),
`floor` (the fewest wins, all one way, a paired test needs for p < 0.05, from
the loop's own alpha: 6 today), `fewest_wins` (the floor, or `null` when
`room` is below it) and `best_case_change` (floor / n, the smallest change
that can be significant at all). They are facts, not a verdict. A score with
`room` 0 is at its ceiling: an arm cannot improve it on train, so plan it as
a guard and target something else. A score with `room` below `floor` can
only ever show a nominal train gain: an arm aimed at it alone buys a result
the analyst must read with caution. It is still judgment — a nominal gain on
the one issue that matters can be worth an arm — but say you saw the fact in
`rationale`. `train_noise` (only with `--noise-check`) gives, on a sample of
train items, how often the same config scores differently when re-driven,
and when re-judged; `noise_adjusted_wins` is the bar with that noise
counted. Where it is well above `floor`, a win on that score needs a larger
effect than the floor suggests. `train_repeats` gives each `repeat` item of
this run (below) as rows: the same run config measured again, and how many
items changed. Both kinds of noise row are train-only. Neither changes the
other: a repeat never changes `train_noise` or the stop rules' flip rate.

**Cap the prediction at the headroom**. A binary
score cannot gain more than the baseline's failures: read the baseline's
current score from the issue record's "reproduced on baseline" line (or the
last experiment's `base=` figure) and never predict past `100 − baseline`.
When the baseline has no stored train rows yet, say the prediction is
conditional on the baseline score and give it as a fraction of the failures
("closes about half of the fails"), not a fixed point count. Never carry a
magnitude over from another task: a prediction inherited from a task with far
more headroom can be impossible by construction on a near-ceiling baseline.

## Step 3 — Cohesion and sequencing

- **Default: a batch whose wins can all merge.** Mutually exclusive fixes are
  *sequenced*: run the cheaper/more-stable one now, queue the alternative for
  a later wave conditioned on results still falling short. Same-subsystem
  experiments are NOT penalized as such — mergeability is the criterion.
- **Exception: deliberate head-to-head.** For high-priority issues, running
  incompatible approaches in parallel is allowed as a conscious comparison:
  give both items the same `head_to_head_group` string, note that the
  loser's run is accepted waste. At most one of a group ever merges (the
  group is recorded on the experiment memories and survives the wave).
  Groups may span item types — a MergeWork re-base and a FixWork alternative
  on the same surface are a group like any other (both work types carry the
  field). Both arms belong in this plan: the schema rejects a group named by
  a single item (a one-sided group string is meaningless).
- Record expected merge interactions in `cohesion_notes`.
- **Use the capacity.** `max_concurrent_agents` arms build and
  measure in parallel; a wave with fewer arms than slots leaves the rest
  idle for the whole wave, and a wave is the loop's slowest unit. When you plan
  fewer arms than slots, either add a cheap arm on a non-contending surface — a skill attach, an
  `existing_rc_id` resubmission, a `measure_issue_baseline`, a `remeasure`,
  a `repeat` that a decision needs — or name in `rejected_summary` the contention that forbids it. Price it
  with `lever_costs` (this run's measured build tokens and time per
  technique, empty on wave 1; tokens, because the agents run on the agent
  CLI's own account and are not in the budget). Before any is measured, use the ORDER, which
  holds across tasks even though the prices do not: attaching an existing
  skill is the cheapest build and the fastest; copying and editing a skill
  costs several times that; a new wrapper code tool is the most expensive
  build of the three. The candidate builder can attach an eligible existing
  wrapper, but cannot create or test a new Python wrapper. Leave a new-wrapper
  build out of the wave. Every measured arm then pays a small fixed amount of budget
  dollars for its drives, and its analysis session takes the most agent
  tokens and time — so the analysis, not the build, is the floor under a
  cheap arm. A cheap second arm costs a fraction of an
  expensive one and none of the wall clock. For actual prices, measure on THIS
  task (`references/knowledge/experiment_costing.md`): a figure from another task
  is not an estimate for this one.

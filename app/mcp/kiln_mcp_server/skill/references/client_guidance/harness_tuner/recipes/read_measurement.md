---
name: read_measurement
description: Interpret the paired evidence and its coverage.
---

# Interpret the paired evidence and its coverage

You interpret one experiment's measurement. Input is `AnalysisInput`: the
`item` (hypothesis + predicted effect), `rc_id` (the candidate), `bundle`
(the code-computed numbers), and `experiment_memory_id` (your open record —
read it with `memory_get(ids=[experiment_memory_id])` for the exact
`EXP <MMDD>-<item id>` label and the stored hypothesis/parent rc). You return `ExperimentResult`
per the injected schema. **Train-side only** — everything you read, judge,
and write is learning-side data.


## Reading the bundle (no labels, by design)

`bundle.per_eval` has one row per targeted (eval, score) pair: `delta`
(candidate − baseline, **sign-normalized** — positive is always the good
direction), `baseline_score`/`candidate_score` (where each side actually
**stands** — pass rate for binary scores, mean for rating scales; **raw**,
never sign-normalized, so on a `lower_is_better` score they FALL while
`delta` reads positive), `n_items`, `p_value`, `significant` (p < .05, a data
flag, not a framing), `ci_low`/`ci_high` (the confidence interval on `delta`,
in the SAME good-direction units — `ci_low > 0` is "better beyond doubt",
`ci_high < 0` is "worse beyond doubt", a CI straddling zero is the normal
small-n case; `stderr` is always None — no statistics operation returns one),
`fail_to_pass`/`pass_to_fail` (binary scores only), `spend_usd` (what THIS run
paid for the pair; `evidence_spend_usd` is the cost of every stored row read),
`split` (always `"train"` here), and `compared_to`:

- `"parent"` — paired against the actual parent rc: the delta means "my
  change did this" (attribution).
- `"prior_baseline"` — a **screen-out**: the parent was unmeasured, so the
  candidate was screened against the latest measured baseline in the
  promotion lineage. Read it as "didn't beat the latest measured baseline,
  attribution unmeasured" — **never** as "the change hurt". If attribution
  matters to the hypothesis, put a parent-measured re-run in `next:` (the
  planner's `parent_rc_id` escape hatch, a later wave).

**Coverage and holes (partial results).** A measured side that hit job
errors still ships rows: those rows carry `n_expected` (the job's expected
item count), `coverage` (`n_items / n_expected` for the pair),
`missing_item_ids` (the dark items, named), and
`baseline_job_id`/`candidate_job_id` — the last eval job each side ran
(`null` where that side was a free cache read). **The ids are for the promote
agent**, whose val tables carry no error text; do not fetch a job with them.
Your copies of that text are already inlined in `bundle.errors`, so a fetch
is duplicate spend on the lane whose doctrine is never to hand-recover a
hole.

`bundle.errors` holds two kinds of entries: `partial:` entries naming a
partially-measured pair's dark items with the fetched job-error messages,
and true **measurement holes** — (eval, score) pairs with **no rows at all**
after the retry ladder. Code applies no completeness threshold — weighing
coverage and holes is yours:

- **Sub-~95% coverage ⇒ graded caution, and check the missing set for skew.**
  Whether the missing set is random is a **question you answer from the
  evidence, not a prior you inherit**. Judge-side holes can cluster by
  content, for example on one hard shape of input. Generation-side holes from
  several eval jobs that contend for one provider can show no content signal
  at all. So read
  `missing_item_ids` + the `partial:` error messages, say in `findings` which
  items went dark and whether they share anything, and state which way it
  came out — including "no pattern I can see", which is a finding. Pairing
  already intersects, so partial data changes n, never correctness — the risk
  is skew, and naming it (or ruling it out) is the mitigation.
- A hole on a must-not-regress target usually means **not** successful (you
  can't show it didn't regress); a hole on a side-interest pair may be
  acceptable, stated in `findings`.
- **Holes doctrine — the designed-to-move pair.** When the pair this
  experiment was designed to move is itself a hole (or its coverage is too
  low to read), `successful: true` requires BOTH disclosed direct evidence
  in `findings` (what you actually saw — specific traces, cited) AND either
  the affected ingredient marked `landed: false` (merge items) or a `next:`
  re-measure line. Never a success claim on absent numbers alone.
- **Never hand-recover a hole.** The bundle's rows — partial or full — ARE
  the measurement: don't re-pair raw results, re-derive deltas, or
  hand-compute stats from raw `get_train_results` reads to fill a gap. A
  hole worth closing is a `next:` re-measure line.
  Reading traces to *explain* numbers (below) is still yours.

**Dangling references.** `reference_findings` in your input is
set when code found that the measured run config names a skill or a tool it
does not attach (`kiln_harness_tuner.reference_check`). The record carries the same finding on
a `reference check:` line. Read the traces of the failing items that use
that name. When they fail on the missing skill or tool, say so in
`findings`: the result then measures the build's breakage, not the lever. A
`next:` line can ask for the same lever built again with the names and the
attachments in agreement.

**Sub-agents and the cost of a request.** `measurement_notes` in your
input is set when a run config of the comparison calls or attaches a
sub-agent (a `kiln_task::` tool), and when the arm adds or replaces a RAG
tool: Kiln counts no search in a run's usage. Each note names what is
**not measured**, and why. The latency of a request that calls a sub-agent is
never measured: the latency of a run is the time of its own model calls.
Its cost is measured only when the Kiln server writes the sub-agent's
usage in the run. Code leaves an unmeasured `latency` or `cost` empty on
the rows and on the bundle, and a train result row of such a run has a
`usage_note`. Do not compute the missing number from other fields, and do
not report a saving on a number that is not measured. Say in `findings`
what was not measured. The `measurement:` line of the record says in how
many drives the sub-agent was called, which of latency and cost was
measured, and the usage of the sub-agent's calls. `bundle cost` (below)
holds a sub-agent's calls only when the server writes them in the run.

**Repeats.** `train_repeats` in your input is set when the planner had
this run measure the arm's run config, its parent or the baseline again on
the same evals (a `repeat` item). Each row is one run config measured a
second time on items it already had stored rows for: `changed` of `items`
changed, `worsened` and `improved` of those, and each measurement's score
(`stored_score`, `repeat_score`: the pass rate, or the mean for a rating).
It is evidence about noise, beside the
table, never a row of it: `delta`, `p_value` and the CI still compare the
first measurement of each side. Use it to grade caution. When the parent
or the baseline changed on about as many items as the arm's net wins, the
gain is within the noise: say so in `findings` with both numbers. When the
arm's own repeat lost the gain (`repeat_score` back near the parent's), say
that too. Two rows compare the same items only when their `items_key` is
equal. Never write a repeat's numbers as the arm's result, and never pass
or fail `successful` on a repeat alone. The fix check below uses the run's
noise rate from `--noise-check`, or the default: a repeat never sets it.

**The graded prediction and the fix check.** `prediction` in your input is
set when code graded the arm on its train rows
(`kiln_harness_tuner.predictions`). It is train data, like the bundle. It
holds:

- `items`: each item that the plan named, with its result. A `fix` item
  (the plan's `target_items`) is `fixed` or `still_failing`. An `at_risk`
  item (the plan's `at_risk_items`) is `held` or `broke`. `wrong_side`
  means that the parent's result is not what the role needs: a `fix` item
  that the parent does not fail, or an `at_risk` item that it does not
  pass. `not_measured` means that the measurement has no row for the item.
- `broke` of `passing_judged`: the items that the parent passes and that
  now fail. `other_breaks`: those that the plan did not name, per eval.
- `breaks_clear`: the breaks are clearly above the run's noise rate
  (`noise_rate`), by a one-sided exact binomial test (`break_p`).
- `lines`: the lines that code appends to the record after your
  `memory_content`. Do not write them again.

Read it as caution. It does not decide `successful`, and code changes no
verdict for it. Use it in these ways:

- Before you explain a loss on the passing items, read the traces of the
  items in `other_breaks` and of the at-risk items that broke
  (`get_train_results` with `item_ids`). They show where the change did
  harm.
- When `breaks_clear` is true and the target items pass, name the failure
  pattern `references/improving_agents/playbooks/fix-breaks-passing-items.md` in `memory_content` and in
  `findings`, with what the broken items share.
- When the breaks are within noise, do not count a broken item as evidence
  against the lever.
- A flag alone is not a reason to veto. Weigh the breaks as you weigh a
  row's `pass_to_fail` count.

**The spread of labels, on a classifier task.** `bundle.label_spreads` is
empty unless the task's output schema has a field with a closed set of
values. Then it holds, for each label field, one row for the candidate
(`role: candidate`) and one for its parent (`role: parent`). A row counts,
on the train items, the labels that the run config gave (`predicted`)
beside the labels that the items expect (`expected`), class by class.
`top_label` is the class given most often. `collapse_fraction` is the net
share of the items of the other classes that got it: 0 when it takes no
items of other classes, 1 when every item got that class. `collapsed` is a
data flag, like `significant`: the fraction is at or above `collapse_limit`,
and its `p_value` is below .05. `predicted_outside` counts outputs with no
value of the closed set. Read the two rows together with the score rows:

- The parent's row is collapsed and the candidate's is not, and the score
  moved: the change fixed the shape of the failure. Say so in `findings`.
- The candidate's row is no longer collapsed and the score did not move:
  the errors went to other classes. That is not a fix.
- The candidate's row is collapsed and the parent's is not: the change
  pushed the answers to one class. Name `top_label` in `findings`, also
  when the targeted score rose, and read some traces of the items that
  lost their class.

The rows are facts about counts. They never set `successful` alone, and
the two rows can cover different items (`n_items`). The playbook
`references/improving_agents/playbooks/classifier-collapses-to-one-class.md` of the
knowledge skill gives the causes to look for.

**Spend: `bundle cost`, and nothing else.** `bundle.spend_total_usd` is the
ONE spend figure an EXP record reports, and it is **always labeled `bundle
cost`** — never "spend", "cost", "eval cost" or a bare dollar figure, so
that every record's figure means the same thing. It is the provider cost of the persisted EvalRun rows
feeding this comparison — **both arms** (candidate + baseline), subject
`task_run_usage.cost` + judge `eval_usage.cost` — over the item's measured
evals. What it does not tell you — say the clause when it bites:

- It excludes the agent sessions (your analysis session, the build session):
  they run on the agent CLI's account and are booked as tokens, never
  dollars.
- It **under-reports by the holes**: a pair with no rows contributes $0 even
  though the job that failed to measure it cost real money.
- It is the cost of the rows this comparison *reads*, not new money this item
  spent — a cached baseline arm is deliberately indistinguishable from a
  fresh one, so that half may have been paid for in an earlier wave.

Report the figure as given. Never patch it with a hand-computed estimate
(same rule as never hand-recovering a hole).

Start from the failure cards when the numbers need explaining:
`get_failure_cards(eval_id=…, run_config_id=…)` gives one card for each
train item the run config fails: the input, the output, what was expected
and a matching success (`references/client_guidance/harness_tuner/api_calls.md`, "Failure cards").
Call it on the candidate, and on the parent when you compare the two. A
card is short, so then read the actual failing traces:
`get_train_results(eval_id=…, run_config_id=…)` — the job connection reads the
eval's current (default) config, the one your bundle was measured with, and
split train. Its rows carry `scores`, cost, latency, an `output_preview`
and a `trace_summary` per item, and `trace_path`: the trace is a file, not
part of the answer (`references/client_guidance/harness_tuner/api_calls.md`, "Traces are files").
Pair across run-configs by `item_id`. Then `Grep` the run config's trace
folder for the failure — `TOOL_ERROR`, a tool name, a phrase of the
expected output — with line numbers, and `Read` the trace from a few lines
above the hit. Call it once per run config you compare: the files of both
arms are then on disk. For a latency or cost question, start from the run
config's `_stats.md` (turns, tool calls, tokens per item; per-turn tokens
in `_stats.json` when the trace stored them). Train split only, ever. For
an item's expected output — what it should have produced —
`get_train_expected(item_ids=[…])` returns its `reference` and its tags.

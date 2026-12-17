---
name: report_template
description: The report structure and evidence expected by the report-writing job.
---

# Round report template

```markdown
# Kiln Harness Tuner round report — <task name or id>, <date>

**Guidance:** <verbatim kickoff guidance>
**Exit:** <exit_reason, in words> · **Spend:** $<spend_total_usd> · **Waves:** <n>

> This report labels training evidence and validation measurements by split.
> Setup checks split membership for overlap. The task owner measures test
> scores independently after tuning.

## Setup
<only when `run_status.setup` says something happened or
`run_status.unloadable_evals` is not empty: issues seeded for new evals,
bindings repaired, `UNMEASURABLE:` flags, evals left out because Kiln can't
load them, and anything needing a human (unbound issues, how the baseline
was picked). Drop the section on a warm run that seeded nothing and left no
eval out.>

## Outcome
<2–5 sentences: what changed, headline val summary of the final promotion(s),
baseline lineage old → new. If nothing promoted, say what pooled instead —
and when the gate returned a decision, every candidate it passed over is
stamped `— REJECTED AT VAL`, so that rc returns only inside a different
combination, never re-run as-is. In a `promotion_skipped` wave, the gate
stamps no candidate: those wins are freely re-nominatable. A candidate in a
wave's `pooled` is not stamped either: its val evidence had holes, so it
was not judged. The exception is a wave's `rejected_incomplete`: code
stamped those rcs `— REJECTED AT VAL` whatever the gate decided, also in a
`promotion_skipped` wave, so they are not re-nominatable as-is.>

## Promotions
<Include waves with `promotion_applied` true. For older reports, describe an unconfirmed nomination when the saved status lacks proof that the baseline changed. Per promotion: winner rc, its experiment, the rationale/val summary,
regressed issues flagged (reopened), and the winner's latency and cost per
request against the baseline: the `latency.median_ratio` and
`cost.median_ratio` of its val rows in the supplied validation summary (read off the
stored eval runs). If `median_ratio_unbounded` is true, report the increase from zero cost as “unbounded.” "None" is a valid
section. Then one line per entry of `gate_blocks`: the run config ID and the number of blocking reasons.
Never leave a block out: it is the one gate outcome that says a prompt
copies an eval.
List any `deferred_fixes` with the incumbent they were compared with and the condition for reconsidering them.
For `grounds: "reviewed_fix"`, report the predicted train fixes and the inconclusive val gain. Give the paired counts or interval and keep the issue open.
A promotion whose decision has `grounds: "design"` was made on a tie: the
evidence step chose no winner, and code promoted a candidate whose
technique (`technique_id`) says `Keep it.` because val showed no loss on
any eval, on cost or on latency. Label it "on design grounds (a tie on
val)", name the technique, and say that its val numbers show no gain. Do
not count it as a quality improvement in Outcome. It closed no issue.>

## Experiments, by wave
<per wave: one line per item — label, its lever when the arm changed the input transform (its experiment record then has an `input transform:` line: write "lever: input_transform" and what that line says about the change and whether it was applied), `change.summary` when the item carries a `change` (the build agent's structured what-changed block — cite its `changes` entries when the outcome turns on one of them), outcome numbers (from memory_overview),
or the failure class. Include rejected_summary highlights and tripwires.>

## Issues moved
<FIXED (with citations) · reopened at promotion · WONT_FIX (not reproduced /
deliberate) · still open, worth the next run. A `smell` issue whose last
lines hold `no longer shown on baseline <rc>` was closed by code because
that baseline no longer shows the smell: say so, and do not cite an
experiment for it unless the record names one.>

## Open unknowns & assumptions
<each OPEN: record raised or still standing: question, default assumed, what
it gates, re-ask condition. The questions to the owner (`owner_questions` in
RunStatus) are listed by code in a "Questions for the owner (code-computed)" section after
your markdown: name how many were answered and how many stayed open,
point at that section, and never restate its options.>

## Spend
<narrate: both lanes named with what they mean (API keys $ = real money today,
and the only spend the budget counts; the agent lane = the agents' tokens,
`agent_tokens`, a rough count on the agent CLI's own account, never in the
budget — name it in tokens, not dollars),
notable line items (expensive evals, val passes), anything unusual. Code
appends the appendix after your markdown — the budget/elapsed/exit header
and the per-source × per-lane table — point at it, NEVER rebuild it or
arrive at a number of your own (Hard rules).>

## Speed
<only when `run_status.objective` is "speed" or `speed_results` is not
empty: say what the run did for speed — which gate promoted a faster
config, which candidate was clearly faster but lost quality, which was not
clearly faster. Code appends a "Speed (code-computed)" table with the paired
val numbers (median and p90, both arms, the ratios, the sign test): point at
it and never restate or re-derive a latency number. Speed sits beside
quality, never instead of it: name the quality outcome of every promotion
too. Val-grade, like every gate number. A screening survivor under speed
or cost is a bound, not a verdict on quality: quote its
record as "lost k of n baseline passes, no loss rate above X% at 95%" and
never as "quality held" or "quality-neutral"; its fixes of baseline
failures are noise-level and do not offset a loss. A val split of a few
hundred paired items or fewer cannot rule out a drop of a few points, so a
promotion is "no clear loss", never "no loss". When the run screened candidates, point at the
"Screened candidates: trade-offs (code-computed)" table and name the
cheapest or fastest rows with what they lost (see `screen_results`).>

## Suggested next steps
<first, each defect outside the harness that the owner must fix (see the
"Fix elsewhere: defects outside the harness (code-computed)" section); then,
from the experiments' next: lines, pooled unmerged wins (say which are
val-rejected: ingredients for a different combination, not re-runs), starved
issues, each promoted change whose hypothesis says "not in the knowledge" (a
candidate for the knowledge system), and issues that no existing eval measures. Refer the owner
to the "Issues with no eval (code-computed)" section to add coverage in Kiln.>
```

Adapt sections to the run (drop empty ones, keep the number-provenance
banner) — the template is the default shape, not a form.

See `references/knowledge/train_val_test.md`.

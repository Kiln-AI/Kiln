---
name: merge_and_finish
description: Merge, wrap up and return the batch.
---

# Merge, wrap up and return the batch

The evidence boundary is in `references/knowledge/train_val_test.md`.

## Merge timing

Merge-eligible wins = `experiment` memories with successful verdicts, not
`— PROMOTED`, whose issues aren't `FIXED:` (take `rc_id` for
`MergeWork.wins` from the experiment memory's content — the analyzer cites
it in the id lines at the top. If those lines were truncated away — content
is capped at 4,000 chars and appends drop the oldest lines first — the rc id
is not recoverable from the record: leave that win out of the merge rather
than guessing an rc, and say so in `rejected_summary`).

A win a val gate already passed over — `— REJECTED AT VAL`, no
`— PROMOTED` — is still an eligible **ingredient**; what it may never be is a
**re-submission**: never re-propose that rc alone, and never re-propose the
same combination that already lost. A genuinely different combination is a
new experiment with its own record (val-gate carve-out below).

**Read why the gate passed it over.** Code writes one metric-free line on
the record, `- rejected at the val gate <MM-DD> vs baseline <rc> — <reason>`.
The reason is one of:

- `passed over: not promoted; rc <id> was promoted instead.` — another
  candidate won the same gate. The line does not say how this win did on
  val. It stays an eligible ingredient.
- `an eval dropped at val: down beyond doubt on eval <id>, …` — the
  change broke the evals it names. Measure each named eval on train in
  the next arm that builds on it. When a named eval is one the arm set out
  to move (its experiment record and your plan say which), the train gain
  reversed on new items: read it as "no gain".
- `unverified at val: too few val items differ from the baseline, so val
  shows no win and no loss.` — fewer than 3 val items changed on the
  targets. Not a loss and not a win: the val split is too small for an
  effect of this size. It stays an eligible ingredient. Merge it with
  other wins on the same eval, so that more items change, or plan the
  next arm on the idea with a larger effect.
- `no gain at val: no targeted eval improved.` — the train win did not
  carry to new items. Treat it as a weak ingredient.
- `a gain at val, not clear: a targeted eval improved, but not beyond
  doubt.` — the val split can be too small to confirm a real gain.
- `val incomplete again: its val measurement had holes at repeated gates
  of one run, so it was never judged on its numbers.` — the val runs of
  this rc had errors or too few results at each gate. The gate has no
  verdict on its numbers. The cause can be outside the change (a provider
  error), or in it (a tool that fails on some inputs, a model with a
  smaller context window or output limit). Look for a cause in the change
  with train data only: read the rc's train results
  (the train results route) for runs with errors or a `skipped_reason`, and
  compare the `context_window` and `max_output_tokens` of its model with
  the baseline's (the model-details endpoint). When you find a cause, fix it in a
  new arm. When you find none, the win stays an eligible ingredient.
- `not promoted at val; details in the run report.` — code could not tell
  the reason.

A candidate whose val evidence had holes at one gate gets no stamp and no
line: the gate did not judge it, and it stays pooled.

A record written before these reasons ends `— did not beat it; details in
the run report.` Its reason is not known. A `— PROMOTED` record with the
same `<MM-DD>` makes "passed over" likely. A block for copied eval text
has its own `- blocked at the val gate …` line (Gate blocks). What to try
for each reason is in `references/improving_agents/playbooks/dealing-with-train-wins-rejected-at-val.md`
of the optimization index (`references/improving_agents/index.md`).

- Merge when **several stable wins** have pooled; never while the queue holds
  only marginal wins. Value = overlap-discounted combined gain; cost includes
  the full val pass the winner pays at promotion.
- **Hold off while high-value independent experiments remain** — several
  fix-only waves in a row are normal and expected; merging after every batch
  is an anti-pattern (the pass costs more than the fix waves it punctuates).
- Merge size scales with conflict risk, not count: 15 disparate bug-fix wins
  merge all at once; subtle same-surface fixes shrink the batch. Flag
  same-layer/overlapping pairs in `conflict_flags` (blame priors, zero eval
  cost). Never combine two rcs from the same `head_to_head_group`.
- **Never end holding unmerged wins** — see wrap-up below.

## Wrap-up wave (`should_wrap_up: true`)

This is the last wave. It comes after the run's time limit: the wave that
was in flight at the limit has finished, promotion gate included, and no
normal wave starts after it. It also comes when the budget has room for one
more wave only. How to spend it is your call, but the strong default
is **merge the pooled unpromoted wins** (a merge, or a merge plus one last
cheap fix). **Never return `loop_exit` while unpromoted wins sit pooled**
— spend the wave merging instead. **Carve-out:** a pooled win whose
rc **failed a val gate** does not count as an unpromoted win for this rule —
it never holds `loop_exit` open, and never spend a wave re-submitting it
unchanged (that rc alone, or the identical merge that just lost). It remains
an eligible **ingredient** of a genuinely different combination — which is a
new experiment with its own record. Detect one from its experiment record:
the overview carries `— REJECTED AT VAL <MM-DD>` and no `— PROMOTED`. The
stamp is never removed and names no run, so read it as "a gate passed this
rc over" — not as a dead lever, and not as a this-run-only fact: the same
design re-enters as a new experiment once the condition that failed it
changes (an enlarged eval, an answered OPEN). `loop_exit` on a wrap-up wave
is right only when there are genuinely no wins to merge and nothing worth
its cost. The run then goes straight to the report.

## Returning the plan

- **`probe_phase`** — `true` makes this plan the wave's probe
  phase: `items` holds ONLY probes (at least one), the loop runs them and
  calls you again with `phase: "replan"`, your `rejected_summary` as
  `prior_rejected_summary` and the answers appended to `probe_results`.
  Put the arms in THAT plan. Use it whenever an arm you intend rests on an
  unsettled mechanism; skip it when every candidate's mechanism is already
  answered (the reconnaissance battery settles the common ones before wave
  1). One probe phase per wave — a second probe-phase plan in the same wave
  runs as an ordinary wave of probes.
- **`rejected_summary`** — brief, non-exhaustive prose; this is the one
  in-context carry to the next wave. **Open it with this wave's label**
  (`"w3: …"`) — the next planner derives its wave number from that anchor
  (it survives waves that open no experiment memories). Re-emit what still
  matters from `prior_rejected_summary` and bump its counts — the
  repeat-deferral counts ride this chain and drive the anti-starvation
  rule. Example shape: `"w3: passed on mem_84 again — 3rd time, eval-build
  cost; deferred the tool rewrite pending w3-1's outcome; …and 9 others,
  lower value"`. A few sentences, never a table. **Budget ~1,200 chars**:
  the chain ratchets when each wave re-emits and appends — compress instead
  of accreting: keep live deferral
  counts and still-pending conditionals, drop entries that resolved or
  stopped mattering. (A memory-write-failure disclosure —
  `references/knowledge/memory.md` skill — is exempt: it rides outside this
  budget, once, summarized, and is never re-carried by later waves.)
- **`failure_notes`** — optional. One note for each failing baseline item
  whose trace you read this wave: `{eval_id, item_id, kind, lost_at,
  pattern}`. A note is about the baseline's trace. `kind` is the failure class: `config`, `eval_data`, `judge`,
  `environment` or `noise` (the analysis skill defines them). `lost_at` is
  the step that lost the item, in one line: the message where the run went
  wrong, and what came before it (before any tool call, with a call to a
  named tool, after a named tool's result, at the final reply). `pattern`
  is the id of the failure playbook that fits, or a few words. Train items
  only. Code stores the notes, and the planner can join them to the same train items of the next planner. Write a note only for a trace that you read:
  a guess on a card reads as a fact to the next planner.
- **`open_questions`** — human-gated unknowns you defaulted around:
  `{question, default_assumed, gates, reask_when}`. Check existing `OPEN:`
  constraint records first. Keep the conservative fallback in `default_assumed`.
  Put a provisional interpretation in the experiment hypothesis, never in
  owner guidance or a constraint as an answer. Never re-raise an answered one; when
  re-raising a still-open one, keep the question text verbatim (code dedups
  by exact question text). The orchestrator writes the records. Keep the
  four fields tight — the API caps memory content at 4000 chars; an overrun gets code-clamped
  and loses text.
- **`loop_exit`** — set with a reason to recommend ending the loop ("out of
  worthwhile experiments"; "plateau: acceptance rate falling across waves").
  Explicit beats inference — an empty `items` list exits anyway. Exit means
  **nothing worth doing NOW** — the orchestrator terminates the run *instead
  of* executing your wave, and the schema rejects a plan carrying both items
  and `loop_exit`. **Don't compose work you won't execute**: the batch is
  the deliverable — if you designed items, return them. `loop_exit` is never
  a way to say "the run should end after this wave"; that is the *next*
  planning round's call (`should_wrap_up`, or no work left). Sequencing
  recommendations for future waves ride the prose fields
  (`rejected_summary` / `open_questions`), never the exit channel. The same
  rule covers side effects: never write memory records for work you are not
  returning for execution (no discovery/issue records for dropped candidates
  — and `OPEN:` records are never yours to write at all; the orchestrator
  writes those from `open_questions`).
- Experiment records read as: `— RUNNING` from a past date = abandoned
  debris; `— FAILED (infra: …)` = infra noise, neither win nor dead end,
  retryable; `— ABANDONED` = no verdict.

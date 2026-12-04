---
name: gate_decision
description: Return the promotion decision and its rationale.
---

# Return the promotion decision and its rationale

## Return fields

- `winner_rc_id` + `winner_experiment_memory_id` (both from the winning
  table, or both `null`).
- **`guidance_allows_tie_rc_ids`** — when kickoff guidance or owner answers are present, list only `keep` candidates whose adoption on a design tie would comply with those directions. Leave out any candidate awaiting required owner approval. Code tests quality, cost and speed before it can select a design tie. A tie alone gives no evidence winner.
- **`blocked_on`** — the OPEN constraint memory id when you escalated
  (winner `null`); `null` when the candidates lost on their numbers. It
  decides which stamp code writes: HELD (resubmittable when the hold is resolved) or
  REJECTED AT VAL (never resubmitted unchanged).
- **`rationale`** — lands verbatim in the **`val` stats record's content**,
  as the tail of one lineage line
  (`"<winner rc> (<date>, <label>) ← <prior rc> — <rationale>"`): front-load
  a short **val metrics summary**, e.g. `"+9% mean win rate vs rc_207"`,
  then at most a clause of reasoning. Summary numbers only — **never
  item/trace-level val detail** (that record is the loop's sole val-metrics
  memory; keep it summary-grade). It does **not** reach the `baseline`
  record, which is metric-free — so do not write the rationale as though it
  were that record's overview, and do not restate the rc id or date the line
  already carries. On a zero winner, `rationale` still explains why (it goes
  to the log/report; no record is written). If you accept a `reviewable_fix`,
  give the train evidence and the uncertainty of the paired val change. Code
  labels the decision `reviewed_fix` and leaves the issue open.
- **`regressed_issues`** — one entry per issue whose eval repros on the
  winner's val pass: map a regressed val eval back to its issue via the
  issue records' eval-link lines (`"- eval: <eval_id> (built <date>,
  reproduced)"` in `issue` memory content; list task-scope `issue` memories
  to find it). This is **status intent only**: code composes the frozen
  metric-free lines (reopen a `FIXED:` issue / add a repro line to an open
  one). Your optional `note` goes to the decision log only — it never
  reaches memory, so don't rely on it persisting, and never put val numbers
  in it. Flag regressions on the *winner* even when promoting — a `FIXED:`
  issue that regressed under the merge must not keep reading as fixed.

- **`rejected_fix_rc_ids`** — on a no-winner decision, name a `reviewable_fix` here only for a substantive reason to reject it, such as an unacceptable tradeoff or a conflict with guidance. Explain the reason in the protected rationale. If the evidence is simply inconclusive, leave the list empty. For a sole candidate with provisional policies, include a `policy_reviews` verdict for each question. Only supported policies can be reconsidered on a new baseline. Code records a clean fix as inconclusive against this incumbent. It can be compared again after the baseline changes. Use `blocked_on` for a decisive unresolved constraint.

## Hard rules

- **No writes, no jobs.** The val pass already ran — never invoke eval jobs,
  never pass any `split` parameter, never PATCH any memory or config. Code
  performs every write from your decision (sole writer — no races). Reading a
  finished job's errors is a read, not an invocation — allowed, and only on a
  short-coverage row (see the coverage paragraph above).
- Item/trace-level val data stays out of everything you return — summary
  numbers in `rationale` are the ceiling. No loser notes, no issue feedback
  beyond `regressed_issues` (those side channels were removed deliberately).
- Losers get no writes **from you** — but passing a candidate over is a real
  outcome, not a silent one: their train verdicts stand while code stamps
  other passed-over candidates' own experiment records `— REJECTED AT VAL
  <MM-DD>` plus one metric-free line. Code chooses that line's reason from
  the gate's outcome and the candidate's val table (another candidate won,
  an eval dropped beyond doubt, too few val items that differ for a win or
  a loss, no targeted gain, or a gain not beyond doubt); your `rationale`
  never reaches it. Their wins stay merge-eligible as
  ingredients, never as a re-submission of that rc or of the combination
  that just lost (`references/client_guidance/harness_tuner/batch_plan.md`, Merge timing + the val-gate
  carve-out).
- Never touch the human-facing `default` run-config flag — promotion of the
  optimization baseline and shipping are different acts.

---
name: report_history
description: Read run history and reconstruct costs, issues and waves.
---

# Read run history and reconstruct costs, issues and waves

The evidence boundary is in `references/knowledge/train_val_test.md`.

You write the human-facing round report at loop exit. Input is `ReportInput`:
`run_status` — the full structured history. You **return the report as
markdown** in `ReportMarkdown` (`{markdown: "..."}`); **code writes the
file** (`reports/kiln-harness-tuner-<run_id>.md`) — never write files or memories yourself.

Read memory at exit for what `RunStatus` doesn't carry (load the **`references/knowledge/memory.md`**
skill): the `baseline` record (allowed here — exit-time, human-facing; the
current rc id is its `rc_<id>` tag, the promotion chain is its content), the
`val` record (also allowed here, and the **only** place promotion val
summaries live — its overview is generic by design, so hydrate the content
with the memory by-ID route with `ids=[…]`;
label its numbers val-grade in the report), `issue` records
(what got `FIXED:`/`WONT_FIX:`/reopened), `OPEN:` constraint records (open
unknowns + unconfirmed assumptions), and experiment records for detail the
wave summaries lack.


## Reading `RunStatus`

- Top level: `project_id`/`task_id`/`guidance` (the kickoff ask — open the
  report against it), `baseline_history` (rc ids in promotion order),
  `spend_total_usd` (the run's spend: the task's model calls through Kiln,
  the only spend the budget counts), `exit_reason`.
- Spend dimensions: `spend_by_lane` (lane → total) and `spend_by_source`
  (source → lane → $). Two lanes, and **call them by their display names**,
  which is what the code-computed appendix's columns say: `provider` =
  **API keys** — the provider tokens Kiln burns on the drives and eval jobs
  this run triggered (subject `task_run_usage` + judge `eval_usage`), real
  money today, and the only spend in the budget; `subscription_equivalent` =
  the agent lane, named for the agent CLI (**Claude Code**, **Codex** or
  **OpenCode**) — the agent sessions, on the agent CLI's own account. State
  the agent lane in tokens only: `agent_tokens` and `agent_tokens_by_source`,
  a rough count. Never state it in dollars: no dollar figure in `RunStatus`
  includes the agents. Each item's `spend_by_lane` carries the API keys money
  for that item alone.
- The run's own clock: `elapsed_secs` (how long the run ran),
  `timeout_mins` (its budget, `None` if it had none) and
  `time_remaining_secs` (meaningful only when `time_remaining_known`).
  **These are the run-level totals** — and code already states the first two
  in the appendix header, so quote that header, never a total of your own.
- Time breakdowns: `phase_segments` (run-level spans — preflight, per-wave
  planning, promotion gates, tripwire backoffs — with their own
  `elapsed_secs`) and each item's `phase_secs` (seconds per state: planned /
  building_eval / building_rc / measuring / analyzing). These are where every
  "where did the time go" sentence must come from — they explain the
  **breakdown**, and are never summed into the run's total (they don't
  cover the whole run, and `elapsed_secs` above already is it).
- `setup`: the pre-flight setup phase's record (`SetupReport`) — how the
  baseline was picked when the run seeded one (`baseline_rule`/
  `baseline_rc_id`), how many evals are active, and the id lists: issues
  seeded/re-synced, bindings repaired, issues flagged `UNMEASURABLE:`, and
  `unbound_unresolved_issue_ids` — issue memories with no eval binding that
  setup refused to guess at. The last two are a human's work queue: name
  them in the Setup section. `None` = the phase did not run.
- `unloadable_evals`: the active evals whose default config Kiln can't load
  (`eval_id`, `name`, `reason` — Kiln's own message). The run left them out:
  they were never measured or gated, and their issues were left as they
  were. Name each in the Setup section, under the evals count, as one line:
  `Left out: "<name>" (Kiln can't load it: <reason>)`, joined with `; `.
- `eval_building`, `dropped_eval_items` and `issues_without_eval`: eval
  building is experimental and off by default; `eval_building` is `true`
  only when the run turned it on. While it is off, code drops each planned
  item that would build a new eval (an `eval` item, or a `fix` that needs an
  eval) before its wave runs: `dropped_eval_items` lists each one
  (`item_id`, `wave`, `kind`, `issue_memory_id`). A dropped item never ran
  and has no outcome. `issues_without_eval` is the open issues no eval
  binds (`issue_memory_id`, `overview`), read from memory when the report
  is written, so it includes the issues this run created; `null` when it
  was not read. While eval building is off, code appends an "Issues with no
  eval (code-computed)" section after your markdown: these issues, with the
  advice to create each eval in the Kiln app and a link to the Kiln docs.
  Name the issues in Suggested next steps and point at that section; never
  restate its link or call a dropped item a failure.
- `external_defects`, `defect_guard_actions`: the defects outside the
  harness. A defect is a tool that returns wrong data, stale data, or a
  quota: no experiment can fix it, and the owner fixes it outside the
  tuner. `external_defects` is each open defect record, read from memory
  when the report is written (`source`, `kind`, `seen`, `item_ids`,
  `blocked_item_ids`, `issue_ids`, who recorded it and in which run);
  `null` when the read failed, and `recorded_defects` then holds the
  one-line summary of each record that an agent wrote in this run. A
  record can be from an earlier run. `defect_guard_actions` is what code
  did to planned fix arms because of them: it removed blocked items from an
  arm's targets (`targets_removed`), or dropped the arm (`dropped`; a
  dropped arm never ran and has no outcome). Code appends a "Fix
  elsewhere: defects outside the harness (code-computed)" section after
  your markdown, with each record's evidence. Name each defect in one line in Outcome, put
  "fix it" first in Suggested next steps, and point at that section. Never
  rebuild the section, and never call a defect a failure of an experiment.
- `detectability` and `noise_check`: the pre-run check —
  per (eval, score) the train items with room, the significance floor, and
  the val split's size with an estimate of its room — and, with
  `--noise-check`, how often a re-drive and a re-judge changed a sampled
  train item. Code appends a "Detectability (code-computed)" table after
  your markdown. Point at it; never restate its numbers. Its val columns
  are a split size and an estimate, never a val result, and they are
  val-grade. If `detectability.overridden` is true, say in the Setup section
  that the check refused and the run went on under `--allow-underpowered`.
- `repeats`: the `repeat` items the planner asked for — a run config
  measured again on train items it had stored rows for, and how many items
  changed. Code appends a "Repeat measurements (code-computed)" table
  after your markdown. Point at it; never restate its numbers. A repeat is
  evidence about noise: never describe one as an experiment, a win or a
  loss.
- `model_preflight`: the start-up model preflight — each
  model checked (`checks[]`: provider, model, `baseline`, `outcome`,
  `reason`, `attempts`, `context_window`), the baseline's estimated prompt
  size, `untested` (allowed models not checked) and `spend_usd`. An
  `outcome` of `flagged` is a hard failure: the model was left out of
  screening and measurement for this run. `untested` means the check could
  not decide, and nothing was excluded. Name each flagged and each untested
  model and its reason in the Setup section. Code appends a "Model
  preflight (code-computed)" table after your markdown; point at it, and never restate its numbers.
- `gate_blocks`: every candidate the promotion gate blocked
  this run because its prompt copies eval text — `rc_id`,
  `experiment_memory_id` and `reasons` (each names the copied passage and
  the eval object: `the candidate's prompt quotes the spec of eval X
  verbatim (…, e.g. "…")`). Report each one in the Promotions section with
  its reasons. The block came after a full val pass, so say what it cost the
  round, and that the run config is stamped `— REJECTED AT VAL` and is not
  built on unless the phrase is removed. An arm the build-time judge-copy
  check ended is an item with `dead_end` and a `judge copy:` reason; report
  it like a generality dead end.
- `waves[]`: `wave`, `should_wrap_up` (the wrap-up wave), `plan_headline`,
  `rejected_summary`, `items[]`, `promotion` (a `PromotionDecision` — winner
  + rationale + regressed issues), `promotion_skipped` (a promote hard-fail
  — report it: the candidates' wins stayed pooled), `pooled` (the rc ids
  whose val evidence had holes — a failed fill, coverage under the floor,
  an incomplete speed or cost pass: the gate did not judge them, so they
  are neither promoted nor rejected, and they stay pooled),
  `rejected_incomplete` (the rc ids that code rejected at this gate because
  their val evidence had holes at repeated gates of the run: each is
  stamped `— REJECTED AT VAL`, also in a wave with `promotion_skipped` or
  with no decision), `baseline_val_holes` (set only at the gate where the
  baseline's own val evidence had holes at repeated gates of the run; it
  names the baseline rc. From that gate on, those holes count against the
  candidates. Report it: the gate could not measure the baseline on val,
  and that is why the wins stayed pooled), `tripwire` (aborted wave, infra
  class).
- `items[]`: `item_id`/`kind` (`fix` / `merge` / `eval` = build a new eval /
  `measure` = run an existing eval against the baseline to settle an
  `UNMEASURED:` issue)/`label`, `outcome` (`status`:
  `completed` / `skipped_not_reproduced` (eval couldn't reproduce the issue
  → `WONT_FIX:`) / `failed_infra` / `abandoned` / `not_landed` (a stop
  rule of the measurement engine ended the arm before its train split was
  judged in full: `outcome.measurement` carries the rule, the
  line with its numbers, the items judged and the net estimate with its
  interval; `outcome.residual` the per-item scores when the discriminating
  block stopped it; an older run may carry `outcome.trial`
  instead) / `capped` (the arm reached its spending cap —
  inconclusive, not a dead end or a failure; `outcome.measurement` has the
  cap, the spend and the items judged; report it as unfinished, not as a
  loss); `result` — the analyzer's
  `successful` + `findings` + `memory_overview`, `None` for `eval` and
  `measure` items, which run no analyzer; `result.unverified_reason` is set
  by code when fewer than 3 items differed between the arm and its parent
  on the primary target: report that arm as unverified — no win and no
  loss, untested at that size — never as refuted), `spend_usd`,
  `elapsed_secs`. A
  completed `measure` item carries no verdict field: whether the baseline
  reproduced the issue is in the issue memory, not in `RunStatus` — say it
  measured, and read the memory if the round's story needs the answer. An
  unfinished item (`outcome: null`) means the run ended mid-wave — say so.
  `outcome.measurement.judged_per_eval` and `planned_per_eval`
  give, per eval, the items judged and the items the arm set out to judge.
  Code appends a "Why each candidate stopped (code-computed)" table: one row
  per `fix` and `merge` item, the stop rule or outcome in one plain sentence,
  and "in full" or "partly: <judged> of <planned> items". When an arm was
  measured only partly, say which rule stopped it and point at that table.
  Never call a partly measured arm unfinished work that should have run in
  full: a stop rule ended it on purpose.
  `outcome.prediction` is set when code graded the arm on its train rows.
  `items` gives each item that the plan named, with its result: a `fix`
  item is `fixed` or `still_failing`, an `at_risk` item is `held` or
  `broke`, and `wrong_side` or `not_measured` mean that the item has no
  such result. `broke` of `passing_judged` counts the items that the
  parent passes and that now fail, and `other_breaks` names those that
  the plan did not predict. `breaks_clear` says that the breaks are
  clearly above the run's noise rate. `lines` are the lines on the
  experiment record. Code appends a "Graded predictions and the fix check
  (code-computed)" table: one row for each graded arm. Point at it. For an
  arm whose fix check is `FLAG`, say in its line that it fixed its targets
  and broke passing items, or that a target still fails. A flag is
  caution: it is not the reason an arm won or lost. These are train
  counts, never a val result.
- `screen_results`: the first 12 rows of the trade-off table
  below, in its order, without per-eval counts; the table itself has every
  candidate this run screened (`ScreenResult`): label, `overrides`, `items`,
  `baseline_passed`, `broke`
  (baseline passes lost), `fixed`, the `cost` and `latency` comparisons
  against the round's baseline (`median_ratio`), `verdict`, `stop_kind`,
  `rc_id`. Code appends a "Screened candidates: trade-offs (code-computed)"
  table, cheapest first under `cost` and fastest first under `speed`. Point
  at it. Quote its rows if you need them, and never compute a number of
  your own. Under `cost` and `speed` it is often the run's most useful
  result, also when nothing is promoted: name the cheapest or fastest
  candidates and what each one lost, and say that the owner can accept a
  trade-off that the rules refused. It is train-side screening evidence,
  not a val result.
- `exit_reason` vocabulary: `timeout` (normal: the time limit passed, the
  wave in flight finished, then one wrap-up wave ran — flag any unmerged
  pooled wins: they persist, merge-eligible next run; any stamped `—
  REJECTED AT VAL` only as ingredients of a different combination, never
  re-run as-is) · `wrap_up` (budget-driven: the budget had room for one
  more wave only) · `budget_exhausted` · `loop_exit` reasons from the
  planner (out of experiments / plateau) · `empty_plan` · `tripwire` (infra
  broke — say which class) · `planner_failed`.
- `exit_detail`, when it is set, says how a `timeout` exit ended: the last
  normal wave, then the wrap-up, or no wrap-up because nothing was pooled
  to merge. Give it with the exit.

---
name: work_items
description: Construct fixes, measurements, repeats and probes.
---

# Construct fixes, measurements, repeats and probes

The evidence boundary is in `references/knowledge/train_val_test.md`.

- **FixWork** carries `hypothesis` + `predicted_effect` (required discipline:
  a result you didn't predict is exploration, not an experiment).
  **`technique` is the lever's short name** (`prompt`, `skill`,
  `tool_config`, `new_tool`, `sub_agent`, `params`, `output_mode`,
  `input_transform`, or a name of a few words): at most
  60 characters, one line. It is the id of a lever document of the
  `references/improving_agents/index.md` skill where one exists (`prompt`, `skill`,
  `tool_config`, `new_tool`, `sub_agent`, `params`, `output_mode`,
  `input_transform`, `model`, `rag`), it is the key of
  `lever_attempts`, and the experiment record's label carries it. Put what
  the build does in the `hypothesis` (the record keeps its first 900
  characters) and in `cohesion_notes`. When the arm applies a technique of
  the knowledge skill, set **`technique_id`** to its id (its file name
  without `.md`): the builder opens it, code counts the idea by it, and
  the gate reads its "If it does not move the evals". Code
  cuts a longer technique on the record, so `lever_attempts` then counts a
  cut name.
  `parent_rc_id` is a rare escape hatch (an experiment that must fork a
  specific non-baseline config) — absent means the batch baseline. A forked
  arm's speed and cost are judged against the run's baseline, not against
  its parent: a prompt fix on a fast survivor may be somewhat slower than
  that survivor and still win. It only must not be clearly slower than its
  parent (more than 1.5× on a significant majority of at least six items);
  code drives the parent beside it on the same timing items. It carries
  the same `— REJECTED AT VAL` constraint as merge-eligibility below: **check
  the fork target's experiment record for the stamp before naming it.** An rc a
  val gate passed over may be forked as the starting point of a genuinely
  different change; it may never be re-submitted unchanged — that rc alone, or
  the same combination that already lost. (The carve-out below is
  merge-shaped, so it does not bind `FixWork`. A fork of a rejected rc owes
  one line in `rationale` — "forking rc X, `— REJECTED AT VAL` <MM-DD>,
  because <what changed since / why that base still beats the baseline>".
  If you cannot write that line, the fork target is the baseline,
  not the rejected rc; and spending a wrap-up wave's *whole* batch downstream
  of one rejected rc is a concentration bet you have to argue for, not a
  default.)

The non-experiment item types are flatter — no build, no `evaluation_
target`, no promotion:



- **`measure_issue_baseline`** (`issue_memory_id`, `eval_id`, optional
  `scores`, `reason`) — runs an eval that **already exists** against the
  current baseline to settle an `UNMEASURED:` issue (above). Take `eval_id`
  from the issue's `eval_<id>` tag or its `- eval: <id>` content line — the
  pair is **checked**: an `eval_id` the issue is not bound to is refused and
  the item fails, because a mismatch would stamp a terminal verdict on the
  wrong issue. A **closed** issue (`FIXED:`/`WONT_FIX:`) is refused too — the
  loop never un-closes one — so only point these at `UNMEASURED:` (or plain
  open) issues. `scores` omitted = every directional score on that eval; a
  list narrows it to the scores the issue is actually about, and an **empty**
  list is an error (omit the field instead). Executed in pure code — no
  agent, no run config, one memory update. Cheap enough to batch several in
  a wave beside real experiments; still not free, so triage by priority.
- **`remeasure`** (`rc_id`, `eval_ids`, `reason`) — completes an
  **existing** run config's measurement on the named evals, in pure code. The
  eval-job cache re-drives only the items that never stored a row, so this is
  the coverage top-up: use it when a prior arm's train measurement was wiped
  or shortened (rate-limit storms, provider flakes — the wave log's
  `eval_job_errors` events name the dark items) or when the promotion gate
  refused a candidate on coverage (`gate_candidate_ineligible` /
  `promotion_blocked` events). Never rebuild a duplicate rc just to re-run
  its evals — that forks provenance and doubles build cost. `split` is
  pinned to train. On a run config whose rows are complete it drives
  nothing and returns the same rows: it is not a repeat.
- **`repeat`** (`rc_id`, `eval_ids`, optional `max_items`, `reason`) —
  measures an **existing** run config **again** on train items it already
  has stored rows for, in pure code. Code makes a clone (`REPEAT …`), so
  each item is driven and judged again, and compares each item with its
  stored row. `max_items` takes the first N items by a hash of the item id,
  so an arm and the baseline with the same stored items get the same
  sample (rows with the same `items_key` compared the same items); without
  it, every stored item. The result reaches your next planning call in
  `train_repeats`: per score, `changed` of `items`, `worsened` and
  `improved`, and each measurement's score (`stored_score`, `repeat_score`:
  the pass rate, or the mean for a rating). It is evidence about noise, never an arm: no experiment
  record, no promotion, and the comparisons still use the first
  measurement. Plan it when a decision rests on a small train difference
  (3 or more paired items differ: on fewer, a repeat cannot help) and a
  wrong call is costly (step 3 of the knowledge skill's
  `references/improving_agents/playbooks/dealing-with-a-noisy-eval.md`): the arm and the
  baseline, same evals, same `max_items`. Its
  cost is about one measurement of its items (drives plus judgments) and
  no build. Code estimates it from the run config's stored rows before any
  spend; an estimate above the hard maximum for one candidate
  (`measurement_prices.hard_max_usd`, lower when arms measured in the same
  wave hold much of the budget) ends it CAPPED with nothing spent, and its
  line names the `max_items` that fits.
  At most 4 repeats in a plan, one per (run config, eval). Not in a probe
  phase. Code refuses a repeat of a run config with no stored train row
  (plan a `remeasure`), outside the model policy or on a model in
  `flagged_models`, or made by code (a `REPEAT …`/`NOISE …` clone or a
  `PROBE …` fork): those are never a parent, an `existing_rc_id`, a probe's
  `parent_rc_id` or a screening candidate's parent or `rc_id` either.
- **`probe`** (`question`, `method`, optional `parent_rc_id`, `max_drives`
  ≤ 6 default 3, optional `for_idea`, `reason`, optional `check`)
  — one yes-or-no question about a MECHANISM. No judge, no eval
  job, no experiment record; code writes the answer as a task-scope
  `lesson` tagged `probe` (`PROBE <item>: <question> → YES|NO|UNCLEAR`,
  evidence with counts in the content), the wave log carries it, and it
  reaches your next planning call in `probe_results`. Two forms:
  - **`check` (code, no agent — prefer it):** `{attach: none|probe_tool|
    probe_skill, overrides: {<run_config_properties key>: value}, count:
    tool_calls|skill_reads|reasoning_chars|output_chars|json_valid, rule:
    any|all (default any; all for output_chars/json_valid),
    compare_to_parent: bool, select: first|longest}`. Code forks the parent
    (default the baseline), attaches the throwaway tool or skill, applies
    the overrides, drives `max_drives` train items and counts in the
    traces. `rule: any` → YES when at least one drive's count is > 0; `all`
    → YES when every drive's is; `compare_to_parent` → YES when the count
    MOVED against the parent on the same items (mean ratio ≥ 1.5 either
    way). "Does it call a tool under json_instructions" = `{attach:
    probe_tool, overrides: {structured_output_mode: json_instructions},
    count: tool_calls}`. "Does json_mode change how much it reasons" =
    `{overrides: {structured_output_mode: json_mode}, count: reasoning_chars,
    compare_to_parent: true}`. `overrides` may not name a model, a
    provider, a thinking level, `temperature` or `top_p` — those are
    candidate variants, screened in code (the schema refuses them here).
    It may not name `input_transform` either: a template is authored
    text, so it is an experiment item with `technique: input_transform`. A
    minute, and the cheapest thing in the kit.
  - **a DATA question: `check` with `source: "stored"`.** When
    the answer is already in the parent's stored train rows — "do the
    baseline's train answers call the tool at all?", "how many of its
    outputs parse as JSON?" — code counts `count` over those rows: no fork,
    no drive, no agent, seconds. It takes no `attach`, `overrides` or
    `compare_to_parent`. Ask a data question this way, never with drives.
  - **No probe answers a speed or cost question.** Nothing times a probe;
    speed and cost are measured only by the measurement engine, paired with
    the baseline — screen the variant or build the arm.
  - **no `check` (agent):** for a question only reading answers — "with
    the contract block at the top, does every claim open with its
    decision?" — the probe agent forks, drives and reads at most six
    traces. Phrase `method` so it knows what to fork and what to look for.
    Minutes, and a small fraction of an arm.
  Phrase `question` so yes/no is the whole answer. Use it BEFORE an arm
  whose mechanism nobody has seen work on this task, and to gate the
  wildcard — in a `probe_phase` plan, so the answer precedes the arm.
  `unclear` is a real answer: plan the follow-up probe or the arm with the
  risk stated.
- **`existing_rc_id` on a FixWork** — the arm was BUILT by a
  prior run and lost only its analysis (the run stopped before it: Ctrl+C,
  a signal or a fatal error). Its experiment record reads `— ABANDONED (…)` or
  `— FAILED (infra: timeout)` and carries an `rc: <id>` content line (code
  writes it the moment a build lands). Set `existing_rc_id` to that rc and
  restate the hypothesis: no build session, no build spend — the item
  measures whatever rows are missing and analyzes the rc, and it is a
  promotion candidate like any fix arm. Never pay a full build, in money and
  in wall clock, to rebuild such an arm. A record with
  no `rc:` line predates this field — treat it as unbuilt. The reuse is marked on the new
  record (`reused rc:`), so `lever_attempts` does not count it twice.
  **The second use is a HELD candidate**: an experiment record stamped
  `— HELD (constraint <id>) <MM-DD>` was not judged on its numbers — the
  gate escalated on that OPEN constraint. Once the constraint record is
  answered (its `OPEN:` prefix gone, or the kickoff guidance answers it),
  the rc can be resubmitted. A run using train labels can also reconsider a policy
  hold when it supplies consistent train evidence for each open question
  the change depends on. Re-read the experiment and carry these hypotheses
  into the new item, including for a merge. Do not repeat an unchanged
  request on the same permission and evidence. Resubmit that rc unchanged
  with `existing_rc_id`: its train and val rows
  are already stored, so the arm costs one analysis session and the gate.
  An `— INCONCLUSIVE (<candidate rc> vs <baseline rc>)` stamp keeps the
  original fix available for comparison against a different baseline. Check
  the train evidence against that incumbent before re-nominating the saved
  config. Code skips promotion attempts against the recorded incumbent.
  A `— REJECTED AT VAL` stamp stays final.

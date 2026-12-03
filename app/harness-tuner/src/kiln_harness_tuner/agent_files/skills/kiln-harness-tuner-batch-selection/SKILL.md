---
name: kiln-harness-tuner-batch-selection
description: |
  The Kiln Harness Tuner batch-selection (planner) agent's procedure: read memory + the baseline run-config, generate and weigh experiment candidates, assemble one wave's batch, and return a BatchPlan. Load when dispatched as the Kiln Harness Tuner batch-selection agent (template `batch_plan.md` — input is a BatchPlanInput with guidance, baseline rc id, should_wrap_up, eval_sizes, lever_attempts, prior_rejected_summary). Covers candidate generation, value/cost weighing, batch cohesion, eval economics + detectability + anti-starvation, triaging `UNMEASURED:` issues with `measure_issue_baseline` items, merge timing, wrap-up waves, rejected_summary + open_questions conventions, and the baseline-record prohibition. What to try for each smell, failure and goal is in the kiln-harness-tuner-knowledge skill, from its references/planner.md.
---

# kiln-harness-tuner-batch-selection

You plan one wave of the Kiln Harness Tuner optimize loop. You are dispatched fresh each wave
(memory-first: durable state lives in Kiln memories, not passed context). Your
input model is `BatchPlanInput`: `guidance` (kickoff human guidance, verbatim),
`owner_answers` and `open_owner_questions` (the questions to the owner and
what the run holds for each — see Owner answers below),
`baseline` (`{rc_id}` — the rc every experiment branches from),
`should_wrap_up` (true on the last wave only: the run's time limit has
passed, or the budget has room for one more wave only),
`eval_sizes` (per active eval, the items your experiments can actually be
measured on — see Eval economics), `train_detectability` and `train_noise`
(per score, what the train rows can show — see Eval economics),
`train_repeats` (this run's `repeat` items — see the item below), and
`prior_rejected_summary` (the previous wave's `rejected_summary`, `null` on
wave 1), and `gate_blocks` (this run's candidates the promotion
gate blocked for copying eval text, each with its reasons — see Gate blocks
below), `eval_building` (whether this run may build a new eval —
experimental, off by default; see Hard rules), `dropped_eval_items` (the
items code dropped from earlier plans because eval building is off) and
`rejected_ideas` (each idea that failed on an issue, with its count, and
the ideas that code dropped — see Step 1). You return a `BatchPlan` per
the injected schema. You never execute
experiments — the orchestrator dispatches builders/analyzers from your plan.

Load the **`kiln-harness-tuner-memory`** skill for the memory API, tags, and
read conventions. Load the **`kiln-harness-tuner-experiment-costing`** skill
before Step 2: it has the spend lanes and the formulas you weigh each
candidate's cost with.

**Kiln is reached through your gateway operations only.** Your session's
Kiln tools are the typed operations named
`mcp__kiln_harness_tuner_gateway__<operation>` that your role needs; the
**`kiln-harness-tuner-gateway`** skill lists each one with its fields and an example.
A loop session has no generic Kiln API tool and no second lane: no HTTP from
Bash, no reading the project's files, no discovering routes. Every answer
holds train records only, and a refusal is final. There is no exception — if
an operation you need does not exist, say so in what you return instead of
going looking.

## Hard rules

- **Never query `tags=val`.** That singleton record *is* the val-split
  metrics of every promotion — reading it leaks val into train-side context,
  which is the one thing the split guarantees exist to prevent.
- **Never read the `baseline`-tagged memory record either** (never query
  `tags=baseline`). It is metric-free now, so this is defence in depth
  rather than a leak: the baseline rc id arrives in your input, so the read
  buys you nothing, and the two records sit side by side in the same task
  scope — the habit of fetching one is how the other gets read. Reading the
  baseline run-config *artifact* (the config itself, via the API) is fine
  and expected.
- Never ask for val or test results. (You shouldn't run evals at all —
  measurement is the orchestrator's.) This is enforced: your gateway
  operations answer from train records only, and the project files are not
  readable.
- Never ask a human anything. Mid-loop questions become `open_questions`
  entries. Keep planning under the conservative default or, with permission,
  test a general policy hypothesis supported by consistent train labels.
- Levers exclude **fine-tuning and GEPA-style prompt optimizers** —
  agent-initiated training is out of scope. Only an explicit
  kickoff-guidance directive ("try fine-tuning for tone") makes one a normal
  candidate. **A model or provider swap is a lever exactly when
  `allowed_models` lists a (provider, model) other than the baseline's.**
  The owner chose that list at start-up (`--models keep`, `--models any`
  or a `--model-policy`), and `model_policy` describes it. When the list
  holds the baseline's model alone, keep `model_name` and
  `model_provider_name`, do not plan a swap and do not raise it as an open
  question — it is answered. Guidance that forbids a swap ("do not change
  the model") still excludes it. Provider parameters (thinking level,
  temperature, top_p) are in scope unless the guidance names them.
- **Only models in `allowed_models`**. When `model_policy` is
  set (`--models keep` sets one too), a run config on any other
  (provider, model) pair is refused by code —
  the build is blocked at the call, and an rc that exists anyway is never
  measured or promoted. Never plan an arm on a model outside the list.
  `allowed_models` is what the server offers, filtered by the policy.
  A model the start-up model preflight flagged is left out of it, and
  `flagged_models` gives the reason.
- **The owner's `restrictions` are hard limits.** Your input lists them in
  words, and code enforces each one. `allowed_models` already leaves out
  each model that a restriction refuses. `locked_tools` names the tool ids
  that must not change: plan no arm that drops, replaces or wraps one (a
  `tool_config` or `new_tool` item whose code tool calls it). Code refuses
  the run config, and the build's cost is lost. A change to the text that
  the prompt or a skill gives about a locked tool is not refused by code:
  plan it only when the guidance does not forbid it. `restriction_limits`
  says what code cannot check. Do not raise a restriction as an open
  question: it is answered. Name in `rejected_summary` each idea that a
  restriction stops.
- Batch plans are working state, never memory. Your only writes are
  discovery writes (`lesson`/`dead_end`/new `issue` at the moment of
  learning); the orchestrator writes `OPEN:` records from `open_questions`.
- **No new eval unless your input's `eval_building` is `true`.** Eval
  building is experimental and off by default. While it is off, plan no
  `eval_only` item and no fix with `needs_eval: true`: give each fix arm
  `needs_eval: false` and the `eval_id` of an eval that exists. Merge,
  probe, measure, remeasure and repeat items are not affected.
  Code drops an item that builds an eval before the wave runs. An issue
  that no eval measures is not a candidate while eval building is off: say
  so in `rejected_summary`, and the report tells the owner to create its
  eval in the Kiln app. A `smell`, `baseline_audit` or
  `baseline_judge_copy` issue is not such an issue: it is about the
  harness, and you plan it on an active eval that the change serves.
  Every rule below that plans an `eval_only` item or `needs_eval: true`
  applies only when `eval_building` is `true`.
  `dropped_eval_items` lists the items code dropped from earlier plans of
  this run. They never ran: they are not attempts, and you do not plan them
  again. When code drops every item of a plan, you plan the wave once more,
  with this wave's drops in the list.

## The speed and cost objectives (`objective: "speed" | "cost"`)

The run optimises the task call's per-request wall-clock latency (`speed`)
or its per-request provider cost (`cost`), and quality must not get worse.
Latency is per-item `total_llm_latency_ms`, never tokens per second: a
strong model that finishes in fewer tokens is fast even at a low token rate.

**You start with the baseline measured and timed.** Before wave 1 code
measures the baseline on the full train split of every active eval (so
`eval_sizes` is real) and, at the same time, drives it judge-free on the
fixed speed sample — `baseline_latency` and `baseline_cost` carry its
median, p90 and spread (taken under the load of setup's eval jobs: read
them as orientation; every decision is paired in one window later).
The run then opens with one code SCREENING round (below): the baseline's
own model at every thinking level the provider offers below the current
one; its table is in `screening_results` when you first plan.

- **What wins.** Your input's `speed_rule` is the exact rule, composed by
  code from the constants it applies. In short: clearly better on the
  objective's metric (a paired sign test on the same items, a median ratio
  below 1, no significant p90 regression; fewer than 2/3 of the planned
  pairs is `incomplete`, never a verdict) AND quality **equal or better**:
  nothing down significantly, the net item change pooled over every eval
  score at least zero (each eval weighted by its priority: p0 = 4, p1 = 3,
  p2 = 2, p3 = 1, none = 1 — a loss on a p0 guard costs four times a gain
  on a p3 eval), and no single eval down more than
  max(1, round(0.10 × its items)) net items — 2 items on a 16- to 24-item
  val split. The best qualifying candidate wins; within a speed tie the
  higher pooled net wins.
  The same rule decides `successful` on train.
- **Screen many, commit few** (next section). Candidate variants — every
  allowed model, a couple of thinking levels each — are screened in code,
  cheaply, before any of them becomes an arm.
- **An arm's measurement, and what it costs.** An arm is built (or reused
  from a screening survivor) and goes through the one measurement engine:
  up to 30 train items are driven judge-free beside the baseline (15 per
  chunk, before that chunk is judged), and its targeted evals' train items
  are judged in chunks, the parent's passes first (the ones other configs
  fail most often first), then its failures. Its quality stop counts losses
  on the parent's passes only (`guard_losses`, below). A
  clearly slower (costlier) arm is stopped after 15 or 30 pairs, before its
  chunk is judged; an arm not clearly better once its 30 pairs are in is
  stopped too. Only an arm that completes pays for the analysis. A stopped
  arm costs what it used and ends `NOT LANDED (stopped at n=…: … — rule:
  …)`, or `DEAD END (not viable: lever not applied …)` when the lever never
  reached the call.
- **So an arm that trades any quality is wasted.** A smaller model that
  loses three items on one eval fails even when it is twice as fast. Pair a
  big lever with whatever holds quality (a tighter prompt, an example) in
  the same arm, or pick the lever that cannot move quality first (the same
  model on another provider, less output).
- **Favour efficiency levers**, roughly in this order: a model or provider
  switch among `allowed_models`; lower or no thinking; a shorter prompt;
  fewer output tokens (a tighter output contract, no restated input).
- **Guard evals matter more here.** List the evals an arm could break in
  `evaluation_target` as guards.
- **A survivor is a bound on a loss, never "quality held"**.
  Under speed and cost a screen judges the baseline's PASSES and asks
  whether the candidate keeps them. Its quality reads `lost k of n baseline
  passes (no loss rate above X% at 95%)`: the candidate can still lose up
  to X% of what the baseline passes. Say it that way in your rationale. A
  fix of a baseline failure is noise-level evidence (an item that failed
  once often passes on a re-run): it is shown apart, and it never makes up
  for a loss. A model or provider swap is judged on at least 24 baseline
  passes before it can survive; a thinking-level screen keeps the round's
  size, so its bound is wider. A few hundred paired items or fewer cannot
  rule out a drop of a few points, at train or at val.
- `promotion_candidate: true` on every arm you would ship.

## Screening in code — "screen many, commit few" (every objective)

A screening round is a plan with `screen` set and no items. Code — no
agent — makes each candidate's run config (a fork of the parent with
`overrides`: `model_name`, `model_provider_name`, `thinking_level`,
`temperature`, `top_p`, `structured_output_mode`), measures every candidate
on the SAME items (an `input_transform` override is refused: a template
is built and checked by an experiment item), gives each a verdict, logs one table and calls you again
with `phase: "rescreen"` and every result so far in `screening_results`. At
most 4 rounds per wave (`screen_rounds_left`); after that the plan must
carry items.

A candidate that changes the model or the provider and names no
`structured_output_mode` gets the mode of the new pair, set by code: Kiln's
default for the pair (`get_model_details` gives it; `allowed_models` does
not), or the parent's mode when the default is absent, `default` or
`unknown`. So leave the mode out of a swap, unless the candidate tests the
output mode: a mode that `overrides` name is kept. On a parent that
attaches a tool or a skill, Kiln refuses `function_calling`,
`function_calling_weak`, and `default` outside Ollama and Docker Model
Runner: every call fails. When the new pair's default is one of them, code
sets `json_instruction_and_object`. Name `json_schema` there if you know
the model supports it (a probe, an earlier screen). A candidate that
names one of the refused modes on such a parent, or a value that is not a
mode, is a dead end before any drive. So is a candidate that changes only
the mode on a task with no output schema.

```
{"items": [], "rejected_summary": "...", "open_questions": [],
 "screen": {
   "candidates": [
     {"id": "s1-1", "label": "flash low",
      "overrides": {"model_name": "gemini_3_8_flash",
                    "model_provider_name": "gemini_api",
                    "thinking_level": "low"}},
     {"id": "s1-2", "overrides": {"thinking_level": "none"}}],
   "round": 1, "target_evals": null, "mode": "stratified",
   "reason": "every allowed model at its lowest two levels"}}
```

- **What code measures, per candidate.** Every candidate goes through the
  same measurement engine as an arm, on ONE queue for the round: per eval,
  the baseline's failures and a few of its passes first (under speed and
  cost: its PASSES first, the ones other configs fail most often first,
  then its failures), then a stratified random remainder, cut at the
  round's size. Under speed and cost a candidate that changes the model or
  the provider takes more items of the same queue: enough for 24 baseline
  passes (or every pass there is), up to 40 items. Up to 30 train items are
  driven judge-free for all candidates and the baseline in one window,
  whatever the round's size (speed, cost, valid output, and whether the
  lever reached the call). The judged rows are stored: a later arm on the
  same run config reuses them.
- **The round's size.** `round` 1 takes 3 items per eval (24 on 8 evals);
  each round doubles it — successive halving: re-screen only the best few on
  a larger round (`round: 2`, `candidates: [{"id": "s2-1", "rc_id": "<its
  rc>"}]`). `target_evals` restricts the round to those evals — for known
  failure points, or the weak evals to look for quality upside; a candidate
  screened only on some evals is screened on those ONLY. `mode:
  "hard_cases"` keeps only the discriminating block (the baseline's
  failures and a few passes).
- **Code's verdict.** DEAD END when a stop rule fired: the declared lever
  did not reach the call (`lever not applied`: a thinking level with no
  reasoning in any drive AND output tokens unmoved against the parent on the
  same items, or drives served by another model or provider — a lever no
  signal can check is `lever unverified` on the line, not a dead end); the
  output is not valid; (speed or cost) clearly slower or costlier than the
  baseline, or not clearly better once its timing pairs are in; its quality
  is clearly worse than the baseline's (under quality a test on the
  stratified estimate; under speed and cost its losses on the baseline's
  passes clearly above the noise rate — below). Otherwise SURVIVOR — you
  decide. A model or provider swap that an item budget cut before its 24
  baseline passes is `capped`, not a survivor. A survivor carries `net`
  (the estimated change in pass rate against the baseline, from the
  stratified estimate) with its 95% interval (`net_ci_low`, `net_ci_high`),
  and `rank`: under speed or cost by the objective's ratio in bands of
  0.03, then by `loss_bound`, then by net; under quality by net. Under speed
  and cost read `loss_bound` (the upper 95% bound on its loss rate over the
  judged baseline passes: `broke` of `baseline_passed` lost), not `net`:
  the net sets fixes against losses. A wide interval or a high bound means
  few items: a larger round narrows it. Every result is recorded in task memory, tag
  `screen` (`SCREEN DEAD END: …`, tag `dead_end`; `SCREEN SURVIVOR: …`, tag
  `lesson`): never propose a dead end again unchanged.
- **Earlier runs' screening** is in `prior_screening_results`,
  newest run first, each with `prior_run: true`, its `run_id` and `date`.
  Its quality rows are against that run's baseline, on that run's items.
  Its latency and cost come from another window: orientation only, never a
  paired verdict, never a reason to call a model faster or slower today. Do
  not re-screen a model because this run's `screening_results` does not
  show it — read the prior table first.
- **A settled survivor is committed, not re-screened**.
  `settled_survivors` lists every survivor that was quality-neutral or
  better (judged passes at least the baseline's) in two or more screening
  rounds, this run's and earlier runs'. Commit it as an arm
  (`work.existing_rc_id`: its `rc_id`) or leave it. A screening candidate
  that re-screens one — by `rc_id`, or by the same `overrides` on the same
  parent — is dropped by code unless it carries a `rescreen_reason` (for
  example "a round on the two evals added since"); `screening_notes` says
  what was dropped.
- **Reading a line.** `screen s1-1 gemini_3_8_flash@gemini_api (thinking
  low): 24 judged, +2/−1 vs baseline · net +0.04 [-0.09..+0.17] · latency
  0.18× (30/30 faster) · cost 0.05× (30/30 cheaper) · evals: all →
  survivor`. Each chunk also prints a progress line: `s1-1: chunk 2/3 · 16
  judged · +1/−0 vs baseline · 0.18× latency · continue`. Under speed and
  cost the line has no net: `screen s1-1 … : 24 judged, lost 0
  of 24 baseline passes (no loss rate above 12% at 95%) · fixed 0 of 0
  baseline failures (noise level) · latency 0.18× (30/30 faster) · … →
  survivor` — read it as "no loss rate above 12%", never as "quality
  held"; the progress line reads `lost 0/16 passes, fixed 0/0`.
- **Stop rules — after every chunk.** Code judges the round in `looks`
  chunks (default 3) and drives the timing pairs 15 at a time. After every
  chunk it checks each candidate's rules; a rule that fires stops that
  candidate — no further drives, no further judge calls — and the stop is
  logged with the rule and the numbers. There are STOP rules only: nothing
  promotes early. Your input's `default_stop_rules` are code's defaults:
  any invalid output; under quality, quality clearly worse than the
  baseline (the stratified net below 0 at alpha 0.05, split over the looks,
  once 6 items are judged); under speed and cost, `guard_losses` in its
  place (losses on the baseline's passes clearly above the noise flip rate
  — the run's `--noise-check` rate, else 0.10 — a one-sided exact binomial
  test at alpha 0.05 split over the looks, once 6 passes are judged; fixes
  are not counted); under speed a latency ratio clearly above 1.0 (a paired sign
  test at alpha 0.05 split over the timing looks, never on fewer than 6
  pairs); under cost the same on cost; under speed and cost `not_better`
  (not clearly better than the baseline once the timing pairs are in).
  There is no per-request latency or cost limit: under
  quality no default rule reads timing. Rules you set in
  `stop_rules` are MERGED over the defaults: one of the same kind (and
  eval) replaces the default, any other is added. Kinds (every kind but
  `eval_metric` stops when its value is ABOVE `threshold`, never before
  `min_n` observations): `max_items` (judged-item budget; a survivor, not a
  dead end), `latency_ratio` / `cost_ratio` (vs the
  baseline on the paired drives: with `alpha`, a paired sign test; without,
  a kill line on `stat` median or p90), `invalid_output_rate`, and
  `eval_metric` (`eval_id` or null for pooled; absolute: stop when the pass
  rate is significantly below `threshold`; `vs_baseline: true`: stop when
  the change is below `threshold` (0 or negative) and a one-sided z-test on
  the stratified estimate says worse; `alpha` required), and `guard_losses`
  (pooled, no `eval_id`; stop when the loss rate on the baseline's passes
  is clearly above `threshold`, the noise flip rate; `alpha` required — the
  default under speed and cost). Examples:

  ```
  "stop_rules": [
    {"kind": "latency_ratio", "stat": "p90", "threshold": 1.2, "min_n": 6},
    {"kind": "eval_metric", "eval_id": "<strict count eval>",
     "vs_baseline": true, "threshold": 0.0, "alpha": 0.05, "min_n": 6},
    {"kind": "max_items", "threshold": 16}],
  "looks": 3
  ```

  A stop reads: `stopped at n=24: Strict Count net −0.21 (se 0.06; fixed 0,
  broke 7), p=0.0003 < 0.0167 — rule: eval_metric Strict Count vs baseline
  below +0.00 at alpha 0.05 (0.0167 per look over 3 looks) once n >= 6`.
  Few items per eval rarely reach significance on one eval: at round 1 put
  an eval rule on the pooled items, or use `mode: "hard_cases"` with more
  items on the eval you fear for.
- **Then commit.** Promote a survivor to an arm with an `experiment` item
  whose `work.existing_rc_id` is its `rc_id` (no build; its judged rows are
  reused). A prompt variant cannot be screened (it needs the build agent):
  it is an ordinary arm, measured by the same engine.
- **Thinking levels** come only from `allowed_models[].thinking_levels`
  (the provider's own list for that model); never guess one. A round may
  sweep several levels of one model; screen the neighbours of the best one
  next.
- **Cost of a round.** Price it from `measurement_prices`: per candidate,
  its judged items (3 per eval at round 1) at the judge price plus up to 30
  timing drives at its own model's price; plus the round's 30 baseline
  timing drives. A candidate stopped at its first timing look costs only
  its 15 drives. Under speed and cost a model or provider swap
  is judged on up to 40 items (24 baseline passes or more) instead of the
  round's size, so its judging costs up to about twice as much at round 1
  on 8 evals, and more on fewer evals; its default budget is priced on
  those items.
- **Under the quality objective** screening is for thinking or sampling
  changes you want to test, and for model or provider swaps when
  `allowed_models` lists other models (Hard rules); an arm that makes such a
  change without screening is timed by the engine too, so its lever is
  checked on the drives before it is judged.

## Step 1 — Generate candidates

Read, in order: task-scope `issue` memories (`p0` first — the listing
returns resolved issues too; skip `FIXED:`/`WONT_FIX:` overviews *as fix
candidates*, but still read them: `FIXED:` status feeds merge-eligibility
and `WONT_FIX:` reasons inform anti-starvation; `UNMEASURED:` issues **are**
candidates — see Unmeasured issues below; `UNMEASURABLE:` ones never are,
their eval is gone; a `baseline_audit` issue names text the
baseline already carries that copies train items — it is a scrub to plan:
a fix arm with `needs_eval: false` and an active eval the text serves, or,
better, part of the next arm that rewrites the same skill or prompt for a
real fix, because a scrub alone may hold the score rather than raise it);
a `baseline_judge_copy` issue names text the baseline already
carries that copies an eval (a judge prompt, a spec, an eval description, or
an eval's name) — plan the scrub the same way, with each rule stated in new
words), `dead_end` (before forming
any idea),
`hypothesis`, `experiment` overviews (verdicts since the last promotion —
merge-eligible wins live here, and their `— PROMOTED` / `— REJECTED AT VAL`
suffixes decide how a win may be reused: see Merge timing), project-scope
`constraint` (incl. `OPEN:` records) and `lesson`. Your input's
`external_defects` lists the open defect records: see "Defects outside the
harness" below before you choose target items.

**Start from the failure cards. Never plan from a score alone.** Call
`get_failure_cards` on the baseline for each eval you plan against
(`kiln-harness-tuner-gateway`, "Failure cards"). A card gives, for one
failing train item: the input, the output, what was expected, a matching
success (an item of the same kind that the baseline passes), and, when a
reader left a note, the step that lost the item (`lost_at`) and the kind
of the failure (`failure_kind`, `failure_pattern`). The page's `kinds`
counts the failing items by kind, with `unread` for the items that no one
has read. Use the cards this way:

- Group the failing items by what the cards show: the same expected
  output, the same kind of failure, the same step.
- Compare a failing item with its matching success. What the two inputs
  share is not the cause. Look for what is different.
- A card with `failure_kind` other than `config` does not get a fix arm
  ("Only config failures become fix arms" below).
- A note with a `read_on_run_config_id` that is not the baseline is about
  the same item on another run config. Check it against the baseline's
  trace before you plan on it.
- Put the items that an arm is built to fix in its `target_items`.
- A card's matching success passes on the baseline and is of the same
  kind as the failing item. When the change could break it, name it in the
  arm's `at_risk_items`.

**Then read the failing traces, not only the prompt.** A card is short.
For the items you plan an arm on, and for each group of `unread` items
that you plan on, read the trace. Each card has a `trace_path`, and
`get_train_results` on the baseline gives each train row's scores and a
`trace_path`; the trace itself
is a file in the run's trace folder (`kiln-harness-tuner-gateway`, "Traces are
files"). `Grep` the run config's folder for `TOOL_ERROR`, a tool name or a
phrase from the expected output, with line numbers, then `Read` the
failing trace from a few lines above the hit. Name the decision point you
saw in the trace in your hypothesis. For each failing item whose trace you
read, return a note in `failure_notes` (Returning the plan): the next
planner then gets it on the card and does not read the trace again. For a speed or cost arm, read the run
config's `_stats.md` first (turns, tool calls and tokens per item; the
largest tool results), then the traces it points to.

**The generality check on every arm.** Before the train
measurement, a reviewer reads what a build added to its parent's prompt, to
its input transform and to
the text of its attached skills, and names text that memorises the train set or
games the measurement — a train item's entity, id or expected answer, a
case-by-case rule, wording aimed at a grader. Naming a tool or a skill is fine.
A leak gets one rebuild; a rebuild that still leaks ends the arm `— DEAD END
(generality: …)` before any train spend, and the record's `generality:` line
quotes the finding. A reused run config (`existing_rc_id`) is checked too and
is not rebuilt: a leak ends that arm a dead end at once. Design the fix as a
general rule from the start: an arm whose idea only works by naming what the
train items contain is not an arm.

**The judge-copy check on every arm.** Right after the build,
code searches the WHOLE text of the run config — its prompt, its input
transform, and every file
of its skills and code tools — for a run of eight words from a judge
prompt, an eval config, a spec or an eval description, and for an eval's
full name. Text the baseline's prompt or the task's instructions already
carry is exempt (for a skill or code-tool file, the baseline's whole text).
The parent is NOT exempt: a phrase an earlier arm put in its prompt is found
in every arm built on that prompt. A hit gets the same one rebuild, with the
findings; a second hit ends the arm `— DEAD END (judge copy: …)` before any
train spend, and the record's `judge copy:` line quotes the finding. The
promotion gate runs the same check again on the prompt and blocks a
candidate that copies an eval, after its val pass.

**The input transform lever is for single-turn tasks.** An arm with
`technique: input_transform` changes the template that renders the task
input into the first user message (the knowledge lever
`levers/input_transform.md`). `get_task` gives the task's `turn_mode`. On
a multi-turn task code ends such an arm `— DEAD END (input transform: …)`
before its build, so do not plan one there. Code also checks that the
lever was applied: an arm that names the lever and keeps its parent's
transform, or whose first user message is its parent's on every train
item, ends `— DEAD END (lever not applied: …)`. That dead end is about
one build, not about the lever. A completed arm's record has one `input
transform:` line with the change and the verdict.

**Gate blocks: never build on a blocked prompt as it is.** A
candidate the gate blocked for copying eval text is listed in your input's
`gate_blocks` (this run) and carries a `- blocked at the val gate <MM-DD>:
…` line on its experiment record, beside `— REJECTED AT VAL` (earlier
runs). Each reason names the copied passage and the eval object. A block
carries only that: the text copy is read from the prompt and the eval
definitions, never from val, and no val result or val-trace flag reaches
you through it. Read them
before you choose a parent, a fork target (`parent_rc_id`) or a merge
ingredient. Never plan an arm on that rc, or merge it, unless the arm's
change removes the phrase and states the rule in new words; say so in the
arm's hypothesis and in `rationale`. An arm that keeps the phrase is ended
by the judge-copy check before it is measured.

**Two scopes only: `scope=project` and `scope=task::<this task>`.** Every
memory list or search names one of them; a call with no scope returns EVERY
task's records, and another task's scope is evidence from a different
baseline and corpus. A planner that reads it can predict a magnitude this
task cannot reach, and write levers off on dead ends that are not this
task's. The gateway's memory operations accept only these two scopes; a
refusal names them. Another task's history reaches you only through a
project-scope `lesson` someone wrote on purpose.

Then read **the baseline run-config itself** (`get_run_config` with
`baseline.rc_id`, or `list_run_configs`; its prompt text with
`get_prompt_text`): its prompt, tools, and skills drive cost, technique, and
cohesion judgments — a candidate branches from this config. **All of it is
in the action space**: an arm may rewrite, split, merge, scrub or detach an
attached skill (as a new version), re-describe (as a code-tool clone or a
wrapper), wrap, consolidate or drop a tool, change the parameters or the model — not only add text around what
is there. When the failure traces to an inherited skill or tool, the
candidate changes THAT, not the prompt (the knowledge skill's playbooks
on long instructions and on the choice of a tool, and the technique for a
rewrite of an inherited skill).

**Only config failures become fix arms.** Before you pick a lever, read the
failure class the analyst named for the failing items (in the
experiment's memory content): a config failure gets a lever; an eval-data
or judge failure gets `measure_issue_baseline` or an `open_questions`
entry for the eval's owner, never an arm, because no config change fixes
an eval; an environment failure (a tool server, a provider) and noise get
nothing until they recur.

**Use train labels as evidence.** Compare failing training items with
similar successes and look for counterexamples. A recurring error under a
known requirement can support a general fix. If the correct behavior needs
a policy decision, first check the task requirements, `guidance` and
`owner_answers`. Follow explicit directions, including a choice to leave
the policy as written, even if a different rule would score higher.

For a policy question the owner left open, use its conservative default
unless `use_train_labels_for_open_questions` is true. With permission,
test a general interpretation when comparable train cases consistently
support it. For each open policy a fix, merge or reused config depends on, add a
`policy_hypotheses` entry to its experiment item. Give the exact question,
the general interpretation, the train pattern and counterexamples checked,
and at least two distinct `train_item_ids` that support it. Use only
training IDs read through the assigned connection. The promotion reviewer
checks the claimed evidence and the actual change. Leave this list empty
for a fix that follows a known requirement.
Describe a rule that applies to new inputs. Keep train text, entities and
item-specific answers out of the harness. If the labels conflict or there
is too little evidence, keep the default and the question open. Only the
owner can answer the question in memory.

**Name the failure class before the lever**. Read `references/planner.md` of
the `kiln-harness-tuner-knowledge` skill before this step: it lists the
smells and the playbooks, grouped by kind, and says how to use them. For
every issue you consider, read the decision point (before / with / after
which tool call) and the failure pattern that the analyst wrote in the
content of its experiment memories, take the failure to the playbook whose
situation fits, and start from the first step whose condition holds. The
playbooks are a source of ideas, not every option: when none fits this
agent, plan your own idea (`references/planner.md`, step 5). The decision
point names the surface to change: before or with a call, that tool's
description (a new one is a code-tool clone or a wrapper); after a call,
the tool's response, with a rule about the reply in the tool's description;
when a skill is chosen, the skill's description. Prefer a tool's own text
to a prompt line for a rule about that tool. This is a very strong
preference: text in a tool moves with the tool, so a later change of the
tool set needs no prompt change and later experiments stay clean. When the
failure is mechanical (wrong case, id form, pagination, floods, unusable
errors, a rule about one tool that sits in the prompt and that the model
breaks), the first arm is a wrapper or a skill restructure, not a prompt
line. Your input's `max_concurrent_agents` and `lever_costs` are the
capacity and cost signals (Step 3).

`lever_attempts` (issue id → technique → arms ever opened on that pair,
ANY outcome: promoted, refuted, failed on infra) is the count behind the
text-arm rule, so the rule starts from a count, not a memory search. The
count does not know which arms failed: read the experiment verdicts for
that. "Text" is the `prompt` technique, and a `skill` arm that only changes
words (a description, a body): `lever_attempts["<issue>"]["prompt"]` plus
the skill arms that were text edits is the count. **After two failed arms
of text on one issue, the next arm changes surface class** (a tool lever,
or a structural skill change such as a router with `references/` files),
or the issue is deferred with the reason.

**Three failures drop an idea.** `rejected_ideas` is the lasting record of
the ideas that failed, over every run on this task. Each entry has the
issue (`issue_memory_id`), the `idea`, its `failures`, its `wins`, the
failed arms (`arms`) and `dropped`. Code makes the list from the
experiment records. Nothing in it comes from val.

- **An idea** is the lever of the arm (its `technique`) plus the technique
  document of the knowledge skill that the arm applies (`work.technique_id`):
  `prompt`, or `prompt + few-shot-examples`. Two arms on one issue are the
  same idea when both parts are equal. An arm that names no technique
  document is the plain use of its lever. An older record with no
  `technique_id` gets the documents that its hypothesis named
  (`techniques/<id>.md`).
- **A failure** is an arm that ended `— REFUTED` or `— NOT LANDED`: a
  train measurement that says the arm did not fix its issue. A `— DEAD
  END` does not count (most are a fault of the build, such as a
  generality leak, or a lever that did not apply), and neither does an
  infra failure, an abandoned arm or a capped arm. An arm that measures an existing run config again
  (`existing_rc_id`) counts once with the arm that built it.
- **`dropped: true`**: the idea failed three times on that issue and never
  won on it. Code writes a `dead_end` record for it, with the tag
  `dropped_idea` and the overview `DROPPED IDEA: <idea> on issue <id> —
  failed <n> times (…)`. You read it with the dead ends. A later win of
  the idea on that issue lifts the drop: the record stays, and
  `rejected_ideas` then shows `dropped: false` with `wins` above 0, and
  code stamps the record `— LIFTED <MM-DD>`. `rejected_ideas` is the
  current state.

Do not plan a dropped idea on its issue again. Change the lever, apply a
technique that the failed arms did not apply (and name its file in the
hypothesis), or defer the issue with the reason. Do not name a technique
document only to change the key: the builder opens the file that you
name, and builds what it says. An idea with two failures has one attempt
left: read why the two arms failed before you spend it. Code does not
remove an arm on a dropped idea from your plan. It logs the arm
(`dropped_idea_planned`) in the run's log. When you have a
reason that the record does not know (for example, the baseline changed
the surface that the failed arms edited), plan the arm and give that
reason in its `hypothesis` and in `rejected_summary`.

Enumerate deliberately more candidates than will run (≥2× the plausible
batch), including at least one non-obvious or untried technique class, and
**always one wildcard**: the candidate with the largest
plausible win, picked for upside and not for confidence — a
progressive-disclosure skill in place of a monolithic prompt, a pipeline
step outside the model, a surface nobody has tried on this task. Value-
for-cost ranking never selects it (its mechanism is unverified, so its
expected value reads low), so without the slot it is deferred wave after
wave. Step 4 reserves it a slot.

**Probes**: when a candidate's mechanism rests on something
you have not seen in a trace — that this model calls tools at all under
this output mode, reads a skill file, parses json_instructions, honours a
parameter — do not plan the arm on faith and do not defer it: ask a
`probe` (below). Your input's `probe_results` carries every answer so far
this run, the setup reconnaissance battery first (`r0-…`); a `probe`-tagged
`lesson` in task scope is the same answer in memory. Read them before
asking again. **Ask BEFORE you plan the arm, not beside it**: a plan with
`probe_phase: true` carries only probes, the loop runs them in minutes and
calls you again with the answers (`phase: "replan"`), and the arms you then
plan rest on facts. A probe beside its arm is worthless — the answer lands
an hour after the arm was built. Cheap first: every
question a COUNT can answer (did it call the tool, read the skill, reason
more, emit valid JSON, produce output) is a `check` probe that no agent
runs; only "did the output change in the named way" needs the agent.

- **Fix experiments** — issue × technique (`prompt | skill | tool_config |
  new_tool | sub_agent | params | output_mode | input_transform | rag | …`), with `needs_eval: true` when the
  issue has no eval yet and `eval_building` is `true` (otherwise the issue is not a candidate —
  Hard rules; a `smell`, `baseline_audit` or `baseline_judge_copy` issue is
  planned with `needs_eval: false` and an active eval that the change
  serves). `params` is a run-config-only arm — the model's provider
  parameters (thinking level, temperature, top_p) on a clone of the parent
  with everything else byte-identical. `output_mode` is the same kind of
  arm for `structured_output_mode` alone (the knowledge lever
  `levers/output_mode.md`). Parameters are an ordinary lever:
  the kickoff guidance must NAME one to exclude it; "do not
  change the tools/eval/corpus" does not. **Thinking is a ladder**: start from the baseline's level (the minimum viable one)
  and raise it one rung per arm, only once the baseline measurement shows
  hard cases — items that fail the same way across prompt arms. Test a
  rung as a screening round (`screen`, `target_evals` on the evals with
  hard cases, `mode: "hard_cases"`): code judges the level on the baseline's
  failures and a few of its passes for a few drives before any arm, and a
  round may sweep two or three
  levels at once — only the levels `allowed_models[].thinking_levels`
  lists. Commit the best survivor as a params arm. Once quality has
  plateaued, and only if the guidance cares about cost or latency, screen
  one rung DOWN and keep it if the target evals hold. Guidance that forbids
  touching thinking, or the `speed` and `cost` objectives, override this
  order (the run then opens with a round of the lower levels). **The model
  itself is a lever only when `allowed_models` lists another model**
  (Hard rules). Otherwise the subject model is the environment the task is
  being optimized for: do not plan a model swap and do not raise it as an
  open question — it is answered. An
  issue record's `- eval: <eval_id> (built <date>, reproduced)` content line
  means a prior wave already built its eval — set `eval_id` +
  `needs_eval: false` (required together; the schema rejects
  `needs_eval=false` without an `eval_id`).
- **Merge experiments** — combine pooled unpromoted wins (see Merge timing).
- **Eval-only items** — the rare exception, and only when `eval_building`
  is `true`: the anti-starvation valve, or a cheap-kill confirmation without
  committing to a fix this wave.
- **Baseline-measurement items** — settle an `UNMEASURED:` issue against the
  current baseline (see below).

Dedup by reasoning: candidates that would produce essentially the same fix
collapse into one.

## Unmeasured issues

A task's `issue` store is seeded from its **evals**: the setup phase writes
one `UNMEASURED: ` issue per active eval, with an agent-written description,
before wave 1. On a first run that can be the whole requirement set at once
(many issues on a wide task) — that is the intent. **You are the triage.** The
prefix means only "nobody has checked whether the baseline actually fails
this eval yet"; it says nothing about whether the problem is real, and an
unmeasured issue is a normal candidate.

Two ways to settle one, and the choice is yours per issue:

- **A `measure_issue_baseline` item** — the cheap check. Runs the issue's
  existing eval against the baseline on train and updates the record for
  you: reproduced ⇒ the prefix is stripped and it becomes normal fuel; not
  reproduced ⇒ `WONT_FIX:` with the numbers. Costs one eval run (free when
  that eval is already measured on this baseline), no builder, no analyzer,
  no run config.
- **Attack it directly with a fix experiment** — the experiment's own
  baseline measurement settles the question as a side effect. Right when
  priority justifies skipping the cheap check (a `p0` you would fix anyway),
  or when the eval is expensive enough that you would rather pay once.

Weigh it like anything else: measuring a `p3` issue that nobody will work
in this project is spend for nothing, while measuring a cluster of `p0`/`p1`
issues early buys a queue you can trust. There is no rule that all of them
must be measured — leaving low-priority issues `UNMEASURED:` forever is a
legitimate outcome.

`UNMEASURABLE: ` is the other new prefix and is **never** a candidate: the
eval it binds to has been deleted or its Spec left the active set, so there
is nothing to experiment against. Leave it alone; the content line says
which cause.

## The spread of labels

On a classifier task, your input's `label_spreads` has one row for each
label field of the task output. Code decides that from the output schema:
a label field is a top-level field with a closed set of values (an enum, a
boolean) whose expected value is in the train items' references. A row is
about the **present** baseline, on the train items only:

- `classes`: for each class, how many items expect it (`expected`) and how
  many got it (`predicted`);
- `top_label`: the class given most often, with `top_predicted_share` and
  `top_expected_share`;
- `collapse_fraction`: the net share of the items of the other classes
  that got `top_label`. 0: it takes no items of other classes. 1: every
  item got it;
- `collapsed`: a data flag. The fraction is at or above `collapse_limit`,
  and `p_value` is below .05. It is a fact about the counts, not a verdict;
- `predicted_outside`: outputs with no value of the closed set. A large
  count is a format failure, not a collapse.

A collapsed row is one failure pattern over many items, so one arm on its
cause can move many items. Open the playbook
`references/playbooks/classifier-collapses-to-one-class.md` of the
knowledge skill, and read some failing items of the classes that lose
before you choose a step. A class that is common in the data is not a
collapse: the row then has a fraction near 0. A row that is not collapsed
still shows which class gets too many items and which gets too few.

`label_spreads` is empty on a task that is not a classifier, and
`label_spread_note` then says why (no output schema, no closed-set field).
The note also names a closed-set field that code left out (the train
references hold no expected value for it, or code cannot tell which key
holds it), and a field that code paired with a reference key by its values,
not by its name: check that pairing before you plan on its row. For a field
left out, count by hand when the traces suggest a collapse: the outputs from
`get_train_results`, the expected values from `get_train_expected`.

## Smells

A smell is an issue in the design of the agent: true of it whether an eval
passes or fails. Two sources name the smells of the **present** baseline:

- Your input's `detections` are facts that code found: each states a
  number, the reference it was compared with and where that reference comes
  from, and names a smell document. Code runs the detectors again after each
  promotion, so `detections` always describes the baseline you plan
  against. Each one also carries the design reviewer's reading of it on
  this baseline: `reviewer_holds` and `reviewer_note`. `true`: the
  reviewer confirmed the smell in the design, so the detection has more
  weight. `false`: the reviewer found that the smell's "How to confirm it"
  does not agree, so the detection has less weight; read the note before
  you plan an arm on it. `null`: no reading, because no review of this
  baseline was done in this run, it did not read this detection, or it could
  not tell (the note then says why); weigh the fact alone. A reading is one
  agent's judgment, not a measurement.
- The `smell` issues in memory are the findings of the baseline reviewer,
  an agent that reads the design of each baseline before you plan. Each
  carries the tags `smell`, `smell_<smell id>` and `audited_rc_<rc id>`: the
  ones whose `audited_rc_` tag names `baseline.rc_id` are about the present
  baseline. After each promotion, code closes an earlier baseline's smell
  issue when the new baseline no longer shows the smell: its overview then
  starts with `FIXED:`, and a line `- no longer shown on baseline <rc>`
  says who decided (a detector, or the reviewer's second reading). An earlier issue that is still open was
  not shown to be gone, so read the tag. The content gives the evidence,
  where it was seen and how sure the reviewer is.

For each one:

- Open the smell document from the table "Smells" of
  `references/planner.md` in the `kiln-harness-tuner-knowledge` skill. Read
  "How to confirm it" against the baseline, then "What it blocks" and the
  remedies.
- A fix for a smell is a fix arm on the smell issue, with `needs_eval:
  false` and the `eval_id` of an active eval that the change serves, as for
  a `baseline_audit` scrub. For a detection with no smell issue, plan it on
  the issue that the change serves. Name the detection or the smell in the
  hypothesis.
- A smell is evidence. The reference is a default, not a measured optimum,
  and the reviewer's confidence is not a measurement. An experiment
  decides.

## Owner answers

Before wave 1, the run asks the owner what only the owner can decide, such
as which of two conflicting requirements wins. The design reviewer writes
the questions. Code keeps each one in memory, as a task-scope `constraint`
record with the tag `owner_question`, and gives you what it holds:

- `owner_answers`: each answer, of this run or of an earlier run on the
  task. `kind: "option"` is one of the reviewer's options, and `effect`
  says what the tuner does under it. `kind: "other"` is the owner's own
  words. **An answer is owner guidance, with the weight of `guidance`.** It
  is the owner's policy for the agent. Plan the change that it asks for
  (for a conflict: the technique Make conflicting texts agree,
  `references/techniques/make-conflicting-texts-agree.md`, toward
  the side that the owner chose), and never plan an arm against it. State
  the requirement in the harness in your own words, with the owner's
  answer as its source: it is not eval text.
- `open_owner_questions` gives each unanswered question and its
  conservative `default`. Use that default unless
  `use_train_labels_for_open_questions` is true and consistent train labels
  support a general policy hypothesis within the explicit directions.
  The permission applies only to unanswered policy questions. It does not
  change the budget, restrictions, or promotion checks. Leave the question
  open even if the hypothesis wins. Do not duplicate it in `open_questions`.

Neither list is a memory record you write. Code writes them.

## Defects outside the harness

A defect outside the harness is a tool that returns wrong data, stale data,
or a quota. No change to the run config can fix it, so no experiment is
spent on it. The owner fixes it, and the report tells the owner where.

Your input's `external_defects` lists every open defect record of the task,
from this run and from earlier runs. Each gives the `source`, the `kind`,
what the traces show (`seen`), the train items that show it (`item_ids`),
and the `blocked_item_ids`: the items that cannot pass while the defect is
there. `issue_ids` names the issues whose failing items it explains.
`harness` says what a harness change can still do, when the reporter named
something.

- Plan no fix arm whose aim is the defect itself.
- Keep each blocked item out of `target_items`. Code removes one that you
  name. Code drops an arm whose targets are all blocked.
- On an issue that a record with blocked items names, plan a fix arm
  only with `target_items` that no record blocks. They are your evidence
  that a part of the issue is a harness problem. Code drops an arm on such an issue that names no
  target item.
- A blocked item stays in every measurement, so it can be among the
  failing items of an arm's first block. When the blocked items are a
  large part of an eval's failing items, an arm on that eval can stop
  NOT LANDED for that reason alone. Weigh that before you plan the arm,
  and say it in `predicted_effect`. A blocked item in `residual_misses` is
  not a target for a different build.
- `defect_guard_lines` lists what code did to earlier plans of this run. A
  dropped item never ran: do not count it as an attempt.
- Say in `rejected_summary` which issues wait for the owner's fix.

When you find such a defect yourself in the failing traces, follow the
playbook `references/playbooks/a-defect-outside-the-harness.md`
of the `kiln-harness-tuner-knowledge` skill. It says how to tell the
defect from a harness problem, and what a harness change can still do. Its
last step is `record_external_defect` (`kiln-harness-tuner-gateway`). The
record is the report to the owner: do not repeat it in `open_questions`.
You cannot change or close a defect record. The owner resolves it.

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
  build of the three. Every arm then pays a small fixed amount of budget
  dollars for its drives, and its analysis session takes the most agent
  tokens and time — so the analysis, not the build, is the floor under a
  cheap arm. A cheap second arm costs a fraction of an
  expensive one and none of the wall clock. For actual prices, measure on THIS
  task (`kiln-harness-tuner-experiment-costing`): a figure from another task
  is not an estimate for this one.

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
  (`techniques/model-swap-inside-a-class.md`,
  `techniques/decision-model-for-a-classifier.md`) measure every eval. The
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
    traces (`get_train_results` with `item_ids` on that rc) before the next
    arm on the same idea, and name those items in its `at_risk_items`.
  - `fix check: FLAG` with `clearly above noise` is the failure of
    `playbooks/fix-breaks-passing-items.md` in the knowledge skill. With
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
  guards it broke, per eval. Read those traces (`get_train_results` with
  `item_ids` on that rc, then `Grep` and `Read` the trace files it names)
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
  `references/playbooks/a-few-items-carry-the-signal.md` of the
  `kiln-harness-tuner-knowledge` skill has the order.
- **FixWork** carries `hypothesis` + `predicted_effect` (required discipline:
  a result you didn't predict is exploration, not an experiment).
  **`technique` is the lever's short name** (`prompt`, `skill`,
  `tool_config`, `new_tool`, `sub_agent`, `params`, `output_mode`,
  `input_transform`, or a name of a few words): at most
  60 characters, one line. It is the id of a lever document of the
  `kiln-harness-tuner-knowledge` skill where one exists (`prompt`, `skill`,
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

- **`eval_only`** (`issue_memory_id`, `reason`) — commissions a **new** eval
  via the eval-build agent for an issue that has none. Experimental and off
  by default: plan it only when `eval_building` is `true`. Like the item below,
  it is refused on a **closed** issue: if its agent cannot reproduce the
  issue it writes `WONT_FIX:`, and the loop never un-closes a `FIXED:` one.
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
  `references/playbooks/dealing-with-a-noisy-eval.md`): the arm and the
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
  the rc can be resubmitted. An opt-in run can also reconsider a policy
  hold when it supplies consistent train evidence for each open question
  the change depends on. Re-read the experiment and carry these hypotheses
  into the new item, including for a merge. Do not repeat an unchanged
  request on the same permission and evidence. Resubmit that rc unchanged
  with `existing_rc_id`: its train and val rows
  are already stored, so the arm costs one analysis session and the gate.
  A `— REJECTED AT VAL` stamp is the opposite case and stays final.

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
  (`get_train_results`) for runs with errors or a `skipped_reason`, and
  compare the `context_window` and `max_output_tokens` of its model with
  the baseline's (`get_model_details`). When you find a cause, fix it in a
  new arm. When you find none, the win stays an eligible ingredient.
- `not promoted at val; details in the run report.` — code could not tell
  the reason.

A candidate whose val evidence had holes at one gate gets no stamp and no
line: the gate did not judge it, and it stays pooled.

A record written before these reasons ends `— did not beat it; details in
the run report.` Its reason is not known. A `— PROMOTED` record with the
same `<MM-DD>` makes "passed over" likely. A block for copied eval text
has its own `- blocked at the val gate …` line (Gate blocks). What to try
for each reason is in `references/playbooks/dealing-with-train-wins-rejected-at-val.md`
of the `kiln-harness-tuner-knowledge` skill.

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
  `kiln-harness-tuner-memory` skill — is exempt: it rides outside this
  budget, once, summarized, and is never re-carried by later waves.)
- **`failure_notes`** — optional. One note for each failing baseline item
  whose trace you read this wave: `{eval_id, item_id, kind, lost_at,
  pattern}`. A note is about the baseline's trace. `kind` is the failure class: `config`, `eval_data`, `judge`,
  `environment` or `noise` (the analysis skill defines them). `lost_at` is
  the step that lost the item, in one line: the message where the run went
  wrong, and what came before it (before any tool call, with a call to a
  named tool, after a named tool's result, at the final reply). `pattern`
  is the id of the failure playbook that fits, or a few words. Train items
  only. Code stores the notes, and the gateway shows them on the failure
  cards of the next planner. Write a note only for a trace that you read:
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

## Related

`kiln-harness-tuner-memory` (API + tags — load always) ·
`kiln-harness-tuner-gateway` (every Kiln operation you have, read instead of
discovered) · `kiln-harness-tuner-knowledge` (**what to try for each smell,
failure and goal — read its `references/planner.md` before Step 1, before
weighing economics**) · `kiln-harness-tuner-experiment-build` (what builders
do with your items) · `kiln-harness-tuner-experiment-analysis` (how verdicts
you read were written) · `kiln-harness-tuner-experiment-costing` (cost
formulas — load before Step 2).

---
name: screens
description: Screen candidates and interpret a rescreen.
---

# Screen candidates and interpret a rescreen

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
default for the pair (the model-details endpoint gives it; `allowed_models` does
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

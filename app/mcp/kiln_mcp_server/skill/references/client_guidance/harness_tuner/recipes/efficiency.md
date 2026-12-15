---
name: efficiency
description: Speed and cost objectives.
---

# Speed and cost objectives

The evidence boundary is in `references/knowledge/train_val_test.md`.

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

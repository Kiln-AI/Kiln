---
title: Dealing with a noisy eval
description: A score moves between repeats with no change to the agent. Read the noise, repeat a measurement that a decision rests on, confirm on val, and do not decide on one or two items.
reviewed: 2026-11-25
kind: eval
applies_to: all
---

# Dealing with a noisy eval

## Situation

The same run config, measured twice on the same items, gives different
scores. Signs:

- `train_noise` or `train_repeats` in your input shows a spread between
  repeats that is as large as the effects the candidates predict;
- items flip between pass and fail with no change to the agent;
- a candidate's win or loss rests on one or two items;
- a judge gives different verdicts on the same output.

The noise comes from the agent (it answers the same input in different
ways), from the judge, or from the synthetic user of a multi-turn eval. A
difference smaller than the noise is not a result, in either direction.

## What to try, in order

1. Read the noise before you plan against the eval. Kiln Harness Tuner
   has a run-to-run noise check (`--noise-check N`); its result is
   `train_noise`. When `train_noise` is
   in your input, it gives how often the same config scores differently
   on a sample of train items, and `noise_adjusted_wins` is the bar with
   that noise counted. When `train_noise` is absent, the noise is not
   known, and the stop rules use a flip rate of 10%. Say in `rationale`
   which case applies. `train_repeats` adds the repeats of this run: each
   row is a run config measured again on items it had stored rows for.
2. Plan each candidate so that its effect can show above the noise. Predict
   a larger effect and say why, or choose a target eval whose
   `train_detectability` can show the effect you predict. Kiln Harness Tuner
   has a pre-run detectability check; its result is `train_detectability`.
   When `train_detectability` is absent, a paired test needs at least 6
   changed items, all one way, to show a win: [spending the
   budget](references/improving_agents/playbooks/spending-the-budget.md).
3. Repeat a small train difference when three conditions hold. The decision
   is costly to get wrong, such as retiring a lever or choosing a parent
   for later experiments. Validation cannot settle it, for example because
   the val split is small or the decision never reaches validation. At
   least three paired items differ.
   Kiln Harness Tuner: plan a `repeat` item on the candidate and one on the
   baseline with the same evals and `max_items`. The two measurements then
   compare the same items. In a chat with a user: rerunning a Kiln eval
   fills missing rows and reuses stored results. Tell the user that an
   independent repeat of those measured items requires Kiln Harness Tuner.
   A repeat estimates noise. If two runs of one config differ by more than
   the candidate and baseline, the comparison is inconclusive. Repeating
   adds no items and cannot give a candidate a win or loss. When fewer
   than three paired items differ, measure more items or target a larger
   effect instead.
4. Use the confirmation on val as the repeat on new items. See `references/knowledge/train_val_test.md`. Kiln Harness Tuner measures a
   candidate again, on val items that the candidate was not built on. A train win is a candidate
   until the gate confirms it. When the gate rejects a win with "a gain
   at val, not clear", read
   [train wins rejected at validation](references/improving_agents/playbooks/dealing-with-train-wins-rejected-at-val.md).
5. When the judge is the source (it gives different verdicts on the same
   output, or verdicts that disagree with its reasoning), it is a judge
   failure. Read the fires and report them as
   [dealing with a wrong eval](references/improving_agents/playbooks/dealing-with-a-wrong-eval.md) says. Plan
   the candidates against the noise with steps 1 to 4 here.
6. When the agent is the source, and the task needs one stable answer for
   one input: one candidate on a sampling setting, with the trace-level reason:
   [thinking level ladder](references/improving_agents/techniques/thinking-level-ladder.md).
7. When the items that flip are the ones that carry the decision, choose
   the target items from the failures that repeat. A failure that repeats
   is a better target than one that comes and goes.

## What not to do yet

- Kiln Harness Tuner: `remeasure` fills missing rows. Use `repeat` for
  an independent measurement. Creating a duplicate run config just to run
  its evals again is prohibited.
- Do not repeat every candidate. A repeat costs about one measurement of its
  items and builds nothing. Keep it for the decisions in step 3.
- Do not let a decision turn on one or two items. Two items can flip by
  chance alone. Code applies this: with fewer than 3 items that differ,
  an experiment ends `— UNVERIFIED` and the confirmation on val gives "unverified at val".
  When the eval itself has too few items for the effect, read
  [an eval too small to show the effect](references/improving_agents/playbooks/an-eval-too-small-for-the-effect.md).
- Do not plan many small candidates on a noisy eval. Each one ends with no
  answer. Fewer, larger candidates teach more.
- Do not read a single run of the baseline as its true score. Its own
  noise is in that number too.

## Budget

On a small budget, an experiment that ends with no answer is a large part of the
spend. Put the candidates on the noisy eval after the candidates whose effect an eval
can show. Kiln Harness Tuner uses `max_items` to keep a repeat small. At a change rate near
20%, the 95% interval is about 18 points each way on 20 items, 14 on 30
and 12 on 40 (binomial arithmetic). On a large budget, the
order matters less, and a repeat of the baseline early in the run shows
the noise when `train_noise` is absent.

## Priors

- **A bank's customer-service agent, against a simulated customer, on a
  support benchmark.** Each task was run three times with the same
  skills. In every training and validation set, 16% to 53% of the tasks
  passed on some tries and failed on others. With one try for each task,
  each of those tasks reads as a pass or a fail by chance. One sample, not
  a rule.
  Source: public, the paper "EvoSkill v2: Fully Agentic Skill Evolution
  from Benchmark Adaptation to a Stateful Evolver". 2026-10-23.

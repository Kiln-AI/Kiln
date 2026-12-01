---
title: An eval too small to show the effect
description: The eval has too few items, or too few that fail, to show a change of the size you predict. Check the size before the candidate, then aim at more items, a larger effect, or a merge.
reviewed: 2026-11-30
kind: eval
applies_to: all
---

# An eval too small to show the effect

## Situation

An experiment can only win when enough items change. Two limits apply:

- **Code's minimum.** Kiln Harness Tuner makes no decision on fewer than 3 items
  that differ between the two sides, on train and at the confirmation on val. Below
  that, the candidate ends `— UNVERIFIED`, or the gate gives "unverified at
  val". The exception is an experiment whose technique says `Keep it.` in "If it
  does not move the evals", under the quality objective: it does not need
  a gain, and code judges it by "not worse" instead
  ([promotion on a tie](references/improving_agents/index.md#promotion-on-a-tie)).
- **Significance.** A significant win needs more: `train_detectability`
  gives `floor` and `fewest_wins` for each score, and `best_case_change`,
  the smallest change the eval can show in the best case.

Signs that the eval is too small for the candidate:

- the predicted effect, in items, is below 3 or below `fewest_wins`.
  For example, a change that fixes one failure class of 2 items, on an
  eval with 4 failing items;
- `room` is small, so that even a perfect candidate changes few items;
- an experiment ends `— UNVERIFIED`, or a gate gives "unverified at val" or "a
  gain at val, not clear".

This is a property of the eval and the candidate together. A noisy eval is a
different problem: there the same config changes items between repeats.
[Dealing with a noisy eval](references/improving_agents/playbooks/dealing-with-a-noisy-eval.md) covers it. An
eval with no room at all is
[a saturated eval](references/improving_agents/playbooks/dealing-with-a-saturated-eval.md).

## What to try, in order

1. Before the candidate, convert the predicted effect to items: the predicted
   change times the target eval's `n`, capped by its `room`. When the
   result is below 3, the candidate cannot get a verdict. When it is below
   `fewest_wins`, it can pass on train and still fail to show at the val
   gate. Plan against these numbers, as
   [spending the budget](references/improving_agents/playbooks/spending-the-budget.md) says.
2. Choose a target eval with more items that fail in the way the issue
   says, when one exists. The same fix can be measured where more of its
   items are.
3. Make the effect larger. Group the failures by cause, and write one
   general change for the cause that explains the most items, not a rule
   for the few items that failed. A rule for two items does not transfer:
   [one general rule per edit](references/improving_agents/techniques/one-general-rule-per-edit.md).
4. Merge wins on the same eval, when a gate gave "unverified at val" or
   "a gain at val, not clear". Each of those candidates was a train win, so it
   is a merge ingredient. Two candidates that each change 2 val items cannot get
   a verdict alone. Merged, they can change 4. Do this only when the two
   changes do not conflict, at the merge time specified by Kiln Harness Tuner.
   An experiment that ends `— UNVERIFIED` on train is not a win, and is not an
   ingredient.
5. When the eval is the limit and no other eval can measure the issue,
   say so in `open_questions`: the eval needs more items, or more items of
   that kind, to steer the tuning. Kiln Harness Tuner does not change an existing
   eval. Only when `eval_building` is `true`, an `eval_only` item can
   commission a new eval with more items for an open issue, under the
   rules of Kiln Harness Tuner's experimental eval-building procedure.

## What not to do yet

- Do not plan an experiment whose best case is fewer than 3 items. It costs a
  build and a measurement, and it can only end unverified. This does not
  apply to an experiment whose technique says `Keep it.` (see "Situation"): such
  an experiment is planned for no gain at all.
- Do not read `— UNVERIFIED` or "unverified at val" as a failed idea. The
  idea is untested at this size. Do not stop work on it for that reason
  alone.
- Do not run the same candidate again on the same items to get more items. A
  `remeasure` fills only items with no stored row, so it returns the same
  rows.

## Budget

On a small budget, step 1 comes first: it costs nothing and it removes
candidates that cannot get a verdict. Steps 2 and 3 cost a plan, not a
measurement. A merge (step 4) costs a full val pass at the gate, so on a
small budget merge only wins that each show a gain on train.

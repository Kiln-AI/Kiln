---
title: Make conflicting texts agree
description: Settle a conflict between two texts that the agent reads - change the text that loses, so that the requirement is stated in one place - when it is known which text wins.
reviewed: 2026-11-25
status: active
levers:
  - prompt
  - skill
  - new_tool
applies_to: all
cost: low
---

# Make conflicting texts agree

## When to use

The smell
[Conflicting requirements](references/improving_agents/smells/conflicting-requirements.md) is
confirmed, and one of these conditions holds:

- **One text is clearly stale.** It names a tool, a field or a step that
  the run config does not have, or the other text replaces it by name.
- **One text is clearly secondary.** It is an example, a comment or a
  default in a tool description, against an explicit rule of the prompt or
  of the task's instruction.
- **The user said which one wins.** The answer is in your input
  `owner_answers`.
- **The user allowed a policy experiment.** For an unanswered question,
  Kiln Harness Tuner may test a general interpretation when comparable train
  labels consistently support it and it fits explicit directions.

It helps most when the traces show the split: on requests of one kind,
some runs follow one text and some follow the other.

## When not to use

- **The choice is still unclear.** With no answer, permission or consistent
  evidence for a policy experiment, keep the conservative default.
- **The two texts apply to different cases.** A general rule and its
  stated exception do not conflict.
- **The requirement that loses is what an eval scores.** Then the problem
  is in the eval or in the choice of the winner, not in the text.

## Alternatives

- [Rewrite an inherited skill](references/improving_agents/techniques/rewrite-an-inherited-skill.md), when the
  fault is inside one skill and no second text is part of it.
- [Prune one group at a time](references/improving_agents/techniques/prune-one-group-at-a-time.md), when it is
  not known if the text that loses helps at all: drop it on one candidate and
  measure it.
- [Guard tool calls at the boundary](references/improving_agents/techniques/guard-tool-calls-at-the-boundary.md),
  when the requirement that wins is a rule that the product enforces. A
  check in a wrapper holds the rule, whichever text the agent follows.

## How

The change is on the text that loses: an edit of the
[prompt](references/levers/prompt.md), a new version of a
[skill](references/levers/skill.md), or a [new tool](references/levers/new_tool.md) that
clones or wraps the tool whose description or response loses.

1. **Write down the requirement that wins, and its source**: the text that
   states it, or the user's answer. An owner's answer is the user's
   policy. State it in the harness in the user's sense, and name the
   answer as the source of the rule. For a permitted experiment on an
   unanswered question, record the train evidence in the hypothesis. Keep
   the question open.
2. **Change the text that loses.** Remove the sentence, or rewrite it so
   that it agrees. Do not keep both sentences and add a third that says
   "ignore the rule above": the agent then reads three texts.
   - In the prompt: an edit of the prompt.
   - In a skill: a new version of the skill.
     [Rewrite an inherited skill](references/improving_agents/techniques/rewrite-an-inherited-skill.md) has the
     steps.
   - In a tool description:
     [New tool description](references/improving_agents/techniques/new-tool-description.md) has the steps.
   - In a tool response: a wrapper that removes or rewrites the sentence.
     [Directive in the tool response](references/improving_agents/techniques/directive-in-the-tool-response.md)
     has the steps.
3. **State the requirement in one place.** When two texts must name it,
   one states the rule and the other points to it.
4. **When the text that loses cannot be changed**, state the precedence in
   the prompt, in one sentence that names the case. This is the weaker
   form: the agent still reads both texts.
5. **Search for a third text** that states the same requirement: the other
   skills and the other tool descriptions.
6. **Settle one conflict on each candidate**, so that the effect of each one can
   be read.

## Check that it took effect

Read the diff: the sentence that loses is gone, or it agrees. Then smoke
on two or three train items of the kind of request where the texts
conflicted. Each trace follows the requirement that wins. Add one item of
another kind that passed before.

## Budget

Low cost. It is a good first step when the traces confirm the split: a
later wording candidate on the same case measures chance until the conflict is
settled. When no train item holds the case, no eval can show the effect.
The change is still small, and the next section applies.

## If it does not move the evals

Keep it. When the conflict was confirmed and no eval fell, the harness
states the requirement one time, and the behaviour on that case does not
depend on chance. When an eval fell, read the failing traces: the text
that lost carried something that the agent needs, or the winner was the
wrong choice. A tie does not confirm a policy hypothesis for an unanswered
question.

## Priors

None yet.

## Confidence

Medium for the direction, low for the size. The basis is field knowledge,
and the public research on instruction files that
[One general rule per edit](references/improving_agents/techniques/one-general-rule-per-edit.md) names: rules
that contradict each other lower how well a model follows the file. No
measured case of this technique is recorded here. The size of the effect
depends on how often the case occurs in the evals.

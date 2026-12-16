---
title: Thin tool definitions
description: Wrap large tools with a short description and a smaller schema, and move their manual and full schema into a guide skill that the agent reads before the first call.
reviewed: 2026-12-08
status: active
levers:
  - new_tool
  - tool_config
  - skill
applies_to:
  - tools
cost: medium
---

# Thin tool definitions

## When to use

- A detection of
  [tool definitions crowd the context](references/improving_agents/smells/tool-definitions-crowd-the-context.md)
  says that description text is most of the size: tool descriptions, and
  the descriptions and examples inside the parameter schemas.
- A detection of
  [very long tool description](references/improving_agents/smells/very-long-tool-description.md),
  when the description holds a manual: many examples, the data model, the
  rules of the product.
- A parameter schema is very large, or deeply nested, and the traces show
  that the agent uses only a few of its fields.

## When not to use

- **The definitions are of a reasonable size.** A standard schema helps the
  agent: it documents the tool, and the provider can check a call against
  it. Keep a schema of a reasonable size as it is. Change only the tools
  that make most of the size.
- **The model does not open skills.** Check that quickly on this model
  first. Without the skill, only step 2's level 1 applies, with the text
  cut, not moved.
- **Most runs need most of the detail at the moment of each call**, and a
  prompt cache serves the definitions. A read of the skill on each run can
  then cost more than it saves.
- **The number of tools is the problem**, not their size:
  [consolidate tools](references/improving_agents/techniques/consolidate-tools.md).

## Alternatives

- [Remove or scope tools](references/improving_agents/techniques/remove-or-scope-tools.md),
  when the traces show attached tools that this task does not use. Do that
  first: a dropped tool needs no wrapper.
- [Consolidate tools](references/improving_agents/techniques/consolidate-tools.md),
  when many tools mirror one API, one tool for each operation.
- [New tool description](references/improving_agents/techniques/new-tool-description.md),
  when one tool fails at the moment of a call, and size is not the issue.
- [Guide skill for a tool set](references/improving_agents/techniques/guide-skill-for-a-tool-set.md),
  when the definitions are small, and the agent only lacks a map of the
  tools.

## How

The change is a set of wrappers, one for each large tool (the lever
[new_tool](references/levers/new_tool.md)), a guide skill that holds what
the wrappers leave out (the lever [skill](references/levers/skill.md)),
and a new tool list that attaches the wrappers and drops the tools that
they replace (the lever [tool_config](references/levers/tool_config.md)).

1. **Measure each tool.** Read each definition and sort the tools by size.
   Start with the largest. A small tool can stay as it is, so the set can
   mix wrappers and original tools.
2. **Choose a level for each large tool.** Take the lowest level that
   brings the size down enough.

   | Level | The interface | The schema keeps | The skill gets |
   |---|---|---|---|
   | 1 | The same | Every field, with a short description | The long descriptions, the examples, the rules |
   | 2 | The same at the top level | The top-level fields. A deeply nested object becomes `{"type": "object", "description": "<one line>. Read <path>."}` | The full schema of each nested object |
   | 3 | One object or array input | Almost nothing: `{"args": {"type": "object"}}` | The whole schema |

   Level 2 and level 3 are for a schema that is very large, or that causes
   failures. Level 3 for many tools of one API becomes the `call_api`
   pattern of
   [consolidate tools](references/improving_agents/techniques/consolidate-tools.md).
3. **Write the guide skill.** Its structure, and the choice of one skill
   for the tool set or one skill for each group of tools, are in
   [guide skill for a tool set](references/improving_agents/techniques/guide-skill-for-a-tool-set.md).
   Give each wrapped tool a leaf file: what the tool does, when to call
   it, the full schema of what the wrapper leaves out, examples, and the
   rules. Copy the original text, and remove only what is wrong.
4. **Write each wrapper's description in three parts.** What the tool is,
   in one sentence. When to call it, in one sentence. Then: "Before the
   first call, read `<skill path>`." Keep each rule that the agent needs at
   the moment of the call in the description. A rule that is in the skill
   only is read once in a run, not at each call.
5. **Validate in the wrapper, at level 2 and level 3.** The provider no
   longer checks the part of the schema that you removed. So the wrapper
   checks each call against the full schema before it calls the original
   tool. Without that check, the agent gets the original tool's error, or
   no error, and it cannot find the fix. The best error names each field
   that is wrong and gives the schema of that part, so that the agent can
   correct the call from the error alone. The minimum is an error that
   says the arguments do not match, and names the leaf file to read. With
   that error, the agent must read the skill to find the fix. So prefer the
   full error. See
   [errors the agent can act on](references/improving_agents/techniques/errors-the-agent-can-act-on.md).
6. **Attach the wrappers and drop the tools that they replace**, on the
   same run config. Remove the prompt text that the skill now holds.
7. **Make it an experiment of its own.** It changes many tools at once.
   With another change in the same candidate, the result does not tell
   which change moved it.

## Check that it took effect

Read the new run config. The wrappers are attached, the original tools are
gone, and a smell check now gives a total under the reference, or no
detection. Smoke two or three train items. In each trace, the first call
has fewer input tokens than before, and the agent reads the leaf file
before its first call of each wrapped tool. Count the calls that the
wrapper refuses: at level 2 and level 3, a high count says that the agent
does not read the skill, or that the error does not tell it the fix.

## Budget

Medium cost. The wrappers and the skill are built once. The measurement
covers every active eval, because the change touches every call.

It is a change to the design of the agent. It can improve quality, because
the agent reads less text that does not apply at each step, and it can
reduce the cost and the latency of each call. At run time it adds a cost:
a read of the skill on each run, and at level 2 and level 3 a turn for
each call that the wrapper refuses.

- **The size causes problems**: wrong tool choices, missed rules, runs near
  the context window, or a detection over the critical level. Then it is a
  good early step on any budget, after the removal of unused tools.
- **The goal is only cost or speed.** Then check the prompt cache first. A
  cache that serves the definitions gets most of the saving in cost and
  latency with no change to the harness, so this technique is a late step:
  see [cheaper or faster](references/improving_agents/playbooks/cheaper-or-faster.md).
- **Leave it out** when the definitions are under the reference and the
  traces show no problem that their size causes.

## If it does not move the evals

Keep it. Keep it when no eval goes down and the input tokens, the latency
or the cost per item fall. When an eval goes down, find the call that
failed. The text that the agent needed at that call goes back into the
description or the schema, at a lower level.

## Priors

None yet.

## Confidence

Low to medium. It is field practice: progressive disclosure, where the
agent reads a short text first and the detail only when it needs it. Agent
products load tool definitions on demand for the same reason. No public
case known to this document measures this change alone. The rule that the
wrapper validates is from first principles: a call that nothing checks
fails in a way that the agent cannot correct.

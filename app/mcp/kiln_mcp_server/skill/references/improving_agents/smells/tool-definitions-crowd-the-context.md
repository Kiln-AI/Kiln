---
title: Tool definitions crowd the context
description: The attached tool definitions - names, descriptions and parameter schemas - are over 80,000 characters (about 20,000 tokens) before the first turn. Code measures them.
reviewed: 2026-12-08
applies_to:
  - tools
detected_by:
  - code
detectors:
  - tool_definitions_size
---

# Tool definitions crowd the context

## What it is

The definition of each attached tool is in the context of every call: its
name, its description and its parameter schema. Together they can be larger
than the prompt. Then the agent reads a large text before each step, and
the same text fills a part of the context window. Each call pays for it in
latency, and in cost where no prompt cache serves it. A few large tools can
cause this, or many small ones. This is a property of the design, whether
an eval passes or fails.

## How to recognise it

In the harness:

- the code detection in your input gives the total size, the share of it
  that is description text, the largest tools, the reference (80,000
  characters, about 20,000 tokens) and the critical level (160,000
  characters, about 40,000 tokens);
- descriptions that hold a manual, and parameter schemas with long
  descriptions, examples or deeply nested objects.

In how the agent runs:

- the first model call of a run has many input tokens before the agent
  reads the request. The usage of each call in a stored trace shows it.

## How to confirm it

- With stored traces, compare the input tokens of the first call with the
  size of the prompt and of the task input. The rest is mostly the tool
  definitions.
- With no trace, the detection is the measure. It counts characters, at 4
  characters a token, so read it as an estimate.
- An unread tool is not measured, so the total can be too low. Kiln's
  smell check lists the unread tools apart from the detections.
- The reference is a default, not a measured optimum. Over the critical
  level, fix this smell before other tool work, unless the goal is only
  cost or speed: then check the prompt cache first.
- **Not this smell:** one long description and small definitions
  elsewhere. That is
  [very long tool description](references/improving_agents/smells/very-long-tool-description.md).

## What it blocks

A new tool, or a new rule in a tool description. Each one is one more text
in a large block, and its effect is hard to see. Over the critical level,
most other tool changes are measured on a harness that will change.

## Remedies

- [Remove or scope tools](references/improving_agents/techniques/remove-or-scope-tools.md),
  first, when the traces show tools that this task does not use.
- [Thin tool definitions](references/improving_agents/techniques/thin-tool-definitions.md),
  when description text is most of the size: short descriptions, with the
  detail in a skill.
- [Consolidate tools](references/improving_agents/techniques/consolidate-tools.md),
  when the number of tools is most of the size, or the tools mirror one
  API, one call for each operation. Tool search, which loads a definition
  only when the agent needs it, is the direct fix where the product offers
  it. Kiln does not offer it today, so a `call_tool` tool with a guide
  skill is the workaround.
- [Fit the tool layer to the agent](references/improving_agents/playbooks/fit-the-tool-layer-to-the-agent.md),
  when other smells of the tools are present too.

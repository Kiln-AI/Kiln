---
name: delegation_and_inputs
description: Build a sub-agent or validate an input transform.
---

# Delegation and input transforms

## sub_agent

Read `references/levers/sub_agent.md` and inspect the existing tool definition with `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_tools_tool_id_definition.md`. When an existing task tool can isolate a repeated subproblem, compare its contract, model cost and observed tool use with the current approach. Creating a new sub-agent requires a task, config and tool binding outside the four-role API. Record a blocked proposal if an existing tool cannot serve the purpose.

## Limits

Keep the assigned model and tool policy, budget and output schema. Count extra model turns in the train traces when comparing a delegated design.

## input_transform

Read `references/levers/input_transform.md`. Inspect the inherited transform on the parent and preserve it for unrelated changes. An input transform changes the shape in which every item reaches the subject. A speculative rewrite requires validation against representative inputs. The shared tuner roles lack a transform-preview operation. Defer changes that require it and name the needed validation in the result.

## Limits

Treat missing fields, rendering errors and changed structured-input semantics as blockers to the proposed transform.

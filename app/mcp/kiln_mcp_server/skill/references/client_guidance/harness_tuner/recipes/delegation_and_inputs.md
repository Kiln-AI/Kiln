---
name: delegation_and_inputs
description: Build a sub-agent or validate an input transform.
---

# Delegation and input transforms

## sub_agent

Read `references/levers/sub_agent.md` and inspect the existing tool definition with `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_tools_tool_id_definition.md`. When an existing task tool can isolate a repeated subproblem, compare its contract, model cost and observed tool use with the current approach. Build a new task and tool binding with the trusted workflow described in `references/client_guidance/harness_tuner/recipes/build_workflows.md`.

## Input transforms

Read `references/levers/input_transform.md`. Use `preview_transform` from `references/client_guidance/harness_tuner/recipes/build_workflows.md` to check compilation, task applicability and rendering. Keep the assigned model and tool policy, budget and locked tools. Read `references/knowledge/train_val_test.md` before inspecting train evidence.

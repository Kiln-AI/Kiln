---
title: Sub-agents
description: A second Kiln task that the subject task calls as a tool - its own prompt, model, tools and output form - created with its tool and attached on a new run config.
reviewed: 2026-11-25
api_docs:
  - references/knowledge/api_docs/get_api_projects_project_id_kiln_task_tools.md
  - references/knowledge/api_docs/post_api_projects_project_id_tasks.md
  - references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md
  - references/knowledge/api_docs/post_api_projects_project_id_kiln_task_tool.md
---

# Sub-agents

## What it is

A sub-agent is another Kiln task in the same project. A Kiln task tool
pins that task and one of its run configs. A run config of the subject
task attaches the tool as `kiln_task::<tool_server_id>`. The subject model
sees one tool: a name, a description and parameters. Each call is one new
run of the sub-agent's task, and the output of that run is the tool's
result.

The sub-agent has its own context, its own prompt, its own model and
thinking level, its own tools and skills, and its own output schema. The
subject model sees only what the sub-agent returns.

## How to change it

1. Read the parent's tools and inspect the task and run config of each
   attached Kiln task tool.
2. Create the sub-agent task. Its instruction is the sub-agent's prompt.
   The properties of its input object schema become tool parameters.
   Without an input schema the tool accepts one string, `input`. Its output
   schema defines the result object. Without it the result is plain text.
3. Save the sub-agent's run config with its model, provider, output mode
   and tools. Expose this task and run config as a Kiln task tool. Set the
   tool's name and description. See `references/knowledge/subagents.md`
   for the API fields.
4. Copy the subject's parent into a new run config. Add the tool ID to
   `tools_config.tools` and drop the tools it takes over. On a train item,
   read the arguments and the returned text in the subject's trace.

Kiln Harness Tuner creates the task, its saved run config and its tool
together, and returns `tool_id`. On a train drive it reports
`sub_agent_calls`, `sub_agent_usage` and `sub_agent_note`, which says
whether the drive's `usage` already includes the nested calls.

Rules of the object:

- **A call is one turn, with no memory.** The sub-agent sees the arguments
  of the call and nothing else: not the conversation, not an earlier call.
  The subject model writes each fact that the sub-agent needs into the
  arguments.
- **The tool pins its run config.** A new prompt, model or schema is a new
  sub-agent, attached in place of the old one on a new run config. Never
  change a sub-agent that a run config uses.
- **The subject model decides to call it.** Nothing calls a sub-agent by
  rule. The tool description and the subject's prompt say when.
- **The tool's name is snake_case**, starts with a letter and has at most
  64 characters. No other tool on the run config has the same name. The
  description has at most 128 characters.

## Limits

Kiln Harness Tuner applies these restrictions to sub-agent experiments.

- Kiln Harness Tuner creates a sub-agent and does not tune it on evals of its own.
  Its effect is measured on the subject's evals.
- A sub-agent created here cannot attach another sub-agent, or a tool that
  reaches the Kiln server or the project's memory.
- A sub-agent can attach an OpenEnv tool. Its calls then run in the world
  of the item that is driven: it reads that scenario, and its writes
  change the final state that an eval reads. A run config whose sub-agent
  has such a tool is always driven as an eval job.
- The model policy holds for the sub-agent. A sub-agent on a model outside
  the policy is refused, and so is a run config that attaches one. When
  the run keeps the baseline's model, a new sub-agent runs on that model,
  with any thinking level.
- No value from a train item goes into the sub-agent's prompt, its tool
  description or its schemas. Code searches each build for copies of train
  content and of eval text, in the sub-agent's text as in the subject's.
- **The latency of a request that calls a sub-agent is not measured**: a
  run's latency is the time of its own model calls. Under `--objective
  speed`, an experiment that adds a sub-agent ends before any spend.
- **Its cost is measured only when the Kiln server writes the sub-agent's
  usage in the run** (Kiln-AI/Kiln#2077 and later). Else the candidate cannot win
  on cost. The record and a train result row (`usage_note`) say what was
  measured, and give the usage of the sub-agent's calls.
- A tool that the user locked stays on the subject. A sub-agent may not
  attach it, or a code tool that calls it.
- Code checks that the lever was applied: a new sub-agent that no timed
  drive calls ends the candidate as `lever not applied`.
- Kiln Harness Tuner does not show the sub-agent's own trace. The subject's trace
  shows the arguments of the call and the returned text.
- The sub-agent's task and its tool stay in the project when the candidate is
  not promoted. The run archives a tool that no run config attaches.
- When the parent's output mode sends the schema as a tool
  (`function_calling`, `function_calling_weak`, or `default` outside Ollama
  and Docker Model Runner), Kiln refuses every call once a tool or a skill
  is attached. Set the mode on the same run config by the fallback of
  [model](references/levers/model.md), step 4, and list it in `change`. The same rule holds
  for the sub-agent's own run config when it attaches a tool or a skill.

## See also

- [Kiln tasks as tools](references/knowledge/subagents.md).
- [Attached tools](references/levers/tool_config.md).

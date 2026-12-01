---
name: delegation_and_inputs
description: Build a sub-agent or validate an input transform.
---

# Build a sub-agent or validate an input transform

## sub_agent

Read the mechanism in `references/levers/sub_agent.md`.

1. Read the parent: `get_run_config` gives its tools. `get_kiln_task_tool`
   shows a sub-agent that it already attaches.
2. Create the sub-agent with one call, `create_sub_agent`. It makes the
   task, one run config and the tool. Its fields:
   - `instruction`: the sub-agent's prompt.
   - `tool_name` and `tool_description`: what the subject model reads to
     decide when to call it.
   - `input_json_schema`: an object schema. Its properties are the tool's
     parameters. Without it, the tool has one string parameter, `input`.
   - `output_json_schema`: an object schema, the form of what comes back.
     Without it, the sub-agent returns plain text.
   - `run_config_properties`: the model, the provider, the output mode,
     and the tools and skills of the sub-agent, as for a run config.
     `get_model_details` gives a model's output mode and context window,
     and `list_available_tools` gives the tools that it can attach.
   The answer gives `tool_id`.
3. Create a new run config of the subject task with `create_run_config`.
   Copy every property of the parent, and add `tool_id` to
   `tools_config.tools`. Drop on the same run config each tool that the
   sub-agent takes over.
4. Smoke it with `run_task` on a train item. The answer gives
   `sub_agent_calls`, and `sub_agent_usage`: the usage of the sub-agent's
   calls. `sub_agent_note` says whether `usage` already holds it.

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

- The tuner creates a sub-agent and does not tune it on evals of its own.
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
  speed`, an arm that adds a sub-agent ends before any spend.
- **Its cost is measured only when the Kiln server writes the sub-agent's
  usage in the run** (Kiln-AI/Kiln#2077 and later). Else the arm cannot win
  on cost. The record and a train result row (`usage_note`) say what was
  measured, and give the usage of the sub-agent's calls.
- A tool that the owner locked stays on the subject. A sub-agent may not
  attach it, or a code tool that calls it.
- Code checks that the lever was applied: a new sub-agent that no timed
  drive calls ends the arm as `lever not applied`.
- The job connection does not show the sub-agent's own trace. The subject's trace
  shows the arguments of the call and the returned text.
- The sub-agent's task and its tool stay in the project when the arm is
  not promoted. The run archives a tool that no run config attaches.
- When the parent's output mode sends the schema as a tool
  (`function_calling`, `function_calling_weak`, or `default` outside Ollama
  and Docker Model Runner), Kiln refuses every call once a tool or a skill
  is attached. Set the mode on the same run config by the fallback of
  [model](references/levers/model.md), step 4, and list it in `change`. The same rule holds
  for the sub-agent's own run config when it attaches a tool or a skill.

## input_transform

Read the mechanism in `references/levers/input_transform.md`.

1. Read the parent's value: `get_run_config` gives
   `run_config_properties.input_transform`. Read `get_task`:
   `turn_mode` and the input schema.
2. Read real inputs with `list_train_items`, to see which fields exist,
   which are optional and how long they are.
3. Write the template. Start from the parent's template when it has one.
   Change only what the experiment's hypothesis names.
4. Check it with `validate_input_transform`. The answer says if Kiln
   compiles the template (`valid`, `error`), if the lever applies to this
   task (`applies`), and on which train inputs the template fails
   (`render_failures`). `sample` is the first user message for one train
   item, with no model call. Name an item with `item_id` to see its text.
5. Create a new run config with `create_run_config`. Copy every property
   of the parent, and set `input_transform`. A template that fails on a
   train input is refused.
6. Drive two or three train items with `run_task`, and read the first
   `user` block in each trace file. It is the rendered template.

Rules of the object:

- **The properties of a run config are fixed when it is created.** A new
  template is a new run config.
- **A field that the input does not have fails the run.** The template is
  strict: an expression that prints `input.note` on an input with no
  `note` is an error, and the item gets no output. Guard an optional field
  with `{% if input.note is defined %}` or with `| default("")`.
- **The template renders text.** Write an object with `| tojson` when the
  model must read JSON.
- **Whitespace**: a line that holds only a block tag (`{% if %}`,
  `{% for %}`) leaves no empty line.
- **`truncate` has a tolerance.** It leaves a text that is up to 5
  characters over the limit whole. A slice (`input.text[:500]`) cuts at
  the exact length.
- On every other lever, keep the parent's `input_transform`. A request
  that leaves it out keeps the parent's: the job connection carries it. `null`
  removes it.

## Limits

- **Single-turn tasks only.** On a multi-turn task `validate_input_transform`
  answers `applies: false`, `create_run_config` refuses a new template,
  and the loop ends an arm that changes the transform.
- **No value from a train item goes into the template**: no item id,
  number, sentence or expected value, and no condition that fits only a
  few train inputs. Code searches each build for copies before it measures
  the build.
- **No text copied from an eval or its judge.** The judge-copy check reads
  the template.
- **A template uses the input only.** It never has the expected output or
  a label, and it cannot call a tool or a model.
- **It changes what the model reads, not what the model returns.** The
  output schema and the output mode are other levers.
- The render check reads train inputs only. An input of another split,
  or of production, can lack a field that every train input has: guard
  each field that the input schema does not require.
- The language has no date parsing. Dates in one ISO form can be compared
  as text. A difference in days cannot be computed.
- A template is at most 20,000 characters. Instructions belong in the
  prompt: a template holds the data and its labels.
- Code checks that the lever was applied. An arm whose `technique` is
  `input_transform` and whose transform is the parent's ends as "lever not
  applied". So does such an arm whose first user message is the parent's
  on every train item.

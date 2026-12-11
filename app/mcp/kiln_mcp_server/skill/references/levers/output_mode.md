---
title: The output mode
description: How Kiln asks the model for output that matches the task's output schema - the run config's structured_output_mode. A change is a model-level swap.
reviewed: 2026-12-02
api_docs:
  - references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md
  - references/knowledge/api_docs/get_api_model_info_model_details.md
  - references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md
---

# The output mode

## What it is

The output mode is the field `structured_output_mode` in
`run_config_properties`. It tells Kiln how to ask the model for output that
matches the task's output schema.

Each value asks in a different way:

| Value | What Kiln sends with the call |
|---|---|
| `json_schema` | The schema, in the provider's structured-output parameter. A provider that supports it constrains the output to it. |
| `function_calling` | The schema, as the parameters of one tool (`task_response`) that the model must call, with the strict flag set. |
| `function_calling_weak` | The same tool, without the strict flag, for a provider that refuses it. |
| `json_instruction_and_object` | The schema as text after the saved prompt, and a request for a JSON object. |
| `json_mode` | A request for a JSON object only, with no schema: the shape comes only from the saved prompt. |
| `json_instructions` | The schema as text after the saved prompt. Nothing is asked of the provider. |
| `json_custom_instructions` | Nothing. The saved prompt must state the JSON shape itself. |
| `default` | Legacy. Kiln chooses at call time: `json_schema` on Ollama and Docker Model Runner, else the tool of `function_calling`, with the strict flag only on OpenAI. |
| `unknown` | Legacy. Kiln looks up the model's default at call time. |

After the call, Kiln checks each output against the schema, in every mode.
An output that does not match fails the run.

## How to change it

1. Read `structured_output_mode` from the parent's `run_config_properties`.
2. Read `default_structured_output_mode` for the model's provider entry
   in `references/knowledge/api_docs/get_api_model_info_model_details.md`.
   Kiln Harness Tuner's `allowed_models` input omits this field.
3. Copy the parent's properties to a new run config and change only
   `structured_output_mode`. Kiln Harness Tuner records `technique: output_mode`.
   In a screening, it also accepts `overrides: {"structured_output_mode": "<value>"}`.
   Its `check` uses the same override to count parseable outputs
   (`count: json_valid`) or tool calls (`attach: probe_tool`, `count: tool_calls`).
   This check cannot set a model, provider or setting.
4. For a model swap, use the mode of the new pair as described in
   [model](references/levers/model.md).

Rules of the object:

- Kiln Harness Tuner treats a mode change as a model-level swap
  (`items.SWAP_KEYS`). It gets judge-free timing drives on all kinds
  of items, including parent passes. The residual block for parent
  failures does not apply. A screening keeps its usual size. Under speed
  or cost only a change of model or provider takes the larger pass sample.
- Kiln Harness Tuner refuses unknown modes and tool-incompatible modes.
  Changing only the mode on a task with no schema is a screening dead end.
- Kiln Harness Tuner checks whether the mode reached the call when it
  differs from the parent's on a timing drive. It looks for
  `task_response` in the two function-calling modes, and
  `# Format Instructions` in the system message for `json_instructions`
  and `json_instruction_and_object`. For other modes the saved run shows
  which mode Kiln read. This alone cannot establish provider compliance.
  A different recorded mode or an unexpected `task_response` call yields
  `lever not applied`. A missing mark yields `lever unverified` and the
  candidate continues.
- Count invalid JSON and schema violations. Kiln Harness Tuner's
  `invalid_output_rate` stop rule defaults to stopping on one invalid
  output. Include schema errors from smoke runs.
- **The properties of a run config are fixed when it is created.**

## Limits

- The lever exists only on a task with an output schema.
- Kiln's model list gives one default mode for each model and provider, not
  the other modes that the model supports. A provider can
  refuse a mode, or the model fail under it: one failed call shows it.
- Under `json_schema`, Kiln removes the number bounds (`minimum`,
  `maximum` and the like) from the schema that it sends, because some
  providers refuse them, and checks the range only after the call.
- **When the run config attaches a tool or a skill, Kiln refuses
  `function_calling`, `function_calling_weak`, and `default` outside
  Ollama and Docker Model Runner**. Each sends the schema as a tool, which
  Kiln does not mix with the agent's tools. An attached skill
  counts: Kiln loads it through a tool. The run fails at its final call.
  The model preflight does not show this: its test call attaches no tools.
- Under another mode, the model can still call its tools less. The setup
  reconnaissance asks whether the baseline model calls an attached tool
  under its mode, and under `json_instructions` when the mode is
  `json_schema`. For every mode it checks whether every baseline output parses as JSON. The answers are in `probe_results`.
- A fine-tune can carry the mode it was trained with. Read it before a
  change (the lever [model](references/levers/model.md)).

## See also

- The playbook [the output contract is not
  met](references/improving_agents/playbooks/output-contract-not-met.md):
  the modes ranked by reliability.
- `references/knowledge/model_create_configs.md`: the fields of
  `run_config_properties`, and the run config payload.
- In a chat with a user:
  `references/client_guidance/chat/running_an_experiment_from_chat.md`.

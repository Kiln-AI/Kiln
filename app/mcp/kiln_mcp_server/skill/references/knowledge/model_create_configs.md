---
name: model_create_configs
description: |
  Run config creation, model parameters, naming rules, and comparison patterns. Load when: creating run configs, swapping models, setting parameters like temperature or thinking_level.
---
# Knowledge: Run Config Creation

All paths in this file are relative to the skill root (the directory containing SKILL.md).

## Knowledge Required

- `references/knowledge/model_work.md` — for shared rules (provider checking, asking before 3+ run configs), tier categories, and provider reference

## Shared Rules

**See `references/knowledge/model_work.md` → Shared Rules** for the full rules on `available_models` API usage, asking before 3+ run configs, and checking connected providers. Those rules apply here too.

## API Docs

Load the relevant endpoint doc **before** making each API call — they have request body schemas, response fields, and parameter details.

| Endpoint | Load |
|----------|------|
| Run configs — API catalog | `references/knowledge/api_docs/run_configs_api_list.md` |
| Providers & models — API catalog | `references/knowledge/api_docs/providers_models_api_list.md` |
| Runs — API catalog | `references/knowledge/api_docs/runs_api_list.md` |
| Prompts — API catalog | `references/knowledge/api_docs/prompts_api_list.md` |
| Tasks — API catalog | `references/knowledge/api_docs/tasks_api_list.md` |
| Tools & MCP — API catalog | `references/knowledge/api_docs/tools_mcp_api_list.md` |
| Evals — API catalog | `references/knowledge/api_docs/evals_api_list.md` |
| GET list available models | `references/knowledge/api_docs/get_api_available_models.md` |
| GET list provider models | `references/knowledge/api_docs/get_api_providers_models.md` |
| GET list run configs | `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md` |
| POST create run config | `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md` |
| PATCH update run config | `references/knowledge/api_docs/patch_api_projects_project_id_tasks_task_id_run_configs_run_config_id.md` |
| GET run config eval scores (test split; for train or val see `references/knowledge/train_val_test.md`) | `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs_run_config_id_eval_scores.md` |
| POST create MCP run config | `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_mcp_run_config.md` |
| GET get task | `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id.md` |
| GET list prompts | `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_prompts.md` |
| GET generate prompt | `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_gen_prompt_prompt_id.md` |
| POST execute run | `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run.md` |
| GET list runs | `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_runs.md` |
| POST create run (without executing model) | `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_runs.md` |

## URL Shape Note

`GET /api/projects/{project_id}/tasks/{task_id}/run_configs` — **no trailing slash**. A trailing `/` returns HTML 404 in some code paths. Also applies to `POST` on the same collection. If you get a 404 on a plural-list endpoint, retry the exact path from the endpoint doc (no trailing `/`).

## Before Creating a Config

1. **Find the exact Kiln model ID:** Use `GET /api/model_info/models` with `search` to fuzzy-match the model name (`references/knowledge/api_docs/get_api_model_info_models.md`), then `GET /api/model_info/model_details` to confirm details, pricing, and which providers support it (`references/knowledge/api_docs/get_api_model_info_model_details.md`).
2. **Verify the `(model_id, provider_id)` pair is actually served — not just that the provider is connected.** A connected provider does not mean every model exists on that provider; e.g. Cerebras is connected does not imply `gpt_oss_120b` is served on Cerebras. Use `available_models` and check the **pair**:

   Read `references/knowledge/api_docs/get_api_available_models.md`, then:
   `call_kiln_api("GET", "/api/available_models", jq_filter="[.[] | select(.provider_id == \"<provider_id>\") | .models[] | {id, supports_function_calling}]")`

   The model_id you intend to POST must appear in that list. If it doesn't, either pick a different provider for that model or pick a different model on the connected provider — do **not** POST a `(model, provider)` pair you haven't confirmed in the response. `agent_overview.connected_providers` only tells you the provider has a valid API key; it does not tell you which models that key gives access to.

   Require `supports_function_calling: true` for tool-bearing tasks.

## Key Parameters

The fields of `run_config_properties`, one line each. When and why to change one, and its limits, are in its lever:

**`run_config_properties` (`type: "kiln_agent"`)**: `model_name`*, `model_provider_name`*, `prompt_id`* (`id::<id>` saved / generator name — generators get frozen into the config and `prompt_id` rewritten to `task_run_config::…`), `structured_output_mode`* (`default` for plaintext tasks), `top_p`, `temperature`, `thinking_level`, `max_output_tokens`, `seed`, `frequency_penalty`, `presence_penalty`, `tools_config: {tools: [ToolId]} | null`, `input_transform: {type: "jinja", template} | null` (template sees `input`; compiled at save; invalid → 422). `*` marks a required field.

- `model_name`, `model_provider_name` — the model and its provider; check the pair as above. Lever: `references/levers/model.md`.
- `prompt_id` — the saved prompt or prompt generator; see "Getting the Prompt ID" below. Lever: `references/levers/prompt.md`.
- `temperature`, `top_p`, `thinking_level` — the provider settings (`thinking_level` only for reasoning models: `"low"`, `"medium"`, `"high"`, or `null` for the model default). Lever: `references/levers/params.md`.
- `max_output_tokens` — integer ≥ 1, or `null` (default) for the provider's limit. The most tokens one model call may generate, reasoning tokens included; a run can make several calls. A reply that stops at the limit empty, or with structured output that does not parse, fails the run with an error that names the limit, and Kiln does not retry it.
- `seed` — integer from 0 to 2147483647, or `null` (default). Providers that take a seed make a best effort to repeat the same output for the same request; dropped for models that do not take one.
- `frequency_penalty` — number from -2 to 2, or `null` (default). A positive value lowers the chance of a token the more often it already appears in the reply; dropped for models that do not take it.
- `presence_penalty` — number from -2 to 2, or `null` (default). A positive value lowers the chance of any token that already appears in the reply; dropped for models that do not take it.
- `structured_output_mode` — how the model produces JSON: `"json_schema"`, `"json_instruction_and_object"`, `"json_instructions"`, `"default"` and the others of the endpoint doc. Lever: `references/levers/output_mode.md`.
- `tools_config` — the tools and skills the run config attaches, or `null` for none (`references/knowledge/tools.md`, `references/knowledge/adding_skills.md`). Lever: `references/levers/tool_config.md`.
- `input_transform` — optionally reshape the task input before it reaches the model, e.g. drop fields the model shouldn't see, or render structured JSON as prose: `{"type": "jinja", "template": "..."}`. The template sees one variable `input` (the parsed input object, so `{{ input.field_name }}`), and its rendered text becomes the first user message. `null` (default) passes the raw input through. The template is compiled when the config is saved; an invalid template returns 422.

## Kiln Name Validation

Resource names (run configs, specs, prompts, etc.) must follow these rules:
- **Forbidden characters:** `. , ; : = / \ ? % * | < >`
- **No consecutive whitespace or underscores**
- **No leading/trailing whitespace or underscores**
- **No newlines**

Key trap: model names like "GPT-4.1" contain a period — use "GPT4p1" or "GPT 4-1" in resource names instead.

## Getting the Prompt ID

Before creating a run config you need a `prompt_id`. Load the endpoint doc, then use this filter — the response is an object with `.prompts` and `.generators` arrays, not a flat array:

```
# read first: references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_prompts.md
call_kiln_api("GET", "/api/projects/{project_id}/tasks/{task_id}/prompts",
  jq_filter=".prompts[0].id // .generators[0].id")
```

Use the returned ID as the `prompt_id` in the run config body. If `.prompts` is empty, fall back to the first generator ID (a built-in prompt builder); the run config freezes it, as in prerequisite 1 below.

> ⚠️ **Three hard prerequisites — all have caused bugs when skipped:**
>
> 1. **`prompt_id` must come from a real `GET /prompts` call on THIS task**: a saved prompt's `id::<id>` from `.prompts`, or a generator's id (such as `"simple_prompt_builder"`) from `.generators`. A generator gets frozen into the config, and `prompt_id` is rewritten to `task_run_config::…`. Do NOT copy from an existing run config's `run_config_properties.prompt_id` — that's a second-hand reference (the prompt may be deleted or belong to a different task). Use the filter above; `.[] | {id, name}` is wrong (response is not a flat array).
> 2. **Name validation:** Periods, slashes, colons, and other forbidden chars (see "Kiln Name Validation" below) cause `Name: Name is invalid` (422). Model versions like "3.3" / "4.1" become "3p3" / "4p1". **Sanitize before POSTing.**
> 3. **`POST /prompts` and `GET /prompts` both return the prefixed form** (`"id::197516709367"`), which is what `/run_configs` requires — use it as-is. If you just created the prompt this turn, use the `id` of the POST response. Sending the bare form to `/run_configs` returns `422 Invalid prompt ID`.

## Creating a Run Config

The properties of a run config cannot be changed after creation (PATCH changes only its name, starred flag and prompt name): a change is a new run config. For an experiment, the lever's rule applies: copy every property of the parent run config and change one (`references/levers/index.md`; in a chat with a user, the procedure is `references/client_guidance/chat/running_an_experiment_from_chat.md`).

```
# read first: references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md
call_kiln_api("POST", "/api/projects/{project_id}/tasks/{task_id}/run_configs", body={
  "name": "GPT4p1 Mini Simple",  # period-free; "GPT-4.1" → "GPT4p1"
  "description": "Testing GPT-4.1 Mini with simple prompt at default temperature",
  "run_config_properties": {
    "type": "kiln_agent",
    "model_name": "gpt_4_1_mini",
    "model_provider_name": "openai",
    "prompt_id": "<UUID from GET /prompts above — NOT a literal>",
    "top_p": 1.0,
    "temperature": 0.7,
    "structured_output_mode": "json_schema",
    "thinking_level": null,
    "tools_config": null,
    "input_transform": null
  }
})
```

Batch-creating 3+ run configs, when a task's own agent creates them: use a code tool wrapper rather than looping API calls (`references/knowledge/code_tool_wrappers/batch_with_errors.md`). When you create run configs yourself, call `call_kiln_api` once for each.

After creation, deep-link to the config: [View Config](http://localhost:8757/optimize/{project_id}/{task_id}/run_config/{rcid}).

## Provider Reference

**See `references/knowledge/model_work.md` → Provider Reference** for the full provider table with IDs and notes.

## See also

When and why, in the knowledge: `references/levers/params.md`, `references/improving_agents/techniques/thinking-level-ladder.md`, `references/levers/output_mode.md`, `references/improving_agents/playbooks/output-contract-not-met.md`, `references/improving_agents/techniques/state-the-output-contract.md`, `references/levers/input_transform.md`, `references/levers/model.md`, `references/levers/new_tool.md`, `references/levers/prompt.md`, `references/levers/rag.md`, `references/levers/skill.md`, `references/levers/sub_agent.md`, `references/levers/tool_config.md`, `references/improving_agents/playbooks/the-task-input-misleads-the-model.md`, `references/improving_agents/smells/input-with-fields-the-task-does-not-need.md`, `references/improving_agents/smells/very-long-input-field.md`, `references/improving_agents/techniques/keep-only-the-fields-the-task-needs.md`, `references/improving_agents/techniques/add-computed-input-features.md`, `references/improving_agents/techniques/cut-long-input-text.md`, `references/improving_agents/techniques/remove-a-misleading-input-field.md`.

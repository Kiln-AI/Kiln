---
title: The model and the provider
description: The model and the provider that a run config names, chosen from what the run's model policy allows. Existing fine-tunes are candidates too.
reviewed: 2026-12-02
api_docs:
  - references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md
  - references/knowledge/api_docs/get_api_model_info_models.md
  - references/knowledge/api_docs/get_api_model_info_model_details.md
  - references/knowledge/api_docs/get_api_model_info_providers.md
  - references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md
---

# The model and the provider

## What it is

A run config names one model and one provider, in `model_name` and
`model_provider_name`. The same model can be served by more than one
provider. A fine-tune that already exists is a model too, with the provider
`kiln_fine_tune`.

The settings of the model (thinking level, temperature, top-p) are the
lever [params](references/levers/params.md). The output mode is the lever
[output_mode](references/levers/output_mode.md).

## How to change it

1. Read what the run allows:
   `references/knowledge/api_docs/get_api_model_info_models.md` gives each
   model with its `ready` provider entries: the pairs that the Kiln server
   offers and the run's model policy allows. Each row has the list price,
   the context window, the release date and the tags.
   `references/knowledge/api_docs/get_api_model_info_model_details.md` gives
   one model's notes for agents (`agent_notes`), and per provider entry the
   capability flags (tool calls, structured output, vision), the thinking
   levels and `default_structured_output_mode`.
   `references/knowledge/api_docs/get_api_model_info_providers.md` gives the
   notes on each provider, for example data retention or routing.
2. Change it in one of two ways:
   - **A screening**: candidates with `overrides` of `model_name`
     and `model_provider_name`, a thinking level when the new model needs
     one, and the output mode of step 4. Code makes and measures each
     candidate's run config.
   - **An experiment**: you make a new run config with
     `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md`.
     You copy every property of the parent, change the model and the
     provider, and set the output mode of step 4.
3. A thinking level comes from the new model's own list. A level of the
   old model can be missing on the new one.
4. **Use the new model and provider's default output mode.** The parent
   mode may be refused or work less well. Take `default_structured_output_mode`
   from step 1. If missing, `default` or `unknown`, use the parent's mode.
   With tools or skills, Kiln refuses schema-as-tool modes (see
   [output mode](references/levers/output_mode.md)). Use
   `json_instruction_and_object` in that case, or name `json_schema`
   when a quick check or earlier screen established support. The list in
   step 1 gives only the default. On tasks without a schema it has no effect.
   In a direct API call, set the mode explicitly. Kiln Harness Tuner
   applies these defaults to a changed pair when the request omits the
   mode and tests the choice in preflight. It keeps an explicit mode,
   including one an experiment sets to test both changes. It reports a
   note when a swap names the parent's mode and the new default differs.

Rules of the object:

- **The model policy is checked at create.** Code refuses a model or a
  provider that the policy does not allow.
- **The properties of a run config are fixed when it is created.**
- **Code checks that the swap reached the call.** A drive that another
  model or provider served gives the verdict `lever not applied`.
- **Invalid output just after a swap points first to the output mode**,
  not to a weaker model. When a swap stops on invalid output, or every run
  fails, check its mode against step 4 before you record the model as
  refuted: the new model's default, or the fallback on a run config with
  tools. A swap with the wrong mode is a fault of the build.

## Limits

- **The model is a lever only when `allowed_models` lists another
  model.** The user chooses that list at start-up (`--models keep`,
  `--models any` or a model policy). When the list holds the baseline's
  model alone, the subject model is the environment that the task is tuned
  for, and you plan no model swap. A request of the user that forbids a
  model change also excludes it.
- An experiment does not start a fine-tune. It can choose one that exists,
  when the policy allows `kiln_fine_tune` and the server lists it. A
  fine-tune can be made for another task, or carry its own prompt and
  output mode: read what it is before you plan it.
- The capability flags, the prices and the notes are Kiln's and
  models.dev's data. They can be missing or wrong for one pair. A quick
  check or one drive shows what the pair does on the task.
- Code refuses a pair that the policy refuses. Use `ready`
  pairs only: a pair that the server does not offer fails when it runs. A
  good model with the status `not_connected` is a finding for the report:
  the user can connect that provider for the next run.

## See also

- `references/knowledge/model_work.md`: the model facts, the tiers, the
  providers and the model info endpoints.
- `references/knowledge/model_create_configs.md`: the run config payload,
  the model and provider check, and the name rules.
- In a chat with a user:
  `references/client_guidance/chat/running_an_experiment_from_chat.md`.

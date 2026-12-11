---
name: catalog
description: Read the assigned task and evaluate permitted model choices.
---

# Read the task and assess available models

### Reading the task

Inspect `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id.md` for instructions, input and output schemas and task requirements. Use `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md` for the saved configs. Its response body is an array. Select the requested ID and inspect `run_config_properties`. Use `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_prompts.md` for saved prompts and `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_gen_prompt_prompt_id.md` to render a permitted prompt. Identify inherited properties before considering a change.

### Models and providers

Read `references/knowledge/api_docs/get_api_model_info_models.md` with query parameters such as `supports_tools`, `provider` and `sort`. Read `references/knowledge/api_docs/get_api_model_info_model_details.md` for one model and `references/knowledge/api_docs/get_api_model_info_providers.md` for connection status. Read the generated pages for the exact field names and current shapes. The catalogs describe provider availability. Cross-check the separate model policy and locks in the dispatch input before choosing a model; availability alone does not grant permission.

For quality, compare capability notes and probe evidence. For speed or cost, prefer the measured task cost over catalog prices. A missing price is unknown; disclose any proxy from another provider. A local provider has no per-token price. Keep the parent's model and provider when the policy allows only that pair.

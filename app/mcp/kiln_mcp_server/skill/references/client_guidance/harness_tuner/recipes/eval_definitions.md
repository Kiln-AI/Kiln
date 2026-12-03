---
name: eval_definitions
description: Read assigned eval definitions and current judges.
---

# Read eval definitions

### Reading the evals

List the assigned task's evals using `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals.md`. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id.md` for an eval's name, description, scores, split definitions and `current_config_id`. Missing or null current configuration means there is no current judge to describe. Resolve the named judge using `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id.md`. A linked specification is available at `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_specs_spec_id.md`. Describe only the requirement supported by those records. Leave examples and held-out results out of the description.

Read `references/knowledge/train_val_test.md` before inspecting eval evidence.

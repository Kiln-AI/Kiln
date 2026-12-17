---
name: describe_eval
description: Read the assigned eval's current judge and optional spec to describe the requirement for setup.
---

# Describe an eval

Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id.md` and `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals.md`. Read the assigned eval; its current_config_id selects the judge at `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id.md`. A superseded judge describes a different requirement.

When the eval names a spec, use `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_specs_spec_id.md` and the collection fallback `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_specs.md`. A missing optional spec belongs in detail. Describe the criterion from the current judge when possible.

Return EvalDescription.overview in one line of at most 240 characters describing the problem. Trusted setup prefixes the issue. In description, give the desired behavior, observable failure and actual threshold or form. Use failed_expected with the cause only when authorized reads cannot produce a description. This job writes nothing.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Use the assigned eval and its current judge. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id.md`.

```json
{"method": "GET", "url_path": "/api/projects/project_example/tasks/task_example/evals/eval_example/eval_config/judge_example"}
```

Read the current judge definition and criteria.

## Detailed procedures

- Read assigned eval definitions and current judges — `references/client_guidance/harness_tuner/recipes/eval_definitions.md`

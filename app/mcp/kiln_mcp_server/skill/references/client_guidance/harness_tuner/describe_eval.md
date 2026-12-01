---
name: describe_eval
description: Read the assigned eval's current judge and optional spec to describe the requirement for setup.
---

# Describe an eval

Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id.md` and `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals.md`. These describe the underlying resources. In the job call the scoped get_eval action with {"id": "<assigned id>"} and use list_evals with {} for the collection fallback. If the individual resource is unavailable, select its exact ID from the permitted collection. A permission refusal is final. Use current_config_id and `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id.md` for the judge definition. Use the get_eval_config action with the eval ID and its current_config_id. A superseded judge describes a different requirement.

When the eval names a spec, use `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_specs_spec_id.md` and the collection fallback `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_specs.md`. A missing optional spec belongs in detail. Describe the criterion from the current judge when possible.

Return EvalDescription.overview in one line of at most 240 characters describing the problem. Trusted setup prefixes the issue. In description, give the desired behavior, observable failure and actual threshold or form. Use failed_expected with the cause only when authorized reads cannot produce a description. This job writes nothing.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Use the assigned eval ID and its current judge ID.

```json
{"method": "POST", "url_path": "/api/harness_tuner/actions/get_eval_config", "body": {"eval_id": "eval_example", "eval_config_id": "judge_example"}}
```

Read the current judge type and criteria from the returned judge. Response body fields: `config_type`, `properties`.

## Detailed procedures

- Read assigned eval definitions and current judges — `references/client_guidance/harness_tuner/recipes/eval_definitions.md`

---
name: build_actions
description: Use permitted build and retrieval actions.
---

# Build a candidate through Kiln

### Building a candidate

1. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md` and select the supplied parent. Copy its complete `run_config_properties`, including model, prompt, inherited tools and settings. Read `references/knowledge/model_create_configs.md` for the required fields. Compare the proposed change with the hypothesis, model policy and locks.
2. If the change needs a prompt, use `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_prompts.md`. For a project skill, use `references/client_guidance/harness_tuner/recipes/skill_bundles.md`. An existing trusted tool or existing RAG stage can be selected from the standard catalogs. Read definitions before changing the tool list. Confirm support for the verdict you plan to measure.
3. Send `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md` with the name, full properties and provenance (`origin: "agent"`, parent in `derived_from_ids`, notes describing the change). Read the returned ID. Compare the resulting config to its parent. Preserve all unrelated fields and other artifacts. For a merge, list the source IDs and their contributions. Never change the default or use a probe fork as parent.
4. Use `references/client_guidance/harness_tuner/recipes/train_evidence.md` for the one bounded train smoke or probe. Report the observed calls, output and trace. The tuning loop runs scored measurements.

Test and create a new Python tool using `references/client_guidance/harness_tuner/recipes/python_tools.md`. Only a person can grant host-code trust. Use an eligible existing artifact where it can test the hypothesis. Record the missing capability and its effect when an experiment depends on it. Leave existing owner-trusted tools and judges in place.

For new sub-agents, retrieval configurations and template previews, read `references/client_guidance/harness_tuner/recipes/build_workflows.md`.

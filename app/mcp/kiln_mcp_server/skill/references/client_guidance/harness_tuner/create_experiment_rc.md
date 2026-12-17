---
name: create_experiment_rc
description: Build one additive, provenance-stamped run configuration for a hypothesis or merge.
---

# Build one experiment

For a supplied `policy_hypotheses` entry, implement only its general
interpretation. Keep training evidence and item IDs out of the harness.
Treat it as an experiment and leave the owner question open.

Read `references/improving_agents/index.md`, the assigned technique and its levers. Start from work.parent_rc_id when supplied, or the baseline RC ID supplied in your input. Read the run config by ID. Never read baseline- or val-tagged memory, including by record ID. Copy the full config, inherited tools and attached skills, and change only what the hypothesis needs. Read `references/knowledge/model_create_configs.md` and `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md`. Read the parent from the run-config list. Preserve the supplied model policy, locks and inherited properties. Keep the default config unchanged.

For project skills read `references/knowledge/adding_skills.md` and `references/levers/skill.md`. Read the inherited skill files, author the complete copy in scratch and submit its files as a new bundle. Attach the returned tool ID. Use existing owner-trusted code tools when applicable. For a new computation on JSON arguments, use the Python tool workflow in `references/client_guidance/harness_tuner/recipes/python_tools.md`. Read the role capability limits in `references/client_guidance/harness_tuner/recipes/build_actions.md` before selecting a retrieval, transform or delegation change.

For a merge, read `references/client_guidance/harness_tuner/merging.md`. For the one allowed rebuild, address every supplied generality_findings, judge_copy_findings, reference_findings or growth_findings entry. Replace memorized answers with a general rule, remove copied judge passages including inherited copies, correct dangling references and shrink the identified additions. Verify the actual artifact. Smoke-test execution on an assigned train input with a drive-only train job; measurement belongs to code.

Return RcBuildResult with the new rc_id, build_notes, human-readable change and technique_id or null. Give change.summary, changes, unchanged, consistency_check and smoke_items as applicable. Preserve existing input transforms. Preview changed templates with `references/client_guidance/harness_tuner/recipes/build_workflows.md`. Stamp provenance at creation and preserve the parent for historical runs. Keep evals, issue status and other experiments outside the build.

## Example call

Read the parent before composing the full candidate. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md`.

```json
{"method": "GET", "url_path": "/api/projects/project_example/tasks/task_example/run_configs", "jq_filter": "[.[] | select(.id == \"parent_example\") | {id,run_config_properties}]"}
```

Preserve the parent properties outside the planned change.

Read the planned technique in `references/improving_agents/technique_index.md`, follow its linked lever and apply its cheap check in the smoke. Adapt its instructions to the subject task. Name only the technique actually built in `technique_id`; use null if none applied.

## Detailed procedures

- Build and verify the assigned config — `references/client_guidance/harness_tuner/recipes/build_steps.md`
- Handle train labels, copied text, growth and dangling references — `references/client_guidance/harness_tuner/recipes/rebuild.md`
- Build and fork a project skill in job scratch — `references/client_guidance/harness_tuner/recipes/skill_bundles.md`
- Combine measured ingredients and attribute their gains — `references/client_guidance/harness_tuner/recipes/merge_construction.md`
- Interpret paged train traces and shared evidence — `references/client_guidance/harness_tuner/recipes/trace_evidence.md`
- Read the assigned task and evaluate permitted model choices — `references/client_guidance/harness_tuner/recipes/catalog.md`
- Read eval definitions, failure cards, train items and subject drives — `references/client_guidance/harness_tuner/recipes/train_evidence.md`
- Use permitted build and retrieval actions — `references/client_guidance/harness_tuner/recipes/build_actions.md`
- Build or assess a retrieval configuration — `references/client_guidance/harness_tuner/recipes/rag_build.md`
- Build a sub-agent or validate an input transform — `references/client_guidance/harness_tuner/recipes/delegation_and_inputs.md`
- Select and verify model and output properties — `references/client_guidance/harness_tuner/recipes/model_properties.md`
- Create a prompt or change the attached skills and tools — `references/client_guidance/harness_tuner/recipes/prompt_skills_tools.md`

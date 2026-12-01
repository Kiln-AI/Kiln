---
name: create_experiment_rc
description: Build one additive, provenance-stamped run configuration for a hypothesis or merge.
---

# Build one experiment

Read `references/improving_agents/index.md`, the assigned technique and its levers. Start from work.parent_rc_id when supplied, or the baseline RC ID supplied in your input. Read the run config by ID. Never read baseline- or val-tagged memory, including by record ID. Copy the full config, inherited tools and attached skills, and change only what the hypothesis needs. Read `references/knowledge/model_create_configs.md` and `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md`. The operation needs a job-bound grant that enforces the parent, task, model policy, locked artifacts and ownership. Keep the default config unchanged.

For project skills read `references/knowledge/adding_skills.md` and `references/levers/skill.md`. Use the granted export of an inherited skill, edit a copy under the job's scratch folder, and attach the returned tool ID. The scoped export_skill_bundle and install_skill_bundle actions and their result fields are described in `references/client_guidance/harness_tuner/api_calls.md`. A server-enforced scratch and ownership grant is required. A candidate can inspect eligible existing code tools. If the build requires creating or testing Python code, return the missing capability. The shared interactive workflow is in `references/knowledge/code_tool_authoring.md`. Read `references/levers/rag.md` or `references/levers/sub_agent.md` for these builds. Corpus overlap, sub-agent model/tool policy, code trust, ownership and spend checks belong to trusted orchestration. Use the job actions list_rag_parts, create_rag_config, index_rag_config and create_sub_agent for these builds. A missing check blocks that action.

For a merge, read `references/client_guidance/harness_tuner/merging.md`. For the one allowed rebuild, address every supplied generality_findings, judge_copy_findings, reference_findings or growth_findings entry. Replace memorized answers with a general rule, remove copied judge passages including inherited copies, correct dangling references and shrink the identified additions. Verify the actual artifact. Smoke-test execution on an assigned train input via the guarded drive; measurement belongs to code.

Return RcBuildResult with the new rc_id, build_notes, human-readable change and technique_id or null. Give change.summary, changes, unchanged, consistency_check and smoke_items as applicable. For an input transform use validate_input_transform to compile and render every train input before creating the config. A render failure or a wrong sample blocks the build. Stamp provenance at creation and preserve the parent for historical runs. Keep evals, issue status and other experiments outside the build.

## Example call

Read the parent before composing the new config. In the response inspect run_config_properties, then apply the single hypothesized change with the scoped create_run_config action.

```json
{"method": "POST", "url_path": "/api/harness_tuner/actions/get_run_config", "body": {"id": "parent_example"}}
```

Check the returned parent ID and preserve its effective properties in the fork. Response body fields: `id`, `run_config_properties`.

Read the planned technique in `references/improving_agents/technique_index.md`, follow its linked lever and apply its cheap check in the smoke. Adapt its instructions to the subject task. Name only the technique actually built in `technique_id`; use null if none applied.

## Detailed procedures

- Build and verify the assigned config — `references/client_guidance/harness_tuner/recipes/build_steps.md`
- Handle train labels, copied text, growth and dangling references — `references/client_guidance/harness_tuner/recipes/rebuild.md`
- Build, export and install a project skill in job scratch — `references/client_guidance/harness_tuner/recipes/skill_bundles.md`
- Combine measured ingredients and attribute their gains — `references/client_guidance/harness_tuner/recipes/merge_construction.md`
- Interpret paged train traces and shared evidence — `references/client_guidance/harness_tuner/recipes/trace_evidence.md`
- Read the assigned task and evaluate permitted model choices — `references/client_guidance/harness_tuner/recipes/catalog.md`
- Read eval definitions, failure cards, train items and subject drives — `references/client_guidance/harness_tuner/recipes/train_evidence.md`
- Use permitted build and retrieval actions — `references/client_guidance/harness_tuner/recipes/build_actions.md`
- Build and index a scoped RAG config — `references/client_guidance/harness_tuner/recipes/rag_build.md`
- Build a sub-agent or validate an input transform — `references/client_guidance/harness_tuner/recipes/delegation_and_inputs.md`
- Select and verify model and output properties — `references/client_guidance/harness_tuner/recipes/model_properties.md`
- Create a prompt or change the attached skills and tools — `references/client_guidance/harness_tuner/recipes/prompt_skills_tools.md`

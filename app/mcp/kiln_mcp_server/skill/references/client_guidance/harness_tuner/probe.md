---
name: probe
description: Run a bounded, ephemeral check using only the supplied train inputs.
---

# Check one mechanism

Read `references/knowledge/train_val_test.md` and the relevant lever. Keep the parent model, provider, thinking level and sampling. A trusted screen owns variants of those parameters. Read `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md` for the shape of the config creation request. Name each ephemeral config PROBE <item id>: followed by its purpose. Never use one as an experiment parent.

Fork item.parent_rc_id when present, otherwise baseline.rc_id from your input. Read the config itself by ID. Never read baseline- or val-tagged memory, including by record ID. Change one thing. Stamp the parent in derived_from_ids and put the question in the notes. Use only the supplied train_inputs and at most max_drives, within max_drives. Poll the drive job, then read the trace for its saved task-run ID. Count the event in the question. Missing traces mean unknown evidence. Work in your own scratch and follow the probe’s skill procedure. For a question about a new Python tool, follow `references/client_guidance/harness_tuner/recipes/python_tools.md` and stay within the assigned drives.

Return ProbeResult with answer, evidence, drives, ephemeral_rc_ids and notes. For a question about a parameter or output mode, compare parent and fork on the same inputs within the drive cap. Choose items that exercise the question. For a tool-call question, two of three calls is yes, zero of three is no, and one of three is unclear unless the question asks whether the model ever calls it. If one observation settles the question, stop there. An empty train_inputs or missing evidence yields unclear with the reason. Give the actual counts and include every ephemeral config you created. Code records the result. Use drive-only train jobs. Leave judging, parent changes and experiment-memory writes to the loop.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Drive one assigned train input on the ephemeral configuration. Use the eval ID supplied with the train input; read that eval’s current_config_id for the judge. Read `references/knowledge/api_docs/post_api_jobs_evals_run.md`.

```json
{"method": "POST", "url_path": "/api/jobs/evals/run", "body": {"project_id": "project_example", "task_id": "task_example", "eval_id": "eval_example", "eval_config_id": "judge_example", "run_config_id": "probe_example", "item_ids": ["train_example"], "split": "train", "judge": false}}
```

Poll the returned job ID and inspect result.driven_runs. A drive-only request starts a fresh execution, so keep its ID and avoid replaying it.

## Detailed procedures

- Run a bounded mechanism probe and record what happened — `references/client_guidance/harness_tuner/recipes/probe_drives.md`
- Author and install a probe skill (read the attached source files) — `references/client_guidance/harness_tuner/recipes/skill_bundles.md`
- Interpret paged train traces and shared evidence — `references/client_guidance/harness_tuner/recipes/trace_evidence.md`
- Read the assigned task and evaluate permitted model choices — `references/client_guidance/harness_tuner/recipes/catalog.md`
- Read eval definitions, failure cards, train items and subject drives — `references/client_guidance/harness_tuner/recipes/train_evidence.md`
- Use permitted build and retrieval actions — `references/client_guidance/harness_tuner/recipes/build_actions.md`

For the run-scoped retrieval inventory or permitted build workflows read `references/client_guidance/harness_tuner/recipes/build_workflows.md`.

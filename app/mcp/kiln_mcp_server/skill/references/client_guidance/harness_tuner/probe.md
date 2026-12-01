---
name: probe
description: Run a bounded, ephemeral check using only the supplied train inputs.
---

# Check one mechanism

Read `references/knowledge/train_val_test.md` and the relevant lever. Keep the parent model, provider, thinking level and sampling. A trusted screen owns variants of those parameters. Read `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md` for the shape of the guarded fork. Name each ephemeral config PROBE <item id>: followed by its purpose. Never use one as an experiment parent.

Fork item.parent_rc_id when present, otherwise baseline.rc_id from your input. Read the config itself by ID. Never read baseline- or val-tagged memory, including by record ID. Change one thing. Stamp the parent in derived_from_ids and put the question in the notes. Use only the supplied train_inputs and at most max_drives, under the job's guarded train-membership, ownership and spend limits. Preserve structured versus plaintext input. Read the trace_path supplied by run_task. Use the private get_task_run action with its id only when the job can prove that it is train. Count the observable event in the question. Missing traces mean unknown evidence. A probe may create a skill only with its own scratch-scoped install grant. It cannot export inherited skills. Return unclear for a question that requires creating or testing a new Python tool.

Return ProbeResult with answer, evidence, drives, ephemeral_rc_ids and notes. For a question about a parameter or output mode, compare parent and fork on the same inputs within the drive cap. Choose items that exercise the question. For a tool-call question, two of three calls is yes, zero of three is no, and one of three is unclear unless the question asks whether the model ever calls it. If one observation settles the question, stop there. An empty train_inputs or missing evidence yields unclear with the reason. Give the actual counts and include every ephemeral config you created. Code records the result. No judging, eval jobs, parent changes or experiment-memory writes.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Use the actual ephemeral config and an item ID supplied for this probe.

```json
{"method": "POST", "url_path": "/api/harness_tuner/actions/run_task", "body": {"run_config_id": "probe_example", "item_id": "train_example", "tags": ["probe"]}}
```

Record which train item was driven and use the trace for the observation. Response body fields: `item_id`, `trace_summary`, `trace_path`.

## Detailed procedures

- Run a bounded mechanism probe and record what happened — `references/client_guidance/harness_tuner/recipes/probe_drives.md`
- Author and install a probe skill (export is builder-only) — `references/client_guidance/harness_tuner/recipes/skill_bundles.md`
- Interpret paged train traces and shared evidence — `references/client_guidance/harness_tuner/recipes/trace_evidence.md`
- Read the assigned task and evaluate permitted model choices — `references/client_guidance/harness_tuner/recipes/catalog.md`
- Read eval definitions, failure cards, train items and subject drives — `references/client_guidance/harness_tuner/recipes/train_evidence.md`
- Use permitted build and retrieval actions — `references/client_guidance/harness_tuner/recipes/build_actions.md`

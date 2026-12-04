---
name: baseline_review
description: Check configuration, train traces and unresolved owner decisions for the assigned baseline.
---

# Review the baseline design

Read `references/knowledge/train_val_test.md` and `references/improving_agents/index.md`. Use baseline.rc_id, samples, detections, earlier_issues, known_smells and known_owner_questions. Inspect the baseline prompt, settings, skills and tool definitions. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md` for the stored config. Trusted setup supplies the seven configuration checks. The smell-check endpoint is chat-only. To interpret the supplied response, read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs_run_config_id_smell_check.md`. Examine detections, checked, unread_tools and unread_skills. An unread resource supplies no evidence of absence.

Use the supplied train trace samples in their assigned order to see which tools and skills the harness actually used. The other five checks depend on trace evidence. A missing sample may leave a detector blind. Check each measurement and reference against the named smell's confirmation procedure. This job does not judge answer correctness, read expected outputs, select traces by score or read the baseline-tagged memory. If a trace contains a label or expected answer in its messages, skip that trace and report the missing blind observation.

Return BaselineReviewResult. Give each detection one detection_checks entry with holds true, false or null and a reason. Give each earlier issue one issue_checks entry with shows true, false or null. Each finding names a known smell ID, evidence, locations and confidence. Put an unmatched design issue in notes. For a decision that only the owner can settle, give two to four options with effects, unless the supplied questions already cover it. Cite at most twelve locations per finding. Return a separate finding for a confirmed code detection only when there is additional evidence. An earlier issue can close only after you inspect its location and establish it is gone. If it persists, also return a current finding. Rank at most five owner questions. Include the conflicting passages, their locations and the index of the conservative default. Trusted code writes and closes issues and queues owner questions. Review makes no writes.

The `train_trace_stats` entry in Run context gives the Markdown summary for your assigned blind sample. Its Items and Tools tables show counts and sizes. The sibling `_stats.json` and `_stats/<eval_id>/<item_id>.json` carry the same counts in JSON. Use the trace route for the actual messages.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Select the trace for an item in the supplied baseline sample. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id_run_config_run_config_id_results.md`.

```json
{"method": "GET", "url_path": "/api/projects/project_example/tasks/task_example/evals/eval_example/eval_config/judge_example/run_config/baseline_example/results", "query_params": {"split": "train"}, "jq_filter": "[.results[] | select((.eval_run.eval_input_id // .eval_run.dataset_id) == \"sample_example\") | {task_run_trace}]"}
```

Use the assigned sample in its given order. A null trace is missing evidence.

Review the prompt, attached tools and skills against `references/improving_agents/index.md`. Use its listed smell ID and explain the observed design issue. For a code-detected smell distinguish the measured fact from the judgment that the design needs changing. Return supported findings only.

## Detailed procedures

- Review a baseline and return supported findings — `references/client_guidance/harness_tuner/recipes/review_smells.md`
- Interpret paged train traces and shared evidence — `references/client_guidance/harness_tuner/recipes/trace_evidence.md`

---
name: trace_evidence
description: Interpret paged train traces and shared evidence.
---

# Read a run trace

## Prepared train counts

For baseline review and experiment analysis, look for `train_trace_stats` in Run context. It maps each assigned run-config ID to a readable `_stats.md` in this session’s private scratch folder. Use the Items and Tools tables for counts and sizes. The sibling `_stats.json` and `_stats/<eval_id>/<item_id>.json` contain the detailed counts. The baseline reviewer receives its assigned blind sample. The analyst receives visible train traces for the measured config and its parent. A withheld or missing trace contributes no counts.

## Reading messages

For an item already measured on train, read the row's `task_run_trace` or its `eval_run.scored_run_id` from `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id_run_config_run_config_id_results.md`. For a new drive use its saved task-run ID. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_runs_run_id_trace_text.md` using that ID. Use `save_to_tmpfile: true` and open `body_path` with the client's permitted file reader when the trace is long. The text includes the system prompt and stored messages. Tool definitions come from `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_tools_tool_id_definition.md`. If Kiln cannot verify an older run’s access to source data, its train result still includes the eligible input and scores, but omits the subject output and trace. A direct trace read is also refused. Use the verified rows or a fresh authorized train drive, and record the gap if the assignment permits no new drive.

Inspect consecutive turns around the observed failure. Record the call, arguments, returned data, tool error or missing call, and the model decision that followed. For speed or cost use the result row's `task_run_usage` and the trusted measurement bundle. Count repeated calls and oversized tool results in the trace. Distinguish reported per-turn usage from estimates derived from a run total. For a baseline review, read only the supplied sample without consulting outcomes.

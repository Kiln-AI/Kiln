---
name: analyze_experiment_results
description: Compare the experiment with its targeted train outcomes and prepare its memory record.
---

# Analyze train results

For each provisional `policy_hypotheses` entry, record whether comparable
train cases support its interpretation. Note counterexamples and gaps in the
experiment verdict. Keep the evidence separate from actual owner answers.

Read `references/knowledge/train_val_test.md`, `references/knowledge/memory.md`, `references/improving_agents/index.md` and the technique. Use the label-free bundle, target and at-risk items, train_repeats, speed_rule and tie_rule when supplied. Compare paired coverage, evidence counts and gaps per eval. Repeated observations of one item do not become independent cases. Give explicit caution for thin or incomplete evidence.

Keep the baseline- and val-tagged memory outside this job. Read only the train evidence specified in your assignment. For every examined failure, identify the decision point before, with or after a tool call, the tool and the failure class. Put one note per examined failing item in failure_notes for the planner's cards. Distinguish a harness failure from a broken dependency or wrong eval expectation. Record confirmed external causes as task-scope issue evidence. For a merge also read `references/client_guidance/harness_tuner/merging.md`.

Judge success against the stated targets and priority, with guardrail losses, cost and latency. When a trusted quality tie rule applies, explain whether the candidate regressed. A veto needs a concrete veto_reason. Code may still submit a qualifying candidate to validation. A measured loss is status ok with successful false. Use failed_expected with detail only when no judgment is possible.

Return ExperimentResult with findings, memory_overview, memory_content and applicable unverified_reason and per_ingredient_outcomes. Use `references/knowledge/memory_formats/experiment_records.md` for the stored lifecycle and the following frozen output format. The overview is at most 280 characters, with one first separator ` — ` between the short experiment label and the front-loaded numeric rows. Format a row as `<score>[↓]: <signed delta>[pp], base=<score>, cand=<score>, n=<n>, p=<p>`. For a binary score multiply all three fractions by 100 and suffix the delta with pp. For a rating keep its units. Mark lower-is-better scores ↓, with a positive delta always favoring the candidate. Put the primary target first, separate other targets with ` | ` and replace overflow with `| +N more`. Put the entire table in the content. Keep identifiers, eval/issue citations, paired row counts and holes, bundle cost, mechanism, caution and the next action within content_budget. Content replaces the opening record. Preserve the candidate and parent rc IDs, issue memory id, eval ids, and the applicable issue:, technique:, idea: and head_to_head_group: lines. Include holes, bundle cost: $<n> and next:. Failure notes carry eval_id, item_id, kind, lost_at and pattern. Use config, eval_data, judge, environment or noise for kind. Set run_config_id for notes on a parent or baseline trace. State the decision point and failure pattern in the memory as well as findings. Trusted code updates the lifecycle record.

Read the `train_trace_stats` paths in Run context for the measured config and its parent. Each Markdown file has Items and Tools tables for visible train traces. The sibling `_stats.json` and `_stats/<eval_id>/<item_id>.json` give per-item and per-turn counts. Use the role’s trace route for messages. A missing trace supplies no evidence about tool use.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Inspect an assigned training item on the candidate, then read the matching item on its parent. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id_run_config_run_config_id_results.md`.

```json
{"method": "GET", "url_path": "/api/projects/project_example/tasks/task_example/evals/eval_example/eval_config/judge_example/run_config/candidate_example/results", "query_params": {"split": "train"}, "jq_filter": "[.results[] | select((.eval_run.eval_input_id // .eval_run.dataset_id) == \"train_example\") | {output, scores:.eval_run.scores}]"}
```

Use the supplied comparison bundle for aggregate counts and repeat evidence.

## Detailed procedures

- Interpret the paired evidence and its coverage — `references/client_guidance/harness_tuner/recipes/read_measurement.md`
- Judge speed, ties, failure patterns and merge attribution — `references/client_guidance/harness_tuner/recipes/decide_train.md`
- Return a reproducible train verdict — `references/client_guidance/harness_tuner/recipes/record_train.md`
- Attribute the ingredients of a merged arm — `references/client_guidance/harness_tuner/recipes/merge_construction.md`
- Interpret paged train traces and shared evidence — `references/client_guidance/harness_tuner/recipes/trace_evidence.md`
- Read eval definitions, failure cards, train items and subject drives — `references/client_guidance/harness_tuner/recipes/train_evidence.md`
- Read and write the permitted memory formats — `references/client_guidance/harness_tuner/recipes/job_memories.md`

For the run-scoped retrieval inventory or permitted build workflows read `references/client_guidance/harness_tuner/recipes/build_workflows.md`.

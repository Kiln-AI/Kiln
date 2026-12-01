---
name: analyze_experiment_results
description: Compare the experiment with its targeted train outcomes and prepare its memory record.
---

# Analyze train results

Read `references/knowledge/train_val_test.md`, `references/knowledge/memory.md`, `references/improving_agents/index.md` and the technique. Use the label-free bundle, target and at-risk items, train_repeats, speed_rule and tie_rule when supplied. Compare paired coverage, evidence counts and gaps per eval. Repeated observations of one item do not become independent cases. Give explicit caution for thin or incomplete evidence.

Keep the baseline- and val-tagged memory outside this job. Use only assigned train evidence and the permitted trace/read operations. For every examined failure, identify the decision point before, with or after a tool call, the tool and the failure class. Put one note per examined failing item in failure_notes for the planner's cards. Distinguish a harness failure from a broken dependency or wrong eval expectation. Use the trusted defect recorder for confirmed external causes. For a merge also read `references/client_guidance/harness_tuner/merging.md`.

Judge success against the stated targets and priority, with guardrail losses, cost and latency. When a trusted quality tie rule applies, explain whether the candidate regressed. A veto needs a concrete veto_reason. Code may still submit a qualifying candidate to validation. A measured loss is status ok with successful false. Use failed_expected with detail only when no judgment is possible.

Return ExperimentResult with findings, memory_overview, memory_content and applicable unverified_reason and per_ingredient_outcomes. Use `references/knowledge/memory_formats/experiment_records.md` for the stored lifecycle and the following frozen output format. The overview is at most 280 characters, with one first separator ` — ` between the short experiment label and the front-loaded numeric rows. Format a row as `<score>[↓]: <signed delta>[pp], base=<score>, cand=<score>, n=<n>, p=<p>`. For a binary score multiply all three fractions by 100 and suffix the delta with pp. For a rating keep its units. Mark lower-is-better scores ↓, with a positive delta always favoring the candidate. Put the primary target first, separate other targets with ` | ` and replace overflow with `| +N more`. Put the entire table in the content. Keep identifiers, eval/issue citations, paired row counts and holes, bundle cost, mechanism, caution and the next action within content_budget. Content replaces the opening record. Preserve the candidate and parent rc IDs, issue memory id, eval ids, and the applicable issue:, technique:, idea: and head_to_head_group: lines. Include holes, bundle cost: $<n> and next:. Failure notes carry eval_id, item_id, kind, lost_at and pattern. Use config, eval_data, judge, environment or noise for kind. Set run_config_id for notes on a parent or baseline trace. State the decision point and failure pattern in the memory as well as findings. Trusted code updates the lifecycle record.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Read only the candidate train items being investigated.

```json
{"method": "POST", "url_path": "/api/harness_tuner/actions/get_train_results", "body": {"eval_id": "eval_example", "run_config_id": "candidate_example", "item_ids": ["train_example"]}}
```

Match each returned train row to the targeted item and identify holes before drawing a conclusion. Response body fields: `rows[].item_id`, `rows[].scores`, `next_offset`.

Name the matching failure-pattern or eval-problem playbook from `references/improving_agents/index.md` in `memory_content` when the trace shows its situation. State the failing decision and where it occurred. When none fits, describe the observed failure in ordinary terms.

## Detailed procedures

- Interpret the paired evidence and its coverage — `references/client_guidance/harness_tuner/recipes/read_measurement.md`
- Judge speed, ties, failure patterns and merge attribution — `references/client_guidance/harness_tuner/recipes/decide_train.md`
- Return a reproducible train verdict — `references/client_guidance/harness_tuner/recipes/record_train.md`
- Attribute the ingredients of a merged arm — `references/client_guidance/harness_tuner/recipes/merge_construction.md`
- Interpret paged train traces and shared evidence — `references/client_guidance/harness_tuner/recipes/trace_evidence.md`
- Read eval definitions, failure cards, train items and subject drives — `references/client_guidance/harness_tuner/recipes/train_evidence.md`
- Read and write the permitted memory formats — `references/client_guidance/harness_tuner/recipes/job_memories.md`

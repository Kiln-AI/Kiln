---
name: batch_plan
description: Select train-side experiments, screens, repeats and probes for the assigned objective and budget.
---

# Plan a batch

Read `references/knowledge/train_val_test.md`, `references/knowledge/experiment_costing.md`, `references/knowledge/memory.md` and `references/improving_agents/index.md`. Begin with the supplied baseline, guidance, constraints, open issues, lever_attempts, previous decisions and owner answers. Compare the matched train successes and failures from permitted failure cards. Name the decision point before proposing a change. Distinguish a bad expectation or external defect from a harness failure. Record a supported external defect in the assigned issue scope; cite the source and affected train items. When `use_train_labels_for_open_questions` is true (the default), treat train labels as evidence of the intended rules. Compare examples and counterexamples to infer a general rule and test it. Declare each unresolved policy interpretation in the arm's `policy_hypotheses` with its supporting train IDs. Honor all explicit guidance and owner answers. Keep the conservative fallback when evidence is insufficient or conflicting, or when the run uses owner-question mode. Inferred rules leave questions open in memory. Exclude external_defects[].blocked_item_ids from the targets for a fix. Skip ideas marked dropped in rejected_ideas, checking the issue and mechanism before spending another slot.

For each candidate, name its technique, lever, hypothesis, measurable effect, target and at-risk items, priority and parent. Named train targets are predictions. Use a `targets` stop rule when every named case is essential. Use label spreads to check for collapsed or missing classes. Use train detectability to estimate the chance of a significant result. A repeat’s changed-item count covers changes in both directions. Weigh a smaller fix by its predicted benefit, risk and cost. Each repeat uses its own clone. When a costly decision depends on a small train difference and at least three paired items differ, request a repeat of both candidate and baseline on the same evals and with the same max_items. With fewer differing pairs, a repeat cannot settle the decision. Repeat clones are excluded from candidates and ancestry.

Cost the build, subject drives, judging and confirmation against the run's objective, remaining minutes and budget. Give every measured arm and each screen candidate its own max_usd and a one-line budget_reason grounded in the value of the finding and the remaining budget. Reserve one slot for the highest plausible upside wildcard whenever the wave has at least three slots. A screen compares allowed variants on common train inputs; trusted code runs it and supplies survivors, stopped candidates, reasons and spend. A probe answers one mechanism question. Remeasure a named existing config when train evidence is missing. Neither probe nor screen results count as experiment wins. Preserve locked_tools and all restrictions. Consider a new Python tool for a general computation on the subject agent's arguments. Budget the tool build and test separately. Keep the current judges fixed. Consider a model or provider swap only when allowed_models includes an alternative and guidance permits it. Fine-tuning and prompt optimizers require explicit kickoff guidance. Never read the baseline- or val-tagged memory, ask for held-out items or drive an eval job. Respect the model and provider policy and the input's screen limits. A probe_phase plan contains only probes and requires at least one. Trusted code returns the answers on phase replan; put the arms in that plan. Use at most one probe phase in a wave.

Keep mutually exclusive variants in one head-to-head group. Separate independent changes. Merge complementary measured wins against the current baseline, name interactions and budget their target evals. Avoid replaying a rejected config. In a wrap-up wave, prioritize pooling or measuring feasible existing candidates. Preserve open uncertainties and explain deferrals rather than filling the budget.

Return the supplied BatchPlan schema with items, rejected_summary, open_questions and applicable probe_phase, screen, loop_exit and failure_notes. Start rejected_summary with the wave label (for example, w3:) and carry unresolved deferrals and counts forward within about 1,200 characters. For open_questions, include question, default_assumed, gates and reask_when. Keep the exact text of an unresolved question so trusted code can deduplicate it. Set loop_exit only with an empty items list and give the reason no work is worth running now. Use existing evals and name unmeasured issues in rejected_summary.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Inspect three measured training items from the assigned baseline. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id_run_config_run_config_id_results.md`.

```json
{"method": "GET", "url_path": "/api/projects/project_example/tasks/task_example/evals/eval_example/eval_config/judge_example/run_config/baseline_example/results", "query_params": {"split": "train"}, "jq_filter": ".results[:3] | map({item:(.eval_run.eval_input_id // .eval_run.dataset_id), scores:.eval_run.scores, output})"}
```

Match failing items to comparable successes before choosing a mechanism.

## Detailed procedures

- Planner inputs, held-out boundaries and protected records — `references/client_guidance/harness_tuner/recipes/plan_inputs.md`
- Speed and cost objectives — `references/client_guidance/harness_tuner/recipes/efficiency.md`
- Screen candidates and interpret a rescreen — `references/client_guidance/harness_tuner/recipes/screens.md`
- Read failure cards, identify constraints and choose a mechanism — `references/client_guidance/harness_tuner/recipes/select_evidence.md`
- Choose independent arms, wildcards and probes — `references/client_guidance/harness_tuner/recipes/prior_attempts.md`
- Unmeasured issues, label spread, smells and owner decisions — `references/client_guidance/harness_tuner/recipes/issues.md`
- Weigh cost, detectability, headroom and sequencing — `references/client_guidance/harness_tuner/recipes/weigh_arms.md`
- Assemble the wave and assign budgets — `references/client_guidance/harness_tuner/recipes/assemble.md`
- Construct fixes, measurements, repeats and probes — `references/client_guidance/harness_tuner/recipes/work_items.md`
- Merge, wrap up and return the batch — `references/client_guidance/harness_tuner/recipes/merge_and_finish.md`
- Interpret paged train traces and shared evidence — `references/client_guidance/harness_tuner/recipes/trace_evidence.md`
- Read the assigned task and evaluate permitted model choices — `references/client_guidance/harness_tuner/recipes/catalog.md`
- Read eval definitions, failure cards, train items and subject drives — `references/client_guidance/harness_tuner/recipes/train_evidence.md`
- Read and write the permitted memory formats — `references/client_guidance/harness_tuner/recipes/job_memories.md`

For the run-scoped retrieval inventory or permitted build workflows read `references/client_guidance/harness_tuner/recipes/build_workflows.md`.

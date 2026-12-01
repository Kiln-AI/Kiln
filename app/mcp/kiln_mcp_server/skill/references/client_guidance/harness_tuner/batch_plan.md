---
name: batch_plan
description: Select train-side experiments, screens, repeats and probes for the assigned objective and budget.
---

# Plan a batch

Read `references/knowledge/train_val_test.md`, `references/knowledge/experiment_costing.md`, `references/knowledge/memory.md` and `references/improving_agents/index.md`. Begin with the supplied baseline, guidance, constraints, open issues, lever_attempts, previous decisions and owner answers. Compare the matched train successes and failures from permitted failure cards. Name the decision point before proposing a change. Distinguish a bad expectation or external defect from a harness failure. The trusted external-defect operation carries the failing source, affected items and repeated evidence into the report. Apply the conservative default to an unanswered owner question and keep the question open. Exclude external_defects[].blocked_item_ids from the targets for a fix. Skip ideas marked dropped in rejected_ideas, checking the issue and mechanism before spending another slot.

For each candidate, name its technique, lever, hypothesis, measurable effect, target and at-risk items, priority and parent. Use label spreads to check for collapsed or missing classes. Check the noise and train detectability floor before assuming a change can move a measured eval. Each repeat uses its own clone. When a costly decision depends on a small train difference and at least three paired items differ, request a repeat of both candidate and baseline on the same evals and with the same max_items. With fewer differing pairs, a repeat cannot settle the decision. Repeat clones are excluded from candidates and ancestry.

Cost the build, subject drives, judging and confirmation against the run's objective, remaining minutes and budget. Give every measured arm and each screen candidate its own max_usd and a one-line budget_reason grounded in the value of the finding and the remaining budget. Reserve one slot for the highest plausible upside wildcard whenever the wave has at least three slots. A screen compares allowed variants on common train inputs; trusted code runs it and supplies survivors, stopped candidates, reasons and spend. A probe answers one mechanism question. Remeasure a named existing config when train evidence is missing. Neither probe nor screen results count as experiment wins. Preserve locked_tools and all restrictions. Defer ideas that require the job to author or test a new Python code tool, and record the missing capability. Consider a model or provider swap only when allowed_models includes an alternative and guidance permits it. Fine-tuning and prompt optimizers require explicit kickoff guidance. Never read the baseline- or val-tagged memory, ask for held-out items or drive an eval job. Respect the model and provider policy and the input's screen limits. A probe_phase plan contains only probes and requires at least one. Trusted code returns the answers on phase replan; put the arms in that plan. Use at most one probe phase in a wave.

Keep mutually exclusive variants in one head-to-head group. Separate independent changes. Merge complementary measured wins against the current baseline, name interactions and budget their target evals. Avoid replaying a rejected config. In a wrap-up wave, prioritize pooling or measuring feasible existing candidates. Preserve open uncertainties and explain deferrals rather than filling the budget.

Return the supplied BatchPlan schema with items, rejected_summary, open_questions and applicable probe_phase, screen, loop_exit and failure_notes. Start rejected_summary with the wave label (for example, w3:) and carry unresolved deferrals and counts forward within about 1,200 characters. For open_questions, include question, default_assumed, gates and reask_when. Keep the exact text of an unresolved question so trusted code can deduplicate it. Set loop_exit only with an empty items list and give the reason no work is worth running now. If eval building is disabled, use existing evals and name unmeasured issues in rejected_summary. Read `references/client_guidance/harness_tuner/eval_building.md` only when its gate applies.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Read a small page of failure cards on the assigned train eval and configuration.

```json
{"method": "POST", "url_path": "/api/harness_tuner/actions/get_failure_cards", "body": {"eval_id": "eval_example", "run_config_id": "baseline_example", "limit": 3}}
```

Use the failing cards and page until the relevant cases are covered. Response body fields: `cards[].item_id`, `total`, `next_offset`.

Use `references/improving_agents/index.md` by the failure, smell or goal that the evidence shows. Check that the task has every listed shape. Record which ordered steps ran and what the traces showed. A step within measurement noise stays open and the next step may run in parallel. When the situation or steps do not fit, propose a trace-backed idea, give the lever in `technique` and write “not in the knowledge” in the hypothesis.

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

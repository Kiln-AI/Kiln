---
name: promote_best
description: Choose among eligible candidates using the supplied aggregate validation tables.
---

# Select a promotion

Read `references/knowledge/train_val_test.md` and `references/knowledge/memory.md`. Use the code-assembled paired val tables, priorities, current baseline, errors, eligibility, integrity flags and ties. No eval jobs, split arguments or item data belong to this job. An unmeasured eval is a gap; an ineligible config cannot win. For quality, prefer a demonstrated gain on a selected eval and score in `evaluation_target`. A qualifying row has enough differing items and a positive delta that is significant or whose interval is wholly positive. A demonstrated regression on any directional guard blocks the candidate. When the selected val gain is statistically inconclusive, only a candidate carrying `reviewable_fix` can qualify on that basis. That field records the predeclared fixes reproduced on train and the risks that held. Check the cost, any other train breaks, the number of predicted fixes that landed and owner priorities. You may choose it as the next tuning baseline when the concrete fix warrants the remaining uncertainty. State that uncertainty in the rationale. A headline mean or an unselected sibling score cannot qualify. Rank eligible candidates by priority, magnitude and objective. Account for coverage rather than pooling incomparable scores.

The gate receives integrity categories and counts. Trusted code marks blocked candidates ineligible. Address each category on a proposed winner in an `Integrity:` line using the available evidence. Follow kickoff guidance and actual owner answers. Under `use_train_labels_for_open_questions`, check each candidate's `policy_hypotheses` against train evidence, actual changes and all constraints. Give the winner's `policy_reviews` for every such question. A missing declaration, conflicting evidence or explicit direction blocks the interpretation. Leave unanswered questions open. A decisive unanswered constraint uses its memory ID in blocked_on so code can distinguish held candidates from rejected ones.

When retaining the incumbent solely because the evidence is inconclusive, leave `rejected_fix_rc_ids` empty. Name a reviewable fix there if a substantive reason rules it out.

Return PromotionDecision with winner_rc_id and winner_experiment_memory_id or both null, rationale and any regressed_issues. Include validation metrics in the rationale destined for the protected val record. Keep baseline and issue lines metric-free. Leave grounds and technique_id to trusted code. Only after an evidence decision with no winner can code apply the once-per-run quality tie for an active, matching technique with the required stance and no loss on an eval, cost or latency. Code applies the decision and records all status changes.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

If necessary, resolve a candidate name from the task configurations. The trusted input already contains the gate tables. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md`.

```json
{"method": "GET", "url_path": "/api/projects/project_example/tasks/task_example/run_configs", "jq_filter": "map({id,name})"}
```

Decide from the supplied paired aggregate evidence. Looking up names adds no measurement.

## Detailed procedures

- Compare aggregate validation evidence and costs — `references/client_guidance/harness_tuner/recipes/gate_evidence.md`
- Return the promotion decision and its rationale — `references/client_guidance/harness_tuner/recipes/gate_decision.md`
- Read and write the permitted memory formats — `references/client_guidance/harness_tuner/recipes/job_memories.md`

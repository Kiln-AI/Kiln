---
name: promote_best
description: Choose among eligible candidates using the supplied aggregate validation tables.
---

# Select a promotion

Read `references/knowledge/train_val_test.md` and `references/knowledge/memory.md`. Use the code-assembled paired val tables, priorities, current baseline, errors, eligibility, integrity flags and ties. No eval jobs, split arguments or item data belong to this job. An unmeasured eval is a gap; an ineligible config cannot win. Compare per-eval priority, significance and magnitude, the headline mean win rate, and cost and latency for the assigned objective. Account for coverage rather than pooling incomparable scores.

A BLOCKED: flag excludes the candidate. For every other integrity flag on a proposed winner, add an Integrity: line to rationale that answers it. Check kickoff guidance before treating a constraint as open. A decisive unanswered constraint uses its memory ID in blocked_on so code can distinguish held candidates from rejected ones.

Return PromotionDecision with winner_rc_id and winner_experiment_memory_id or both null, rationale and any regressed_issues. Include validation metrics in the rationale destined for the protected val record. Keep baseline and issue lines metric-free. Leave grounds and technique_id to trusted code. Only after an evidence decision with no winner can code apply the once-per-run quality tie for an active, matching technique with the required stance and no loss on an eval, cost or latency. Code applies the decision and records all status changes.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Read the aggregate validation tables already prepared by trusted code.

```json
{"method": "POST", "url_path": "/api/harness_tuner/actions/get_val_summary", "body": {}}
```

Compare the candidate tables assembled for the gate. Read the note when no candidate is available. Response body fields: `candidates`, `note`.

## Detailed procedures

- Compare aggregate validation evidence and costs — `references/client_guidance/harness_tuner/recipes/gate_evidence.md`
- Return the promotion decision and its rationale — `references/client_guidance/harness_tuner/recipes/gate_decision.md`
- Read and write the permitted memory formats — `references/client_guidance/harness_tuner/recipes/job_memories.md`

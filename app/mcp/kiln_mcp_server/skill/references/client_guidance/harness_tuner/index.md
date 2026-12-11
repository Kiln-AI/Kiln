---
name: index
description: Entry points for Kiln Harness Tuner jobs using the canonical skill.
---

# Tuner procedures

The launcher selects the role connection and puts the procedure path in the prompt. Open the procedure with the skill tool and follow the assignment in the structured input. Use `references/client_guidance/harness_tuner/api_calls.md` for the API contract and `references/knowledge/train_val_test.md` for evidence access.

| Role | Procedure |
| --- | --- |
| Review | `references/client_guidance/harness_tuner/preflight.md`, `references/client_guidance/harness_tuner/describe_eval.md`, `references/client_guidance/harness_tuner/baseline_review.md` |
| Plan | `references/client_guidance/harness_tuner/batch_plan.md`, `references/client_guidance/harness_tuner/analyze_experiment_results.md` |
| Build | `references/client_guidance/harness_tuner/create_experiment_rc.md`, `references/client_guidance/harness_tuner/probe.md` |
| Validation | `references/client_guidance/harness_tuner/promote_best.md`, `references/client_guidance/harness_tuner/report_writer.md` |
| Offline | `references/client_guidance/harness_tuner/generality_review.md`, `references/client_guidance/harness_tuner/integrity_review.md` |

The shared-role tuner uses existing evals. Its eval-building limits are described in `references/client_guidance/harness_tuner/eval_building.md`. Use only the configured tools and permitted file reader. Report a refused or unavailable operation in the expected result schema. Trusted code owns state transitions, protected memory, promotion and report files.

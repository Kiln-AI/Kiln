---
name: index
description: Entry points for Kiln Harness Tuner jobs using the canonical skill.
---

# Tuner job procedures

Start with the role page named by dispatch. Follow its links to the detailed procedures that apply to your assigned item. These procedures describe the candidate runtime. Trusted startup binds the role, job, project, task, model policy, scratch folder and spend limits. The baseline runtime continues using its own instructions until the candidate passes acceptance.

- preflight — `references/client_guidance/harness_tuner/preflight.md`
- describe_eval — `references/client_guidance/harness_tuner/describe_eval.md`
- baseline_review — `references/client_guidance/harness_tuner/baseline_review.md`
- batch_plan — `references/client_guidance/harness_tuner/batch_plan.md`
- create_experiment_rc — `references/client_guidance/harness_tuner/create_experiment_rc.md`
- probe — `references/client_guidance/harness_tuner/probe.md`
- analyze_experiment_results — `references/client_guidance/harness_tuner/analyze_experiment_results.md`
- promote_best — `references/client_guidance/harness_tuner/promote_best.md`
- report_writer — `references/client_guidance/harness_tuner/report_writer.md`
- eval_build — `references/client_guidance/harness_tuner/eval_build.md`
- generality_review — `references/client_guidance/harness_tuner/generality_review.md`
- integrity_review — `references/client_guidance/harness_tuner/integrity_review.md`

Each role page includes an example request with sample IDs. A job with API tools reads `references/knowledge/api_docs/calling_the_kiln_api.md` before its first call and `references/knowledge/train_val_test.md` before using eval evidence. Read `references/client_guidance/harness_tuner/api_calls.md` for the native-read and private-action request forms. Read the named endpoint reference, substitute assigned IDs and use only the advertised API tool on the assigned connection. A route in the reference does not grant it to a job. A 403 ends the action. For a missing scoped operation, report what is unavailable. Never change connections, call HTTP from a shell, read a project directory, or read another job's responses. For an offline review, trusted startup can retrieve its procedure before launching the reviewer. The reviewer receives the supplied material and no API tools.

The structured schema delivered by dispatch governs fields and status. A measured negative is a normal result. A blocked or impossible job returns the expected-failure envelope and reason. Trusted code owns retry policy, state changes, protected memory, promotion and report files. Unattended runs may finish with open owner questions.

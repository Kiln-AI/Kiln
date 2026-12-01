---
name: eval_build
description: Build an issue-specific evaluation only for an explicitly enabled, scoped eval-build job.
---

# Build an opt-in eval

Read `references/client_guidance/harness_tuner/eval_building.md` first. Both the assigned eval-build job and eval_building true from --experimental-eval-building are required. An ordinary planner or builder cannot perform these writes. If the separate scoped grant is missing, report the blocked operation. The candidate server refuses Python judges, including judge tests that supply code.

Given the issue and baseline config, specify the failure to reproduce. Choose its eval type, judge, priority and disjoint split sizes. Size train for the paired verdict and validation for confirmation. Use `references/knowledge/train_val_test.md`. Scoped operations must bind the run, task and newly owned spec/eval/judge IDs, enforce the training-only execution budget and honor code trust. Generic project-wide edits do not preserve this contract.

Only the eval-build grant can call create_spec, create_eval, add_eval_items, create_eval_config, set_current_eval_config, test_judge and run_train_eval. Set priority p0 through p3 at creation. Populate the owned splits, make the judge current, run baseline reproduction on train and freeze the eval at handoff. Return EvalBuildReport with eval_id, eval_config_id, eval_type, case_count, priority, baseline_headline, reproduced and any not_reproduced_reason. Non-reproduction is a valid outcome. Code links the issue and controls lifecycle changes.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Read the issue specified in the enabled job input.

```json
{"method": "POST", "url_path": "/api/harness_tuner/actions/memory_get", "body": {"ids": ["issue_example"]}}
```

Read the issue returned for the assigned ID. An empty list means there is no readable match. Response body fields: `[].id`, `[].overview`, `[].content`.

## Detailed procedures

- Build an opted-in eval and read its train result — `references/client_guidance/harness_tuner/recipes/eval_actions.md`

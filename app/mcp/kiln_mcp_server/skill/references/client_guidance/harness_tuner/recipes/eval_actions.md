---
name: eval_actions
description: Build an opted-in eval and read its train result.
---

# Build an opted-in eval and read its train result

Operation names here identify entries in the job grant. Use the assigned method and path or scoped action from `references/client_guidance/harness_tuner/api_calls.md`. Use only the operations granted to your role.

### Building an eval (eval_build)

Eval building is experimental and off by default. The loop starts an
eval_build session only when the run turns eval building on; while it is
off, no session has these operations. The candidate server refuses Python judges. If the issue requires one, return the missing capability and the reason the issue could not be reproduced.

| Operation | Fields | Answer |
|---|---|---|
| `create_spec` | `name` (32 characters at most), `definition`, `properties`, `priority?`, `status?`, `tags?`, `evaluate_full_trace?` | the spec |
| `create_eval` | `name`, `output_scores`, `evaluation_data_type`, `description?`, `template?`, `template_properties?` | the eval — the job connection assigns its splits |
| `add_eval_items` | `eval_id`, `split` (`train`/`val`/`test`), `items` (`input`, `output`) | the created items — for an eval created through the job connection only |
| `create_eval_config` | `eval_id`, `name`, `type`, `properties`, `model_name?`, `provider?` | the config — for an eval you created only |
| `set_current_eval_config` | `eval_id`, `eval_config_id` | makes it the eval's judge — for an eval you created only |
| `test_judge` | `eval_id`, `properties`, `final_message`, `task_input?` | the judge's scores on the output you give, or why it skipped (`skipped_reason`, `score_range_errors`) |
| `run_train_eval` | `eval_id`, `run_config_id`, `item_ids?` | an eval job on the eval's TRAIN items only; the job's counts, and `error_message` when it failed |

Val and test items you add are never readable back: `get_train_results`
shows the train items only. Read results with `get_train_results` after
`run_train_eval` returns.

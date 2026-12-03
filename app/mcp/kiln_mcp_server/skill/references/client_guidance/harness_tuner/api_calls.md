---
name: api_calls
description: Use the assigned role and Kiln's documented REST endpoints.
---

# Call Kiln from a tuner role

Open the procedure named by the launcher with the skill tool. Use `call_kiln_api` on the connection the tuner configured. The role controls the allowed HTTP methods, routes and eval data. Dispatch supplies the project, task, identifiers, model policy, locks, budget and output schema. Use those inputs throughout the session. The procedure applies to your particular assignment even when another job shares the role.

Read `references/knowledge/api_docs/calling_the_kiln_api.md` and the named endpoint page through the skill tool. Substitute IDs in `url_path`, pass the documented inputs in `query_params` or `body`, and specify `split` wherever the endpoint requires it. Kiln supplies the role header. Inspect `status_code` and `body`. A 403 ends that action. For a 422 read `body.detail` and check the endpoint's schema before correcting the call.

## Four profiles

| Profile | Sessions | Actions |
| --- | --- | --- |
| `tuner_build` | Builder and probe | Read train evidence, create candidates, drive named train items and record permitted memory. A probe follows its lower drive limit and ephemeral-output rules. |
| `tuner_plan` | Planner and analyst | Read train evidence and permitted memory, and write issue or experiment notes when your procedure assigns that work. Return a plan for builds or runs. |
| `tuner_review` | Preflight, eval description and baseline review | Read definitions and assigned train evidence. The baseline reviewer reads its sample without looking at scores or expected answers. |
| `tuner_val` | Promotion and reporting | Read only aggregate validation evidence and permitted history. The loop supplies the promotion table as input. These sessions make no writes. |

Integrity and generality reviewers work offline on the material supplied by dispatch. All other roles avoid individual validation and test examples. Train-side roles avoid validation and test metrics. Use `references/knowledge/train_val_test.md` for split arguments and limits.

## Evidence, size and errors

Read the assigned eval for its `current_config_id` (`references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id.md`). Train rows come from `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id_run_config_run_config_id_results.md` with `query_params: {"split":"train"}`. The response has a `results` array. For a small sample, `jq_filter: ".results[:3]"` limits the returned JSON. Use ordinary jq on the successful body after Kiln checks access. A filter selects from data the caller can already read. Validation uses the supplied aggregate table or the documented score summaries with `split=val`.

Read a permitted run's plain-text trace via `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_runs_run_id_trace_text.md`. Set `save_to_tmpfile` for long answers and open the returned `body_path` with a permitted file reader. Only read the answer files issued for your work. Retry reads with narrower arguments when needed. If a write reached Kiln and its response could not be used, inspect the created records before attempting it again.

See `references/client_guidance/harness_tuner/recipes/catalog.md` for model and config reads, `references/client_guidance/harness_tuner/recipes/train_evidence.md` for train drives, and `references/client_guidance/harness_tuner/recipes/build_actions.md` for candidate writes.

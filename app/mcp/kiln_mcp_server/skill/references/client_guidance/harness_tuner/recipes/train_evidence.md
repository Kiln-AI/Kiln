---
name: train_evidence
description: Read eval definitions, failure cards, train items and subject drives.
---

# Train evidence

For planning and experiment analysis, `prior_failure_notes` in the run context contains up to 24 previously recorded observations on source rows that remain visible in the frozen train set. Each note identifies the eval, item and run configuration where it was observed. Check that configuration’s train evidence before applying a note to a different candidate. Blind baseline review does not receive this history.

### Failure cards

Build a comparison from the assigned eval, current judge and baseline or candidate. Read `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id.md`, then `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id_run_config_run_config_id_results.md` with `split=train`. For each selected row record the train item ID (`eval_run.eval_input_id` or `eval_run.dataset_id`), scores, output and decision visible in the trace. Read the expected answer for an eligible EvalInput using `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_eval_inputs_eval_input_id.md`. For a dataset-backed item use its authorized task-run data and ratings. Record missing labels explicitly.

Compare a failure to a passing item that needs the same decision. Look for evidence that distinguishes a harness problem, a wrong or ambiguous label, missing external information and model noise. Join earlier failure notes or issue memories by item ID. Never copy a labelled example, identifying literal or judge wording into a prompt or tool. The baseline reviewer uses its own sample and reads traces without answers or scores.

### Items, drives and runs

The role procedure supplies a standard train-results request. Filter only the documented `results` array; native results have no gateway pagination contract. For a long response, project the needed fields or save the filtered JSON. See `references/client_guidance/harness_tuner/recipes/trace_evidence.md`.

A probe or build smoke sends `references/knowledge/api_docs/post_api_jobs_evals_run.md` with the project, task, eval, its current judge, candidate run config, explicitly named train item IDs, `split: "train"` and `judge: false`. Keep the returned job ID. Poll `references/knowledge/api_docs/get_api_jobs_id.md` or wait using `references/knowledge/api_docs/post_api_jobs_wait.md`. Read `result.driven_runs` on completion and the named run’s trace. An empty or failed drive is missing evidence. Count each drive against the assigned cap. The loop owns scored evaluation and promotion.

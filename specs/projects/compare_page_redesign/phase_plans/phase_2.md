---
status: complete
---

# Phase 2: Comparison Endpoint

## Overview

One request that gives the Compare page every fact about every row: each run config's score and its likely range, how complete it is, and whether it changed against the baseline at each confidence level. The page files, filters and counts in the browser. Nothing in the web app calls it until Phase 4.

## Steps

1. `libs/server/kiln_server/eval_measure`
   - `scores.py`: `score_spec(score: EvalOutputScore) -> ScoreSpec`. `comparable_scores` uses it. The endpoint needs a spec for informational scores too, which `comparable_scores` leaves out.
   - `rows.py`: `paired_values(baseline, candidate, key) -> tuple[list[float], list[float]]`, the scores of the cases both sides have one for, in item order. Taken out of `compare_rows`, which then calls it.
   - Export both from `__init__.py`.

2. `app/desktop/studio_server/services/eval_measurement.py`: move these here from `eval_api.py`, because services can't import routers. `eval_api.py` imports them.
   - `summary_eval_config`, unchanged.
   - `_cached_split`, as `cached_split`.
   - `_EvalScoreTally`, as `EvalScoreTally`, with the counting that is inline in `run_config_eval_scores` today:
     - `add(eval, eval_run) -> bool`: count a run, once per item. True when it's a result, so the caller adds its usage.
     - `percent_complete(dataset_size) -> float`.
   - Building `EvalConfigResult` stays in `eval_api.py`, as `_eval_config_result(tally, eval, eval_config_id, dataset_size)`.

3. `app/desktop/studio_server/api_models/compare_models.py` (new): `ComparisonCell`, `ComparisonRow`, `RunConfigComparison`, as in `architecture.md`. `ScoreLevel` and `ScoreChange` are used as they are.

4. `app/desktop/studio_server/services/run_config_comparison.py` (new)

   ```python
   def compare_run_configs(
       task: Task,
       run_config_ids: Sequence[str],
       baseline_run_config_id: str | None,
       access: EvalAccess,
   ) -> RunConfigComparison
   ```

   - One row per output score of every unarchived eval, on the test split, in eval then score order.
   - Read `eval_config.runs` once per eval and group the runs by run config. Tally each group for `percent_complete` and `n_excluded`, and fold it with `stored_rows` for the scores.
   - Every requested run config has a cell in every row, also when the eval has no default judge.
   - A change needs `percent_complete == 1` on both sides. `score_change` returns `None` for informational scores and for no paired cases, and those are left out.

5. `app/desktop/studio_server/compare_api.py` (new): `connect_compare_api(app)` with `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/comparison`, connected after `connect_evals_api` in `desktop_server.make_app`.
   - `roles(DENY_AGENT, NO_MCP, eval_data=EvalData.NUMBERS)` and `access.require_numbers("test")`.
   - `run_config_ids`: 1 to 10, repeats dropped. 422 when the baseline isn't one of them. 404 for an unknown run config, through `resolve_task_run_config`.
   - Read in `to_thread_retrying_torn_read`.

6. Policy and generated files
   - `test_route_roles.py`: add the route to `EXPECTED_NO_MCP` and `EXPECTED_MARKS`.
   - Regenerate the policy annotations, `api_schema.d.ts` and the skill's API reference.

7. Time the endpoint against `eval_scores` on a generated project with 100 evals and 10 run configs.

## Tests

`eval_measure/test_rows.py`, `test_scores.py`

- `paired_values`: only cases with a score on both sides, in the same order for both.
- `score_spec`: keeps informational scores.

`test_compare_api.py` (new), on projects saved to disk

- Several scores per eval: one row each, with display names, types and directions.
- Priority and tags come from the spec. An eval without a spec has no tags.
- Pass/fail/critical levels are pass rates.
- Changes: 4 one-way flips are significant at Medium only, 5 at both.
- No default judge: null `eval_config_id`, a cell per run config with no level, and other rows unaffected.
- An eval nobody has run, and one with no test cases, still have rows.
- Archived evals are left out.
- An incomplete side, on the baseline or the candidate, has no change but keeps its level.
- An informational score has levels and no change.
- No baseline: no changes.
- Repeated runs count once, averaged.
- `EvalInput` and `TaskRun` sets.
- `percent_complete`, `n_excluded` and `dataset_size` match `eval_scores` on the same data, with skipped and missing runs.
- Eval runs are read once per eval for any number of run configs.
- Fine-tune run configs work.
- 404 for an unknown run config. 422 for no ids, more than 10, and a baseline that isn't one of them. Repeated ids count once.

`test_eval_access_rules.py`: every MCP role is refused, with no case content in the response.

`test_eval_api.py`: the tests for the moved functions follow their new names. Results don't change.

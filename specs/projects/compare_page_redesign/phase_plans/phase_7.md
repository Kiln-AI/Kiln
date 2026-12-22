---
status: complete
---

# Phase 7: Faster Eval Scores

## Overview

Backlog B1. `resolve_split` reads the task's whole item store for each eval, so a request that covers every eval reads the store once per eval. Read each store at most once per request, then pick out each eval's cases in memory. Responses don't change.

Endpoints for a single eval, the model cache, saved data, API shapes and the page's two parallel requests stay as they are.

## Steps

1. `libs/core/kiln_ai/datamodel/eval_splits.py`
   - `TaskItems(task)`: `task_runs` and `eval_inputs`, each read readonly from disk the first time it's asked for, then kept. `resolve_split` stays the only place that knows which store backs a split.
   - `resolve_split(task, eval, split, items: TaskItems | None = None)`. Without `items` it reads the store itself, as today.

2. `app/desktop/studio_server/services/eval_measurement.py`
   - `SplitCache(task)`: one task's `TaskItems` and its resolved splits, for one request. It replaces the plain dict that callers build today, which can't hold the items and relies on callers never sharing it between tasks.
   - `cached_split(eval, cache, split="test")`: takes the task from the cache, and passes the cache's items to `resolve_split`.

3. Callers
   - `run_config_eval_scores` in `eval_api.py`: `cached_split` in place of `resolve_split`.
   - `get_eval_results_summary` and `get_run_config_eval_detectability` in `eval_api.py`, and `compare_run_configs` in `run_config_comparison.py`: build a `SplitCache`.

4. Time both page requests before and after, alone and together, on invented projects of 10, 30 and 100 evals with `EvalInput` cases and 30 evals with dataset runs. Profile what's left if they still slow each other down.

5. `backlog.md`: close B1, with the timings.

## Tests

`test_eval_splits.py`

- Resolving with shared items gives the same split as without, for both stores, every split name, an empty split and an absent one.
- Shared items read each store once for any number of evals, and never read a store that no split uses.

`test_eval_api.py`

- The `resolve_split` stubs accept the new argument. The `cached_split` tests build a `SplitCache`.
- On a project saved to disk with several evals in each store, each request reads each list once and gives the same response as resolving every split on its own: `run_configs/eval_scores`, `run_configs/comparison`, `eval_results_summary` and `eval_detectability`.

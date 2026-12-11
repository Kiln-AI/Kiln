---
status: draft
---

# Component: Kiln APIs (phase 2)

This document gives the detail for phase 2 of the project "Harness Tuner in Kiln": the new and changed REST routes of Kiln, and the shared calculation code behind them. It adds detail to the [architecture](../architecture.md) (section 3) and the [functional spec](../functional_spec.md) (section 4). It may not change a decision of the architecture.

## 0. Words, marks and scope

- **HT** is Kiln Harness Tuner. Behavioral parity is measured at `d410c12b`. Original line-number references in this component are from `d6a9534`; use symbol names against the import revision. `HT:` means the tuner package and `HT-tests:` its tests.
- Paths with no prefix are in the Kiln repository. Line numbers are those of the current code. Section 16 lists what was not verified.
- **A split** is one of an eval's item sets: `train`, `val` or `test`. **A run config** is a saved harness of a task. **A judge config** is an eval config.
- **A replicate** is one of several stored result records of one item, for one run config and one judge config. **Room** is the number of items that are not at the best value of a score. **The floor** is the fewest changed items, all one way, that a paired test can call significant.
- **Pinned** means: an HT test fixes the value, and a Kiln test fixes the same value.
- HT changes nothing in this phase. In phase 4 HT's own code imports the shared functions that 1.3 names. It does not call the routes for them. So each shared function is a plain Python function: no HTTP, no `HTTPException`, no global state.
- **Decided** means: the owner of the project made the decision. The document states it and does not ask it again.
- Sections 2 to 13 give the files, models, algorithm, errors and tests of each part. Section 14 gives the agent policy and the generated files of every part.

## 1. Files and shared rules

### 1.1 Files

| File | Holds |
|---|---|
| `libs/server/kiln_server/statistics_lib.py` | The fix of `mcnemar_exact_p` (section 3). The four floor functions (section 2) |
| `libs/server/kiln_server/statistics_api.py` | The `significance_floor` operation |
| `libs/server/kiln_server/eval_measure/__init__.py`, `scores.py` | `scores.py`: `ScoreSpec`, the score type sets, `paired_test`, `comparable_scores`. `__init__.py` holds imports only: it gives each public name of the package's modules under `kiln_server.eval_measure`, so a caller imports from the package |
| `eval_measure/rows.py` | `ItemScores`, `fold_replicates`, `stored_rows`, `score_values` |
| `eval_measure/detectability.py` | `score_room`, `TrainFacts`, `ValFacts`, `train_facts`, `val_facts` |
| `eval_measure/comparison.py` | `ScoreComparison`, `compare_score`, `compare_rows` |
| `eval_measure/splits.py` | `run_split_filters`, `run_in_splits`: the test of one run against the splits of evals (section 12) |
| `libs/server/kiln_server/smell_checks.py` | The seven configuration thresholds and checks (section 6) |
| `libs/server/kiln_server/trace_text.py`, `run_api.py` | The trace renderer and the route `trace_text` (section 10) |
| `libs/server/kiln_server/run_api.py` | The parameter `exclude_eval_sets` on the two run lists (section 12) |
| `app/desktop/studio_server/services/eval_measurement.py` | `unarchived_evals`, `select_evals`, `eval_detectability`, `paired_comparison`: they read loaded models and build the response models |
| `app/desktop/studio_server/api_models/eval_measurement_models.py` | The response models of sections 5 and 8 |
| `app/desktop/studio_server/eval_api.py` | The routes `eval_detectability` and `paired_comparison`. The `split` parameter (section 7) |
| `app/desktop/studio_server/services/smell_check.py` | The collection of the smell check inputs |
| `app/desktop/studio_server/api_models/smell_check_models.py` | The response models of section 6 |
| `app/desktop/studio_server/smell_check_api.py` | `connect_smell_check_api(app, *, model_info)` |
| `app/desktop/studio_server/services/model_info/service.py`, `model_info_api.py`, `app/desktop/desktop_server.py` | The new method `catalog_model`; `connect_model_info_api` returns its service; the wiring (section 6.3, step 5) |
| `app/desktop/studio_server/services/skill_bundle.py` | The folder rules, the write, the file list and the file read (section 9) |
| `app/desktop/studio_server/skill_api.py` | The three skill bundle routes and their models |
| `libs/core/kiln_ai/utils/validation.py` | New `skill_name_errors` (section 9.2) |
| `libs/core/kiln_ai/adapters/eval/base_eval.py`, `eval_runner.py` | The drive of a job with `judge: false` (section 11) |
| `app/desktop/studio_server/jobs/api.py`, `jobs/workers/eval.py` | Text only, for the same change (section 11.1, step 7) |
| `app/mcp/kiln_mcp_server/skill/` | The skill text (section 13) |

A test file sits beside each module as `test_<module>.py`.

### 1.2 Rules for all new code

1. **Lookups.** `task_run_config_from_id` (`eval_api.py:297`) and `eval_from_id` (`eval_api.py:164`) stay in `eval_api.py`. `smell_check_api.py` imports the first from there, as `jobs/api.py:22-28` does today. This follows the local pattern (conventions H24). The end-of-task summary names it with the rule id E17.
2. **Service code** takes loaded models or plain values. It raises its own error classes. The route maps each error to a status (conventions E16, E17).
3. **Reads of project files** run in one sync function, called through `to_thread_retrying_torn_read`, as `get_run_config_eval_scores` does (`eval_api.py:3525-3533`). A failure of that read is handled as that handler handles it today.
4. **Module level** holds definitions and constants only. No registry, no cache, no lock (conventions B5, C7).
5. **Wiring.** Each new route is added before `connect_kiln_mcp_server` runs (`app/desktop/desktop_server.py:194`). `connect_smell_check_api` is called after `connect_evals_api` (`desktop_server.py:178`). The routes of `kiln_server` are wired in `kiln_server.server.make_app` (`libs/server/kiln_server/server.py:163-167`), which runs first.
6. **A GET route writes nothing** in the project folder.
7. **Comments** do not name HT, this spec or a phase (conventions A1). The table from each Kiln test to its HT test is in this document only.
8. **404 text.** Every "not found" is the text of `not_found_error` (`libs/server/kiln_server/custom_errors.py:26`), from the existing lookup. **422 text** for a bad value is FastAPI's own, with the field named.

### 1.3 What HT imports in phase 4

| HT module | Imports from Kiln | In place of |
|---|---|---|
| `detectability.py` | `kiln_server.statistics_lib`: `significance_floor`, `fewest_significant_wins`, `interval_wins`, `interval_best_case`. `kiln_server.eval_measure`: `ScoreSpec`, `paired_test`, `fold_replicates`, `score_room`, `train_facts`, `val_facts` | The arithmetic of `HT:detectability.py`. The floors: `binary_floor`, `wilcoxon_all_positive_p`, `rating_floor`, `significance_floor`, `fewest_wins`. The interval functions: `_z`, `_wilson`, `paired_ci_low`, `bootstrap_ci_excludes_zero`, `interval_wins`, `interval_best_case`. `score_room`. The arithmetic of `train_row` and of `build_rows` |
| `noise.py` | `kiln_server.statistics_lib`: `fewest_significant_wins`. `kiln_server.eval_measure`: `score_room` | HT's `fewest_wins` and `score_room`, which the noise check takes from `HT:detectability.py` today (`HT:noise.py:77`) |
| `analysis.py` | `kiln_server.eval_measure`: `ScoreSpec`, `BINARY_SCORE_TYPES`, `RATING_SCORE_TYPES`, `fold_replicates`, `compare_score` | The two sets (`HT:analysis.py:86-87`), `ScoreSpec` (`:266-272`), the fold of `_runs_by_item` (`:386-415`), and the arithmetic of `_stats_row` (`:1804-1963`) |
| Configuration detectors | Shared pure checks, current thresholds and source strings | Seven configuration checks (section 6). HT retains detector registration, reporting, blind-input semantics and its five trace-dependent detectors. |
| Gateway trace renderer | Reuse compatible pure parsing functions | Preserve the gateway’s file-writing and parsing contract, section markers, stable paths and generality consumers when relocating that code. Test the existing file fixtures before sharing any rendering code. |

What stays in HT:

- `comparable_specs` (`HT:detectability.py:313`). It reads HT's own planner targets through `expand_targets` (`HT:analysis.py:292`), which stays too. HT does not import `comparable_scores` (4.1).
- `train_detectability` (`HT:detectability.py:334`), the function that reads the stored train rows over REST. HT does not import `stored_rows` (4.1).
- `train_row` and `build_rows`, as the callers that fill HT's own row models. `compare_rows` and `_stats_row` of `HT:analysis.py`, as the callers that pair the rows and build HT's result rows.
- The whole noise check. It calls Kiln's two functions in place of HT's copies. Kiln ports no function for noise.

Release A preserves the tuner's gateway, model catalogue, startup checks and local skill delivery. In Release B, loop agents read procedures through `kiln_skill` and use the permitted REST routes through Kiln MCP. Trusted orchestration still reads stored rows over REST, uses shared calculations and enforces job budgets and model policy. See [gateway and shared skills](gateway_and_shared_skills.md).

## 2. Significance floor

### 2.1 Functions (`statistics_lib.py`)

`PairedTest = Literal["mcnemar_paired", "compare_paired"]`. `SIGNIFICANCE_FLOOR_SEARCH_LIMIT = 10_000` (HT's `_MAX_FLOOR`, `HT:detectability.py:101`).

| Function | Ports | Rule |
|---|---|---|
| `significance_floor(test: PairedTest, alpha: float) -> int` | `binary_floor`, `rating_floor`, `significance_floor` (`HT:detectability.py:114-153`) | `mcnemar_paired`: the smallest `k >= 1` with `mcnemar_exact_p(0, k) < alpha`. `compare_paired`: the smallest `k >= 5` with `wilcoxon_signed_rank_p([1.0] * k) < alpha`. Both stop at the search limit |
| `fewest_significant_wins(test, n: int, room: int, alpha: float) -> int \| None` | `fewest_wins` (`:156-163`) | The floor when `min(room, n) >= floor`. Else `None` |
| `interval_wins(test, n: int, room: int, confidence: float) -> int \| None` | `interval_wins` and `paired_ci_low` (`:183-246`). For `compare_paired` it replaces `bootstrap_ci_excludes_zero` with the closed form below, which gives the same pinned values | `None` when `n <= 0` or `room <= 0`. Else the smallest `k` in `1..min(room, n)` for which: (`mcnemar_paired`) the lower end of `paired_proportion_diff_ci(n - room, 0, k, room - k, z_for_confidence(confidence))` is `> 0`; (`compare_paired`) `((n - k) / n) ** n < (1 - confidence) / 2` |
| `interval_best_case(test, n: int, confidence: float) -> int \| None` | `interval_best_case` (`:249-260`) | The smallest `interval_wins` over `room = 1..n`. The search stops when it reaches 1 |

- HT's copies `_wilson`, `paired_ci_low`, `_z` and `wilcoxon_all_positive_p` are not ported. Kiln's own functions give the same pinned values (run against the current code).
- The rule for `compare_paired` in `interval_wins` is the closed form. It does not call `paired_bootstrap_diff_ci`, whose seeded draw can answer either way at the edge. A test pins this.
- No function for noise is ported. HT's noise check stays in HT and calls `fewest_significant_wins` and `score_room` (1.3).

### 2.2 Request: additions to `StatisticsRequest` (`statistics_api.py:47`)

| Field | Type | Default | Meaning |
|---|---|---|---|
| `operation` | adds the literal `"significance_floor"` | — | |
| `test` | `PairedTest \| None` | `None` | `[significance_floor]` required. `mcnemar_paired` for pass/fail scores, `compare_paired` for rating scores |
| `confidence` | existing | 0.95 | `alpha = 1.0 - confidence` |
| `n` | existing, `ge=1` | `None` | `[significance_floor]` the paired items. Zero returns 422. The binary planning search accepts up to 10,000 paired items because it examines each possible baseline. This operation-specific limit also returns 422 when exceeded |
| `room` | `int \| None`, `ge=0` | `None` | `[significance_floor]` of `n`, the items not at the best value |

`_STATISTICS_DESCRIPTION` (`statistics_api.py:460`) and the module docstring get one line for the operation. The new function `_op_significance_floor(req)` is added to `_OPERATIONS` (`:453`).

### 2.3 Response (a `dict[str, Any]`, as the four operations)

| Key | Value |
|---|---|
| `operation`, `test`, `confidence` | Echoed |
| `floor` | `significance_floor(test, alpha)`. 6 for `mcnemar_paired` at 0.95 |
| `fewest_wins` | `fewest_significant_wins(...)`. Null without `n` or `room` |
| `best_case_change` | `floor / n` when `n` is given and `n >= floor`. Else null |
| `interval_wins` | `interval_wins(...)`. Null without `n` or `room` |
| `interval_best_case` | `interval_best_case(test, n, confidence)`. Null without `n` |
| `interpretation` | One sentence: `At <pct>% confidence, <test> needs at least <floor> changed items, all one way, to call a difference significant.` With `n` and `room`, the sentence ends with `; with <room> of <n> items not at the best value, <fewest_wins> wins are enough in the best case.` or `; with <room> of <n> items not at the best value, no outcome can be significant.` |

**Errors.** Both are a 422, through the route's existing `ValueError` path (`statistics_api.py:482-485`). `test` absent: `'test' is required for significance_floor.` `room > n`: `room must not be greater than n (got room=<room>, n=<n>).` No error path exists for an overflow: section 3 removes the fault.

### 2.4 Tests

`test_statistics_lib.py`:

| Pinned value | HT test (`HT-tests:test_detectability.py`) |
|---|---|
| `significance_floor("mcnemar_paired", a)` is 6, 8, 5 for `a` = 0.05, 0.01, 0.1 | `test_the_floor_is_computed_from_alpha` |
| `wilcoxon_signed_rank_p([1.0] * k)`: `None` at 4; 0.059058229 at 5; 0.036031686 at 6 (`abs=1e-8`) | same |
| `significance_floor("compare_paired", 0.05) == 6`. At 0.01 it is 9, above the 8 of `mcnemar_paired` | same |
| `fewest_significant_wins("mcnemar_paired", 40, 5, 0.1) == 5`; `None` at 0.05 | `test_the_default_floor_follows_the_significance_alpha` |
| `mcnemar_paired`: `(30, 5)` `None`; `(30, 6)` 6; `(30, 30)` 6; `(0, 0)` `None`. `compare_paired`: `(5, 5)` `None` | `test_fewest_wins_needs_the_room_to_reach_the_floor` |
| Lower end of `paired_proportion_diff_ci` with `z_for_confidence(0.95)`: `(5,0,3,2)` 0.0335; `(5,0,2,3)` -0.0493; `(15,0,5,0)` 0.0313; `(15,0,4,1)` -0.0171; `(0,0,1,0)` 1.0; `(50,2,6,2)` -0.0415 | `test_the_interval_route_is_the_servers_arithmetic` |
| `interval_wins("mcnemar_paired", 10, 5, 0.95) == 3`; `(1, 1)` 1; `interval_wins("compare_paired", 20, 10, 0.95) == 4`; `(20, 3)` `None` | same |

Also: with `paired_bootstrap_diff_ci` patched to raise, `interval_wins("compare_paired", 20, 10, 0.95)` is still 4. `test_statistics_api.py`: every output key for `test=mcnemar_paired, n=30, room=6`; every optional output null when only `test` is given, with `floor == 6`; each error of 2.3; `n=0` is a 422; `interpretation` is one sentence; `test_openapi_exposes_operation_enum_and_agent_allow` (`:261`) lists five operations.

## 3. The fix of the exact test

`mcnemar_exact_p` (`statistics_lib.py:425-444`) adds `math.comb(n, k) * (0.5**n)` for each `k`. The product turns a whole number into a float. It raises `OverflowError` from 1,030 changed pairs when the two counts are near each other (run: `(514, 514)` passes, `(515, 515)` and `(600, 700)` raise).

The change, in the function body only:

1. `n = b + c`. With `n == 0` return 1.0, as today.
2. `k0 = min(b, c)`.
3. Add the terms `C(n, 0)` to `C(n, k0)` as whole numbers. Each term comes from the one before: `term = term * (n - k) // (k + 1)`.
4. Return `min(1.0, 2 * tail / 2**n)`: one division of two whole numbers.

The signature and the docstring do not change. No caller catches `OverflowError`, and no route has a text for it.

Tests (`test_statistics_lib.py`):

- `mcnemar_exact_p(600, 700) == approx(0.0060157938610449525)`. `mcnemar_exact_p(515, 515) == 1.0`.
- The values of today's code hold: `(0, 5)` 0.0625; `(0, 6)` 0.03125; `(3, 9)` 0.14599609375; `(10, 25)` 0.01667384780012071; `(100, 140)` 0.011664092317677663; `(0, 0)` 1.0.
- `test_statistics_api.py`: the `mcnemar_paired` operation with 600 items that only side A passes and 700 that only side B passes answers 200.
- The existing tests of the function pass unchanged (`test_statistics_lib.py:107-113`).
- Cost, measured: `(50000, 50500)` takes 0.8 seconds. No limit is added.

## 4. The shared measurement package (`kiln_server/eval_measure/`)

### 4.1 Definitions (`scores.py`, `rows.py`)

| Name | Ports | Definition |
|---|---|---|
| `BINARY_SCORE_TYPES`, `RATING_SCORE_TYPES` | `HT:analysis.py:86-87` | `frozenset({"pass_fail", "pass_fail_critical"})` and `frozenset({"five_star"})` |
| `ScoreSpec` | `HT:analysis.py:266-272` | Frozen dataclass: `key: str` (the score's JSON key), `type: str`, `direction: str` |
| `paired_test(score_type: str) -> PairedTest` | `HT:detectability.py:150-153` | `mcnemar_paired` for a binary type. Else `compare_paired` |
| `comparable_scores(eval: Eval) -> list[ScoreSpec]` | `comparable_specs` (`HT:detectability.py:313-331`) | The scores of `eval.output_scores`, in order, without those of direction `informational`. Key: `EvalOutputScore.json_key()` |
| `ItemScores` | — | Frozen dataclass: `scores: dict[str, float \| None]`, `replicates: int` |
| `fold_replicates(records: Iterable[tuple[K, Mapping[str, float]]]) -> dict[K, ItemScores]` | `_runs_by_item` (`HT:analysis.py:386-415`) | `K` is any hashable item key. One record of an item: its scores. Several records: each score is the mean of the values that are not null, over the records that carry the key; null when none does |
| `stored_rows(runs: Iterable[EvalRun], run_config_id: str, split: ResolvedSplit) -> dict[ItemKey, ItemScores]` | The read of `Analyzer.stored_results` (`HT:analysis.py:1223`) | `fold_replicates` over `(eval_run_item_key(run), run.scores)` for each run with `run.task_run_config_id == run_config_id`, `eval_run_item_key(run) in split` and `run.skipped_reason is None`. The first two tests are those of the results route (`eval_api.py:3117-3122`) |
| `score_values(rows, key: str) -> list[float]` | `HT:detectability.py:290-294` | The values of one score that are not null, over the folded rows |

- A binary value `>= 0.5` is a pass. A folded mean is read at this line after the mean, so replicates `1, 0, 1` are a pass.
- Kiln's datamodel refuses a custom score type and refuses `lower_is_better` on the three types above (`libs/core/kiln_ai/datamodel/eval.py:927-946`). The shared arithmetic also handles lower-is-better binary and rating inputs for compatibility with the tuner's existing callers. It reports an unsupported custom score explicitly.
- An item key is the pair `(source, id)` of `kiln_ai.datamodel.eval_splits`, never a bare id, in every call that Kiln makes.
- `comparable_scores`, `stored_rows` and `score_values` take Kiln's loaded models. Kiln's routes call them. HT does not import them: it keeps `comparable_specs` and its own read of the stored train rows over REST (1.3).

### 4.2 Detectability arithmetic (`detectability.py`)

| Name | Ports | Definition |
|---|---|---|
| `score_room(values: Iterable[float], spec: ScoreSpec) -> int` | `HT:detectability.py:266-278`, `normalize` (`HT:analysis.py:784`) | Binary: the count of values `< 0.5`. Rating: the count of values with `min(1.0, max(0.0, (value - 1) / 4)) < 1 - 1e-9` |
| `TrainFacts` | `TrainDetectability` (`HT:schemas.py`) | Frozen dataclass: `n`, `room`, `unscored`, `floor`, `fewest_wins`, `best_case_change`, `interval_wins` |
| `train_facts(values: Sequence[float], spec, split_size: int, confidence: float = 0.95) -> TrainFacts` | The arithmetic of `train_row` (`HT:detectability.py:281-310`) and `train_interval_wins` of `build_rows` | With `test = paired_test(spec.type)` and `alpha = 1 - confidence`: `n = len(values)`; `room = score_room(values, spec)`; `unscored = max(split_size - n, 0)`; `floor = significance_floor(test, alpha)`; `fewest_wins = fewest_significant_wins(test, n, room, alpha)`; `best_case_change = floor / n` when `n >= floor`, else `None`; `interval_wins = interval_wins(test, n, room, confidence)` |
| `ValFacts` | The val fields of `DetectabilityRow` | Frozen dataclass: `n`, `room_estimate`, `best_case_change`, `interval_best_case`. Each is `int \| None` or `float \| None` |
| `val_facts(train: TrainFacts, spec, val_size: int \| None, confidence: float = 0.95) -> ValFacts` | The arithmetic of the val half of `build_rows` (`HT:detectability.py:370-406`) | `n = val_size`. `room_estimate = round(val_size * train.room / train.n)` when `val_size` is not `None` and `train.n > 0`. `best_case_change = train.floor / val_size` when `val_size >= train.floor`. `interval_best_case = interval_best_case(test, val_size, confidence)` when `val_size` is not `None`. Each is `None` otherwise |

### 4.3 Comparison arithmetic (`comparison.py`)

`ScoreComparison` is a frozen dataclass with the fields of the row in 8.1.

`compare_rows(specs, baseline: Mapping[K, ItemScores], candidate: Mapping[K, ItemScores], confidence: float = 0.95) -> list[ScoreComparison]` ports the pairing of `Analyzer.compare_rows` (`HT:analysis.py:1721-1750`):

1. For each spec, take the item keys, sorted, where both sides have a value that is not null for the score.
2. `values_a` are the baseline values and `values_b` the candidate values, in that order.
3. Call `compare_score(spec, values_a, values_b, confidence)`. One row for each spec, in the order of the specs.

Kiln's route calls `compare_rows`. HT imports `compare_score` only: its own `compare_rows` and `_stats_row` stay as the callers that pair the rows (1.3).

`compare_score(spec, values_a: Sequence[float], values_b: Sequence[float], confidence: float = 0.95) -> ScoreComparison` ports the arithmetic of `_stats_row` (`HT:analysis.py:1804-1963`). It calls the library functions that the two statistics operations call. It does not call `_op_mcnemar_paired` or `_op_compare_paired`, which round the p value.

| | Binary score | Rating score |
|---|---|---|
| Values | Outcomes `1 if v >= 0.5 else 0` | As given |
| `baseline_score`, `candidate_score` | The pass rates | The means |
| `delta` | `candidate_score - baseline_score` | The same |
| `p_value` | `mcnemar_exact_p(n10, n01)`, from the table `(n11, n10, n01, n00)` | `wilcoxon_signed_rank_p([b - a ...])`. `None` under 5 differences that are not zero |
| `ci_low`, `ci_high` | From `paired_proportion_diff_ci(n11, n10, n01, n00, z_for_confidence(confidence))`, which rounds to 4 places | From `paired_bootstrap_diff_ci(values_a, values_b, confidence=confidence)`, rounded to 4 places, as the `compare_paired` operation serves them (`statistics_api.py:443-444`) |
| `significant` | `p_value < 1 - confidence`, on the p value that is not rounded | The same when there is a p value. Else `low > 0 or high < 0`, on the ends before rounding, as `statistics_api.py:413-421` |
| `headroom` | `1 - baseline_score` | `None` |
| `fail_to_pass`, `pass_to_fail` | `n01` and `n10` | `None` |
| `n_differing` | `n01 + n10` | Count paired values whose absolute difference exceeds HT's `_HEADROOM_EPS` |
| `n_room` | Count baseline outcomes away from the best outcome for the score direction | Count baseline scores whose direction-normalized value is below `1 - _HEADROOM_EPS` |

- With no paired item, `n_items` is 0, the new evidence counts are unknown (null for a hole), and `significant` is false. Preserve unknown counts for previously saved result rows. A missing count and a measured zero have different verdict semantics. HT turns such a row into its "hole" (`HT:analysis.py:1733-1746`).
- **The p value is not rounded before the test. Decided.** HT compared the p value rounded to 4 places with 0.05 until now. A p value from 0.04995 up to 0.05 changes side. The owner accepted this.
- **The ends of the interval are not rounded before the test. Decided.** For a rating score with no p value, `significant` is read from the ends of the interval before rounding, as Kiln's statistics operation does (`statistics_api.py:413-421`). HT read the two ends that the operation serves, which are rounded to 4 places (`HT:analysis.py:1905-1916`). So an end that rounds to 0.0 changes side: HT called such a row not significant, and the shared code calls it significant. The owner signed off this change, as the unrounded p value. It is a change to a rule of the method (architecture, section 10).
- The served `ci_low` and `ci_high` are still rounded to 4 places. Only the test reads the ends before rounding.

### 4.4 Tests

Use `tests/test_thin_evidence.py` as the oracle for both score families, both directions, zero versus unknown counts, and the train-only full-room exception. Run the repeat-measurement and tie-promotion suites on the integrated callers. A repeat clone remains outside the candidate pool. The shared calculation returns facts. The tuner keeps authority over train verdicts, validation decisions and tie selection.

| File and case | HT test |
|---|---|
| `test_scores.py`: an informational score gives no spec; an eval with only such scores gives `[]` | `HT-tests:test_detectability.py::test_informational_scores_never_count` (the half without the custom type) |
| `test_detectability.py`: `score_room` of `[1,1,0,0,0]` pass_fail is 3; `[1,0,-1]` pass_fail_critical is 2; `[5,5,4,1]` five_star is 2 | `test_room_is_the_items_not_at_the_best_value` (the three `higher_is_better` cases) |
| `test_rows.py`, `test_comparison.py`: baseline replicates `1, 0, 1` and `0, 0`, candidate `1` and `1`: `n_items 2`, `baseline_score 0.5`, `candidate_score 1.0`, `fail_to_pass 1`, `pass_to_fail 0` | `HT-tests:test_analysis.py::test_replicate_baseline_rows_fold_per_item_and_coverage_counts_items` |
| A null baseline value: the pair is left out, `n_items 1`, `delta 1.0` | `test_null_score_values_are_skipped_in_pairing` |
| No shared item: one row with `n_items 0` and null numbers | `test_no_paired_items_is_a_hole_not_a_row` |
| A rating score with fewer than 5 differences that are not zero: `p_value is None`; `significant` follows the interval | `test_compare_paired_small_n_uses_the_ci_when_wilcoxon_is_omitted` |

New cases: `train_facts` and `val_facts` for 40 values with room 10 give `floor 6`, `fewest_wins 6` and `best_case_change 0.15`; with val size 30 the val `best_case_change` is 0.2 and `room_estimate` is `round(30 * 10 / 40)`; with val size 5 it is `None`; with val size `None` every val fact is `None`. `p_value` and the interval ends equal the library functions for one binary and one rating fixture. A binary fixture with 117 items that pass only on the baseline and 150 that pass only on the candidate has `p_value == approx(0.04998317639678605)` and `significant is True`. A rating fixture with no p value, with `paired_bootstrap_diff_ci` patched to give the lower end 0.00004, has `ci_low == 0.0` and `significant is True`. `stored_rows` leaves out a record of another run config, a record outside the split and a skip record. A `TaskRun` and an `EvalInput` with the same id are two items.

Retain in the shared library and tuner parity suite, even where Kiln’s route cannot currently produce the case: `test_ci_is_sign_normalized_with_the_delta_on_lower_is_better`, `test_five_star_lower_is_better_sign_flip`, and the `lower_is_better` and custom type cases above.

## 5. Detectability of a run config

`GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_detectability`, in `eval_api.py`. Tag `Run Configs`. Summary `Get Run Config Eval Detectability`. First sentence of the docstring: `Report what each eval score can show for this run config, from its stored train rows.` The docstring also says that the route uses no val or test result, and that it returns facts and no verdict.

### 5.1 Query and response

Query: `eval_ids: list[str] | None = None` (repeat the key). The confidence is fixed at 0.95. No other parameter.

`EvalDetectability`: `rows: list[EvalDetectabilityRow]`, in eval order, then score order.

| Field of `EvalDetectabilityRow` | Type | Definition |
|---|---|---|
| `eval_id`, `eval_name`, `eval_config_id` | `str` | `eval_config_id` is the default judge config that was read |
| `score_key`, `score_type`, `direction` | `str` | From the `ScoreSpec` |
| `n`, `room`, `unscored`, `floor` | `int` | `TrainFacts` |
| `fewest_wins`, `interval_wins` | `int \| None` | `TrainFacts` |
| `best_case_change` | `float \| None` | `TrainFacts` |
| `val` | `ValFacts` | Always present: `n`, `room_estimate`, `best_case_change`, `interval_best_case`, from `ValFacts`. Each is null when the eval has no val split |

### 5.2 Algorithm

1. The handler loads the task (`task_from_id`) and the run config (`task_run_config_from_id`). It checks each id of `eval_ids` with `eval_from_id`.
2. `select_evals(task, eval_ids) -> list[tuple[Eval, EvalConfig]]`. With no `eval_ids`: `unarchived_evals(task)`, which is the rule of `run_config_eval_scores` today (`eval_api.py:1347-1355`); that function calls the new helper, so the rule has one copy. With `eval_ids`: those evals, in the order given, duplicates dropped. In both cases an eval is kept only when `eval.current_config_id` is set and names one of its configs. This is HT's rule (`measurable_evals`, `HT:setup.py:672-683`). An eval without one is left out, with no error. The rule is not changed to Kiln's wider rule, `summary_eval_config` (`eval_api.py:1153`), which also takes the only judge config of an eval that names no default. This follows from the owner's rule that HT's method does not change: HT imports the shared code in phase 4 and keeps this rule for its own rows, so the route and HT must give the same rows for the same eval. The summary routes of section 7 keep `summary_eval_config`.
3. For each eval: `specs = comparable_scores(eval)`. With no spec, go to the next eval.
4. `train = resolve_split(task, eval, "train")` (`kiln_ai.datamodel.eval_splits`), which is what the results route resolves. An eval with no train split gives no row, as in HT, where the read of such an eval fails and the eval is dropped (`HT:detectability.py:353-358`).
5. `val = resolve_split(task, eval, "val")`. `val_size = len(val)`, or `None` with no val split. The route uses no result of a val or test item: step 6 keeps only records of train items.
6. `rows = stored_rows(config.runs(readonly=True), run_config_id, train)`.
7. For each spec: `train_facts(score_values(rows, spec.key), spec, len(train))` and `val_facts(...)`. An eval with no stored train row gives rows with `n = 0`.

The service resolves one distinct split filter once for each request, with a dict keyed `(source, filter_id)`, as `_cached_test_split` does (`eval_api.py:1581`).

**Errors.** 404 for an unknown project, task, run config or eval id. 422 for a bad query value. An eval with no default judge config, no train split or no stored row is not an error.

### 5.3 Tests (`services/test_eval_measurement.py`, `test_eval_api.py`)

- Rows for an eval with stored train rows, with the numbers of 4.4.
- No val or test result is used: the fixture stores val and test records with scores that would change `n` and `room`, and the row does not change.
- `n = 0` rows for an eval with no stored row. An eval with no default judge config is absent, also when it has exactly one judge config. An eval with no train split is absent. An archived eval is absent by default and present when `eval_ids` names it. An unknown eval id is a 404.
- `val` is always present. With a val split: the size, `round(val_n * room / n)`, `floor / val_n` and `interval_best_case`. With no val split: four nulls.
- Replicates fold by the mean. A second call returns the same body. The project folder has no changed file after the call.

## 6. Smell check

### 6.1 The pure checks (`kiln_server/smell_checks.py`)

Constants, with a `<NAME>_SOURCE` string each. Preserve current thresholds and source attribution. The numbers are HT's (`HT:smells/thresholds.py`).

| Constant | Value | `_SOURCE` string |
|---|---|---|
| `LONG_PROMPT_CHARS` | `200_000` | `a Kiln default, about 50,000 tokens; no published limit for a system prompt is known` |
| `LONG_TOOL_DESCRIPTION_CHARS` | `4_096` | `Claude Code cuts the description of a tool that loads up front at this length (Claude Code documentation, read 2026-11-13)` |
| `LONG_SKILL_DESCRIPTION_CHARS` | `1_024` | `the maximum length of a skill description in the Agent Skills specification (read 2026-11-13)` |
| `MANY_SKILLS` | `20` | From HT’s current threshold and source string for the startup cost of skill descriptions |
| `SMALL_SKILL_BODY_CHARS` | `400` | From HT’s current threshold and source string for a skill with no other text file |
| `MANY_TOOLS` | `40` | `a Kiln default; not a measured optimum` |
| `OLD_MODEL_MONTHS` | `8` | `a Kiln default; no published value is known` |

The original three default strings name the tuner or an HT module (`HT:smells/thresholds.py:14-17`, `:42-44`, `:48-51`). In Kiln they name Kiln.

Types (frozen dataclasses): `ToolText(tool_id, name, description)`; `SkillText(tool_id, name, skill_md, readable_text_paths)`; `ModelRelease(model_name, display_name, release_date: date | None)`; `SmellInputs(prompt: str | None, tool_ids: Sequence[str], tools: Sequence[ToolText], skills: Sequence[SkillText], model: ModelRelease | None, today: date)`; `SmellDetection(smell, detector, scope, fact, value, reference, reference_source)`. HT's `Detection` (`HT:schemas.py:1769`) has the same field names.

`run_smell_checks(inputs: SmellInputs) -> list[SmellDetection]` runs these seven configuration checks. For checks 1 to 4, a value equal to the limit gives no detection (`>`). Check 5 compares dates, not the count of months: it can report 8 months, one day after the eighth month ends.

| # | `detector` | `smell` | What it measures (HT file under `HT:smells/detectors/`) | `fact` |
|---|---|---|---|---|
| 1 | `long_prompt` | `very-long-prompt` | `len(prompt)`. `None`: silent. One detection at most (`long_prompt.py`) | `The system prompt has {value:,} characters. The reference is {reference:,}.` |
| 2 | `long_tool_description` | `very-long-tool-description` | `len(description)` of each `ToolText` whose description is a string. One detection for each tool over the limit. The name is `name`, else `tool_id`, else `?`, cut at 64 characters (`long_tool_description.py`) | ``The description of the tool `{name}` has {value:,} characters. The reference is {reference:,}.`` |
| 3 | `long_skill_description` | `very-long-skill-description` | `len()` of the `description` in the front matter of each `SkillText.skill_md`, read by `skill_description()`. A file with no text description: silent. The name is cut at 64 (`long_skill_description.py`) | ``The description of the skill `{name}` has {value:,} characters. The reference is {reference:,}.`` |
| 4 | `many_tools` | `too-many-tools` | The count of distinct ids of `tool_ids` that do not start with `kiln_tool::skill::`. A tool whose definition was not read still counts (`many_tools.py`) | `The run config attaches {value:,} tools, not counting skills. The reference is {reference:,}.` |
| 5 | `old_model` | `old-model` | The whole calendar months from the release date to `today`. It fires when `add_months(release_date, 8) < today`. No model or no date: silent (`old_model.py`) | `The run config's model, {display_name[:80]} ({model_name[:80]}), was released on {release_date}, {value} months before {today}. The reference is 8 months.` |
| 6 | `many_skills` | `too-many-skills` | More than 20 distinct attached skill IDs, including unread ones | Preserve the description length when all texts are available |
| 7 | `small_skill` | `skill-too-small-to-earn-its-place` | Trimmed body shorter than 400 characters in a skill whose only readable text file is SKILL.md | One finding per matching skill |

- Ported helpers, unchanged: `skill_description(skill_md) -> str | None`, `add_months(d, months)` (the day is clamped to the last day of the month), `whole_months(start, end)`.
- `SMELL_CHECKS` is a tuple of seven entries (detector, smell, limit, unit, source). The response field `checked` is built from it.
- The sentence of check 5 differs from HT's ("The baseline's model … before this run", `HT:smells/detectors/old_model.py:55-58`), because the function knows no baseline and no run.

### 6.2 Route and models

`GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/smell_check`, in `smell_check_api.py`. Tag `Run Configs`. Summary `Check Run Config For Smells`. First sentence: `Check a run configuration for seven configuration-based smells.` No query parameter. The limits are fixed. The date is today's date of the server, read in the handler.

| Field of `SmellCheckResponse` | Type | Meaning |
|---|---|---|
| `detections` | `list[SmellDetection]` | In the order of the checks; inside a check, in the order of the run config's tools |
| `checked` | `list[SmellCheckLimit]` | The seven configured checks (supported thresholds, independent of input availability): `smell`, `detector`, `reference: int`, `unit: Literal["characters", "tools", "skills", "months"]`, `reference_source` |
| `unread_tools` | `list[str]` | The tool ids whose definition could not be read |
| `unread_skills` | `list[str]` | The tool ids of the attached skills that could not be read |
| `model` | `SmellCheckModel \| None` | `model_name` and `model_provider_name` (from the run config's properties), `display_name`, `release_date: date \| None` and `release_date_estimated: bool` (from the catalogue entry, `services/model_info/catalog_schema.py:39-51`; false when the catalogue lacks the model). Null when the run config names no model. `release_date` null: the date is not known, and check 5 is silent |

`SmellDetection` (API model): `smell`, `detector`, `scope: Literal["harness"]`, `fact` (at most 300 characters), `value: int`, `reference: int`, `reference_source`.

### 6.3 The inputs (`services/smell_check.py`)

Ports `_collect` and `_model_facts` (`HT:smells/run.py:454-520`) and `rc_prompt_text` (`HT:prompt_text.py:61-99`). HT reads them over REST and from disk. Kiln reads its own datamodel.

1. **The prompt text.** An MCP run config: the empty string. A run config with a frozen `prompt`: `prompt.prompt`, then `prompt.chain_of_thought_instructions` when it is set, joined with `"\n"`. Else: `prompt_builder_from_id(properties.prompt_id, task)`, then `build_prompt(include_json_instructions=False)` and `chain_of_thought_prompt()`, joined the same way, as the route `gen_prompt` does (`app/desktop/studio_server/prompt_api.py:38-45`). Any error: `None`.
2. **The tool ids**: `properties.tools_config.tools`, in order, or none.
3. **The tool definitions.** Read names and descriptions from stored code tools, RAG configurations and Kiln task tool records, and from the local built-in and memory tool definitions. Check a task tool's stored server type before using its metadata. An MCP server or OpenEnv episode requires live discovery: list its ID in `unread_tools` while still counting it. The check opens no tool sessions, runs no tool and needs no parameter schema.
4. **The skills.** Index the project's skill records by stored ID in one pass. Read SKILL.md and the readable resource paths only for attached skills. Keep a missing or unreadable attachment in `unread_skills` while checking each healthy sibling. Files must be regular files inside the project's skill folder; symlinks and special files make an attachment unreadable. Validate reference UTF-8 in bounded chunks. Skip binary assets and assets over 256 KiB as the tuner does.
5. **The model.** Properties that are not `kiln_agent`: `None`. Else the model info service gives the catalogue entry. `connect_model_info_api` (`model_info_api.py:28`) is changed to return its `ModelInfoService`, and `desktop_server.make_app` passes it to `connect_smell_check_api`. The service gets one method: `async def catalog_model(self, model_id: str) -> CatalogModel | None`, which calls `self._kiln_model_list()`, `await self._models_dev.current()` and `self._catalog(...)` (`services/model_info/service.py:88-109`), then `catalog.model(model_id)`. It does not read the provider list. A model that the catalogue lacks: `display_name` is the model id and the date is null. The date string is read with `date.fromisoformat`; a bad string is "not known".

Project file reads in steps 1 through 4 run in one worker thread call. The handler awaits local built-in and memory tool descriptions and the model lookup in step 5. `ModelsDevCache.current()` can wait up to 15 seconds for a first load (`services/model_info/models_dev.py:68`, `:96`). The smell check adds no wait of its own.

**Errors.** 404 for an unknown project, task or run config. A tool, a skill or the prompt that cannot be read is a 200, with `unread_tools`, `unread_skills` or a silent check.

### 6.4 Tests

Compare the seven configuration checks with the pinned detector registry at either side of each threshold. Cover an unread skill, an unread description, and a short skill with a reference or text asset. Compare the tuner’s full registry, order and per-detector output on its existing fixtures. Its five train-trace detectors are `large_tool_result`, `repeated_call`, `run_near_limit`, `unused_tool` and `unused_skill`. Keep them in the tuner with trace collection, failure/skip reporting and rules for when an issue may close. The public configuration endpoint neither reads held-out traces nor represents these five as checked.

`test_smell_checks.py`, with the names and boundary values of `HT-tests:test_smells.py` (`:132-311`): `test_long_prompt_is_silent_at_the_reference`, `test_long_prompt_reports_above_the_reference_with_value_and_source`, the same pair for `long_tool_description`, `long_skill_description` and `many_tools`, `test_many_tools_counts_neither_skills_nor_a_repeated_id`, `test_a_detection_names_each_tool_and_each_skill_over_the_reference`, `test_a_detector_is_silent_when_the_text_cannot_be_read`, `test_skill_description_reads_the_front_matter`, `test_a_detection_fact_has_no_judgement_word`, `test_every_threshold_has_a_source_comment`, `test_old_model_fires_after_eight_months`, `test_old_model_is_silent_at_exactly_eight_months`, `test_old_model_is_silent_without_a_date`, `test_old_model_clamps_the_day_at_month_end`, `test_old_model_cuts_a_long_name`.

Pinned values of the old-model tests: released 2025-01-10, today 2025-09-11 gives 8; 2025-09-10 gives nothing; 2026-03-09 gives 13. Released 2025-05-31, today 2026-02-01 gives 8. `add_months(2025-06-30, 8)` is 2026-02-28 and `add_months(2023-06-30, 8)` is 2024-02-29. Released 2025-06-30 gives nothing on 2026-02-28 and 8 on 2026-03-01. `whole_months(2025-05-31, 2025-06-30)` is 1 and `(2025-05-31, 2025-06-29)` is 0.

`test_smell_check_api.py`, with a project on disk and a fake model info service: a long prompt and one long tool description are detected, and a skill is never resolved as a tool (`test_run_detectors_reads_the_baseline_and_emits_the_detections`); an unread tool is counted by check 4 and named (`test_run_detectors_counts_the_attached_tools_whose_definition_is_unread`); an unknown run config is a 404; the release date comes from the catalogue (`test_collect_reads_the_release_date_from_the_catalogue`); no date for a model that the catalogue lacks, a bad date and no date (`test_old_model_is_silent_when_the_catalogue_has_no_date`); an MCP run config gives `model: null`. New: one unreadable skill is in `unread_skills` and a second skill over the limit is still detected; `checked` has the seven rows; the project folder is unchanged after the call.

Not ported, because they test HT's loop: the events, the unknown-smell filter, the trace stats, `ensure_detections`, the planner input and the report.

## 7. Scores by split

Each of the four routes gets one query parameter: `split: Annotated[EvalSplitName, Query(description="Which of the eval's dataset splits to summarise: train, val or test. The default is test.")] = "test"`. On the three task-wide routes the description ends with `An eval that has no such split is left out.`

| Route | Handler | Change |
|---|---|---|
| `GET …/evals/{eval_id}/eval_config/{eval_config_id}/score_summary` | `get_eval_config_score_summary` (`eval_api.py:3227`) | `resolved_split_or_422(task, eval, split)` at `:3253`. The 400 text at `:3257` names the split: `This eval's {split} split is empty. Add items matching the {split} split's filter — dataset runs, or eval inputs, depending on which backs the split.` |
| `GET …/tasks/{task_id}/eval_results_summary` | `get_eval_results_summary` (`:3262`) | `_cached_test_split` (`:1581`) becomes `_cached_split(task, eval, split, cache)`. It reads `eval.splits.get(split)` and calls `resolve_split(task, eval, split)`. The `continue` after it at `:3297` stays |
| `GET …/run_configs/{run_config_id}/eval_scores` | `get_run_config_eval_scores` (`:3507`) | Passes `split` to `run_config_eval_scores(task, run_config_ids, split)` |
| `GET …/run_configs/eval_scores` | `get_all_run_configs_eval_scores` (`:3535`) | The same |

- `run_config_eval_scores` (`eval_api.py:1337`) gets `split: EvalSplitName = "test"`. Its `resolve_split(task, eval, "test")` at `:1374` reads `split`. No response model changes. `dataset_size` is the size of the split that was asked for.
- The docstrings at `:3246` and `:3277` say "test split" today. They say "one split (the test split by default)" after.
- **An eval that has no such split.** `score_summary` is about one eval: a missing split is a 422 with the text of `resolved_split_or_422` (`eval_api.py:1550`), `Eval '<id>' has no '<split>' split.` The three other routes leave such an eval out, as the code does today for a missing test split. With a split that no eval has, the answer holds no eval.

Tests (`test_eval_api.py`), on a fixture whose train, val and test splits hold different items with different scores:

- For each route: the body with no `split` equals the body with the test split named. The existing tests of the four routes pass unchanged.
- `train` and `val` give the means and the `dataset_size` of that split.
- `score_summary` with a split that the eval lacks: 422 with the text. A value that is not a split name: 422. The 400 for an empty split names the split.
- Each task-wide route with `val`, on a task where one of two evals has no val split: 200, with the first eval and without the second.

## 8. Paired comparison of two run configs

`GET /api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison`, in `eval_api.py`, beside the results route (`eval_api.py:3076`). Tag `Evals`. Summary `Get Paired Comparison Of Two Run Configs`. First sentence: `Compare a candidate run config with a baseline on one split of an eval, from stored results.` The docstring also says: it runs nothing; it returns no item id and no row; a split with no stored result must be run first with the eval job route. Query: `baseline_run_config_id: str` (required) and `split: EvalSplitName` (required). The path's run config is the candidate. The confidence is fixed at 0.95. One eval for each call. The route does not refuse `test`.

### 8.1 Response (`api_models/eval_measurement_models.py`)

`PairedComparison`: `rows: list[ScoreComparison]`, `n_baseline_items: int`, `n_candidate_items: int`. The two counts are `len(stored_rows(...))` of each side: the items of the split with a stored record that is not a skip record.

| Field of `ScoreComparison` | Type | Definition (4.3) |
|---|---|---|
| `score_key`, `score_type`, `direction` | `str` | |
| `n_items` | `int` | The paired items |
| `n_differing`, `n_room` | `int \| None` | Changed paired items and paired baseline items with room, respectively. Preserve actual zeros and unknowns as in section 4.3. |
| `baseline_score`, `candidate_score`, `delta` | `float \| None` | Null when `n_items` is 0 |
| `p_value` | `float \| None` | Not rounded |
| `significant` | `bool` | |
| `ci_low`, `ci_high` | `float \| None` | Rounded to 4 places |
| `headroom` | `float \| None` | Binary scores only |
| `fail_to_pass`, `pass_to_fail` | `int \| None` | Binary scores only |

### 8.2 Algorithm

1. The handler loads the task, the eval, the judge config and both run configs (`task_run_config_from_id` for each).
2. `split = resolved_split_or_422(task, eval, split_name)`.
3. `runs = eval_config.runs(readonly=True)`, read once. `baseline = stored_rows(runs, baseline_id, split)` and `candidate = stored_rows(runs, candidate_id, split)`.
4. `compare_rows(comparable_scores(eval), baseline, candidate)`. The service copies each `ScoreComparison` into a row.

**Errors.** 404 for an unknown project, task, eval, judge config or run config (either one). 422 when the eval has no such split, with the text of section 7. 422 for a missing `split` or `baseline_run_config_id`.

### 8.3 Tests (`test_eval_api.py`)

- The cases of 4.4 through the route, on stored `EvalRun` records.
- The JSON text of the answer holds no item id of the fixture.
- An item outside the split is not paired. A record of another judge config is not read.
- `test` as the split answers 200. A split that the eval lacks is 422. An unknown baseline is 404.
- An informational score has no row. An eval with a binary and a rating score gives two rows, in score order.

## 9. Skill bundles

### 9.1 Create: route and models

`POST /api/projects/{project_id}/skills/from_folder`, in `skill_api.py`. Tag `Skills`. Summary `Create Skill From Folder`. First sentence: `Create a skill from a folder on the machine that runs Kiln, with its reference and asset files.` The docstring names the folder shape and the limits.

**Decided:** every MCP client can call the route. To create a skill with reference files over MCP is wanted for any client, not only for HT (functional spec 4.6). So the route has no block for MCP (section 14.1).

`SkillFromFolderRequest`: `folder_path: str` (1 to 4,096 characters; an absolute path on the machine that runs Kiln) and `provenance: KilnArtifactProvenance | None = None`, as on `POST …/skills` (`skill_api.py:25-39`). `SkillFromFolderResponse(SkillResponse)`: every field of `SkillResponse` (`skill_api.py:49-70`), and `tool_id: str`, which is `build_skill_tool_id(skill.id)` (`libs/core/kiln_ai/datamodel/tool_id.py:243`).

The order of the work:

1. The body is parsed (422). `project_from_id` (404).
2. `validate_provenance_or_400(provenance, None, Skill, project.path)` (`libs/server/kiln_server/provenance_api.py:19`). An unknown parent id is the existing 400.
3. `read_skill_bundle(folder_path) -> SkillBundle` checks the folder and reads it into memory, in one worker thread call. `SkillBundle`: `name`, `description`, `body`, `files: dict[str, str]` (path from the folder root, POSIX form, to text). It raises `SkillBundleInvalid(errors: list[str])`.
4. `write_skill_bundle(project, bundle, provenance) -> Skill`, in a worker thread call.

### 9.2 The folder rules

Ports `validate_bundle` and `parse_skill_md` (`HT:skill_installer/bundle.py:99-146`, `:177-284`). Every rule runs and every failure is collected, except where a rule says "stop". Not ported: HT's rule that the folder is inside the agent's scratch folder, its two argument rules, and its rule that a name must be new. A name that another skill of the project has is allowed, as on `POST …/skills`. **Decided:** a new version of a skill may keep its name, and this is common, because a new run config attaches the new version in place of the old one.

| # | Rule | Error text |
|---|---|---|
| F1 | `folder_path` is absolute. Stop | `folder_path must be an absolute path on the machine that runs Kiln` |
| F2 | The path is a folder. Stop | `folder_path is not a folder: {path}` |
| F3 | The root holds only `SKILL.md` (a regular file), `references` and `assets` (real folders). One error for each other entry; after 20, one line with the count. A stray entry is never opened or walked | `unexpected entry at the folder root: {name!r}. Allowed: SKILL.md (a file), references/ and assets/ (folders). Kiln writes skill.kiln itself` · `and {n} more unexpected entries at the folder root` |
| F4 | No symlink under `references/` or `assets/`, and every entry is a folder or a regular file. A symlinked folder is not entered | `symlinked folder not allowed: {rel}` · `symlinked file not allowed: {rel}` · `not a regular file: {rel}` |
| F5 | Each file has at most 4,194,304 bytes (4 MB) | `file too large: {rel} is {size} bytes (limit 4194304)` |
| F6 | All files together, `SKILL.md` included, have at most 26,214,400 bytes (25 MB) | `folder too large: {total} bytes in all (limit 26214400)` |
| F7 | Every file is UTF-8 text, under `assets/` too. A file over F5 is not read | `file is not UTF-8 text: {rel}` |
| F8 | `SKILL.md` exists at the root. Stop the `SKILL.md` rules | `the folder has no SKILL.md at its root` |
| F9 | `SKILL.md` starts with `---\n`. Stop the `SKILL.md` rules | ``SKILL.md must start with a `---` front matter block that holds `name` and `description` `` |
| F10 | The front matter closes with `\n---\n`. Stop the `SKILL.md` rules | ``SKILL.md front matter has no closing `---` line`` |
| F11 | The front matter is YAML, and a mapping. Stop the key rules; F15 still runs | `SKILL.md front matter is not valid YAML: {error}` · `SKILL.md front matter must be a YAML mapping` |
| F12 | The keys are exactly `name` and `description`; `description` is a string | ``SKILL.md front matter must hold exactly `name` and `description`; unexpected keys: {sorted keys}`` · ``SKILL.md front matter has no `name` `` · ``SKILL.md front matter has no `description` `` · ``SKILL.md front matter `description` must be a string`` |
| F13 | `name` follows Kiln's skill name rules. Every failure is listed, from `skill_name_errors(name)` | The existing texts of `skill_name_validator` |
| F14 | `description` has 1 to 1,024 characters | `description must have 1 to 1024 characters (it has {n})` |
| F15 | The body after the front matter is not blank | `the SKILL.md body, after the front matter, must not be blank` |

- Check for a regular, single-link root `SKILL.md` before listing anything. A folder without that manifest returns only the missing or invalid manifest error, so asking about an unrelated host path does not list its entries. Reject multiply-linked regular files throughout the bundle, because the same bytes can belong to a file outside it. Exclude them from the read-back listing too.
- F2 to F6 read names, types and sizes only (`os.scandir`, `os.lstat`). After that each regular file inside F5 is read once. Reading stops when the bytes read pass the limit of F6. Where the platform has it, a file is opened with `os.O_NOFOLLOW`. The text in memory is the text that is checked and the text that is written.
- `skill_name_errors(name: object) -> list[str]` is new in `libs/core/kiln_ai/utils/validation.py`. It holds the checks of `skill_name_validator` (`validation.py:103-133`) in the same order and returns every failure. `skill_name_validator` then raises `ValueError(errors[0])`, so its behaviour does not change.

### 9.3 The write

Kiln writes with its own datamodel. `skills/` is the project's skill folder.

1. Build `skill = Skill(name=…, description=…, provenance=…, parent=project)`. The datamodel mints the id and sets `created_by` and `created_at`.
2. `skill.path = skill.build_path()`, which is `skills/<id> - <name>/skill.kiln` (`libs/core/kiln_ai/datamodel/basemodel.py:658`). Create the folder with `skill.path.parent.mkdir(parents=True, exist_ok=False)`.
3. Render `SKILL.md` with the same `skill.render_skill_md(bundle.body)` that the datamodel uses. Write through the open owned folder and create `references/` and `assets/`. `bundle.body` is the text after the front matter without leading newlines, as `Skill.body()` reads it (`skill.py:65`, `:135-141`).
4. Write each file of `bundle.files`, as UTF-8, with exclusive file creation. Create each distinct source directory spelling exclusively as well, so a destination that aliases case or Unicode variants refuses the folder instead of merging its contents.
5. Serialize the identity with the datamodel under a temporary sibling name, then publish it atomically as `skill.kiln` within the same open directory. Kiln lists a skill by its `skill.kiln`, so even a concurrent reader sees only complete metadata and content. If canonical YAML formatting would exceed the byte limits, retain the validated source manifest.
6. A failure of step 2 raises `SkillBundleWriteError` and removes nothing: the folder was not made by this call. On any exception in 3 to 5: `shutil.rmtree(skill.path.parent, ignore_errors=True)`, then raise `SkillBundleWriteError`. So the route never changes and never removes a folder that it did not make.

There is no staging folder, sweep, folder rename, lock or retry. Git sync needs no code here: `GitSyncMiddleware` wraps every POST under `/api/projects/{project_id}`.

**Errors of the create.** 404 for an unknown project. 422 for a bad body or `provenance` shape (Kiln's validation answer). 400, with the existing text, when a `derived_from_ids` entry is not a skill of the project. 422 for one or more folder rules: `message` holds every error, one for each line, and nothing was written. 500 when the write failed: `The skill was not created: {error}. Nothing was written.`

### 9.4 Read back

`GET /api/projects/{project_id}/skills/{skill_id}/files`. Summary `List Skill Files`. First sentence: `List the files of a skill, with the size of each.` Response `SkillFileList`: `files: list[SkillFileEntry]`, each with `path: str` (POSIX form, from the skill's folder) and `size_bytes: int`.

- Listed: `SKILL.md`, then every regular file under `references/`, then under `assets/`, each group sorted by path.
- Never listed: `skill.kiln`, any other entry at the root, and a symlink.

`GET /api/projects/{project_id}/skills/{skill_id}/files/{path}`, declared as `{path:path}`. Summary `Get Skill File`. First sentence: `Get one file of a skill as plain text.` The answer is the file's text, with content type `text/plain; charset=utf-8` (`PlainTextResponse`). `call_kiln_api` returns such a body as a string, and with `save_to_tmpfile` it saves a `.txt` file with the file's own lines (`libs/core/kiln_ai/tools/built_in_tools/kiln_api_call_tool.py:258-263`).

The path checks, in this order (ports the read half of `export_bundle`, `HT:skill_installer/bundle.py:408-464`):

1. 422, `Skill file path is not valid: {reason}`, when the path is empty, holds a backslash or a character below `0x20`, starts with `/`, or has an empty, `.` or `..` segment.
2. 422, `Only SKILL.md and files under references/ and assets/ can be read`, unless the path is exactly `SKILL.md` or its first segment is `references` or `assets`.
3. Walk the segments from the skill's folder with `os.lstat`. A missing entry: 404, from `not_found_error("Skill file", path, "skill's files")`. A symlink at any segment: 422, `{path} is a symlink: not read`. A folder at the end: 422, `{path} is a folder, not a file`.
4. 422, `{path} has {size} bytes, over the limit of 4194304`, for a file over the limit. 422, `{path} is not UTF-8 text`, for a file that does not decode.

Unknown skill on both routes: the 404 of `_get_skill` (`skill_api.py:91`).

### 9.5 Tests

`services/test_skill_bundle.py`, with the names of `HT-tests:test_skill_installer.py`:

- `TestValidateBundle`: `test_happy_path`, `test_bundle_is_a_file`, `test_missing_skill_md`, `test_stray_root_entries_rejected`, `test_symlinks_rejected`, `test_frontmatter_missing`, `test_frontmatter_unclosed`, `test_frontmatter_extra_and_missing_keys`, `test_bad_name_reported` (two name errors in one answer), `test_description_bounds`, `test_empty_body`, `test_size_caps` (4 MB and 25 MB), `test_all_errors_reported_at_once`.
- `TestInstall`: `test_installed_tree_and_sidecar` (the skill loads with `Skill.from_id_and_parent_path`; `skill.body()` is the body; every other file is equal; `created_by` and the provenance are set), `test_skill_md_only_bundle_installs`, `test_rejection_writes_nothing`, `test_failure_during_the_write_cleans_up` (HT's `test_failure_after_staging_cleans_up`; here identity serialization is patched to raise, the new folder is gone and the skill list is unchanged), and a new case: `mkdir` patched to raise `FileExistsError` leaves the folder that exists as it was.
- `TestExport`: `test_copies_the_bundle_without_the_identity_file` (the list has no `skill.kiln`, and reading it is 422), `test_refuses_an_unknown_or_malformed_id` (404), `test_refuses_a_symlink_inside_the_skill` (not listed; 422 on read).
- Changed against HT: `test_non_utf8_reference_rejected_binary_asset_accepted` becomes a test that a file that is not UTF-8 is refused under `references/` and under `assets/`. `test_name_collision_via_sidecar_and_dirname` becomes a test that a second skill with the same name is created.
- New: a relative path; 25 stray root entries give 20 lines and one count line, and no stray folder is walked; each refusal of the path checks, with `..`, `%2e%2e`, a backslash and an absolute path; a nested reference file; a round trip: every file under `references/` and `assets/` of a created skill reads back equal, and `SKILL.md` reads back with the same name, description and body (Kiln builds its front matter again, so the file is not compared byte for byte).
- Not ported: `test_bundle_outside_scratch`, `test_bundle_is_scratch_root_itself`, `test_provenance_args`, `test_id_collision_retries`, `TestSweep`, `TestSanitizeParity`, `TestServer`. `TestValidateSkillName.test_each_branch` becomes a test of `skill_name_errors` in `libs/core/kiln_ai/utils/test_validation.py`.

`test_skill_api.py`: create end to end and read the skill back; the 422 holds two errors on two lines; an unknown parent is 400; an unknown project is 404; the answer has `tool_id`.

## 10. A trace as text

### 10.1 Renderer (`kiln_server/trace_text.py`)

Ported from `HT:gateway/trace_files.py`. The functions take plain JSON data (dicts and lists), so HT can call them on rows that it read over REST.

| Function | Ports | Meaning |
|---|---|---|
| `parse_trace(raw) -> tuple[list[dict], list]` | `:96-114` | The messages and the tool definitions of a trace: a message list, its JSON text, or an object with `messages` and `tools`. The second value is empty for a message list. The signature is HT's, because HT calls the function in phase 4 |
| `trace_stats(messages, run_usage=None) -> dict` | `:164-228` | Turns, tool calls by tool name, tool errors, sizes by role, usage for each turn and for the run |
| `summary_line(stats) -> str` | `:235-241` | `<a> assistant turns, <u> user turns, <t> tool calls (<e> tool errors), final reply <c> chars` |
| `render_trace_text(*, title, fields, raw_trace, run_usage, sections) -> str` | `TraceWriter._write`, `_header`, `_system_text`, `_messages_text` (`:247-331`, `:361-405`) | The whole text of one trace |
| `task_run_trace_text(run: TaskRun) -> str` | `write_task_run` (`:477-507`) | The text of one task run |

HT writes each trace to a file and moves the system prompt and the tool definitions to a shared file (`:347-359`). The renderer writes no file and moves nothing out.

**Decided, and an accepted limit:** the text holds the system prompt and the messages. It holds no tool definitions. Kiln stores a trace as a list of messages (`libs/core/kiln_ai/datamodel/task_run.py:122`), and that list does not carry the definitions of the tools that the model had. So `render_trace_text` writes none, and HT's block `## tool definitions` (`:255-259`) is not ported. The agent reads the tools of the run config with the tool routes: the run config names its tool ids, and `GET …/tasks/{task_id}/tools/{tool_id}/definition` (`app/desktop/studio_server/tool_api.py:1041`) gives the definition of one tool.

### 10.2 The text

`task_run_trace_text` first makes plain data: `json.loads(serialize_trace(run.trace))` (`libs/core/kiln_ai/utils/open_ai_types.py:244`), because a loaded trace holds a model object in each message's `usage`. A run with no trace renders with zero messages. Then, in this order:

1. `# Task run <id>` and one blank line.
2. Header lines `key: value`. A line whose value is null is left out: `task_run_id`; `item_id` (`run.eval_source.source_id`, when the run has an eval source); `task_cost_usd`, `latency_ms`, `input_tokens`, `output_tokens`, `cached_tokens` (from `run.usage`: `cost`, `total_llm_latency_ms` and the three token counts); `assistant_turns`, `user_turns`, `tool_calls`, `tool_errors`, `final_reply_chars` (from `trace_stats`); `system` (`<n> chars, in the section below`, or `none in the stored trace`); `messages` (the count).
3. `# System prompt`, when the trace has a system or developer message. For each such message: `## [<index>] <role>` and its text. No tool definition is written (10.1).
4. `# Input` and `run.input`. `# Output` and `run.output.output`.
5. `# Messages`, then one block for each message, in trace order. The index is the index in the stored trace.
   - `## [n] <role> (<chars> chars, in the section above)` for a system or developer message. The text is not repeated.
   - `## [n] assistant (turn <k>, input_tokens=…, output_tokens=…, cached_tokens=…, cost=…, latency_ms=…)`, with only the values that the message carries. Then `### reasoning` and the text of `reasoning_content` when it is set, then the message text, then for each tool call `### tool call <name> (id <id>)` and its arguments.
   - `## [n] tool result <name> (id <id>, <chars> chars)`, with ` TOOL_ERROR` at the end of the line when the message has `is_error` true or an `error_message`. Then `error_message: <text>` when it is set, then the text.
   - `## [n] <role>` and the text for any other role.

Nothing of a message is cut. A float is written with 6 significant digits (`:262-267`).

**The route** is `GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/trace_text`, in `run_api.py`, beside `get_run` (`run_api.py:454`). Tag `Runs`. Summary `Get Run Trace As Text`. First sentence: `Get one run's trace as readable plain text, with the system prompt at the top.` The docstring also says: the text holds the system prompt and the messages, and no tool definitions; read the tools of the run config with the tool routes. The answer is `text/plain; charset=utf-8` (`PlainTextResponse`). The handler loads the run with `run_from_id` (`run_api.py:425`) and renders in a worker thread. Error: 404 for an unknown project, task or run.

### 10.3 Tests

`test_trace_text.py`, on the trace fixture of `HT-tests:test_gateway.py` (three assistant turns, one user turn, two tool calls, one tool error):

- The header lines and the block heads of `test_a_trace_file_moves_the_system_prompt_and_tools_out` (`:2295`): `task_cost_usd: 0.02`, `input_tokens: 2700`, `assistant_turns: 3`, `tool_calls: 2`, `tool_errors: 1`; seven blocks `## [0` to `## [6`; the tool result in full; `TOOL_ERROR` on the failed result only; `### tool call kestrel_api (id c1)`. Changed: the system prompt is in the text, once, in part 3 of the text, and block 0 points to it. The fixture's tool definition (`tool_89`) is not in the text, and the text has no heading `## tool definitions`.
- `summary_line` gives `3 assistant turns, 1 user turns, 2 tool calls (1 tool errors), final reply <n> chars` (`test_the_answer_has_paths_and_no_trace`, `:2274`).
- A trace given as JSON text and as a list render the same. A text that is not JSON renders as one block of role `trace`. A field that no rule names is not in the text.

`test_run_api.py`: the route answers 200 with content type `text/plain` for a run with a trace (`test_a_task_run_trace_goes_to_a_file`, `:2391`), for a run with no trace, and for a run that an eval made (it has `item_id`); 404 for an unknown run; a loaded run whose messages carry `usage` renders the token counts.

## 11. The eval job without a judge, for any kind of judge config

Today a job with `judge: false` needs a judge config of the V2 kind. `_check_drive_only` refuses another kind (`libs/core/kiln_ai/adapters/eval/eval_runner.py:482-487`), because `run_job` sends a legacy config to `_run_legacy_job`, which runs the task and the judge in one call (`eval_runner.py:996-999`, `:1049`).

The drive path that V2 uses is `_run_v2_job` (`eval_runner.py:1087`). It needs the judge object for two things only: `evaluator.run_task(...)` to run the task (`:1380`), and `evaluator.evaluate(...)` to judge (`:1208`). `run_task` is a method of `BaseEval` (`base_eval.py:708-744`). It reads `target_task`, `run_config` and `skills`, and nothing of the judge.

### 11.1 The change

1. **`base_eval.py`.** A new class `TaskRunGenerator` holds `target_task`, `run_config`, `skills` and the method `run_task`, with the body of `:708-744` unchanged. `BaseEval` becomes a subclass and passes the three values to it. No behaviour changes. `patch.object(BaseV2EvalBridge, "run_task", …)` in the tests of judged runs keeps working.
2. **`_check_drive_only`** (`eval_runner.py:468-487`). The test of `has_v2_eval_adapter` and its import go. The two other refusals stay: only a `task_run_eval`, and exactly one eval config.
3. **`run_job`** (`:996`). A job goes to `_run_v2_job` when `not self.judge`, or when the config is V2.
4. **`_run_v2_job`** (`:1090-1104`). With `self.judge`, the judge adapter is built as today. Without, no judge is built, of any kind: the generator is `TaskRunGenerator(self.task, rc_props, self._skills)`. The functions that only generate (`_single_turn_generation`, `_generate_trace`, `_resolve_trace`, `_run_v2_job_in_openenv`) take a `TaskRunGenerator`. `_judge_trace` takes the judge adapter or `None`; with `None` it records the driven run, as it does today under `not self.judge` (`:1196-1206`).
5. **`_collect_tasks_and_seed_trace_index`** (`:658-663`). The trace index is seeded when `not self.judge`, or when a config is V2.
6. **`validate_openenv_readiness`** (`:874-877`). The early return for "no V2 judge with an adapter" applies to a judged run only.
7. **Text.** The docstring of `EvalRunner.__init__` (`:541-543`) and of `validate_openenv_readiness` (`:857-860`). In `app/desktop/studio_server/jobs/api.py`: the comment at `:138-139` and the last sentence of the route's docstring (`:321-322`). In `jobs/workers/eval.py`: the sentence "Needs a V2 eval config." of the `judge` field (`:165`). The new text says: with `judge` false the judge config is not run, so its kind does not matter.

Nothing else changes. The job worker already skips the item limits of a V1 judge for such a job (`jobs/api.py:137-140`), and `EvalJobWorker` does not read the kind of the judge (`jobs/workers/eval.py:517-624`). An item that cannot be driven still fails with its reason (`eval_runner.py:1453-1454`).

### 11.2 Tests

| File | Case |
|---|---|
| `test_eval_runner.py`, class `TestDriveOnly` (`:5989`) | `test_refuses_a_legacy_judge` (`:6040`) becomes `test_drives_with_a_legacy_judge_config`: every item is driven, `driven_runs` names each run, no `EvalRun` is stored, each trace has `eval_source` |
| same | New: with `judge=False`, `v2_eval_adapter_from_config` and `legacy_eval_adapter_from_type` are patched to raise, and the run passes for a V2 config and for a legacy config |
| same | New: a legacy config on a split of eval inputs drives each input. `test_refuses_two_eval_configs` and `test_refuses_judge_calibration` pass unchanged |
| `test_eval_runner_openenv.py` (`:1279`) | New: a multi-turn item and an item with an `openenv_reset` are driven with a legacy config. `validate_openenv_readiness` raises for a drive-only runner with a legacy config and a run config whose tools cannot run the item |
| `jobs/test_api.py` | `test_run_eval_job_drive_only_with_a_v1_judge_400` (`:1090`) becomes a 201 |
| `jobs/workers/test_eval.py` | New: a drive-only job with a legacy config names its task runs in `result.driven_runs` |
| All | A judged run with a legacy config still goes through `_run_legacy_job`. The tests of a drive-only run that patch `BaseV2EvalBridge.run_task` patch `TaskRunGenerator.run_task` (the helper `generating`, `test_eval_runner.py:190-203`) |

## 12. A flag on the two run lists

**Decided.** The two lists of a task's runs get one optional query parameter, `exclude_eval_sets`. It leaves out the runs that are in the named splits of the task's evals. It is a general filter: it does not depend on who calls, and it reads no header.

| Route | Handler | Change |
|---|---|---|
| `GET /api/projects/{project_id}/tasks/{task_id}/runs` | `get_runs` (`libs/server/kiln_server/run_api.py:586`; the route is at `:573`) | The parameter, and the filter before the sort and the `limit` |
| `GET /api/projects/{project_id}/tasks/{task_id}/runs_summaries` | `get_runs_summary` (`run_api.py:665`; the route is at `:653`) | The parameter, and the filter before the summaries are built |

### 12.1 The parameter

`exclude_eval_sets: Annotated[list[EvalSplitName] | None, Query(description="Eval splits whose runs are left out of the list: train, val or test. Repeat the key to name more than one. A run that is in a named split of any eval of the task is not returned. When omitted, no run is left out.")] = None`

- **The form is the repeated key**: `?exclude_eval_sets=val&exclude_eval_sets=test`. Kiln's list parameters in a query are declared this way: `ids` of `GET …/memories/by_ids` (`libs/server/kiln_server/memory_api.py:176`), `run_config_ids` (`eval_api.py:2921-2924`), and `eval_ids` of section 5.1. `call_kiln_api` takes a list as a value of `query_params` (`libs/core/kiln_ai/tools/built_in_tools/kiln_api_call_tool.py:183`): `query_params: {"exclude_eval_sets": ["val", "test"]}`.
- The comma-separated form is not used. Two document routes have it for free tags, with a parser of their own (`libs/server/kiln_server/document_api.py:145`, `:1118`, `:1453`). A typed list needs no parser, and FastAPI refuses an unknown name.
- `EvalSplitName` is `Literal["train", "val", "test"]` (`libs/core/kiln_ai/datamodel/eval.py:1449`). A name given twice counts once.
- **With no parameter the two routes do exactly what they do today.** No eval is loaded, and the body is the same.
- **The answer does not say how many runs were left out.** The response models do not change (`list[TaskRun]`, `list[RunSummary]`). No field, no header and no count is added.
- On `get_runs`, `limit` counts the runs that are kept: the filter runs first, then the sort by `created_at`, then the cut.
- Phase 3 adds one rule on top, which `components/roles.md` owns: a caller whose role withholds item data must pass this parameter, and gets an error that names it otherwise.

**The description** of each route is the `description` of its decorator (`run_api.py:576-582`, `:656-661`). The first sentence does not change: `List the task's runs (its dataset items), in full.` (50 characters) and `List short summaries of the task's runs, lighter than List Runs.` (64 characters). Two sentences are added at the end of each: `With exclude_eval_sets, a run that is in a named split (train, val or test) of any eval of the task is left out. The answer does not say how many runs were left out.`

### 12.2 The membership test (`eval_measure/splits.py`)

A run is in a split of an eval when that split's filter returns true for the run. The test is on the one run. No split is resolved, so no store is walked for a split.

| Name | Definition |
|---|---|
| `run_split_filters(evals: Iterable[Eval], split_names: Collection[str]) -> list[DatasetFilter]` | For each eval and each name: `split_ref = eval.splits.get(name)`. An eval that has no such split adds nothing. A `TaskRunSplit` adds `dataset_filter_from_id(split_ref.filter_id)` (`libs/core/kiln_ai/datamodel/dataset_filters.py:172`). An `EvalInputSplit` adds nothing: its items are eval inputs, so no run is in it. Each different `filter_id` is kept once, because the evals of one task often share a filter |
| `run_in_splits(run: TaskRun, filters: Sequence[DatasetFilter]) -> bool` | True when one of the filters returns true for the run |

- The module is in the shared package, so that the two handlers, and later code that tests one item against the splits of evals, use one copy. It imports `kiln_ai.datamodel` only. HT does not import it.
- This is the test that `resolve_split` makes for a split of task runs (`libs/core/kiln_ai/datamodel/eval_splits.py:144-151`): the same filter, on the runs of `task.runs(readonly=True)`. So the runs that the parameter leaves out are the items of the named splits, for every eval.
- Every eval of the task counts, an archived eval too.
- The golden set of an eval (`eval_configs_filter_id`) is not a split (`eval_splits.py:9-14`). It is never tested.
- A run that an eval made (`eval_source` is set) is in neither list today: `Task.runs()` leaves it out by default (`libs/core/kiln_ai/datamodel/task.py:234-254`). The parameter does not change that.

### 12.3 Algorithm

1. `task_from_id(project_id, task_id)`, as today.
2. `exclude_eval_sets is None`: the code of today, unchanged. Stop.
3. `filters = run_split_filters(task.evals(readonly=True), set(exclude_eval_sets))`. The task's evals are loaded once for each request, here.
4. `runs = [run for run in task.runs(readonly=True) if not run_in_splits(run, filters)]`.
5. `get_runs`: sort by `created_at`, newest first, then apply `limit`. `get_runs_summary`: `RunSummary.from_run(run)` for each run that is kept.

Steps 3 to 5 run in one sync function, called through `to_thread_retrying_torn_read` (rule 3 of 1.2). `run_api.py` imports it today (`:27`) and `get_tags` calls it (`:1029`). One private helper in `run_api.py`, `_runs_outside_eval_sets(task, exclude_eval_sets) -> list[TaskRun]`, holds steps 3 and 4 for both handlers.

**Errors.** 404 for an unknown project or task, as today. 422 for a value that is not a split name: FastAPI's own text, with `exclude_eval_sets` named (rule 8 of 1.2). A named split that no eval of the task has is not an error: no run is left out for it. A task with no eval is not an error: the whole list is returned.

### 12.4 Tests

`eval_measure/test_splits.py`:

- Two evals whose val splits have the same filter give one filter. An eval with no val split adds nothing. A split of eval inputs adds nothing.
- `run_in_splits` is true for a run that passes one of the filters and false for a run that passes none. With no filter it is false.
- For an eval with train, val and test splits of task runs, and for each name: the runs for which `run_in_splits` is true are the items of `resolve_split(task, eval, name)`.

`test_run_api.py`, for both routes, on a task with two evals. The first eval has train, val and test splits of task runs, by tag. The second has a val split with another tag. The task also has a run in no split:

- With no parameter the body equals the body of today, and `task.evals` is not called (patched to raise). The existing tests of the two routes pass unchanged (`test_run_api.py:713-864`, `:1127-1254`, `:2670-2703`).
- `exclude_eval_sets=val`: the val runs of both evals are absent. Every other run is present.
- The key given twice, with `val` and `test`: the runs of both splits are absent.
- A run that is train in the first eval and val in the second is absent with `val`.
- A third eval, with splits of eval inputs, leaves out no run. An archived eval leaves out its runs.
- A split name that no eval has: 200, and the whole list. A task with no eval: 200, and the whole list.
- `exclude_eval_sets=golden`: 422, and the body names `exclude_eval_sets`.
- The body is a list of the same shape as today. It holds no count.
- `task.evals` is called once for a task with many runs.
- `get_runs` with `limit=2` and a newest run that is in val: the answer holds the two newest runs that are kept.
- A multi-turn task: only the last run of a chain is returned, as today, and it is left out when it is in a named split.
- The two routes return the same run ids for the same parameter.

## 13. Skill text

The tree is `app/mcp/kiln_mcp_server/skill/`. Paths below are from that root. Use the `knowledge-maintenance` skill for these edits (`AGENTS.md`). `<docs>` is `references/knowledge/api_docs`. The new endpoint docs are named in section 14.2.

Each edit follows from a route of this phase: the `split` parameter, the paired comparison, the skill bundle routes, the detectability read and the smell check.

### 13.1 The edits

| File and place | Present text | It becomes |
|---|---|---|
| `references/levers/skill.md`, front matter `api_docs` (`:5-11`) and `reviewed` | Six docs; `2026-11-13` | Adds the three skill bundle docs; the date of the edit |
| same, "How to change it", "Read" (`:34-39`) | Three read docs | Adds the file list and the file read, for the files of one skill |
| same, `:40-43` | "**A new skill** is a bundle that you write and install with the `install_skill_bundle` tool of Kiln Harness Tuner's skill installer. The skill installer is not a Kiln endpoint. The result gives the `tool_id` to attach." | A new skill is a folder that you write and then create with `<docs>/post_api_projects_project_id_skills_from_folder.md` (`folder_path`, `provenance`). Any MCP client can make this call, for a skill with reference files too. The result gives the `tool_id` to attach |
| same, `:44-47` | "**A new version of an inherited skill**: export it with `export_skill_bundle`, change the copy, and install it under a new name, with the old skill's id in `derived_from_ids`. On the new run config, attach the new version and drop the old one." | Read every file of the old skill with the two file calls, change the copy in a new folder, and create it from the folder, with the old skill's id in `derived_from_ids`. A new version may keep the name, and this is common, because the new run config attaches the new version in place of the old one. So no prompt that names the skill needs a change |
| same, `:56-57` | "**A skill is immutable after install.** A change is a new version with a new name. Each name can be installed once." | A skill cannot be changed after it is created. A change is a new version. It may keep the name |
| same, `:58-59` | "**The install is atomic.** A refused bundle writes nothing, and the refusal lists every problem at once." | The same rule, with "create" and "folder" for "install" and "bundle" |
| same, `:65-66` | "At most 512 KB for one file, and 2 MB for one bundle. Text files only in `references/`." | At most 4 MB for one file, and 25 MB for one folder. Text files only (UTF-8), under `references/` and `assets/`. No symlinks |
| `references/knowledge/adding_skills.md`, "Key endpoint docs" (`:24-27`) | Three docs | Adds the three skill bundle docs, one line each |
| same, `:72` | "To change one, create a new skill from its content (`GET …/content`, edit, then `POST`)" | Adds: for a skill with reference files, read its files and create the new version from a folder. The new version may keep the name |
| same, `:76` | "**`references/*` files have NO API.**" | A skill with `references/` or `assets/` files is written as a folder and created with the create-from-folder call. Any MCP client can make this call |
| `references/client_guidance/chat/using_kiln_from_chat.md`, "How to read the shared documents", `:114-117` | "An input that Kiln Harness Tuner measures (`train_noise`, `train_detectability`, `probe_results`, `lever_attempts`): you do not have it, so follow the document's rule for when it is absent." | `train_detectability`: read it with the detectability call, and name its endpoint doc. The three other inputs: as today |
| same, `:118-120` | "'Code checks', 'code refuses', 'the code detection in your input': Kiln Harness Tuner's code does this for its agents. Check it yourself, with the same rule and threshold." | Adds: for the seven configuration checks, the smell check call gives the detections; name its endpoint doc |
| same, `:126-130` | "For the skill installer or the skill-authoring guide, create the skill with `references/knowledge/adding_skills.md`, which writes the `SKILL.md` body only, with no `references/` files." | For the skill installer, create the skill from a folder, as `references/knowledge/adding_skills.md` says. The text for the skill-authoring guide stays. The screening stays the one tool that Kiln does not have |
| `references/knowledge/train_val_test.md`, table "Which call and which page reads which split", results row | "On val, read summary numbers only: set `jq_filter` so that the answer holds them, not the rows" | On val, do not use this call. Read val numbers with the summary calls and the paired comparison |
| same, the three rows of the four summary calls | "Test, with no `split` argument" and "Do not use it. Use the results call with `split`" | The `split` query parameter; the default is the test split. For train or val: `query_params: {"split": "train"}` or `{"split": "val"}` |
| same, the two page rows, and one new row | "No page shows train or val scores. Read them with the results call" | "…Read them with the summary calls". New row: the paired comparison (its endpoint doc) reads the `split` you give, which is required, and returns numbers and no row |
| `references/knowledge/eval_scores.md`, `:10-20` and `:42` | "Most score calls of this file read an eval's **test** split, and take no `split` argument", with the table under it | The same change as in `train_val_test.md`: the calls take the `split` query parameter, and val numbers come from the summary calls and the paired comparison. The sentence of `:10` that tells the reader to report the numbers as test scores is under the rule below the table |

- **Test scores and a chat client.** A sentence that tells a chat client to read or to report test scores is not reworded here: the document of phase 3, `components/roles.md`, owns that wording.
- **The skill bundle text. Decided.** It says that any MCP client can create a skill with reference files through the route. It says that a new version of a skill may keep its name, and that this is common, because a new run config attaches the new version in place of the old one. The texts "install it under a new name" and "Each name can be installed once" go.
- **The run lists.** No hand-written skill file names `exclude_eval_sets` in this phase. The two generated endpoint docs carry it (14.2).
- **The trace as text.** No hand-written skill file changes for it. Its generated endpoint doc carries the limit of 10.1.
- The two knowledge trees (`references/levers/`, `references/improving_agents/`) get no other change. The playbooks that name `train_detectability` keep their text; the chat guide explains it.

### 13.2 The checks each edit must pass

From `app/mcp/kiln_mcp_server/skill_checks/`:

- **Paths** (`tree-path`, `tree-relative`, `tree-bare-name`): a skill file is named by its full path from the root. Every path exists, so the endpoint docs are generated first (section 15).
- **Tool names** (`tree-call-syntax`, `tree_check.py:57-60`): no `kiln_skill` and no `skill(name=` outside `SKILL.md`. **Banned terms** (`tree-banned-term`, `tree_check.py:66-158`). In `references/levers/skill.md`: no gateway tool name, and none of `gateway`, `the tuner`, `harness-tuner`, `probe`, `arm`. In every file: no `model_info` outside an endpoint path, no `requires approval`.
- **Split wording** (`tree-test-split`, `tree-split-pointer`, `tree_check.py:235`, `:541-571`): no line holds `split=test` or `"split": "test"`. So the new table text says "the default is the test split". A file that names a doc of `TEST_SPLIT_READERS` (`tree_check.py:188-201`) names `references/knowledge/train_val_test.md`.
- **Pinned text.** `test_the_split_rule_file_states_the_rule` (`test_shipped_skill.py:190`): `train_val_test.md` keeps the six rule parts and still names every path of `TEST_SPLIT_READERS`. `test_the_chat_guide_explains_harness_tuner_words_to_chat_clients` (`test_shipped_skill.py:692`): the section "How to read the shared documents" keeps its heading and its three paths.
- **Front matter** (`tree-front-matter`): exactly `name` and `description` in a file under `references/knowledge/` or `references/client_guidance/`. The lever keeps its schema keys; `reviewed` is not in the future; `test_every_lever_names_its_api_docs` (`:133`).
- **Size**: at most 30,000 characters for each file (`test_no_file_over_body_limit`, `:1223`); at most 6,000 for a lever (`knowledge_schema.py:55-56`). `references/levers/skill.md` has 4,051 today.
- **Wording.** No branch phrases (`test_glue_files_have_no_harness_tuner_branch`, `test_the_knowledge_trees_have_no_harness_tuner_branch`, `:665-688`): no `applies when running` and no `when running Kiln Harness Tuner`. Simplified Technical English in the lever. App pages are written `http://localhost:8757/<path>` (`tree-app-link`).
- **Run**: `make skill_index`, then `uv run python -m kiln_mcp_server.skill_checks check`, and the pytest files of `skill_checks/`.

## 14. Agent policy and generated files

### 14.1 Agent policy for the Kiln Assistant

The agent policy is the `x-agent-policy` value in a route's `openapi_extra` (`libs/server/kiln_server/utils/agent_checks/policy.py:31-43`). Each new route follows the route beside it. No new route is blocked for MCP: none gets `with_mcp_deny`. So every MCP client can call each of them, the skill bundle routes too (9.1).

| Route | `openapi_extra` | The route it follows |
|---|---|---|
| `POST /api/statistics`, and the four summary routes of section 7 | `ALLOW_AGENT`, unchanged | — |
| `GET …/eval_detectability` | `ALLOW_AGENT` | `GET …/run_configs/{run_config_id}/eval_scores` (`eval_api.py:3511`) |
| `GET …/smell_check` | `ALLOW_AGENT` | the same |
| `GET …/paired_comparison` | `ALLOW_AGENT` | `GET …/results` (`eval_api.py:3080`) |
| `POST …/skills/from_folder` | `ALLOW_AGENT` | `POST …/skills` (`skill_api.py:158-160`) |
| `GET …/skills/{skill_id}/files` and `…/files/{path}` | `ALLOW_AGENT` | `GET …/skills/{skill_id}/content` (`skill_api.py:129-133`) |
| `GET …/runs/{run_id}/trace_text` | `ALLOW_AGENT` | `GET …/runs/{run_id}` (`run_api.py:458`) |
| `GET …/runs` and `GET …/runs_summaries`, with `exclude_eval_sets` (section 12) | `ALLOW_AGENT`, unchanged (`run_api.py:584`, `:663`) | — |
| `POST /api/jobs/evals/run` | `_EVAL_JOB_APPROVAL`, unchanged | — |

The roles declaration of each route is added in phase 3. `components/roles.md` owns it, and the rule that a role must pass `exclude_eval_sets` (12.1). This document designs no role.

### 14.2 Generated files, in the same change as the route

1. `make annotations`, against the dev server on port 8757. One new JSON file for each new route under `libs/server/kiln_server/utils/agent_checks/annotations/`: seven files. A changed route gives no new file.
2. `make schema`: rewrites `app/web_ui/src/lib/api_schema.d.ts`. The two run list operations get the query parameter `exclude_eval_sets`; the web app does not send it.
3. `make api_docs` (Python 3.13): rewrites `references/knowledge/api_docs/` in the skill. One new endpoint doc for each new route. Its name is the method and the path in lower case, with each run of other characters as `_`: for example `post_api_projects_project_id_skills_from_folder.md` and `get_api_projects_project_id_skills_skill_id_files_path.md`. Changed docs: `post_api_statistics.md`, the four summary docs, the two run list docs (`get_api_projects_project_id_tasks_task_id_runs.md` and `get_api_projects_project_id_tasks_task_id_runs_summaries.md`), `post_api_jobs_evals_run.md`, and the catalogue lists.
4. `make skill_index`, after the skill text.

### 14.3 Checks that must pass

- `uv run ./checks.sh --agent-mode`: lint, format, type check, tests.
- `app/web_ui/src/lib/check_schema.sh`, and the CI step `check_api_bindings` (the annotations).
- `uv run python -m app.desktop.skill_api_reference check`. It is skipped below Python 3.13, so run it on 3.13. `uv run python -m kiln_mcp_server.skill_checks check`.
- `app/desktop/studio_server/test_route_descriptions.py`: every route has a description, and its first sentence has at most 100 characters. The first sentences in this document have 38 to 95. The first sentences of the two run lists do not change (12.1). `test_server.py` beside it: `test_all_routes_have_tags`, `test_api_parameter_descriptions`.
- `app/desktop/studio_server/test_mcp_block_list.py` and `app/desktop/test_skill_api_reference.py::test_committed_docs_match_the_block_list` pass with no change to the block list.
- The conventions gate: `uv run python .agents/skills/kiln-conventions/scripts/conventions_gate.py --range origin/main...HEAD`.

## 15. Order of work

| Step | Work | Needs |
|---|---|---|
| 1 | The fix of `mcnemar_exact_p` (section 3) | — |
| 2 | The floor functions and the `significance_floor` operation (section 2) | — |
| 3 | The package `eval_measure` (section 4) | 1 (a comparison above 1,030 changed pairs), 2 (the floors in `train_facts`) |
| 4 | `split` on the four summary routes (section 7) | — |
| 5, 6 | The detectability route (section 5). The paired comparison route (section 8) | 3 |
| 7 | `smell_checks.py`, the model info method and the smell check route (section 6) | — |
| 8, 9, 10 | The skill bundle routes (section 9). The trace renderer and its route (section 10). The eval job without a judge (section 11) | — |
| 11 | `eval_measure/splits.py` and `exclude_eval_sets` on the two run lists (section 12) | — (the module needs only the package folder, which the first of steps 3 and 11 creates) |
| 12 | The generated files of 14.2, steps 1 to 3 | Each route of 2 and 4 to 11 |
| 13 | The skill text (section 13), then `make skill_index` | 12: the text names the new endpoint docs |

Steps 1, 2, 4 and 7 to 11 do not depend on each other. Each route can merge with its own generated files; step 13 comes after the last route that it names.

## 16. Not verified

- Nothing of this design was built. Two things were run against the current code: the overflow of `mcnemar_exact_p` and its whole-number form, and the pinned floor and interval values of 2.4 with Kiln's own functions. The line numbers of HT are those of commit `d6a9534`.
- That HT's reader and `resolve_split` give the same train count for every eval. `unscored` is HT's number only when they do.
- A `{path:path}` parameter with the annotation files, the Kiln Assistant's policy lookup and the name of the generated endpoint doc. No route has such a parameter today.
- A query parameter that is a list of split names (`list[EvalSplitName] | None`) in the generated endpoint doc and in `api_schema.d.ts`. No route has a query list of fixed names today. The exact text of FastAPI's 422 for one bad entry of the list.
- The time of the filter of section 12 on a task with many thousands of runs. The work is in memory after the runs are loaded, and both lists load them today.
- A `text/plain` answer in `api_schema.d.ts` and in the API reference. No route answers plain text today. The reference generator reads the schema of `application/json` answers only (`openapi2skill/parser.py:384-389`), so the two docs show no body type.
- `Skill.path` set before the first save, `save_skill_md` before `skill.kiln`, and `GitSyncMiddleware` after a failed write. Read in the code, not run.
- That `json.loads(serialize_trace(trace))` gives plain dicts for each message's `usage`. Read in the docstring of `serialize_trace`. How many tests patch `BaseV2EvalBridge.run_task` on a drive-only run and must patch `TaskRunGenerator.run_task`.
- That an OpenEnv tool definition cannot be read outside an episode, and so is in `unread_tools`. The 15 second wait of a first models.dev load, on a machine with no network.

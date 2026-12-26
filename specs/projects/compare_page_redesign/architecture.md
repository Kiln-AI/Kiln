---
status: complete
---

# Architecture: Compare Page Redesign

How to build `functional_spec.md` and `ui_design.md`. Line-level facts were read from the Kiln code in December 2026, so check them before relying on them.

The Compare Metrics chart at the bottom of the page has its own design: `components/compare_metrics_chart.md`. Its files and loading are here.

## Overview

The server does everything statistical and sends raw facts per row. The browser filters, files, counts and draws. So changing the filter or hidden evals needs no request.

| Need | Today | Change |
|---|---|---|
| Which rows changed, at each significance level | `paired_comparison`: one eval, one candidate, fixed 95% | **New** batch endpoint |
| Score, likely range, priority, tags, score type | Partly in `eval_scores` | In the new endpoint |
| Changed cases for a row | `results`: every row with full traces, one config | **New** endpoint |
| Counts per set for the dropdown | None | **New** endpoint |
| One case, with its trace | Only through `results` | **New** endpoint |
| Run train, val or test | `POST /api/jobs/evals/run` takes a split | Reuse |
| Run from a table cell | `run_comparison`, test set only | Unchanged |
| Usage and cost, and the Compare Metrics chart's scores | `run_configs/eval_scores` | Each score also has its `pass_rate` |

No data model changes.

## Statistics

In `libs/server/kiln_server/statistics_lib.py`, next to the existing tests:

```python
def mcnemar_midp_p(b: int, c: int) -> float:
    """2 * (P(X < m) + 0.5 * P(X = m)), X ~ Binomial(b + c, 0.5), m = min(b, c)."""

def signed_rank_midp_p(diffs: Sequence[float]) -> float:
    """Wilcoxon signed-rank on non-zero diffs. Exact with mid-p up to 25 of them, else a tie-corrected normal approximation of the mid-p value."""
```

- Both return 1.0 when nothing differs.
- `mcnemar_midp_p` sums integers and divides once, like `mcnemar_exact_p`, to avoid float overflow.
- `signed_rank_midp_p` uses average ranks for ties. Double the ranks so they're integers. Up to 25 differences, build the distribution of the rank sum by dynamic programming over the actual ranks. That's exact with ties, and fast.
- Treat differences below `SCORE_EPSILON` as zero.

Leave `mcnemar_exact_p`, `wilcoxon_signed_rank_p`, `compare_score` and `significance_floor` alone. Agents and detectability estimates depend on them agreeing with each other.

New module `libs/server/kiln_server/eval_measure/change.py`:

```python
ConfidenceLevel = Literal["medium", "high"]
CONFIDENCE: Mapping[ConfidenceLevel, float] = {"medium": 0.90, "high": 0.95}
ChangeDirection = Literal["better", "worse", "same"]

@dataclass(frozen=True)
class ScoreChange:
    n_paired: int
    n_better: int
    n_worse: int
    direction: ChangeDirection                    # any difference at all; used by All
    significant: dict[ConfidenceLevel, bool]
    size: float                                   # abs(difference) / score range; used to sort

@dataclass(frozen=True)
class ScoreLevel:
    value: float                                  # pass rate 0-1, or mean rating
    low: float | None
    high: float | None
    n: int

def score_change(spec: ScoreSpec, baseline: Sequence[float], candidate: Sequence[float]) -> ScoreChange | None
def score_level(spec: ScoreSpec, values: Sequence[float]) -> ScoreLevel | None
```

- This is the only place that names a test or a threshold. Changing either is an edit here.
- **Direction** comes from the paired cases, not from the two displayed scores. `significant` is always false when direction is "same". For ratings it is also false when the rank sum and the mean point in different directions, so a row is never called worse on the strength of its rises.
- **Pass** means a value of at least 0.5, as `compare_score` does. `pass_fail_critical` is stored as -1, 0 or 1, so its mean is **not** a pass rate. Never show `ScoreSummary.mean_score` as a percentage.
- **Range**: Wilson at 95% for pass/fail. For ratings, mean ± 1.96 standard errors, clamped to 1 to 5, and `None` with one case.
- **Repeated runs** of a case are averaged first, with the existing `stored_rows`.

## API

New file `app/desktop/studio_server/compare_api.py`, connected where `eval_api` is. `eval_api.py` is already over 4,000 lines. Response models go in `api_models/compare_models.py`, logic in `services/run_config_comparison.py`.

All four are `GET`, read-only, and run in `to_thread_retrying_torn_read`. Follow `.agents/api_code_review.md`.

**Agent access.** These are for the web page only. Declare them with the `NO_MCP` role group, and still call `access.require_numbers(split)`, `require_rows(split)` or `require_item(...)` before reading. Agents have `paired_comparison` and `results`. Add the routes to `test_route_roles.py` and regenerate the policy annotations, the OpenAPI client and the API reference.

### 1. Compare run configs

`GET /api/projects/{project_id}/tasks/{task_id}/run_configs/comparison`

Query: `run_config_ids` (1 to 10, repeated), `baseline_run_config_id` (optional, must be one of them; 422 otherwise). Test set only. An unknown run config is a 404.

```python
class ComparisonCell(BaseModel):
    level: ScoreLevel | None        # null when there are no scores
    percent_complete: float
    n_excluded: int

class ComparisonRow(BaseModel):
    eval_id: str
    eval_name: str
    spec_id: str | None
    eval_config_id: str | None      # the judge; null when no default judge is set
    score_key: str
    score_name: str                 # display name
    score_type: TaskOutputRatingType
    direction: ScoreDirection
    priority: int                   # eval.resolved_priority(spec)
    tags: list[str]                 # spec.tags, or []
    dataset_size: int
    cells: dict[str, ComparisonCell]    # by run config id
    changes: dict[str, ScoreChange]     # by candidate id

class RunConfigComparison(BaseModel):
    baseline_run_config_id: str | None
    rows: list[ComparisonRow]
```

- One row per output score of every unarchived eval, including evals nobody has run. Reuse `specs_by_eval_id`, `unarchived_evals`, `summary_eval_config` and `_cached_split`.
- `changes` is empty with no baseline. A candidate is left out of it when either side isn't complete, or when the score is informational.
- Read each eval's runs once for all configs, as `run_config_eval_scores` does.
- `percent_complete` and `n_excluded` must match `eval_scores`. Move `_EvalScoreTally` somewhere both can use it instead of writing it twice.

### 2. Changed-case counts per set

`GET .../evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases/counts?baseline_run_config_id=&score_key=`

```python
class ChangedCaseCounts(BaseModel):
    split: EvalSplitName
    dataset_size: int               # 0 when the eval has no such set
    n_baseline: int                 # cases with a score; a skipped case has none
    n_candidate: int
    n_baseline_to_run: int          # cases with no stored eval run; a skipped case has one
    n_candidate_to_run: int
    n_paired: int                   # 0 means "not run", or nothing to compare when both to_run counts are 0
    n_better: int
    n_worse: int
    baseline: ScoreLevel | None     # over the paired cases
    candidate: ScoreLevel | None
```

Returns a list with train, val and test, in that order. It has no case content, so it's safe to load before the test-set warning.

### 3. Changed cases

`GET .../run_config/{run_config_id}/changed_cases?baseline_run_config_id=&score_key=&split=`

`split` is required.

```python
class ChangedCase(BaseModel):
    item_source: ItemSource
    item_id: str
    input: str | None               # first 500 characters
    baseline_score: float
    candidate_score: float
    direction: Literal["better", "worse"]
    snippet: str | None             # first 500 characters
    snippet_source: Literal["judge_reasoning", "output"] | None
    baseline_eval_run_id: str
    candidate_eval_run_id: str
```

- Only cases that changed: for pass/fail, crossing 0.5; for ratings, any difference above `SCORE_EPSILON`.
- Order: better first, then worse, biggest difference first, then dataset order. The client puts the worse list first for a regression.
- `input` is `eval_item_input_text(item)`. When that's null, use the first user message of the candidate's trace.
- `snippet` is `reasoning`, then `chain_of_thought`, from the candidate's `intermediate_outputs`. When no changed case has either, use the outputs for all of them. Only then load the runs' traces, and only for the changed cases.
- With repeated runs, the two eval run ids are the latest pair whose scores moved the same way as the averages, against each other and against the other side's average.

### 4. One eval run

`GET .../evals/{eval_id}/eval_config/{eval_config_id}/eval_run/{eval_run_id}/result`

Returns `EvalRunWithTrace` through `resolve_eval_run_traces`, with the same item check as the sibling `judge_trace` endpoint. The case dialog calls it twice, once per side.

## Web

### Files

In `app/web_ui/src/lib`:

| File | Responsibility |
|---|---|
| `utils/compare/compare_rows.ts` | Pure: change at a confidence, filing, sorting, counts of each result, chart rows |
| `utils/compare/evals_filter.ts` | Pure: what the header's two filter selects show, and what a pick changes. Has the one significance level that the page offers. |
| `utils/compare/summary_rows.ts` | Pure: the summary's rows, with each number's color and arrow |
| `utils/compare/compare_url.ts` | Pure: read and write page state in the URL |
| `utils/compare/score_format.ts` | Pure: score text, bar positions |
| `utils/compare/config_slots.ts` | Pure: add, remove and pick the header's run config slots |
| `utils/compare/eval_scores.ts` | Pure: usage rows and plain rows, from `eval_scores` |
| `utils/compare/chart_series.ts` | Pure: each run config's name, details and color |
| `utils/compare/radar_axes.ts` | Pure: the radar's axes and each run config's place on them |
| `utils/compare/radar_geometry.ts` | Pure: positions of the points, lines and labels |
| `utils/compare/radar_option.ts` | Pure: the echarts option, from the axes and series |
| `utils/compare/chart_metrics.ts` | Pure: what each axis of Compare Metrics can show, the defaults, and the line that counts the run configs with no point |
| `utils/compare/pareto_front.ts` | Pure: the points, the ones that no other point beats, and which axes run backwards |
| `utils/compare/metrics_geometry.ts` | Pure: axis scales, positions, the line through the front, and where names fit |
| `utils/compare/metrics_option.ts` | Pure: the echarts option of Compare Metrics |
| `utils/compare/chart_parts.ts` | Pure: what both charts' options share |
| `utils/compare/label_text.ts` | Measures text, and wraps or cuts it to a width |
| `utils/compare/chart_canvas.ts` | Draws an echarts option at its element's width, for both charts |
| `utils/compare/spread_boxes.ts` | Pure: moves the radar's labels apart |
| `utils/compare/changed_cases.ts` | Pure: what a set holds, what to show for it, the drill-down's sentences, and the two groups of cases |
| `utils/compare/case_set_run.ts` | Pure: finds a set's jobs, and adds up their progress and errors |
| `utils/eval_run_trace.ts` | Pure: a run's conversation, or that it's missing. Moved out of the `run_result` page. |
| `api/changed_cases_api.ts` | Endpoints 2, 3 and 4 |
| `stores/run_config_comparison.ts` | Loads endpoint 1, and keeps the last result while the next one loads. Ignores stale responses. |
| `stores/run_config_eval_scores.ts` | Loads `eval_scores` for every run config of the task |
| `stores/task_evals.ts` | Loads the task's evals and their specs, each on its own |
| `stores/latest_loader.ts` | Holds the latest request's data and error. A new request cancels the last one. |
| `stores/case_set_runs.ts` | Starts a set's jobs, and says when they have all ended |
| `stores/jobs_store.ts` | Has `project_jobs`, the jobs of the page's project. See "Running a set". |
| `components/compare/compare_header.svelte` | Selectors, filter, hidden evals |
| `components/compare/eval_data_loader.svelte` | The loading indicator, and the fading of what's under it |
| `components/compare/compare_table.svelte` | Head, summary, sections, usage and cost |
| `components/compare/compare_row.svelte` | One row: the eval, its priority and its cells |
| `components/compare/compare_cell.svelte` | Every cell state. Contains `score_range_bar.svelte`. |
| `components/compare/compare_runs.svelte` | The runs started from cells. See "Running from a cell". |
| `components/compare/compare_chart_card.svelte` | The radar and its legend, or an empty state |
| `components/compare/chart_legend.svelte` | The radar's legend |
| `components/compare/compare_metrics_card.svelte` | Compare Metrics: its axis selects, and the chart or an empty state |
| `components/compare/log_scale_checkbox.svelte` | The log setting of one of its axes |
| `components/compare/compare_metrics_chart.svelte` | The Pareto front chart, with its axis titles |
| `components/compare/changed_cases_dialog.svelte` | List, set dropdown, and what shows when there are no cases to list |
| `components/compare/changed_cases_table.svelte` | One group of cases |
| `components/compare/case_set_notice.svelte` | The box with a title and buttons. `case_set_progress.svelte` puts a run's progress in it. |
| `components/compare/load_error.svelte` | What couldn't be loaded, the reason, and Retry |
| `components/compare/case_dialog.svelte` | One case. `case_side.svelte` is one of its two sides. |
| `components/peek_dialog.svelte` | The test-set warning, moved out of the `run_result` page, with the new copy |

`compare/+page.svelte` keeps loading, state and layout. `compare/retry_comparison.ts`, next to it, loads again whatever failed. `compare_radar_chart.svelte` is only used here, so change it in place.

### Page logic

```ts
type Confidence = "high" | "medium" | "all"
type Change = "better" | "worse" | "none"
type Section = "improved" | "mixed" | "regressed" | "not_run" | "no_change"

change_at(row, candidate_id, confidence): Change
section_of(row, candidate_ids, confidence): Section
visible_rows(rows, { hidden_eval_ids, view_tag }): ComparisonRow[]
sort_rows(rows, candidate_ids): ComparisonRow[]
count_results(rows, candidate_id, confidence): Record<CandidateResult, number>
chart_rows(groups, confidence): ComparisonRow[]   // groups: the rows of each section
```

- These are the only place the filing rules exist. The table, summary and chart all call them.
- `all` uses `direction`. The others use `significant[level]` with `direction`.
- The UI only sets `medium` (`OFFERED_LEVEL`) or `all`. `high` stays supported here and on the server. `compare_url.ts` never returns it, so a link can't set it.
- A tag goes through `visible_rows` and nothing else. Whatever takes rows shows a tag's rows like any others.
- `CompareHeader` gets the tag and the level as two plain props, and asks for changes with one `filter` event. Passed as one object, Svelte would reset a select to its old choice on each pick.
- "Ran" is `percent_complete === 1`.
- Tag counts for the Evals filter come from `rows`, so they always match what's on the page.

### Loading

- The page reads its state from the URL when it's created, so the header has its final layout while the task and the run configs load. It's `inert` until then.
- Endpoint 1 loads when the selected configs or the baseline change. The store keeps the last result, with the run configs it's for, and the page shows that one until the next is in.
- When a candidate is removed, the last result already has the rest. The store narrows it, with no request. If a request that still has the removed one fails, the store ignores the failure, or asks again without that run config when it has nothing to show.
- After a run the store requests the same selection again, without counting as loading.
- The evals and specs load when the page opens, because the tags of an eval are on its spec, and `eval_scores` has no tags. The page waits for the evals, which the links in the table need, but works without them. Only Compare Metrics waits for the specs. If either fails, it says so in place of its chart, with Retry.
- Keep the existing `eval_scores` batch request, for usage and Compare Metrics. The two run at the same time, and the page is loading until both are in. If the comparison fails, usage and Compare Metrics still show. After a failure of several run configs' scores, Retry uses the batch request again, because one request each takes about a minute with 40.
- What's under the loading indicator is `inert`. The indicator is outside it, because screen readers skip what's inert.
- If the comparison fails, show the scores from `eval_scores` in one plain block with an error and Retry. A pass/fail or pass/fail/critical score shows its `pass_rate` there, because the mean of a critical score isn't one. An older eval that keeps its priority on the spec shows the spec's. The page waits for the specs then, for the eval tags. If they failed to load too, a picked tag falls back to Changed.
- After a run from a cell, reload both.

### Running from a cell

`compare_runs.svelte` sits outside the table and holds one `RunEval` for each eval and run config. It's mounted on the first click of a Run button, and stays mounted while the page is open. A cell has only `RunEvalButton` and the run's state.

- A row is destroyed when its section closes, or when the filter moves it. A `RunEval` inside the cell would lose its progress and errors.
- The rows of an eval with several scores all show the same run.
- `RunEval` has two dialogs. One in every cell that hasn't run makes changing the filter slow on a large table.
- When the progress dialog closes, focus goes to the button of the cell it was opened from, if it's still there. The browser can't do that itself, because the button is replaced when the run starts.

### Radar with gaps

echarts draws a missing radar value at the center, and has no option to change that. That's why "not run" looks like 0% today. Passing null doesn't help.

Keep the echarts `radar` component for the grid. Draw each run config as a `custom` series with `coordinateSystem: "none"`, whose `renderItem` returns line segments between neighboring axes that both have a value, plus a circle for each value.

For axis `i` of `n`, with the circle's center `(cx, cy)` and radius `R`:

```
angle = π/2 + 2πi/n
x = cx + R * value/max * cos(angle)
y = cy - R * value/max * sin(angle)
```

A prototype against echarts 6.1 matched echarts' own points, drew the gaps, and kept legend toggling working.

- Use the run config id as the series name. Two configs with the same name then stay apart.
- Work out each axis maximum from all selected configs, not only the visible ones, so toggling doesn't move the axes.
- Escape names in tooltips with `escape_html`. Today only the labels are escaped.
- `CHART_PALETTE` has 9 colors and the page allows 10 run configs. The tenth repeats the first color, so its line is dashed.

**Axis labels.** Another `custom` series draws them. echarts prints the names of a radar's axes over each other when there are many, and with no significance test there are often more than 30. Up to 16 axes, labels wrap to 3 lines. Above that they take one line each, spread down both sides with a line to their axis. The circle takes the room that's left. The chart is as high as the circle and the labels need at its width.

**Tooltip.** It lists all of a run config's values, with the axis under the pointer first. A missing value says what the table says: "Not run", "Eval Incomplete", "Error", or "–". It's on the side of the circle away from the pointer, or on the pointer's side when only that one has room. Its columns get narrower to fit in half the window, so one side has room unless the window is small. It can cover the legend, but not leave the window.

### Legend

HTML, not echarts. Each run config is a toggle button, with its model and prompt under its name. Pointing at one fades the others on the radar. The "N did not change" line is under it.

It's beside the chart when the card has about 540px left for the chart, and under it otherwise. This follows the card's width, not the window's, because the sidebar and the Assistant panel take their space from the page. It's a wrapping flex row, with no measuring.

### Drill-down

Opening it loads endpoint 2. The chosen set then decides what's next:

| Set | Action |
|---|---|
| Test, and the warning not yet accepted | Open `PeekDialog`. Don't call endpoint 3. |
| `dataset_size` is 0 | "This eval has no … cases" |
| A run is active for this set | Running state |
| `n_paired`, `n_baseline_to_run` and `n_candidate_to_run` are all 0 | "The … set has no cases to compare", with no Run button |
| `n_paired` is 0 | Not-run state |
| No changed cases | "No cases changed" |
| Otherwise | Load endpoint 3 |

- The remembered set and the accepted warning are plain variables in the page. They aren't stored or put in the URL.
- `PeekDialog` takes `on_accept`, `on_cancel` and `suggest_train`, which shows the "view the train set instead" line. `on_cancel` runs for every way out but Look Anyways. On `run_result` it leaves the page, as Go Back does today, and `suggest_train` is off. Here it returns to the earlier set.
- `run_result` renders no row until `on_accept`. A linked row dialog waits for it too.
- The case dialog loads endpoint 4 for both sides. Previous and Next cancel any load still running.
- Show the trace with `ChatTrace`, or the input and output with `Output` when there's no trace.

**Running a set.** After the confirmation, call `POST /api/jobs/evals/run` once for each config whose `n_baseline_to_run` or `n_candidate_to_run` is above 0. Then follow both jobs in `project_jobs(project_id)`.

- The page's project comes from its URL, and can differ from the app's current project, which is all that `jobs_store` follows. `project_jobs` opens a stream for the page's project with the same code, and closes it with the page. When both are the same project it shares the stream of `jobs_store`.
- A started job counts as running until it's in the job list. If the server says that it doesn't exist, as after a restart, it stops counting.

- Find running jobs by matching `params` (eval, judge, run config, split), not by remembering ids. Then closing and reopening, or a run started by an agent, shows the same progress. A job with `item_ids` runs only some of the cases, so it isn't a run of the set.
- Progress is the sum of both jobs' success and error counts over their totals. A job counts its whole set, so cases that ran before are done from the start.
- One of the two can end long before the other. It stays in the sum while the other runs. Jobs of an earlier run don't count.
- The page keeps watching after the dialog closes, so its scores reload when a test set ends.
- When both have ended, reload endpoint 2, then the list. If the set was Test, also reload the page's comparison and `eval_scores`.
- If one job is refused with a 4xx, show its message and keep following the other.
- A request can fail in the browser after the server has accepted it. A job of the set that's newer than the request counts as its run, so the results still reload.
- Afterwards, show how many cases failed, with Run Again, only while some are left to run.
- A job whose every case failed has no error of its own. If the set has no results, take the reason from the first entry of `GET /api/jobs/{id}/errors`.
- A paused job shows "The … set is paused" with a Resume button.
- The confirmation is today's Run Eval dialog, without "Don't close this page", since these runs continue in the background.

### Theme

Add the tint, band and dark colors from `ui_design.md` to `tailwind.config.js` as named colors. Don't repeat hex values in components.

## Errors

| Failure | Result |
|---|---|
| Comparison request | Plain scores, error, Retry. Never "No Measurable Change". |
| One eval has no default judge | Its row has a null `eval_config_id`. Other rows are unaffected. |
| An eval's files can't be read | The request fails, as `eval_scores` does today |
| Counts or list | Error and Retry inside the dialog |
| A run's trace was deleted | That side says "Trace unavailable". Scores still show. |

## Performance

- Endpoint 1 reads about what `eval_scores` reads now. Check it on a project with 100 evals and 10 configs, and compare the two.
- The current rating test's bootstrap took 0.06 seconds per 120-case comparison when measured. Across a full page that could reach most of a minute. The exact version avoids it.
- Changing the filter only recomputes in the browser.

## Testing

**Statistics** (`libs/server`)
- `mcnemar_midp_p`: 0 and 4 flips = 0.0625, 0 and 5 = 0.03125, equal flips = 1.0, large counts don't overflow.
- `signed_rank_midp_p`: the same values for 4 and 5 equal one-way changes. Ties, and a check against listing every sign pattern for small inputs. Above 25, close to the exact values, and to `mcnemar_midp_p` when every change is the same size. More one-way changes never lose significance, including across the 25 boundary, and never give a larger p on either side of it.
- `score_level`: `pass_fail_critical` gives a pass rate, not a mean.
- `compare_score` results don't change.

**API**
- Rows for: several scores per eval, a missing judge, archived evals, an incomplete side, an informational score, no baseline, repeated runs, `EvalInput` and `TaskRun` sets.
- `percent_complete` and `n_excluded` match `eval_scores` on the same data.
- Counts response contains no case text. Changed cases for each set, legacy inline traces, and a deleted trace.
- Role checks for all four routes.

**Web units** (vitest)
- `section_of`: every section, with one and two candidates, at each level.
- `chart_rows`: only changed rows at a level, and every row that a candidate ran at `all`.
- `evals_filter`: each choice in the Evals select, from each state.
- `count_results`: each candidate's counts add up to the visible rows.
- `summary_rows`: which rows are left out, a 0 next to more, and less cost pointing down in green.
- `compare_url`: old links, unknown values, a level the page doesn't offer, round trip.
- `score_format`: 99.6% shows 99%, a true 100% shows 100%.
- `radar_geometry`: a missing value gives no point, and labels never overlap or leave the chart.

**Web components**
- Page: one loading indicator on the first load and for another selection, none for a removed candidate or after a run. A tag narrows the chart, summary and sections, and both selects show what was picked.
- Chart card: a radar from one changed row up, and the text of each empty state.
- Focus: hiding an eval moves it to the next row's hide button, and a Retry to Retry or the first section.
- Cell: every state, and only changed cells are buttons.
- Changed-cases dialog: each row of the table above. Endpoint 3 isn't called for Test before Look Anyways. Cancel restores the earlier set.
- Running: progress is found again after closing, one job fails, one is refused.
- Running with another project current: progress still shows, and the page reloads when the run ends.
- The `run_result` page has no test case in the DOM before Look Anyways, and every other way out goes back.

## Open Questions

1. **Five-star test.** This uses an exact test instead of Kiln's current one, for the reason in `functional_spec.md`. Settled with the statistics review, 2026-12-22.
2. **Fix it for agents too?** Existing callers keep the rating test with the flaw above. Fixing it would change tuning results, so it's left out of this project.

---
status: complete
---

# Phase 3: Run Configs and Compare

## Overview

The Compare Overview chart moves from Compare to the top of Run Configs, with its data and its place in the URL. Before two run configs have an eval score, a banner shows in its place. Up to 10 run configs can be selected to compare. The banner on Evals opens Run Configs. These are known feature changes 6, 7, 8 and 11.

`(app)` is `app/web_ui/src/routes/(app)`, `lib` is `app/web_ui/src/lib`.

## Steps

### 1. The chart's parts in `lib`

- `lib/utils/compare/chart_url.ts` (new), moved out of `compare_url.ts` with the same parameter names and defaults. `CompareUrlState` loses the four fields.

```ts
export type ChartUrlState = {
  x_axis: string | null
  y_axis: string | null
  x_log: boolean
  y_log: boolean
}
export function read_chart_url(params: URLSearchParams): ChartUrlState
/** A copy of `params` with the chart's state in it. Other parameters are kept. */
export function write_chart_url(params: URLSearchParams, state: ChartUrlState): URLSearchParams
```

  `set_or_delete` is needed by both files, so it moves to `lib/utils/compare/url_params.ts`.

- `chart_metrics.ts`: `chart_metrics` loses `hidden_eval_ids`. New:

```ts
/** How many run configs have a complete score on any eval. */
export function scored_run_config_count({ scores }: ChartMetrics): number
```

- `metrics_geometry.ts`: the height is 330 at every width, so the constant `METRICS_HEIGHT` replaces `metrics_height(width)`.
- `compare_metrics_card.svelte`: loses `hidden_eval_ids`, and gains `compare_href` for the link in its new subtitle, "Use the detailed comparison view for analysis."
- `lib/stores/retry_scores.ts`: `retry_scores`, moved from Compare's `retry_comparison.ts`.
- `lib/ui/icons/compare_chart_icon.svelte`: the drawing in the banner on Evals, moved from that page.

### 2. Run Configs

`(app)/run_configs/[project_id]/[task_id]/run_configs_overview.svelte` (new) owns the chart's data: the eval scores store, the evals and specs store, the rows, and the loading and error states.

- Props: `project_id`, `task_id`, `run_configs`, `model_info`, `prompts`, and `axes: ChartUrlState`, bound.
- What it shows, in this order:
  1. The card, loading, until the evals, the specs and every run config's scores have loaded or failed once. Later, a retry of the evals or specs shows it again, and a new run config doesn't.
  2. The card with its errors and Retry, when the evals, the specs or any run config's scores failed.
  3. The banner "Compare Your Run Configs", when fewer than two run configs have a score. Without evals: "Create an Eval", which opens Create Eval. With evals: "Open Evals".
  4. The card.
- When scores failed and no other run config has anything to chart, the card says "Could not load the scores." with a Retry. Today it does that only when all of them failed.

`+page.svelte`:

- Shows the overview above the list, 24px apart, in `{#key}` on the project and task.
- `axes` comes from the URL, again for another task. The page writes it back with `goto`, as Compare does. It also does so after the sidebar's link to this page, which has no axes, so that the URL always has what the chart shows.
- `MAX_COLUMNS` from `compare_url.ts` replaces `MAX_SELECTIONS`.
- The Assistant context names the chart.

### 3. Compare

Remove the card, `metrics_*`, `load_error_of` and the axes. It still loads the specs, which the table needs when the comparison fails, and still waits for every run config's scores.

### 4. Evals

The banner opens `run_configs_link(project_id, task_id)`, and draws `CompareChartIcon`.

### 5. The Kiln skill

`eval_scores.md` lists the pages that show test scores. Run Configs joins it, as in `train_val_test.md`.

## Component plan

Sibling screens: Compare for the card, Evals for the banner.

| Element | House control | Sibling | Custom |
|---|---|---|---|
| Chart's card, selects, notes | `CompareMetricsCard`, as it is on Compare | Compare today | |
| Link in the card's subtitle | DaisyUI `link` | The subtitle of the list below it | |
| Card before there are scores | `Banner` | Evals | |
| Drawing in the banner | `CompareChartIcon` on `rounded-lg bg-blue-50 p-4` | Evals | The tinted square is today's markup in `Banner`'s icon slot |
| Space between the chart and the list | `gap-6` on the page's column | Compare's cards | |

## Tests

- `chart_url.test.ts`: the axis and scale tests of `compare_url.test.ts`, moved: defaults, each scale, what's written is read back, special characters in a tag, defaults left out and other parameters kept.
- `compare_url.test.ts`: the rest stays. The chart's parameters in an old link are ignored.
- `chart_metrics.test.ts`: `scored_run_config_count` with none, one, two on different evals, two scores of one run config, a half-run eval, and only cost.
- `compare_metrics_card.test.ts`: the subtitle and its link. The test for a hidden eval goes away.
- `compare_metrics_chart.test.ts`, `metrics_geometry.test.ts`: the height.
- `retry_scores.test.ts`: loads the evals, the specs and the scores that failed.
- Run Configs, `run_configs_overview.test.ts`:
  - Loading, then the chart. Each of the evals, specs and scores keeps it loading.
  - Fewer than two scored: both banners, with their links. No run configs, only cost, a half-run eval.
  - Two run configs with scores on different evals get the chart.
  - The evals or specs failed, one run config failed, one failed and no other has a score, and all failed. Retry brings the chart or the banner, with no banner in between.
  - A new run config keeps what shows while its scores load.
- Run Configs, `page.test.ts`: the moved URL tests (defaults, picked axes, scales, special characters, a metric that's gone, a chart that can't load), a link without axes on the open page, a task switch, a failed chart keeps the list, 10 selected and not 11.
- Compare, `page.test.ts`: no chart, the specs are still loaded and don't hold up the table. Its chart tests move or go away.
- Evals, `specs_page.test.ts`: the banner opens Run Configs.
- Playwright: the chart's test in `compare_page.spec.ts` moves to a new `run_configs_page.spec.ts`. The test that the chart ignores the run configs picked on Compare goes away. The other tests there wait for the table, not the chart.

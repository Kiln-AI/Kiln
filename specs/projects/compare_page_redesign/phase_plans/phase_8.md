---
status: draft
---

# Phase 8: Compare Metrics Chart

## Overview

Replaces the "Metric Correlation" scatter chart with the Pareto front chart in `components/compare_metrics_chart.md`: every run config of the task on two metrics, with the best corner always at the top left, and average eval scores by tag as metrics.

## Steps

1. `eval_api.py`: `ScoreSummary.pass_rate`, filled in by `score_summary_from_values(values, n_excluded, score_type)`. The chart needs the pass rate of a pass/fail/critical score for every run config of the task. `eval_scores` only has its mean, which isn't one, and the comparison endpoint takes at most 10 run configs. Regenerate the client and the API reference.

2. `utils/compare/eval_scores.ts`
   - `rows_from_eval_scores` is what the chart reads: one row per score with its direction, tags and cells for every run config. Use `pass_rate` for pass/fail types, so a critical score has a value in the plain table too. Use the spec's priority when the eval has none.
   - `USAGE_METRICS` in the order of the table. Remove what only the scatter chart used.

3. `stores/task_evals.ts`: `create_task_evals(project_id, task_id)` loads the task's evals and specs. The chart needs the tags on every load, so the page now loads the specs with the evals.

4. `compare/retry_comparison.ts`, next to the page: what Retry loads again.

5. `utils/compare/chart_metrics.ts`
   - `metric_groups(rows, hidden_eval_ids, run_config_ids, scores): MetricGroup[]`, in the order of the design. A `Metric` has its texts, its direction, its value for each run config, its range and its formats.
   - `DEFAULT_X_KEY`, `default_y_key(groups)`.
   - `unshown_texts(...)`: the lines under the chart, and what the empty chart says.

6. `utils/compare/pareto_front.ts`: `metric_points(...)`, one point per place with every run config on it, and `pareto_front(points, x_better, y_better)`.

7. `utils/compare/metrics_geometry.ts`: axis scales with round steps, which way an axis runs, the plot's area, the front's line, and where names go.

8. `utils/compare/metrics_option.ts`: the echarts option. Text measuring, label wrapping and the head of a tooltip move out of the radar's files, so both charts share them.

9. Components: `compare/compare_metrics_card.svelte` (title, selects, lines under the chart, empty states) and `compare/compare_metrics_chart.svelte` (axis titles, "Best", the front's key, the drawing). Delete `compare_chart.svelte`.

10. Page: pass every run config's rows to the card. Neither the picked run configs nor the Evals filter reach it.

11. Update the spec files that describe the scatter chart.

## Tests

- `test_eval_api.py`: the pass rate of each score type, with a critical failure, and with no values.
- `eval_scores`: a critical score's pass rate, and the spec's priority.
- `task_evals`: both load, one fails, and only what failed is loaded again.
- `retry_comparison`: what is loaded again, and what isn't.
- `chart_metrics`: groups and their order, every subtitle, singular and plural, a hidden eval, averages (five star, lower is better, several scores, informational, incomplete), each default, and each line under the chart.
- `pareto_front`: directions, ties, same values, one point, none, informational, float noise.
- `metrics_geometry`: round steps, limits of a score, one value, each direction, front names never overlap or leave the chart, other names only where there's room.
- `metrics_option`: rendered by echarts without a browser: the front's line, a point on each axis' own scale, escaped names in the tooltip, two run configs with the same name, two at the same place.
- Card and chart components: defaults, picking an axis, a disabled tag, a metric that goes away, empty states, axis titles, the reversed note, one front point.
- Page: the chart gets every run config, and doesn't change with the picked ones or the Evals filter.

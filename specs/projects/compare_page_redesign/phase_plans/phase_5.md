---
status: complete
---

# Phase 5: Charts

## Overview

Moves the chart above the table and gives it only the scores that changed. Three or more get the radar, one or two get a slope chart, and none gets an empty state. A score that wasn't run is a gap in the radar, not a zero.

## Steps

1. `lib/utils/compare/compare_rows.ts`
   - `chart_rows(rows, candidate_ids, confidence)`: rows in Improved, Mixed or Regressed, in the order they're given.
   - `change_text(change, confidence)`, moved out of `compare_cell`, and `scores_per_eval(rows)`, moved out of `compare_table`. The charts need both.

2. Pure chart logic, `lib/utils/compare/`
   - `chart_series.ts`: `chart_series(run_config_ids, run_configs, model_info, prompts): ChartSeries[]`. Each has the run config id, name, color, and the lines under its name. `CHART_PALETTE` has 9 colors and the page allows 10 run configs, so a repeated color is dashed.
   - `spread_boxes.ts`: `spread_boxes(boxes, { gap, min, max }): number[]`. Moves boxes apart as little as possible, in order. Used by the labels of both charts.
   - `radar_axes.ts`: `radar_axes(rows, run_config_ids, eval_scores): RadarAxis[]`. One axis per row, then Cost Efficiency and Speed. Values come from the comparison's cells, so a critical score is a pass rate. The maximum of each axis comes from every selected run config. The cost and speed formula moves here unchanged.
   - `radar_geometry.ts`: the circle's size, points, the lines between neighbors that both have a value, and label positions.
   - `radar_option.ts`: the echarts option, from the axes, the series and the hidden ids.

3. Labels on the radar are drawn by the chart's own series, not by echarts' `axisName`. echarts can't wrap those, and prints them over each other when there are many. Up to 16 axes they wrap to three lines. Above that they take one line each, spread down both sides with a line to their axis, and the chart gets taller.

4. Components, `lib/components/compare/`
   - `compare_chart_card.svelte`: picks the chart, title, order of the axes (the table's order), hidden series, and "N did not change".
   - `chart_legend.svelte`: one HTML legend for both charts. Each item is a toggle button.
   - `slope_chart.svelte`: a panel per candidate. SVG lines, HTML labels.
   - `change_arrow.svelte`: the triangle, taken out of `compare_cell`.
   - `compare_radar_chart.svelte`: changed in place to draw `radar_option`.

5. `chart_no_data.svelte`: `title` and `message` props. The defaults are today's text.

6. `compare/+page.svelte`: the card goes between the header and the table, when there's a comparison with rows. Scatter chart unchanged. Remove what only the old radar used.

7. `architecture.md`: the new files, the HTML legend, and the labels.

## Tests

- `compare_rows`: `chart_rows` at each confidence, order kept.
- `chart_series`: same-named run configs, details for a model and an MCP tool, the tenth is dashed.
- `spread_boxes`: apart already, overlapping, equal positions, bounds, input order.
- `radar_axes`: a critical score, not run and incomplete are null, maximum from every run config, label with several scores, cost and speed.
- `radar_geometry`: a missing value gives no point and no lines to it, the last axis joins the first, labels never overlap from 5 to 100 axes and stay in the chart.
- `radar_option`: rendered by echarts without a browser: gaps, hidden series, escaped names in the tooltip.
- Slope chart: labels, colors for each change, five star leaves out the axis numbers, not run, hidden baseline and candidate, one panel per candidate.
- Card: radar at three, slope at two and one, empty at each confidence, the "did not change" line, toggling, order of the axes in both views.
- Page: the card's rows follow hidden evals and View, no chart after a failure, with one side missing, or with no evals.

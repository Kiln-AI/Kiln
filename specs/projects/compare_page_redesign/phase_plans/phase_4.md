---
status: complete
---

# Phase 4: Page and Table

## Overview

Replaces the Compare page's header and table with the redesign, on the Phase 2 endpoint. The charts and the drill-down come later: today's radar and scatter stay where they are, and tinted cells aren't clickable yet.

## Steps

1. Theme, `tailwind.config.js`: `compare-better`, `compare-worse` and `compare-none`, each with `band` and `dark`, and `tint` for the first two.

2. Pure logic, `lib/utils/compare/`
   - `compare_rows.ts`: `change_at`, `section_of`, `visible_rows`, `sort_rows`, `summary_counts`, `tag_counts`, as in `architecture.md`. `chart_rows` comes with the chart that calls it, in Phase 5.
   - `compare_url.ts`: `read_compare_url(params)` and `write_compare_url(params, state)`.
   - `score_format.ts`: `format_score`, `score_position`.
   - `eval_scores.ts`: what's read from the existing `eval_scores` response. The features and values the two charts take (moved out of the page), usage rows, and plain comparison rows for when the comparison fails.

3. Loading, `lib/stores/`
   - `run_config_comparison.ts`: `create_run_config_comparison(project_id, task_id)`. Holds the last comparison while the next loads, and ignores stale responses.
   - `run_config_eval_scores.ts`: `create_run_config_eval_scores(project_id, task_id)`. One batch request, then one per run config it missed, and a reload after a run. Moved out of the page.

4. Shared controls, all additive
   - `SavedRunConfigsDropdown`: `in_use_run_config_ids`, `light_label`, `empty_label`, `open_on_mount`, `select_class`. `FormElement` and `FancySelect` pass the last two on.
   - `FloatingMenuItem`: `note`, `active`, `divider_before`.
   - `RunEval`: `btn_label` and `btn_grey`.

5. Components, `lib/components/compare/`: `compare_header.svelte`, `compare_table.svelte`, `compare_cell.svelte`, `score_range_bar.svelte`.
   - A row whose eval has no judge or no data shows one message across the config columns.
   - Section open state lives in the table, which stays mounted while data reloads.

6. `compare/+page.svelte`: loading, URL state, dialogs and layout.
   - The baseline falls back to the task's default run config only when the URL names no run config.
   - Slots have a key, so clearing one remounts its dropdown instead of showing "Required".

7. `eval_generation_splits.test.ts` names the file that calls `eval_add_data_link`.

## Tests

- `compare_rows`: every section with one and two candidates at each confidence, a baseline that didn't run, an informational row. Sort order. Every summary column adds up to the visible rows. Tags and hidden evals.
- `compare_url`: old links, unknown values, duplicates, round trip.
- `score_format`: 99.6% is 99%, 100% is 100%, stars, positions.
- `eval_scores`: features and values as the charts get them today, plain rows, a critical score has no value.
- Stores: stale responses, a failure, an empty selection, batch then missing, reload.
- Shared controls: each new prop, and the default render without it.
- Header: in use, + Config opens its list, the maximum, remove, confidence, View menu, hidden evals.
- Table: summary, section order and open state, tag view, plain block, not run, incomplete, no judge, no data, excluded cases, usage, same-named run configs.
- Page: default baseline, URL read and write, comparison failure with Retry, a run reloads both.

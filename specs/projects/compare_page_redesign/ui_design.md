---
status: complete
---

# UI Design: Compare Page Redesign

Layout and visuals. Behavior is in `functional_spec.md`. The images are wireframes with invented data: use them for structure, and use Kiln's own controls and styles to build it.

Before building, load the `kiln-ui` skill. It requires a component plan, and its rules win over the comps on control styling.

## Page

Top to bottom, full width, no side bar: page title (unchanged), header card, chart card, table, Compare Metrics chart (see `components/compare_metrics_chart.md`).

Some comps are older than this text: they have a label over each candidate, High / Medium / All buttons for Confidence, a View dropdown, a Priority column, and a summary with no arrows, cost or latency. The text wins.

**One candidate**

![Main comp, two configs](comps/01_main_two_configs.webp)

**Two candidates**

![Main comp, three configs](comps/02_main_three_configs.webp)

Things the comps show that you should not copy: the breadcrumb text (keep today's), the missing Input Tokens and Output Tokens rows (keep them), and which exact rows are labelled as changed (the mock uses a stand-in test).

## Header Card

- **Left**, in two columns. The first has the baseline selector, with a small "Baseline" label above it, and then "compared with" in `text-xs`. The second has the candidates and + Config, and wraps within itself, so a candidate never sits under the baseline.
- Candidates have no visible label. Screen readers get "Candidate 1". The first row of candidates lines up with the baseline's selector, and the next rows follow at the normal gap.
- **Right**, after a divider: a small "Filter" title in the style of "Baseline", then Evals, Filter Unmeasurable while a tag is picked, and Hidden Evals, under each other. This side doesn't move when the left side wraps.
- Selectors use the existing saved run configs dropdown.

![Dropdown open](comps/03_header_dropdown_open.webp)

✕ is joined to the selector it removes, so it's clear which one goes. It has the tooltip "Remove candidate".

![Add and remove](comps/04_header_add_remove.webp)
![Wrapping](comps/05_header_wrap.webp)

Both selects are a `FancySelect`, like the run config selectors, so the header has one style of dropdown. Closed, they read "Evals: Changed", "Evals: All" or "Evals: core", and "Filter Unmeasurable: On" or "Filter Unmeasurable: Off". The column is just wide enough for the longest of those. The Evals list has the groups "Measurable Change" and "Eval Tags". Each option has its explanation under it, or its number of evals beside it.

The second select makes the header one row higher when a tag is picked. No space is reserved for it: the header would have an empty row the rest of the time, and what's under it changes with a tag anyway.

An `InfoTooltip` sits next to the title, and opens above it, so it doesn't cover the selects.

## Loading

A large spinner with "Loading Eval Data" under it, in the middle of the space under the header. On the first load it's on white. Later it's over the old results, which are at 50% opacity, with a soft white glow behind it to keep it readable. It stays in the window when the page scrolls. Both fade in after 200ms.

## Chart Card

Same look as today: legend on the right with model and prompt under each name, colors from `CHART_PALETTE`, each axis on its own scale. The "N did not change…" line sits under the legend, after a divider.

An axis label is the eval name, or "Eval: Score" when the eval has several scores. Today it's the score name alone.

One candidate switched off, and one eval hidden:

![Legend toggle](comps/10_radar_legend_toggle_hidden_eval.webp)

With one changed score the radar is a triangle, and with two a diamond: Cost Efficiency and Speed are the other two axes.

**Empty state.** Uses the existing empty-chart layout. The comp has older texts.

![Empty state](comps/14_chart_empty.webp)

## Table

- **Columns**: Eval, baseline, one per candidate. The table scrolls sideways when the columns don't fit, and the Eval column stays in view.
- **Widths**: from 1536px (`2xl`), the Eval column gets 36% of the table next to two run configs, less next to more, and at least 310px. In a smaller window it's 80% of that. Run config columns share the rest equally, and are at least 230px.
- **Column groups**: a row above the column heads, with "Baseline" over the first config and "Compared to Baseline" across all candidates. Each has a line under it. The texts don't name the baseline, because names can be long. "Compared to Baseline" stays in view when the table scrolls sideways. Without a candidate there's only "Baseline". Without a baseline there's no such row.
- **Column heads**: run config name, model, prompt link, and input transform when there is one.
- The Eval column and the baseline's column are grey, with a line between the baseline and the candidates. The candidates' columns are white.
- **Eval cell**: the name, with the score name in bold after it if the eval has several. Under it, the priority and the size: "P1 · 120 cases". ✕ hides the eval.
- **Section heads**: a chevron, then the count and name, such as "8 IMPROVED". They look like today's section heads.
- **Summary head**: "SUMMARY", in the style of the other section heads.

- **Summary rows**: an arrow, then the number, centered in the cell together. A number with no arrow is centered by itself. Both the arrow and its number are green or red, in the arrow colors under "Cells". The number is `font-medium`. Counts with no arrow are in the normal text color, and a 0 is grey. No tint, since these cells don't open anything.

## Cells

![Cell states](comps/15_cell_states.webp)

On one line: score, range bar, arrow. The space for the arrow is kept when there isn't one, so bars line up down a column.

| Part | Spec |
|---|---|
| Track | Thin grey line, the full score range |
| Range | Thicker band, the likely range of the score |
| Dot | The score. Hollow for the baseline, filled for candidates. |
| Tint | The whole table cell, edge to edge |
| Arrow | Solid triangle, up for better, down for worse. "Better" is always up, even for a lower-is-better score. Only the summary's cost and latency differ: there the arrow follows the number, so better is down. |

Colors used in the comps. Each starts from a Kiln theme color:

| Use | Better | Worse | No change |
|---|---|---|---|
| Tint | `#DDF1EB` | `#FBE1DB` | none |
| Band | `#33B79D` (success) | `#E74D31` (error) | `#9CA3AF` |
| Dot and arrow | `#0B6B58` | `#A93018` | `#4B5563` |

"Eval Incomplete" and the excluded-cases icon are dark amber, `#855C10`, which is readable on white and on both tints. They're never red, so they can't be mistaken for a score that got worse.

Add these as named theme tokens instead of repeating hex values.

A tinted cell is a real button that covers the whole cell, with a visible focus ring. Its label reads like "Follows refund policy, v13: significantly better. Show the cases that changed."

## Drill-down Dialogs

Both use the shared `Dialog`. The native dialog element stacks, and the results page already relies on that.

### 1. The cases that changed

![Drill-down list](comps/16_drill_down_list.webp)

- Width `wide`.
- The arrow has its own narrow column between the two results, with no heading. Both results use the same text weight.
- The judge's reasoning is the widest column, so most of it fits in its two lines. The case comes next. The candidate's column is only as wide as its results need, and wider when its name is long.
- The whole row is clickable, with a chevron at the end.
- A long list scrolls inside the dialog. The title, the result, the Set row and ✕ stay in view.

The dropdown is a `FancySelect`. Closed, it reads "Set: Train". Its list shows what each set holds:

![Set dropdown](comps/17_drill_down_set_menu.webp)

The chosen set hasn't been run. The buttons are stacked, equal width, and all the standard grey button. They're gone once a run starts:

![Set not run](comps/18_drill_down_set_not_run.webp)

Test cases sit behind the test-set warning. There is no warning icon. Look Anyways is red, and Cancel is the primary button:

![Test warning](comps/19_drill_down_test_warning.webp)

Running, and the test set once accepted:

![Running](comps/20_drill_down_running.webp)
![Test set](comps/21_drill_down_test_set.webp)

### 2. One case, side by side

![Case, side by side](comps/22_drill_down_case.webp)
![A longer conversation](comps/23_drill_down_case_long.webp)

- Width `extra_wide`, so the list behind is mostly covered. ✕ or Escape goes back to the list.
- Two equal columns. The conversation is the existing `ChatTrace` component, once per side.
- The two "Conversation" headings line up, even when one side's reasoning is longer.
- The case scrolls between the title and the Previous and Next buttons, which stay in view. Both sides scroll together, under their heads (config name and result).
- The dialog has one height for every case, so Previous and Next don't move: 960px, or what the window allows. A short case leaves room under it.
- When a side can't be loaded, the error is at the top of its column.
- Below about 900px the columns stack, baseline first.

## Narrow Screens

The comps weren't drawn for narrow screens. The header's right side moves under the left, with its two selects next to each other when they fit. When the baseline and one candidate don't fit side by side, the candidates move under the baseline. The chart legend moves under the chart when the card has no room for both, which can also be in a wide window with the Assistant panel open. The table scrolls sideways.

## Options Considered

Kept for the reasoning, not to build:

- `comps/explored/cell_options.webp` (M was chosen) and `comps/explored/summary_*.webp` (rows were chosen). "M2" in the first image is the name of an earlier sketch.
- `comps/06_header_confidence.webp` and `comps/07_confidence_medium_vs_all.webp`: Confidence as High / Medium / All buttons. The Filter section replaced it. The All side of the second one still shows how cells look with no significance test.
- `comps/08_view_dropdown.webp`: the Evals list before it had All.
- `comps/09_tag_view.webp`: a tag's rows in one block, with no summary or sections.
- `comps/11_slope_two_scores.webp`, `comps/12_slope_one_score.webp` and `comps/13_slope_two_candidates.webp`: a slope chart for one or two scores. The radar covers those too.

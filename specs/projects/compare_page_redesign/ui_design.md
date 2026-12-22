---
status: complete
---

# UI Design: Compare Page Redesign

Layout and visuals. Behavior is in `functional_spec.md`. The images are wireframes with invented data: use them for structure, and use Kiln's own controls and styles to build it.

Before building, load the `kiln-ui` skill. It requires a component plan, and its rules win over the comps on control styling.

## Page

Top to bottom, full width, no side bar: page title (unchanged), header card, chart card, table, scatter chart (unchanged, not drawn).

**One candidate**

![Main comp, two configs](comps/01_main_two_configs.webp)

**Two candidates**

![Main comp, three configs](comps/02_main_three_configs.webp)

Things the comps show that you should not copy: the breadcrumb text (keep today's), the missing Input Tokens and Output Tokens rows (keep them), and which exact rows are labelled as changed (the mock uses a stand-in test).

## Header Card

- **Left**: run config selectors. A small label sits above each one: "Baseline", "Candidate 1", "Candidate 2". "compared with" sits between the baseline and the first candidate.
- **Right**, after a divider: Confidence, View under it, Hidden Evals under that. This side doesn't move when the left side wraps.
- Selectors use the existing saved run configs dropdown.

![Dropdown open](comps/03_header_dropdown_open.webp)

✕ is joined to the selector it removes, so it's clear which one goes. It has the tooltip "Remove candidate".

![Add and remove](comps/04_header_add_remove.webp)
![Wrapping](comps/05_header_wrap.webp)

Confidence is three joined buttons with the choice filled in. It must not look like a run config selector.

![Confidence](comps/06_header_confidence.webp)
![Medium and All on the same rows](comps/07_confidence_medium_vs_all.webp)

View is a dropdown: "Changes (default)", a divider, then "Eval tags" with the number of evals for each.

![View dropdown](comps/08_view_dropdown.webp)

## Chart Card

Same look as today: legend on the right with model and prompt under each name, colors from `CHART_PALETTE`, each axis on its own scale. The "N did not change…" line sits under the legend, after a divider.

An axis label is the eval name, or "Eval: Score" when the eval has several scores. Today it's the score name alone.

One candidate switched off, and one eval hidden:

![Legend toggle](comps/10_radar_legend_toggle_hidden_eval.webp)

**Slope chart.** The card title changes to "Slope Chart". Lines are green or red when that change is significant, and grey when it isn't. End points use the series color. Labels are spread apart so close scores don't overlap. The comps show a 0 to 100% axis. When a five-star score is present, each line uses its score's own range and the axis numbers are left out.

![Two scores](comps/11_slope_two_scores.webp)
![One score](comps/12_slope_one_score.webp)
![Two candidates](comps/13_slope_two_candidates.webp)

**Empty state.** Uses the existing empty-chart layout.

![Empty state](comps/14_chart_empty.webp)

## Table

- **Columns**: Eval, Priority, baseline, one per candidate. The table scrolls sideways when the columns don't fit, and the Eval column stays in view.
- **Column heads**: run config name ("(baseline)" after the first), model, prompt link, and input transform when there is one.
- **Label columns** (Eval and Priority) are grey. Config columns are white.
- **Eval cell**: the name, with the score name in bold after it if the eval has several. Under it, "120 cases". ✕ hides the eval.
- **Section heads**: a chevron, then the count and name, such as "8 IMPROVED". They look like today's section heads.
- **Summary head**: "SUMMARY · COMPARED WITH V12".

**Tag view.** One block titled "CORE · 14 SCORES FROM 13 EVALS", then Average Usage & Cost.

![Tag view](comps/09_tag_view.webp)

## Cells

![Cell states](comps/15_cell_states.webp)

On one line: score, range bar, arrow. The space for the arrow is kept when there isn't one, so bars line up down a column.

| Part | Spec |
|---|---|
| Track | Thin grey line, the full score range |
| Range | Thicker band, the likely range of the score |
| Dot | The score. Hollow for the baseline, filled for candidates. |
| Tint | The whole table cell, edge to edge |
| Arrow | Solid triangle, up for better, down for worse. "Better" is always up, even for a lower-is-better score. |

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

The dropdown shows what each set holds. All three use the normal text color, and the chosen one is bold:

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

The comps weren't drawn for narrow screens. The header's right side moves under the left. The chart legend moves under the chart when the card has no room for both, which can also be in a wide window with the Assistant panel open. On a phone, the slope chart leaves out its axis numbers. The table scrolls sideways.

## Options Considered

Kept for the reasoning, not to build: `comps/explored/cell_options.webp` (M was chosen) and `comps/explored/summary_*.webp` (rows were chosen). "M2" in the first image is the name of an earlier sketch.

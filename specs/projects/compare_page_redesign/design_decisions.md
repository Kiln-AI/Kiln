# Design Decisions

The decisions made during design exploration and two rounds of comp review. `functional_spec.md` and `ui_design.md` turn them into behavior. Where a comp disagrees with those docs, the docs win.

## The core rule

| # | Decision | Why, and what was rejected |
|---|---|---|
| D1 | Only statistically significant changes are labelled as changes, at every eval size. | People read ±5% on a large eval as real too, so a rule for small evals only isn't enough. |
| D2 | No "big eval" / "small eval" concept in the UI. | One style is simpler. Rejected: separate sections, dot strips for small evals, hiding percentages on small evals. |
| D3 | In the table, green and red mean only "significantly better / worse, and you can open it". | Using red for a low score makes a real regression harder to spot. |
| D4 | Significance is tested per score, between the baseline and each candidate. | Rejected: all pairs (too many tests), each against the previous (run configs have no natural order). |
| D5 | "No measurable change" means nothing was detectable at this size, not that nothing changed. | A partial regression on a small eval isn't shown. Accepted. |

## Header

| # | Decision | Why, and what was rejected |
|---|---|---|
| D6 | `[Baseline] compared with [Candidate 1] [Candidate 2] [+ Config]`, wrapping to more lines. | The baseline is named and explicit. Today it's just the first column. |
| D7 | Confidence is a segmented control, right-aligned: High / Medium / All. Default Medium. | An earlier version used a dropdown, which looked like another run config. |
| D8 | There is no "Low". "All" gives any change an arrow and color. | "All" is the honest name for "don't filter". |
| D9 | Confidence is a view filter saved in the URL, not a project setting. | A shared link must show what the sender saw. |
| D10 | View sits under Confidence. "Changes" by default, or one eval tag. | A tag gives one plain block: nothing hidden, no sections. |

## Chart

| # | Decision | Why, and what was rejected |
|---|---|---|
| D11 | The radar chart stays, and moves above the table. | It's how people tell the story. Rejected as replacements: forest plot, dumbbell, small multiples. |
| D12 | Eval axes are only the scores where any candidate changed significantly. | With 40+ evals a radar is unreadable, and mostly noise. |
| D13 | With 2+ candidates, a point on such an axis is drawn even if that candidate's own change isn't significant. | You'll see an occasional "82 vs 80". The table is the precise view. |
| D14 | Cost Efficiency and Speed are always axes, and never count as eval axes. | As today. |
| D15 | One or two eval axes: slope chart. None: empty state. | A radar needs at least three eval axes to have a useful shape. |
| D16 | A score that wasn't run is a gap in the line. | Today it's drawn at the center, which reads as 0%. |
| D17 | Series colors, legend position, stable axes and per-axis scaling stay as today. | Not functional changes. |
| D18 | Error ranges on the radar are out of scope. | Hard to read with several series. |
| D19 | The scatter chart stays below the table, unchanged. | Out of scope. |

## Table

| # | Decision | Why, and what was rejected |
|---|---|---|
| D20 | Section order: Improved, Mixed, Regressed, Not Run, No Measurable Change. The first three are open. Not Run and No Measurable Change are closed. | The answer first. |
| D21 | Mixed exists only with 2+ candidates: the same score improved on one and regressed on another. | |
| D22 | A row appears once. The earliest section that fits wins. | |
| D23 | Sort by priority, then by size of change. Priority is a grey column. | Priority drives the reading order without needing sections of its own. |
| D24 | One row per score. No overall score for an eval with several scores. | As today. Most evals have one score, and those rows show only the eval name. |
| D25 | The summary is a block at the top of the table with a row per status, and counts under each candidate. No icons. | The icons weren't used anywhere else, so they indexed nothing. See `comps/explored/summary_*`. |
| D26 | Every count is a count of rows (scores), not evals. | Each score is filed on its own. |

## Cells

| # | Decision | Why, and what was rejected |
|---|---|---|
| D27 | Percentage, range bar and arrow on one line. The whole cell is tinted on a significant change. This is option M in `comps/explored/cell_options.webp`. | An untinted version was too subtle. The other options are in the same image. Rejected: change-first ("+14"), a range of the change ("▲ 5–35%"), dot notation, counts. |
| D28 | No "+14" style number in the cell. | On 8 cases, "+62" looks more certain than "+14" on 120. |
| D29 | Baseline cells are white and never tinted. | Grey is for labels. |
| D30 | Only tinted cells open the drill-down. | It keeps "color means you can open it" true. |

## Drill-down

| # | Decision | Why, and what was rejected |
|---|---|---|
| D31 | The list shows the judge's stored reasoning for the candidate, not a written summary of what it did. | Kiln already stores it. Rejected: generating a summary on each click, which costs money and time. |
| D32 | A case opens in a second dialog, on top of the list, with both runs side by side. | "Why did this flip?" needs both runs in view. Rejected: linking away to the run page, which loses your place and shows one run at a time. |
| D33 | Two levels of dialog at most. The full conversation is inside the case dialog. | A third level is easy to get lost in. |
| D34 | The list opens on Train. Test cases are only shown after a red warning dialog. | Most people should never see test cases. A strong warning before the cases beats a quiet line beside them. The existing "peek" dialog's copy was long, so it's now two short lines and points to the train set. Accepted: the counts can differ from the cell's, which is always a test score. |
| D38 | The set dropdown is always there, and the empty state belongs to the chosen set. It names the set, links to sets that have results, and offers to run this one. | Rejected: skipping empty sets, hiding the dropdown when only Test was run, and leaving out the Run button. Each left people without context or a way forward. |
| D39 | An arrow sits between the two results: green up for better, red down for worse. No bold. | Easier to scan than bold text. The arrow describes one case, not a significant change. |

## Statistics and scope

| # | Decision | Why, and what was rejected |
|---|---|---|
| D35 | One paired test for every eval size: mid-p McNemar for pass/fail, exact mid-p signed-rank for five-star. High is 95%, Medium is 90%. *To be confirmed by the statistics owner.* | See "Why this test" in `functional_spec.md`. Rejected: exact McNemar (never significant at 95% with 5 cases), Fisher (weak on large evals), and a different test per size (a visible jump at the cutoff). |
| D36 | Score targets and an Under Target section are left out. | The data doesn't exist yet. |
| D37 | Eval tags are read from the eval's spec, as elsewhere in the app. | This is a UI project. No data model change. |

## Decided in the comps, where nobody had said

These were the designer's calls. They were in the reviewed comps and nobody objected, but they weren't discussed one by one.

- The bar scale is 0 to 100%. A shorter scale would cut off low scores.
- A score not run on any candidate goes to Not Run, even if the baseline ran it.
- An incomplete eval is filed as if it wasn't run.
- Hiding an eval hides all its scores. Hidden Evals sits under View, and only shows when something is hidden.
- With 2+ candidates, the slope chart is one small chart per candidate, each from the baseline.
- The tag view has no summary block. Its chart follows the same rule, over the tagged evals only.
- At All, the line under the legend reads "N did not change", since nothing is being tested.

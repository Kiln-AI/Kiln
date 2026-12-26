---
status: complete
---

# Compare Page Redesign

Redesign the Compare Run Configurations page (`/specs/[project_id]/[task_id]/compare`) so it shows what really changed between run configs, and stops presenting noise as change.

## Why

Today's page is a table and a radar chart of bare averages, with a percent difference under each number. Every difference looks like a real one.

- On an 8-case eval, one case is a 12 point swing. A change of a case or two is often just run-to-run noise.
- Large evals have the same problem in a milder form. People read ±5% on a 60 to 120 case eval as a real change when it often isn't.
- Projects have more and more evals. With 40 or more, a flat list in no particular order doesn't answer "what got better, and what got worse?"
- Today's page doesn't separate "no change" from "never run".

## What we're building

The same page, in the same place, with today's look, reorganized around one rule: **only a statistically significant change is called a change, whatever the size of the eval.** There's one exception. With **Evals: All**, or with a tag and Filter Unmeasurable off, there's no test, and any difference counts as a change.

- **Header:** pick a baseline and one or more candidates. Filter to the evals that changed, show all of them, or pick one tag.
- **Chart:** the radar chart moves to the top. Its eval axes are only the scores that changed, or every score that a candidate has when there's no test. Cost Efficiency and Speed are always on it. An empty state takes over when there's no eval axis.
- **Table:** a summary for each candidate, then sections: Improved, Mixed, Regressed, Not Run, No Measurable Change. Sorted by priority.
- **Cells:** a percentage, a range bar, and a green or red tint with an arrow only on a change.
- **Drill-down:** click a green or red cell to see the cases that flipped, then open a case to read both runs side by side.

## Principles

- **The radar chart is Kiln's storytelling device.** Toggling series in the legend, one at a time, tells a story of improvement. It stays. The table is the precise view.
- **No "big eval" and "small eval" concept in the UI.** One visual style. What matters is whether the change is significant.
- **Don't show percentages that mislead.** Percentages are fine. Color and arrows are earned.
- **In the table, a green or red tint means one thing:** this score changed for the better or the worse, and you can open it to see why. That's a significant change, unless there's no test. The summary has no tint. Its arrows count those scores, and show whether cost and latency went down or up.
- **Keep today's design wherever a change isn't functional.** The comps are wireframes, not pixel-perfect mocks.

## Who it's for

Anyone choosing between run configs: checking a new prompt before release, trying a cheaper model, or reviewing what an optimization run produced.

## Reference material in this folder

- `design_decisions.md`: every design decision, with the reason and the alternatives rejected.
- `comps/`: the wireframes. `comps/explored/` holds options that were considered. All data in them is invented.

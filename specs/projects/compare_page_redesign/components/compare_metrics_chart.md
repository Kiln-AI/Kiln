---
status: complete
---

# Component: Compare Metrics Chart

Replaces the "Metric Correlation" scatter chart at the bottom of the Compare page with a Pareto front chart. Built in Phase 8.

## Request

The owner's words:

```
Let’s update our metrics section at the bottom, to be a more classic “Pareto front” graph.
- Classic version is 2 axis where top left is idea. 
  - Y axis is “higher is better”, X axis is “lower is better”. Need to know “higher is better” or “lower is better” for each. We have this logic for the radar chart, need to reuse it.
  - Pareto front line: any that are “best Y at it’s X or lower X” appears when 2 or more define a front.
- Default version is “quality on Y, cost on X”
  - We don’t have one “quality score” yet, but let’s add some!
  - Dropdown modified
    - “Average Usage, Cost & Latency” moved to top. X now defaults to cost.
    - Evals list refactored entirely
      - “Aggregate Eval Scores” new section with aggregates
        - “Mean Eval Score” (default)
        - “Mean P0 Eval Score”, “Mean P1+ Eval Score”, “Mean P2+ Eval Score”. Only those that make sense (if no P0, don’t show that)
        - “Mean Eval Score: tag
        - Calculating these: need to normalize these 0-1 (5 star not weighted 5x more than pass-fail)
      - “Individual Eval Scores” lists all individual scores. Title is score title, subtitle is eval name (if it’s not the same string as title, which is often the case so filter exact matches).
- “Metric Correlation” -> “Compare Metrics”
```

The owner's second request, 2026-12-22. It replaces the "Aggregate Eval Scores" part of the first one:

```
Good point. It's very very rare for all evals to be backfilled on all configs. Can't just "average what we have" as it won’t be apples to apples. Can’t just “hide any that have any missing” or it becomes useless. Plus: averages were never that great of a metric. I think we need to redesign our aggregate score UI quite a bit…

- Selection of evals going into aggregate
  - Option 1: eval tags. You can tag evals with tags. 
    - This is the only one that really makes sense. User can control the selection. A subset that matters to them (more important business cases, etc).
    - “core” tag: a special case. If any evals have “core” tag, we have a “core set of evals”.
    - replace “Aggregate Eval Scores” section with “Average Eval Score, by Tag” section. 
      - 1 row per eval-tag. Title “Evals Tagged [Core]”. Subtitle: “N evals with this tag. [N are incomplete].” If 100% are incomplete, grey out the row (disabled).
  - Option 2: Single eval
    - This still works great, should keep it in dropdown, section below “Average Eval Score, by Tag”. “Individual Eval Scores” as I said earlier
  - Keep “Average Usage, Cost & Latency” as top section as I said before, above “Average Eval Score, by Tag”
  - Drop “Aggregate Eval Scores”
    - Fill rate will be too low to be useful. And metric changes when you create a new eval (should change when you move an eval into or out of “core” set)
  - Default selection for Y axis:
    - If “core” tag exists and > 2 evals are not incomplete, make that the default selection
    - Else if there’s some eval results: the single eval that is the most populated (count of run configs which have a complete eval score).
    - Else: Latency.
- Calculation of aggregates
  - Still average of all evals in the tag-set. Doesn’t matter case count, doesn’t matter priority. No weighting.
```

And the owner's clarification, the same day:

```
"Incomplete" is config+eval, not just eval. Basically: if that eval hasn't been run *on a given config*. Suggest strings that work (mine didn't). Goal isn't to bind this to top selection. Pareto front graphs are good for showing dozens, that's why it's here.

Avg cost: accept for now.
```

On the default rule, and on keeping the picked run configs' colors:

```
"> 2" sould be ">= 2". Otherside good.

Keeping color is P3. Only if we already do that today.
```

The owner's third request, 2026-12-23. "All evals" brings back the average over every eval that the second request dropped:

```
In the Pareto graph: we have a set of tags. Do we have an "All evals" option? If not add it. Same section and subtitle.

Reloading should not reset axis. Add them to url. You're supposed to be able to share links to this page.
```

On the comps, which they approved with these changes:

```
drop the repated "Avg" in "Average Cost, Latency & Tokens" section (also change that section title to this)

Otherwise this is good. 

Pareto can be stright line too, whichever is easier. 

Hovering a dot should show config like today.
```

On the fill:

```
Straight could still have fill. It its proper Pareto line nothing under it is beaten. P2 to fill. But it would work.
```

## Chart

- Title: "Compare Metrics". It plots every run config of the task that has a value on both axes, one point each, and has to work with dozens of them. A line under the chart counts the others: "12 of 40 run configs aren't shown because they haven't run all 13 evals tagged core." For All Evals: "35 of 40 run configs aren't shown because they haven't run all 42 evals." For an individual score: "3 of 40 run configs aren't shown because they haven't run "Follows refund policy"." When some have no value on the other axis, such as no cost data: "14 of 40 run configs aren't shown because they don't have both metrics." Run configs whose scores failed to load get a line of their own, with Retry.
- The run configs picked at the top of the page have no effect on this chart, and aren't marked on it. Today's charts don't share colors either: each colors its run configs in its own order.
- **Top left is always the best corner.** Each metric is "higher is better" or "lower is better": eval scores follow their own direction, and cost, latency and tokens are lower is better, by the radar chart's logic. Y puts better at the top and X puts better on the left, so an axis runs backwards when its metric's direction calls for it. Each axis title says which way is better, such as "Avg Cost (lower is better)".
- **Pareto front**: the points that no other point beats, meaning none is at least as good on both axes and better on one. A line joins them when there are two or more. Points on the front stand out from the others.
- Two points with the same values are both on the front.
- An informational score has no better or worse. With one on either axis there is no front and no direction text, and the axis runs the normal way.

## Axis dropdowns

Both use fancy select, with the same list in this order:

1. **Average Cost, Latency & Tokens**: Cost, Latency, Input Tokens, Output Tokens, Total Tokens. The rows don't repeat "Avg". The axis titles keep it ("Avg Cost"), because the section title isn't there to say it.
2. **Average Eval Score, by Tag**: "All Evals" first, then one row per eval tag, in the order of the page's Evals filter. All Evals is there when no eval has a tag. The section is only left out when the task has no evals.
   - Title: "All Evals", or "Evals Tagged core" with the tag as the user typed it.
   - Subtitle, with a line break after the first sentence because the list is too narrow for both:

     | Case | Text |
     |---|---|
     | Some run configs have run them all | "13 evals with this tag. 28 of 40 run configs have run them all." |
     | Every run config has | "4 evals with this tag. All 40 run configs have run them." |
     | None has | "9 evals with this tag. No run config has run them all." The row is disabled. |

     For All Evals the first sentence is "42 evals in this task."
3. **Individual Eval Scores**: one per score. The title is the score's name, and the subtitle is the eval's name. A score that's named after its eval is one line with the eval's full name. A score's name is cut at 32 characters, so the first 32 of the eval's name count as the same name.

The Evals filter doesn't change this chart.

A hidden eval isn't listed under Individual Eval Scores, but it still counts in the averages of All Evals and its tags. Only a change to the tag's evals may change what the tag means.

### Default axes

They're chosen once the scores have finished loading. X is Cost. Y is the first of these that applies:

1. The `core` tag, when at least two run configs have fully run its evals.
2. The individual score that the most run configs have a complete result for. The first in the list wins a tie.
3. Latency, when there are no eval results.

All Evals is never a default: few run configs have run every eval.

### Axes in the URL

`x_axis` and `y_axis` keep the axes in a reload and in a shared link. They're left out until one of them is picked. Then both are there, because the other one's default can change as evals are run and tagged. An axis with no metric in the link, or with one that no longer exists, opens on its default.

## Average by tag

All Evals follows the same rules, with every eval of the task.

- The plain average of every eval with the tag. Case counts and priorities don't matter, and nothing is weighted.
- **Incomplete is about one run config and one eval**: the run config has no complete result for that eval, so a partly run eval counts as incomplete.
- A run config with any incomplete eval in the tag has no average, and no point. All points therefore average exactly the same evals.
- Each score is put on a 0 to 1 scale first. Pass/fail and pass/fail/critical: the pass rate. Five star: (mean - 1) / 4. A lower-is-better score is turned round, so 1 is always best.
- Each eval counts once: an eval with several scores counts as the average of its scores. Informational scores are left out.
- Shown as a percentage.

## Average cost, latency and tokens

The same numbers as in the table: each is averaged over whichever evals the run config ran. Two run configs that ran different evals aren't compared on equal terms, which the owner accepts for now.

## Look

The owner approved the comps on 2026-12-22. They use invented data:

- `../comps/24_metrics_default.webp`: the default with a `core` tag.
- `../comps/25_metrics_axis_list.webp`: the list for an axis.
- `../comps/26_metrics_no_core_tag.webp`: the default without a `core` tag.

- The front is a line through all the points on it, stepped or straight, whichever is easier to build. Every other point is under it and beaten, either way: an unbeaten point is on the front, so the line goes through it.
- A light grey fill under the line. This is a P2: leave it out if it costs much.
- Front points are larger, with dark names. Beaten points are small and grey. Names sit on the points, so there is no side legend.
- With a tag, the axis title is "Avg Score, Evals Tagged core". "Evals Tagged core (higher is better)" would read as a count of evals. With All Evals it's "Avg Score, All Evals".
- Names of front points go up and to the left of the point, where no other point can be. When that place is taken, they go to another one next to the point. Other names go to its right.
- No name covers a point, the line or another name. Two names on the same line are at least 12px apart, so they don't read as one.
- A front name is nearer to its own point than to any other front point. Beaten points don't count for this, because their names are small and grey.
- A front name shows if it can. Front names are placed first, so a grey name never takes their room. One with no room for the whole name is cut shorter, with "…". It's only left out when that has no room either, which happens where front points are close together. Grey names are left out sooner. Hovering shows any name in full.
- An axis title that's longer than its axis is cut with "…".
- The score axis fits the data, and doesn't start at 0.
- It fits a narrow window. Today the page scrolls sideways at 480px and below, with this chart's controls running off the edge.
- "Best", with an arrow, sits outside the top left corner of the plot.
- A backwards axis has a note under its title: "Reversed axis: highest scores on the left".
- A single point on the front has no line, and says "Best on both" under its name.
- Hovering a point fades the others and shows the run config as today's chart does: model, prompt, input transform and both values, or the tool name for an MCP run config. The run config's name goes on top, because the side legend that showed it is gone. With more than 3 run configs at one place it only names them, and with more than 10 it counts the rest. This keeps the values, which come last, inside the window unless the names are very long.
- Outside the dropdown list, an individual score has its eval's name, as in the table. When the eval has several scores, the score's name follows: "Resolves the customer's issue: Right answer".
- The front compares plain values, not significant differences. The info tooltip next to "Pareto front" says so.

## Also in this phase

Two small things in the page around this chart, found in review:

- `retry_comparison` and the fallback that loads specs call several endpoints from `+page.svelte`. Move them to a `.ts` file, as the repo's conventions ask.
- When the comparison fails to load, the plain rows show P1 for older evals that keep their priority on the spec. Use the spec's priority there, as the server does.

---
status: complete
---

# Functional Spec: Compare Page Redesign

Behavior of the redesigned Compare Run Configurations page. Layout and visuals are in `ui_design.md`. Reasons are in `design_decisions.md` (D1 to D42).

## Terms

- **Baseline**: the one run config that everything is compared with.
- **Candidate**: a run config compared with the baseline. One or more.
- **Row**: one output score of one eval. Most evals have one score, so most evals are one row.
- **Changed**: a candidate's score differs from the baseline's by enough to pass the significance test. When the filter turns the test off, any difference is a change. It's "up" (better) or "down" (worse), following the score's direction.
- **Ran**: the eval has a complete result for that run config. An incomplete eval hasn't "ran".

## Scope

In scope: the header, chart, table, cells, drill-down, the Compare Metrics chart (`components/compare_metrics_chart.md`), and the API work they need.

Out of scope:
- The per-eval page (`.../compare_run_configs`).
- Error ranges on the radar.
- Score targets, and a section for scores under target.
- Data model changes.
- Changing how evals are run or scored.
- Choosing how many cases an eval should have.

## Header

### Run configs

- A baseline selector, then one selector per candidate, then **+ Config**.
- The page opens with a baseline and one candidate slot. The baseline auto-selects the task's default run config, as the first column does today.
- **+ Config** adds an empty candidate slot with its list already open. The maximum is 10 run configs in total, as today. At the maximum the button is hidden.
- Each candidate has a remove (✕) control. The baseline can be changed but not removed. Removing the last candidate leaves one empty slot.
- A run config already in the comparison is shown as "in use" in the other lists and can't be picked twice.
- "New Run Configuration" stays in the list and fills the slot it was opened from.

### Filter

The right side of the header, titled "Filter". It has one select, **Evals**, and a second one while a tag is picked. Changing either updates the chart, summary, sections and cells without a request.

**Evals**, in two groups:

- Measurable Change
  - **Changed** (default): "Filter to evals showing statistically significant changes". Only changes that pass the test count.
  - **All**: "Shows all evals, even if changes are not statistically significant". There's no test. Any difference counts as a change, and only an identical score doesn't.
- Eval Tags: each tag, with its number of evals. A task with no tags doesn't have this group.

**Filter Unmeasurable** shows only while a tag is picked, because Changed and All each say which of the two applies:

- **On** (default): "Filter to only evals with statistically significant changes". The page is as in Changed.
- **Off**: "No filter for statistical significance". The page is as in All.

What a tag does:

- It only narrows which evals are in the view. The chart, summary and sections are the same as without one, over the evals that have the tag.
- Picking a tag from Changed or All starts with Filter Unmeasurable on. Going from one tag to another keeps the setting.
- An eval's tags are the tags of its spec. An eval with no spec has none, and shows only in Changed and All.

There's one significance level, 90%. The UI doesn't name it, and never says "confidence". An info icon next to the title says: "We suggest filtering to only evals with statistically significant changes." Then: "Uses the mid-p McNemar test for pass/fail scores and the mid-p signed-rank test for five-star scores. A change is significant when p < 0.1."

### Hidden evals

- ✕ on a row hides that eval, with all its scores, from the chart, the table and every count.
- A Hidden Evals button appears when something is hidden, with the same show-one and show-all menu as today.
- Keyboard focus moves to the next row's ✕, or to the previous one after the last row.

### URL

All page state is in the URL, so a link shows what the sender saw.

| Parameter | Status | Meaning |
|---|---|---|
| `models` | As today | Comma-separated run config ids. The first is the baseline. |
| `columns` | As today | Number of slots |
| `hidden_evals` | As today | Comma-separated eval ids |
| `from` | As today | Breadcrumb source |
| `confidence` | New | `all` when there's no significance test. Left out otherwise. |
| `view_tag` | New | The eval tag. Left out for Changed and All. |
| `x_axis`, `y_axis` | New | The metrics on the Compare Metrics chart: `usage:<field>`, `all_evals`, `tag:<tag>` or `score:<eval id>:<score key>`. Left out until one is picked, then both are there. |
| `x_scale`, `y_scale` | New | The scales of those axes: `x_scale=linear` when X has no log scale, `y_scale=log` when Y has one. Left out otherwise. |

- Existing links keep working, and their first column becomes the baseline.
- Every link opens on a state that the filter can show. Any other `confidence` value, including the `high` of earlier links, falls back to the significance test. A tag that no eval has falls back to Changed, or to All with `confidence=all`. An axis falls back to its default when its metric is missing or no longer exists.

## Loading

One loading indicator, "Loading Eval Data", stands for the whole area under the header. The chart, the table and its cells have none of their own. Compare Metrics has one, because it's the only part that needs the evals' specs: the rest doesn't wait for them.

- **First load**: the header shows from the start, and can be used once the task has loaded. Nothing else shows until all of it is ready.
- **Another baseline or candidate**: the old results stay, faded, with the indicator over them. They can't be used until the new ones are in. The indicator stays in view while the page scrolls. The table's Retry does the same. The one in Compare Metrics only loads what that chart needs, and leaves the rest of the page as it is.
- **No indicator** when nothing new is needed: removing a candidate, adding an empty slot, or a filter.
- **After a run** the new scores replace the old ones in place, with no indicator.
- A load that ends within a moment shows no indicator, so the page doesn't flicker.

## What Counts as a Change

- The test runs per row, per candidate, against the baseline, on the cases both have results for.
- Direction follows the score: for a lower-is-better score, a lower number is "up" (better).
- **Informational** scores have no better or worse. They're never tinted, never count as changed, and are filed under No Measurable Change (or Not Run).
- A row can only be tested when both the baseline and the candidate ran it. If the baseline didn't run it, nothing on that row is tinted.
- **Pass/fail and pass/fail/critical**: mid-p McNemar, two-sided. It looks only at the cases that flipped, and asks how lopsided the flips are.
- **Five star**: the Wilcoxon signed-rank test, with the same mid-p correction as pass/fail. See "Five-star scores" below.

### Why this test

The same test has to work on a 5-case eval and a 120-case one, because the UI has no notion of size (D2). Both configs run the same cases, so a paired test is the natural fit. The exact form Kiln uses today is too strict on small evals: with 5 cases, even 5 of 5 fixed gives p = 0.0625, so it can never pass at 95%. The mid-p form is a standard correction for that.

Fewest one-way flips (all better or all worse) needed to count as a change, at any eval size:

| | 90%, as on the page | 95% |
|---|---|---|
| Exact McNemar (today) | 5 | 6 |
| **Mid-p McNemar** | **4** | **5** |

How often each test calls a change at 90%, by calculation:

| Situation | Exact McNemar | **Mid-p McNemar** | Fisher (unpaired) |
|---|---|---|---|
| 5 cases, real fix, 10% to 90% | 35% | **74%** | 74% |
| 8 cases, real fix, 10% to 90% | 90% | **96%** | 94% |
| 60 cases, about 57% to 70%, most cases stable | 69% | **78%** | 28% |
| 5 cases, nothing changed (false alarm) | 0.2% or less | **2% or less** | 2% or less |
| 8 cases, nothing changed (false alarm) | 2% or less | **6% or less** | 3% or less |
| 60 cases, nothing changed (false alarm) | 7% or less | **10% or less** | 8% or less |

So on small evals it's about as good as Fisher, and on large ones it's far better. The cost is false alarms on large evals, close to the 10% that this level allows. With many large evals, expect a few. A 95% level would halve that, and miss more real changes.

### Five-star scores

Kiln's current rating test uses a normal approximation, and switches to a bootstrap when fewer than 5 cases changed. The two halves don't agree. On 8 cases, 4 ratings going up is significant at 95%, but 5 going up isn't. The bootstrap also calls a change from as few as 3.

The page uses the exact signed-rank distribution with the same mid-p correction as pass/fail when 25 or fewer cases changed. Above that it uses a normal approximation of the same mid-p value, corrected for ties. One-way changes then need the same counts as pass/fail: 4 at 90%, 5 at 95%. If the ranks and the average point in different directions, the row doesn't pass the test.

### Existing callers

Existing callers of the paired comparison API keep today's tests at 95%. The page can call a change that they don't.

## Filing a Row into a Section

First match wins. "Candidates" means the ones selected now.

1. **Mixed**: up on at least one candidate, and down on at least one other.
2. **Improved**: up on at least one candidate.
3. **Regressed**: down on at least one candidate.
4. **Not Run**: no candidate ran it.
5. **No Measurable Change**: everything else.

This is the filing order. The display order is Improved, Mixed, Regressed, Not Run, No Measurable Change.

A row that a candidate ran but the baseline didn't goes to No Measurable Change. So does a row that fails on every config.

### Sorting

Within a section: priority (P0 first), then size of change (the largest difference from the baseline across candidates, largest first), then eval name. Differences are compared as a share of the score's range, so pass rates and star ratings sort together.

### Open and closed

| Section | At load |
|---|---|
| Summary, Improved, Mixed, Regressed | Open |
| Not Run, No Measurable Change | Closed |
| Cost, Latency & Token Usage | Closed |

- Empty sections aren't shown. Mixed never shows with one candidate.
- Open and closed state isn't saved in the URL. It's kept while the page is open, including when the filter changes.

## Summary

How each candidate did against the baseline. The baseline column shows "–". The rows, in order:

| Row | Under each candidate |
|---|---|
| Improved Evals | A count, with a green up arrow |
| Regressed Evals | A count, with a red down arrow |
| Not Run Evals | A count |
| No Measurable Change Evals | A count |
| Avg Cost | The percent difference, such as "-64%". A green down arrow for less, a red up arrow for more. |
| Avg Latency | The same as cost |

- Counts are per candidate: the row's result on **that** candidate, not on any. So each column adds up to the number of visible rows, and the Improved and Regressed counts match the tinted cells under them.
- There's no Mixed row. One candidate's result can't be mixed, so a row in the Mixed section counts as what it is for each candidate.
- A section title can differ from a candidate's count, because a row is in Improved when any candidate improved.
- A row that's 0 for every candidate is hidden. Next to a candidate with more, a 0 stays, in grey and with no arrow.
- With a tag, the counts cover the tag's evals. Avg Cost and Avg Latency still cover all evals, because the server has no usage per eval.
- Avg Cost and Avg Latency show the percentages of Cost, Latency & Token Usage, not the values. No difference is "even", with no arrow. A missing value is "–". The row is hidden when no candidate has a percentage.

## Chart

A radar chart. Each eval axis is one row. Cost Efficiency and Speed are always axes too, as today.

- **Eval axes in Changed, or with a tag and Filter Unmeasurable on**: every row where any candidate changed.
- **Eval axes in All, or with a tag and Filter Unmeasurable off**: every row that any candidate ran, also when nothing changed. Rows in Not Run aren't on it.
- Rows are also filtered by the tag and by hidden evals.
- One eval axis is enough for a chart. With none, there's an empty state, because cost and speed alone don't say which is better:
  - Some rows ran, but none changed: "No measurable change." Then the control that shows them: "Select "Evals: All" to see scores without a statistically significant change." With a tag, it says "Filter Unmeasurable: Off".
  - No candidate ran any of the rows: "No scores to compare." and "No candidate has a complete result for the evals shown."
  - Every eval is hidden: "All evals are hidden.", or "All evals with this tag are hidden." Then: "Select "Hidden Evals" to show them again."
- A row that didn't run on a config is a gap in that series, never zero. So is a missing cost or latency.
- Toggling a legend item hides or shows that series. Axes and scales don't move.
- Under the legend: "N did not change in a statistically significant manner". N counts visible rows in No Measurable Change. The line is hidden when N is 0. With no test it's never shown, because those rows are on the chart.

## Cells

| State | Shows |
|---|---|
| Value | Score, range bar |
| Changed | The same, tinted green or red, with an arrow. Clickable. |
| Not run | "Not run" and a Run button |
| Incomplete | "Eval Incomplete" and a Run Eval button, as today |
| Error | As today |

### Score format

| Type | Score | Bar scale |
|---|---|---|
| Pass/fail | Pass rate, "79%" | 0 to 100% |
| Pass/fail/critical | Pass rate, "79%" | 0 to 100% |
| Five star | Mean, "4.2" | 1 to 5 |

- Percentages are whole numbers. A score that would round up to 100% but is below it shows 99%.
- The range bar shows the likely range of the score itself, at 95%, whatever the filter. It isn't the range of the change.

### Kept from today

- The excluded-cases warning, when some cases were skipped.
- "Select a default judge", "Add Eval Data" and "created by the eval builder" messages, in place of the Run button where they apply.
- Renaming a score from its row.
- Usage at the end of the table, now titled "Cost, Latency & Token Usage" and closed at load. Its rows are Avg Cost (USD), Avg Latency, Avg Input Tokens, Avg Output Tokens and Avg Total Tokens, with the values and the percent difference in grey. These are never tinted, since no test is run on them.

## Drill-down

Two dialogs. The second opens on top of the first, and closing it returns to the first with your place kept.

### 1. The cases that changed

Clicking a changed cell opens a list for that row and candidate, against the baseline.

- **Title**: the eval name, plus the score name when the eval has several.
- **Line under it**: the result that was clicked, such as "Improved on the test set, from 1 of 8 to 6 of 8". It stays the same whichever set is shown.
- **Set**: a dropdown with Train, Val and Test. See "Which set is shown".
- **Counts**: next to the dropdown, "v12 passed 2 of 12. v13 passed 7 of 12." for the set shown. Left out for Test, where the line above already says it.
- **Cases now pass**, then **cases now fail**. For a regression, the failing list comes first.
- **Each case**: its input (the first user message for a conversation), both results with an arrow between them, and the judge's reasoning for the candidate, cut to two lines. The arrow is green and up when the case got better, red and down when it got worse.
- When no case has judge reasoning, as with code or exact-match evals, the last column is the candidate's output instead.
- **Footer**: "N cases had the same result on both."
- **Five-star scores**: the lists are "scored higher" and "scored lower", biggest difference first, with the scores in place of Pass and Fail.
- Only cases that both configs ran are listed. If some were left out, the footer says how many.

#### Choosing the set

Every score on the page is a test-set score, but the modal steers people to train cases. So its counts can differ from the cell's, and can even point the other way. That's accepted.

- The Set dropdown is always shown, with Train, Val and Test. Train is the default.
- Each set shows what it holds: "7 changed", "No changes", "Not run", "Nothing to compare" or "No cases", or "Running" or "Paused" while it has a run. Every set can be picked and none looks disabled, because picking one that hasn't been run is how you get to its Run button.
- Once someone picks a set, later drill-downs open on it until the page is reloaded.
- A set has "been run" when both configs have a score on at least one of the same cases, or when every case ran on both. In the second case there can be nothing to compare, because each case was skipped on one or both.

**The chosen set hasn't been run.** An empty state under the dropdown, with up to three buttons stacked:

- Title: The "train" set has not been run. The name follows the set.
- Under it, which configs have no results, and the number of cases: "v12 and v13 have no results on its 12 cases."
- **Show Val Cases - 4** and **Show Test Cases - 7**: one button for each other set with changed cases. N is the number of changed cases. No button when N is 0.
- **Run Train Cases**: runs the chosen set for whichever of the two configs isn't complete on it. It opens today's Run Eval confirmation first, with its credits warning.

**Running.** The empty state shows progress, "9 of 24 cases done. You can close this and come back." All three buttons disappear once the run is confirmed; the Set dropdown still switches sets. When the run ends, the list loads by itself. If cases failed, "3 cases failed to run." shows above the list with a Run Again button.

**Paused.** The same box, titled: The "train" set is paused. Its one button is Resume.

**The run left no results.** The box for a set that hasn't been run, with these differences:

- Title: The "train" set could not be run.
- Under it, one reason in red: why the run stopped, or else the error of the first case that failed. If there is neither: "All 12 cases failed on v12 and v13."
- The run button is **Run Again**.

**The run didn't start.** If the server refuses a run, the set still "has not been run", and the button is still Run Train Cases. The reason shows above the buttons: "Could not run v12 and v13." and the server's message. It goes away for a config that has run on the set since, even if some cases failed.

**The eval has no such set, or it's empty.** The title is: This eval has no "train" cases. The Show Val and Show Test buttons appear as they do when a set hasn't been run. There's no Run button.

**Run, but nothing changed.** Title: No cases changed on the "train" set. Under it: "12 cases had the same result on both." The Show Val and Show Test buttons appear here too.

**Run, but nothing to compare.** Title: The "train" set has no cases to compare. Under it: "All 12 cases were run, but none was scored for both v12 and v13." The Show Val and Show Test buttons appear as they do when a set hasn't been run. There's no Run button.

#### The test-set warning

Test cases are only shown after a warning dialog. It replaces the "Are you sure you want to peek?" dialog on the eval results page, with shorter copy:

- Title: Are you sure you want to view the test set?
- Body: It's best practice to withhold the test set (never look at it). Looking at it can taint future iteration.
- Second line: We suggest viewing the train set instead.
- Buttons: Cancel, then Look Anyways in red.

The eval results page uses the same dialog without the second line, since it has no set to switch to. There:

- No test case or score is on the page until Look Anyways. The run config and the judge are.
- **Cancel**, ✕, Escape and a click outside go back a page, as Go Back does today. If there's no page to go back to, the table says "The test cases are hidden", with a Show Test Cases button that opens the warning again.
- A link to one case's conversation or reasoning opens it after Look Anyways.

On Compare, it opens however you get to them: from the dropdown, from Show Test Cases, or from a remembered choice.

- **Look Anyways** shows the cases. It isn't asked again until the page is reloaded.
- **Cancel**, ✕, Escape and a click outside return to the set you were on.
- Nothing from the test cases is loaded or drawn before Look Anyways. The number of changed cases is fine to show.
- There's no second warning on the list itself.

### 2. One case, side by side

Clicking a case opens it with the baseline on the left and the candidate on the right.

- **Title**: the case's input, cut to one line, with all of it on hover. Under it: the eval name, the set and "Case 1 of 7".
- **Each side**: the result, the judge's full reasoning, then the full conversation with its tool calls, as Kiln shows traces today.
- A side with no judge reasoning leaves that block out. A run with no saved conversation shows its input and output. If the run was deleted, that side says "Trace unavailable", with today's wording.
- **Previous and Next** step through the list in the order shown, across both groups. They're disabled at the ends. They stay in the same place from case to case, and in view while the case scrolls. So do the title, "Case 1 of 7" and ✕.

### Loading and errors

Each dialog loads when opened, with a spinner. Conversations load only for the case being viewed. An error shows inside the dialog, with a Retry button, and the page stays usable. It says what couldn't be loaded first, "Could not load the cases." or "Could not load this conversation.", then the server's message.

## Running an eval from a cell

Same run flow as today. When it finishes, the scores and comparisons for that run config reload, and the row can move to another section. If the baseline was run, every comparison reloads.

## Edge Cases

| Case | Behavior |
|---|---|
| No run config selected | Today's "Select run configurations to compare" message. No chart. |
| Baseline only | The table shows the baseline's scores in one plain block. No summary, sections or chart. A hint asks for a candidate. |
| Candidates only | Same plain block. A hint asks for a baseline. |
| No evals on the task | Cost, Latency & Token Usage only |
| Eval with no default judge | Filed under Not Run, with today's message |
| All evals hidden | The Hidden Evals button is the way back. The chart says that they're hidden. |
| Archived evals | Left out, as today |
| Comparison request fails | Scores still show, with no tint. An error with Retry replaces the summary and sections. Never show "no measurable change" when the test didn't run. A picked tag still filters the rows. |
| Two run configs with the same name | Kept apart by id everywhere, including chart series |

## Constraints

- With 100 evals and 10 run configs, changing the filter feels instant. It must not send one request per eval.
- The statistics run on the server, in Kiln's shared statistics code. The browser never computes significance.
- Color is never the only signal. Changed cells also have an arrow, and screen readers get "significantly better" or "significantly worse", or only "better" or "worse" when there's no test. In the summary, they get "better" or "worse" after a cost or latency, where a down arrow is good.

## Open Questions

None. The statistics owner's review is done (2026-12-22). It led to one change: the page offers a single significance level, 90% (p < 0.10), so nobody can switch levels until a result looks significant. The tests stay as described in "What Counts as a Change".

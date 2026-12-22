---
status: complete
---

# Functional Spec: Compare Page Redesign

Behavior of the redesigned Compare Run Configurations page. Layout and visuals are in `ui_design.md`. Reasons are in `design_decisions.md` (D1 to D39). One item still needs a sign-off: see "Open Questions".

## Terms

- **Baseline**: the one run config that everything is compared with.
- **Candidate**: a run config compared with the baseline. One or more.
- **Row**: one output score of one eval. Most evals have one score, so most evals are one row.
- **Changed**: a candidate's score differs from the baseline's by enough to pass the test at the chosen confidence. It's "up" (better) or "down" (worse), following the score's direction.
- **Ran**: the eval has a complete result for that run config. An incomplete eval hasn't "ran".

## Scope

In scope: the header, chart, table, cells, drill-down, and the API work they need.

Out of scope:
- The scatter chart. It stays below the table, unchanged.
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

### Confidence

- High, Medium (default), All.
- High requires 95% confidence, Medium 90%.
- All applies no test. Any difference counts as a change, and only an identical score doesn't.
- Changing it updates the chart, sections, counts and cells without a page reload.

### View

- **Changes** (default): summary and sections.
- **An eval tag**: one block of every row whose eval has that tag. No sections, no summary, nothing collapsed. Cells look the same. The list shows each tag with its number of evals.
- An eval's tags are the tags of its spec. An eval with no spec has none, and shows only in Changes.
- With no tags on any eval, the View list holds only Changes.

### Hidden evals

- ✕ on a row hides that eval, with all its scores, from the chart, the table and every count.
- A Hidden Evals button appears when something is hidden, with the same show-one and show-all menu as today.

### URL

All page state is in the URL, so a link shows what the sender saw.

| Parameter | Status | Meaning |
|---|---|---|
| `models` | As today | Comma-separated run config ids. The first is the baseline. |
| `columns` | As today | Number of slots |
| `hidden_evals` | As today | Comma-separated eval ids |
| `from` | As today | Breadcrumb source |
| `confidence` | New | `high` or `all`. Left out for Medium. |
| `view_tag` | New | The eval tag. Left out for Changes. |

- Existing links keep working, and their first column becomes the baseline.
- An unknown `confidence` value falls back to Medium. A tag that no eval has falls back to Changes.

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

| | Medium (90%) | High (95%) |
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

So on small evals it's about as good as Fisher, and on large ones it's far better. The cost is false alarms on large evals, close to the 10% that Medium allows. With many large evals, expect a few. High halves that.

### Five-star scores

Kiln's current rating test uses a normal approximation, and switches to a bootstrap when fewer than 5 cases changed. The two halves don't agree. On 8 cases, 4 ratings going up is significant at 95%, but 5 going up isn't. The bootstrap also calls a change from as few as 3.

The page uses the exact signed-rank distribution with the same mid-p correction as pass/fail when 25 or fewer cases changed. Above that it uses a normal approximation of the same mid-p value, corrected for ties. One-way changes then need the same counts as pass/fail: 4 at Medium, 5 at High. If the ranks and the average point in different directions, the row doesn't count as a change at High or Medium.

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

Within a section: priority (P0 first), then size of change (the largest difference from the baseline across candidates, largest first), then eval name. The tag view sorts the same way. Differences are compared as a share of the score's range, so pass rates and star ratings sort together.

### Open and closed

| Section | At load |
|---|---|
| Summary, Improved, Mixed, Regressed, Average Usage & Cost | Open |
| Not Run, No Measurable Change | Closed |

- Empty sections aren't shown. Mixed never shows with one candidate.
- Open and closed state isn't saved in the URL. It's kept while the page is open, including when confidence changes.

## Summary

One row per status, with a count under each candidate. The baseline column shows "–".

- Counts are per candidate: the row's change on **that** candidate, not on any.
- A row in the Mixed section counts as Mixed for every candidate, with a breakdown such as "2 better, 1 worse". Among those rows, a candidate with no change adds to the Mixed total but to neither side.
- Other rows are counted by the first of these that fits: improved, regressed, not run, no measurable change.
- So each column adds up to the total number of visible rows. A section title can differ from a candidate's count, because a row is in Improved when any candidate improved.
- The Mixed row is hidden with one candidate.

## Chart

- **Eval axes**: every row where any candidate changed. Rows are filtered by hidden evals and by View.
- **Three or more eval axes**: radar chart, plus Cost Efficiency and Speed as axes, as today.
- **One or two**: slope chart. Baseline left, candidate right, one line per row, one panel per candidate. Cost Efficiency and Speed aren't drawn.
- **None**: an empty state. At High or Medium: "No measurable change at Medium confidence." and "Select All to see less significant changes." At All: "No change." and no second line.
- A row that didn't run on a config is a gap in that series, never zero.
- Toggling a legend item hides or shows that series. Axes and scales don't move.
- Under the legend: "N did not change in a statistically significant manner", or "N did not change" at All. N counts visible rows in No Measurable Change. The line is hidden when N is 0.

## Cells

| State | Shows |
|---|---|
| Value | Score, range bar |
| Changed | The same, tinted green or red, with an arrow. Clickable. |
| Not run | "Not run" and a Run button |
| Incomplete | "Eval Incomplete" and a Run Eval button, as today |
| Loading, error | As today |

### Score format

| Type | Score | Bar scale |
|---|---|---|
| Pass/fail | Pass rate, "79%" | 0 to 100% |
| Pass/fail/critical | Pass rate, "79%" | 0 to 100% |
| Five star | Mean, "4.2" | 1 to 5 |

- Percentages are whole numbers. A score that would round up to 100% but is below it shows 99%.
- The range bar shows the likely range of the score itself, at 95%, whatever the Confidence setting. It isn't the range of the change.

### Kept from today

- The excluded-cases warning, when some cases were skipped.
- "Select a default judge", "Add Eval Data" and "created by the eval builder" messages, in place of the Run button where they apply.
- Renaming a score from its row.
- Average Usage & Cost at the end of the table: input, output and total tokens, cost and latency, with the percent difference in grey. These are never tinted, since no test is run on them.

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
| No evals on the task | Average Usage & Cost only, as today |
| Eval with no default judge | Filed under Not Run, with today's message |
| All evals hidden | The Hidden Evals button is the way back. The chart shows its empty state. |
| Archived evals | Left out, as today |
| Comparison request fails | Scores still show, with no tint. An error with Retry replaces the summary and sections. Never show "no measurable change" when the test didn't run. |
| Two run configs with the same name | Kept apart by id everywhere, including chart series |

## Constraints

- With 100 evals and 10 run configs, changing confidence feels instant. It must not send one request per eval.
- The statistics run on the server, in Kiln's shared statistics code. The browser never computes significance.
- Color is never the only signal. Changed cells also have an arrow, and screen readers get "significantly better" or "significantly worse".

## Open Questions

1. **The tests and thresholds** need a sign-off from the statistics owner: mid-p McNemar for pass/fail, mid-p signed-rank for five-star (exact up to 25 changed cases, a tie-corrected normal approximation above), High = 95%, Medium = 90%. The design doesn't depend on the answer. A different test or threshold is a server-side change.

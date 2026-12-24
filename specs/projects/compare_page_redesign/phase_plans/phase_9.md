---
status: complete
---

# Phase 9: Playwright Tests

## Overview

End-to-end tests for the flows that Phases 4 to 8 built: the Compare page, its Compare Metrics chart, the changed-cases list and case view, and the test-set warning on both pages. The math, wording and edge cases are in the unit tests, so these only cover that the parts work together in a browser with the real server.

## Steps

1. `app/web_ui/tests/e2e/eval_results_data.ts`: `seedEvalResults(apiRequest, project, task)`. One task with invented names:
   - Four run configs: "Baseline agent", "Fast agent", "Careful agent", and "Draft agent", which has run only one eval.
   - Three evals with a judge: one that Fast agent improves, one that it regresses, and one that doesn't change measurably. The first two are tagged `core`.
   - Test cases shared by the evals, and train cases for the first one.
   - Everything goes through the API except the eval runs. No endpoint saves one without running a model, so they're written as files in the judge's folder.

2. `fixtures.ts`: a `seededEvalResults` fixture on top of `seededProjectWithTask`.

3. `compare_page.spec.ts` and `eval_results_page.spec.ts`: the tests below.

4. Try the Compare test marked `test.fixme` in `act_navigation_bugs.spec.ts` (KIL-516). Turn it on only if it passes.

## Tests

`compare_page.spec.ts`

- Opens with the scores in Improved, Regressed and No Measurable Change, and a summary.
- Another candidate changes the results, and is still there after a reload.
- The Evals filter narrows the page to a tag, and is still set after a reload.
- A failed comparison shows the plain scores, and Retry brings the changes back.
- Compare Metrics opens on the `core` average by cost, and follows the metrics picked for its axes.
- Compare Metrics stays the same when other run configs are picked at the top.
- A changed score opens its cases, a case shows both outputs, and closing it goes back to the list.
- Cancel on the test-set warning stays on the train cases.
- Look Anyways shows the test cases, and the warning doesn't come back for the next score.

`eval_results_page.spec.ts`

- Cancel on the test-set warning goes back to the page before.
- Look Anyways shows the test cases, which aren't on the page before.

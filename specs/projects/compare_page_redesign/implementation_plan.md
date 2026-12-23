---
status: complete
---

# Implementation Plan: Compare Page Redesign

Details are in `functional_spec.md`, `ui_design.md` and `architecture.md`. The current page keeps working until Phase 4 replaces it.

## Phases

- [x] Phase 1: Statistics. The two mid-p tests in `statistics_lib.py`, and `eval_measure/change.py` with score levels and changes. Existing tests and callers unchanged.
- [x] Phase 2: Comparison endpoint. Compare run configs across all evals, with access rules, annotations, generated client and API docs.
- [x] Phase 3: Drill-down endpoints. Changed-case counts per set, changed cases, and one eval run, with the same access work.
- [x] Phase 4: Page and table. Page logic, URL state, loading, header controls, summary, sections, cells, usage and cost.
- [x] Phase 5: Charts. Radar with gaps, slope chart, and the empty chart state.
- [x] Phase 6: Drill-down. Changed-cases dialog, case dialog, test-set warning (shared with the eval results page), and running a set.
- [x] **Phase 7: Faster eval scores (backlog B1).** Load the task's cases once per request, then pick out each eval's cases in memory. Closes the backlog: B1 is its only item, and it is decided.
- [x] **Phase 8: Compare Metrics chart.** The scatter chart becomes a Pareto front chart, with average eval scores by tag. See `components/compare_metrics_chart.md`.
- [ ] **Phase 9: Playwright tests.** End-to-end tests for the Compare page and its Compare Metrics chart, the changed-cases list and case view, and the test-set warning on both pages.

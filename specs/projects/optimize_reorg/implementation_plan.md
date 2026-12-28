---
status: complete
---

# Implementation Plan: Optimize Reorganization

Details are in `functional_spec.md`, `ui_design.md` and `architecture.md`. The policy at the top of `project_overview.md` applies to every phase: move and rename, and change behavior only where a [KNOWN FEATURE CHANGE] says so.

Each phase updates the tests it breaks, end-to-end tests included, and adds a line to `visual_review.md` for a real visible change that's easy to miss.

## Phases

- [x] **Phase 1: Move the pages.** New routes, the seven redirects, link builders, breadcrumbs, and every new name in the web app, the API's group name, Harness Tuner and the Kiln skill. Run Configs is today's list on its own page. Optimize keeps today's cards.
- [x] **Phase 2: Sidebar.** One list for both sidebars, the new order, folding, icons, and Synthetic Data on Dataset.
- [x] **Phase 3: Run Configs and Compare.** The chart moves, with its URL, its state without scores and the new selection limit. The banner on Evals opens Run Configs.
- [x] **Phase 4: Optimize.** The Harness Tuner section with all its states, the graphic, and Manual Tuning.
- [x] **Phase 5: The smaller pages.** Sub-Agents' Task column, Add Tools, and the Assistant.
- [x] **Phase 6: Final pass.** The three new end-to-end tests, the search for old names and paths, and a screenshot for every line of `visual_review.md`.

## Needed from the owner before the merge

- The docs page for "Docs" on Optimize, or a yes to ship with the README link and take out the `TODO`. The Debug Detector check fails while the `TODO` is there.
- Every box in `visual_review.md`.

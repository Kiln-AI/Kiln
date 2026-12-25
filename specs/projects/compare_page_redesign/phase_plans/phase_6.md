---
status: complete
---

# Phase 6: Drill-down

## Overview

Clicking a changed cell lists the cases behind it, for the train, val or test set. Clicking a case opens both runs side by side. A set that hasn't been run can be run from the dialog. Test cases stay behind a warning, which the eval results page now shares.

Also fixes three things found in earlier reviews: an eval that could be started twice, focus that left the table after a run, and what a set says when it ran but has nothing to compare.

## Steps

1. `lib/utils/eval_run_trace.ts`, moved out of the `run_result` page, since the case dialog needs the same rules
   - `parse_conversation(result): Trace | null`: the conversation, if `ChatTrace` can draw it.
   - `is_trace_missing(result)` and `TRACE_MISSING_MESSAGE`.

2. `lib/components/peek_dialog.svelte`
   - Props `on_accept`, `on_cancel`, `suggest_train`, `blur_background`. Forwards `close`.
   - `run_result` uses it with Cancel going back a page. ✕ and Escape keep closing it, as today.

3. `lib/components/run_eval.svelte`
   - A second Run Eval while the first runs shows its progress instead of starting another.
   - The confirmation closes before the progress dialog opens, so focus can't return to its hidden button.
   - `close` event when the progress dialog closes.

4. Pure logic, `lib/utils/compare/`
   - `changed_cases.ts`: what a set holds (`changed`, `no_changes`, `not_run`, `nothing_to_compare`, `no_cases`), its note in the dropdown, the sentences of the dialog, and the groups of cases in the order shown.
   - `case_set_run.ts`: `case_set_run(set, jobs, launch, counts): CaseSetRun`. Finds a set's jobs by their params, and adds up their progress and errors.

5. Stores, `lib/stores/`
   - `latest_loader.ts`: `create_latest_loader<T>()`. Loading, error and data of the latest request. A newer request cancels the older one.
   - `case_set_runs.ts`: `create_case_set_runs(on_finished)`. Starts a set's jobs, keeps what the server refused, and says when a set stops running, also with the dialog closed.
   - `jobs_api.ts`: `run_eval_job(params)` and `eval_job_params(job)`.

6. Components, `lib/components/compare/`
   - `compare_cell.svelte`: a changed cell is a button that covers the cell. The table sends `show_cases` to the page.
   - `picker_menu.svelte`: the View menu's button, taken out of `compare_header.svelte`, now also used for Set. Focus returns to it after a choice.
   - `changed_cases_dialog.svelte`: header, set dropdown and every state in the architecture's table.
   - `changed_cases_table.svelte`: one group of cases.
   - `case_set_notice.svelte`: the bordered box with a title, a line and buttons or progress.
   - `case_dialog.svelte` and `case_side.svelte`: one case. The side heads stay in view, and the conversations line up.
   - `compare_table.svelte`: when a run's progress dialog closes, focus the button of the cell that opened it.

7. Shared controls, additive
   - `floating_menu.svelte`: `align_notes` lines up notes on the right. Escape closes an open menu, not the dialog around it.
   - `chat_trace.svelte`: `narrow` for wider bubbles in a narrow column.

8. `compare/+page.svelte`: the remembered set and the accepted warning as plain variables, the dialog, and a reload of the comparison and scores after a test set has run.

9. Docs: the two lines in `functional_spec.md`, the file table and running a set in `architecture.md`, and anything that still says the drill-down is to come.

## Tests

- `eval_run_trace`: a conversation, not JSON, content parts, a broken tool call, a missing trace.
- `changed_cases`: status and note for each kind of set, sentences for pass/fail and five star, singular and plural, group order for an improvement and a regression.
- `case_set_run`: matches params only, progress of both jobs, one finished before the other, an earlier run isn't counted, paused, errors only while cases are left to run.
- `latest_loader`: drops and cancels an older request, error, keeps data while reloading.
- `case_set_runs`: one request per run config, no second start, a refusal, finished once, a job found running.
- `run_eval`: a second Run Eval sends no second request.
- Compare table: only changed cells are buttons, their labels, focus returns to the cell after a run.
- Changed-cases dialog: each row of the architecture's table. Test cases aren't requested before Look Anyways. Cancel keeps the set. Running is found again after closing, one job fails, one is refused.
- Case dialog: both sides, Previous and Next at the ends, no reasoning, no conversation, a deleted run, an error on one side.
- `peek_dialog` and the `run_result` page's peek tests, with the new title.
- Page: a changed cell opens the dialog, and the chosen set is remembered.

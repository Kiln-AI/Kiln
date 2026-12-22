---
status: complete
---

# Phase 3: Drill-down Endpoints

## Overview

The three reads behind the drill-down: how many cases changed in each set, the cases that changed in one set, and one eval run with its conversation. They're for the web page only. Nothing calls them until Phase 6. Two fixes to the comparison models from the Phase 2 review are included, because Phase 4 starts using those models.

## Steps

1. Comparison models, `app/desktop/studio_server/api_models/compare_models.py`
   - `ComparisonRow.score_type: TaskOutputRatingType` and `direction: ScoreDirection`. `run_config_comparison.py` fills them from the eval's output score. Update the matching lines in `architecture.md`.
   - `ComparisonCell.percent_complete`: say what counts as complete. A case that lacks one of the eval's scores doesn't, and a skipped case does.

2. `libs/server/kiln_server`
   - `eval_measure/change.py`: `case_direction(spec, baseline: float, candidate: float) -> ChangeDirection`, how one case moved. It uses the same comparison as `score_change`, so the list and the counts can't disagree. Export it.
   - `trace_text.py`: `first_user_message(raw) -> str | None`, on `parse_trace` and `message_text`.

3. Move the trace join out of `eval_api.py`, because services and `compare_api.py` can't import a router. The code doesn't change, and `eval_api.py` imports it.
   - `api_models/eval_run_models.py` (new): `EvalRunWithTrace` and `_split_judge_trace`.
   - `services/eval_run_traces.py` (new): `load_task_children_by_id`, `eval_item_input_text`, `resolve_eval_run_traces` and its two private helpers.

4. New models in `compare_models.py`: `ChangedCaseCounts` and `ChangedCase`, as in `architecture.md`.

5. `services/run_config_comparison.py`

   ```python
   @dataclass(frozen=True)
   class RunConfigPair:
       """A candidate and a baseline, on one output score of an eval, from one judge."""
       task: Task
       eval: Eval
       judge: EvalConfig
       score: ScoreSpec
       baseline_id: str
       candidate_id: str

   def changed_case_counts(pair: RunConfigPair, access: EvalAccess) -> list[ChangedCaseCounts]
   def changed_cases(pair: RunConfigPair, split: ResolvedSplit, access: EvalAccess) -> list[ChangedCase]
   ```

   - Counts: train, val, test, in that order. A set the eval doesn't have is all zeros. `n_baseline` and `n_candidate` count cases with this score, so a skipped case isn't one.
   - Cases: in dataset order, then sorted by better first and biggest difference between the two scores first.
   - The eval run id is the latest run on the same side as the average. A run is on that side when it moves the same way against the other config's average as the average does. For pass/fail that's the same as having the same result.
   - `snippet` and `input` are cut to 500 characters with `preview_text`.
   - Traces are loaded once, and only for the changed cases that need one: all of them when no case has reasoning, otherwise those whose item has no input text.

6. `compare_api.py`: three routes under `.../evals/{eval_id}/eval_config/{eval_config_id}`, all `roles(DENY_AGENT, NO_MCP, ...)`, reading in `to_thread_retrying_torn_read`.

   | Route | Eval data | Check |
   |---|---|---|
   | `/run_config/{run_config_id}/changed_cases/counts` | `NUMBERS` | `require_numbers` for each set |
   | `/run_config/{run_config_id}/changed_cases` | `ROWS` | `require_rows(split)` |
   | `/eval_run/{eval_run_id}/result` | `ITEM` | `require_item` |

   - 404 for an unknown eval, judge, run config or eval run. 422 for a `score_key` the eval doesn't have or that is informational, and for a set the eval doesn't have, as `results` does.

7. Policy and generated files: `test_route_roles.py`, policy annotations, `api_schema.d.ts`, the skill's API reference.

## Tests

`eval_measure/test_change.py`, `test_trace_text.py`

- `case_direction`: pass/fail at the threshold, a critical failure that becomes a plain failure is the same, ratings, float noise, lower is better, informational.
- `first_user_message`: plain and multi-part content, JSON text, no user message.

`test_compare_api.py`, on projects saved to disk

- Counts: one entry per set in order, for sets that changed, weren't run, are empty, or don't exist. Levels are over the paired cases. Skipped and unpaired cases. Agree with the comparison endpoint on the test set. No case content in the response.
- Cases: order, both directions, ratings and critical scores, only cases both ran, unchanged cases left out.
- Repeated runs: averaged scores, and the run id is the latest one on the average's side.
- Snippets: reasoning, then chain of thought, null for a case without either when another has it. Outputs for all when none has. Legacy inline runs, pointer runs and a deleted trace. Long text is cut.
- Input: item text, and the first user message of the trace when the item has none.
- No trace is read when every case has reasoning and an input.
- `TaskRun` sets.
- One eval run: pointer, legacy inline, and deleted trace.
- 404s and 422s.
- Row types and directions are closed sets in the OpenAPI schema.

`test_eval_access_rules.py`: every MCP role is refused on all three, with no case content in the response.

`test_eval_api.py`: imports and logger names follow the moved functions.

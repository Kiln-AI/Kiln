"""Run configs side by side on every eval of a task, from stored results."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from kiln_ai.datamodel.eval import Eval, EvalConfig, EvalRun
from kiln_ai.datamodel.eval_splits import ItemKey, ItemSource, ResolvedSplit
from kiln_ai.datamodel.spec import Spec
from kiln_ai.datamodel.task import Task
from kiln_server.access.eval_access import EvalAccess
from kiln_server.eval_measure import (
    ItemScores,
    ScoreChange,
    ScoreSpec,
    paired_values,
    score_change,
    score_level,
    score_spec,
    score_values,
    stored_rows,
)

from app.desktop.studio_server.api_models.compare_models import (
    ComparisonCell,
    ComparisonRow,
    RunConfigComparison,
)
from app.desktop.studio_server.services.eval_measurement import (
    EvalScoreTally,
    cached_split,
    specs_by_eval_id,
    summary_eval_config,
    unarchived_evals,
)


@dataclass(frozen=True)
class _StoredResult:
    """One run config's stored results on one eval's test set."""

    scores_by_item: dict[ItemKey, ItemScores]
    percent_complete: float
    n_excluded: int

    @property
    def is_complete(self) -> bool:
        return self.percent_complete == 1


def compare_run_configs(
    task: Task,
    run_config_ids: Sequence[str],
    baseline_run_config_id: str | None,
    access: EvalAccess,
) -> RunConfigComparison:
    """Compare run configs on the test set of every unarchived eval of the task.

    Has a row for each output score, including those of evals nobody has run. Without
    a baseline, no row has changes.
    """
    specs = specs_by_eval_id(task)
    split_cache: dict[tuple[ItemSource, str], ResolvedSplit] = {}
    rows: list[ComparisonRow] = []
    for eval in unarchived_evals(task, specs):
        split = cached_split(task, eval, split_cache, "test")
        if split is None:
            continue
        rows.extend(
            _eval_rows(
                eval,
                specs.get(eval.id) if eval.id else None,
                access.visible_numbers(task, split),
                run_config_ids,
                baseline_run_config_id,
            )
        )
    return RunConfigComparison(baseline_run_config_id=baseline_run_config_id, rows=rows)


def _eval_rows(
    eval: Eval,
    spec: Spec | None,
    split: ResolvedSplit,
    run_config_ids: Sequence[str],
    baseline_run_config_id: str | None,
) -> list[ComparisonRow]:
    if eval.id is None:
        raise ValueError("Stored evals must have IDs.")
    judge = summary_eval_config(eval)
    results = _stored_results(eval, judge, split, run_config_ids)
    priority = eval.resolved_priority(spec)
    rows = []
    for output_score in eval.output_scores:
        score = score_spec(output_score)
        rows.append(
            ComparisonRow(
                eval_id=eval.id,
                eval_name=eval.name,
                spec_id=spec.id if spec else None,
                eval_config_id=judge.id if judge else None,
                score_key=score.key,
                score_name=output_score.resolved_display_name(),
                score_type=score.type,
                direction=score.direction,
                priority=priority,
                tags=spec.tags if spec else [],
                dataset_size=len(split),
                cells={
                    run_config_id: ComparisonCell(
                        level=score_level(
                            score, score_values(result.scores_by_item, score.key)
                        ),
                        percent_complete=result.percent_complete,
                        n_excluded=result.n_excluded,
                    )
                    for run_config_id, result in results.items()
                },
                changes=_changes(score, results, baseline_run_config_id),
            )
        )
    return rows


def _stored_results(
    eval: Eval,
    judge: EvalConfig | None,
    split: ResolvedSplit,
    run_config_ids: Sequence[str],
) -> dict[str, _StoredResult]:
    runs_by_config: dict[str, list[EvalRun]] = {id: [] for id in run_config_ids}
    if judge is not None:
        for run in judge.runs(readonly=True):
            if run.task_run_config_id in runs_by_config:
                runs_by_config[run.task_run_config_id].append(run)

    results = {}
    for run_config_id, runs in runs_by_config.items():
        tally = EvalScoreTally(remaining_items=split.item_keys())
        for run in runs:
            tally.add(eval, run)
        results[run_config_id] = _StoredResult(
            scores_by_item=stored_rows(runs, run_config_id, split),
            percent_complete=tally.percent_complete(len(split)),
            n_excluded=tally.n_excluded,
        )
    return results


def _changes(
    spec: ScoreSpec,
    results: Mapping[str, _StoredResult],
    baseline_run_config_id: str | None,
) -> dict[str, ScoreChange]:
    if baseline_run_config_id is None:
        return {}
    baseline = results[baseline_run_config_id]
    if not baseline.is_complete:
        return {}
    changes = {}
    for run_config_id, candidate in results.items():
        if run_config_id == baseline_run_config_id or not candidate.is_complete:
            continue
        change = score_change(
            spec,
            *paired_values(baseline.scores_by_item, candidate.scores_by_item, spec.key),
        )
        if change is not None:
            changes[run_config_id] = change
    return changes

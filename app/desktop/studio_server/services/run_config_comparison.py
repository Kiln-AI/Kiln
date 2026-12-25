"""Run configs side by side on a task's evals, and the cases behind a change, from stored results."""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import product
from typing import Literal, get_args

from kiln_ai.datamodel.basemodel import KilnBaseModel
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalInput,
    EvalRun,
    EvalSplitName,
)
from kiln_ai.datamodel.eval_splits import (
    ItemKey,
    ResolvedSplit,
    eval_run_item_key,
    item_key,
    resolve_split,
)
from kiln_ai.datamodel.lazy_fields import preview_text
from kiln_ai.datamodel.score_target import ScoreTarget
from kiln_ai.datamodel.spec import Spec
from kiln_ai.datamodel.task import Task
from kiln_ai.datamodel.task_run import TaskRun
from kiln_server.access.eval_access import EvalAccess
from kiln_server.eval_measure import (
    ItemScores,
    ScoreChange,
    ScoreSpec,
    case_direction,
    paired_values,
    score_change,
    score_level,
    score_spec,
    score_values,
    stored_rows,
    under_target,
)
from kiln_server.trace_text import first_user_message

from app.desktop.studio_server.api_models.compare_models import (
    ChangedCase,
    ChangedCaseCounts,
    ComparisonCell,
    ComparisonRow,
    RunConfigComparison,
)
from app.desktop.studio_server.api_models.score_target_models import EvalScoreTarget
from app.desktop.studio_server.services.eval_measurement import (
    EvalScoreTally,
    SplitCache,
    cached_split,
    specs_by_eval_id,
    summary_eval_config,
    unarchived_evals,
)
from app.desktop.studio_server.services.eval_run_traces import (
    eval_item_input_text,
    resolve_eval_run_traces,
)

PREVIEW_LENGTH = 500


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
    split_cache = SplitCache(task)
    rows: list[ComparisonRow] = []
    for eval in unarchived_evals(task, specs):
        split = cached_split(eval, split_cache, "test")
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
    judge = summary_eval_config(eval)
    results = _stored_results(eval, judge, split, run_config_ids)
    priority = eval.resolved_priority(spec)
    rows = []
    for output_score in eval.output_scores:
        score = score_spec(output_score)
        target = output_score.known_target()
        rows.append(
            ComparisonRow(
                eval_id=_saved_id(eval),
                eval_name=eval.name,
                spec_id=spec.id if spec else None,
                eval_config_id=judge.id if judge else None,
                score_key=score.key,
                score_name=output_score.resolved_display_name(),
                score_type=output_score.type,
                direction=output_score.direction,
                priority=priority,
                tags=spec.tags if spec else [],
                dataset_size=len(split),
                target=EvalScoreTarget.from_target(target),
                cells={
                    run_config_id: _cell(score, result, target)
                    for run_config_id, result in results.items()
                },
                changes=_changes(score, results, baseline_run_config_id),
            )
        )
    return rows


def _cell(
    score: ScoreSpec, result: _StoredResult, target: ScoreTarget | None
) -> ComparisonCell:
    level = score_level(score, score_values(result.scores_by_item, score.key))
    is_under = None
    if target is not None and level is not None and result.is_complete:
        is_under = under_target(level, target)
    return ComparisonCell(
        level=level,
        percent_complete=result.percent_complete,
        n_excluded=result.n_excluded,
        under_target=is_under,
    )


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


@dataclass(frozen=True)
class RunConfigPair:
    """A candidate and its baseline, on one output score of an eval, from one judge."""

    task: Task
    eval: Eval
    judge: EvalConfig
    score: ScoreSpec
    baseline_id: str
    candidate_id: str


@dataclass(frozen=True)
class _CaseChange:
    item: TaskRun | EvalInput
    baseline_score: float
    candidate_score: float
    direction: Literal["better", "worse"]
    baseline_run: EvalRun
    candidate_run: EvalRun


def changed_case_counts(
    pair: RunConfigPair, access: EvalAccess
) -> list[ChangedCaseCounts]:
    """How many cases changed in each of the eval's sets: train, val, then test."""
    runs = pair.judge.runs(readonly=True)
    return [
        _split_counts(pair, split_name, runs, access)
        for split_name in get_args(EvalSplitName)
    ]


def _split_counts(
    pair: RunConfigPair,
    split_name: EvalSplitName,
    runs: Sequence[EvalRun],
    access: EvalAccess,
) -> ChangedCaseCounts:
    cases: set[ItemKey] = set()
    baseline: dict[ItemKey, ItemScores] = {}
    candidate: dict[ItemKey, ItemScores] = {}
    split = resolve_split(pair.task, pair.eval, split_name)
    if split is not None:
        split = access.visible_numbers(pair.task, split)
        cases = split.item_keys()
        baseline = stored_rows(runs, pair.baseline_id, split)
        candidate = stored_rows(runs, pair.candidate_id, split)
    paired = paired_values(baseline, candidate, pair.score.key)
    change = score_change(pair.score, *paired)
    return ChangedCaseCounts(
        split=split_name,
        dataset_size=len(cases),
        n_baseline=len(score_values(baseline, pair.score.key)),
        n_candidate=len(score_values(candidate, pair.score.key)),
        n_baseline_to_run=len(cases - _cases_run(runs, pair.baseline_id)),
        n_candidate_to_run=len(cases - _cases_run(runs, pair.candidate_id)),
        n_paired=len(paired[0]),
        n_better=change.n_better if change else 0,
        n_worse=change.n_worse if change else 0,
        baseline=score_level(pair.score, paired[0]),
        candidate=score_level(pair.score, paired[1]),
    )


def _cases_run(runs: Iterable[EvalRun], run_config_id: str) -> set[ItemKey]:
    """The cases that EvalRunner leaves out: any stored run counts, also a skipped one."""
    return {
        eval_run_item_key(run)
        for run in runs
        if run.task_run_config_id == run_config_id
    }


def changed_cases(
    pair: RunConfigPair, split: ResolvedSplit, access: EvalAccess
) -> list[ChangedCase]:
    """The cases of one set that changed, better ones first, then biggest difference first."""
    changes = _case_changes(pair, split, access)
    reasonings = [_judge_reasoning(change.candidate_run) for change in changes]
    inputs = [eval_item_input_text(change.item) for change in changes]
    shows_outputs = not any(reasonings)
    traced_runs = [
        change.candidate_run
        for change, input in zip(changes, inputs, strict=True)
        if shows_outputs or input is None
    ]
    traces = {
        trace.eval_run.id: trace
        for trace in resolve_eval_run_traces(pair.task, traced_runs, access=access)
    }

    cases = []
    for change, input, reasoning in zip(changes, inputs, reasonings, strict=True):
        trace = traces.get(change.candidate_run.id)
        if input is None and trace is not None:
            input = first_user_message(trace.task_run_trace)
        snippet = trace.output if shows_outputs and trace is not None else reasoning
        snippet_source = "output" if shows_outputs else "judge_reasoning"
        source, _ = item_key(change.item)
        cases.append(
            ChangedCase(
                item_source=source,
                item_id=_saved_id(change.item),
                input=preview_text(input, PREVIEW_LENGTH),
                baseline_score=change.baseline_score,
                candidate_score=change.candidate_score,
                direction=change.direction,
                snippet=preview_text(snippet, PREVIEW_LENGTH),
                snippet_source=snippet_source if snippet is not None else None,
                baseline_eval_run_id=_saved_id(change.baseline_run),
                candidate_eval_run_id=_saved_id(change.candidate_run),
            )
        )
    return cases


def _case_changes(
    pair: RunConfigPair, split: ResolvedSplit, access: EvalAccess
) -> list[_CaseChange]:
    split = replace(
        split,
        items=[item for item in split.items if access.item_visible(pair.task, item)],
    )
    key = pair.score.key
    runs = [
        run
        for run in pair.judge.runs(readonly=True)
        if run.skipped_reason is None and key in run.scores
    ]
    baseline = stored_rows(runs, pair.baseline_id, split)
    candidate = stored_rows(runs, pair.candidate_id, split)
    runs_by_case: dict[tuple[str | None, ItemKey], list[EvalRun]] = defaultdict(list)
    for run in runs:
        runs_by_case[run.task_run_config_id, eval_run_item_key(run)].append(run)

    changes = []
    for item in split.items:
        case = item_key(item)
        before, after = _score(baseline, case, key), _score(candidate, case, key)
        if before is None or after is None:
            continue
        direction = case_direction(pair.score, before, after)
        if direction == "same":
            continue
        baseline_run, candidate_run = _runs_to_show(
            pair.score,
            before,
            after,
            runs_by_case[pair.baseline_id, case],
            runs_by_case[pair.candidate_id, case],
        )
        changes.append(
            _CaseChange(item, before, after, direction, baseline_run, candidate_run)
        )
    return sorted(
        changes,
        key=lambda change: (
            change.direction == "worse",
            -abs(change.candidate_score - change.baseline_score),
        ),
    )


def _score(rows: Mapping[ItemKey, ItemScores], case: ItemKey, key: str) -> float | None:
    row = rows.get(case)
    return row.scores.get(key) if row else None


def _runs_to_show(
    score: ScoreSpec,
    before: float,
    after: float,
    baseline_runs: Sequence[EvalRun],
    candidate_runs: Sequence[EvalRun],
) -> tuple[EvalRun, EvalRun]:
    """One run of each side, for a case that moved from the average before to after.

    With repeated runs, picks the latest candidate run, then the latest baseline run,
    that moved the same way against each other and against the other side's average.
    The lowest and the highest score always do, so there is always such a pair.
    """
    direction = case_direction(score, before, after)

    def agrees(baseline: float, candidate: float) -> bool:
        return case_direction(score, baseline, candidate) == direction

    return max(
        (
            (baseline_run, candidate_run)
            for baseline_run, candidate_run in product(baseline_runs, candidate_runs)
            if agrees(baseline_run.scores[score.key], after)
            and agrees(before, candidate_run.scores[score.key])
            and agrees(baseline_run.scores[score.key], candidate_run.scores[score.key])
        ),
        key=lambda runs: (runs[1].created_at, runs[0].created_at),
    )


def _judge_reasoning(run: EvalRun) -> str | None:
    outputs = run.intermediate_outputs or {}
    return outputs.get("reasoning") or outputs.get("chain_of_thought") or None


def _saved_id(record: KilnBaseModel) -> str:
    if record.id is None:
        raise ValueError("Saved records must have IDs.")
    return record.id

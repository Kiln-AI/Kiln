from collections.abc import Iterable, Iterator
from dataclasses import asdict

from kiln_ai.datamodel.datamodel_enums import EvalStatus
from kiln_ai.datamodel.eval import Eval, EvalConfig
from kiln_ai.datamodel.eval_splits import ResolvedSplit
from kiln_ai.datamodel.spec import Spec
from kiln_ai.datamodel.task import Task
from kiln_server.eval_measure import (
    comparable_scores,
    compare_rows,
    score_values,
    stored_rows,
    train_facts,
    val_facts,
)

from app.desktop.studio_server.api_models.eval_measurement_models import (
    EvalDetectabilityRow,
    PairedComparison,
)


def specs_by_eval_id(task: Task) -> dict[str, Spec]:
    return {
        spec.eval_id: spec
        for spec in task.specs(readonly=True)
        if spec.eval_id and spec.id
    }


def unarchived_evals(task: Task, specs: dict[str, Spec]) -> list[Eval]:
    return [
        eval
        for eval in task.evals(readonly=True)
        if eval.resolved_status(specs.get(eval.id) if eval.id else None)
        != EvalStatus.archived
    ]


def select_evals(evals: Iterable[Eval]) -> Iterator[tuple[Eval, EvalConfig]]:
    """Only an explicitly selected judge supplies a tuning baseline."""
    for eval in evals:
        if eval.current_config_id is not None:
            for config in eval.configs(readonly=True):
                if config.id == eval.current_config_id:
                    yield eval, config
                    break


def eval_detectability(
    eval: Eval,
    config: EvalConfig,
    run_config_id: str,
    train: ResolvedSplit,
    val_size: int | None,
) -> list[EvalDetectabilityRow]:
    specs = comparable_scores(eval)
    if not specs:
        return []
    if eval.id is None or config.id is None:
        raise ValueError("Stored evals and judge configurations must have IDs.")
    rows = stored_rows(config.runs(readonly=True), run_config_id, train)
    results = []
    for spec in specs:
        facts = train_facts(score_values(rows, spec.key), spec, len(train))
        results.append(
            EvalDetectabilityRow(
                **asdict(facts),
                eval_id=eval.id,
                eval_name=eval.name,
                eval_config_id=config.id,
                score_key=spec.key,
                score_type=spec.type,
                direction=spec.direction,
                val=val_facts(facts, spec, val_size),
            )
        )
    return results


def paired_comparison(
    eval: Eval,
    config: EvalConfig,
    baseline_id: str,
    candidate_id: str,
    split: ResolvedSplit,
) -> PairedComparison:
    runs = config.runs(readonly=True)
    baseline = stored_rows(runs, baseline_id, split)
    candidate = stored_rows(runs, candidate_id, split)
    return PairedComparison(
        rows=compare_rows(comparable_scores(eval), baseline, candidate),
        n_baseline_items=len(baseline),
        n_candidate_items=len(candidate),
    )

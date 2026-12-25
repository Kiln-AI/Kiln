from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field, replace

from kiln_ai.datamodel.datamodel_enums import EvalStatus
from kiln_ai.datamodel.eval import Eval, EvalConfig, EvalRun, EvalSplitName
from kiln_ai.datamodel.eval_splits import (
    ItemKey,
    ItemSource,
    ResolvedSplit,
    TaskItems,
    eval_run_item_key,
    resolve_split,
)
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


def summary_eval_config(eval: Eval) -> EvalConfig | None:
    """The eval config a summary reports on: the only one, or the one explicitly chosen.

    None when an eval has several judges and hasn't named a default - there is no
    non-arbitrary way to pick, and the caller reports that state rather than guessing.
    """
    eval_configs = eval.configs(readonly=True)
    if len(eval_configs) == 1:
        return eval_configs[0]
    if eval.current_config_id:
        return next(
            (config for config in eval_configs if config.id == eval.current_config_id),
            None,
        )
    return None


class SplitCache:
    """The items and resolved splits of one task, for the length of one request."""

    def __init__(self, task: Task) -> None:
        self.task = task
        self.items = TaskItems(task)
        self.splits: dict[tuple[ItemSource, str], ResolvedSplit] = {}


def cached_split(
    eval: Eval, cache: SplitCache, split: EvalSplitName = "test"
) -> ResolvedSplit | None:
    """The requested eval split, reusing the items and resolutions in `cache`.

    `eval` must belong to the cache's task.

    Two evals resolve to the same items exactly when their splits name the same filter
    over the same store, so that pair is the cache key. A hit is re-stamped with this
    eval's id: ResolvedSplit carries the eval it was resolved from so a consumer can
    check a split belongs to the eval it is working on, and a cached value handed on
    unchanged would name whichever eval reached the filter first.
    """
    split_ref = eval.splits.get(split)
    if split_ref is None:
        return None
    key = (split_ref.source, split_ref.filter_id)
    cached = cache.splits.get(key)
    if cached is None:
        resolved = resolve_split(cache.task, eval, split, cache.items)
        if resolved is None:
            return None
        cache.splits[key] = resolved
        return resolved
    if cached.eval_id == eval.id and cached.name == split:
        return cached
    return replace(cached, eval_id=eval.id, name=split)


def cases_run(runs: Iterable[EvalRun], run_config_id: str) -> set[ItemKey]:
    """The cases that EvalRunner leaves out: any stored run counts, also a skipped one."""
    return {
        eval_run_item_key(run)
        for run in runs
        if run.task_run_config_id == run_config_id
    }


@dataclass
class EvalScoreTally:
    """One run config's progress and scores on one eval config, over one split.

    An item counts once, by the first run added for it. Items are keyed on
    (source, id), so an EvalInput's score can't be credited to a TaskRun.
    """

    remaining_items: set[ItemKey]
    score_values: dict[str, list[float]] = field(
        default_factory=lambda: defaultdict(list)
    )
    n_excluded: int = 0
    n_partial: int = 0

    def add(self, eval: Eval, eval_run: EvalRun) -> bool:
        """Count a run. True when it scored an item that had no run yet."""
        item_key = eval_run_item_key(eval_run)
        if item_key not in self.remaining_items:
            return False
        self.remaining_items.remove(item_key)

        if eval_run.skipped_reason is not None:
            self.n_excluded += 1
            return False

        incomplete = False
        for output_score in eval.output_scores:
            score_key = output_score.json_key()
            if score_key in eval_run.scores:
                self.score_values[score_key].append(eval_run.scores[score_key])
            else:
                incomplete = True
        if incomplete:
            self.n_partial += 1
        return True

    def percent_complete(self, dataset_size: int) -> float:
        if dataset_size == 0:
            return 0.0
        return 1 - (self.n_partial + len(self.remaining_items)) / dataset_size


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

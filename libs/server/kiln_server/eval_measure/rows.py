from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass
from statistics import fmean
from typing import TypeVar

from kiln_ai.datamodel.eval import EvalRun
from kiln_ai.datamodel.eval_splits import ItemKey, ResolvedSplit, eval_run_item_key

K = TypeVar("K", bound=Hashable)


@dataclass(frozen=True)
class ItemScores:
    scores: dict[str, float | None]
    replicates: int


def fold_replicates(
    records: Iterable[tuple[K, Mapping[str, float | None]]],
) -> dict[K, ItemScores]:
    """Give each item one vote, averaging the available observations of each score."""
    grouped: dict[K, list[Mapping[str, float | None]]] = {}
    for item, scores in records:
        grouped.setdefault(item, []).append(scores)
    folded = {}
    for item, observations in grouped.items():
        by_score: dict[str, list[float]] = {}
        for scores in observations:
            for key, value in scores.items():
                values = by_score.setdefault(key, [])
                if value is not None:
                    values.append(value)
        folded[item] = ItemScores(
            {
                key: fmean(values) if values else None
                for key, values in by_score.items()
            },
            len(observations),
        )
    return folded


def stored_rows(
    runs: Iterable[EvalRun], run_config_id: str, split: ResolvedSplit
) -> dict[ItemKey, ItemScores]:
    return fold_replicates(
        (key, run.scores)
        for run in runs
        if run.task_run_config_id == run_config_id
        and run.skipped_reason is None
        and (key := eval_run_item_key(run)) in split
    )


def score_values(rows: Mapping[K, ItemScores], key: str) -> list[float]:
    return [
        value for row in rows.values() if (value := row.scores.get(key)) is not None
    ]


def paired_values(
    baseline: Mapping[ItemKey, ItemScores],
    candidate: Mapping[ItemKey, ItemScores],
    key: str,
) -> tuple[list[float], list[float]]:
    """Both sides' scores on the items that each has one for, in item order."""
    paired_items: list[ItemKey] = sorted(item for item in baseline if item in candidate)
    values_a, values_b = [], []
    for item in paired_items:
        a, b = baseline[item].scores.get(key), candidate[item].scores.get(key)
        if a is not None and b is not None:
            values_a.append(a)
            values_b.append(b)
    return values_a, values_b

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from kiln_server.eval_measure.scores import (
    BINARY_SCORE_TYPES,
    RATING_SCORE_TYPES,
    ScoreSpec,
    paired_test,
)
from kiln_server.statistics_lib import (
    fewest_significant_wins,
    interval_best_case,
    interval_wins,
    significance_floor,
)

SCORE_EPSILON = 1e-9


def score_room(values: Iterable[float], spec: ScoreSpec) -> int:
    """Count baseline items whose score can still move in the desired direction."""
    lower_is_better = spec.direction == "lower_is_better"
    if spec.type in BINARY_SCORE_TYPES:
        return sum((value >= 0.5) == lower_is_better for value in values)
    if spec.type not in RATING_SCORE_TYPES:
        raise ValueError(
            f"Score {spec.key!r} has no normalization for type {spec.type!r}."
        )
    room = 0
    for value in values:
        normalized = min(1.0, max(0.0, (value - 1) / 4))
        if lower_is_better:
            normalized = 1.0 - normalized
        room += normalized < 1.0 - SCORE_EPSILON
    return room


@dataclass(frozen=True)
class TrainFacts:
    n: int
    room: int
    unscored: int
    floor: int
    fewest_wins: int | None
    best_case_change: float | None
    interval_wins: int | None


def train_facts(
    values: Sequence[float], spec: ScoreSpec, split_size: int, confidence: float = 0.95
) -> TrainFacts:
    test = paired_test(spec.type)
    n = len(values)
    room = score_room(values, spec)
    floor = significance_floor(test, 1 - confidence)
    return TrainFacts(
        n=n,
        room=room,
        unscored=max(split_size - n, 0),
        floor=floor,
        fewest_wins=fewest_significant_wins(test, n, room, 1 - confidence),
        best_case_change=floor / n if n >= floor else None,
        interval_wins=interval_wins(test, n, room, confidence),
    )


@dataclass(frozen=True)
class ValFacts:
    n: int | None
    room_estimate: int | None
    best_case_change: float | None
    interval_best_case: int | None


class TrainHeadroom(Protocol):
    @property
    def n(self) -> int: ...

    @property
    def room(self) -> int: ...

    @property
    def floor(self) -> int: ...


def val_facts(
    train: TrainHeadroom,
    spec: ScoreSpec,
    val_size: int | None,
    confidence: float = 0.95,
) -> ValFacts:
    """Estimate validation headroom from train scores and the validation split size."""
    if val_size is None:
        return ValFacts(None, None, None, None)
    return ValFacts(
        n=val_size,
        room_estimate=round(val_size * train.room / train.n) if train.n else None,
        best_case_change=train.floor / val_size if val_size >= train.floor else None,
        interval_best_case=interval_best_case(
            paired_test(spec.type), val_size, confidence
        ),
    )

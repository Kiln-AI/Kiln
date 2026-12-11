import pytest

from kiln_server.eval_measure import (
    ScoreSpec,
    ValFacts,
    score_room,
    train_facts,
    val_facts,
)


@pytest.mark.parametrize(
    "kind,values,higher,lower",
    [
        ("pass_fail", [1, 1, 0, 0, 0], 3, 2),
        ("pass_fail_critical", [1, 0, -1], 2, 1),
        ("five_star", [5, 5, 4, 1], 2, 3),
    ],
)
def test_score_room_respects_direction(kind, values, higher, lower):
    assert score_room(values, ScoreSpec("score", kind, "higher_is_better")) == higher
    assert score_room(values, ScoreSpec("score", kind, "lower_is_better")) == lower


def test_train_and_validation_facts_distinguish_absent_and_empty_splits():
    spec = ScoreSpec("accuracy", "pass_fail", "higher_is_better")
    train = train_facts([1] * 30 + [0] * 10, spec, split_size=42)
    assert (
        train.n,
        train.room,
        train.unscored,
        train.floor,
        train.fewest_wins,
        train.best_case_change,
    ) == (40, 10, 2, 6, 6, 0.15)
    assert train.interval_wins is not None
    assert val_facts(train, spec, 30) == ValFacts(30, 8, 0.2, 4)
    assert val_facts(train, spec, 5).best_case_change is None
    assert val_facts(train, spec, None) == ValFacts(None, None, None, None)
    assert val_facts(train, spec, 0) == ValFacts(0, 0, None, None)
    empty = train_facts([], spec, 8)
    assert empty.unscored == 8
    assert empty.fewest_wins is None
    assert val_facts(empty, spec, 7).room_estimate is None


def test_custom_score_has_no_assumed_scale():
    with pytest.raises(ValueError, match="custom"):
        score_room([1], ScoreSpec("custom", "custom", "higher_is_better"))

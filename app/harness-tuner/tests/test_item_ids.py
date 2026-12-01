"""The check of the item ids that a fix arm names (`items.resolve_item_ids`).

A planner can shorten the ids of a task whose ids share a long prefix
(`101510` for `424242101510`). Code checks each id of `target_items` and
`at_risk_items` against the run's train set before the defect guard."""

from __future__ import annotations

from test_external_defects import a_defect

from conftest import fix_item, make_ctx
from kiln_harness_tuner.gateway.trainset import TrainSet
from kiln_harness_tuner.items import apply_defect_guard, resolve_item_ids

TRAIN = ["424242101510", "424242778223", "424242110850", "999999110850"]


def ctx_with_train(tmp_path, ids=TRAIN):
    ctx = make_ctx()
    path = tmp_path / "train_set.json"
    TrainSet(eval_inputs=frozenset(ids)).write(path)
    ctx.train_set_path = path
    return ctx


def arm(targets: list[str], at_risk: list[str] | None = None, item_id="w1-1"):
    item = fix_item(item_id, promotion_candidate=False)
    return item.model_copy(
        update={
            "work": item.work.model_copy(
                update={"target_items": targets, "at_risk_items": at_risk or []}
            )
        }
    )


def id_events(ctx) -> list[dict]:
    return [f for k, f in ctx.log.events if k == "item_ids"]


def test_train_ids_stay_as_they_are(tmp_path):
    ctx = ctx_with_train(tmp_path)
    item = arm(["424242101510"], ["424242778223"])

    (kept,) = resolve_item_ids(ctx, [item], 1)

    assert kept == item
    assert id_events(ctx) == []


def test_the_end_of_exactly_one_train_id_becomes_that_id(tmp_path):
    ctx = ctx_with_train(tmp_path)

    (kept,) = resolve_item_ids(ctx, [arm(["101510"], ["778223"])], 1)

    assert kept.work.target_items == ["424242101510"]
    assert kept.work.at_risk_items == ["424242778223"]
    events = id_events(ctx)
    assert [(e["action"], e["planned_id"], e["resolved_id"]) for e in events] == [
        ("resolved", "101510", "424242101510"),
        ("resolved", "778223", "424242778223"),
    ]
    assert all("line" not in e for e in events)


def test_an_unknown_or_ambiguous_id_is_dropped_with_a_line(tmp_path):
    ctx = ctx_with_train(tmp_path)

    (kept,) = resolve_item_ids(ctx, [arm(["101510", "123456"], ["110850"])], 3)

    assert kept.work.target_items == ["424242101510"]
    assert kept.work.at_risk_items == []
    dropped = [e for e in id_events(ctx) if e["action"] == "dropped"]
    assert [e["line"] for e in dropped] == [
        "w1-1: dropped '123456' from target_items: it is not a train item id",
        "w1-1: dropped '110850' from at_risk_items: it is the end of 2 train ids",
    ]
    assert {e["wave"] for e in dropped} == {3}


def test_the_plan_is_never_refused_and_other_items_are_left_alone(tmp_path):
    ctx = ctx_with_train(tmp_path)
    no_target = arm([], item_id="w1-2")

    kept = resolve_item_ids(ctx, [arm(["nope"]), no_target], 1)

    assert [k.id for k in kept] == ["w1-1", "w1-2"]
    assert kept[0].work.target_items == []
    assert kept[1] == no_target


def test_two_ids_that_resolve_to_one_train_id_count_once(tmp_path):
    ctx = ctx_with_train(tmp_path)

    (kept,) = resolve_item_ids(ctx, [arm(["101510", "424242101510"])], 1)

    assert kept.work.target_items == ["424242101510"]


def test_with_no_train_set_file_the_items_are_returned_as_they_are():
    ctx = make_ctx()
    item = arm(["101510"])

    assert resolve_item_ids(ctx, [item], 1) == [item]


def test_a_resolved_id_cannot_pass_the_defect_guard(tmp_path):
    """The resolution runs before the guard: a shortened id of a blocked
    item becomes the full id, and the guard removes it."""
    ctx = ctx_with_train(tmp_path, ["424242101510", "424242778223"])
    defect = a_defect(blocked_item_ids=["424242101510"])

    resolved = resolve_item_ids(ctx, [arm(["101510", "778223"])], 1)
    (kept,) = apply_defect_guard(ctx, resolved, 1, [defect])

    assert kept.work.target_items == ["424242778223"]

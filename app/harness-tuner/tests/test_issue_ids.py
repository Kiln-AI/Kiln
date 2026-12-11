"""The check of the issue id that each planned item names
(`items.drop_non_issue_items`).

A planner can give an item the id of a record that is not an issue, such as
an open-question constraint. The item ran, but at promotion `mark_fixed`
failed with `RecordKindError`, so the issue stayed open. Code now drops such
an item before the wave and tells every later planner.

Every id is invented."""

from __future__ import annotations

from fake_dispatcher import ok
from test_orchestrator import rc_ok, seed_active_eval, seed_baseline, seed_train

from conftest import (
    fix_item,
    make_ctx,
    make_plan,
    make_result,
    measure_item,
    seed_issues,
)
from kiln_harness_tuner.items import drop_non_issue_items
from kiln_harness_tuner.kiln import KilnTransportError
from kiln_harness_tuner.orchestrator import orchestrate

OPEN_QUESTION = "OPEN: does the rule on links apply to links in quotes?"


def seed_constraint(kiln, memory_id: str = "constraint_1") -> str:
    return kiln.add_memory(
        OPEN_QUESTION, "task::t1", ["constraint"], memory_id=memory_id
    )


def refusals(ctx) -> list[dict]:
    return [f for k, f in ctx.log.events if k == "issue_id_refused"]


async def test_an_item_on_an_issue_stays():
    ctx = make_ctx()
    seed_issues(ctx.kiln, "issue_1")
    item = fix_item("w1-1")

    assert await drop_non_issue_items(ctx, [item], 1) == [item]
    assert refusals(ctx) == []
    assert ctx.issue_id_lines == []


async def test_an_item_on_a_constraint_is_dropped_with_a_line():
    ctx = make_ctx()
    seed_issues(ctx.kiln, "issue_1")
    seed_constraint(ctx.kiln)
    good = fix_item("w1-1")
    bad = fix_item("w1-2", issue_memory_id="constraint_1")

    assert await drop_non_issue_items(ctx, [good, bad], 2) == [good]

    (event,) = refusals(ctx)
    assert event["wave"] == 2
    assert event["item_id"] == "w1-2"
    assert event["item_kind"] == "fix"
    assert event["issue_memory_id"] == "constraint_1"
    assert "not tagged `issue`" in event["reason"]
    assert "constraint" in event["reason"]
    assert ctx.issue_id_lines == [event["line"]]
    assert event["line"].startswith("dropped w1-2: constraint_1 is not an issue id")


async def test_an_id_that_no_memory_has_is_dropped():
    ctx = make_ctx()

    assert (
        await drop_non_issue_items(ctx, [fix_item("w1-1", issue_memory_id="x")], 1)
        == []
    )
    (event,) = refusals(ctx)
    assert event["reason"] == "no memory has this id"


async def test_a_measure_item_is_checked_too():
    ctx = make_ctx()
    seed_constraint(ctx.kiln)

    kept = await drop_non_issue_items(
        ctx, [measure_item("w1-1", issue_memory_id="constraint_1")], 1
    )

    assert kept == []
    (event,) = refusals(ctx)
    assert event["item_kind"] == "measure"


async def test_a_failed_read_keeps_every_item():
    ctx = make_ctx()
    item = fix_item("w1-1", issue_memory_id="x")

    async def fail(_ids):
        raise KilnTransportError("connection reset")

    ctx.memory.not_issues = fail  # type: ignore[method-assign]

    assert await drop_non_issue_items(ctx, [item], 1) == [item]
    assert refusals(ctx) == []
    (failed,) = [f for k, f in ctx.log.events if k == "issue_id_check_failed"]
    assert failed["wave"] == 1


async def test_the_next_planner_reads_the_line_and_the_wave_runs_what_is_left():
    ctx = make_ctx()
    seed_issues(ctx.kiln, "issue_1")
    seed_constraint(ctx.kiln)
    seed_baseline(ctx.kiln)
    seed_active_eval(ctx.kiln)
    seed_train(ctx.kiln, "rc_cand")
    d = ctx.dispatch
    d.queue(
        "batch_plan",
        ok(make_plan(fix_item("w1-1", issue_memory_id="constraint_1"))),
        ok(make_plan(fix_item("w1-2", promotion_candidate=False))),
        ok(make_plan(loop_exit="done")),
    )
    d.queue("create_experiment_rc", rc_ok("rc_cand"))
    d.queue("analyze_experiment_results", ok(make_result()))

    assert await orchestrate(ctx, "", timeout_mins=180) == "done"

    (refused,) = refusals(ctx)
    assert refused["item_id"] == "w1-1"
    # Every item of the first plan was dropped, so the planner plans again,
    # and it and each later planner read the line.
    assert [p.issue_id_lines for p in d.calls_to("batch_plan")] == [
        [],
        [refused["line"]],
        [refused["line"]],
    ]
    (all_dropped,) = [f for k, f in ctx.log.events if k == "plan_all_items_dropped"]
    assert all_dropped["dropped"] == 1
    (wave_start,) = [f for k, f in ctx.log.events if k == "wave_start"]
    assert [i["item_id"] for i in wave_start["items"]] == ["w1-2"]
    # The constraint was not written to.
    assert ctx.kiln.memories["constraint_1"]["tags"] == ["constraint"]
    assert not [f for k, f in ctx.log.events if k == "memory_write_failed"]

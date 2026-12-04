"""Judge-free timing and probe drives for multi-turn tasks and OpenEnv."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fake_kiln import FakeKiln, make_run
from test_orchestrator import seed_active_eval
from test_speed_objective import _rc, _speed_ctx

from conftest import make_ctx
from kiln_harness_tuner.job_drives import (
    EvalJobDriver,
    doc_needs_eval_job,
    lists_openenv_tool,
    openenv_tool_parts,
)
from kiln_harness_tuner.kiln import KilnAPIError
from kiln_harness_tuner.latency import paired_drive_pass, split_inputs, timed_drives
from kiln_harness_tuner.orchestrator import orchestrate
from kiln_harness_tuner.probes import drive_set, input_from_doc
from kiln_harness_tuner.provider_errors import ProviderQuotaError

OPENENV_TOOL = "kiln_tool::openenv::424242500001::append_note"


def _multi_turn_doc(item_id: str, tags: list[str], text: str) -> dict[str, Any]:
    return {
        "id": item_id,
        "tags": tags,
        "data": {
            "type": "multi_turn_synthetic",
            "first_message": {"text": text},
            "synthetic_user_info": {"persona": "a technician", "goal": "log it"},
            "drive_config": {"model_name": "m", "model_provider": "p", "turns": 3},
        },
        "openenv_reset": {"openenv_server_id": "424242500001", "reset_kwargs": {}},
    }


def _project(tmp_path: Path, n: int = 6) -> Path:
    """eval_1's splits on disk, with `n` multi-turn world items per split."""
    task = tmp_path / "proj" / "tasks" / "t1 - T"
    evals = task / "evals" / "eval_1 - E"
    evals.mkdir(parents=True)
    splits = {
        name: {"source": "eval_input", "filter_id": f"tag::{name}"}
        for name in ("train", "val", "test")
    }
    (evals / "eval.kiln").write_text(json.dumps({"id": "eval_1", "splits": splits}))
    for split in ("train", "val", "test"):
        for i in range(n):
            item = task / "eval_inputs" / f"{split}{i}"
            item.mkdir(parents=True)
            doc = _multi_turn_doc(f"{split}{i}", [split], f"{split} opening {i}")
            (item / "eval_input.kiln").write_text(json.dumps(doc))
    return tmp_path / "proj"


def _run_of(ms: float, cost: float, su_cost: float = 0.0) -> dict[str, Any]:
    return {
        "usage": {"total_llm_latency_ms": ms, "cost": cost},
        "synthetic_user_usage": {"cost": su_cost},
        "output": {"output": "done"},
        "trace": [
            {"role": "user", "content": "opening"},
            {"role": "assistant", "content": "a"},
            {"role": "user", "content": "more"},
            {"role": "assistant", "content": "done"},
        ],
    }


def _ctx(tmp_path: Path, *, max_concurrent: int | None = None):
    ctx = make_ctx()
    ctx.target = ctx.target.model_copy(update={"project_path": str(_project(tmp_path))})
    if max_concurrent is not None:
        ctx.analyzer._job_semaphore = asyncio.Semaphore(max_concurrent)
    seed_active_eval(ctx.kiln)
    ctx.kiln.task = {
        "id": "t1",
        "name": "Multi-turn world task",
        "turn_mode": "multiturn",
    }
    ctx.kiln.run_configs = [_rc("rc_base"), _rc("rc_cand")]

    def drive(rc_id: str, item_id: str, split: str) -> dict[str, Any]:
        return _run_of(1000.0 if rc_id == "rc_base" else 400.0, 0.002, su_cost=0.01)

    ctx.kiln.drive_handler = drive
    return ctx


# ------------------------------------------------------------ the inputs


class TestInputs:
    def test_a_multi_turn_input_is_drivable_through_a_job(self):
        inp = input_from_doc(_multi_turn_doc("a", ["train"], "hello there"))
        assert inp is not None
        assert inp.plaintext == "hello there" and inp.structured is None
        assert inp.multi_turn and inp.needs_eval_job

    def test_a_single_turn_input_with_an_openenv_reset_needs_a_job(self):
        doc = {
            "id": "b",
            "data": {"type": "single_turn", "user_message": {"text": "x"}},
            "openenv_reset": {"openenv_server_id": "w", "reset_kwargs": {}},
        }
        inp = input_from_doc(doc)
        assert inp is not None and inp.needs_eval_job and not inp.multi_turn
        del doc["openenv_reset"]
        assert not doc_needs_eval_job(doc)
        assert not input_from_doc(doc).needs_eval_job  # type: ignore[union-attr]

    def test_a_multi_turn_input_with_no_opening_is_not_drivable(self):
        doc = _multi_turn_doc("c", ["train"], "")
        assert input_from_doc(doc) is None

    def test_split_inputs_keeps_multi_turn_items_and_names_their_eval(self, tmp_path):
        inputs = split_inputs(str(_project(tmp_path, n=2)), "t1", "train")
        assert [i.id for i in inputs] == ["train0", "train1"]
        assert all(i.eval_id == "eval_1" and i.needs_eval_job for i in inputs)

    def test_an_openenv_tool_is_named(self):
        assert lists_openenv_tool({"tools_config": {"tools": [OPENENV_TOOL]}})
        assert not lists_openenv_tool({"tools_config": {"tools": ["kiln_tool::x"]}})
        assert not lists_openenv_tool(None)
        # The name Kiln used before v1.2.1 is not an OpenEnv tool.
        old = "kiln_tool::world::424242500001::append_note"
        assert not lists_openenv_tool({"tools_config": {"tools": [old]}})

    def test_an_openenv_tool_id_splits_into_server_and_tool(self):
        assert openenv_tool_parts(OPENENV_TOOL) == ("424242500001", "append_note")
        assert openenv_tool_parts("kiln_tool::openenv::424242500001") is None
        # Kiln refuses more than four parts; so does the parser.
        assert openenv_tool_parts("kiln_tool::openenv::s1::a::b") is None
        assert openenv_tool_parts("kiln_tool::code::1") is None


# ------------------------------------------------------------ the driver


class TestTheDriver:
    async def test_needed_for_a_multi_turn_task_a_world_tool_or_a_world_input(
        self,
    ):
        kiln = FakeKiln()
        single = EvalJobDriver(kiln.call, "p1", "t1")
        assert not await single.needed([{"model_name": "m"}], [])
        assert await single.needed([{"tools_config": {"tools": [OPENENV_TOOL]}}], [])
        world_input = input_from_doc(_multi_turn_doc("a", ["train"], "hi"))
        assert await single.needed([{}], [world_input])
        kiln.task = {"id": "t1", "turn_mode": "multiturn"}
        assert await EvalJobDriver(kiln.call, "p1", "t1").needed([{}], [])

    async def test_a_judge_free_drive_returns_the_driven_task_run(self):
        kiln = FakeKiln()
        seed_active_eval(kiln)
        kiln.drive_handler = lambda rc, item, split: _run_of(800.0, 0.003, 0.02)
        driver = EvalJobDriver(kiln.call, "p1", "t1")

        outcome = await driver.drive("rc_base", "train0", "eval_1", "train")

        assert outcome.error is None
        assert outcome.run is not None
        assert outcome.run["usage"]["total_llm_latency_ms"] == 800.0
        # The synthetic user's spend is provider spend, never the metric.
        assert outcome.overhead_cost == pytest.approx(0.02)
        (body,) = [b for _m, p, _q, b in kiln.calls if p == "/api/jobs/evals/run"]
        assert body["judge"] is False
        assert body["split"] == "train" and body["item_ids"] == ["train0"]
        assert body["eval_id"] == "eval_1" and body["eval_config_id"] == "ec_1"
        assert not kiln.run_posts

    async def test_a_failed_drive_carries_the_jobs_own_error_text(self):
        kiln = FakeKiln()
        seed_active_eval(kiln)
        kiln.drive_handler = lambda rc, item, split: "error:Rate limit exceeded"
        outcome = await EvalJobDriver(kiln.call, "p1", "t1").drive(
            "rc_base", "train0", "eval_1"
        )
        assert outcome.run is None
        assert "Rate limit exceeded" in (outcome.error or "")

    @pytest.mark.parametrize(
        "status,detail", [(422, "unsupported judge field"), (400, "not a V2 judge")]
    )
    async def test_rejected_drive_never_runs_a_judge_or_reads_stored_results(
        self, status, detail
    ):
        kiln = FakeKiln()
        seed_active_eval(kiln)
        kiln.results[("eval_1", "rc_base", "train")] = [
            make_run("train0", accuracy=1.0)
        ]
        starts = []

        async def call(method, path, **kwargs):
            if path == "/api/jobs/evals/run":
                starts.append((kwargs["body"]["judge"], kwargs["retries"]))
                raise KilnAPIError(method, path, status, {"detail": detail})
            return await kiln.call(method, path, **kwargs)

        outcome = await EvalJobDriver(call, "p1", "t1").drive(
            "rc_base", "train0", "eval_1"
        )

        assert starts == [(False, False)]
        assert outcome.run is None
        assert detail in (outcome.error or "")
        assert not any(path.endswith("/results") for _, path, _, _ in kiln.calls)

    @pytest.mark.parametrize("wrong_field", ["job", "item", "source", "run"])
    async def test_only_the_run_returned_for_this_job_and_item_is_evidence(
        self, wrong_field
    ):
        kiln = FakeKiln()
        seed_active_eval(kiln)

        async def call(method, path, **kwargs):
            response = await kiln.call(method, path, **kwargs)
            if path == "/api/jobs/wait":
                if wrong_field == "job":
                    response[0]["id"] = "prior-job"
                elif wrong_field == "source":
                    response[0]["result"]["driven_runs"][0]["item_source"] = "task_run"
                elif wrong_field == "item":
                    response[0]["result"]["driven_runs"][0]["item_id"] = "other-item"
            elif "/runs/" in path and wrong_field == "run":
                response["id"] = "unrelated-run"
            return response

        outcome = await EvalJobDriver(call, "p1", "t1").drive(
            "rc_base", "train0", "eval_1"
        )

        assert outcome.run is None and outcome.error
        assert not any(path.endswith("/results") for _, path, _, _ in kiln.calls)

    async def test_a_drive_never_names_the_test_split(self):
        driver = EvalJobDriver(FakeKiln().call, "p1", "t1")
        with pytest.raises(ValueError, match="test"):
            await driver.drive("rc_base", "test0", "eval_1", "test")


# ------------------------------------------------------------ timing drives


class TestTimingDrives:
    async def test_the_pairs_run_back_to_back_with_the_order_rotating(self, tmp_path):
        ctx = _ctx(tmp_path)
        inputs = split_inputs(ctx.target.project_path, "t1", "train")

        paired = await paired_drive_pass(
            ctx, "rc_base", ["rc_cand"], inputs, "train", "t"
        )

        assert not ctx.kiln.run_posts
        drives = ctx.kiln.job_drives
        assert len(drives) == 2 * len(inputs)
        assert all(split == "train" for _rc, _i, split in drives)
        # Per item, both arms; the first arm alternates from item to item.
        first_arm = {}
        for rc, item, _split in drives:
            first_arm.setdefault(item, rc)
        assert sorted(set(first_arm.values())) == ["rc_base", "rc_cand"]
        latency = paired.latency["rc_cand"]
        assert latency.n_items == len(inputs) and latency.median_ratio == 0.4
        # Spend counts the synthetic user; the per-request cost does not.
        assert paired.spend == pytest.approx(len(drives) * (0.002 + 0.01))
        assert paired.cost["rc_cand"].candidate_median_ms == pytest.approx(0.002)

    async def test_the_gate_times_val_items_through_val_jobs(self, tmp_path):
        ctx = _ctx(tmp_path)
        inputs = split_inputs(ctx.target.project_path, "t1", "val")
        await paired_drive_pass(ctx, "rc_base", ["rc_cand"], inputs, "val", "gate")
        assert {split for _rc, _i, split in ctx.kiln.job_drives} == {"val"}

    async def test_the_jobs_take_the_runs_eval_job_slots(self, tmp_path):
        ctx = _ctx(tmp_path, max_concurrent=1)
        inflight = peak = 0
        inner = ctx.kiln._wait_job

        async def counted(body):
            nonlocal inflight, peak
            inflight += 1
            peak = max(peak, inflight)
            await asyncio.sleep(0.001)
            try:
                return await inner(body)
            finally:
                inflight -= 1

        ctx.kiln._wait_job = counted
        inputs = split_inputs(ctx.target.project_path, "t1", "train")
        await timed_drives(ctx, ["rc_base", "rc_cand"], inputs, "t")
        assert peak == 1

    async def test_a_quota_error_cancels_the_other_waiting_job_and_queued_drives(
        self, tmp_path, monkeypatch
    ):
        ctx = _ctx(tmp_path)
        monkeypatch.setattr(
            "kiln_harness_tuner.latency.MAX_CONCURRENT_LATENCY_DRIVES", 2
        )
        ctx.kiln.drive_handler = lambda *_: (
            "error:insufficient_quota: You exceeded your current quota"
        )
        waiting = asyncio.Event()
        wait_job = ctx.kiln._wait_job
        started = []

        async def wait(body):
            started.append(body["ids"][0])
            if len(started) == 1:
                await waiting.wait()
                return await wait_job(body)
            waiting.set()
            await asyncio.Event().wait()

        ctx.kiln._wait_job = wait
        inputs = split_inputs(ctx.target.project_path, "t1", "train")
        with pytest.raises(ProviderQuotaError):
            await asyncio.wait_for(
                timed_drives(ctx, ["rc_base", "rc_cand"], inputs, "t"), 5
            )
        assert len(started) == 2
        assert ctx.kiln.job_cancels == [started[1]]

    async def test_a_single_turn_task_keeps_the_run_endpoint(self, tmp_path):
        ctx = _ctx(tmp_path)
        ctx.kiln.task = {"id": "t1"}
        drives = await timed_drives(ctx, ["rc_base"], [_plain("x1")], "t")
        assert ctx.kiln.run_posts and not ctx.kiln.job_drives
        assert drives.planned == 1


def _plain(item_id: str):
    return input_from_doc(
        {
            "id": item_id,
            "data": {"type": "single_turn", "user_message": {"text": "plain"}},
        }
    )


# ------------------------------------------------------------ probe drives


async def test_a_probe_drives_through_train_jobs(tmp_path):
    ctx = _ctx(tmp_path)
    inputs = split_inputs(ctx.target.project_path, "t1", "train")[:3]
    from kiln_harness_tuner.job_drives import probe_driver

    out = await drive_set(ctx, probe_driver(ctx), "rc_base", inputs, "tool_calls")
    assert out.item_ids == [i.id for i in inputs]
    assert out.cost_usd == pytest.approx(3 * (0.002 + 0.01))
    assert {s for _rc, _i, s in ctx.kiln.job_drives} == {"train"}
    assert not ctx.kiln.run_posts


@pytest.mark.parametrize("via_probe", [False, True], ids=["timing", "code-probe"])
async def test_judging_a_previously_booked_drive_pays_only_the_judge(
    tmp_path, via_probe
):
    from kiln_harness_tuner.job_drives import probe_driver
    from kiln_harness_tuner.orchestrator import SpendMeter

    ctx = _ctx(tmp_path)
    inputs = split_inputs(ctx.target.project_path, "t1", "train")[:1]
    if via_probe:
        probe = await drive_set(ctx, probe_driver(ctx), "rc_base", inputs, "tool_calls")
        assert probe.item_ids == [inputs[0].id]
        paid = probe.cost_usd
    else:
        timed = await timed_drives(ctx, ["rc_base"], inputs, "timing")
        assert timed.costs["rc_base"][inputs[0].id] == pytest.approx(0.002)
        paid = timed.cost

    meter = SpendMeter()
    meter.event("spend", lane="provider", cost_usd=paid)
    assert meter.provider_total == pytest.approx(0.012)
    [trace] = ctx.kiln.task_runs.values()
    judgment = {
        "id": "grade",
        "scored_run_id": trace["id"],
        "task_run_usage": trace["usage"],
        "eval_usage": {"cost": 0.003},
    }
    meter.event(
        "spend", lane="provider", cost_usd=ctx.analyzer.fresh_runs_cost([judgment])
    )
    assert meter.provider_total == pytest.approx(0.015)
    assert ctx.analyzer.fresh_runs_cost([judgment]) == 0.0
    assert ctx.analyzer.book_task_usage(trace["id"], 0.002, 0.01) == 0.0


# ------------------------------------------------------------ the gateway


# ------------------------------------------------------------ end to end


def _as_multi_turn(project_root: Path) -> None:
    """Rewrite every eval input of `_speed_ctx`'s project as a multi-turn
    world item with the same opening text."""
    for path in project_root.glob("tasks/*/eval_inputs/*/eval_input.kiln"):
        doc = json.loads(path.read_text())
        text = doc["data"]["user_message"]["text"]
        path.write_text(json.dumps(_multi_turn_doc(doc["id"], doc["tags"], text)))


async def test_a_multi_turn_cost_run_times_and_promotes_through_eval_jobs(
    tmp_path,
):
    """A multi-turn world task end to end: the baseline timing, the train timing
    chunks and the val gate all drive through judge-free eval jobs; the run
    endpoint is never called; the clearly cheaper arm is promoted."""
    ctx = _speed_ctx(tmp_path, cand_ms=1500.0, cand_cost=0.0002, objective="cost")
    _as_multi_turn(Path(ctx.target.project_path))
    kiln = ctx.kiln
    kiln.task = {"id": "t1", "name": "Fake task", "turn_mode": "multiturn"}
    handler = kiln.run_handler

    def drive(rc_id: str, item_id: str, split: str) -> dict[str, Any]:
        n = item_id.removeprefix(split)
        return handler(
            {"task_run_config_id": rc_id, "plaintext_input": f"{split} input {n}"}
        )

    kiln.drive_handler = drive
    kiln.run_handler = None

    assert await orchestrate(ctx, "", timeout_mins=180) == "done"

    assert not kiln.run_posts
    driven = {(rc, split) for rc, _item, split in kiln.job_drives}
    assert driven == {
        ("rc_base", "train"),
        ("rc_cand", "train"),
        ("rc_base", "val"),
        ("rc_cand", "val"),
    }
    assert "rc_rc_cand" in kiln.memories["mem_baseline"]["tags"]


# ------------------------------------------------------------ sub-agents

SUB_TOOL = "kiln_task::424242500010"
SUB_SERVER, SUB_TASK, SUB_RC = "424242500010", "424242500011", "424242500012"


def _attaches(*tools: str) -> dict[str, Any]:
    return {"tools_config": {"tools": list(tools)}}


def _plain_item(project: Path, item_id: str) -> Any:
    """A single-turn train item with no `openenv_reset`, on disk beside the
    world items: the run endpoint can drive it."""
    item = project / "tasks" / "t1 - T" / "eval_inputs" / item_id
    item.mkdir(parents=True)
    doc = {
        "id": item_id,
        "tags": ["train"],
        "data": {"type": "single_turn", "user_message": {"text": f"plain {item_id}"}},
    }
    (item / "eval_input.kiln").write_text(json.dumps(doc))
    (found,) = [i for i in split_inputs(str(project), "t1", "train") if i.id == item_id]
    assert not found.needs_eval_job
    return found


class TestTheRouteSeesThroughSubAgents:
    """A sub-agent's world calls run in the episode of the drive that calls
    it. So a run config whose sub-agent lists an OpenEnv tool is driven
    like one that lists the tool itself: through an eval job."""

    async def test_a_world_tool_on_the_subject_needs_a_job(self):
        driver = EvalJobDriver(FakeKiln().call, "p1", "t1")
        assert await driver.needed([_attaches(OPENENV_TOOL)], [])

    async def test_a_world_tool_on_a_sub_agent_needs_a_job(self):
        kiln = FakeKiln()
        kiln.add_sub_agent(SUB_SERVER, SUB_TASK, SUB_RC, tools=[OPENENV_TOOL])
        driver = EvalJobDriver(kiln.call, "p1", "t1")
        subject = _attaches("kiln_tool::code::c1", SUB_TOOL)

        assert await driver.needed([{"model_name": "m"}, subject], [])
        # Only the saved tool server, the task and its run configs are read.
        assert not any("/runs" in p or "/evals" in p for _m, p, *_ in kiln.calls)
        # A tool pins its run config, so the answer is kept.
        reads = len(kiln.calls)
        assert await driver.needed([subject], [])
        assert len(kiln.calls) == reads

    async def test_no_world_tool_anywhere_keeps_the_run_endpoint(self):
        kiln = FakeKiln()
        kiln.add_sub_agent(SUB_SERVER, SUB_TASK, SUB_RC, tools=["kiln_tool::code::c1"])
        driver = EvalJobDriver(kiln.call, "p1", "t1")
        assert not await driver.needed([_attaches(SUB_TOOL)], [])
        # A run config with no sub-agent costs no read of a tool server.
        kiln.calls.clear()
        assert not await driver.needed([_attaches("kiln_tool::code::c1")], [])
        assert not any("tool_servers" in p for _m, p, *_ in kiln.calls)

    async def test_a_world_tool_on_a_sub_agent_of_the_sub_agent_needs_a_job(self):
        kiln = FakeKiln()
        kiln.add_sub_agent(SUB_SERVER, SUB_TASK, SUB_RC, tools=["kiln_task::inner"])
        kiln.add_sub_agent(
            "inner", "424242500021", "424242500022", tools=[OPENENV_TOOL]
        )
        driver = EvalJobDriver(kiln.call, "p1", "t1")
        assert await driver.needed([_attaches(SUB_TOOL)], [])

    async def test_a_tool_that_names_no_sub_agent_has_nothing_to_drive(self):
        driver = EvalJobDriver(FakeKiln().call, "p1", "t1")
        assert not await driver.needed([_attaches("kiln_task::gone")], [])

    async def test_a_sub_agent_that_cannot_be_read_takes_the_safe_route(self):
        """An eval job can drive every item. The run endpoint cannot. The
        answer of a failed read is not kept."""
        kiln = FakeKiln()
        kiln.add_sub_agent(SUB_SERVER, SUB_TASK, SUB_RC)
        real, down = kiln.call, [True]

        async def call(method, path, *args, **kwargs):
            if down[0] and "tool_servers" in path:
                raise KilnAPIError(method, path, 500, {"detail": "down"})
            return await real(method, path, *args, **kwargs)

        driver = EvalJobDriver(call, "p1", "t1")
        assert await driver.needed([_attaches(SUB_TOOL)], [])
        down[0] = False
        assert not await driver.needed([_attaches(SUB_TOOL)], [])

    async def test_an_item_with_no_reset_is_driven_by_a_job_for_such_a_sub_agent(
        self, tmp_path
    ):
        """The mixed case: the task has world items and plain items. A plain
        item gives no reason for an eval job, and the subject lists no
        OpenEnv tool. Its sub-agent does, so the drive is an eval job."""
        ctx = _ctx(tmp_path)
        ctx.kiln.task = {"id": "t1"}  # single-turn
        ctx.kiln.add_sub_agent(SUB_SERVER, SUB_TASK, SUB_RC, tools=[OPENENV_TOOL])
        with_sub = _rc("rc_cand")
        with_sub["run_config_properties"]["tools_config"] = {"tools": [SUB_TOOL]}
        ctx.kiln.run_configs = [_rc("rc_base"), with_sub]
        plain = _plain_item(Path(ctx.target.project_path), "plain0")

        await timed_drives(ctx, ["rc_cand"], [plain], "t")
        assert ctx.kiln.job_drives and not ctx.kiln.run_posts
        # The same item, on a run config with no sub-agent: the run endpoint.
        ctx.kiln.job_drives.clear()
        ctx.kiln.run_handler = lambda body: _run_of(400.0, 0.002)
        await timed_drives(ctx, ["rc_base"], [plain], "t")
        assert ctx.kiln.run_posts and not ctx.kiln.job_drives


@pytest.mark.parametrize("interrupted", ["cancelled", "transport", "nonterminal"])
async def test_inconclusive_drive_cancels_before_releasing_slot(interrupted):
    import asyncio
    from contextlib import asynccontextmanager

    from kiln_harness_tuner.kiln import KilnTransportError

    events = []
    waiting = asyncio.Event()

    @asynccontextmanager
    async def slot():
        try:
            yield
        finally:
            events.append("released")

    async def call(method, path, **kwargs):
        if path.endswith("/evals/e"):
            return {"current_config_id": "judge"}
        if path.endswith("/evals/run"):
            return {"job_id": "paid"}
        if path.endswith("/wait"):
            waiting.set()
            if interrupted == "transport":
                raise KilnTransportError("stream lost")
            if interrupted == "nonterminal":
                return [{"id": "paid", "status": "running"}]
            await asyncio.Future()
        assert path == "/api/jobs/paid/cancel"
        events.append("cancelled")

    driver = EvalJobDriver(call, "p", "t", slot=slot)
    task = asyncio.create_task(driver.drive("rc", "item", "e"))
    await waiting.wait()
    if interrupted == "cancelled":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        assert (await task).run is None
    assert events == ["cancelled", "released"]
    assert driver.accepted_jobs == {"paid"}


async def test_a_slow_tool_does_not_win_the_speed_gate(tmp_path):
    from kiln_harness_tuner.latency import compare_arms, timings_of
    from kiln_harness_tuner.probes import TrainInput

    ctx = make_ctx()
    ctx.kiln.run_configs = [_rc("base"), _rc("tool")]

    def run(body):
        tool = body["task_run_config_id"] == "tool"
        return {
            "usage": {
                "total_llm_latency_ms": 5 if tool else 20,
                "subject_elapsed_ms": 55 if tool else 20,
                "cost": 0 if tool else 0.1,
            },
            "trace": [{"role": "tool", "content": "result"}]
            if tool
            else [{"role": "assistant", "content": "done"}],
            "output": {"output": "done"},
        }

    ctx.kiln.run_handler = run
    inputs = [
        TrainInput(id=str(i), structured=None, plaintext="test", size=4)
        for i in range(8)
    ]
    drives = await timed_drives(ctx, ["base", "tool"], inputs, "tools")
    speed, cost = compare_arms(
        timings_of(drives, "base"),
        timings_of(drives, "tool"),
        [i.id for i in inputs],
        "val",
    )
    assert not speed.clearly_faster and speed.slower_items == 8
    assert cost.clearly_faster and cost.median_ratio == 0


@pytest.mark.parametrize("has_elapsed", [True, False], ids=["elapsed", "provider-only"])
async def test_added_rag_search_uses_observed_wall_clock_and_omits_search_cost(
    has_elapsed,
):
    from kiln_harness_tuner.probes import TrainInput

    ctx = make_ctx()
    base, candidate = _rc("base"), _rc("candidate")
    candidate["run_config_properties"]["tools_config"] = {
        "tools": ["kiln_tool::rag::search"]
    }
    ctx.kiln.run_configs = [base, candidate]

    def run(body):
        searching = body["task_run_config_id"] == "candidate"
        trace = _run_of(1 if searching else 50, 0.001)
        if searching:
            trace["trace"].append({"role": "tool", "content": "search result"})
        if has_elapsed:
            trace["usage"]["subject_elapsed_ms"] = 10 if searching else 50
        return trace

    ctx.kiln.run_handler = run
    inputs = [
        TrainInput(id=str(i), structured=None, plaintext="query", size=5)
        for i in range(8)
    ]
    paired = await paired_drive_pass(ctx, "base", ["candidate"], inputs, "val", "gate")
    speed = paired.latency["candidate"]
    assert speed.clearly_faster is has_elapsed
    assert speed.n_items == (8 if has_elapsed else 0)
    assert "candidate" not in paired.cost
    assert paired.spend == pytest.approx(0.016)

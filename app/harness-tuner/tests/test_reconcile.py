"""Spend reconciliation: at every wave boundary and every exit,
the provider spend booked so far is compared with the records this run
created, and the gap is booked. Run 260924-2248 booked $3.98 while its
records cost $6.94: work in flight at the stop never reached the ledger."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_orchestrator import seed_baseline
from test_quarantine import TASK, Project

from conftest import make_ctx
from kiln_harness_tuner.orchestrator import SpendMeter, orchestrate
from kiln_harness_tuner.reconcile import reconcile, records_spend
from kiln_harness_tuner.wave_log import FanoutLog

T0 = datetime(2026, 9, 25, 9, 0, 0)
KEY = ("e1", "ec1", "rc_cand")


def _at(minutes: float) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat()


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


class Disk:
    def __init__(self, tmp_path: Path):
        self.p = Project(tmp_path / "proj")
        self.p.eval("e1", "a")
        self.root = self.p.root

    def eval_run(self, run_id, minutes, *, rc="rc_cand", judge=0.1, scored=None, **kw):
        folder = next((self.p.task / "evals").glob("e1 - *"))
        _write(
            folder / "configs" / "ec1 - judge" / "runs" / run_id / "eval_run.kiln",
            {
                "id": run_id,
                "created_at": _at(minutes),
                "task_run_config_id": rc,
                "eval_usage": {"cost": judge},
                "task_run_usage": None,  # as on disk
                "scored_run_id": scored,
                **kw,
            },
        )

    def task_run(self, run_id, minutes, cost, *, tags=(), **fields):
        _write(
            self.p.task / "runs" / run_id / "task_run.kiln",
            {
                "id": run_id,
                "created_at": _at(minutes),
                "usage": {"cost": cost},
                "tags": list(tags),
                **fields,
            },
        )


def _found(disk, jobs=None):
    return records_spend(disk.root, TASK, T0, {KEY: T0} if jobs is None else jobs)


class TestAttribution:
    def test_the_records_of_this_run_and_nothing_else(self, tmp_path):
        d = Disk(tmp_path)
        # An eval run of a job this run started, with its scored task run.
        d.eval_run("er1", 5, judge=0.10, scored="tr1")
        d.task_run("tr1", 5, 0.20)
        # Two eval runs scoring the same task run: the task run once.
        d.eval_run("er2", 6, judge=0.10, scored="tr2")
        d.eval_run("er3", 7, judge=0.10, scored="tr2")
        d.task_run("tr2", 6, 0.20)
        # A timing drive this run made.
        d.task_run(
            "drive",
            8,
            0.05,
            tags=["kiln_harness_tuner_latency", "kiln_harness_tuner_latency_w1"],
        )
        found = _found(d)
        assert set(found.eval_runs) == {"er1", "er2", "er3"}
        assert set(found.task_runs) == {"tr1", "tr2", "drive"}
        assert found.total == pytest.approx(0.30 + 0.40 + 0.05)

    def test_records_outside_the_run_are_ignored(self, tmp_path):
        d = Disk(tmp_path)
        d.eval_run("reused", -60, scored="tr_old")  # a stored row the run reused
        d.task_run("tr_old", -60, 0.20)
        d.eval_run("other_rc", 5, rc="rc_nobody_measured")
        d.task_run("untagged", 5, 0.30)  # someone else's drive
        d.task_run("old_drive", -60, 0.05, tags=["kiln_harness_tuner_latency"])
        d.eval_run("no_time", 5, created_at="yesterday-ish")
        assert _found(d).total == 0.0

    def test_an_eval_run_before_the_first_job_on_its_config_is_not_ours(self, tmp_path):
        d = Disk(tmp_path)
        d.eval_run("early", 1)  # 1 min in; this run's job started at 30 min
        d.eval_run("late", 31)
        found = _found(d, {KEY: T0 + timedelta(minutes=30)})
        assert set(found.eval_runs) == {"late"}

    def test_no_scored_task_run_on_disk_uses_the_eval_runs_own_task_cost(
        self, tmp_path
    ):
        d = Disk(tmp_path)
        d.eval_run("er1", 5, judge=0.1, scored="gone", task_run_usage={"cost": 0.07})
        assert _found(d).total == pytest.approx(0.17)


def _ctx(tmp_path, *, booked=0.0):
    """A ctx whose log feeds a SpendMeter, as the CLI wires it."""
    d = Disk(tmp_path)
    ctx = make_ctx()
    ctx.target = ctx.target.model_copy(
        update={"project_path": str(d.root), "task_id": TASK}
    )
    ctx.analyzer.run_started_at = T0
    ctx.analyzer.started_jobs = {KEY: T0}
    meter = SpendMeter()
    events = ctx.log
    ctx.log = FanoutLog(events, meter)
    ctx.spend = meter
    if booked:
        ctx.log.event("spend", source="eval_jobs", lane="provider", cost_usd=booked)
    return ctx, d, events


class TestReconcile:
    def test_new_judgment_of_an_old_trace_only_books_the_judge(self, tmp_path):
        ctx, disk, _ = _ctx(tmp_path)
        disk.task_run("prior", -86400, 0.75)
        disk.eval_run("grade", 6, judge=0.10, scored="prior")
        judgment = {
            "id": "grade",
            "scored_run_id": "prior",
            "created_at": (T0 + timedelta(seconds=6)).isoformat(),
            "task_run_created_at": (T0 - timedelta(days=1)).isoformat(),
            "task_run_usage": {"cost": 0.75},
            "eval_usage": {"cost": 0.10},
        }
        charge = ctx.analyzer.fresh_runs_cost([judgment])
        ctx.log.event("spend", source="eval_jobs", lane="provider", cost_usd=charge)
        assert charge == pytest.approx(0.10)
        assert ctx.analyzer.fresh_runs_cost([judgment]) == 0
        assert reconcile(ctx, when="exit").gap == 0
        assert ctx.spend.total == pytest.approx(0.10)

    def test_the_gap_is_booked_once_and_said_plainly(self, tmp_path):
        ctx, d, events = _ctx(tmp_path, booked=0.30)
        d.eval_run("er1", 5, judge=0.10, scored="tr1")
        d.task_run("tr1", 5, 0.20)
        d.eval_run("er2", 6, judge=0.10, scored="tr2")  # in flight at the stop
        d.task_run("tr2", 6, 0.20)
        result = reconcile(ctx, when="exit")
        assert result.gap == pytest.approx(0.30)
        (line,) = [f["line"] for k, f in events.events if k == "spend_reconciled"]
        assert line == (
            "spend reconciled: booked $0.30, found $0.60 in records"
            " (+$0.30 in-flight work)"
        )
        booked = [f for k, f in events.events if k == "spend"]
        assert booked[-1]["source"] == "reconciliation"
        assert booked[-1]["lane"] == "provider"
        # Again: nothing new to book — the reconciliation itself is booked.
        assert reconcile(ctx, when="exit").gap == 0.0
        assert ctx.spend.provider_total == pytest.approx(0.60)

    def test_subscription_spend_is_not_compared(self, tmp_path):
        ctx, d, _events = _ctx(tmp_path)
        ctx.log.event(
            "spend", source="batch_plan", lane="subscription_equivalent", cost_usd=5.0
        )
        d.task_run("drive", 8, 0.05, tags=["kiln_harness_tuner_latency"])
        assert reconcile(ctx, when="exit").gap == pytest.approx(0.05)

    def test_quiet_at_a_wave_boundary_when_nothing_is_missing(self, tmp_path):
        ctx, _d, events = _ctx(tmp_path)
        reconcile(ctx, when="before wave 2", quiet=True)
        assert not [k for k, _ in events.events if k == "spend_reconciled"]


class TestInTheLoop:
    async def test_an_interrupted_run_books_its_in_flight_work_before_it_exits(
        self, tmp_path
    ):
        ctx, d, events = _ctx(tmp_path)
        seed_baseline(ctx.kiln)

        def interrupted(req):
            # SIGTERM cancels the run while this run's eval job (started in
            # setup, never read back) is still writing its records.
            d.eval_run("er1", 5, judge=0.10, scored="tr1")
            d.task_run("tr1", 5, 0.20)
            raise asyncio.CancelledError

        ctx.dispatch.queue("batch_plan", interrupted)
        with pytest.raises(asyncio.CancelledError):
            await orchestrate(ctx, "g", timeout_mins=180)
        kinds = [k for k, _ in events.events]
        assert kinds.index("spend_reconciled") < kinds.index("exit")
        (line,) = [f["line"] for k, f in events.events if k == "spend_reconciled"]
        assert line.endswith("found $0.30 in records (+$0.30 in-flight work)")
        (exit_event,) = [f for k, f in events.events if k == "exit"]
        assert exit_event["reason"] == "interrupted"

    async def test_the_budget_reads_the_reconciled_figure(self, tmp_path):
        ctx, d, events = _ctx(tmp_path, booked=1.0)
        seed_baseline(ctx.kiln)
        ctx.budget_usd = 2.0
        d.task_run("booked", 7, 1.00, tags=["kiln_harness_tuner_latency"])
        d.task_run("in_flight", 8, 1.50, tags=["kiln_harness_tuner_latency"])
        result = await orchestrate(ctx, "g", timeout_mins=180)
        assert result == "budget_exhausted"
        assert ctx.dispatch.calls_to("batch_plan") == []
        (exit_event,) = [f for k, f in events.events if k == "exit"]
        assert exit_event["spent_usd"] == pytest.approx(2.5)


def test_a_job_time_before_the_run_never_widens_the_window(tmp_path):
    d = Disk(tmp_path)
    d.eval_run("before", -60)
    assert _found(d, {KEY: T0 - timedelta(hours=2)}).total == 0.0


async def test_every_eval_job_the_run_starts_is_registered_first_time_kept():
    ctx = make_ctx()
    ctx.kiln.evals["e1"] = {"id": "e1"}
    await ctx.analyzer._start_job("e1", "ec1", "rc_cand", "train")
    first = ctx.analyzer.started_jobs[KEY]
    await ctx.analyzer._start_job("e1", "ec1", "rc_cand", "val")
    assert ctx.analyzer.started_jobs == {KEY: first}


def test_the_line_is_printed_by_both_displays():
    from kiln_harness_tuner.ui import SETUP_LINE_EVENTS

    assert "spend_reconciled" in SETUP_LINE_EVENTS


async def test_native_probe_receipt_charges_its_actual_drives_at_wave_boundary(
    tmp_path,
):
    from kiln_server.access.drive_attribution import probe_session_fingerprint

    from kiln_harness_tuner.comparison_evidence import record_session

    ctx, disk, _ = _ctx(tmp_path, booked=1.0)
    ctx.run_dir = tmp_path / "tuner"
    token = "d" * 32
    record_session(ctx.run_dir, "probe", "probe1", "ok", None, trial_id=token)
    for run_id, session, cost in (("own", token, 1.25), ("unrelated", "e" * 32, 9.0)):
        disk.task_run(
            run_id,
            5,
            cost,
            synthetic_user_usage={"cost": 0.75},
            eval_source={
                "source_type": "eval_input",
                "source_id": "item",
                "drive_job_id": "job-" + run_id,
                "probe_session": probe_session_fingerprint(session),
            },
        )
    seed_baseline(ctx.kiln)
    ctx.budget_usd = 3
    assert await orchestrate(ctx, "g", timeout_mins=180) == "budget_exhausted"
    assert ctx.spend.total == pytest.approx(3)
    assert not ctx.dispatch.calls_to("batch_plan")

    assert ctx.analyzer.fresh_runs_cost(
        [
            {
                "id": "later_score",
                "scored_run_id": "own",
                "task_run_usage": {"cost": 1.25},
                "eval_usage": {"cost": 0.1},
            }
        ]
    ) == pytest.approx(0.1)
    assert reconcile(ctx, when="exit").gap == 0


async def test_failed_read_of_accepted_drive_is_recovered_before_reused_judgment(
    tmp_path,
):
    from kiln_harness_tuner.job_drives import driver_for
    from kiln_harness_tuner.kiln import KilnTransportError

    ctx, disk, _ = _ctx(tmp_path)
    ctx.kiln.evals["e1"] = {"id": "e1", "current_config_id": "ec1"}
    call = ctx.kiln.call

    async def lose_trace_response(method, path, **kwargs):
        if method == "GET" and "/runs/" in path:
            raise KilnTransportError("lost trace response")
        reply = await call(method, path, **kwargs)
        if path == "/api/jobs/wait":
            trace_id = reply[0]["result"]["driven_runs"][0]["task_run_id"]
            trace = ctx.kiln.task_runs[trace_id]
            disk.task_run(
                trace_id,
                5,
                0.75,
                synthetic_user_usage={"cost": 0.20},
                eval_source=trace["eval_source"],
            )
        return reply

    ctx.kiln.call = lose_trace_response
    outcome = await driver_for(ctx).drive("rc_cand", "item", "e1")
    assert outcome.run is None and outcome.error == "lost trace response"
    assert ctx.spend.total == 0.0
    assert reconcile(ctx, when="next wave").gap == pytest.approx(0.95)
    assert reconcile(ctx, when="next wave again").gap == 0.0

    [trace_id] = ctx.kiln.task_runs
    disk.eval_run("grade", 6, judge=0.10, scored=trace_id)
    judgment = {
        "id": "grade",
        "scored_run_id": trace_id,
        "task_run_usage": {"cost": 0.75},
        "eval_usage": {"cost": 0.10},
    }
    judge_cost = ctx.analyzer.fresh_runs_cost([judgment])
    assert judge_cost == pytest.approx(0.10)
    ctx.log.event("spend", source="eval_jobs", lane="provider", cost_usd=judge_cost)
    assert reconcile(ctx, when="exit").gap == 0.0
    assert ctx.spend.total == pytest.approx(1.05)


def test_unsaved_python_sample_does_not_mask_an_unbooked_trace(tmp_path):
    from kiln_ai.utils.usage import MessageUsage

    ctx, disk, _ = _ctx(tmp_path)
    ctx.book_sample_usage(MessageUsage(cost=0.7))
    disk.eval_run("graded", 2, judge=0.2)
    assert reconcile(ctx, when="wave").gap == pytest.approx(0.2)
    assert reconcile(ctx, when="exit").gap == 0
    assert ctx.spend.total == pytest.approx(0.9)

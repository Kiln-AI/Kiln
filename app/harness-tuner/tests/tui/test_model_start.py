"""The Starting checklist's steps, one event family at a time (functional
spec 4 and 7.6)."""

from model_events import START_NAME, START_RC, Run, fix, probe, row, table, val_row

from kiln_harness_tuner.schemas import (
    BaselineReview,
    ItemOutcome,
    ModelCheck,
    ModelPreflightResult,
    NoiseCheckResult,
    NoiseRow,
    ProbeResult,
)
from kiln_harness_tuner.tui.model.cards import start_steps
from kiln_harness_tuner.tui.model.state import plain


def steps(run: Run) -> list[tuple[str, str, str]]:
    """The checklist after its Agent CLI line, in any mode."""
    lines = start_steps(run.model, run.t)[1:]
    return [(s.status, s.label, s.text) for s in lines]


def test_the_baseline_step_while_and_after_it_is_measured():
    run = Run().start()
    run.emit("phase_start", name="baseline_measure", label="")
    run.at(1).emit(
        "baseline_progress",
        rc_id=START_RC,
        line="baseline measuring: Holds 40/120 — 1 job(s) running",
    )
    assert steps(run)[-1] == (
        "busy",
        "Baseline",
        f"{START_NAME} · Holds 40/120 — 1 job(s) running · 1m00s",
    )
    evals = {
        "e1": {"stored": 100, "expected": 100, "how": "measured"},
        "e2": {"stored": 0, "expected": 50, "how": "failed (timeout)"},
    }
    run.emit("baseline_measured", rc_id=START_RC, line="", evals=evals)
    assert steps(run)[-1] == (
        "warn",
        "Baseline",
        f"{START_NAME} · 1 of 2 evals could not be measured",
    )
    evals.pop("e2")
    run.emit("baseline_measured", rc_id=START_RC, line="", evals=evals)
    assert steps(run)[-1] == ("ok", "Baseline", f"{START_NAME} · measured on train")


def test_the_model_preflight_step():
    run = Run().start()
    checks = [
        ModelCheck(provider="anthropic", model="haiku"),
        ModelCheck(provider="openai", model="gpt", outcome="untested"),
    ]
    result = ModelPreflightResult(baseline_rc_id=START_RC, checks=checks)
    run.emit("model_preflight", line="", result=result)
    assert steps(run)[-1] == (
        "ok",
        "Models",
        "1 model answered · 1 inconclusive",
    )
    checks.append(ModelCheck(provider="x", model="y", outcome="flagged"))
    result = ModelPreflightResult(baseline_rc_id=START_RC, checks=checks)
    run.emit("model_preflight", line="", result=result)
    assert steps(run)[-1] == (
        "warn",
        "Models",
        "1 model answered · 1 flagged · 1 inconclusive",
    )
    run.emit(
        "model_preflight",
        result=ModelPreflightResult(
            baseline_rc_id=START_RC, checks=checks[1:2], untested=2
        ),
    )
    assert steps(run)[-1] == (
        "warn",
        "Models",
        "0 models answered · 1 inconclusive · 2 skipped by the sample limit",
    )
    skipped = ModelPreflightResult(baseline_rc_id=START_RC, skipped="no policy")
    run.emit("model_preflight", line="", result=skipped)
    assert steps(run)[-1] == ("skip", "Models", "skipped: no policy")


def test_the_noise_step():
    run = Run().start()
    run.emit("noise_estimate", estimate_usd=None, line="")
    assert steps(run)[-1] == ("busy", "Noise", "measuring run-to-run noise · 0s")
    noise_row = NoiseRow(
        eval_id="e1",
        score_key="pass",
        score_type="pass_fail",
        baseline_rc_id=START_RC,
        items=8,
    )
    result = NoiseCheckResult(
        baseline_rc_id=START_RC,
        items_per_eval=8,
        rows=[noise_row],
        warnings=["noisy judge"],
    )
    run.emit("noise_check", line="", result=result)
    assert steps(run)[-2:] == [
        ("warn", "Noise", "1 score judged again on 8 items each"),
        ("warn", "", "noisy judge"),
    ]
    skipped = NoiseCheckResult(baseline_rc_id=START_RC, items_per_eval=8, skipped="$0")
    run.emit("noise_check", line="", result=skipped)
    assert ("skip", "Noise", "skipped: $0") in steps(run)


def test_skipped_recon_and_the_opening_screen():
    run = Run().start(objective="speed")
    run.emit("recon_skipped", reason="the baseline is unreadable")
    run.at(1).emit("candidate_budget", item_id=None, rc_id="rc_s1", usd=1.0)
    run.emit("queue_drawn", item_id=None, size=12, seed="s", queue=[])
    view = run.model.experiments(run.at(2).t)
    assert plain(view.header) == " Starting · the opening screen"
    assert steps(run)[-2:] == [
        ("skip", "Recon", "skipped: the baseline is unreadable"),
        ("busy", "Screen", "1 candidate · 12 items each · 1m00s"),
    ]
    run.emit("screening_round", round=1, line="", results=[])
    assert steps(run)[-1] == ("ok", "Screen 1", "0 candidates · 0 survive")
    segment = run.model.timeline(run.t).segments[-1]
    assert (segment.kind, segment.wave) == ("screen", 0)
    run.emit("opening_screen_skipped", reason="no lower thinking level")
    assert steps(run)[-1] == ("skip", "Screen", "skipped: no lower thinking level")


def test_the_design_review_step_and_its_log_lines():
    run = Run().start()
    run.emit("phase_start", name="baseline_review", label="")
    view = run.model.experiments(run.at(1).t)
    assert plain(view.header) == " Starting · the design review"
    assert steps(run)[-1] == (
        "busy",
        "Design review",
        "checking the agent's design · 1m00s",
    )
    done = BaselineReview(rc_id=START_RC, status="done", findings=[])
    line = "Design review complete: nothing flagged."
    run.emit("baseline_review", review=done, flagged=[], line=line)
    assert steps(run)[-1] == ("ok", "Design review", "nothing flagged")
    # The Starting checklist also writes the result to the log.
    assert run.log()[-1] == line
    # The count is the smells flagged by the review and the code detections.
    flagged = ["very-long-prompt", "fixed-call-chain"]
    run.emit("baseline_review", review=done, flagged=flagged, line="")
    assert steps(run)[-1] == ("ok", "Design review", "2 flagged")
    # An event with no `flagged` list counts the review's findings.
    run.emit("baseline_review", review=done, line="")
    assert steps(run)[-1] == ("ok", "Design review", "nothing flagged")
    failed = done.model_copy(update={"status": "failed", "reason": "timeout"})
    run.emit(
        "baseline_review",
        review=failed.model_dump(),
        line="Design review failed: timeout.",
    )
    assert steps(run)[-1] == ("warn", "Design review", "failed: timeout")
    assert run.model.log[-1].glyph == "!"
    off = done.model_copy(update={"status": "off", "reason": "turned off"})
    run.emit("baseline_review", review=off, line="Design review skipped: turned off.")
    assert steps(run)[-1] == ("skip", "Design review", "skipped: turned off")
    assert run.log()[-1] == "Design review skipped: turned off."
    # After a promotion the run is past the checklist: log lines only.
    run.emit("phase_start", name="planning", wave=2, label="Planning wave 2…")
    run.emit("phase_start", name="baseline_review", label="")
    assert run.log()[-1] == "Design review: checking the agent's design"
    after = "Design review complete: 1 possible issue flagged (very long prompt)."
    run.emit("baseline_review", review=done, flagged=flagged[:1], line=after)
    assert steps(run)[-1] == ("skip", "Design review", "skipped: turned off")
    assert run.log()[-1] == after


def test_busy_steps_fail_when_the_run_ends():
    run = Run().start()
    run.emit("phase_start", name="setup", label="")
    run.emit("exit", reason="fatal:SetupError")
    run.emit("exit", reason="a second exit is ignored")
    assert steps(run)[-1] == ("fail", "Setup", "syncing the evals and issues")
    assert run.model.exit_reason == "fatal:SetupError"
    assert run.model.experiments(run.t).done.ended == "Failed: SetupError"
    run.emit("run_ended")
    assert run.model.experiments(run.t).done.report == "no report"


def test_a_failed_val_fill_counts_as_landed_with_nothing_stored():
    run = Run().standard_start()
    run.wave_start(1, fix("w1-1"))
    run.success("w1-1", "rc_a", row())
    run.gate(1, table("rc_a", val_row("e1", 0.6, 0.7)), winner=None, end=False)
    run.emit("val_fill_failed", eval_id="e1", rc_id="rc_a", error_class="timeout")
    assert run.model.val_progress("rc_a") == (0, 50)
    run.emit("promotion_skipped", reason="promote_best returned no decision")
    run.gate_end(1)
    assert run.line5("w1-1") == "· Not judged: stays pooled"
    assert run.log()[-1] == "Promotion gate skipped: promote_best returned no decision"


def test_a_fatal_cancel_and_a_probe_answer_on_the_outcome():
    run = Run().standard_start()
    run.at(3).wave_start(0, probe("r0-1"), probe("r0-2"))
    run.emit("fatal_cancel", wave=0, item_ids=["r0-2"], error="RuntimeError()")
    run.state("r0-1", "probing")
    # A probe whose answer rides on its outcome, with no `item_probe` first.
    outcome = ItemOutcome(
        item=run.plan_items["r0-1"],
        status="completed",
        rc_id=None,
        experiment_memory_id=None,
        result=None,
        infra_error=None,
        probe=ProbeResult(answer="no", evidence="", drives=2),
    )
    run.emit("item_outcome", item_id="r0-1", outcome=outcome)
    assert run.line5("r0-1") == "○ NO · 2 drives"
    assert "r0-1 Does the agent call get_container? NO · 2 drives" in run.log()
    assert run.line5("r0-2") == "✗ Cut off: tuning ended"
    assert "Cut off after a fatal error: r0-2" in run.log()
    # The recon stretch ends with its last verdict.
    assert run.model.timeline(run.t).segments[-1].kind == "recon"
    assert "recon" not in run.model.open_segments


def test_preflight_success_requires_the_confirmed_result_event():
    run = Run().start()
    run.emit("phase_start", name="preflight")
    run.emit("phase_end", name="preflight")
    statuses = {line.label: line.status for line in start_steps(run.model, run.t)}
    assert statuses["Agent CLI"] == statuses["Preflight"] == "busy"
    run.emit("preflight_failed")
    statuses = {line.label: line.status for line in start_steps(run.model, run.t)}
    assert statuses["Agent CLI"] == statuses["Preflight"] == "warn"

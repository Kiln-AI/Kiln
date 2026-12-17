"""Promotion on a tie (`kiln_harness_tuner.tie`, specs/projects/tie-promotion).

Knowledge settles a tie, never a loss: when the gate's evidence step
chooses no winner, a candidate whose technique document says "Keep it." is
promoted when code shows that it is not worse than the baseline on any eval,
on cost and on latency. Code decides "not worse"."""

from __future__ import annotations

from pathlib import Path

import pytest
from fake_dispatcher import ok
from fake_kiln import make_run
from kiln_mcp_server.skill_checks.knowledge_load import load
from test_orchestrator import decision, seed_active_eval, seed_baseline, seed_issue
from test_speed_objective import _project, _rc

from conftest import fix_item, make_ctx, make_plan, make_result
from kiln_harness_tuner import tie, unmeasured
from kiln_harness_tuner.kiln import KilnAPIError
from kiln_harness_tuner.knowledge import runtime
from kiln_harness_tuner.orchestrator import (
    GateCandidate,
    _mark_tie_candidates,
    _settle_tie,
    orchestrate,
)
from kiln_harness_tuner.report import render_fallback_report
from kiln_harness_tuner.schemas import (
    CandidateValTable,
    ErrorInfo,
    EvalTarget,
    ExperimentItem,
    ItemOutcome,
    LatencyComparison,
    MergeWork,
    NoiseRow,
    PerEvalResult,
    PolicyHypothesis,
    PromotionDecision,
    RcBuildResult,
    TieCheck,
    WinRef,
)
from kiln_harness_tuner.stop_rules import default_stop_rules
from kiln_harness_tuner.tie import TechniqueStance
from kiln_harness_tuner.tui.model import log as tui_log

# ---- a small knowledge tree: one technique for each case ----

_TECHNIQUE = """---
title: {title}
description: A technique of the test tree, which changes the harness of the agent.
reviewed: 2026-01-01
status: {status}
levers:
  - {lever}
applies_to: all
cost: low
---

# {title}

## When to use

When a test needs it.

## If it does not move the evals

{stance} With a condition.

## Confidence

High, in a test.
"""


def _knowledge(tmp_path: Path):
    techniques = (
        tmp_path / "knowledge" / "references" / "improving_agents" / "techniques"
    )
    techniques.mkdir(parents=True)
    docs = {
        "t-keep": ("Keep it.", "active", "prompt"),
        "t-move": ("It must move an eval.", "active", "prompt"),
        "t-depends": ("It depends.", "active", "prompt"),
        "t-dormant": ("Keep it.", "dormant", "prompt"),
        "t-tools": ("Keep it.", "active", "tool_config"),
        "t-no-phrase": ("Perhaps keep it.", "active", "prompt"),
    }
    for name, (stance, status, lever) in docs.items():
        (techniques / f"{name}.md").write_text(
            _TECHNIQUE.format(
                title=f"Technique {name}", stance=stance, status=status, lever=lever
            )
        )
    return load(tmp_path / "knowledge")


# ---- the technique that a build names ----


class TestTheStance:
    @pytest.mark.parametrize(
        ("technique_id", "stance"),
        [("t-keep", "keep"), ("t-move", "must_move"), ("t-depends", "depends")],
    )
    def test_each_phrase_is_read_from_the_document(
        self, tmp_path, technique_id, stance
    ):
        got = tie.resolve_stance(_knowledge(tmp_path), technique_id, "prompt")
        assert (got.technique_id, got.stance) == (technique_id, stance)
        assert got.keep is (stance == "keep")

    @pytest.mark.parametrize(
        ("technique_id", "why"),
        [
            (None, "named no technique"),
            ("", "named no technique"),
            ("not-a-document", "no technique document"),
            ("t-dormant", "not active"),
            ("t-tools", "is for the levers"),
            ("t-no-phrase", "has no phrase"),
        ],
    )
    def test_anything_else_is_no_stance(self, tmp_path, technique_id, why):
        got = tie.resolve_stance(_knowledge(tmp_path), technique_id, "prompt")
        assert got.stance is None and not got.keep
        assert why in got.note

    def test_no_knowledge_is_no_stance(self):
        assert tie.resolve_stance(None, "t-keep", "prompt").stance is None

    def test_unavailable_installed_skill_cannot_settle_a_tie(
        self, tmp_path, monkeypatch
    ):
        from types import SimpleNamespace

        ctx = SimpleNamespace()
        monkeypatch.setattr(runtime, "default_root", lambda: tmp_path)
        assert tie.knowledge_of(ctx) is None
        assert ctx.knowledge_base is False
        assert not tie.resolve_stance(
            tie.knowledge_of(ctx), "remove-or-scope-tools", "tool_config"
        ).keep

    def test_the_real_knowledge_skill_gives_a_stance_to_each_technique(self):
        """The gate and the knowledge check read the phrase the same way."""
        base = load()
        assert base.by_kind("techniques")
        for doc in base.by_kind("techniques"):
            if doc.meta is None or doc.meta.status != "active":  # type: ignore[attr-defined]
                continue
            lever = doc.meta.levers[0]  # type: ignore[attr-defined]
            assert tie.resolve_stance(base, doc.id, lever).stance is not None, doc.id


# ---- "not worse" on quality ----


def _row(
    eval_id: str = "eval_1",
    *,
    fixed: int = 0,
    broke: int = 0,
    n: int = 20,
    significant: bool = False,
    score_key: str = "accuracy",
) -> PerEvalResult:
    return PerEvalResult(
        eval_id=eval_id,
        score_key=score_key,
        split="val",
        baseline_rc_id="rc_base",
        compared_to="prior_baseline",
        n_items=n,
        delta=(fixed - broke) / n,
        p_value=0.01 if significant else 0.5,
        significant=significant,
        fail_to_pass=fixed,
        pass_to_fail=broke,
        spend_usd=0.0,
        score_type="pass_fail",
        direction="higher_is_better",
    )


def _noise(eval_id: str = "eval_1", *, items: int = 20, changed: int = 2) -> NoiseRow:
    return NoiseRow(
        eval_id=eval_id,
        score_key="accuracy",
        score_type="pass_fail",
        baseline_rc_id="rc_base",
        items=items,
        redrive_changed=changed,
    )


def _table(*rows: PerEvalResult, **kwargs) -> CandidateValTable:
    kwargs.setdefault("integrity_checked", True)
    return CandidateValTable(
        rc_id="rc_cand", experiment_memory_id="mem_x", per_eval=list(rows), **kwargs
    )


class TestTheNoiseAllowance:
    def test_a_run_that_measured_no_noise_gives_none(self):
        assert tie.row_allowance(_row(), []) == 0
        # A noise row of another eval, or of another score, is not this one's.
        assert tie.row_allowance(_row(), [_noise("eval_2")]) == 0

    def test_it_is_the_measured_rate_times_the_items(self):
        assert tie.row_allowance(_row(n=20), [_noise(items=20, changed=2)]) == 2
        assert tie.row_allowance(_row(n=20), [_noise(items=20, changed=1)]) == 1
        assert tie.row_allowance(_row(n=20), [_noise(items=20, changed=0)]) == 0

    def test_it_is_never_above_the_speed_gate_allowance(self):
        # 50% measured noise on 20 items would be 10; the speed gate allows 2.
        assert tie.row_allowance(_row(n=20), [_noise(items=20, changed=10)]) == 2

    def test_a_rating_reads_the_mean_change_as_a_share_of_the_scale(self):
        row = _row(n=20).model_copy(update={"score_type": "five_star"})
        noise = NoiseRow(
            eval_id="eval_1",
            score_key="accuracy",
            score_type="five_star",
            baseline_rc_id="rc_base",
            items=10,
            redrive_changed=4,
            redrive_mean_abs_change=0.4,  # of a scale 4 wide: 0.10 per item
        )
        assert tie.noise_per_item([noise], "eval_1", "accuracy") == pytest.approx(0.1)
        assert tie.row_allowance(row, [noise]) == 2


class TestNotWorseOnQuality:
    def test_a_tie_passes(self):
        assert tie.quality_reasons(_table(_row())) == []
        assert tie.quality_reasons(_table(_row(fixed=2, broke=2))) == []

    def test_a_small_loss_fails_when_no_noise_was_measured(self):
        (reason,) = tie.quality_reasons(_table(_row(fixed=1, broke=2)))[:1]
        assert "lost 1.0 net item(s) of 20, over its noise allowance of 0" in reason

    def test_a_loss_inside_the_noise_still_needs_a_pooled_net_of_zero(self):
        noise = [_noise("eval_1"), _noise("eval_2")]
        one = _table(_row(fixed=1, broke=2))
        (reason,) = tie.quality_reasons(one, None, noise)
        assert "worse on balance" in reason
        two = _table(_row(fixed=1, broke=2), _row("eval_2", fixed=1))
        assert tie.quality_reasons(two, None, noise) == []

    def test_a_loss_over_the_allowance_fails_whatever_the_other_evals_gain(self):
        noise = [_noise("eval_1"), _noise("eval_2")]
        table = _table(_row(broke=3), _row("eval_2", fixed=3))
        (reason,) = tie.quality_reasons(table, None, noise)
        assert "eval_1/accuracy lost 3.0" in reason

    def test_priorities_weigh_the_pooled_net(self):
        noise = [_noise("eval_1"), _noise("eval_2")]
        table = _table(_row(broke=1), _row("eval_2", fixed=1))
        assert tie.quality_reasons(table, None, noise) == []
        # A loss on a p0 eval is not paid by the same gain on a p3 eval.
        reasons = tie.quality_reasons(table, {"eval_1": 4.0, "eval_2": 1.0}, noise)
        assert "worse on balance" in reasons[0]

    def test_a_significant_drop_fails(self):
        noise = [_noise(changed=10)]
        table = _table(_row(broke=2, significant=True), _row("eval_2", fixed=5))
        assert any(
            "regressed significantly" in r
            for r in tie.quality_reasons(table, None, noise)
        )

    def test_a_table_with_a_hole_fails(self):
        table = _table(
            _row(),
            ineligible=True,
            errors=[ErrorInfo(error_class="provider_error", detail="fill failed")],
        )
        assert "incomplete" in tie.quality_reasons(table)[0]

    def test_an_eval_the_gate_left_out_fails(self):
        table = _table(_row(), skipped=["eval_9/tone: no statistics operation"])
        assert "could not compare" in tie.quality_reasons(table)[0]

    def test_an_integrity_flag_fails(self):
        table = _table(_row(), integrity_flags=["review: paraphrases the judge"])
        assert "integrity flag" in tie.quality_reasons(table)[0]

    def test_a_table_that_was_not_checked_fails(self):
        assert (
            "did not run"
            in (tie.quality_reasons(_table(_row(), integrity_checked=False))[0])
        )

    def test_no_row_fails(self):
        assert tie.quality_reasons(_table()) == ["no quality row was compared"]

    def test_a_row_that_cannot_be_pooled_fails(self):
        row = _row().model_copy(
            update={"fail_to_pass": None, "pass_to_fail": None, "score_type": "custom"}
        )
        assert "cannot be pooled" in tie.quality_reasons(_table(row))[0]


# ---- "not worse" on cost and on latency ----


def _paired(
    ratio: float = 1.0, *, faster: int = 4, slower: int = 4, p: float = 1.0, **kwargs
) -> LatencyComparison:
    return LatencyComparison(
        method="paired_drive",
        split="val",
        n_items=faster + slower,
        median_ratio=ratio,
        faster_items=faster,
        slower_items=slower,
        sign_test_p=p,
        **kwargs,
    )


class TestNotWorseOnAMetric:
    def test_equal_and_better_pass(self):
        assert tie.metric_reasons("cost", _paired(1.0)) == []
        assert (
            tie.metric_reasons("cost", _paired(0.6, faster=8, slower=0, p=0.01)) == []
        )
        assert tie.metric_reasons("latency", _paired(1.03)) == []

    def test_not_measured_fails(self):
        assert "no paired comparison" in tie.metric_reasons("cost", None)[0]
        stored = _paired().model_copy(update={"method": "eval_runs"})
        # The stored eval runs are information, never this verdict.
        assert "no paired comparison" in tie.metric_reasons("cost", stored)[0]

    def test_an_incomplete_pass_fails(self):
        assert (
            "incomplete"
            in (tie.metric_reasons("latency", _paired(0.9, incomplete=True))[0])
        )

    def test_clearly_worse_fails(self):
        worse = _paired(1.02, faster=0, slower=8, p=0.008)
        assert tie.clearly_worse(worse)
        assert "clearly worse" in tie.metric_reasons("latency", worse)[0]
        assert tie.clearly_worse(_paired(1.0, p90_regressed=True))

    def test_a_ratio_over_the_band_fails(self):
        (reason,) = tie.metric_reasons("cost", _paired(1.10))
        assert "above 1.03" in reason


# ---- the train side ----


class TestTheTrainSide:
    def test_a_keep_arm_is_not_held_to_the_gain_rules(self):
        defaults = default_stop_rules("quality", full=True, residual=True)
        assert {"futility", "residual"} <= {r.kind for r in defaults}
        kept = tie.keep_arm_rules(defaults)
        assert {r.kind for r in kept} == {"invalid_output_rate", "eval_metric"}

    def test_no_gain_on_train_passes_the_tie_rule(self):
        verdict = tie.train_verdict(fix_item(), [_row()], 0.95)
        assert verdict.ok and verdict.reasons == []

    def test_a_loss_on_train_fails_it(self):
        verdict = tie.train_verdict(fix_item(), [_row(broke=1)], 0.95)
        assert not verdict.ok

    def test_an_unmeasured_primary_target_fails_it(self):
        verdict = tie.train_verdict(fix_item(), [_row("eval_2")], 0.95)
        assert "has no measured row" in verdict.reasons[0]

    def test_low_coverage_fails_it(self):
        row = _row().model_copy(update={"coverage": 0.5})
        assert "coverage" in tie.train_verdict(fix_item(), [row], 0.95).reasons[0]

    def test_the_rule_text_names_the_technique_and_no_number_of_the_run(self):
        text = tie.tie_rule_text("t-keep")
        assert "`t-keep`" in text and "NOT" in text
        assert "When the arm improves its target, judge it as any other arm" in text
        assert " val " not in text and not any(c.isdigit() for c in text)


# ---- the choice ----


def test_among_ties_the_higher_net_then_the_cheaper_wins():
    low = _table(_row()).model_copy(update={"rc_id": "rc_a", "cost": _paired(0.5)})
    high = _table(_row(fixed=1)).model_copy(update={"rc_id": "rc_b"})
    assert tie.pick_winner([low, high]).rc_id == "rc_b"
    dear = _table(_row()).model_copy(update={"rc_id": "rc_c", "cost": _paired(0.9)})
    assert tie.pick_winner([dear, low]).rc_id == "rc_a"


# ---- whole waves against the fakes ----

BASE_VAL = [1.0, 1.0, 1.0, 1.0, 0.0, 0.0, 1.0, 1.0]
TIE_VAL = list(BASE_VAL)
SWAP_VAL = [0.0, 1.0, 1.0, 1.0, 1.0, 0.0, 1.0, 1.0]  # one fixed, one broke
LOSS_VAL = [0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 1.0, 1.0]  # one broke
GAIN_VAL = [1.0] * 8
# Four items differ (two fixed, two broke): the gain test can judge it, and
# it shows no gain. The agent ranks such a candidate.
SWAP4_VAL = [0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]


def _planned_item(item_id: str, technique_id: str | None, **kwargs):
    item = fix_item(item_id, **kwargs)
    item.work.technique_id = technique_id  # type: ignore[union-attr]
    return item


def _tie_ctx(
    tmp_path: Path,
    *,
    technique_id: str | None = "t-keep",
    cand_val: list[float] | None = TIE_VAL,
    train_gain: bool = True,
    cand_ms: float = 1000.0,
    cand_cost: float = 0.001,
    gate_agent: str = "auto",
    project: Path | None = None,
    planned: str | None = "same",
    policy_hypotheses: list[PolicyHypothesis] | None = None,
):
    """One wave under the quality objective: a fix arm whose build names
    `technique_id`, measured on train, then the val gate. `cand_val`: the
    candidate's val scores against `BASE_VAL` (None: its val fill fails).
    `train_gain`: the arm fixes the baseline's one train failure, or changes
    nothing on train. `planned`: the technique the plan names (default: the
    one the build names). The drives of the paired pass take `cand_ms` and cost
    `cand_cost`, against 1000 ms and $0.001 for the baseline."""
    ctx = make_ctx(gate_agent=gate_agent)
    ctx.knowledge_base = _knowledge(tmp_path)
    ctx.target = ctx.target.model_copy(
        update={"project_path": str(project or _project(tmp_path))}
    )
    kiln = ctx.kiln
    seed_baseline(kiln)
    seed_active_eval(kiln)
    seed_issue(kiln)
    base_train = [0.0] + [1.0] * 7
    cand_train = [1.0] * 8 if train_gain else base_train
    kiln.results[("eval_1", "rc_base", "train")] = [
        make_run(f"train{n}", accuracy=v) for n, v in enumerate(base_train)
    ]
    kiln.pending[("eval_1", "rc_cand", "train")] = [
        make_run(f"train{n}", accuracy=v) for n, v in enumerate(cand_train)
    ]
    kiln.pending[("eval_1", "rc_base", "val")] = [
        make_run(f"v{n}", accuracy=v) for n, v in enumerate(BASE_VAL)
    ]
    if cand_val is not None:
        kiln.pending[("eval_1", "rc_cand", "val")] = [
            make_run(f"v{n}", accuracy=v) for n, v in enumerate(cand_val)
        ]
    kiln.run_configs = [_rc("rc_base"), _rc("rc_cand")]

    def handler(body: dict) -> dict:
        base = body.get("task_run_config_id") == "rc_base"
        text = body.get("plaintext_input") or ""
        return {
            "id": "r",
            "usage": {
                "total_llm_latency_ms": (1000.0 if base else cand_ms) + len(text),
                "cost": 0.001 if base else cand_cost,
            },
            "output": {"output": "ok"},
        }

    kiln.run_handler = handler
    d = ctx.dispatch
    item = _planned_item("w1-1", technique_id if planned == "same" else planned)
    item.policy_hypotheses = policy_hypotheses or []
    d.queue("batch_plan", ok(make_plan(item)), ok(make_plan(loop_exit="done")))
    d.queue(
        "create_experiment_rc",
        ok(
            RcBuildResult(
                rc_id="rc_cand", build_notes="built", technique_id=technique_id
            )
        ),
    )
    d.queue("analyze_experiment_results", ok(make_result()))
    return ctx


def _not_significant(ctx) -> None:
    """The fake statistics answer p=0.03 for every pair. A loss of one item
    in eight is not significant on a real McNemar test."""
    ctx.kiln.mcnemar_response["p_exact"] = 0.5


def _events(ctx, kind: str) -> list[dict]:
    return [f for k, f in ctx.log.events if k == kind]


def _promoted(ctx) -> bool:
    return "rc_rc_cand" in ctx.kiln.memories["mem_baseline"]["tags"]


def _experiment_overview(ctx) -> str:
    (record,) = [
        m for m in ctx.kiln.memories.values() if "experiment" in (m.get("tags") or [])
    ]
    return record["overview"]


def _final_decision(ctx) -> PromotionDecision:
    return _events(ctx, "promotion")[-1]["decision"]


async def test_a_tie_with_keep_it_is_promoted_on_design_grounds(tmp_path):
    ctx = _tie_ctx(tmp_path)
    await orchestrate(ctx, "", timeout_mins=180)
    assert _promoted(ctx)
    decided = _final_decision(ctx)
    assert (decided.grounds, decided.technique_id) == ("design", "t-keep")
    assert decided.rationale.startswith("design grounds (tie): technique `t-keep`")
    assert ctx.tie_promotions == 1
    # One `promotion` event for the gate, as for any other gate.
    assert len(_events(ctx, "promotion")) == 1
    (check,) = _events(ctx, "tie_check")
    assert check["not_worse"] is True and check["reasons"] == []
    (named,) = _events(ctx, "technique_named")
    assert (named["technique_id"], named["stance"]) == ("t-keep", "keep")


async def test_the_evidence_step_ran_first_and_chose_no_winner(tmp_path):
    ctx = _tie_ctx(tmp_path)
    await orchestrate(ctx, "", timeout_mins=180)
    (rule,) = _events(ctx, "promotion_rule")
    assert rule["decision"].winner_rc_id is None
    # 0 of 8 val items differ: the gain test says "unverified", and the tie
    # test judges the candidate (tie wins).
    assert "unverified" in rule["decision"].rationale
    (promo,) = _events(ctx, "tie_promotion")
    assert "unverified" in promo["evidence_rationale"]
    assert _promoted(ctx)


async def test_a_swap_with_a_net_of_zero_is_a_tie(tmp_path):
    ctx = _tie_ctx(tmp_path, cand_val=SWAP_VAL)
    await orchestrate(ctx, "", timeout_mins=180)
    assert _promoted(ctx) and _final_decision(ctx).grounds == "design"


@pytest.mark.parametrize(
    "technique_id",
    ["t-move", "t-depends", "t-dormant", "t-tools", "not-a-document", None],
)
async def test_a_tie_with_any_other_phrase_is_not_promoted(tmp_path, technique_id):
    ctx = _tie_ctx(tmp_path, technique_id=technique_id)
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    assert _final_decision(ctx).winner_rc_id is None
    assert not _events(ctx, "tie_check")  # the test is for "Keep it." only
    assert "REJECTED AT VAL" in _experiment_overview(ctx)
    # No paired pass was paid for.
    assert not _events(ctx, "speed_result")


async def test_a_small_loss_is_not_a_tie(tmp_path):
    ctx = _tie_ctx(tmp_path, cand_val=LOSS_VAL)
    _not_significant(ctx)
    await orchestrate(ctx, "", timeout_mins=180)
    assert not _promoted(ctx)
    (check,) = _events(ctx, "tie_check")
    assert check["not_worse"] is False
    assert (
        "lost 1.0 net item(s) of 8, over its noise allowance of 0"
        in (check["reasons"][0])
    )
    assert "REJECTED AT VAL" in _experiment_overview(ctx)
    # Quality failed, so the paired pass was not paid for.
    assert not _events(ctx, "speed_result")
    assert ctx.tie_promotions == 0


async def test_a_loss_inside_the_measured_noise_is_still_a_net_loss(tmp_path):
    ctx = _tie_ctx(tmp_path, cand_val=LOSS_VAL)
    _not_significant(ctx)
    ctx.train_noise = [_noise(items=8, changed=1)]
    await orchestrate(ctx, "", timeout_mins=180)
    assert not _promoted(ctx)
    # The row is inside its allowance of 1; the pooled net of -1 is not.
    (check,) = _events(ctx, "tie_check")
    (reason,) = check["reasons"]
    assert reason.startswith("quality is worse on balance: -1.0")


async def test_a_candidate_with_a_val_hole_is_not_promoted_and_not_judged(tmp_path):
    ctx = _tie_ctx(tmp_path, cand_val=None)
    ctx.kiln.job_behaviors[("eval_1", "rc_cand", "val")] = ["fail", "fail"]
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    assert _events(ctx, "val_fill_failed")
    assert not _events(ctx, "tie_promotion")
    # A hole is not a verdict: the tie step stamps nothing.
    assert "REJECTED AT VAL" not in _experiment_overview(ctx)
    assert "PROMOTED" not in _experiment_overview(ctx)


async def test_a_dearer_candidate_is_not_a_tie(tmp_path):
    ctx = _tie_ctx(tmp_path, cand_cost=0.002)
    await orchestrate(ctx, "", timeout_mins=180)
    assert not _promoted(ctx)
    (check,) = _events(ctx, "tie_check")
    assert check["reasons"][0].startswith("cost: clearly worse on val")


async def test_a_slower_candidate_is_not_a_tie(tmp_path):
    ctx = _tie_ctx(tmp_path, cand_ms=1500.0)
    await orchestrate(ctx, "", timeout_mins=180)
    assert not _promoted(ctx)
    (check,) = _events(ctx, "tie_check")
    assert check["reasons"][0].startswith("latency: clearly worse on val")


async def test_a_cheaper_and_faster_candidate_is_a_tie(tmp_path):
    ctx = _tie_ctx(tmp_path, cand_ms=600.0, cand_cost=0.0005)
    await orchestrate(ctx, "", timeout_mins=180)
    assert _promoted(ctx)
    rationale = _final_decision(ctx).rationale
    assert "cost x0.50" in rationale and "latency x0." in rationale
    # The paired pass is real spend, and it is booked.
    assert [f for f in _events(ctx, "spend") if f.get("source") == "latency_drives"]


async def test_no_drivable_val_input_is_no_tie(tmp_path):
    empty = tmp_path / "empty"
    (empty / "tasks" / "t1 - T").mkdir(parents=True)
    ctx = _tie_ctx(tmp_path, project=empty)
    await orchestrate(ctx, "", timeout_mins=180)
    assert not _promoted(ctx)
    (check,) = _events(ctx, "tie_check")
    assert "cost: no paired comparison on val" in check["reasons"]
    assert "latency: no paired comparison on val" in check["reasons"]


async def test_a_run_makes_one_promotion_on_a_tie(tmp_path):
    assert tie.MAX_TIE_PROMOTIONS == 1
    ctx = _tie_ctx(tmp_path)
    ctx.tie_promotions = 1  # the run already made one
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    (check,) = _events(ctx, "tie_check")
    assert check["not_worse"] is False
    assert "already made 1 promotion(s) on a tie" in check["reasons"][0]
    assert not _events(ctx, "speed_result")
    assert ctx.tie_promotions == 1


async def test_a_real_gain_is_promoted_on_evidence_as_before(tmp_path):
    ctx = _tie_ctx(tmp_path, gate_agent="always")
    # Three baseline failures fixed: enough items differ for a verdict.
    ctx.kiln.pending[("eval_1", "rc_base", "val")] = [
        make_run(f"v{n}", accuracy=v)
        for n, v in enumerate([0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0])
    ]
    ctx.kiln.pending[("eval_1", "rc_cand", "val")] = [
        make_run(f"v{n}", accuracy=v) for n, v in enumerate(GAIN_VAL)
    ]
    ctx.dispatch.queue("promote_best", decision("rc_cand", "+25% on val"))
    await orchestrate(ctx, "g", timeout_mins=180)
    assert _promoted(ctx)
    assert _final_decision(ctx).grounds == "evidence"
    assert not _events(ctx, "tie_check") and ctx.tie_promotions == 0
    # A promotion on evidence closes the issue of the fix.
    assert ctx.kiln.memories["issue_1"]["overview"].startswith("FIXED:")


def _policy_hypothesis(
    question="Which receipt format applies?", ids=("train0", "train1")
):
    return PolicyHypothesis(
        question=question,
        interpretation="Group receipts by delivery date.",
        train_evidence="Comparable delivered and cancelled cases distinguish the date used.",
        train_item_ids=list(ids),
    )


def _policy_ctx(tmp_path, hypotheses, *, gain=True):
    ctx = _tie_ctx(
        tmp_path, cand_val=GAIN_VAL if gain else TIE_VAL, policy_hypotheses=hypotheses
    )
    ctx.policy_train_ids = frozenset({"train0", "train1"})
    if gain:
        ctx.kiln.pending[("eval_1", "rc_base", "val")] = [
            make_run(f"v{n}", accuracy=v) for n, v in enumerate([0.0] * 5 + [1.0] * 3)
        ]
    return ctx


@pytest.mark.parametrize(
    "status, promoted",
    [
        ("supported", True),
        ("conflicts_with_owner", False),
        ("insufficient_evidence", False),
        (None, False),
    ],
)
async def test_provisional_policy_winner_requires_review_of_every_question(
    tmp_path, status, promoted
):
    first = _policy_hypothesis()
    second = _policy_hypothesis("Which timezone controls the delivery date?")
    ctx = _policy_ctx(tmp_path, [first, second])
    reviews = {first.question: "supported"}
    if status:
        reviews[second.question] = status
    ctx.dispatch.queue("promote_best", decision("rc_cand", policy_reviews=reviews))
    await orchestrate(ctx, "Keep all receipt fields.", timeout_mins=180)
    (request,) = ctx.dispatch.calls_to("promote_best")
    assert request.use_train_labels_for_open_questions
    assert request.guidance == "Keep all receipt fields."
    assert request.candidates[0].policy_hypotheses == [first, second]
    assert _promoted(ctx) is promoted
    assert not [m for m in ctx.kiln.memories.values() if "owner_question" in m["tags"]]


@pytest.mark.parametrize(
    "opt_in, ids",
    [
        (False, ("train0", "train1")),
        (True, ("train0", "v0")),
        (True, ("train0", "train0")),
    ],
)
@pytest.mark.parametrize("promotion_candidate", [False, True])
async def test_policy_experiment_needs_permission_and_distinct_train_sources(
    tmp_path, opt_in, ids, promotion_candidate
):
    ctx = _policy_ctx(tmp_path, [_policy_hypothesis(ids=ids)])
    plan = ctx.dispatch.queues["batch_plan"][0].data
    plan.items[0].promotion_candidate = promotion_candidate
    ctx.use_train_labels_for_open_questions = opt_in
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not ctx.dispatch.calls_to("promote_best")
    assert not _promoted(ctx)
    assert _events(ctx, "policy_experiment_dropped")
    assert not ctx.dispatch.calls_to("create_experiment_rc")
    assert not ctx.dispatch.calls_to("analyze_experiment_results")
    assert not [m for m in ctx.kiln.memories.values() if "experiment" in m["tags"]]


async def test_direct_item_execution_cannot_build_an_unauthorized_policy_hypothesis(
    tmp_path,
):
    from kiln_harness_tuner.items import execute_plan_item
    from kiln_harness_tuner.schemas import BaselineRef

    ctx = _policy_ctx(tmp_path, [_policy_hypothesis()])
    ctx.use_train_labels_for_open_questions = False
    item = ctx.dispatch.queues["batch_plan"][0].data.items[0]
    item.promotion_candidate = False
    outcome = await execute_plan_item(ctx, item, BaselineRef(rc_id="rc_base"), [], 1)
    assert outcome.status == "abandoned"
    assert not ctx.dispatch.calls_to("create_experiment_rc")
    assert not [m for m in ctx.kiln.memories.values() if "experiment" in m["tags"]]


async def test_policy_refusal_keeps_unrelated_experiments(tmp_path):
    ctx = _policy_ctx(tmp_path, [_policy_hypothesis(ids=("train0", "v0"))])
    plan = ctx.dispatch.queues["batch_plan"][0].data
    plan.items.append(_planned_item("w1-2", "t-keep"))
    ctx.dispatch.queue("promote_best", decision(None))
    await orchestrate(ctx, "g", timeout_mins=180)
    assert [r.item.id for r in ctx.dispatch.calls_to("create_experiment_rc")] == [
        "w1-2"
    ]
    assert [r.item.id for r in ctx.dispatch.calls_to("analyze_experiment_results")] == [
        "w1-2"
    ]


async def test_a_tie_cannot_promote_an_unanswered_policy_experiment(tmp_path):
    ctx = _policy_ctx(tmp_path, [_policy_hypothesis()], gain=False)
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    assert not ctx.dispatch.calls_to("promote_best")
    assert ctx.tie_promotions == 0


@pytest.mark.parametrize("opt_in", [False, True])
async def test_promotion_receives_the_same_saved_answers_and_open_questions_as_planning(
    tmp_path, opt_in
):
    from test_owner_questions import question

    from kiln_harness_tuner.schemas import OwnerDecision

    ctx = _policy_ctx(tmp_path, [])
    ctx.gate_agent = "always"
    ctx.use_train_labels_for_open_questions = opt_in
    await ctx.memory.record_owner_answer(
        OwnerDecision(
            question=question(),
            status="answered",
            answer="Leave both texts as they are",
            answer_kind="option",
        )
    )
    await ctx.memory.record_owner_question(
        question("Which timezone controls the delivery date?")
    )
    ctx.dispatch.queue("promote_best", decision(None, blocked_on="unanswered"))
    await orchestrate(ctx, "Keep all receipt fields.", timeout_mins=180)
    (gate,) = ctx.dispatch.calls_to("promote_best")
    planner = ctx.dispatch.calls_to("batch_plan")[0]
    assert gate.use_train_labels_for_open_questions is opt_in
    assert gate.owner_answers == planner.owner_answers
    assert gate.owner_answers[0].answer == "Leave both texts as they are"
    assert gate.open_owner_questions == planner.open_owner_questions
    assert (
        gate.open_owner_questions[0].question
        == "Which timezone controls the delivery date?"
    )
    assert not _promoted(ctx)


async def test_a_declared_hypothesis_cannot_replace_an_existing_owner_answer(tmp_path):
    from test_owner_questions import question

    from kiln_harness_tuner.schemas import OwnerDecision

    prior = question()
    ctx = _policy_ctx(tmp_path, [_policy_hypothesis(prior.question)])
    await ctx.memory.record_owner_answer(
        OwnerDecision(
            question=prior,
            status="answered",
            answer="Leave both texts as they are",
            answer_kind="option",
        )
    )
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not ctx.dispatch.calls_to("promote_best")
    assert not _promoted(ctx)
    assert "already answered" in _events(ctx, "policy_experiment_dropped")[0]["reason"]
    assert not ctx.dispatch.calls_to("create_experiment_rc")
    assert not ctx.dispatch.calls_to("analyze_experiment_results")


async def test_a_promotion_on_a_tie_closes_no_issue(tmp_path):
    ctx = _tie_ctx(tmp_path)
    await orchestrate(ctx, "", timeout_mins=180)
    assert _promoted(ctx)
    assert not ctx.kiln.memories["issue_1"]["overview"].startswith("FIXED:")
    # The train-visible stamp is the same as for any promotion.
    overview = _experiment_overview(ctx)
    assert "— PROMOTED" in overview and "design" not in overview.lower()
    # The val record carries the mark; the baseline record carries no number.
    (val,) = [m for m in ctx.kiln.memories.values() if "val" in (m.get("tags") or [])]
    assert "design grounds (tie)" in val["content"]
    assert "design" not in ctx.kiln.memories["mem_baseline"]["overview"]


async def test_the_agent_says_no_winner_and_code_settles_the_tie(tmp_path):
    ctx = _tie_ctx(tmp_path, gate_agent="always", cand_val=SWAP4_VAL)
    ctx.dispatch.queue("promote_best", decision(None, "nothing moved on val"))
    await orchestrate(ctx, "", timeout_mins=180)
    assert _promoted(ctx)
    assert _final_decision(ctx).grounds == "design"
    # The agent saw the stance of the candidate, as information.
    (table,) = ctx.dispatch.calls_to("promote_best")[0].candidates
    assert table.tie is not None
    assert (table.tie.technique_id, table.tie.stance) == ("t-keep", "keep")
    (promo,) = _events(ctx, "tie_promotion")
    assert promo["evidence_rationale"] == "nothing moved on val"


async def test_no_agent_promotes_on_a_tie(tmp_path):
    """An agent that sets `grounds: design` and names a winner gets a
    promotion on evidence, checked as any other. It cannot use the tie."""
    ctx = _tie_ctx(tmp_path, gate_agent="always", technique_id="t-move")
    ctx.dispatch.queue(
        "promote_best",
        decision("rc_cand", "a tie", grounds="design", technique_id="t-keep"),
    )
    await orchestrate(ctx, "g", timeout_mins=180)
    decided = _final_decision(ctx)
    assert (decided.grounds, decided.technique_id) == ("evidence", None)
    assert ctx.tie_promotions == 0


async def test_a_gate_held_on_a_constraint_is_not_settled_by_a_tie(tmp_path):
    ctx = _tie_ctx(tmp_path, gate_agent="always", cand_val=SWAP4_VAL)
    ctx.dispatch.queue(
        "promote_best", decision(None, "blocked on c1", blocked_on="constraint_1")
    )
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    assert not _events(ctx, "tie_check")


# ---- how a tie reaches the gate ----


async def test_a_keep_arm_with_no_train_gain_reaches_the_gate(tmp_path):
    ctx = _tie_ctx(tmp_path, train_gain=False)
    await orchestrate(ctx, "", timeout_mins=180)
    (train,) = _events(ctx, "tie_train_rule")
    assert train["rule_ok"] is True
    # The gain test cannot judge it (no item differs); the tie rule does.
    assert train["gain_rule_reasons"]
    (rule,) = _events(ctx, "success_rule")
    assert rule["rule_ok"] is True and rule["on_tie"] is True
    # The analyzer was told the rule of this arm.
    (analysis,) = ctx.dispatch.calls_to("analyze_experiment_results")
    assert "`t-keep`" in analysis.tie_rule
    assert _promoted(ctx) and _final_decision(ctx).grounds == "design"


@pytest.mark.parametrize("technique_id", ["t-move", "t-depends", None])
async def test_any_other_arm_with_no_train_gain_never_reaches_the_gate(
    tmp_path, technique_id
):
    ctx = _tie_ctx(tmp_path, technique_id=technique_id, train_gain=False)
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    assert not _events(ctx, "gate_fills_planned")
    assert not _events(ctx, "tie_train_rule")
    assert not [j for j in ctx.kiln.job_invocations if j[2] == "val"]


async def test_an_arm_with_a_gain_is_not_given_the_tie_rule(tmp_path):
    ctx = _tie_ctx(tmp_path, technique_id="t-move")
    await orchestrate(ctx, "g", timeout_mins=180)
    (analysis,) = ctx.dispatch.calls_to("analyze_experiment_results")
    assert analysis.tie_rule is None


async def test_after_the_limit_a_keep_arm_is_held_to_a_gain_again(tmp_path):
    ctx = _tie_ctx(tmp_path, train_gain=False)
    ctx.tie_promotions = 1
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _events(ctx, "gate_fills_planned")
    assert not _events(ctx, "tie_train_rule")


async def test_the_analyzer_can_still_veto_a_keep_arm(tmp_path):
    ctx = _tie_ctx(tmp_path, train_gain=False)
    ctx.dispatch.queues["analyze_experiment_results"].clear()
    ctx.dispatch.queue(
        "analyze_experiment_results",
        ok(make_result(successful=False, veto_reason="other")),
    )
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _events(ctx, "gate_fills_planned")


async def test_a_missed_prediction_does_not_hold_back_a_keep_arm(tmp_path):
    ctx = _tie_ctx(tmp_path, train_gain=False)
    ctx.dispatch.queues["analyze_experiment_results"].clear()
    ctx.dispatch.queue(
        "analyze_experiment_results",
        ok(make_result(successful=False, veto_reason="prediction_miss")),
    )
    await orchestrate(ctx, "", timeout_mins=180)
    assert _events(ctx, "veto_overridden")
    assert _events(ctx, "gate_fills_planned")
    assert _promoted(ctx)


@pytest.mark.parametrize(
    ("planned", "why"),
    [(None, "the plan named no technique"), ("t-move", "the plan named 't-move'")],
)
async def test_the_plan_and_the_build_must_name_the_same_technique(
    tmp_path, planned, why
):
    ctx = _tie_ctx(tmp_path, planned=planned, train_gain=False)
    await orchestrate(ctx, "g", timeout_mins=180)
    (named,) = _events(ctx, "technique_named")
    assert named["stance"] is None and why in named["note"]
    assert not _events(ctx, "gate_fills_planned")


def test_the_agreed_stance_needs_both_ids(tmp_path):
    base = _knowledge(tmp_path)
    assert tie.agreed_stance(base, "t-keep", "t-keep", "prompt").keep
    assert tie.agreed_stance(base, "t-keep", None, "prompt").stance is None
    assert tie.agreed_stance(base, None, "t-keep", "prompt").stance is None
    assert tie.agreed_stance(base, " t-keep ", "t-keep", "prompt").keep
    long = "x" * 500
    assert len(tie.agreed_stance(base, long, long, "prompt").technique_id) == 60


async def test_a_keep_arm_that_is_worse_on_train_says_so(tmp_path):
    ctx = _tie_ctx(tmp_path, train_gain=False)
    _not_significant(ctx)
    ctx.kiln.pending[("eval_1", "rc_cand", "train")] = [
        make_run(f"train{n}", accuracy=v) for n, v in enumerate([0.0, 0.0] + [1.0] * 6)
    ]
    await orchestrate(ctx, "g", timeout_mins=180)
    (rule,) = _events(ctx, "success_rule")
    assert not rule["rule_ok"]
    assert rule["reasons"][0].startswith("not worse on train: no — ")
    assert any(r.startswith("no gain either: ") for r in rule["reasons"])


def _two_candidates(ctx, other_val: list[float], other_technique: str) -> None:
    """Replace the plan of `_tie_ctx` with two arms: `w1-1`, a "Keep it."
    arm (rc_cand), and `w1-2`, an arm on `other_technique` (rc_other) whose
    val scores are `other_val`."""
    kiln, d = ctx.kiln, ctx.dispatch
    d.queues["batch_plan"].clear()
    d.queues["create_experiment_rc"].clear()
    d.queue(
        "batch_plan",
        ok(
            make_plan(
                _planned_item("w1-1", "t-keep"),
                _planned_item("w1-2", other_technique, issue_memory_id="issue_2"),
            )
        ),
        ok(make_plan(loop_exit="done")),
    )
    seed_issue(kiln, "issue_2")

    def build(req):
        mine = req.item.id == "w1-1"
        return ok(
            RcBuildResult(
                rc_id="rc_cand" if mine else "rc_other",
                build_notes="built",
                technique_id="t-keep" if mine else other_technique,
            )
        )

    d.queue("create_experiment_rc", build, build)
    d.queue("analyze_experiment_results", ok(make_result()))
    kiln.pending[("eval_1", "rc_other", "train")] = [
        make_run(f"train{n}", accuracy=1.0) for n in range(8)
    ]
    kiln.pending[("eval_1", "rc_other", "val")] = [
        make_run(f"v{n}", accuracy=v) for n, v in enumerate(other_val)
    ]
    kiln.run_configs.append(_rc("rc_other"))


def _same_tie_decision(ctx) -> None:
    """The one decision that every gate path must reach for the "Keep it."
    candidate rc_cand with 0 of 8 val items that differ: promoted on a tie."""
    assert _promoted(ctx)
    decided = _final_decision(ctx)
    assert (decided.winner_rc_id, decided.grounds) == ("rc_cand", "design")
    assert decided.technique_id == "t-keep"
    # It was never marked unverified (tie wins).
    for marks in _events(ctx, "gate_unverified"):
        assert "rc_cand" not in marks["unverified"]


@pytest.mark.parametrize("gate_agent", ["auto", "always"])
async def test_tie_wins_with_one_candidate(tmp_path, gate_agent):
    ctx = _tie_ctx(tmp_path, gate_agent=gate_agent)
    await orchestrate(ctx, "", timeout_mins=180)
    _same_tie_decision(ctx)
    # No agent ranks a candidate that only the tie test can judge.
    assert not ctx.dispatch.calls_to("promote_best")


async def test_tie_wins_when_every_candidate_is_thin(tmp_path):
    """Both candidates have 0 differing val items. The other one is
    unverified, exactly as on main; the "Keep it." one is judged by the tie
    test, and no agent session is paid for."""
    ctx = _tie_ctx(tmp_path, gate_agent="always")
    _two_candidates(ctx, TIE_VAL, "t-move")
    await orchestrate(ctx, "", timeout_mins=180)
    _same_tie_decision(ctx)
    assert not ctx.dispatch.calls_to("promote_best")
    (marks,) = _events(ctx, "gate_unverified")
    assert list(marks["unverified"]) == ["rc_other"]
    (recorded,) = _events(ctx, "rejection_recorded")
    assert (recorded["rc_id"], recorded["reason"]) == ("rc_other", "unverified")


async def test_tie_wins_beside_a_verified_candidate(tmp_path):
    """The other candidate has a verdict (4 items differ, no gain): the agent
    ranks it alone, picks no winner, and the tie test promotes the "Keep
    it." candidate. The loser keeps the reason of its own table."""
    ctx = _tie_ctx(tmp_path, gate_agent="always")
    _two_candidates(ctx, SWAP4_VAL, "t-move")
    ctx.dispatch.queue("promote_best", decision(None, "nothing beat the baseline"))
    await orchestrate(ctx, "", timeout_mins=180)
    _same_tie_decision(ctx)
    (call,) = ctx.dispatch.calls_to("promote_best")
    assert [t.rc_id for t in call.candidates] == ["rc_other"]
    (recorded,) = _events(ctx, "rejection_recorded")
    assert recorded["rc_id"] == "rc_other"
    assert recorded["reason"] in ("no gain", "gain not clear")


async def test_an_agent_cannot_pick_a_tie_only_candidate_on_evidence(tmp_path):
    ctx = _tie_ctx(tmp_path, gate_agent="always")
    _two_candidates(ctx, SWAP4_VAL, "t-move")
    ctx.dispatch.queue("promote_best", decision("rc_cand", "+0 on val"))
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    (blocked,) = _events(ctx, "promotion_blocked")
    assert blocked["winner_rc_id"] == "rc_cand"
    assert "unverified" in blocked["reasons"][0]


async def test_a_candidate_with_no_keep_stance_is_unverified_as_on_main(tmp_path):
    ctx = _tie_ctx(tmp_path, technique_id="t-move")
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    (marks,) = _events(ctx, "gate_unverified")
    assert "rc_cand" in marks["unverified"]
    (recorded,) = _events(ctx, "rejection_recorded")
    assert recorded["reason"] == "unverified"


# ---- an open owner question ----


def _owner_question(smell: str | None, *, answered: bool = False):
    from kiln_harness_tuner.schemas import OwnerDecision, OwnerOption, OwnerQuestion

    return OwnerDecision(
        question=OwnerQuestion(
            question="Which text wins: the prompt or the skill?",
            smell=smell,
            options=[OwnerOption(label="The prompt"), OwnerOption(label="The skill")],
        ),
        memory_id="mem_q1",
        status="answered" if answered else "open",
        answer="The prompt" if answered else "",
        answer_kind="option" if answered else None,
    )


def _store_question(ctx, decision) -> None:
    """The question as the run keeps it: a task-scope `constraint` record
    with the tag `owner_question`, `OPEN: ` until the owner answers."""
    from kiln_harness_tuner.owner_questions import (
        owner_record_content,
        owner_record_overview,
    )

    ctx.kiln.add_memory(
        owner_record_overview(decision),
        "task::t1",
        ["constraint", "owner_question"],
        content=owner_record_content(decision),
        memory_id=decision.memory_id,
    )


def _tag_issue(ctx, smell: str) -> None:
    ctx.kiln.memories["issue_1"]["tags"] = ["issue", "smell", f"smell_{smell}"]


@pytest.mark.parametrize("smell", ["conflicting-requirements", None])
async def test_an_open_owner_question_blocks_the_tie(tmp_path, smell):
    ctx = _tie_ctx(tmp_path)
    _tag_issue(ctx, "conflicting-requirements")
    _store_question(ctx, _owner_question(smell))
    await orchestrate(ctx, "", timeout_mins=180)
    assert not _promoted(ctx)
    (check,) = _events(ctx, "tie_check")
    assert check["reasons"][0].startswith("an owner question is open (mem_q1")
    (held,) = _events(ctx, "hold_recorded")
    assert held["constraint_id"] == "mem_q1"
    assert not _events(ctx, "rejection_recorded")


@pytest.mark.parametrize("infer", [True, False])
@pytest.mark.parametrize("opened", [True, False])
async def test_a_tie_honors_an_unresolved_project_hold_in_either_policy_mode(
    tmp_path, infer, opened
):
    ctx = _tie_ctx(tmp_path)
    ctx.use_train_labels_for_open_questions = infer
    ctx.kiln.add_memory(
        "OPEN: Wait for owner approval" if opened else "Owner approved deployment",
        "project",
        ["constraint"],
        memory_id="approval",
    )
    await orchestrate(ctx, "", timeout_mins=180)
    assert _promoted(ctx) is (not opened)
    if opened:
        (check,) = _events(ctx, "tie_check")
        assert "open project constraint needs review (approval:" in check["reasons"][0]


@pytest.mark.parametrize("allow", [False, True])
async def test_design_tie_requires_review_against_kickoff_guidance(tmp_path, allow):
    ctx = _tie_ctx(tmp_path)
    guidance = (
        "A design improvement that ties is allowed."
        if allow
        else "Measure candidates, but wait for my approval before promoting any new run configuration."
    )
    ctx.dispatch.queue(
        "promote_best",
        decision(None, guidance_allows_tie_rc_ids=["rc_cand"] if allow else []),
    )
    await orchestrate(ctx, guidance, timeout_mins=180)
    (review,) = ctx.dispatch.calls_to("promote_best")
    assert review.guidance == guidance
    assert [t.rc_id for t in review.candidates] == ["rc_cand"]
    assert _promoted(ctx) is allow


@pytest.mark.parametrize("hold", ["none", "project", "reviewer"])
async def test_review_veto_precedes_a_design_tie_and_its_holds(tmp_path, hold):
    ctx = _tie_ctx(tmp_path)
    item = ctx.dispatch.queues["batch_plan"][0].data.items[0]
    item.work.target_items = ["train0", "train1", "train2"]
    item.work.at_risk_items = ["train3"]
    ctx.kiln.results["eval_1", "rc_base", "train"] = [
        make_run(f"train{i}", accuracy=float(i >= 3)) for i in range(8)
    ]
    for rc, changed in (
        ("rc_base", [0] * 10 + [1] * 4),
        ("rc_cand", [1] * 10 + [0] * 4),
    ):
        values = changed + [1] * 188 + [0] * 15
        ctx.kiln.pending["eval_1", rc, "val"] = [
            make_run(f"v{i}", accuracy=v) for i, v in enumerate(values)
        ]
    if hold != "none":
        ctx.kiln.add_memory(
            "OPEN: Wait for approval", "project", ["constraint"], memory_id="approval"
        )
    ctx.dispatch.queue(
        "promote_best",
        decision(
            None,
            rejected_fix_rc_ids=["rc_cand"],
            blocked_on="approval" if hold == "reviewer" else None,
        ),
    )
    await orchestrate(ctx, "", timeout_mins=180)
    (request,) = ctx.dispatch.calls_to("promote_best")
    (table,) = request.candidates
    assert table.reviewable_fix and table.tie.stance == "keep"
    assert (table.per_eval[0].fail_to_pass, table.per_eval[0].pass_to_fail) == (10, 4)
    assert not _promoted(ctx)
    assert not _events(ctx, "tie_check") and not _events(ctx, "hold_recorded")
    (rejection,) = _events(ctx, "rejection_recorded")
    assert rejection["rc_id"] == "rc_cand"


async def test_viable_held_tie_can_be_resubmitted_after_approval(tmp_path):
    ctx = _tie_ctx(tmp_path)
    ctx.kiln.add_memory(
        "OPEN: Wait for approval", "project", ["constraint"], memory_id="approval"
    )
    _two_candidates(ctx, [0.0] * len(BASE_VAL), "t-keep")
    d = ctx.dispatch
    d.queue("promote_best", decision(None))
    d.queues["batch_plan"].pop()

    def approve_and_resubmit(request):
        (held,) = _events(ctx, "hold_recorded")
        assert (held["rc_id"], held["constraint_id"]) == ("rc_cand", "approval")
        assert (
            "HELD (constraint approval)"
            in ctx.kiln.memories[held["exp_mem_id"]]["overview"]
        )
        (loss,) = _events(ctx, "rejection_recorded")
        assert loss["rc_id"] == "rc_other"
        ctx.kiln.memories["approval"]["overview"] = "Owner approved deployment"
        retry = _planned_item("w2-1", "t-keep")
        retry.work.existing_rc_id = "rc_cand"
        return ok(make_plan(retry))

    d.queue("batch_plan", approve_and_resubmit, ok(make_plan(loop_exit="done")))
    d.queue("analyze_experiment_results", ok(make_result()))
    await orchestrate(ctx, "", timeout_mins=180)
    assert _promoted(ctx)
    assert len(d.calls_to("create_experiment_rc")) == 2


@pytest.mark.parametrize("approved", [False, True])
async def test_design_tie_respects_answered_owner_directions(tmp_path, approved):
    ctx = _tie_ctx(tmp_path)
    _tag_issue(ctx, "conflicting-requirements")
    answer = _owner_question("conflicting-requirements", answered=True)
    answer.answer = (
        "Use the prompt." if approved else "Wait for approval before promoting."
    )
    _store_question(ctx, answer)
    ctx.dispatch.queue(
        "promote_best",
        decision(None, guidance_allows_tie_rc_ids=["rc_cand"] if approved else []),
    )
    await orchestrate(ctx, "", timeout_mins=180)
    (review,) = ctx.dispatch.calls_to("promote_best")
    assert review.owner_answers[0].answer == answer.answer
    assert _promoted(ctx) is approved


async def test_an_open_question_on_another_smell_does_not_block_the_tie(tmp_path):
    ctx = _tie_ctx(tmp_path)
    _tag_issue(ctx, "conflicting-requirements")
    _store_question(ctx, _owner_question("a-long-prompt"))
    await orchestrate(ctx, "", timeout_mins=180)
    _same_tie_decision(ctx)


async def test_a_winner_code_refuses_gets_no_tie_step(tmp_path):
    ctx = _tie_ctx(tmp_path, cand_val=None, gate_agent="always")
    ctx.kiln.job_behaviors[("eval_1", "rc_cand", "val")] = ["fail", "fail"]
    ctx.dispatch.queue("promote_best", decision("rc_cand", "+9%"))
    await orchestrate(ctx, "g", timeout_mins=180)
    assert not _promoted(ctx)
    assert _events(ctx, "promotion_blocked")
    assert not _events(ctx, "tie_check")


def test_a_reused_run_config_keeps_the_stance_of_its_build():
    from kiln_harness_tuner.items import _keep_arm

    ctx = make_ctx()
    built = RcBuildResult(rc_id="rc_old", build_notes="reused")
    assert _keep_arm(ctx, fix_item(), built, reused=True) is None
    ctx.tie_stances["rc_old"] = TechniqueStance("t-keep", "keep")
    assert _keep_arm(ctx, fix_item(), built, reused=True).keep  # type: ignore[union-attr]
    ctx.tie_promotions = 1
    assert _keep_arm(ctx, fix_item(), built, reused=True) is None


@pytest.mark.parametrize("objective", ["speed", "cost"])
def test_no_keep_arm_under_speed_or_cost(objective):
    from kiln_harness_tuner.items import _keep_arm

    ctx = make_ctx()
    ctx.objective = objective
    ctx.tie_stances["rc_old"] = TechniqueStance("t-keep", "keep")
    built = RcBuildResult(rc_id="rc_old", build_notes="reused")
    assert _keep_arm(ctx, fix_item(), built, reused=True) is None


# ---- what the tie step leaves alone ----


def _outcome(item) -> ItemOutcome:
    return ItemOutcome(
        item=item,
        status="completed",
        rc_id="rc_cand",
        experiment_memory_id="mem_x",
        result=make_result(),
        infra_error=None,
    )


async def test_a_merge_has_no_stance():
    ctx = make_ctx()
    ctx.tie_stances["rc_cand"] = TechniqueStance("t-keep", "keep")
    merge = ExperimentItem(
        id="w2-1",
        type="experiment",
        evaluation_target=[EvalTarget(eval_id="eval_1")],
        promotion_candidate=True,
        work=MergeWork(
            wins=[WinRef(experiment_memory_id="mem_a", rc_id="rc_a", summary="a")]
        ),
    )
    table = _table(_row())
    candidate = GateCandidate("rc_cand", "mem_x", _outcome(merge))
    await _mark_tie_candidates(ctx, [candidate], [table], "rc_base")
    assert table.tie is None
    # The same table for a fix item gets the stance.
    ctx.owner_questions_rc_id = "rc_base"
    await _mark_tie_candidates(
        ctx,
        [GateCandidate("rc_cand", "mem_x", _outcome(fix_item()))],
        [table],
        "rc_base",
    )
    assert table.tie == TieCheck(technique_id="t-keep", stance="keep")


@pytest.mark.parametrize("objective", ["speed", "cost"])
async def test_the_speed_and_cost_objectives_have_no_tie_step(objective):
    ctx = make_ctx()
    ctx.objective = objective
    ctx.tie_stances["rc_cand"] = TechniqueStance("t-keep", "keep")
    table = _table(_row())
    candidate = GateCandidate("rc_cand", "mem_x", _outcome(fix_item()))
    await _mark_tie_candidates(ctx, [candidate], [table], "rc_base")
    assert table.tie is None
    table.tie = TieCheck(technique_id="t-keep", stance="keep")
    no_winner = PromotionDecision(
        winner_rc_id=None, winner_experiment_memory_id=None, rationale="no winner"
    )
    assert await _settle_tie(ctx, [candidate], [table], "rc_base", no_winner) is (
        no_winner
    )
    assert not _events(ctx, "tie_check")


async def test_a_decision_with_a_winner_is_left_alone():
    ctx = make_ctx()
    table = _table(_row())
    table.tie = TieCheck(technique_id="t-keep", stance="keep")
    winner = PromotionDecision(
        winner_rc_id="rc_other", winner_experiment_memory_id="mem_o", rationale="+9%"
    )
    assert await _settle_tie(ctx, [], [table], "rc_base", winner) is winner
    assert not _events(ctx, "tie_check")


# ---- a candidate whose new tool a run's usage leaves out ----

RAG_TOOL = "kiln_tool::rag::424242700001"


def _rag_rc(rc_id: str, *tools: str) -> dict:
    rc = _rc(rc_id)
    rc["run_config_properties"]["tools_config"] = {"tools": list(tools)}
    return rc


def _keep_table() -> CandidateValTable:
    table = _table(_row())
    table.tie = TieCheck(technique_id="t-keep", stance="keep")
    return table


def _no_winner() -> PromotionDecision:
    return PromotionDecision(
        winner_rc_id=None, winner_experiment_memory_id=None, rationale="no winner"
    )


def _metrics(reasons: list[str]) -> list[str]:
    return [r.split(":")[0] for r in reasons]


class TestAToolThatTheUsageLeavesOut:
    def test_added_rag_withholds_only_cost(self):
        reasons = tie.unmeasured_reasons([unmeasured.RAG])
        assert _metrics(reasons) == ["cost"]
        assert "adds or replaces a RAG tool" in reasons[0]
        assert tie.unmeasured_reasons([]) == []


async def test_a_keep_candidate_that_adds_a_rag_tool_is_not_a_tie():
    """The paired pass would read a cost and a latency that leave out each
    search, so "not worse" would rest on numbers that are too low. The tie
    is refused before that pass: no drive is paid for."""
    ctx = make_ctx()
    ctx.kiln.run_configs = [_rag_rc("rc_base"), _rag_rc("rc_cand", RAG_TOOL)]
    decision = _no_winner()
    assert await _settle_tie(ctx, [], [_keep_table()], "rc_base", decision) is decision
    (check,) = _events(ctx, "tie_check")
    assert check["not_worse"] is False
    assert _metrics(check["reasons"]) == ["cost"]
    assert all("RAG" in r for r in check["reasons"])
    assert ctx.kiln.run_posts == []


@pytest.mark.parametrize("complete_cost", [True, False])
async def test_added_sub_agent_can_win_on_a_tie_with_complete_paired_metrics(
    tmp_path, complete_cost
):
    from test_sub_agents import _run, _sub_agent_arm, _tool_message

    ctx = _sub_agent_arm(tmp_path, called=True)

    def drive(body):
        candidate = body["task_run_config_id"] == "rc_new"
        usage = {"cost": 0.004, "cost_complete": True} if complete_cost else None
        run = (
            _run(_tool_message(usage=usage), cost=0.01)
            if candidate
            else _run(cost=0.05)
        )
        run["usage"]["subject_elapsed_ms"] = 100 if candidate else 200
        return run

    ctx.kiln.run_handler = drive
    table = _keep_table().model_copy(update={"rc_id": "rc_new"})
    decision = await _settle_tie(ctx, [], [table], "rc_base", _no_winner())
    assert table.latency.clearly_faster
    assert bool(decision.winner_rc_id) is complete_cost
    assert table.tie.not_worse is complete_cost


@pytest.mark.parametrize(
    "graph", ["nested", "wrapper", "unknown_candidate", "unknown_parent", "shared"]
)
async def test_reachable_retrieval_controls_tie_cost_and_preserves_elapsed_speed(
    tmp_path, graph
):
    from test_sub_agents import (
        SERVER,
        SUB_RC,
        SUB_RUN,
        SUB_TASK,
        _run,
        _sub_agent_arm,
        _tool_message,
    )

    from kiln_harness_tuner.analysis import ScoreSpec
    from kiln_harness_tuner.orchestrator import _speed_val_pass

    ctx = _sub_agent_arm(tmp_path, called=True)
    wrapper = "kiln_tool::code::search_wrapper"
    ctx.kiln.code_tools = [{"id": "search_wrapper", "tool_allowlist": [RAG_TOOL]}]
    ctx.kiln.add_sub_agent(
        SERVER, SUB_TASK, SUB_RC, tools=[wrapper if graph == "wrapper" else RAG_TOOL]
    )
    if graph == "unknown_candidate":
        ctx.kiln.sub_tasks[SUB_TASK]["run_configs"] = []
    if graph in ("unknown_parent", "shared"):
        baseline_tools = (
            ["kiln_tool::code::missing"] if graph == "unknown_parent" else [RAG_TOOL]
        )
        ctx.kiln.run_configs[0]["run_config_properties"]["tools_config"] = {
            "tools": baseline_tools
        }

    ctx.kiln.task_runs[SUB_RUN]["trace"] = [
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "s",
                    "type": "function",
                    "function": {"name": "search", "arguments": "{}"},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "s", "content": "retrieved document"},
    ]

    def drive(body):
        candidate = body["task_run_config_id"] == "rc_new"
        run = (
            _run(_tool_message(usage={"cost": 0.004, "cost_complete": True}), cost=0.01)
            if candidate
            else _run(cost=0.05)
        )
        run["usage"]["subject_elapsed_ms"] = 100 if candidate else 200
        return run

    ctx.kiln.run_handler = drive
    table = _keep_table().model_copy(update={"rc_id": "rc_new"})
    decision = await _settle_tie(ctx, [], [table], "rc_base", _no_winner())
    if graph == "shared":
        assert decision.winner_rc_id == "rc_new"
    else:
        assert decision.winner_rc_id is None
        assert not ctx.kiln.run_posts
        assert _metrics(table.tie.reasons) == ["cost"]
        assert (
            "could not be verified" if graph.startswith("unknown") else "RAG"
        ) in table.tie.reasons[0]
        await _speed_val_pass(ctx, [table], "rc_base")
    assert table.latency.clearly_faster
    assert (table.cost is not None) == (graph == "shared")

    def stored(rc):
        run = drive({"task_run_config_id": rc})
        return [
            {
                **make_run(str(i), accuracy=1),
                "task_run_config_id": rc,
                "task_run_usage": run["usage"],
                "task_run_trace": run["trace"],
            }
            for i in range(8)
        ]

    rows, holes = await ctx.analyzer.compare_rows(
        eval_id="eval_1",
        specs=[
            ScoreSpec(key="accuracy", type="pass_fail", direction="higher_is_better")
        ],
        candidate_runs=stored("rc_new"),
        baseline_runs=stored("rc_base"),
        baseline_rc_id="rc_base",
        compared_to="parent",
        split="val",
    )
    assert not holes and rows[0].latency.n_items == 8
    assert (rows[0].cost is not None) == (graph == "shared")


async def test_cost_objective_stops_before_driving_new_retrieval_in_a_sub_agent(
    tmp_path,
):
    from test_sub_agents import BASELINE, SERVER, SUB_RC, SUB_TASK, _sub_agent_arm

    from kiln_harness_tuner.items import execute_plan_item

    ctx = _sub_agent_arm(tmp_path, called=True)
    ctx.kiln.add_sub_agent(SERVER, SUB_TASK, SUB_RC, tools=[RAG_TOOL])
    ctx.objective = "cost"
    outcome = await execute_plan_item(ctx, fix_item(), BASELINE, ["rc_base"], 1)
    assert outcome.status == "dead_end"
    assert "cannot win on cost" in _events(ctx, "not_measured")[0]["line"]
    assert not ctx.kiln.run_posts


async def test_a_rag_tool_that_the_baseline_has_too_is_not_a_reason():
    """Both sides then leave out the same searches: the comparison is as
    fair as any other, and the tie test goes on to it."""
    ctx = make_ctx()
    ctx.kiln.run_configs = [
        _rag_rc("rc_base", RAG_TOOL),
        _rag_rc("rc_cand", RAG_TOOL),
    ]
    await _settle_tie(ctx, [], [_keep_table()], "rc_base", _no_winner())
    (check,) = _events(ctx, "tie_check")
    assert not any("not measured" in r for r in check["reasons"])


async def test_a_tie_is_refused_when_the_run_configs_cannot_be_read():
    ctx = make_ctx()
    real = ctx.kiln.call

    async def call(method, url_path, *args, **kwargs):
        if url_path.endswith("/run_configs"):
            raise KilnAPIError(method, url_path, 503, {"detail": "down"})
        return await real(method, url_path, *args, **kwargs)

    ctx.kiln.call = call
    decision = _no_winner()
    assert await _settle_tie(ctx, [], [_keep_table()], "rc_base", decision) is decision
    (check,) = _events(ctx, "tie_check")
    assert check["not_worse"] is False
    assert check["reasons"][0].startswith(
        "cost and latency: the run configs could not be read"
    )
    assert ctx.kiln.run_posts == []


# ---- what a finished run shows ----


async def test_the_displays_and_the_report_mark_the_promotion(tmp_path):
    from kiln_harness_tuner.ui import SETUP_LINE_EVENTS, own_line

    ctx = _tie_ctx(tmp_path)
    await orchestrate(ctx, "", timeout_mins=180)
    (check,) = _events(ctx, "tie_check")
    (promo,) = _events(ctx, "tie_promotion")
    assert {"tie_check", "tie_promotion"} <= SETUP_LINE_EVENTS
    assert own_line("tie_check", check) == "tie check rc_cand (t-keep): not worse"
    assert own_line("tie_promotion", promo).startswith("nominated on a tie: rc_cand")


def test_the_fallback_report_marks_a_promotion_on_a_tie():
    from conftest import make_tracker

    tracker = make_tracker()
    tracker.event("wave_start", wave=1, baseline_rc_id="rc_base", items=[])
    design = PromotionDecision(
        winner_rc_id="rc_cand",
        winner_experiment_memory_id="mem_x",
        rationale="design grounds (tie): technique `t-keep` says 'Keep it.'",
        grounds="design",
        technique_id="t-keep",
    )
    tracker.event(
        "promotion", winner_rc_id="rc_cand", rationale=design.rationale, decision=design
    )
    tracker.event("promotion_applied", rc_id="rc_cand")
    report = render_fallback_report(tracker.snapshot())
    assert (
        "- promotion (on design grounds: a tie on val, technique `t-keep`): rc_cand"
        in report
    )
    evidence = design.model_copy(update={"grounds": "evidence", "technique_id": None})
    tracker.event(
        "promotion", winner_rc_id="rc_cand", rationale="+9%", decision=evidence
    )
    assert "- promotion: rc_cand" in render_fallback_report(tracker.snapshot())


def test_the_terminal_app_words_a_promotion_on_a_tie():
    line = tui_log.promoted_on_tie("w1-1", "t-keep")
    assert line == (
        "w1-1 promoted on a tie · no gain and no loss on val · its technique"
        " (t-keep) says to keep it"
    )

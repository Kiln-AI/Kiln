"""Aggregate held-out evidence that may be delivered to a model session."""

from collections import Counter
from typing import Any

from kiln_harness_tuner.provider_errors import classify_provider_message
from kiln_harness_tuner.schemas import (
    CandidateValTable,
    LatencyComparison,
    PerEvalResult,
    PromotionInput,
    ReportInput,
)


def _metric(metric: LatencyComparison | None) -> dict | None:
    if metric is None:
        return None
    aggregate = metric.model_dump(
        mode="json",
        include={
            "method",
            "split",
            "metric",
            "n_items",
            "baseline_median_ms",
            "candidate_median_ms",
            "baseline_p90_ms",
            "candidate_p90_ms",
            "baseline_iqr_ms",
            "candidate_iqr_ms",
            "median_ratio",
            "median_ratio_unbounded",
            "faster_items",
            "slower_items",
            "sign_test_p",
            "p90_ratio",
            "p90_ratio_ci_low",
            "p90_ratio_ci_high",
            "clearly_faster",
            "p90_regressed",
            "planned_items",
            "incomplete",
        },
    )
    aggregate["failure_counts"] = dict(
        Counter(
            classify_provider_message(reason)
            for reason in metric.dropped_items.values()
        )
    )
    return aggregate


def _row(row: PerEvalResult) -> dict:
    aggregate = row.model_dump(
        mode="json",
        include={
            "eval_id",
            "score_key",
            "split",
            "baseline_rc_id",
            "compared_to",
            "n_items",
            "delta",
            "p_value",
            "significant",
            "ci_low",
            "ci_high",
            "headroom",
            "fail_to_pass",
            "pass_to_fail",
            "n_differing",
            "n_room",
            "spend_usd",
            "evidence_spend_usd",
            "n_expected",
            "coverage",
            "baseline_score",
            "candidate_score",
            "score_type",
            "direction",
        },
    )
    aggregate["missing_count"] = len(row.missing_item_ids or [])
    return {**aggregate, "latency": _metric(row.latency), "cost": _metric(row.cost)}


def _integrity_category(flag: str) -> str:
    for marker, label in (
        ("BLOCKED:", "copied evaluation criteria"),
        ("unread:", "instructions unavailable"),
        ("review:", "instruction review"),
        ("median output length", "output length changed"),
        ("top-level keys", "output structure changed"),
        ("write action", "new write actions"),
        ("sub-agent", "sub-agent tools"),
    ):
        if marker in flag:
            return label
    return "integrity review required"


def candidate_evidence(table: CandidateValTable) -> dict:
    aggregate = table.model_dump(
        mode="json",
        include={
            "rc_id",
            "experiment_memory_id",
            "evaluation_target",
            "policy_hypotheses",
            "reviewable_fix",
            "ineligible",
            "integrity_checked",
        },
    )
    return {
        **aggregate,
        "per_eval": [_row(row) for row in table.per_eval],
        "error_counts": dict(Counter(error.error_class for error in table.errors)),
        "skipped_count": len(table.skipped),
        "integrity_flags": dict(
            Counter(_integrity_category(flag) for flag in table.integrity_flags)
        ),
        "copy_finding_count": len(table.copy_findings),
        "unverified": table.unverified is not None
        or bool(table.tie and table.tie.gain_unverified),
        "tie": table.tie.model_dump(include={"technique_id", "stance", "not_worse"})
        if table.tie
        else None,
        "latency": _metric(table.latency),
        "cost": _metric(table.cost),
    }


def promotion_evidence(request: PromotionInput) -> dict:
    aggregate = request.model_dump(mode="json", exclude={"candidates"})
    return {
        **aggregate,
        "candidates": [candidate_evidence(table) for table in request.candidates],
    }


def report_evidence(request: ReportInput) -> dict:
    status = request.run_status
    aggregate = status.model_dump(
        mode="json",
        exclude={
            "speed_results",
            "exit_detail",
            "phase_detail",
            "gate_blocks",
            "waves",
        },
    )
    aggregate["waves"] = []
    for wave in status.waves:
        record = wave.model_dump(
            mode="json", exclude={"promotion", "promotion_skipped"}
        )
        record["promotion_skipped"] = wave.promotion_skipped is not None
        record["promotion"] = (
            wave.promotion.model_dump(
                include={"winner_rc_id", "grounds", "technique_id", "blocked_on"}
            )
            if wave.promotion
            else None
        )
        aggregate["waves"].append(record)
    aggregate["gate_blocks"] = [
        dict(rc_id=block.rc_id, count=len(block.reasons))
        for block in status.gate_blocks
    ]
    aggregate["speed_results"] = [_speed_result(row) for row in status.speed_results]
    return {"run_status": aggregate}


def _speed_result(row: dict[str, Any]) -> dict:
    record = {key: row.get(key) for key in ("wave", "rc_id")}
    for key in ("cost", "latency"):
        metric = row.get(key)
        record[key] = (
            _metric(LatencyComparison.model_validate(metric))
            if metric is not None
            else None
        )
    return record

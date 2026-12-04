"""Per-role model-call timing for one Eval Builder pipeline batch."""

from __future__ import annotations

import math

from app.desktop.studio_server.api_models.eval_builder_models import (
    PipelineRole,
    RoleTimingApi,
)


class CallTimings:
    """Collects call durations per role for one batch. Owned by the batch's
    stream object; it lives and dies with that one request."""

    def __init__(self) -> None:
        self._durations: dict[PipelineRole, list[int]] = {}

    def record(self, role: PipelineRole, duration_ms: int) -> None:
        self._durations.setdefault(role, []).append(max(0, duration_ms))

    def summary(self) -> dict[PipelineRole, RoleTimingApi]:
        return {
            role: RoleTimingApi(
                calls=len(durations),
                total_ms=sum(durations),
                p50_ms=_percentile(durations, 50),
                p95_ms=_percentile(durations, 95),
            )
            for role, durations in self._durations.items()
            if durations
        }


def _percentile(values: list[int], percent: int) -> int:
    """Nearest-rank percentile of a non-empty list."""
    ordered = sorted(values)
    rank = max(1, math.ceil(percent / 100 * len(ordered)))
    return ordered[rank - 1]

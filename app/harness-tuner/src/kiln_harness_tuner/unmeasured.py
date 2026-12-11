"""Metrics that an added lever omits even when the drive reports usage.

RAG search omits embedding and reranking costs. This blocks an added RAG
lever for a cost objective or a design tie. Speed uses the observed subject
elapsed time. Sub-agent cost and elapsed coverage are checked on each run.
"""

from __future__ import annotations

from dataclasses import dataclass

# The objective that each metric decides.
_WIN_ON = {"cost": "cost", "latency": "speed"}


@dataclass(frozen=True)
class Unmeasured:
    """A lever whose work a run's usage leaves out. `metrics`: the metrics
    it always leaves out ("cost", "latency"). `what`: the tool, as the
    reason names it."""

    lever: str
    metrics: tuple[str, ...]
    why: str
    what: str

    @property
    def line(self) -> str:
        """The line: "<metrics> not measured: <why>"."""
        return f"{' and '.join(self.metrics)} not measured: {self.why}"

    @property
    def end_reason(self) -> str:
        """The reason of an arm that this rule ends before any spend."""
        won = " or ".join(_WIN_ON[m] for m in self.metrics)
        return (
            f"{self.line}, so an arm that adds or replaces {self.what}"
            f" cannot win on {won}"
        )

    def decides(self, objective: str) -> bool:
        """Does the lever leave out the metric that `objective` decides on?"""
        return any(_WIN_ON[m] == objective for m in self.metrics)


RAG = Unmeasured(
    lever="rag",
    metrics=("cost",),
    why=(
        "Kiln does not count the embedding and reranker calls of a RAG search"
        " in a run's cost"
    ),
    what="a RAG tool",
)

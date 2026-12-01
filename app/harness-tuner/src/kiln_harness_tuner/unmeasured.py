"""One rule for a metric that a lever makes Kiln leave out of a run.

Two levers add work that a run's `usage` does not hold in full:

- **RAG** (`kiln_harness_tuner.rag_lever`). Kiln counts neither the
  embedding call nor the reranker call of a search, and a run's latency is
  the time of its model calls, so it leaves out the search. Cost and
  latency are both left out, on every run.
- **Sub-agent** (`kiln_harness_tuner.sub_agents`). A run's latency leaves
  out the sub-agent's time, on every Kiln. Its cost holds the sub-agent's
  spend when Kiln wrote it on each tool message (Kiln-AI/Kiln#2077), which
  only a run can show (`sub_agents.cost_measured`).

So one rule, for an arm that adds or replaces such a tool against its
parent (an arm that keeps its parent's tools is measured, and a baseline
that calls a sub-agent is a lower bound):

1. **Before any spend.** Under `--objective speed` or `cost`, when the
   lever always leaves out the objective's metric, the arm cannot win: it
   ends as a dead end with the reason (`ends_arm`). RAG ends under both
   objectives. A sub-agent ends under `speed`. Under `cost` it is measured,
   and the per-run test withholds the cost of a run that does not hold the
   sub-agent's spend.
2. **On the record and in the analysis table.** Under `quality` the arm is
   measured. A metric that the lever leaves out has no number on the rows
   and the bundle, and the record has the line (`Unmeasured.line`).
3. **At a promotion on a tie.** The tie test needs "not worse" on cost
   and on latency. A candidate that adds or replaces such a tool against
   the baseline is refused before the paired pass
   (`tie.unmeasured_reasons`, `orchestrator._settle_tie`).

The wording is the same for both levers: "<metrics> not measured: <why>".
"""

from __future__ import annotations

from collections.abc import Sequence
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
    metrics=("cost", "latency"),
    why=(
        "Kiln does not count the embedding call, the reranker call or the"
        " time of a RAG search in a run's usage"
    ),
    what="a RAG tool",
)
SUB_AGENT = Unmeasured(
    lever="sub_agent",
    metrics=("latency",),
    why="the latency of a run leaves out a sub-agent's time",
    what="a sub-agent",
)


def ends_arm(objective: str, levers: Sequence[Unmeasured]) -> Unmeasured | None:
    """The first lever of the arm that leaves out the metric `objective`
    decides on, or None. Under `quality`, none ends an arm."""
    return next((lever for lever in levers if lever.decides(objective)), None)

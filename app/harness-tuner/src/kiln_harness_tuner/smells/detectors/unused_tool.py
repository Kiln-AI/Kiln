"""Attached tools that no stored train run of the baseline calls: smell
`unnecessary-tools`. One detection that names the tools.

It is silent until the stored runs cover the reference count of train
items: a tool that few items need is not seen in a small sample. Only the
tools whose definition could be read are checked, because a trace names a
tool by its function name. Skills are not tools here: `unused_skill` reads
them. Kiln can edit only a code, RAG or Kiln task tool; when an unused tool
is of another source (an MCP server, an OpenEnv world, a built-in Kiln
tool), the fact counts them by source and says that the fix is to detach
them.
"""

from __future__ import annotations

from collections import Counter

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import (
    NOT_EDITABLE_LABELS,
    ToolSource,
    tool_source,
)
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import (
    UNUSED_MIN_RUNS,
    UNUSED_MIN_RUNS_SOURCE,
)
from kiln_harness_tuner.smells.traces import item_count, listed

NAMES_BUDGET = 150
# The length limit of a detection's fact (`schemas.Detection.fact`).
FACT_CHARS = 300
# The room for the code marks and the " and 1,234 more" after the first name.
FIRST_NAME_MARGIN = 20


def blind(inputs: DetectorInputs) -> bool:
    """The stored runs cover fewer train items than the reference, or a tool
    definition could not be read, so that tool is not checked."""
    return item_count(inputs.trace_stats) < UNUSED_MIN_RUNS or bool(inputs.unread_tools)


def detect(inputs: DetectorInputs) -> list[Detection]:
    runs = inputs.trace_stats
    items = item_count(runs)
    if items < UNUSED_MIN_RUNS:
        return []
    attached = list(
        dict.fromkeys(
            str(tool["name"]) for tool in inputs.tool_definitions if tool.get("name")
        )
    )
    fixed: dict[str, ToolSource] = {
        str(tool["name"]): tool.get("source")
        or tool_source(str(tool.get("tool_id") or ""))
        for tool in inputs.tool_definitions
        if tool.get("name") and not tool.get("editable", True)
    }
    called = {name for run in runs for name in run.get("tools") or {}}
    unused = [name for name in attached if name not in called]
    if not unused:
        return []
    note = _not_editable_note([fixed[name] for name in unused if name in fixed])
    head = (
        f"{len(unused):,} of {len(attached):,} attached tools are called"
        f" in no stored train run, over {items:,} train items: "
    )
    tail = f". The reference is {UNUSED_MIN_RUNS} items or more.{note}"
    # The names get the room that is left, so the fact keeps within its
    # length limit; each name is cut so that the first one fits too.
    budget = min(NAMES_BUDGET, FACT_CHARS - len(head) - len(tail))
    names = [name[: max(budget - FIRST_NAME_MARGIN, 4)] for name in unused]
    return [
        Detection(
            smell=DETECTOR.smell,
            detector=DETECTOR.id,
            scope="train",
            fact=f"{head}{listed(names, budget)}{tail}",
            value=items,
            reference=UNUSED_MIN_RUNS,
            reference_source=UNUSED_MIN_RUNS_SOURCE,
        )
    ]


def _not_editable_note(sources: list[ToolSource]) -> str:
    """The sentence for the unused tools that Kiln cannot edit, counted by
    source, or nothing when there are none."""
    if not sources:
        return ""
    counts = Counter(sources)
    parts = ", ".join(
        f"{NOT_EDITABLE_LABELS.get(source, 'other')}: {count:,}"
        for source, count in counts.items()
    )
    pronoun = "it" if len(sources) == 1 else "them"
    return (
        f" Kiln cannot edit {len(sources):,} of them ({parts}):"
        f" the fix is to detach {pronoun}."
    )


DETECTOR = Detector(
    id="unused_tool",
    smell="unnecessary-tools",
    run=detect,
    reads_traces=True,
    blind=blind,
)

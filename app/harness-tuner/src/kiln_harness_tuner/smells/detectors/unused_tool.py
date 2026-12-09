"""Attached tools that no stored train run of the baseline calls: smell
`unnecessary-tools`. One detection that names the tools.

It is silent until the stored runs cover the reference count of train
items: a tool that few items need is not seen in a small sample. Only the
tools whose definition could be read are checked, because a trace names a
tool by its function name. Skills are not tools here: `unused_skill` reads
them. Kiln cannot edit a tool that an OpenEnv world serves, so when such a
tool is unused the fact says that the fix is to detach it.
"""

from __future__ import annotations

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import (
    UNUSED_MIN_RUNS,
    UNUSED_MIN_RUNS_SOURCE,
)
from kiln_harness_tuner.smells.traces import item_count, listed

NAMES_BUDGET = 150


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
    fixed = {
        str(tool["name"])
        for tool in inputs.tool_definitions
        if tool.get("name") and tool.get("editable") is False
    }
    called = {name for run in runs for name in run.get("tools") or {}}
    unused = [name for name in attached if name not in called]
    if not unused:
        return []
    note = _not_editable_note(sum(name in fixed for name in unused))
    return [
        Detection(
            smell=DETECTOR.smell,
            detector=DETECTOR.id,
            scope="train",
            fact=(
                f"{len(unused):,} of {len(attached):,} attached tools are called"
                f" in no stored train run, over {items:,} train items:"
                # The note takes its room from the names, so the fact keeps
                # within its length limit.
                f" {listed(unused, NAMES_BUDGET - len(note))}. The reference is"
                f" {UNUSED_MIN_RUNS} items or more.{note}"
            ),
            value=items,
            reference=UNUSED_MIN_RUNS,
            reference_source=UNUSED_MIN_RUNS_SOURCE,
        )
    ]


def _not_editable_note(count: int) -> str:
    """The sentence for the unused tools that an OpenEnv world serves, or
    nothing when there are none."""
    if count == 0:
        return ""
    if count == 1:
        return (
            " 1 of them is an OpenEnv world tool, which Kiln cannot edit:"
            " the fix is to detach it."
        )
    return (
        f" {count:,} of them are OpenEnv world tools, which Kiln cannot edit:"
        " the fix is to detach them."
    )


DETECTOR = Detector(
    id="unused_tool",
    smell="unnecessary-tools",
    run=detect,
    reads_traces=True,
    blind=blind,
)

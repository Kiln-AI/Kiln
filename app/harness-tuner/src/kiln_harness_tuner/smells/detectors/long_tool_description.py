"""An attached tool's description is longer than the reference: smell
`very-long-tool-description`. One detection for each such tool.

The smell document's remedy is to shorten the description. Kiln can edit
only the text of a code, RAG or Kiln task tool (`smells.config.tool_source`),
so the fact of any other tool names its source and the fixes that remain."""

from __future__ import annotations

from dataclasses import replace

from kiln_server.smell_checks import SmellDetection, check_long_tool_descriptions

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import (
    NOT_EDITABLE_LEADS,
    findings,
    tool_source,
    tool_texts,
)
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import LONG_TOOL_DESCRIPTION_CHARS_SOURCE

NOT_EDITABLE_FIX = (
    ", so Kiln cannot edit its description: detach it, or wrap it in a code"
    " tool with a shorter description."
)


def not_editable_fix(tool: dict) -> str:
    """The sentence that a long-description fact ends with for a tool that
    Kiln cannot edit, or nothing for an editable tool."""
    if tool.get("editable", True):
        return ""
    source = tool.get("source") or tool_source(str(tool.get("tool_id") or ""))
    lead = NOT_EDITABLE_LEADS.get(source, NOT_EDITABLE_LEADS["other"])
    return f" {lead}{NOT_EDITABLE_FIX}"


def detect(inputs: DetectorInputs) -> list[Detection]:
    measured: list[SmellDetection] = []
    for tool, text in zip(inputs.tool_definitions, tool_texts(inputs), strict=True):
        for row in check_long_tool_descriptions([text]):
            measured.append(replace(row, fact=row.fact + not_editable_fix(tool)))
    return findings(measured, LONG_TOOL_DESCRIPTION_CHARS_SOURCE)


DETECTOR = Detector(
    id="long_tool_description",
    smell="very-long-tool-description",
    run=detect,
    blind=lambda inputs: bool(inputs.unread_tools),
)

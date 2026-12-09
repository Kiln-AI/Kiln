"""An attached tool's description is longer than the reference: smell
`very-long-tool-description`. One detection for each such tool.

The smell document's remedy is to shorten the description. Kiln cannot edit
the description of a tool that an OpenEnv world serves, so the fact of such
a tool names the fixes that remain."""

from __future__ import annotations

from dataclasses import replace

from kiln_server.smell_checks import SmellDetection, check_long_tool_descriptions

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings, tool_texts
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import LONG_TOOL_DESCRIPTION_CHARS_SOURCE

NOT_EDITABLE_FIX = (
    " An OpenEnv world serves this tool, so Kiln cannot edit its description:"
    " detach it, or wrap it in a code tool with a shorter description."
)


def detect(inputs: DetectorInputs) -> list[Detection]:
    measured: list[SmellDetection] = []
    for tool, text in zip(inputs.tool_definitions, tool_texts(inputs), strict=True):
        for row in check_long_tool_descriptions([text]):
            if tool.get("editable") is False:
                row = replace(row, fact=row.fact + NOT_EDITABLE_FIX)
            measured.append(row)
    return findings(measured, LONG_TOOL_DESCRIPTION_CHARS_SOURCE)


DETECTOR = Detector(
    id="long_tool_description",
    smell="very-long-tool-description",
    run=detect,
    blind=lambda inputs: bool(inputs.unread_tools),
)

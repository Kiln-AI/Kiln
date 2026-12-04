"""An attached tool's description is longer than the reference: smell
`very-long-tool-description`. One detection for each such tool."""

from __future__ import annotations

from kiln_server.smell_checks import check_long_tool_descriptions

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings, tool_texts
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import LONG_TOOL_DESCRIPTION_CHARS_SOURCE


def detect(inputs: DetectorInputs) -> list[Detection]:
    return findings(
        check_long_tool_descriptions(tool_texts(inputs)),
        LONG_TOOL_DESCRIPTION_CHARS_SOURCE,
    )


DETECTOR = Detector(
    id="long_tool_description",
    smell="very-long-tool-description",
    run=detect,
    blind=lambda inputs: bool(inputs.unread_tools),
)

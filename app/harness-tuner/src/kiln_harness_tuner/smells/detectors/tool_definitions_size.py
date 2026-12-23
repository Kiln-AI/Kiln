"""The attached tool definitions are larger than the reference: smell
`tool-definitions-crowd-the-context`.

A Kiln run config puts the definition of each attached tool - its name, its
description and its parameter schema - in the context of every call. The
detector measures those definitions from the run config, so it needs no
stored trace. Skills are not counted: they have their own smells.
"""

from __future__ import annotations

from kiln_server.smell_checks import check_tool_definitions_size, definition_chars

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings, tool_texts
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import (
    TOOL_DEFINITIONS_CHARS,
    TOOL_DEFINITIONS_CHARS_SOURCE,
)


def detect(inputs: DetectorInputs) -> list[Detection]:
    return findings(
        check_tool_definitions_size(tool_texts(inputs)),
        TOOL_DEFINITIONS_CHARS_SOURCE,
    )


def blind(inputs: DetectorInputs) -> bool:
    """An unread tool can hold the size that is missing. A total over the
    reference from the tools that were read is sure all the same."""
    read = sum(definition_chars(tool) for tool in tool_texts(inputs))
    return bool(inputs.unread_tools) and read <= TOOL_DEFINITIONS_CHARS


DETECTOR = Detector(
    id="tool_definitions_size",
    smell="tool-definitions-crowd-the-context",
    run=detect,
    blind=blind,
)

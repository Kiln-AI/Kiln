"""The run config attaches more tools than the reference: smell
`too-many-tools`.

A Kiln run config puts the definition of each attached tool in the context
of every call, so the count of attached tools is the count in context. A
tool that a search tool finds and loads at run time is not attached, so it
is not counted. Skills are not counted: Kiln gives all the attached skills
to the model through one skill tool, and skills have their own smells.
"""

from __future__ import annotations

from kiln_server.smell_checks import check_many_tools

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import MANY_TOOLS_SOURCE


def detect(inputs: DetectorInputs) -> list[Detection]:
    return findings(check_many_tools(inputs.texts.tool_ids), MANY_TOOLS_SOURCE)


DETECTOR = Detector(id="many_tools", smell="too-many-tools", run=detect)

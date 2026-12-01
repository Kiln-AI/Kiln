"""The system prompt is longer than the reference: smell `very-long-prompt`."""

from __future__ import annotations

from kiln_server.smell_checks import check_long_prompt

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import LONG_PROMPT_CHARS_SOURCE


def detect(inputs: DetectorInputs) -> list[Detection]:
    return findings(check_long_prompt(inputs.texts.prompt), LONG_PROMPT_CHARS_SOURCE)


DETECTOR = Detector(
    id="long_prompt",
    smell="very-long-prompt",
    run=detect,
    blind=lambda inputs: inputs.texts.prompt is None,
)

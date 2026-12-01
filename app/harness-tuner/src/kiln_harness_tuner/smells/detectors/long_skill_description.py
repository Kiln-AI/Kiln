"""An attached skill's description is longer than the reference: smell
`very-long-skill-description`. One detection for each such skill.

Kiln limits this field to the same length today, so this detector reports
only when that limit changes or a skill comes from another source.
"""

from __future__ import annotations

from kiln_server.smell_checks import check_long_skill_descriptions

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings, skill_texts
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import LONG_SKILL_DESCRIPTION_CHARS_SOURCE


def detect(inputs: DetectorInputs) -> list[Detection]:
    return findings(
        check_long_skill_descriptions(skill_texts(inputs)),
        LONG_SKILL_DESCRIPTION_CHARS_SOURCE,
    )


DETECTOR = Detector(
    id="long_skill_description",
    smell="very-long-skill-description",
    run=detect,
    blind=lambda inputs: inputs.texts.skills is None,
)

"""An attached skill has a body shorter than the reference and no other
file: smell `skill-too-small-to-earn-its-place`. One detection for each
such skill.

The body is the text of `SKILL.md` after its front matter. A skill with a
reference file or a text asset is never reported: a short body that routes
to other files uses progressive disclosure. A binary asset is not read
(`prompt_text.read_skill`), so a skill whose only other files are binary is
reported; the baseline reviewer reads the bundle.
"""

from __future__ import annotations

from kiln_server.smell_checks import check_small_skills

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings, skill_texts
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import SMALL_SKILL_BODY_CHARS_SOURCE


def detect(inputs: DetectorInputs) -> list[Detection]:
    return findings(
        check_small_skills(skill_texts(inputs)), SMALL_SKILL_BODY_CHARS_SOURCE
    )


DETECTOR = Detector(
    id="small_skill",
    smell="skill-too-small-to-earn-its-place",
    run=detect,
    blind=lambda inputs: inputs.texts.skills is None,
)

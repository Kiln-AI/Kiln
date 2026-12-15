"""The run config attaches more skills than the reference: smell
`too-many-skills`.

Kiln gives the attached skills to the model through one skill tool, and
the name and the description of each attached skill are in the context of
every call. So the count of attached skills is the count of descriptions
in context. The body of a skill is not counted: the agent reads it only
when it opens the skill.

The count needs only the run config. When the text of the skills can be
read, the fact also gives the total length of their descriptions.
"""

from __future__ import annotations

from kiln_server.smell_checks import check_many_skills

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings, skill_texts
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import MANY_SKILLS_SOURCE


def detect(inputs: DetectorInputs) -> list[Detection]:
    return findings(
        check_many_skills(set(inputs.texts.skill_ids), skill_texts(inputs)),
        MANY_SKILLS_SOURCE,
    )


DETECTOR = Detector(id="many_skills", smell="too-many-skills", run=detect)

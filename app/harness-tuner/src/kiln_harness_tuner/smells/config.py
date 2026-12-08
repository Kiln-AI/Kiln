"""Adapt the tuner's collected configuration text to Kiln's configuration checks."""

from kiln_server.smell_checks import SkillText, SmellDetection, ToolText

from kiln_harness_tuner.prompt_text import SKILL_MD
from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.model import DetectorInputs


def skill_texts(inputs: DetectorInputs) -> list[SkillText]:
    return [
        SkillText(
            skill.skill_id, skill.name, skill.files.get(SKILL_MD, ""), list(skill.files)
        )
        for skill in (inputs.texts.skills or {}).values()
    ]


def tool_texts(inputs: DetectorInputs) -> list[ToolText]:
    return [
        ToolText(
            str(tool.get("tool_id") or ""),
            str(tool.get("name") or ""),
            tool.get("description"),
            parameters
            if isinstance(parameters := tool.get("parameters"), dict)
            else None,
        )
        for tool in inputs.tool_definitions
    ]


def findings(measured: list[SmellDetection], reference_source: str) -> list[Detection]:
    return [
        Detection(
            smell=row.smell,
            detector=row.detector,
            scope=row.scope,
            fact=row.fact,
            value=row.value,
            reference=row.reference,
            reference_source=reference_source,
        )
        for row in measured
    ]

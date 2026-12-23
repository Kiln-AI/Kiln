"""Adapt the tuner's collected configuration text to Kiln's configuration checks."""

from typing import Literal

from kiln_ai.datamodel.tool_id import (
    CODE_TOOL_ID_PREFIX,
    KILN_TASK_TOOL_ID_PREFIX,
    MCP_LOCAL_TOOL_ID_PREFIX,
    MCP_REMOTE_TOOL_ID_PREFIX,
    MEMORY_TOOL_ID_PREFIX,
    OPENENV_TOOL_ID_PREFIX,
    RAG_TOOL_ID_PREFIX,
    KilnBuiltInToolId,
)
from kiln_server.smell_checks import SkillText, SmellDetection, ToolText

from kiln_harness_tuner.prompt_text import SKILL_MD
from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.model import DetectorInputs

ToolSource = Literal["code", "rag", "kiln_task", "mcp", "openenv", "built_in", "other"]
# Kiln stores the text of these tools, so a change to the harness can edit it.
EDITABLE_SOURCES: frozenset[str] = frozenset({"code", "rag", "kiln_task"})
# For each source that Kiln cannot edit: the lead of the long-description fact,
# and the label of the unused-tool fact.
NOT_EDITABLE_LEADS: dict[ToolSource, str] = {
    "mcp": "An MCP server serves this tool",
    "openenv": "An OpenEnv world serves this tool",
    "built_in": "This is a built-in Kiln tool",
    "other": "Kiln does not store this tool's text",
}
NOT_EDITABLE_LABELS: dict[ToolSource, str] = {
    "mcp": "MCP server",
    "openenv": "OpenEnv world",
    "built_in": "built-in Kiln tool",
    "other": "other",
}
_BUILT_IN_IDS = frozenset(tool.value for tool in KilnBuiltInToolId)


def tool_source(tool_id: str) -> ToolSource:
    """Where an attached tool's text comes from. Only code, RAG and Kiln task
    (sub-agent) tools have text that Kiln stores and a change can edit."""
    if tool_id.startswith(CODE_TOOL_ID_PREFIX):
        return "code"
    if tool_id.startswith(RAG_TOOL_ID_PREFIX):
        return "rag"
    if tool_id.startswith(KILN_TASK_TOOL_ID_PREFIX):
        return "kiln_task"
    if tool_id.startswith((MCP_REMOTE_TOOL_ID_PREFIX, MCP_LOCAL_TOOL_ID_PREFIX)):
        return "mcp"
    if tool_id.startswith(OPENENV_TOOL_ID_PREFIX):
        return "openenv"
    if tool_id in _BUILT_IN_IDS or tool_id.startswith(MEMORY_TOOL_ID_PREFIX):
        return "built_in"
    return "other"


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

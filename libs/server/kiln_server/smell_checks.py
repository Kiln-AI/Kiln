"""Configuration measurements for a saved run, independent of its execution traces."""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal

import yaml
from annotated_types import MaxLen
from kiln_ai.datamodel.tool_id import SKILL_TOOL_ID_PREFIX

LONG_PROMPT_CHARS = 200_000
LONG_PROMPT_CHARS_SOURCE = "a Kiln default, about 50,000 tokens; no published limit for a system prompt is known"
LONG_TOOL_DESCRIPTION_CHARS = 4_096
LONG_TOOL_DESCRIPTION_CHARS_SOURCE = "Claude Code cuts the description of a tool that loads up front at this length (Claude Code documentation, read 2026-11-13)"
LONG_SKILL_DESCRIPTION_CHARS = 1_024
LONG_SKILL_DESCRIPTION_CHARS_SOURCE = "the maximum length of a skill description in the Agent Skills specification (read 2026-11-13)"
MANY_TOOLS = 40
MANY_TOOLS_SOURCE = "a Kiln default; not a measured optimum"
OLD_MODEL_MONTHS = 8
OLD_MODEL_MONTHS_SOURCE = "a Kiln default; no published value is known"
MANY_SKILLS = 20
MANY_SKILLS_SOURCE = (
    "a Kiln default, not a measured optimum: at about 100 tokens of name and description for each skill "
    "(Agent Skills specification), 20 skills take 1% of a 200,000-token context window, the share at which "
    "Claude Code starts to drop skill descriptions (both read 2026-11-25)"
)
SMALL_SKILL_BODY_CHARS = 400
SMALL_SKILL_BODY_CHARS_SOURCE = (
    "about 100 tokens: the size that the Agent Skills specification gives for "
    "the always-loaded metadata of a skill (read 2026-11-25)"
)


@dataclass(frozen=True)
class ToolText:
    tool_id: str
    name: str
    description: str | None


@dataclass(frozen=True)
class SkillText:
    tool_id: str
    name: str
    skill_md: str
    readable_text_paths: Sequence[str]


@dataclass(frozen=True)
class ModelRelease:
    model_name: str
    display_name: str
    release_date: date | None


@dataclass(frozen=True)
class SmellInputs:
    prompt: str | None
    tool_ids: Sequence[str]
    tools: Sequence[ToolText]
    skills: Sequence[SkillText]
    model: ModelRelease | None
    today: date


@dataclass(frozen=True)
class SmellDetection:
    smell: str
    detector: str
    scope: Literal["harness"]
    fact: Annotated[str, MaxLen(300)]
    value: int
    reference: int
    reference_source: str


@dataclass(frozen=True)
class SmellCheckLimit:
    detector: str
    smell: str
    reference: int
    unit: Literal["characters", "tools", "skills", "months"]
    reference_source: str

    def detection(self, fact: str, value: int) -> SmellDetection:
        return SmellDetection(
            self.smell,
            self.detector,
            "harness",
            fact,
            value,
            self.reference,
            self.reference_source,
        )


SMELL_CHECKS = (
    SmellCheckLimit(
        "long_prompt",
        "very-long-prompt",
        LONG_PROMPT_CHARS,
        "characters",
        LONG_PROMPT_CHARS_SOURCE,
    ),
    SmellCheckLimit(
        "long_tool_description",
        "very-long-tool-description",
        LONG_TOOL_DESCRIPTION_CHARS,
        "characters",
        LONG_TOOL_DESCRIPTION_CHARS_SOURCE,
    ),
    SmellCheckLimit(
        "long_skill_description",
        "very-long-skill-description",
        LONG_SKILL_DESCRIPTION_CHARS,
        "characters",
        LONG_SKILL_DESCRIPTION_CHARS_SOURCE,
    ),
    SmellCheckLimit(
        "many_tools", "too-many-tools", MANY_TOOLS, "tools", MANY_TOOLS_SOURCE
    ),
    SmellCheckLimit(
        "old_model", "old-model", OLD_MODEL_MONTHS, "months", OLD_MODEL_MONTHS_SOURCE
    ),
    SmellCheckLimit(
        "many_skills", "too-many-skills", MANY_SKILLS, "skills", MANY_SKILLS_SOURCE
    ),
    SmellCheckLimit(
        "small_skill",
        "skill-too-small-to-earn-its-place",
        SMALL_SKILL_BODY_CHARS,
        "characters",
        SMALL_SKILL_BODY_CHARS_SOURCE,
    ),
)


def _front_matter_end(lines: list[str]) -> int | None:
    if lines and lines[0].strip() == "---":
        return next(
            (i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None
        )
    return None


def skill_description(skill_md: str) -> str | None:
    lines = skill_md.splitlines()
    end = _front_matter_end(lines)
    if end is None:
        return None
    try:
        meta = yaml.safe_load("\n".join(lines[1:end]))
    except (yaml.YAMLError, ValueError, RecursionError):
        return None
    description = meta.get("description") if isinstance(meta, dict) else None
    return description if isinstance(description, str) else None


def _skill_body(skill_md: str) -> str:
    lines = skill_md.removeprefix("\ufeff").splitlines()
    end = _front_matter_end(lines)
    return "\n".join(lines if end is None else lines[end + 1 :]).strip()


def add_months(d: date, months: int) -> date:
    year, month_index = divmod(d.year * 12 + d.month - 1 + months, 12)
    month = month_index + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def whole_months(start: date, end: date) -> int:
    months = (end.year - start.year) * 12 + end.month - start.month
    return months - 1 if add_months(start, months) > end else months


def run_smell_checks(inputs: SmellInputs) -> list[SmellDetection]:
    (
        long_prompt,
        long_tool,
        long_skill,
        many_tools,
        old_model,
        many_skills,
        small_skill,
    ) = SMELL_CHECKS
    found: list[SmellDetection] = []
    if inputs.prompt is not None and len(inputs.prompt) > long_prompt.reference:
        size = len(inputs.prompt)
        found.append(
            long_prompt.detection(
                f"The system prompt has {size:,} characters. The reference is {long_prompt.reference:,}.",
                size,
            )
        )
    for tool in inputs.tools:
        if (
            isinstance(tool.description, str)
            and len(tool.description) > long_tool.reference
        ):
            name = (tool.name or tool.tool_id or "?")[:64]
            size = len(tool.description)
            found.append(
                long_tool.detection(
                    f"The description of the tool `{name}` has {size:,} characters. The reference is {long_tool.reference:,}.",
                    size,
                )
            )
    lengths = {}
    for skill in inputs.skills:
        size = len(skill_description(skill.skill_md) or "")
        lengths[skill.tool_id] = size
        if size > long_skill.reference:
            name = (skill.name or skill.tool_id.removeprefix(SKILL_TOOL_ID_PREFIX))[:64]
            found.append(
                long_skill.detection(
                    f"The description of the skill `{name}` has {size:,} characters. The reference is {long_skill.reference:,}.",
                    size,
                )
            )
    attached = set(inputs.tool_ids)
    skill_ids = {
        tool_id for tool_id in attached if tool_id.startswith(SKILL_TOOL_ID_PREFIX)
    }
    tool_count = len(attached) - len(skill_ids)
    if tool_count > many_tools.reference:
        found.append(
            many_tools.detection(
                f"The run config attaches {tool_count:,} tools, not counting skills. The reference is {many_tools.reference:,}.",
                tool_count,
            )
        )
    model = inputs.model
    if model and model.release_date and model.release_date < inputs.today:
        released = model.release_date
        months = whole_months(released, inputs.today)
        if months > old_model.reference or (
            months == old_model.reference
            and add_months(released, months) < inputs.today
        ):
            found.append(
                old_model.detection(
                    f"The run config's model, {model.display_name[:80]} ({model.model_name[:80]}), was released on {released}, {months} months before {inputs.today}. The reference is {old_model.reference} months.",
                    months,
                )
            )
    if len(skill_ids) > many_skills.reference:
        fact = f"The run config attaches {len(skill_ids):,} skills. The reference is {many_skills.reference:,}."
        if skill_ids <= lengths.keys():
            fact += f" Their descriptions have {sum(lengths[key] for key in skill_ids):,} characters in all."
        found.append(many_skills.detection(fact, len(skill_ids)))
    for skill in inputs.skills:
        if set(skill.readable_text_paths) == {"SKILL.md"}:
            size = len(_skill_body(skill.skill_md))
            if size < small_skill.reference:
                name = (skill.name or skill.tool_id.removeprefix(SKILL_TOOL_ID_PREFIX))[
                    :64
                ]
                found.append(
                    small_skill.detection(
                        f"The body of the skill `{name}` has {size:,} characters, and the skill has no other file. The reference is {small_skill.reference:,}.",
                        size,
                    )
                )
    return found

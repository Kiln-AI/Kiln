"""Configuration measurements for a saved run, independent of its execution traces."""

import calendar
import json
from collections.abc import Mapping, Sequence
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
CHARS_PER_TOKEN = 4
TOOL_DEFINITIONS_CHARS = 20_000 * CHARS_PER_TOKEN
TOOL_DEFINITIONS_CRITICAL_CHARS = 40_000 * CHARS_PER_TOKEN
TOOL_DEFINITIONS_CHARS_SOURCE = (
    "a Kiln default set by the project owner, not a measured optimum: about "
    "20,000 tokens of tool definitions in the context of every call, at 4 "
    "characters a token; 40,000 tokens is the critical level"
)


@dataclass(frozen=True)
class ToolText:
    tool_id: str
    name: str
    description: str | None
    # The JSON schema of the tool's input; None when it was not read.
    parameters: Mapping[str, object] | None = None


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
        "tool_definitions_size",
        "tool-definitions-crowd-the-context",
        TOOL_DEFINITIONS_CHARS,
        "characters",
        TOOL_DEFINITIONS_CHARS_SOURCE,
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


def skill_body(skill_md: str) -> str:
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


(
    _LONG_PROMPT,
    _LONG_TOOL,
    _LONG_SKILL,
    _MANY_TOOLS,
    _TOOL_DEFINITIONS,
    _OLD_MODEL,
    _MANY_SKILLS,
    _SMALL_SKILL,
) = SMELL_CHECKS


def check_long_prompt(prompt: str | None) -> list[SmellDetection]:
    found: list[SmellDetection] = []
    if prompt is not None and len(prompt) > _LONG_PROMPT.reference:
        size = len(prompt)
        found.append(
            _LONG_PROMPT.detection(
                f"The system prompt has {size:,} characters. The reference is {_LONG_PROMPT.reference:,}.",
                size,
            )
        )
    return found


def check_long_tool_descriptions(tools: Sequence[ToolText]) -> list[SmellDetection]:
    found: list[SmellDetection] = []
    for tool in tools:
        if (
            isinstance(tool.description, str)
            and len(tool.description) > _LONG_TOOL.reference
        ):
            name = (tool.name or tool.tool_id or "?")[:64]
            size = len(tool.description)
            found.append(
                _LONG_TOOL.detection(
                    f"The description of the tool `{name}` has {size:,} characters. The reference is {_LONG_TOOL.reference:,}.",
                    size,
                )
            )
    return found


def check_long_skill_descriptions(skills: Sequence[SkillText]) -> list[SmellDetection]:
    found: list[SmellDetection] = []
    for skill in skills:
        size = len(skill_description(skill.skill_md) or "")
        if size > _LONG_SKILL.reference:
            name = (skill.name or skill.tool_id.removeprefix(SKILL_TOOL_ID_PREFIX))[:64]
            found.append(
                _LONG_SKILL.detection(
                    f"The description of the skill `{name}` has {size:,} characters. The reference is {_LONG_SKILL.reference:,}.",
                    size,
                )
            )
    return found


def check_many_tools(tool_ids: Sequence[str]) -> list[SmellDetection]:
    found: list[SmellDetection] = []
    attached = set(tool_ids)
    skill_ids = {
        tool_id for tool_id in attached if tool_id.startswith(SKILL_TOOL_ID_PREFIX)
    }
    tool_count = len(attached) - len(skill_ids)
    if tool_count > _MANY_TOOLS.reference:
        found.append(
            _MANY_TOOLS.detection(
                f"The run config attaches {tool_count:,} tools, not counting skills. The reference is {_MANY_TOOLS.reference:,}.",
                tool_count,
            )
        )
    return found


def definition_chars(tool: ToolText) -> int:
    """An estimate of the tool's definition as a provider receives it: the
    length of its name, description and parameter schema as compact JSON."""
    definition = {
        "name": tool.name,
        "description": tool.description or "",
        "parameters": tool.parameters or {},
    }
    return len(json.dumps(definition, separators=(",", ":"), ensure_ascii=False))


def schema_text_chars(node: object) -> int:
    """The characters of free text in a JSON schema: each string `description`
    and `title`, and each `examples` list. A property that is named
    `description` holds a schema object, so it is read as a schema."""
    if isinstance(node, Mapping):
        total = 0
        for key, value in node.items():
            if key in ("description", "title") and isinstance(value, str):
                total += len(value)
            elif key == "examples" and isinstance(value, list):
                total += len(
                    json.dumps(value, separators=(",", ":"), ensure_ascii=False)
                )
            else:
                total += schema_text_chars(value)
        return total
    if isinstance(node, list):
        return sum(schema_text_chars(item) for item in node)
    return 0


def check_tool_definitions_size(tools: Sequence[ToolText]) -> list[SmellDetection]:
    found: list[SmellDetection] = []
    sizes = [(definition_chars(tool), tool) for tool in tools]
    total = sum(size for size, _ in sizes)
    if total <= _TOOL_DEFINITIONS.reference:
        return found
    text = sum(
        len(tool.description or "") + schema_text_chars(tool.parameters)
        for tool in tools
    )
    fact = (
        f"The definitions of {len(tools):,} tool{'' if len(tools) == 1 else 's'}"
        f" have {total:,} characters,"
        f" about {total // CHARS_PER_TOKEN:,} tokens, {100 * text // total}% of"
        " it description text."
    )
    ending = (
        f" The reference is {_TOOL_DEFINITIONS.reference:,}."
        f" {TOOL_DEFINITIONS_CRITICAL_CHARS:,} is the critical level."
    )
    largest: list[str] = []
    for _, tool in sorted(sizes, key=lambda pair: -pair[0])[:3]:
        names = [*largest, f"`{(tool.name or tool.tool_id or '?')[:64]}`"]
        if len(f"{fact} The largest: {', '.join(names)}.{ending}") > 300:
            break
        largest = names
    if largest:
        fact += f" The largest: {', '.join(largest)}."
    found.append(_TOOL_DEFINITIONS.detection(fact + ending, total))
    return found


def check_old_model(
    model: ModelRelease | None, today: date | None
) -> list[SmellDetection]:
    found: list[SmellDetection] = []
    if model and model.release_date and today and model.release_date < today:
        released = model.release_date
        months = whole_months(released, today)
        if months > _OLD_MODEL.reference or (
            months == _OLD_MODEL.reference and add_months(released, months) < today
        ):
            found.append(
                _OLD_MODEL.detection(
                    f"The run config's model, {model.display_name[:80]} ({model.model_name[:80]}), was released on {released}, {months} months before {today}. The reference is {_OLD_MODEL.reference} months.",
                    months,
                )
            )
    return found


def check_many_skills(
    skill_ids: set[str], skills: Sequence[SkillText]
) -> list[SmellDetection]:
    found: list[SmellDetection] = []
    if len(skill_ids) > _MANY_SKILLS.reference:
        fact = f"The run config attaches {len(skill_ids):,} skills. The reference is {_MANY_SKILLS.reference:,}."
        lengths = {
            skill.tool_id: len(skill_description(skill.skill_md) or "")
            for skill in skills
        }
        if skill_ids <= lengths.keys():
            fact += f" Their descriptions have {sum(lengths[key] for key in skill_ids):,} characters in all."
        found.append(_MANY_SKILLS.detection(fact, len(skill_ids)))
    return found


def check_small_skills(skills: Sequence[SkillText]) -> list[SmellDetection]:
    found: list[SmellDetection] = []
    for skill in skills:
        if set(skill.readable_text_paths) == {"SKILL.md"}:
            size = len(skill_body(skill.skill_md))
            if size < _SMALL_SKILL.reference:
                name = (skill.name or skill.tool_id.removeprefix(SKILL_TOOL_ID_PREFIX))[
                    :64
                ]
                found.append(
                    _SMALL_SKILL.detection(
                        f"The body of the skill `{name}` has {size:,} characters, and the skill has no other file. The reference is {_SMALL_SKILL.reference:,}.",
                        size,
                    )
                )
    return found


def run_smell_checks(inputs: SmellInputs) -> list[SmellDetection]:
    skill_ids = {
        tool_id
        for tool_id in inputs.tool_ids
        if tool_id.startswith(SKILL_TOOL_ID_PREFIX)
    }
    return [
        *check_long_prompt(inputs.prompt),
        *check_long_tool_descriptions(inputs.tools),
        *check_long_skill_descriptions(inputs.skills),
        *check_many_tools(inputs.tool_ids),
        *check_tool_definitions_size(inputs.tools),
        *check_old_model(inputs.model, inputs.today),
        *check_many_skills(skill_ids, inputs.skills),
        *check_small_skills(inputs.skills),
    ]

"""The smell detectors in code (`kiln_harness_tuner.smells`): each detector
on each side of its threshold, the run step and its events, the planner
input, the tracker and the report's smells appendix."""

from __future__ import annotations

import ast
import inspect
import re
from dataclasses import replace
from datetime import date, datetime

import pytest
from fake_dispatcher import ok
from fake_kiln import make_eval, make_run
from kiln_server.smell_checks import (
    ToolText,
    add_months,
    definition_chars,
    skill_description,
    whole_months,
)
from test_orchestrator import seed_baseline
from trace_detector_cases import FIRING as TRACE_FIRING

from conftest import make_ctx, make_plan, make_tracker
from kiln_harness_tuner.model_catalog import Catalog
from kiln_harness_tuner.model_catalog.schema import CatalogModel
from kiln_harness_tuner.orchestrator import orchestrate
from kiln_harness_tuner.prompt_text import RcText, SkillText
from kiln_harness_tuner.report import render_smells_appendix
from kiln_harness_tuner.schemas import BaselineRef, Detection
from kiln_harness_tuner.smells import (
    DETECTORS,
    Detector,
    DetectorInputs,
    ModelFacts,
    detector_smells,
    ensure_detections,
    run_detectors,
    thresholds,
)
from kiln_harness_tuner.smells.thresholds import (
    LONG_PROMPT_CHARS,
    LONG_SKILL_DESCRIPTION_CHARS,
    LONG_TOOL_DESCRIPTION_CHARS,
    MANY_SKILLS,
    MANY_TOOLS,
    OLD_MODEL_MONTHS,
    OLD_MODEL_MONTHS_SOURCE,
    TOOL_DEFINITIONS_CHARS,
    TOOL_DEFINITIONS_CHARS_SOURCE,
)

BY_ID = {d.id: d for d in DETECTORS}


def inputs(
    prompt: str | None = "short",
    tools: list[dict] | None = None,
    skills: dict[str, SkillText] | None = None,
    tool_ids: tuple[str, ...] = (),
) -> DetectorInputs:
    return DetectorInputs(
        rc_id="rc_base",
        properties={},
        texts=RcText(
            prompt=prompt,
            skill_ids=tuple(skills or ()),
            skills=skills or {},
            tool_ids=tool_ids,
        ),
        tool_definitions=tools or [],
    )


def tool_ids(count: int) -> tuple[str, ...]:
    return tuple(f"mcp::remote::server::tool_{i}" for i in range(count))


def skills(count: int, chars: int = 10) -> dict[str, SkillText]:
    return {f"id_s{i}": skill(f"s{i}", chars) for i in range(count)}


def tool(name: str, chars: int) -> dict:
    return {"tool_id": f"mcp::{name}", "name": name, "description": "d" * chars}


def skill(name: str, chars: int) -> SkillText:
    body = f"---\nname: {name}\ndescription: {'d' * chars}\n---\n\n# {name}\n"
    return SkillText(skill_id=f"id_{name}", name=name, files={"SKILL.md": body})


# Each detector, with an input at the reference and one just above it: the
# input, the reference, the start of the fact and the unit of the value.
CASES = {
    "long_prompt": (
        lambda n: inputs(prompt="p" * n),
        LONG_PROMPT_CHARS,
        "The system prompt has",
        "characters",
    ),
    "long_tool_description": (
        lambda n: inputs(tools=[tool("search_all", n)]),
        LONG_TOOL_DESCRIPTION_CHARS,
        "The description of the tool `search_all` has",
        "characters",
    ),
    "long_skill_description": (
        lambda n: inputs(skills={"id_guide": skill("guide", n)}),
        LONG_SKILL_DESCRIPTION_CHARS,
        "The description of the skill `guide` has",
        "characters",
    ),
    "many_tools": (
        lambda n: inputs(tool_ids=tool_ids(n)),
        MANY_TOOLS,
        "The run config attaches",
        "tools",
    ),
    "tool_definitions_size": (
        lambda n: _definitions_of(n),
        TOOL_DEFINITIONS_CHARS,
        "The definitions of 1 tool have",
        "characters",
    ),
    "many_skills": (
        lambda n: inputs(skills=skills(n)),
        MANY_SKILLS,
        "The run config attaches",
        "skills",
    ),
}


def _silent_at_the_reference(detector_id: str) -> None:
    make, reference, _, _ = CASES[detector_id]
    assert BY_ID[detector_id].run(make(reference)) == []


def _reports_above_the_reference(detector_id: str) -> None:
    make, reference, start, unit = CASES[detector_id]
    (detection,) = BY_ID[detector_id].run(make(reference + 1))
    assert detection.detector == detector_id
    assert detection.smell == BY_ID[detector_id].smell
    assert detection.scope == "harness"
    assert detection.value == reference + 1
    assert detection.reference == reference
    assert detection.reference_source
    assert detection.fact.startswith(start)
    assert f"{reference + 1:,} {unit}" in detection.fact
    assert f"The reference is {reference:,}." in detection.fact


def test_long_prompt_is_silent_at_the_reference():
    _silent_at_the_reference("long_prompt")


def test_long_prompt_reports_above_the_reference_with_value_and_source():
    _reports_above_the_reference("long_prompt")


def test_long_tool_description_is_silent_at_the_reference():
    _silent_at_the_reference("long_tool_description")


def test_long_tool_description_reports_above_the_reference_with_value_and_source():
    _reports_above_the_reference("long_tool_description")


def test_long_skill_description_is_silent_at_the_reference():
    _silent_at_the_reference("long_skill_description")


def test_long_skill_description_reports_above_the_reference_with_value_and_source():
    _reports_above_the_reference("long_skill_description")


def test_many_tools_is_silent_at_the_reference():
    _silent_at_the_reference("many_tools")


def test_many_tools_reports_above_the_reference_with_value_and_source():
    _reports_above_the_reference("many_tools")


def test_many_tools_counts_neither_skills_nor_a_repeated_id():
    skills = tuple(f"kiln_tool::skill::s{i}" for i in range(10))
    at_the_reference = (*tool_ids(MANY_TOOLS), *skills, *tool_ids(1))
    assert BY_ID["many_tools"].run(inputs(tool_ids=at_the_reference)) == []


def _definitions_of(total: int) -> DetectorInputs:
    """One tool whose definition has exactly `total` characters."""
    empty = definition_chars(ToolText("mcp::big", "big", ""))
    return inputs(tools=[tool("big", total - empty)])


def test_tool_definitions_size_is_silent_at_the_reference():
    _silent_at_the_reference("tool_definitions_size")


def test_tool_definitions_size_reports_above_the_reference_with_value_and_source():
    _reports_above_the_reference("tool_definitions_size")


def test_tool_definitions_size_counts_the_parameter_schemas():
    schema = {"type": "object", "properties": {"q": {"description": "e" * 50_000}}}
    tools = [{**tool(f"t{i}", 10_000), "parameters": schema} for i in range(2)]
    (found,) = BY_ID["tool_definitions_size"].run(inputs(tools=tools))
    assert (found.smell, found.scope) == (
        "tool-definitions-crowd-the-context",
        "harness",
    )
    assert found.value > 120_000
    assert found.reference == TOOL_DEFINITIONS_CHARS
    assert found.reference_source == TOOL_DEFINITIONS_CHARS_SOURCE
    assert "99% of it description text" in found.fact


def test_tool_definitions_size_is_sure_over_the_reference_with_an_unread_tool():
    detector = BY_ID["tool_definitions_size"]
    under = replace(_definitions_of(TOOL_DEFINITIONS_CHARS), unread_tools=("mcp::b",))
    over = replace(
        _definitions_of(TOOL_DEFINITIONS_CHARS + 1), unread_tools=("mcp::b",)
    )
    assert detector.blind is not None
    assert detector.blind(under) and not detector.blind(over)
    assert len(detector.run(over)) == 1


def test_many_skills_is_silent_at_the_reference():
    _silent_at_the_reference("many_skills")


def test_many_skills_reports_above_the_reference_with_value_and_source():
    _reports_above_the_reference("many_skills")


def test_many_skills_counts_neither_tools_nor_a_repeated_id():
    at_the_reference = inputs(skills=skills(MANY_SKILLS), tool_ids=tool_ids(60))
    repeated = replace(
        at_the_reference.texts,
        skill_ids=(*at_the_reference.texts.skill_ids, "id_s0"),
    )
    assert BY_ID["many_skills"].run(replace(at_the_reference, texts=repeated)) == []


def test_many_skills_gives_the_total_length_of_the_descriptions():
    (found,) = BY_ID["many_skills"].run(inputs(skills=skills(MANY_SKILLS + 1, 100)))
    total = (MANY_SKILLS + 1) * 100
    assert found.fact.endswith(f"Their descriptions have {total:,} characters in all.")
    assert found.value == MANY_SKILLS + 1


def test_many_skills_counts_the_skills_whose_text_cannot_be_read():
    """The count needs only the run config. The total length is left out
    when the text of a skill cannot be read."""
    ids = tuple(f"s{i}" for i in range(MANY_SKILLS + 1))
    unread = replace(inputs(), texts=RcText(prompt="short", skill_ids=ids, skills=None))
    (found,) = BY_ID["many_skills"].run(unread)
    assert found.fact == (
        f"The run config attaches {MANY_SKILLS + 1:,} skills. The reference is"
        f" {MANY_SKILLS:,}."
    )


def test_a_detection_names_each_tool_and_each_skill_over_the_reference():
    over = LONG_TOOL_DESCRIPTION_CHARS + 1
    found = BY_ID["long_tool_description"].run(
        inputs(tools=[tool("a", over), tool("b", 10), tool("c", over)])
    )
    assert [d.fact.split("`")[1] for d in found] == ["a", "c"]


def test_a_detector_is_silent_when_the_text_cannot_be_read():
    unread = DetectorInputs(
        rc_id="rc_base",
        properties={},
        texts=RcText(prompt=None, skill_ids=("s1",), skills=None),
        tool_definitions=[{"tool_id": "t", "name": "t", "description": None}],
    )
    assert all(d.run(unread) == [] for d in DETECTORS)


def test_skill_description_reads_the_front_matter():
    assert skill_description("---\nname: a\ndescription: Reads X.\n---\nbody") == (
        "Reads X."
    )
    assert skill_description("no front matter") is None
    assert skill_description("---\nname: [unclosed\n---\n") is None
    assert skill_description("---\ndescription: 12\n---\n") is None
    assert skill_description("---\ndescription: open\n") is None


# Words of judgement or blame. A detection states a fact and its numbers;
# the smell document and the agents interpret it.
JUDGEMENT_WORDS = {
    "too",
    "bloated",
    "excessive",
    "bad",
    "poor",
    "wrong",
    "should",
    "must",
    "problem",
    "smell",
    "violates",
    "exceeds",
    "huge",
}


def test_a_detection_fact_has_no_judgement_word():
    firing = {
        detector_id: make(reference * 3)
        for detector_id, (make, reference, _, _) in CASES.items()
    }
    firing["old_model"] = aged(date(2024, 1, 10), date(2026, 1, 10))
    for detector_id, given in firing.items():
        (detection,) = BY_ID[detector_id].run(given)
        words = set(re.findall(r"[a-z]+", detection.fact.lower()))
        assert not words & JUDGEMENT_WORDS, (detector_id, detection.fact)
    # The detectors that read traces, and `small_skill`, have their cases
    # and the same check in `test_trace_detectors.py`.
    assert set(firing) | set(TRACE_FIRING) == set(BY_ID), (
        "a registered detector has no case"
    )


def test_every_registered_detector_has_a_unique_id():
    ids = [d.id for d in DETECTORS]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)*", i) for i in ids)
    assert detector_smells() == {d.id: d.smell for d in DETECTORS}


def test_every_threshold_has_a_source_comment():
    source = inspect.getsource(thresholds)
    lines = source.splitlines()
    names = []
    for node in ast.parse(source).body:
        if not isinstance(node, ast.Assign):
            continue
        (target,) = node.targets
        if (
            isinstance(target, ast.Name)
            and type(getattr(thresholds, target.id, None)) is int
        ):
            names.append(target.id)
            assert lines[node.end_lineno].lstrip().startswith("#"), target.id
            text = getattr(thresholds, f"{target.id}_SOURCE", "")
            assert isinstance(text, str) and text.strip(), f"{target.id}_SOURCE"
    assert len(names) == 13


# ---- old_model: the release date against the run date ----


def aged(
    released: date | None,
    run_date: date | None,
    name: str = "GPT 4o Mini",
    model: str = "gpt_4o_mini",
) -> DetectorInputs:
    return replace(
        inputs(), model=ModelFacts("openai", model, name, released), run_date=run_date
    )


def old_model(given: DetectorInputs) -> list[Detection]:
    return BY_ID["old_model"].run(given)


def test_old_model_fires_after_eight_months():
    (detection,) = old_model(aged(date(2025, 1, 10), date(2025, 9, 11)))
    assert (detection.smell, detection.detector) == ("old-model", "old_model")
    assert detection.scope == "harness"
    assert detection.value == 8
    assert detection.reference == OLD_MODEL_MONTHS == 8
    assert detection.reference_source == OLD_MODEL_MONTHS_SOURCE
    assert detection.fact == (
        "The baseline's model, GPT 4o Mini (gpt_4o_mini), was released on"
        " 2025-01-10, 8 months before this run. The reference is 8 months."
    )
    (later,) = old_model(aged(date(2025, 1, 10), date(2026, 3, 9)))
    assert later.value == 13


def test_old_model_is_silent_at_exactly_eight_months():
    assert old_model(aged(date(2025, 1, 10), date(2025, 9, 10))) == []
    assert old_model(aged(date(2025, 1, 10), date(2025, 2, 1))) == []


def test_old_model_is_silent_without_a_date():
    assert old_model(aged(None, date(2026, 1, 1))) == []
    assert old_model(aged(date(2020, 1, 1), None)) == []
    assert old_model(replace(inputs(), run_date=date(2026, 1, 1))) == []


def test_old_model_clamps_the_day_at_month_end():
    (detection,) = old_model(aged(date(2025, 5, 31), date(2026, 2, 1)))
    assert detection.value == 8
    assert add_months(date(2025, 6, 30), 8) == date(2026, 2, 28)
    assert add_months(date(2023, 6, 30), 8) == date(2024, 2, 29)
    assert add_months(date(2025, 11, 15), 2) == date(2026, 1, 15)
    # 30 June plus 8 months is 28 February: exactly the reference.
    assert old_model(aged(date(2025, 6, 30), date(2026, 2, 28))) == []
    (next_day,) = old_model(aged(date(2025, 6, 30), date(2026, 3, 1)))
    assert next_day.value == 8
    assert whole_months(date(2025, 5, 31), date(2025, 6, 30)) == 1
    assert whole_months(date(2025, 5, 31), date(2025, 6, 29)) == 0


def test_old_model_cuts_a_long_name():
    (detection,) = old_model(
        aged(date(2020, 1, 1), date(2026, 1, 1), name="n" * 200, model="m" * 200)
    )
    assert "n" * 80 + " (" + "m" * 80 + ")" in detection.fact
    assert len(detection.fact) <= 300


# ---- run_detectors, with the fake Kiln ----


def detection(smell: str = "very-long-prompt", detector: str = "x") -> Detection:
    return Detection(smell=smell, detector=detector, scope="harness", fact="A fact.")


def baseline_row(prompt: str, tools: tuple[str, ...] = ()) -> dict:
    return {
        "id": "rc_base",
        "name": "Baseline",
        "prompt": {"prompt": prompt},
        "run_config_properties": {"tools_config": {"tools": list(tools)}},
    }


def events(ctx, kind: str) -> list[dict]:
    return [fields for k, fields in ctx.log.events if k == kind]


async def test_run_detectors_reads_the_baseline_and_emits_the_detections():
    ctx = make_ctx()
    ctx.kiln.run_configs = [
        baseline_row(
            "p" * (LONG_PROMPT_CHARS + 1), ("mcp::a", "mcp::b", "kiln_tool::skill::s1")
        )
    ]
    ctx.kiln.tool_definitions["mcp::a"] = {
        "tool_id": "mcp::a",
        "function_name": "search_all",
        "description": "d" * (LONG_TOOL_DESCRIPTION_CHARS + 1),
        "parameters": {},
    }
    found = await run_detectors(ctx, "rc_base")
    assert [(d.detector, d.smell) for d in found] == [
        ("long_prompt", "very-long-prompt"),
        ("long_tool_description", "very-long-tool-description"),
    ]
    assert "`search_all`" in found[1].fact
    (event,) = events(ctx, "smell_detections")
    assert event["rc"] == "rc_base"
    assert event["count"] == 2
    assert event["detections"] == found
    assert event["unread_tools"] == ["mcp::b"]
    # A skill is read from its text, never from the tool-definition route.
    assert not [c for c in ctx.kiln.calls if c[1].endswith("skill::s1/definition")]
    assert any(
        path.endswith("/run_configs") and role == "tuner_review"
        for _, path, role in ctx.kiln.role_calls
    )


async def test_run_detectors_counts_the_attached_tools_whose_definition_is_unread():
    ctx = make_ctx()
    ctx.kiln.run_configs = [
        baseline_row("short", (*tool_ids(MANY_TOOLS + 1), "kiln_tool::skill::s1"))
    ]
    (found,) = await run_detectors(ctx, "rc_base")
    assert (found.detector, found.smell) == ("many_tools", "too-many-tools")
    assert found.value == MANY_TOOLS + 1
    (event,) = events(ctx, "smell_detections")
    assert len(event["unread_tools"]) == MANY_TOOLS + 1


WORLD = "kiln_tool::openenv::424242000001"
MCP = "mcp::remote::424242000003"


def listed_row(prefix: str, name: str, chars: int = 20) -> dict:
    return {
        "tool_id": f"{prefix}::{name}",
        "name": name,
        "description": "d" * chars,
        "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}},
    }


async def _collected(ctx) -> DetectorInputs:
    from kiln_harness_tuner.smells.run import _collect

    collected, _unread = await _collect(ctx, "rc_base", traces=False)
    return collected


def listing_calls(ctx) -> list[str]:
    return [c[1] for c in ctx.kiln.calls if c[1].endswith("/tools")]


@pytest.mark.parametrize(
    ("prefix", "source", "lead"),
    [
        (WORLD, "openenv", "An OpenEnv world serves this tool"),
        (MCP, "mcp", "An MCP server serves this tool"),
    ],
)
async def test_run_detectors_reads_a_server_tool_from_its_listing(prefix, source, lead):
    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short", (f"{prefix}::search_charges",))]
    listing = ctx.kiln.openenv_tools if source == "openenv" else ctx.kiln.mcp_tools
    listing[prefix.rsplit("::", 1)[1]] = [
        listed_row(prefix, "search_charges", LONG_TOOL_DESCRIPTION_CHARS + 1)
    ]
    (found,) = await run_detectors(ctx, "rc_base")
    assert (found.detector, found.smell) == (
        "long_tool_description",
        "very-long-tool-description",
    )
    assert "`search_charges`" in found.fact
    assert f"{lead}, so Kiln cannot edit its description" in found.fact
    assert "detach it, or wrap it in a code tool" in found.fact
    (event,) = events(ctx, "smell_detections")
    assert event["unread_tools"] == []
    # The definition route connects to an MCP server once for each tool, and
    # needs a running episode for a world tool.
    assert not [c for c in ctx.kiln.calls if c[1].endswith("/definition")]
    collected = await _collected(ctx)
    (definition,) = collected.tool_definitions
    assert definition == {
        "tool_id": f"{prefix}::search_charges",
        "name": "search_charges",
        "description": "d" * (LONG_TOOL_DESCRIPTION_CHARS + 1),
        "parameters": listed_row(prefix, "x")["input_schema"],
        "source": source,
        "editable": False,
    }
    assert collected.unread_tools == ()


@pytest.mark.parametrize("prefix", [WORLD, MCP])
async def test_a_server_tool_schema_counts_toward_the_size_of_the_definitions(prefix):
    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short", (f"{prefix}::search",))]
    listing = ctx.kiln.openenv_tools if prefix == WORLD else ctx.kiln.mcp_tools
    row = listed_row(prefix, "search")
    row["input_schema"] = {
        "type": "object",
        "properties": {"q": {"description": "e" * TOOL_DEFINITIONS_CHARS}},
    }
    listing[prefix.rsplit("::", 1)[1]] = [row]
    (found,) = await run_detectors(ctx, "rc_base")
    assert (found.detector, found.smell) == (
        "tool_definitions_size",
        "tool-definitions-crowd-the-context",
    )
    assert found.value > TOOL_DEFINITIONS_CHARS
    assert "The largest: `search`." in found.fact


async def test_two_tools_of_one_server_share_one_listing_call():
    ctx = make_ctx()
    ctx.kiln.run_configs = [
        baseline_row(
            "short",
            (
                f"{WORLD}::search_charges",
                f"{MCP}::lookup",
                f"{WORLD}::refund",
                f"{MCP}::fetch",
                "kiln_tool::code::c1",
                "kiln_tool::add_numbers",
            ),
        )
    ]
    ctx.kiln.openenv_tools["424242000001"] = [
        listed_row(WORLD, "search_charges"),
        listed_row(WORLD, "refund"),
    ]
    ctx.kiln.mcp_tools["424242000003"] = [
        listed_row(MCP, "lookup"),
        listed_row(MCP, "fetch"),
    ]
    ctx.kiln.tool_definitions["kiln_tool::code::c1"] = {
        "function_name": "c1",
        "description": "x",
    }
    ctx.kiln.tool_definitions["kiln_tool::add_numbers"] = {
        "function_name": "add_numbers",
        "description": "x",
    }
    collected = await _collected(ctx)
    assert [
        (d["name"], d["source"], d["editable"]) for d in collected.tool_definitions
    ] == [
        ("search_charges", "openenv", False),
        ("lookup", "mcp", False),
        ("refund", "openenv", False),
        ("fetch", "mcp", False),
        ("c1", "code", True),
        ("add_numbers", "built_in", False),
    ]
    assert collected.unread_tools == ()
    assert listing_calls(ctx) == [
        "/api/projects/p1/openenv_servers/424242000001/tools",
        "/api/projects/p1/tool_servers/424242000003/tools",
    ]


async def test_a_server_tool_stays_unread_when_its_server_cannot_list_it():
    ctx = make_ctx()
    ctx.kiln.run_configs = [
        baseline_row(
            "short",
            (
                f"{WORLD}::search_charges",
                f"{WORLD}::refund",
                f"{MCP}::lookup",
                f"{MCP}::fetch",
                "kiln_tool::openenv::424242000002::not_served",
            ),
        )
    ]
    # The world server and the MCP server are down: Kiln answers 502.
    ctx.kiln.openenv_tools["424242000001"] = "http502"
    ctx.kiln.mcp_tools["424242000003"] = "http502"
    ctx.kiln.openenv_tools["424242000002"] = [listed_row(WORLD, "other")]
    await run_detectors(ctx, "rc_base")
    (event,) = events(ctx, "smell_detections")
    assert event["unread_tools"] == [
        f"{WORLD}::search_charges",
        f"{WORLD}::refund",
        f"{MCP}::lookup",
        f"{MCP}::fetch",
        "kiln_tool::openenv::424242000002::not_served",
    ]
    # A failed listing is not asked again for the next tool of its server.
    assert len(listing_calls(ctx)) == 3


@pytest.mark.parametrize(
    ("tool_id", "lead"),
    [
        (f"{MCP}::search_charges", "An MCP server serves this tool"),
        (f"{WORLD}::search_charges", "An OpenEnv world serves this tool"),
        ("kiln_tool::add_numbers", "This is a built-in Kiln tool"),
        ("kiln_tool::memory::recall", "This is a built-in Kiln tool"),
    ],
)
def test_a_long_description_of_a_tool_kiln_cannot_edit_names_detach_or_wrap(
    tool_id, lead
):
    from kiln_harness_tuner.smells.config import tool_source

    source = tool_source(tool_id)
    assert source in ("mcp", "openenv", "built_in")
    fixed = {
        "tool_id": tool_id,
        "name": "search_charges",
        "description": "d" * (LONG_TOOL_DESCRIPTION_CHARS + 1),
        "source": source,
        "editable": False,
    }
    editable = {**tool("lookup", LONG_TOOL_DESCRIPTION_CHARS + 1), "editable": True}
    found = BY_ID["long_tool_description"].run(inputs(tools=[fixed, editable]))
    assert found[0].fact.endswith(
        f" {lead}, so Kiln cannot edit its description: detach it, or wrap it"
        " in a code tool with a shorter description."
    )
    assert "Kiln cannot edit" not in found[1].fact
    words = set(re.findall(r"[a-z]+", found[0].fact.lower()))
    assert not words & (JUDGEMENT_WORDS | {"shorten"})
    # The longest name, size and lead still fit the fact's length limit.
    longest = {
        **tool("n" * 200, 10_000_000),
        "tool_id": "kiln_unmanaged::x",
        "editable": False,
    }
    (row,) = BY_ID["long_tool_description"].run(inputs(tools=[longest]))
    assert "detach it" in row.fact


def test_only_code_rag_and_kiln_task_tools_are_editable():
    from kiln_harness_tuner.smells.config import EDITABLE_SOURCES, tool_source

    sources = {
        "kiln_tool::code::c1": "code",
        "kiln_tool::rag::r1": "rag",
        "kiln_task::k1": "kiln_task",
        "mcp::remote::s::t": "mcp",
        "mcp::local::s::t": "mcp",
        "kiln_tool::openenv::w::t": "openenv",
        "kiln_tool::add_numbers": "built_in",
        "kiln_tool::call_kiln_api": "built_in",
        "kiln_tool::memory::recall": "built_in",
        "kiln_unmanaged::x": "other",
    }
    assert {t: tool_source(t) for t in sources} == sources
    assert EDITABLE_SOURCES == {"code", "rag", "kiln_task"}


async def test_run_detectors_skips_when_the_run_config_cannot_be_read():
    ctx = make_ctx()
    assert await run_detectors(ctx, "rc_missing") == []
    (event,) = events(ctx, "smell_detection_skipped")
    assert event["rc"] == "rc_missing"
    assert "rc_missing" in event["reason"]
    assert events(ctx, "smell_detections") == []


async def test_a_detector_that_raises_is_skipped_and_the_others_run():
    def broken(_inputs):
        raise RuntimeError("boom")

    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("p" * (LONG_PROMPT_CHARS + 1))]
    detectors = (Detector("broken", "very-long-prompt", broken), *DETECTORS)
    found = await run_detectors(ctx, "rc_base", detectors=detectors)
    assert [d.detector for d in found] == ["long_prompt"]
    (failed,) = events(ctx, "smell_detector_failed")
    assert failed["detector"] == "broken"
    assert "boom" in failed["reason"]


async def test_a_detection_of_an_unknown_smell_is_dropped():
    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short")]
    detectors = (
        Detector(
            "odd", "no-such-smell", lambda _i: [detection("no-such-smell", "odd")]
        ),
        Detector(
            "known", "tool-search", lambda _i: [detection("tool-search", "known")]
        ),
    )
    found = await run_detectors(ctx, "rc_base", detectors=detectors)
    assert [d.detector for d in found] == ["known"]
    (unknown,) = events(ctx, "smell_unknown")
    assert unknown == {"detector": "odd", "smell": "no-such-smell"}


async def test_trace_stats_are_read_only_for_a_detector_that_reads_traces():
    seen: list[list[dict]] = []

    def record(given: DetectorInputs) -> list[Detection]:
        seen.append(given.trace_stats)
        return []

    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short")]
    ctx.kiln.evals["eval_1"] = make_eval("eval_1", "ec_1")
    ctx.kiln.specs = [{"id": "spec_1", "eval_id": "eval_1", "status": "active"}]
    run = make_run("t1", accuracy=1.0)
    run["task_run_trace"] = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]
    ctx.kiln.results[("eval_1", "rc_base", "train")] = [run]

    await run_detectors(ctx, "rc_base", detectors=(Detector("plain", "x", record),))
    assert seen == [[]]
    assert not [c for c in ctx.kiln.calls if c[1].endswith("/results")]

    traced = Detector("traced", "x", record, reads_traces=True)
    await run_detectors(ctx, "rc_base", detectors=(traced,))
    (stats,) = seen[1]
    assert stats["eval_id"] == "eval_1"
    assert stats["item_id"] == "t1"
    assert stats["assistant_turns"] == 1


async def test_ensure_detections_runs_once_per_baseline():
    ctx = make_ctx()
    long = "p" * (LONG_PROMPT_CHARS + 1)
    ctx.kiln.run_configs = [baseline_row(long), {**baseline_row("x"), "id": "rc_new"}]
    await ensure_detections(ctx, BaselineRef(rc_id="rc_base"))
    await ensure_detections(ctx, BaselineRef(rc_id="rc_base"))
    assert len(events(ctx, "smell_detections")) == 1
    assert [d.detector for d in ctx.detections] == ["long_prompt"]
    # A promotion moves the baseline: the detections are replaced.
    await ensure_detections(ctx, BaselineRef(rc_id="rc_new"))
    assert [e["rc"] for e in events(ctx, "smell_detections")] == ["rc_base", "rc_new"]
    assert ctx.detections == []


async def test_the_planner_input_carries_the_detections():
    ctx = make_ctx()
    seed_baseline(ctx.kiln)
    ctx.kiln.run_configs = [baseline_row("p" * (LONG_PROMPT_CHARS + 1))]
    ctx.dispatch.queue("batch_plan", ok(make_plan(loop_exit="done")))
    await orchestrate(ctx, "g", timeout_mins=180)
    (plan_input,) = ctx.dispatch.calls_to("batch_plan")
    assert [d.detector for d in plan_input.detections] == ["long_prompt"]
    order = [
        k if k != "phase_start" else f"phase_start {f.get('name')}"
        for k, f in ctx.log.events
    ]
    assert order.index("smell_detections") < order.index("phase_start planning")


# ---- the tracker and the report ----


def test_the_tracker_keeps_the_detections_of_each_baseline():
    tracker = make_tracker()
    first = detection(detector="long_prompt")
    tracker.event("smell_detections", rc="rc_1", detections=[first, {"smell": 1}])
    tracker.event(
        "smell_detections", rc="rc_2", detections=[first.model_dump(mode="json")]
    )
    tracker.event("smell_detections", rc=None, detections=[first])
    status = tracker.snapshot()
    assert list(status.detections_by_rc) == ["rc_1", "rc_2"]
    assert status.detections_by_rc["rc_1"] == [first]
    assert status.detections_by_rc["rc_2"] == [first]


@pytest.fixture
def detected_status():
    (found,) = BY_ID["long_prompt"].run(inputs(prompt="p" * (LONG_PROMPT_CHARS + 5)))
    tracker = make_tracker()
    tracker.event("smell_detections", rc="rc_base", detections=[found])
    tracker.event("smell_detections", rc="rc_next", detections=[])
    return tracker.snapshot()


def test_the_report_has_the_smells_appendix(detected_status, tmp_path):
    text = render_smells_appendix(detected_status)
    assert text.startswith("## Design review\n")
    # No review event: the run had no reviewer (an old log).
    assert "Baseline `rc_base`. Design review: not run." in text
    assert "rc_next" not in text
    assert "| very-long-prompt | The system prompt has 200,005 characters." in text
    assert "| 200,000 |" in text
    assert thresholds.LONG_PROMPT_CHARS_SOURCE in text


def test_the_smells_appendix_is_left_out_without_a_detection():
    assert render_smells_appendix(make_tracker().snapshot()) == ""
    tracker = make_tracker()
    tracker.event("smell_detections", rc="rc_base", detections=[])
    assert render_smells_appendix(tracker.snapshot()) == ""


async def test_the_written_report_carries_the_smells_appendix(tmp_path):
    from kiln_harness_tuner.report import ReportWriter

    (found,) = BY_ID["long_prompt"].run(inputs(prompt="p" * (LONG_PROMPT_CHARS + 1)))
    tracker = make_tracker()
    tracker.event("smell_detections", rc="rc_base", detections=[found])
    writer = ReportWriter(tracker, "r1", tmp_path / "reports")
    path = await writer.write_fallback(make_ctx(), "wrap_up")
    assert "\n## Design review\n" in open(path, encoding="utf-8").read()


async def test_an_unreadable_knowledge_skill_keeps_every_detection(monkeypatch):

    def unreadable():
        raise FileNotFoundError("no references/")

    monkeypatch.setattr("kiln_harness_tuner.smells.run.installed_knowledge", unreadable)
    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short", ("mcp::a",))]
    # The OpenAI form of a definition is read too.
    ctx.kiln.tool_definitions["mcp::a"] = {
        "type": "function",
        "function": {"name": "fetch", "description": "d" * 5000},
    }
    odd = Detector("odd", "no-such-smell", lambda _i: [detection("no-such-smell")])
    found = await run_detectors(ctx, "rc_base", detectors=(odd, *DETECTORS))
    assert [d.smell for d in found] == ["no-such-smell", "very-long-tool-description"]
    assert "`fetch`" in found[1].fact
    assert events(ctx, "knowledge_unreadable") == [{"reason": "no references/"}]


async def test_a_quota_error_is_not_swallowed(monkeypatch):
    from kiln_harness_tuner.provider_errors import ProviderQuotaError
    from kiln_harness_tuner.schemas import ErrorInfo

    async def quota(*_args, **_kwargs):
        raise ProviderQuotaError(
            ErrorInfo(error_class="quota_exhausted", detail="out of credits")
        )

    monkeypatch.setattr("kiln_harness_tuner.smells.run.rc_texts", quota)
    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short")]
    with pytest.raises(ProviderQuotaError):
        await run_detectors(ctx, "rc_base")
    with pytest.raises(ProviderQuotaError):
        await ensure_detections(ctx, BaselineRef(rc_id="rc_base"))


async def test_a_detector_that_returns_no_detection_object_is_skipped():
    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("p" * (LONG_PROMPT_CHARS + 1))]
    odd = Detector("odd", "very-long-prompt", lambda _i: ["not a detection"])
    found = await run_detectors(ctx, "rc_base", detectors=(odd, *DETECTORS))
    assert [d.detector for d in found] == ["long_prompt"]
    assert [e["detector"] for e in events(ctx, "smell_detector_failed")] == ["odd"]


async def test_a_knowledge_read_error_keeps_every_detection(monkeypatch):
    def unreadable():
        raise PermissionError("references/ cannot be read")

    monkeypatch.setattr("kiln_harness_tuner.smells.run.installed_knowledge", unreadable)
    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short")]
    odd = Detector("odd", "no-such-smell", lambda _i: [detection("no-such-smell")])
    assert [d.smell for d in await run_detectors(ctx, "rc_base", detectors=(odd,))] == [
        "no-such-smell"
    ]
    assert len(events(ctx, "knowledge_unreadable")) == 1


async def test_ensure_detections_never_raises(monkeypatch):
    async def broken(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("kiln_harness_tuner.smells.run.run_detectors", broken)
    ctx = make_ctx()
    ctx.detections = [detection()]
    await ensure_detections(ctx, BaselineRef(rc_id="rc_base"))
    assert ctx.detections == []
    (skipped,) = events(ctx, "smell_detection_skipped")
    assert skipped == {"rc": "rc_base", "reason": "RuntimeError: boom"}


async def test_an_eval_whose_train_rows_cannot_be_read_gives_no_trace_stats():
    seen: list[list[dict]] = []

    def record(given: DetectorInputs) -> list[Detection]:
        seen.append(given.trace_stats)
        return []

    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short")]
    for eval_id in ("eval_1", "eval_2"):
        ctx.kiln.evals[eval_id] = make_eval(eval_id, f"ec_{eval_id}")
    ctx.kiln.specs = [
        {"id": f"spec_{e}", "eval_id": e, "status": "active"}
        for e in ("eval_1", "eval_2")
    ]
    ctx.kiln.results_behaviors[("eval_1", "rc_base", "train")] = ["http500"] * 5
    # A row with no trace gives no stats.
    ctx.kiln.results[("eval_2", "rc_base", "train")] = [make_run("t1", accuracy=1)]
    traced = Detector("traced", "x", record, reads_traces=True)
    await run_detectors(ctx, "rc_base", detectors=(traced,))
    assert seen == [[]]


def dated_catalog(model: str, release_date: str | None) -> Catalog:
    return Catalog(
        models=[
            CatalogModel(model=model, display_name="GPT 4o", release_date=release_date)
        ]
    )


def model_row(model: str = "gpt_4o") -> dict:
    row = baseline_row("short")
    row["run_config_properties"].update(model_name=model, model_provider_name="openai")
    return row


async def test_collect_reads_the_release_date_from_the_catalogue():
    ctx = make_ctx()
    ctx.kiln.run_configs = [model_row()]
    ctx.model_catalog = dated_catalog("gpt_4o", "2024-05-13")
    ctx.run_started_at = datetime(2025, 2, 14, 9, 30)
    found = await run_detectors(ctx, "rc_base")
    (detection,) = [d for d in found if d.detector == "old_model"]
    assert detection.value == 9
    assert "GPT 4o (gpt_4o), was released on 2024-05-13" in detection.fact

    seen: list[DetectorInputs] = []

    def record(given: DetectorInputs) -> list[Detection]:
        seen.append(given)
        return []

    await run_detectors(ctx, "rc_base", detectors=(Detector("r", "x", record),))
    assert seen[-1].model == ModelFacts("openai", "gpt_4o", "GPT 4o", date(2024, 5, 13))
    assert seen[-1].run_date == date(2025, 2, 14)
    # The catalogue is the snapshot: the detector makes no call to Kiln for it.
    assert not [c for c in ctx.kiln.calls if "available_models" in c[1]]


@pytest.mark.parametrize(
    ("catalog", "model"),
    [
        (None, "gpt_4o"),
        (dated_catalog("gpt_4o", "2024-05-13"), "ft_custom_1"),
        (dated_catalog("gpt_4o", "not a date"), "gpt_4o"),
        (dated_catalog("gpt_4o", None), "gpt_4o"),
    ],
    ids=["no catalogue", "a model it lacks", "a bad date", "no date"],
)
async def test_old_model_is_silent_when_the_catalogue_has_no_date(catalog, model):
    ctx = make_ctx()
    ctx.kiln.run_configs = [model_row(model)]
    ctx.model_catalog = catalog
    ctx.run_started_at = datetime(2030, 1, 1)
    found = await run_detectors(ctx, "rc_base")
    assert not [d for d in found if d.detector == "old_model"]


async def test_a_run_config_without_a_model_gives_no_model_facts():
    seen: list[DetectorInputs] = []

    def record(given: DetectorInputs) -> list[Detection]:
        seen.append(given)
        return []

    ctx = make_ctx()
    ctx.kiln.run_configs = [baseline_row("short")]
    await run_detectors(ctx, "rc_base", detectors=(Detector("r", "x", record),))
    (given,) = seen
    assert given.model is None
    assert given.run_date is None

from dataclasses import replace
from datetime import date

import pytest

from kiln_server.smell_checks import (
    ModelRelease,
    SkillText,
    SmellInputs,
    ToolText,
    add_months,
    run_smell_checks,
    skill_description,
    whole_months,
)


def inputs(offset: int) -> SmellInputs:
    skills = [
        SkillText(
            f"kiln_tool::skill::{i}",
            f"guide{i}",
            f"---\ndescription: {'s' * (1024 + offset)}\n---\n\n{'b' * (400 - offset)}  \n",
            ["SKILL.md"],
        )
        for i in range(20 + offset)
    ]
    tool_ids = [f"t{i}" for i in range(40 + offset)]
    return SmellInputs(
        "p" * (200000 + offset),
        [*tool_ids, tool_ids[0], *(s.tool_id for s in skills), skills[0].tool_id],
        [ToolText(t, t, "d" * (4096 + offset)) for t in tool_ids],
        skills,
        ModelRelease("model", "Model", date(2025, 1, 10)),
        date(2025, 9, 10 + offset),
    )


@pytest.mark.parametrize("offset", [-1, 0])
def test_reference_and_inside_are_silent(offset):
    assert run_smell_checks(inputs(offset)) == []


def test_all_seven_just_outside_reference_in_attachment_order():
    rows = run_smell_checks(inputs(1))
    assert [r.detector for r in rows] == [
        "long_prompt",
        *(["long_tool_description"] * 41),
        *(["long_skill_description"] * 21),
        "many_tools",
        "old_model",
        "many_skills",
        *(["small_skill"] * 21),
    ]
    assert [(r.value, r.reference) for r in rows] == [
        (200001, 200000),
        *([(4097, 4096)] * 41),
        *([(1025, 1024)] * 21),
        (41, 40),
        (8, 8),
        (21, 20),
        *([(399, 400)] * 21),
    ]
    assert all(
        r.scope == "harness" and r.reference_source and len(r.fact) <= 300 for r in rows
    )
    assert "`t0`" in rows[1].fact and "`t40`" in rows[41].fact
    assert rows[-1].fact.startswith("The body of the skill `guide20`")
    assert rows[-22].fact.endswith("Their descriptions have 21,525 characters in all.")


def test_counts_use_all_attachment_ids_even_with_unavailable_texts():
    partial = replace(
        inputs(1),
        prompt=None,
        tools=[ToolText("t0", "name", None)],
        skills=[],
        model=None,
    )
    rows = run_smell_checks(partial)
    assert [(r.detector, r.value) for r in rows] == [
        ("many_tools", 41),
        ("many_skills", 21),
    ]
    assert "descriptions" not in rows[1].fact


@pytest.mark.parametrize("resource", ["references/help.md", "assets/template.txt"])
def test_additional_readable_text_prevents_small_skill(resource):
    skill = SkillText(
        "kiln_tool::skill::s", "s", "instructions", ["SKILL.md", resource]
    )
    assert run_smell_checks(replace(inputs(0), skills=[skill])) == []


@pytest.mark.parametrize(
    "md, expected",
    [
        ("plain", None),
        ("---\ndescription: missing end", None),
        ("---\nnot: [\n---", None),
        ("---\ndescription: [one]\n---", None),
        ("---\ndescription: >\n  long\n  name\n---", "long name"),
    ],
)
def test_only_text_descriptions_in_closed_frontmatter_count(md, expected):
    assert skill_description(md) == expected


@pytest.mark.parametrize(
    "released,today,months",
    [
        (date(2025, 1, 10), date(2026, 3, 9), 13),
        (date(2025, 5, 31), date(2026, 2, 1), 8),
        (date(2025, 6, 30), date(2026, 2, 28), None),
        (date(2025, 6, 30), date(2026, 3, 1), 8),
        (date(9999, 12, 1), date(9999, 12, 15), None),
        (None, date(2026, 1, 1), None),
    ],
)
def test_model_age_calendar_boundary(released, today, months):
    model = ModelRelease("m" * 500, "n" * 500, released)
    rows = run_smell_checks(replace(inputs(0), model=model, today=today))
    assert [row.value for row in rows] == ([] if months is None else [months])
    assert all(len(row.fact) <= 300 for row in rows)


def test_month_end_and_leap_year():
    assert add_months(date(2023, 6, 30), 8) == date(2024, 2, 29)
    assert whole_months(date(2025, 5, 31), date(2025, 6, 30)) == 1
    assert whole_months(date(2025, 5, 31), date(2025, 6, 29)) == 0

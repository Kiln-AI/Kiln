"""The prompt and skill text a run config gives the subject model, read by
code (`kiln_harness_tuner.prompt_text`) — what the generality check and the integrity
checks compare."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import pytest
import respx

from conftest import make_ctx
from kiln_harness_tuner.kiln import KilnClient
from kiln_harness_tuner.prompt_text import (
    ASSET_MAX_BYTES,
    prompt_strings,
    rc_texts,
    read_sub_agent_text,
)
from kiln_harness_tuner.reference_check import check_references
from kiln_harness_tuner.sub_agents import SubAgent

PROMPT = "You answer depot questions. Be concise. Use the depot-api skill."
SKILL_LINES = ("Call the API once per question.", "Retry once on a 429.")
REFERENCE = "Code 7 means a held pallet.\nCode 9 means a lost pallet.\n"


def skill_md(name: str, *lines: str) -> str:
    head = ["---", f"name: {name}", "description: How to call the API.", "---"]
    return "\n".join([*head, "", *lines, ""])


def install_skill(
    project: Path,
    skill_id: str,
    name: str,
    skill_text: str,
    references: dict[str, str | bytes] | None = None,
    derived_from: tuple[str, ...] = (),
) -> None:
    """One installed skill on disk, in the layout the skill installer writes."""
    directory = project / "skills" / f"{skill_id} - {name}"
    (directory / "references").mkdir(parents=True)
    (directory / "SKILL.md").write_text(skill_text, encoding="utf-8")
    for path, text in (references or {}).items():
        target = directory / "references" / path
        if isinstance(text, bytes):
            target.write_bytes(text)
        else:
            target.write_text(text, encoding="utf-8")
    sidecar = {
        "id": skill_id,
        "name": name,
        "provenance": {"derived_from_ids": list(derived_from)},
    }
    (directory / "skill.kiln").write_text(json.dumps(sidecar), encoding="utf-8")


def skill_rc(rc_id: str, prompt: str, *skill_ids: str) -> dict:
    tools = [f"kiln_tool::skill::{i}" for i in skill_ids]
    return {
        "id": rc_id,
        "name": rc_id,
        "prompt": {"prompt": prompt},
        "run_config_properties": {"tools_config": {"tools": tools}},
    }


def on_disk(ctx, project: Path) -> None:
    ctx.kiln.skill_fixture_root = project
    ctx.target = ctx.target.model_copy(update={"project_path": str(project)})


def _skill_ctx(project: Path, *run_configs: dict):
    ctx = make_ctx()
    on_disk(ctx, project)
    install_skill(
        project,
        "sk1",
        "depot-api",
        skill_md("depot-api", *SKILL_LINES),
        {"codes.md": REFERENCE},
    )
    ctx.kiln.run_configs = [skill_rc("rc_base", PROMPT, "sk1"), *run_configs]
    return ctx


def test_a_frozen_prompt_is_read_by_its_text_not_its_name():
    # A frozen prompt dict carries name, description and generator_id: only
    # `prompt` and `chain_of_thought_instructions` are what the model sees.
    frozen = {
        "name": "Baseline prompt",
        "description": "frozen at setup",
        "generator_id": "simple_prompt_builder",
        "prompt": PROMPT,
        "chain_of_thought_instructions": "Think first.",
    }
    assert prompt_strings({"prompt": frozen}) == [PROMPT, "Think first."]


class TestSkillText:
    async def test_a_run_config_reads_its_served_skills(self, tmp_path):
        ctx = _skill_ctx(tmp_path)
        texts = await rc_texts(ctx, ["rc_base", "rc_missing"])
        base = texts["rc_base"]
        assert base.prompt == PROMPT
        assert base.skill_ids == ("sk1",)
        assert base.skills is not None
        skill = base.skills["sk1"]
        assert skill.name == "depot-api"
        assert skill.files == {
            "SKILL.md": skill_md("depot-api", *SKILL_LINES),
            "references/codes.md": REFERENCE,
        }
        missing = texts["rc_missing"]
        assert missing.prompt is None and missing.skills is None

    async def test_a_skill_not_on_disk_makes_the_skills_unreadable(self, tmp_path):
        ctx = _skill_ctx(tmp_path, skill_rc("rc_two", PROMPT, "sk1", "sk_gone"))
        texts = await rc_texts(ctx, ["rc_base", "rc_two"])
        assert texts["rc_two"].skill_ids == ("sk1", "sk_gone")
        assert texts["rc_two"].skills is None
        assert texts["rc_two"].prompt == PROMPT  # the prompt still reads
        assert texts["rc_base"].skills is not None


@respx.mock
async def test_native_checks_read_served_skill_text_and_archived_names(tmp_path):
    ctx = _skill_ctx(tmp_path)
    skills = "http://kiln/api/projects/p1/skills"
    base = f"{skills}/sk1"
    binary_path = "assets/" + "nested-folder/" * 40 + "binary"
    files = {
        "SKILL.md": '""',
        "references/nested/check #1?": '{"rule":"archived-skill"}',
        "assets/notes": "",
    }
    respx.get(skills).respond(
        json=[
            {"id": "sk1", "name": "depot-api"},
            {"id": "sk2", "name": "archived-skill", "is_archived": True},
        ]
    )
    respx.get(base).respond(
        json={
            "id": "sk1",
            "name": "served-name",
            "provenance": {"derived_from_ids": ["parent-skill"]},
        }
    )
    respx.get(f"{base}/files").respond(
        json={
            "files": [
                *(
                    {"path": path, "size_bytes": len(content)}
                    for path, content in files.items()
                ),
                {"path": "assets/large", "size_bytes": ASSET_MAX_BYTES + 1},
                {"path": binary_path, "size_bytes": 2},
            ]
        }
    )
    for path, content in files.items():
        respx.get(f"{base}/files/{quote(path)}").respond(text=content)
    respx.get(f"{base}/files/{binary_path}").respond(
        422, json={"message": f"{binary_path} is not UTF-8 text"}
    )
    rows = [skill_rc("parent", "Plain"), skill_rc("child", "Plain", "sk1")]
    respx.get("http://kiln/api/projects/p1/tasks/t1/run_configs").respond(json=rows)
    async with KilnClient("http://kiln") as kiln:
        ctx.kiln = kiln
        result = await rc_texts(ctx, ["child"])
        read = result["child"].skills["sk1"]
        assert (read.name, read.files, read.derived_from) == (
            "served-name",
            files,
            ("parent-skill",),
        )
        sub = SubAgent("kiln_task::sub", "sub", "", "t1", "child", {}, rows[1])
        nested = await read_sub_agent_text(ctx, sub)
        assert (
            nested.files["skill served-name, references/nested/check #1?"]
            == files["references/nested/check #1?"]
        )
        check = await check_references(ctx, "child", "parent")
        assert check.status == "found" and "archived" in check.findings[0]
        respx.get(skills).respond(404)
        check = await check_references(ctx, "child", "parent")
        assert check.status == "unchecked" and "project's skill list" in check.note


@pytest.mark.parametrize(
    "path,status",
    [
        ("references/note", 404),
        ("references/note", 422),
        ("assets/note", 404),
        ("references/../other", None),
    ],
)
@respx.mock
async def test_native_unreadable_file_marks_whole_skill_unreadable_despite_disk_copy(
    tmp_path, path, status
):
    ctx = _skill_ctx(tmp_path)
    base = "http://kiln/api/projects/p1/skills/sk1"
    respx.get(base).respond(json={"id": "sk1", "name": "depot-api"})
    respx.get(f"{base}/files").respond(
        json={
            "files": [
                {"path": "SKILL.md", "size_bytes": 1},
                {"path": path, "size_bytes": 1},
            ]
        }
    )
    respx.get(f"{base}/files/SKILL.md").respond(text="x")
    if status is not None:
        respx.get(f"{base}/files/{path}").respond(
            status, json={"detail": f"{path} is not UTF-8 text"}
        )
    respx.get(
        "http://kiln/api/projects/p1/tasks/t1/run_configs",
        headers={"X-Kiln-Role": "tuner_review"},
    ).respond(json=[skill_rc("rc_base", PROMPT, "sk1")])
    async with KilnClient("http://kiln") as kiln:
        ctx.kiln = kiln
        read = await rc_texts(
            ctx, ["rc_base"], listing=[skill_rc("rc_base", PROMPT, "sk1")]
        )
        assert read["rc_base"].skills is None

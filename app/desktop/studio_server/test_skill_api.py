from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.provenance import KilnArtifactProvenance
from kiln_ai.datamodel.skill import Skill
from kiln_server.custom_errors import connect_custom_errors

from app.desktop.studio_server.skill_api import connect_skill_api
from app.desktop.studio_server.tool_api import connect_tool_servers_api

STORED_PROVENANCES = [
    {"origin": "tool", "notes": "x" * 2500},
    {"notes": "written before origin existed"},
    {"origin": "agent", "derived_from_ids": ["dup", "dup", ""]},
]


@pytest.fixture
def app():
    test_app = FastAPI()
    connect_custom_errors(test_app)
    connect_skill_api(test_app)
    connect_tool_servers_api(test_app)
    return test_app


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def test_project(tmp_path):
    project_path = tmp_path / "test_project" / "project.kiln"
    project_path.parent.mkdir()
    project = Project(name="Test Project", path=project_path)
    project.save_to_file()
    return project


@pytest.fixture
def mock_project_from_id(test_project):
    with (
        patch(
            "app.desktop.studio_server.skill_api.project_from_id",
            return_value=test_project,
        ) as mock_skill,
        patch(
            "app.desktop.studio_server.tool_api.project_from_id",
            return_value=test_project,
        ),
    ):
        yield mock_skill


@pytest.fixture
def sample_skill_data():
    return {
        "name": "code-review",
        "description": "Reviews code for quality and best practices.",
        "body": "## Code Review Skill\n\nCheck for:\n- Naming conventions\n- Error handling\n- Test coverage",
    }


@pytest.fixture
def saved_skill(test_project):
    skill = Skill(
        name="test-skill",
        description="A test skill for unit tests.",
        parent=test_project,
    )
    skill.save_to_file()
    skill.save_skill_md("## Test Skill\n\nDo the test thing.")
    return skill


class TestCreateSkill:
    def test_create_skill_success(
        self, client, test_project, mock_project_from_id, sample_skill_data
    ):
        response = client.post(
            f"/api/projects/{test_project.id}/skills",
            json=sample_skill_data,
        )
        assert response.status_code == 200
        result = response.json()
        assert result["name"] == "code-review"
        assert result["description"] == "Reviews code for quality and best practices."
        assert "id" in result

        skill = Skill.from_id_and_parent_path(result["id"], test_project.path)
        assert skill is not None
        assert skill.references_dir().is_dir()

    def test_create_skill_invalid_name(
        self, client, test_project, mock_project_from_id
    ):
        response = client.post(
            f"/api/projects/{test_project.id}/skills",
            json={
                "name": "Invalid Name!",
                "description": "Bad name.",
                "body": "content",
            },
        )
        assert response.status_code == 422

    def test_create_skill_missing_body(
        self, client, test_project, mock_project_from_id
    ):
        response = client.post(
            f"/api/projects/{test_project.id}/skills",
            json={
                "name": "no-body",
                "description": "Missing body field.",
            },
        )
        assert response.status_code == 422


class TestCreateSkillProvenance:
    def test_create_with_valid_provenance(
        self, client, test_project, mock_project_from_id, sample_skill_data, saved_skill
    ):
        sample_skill_data["provenance"] = {
            "origin": "human",
            "derived_from_ids": [saved_skill.id],
            "notes": "Cloned from the test skill.",
        }
        response = client.post(
            f"/api/projects/{test_project.id}/skills",
            json=sample_skill_data,
        )
        assert response.status_code == 200
        result = response.json()
        assert result["provenance"]["origin"] == "human"
        assert result["provenance"]["derived_from_ids"] == [saved_skill.id]
        assert result["provenance"]["notes"] == "Cloned from the test skill."

        # Persisted and returned on read.
        loaded = Skill.from_id_and_parent_path(result["id"], test_project.path)
        assert loaded is not None
        assert loaded.provenance is not None
        assert loaded.provenance.derived_from_ids == [saved_skill.id]

        read = client.get(f"/api/projects/{test_project.id}/skills/{result['id']}")
        assert read.json()["provenance"]["origin"] == "human"

    def test_create_without_provenance_is_none(
        self, client, test_project, mock_project_from_id, sample_skill_data
    ):
        response = client.post(
            f"/api/projects/{test_project.id}/skills",
            json=sample_skill_data,
        )
        assert response.status_code == 200
        assert response.json()["provenance"] is None

    def test_create_derived_from_unknown_sibling_400(
        self, client, test_project, mock_project_from_id, sample_skill_data
    ):
        sample_skill_data["provenance"] = {
            "origin": "human",
            "derived_from_ids": ["does-not-exist"],
        }
        response = client.post(
            f"/api/projects/{test_project.id}/skills",
            json=sample_skill_data,
        )
        assert response.status_code == 400
        assert "unknown sibling" in response.json()["message"]
        assert test_project.skills() == []

    def test_create_derived_from_archived_sibling_allowed(
        self, client, test_project, mock_project_from_id, sample_skill_data
    ):
        archived = Skill(
            name="archived-parent",
            description="Archived lineage parent.",
            is_archived=True,
            parent=test_project,
        )
        archived.save_to_file()
        archived.save_skill_md("Archived body")

        sample_skill_data["provenance"] = {
            "origin": "human",
            "derived_from_ids": [archived.id],
        }
        response = client.post(
            f"/api/projects/{test_project.id}/skills",
            json=sample_skill_data,
        )
        assert response.status_code == 200
        assert response.json()["provenance"]["derived_from_ids"] == [archived.id]

    @pytest.mark.parametrize(
        "provenance",
        [
            {"origin": "banana"},
            {"origin": None},
            {"derived_from_ids": ["a"]},  # origin missing
            {"origin": "human", "derived_from_ids": ["a", "a"]},  # duplicate
            {"origin": "human", "notes": "x" * 2001},  # over-length
        ],
    )
    def test_create_invalid_provenance_422(
        self,
        client,
        test_project,
        mock_project_from_id,
        sample_skill_data,
        provenance,
    ):
        sample_skill_data["provenance"] = provenance
        response = client.post(
            f"/api/projects/{test_project.id}/skills",
            json=sample_skill_data,
        )
        assert response.status_code == 422

    @pytest.mark.parametrize("stored", STORED_PROVENANCES)
    def test_read_forward_compat_provenance_does_not_500(
        self, client, test_project, mock_project_from_id, stored
    ):
        # A skill whose stored provenance is valid only on load (unknown or
        # missing origin, over-length notes, dirty ids) must be readable via the
        # list and get endpoints, returned as-is, never 500.
        skill = Skill(
            name="future-skill",
            description="From a newer client.",
            provenance=KilnArtifactProvenance.model_validate(
                stored, context={"loading_from_file": True}
            ),
            parent=test_project,
        )
        skill.save_to_file()

        listed = client.get(f"/api/projects/{test_project.id}/skills")
        fetched = client.get(f"/api/projects/{test_project.id}/skills/{skill.id}")

        assert listed.status_code == 200, listed.text
        assert fetched.status_code == 200, fetched.text
        for returned in (listed.json()[0]["provenance"], fetched.json()["provenance"]):
            assert returned["origin"] == stored.get("origin")
            assert returned["notes"] == stored.get("notes")
            assert returned["derived_from_ids"] == stored.get("derived_from_ids", [])

    def test_patch_forward_compat_provenance_does_not_500(
        self, client, test_project, mock_project_from_id
    ):
        # Archiving/renaming a skill whose stored provenance was lenient-loaded
        # (unknown origin, over-length notes, dirty ids) must not re-validate it
        # in create mode: the update path returns 200 and preserves provenance.
        skill = Skill.model_validate(
            {
                "name": "future-skill",
                "description": "From a newer client.",
                "provenance": {
                    "origin": "future_origin",
                    "derived_from_ids": ["dup", "dup"],
                    "notes": "y" * 3000,
                },
            },
            context={"loading_from_file": True},
        )
        skill.parent = test_project
        skill.save_to_file()
        skill_id = skill.id
        assert skill_id is not None

        response = client.patch(
            f"/api/projects/{test_project.id}/skills/{skill_id}",
            json={"is_archived": True},
        )
        assert response.status_code == 200
        assert response.json()["is_archived"] is True
        assert response.json()["provenance"]["origin"] == "future_origin"

        reloaded = Skill.from_id_and_parent_path(skill_id, test_project.path)
        assert reloaded is not None
        assert reloaded.provenance is not None
        assert reloaded.provenance.origin == "future_origin"
        assert reloaded.provenance.notes == "y" * 3000

    def test_patch_cannot_set_provenance(
        self, client, test_project, mock_project_from_id, saved_skill
    ):
        # provenance is not a field on the update model (structural omission):
        # a PATCH carrying it leaves stored provenance unchanged.
        from app.desktop.studio_server.skill_api import SkillUpdateRequest

        assert "provenance" not in SkillUpdateRequest.model_fields

        response = client.patch(
            f"/api/projects/{test_project.id}/skills/{saved_skill.id}",
            json={"is_archived": True, "provenance": {"origin": "agent"}},
        )
        assert response.status_code == 200
        reloaded = Skill.from_id_and_parent_path(saved_skill.id, test_project.path)
        assert reloaded is not None
        assert reloaded.provenance is None


class TestGetSkills:
    def test_list_skills_empty(self, client, test_project, mock_project_from_id):
        response = client.get(f"/api/projects/{test_project.id}/skills")
        assert response.status_code == 200
        assert response.json() == []

    def test_list_skills(self, client, test_project, mock_project_from_id, saved_skill):
        response = client.get(f"/api/projects/{test_project.id}/skills")
        assert response.status_code == 200
        result = response.json()
        assert len(result) == 1
        assert result[0]["name"] == "test-skill"

    def test_get_skill_by_id(
        self, client, test_project, mock_project_from_id, saved_skill
    ):
        response = client.get(
            f"/api/projects/{test_project.id}/skills/{saved_skill.id}"
        )
        assert response.status_code == 200
        result = response.json()
        assert result["name"] == "test-skill"
        assert result["description"] == "A test skill for unit tests."
        assert "skill_md" not in result

    def test_get_skill_not_found(self, client, test_project, mock_project_from_id):
        response = client.get(f"/api/projects/{test_project.id}/skills/nonexistent-id")
        assert response.status_code == 404
        assert response.json()["message"].startswith(
            "Skill not found. ID: nonexistent-id."
        )


class TestGetSkillContent:
    def test_get_skill_content(
        self, client, test_project, mock_project_from_id, saved_skill
    ):
        response = client.get(
            f"/api/projects/{test_project.id}/skills/{saved_skill.id}/content"
        )
        assert response.status_code == 200
        result = response.json()
        assert "## Test Skill" in result["skill_md"]
        assert "## Test Skill" in result["body"]

    def test_get_skill_content_not_found(
        self, client, test_project, mock_project_from_id
    ):
        response = client.get(
            f"/api/projects/{test_project.id}/skills/nonexistent-id/content"
        )
        assert response.status_code == 404

    def test_get_skill_content_missing_file(
        self, client, test_project, mock_project_from_id
    ):
        skill = Skill(
            name="no-md-skill",
            description="Skill without SKILL.md.",
            parent=test_project,
        )
        skill.save_to_file()
        response = client.get(
            f"/api/projects/{test_project.id}/skills/{skill.id}/content"
        )
        assert response.status_code == 200
        assert response.json()["skill_md"] == ""
        assert response.json()["body"] == ""


class TestUpdateSkill:
    def test_update_skill_not_found(self, client, test_project, mock_project_from_id):
        response = client.patch(
            f"/api/projects/{test_project.id}/skills/nonexistent-id",
            json={"is_archived": True},
        )
        assert response.status_code == 404


class TestArchiveSkill:
    def test_archive_skill(
        self, client, test_project, mock_project_from_id, saved_skill
    ):
        response = client.patch(
            f"/api/projects/{test_project.id}/skills/{saved_skill.id}",
            json={"is_archived": True},
        )
        assert response.status_code == 200
        assert response.json()["is_archived"] is True

        response = client.get(
            f"/api/projects/{test_project.id}/skills/{saved_skill.id}"
        )
        assert response.status_code == 200
        assert response.json()["is_archived"] is True

    def test_unarchive_skill(
        self, client, test_project, mock_project_from_id, saved_skill
    ):
        client.patch(
            f"/api/projects/{test_project.id}/skills/{saved_skill.id}",
            json={"is_archived": True},
        )
        response = client.patch(
            f"/api/projects/{test_project.id}/skills/{saved_skill.id}",
            json={"is_archived": False},
        )
        assert response.status_code == 200
        assert response.json()["is_archived"] is False


class TestAvailableToolsSkillIntegration:
    def test_available_tools_includes_skills(
        self, client, test_project, mock_project_from_id, saved_skill
    ):
        response = client.get(f"/api/projects/{test_project.id}/available_tools")
        assert response.status_code == 200
        result = response.json()

        skill_set = next(
            (s for s in result if s["type"] == "skill"),
            None,
        )
        assert skill_set is not None
        assert skill_set["set_name"] == "Skills"
        assert len(skill_set["tools"]) == 1
        assert skill_set["tools"][0]["name"] == "test-skill"
        assert skill_set["tools"][0]["description"] == "A test skill for unit tests."
        assert skill_set["tools"][0]["id"] == f"kiln_tool::skill::{saved_skill.id}"

    def test_available_tools_no_skills(
        self, client, test_project, mock_project_from_id
    ):
        response = client.get(f"/api/projects/{test_project.id}/available_tools")
        assert response.status_code == 200
        result = response.json()

        skill_set = next(
            (s for s in result if s["type"] == "skill"),
            None,
        )
        assert skill_set is None

    def test_available_tools_multiple_skills(
        self, client, test_project, mock_project_from_id
    ):
        for i in range(3):
            s = Skill(
                name=f"skill-{i}",
                description=f"Skill number {i}.",
                parent=test_project,
            )
            s.save_to_file()
            s.save_skill_md(f"Body for skill {i}")

        response = client.get(f"/api/projects/{test_project.id}/available_tools")
        assert response.status_code == 200
        result = response.json()

        skill_set = next(
            (s for s in result if s["type"] == "skill"),
            None,
        )
        assert skill_set is not None
        assert len(skill_set["tools"]) == 3
        tool_names = {t["name"] for t in skill_set["tools"]}
        assert tool_names == {"skill-0", "skill-1", "skill-2"}
        for tool in skill_set["tools"]:
            assert tool["id"].startswith("kiln_tool::skill::")

    def test_available_tools_excludes_archived_skills(
        self, client, test_project, mock_project_from_id
    ):
        active = Skill(
            name="active-skill",
            description="Active.",
            parent=test_project,
        )
        active.save_to_file()
        active.save_skill_md("Active body")
        archived = Skill(
            name="archived-skill",
            description="Archived.",
            is_archived=True,
            parent=test_project,
        )
        archived.save_to_file()
        archived.save_skill_md("Archived body")

        response = client.get(f"/api/projects/{test_project.id}/available_tools")
        assert response.status_code == 200
        result = response.json()

        skill_set = next(
            (s for s in result if s["type"] == "skill"),
            None,
        )
        assert skill_set is not None
        assert len(skill_set["tools"]) == 1
        assert skill_set["tools"][0]["name"] == "active-skill"


def test_folder_routes_on_desktop_app(tmp_path, test_project, monkeypatch):
    from app.desktop.desktop_server import make_app

    monkeypatch.setattr(
        "kiln_server.project_api.project_from_id_core",
        lambda project_id: test_project if project_id == test_project.id else None,
    )
    monkeypatch.setenv("KILN_SKIP_REMOTE_MODEL_LIST", "true")
    client = TestClient(make_app())
    base = f"/api/projects/{test_project.id}/skills"
    root = tmp_path / "source"
    root.mkdir()
    manifest = root / "SKILL.md"
    manifest.write_text("---\nname: same-name\ndescription: Example.\n---\n\nBody.\n")
    resources = {
        "references/nested/notes": "héllo\r\n次\n",
        "assets/image.txt": "sketch\n",
    }
    for relative, content in resources.items():
        target = root / relative
        target.parent.mkdir(parents=True)
        target.write_bytes(content.encode())
    request = {"folder_path": str(root)}
    assert (
        client.post(
            "/api/projects/unknown/skills/from_folder", json=request
        ).status_code
        == 404
    )
    assert (
        client.post(base + "/from_folder", json={"folder_path": ""}).status_code == 422
    )
    assert (
        client.post(
            base + "/from_folder",
            json={
                **request,
                "provenance": {"origin": "agent", "derived_from_ids": ["unknown"]},
            },
        ).status_code
        == 400
    )
    first = client.post(base + "/from_folder", json=request)
    assert first.status_code == 200, first.text
    previous = first.json()["id"]
    # A damaged sibling does not prevent inspecting or deriving from another skill.
    corrupt = test_project.path.parent / "skills" / "damaged" / "skill.kiln"
    corrupt.parent.mkdir()
    corrupt.write_text("{")

    second = client.post(
        base + "/from_folder",
        json={
            **request,
            "provenance": {"origin": "agent", "derived_from_ids": [previous]},
        },
    )
    assert second.status_code == 200, second.text
    result = second.json()
    assert result["id"] != previous
    assert result["tool_id"] == f"kiln_tool::skill::{result['id']}"
    assert result["name"] == "same-name"
    assert result["created_by"]
    files = f"{base}/{result['id']}/files"
    loaded = Skill.load_from_file(
        test_project.path.parent
        / "skills"
        / f"{result['id']} - same-name"
        / "skill.kiln"
    )
    assert loaded is not None and loaded.provenance is not None
    assert loaded.provenance.derived_from_ids == [previous]
    assert loaded.description == "Example." and loaded.body() == "Body.\n"
    assert client.get(files).json() == {
        "files": [
            {"path": name, "size_bytes": len(content.encode())}
            for name, content in {
                "SKILL.md": loaded.skill_md_raw(),
                **resources,
            }.items()
        ]
    }
    for name, content in {"SKILL.md": loaded.skill_md_raw(), **resources}.items():
        read = client.get(f"{files}/{name}")
        assert read.headers["content-type"] == "text/plain; charset=utf-8"
        assert read.content == content.encode()
    assert client.get(files + "/assets/missing").status_code == 404
    assert client.get(base + "/missing/files").status_code == 404
    assert client.get(base + "/missing/files/SKILL.md").status_code == 404
    for path in (
        "skill.kiln",
        "references/%2e%2e/skill.kiln",
        "%2fSKILL.md",
        "assets%5Cx",
        "",
    ):
        assert client.get(files + "/" + path).status_code == 422, path
    manifest.write_text("---\nname: 1--bad\ndescription: 3\n---\nBody.")
    rejected = client.post(base + "/from_folder", json=request)
    assert rejected.status_code == 422
    assert len(rejected.json()["message"].splitlines()) == 3
    assert len(list(test_project.path.parent.glob("skills/*/skill.kiln"))) == 3


def test_tuner_build_installs_supplied_bundle_and_refuses_folder_reads(
    test_project, monkeypatch
):
    from app.desktop.desktop_server import make_app

    monkeypatch.setattr(
        "kiln_server.project_api.project_from_id_core", lambda _: test_project
    )
    client = TestClient(make_app())
    headers = {"X-Kiln-Role": "tuner_build"}
    base = f"/api/projects/{test_project.id}/skills"
    files = {
        "SKILL.md": "---\nname: recipe\ndescription: A test.\n---\n\nUse the notes.\n",
        "references/notes.md": "Check the sample.",
    }
    assert (
        client.post(
            base + "/from_folder", headers=headers, json={"folder_path": "."}
        ).status_code
        == 403
    )
    for file in ("../other", "references/../name", "assets"):
        assert (
            client.post(
                base + "/from_bundle",
                headers=headers,
                json={"files": {**files, file: "text"}},
            ).status_code
            == 422
        )
    assert test_project.skills() == []
    response = client.post(
        base + "/from_bundle",
        headers=headers,
        json={"files": files, "provenance": {"origin": "agent"}},
    )
    assert response.status_code == 200, response.text
    assert response.json()["tool_id"]
    resource = client.get(
        f"{base}/{response.json()['id']}/files/references/notes.md", headers=headers
    )
    assert resource.status_code == 200
    assert "Check the sample." in resource.text


@pytest.mark.parametrize(
    ("request_body", "field_errors"),
    [({"files": []}, True), ({"files": {"SKILL.md": "no manifest"}}, False)],
)
def test_bundle_validation_matches_advertised_json(
    app, client, test_project, mock_project_from_id, request_body, field_errors
):
    import jsonschema

    route = "/api/projects/{project_id}/skills/from_bundle"
    response = client.post(route.format(project_id=test_project.id), json=request_body)
    assert response.status_code == 422
    spec = app.openapi()
    schema = spec["paths"][route]["post"]["responses"]["422"]["content"][
        "application/json"
    ]["schema"]
    payload = response.json()
    jsonschema.validate(payload, {**schema, "components": spec["components"]})
    assert payload["message"]
    assert ("source_errors" in payload and "error_messages" in payload) is field_errors


@pytest.mark.asyncio
async def test_mcp_skill_asset_preserves_plain_text_and_types_jq_output(
    app, client, test_project, mock_project_from_id, tmp_path
):
    import json

    import httpx
    from kiln_mcp_server.api_tool.pipeline import run_api_call
    from kiln_mcp_server.api_tool.route_index import RouteIndex
    from kiln_mcp_server.api_tool.tmp_files import TmpFileStore
    from kiln_mcp_server.api_tool.tool import ApiToolDeps

    base = f"/api/projects/{test_project.id}/skills"
    asset = '  { "key": null }\n'
    response = client.post(
        base + "/from_bundle",
        json={
            "files": {
                "SKILL.md": "---\nname: reader\ndescription: Read.\n---\nRead it.",
                "assets/sample.json": asset,
            }
        },
    )
    assert response.status_code == 200
    path = f"{base}/{response.json()['id']}/files/assets/sample.json"
    deps = ApiToolDeps(
        api_base_url="http://test",
        route_index=RouteIndex.from_app(app),
        tmp_files=TmpFileStore(tmp_path),
        transport=httpx.ASGITransport(app=app),
    )
    for jq_filter, expected in [(None, asset), (".key", None)]:
        result = await run_api_call(
            deps,
            None,
            None,
            method="GET",
            url_path=path,
            body=None,
            query_params=None,
            jq_filter=jq_filter,
            body_limit=1000,
            save_to_tmpfile=False,
        )
        assert not result.isError
        assert json.loads(result.content[0].text)["body"] == expected

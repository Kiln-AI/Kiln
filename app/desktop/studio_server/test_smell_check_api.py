import asyncio
import json
import os
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from kiln_ai.datamodel import Project, Task
from kiln_ai.datamodel.code_tool import CodeTool
from kiln_ai.datamodel.external_tool_server import (
    ExternalToolServer,
    KilnTaskServerProperties,
    LocalServerProperties,
    RemoteServerProperties,
    ToolServerType,
)
from kiln_ai.datamodel.openenv import OpenEnvServer, OpenEnvTool
from kiln_ai.datamodel.prompt import BasePrompt
from kiln_ai.datamodel.run_config import (
    McpRunConfigProperties,
    MCPToolReference,
    ToolsRunConfig,
)
from kiln_ai.datamodel.task import TaskRunConfig
from kiln_ai.datamodel.tool_id import KilnBuiltInToolId
from kiln_ai.openenv.session_manager import (
    OpenEnvError,
    OpenEnvSessionManager,
    _ServerInfo,
)
from kiln_ai.tools.mcp_session_manager import KilnMCPError
from kiln_ai.tools.tool_registry import tool_from_id
from kiln_server.custom_errors import connect_custom_errors
from kiln_server.smell_checks import ToolText, definition_chars

from app.desktop.studio_server.services.mcp_tools import MCPToolResponse
from app.desktop.studio_server.services.model_info.catalog_schema import CatalogModel
from app.desktop.studio_server.services.model_info.service import ModelInfoService
from app.desktop.studio_server.services.smell_check import MCP_LIST_TOOLS_TIMEOUT_S
from app.desktop.studio_server.smell_check_api import connect_smell_check_api


@pytest.fixture
def project_task(tmp_path, monkeypatch):
    project = Project(id="p", name="Project", path=tmp_path / "project.kiln")
    project.save_to_file()
    task = Task(id="t", name="Task", instruction="test", parent=project)
    task.save_to_file()
    monkeypatch.setattr(
        "kiln_server.project_api.project_from_id_core",
        lambda id: project if id == "p" else None,
    )
    return project, task


@pytest.fixture
def catalog():
    service = Mock(spec=ModelInfoService)
    service.catalog_model = AsyncMock(
        return_value=CatalogModel(
            model="gpt-4",
            display_name="GPT",
            release_date="2020-01-01",
            release_date_estimated=True,
        )
    )
    return service


@pytest.fixture
def client(catalog):
    app = FastAPI()
    connect_custom_errors(app)
    connect_smell_check_api(app, model_info=catalog)
    return TestClient(app)


URL = "/api/projects/p/tasks/t/run_configs/rc/smell_check"


def test_collects_configuration_inputs_and_leaves_project_unchanged(
    client,
    catalog,
    project_task,
    save_skill,
    agent_run_config_properties,
    monkeypatch,
    tmp_path,
):
    project, task = project_task
    guide = save_skill(project, "guide", "desc")
    guide.skill_md_path().write_text(
        "---\ndescription: " + "d" * 1025 + "\n---\nshort", encoding="utf-8"
    )
    (guide.assets_dir() / "image.bin").write_bytes(b"\xff\xfe")
    other = save_skill(project, "resource", "desc")
    (other.references_dir() / "help.md").write_text("more", encoding="utf-8")
    broken = save_skill(project, "broken", "desc")
    (broken.references_dir() / "broken.md").write_bytes(b"\xff")
    missing = "kiln_tool::skill::missing"
    code = CodeTool(
        id="describe",
        name="Describe",
        tool_function_name="describe",
        tool_description="t" * 4097,
        parameters_schema={"type": "object", "properties": {}},
        code="def run():\n    return 1",
        parent=project,
    )
    code.save_to_file()
    # A malformed sibling can precede either healthy skill in directory order.
    sibling = save_skill(project, "malformed", "desc")
    sibling.path.write_text("{")
    broken_record = save_skill(project, "missing-type", "desc")
    assert code.path is not None
    malformed_code = code.path.parent.parent / "bad" / code.path.name
    malformed_code.parent.mkdir()
    # Keep typed properties valid so only the missing discriminator fails.
    for source, dest, id in [
        (broken_record.path, broken_record.path, broken_record.id),
        (code.path, malformed_code, "bad"),
    ]:
        data = json.loads(source.read_text())
        del data["model_type"]
        data["id"] = id
        dest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tool_ids = [
        "kiln_tool::code::describe",
        "kiln_tool::code::bad",
        *(f"kiln_unmanaged::t{i}" for i in range(39)),
    ]
    props = agent_run_config_properties(
        ToolsRunConfig(
            tools=[
                *tool_ids,
                missing,
                f"kiln_tool::skill::{broken.id}",
                f"kiln_tool::skill::{broken_record.id}",
                f"kiln_tool::skill::{guide.id}",
                f"kiln_tool::skill::{other.id}",
            ]
        )
    )
    config = TaskRunConfig(
        id="rc",
        name="baseline",
        parent=task,
        run_config_properties=props,
        prompt=BasePrompt(
            name="frozen", prompt="p" * 199999, chain_of_thought_instructions="c"
        ),
    )
    config.save_to_file()
    lookup = Mock(
        side_effect=AssertionError("Stored metadata must not construct a live tool")
    )
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.tool_from_id", lookup
    )
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*") if p.is_file()}
    r = client.get(URL)
    assert r.status_code == 200, r.text
    result = r.json()
    assert [item["detector"] for item in result["checked"]] == [
        "long_prompt",
        "long_tool_description",
        "long_skill_description",
        "many_tools",
        "tool_definitions_size",
        "old_model",
        "many_skills",
        "small_skill",
    ]
    assert [d["detector"] for d in result["detections"]] == [
        "long_prompt",
        "long_tool_description",
        "long_skill_description",
        "many_tools",
        "old_model",
        "small_skill",
    ]
    assert result["detections"][0]["value"] == 200001
    assert result["detections"][3]["value"] == 41
    assert result["unread_tools"] == tool_ids[1:]
    assert result["unread_skills"] == [
        missing,
        f"kiln_tool::skill::{broken.id}",
        f"kiln_tool::skill::{broken_record.id}",
    ]
    assert result["model"] == {
        "model_name": "gpt-4",
        "model_provider_name": "openai",
        "display_name": "GPT",
        "release_date": "2020-01-01",
        "release_date_estimated": True,
    }
    catalog.catalog_model.assert_awaited_once_with("gpt-4")
    lookup.assert_not_called()
    assert {
        p: p.stat().st_mtime_ns for p in tmp_path.rglob("*") if p.is_file()
    } == before


@pytest.mark.parametrize("release_date", [None, "bad", "missing"])
def test_unknown_age_is_silent(
    client, catalog, project_task, agent_run_config_properties, release_date
):
    _, task = project_task
    TaskRunConfig(
        id="rc",
        name="rc",
        parent=task,
        run_config_properties=agent_run_config_properties(),
    ).save_to_file()
    catalog.catalog_model.return_value = (
        None
        if release_date == "missing"
        else CatalogModel(model="gpt-4", display_name="GPT", release_date=release_date)
    )
    result = client.get(URL).json()
    assert result["model"]["release_date"] is None
    assert result["model"]["display_name"] == (
        "gpt-4" if release_date == "missing" else "GPT"
    )
    assert not result["detections"]


def test_mcp_run_has_no_model(client, catalog, project_task):
    _, task = project_task
    props = McpRunConfigProperties(
        tool_reference=MCPToolReference(tool_id="mcp::remote::server::lookup")
    )
    TaskRunConfig(
        id="rc", name="rc", parent=task, run_config_properties=props
    ).save_to_file()
    result = client.get(URL).json()
    assert result["model"] is None
    assert result["detections"] == []
    catalog.catalog_model.assert_not_awaited()


@pytest.mark.parametrize(
    "path", [URL, URL.replace("/p/", "/missing/"), URL.replace("/t/", "/missing/")]
)
def test_missing_project_task_or_run_config_returns_404(client, project_task, path):
    assert client.get(path).status_code == 404


def test_inspection_opens_no_session_for_mismatched_or_unusable_ids(
    client,
    project_task,
    agent_run_config_properties,
    monkeypatch,
):
    project, task = project_task
    servers = [
        (
            "local",
            ToolServerType.local_mcp,
            LocalServerProperties(command="unused", is_archived=False),
        ),
        (
            "remote",
            ToolServerType.remote_mcp,
            RemoteServerProperties(
                server_url="https://example.invalid/mcp", is_archived=False
            ),
        ),
        (
            "task",
            ToolServerType.kiln_task,
            KilnTaskServerProperties(
                task_id="t",
                run_config_id="rc",
                name="subtask",
                description="on disk",
                is_archived=False,
            ),
        ),
    ]
    for server_id, kind, properties in servers:
        ExternalToolServer(
            id=server_id,
            name=server_id,
            type=kind,
            properties=properties,
            parent=project,
        ).save_to_file()
    ExternalToolServer(
        id="archived",
        name="archived",
        type=ToolServerType.remote_mcp,
        properties=RemoteServerProperties(
            server_url="https://example.invalid/mcp", is_archived=True
        ),
        parent=project,
    ).save_to_file()
    # An id whose prefix names the other MCP type, a Kiln task server or an
    # archived server, and an unknown OpenEnv server, are not connected to.
    unread = [
        "mcp::remote::local::tool",
        "mcp::local::remote::tool",
        "kiln_task::local",
        "kiln_task::remote",
        "mcp::local::task::tool",
        "mcp::remote::archived::tool",
        "mcp::remote::missing::tool",
        "kiln_tool::openenv::environment::tool",
    ]
    props = agent_run_config_properties(
        ToolsRunConfig(tools=[*unread, "kiln_task::task"])
    )
    TaskRunConfig(
        id="rc", name="rc", run_config_properties=props, parent=task
    ).save_to_file()
    unexpected = Mock(
        side_effect=AssertionError("Smell checks must only read passive tool metadata")
    )
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.tool_from_id", unexpected
    )
    monkeypatch.setattr(
        "kiln_ai.tools.mcp_session_manager.MCPSessionManager.shared", unexpected
    )
    response = client.get(URL)
    assert response.status_code == 200, response.text
    assert response.json()["unread_tools"] == unread
    unexpected.assert_not_called()


@pytest.mark.parametrize(
    "node",
    [
        "skills_root",
        "directory",
        "record",
        "instructions",
        "references",
        "nested_resource",
        "asset",
        "fifo_resource",
        "fifo_instructions",
    ],
)
def test_skill_paths_are_confined_to_regular_bundle_files(
    client,
    project_task,
    agent_run_config_properties,
    save_skill,
    tmp_path,
    monkeypatch,
    node,
):
    project, task = project_task
    skill = save_skill(project, "guide", "desc")
    tool_id = f"kiln_tool::skill::{skill.id}"
    TaskRunConfig(
        id="rc",
        name="rc",
        run_config_properties=agent_run_config_properties(
            ToolsRunConfig(tools=[tool_id])
        ),
        parent=task,
    ).save_to_file()
    folder = skill.skill_md_path().parent
    if node in ("fifo_resource", "fifo_instructions"):
        if not hasattr(os, "mkfifo"):
            pytest.skip("FIFOs are not available on this platform")
        path = folder / ("references/input" if node == "fifo_resource" else "SKILL.md")
        path.unlink(missing_ok=True)
        os.mkfifo(path)
        open_path = Path.open

        def guarded_open(self, *args, **kwargs):
            assert self != path, "A special file was opened"
            return open_path(self, *args, **kwargs)

        monkeypatch.setattr(Path, "open", guarded_open)
    elif node in ("asset", "nested_resource"):
        (folder / ("assets/file" if node == "asset" else "references/sub")).symlink_to(
            tmp_path, target_is_directory=True
        )
    else:
        original = {
            "skills_root": folder.parent,
            "directory": folder,
            "record": skill.path,
            "instructions": folder / "SKILL.md",
            "references": folder / "references",
        }[node]
        moved = tmp_path / "outside"
        original.rename(moved)
        original.symlink_to(moved, target_is_directory=moved.is_dir())
    response = client.get(URL)
    assert response.status_code == 200, response.text
    assert response.json()["unread_skills"] == [tool_id]
    assert "small_skill" not in [
        row["detector"] for row in response.json()["detections"]
    ]


def test_finetune_lookup_is_scoped_and_missing_ids_are_404(
    client, project_task, save_finetune_run_config, monkeypatch
):
    project, task = project_task
    monkeypatch.setattr(
        "kiln_ai.adapters.provider_tools.project_from_id",
        lambda id: project if id == project.id else None,
    )
    config_id = save_finetune_run_config(project, task)
    assert client.get(URL.replace("/rc/", f"/{config_id}/")).status_code == 200
    assert (
        client.get(
            URL.replace("/rc/", "/finetune_run_config::p::t::missing/")
        ).status_code
        == 404
    )
    lookup = Mock(
        side_effect=AssertionError("A foreign or malformed ID must not be resolved")
    )
    monkeypatch.setattr(
        "kiln_server.task_api.finetune_from_finetune_run_config_id",
        lookup,
    )
    for malformed in [
        "p::other::id",
        "other::t::id",
        "p::t::",
        "bad",
        "p::t::id::extra",
    ]:
        assert (
            client.get(
                URL.replace("/rc/", f"/finetune_run_config::{malformed}/")
            ).status_code
            == 404
        )
    lookup.assert_not_called()


WORLD_URL = "http://127.0.0.1:9"


def save_world_run_config(project, task, agent_run_config_properties, tools, **server):
    OpenEnvServer(
        id="world",
        name="World",
        parent=project,
        **{"url": WORLD_URL, **server},
    ).save_to_file()
    props = agent_run_config_properties(ToolsRunConfig(tools=tools))
    TaskRunConfig(
        id="rc", name="rc", run_config_properties=props, parent=task
    ).save_to_file()


def no_live_call(*_args, **_kwargs):
    raise AssertionError("A cached tool list must answer without a connection")


def test_openenv_tools_are_read_from_the_cached_tool_list(
    client, project_task, agent_run_config_properties, monkeypatch
):
    project, task = project_task
    save_world_run_config(
        project,
        task,
        agent_run_config_properties,
        [
            "kiln_tool::openenv::world::search_charges",
            "kiln_tool::openenv::world::refund",
            "kiln_tool::openenv::world::not_served",
        ],
    )
    manager = OpenEnvSessionManager()
    manager._servers["world"] = _ServerInfo(
        base_url=WORLD_URL,
        openenv_version="1",
        tools=[
            OpenEnvTool(name="search_charges", description="d" * 4097),
            OpenEnvTool(name="refund", description="Refund a charge."),
        ],
    )
    for method in ("_connect_remote", "_connect", "_open", "start_episode"):
        monkeypatch.setattr(manager, method, no_live_call)
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.shared_session_manager",
        lambda: manager,
    )
    result = client.get(URL).json()
    (detection,) = [
        d for d in result["detections"] if d["detector"] == "long_tool_description"
    ]
    assert "`search_charges`" in detection["fact"]
    assert result["unread_tools"] == ["kiln_tool::openenv::world::not_served"]


@pytest.mark.parametrize(
    "server",
    [
        {},
        {"is_archived": True},
        {"url": None},
    ],
    ids=["listing_fails", "archived", "no_url"],
)
def test_openenv_tools_stay_unread_when_their_server_cannot_list_them(
    client, project_task, agent_run_config_properties, monkeypatch, server
):
    project, task = project_task
    tool_id = "kiln_tool::openenv::world::search_charges"
    save_world_run_config(
        project, task, agent_run_config_properties, [tool_id], **server
    )
    manager = Mock(spec=OpenEnvSessionManager)
    manager.list_tools = AsyncMock(side_effect=OpenEnvError("world is down"))
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.shared_session_manager",
        lambda: manager,
    )
    response = client.get(URL)
    assert response.status_code == 200, response.text
    assert response.json()["unread_tools"] == [tool_id]
    if server:
        manager.list_tools.assert_not_awaited()
    else:
        manager.list_tools.assert_awaited_once()
        assert manager.list_tools.await_args.kwargs == {"fresh": False}
    manager.start_episode.assert_not_called()


def test_openenv_tools_stay_unread_when_their_server_does_not_answer(
    client, project_task, agent_run_config_properties, monkeypatch
):
    project, task = project_task
    tool_id = "kiln_tool::openenv::world::search_charges"
    save_world_run_config(project, task, agent_run_config_properties, [tool_id])

    async def never_answers(*args, **kwargs):
        await asyncio.Event().wait()

    manager = Mock(spec=OpenEnvSessionManager)
    manager.list_tools = AsyncMock(side_effect=never_answers)
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.shared_session_manager",
        lambda: manager,
    )
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.OPENENV_LIST_TOOLS_TIMEOUT_S",
        0.05,
    )
    response = client.get(URL)
    assert response.status_code == 200, response.text
    assert response.json()["unread_tools"] == [tool_id]


def save_mcp_server(project, server_id: str = "remote") -> None:
    ExternalToolServer(
        id=server_id,
        name=server_id,
        type=ToolServerType.remote_mcp,
        properties=RemoteServerProperties(
            server_url="https://example.invalid/mcp", is_archived=False
        ),
        parent=project,
    ).save_to_file()


def test_mcp_tools_are_read_through_one_live_listing_per_server(
    client, project_task, agent_run_config_properties, monkeypatch
):
    project, task = project_task
    save_mcp_server(project)
    tools = [
        "mcp::remote::remote::search",
        "mcp::remote::remote::fetch",
        "mcp::remote::remote::not_served",
    ]
    props = agent_run_config_properties(ToolsRunConfig(tools=tools))
    TaskRunConfig(
        id="rc", name="rc", run_config_properties=props, parent=task
    ).save_to_file()
    listing = AsyncMock(
        return_value=[
            MCPToolResponse(
                tool_id="mcp::remote::remote::search",
                name="search",
                description="d" * 4097,
            ),
            MCPToolResponse(
                tool_id="mcp::remote::remote::fetch", name="fetch", description="Get."
            ),
        ]
    )
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.read_mcp_tools", listing
    )
    response = client.get(URL)
    assert response.status_code == 200, response.text
    result = response.json()
    (detection,) = [
        d for d in result["detections"] if d["detector"] == "long_tool_description"
    ]
    assert "`search`" in detection["fact"]
    assert result["unread_tools"] == ["mcp::remote::remote::not_served"]
    listing.assert_awaited_once()
    server, timeout_s = listing.await_args.args
    assert server.id == "remote"
    assert timeout_s == MCP_LIST_TOOLS_TIMEOUT_S


def test_code_and_built_in_tool_schemas_count_toward_the_size_of_the_definitions(
    client, project_task, agent_run_config_properties
):
    project, task = project_task
    schema = {"type": "object", "properties": {"q": {"description": "e" * 80_000}}}
    CodeTool(
        id="search",
        name="Search",
        tool_function_name="search",
        tool_description="Find.",
        parameters_schema=schema,
        code="def run(q):\n    return q",
        parent=project,
    ).save_to_file()
    built_in = KilnBuiltInToolId.ADD_NUMBERS.value
    props = agent_run_config_properties(
        ToolsRunConfig(tools=["kiln_tool::code::search", built_in])
    )
    TaskRunConfig(
        id="rc", name="rc", run_config_properties=props, parent=task
    ).save_to_file()
    function = asyncio.run(tool_from_id(built_in, task).toolcall_definition())[
        "function"
    ]
    expected = definition_chars(
        ToolText("kiln_tool::code::search", "search", "Find.", schema)
    ) + definition_chars(
        ToolText(
            built_in, function["name"], function["description"], function["parameters"]
        )
    )
    response = client.get(URL)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["unread_tools"] == []
    (detection,) = [
        d for d in result["detections"] if d["detector"] == "tool_definitions_size"
    ]
    assert detection["value"] == expected
    assert detection["fact"].startswith("The definitions of 2 tools have")


def test_mcp_tool_schemas_count_toward_the_size_of_the_definitions(
    client, project_task, agent_run_config_properties, monkeypatch
):
    project, task = project_task
    save_mcp_server(project)
    tool_id = "mcp::remote::remote::search"
    props = agent_run_config_properties(ToolsRunConfig(tools=[tool_id]))
    TaskRunConfig(
        id="rc", name="rc", run_config_properties=props, parent=task
    ).save_to_file()
    schema = {"type": "object", "properties": {"q": {"description": "e" * 80_000}}}
    listing = AsyncMock(
        return_value=[
            MCPToolResponse(
                tool_id=tool_id, name="search", description="Find.", input_schema=schema
            )
        ]
    )
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.read_mcp_tools", listing
    )
    response = client.get(URL)
    assert response.status_code == 200, response.text
    (detection,) = [
        d
        for d in response.json()["detections"]
        if d["detector"] == "tool_definitions_size"
    ]
    assert detection["value"] > 80_000
    assert "The largest: `search`." in detection["fact"]


@pytest.mark.parametrize(
    "error",
    [
        KilnMCPError("connection refused"),
        ValueError("Tool server 'remote' is missing secrets: token"),
        TimeoutError(),
    ],
    ids=["mcp_error", "missing_secrets", "timeout"],
)
def test_an_mcp_tool_stays_unread_when_its_server_cannot_list_it(
    client, project_task, agent_run_config_properties, monkeypatch, error
):
    project, task = project_task
    save_mcp_server(project)
    tool_id = "mcp::remote::remote::search"
    props = agent_run_config_properties(ToolsRunConfig(tools=[tool_id]))
    TaskRunConfig(
        id="rc", name="rc", run_config_properties=props, parent=task
    ).save_to_file()
    listing = AsyncMock(side_effect=error)
    monkeypatch.setattr(
        "app.desktop.studio_server.services.smell_check.read_mcp_tools", listing
    )
    response = client.get(URL)
    assert response.status_code == 200, response.text
    assert response.json()["unread_tools"] == [tool_id]
    listing.assert_awaited_once()

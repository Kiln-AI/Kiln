import pytest
from fastapi import HTTPException
from kiln_ai.datamodel.code_tool import CodeTool
from kiln_ai.datamodel.external_tool_server import ExternalToolServer, ToolServerType
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.run_config import (
    KilnAgentRunConfigProperties,
    McpRunConfigProperties,
    MCPToolReference,
    ToolsRunConfig,
)
from kiln_ai.datamodel.task import Task, TaskRunConfig
from kiln_ai.datamodel.tool_id import build_code_tool_id, build_kiln_task_tool_id

from kiln_server.access.eval_access import EvalAccess
from kiln_server.access.roles import NO_ROLE, ROLES
from kiln_server.access.subject_tools import (
    UnverifiableToolError,
    kiln_state_tools,
    run_config_tool_ids,
)

API = "kiln_tool::call_kiln_api"
SAVE_MEMORY = "kiln_tool::memory::save"
PLAIN = "kiln_tool::add_numbers"


def _agent(tools: list[str]) -> KilnAgentRunConfigProperties:
    return KilnAgentRunConfigProperties(
        model_name="gpt-4o",
        model_provider_name="openai",
        prompt_id="simple_prompt_builder",
        structured_output_mode="json_schema",
        tools_config=ToolsRunConfig(tools=tools),
    )


@pytest.fixture
def project(tmp_path) -> Project:
    project = Project(name="proj", path=tmp_path / "project.kiln")
    project.save_to_file()
    return project


@pytest.fixture
def code_tool(project):
    def _make(allowlist: list[str]) -> str:
        tool = CodeTool(
            name="wrapper",
            tool_function_name="wrapper",
            tool_description="d",
            parameters_schema={"type": "object", "properties": {}},
            code="def run() -> str:\n    return 'ok'\n",
            tool_allowlist=allowlist,
            parent=project,
        )
        tool.save_to_file()
        return build_code_tool_id(tool.id)

    return _make


@pytest.fixture
def task_tool(project):
    def _make(properties) -> str:
        task = Task(name="sub", instruction="do it", parent=project)
        task.save_to_file()
        run_config = TaskRunConfig(
            name="rc", run_config_properties=properties, parent=task
        )
        run_config.save_to_file()
        server = ExternalToolServer(
            name="sub_server",
            type=ToolServerType.kiln_task,
            properties={
                "name": "sub",
                "description": "d",
                "task_id": task.id,
                "run_config_id": run_config.id,
                "is_archived": False,
            },
            parent=project,
        )
        server.save_to_file()
        return build_kiln_task_tool_id(server.id)

    return _make


def test_run_config_tool_ids():
    assert run_config_tool_ids(_agent([API, PLAIN])) == [API, PLAIN]
    assert run_config_tool_ids(_agent([])) == []
    mcp = McpRunConfigProperties(
        tool_reference=MCPToolReference(tool_id="mcp::local::s::t")
    )
    assert run_config_tool_ids(mcp) == []


def test_kiln_state_tools_direct_and_nested(project, code_tool, task_tool):
    assert kiln_state_tools(project, [PLAIN]) == []
    assert kiln_state_tools(project, [API, SAVE_MEMORY, PLAIN]) == [
        API,
        SAVE_MEMORY,
    ]
    assert kiln_state_tools(project, [code_tool([PLAIN])]) == []
    assert kiln_state_tools(project, [code_tool([API])]) == [API]
    assert kiln_state_tools(project, [code_tool([code_tool([SAVE_MEMORY])])]) == [
        SAVE_MEMORY
    ]
    assert kiln_state_tools(project, [task_tool(_agent([PLAIN]))]) == []
    sub_agent = task_tool(_agent([code_tool([API])]))
    assert kiln_state_tools(project, [task_tool(_agent([sub_agent]))]) == [API]


def test_kiln_state_tools_fail_closed(project, task_tool):
    for tool in [
        "kiln_tool::code::999999999999",
        "kiln_task::999999999999",
        task_tool(
            McpRunConfigProperties(
                tool_reference=MCPToolReference(tool_id="mcp::local::s::t")
            )
        ),
    ]:
        with pytest.raises(UnverifiableToolError) as error:
            kiln_state_tools(project, [tool])
        assert error.value.tool_id == tool


@pytest.mark.parametrize(
    "role", [NO_ROLE, *ROLES.values()], ids=lambda role: role.name or "raw"
)
def test_require_subject_tools_by_role(role, project, code_tool):
    access = EvalAccess(role)
    access.require_subject_tools(project, [PLAIN])
    access.require_subject_tools(None, [])
    for tools in ([API], [SAVE_MEMORY], [code_tool([API])]):
        if not role.protect_subject_evidence:
            access.require_subject_tools(project, tools)
            continue
        with pytest.raises(HTTPException) as error:
            access.require_subject_tools(project, tools)
        assert error.value.status_code == 403
        assert "Kiln state tools" in error.value.detail
    if role.protect_subject_evidence:
        for project_or_none, tools in [
            (None, [PLAIN]),
            (project, ["kiln_tool::code::999999999999"]),
        ]:
            with pytest.raises(HTTPException) as error:
                access.require_subject_tools(project_or_none, tools)
            assert "cannot read or check" in error.value.detail

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from kiln_harness_tuner.dispatch import build_workflows
from kiln_harness_tuner.native_lever_models import WorkflowRequest
from kiln_harness_tuner.native_levers import LeverError
from kiln_harness_tuner.schemas import TargetBlock
from kiln_harness_tuner.trainset import FILE_NAME, TrainSet


@pytest.fixture
def python_run(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from kiln_ai.datamodel import Project, Task
    from kiln_server.project_api import connect_project_api

    path = tmp_path / "project" / "project.kiln"
    path.parent.mkdir()
    project = Project(name="Python example", path=path)
    project.save_to_file()
    task = Task(name="Example", instruction="Compute a total.", parent=project)
    task.save_to_file()
    app = FastAPI()
    connect_project_api(app)
    monkeypatch.setattr(
        "kiln_server.project_api.project_from_id_core", lambda _: project
    )
    desktop = TestClient(app)

    async def call(method, path):
        response = desktop.request(method, path)
        response.raise_for_status()
        return response.json()

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.call = call
    monkeypatch.setattr(build_workflows, "KilnClient", lambda _: client)
    folder = tmp_path / "run"
    folder.mkdir()
    TrainSet().write(folder / FILE_NAME)
    return (
        project,
        task,
        TargetBlock(
            project_id=project.id,
            task_id=task.id,
            project_path=str(path.parent),
            kiln_host="http://localhost:8757",
        ),
        folder,
    )


def request(**overrides):
    return WorkflowRequest(
        workflow="build_python_tool",
        arguments={
            "name": "Sum amounts",
            "tool_function_name": "sum_amounts",
            "tool_description": "Add integer amounts.",
            "code": "def run(a, b):\n    return str(a+b)",
            "parameters_schema": {
                "type": "object",
                "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                "required": ["a", "b"],
            },
            "params": {"a": 2, "b": 4},
            "expected_output": "6",
            "reason": "Compute a total.",
            **overrides,
        },
    )


async def test_author_test_save_then_use_promoted_task_tool(python_run):
    from kiln_ai.adapters.eval.v2_eval_code_eval import has_add_code_trust
    from kiln_ai.datamodel import Task
    from kiln_ai.datamodel.run_config import (
        KilnAgentRunConfigProperties,
        ToolsRunConfig,
    )
    from kiln_ai.datamodel.task import TaskRunConfig
    from kiln_ai.tools.tool_registry import tool_from_id_and_project

    project, task, target, folder = python_run
    assert not has_add_code_trust(str(project.path))
    workflows = build_workflows.RunWorkflows()
    calls = [
        workflows.execute("create_experiment_rc", "sum-arm", target, folder, request())
        for _ in range(2)
    ]
    first, retried = await asyncio.gather(*calls)
    assert first == retried
    result = json.loads(first)
    assert result.get("sample_output") == "6", result
    assert len(project.code_tools()) == 1
    stored_tool = project.code_tools()[0]
    assert stored_tool.provenance.origin == "agent"
    assert task.id in stored_tool.provenance.notes
    config = TaskRunConfig(
        parent=task,
        name="Sum candidate",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name="openai",
            prompt_id="simple_prompt_builder",
            structured_output_mode="function_calling",
            tools_config=ToolsRunConfig(tools=[result["tool_id"]]),
        ),
    )
    config.save_to_file()
    task.default_run_config_id = config.id
    task.save_to_file()
    reloaded = Task.load_from_file(task.path)
    promoted = TaskRunConfig.from_id_and_parent_path(
        reloaded.default_run_config_id, reloaded.path
    )
    tool_id = promoted.run_config_properties.tools_config.tools[0]
    tool = tool_from_id_and_project(tool_id, project, reloaded)
    measured = await tool.run(a=-8, b=3)
    assert not measured.is_error and measured.output == "-5"
    assert not has_add_code_trust(str(project.path))


@pytest.mark.parametrize("role", ["promote_best", "batch_plan"])
async def test_only_a_builder_or_probe_can_request_a_python_tool(python_run, role):
    project, _, target, folder = python_run
    with pytest.raises(LeverError, match="cannot request"):
        await build_workflows.RunWorkflows().execute(
            role, "example", target, folder, request()
        )
    assert not project.code_tools()


async def test_remote_target_cannot_create_a_local_python_tool(python_run):
    project, _, target, folder = python_run
    remote = target.model_copy(update={"kiln_host": "https://kiln.example"})
    result = await build_workflows.RunWorkflows().execute(
        "probe", "example", remote, folder, request()
    )
    assert "require local Kiln" in json.loads(result)["error"]
    assert not project.code_tools()


async def test_failed_sample_and_disallowed_reach_never_saved(python_run):
    project, _, target, folder = python_run
    workflows = build_workflows.RunWorkflows()
    for req, reason in [
        (request(expected_output="8"), "did not match"),
        (request(tool_allowlist=["kiln_tool::memory::save"]), "state tools"),
    ]:
        raw = await workflows.execute("probe", "example", target, folder, req)
        assert reason in json.loads(raw)["error"]
    assert not project.code_tools()


async def test_a_wrapper_calls_an_allowed_saved_tool_and_honors_nested_lock(python_run):
    from kiln_harness_tuner.restrictions import Restrictions, write_restrictions

    project, _, target, folder = python_run
    run = build_workflows.RunWorkflows()
    helper = json.loads(await run.execute("probe", "sum", target, folder, request()))
    outer_request = request(
        name="Sum twice",
        tool_function_name="double_sum",
        code="def run(a, b):\n    from kiln import tools\n    return str(2 * int(tools.sum_amounts(a=a,b=b)))",
        tool_allowlist=[helper["tool_id"]],
        expected_output="12",
    )
    outer = json.loads(
        await run.execute(
            "create_experiment_rc", "wrapper", target, folder, outer_request
        )
    )
    assert outer.get("sample_output") == "12", outer
    write_restrictions(folder, Restrictions(locked_tools=(helper["tool_id"],)))
    refused = json.loads(
        await run.execute(
            "probe",
            "another-wrapper",
            target,
            folder,
            request(tool_allowlist=[outer["tool_id"]]),
        )
    )
    assert f"The owner locked {helper['tool_id']}" in refused["error"]
    assert len(project.code_tools()) == 2


async def test_project_path_mismatch_cannot_run_source(python_run):
    project, _, target, folder = python_run
    mismatched = target.model_copy(update={"project_path": str(folder)})
    result = await build_workflows.RunWorkflows().execute(
        "probe",
        "sum",
        mismatched,
        folder,
        request(),
    )
    assert "same local project" in json.loads(result)["error"]
    assert not project.code_tools()

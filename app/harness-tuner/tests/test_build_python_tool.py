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
    from kiln_server.project_api import connect_project_api, project_from_id

    path = tmp_path / "project" / "project.kiln"
    path.parent.mkdir()
    project = Project(name="Python example", path=path)
    project.save_to_file()
    task = Task(name="Example", instruction="Compute a total.", parent=project)
    task.save_to_file()
    from kiln_server.tested_tool_handoff import connect_tested_tool_api

    app = FastAPI()
    connect_tested_tool_api(app, project_from_id)
    connect_project_api(app)
    monkeypatch.setattr(
        "kiln_server.project_api.project_from_id_core", lambda _: project
    )
    desktop = TestClient(app)

    async def call(method, path, body=None):
        response = desktop.request(method, path, json=body)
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
    workflows = build_workflows.RunWorkflows(allow_python_tools=True)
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
        await build_workflows.RunWorkflows(allow_python_tools=True).execute(
            role, "example", target, folder, request()
        )
    assert not project.code_tools()


@pytest.mark.parametrize("role", ["create_experiment_rc", "probe"])
async def test_python_tools_are_refused_unless_the_owner_allows_them(python_run, role):
    project, _, target, folder = python_run
    workflows = build_workflows.RunWorkflows()
    assert "build_python_tool" not in workflows.allowed(role)
    with pytest.raises(LeverError, match="--allow-authored-python-tools"):
        await workflows.execute(role, "example", target, folder, request())
    assert not project.code_tools()


def test_the_python_tool_opt_in_adds_only_that_workflow():
    for job in ("create_experiment_rc", "probe", "batch_plan", "promote_best"):
        off = build_workflows.allowed_workflows(job)
        on = build_workflows.allowed_workflows(job, python_tools=True)
        assert "build_python_tool" not in off
        assert [w for w in on if w != "build_python_tool"] == list(off)
    assert "build_python_tool" in build_workflows.allowed_workflows(
        "probe", python_tools=True
    )


async def test_remote_target_cannot_create_a_local_python_tool(python_run):
    project, _, target, folder = python_run
    remote = target.model_copy(update={"kiln_host": "https://kiln.example"})
    result = await build_workflows.RunWorkflows(allow_python_tools=True).execute(
        "probe", "example", remote, folder, request()
    )
    assert "require local Kiln" in json.loads(result)["error"]
    assert not project.code_tools()


async def test_failed_sample_and_disallowed_reach_never_saved(python_run):
    project, _, target, folder = python_run
    workflows = build_workflows.RunWorkflows(allow_python_tools=True)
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
    run = build_workflows.RunWorkflows(allow_python_tools=True)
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
    result = await build_workflows.RunWorkflows(allow_python_tools=True).execute(
        "probe",
        "sum",
        mismatched,
        folder,
        request(),
    )
    assert "same local project" in json.loads(result)["error"]
    assert not project.code_tools()


async def test_tested_tool_receipts_bind_exact_project_expire_and_are_single_use(
    python_run, monkeypatch
):
    from kiln_ai.datamodel import Project
    from kiln_ai.datamodel.code_tool import CodeTool
    from kiln_server.tested_tool_handoff import save_tested_tool, stage_tested_tool

    project, _, _, folder = python_run
    tool = CodeTool(
        parent=project,
        **{
            k: v
            for k, v in request().arguments.items()
            if k not in {"expected_output", "params", "reason"}
        },
    )
    other = Project(name="Other", path=folder / "project.kiln")
    async with stage_tested_tool(project, tool) as token:
        with pytest.raises(ValueError, match="another project"):
            save_tested_tool(other, token)
    async with stage_tested_tool(project, tool) as token:
        with monkeypatch.context() as mp, pytest.raises(ValueError, match="expired"):
            mp.setattr(
                "kiln_server.tested_tool_handoff.time.time", lambda: float("inf")
            )
            save_tested_tool(project, token)
    async with stage_tested_tool(project, tool) as token:

        def fail_after_source(self):
            self.path.with_name("tool.py").write_text(self.code)
            self.path.touch()
            assert project.code_tools() == []
            raise OSError("interrupted metadata write")

        with (
            monkeypatch.context() as mp,
            pytest.raises(OSError, match="interrupted metadata"),
        ):
            mp.setattr(CodeTool, "save_to_file", fail_after_source)
            save_tested_tool(project, token)
    assert not project.code_tools()
    async with stage_tested_tool(project, tool) as token:
        assert save_tested_tool(project, token) == tool.id
        with pytest.raises(ValueError, match="consumed"):
            save_tested_tool(project, token)
    assert len(project.code_tools()) == 1


@pytest.mark.parametrize(
    "outcome", ["success", "mismatch", "error", "protected", "changed"]
)
async def test_python_sample_projects_nested_evidence_and_books_paid_calls_once(
    python_run, monkeypatch, outcome
):
    from kiln_ai.adapters.prompt_builders import (
        PromptAccessError,
        prompt_builder_from_id,
    )
    from kiln_ai.datamodel.prompt import Prompt
    from kiln_ai.tools.base_tool import ToolCallResult
    from kiln_ai.tools.code_tool import PythonCodeTool
    from kiln_ai.tools.retrieval_guard import rag_search_guard
    from kiln_ai.utils.usage import MessageUsage
    from kiln_server.access.eval_access import SubjectAccessFactory
    from kiln_server.access.roles import ROLES

    from conftest import make_ctx
    from kiln_harness_tuner.orchestrator import SpendMeter
    from kiln_harness_tuner.wave_log import FanoutLog

    project, task, target, folder = python_run
    workflows = build_workflows.RunWorkflows(allow_python_tools=True)
    inner = json.loads(
        await workflows.execute("probe", "helper", target, folder, request())
    )
    protected_text = "unavailable-prompt-text"
    prompt = Prompt(
        parent=task,
        name="Saved prompt",
        prompt=protected_text if outcome == "protected" else "visible",
        generator_id="id::missing" if outcome == "protected" else None,
    )
    prompt.save_to_file()
    events = make_ctx().log
    ctx = make_ctx()
    meter = SpendMeter()
    ctx.log = FanoutLog(events, meter)
    workflows.book_sample_usage = ctx.book_sample_usage
    original = PythonCodeTool.run

    async def paid_leaf(tool, context, **kwargs):
        if await tool.name() != "sum_amounts":
            return await original(tool, context, **kwargs)
        assert not context.allow_saving
        # The real child bridge calls this leaf. Use the same prompt resolver as
        # a task adapter and replace its provider with a deterministic paid result.
        try:
            output = prompt_builder_from_id(
                f"id::{prompt.id}", task, for_subject=True
            ).build_base_prompt()
        except PromptAccessError as exc:
            return ToolCallResult(
                output=str(exc),
                is_error=True,
                usage=MessageUsage(cost=0.75, total_tokens=30),
            )
        if outcome == "changed":
            prompt.prompt = "edited during the sample"
            prompt.save_to_file()
        return ToolCallResult(
            output=output, usage=MessageUsage(cost=0.75, total_tokens=30)
        )

    monkeypatch.setattr(PythonCodeTool, "run", paid_leaf)
    code = "def run(a, b):\n    from kiln import tools\n    result = tools.sum_amounts(a=a,b=b)\n"
    code += (
        "    raise ValueError('failed after call')"
        if outcome == "error"
        else "    return result"
    )
    req = request(
        name="Read tool output",
        tool_function_name="read_output",
        code=code,
        tool_allowlist=[inner["tool_id"]],
        expected_output="different" if outcome == "mismatch" else "visible",
    )
    prior = SubjectAccessFactory(ROLES["chat"])
    token = rag_search_guard.set(prior)
    try:
        first = await workflows.execute("probe", "sample", target, folder, req)
        assert rag_search_guard.get() is prior
        retried = await workflows.execute("probe", "sample", target, folder, req)
    finally:
        rag_search_guard.reset(token)
    assert json.loads(first) == json.loads(retried)
    assert protected_text not in first
    if outcome == "success":
        assert json.loads(first)["sample_output"] == "visible"
        assert len(project.code_tools()) == 2
    else:
        error = json.loads(first)["error"]
        assert {
            "protected": "held-out",
            "changed": "sources changed",
            "mismatch": "did not match",
            "error": "failed after call",
        }[outcome] in error
        assert len(project.code_tools()) == 1
    assert meter.total == meter.provider_total == 0.75
    (spend,) = [f for kind, f in events.events if kind == "spend"]
    assert (spend["source"], spend["tokens"]) == ("python_tool_sample", 30)

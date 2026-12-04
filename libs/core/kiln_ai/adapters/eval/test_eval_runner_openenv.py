"""End-to-end runner tests against an environment.

The environment is the test OpenEnv environment from `kiln_ai.openenv.testing`: one
tool, `append_note`, that records a note and pays a reward; `reset()` starts an
episode. The environment run config lists the environment's tool
by its `kiln_tool::openenv::<openenv_server_id>::append_note` id; a second run config lists a
project code tool with the same function name for inputs without an environment. Nothing
is swapped: the runner refuses a job whose run config and input disagree. Generation
is stubbed at the model boundary only: most tests use a fake `run_task` that resolves
the run config's tool through the registry (so the proxy runs for real) and calls it
once; the tool-error tests run the real `LiteLlmAdapter` with only the provider call
stubbed.
"""

import asyncio
import json
import re
from contextlib import contextmanager
from typing import ClassVar
from unittest.mock import patch

import pytest
from litellm.types.utils import ModelResponse

from kiln_ai.adapters.errors import KilnRunError
from kiln_ai.adapters.eval.base_eval import BaseV2EvalBridge, TaskRunGenerator
from kiln_ai.adapters.eval.eval_runner import DrivenRun, EvalJob, EvalRunner
from kiln_ai.adapters.ml_model_list import KilnModelProvider
from kiln_ai.adapters.model_adapters.litellm_adapter import LiteLlmAdapter
from kiln_ai.datamodel.code_tool import CodeTool
from kiln_ai.datamodel.datamodel_enums import (
    ModelProviderName,
    StructuredOutputMode,
    TaskOutputRatingType,
    TurnMode,
)
from kiln_ai.datamodel.eval import (
    CodeEvalProperties,
    Eval,
    EvalConfig,
    EvalConfigType,
    EvalInput,
    EvalInputSplit,
    EvalOutputScore,
    EvalTaskInput,
    ExactMatchProperties,
    MultiTurnDriveConfig,
    MultiTurnSyntheticEvalInputData,
    SingleTurnEvalInputData,
    SyntheticUserInfo,
    TaskRunSplit,
    UserMessage,
    V2EvalResult,
)
from kiln_ai.datamodel.eval_splits import resolve_split
from kiln_ai.datamodel.external_tool_server import ExternalToolServer, ToolServerType
from kiln_ai.datamodel.openenv import OpenEnvReset, OpenEnvServer
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties, ToolsRunConfig
from kiln_ai.datamodel.task import Task, TaskRunConfig
from kiln_ai.datamodel.task_output import DataSource, DataSourceType, TaskOutput
from kiln_ai.datamodel.task_run import TaskRun, Usage
from kiln_ai.datamodel.tool_id import (
    build_code_tool_id,
    build_kiln_task_tool_id,
    build_openenv_tool_id,
)
from kiln_ai.openenv.session_manager import (
    OpenEnvError,
    OpenEnvRejectedError,
    OpenEnvSessionManager,
    OpenEnvTransientError,
)
from kiln_ai.openenv.testing import ENV_NAME, free_port, serve_in_thread
from kiln_ai.run_context import get_episode
from kiln_ai.synthetic_user.drive_loop import DriveCaseResult
from kiln_ai.tools.base_tool import ToolCallContext
from kiln_ai.tools.kiln_task_tool import KilnTaskTool
from kiln_ai.tools.tool_registry import tool_from_id
from kiln_ai.utils.async_job_runner import AsyncJobRunnerObserver, RetryableError

SCHEMA = {"type": "object", "properties": {"note": {"type": "string"}}}
CLOCK_A = "2026-07-14T00:00:00+00:00"
CLOCK_B = "2025-01-01T00:00:00+00:00"


@pytest.fixture
def project(tmp_path):
    p = Project(name="proj", path=tmp_path / "proj" / "project.kiln")
    p.path.parent.mkdir(parents=True)
    p.save_to_file()
    return p


@pytest.fixture
def project_tool(project):
    """A project tool with the same function name as the environment's: for inputs
    without an environment. Never swapped."""
    ct = CodeTool(
        name="real append",
        parent=project,
        tool_function_name="append_note",
        tool_description="appends a note",
        parameters_schema=SCHEMA,
        code="def run(note):\n    return 'real'\n",
    )
    ct.save_to_file()
    return ct


@pytest.fixture
def other_tool(project):
    """A project tool the environment does not serve: always allowed alongside the
    environment's tools, even for an input that requires its environment."""
    ct = CodeTool(
        name="real write",
        parent=project,
        tool_function_name="write_note",
        tool_description="writes a note",
        parameters_schema=SCHEMA,
        code="def run(note):\n    return 'real-write'\n",
    )
    ct.save_to_file()
    return ct


@pytest.fixture
def openenv_server_url():
    with serve_in_thread() as base_url:
        yield base_url


@pytest.fixture
def openenv_server(project, openenv_server_url):
    openenv_server = OpenEnvServer(
        name="Environment", parent=project, url=openenv_server_url
    )
    openenv_server.save_to_file()
    return openenv_server


@pytest.fixture
async def session_manager(tmp_path):
    session_manager = OpenEnvSessionManager()
    try:
        yield session_manager
    finally:
        await session_manager.shutdown()


@pytest.fixture
def task(project):
    t = Task(name="task", instruction="write a note", parent=project)
    t.save_to_file()
    return t


def _run_config(task, tool_ids, name="rc"):
    rc = TaskRunConfig(
        name=name,
        parent=task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name="openai",
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
            tools_config=ToolsRunConfig(tools=tool_ids),
        ),
    )
    rc.save_to_file()
    return rc


@pytest.fixture
def syn_tool_id(openenv_server):
    return build_openenv_tool_id(openenv_server.id, "append_note")


@pytest.fixture
def run_config(task, syn_tool_id):
    """The run config for inputs that run in the environment: it lists the environment's tool."""
    return _run_config(task, [syn_tool_id], name="environment rc")


@pytest.fixture
def project_run_config(task, project_tool):
    return _run_config(task, [build_code_tool_id(project_tool.id)], name="real rc")


@pytest.fixture
def eval_(task):
    e = Eval(
        name="eval",
        splits={"test": EvalInputSplit(filter_id="all")},
        eval_configs_filter_id="all",
        output_scores=[
            EvalOutputScore(
                name="Accuracy",
                instruction="is it accurate",
                type=TaskOutputRatingType.pass_fail,
            )
        ],
        parent=task,
    )
    e.save_to_file()
    return e


def _config(eval_, properties, name="cfg"):
    cfg = EvalConfig(
        name=name, config_type=EvalConfigType.v2, properties=properties, parent=eval_
    )
    cfg.save_to_file()
    return cfg


def _input(task, text, openenv_reset=None, id=None):
    ei = EvalInput(
        id=id,
        parent=task,
        data=SingleTurnEvalInputData(user_message=UserMessage(text=text)),
        openenv_reset=openenv_reset,
    )
    ei.save_to_file()
    return ei


def _reset(openenv_server, fixture_id, frozen_time=None):
    config = {"fixture_id": fixture_id}
    if frozen_time is not None:
        config["frozen_time"] = frozen_time
    return OpenEnvReset(openenv_server_id=openenv_server.id, reset_kwargs=config)


class ToolCallingGenerator:
    """Stands in for the model call: resolves the run config's tool through the registry
    and invokes it once, so the proxy runs for real."""

    def __init__(self, task: Task, tool_id: str, allow_error: bool = False):
        self.task = task
        self.tool_id = tool_id
        self.allow_error = allow_error
        self.outputs: dict[str, str] = {}
        self.errors: dict[str, str | None] = {}

    async def __call__(self, item, run_config_id=None) -> TaskRun:
        await asyncio.sleep(0)
        tool = tool_from_id(self.tool_id, self.task)
        result = await tool.run(
            ToolCallContext(),
            note=item.data.user_message.text,
        )
        if not self.allow_error:
            assert not result.is_error, result.output
        self.outputs[item.id] = result.output
        self.errors[item.id] = result.error_message
        run = TaskRun(
            parent=self.task,
            input=item.data.user_message.text,
            output=TaskOutput(
                output=result.output,
                source=DataSource(
                    type=DataSourceType.synthetic,
                    properties={
                        "model_name": "gpt-4",
                        "model_provider": "openai",
                        "adapter_name": "test_adapter",
                    },
                    run_config_id=run_config_id,
                ),
            ),
            trace=[
                {"role": "user", "content": item.data.user_message.text},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "c1",
                            "type": "function",
                            "function": {"name": await tool.name(), "arguments": "{}"},
                        }
                    ],
                },
                {"role": "assistant", "content": result.output},
            ],
        )
        run.id = None
        return run


class RecordingJudge(BaseV2EvalBridge):
    """A judge that records what it was shown and the state its input carried."""

    seen: ClassVar[list[EvalTaskInput]] = []
    states: ClassVar[dict[str, dict | None]] = {}

    async def evaluate(self, eval_input: EvalTaskInput) -> V2EvalResult:
        RecordingJudge.seen.append(eval_input)
        if eval_input.openenv_episode is not None:
            RecordingJudge.states[eval_input.task_input or ""] = (
                eval_input.openenv_episode.final_state
            )
        return V2EvalResult(scores={"accuracy": 1.0})


@pytest.fixture(autouse=True)
def _reset_judge():
    RecordingJudge.seen = []
    RecordingJudge.states = {}
    yield
    RecordingJudge.seen = []
    RecordingJudge.states = {}


def _judge_patch():
    return patch(
        "kiln_ai.adapters.eval.registry.v2_eval_adapter_from_config",
        side_effect=lambda config, *args, **kwargs: RecordingJudge(config),
    )


def _runner(eval_configs, run_config, session_manager, split_name="test", judge=True):
    eval_ = eval_configs[0].parent_eval()
    task = eval_.parent_task()
    split = resolve_split(task, eval_, split_name)
    return EvalRunner(
        eval_configs=eval_configs,
        run_configs=[run_config],
        eval_run_type="task_run_eval",
        split=split,
        openenv_session_manager=session_manager,
        judge=judge,
    )


async def _drain(runner, concurrency=25):
    async for _ in runner.run(concurrency=concurrency):
        pass


def _traces(task):
    return [
        r
        for r in task.runs(readonly=True, include_eval_generated=True)
        if r.eval_source is not None
    ]


STATE_SCORER = (
    "def score(output, openenv_episode):\n"
    "    notes = openenv_episode['final_state']['notes']\n"
    "    ok = len(notes) == 1 and openenv_episode['final_state']['step_count'] == 1\n"
    "    return {'accuracy': 1.0 if ok else 0.0}\n"
)


async def test_full_run_isolates_and_records_episodes(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    a = _input(task, "note for a", _reset(openenv_server, "a", CLOCK_A), id="ei_a")
    b = _input(task, "note for b", _reset(openenv_server, "b", CLOCK_B), id="ei_b")
    cfg = _config(eval_, ExactMatchProperties(expected_value="noted:1"))
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator), _judge_patch():
        await _drain(_runner([cfg], run_config, session_manager))

    # The environment's tool ran for both inputs.
    assert generator.outputs[a.id] == "noted:1"
    assert generator.outputs[b.id] == "noted:1"

    traces = {t.eval_source.source_id: t for t in _traces(task)}
    assert set(traces) == {a.id, b.id}
    ep_a, ep_b = traces[a.id].openenv_episode, traces[b.id].openenv_episode
    assert ep_a is not None and ep_b is not None
    # The trace records the environment's function name; the run config records the
    # environment tool id it was chosen by.
    assert traces[a.id].trace[1]["tool_calls"][0]["function"]["name"] == "append_note"
    assert run_config.run_config_properties.tools_config.tools == [syn_tool_id]
    assert ep_a.episode_id != ep_b.episode_id
    assert (
        ep_a.reset.openenv_server_id == openenv_server.id
        and ep_b.reset.openenv_server_id == openenv_server.id
    )
    assert ep_a.reset.reset_kwargs == {"fixture_id": "a", "frozen_time": CLOCK_A}
    assert ep_b.reset.reset_kwargs == {"fixture_id": "b", "frozen_time": CLOCK_B}
    assert ep_a.reset_metadata["fixture_id"] == "a"
    assert ep_a.reset_metadata["frozen_time"] == CLOCK_A
    assert ep_b.reset_metadata["frozen_time"] == CLOCK_B
    assert "env_name" not in ep_a.reset_metadata
    # Each episode holds only its own run's note.
    assert ep_a.final_state["notes"] == ["note for a"]
    assert ep_b.final_state["notes"] == ["note for b"]
    # Variant on the trace key separates configs.
    # Same environment, same reported version: the openenv_version is identical and readable;
    # the inputs'
    # own ids keep their traces apart.
    assert (
        traces[a.id].openenv_episode.openenv_version
        == traces[b.id].openenv_episode.openenv_version
    )
    assert traces[a.id].openenv_episode.openenv_version == f"{ENV_NAME}@1.0.0"
    # Sessions are closed once the episode is ended.
    assert session_manager._sessions == {}

    # The judge saw the full episode record, and the context let it read the settled
    # state.
    by_input = {s.task_input: s for s in RecordingJudge.seen}
    info = by_input["note for a"].openenv_episode
    assert info is not None
    assert info.reset.reset_kwargs == {"fixture_id": "a", "frozen_time": CLOCK_A}
    assert info.reset_metadata["fixture_id"] == "a"
    assert info.final_state["notes"] == ["note for a"]
    assert RecordingJudge.states["note for a"]["notes"] == ["note for a"]

    # Every job scored.
    runs = cfg.runs(readonly=True)
    assert len(runs) == 2
    assert all(r.scores == {"accuracy": 1.0} for r in runs)


async def test_project_run_config_runs_project_tools_without_an_openenv_server(
    project,
    task,
    openenv_server,
    project_tool,
    project_run_config,
    eval_,
    session_manager,
):
    """An input with no environment runs the project tool under a real run config; no
    session, no episode, no openenv_version."""
    none = _input(task, "note for none", None, id="ei_none")
    cfg = _config(eval_, ExactMatchProperties(expected_value="real"))
    generator = ToolCallingGenerator(task, build_code_tool_id(project_tool.id))
    with (
        patch.object(BaseV2EvalBridge, "run_task", new=generator),
        patch.object(
            session_manager, "start_episode", wraps=session_manager.start_episode
        ) as start_episode,
        _judge_patch(),
    ):
        await _drain(_runner([cfg], project_run_config, session_manager))
    assert generator.outputs[none.id] == "real"
    start_episode.assert_not_called()
    (trace,) = _traces(task)
    assert trace.openenv_episode is None
    (seen,) = RecordingJudge.seen
    assert seen.openenv_episode is None
    assert cfg.runs(readonly=True)[0].scores == {"accuracy": 1.0}


# ---------------------------------------------------------------------------
# Run config and eval input must agree
# ---------------------------------------------------------------------------


async def _expect_job_error(runner, match, session_manager, task):
    job = runner.collect_tasks()[0]
    with pytest.raises(ValueError, match=match):
        await runner.run_job(job)
    assert _traces(task) == []
    assert session_manager._sessions == {}


async def test_openenv_run_config_without_openenv_reset_is_an_error(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    _input(task, "note", None, id="ei_none")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _expect_job_error(
            _runner([cfg], run_config, session_manager),
            "uses OpenEnv server.* has no openenv_reset",
            session_manager,
            task,
        )
    assert generator.outputs == {}


async def test_unserved_project_tools_ignore_the_openenv_server(
    project, task, openenv_server, other_tool, eval_, session_manager
):
    """An input with an environment, run under a run config whose only tools
    are real ones the environment does not serve, is a plain real-tools job: nothing is
    launched and no episode or openenv_version is recorded. The environment is still asked
    which tools it serves, to refuse a run config listing the project's own version of
    one."""
    run_config = _run_config(task, [build_code_tool_id(other_tool.id)], name="other rc")
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, build_code_tool_id(other_tool.id))
    with (
        patch.object(BaseV2EvalBridge, "run_task", new=generator),
        patch.object(
            session_manager, "start_episode", wraps=session_manager.start_episode
        ) as start_episode,
    ):
        await _drain(_runner([cfg], run_config, session_manager))
    assert generator.outputs == {"ei_a": "real-write"}
    start_episode.assert_not_called()
    traces = _traces(task)
    assert len(traces) == 1
    assert traces[0].openenv_episode is None
    assert not session_manager._sessions


async def test_tools_from_another_openenv_are_an_error(
    project, task, openenv_server, eval_, session_manager
):
    foreign = build_openenv_tool_id("other_openenv", "append_note")
    run_config = _run_config(task, [foreign], name="foreign rc")
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, foreign)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _expect_job_error(
            _runner([cfg], run_config, session_manager),
            r"uses OpenEnv server\(s\) \['other_openenv'\]",
            session_manager,
            task,
        )
    assert generator.outputs == {}


def _code_tool_reaching(project, tool_id):
    """A code tool whose allowlist holds *tool_id*, so a run config listing only the
    code tool reaches that tool's OpenEnv server."""
    ct = CodeTool(
        name="note helper",
        parent=project,
        tool_function_name="note_helper",
        tool_description="writes a note through the environment",
        parameters_schema=SCHEMA,
        code="def run(note):\n    return note\n",
        tool_allowlist=[tool_id],
    )
    ct.save_to_file()
    return ct


async def test_run_config_reaching_the_openenv_server_through_a_code_tool_runs_in_an_episode(
    project, task, openenv_server, syn_tool_id, eval_, session_manager
):
    """The run config lists only a code tool whose allowlist holds the environment's tool.
    The job still runs in an episode, so the environment tool the code tool calls works.
    The generator calls that tool directly, as the code tool would."""
    code_tool = _code_tool_reaching(project, syn_tool_id)
    run_config = _run_config(
        task, [build_code_tool_id(code_tool.id)], name="code tool rc"
    )
    a = _input(task, "note for a", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="noted:1"))
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator), _judge_patch():
        await _drain(_runner([cfg], run_config, session_manager))

    assert generator.outputs[a.id] == "noted:1"
    (trace,) = _traces(task)
    assert trace.openenv_episode is not None
    assert trace.openenv_episode.reset.openenv_server_id == openenv_server.id
    assert trace.openenv_episode.final_state["notes"] == ["note for a"]
    assert session_manager._sessions == {}


async def test_run_config_reaching_the_openenv_server_through_a_code_tool_needs_an_openenv_reset(
    project, task, openenv_server, syn_tool_id, eval_, session_manager
):
    code_tool = _code_tool_reaching(project, syn_tool_id)
    run_config = _run_config(
        task, [build_code_tool_id(code_tool.id)], name="code tool rc"
    )
    _input(task, "note", None, id="ei_none")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _expect_job_error(
            _runner([cfg], run_config, session_manager),
            rf"uses OpenEnv server\(s\) \['{openenv_server.id}'\] but eval input "
            "ei_none has no openenv_reset",
            session_manager,
            task,
        )
    assert generator.outputs == {}


def _ground(eval_, openenv_server):
    eval_.openenv_server_id = openenv_server.id
    eval_.save_to_file()


@pytest.mark.parametrize("tools", ["project", "none"])
async def test_grounded_eval_runs_a_run_config_without_openenv_tools_on_its_own_tools(
    project, task, openenv_server, other_tool, eval_, session_manager, tools
):
    """A grounded eval's case on a run config with no OpenEnv tools runs against the run
    config's own tools: no session, no episode, the case's reset unused."""
    _ground(eval_, openenv_server)
    tool_ids = [build_code_tool_id(other_tool.id)] if tools == "project" else []
    run_config = _run_config(task, tool_ids, name="plain rc")
    grounded = _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, build_code_tool_id(other_tool.id))
    with (
        patch.object(BaseV2EvalBridge, "run_task", new=generator),
        patch.object(
            session_manager, "start_episode", wraps=session_manager.start_episode
        ) as start_episode,
        _judge_patch(),
    ):
        await _drain(_runner([cfg], run_config, session_manager))
    assert grounded.id in generator.outputs
    start_episode.assert_not_called()
    (trace,) = _traces(task)
    assert trace.openenv_episode is None
    assert session_manager._sessions == {}


async def test_grounded_eval_refuses_a_run_config_on_another_openenv_server(
    project, task, openenv_server, eval_, session_manager
):
    """A run config whose tools reach a different server can't run the eval's cases."""
    _ground(eval_, openenv_server)
    other_tool = build_openenv_tool_id("server_elsewhere", "append_note")
    run_config = _run_config(task, [other_tool], name="foreign rc")
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, other_tool)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _expect_job_error(
            _runner([cfg], run_config, session_manager),
            rf"eval input ei_a runs in OpenEnv server {openenv_server.id}, but run "
            r"config 'foreign rc' uses OpenEnv server\(s\)",
            session_manager,
            task,
        )
    assert generator.outputs == {}


async def test_grounded_eval_runs_an_input_without_a_reset_as_before(
    project,
    task,
    openenv_server,
    project_tool,
    project_run_config,
    eval_,
    session_manager,
):
    _ground(eval_, openenv_server)
    none = _input(task, "note for none", None, id="ei_none")
    cfg = _config(eval_, ExactMatchProperties(expected_value="real"))
    generator = ToolCallingGenerator(task, build_code_tool_id(project_tool.id))
    with patch.object(BaseV2EvalBridge, "run_task", new=generator), _judge_patch():
        await _drain(_runner([cfg], project_run_config, session_manager))
    assert generator.outputs[none.id] == "real"
    assert cfg.runs(readonly=True)[0].scores == {"accuracy": 1.0}


async def test_grounded_eval_runs_a_run_config_with_its_openenv_tools(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    _ground(eval_, openenv_server)
    a = _input(task, "note for a", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="noted:1"))
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator), _judge_patch():
        await _drain(_runner([cfg], run_config, session_manager))
    assert generator.outputs[a.id] == "noted:1"
    (trace,) = _traces(task)
    assert trace.openenv_episode is not None


async def test_openenv_tool_id_outside_an_openenv_job_raises(task, syn_tool_id):
    with pytest.raises(ValueError, match="can only be used while an episode"):
        tool_from_id(syn_tool_id, task)


async def test_later_judge_reuses_trace_and_episode(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """A judge added later scores the same trace and sees the same episode record,
    without opening a new session."""
    _input(task, "look", _reset(openenv_server, "a"), id="ei_a")
    first = _config(eval_, ExactMatchProperties(expected_value="x"), name="first")
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator), _judge_patch():
        await _drain(_runner([first], run_config, session_manager))
    (trace,) = _traces(task)
    launched = set()
    original_start = session_manager.start_episode

    async def counting_start(openenv_, config):
        episode = await original_start(openenv_, config)
        launched.add(episode.episode_id)
        return episode

    second = _config(eval_, ExactMatchProperties(expected_value="x"), name="second")
    with (
        patch.object(BaseV2EvalBridge, "run_task", new=generator),
        patch.object(session_manager, "start_episode", new=counting_start),
        _judge_patch(),
    ):
        await _drain(_runner([first, second], run_config, session_manager))
    assert len(_traces(task)) == 1, "the second judge reused the generation"
    assert len(generator.outputs) == 1
    assert launched == set()
    assert len(second.runs(readonly=True)) == 1
    assert RecordingJudge.seen[-1].openenv_episode.episode_id == (
        trace.openenv_episode.episode_id
    )
    assert RecordingJudge.states["look"]["notes"] == ["look"]


async def test_changed_openenv_version_regenerates_the_trace(
    project, task, eval_, session_manager, openenv_server_url
):
    """Same OpenEnv server, pointed at a server reporting a new version: the content
    version moves, so the trace openenv_version moves and the item is generated again rather
    than reused."""
    openenv_server = OpenEnvServer(
        name="Versioned", parent=project, url=openenv_server_url
    )
    openenv_server.save_to_file()
    syn_tool_id = build_openenv_tool_id(openenv_server.id, "append_note")
    run_config = _run_config(task, [syn_tool_id])

    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    first = _config(eval_, ExactMatchProperties(expected_value="x"), name="first")
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _drain(_runner([first], run_config, session_manager))
    assert len(_traces(task)) == 1
    assert generator.outputs["ei_a"] == "noted:1"

    with serve_in_thread(version="2.0.0") as upgraded:
        openenv_server.url = upgraded
        openenv_server.save_to_file()
        second = _config(eval_, ExactMatchProperties(expected_value="x"), name="second")
        with patch.object(BaseV2EvalBridge, "run_task", new=generator):
            await _drain(_runner([second], run_config, session_manager))
    traces = _traces(task)
    assert len(traces) == 2
    assert len({t.openenv_episode.openenv_version for t in traces}) == 2
    assert len({t.openenv_episode.episode_id for t in traces}) == 2


def _multi_turn_input(task, openenv_server, id="ei_multi"):
    ei = EvalInput(
        id=id,
        parent=task,
        data=MultiTurnSyntheticEvalInputData(
            first_message=UserMessage(text="first note"),
            synthetic_user_info=SyntheticUserInfo(
                persona="a technician", goal="log two notes", behavior_guidance=None
            ),
            drive_config=MultiTurnDriveConfig(
                model_name="claude_4_5_haiku", model_provider="openrouter", turns=2
            ),
        ),
        openenv_reset=_reset(openenv_server, "a"),
    )
    ei.save_to_file()
    return ei


@pytest.mark.parametrize("lane", ["single_turn", "multi_turn"])
async def test_failed_generation_releases_the_episode(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager, lane
):
    """A generation that raises after touching the environment releases its episode's
    session, saves nothing, and leaves the next attempt a fresh episode."""
    if lane == "single_turn":
        _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    else:
        _multi_turn_input(task, openenv_server)
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    tool_calling = ToolCallingGenerator(task, syn_tool_id)

    async def failing_generation(*args, **kwargs):
        tool = tool_from_id(syn_tool_id, task)
        await tool.run(ToolCallContext(), note="written before the failure")
        raise RuntimeError("model call failed")

    started: list[str] = []
    original_start = session_manager.start_episode

    async def recording_start(openenv_, reset_kwargs):
        episode = await original_start(openenv_, reset_kwargs)
        started.append(episode.episode_id)
        return episode

    with (
        patch.object(BaseV2EvalBridge, "run_task", new=failing_generation),
        patch(
            "kiln_ai.adapters.eval.eval_runner.drive_case_for_eval",
            new=failing_generation,
        ),
        patch.object(session_manager, "start_episode", new=recording_start),
    ):
        runner = _runner([cfg], run_config, session_manager)
        with pytest.raises(RuntimeError, match="model call failed"):
            await runner.run_job(runner.collect_tasks()[0])
        assert session_manager._sessions == {}
        assert _traces(task) == []

        if lane == "single_turn":
            with patch.object(BaseV2EvalBridge, "run_task", new=tool_calling):
                await runner.run_job(runner.collect_tasks()[0])
            (trace,) = _traces(task)
            assert trace.openenv_episode.episode_id == started[-1] != started[0]
            assert trace.openenv_episode.final_state["notes"] == ["note"]
    assert len(started) == (2 if lane == "single_turn" else 1)


async def test_transient_openenv_error_is_retried(
    project, task, openenv_server, run_config, eval_, session_manager
):
    """A failure that may not recur (a dropped connection, a timeout, a full server)
    asks the job runner for another attempt instead of failing the job."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))

    async def full_server(*args, **kwargs):
        raise OpenEnvTransientError("Server at capacity")

    with patch.object(session_manager, "start_episode", new=full_server):
        runner = _runner([cfg], run_config, session_manager)
        with pytest.raises(RetryableError, match="Server at capacity"):
            await runner.run_job(runner.collect_tasks()[0])


async def test_transient_error_in_a_tool_call_is_retried(
    project, task, openenv_server, run_config, eval_, session_manager
):
    """A dropped connection during a tool call reaches the runner wrapped in the
    model adapter's KilnRunError; it is still recognized and retried."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))

    async def dropped_tool_call(*args, **kwargs):
        try:
            raise OpenEnvTransientError("connection dropped")
        except OpenEnvTransientError as e:
            raise KilnRunError("The run failed.", partial_trace=None, original=e) from e

    with patch.object(BaseV2EvalBridge, "run_task", new=dropped_tool_call):
        runner = _runner([cfg], run_config, session_manager)
        with pytest.raises(RetryableError, match="connection dropped"):
            await runner.run_job(runner.collect_tasks()[0])
    assert session_manager._sessions == {}


def _model_reply(content: str | None = None, note: str | None = None):
    tool_calls = (
        [
            {
                "id": "call_1",
                "type": "function",
                "function": {
                    "name": "append_note",
                    "arguments": json.dumps({"note": note}),
                },
            }
        ]
        if note is not None
        else None
    )
    response = ModelResponse(
        model="gpt-4",
        choices=[{"message": {"content": content, "tool_calls": tool_calls}}],
    )
    return response, response.choices[0]


@contextmanager
def _real_model_adapter(*replies):
    """Runs generation through the real LiteLlmAdapter, stubbed only where it
    would reach the model provider. Yields the mock that returns `replies`."""
    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt-4")
    with (
        patch(
            "kiln_ai.adapters.adapter_registry.kiln_model_provider_from",
            return_value=provider,
        ),
        patch.object(LiteLlmAdapter, "model_provider", return_value=provider),
        patch.object(LiteLlmAdapter, "build_completion_kwargs", return_value={}),
        patch.object(
            LiteLlmAdapter, "acompletion_checking_response", side_effect=list(replies)
        ) as model_call,
    ):
        yield model_call


@contextmanager
def _first_tool_step_raises(session_manager, error):
    """The environment's reply to the first tool call is `error`; everything else
    reaches the real environment, and call_tool's own error handling runs."""
    original_request = session_manager._request
    raised = False

    async def request(ws, message, expected_type):
        nonlocal raised
        is_tool_call = message.get("data", {}).get("type") == "call_tool"
        if is_tool_call and not raised:
            raised = True
            raise error
        return await original_request(ws, message, expected_type)

    with patch.object(session_manager, "_request", side_effect=request):
        yield


@pytest.mark.parametrize(
    "error, expected_exception",
    [
        pytest.param(
            OpenEnvTransientError("connection dropped"),
            RetryableError,
            id="transient_is_retried",
        ),
        pytest.param(
            OpenEnvError("The environment sent invalid JSON: <html>"),
            KilnRunError,
            id="broken_session_fails_the_job",
        ),
    ],
)
async def test_session_ending_tool_error_in_the_model_adapter_fails_the_run(
    project,
    task,
    openenv_server,
    run_config,
    eval_,
    session_manager,
    error,
    expected_exception,
):
    """The real model adapter runs the environment tool. An error that ends the session
    fails the run on that first call with the real error, instead of going back to
    the model; a transient one is retried."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))

    with (
        _real_model_adapter(_model_reply(note="hi")) as model_call,
        _first_tool_step_raises(session_manager, error),
    ):
        runner = _runner([cfg], run_config, session_manager)
        with pytest.raises(expected_exception, match=re.escape(str(error))):
            await runner.run_job(runner.collect_tasks()[0])

    assert model_call.call_count == 1
    assert session_manager._sessions == {}


async def test_rejected_openenv_tool_call_goes_back_to_the_model(
    project, task, openenv_server, run_config, eval_, session_manager
):
    """A rejection keeps the session: the model gets an error result, answers, and
    the episode ends normally."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    rejection = OpenEnvRejectedError("The environment rejected a 'step' message: no")

    with (
        _real_model_adapter(
            _model_reply(note="hi"), _model_reply(content="x")
        ) as model_call,
        _first_tool_step_raises(session_manager, rejection),
    ):
        runner = _runner([cfg], run_config, session_manager)
        await runner.run_job(runner.collect_tasks()[0])

    assert model_call.call_count == 2
    (trace,) = _traces(task)
    assert trace.output.output == "x"
    tool_message = next(m for m in trace.trace if m["role"] == "tool")
    assert tool_message["is_error"] is True
    assert "failed unexpectedly" in tool_message["content"]
    assert trace.openenv_episode is not None
    assert trace.openenv_episode.final_state is not None


async def test_failed_openenv_resolution_is_remembered_for_the_run(
    project, task, eval_, session_manager
):
    """An environment that is down or hangs costs one attempt per run, not one per
    job."""
    openenv_server = OpenEnvServer(
        name="Dead", parent=project, url=f"http://127.0.0.1:{free_port()}"
    )
    openenv_server.save_to_file()
    run_config = _run_config(
        task, [build_openenv_tool_id(openenv_server.id, "append_note")]
    )
    for name in ("a", "b", "c"):
        _input(task, name, _reset(openenv_server, name), id=f"ei_{name}")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    with patch.object(
        session_manager, "refresh", wraps=session_manager.refresh
    ) as refresh:
        runner = _runner([cfg], run_config, session_manager)
        for job in runner.collect_tasks():
            with pytest.raises(OpenEnvError, match="did not answer /metadata"):
                await runner.run_job(job)
    assert refresh.call_count == 1


async def test_transient_openenv_resolution_failure_is_retried(
    project, task, openenv_server, run_config, eval_, session_manager
):
    """A transient failure while resolving the environment (a full server when listing its
    tools) is not remembered: the job is retried, and the retry reaches the
    environment again instead of replaying the cached failure."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    original_list_tools = session_manager.list_tools
    calls = 0

    async def full_once(openenv_):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OpenEnvTransientError("Server at capacity")
        return await original_list_tools(openenv_)

    with patch.object(session_manager, "list_tools", new=full_once):
        runner = _runner([cfg], run_config, session_manager)
        job = runner.collect_tasks()[0]
        with pytest.raises(RetryableError, match="Server at capacity"):
            await runner.run_job(job)
        target = await runner._resolve_openenv_target(_reset(openenv_server, "a"))
    assert target.openenv_server.id == openenv_server.id
    assert calls == 2


async def test_edited_reset_regenerates_the_trace(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """The trace key covers the input's reset, so editing it (possible through the
    SDK) generates a new trace instead of grading the state a different reset left."""
    ei = _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    generator = ToolCallingGenerator(task, syn_tool_id)
    first = _config(eval_, ExactMatchProperties(expected_value="x"), name="first")
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _drain(_runner([first], run_config, session_manager))
    ei.openenv_reset = _reset(openenv_server, "b")
    ei.save_to_file()
    second = _config(eval_, ExactMatchProperties(expected_value="x"), name="second")
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _drain(_runner([second], run_config, session_manager))
    traces = _traces(task)
    assert sorted(
        t.openenv_episode.reset.reset_kwargs["fixture_id"] for t in traces
    ) == [
        "a",
        "b",
    ]


async def test_episode_ending_without_state_saves_no_trace(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """An episode whose session was already gone when it ended has no state to
    record, so its trace is not saved."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))

    async def stateless_end(episode):
        await session_manager.release(episode)
        return episode

    with (
        patch.object(
            BaseV2EvalBridge, "run_task", new=ToolCallingGenerator(task, syn_tool_id)
        ),
        patch.object(session_manager, "end_episode", new=stateless_end),
    ):
        runner = _runner([cfg], run_config, session_manager)
        with pytest.raises(OpenEnvError, match="ended without a final state"):
            await runner.run_job(runner.collect_tasks()[0])
    assert _traces(task) == []


async def test_openenv_needs_a_project(
    project, task, openenv_server, run_config, eval_, session_manager
):
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    runner = _runner([cfg], run_config, session_manager)
    job = runner.collect_tasks()[0]
    with (
        patch.object(Task, "parent_project", return_value=None),
        pytest.raises(ValueError, match="belong to a project"),
    ):
        await runner.run_job(job)


async def test_generation_guards(
    project, task, openenv_server, run_config, eval_, session_manager
):
    """Callers check these first; the generation builders refuse rather than build a
    trace key from nothing."""
    ei = _multi_turn_input(task, openenv_server)
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    runner = _runner([cfg], run_config, session_manager)
    job = runner.collect_tasks()[0]
    without_run_config = EvalJob(
        item=job.item, type=job.type, eval_config=job.eval_config
    )
    with pytest.raises(ValueError, match="requires a run config"):
        runner._single_turn_generation(without_run_config, RecordingJudge(cfg))
    with pytest.raises(ValueError, match="requires a run config"):
        runner._multi_turn_generation(without_run_config, ei, ei.data)
    undrivable = ei.data.model_copy(update={"drive_config": None})
    with pytest.raises(ValueError, match="should have been skipped"):
        runner._multi_turn_generation(job, ei, undrivable)


async def test_new_version_on_the_same_url_regenerates_the_trace(
    project, task, eval_, session_manager
):
    """An environment restarted at a new version on the same URL: each run re-reads
    the environment's metadata, so the long-lived session manager sees the new version
    and the item is generated again rather than reused."""
    port = free_port()
    openenv_server = OpenEnvServer(
        name="Restarted", parent=project, url=f"http://127.0.0.1:{port}"
    )
    openenv_server.save_to_file()
    syn_tool_id = build_openenv_tool_id(openenv_server.id, "append_note")
    run_config = _run_config(task, [syn_tool_id])
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    generator = ToolCallingGenerator(task, syn_tool_id)

    for name, version in (("first", "1.0.0"), ("second", "2.0.0")):
        cfg = _config(eval_, ExactMatchProperties(expected_value="x"), name=name)
        with (
            serve_in_thread(port=port, version=version),
            patch.object(BaseV2EvalBridge, "run_task", new=generator),
        ):
            await _drain(_runner([cfg], run_config, session_manager))
    assert sorted(t.openenv_episode.openenv_version for t in _traces(task)) == [
        f"{ENV_NAME}@1.0.0",
        f"{ENV_NAME}@2.0.0",
    ]


async def test_failed_episode_end_saves_no_trace(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """An episode that fails to end leaves nothing on disk: a trace is saved only with
    its episode's final state, so the next attempt generates again instead of reusing a
    trace graders would read no state from."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, syn_tool_id)

    async def failing_end(episode):
        await session_manager.release(episode)
        raise OpenEnvError("state failed")

    with (
        patch.object(BaseV2EvalBridge, "run_task", new=generator),
        patch.object(session_manager, "end_episode", new=failing_end),
    ):
        runner = _runner([cfg], run_config, session_manager)
        with pytest.raises(OpenEnvError, match="state failed"):
            await runner.run_job(runner.collect_tasks()[0])
    assert _traces(task) == []
    assert session_manager._sessions == {}

    with patch.object(BaseV2EvalBridge, "run_task", new=generator), _judge_patch():
        await _drain(_runner([cfg], run_config, session_manager))
    (trace,) = _traces(task)
    assert trace.openenv_episode.final_state["notes"] == ["note"]


async def test_missing_openenv_is_an_error_not_a_skip(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    _input(
        task,
        "note",
        OpenEnvReset(openenv_server_id="nope", reset_kwargs={"fixture_id": "a"}),
        id="ei_bad",
    )
    run_config = _run_config(
        task, [build_openenv_tool_id("nope", "append_note")], name="nope rc"
    )
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        runner = _runner([cfg], run_config, session_manager)
        job = runner.collect_tasks()[0]
        with pytest.raises(ValueError, match="OpenEnv server nope not found"):
            await runner.run_job(job)
    assert generator.outputs == {}
    assert cfg.runs(readonly=True) == []
    assert session_manager._sessions == {} and session_manager._servers == {}


async def test_unreachable_openenv_is_a_job_error(
    project, task, eval_, session_manager
):
    """The OpenEnv server record resolves but its server does not answer: the job errors before
    any generation and nothing is persisted."""
    openenv_server = OpenEnvServer(
        name="Dead", parent=project, url=f"http://127.0.0.1:{free_port()}"
    )
    openenv_server.save_to_file()
    syn_tool_id = build_openenv_tool_id(openenv_server.id, "append_note")
    run_config = _run_config(task, [syn_tool_id])
    _input(task, "note", _reset(openenv_server, "a"), id="ei_bad")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        runner = _runner([cfg], run_config, session_manager)
        job = runner.collect_tasks()[0]
        with pytest.raises(RuntimeError, match="did not answer /metadata"):
            await runner.run_job(job)
    assert generator.outputs == {}
    assert _traces(task) == []
    assert session_manager._sessions == {}


async def test_skipped_job_creates_no_session(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, syn_tool_id)
    with (
        patch.object(BaseV2EvalBridge, "run_task", new=generator),
        patch(
            "kiln_ai.adapters.eval.registry.v2_eval_adapter_from_config",
            side_effect=NotImplementedError("nope"),
        ),
        patch.object(
            session_manager, "start_episode", wraps=session_manager.start_episode
        ) as start_episode,
    ):
        await _drain(_runner([cfg], run_config, session_manager))
    assert cfg.runs(readonly=True)[0].skipped_reason == "type_not_available"
    assert generator.outputs == {}
    start_episode.assert_not_called()
    assert session_manager._sessions == {}
    assert _traces(task) == []


async def test_concurrent_judges_share_one_generation_and_episode(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """Two scorers on one item, in one run: one generation, one episode, and both
    read the settled state."""
    _input(task, "look", _reset(openenv_server, "a"), id="ei_a")
    first = _config(
        eval_, CodeEvalProperties(code=STATE_SCORER, timeout_seconds=30), name="first"
    )
    second = _config(
        eval_, CodeEvalProperties(code=STATE_SCORER, timeout_seconds=30), name="second"
    )
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _drain(_runner([first, second], run_config, session_manager))
    assert len(_traces(task)) == 1
    assert len(generator.outputs) == 1
    for cfg in (first, second):
        run = cfg.runs(readonly=True)[0]
        assert run.skipped_reason is None, cfg.name
        assert run.scores == {"accuracy": 1.0}, cfg.name
    (trace,) = _traces(task)
    assert trace.openenv_episode.final_state["notes"] == ["look"]
    assert session_manager._sessions == {}


# ---------------------------------------------------------------------------
# Multi-turn: one episode shared by every turn of a drive
# ---------------------------------------------------------------------------


async def test_multi_turn_drive_shares_one_episode_across_turns(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """The drive runs with the episode in context for its whole conversation: every
    turn's tool call lands in the same session, the leaf trace records that episode,
    and the trace is keyed by the openenv_version."""
    ei = EvalInput(
        id="ei_multi",
        parent=task,
        data=MultiTurnSyntheticEvalInputData(
            first_message=UserMessage(text="first note"),
            synthetic_user_info=SyntheticUserInfo(
                persona="a technician", goal="log two notes", behavior_guidance=None
            ),
            drive_config=MultiTurnDriveConfig(
                model_name="claude_4_5_haiku", model_provider="openrouter", turns=2
            ),
        ),
        openenv_reset=_reset(openenv_server, "a"),
    )
    ei.save_to_file()
    cfg = _config(
        eval_,
        CodeEvalProperties(
            code=(
                "def score(output, openenv_episode):\n"
                "    notes = openenv_episode['final_state']['notes']\n"
                "    return {'accuracy': 1.0 if notes == ['first note', 'second note'] else 0.0}\n"
            ),
            timeout_seconds=30,
        ),
    )
    tool_id = syn_tool_id
    seen_episodes: list[str] = []

    async def fake_drive(*, seed_prompt, target_task, turns, **_):
        chain = []
        for note in ("first note", "second note")[:turns]:
            tool = tool_from_id(tool_id, target_task)
            ctx = get_episode()
            assert ctx is not None, "the drive must run with the episode in context"
            seen_episodes.append(ctx.episode.episode_id)
            result = await tool.run(ToolCallContext(), note=note)
            assert not result.is_error, result.output
            chain.append(
                TaskRun(
                    parent=target_task,
                    input=note,
                    output=TaskOutput(
                        output=result.output,
                        source=DataSource(
                            type=DataSourceType.synthetic,
                            properties={
                                "model_name": "gpt-4",
                                "model_provider": "openai",
                                "adapter_name": "test_adapter",
                            },
                        ),
                    ),
                    trace=[
                        {"role": "user", "content": "first note"},
                        {"role": "assistant", "content": "ok"},
                        {"role": "user", "content": "second note"},
                        {"role": "assistant", "content": result.output},
                    ],
                )
            )
        for run in chain:
            run.id = None
        return DriveCaseResult(chain=chain, su_usage=None)

    with patch("kiln_ai.adapters.eval.eval_runner.drive_case_for_eval", new=fake_drive):
        await _drain(_runner([cfg], run_config, session_manager))

    assert len(seen_episodes) == 2 and len(set(seen_episodes)) == 1
    traces = _traces(task)
    assert len(traces) == 1
    trace = traces[0]
    assert trace.openenv_episode is not None
    assert trace.openenv_episode.episode_id == seen_episodes[0]
    assert trace.openenv_episode.final_state["notes"] == ["first note", "second note"]
    assert trace.openenv_episode.final_state["step_count"] == 2
    assert trace.openenv_episode.openenv_version == f"{ENV_NAME}@1.0.0"
    run = cfg.runs(readonly=True)[0]
    assert run.skipped_reason is None
    assert run.scores == {"accuracy": 1.0}
    assert session_manager._sessions == {}

    # A second judge reuses the drive and its episode rather than re-driving.
    second = _config(eval_, ExactMatchProperties(expected_value="x"), name="second")
    with patch("kiln_ai.adapters.eval.eval_runner.drive_case_for_eval", new=fake_drive):
        await _drain(_runner([second], run_config, session_manager))
    assert len(seen_episodes) == 2
    assert len(_traces(task)) == 1


async def test_multi_turn_skip_creates_no_episode(
    project, task, openenv_server, run_config, eval_, session_manager
):
    EvalInput(
        id="ei_nodrive",
        parent=task,
        data=MultiTurnSyntheticEvalInputData(
            first_message=UserMessage(text="hi"),
            synthetic_user_info=SyntheticUserInfo(persona="p", goal="g"),
            drive_config=None,
        ),
        openenv_reset=_reset(openenv_server, "a"),
    ).save_to_file()
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    with patch.object(
        session_manager, "start_episode", wraps=session_manager.start_episode
    ) as start_episode:
        await _drain(_runner([cfg], run_config, session_manager))
    assert cfg.runs(readonly=True)[0].skipped_reason == "missing_drive_config"
    start_episode.assert_not_called()
    assert session_manager._sessions == {}
    assert _traces(task) == []


async def test_multi_turn_skip_needs_no_openenv_server(
    project, task, eval_, session_manager
):
    """A multi-turn item that will be skipped is skipped before its environment is resolved,
    so an environment that is down does not turn the skip into a job error."""
    openenv_server = OpenEnvServer(
        name="Dead", parent=project, url=f"http://127.0.0.1:{free_port()}"
    )
    openenv_server.save_to_file()
    run_config = _run_config(
        task, [build_openenv_tool_id(openenv_server.id, "append_note")]
    )
    EvalInput(
        id="ei_nodrive",
        parent=task,
        data=MultiTurnSyntheticEvalInputData(
            first_message=UserMessage(text="hi"),
            synthetic_user_info=SyntheticUserInfo(persona="p", goal="g"),
            drive_config=None,
        ),
        openenv_reset=_reset(openenv_server, "a"),
    ).save_to_file()
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    await _drain(_runner([cfg], run_config, session_manager))
    assert cfg.runs(readonly=True)[0].skipped_reason == "missing_drive_config"
    assert session_manager._servers == {}


# ---------------------------------------------------------------------------
# Drive-only runs (judge=False)
# ---------------------------------------------------------------------------


def _multi_turn_input(task, openenv_server, id="ei_multi"):
    ei = EvalInput(
        id=id,
        parent=task,
        data=MultiTurnSyntheticEvalInputData(
            first_message=UserMessage(text="first note"),
            synthetic_user_info=SyntheticUserInfo(
                persona="a technician", goal="log two notes", behavior_guidance=None
            ),
            drive_config=MultiTurnDriveConfig(
                model_name="claude_4_5_haiku", model_provider="openrouter", turns=2
            ),
        ),
        openenv_reset=_reset(openenv_server, "a"),
    )
    ei.save_to_file()
    return ei


class NoteDrive:
    """Stands in for the synthetic-user drive: each turn calls the environment's tool, so
    the episode runs for real, and each turn reports a latency."""

    def __init__(self, tool_id: str):
        self.tool_id = tool_id
        self.drives = 0

    async def __call__(self, *, seed_prompt, target_task, turns, **_):
        self.drives += 1
        chain = []
        for note in ("first note", "second note")[:turns]:
            tool = tool_from_id(self.tool_id, target_task)
            result = await tool.run(ToolCallContext(), note=note)
            assert not result.is_error, result.output
            run = TaskRun(
                parent=target_task,
                input=note,
                output=TaskOutput(
                    output=result.output,
                    source=DataSource(
                        type=DataSourceType.synthetic,
                        properties={
                            "model_name": "gpt-4",
                            "model_provider": "openai",
                            "adapter_name": "test_adapter",
                        },
                    ),
                ),
                usage=Usage(total_llm_latency_ms=100 * self.drives, cost=0.01),
                trace=[
                    {"role": "user", "content": "first note"},
                    {"role": "assistant", "content": "ok"},
                    {"role": "user", "content": "second note"},
                    {"role": "assistant", "content": result.output},
                ],
            )
            run.id = None
            chain.append(run)
        return DriveCaseResult(chain=chain, su_usage=None)


@pytest.mark.parametrize("legacy", [True, False])
async def test_drive_only_drives_in_the_openenv_and_judges_nothing(
    project,
    task,
    openenv_server,
    syn_tool_id,
    run_config,
    eval_,
    session_manager,
    legacy,
    legacy_config,
):
    """A drive-only run drives a multi-turn item in a fresh episode with its
    synthetic user, saves the trace with its usage and settled episode, stores no
    score, and names the trace in `driven_runs`."""
    ei = _multi_turn_input(task, openenv_server)
    cfg = (
        legacy_config
        if legacy
        else _config(eval_, ExactMatchProperties(expected_value="noted:2"))
    )
    drive = NoteDrive(syn_tool_id)
    runner = _runner([cfg], run_config, session_manager, judge=False)
    with (
        patch("kiln_ai.adapters.eval.eval_runner.drive_case_for_eval", new=drive),
        _judge_patch(),
    ):
        await _drain(runner)

    assert drive.drives == 1
    assert RecordingJudge.seen == []
    assert cfg.runs(readonly=True) == []
    traces = _traces(task)
    assert len(traces) == 1
    trace = traces[0]
    assert trace.openenv_episode is not None
    assert trace.openenv_episode.final_state["notes"] == ["first note", "second note"]
    assert trace.usage is not None
    # Conversation-total latency: both turns of the drive.
    assert trace.usage.total_llm_latency_ms == 200
    assert runner.driven_runs == [
        DrivenRun(
            item_source="eval_input",
            item_id=str(ei.id),
            run_config_id=str(run_config.id),
            task_run_id=str(trace.id),
        )
    ]
    assert session_manager._sessions == {}


async def test_drive_only_drives_again_and_a_judged_run_reuses_the_newest(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """Every drive-only run is a fresh generation, even of an item that has a trace,
    and a later judged run scores the newest drive instead of driving again."""
    _multi_turn_input(task, openenv_server)
    cfg = _config(eval_, ExactMatchProperties(expected_value="noted:2"))
    drive = NoteDrive(syn_tool_id)
    with (
        patch("kiln_ai.adapters.eval.eval_runner.drive_case_for_eval", new=drive),
        _judge_patch(),
    ):
        first = _runner([cfg], run_config, session_manager, judge=False)
        await _drain(first)
        second = _runner([cfg], run_config, session_manager, judge=False)
        await _drain(second)
        assert drive.drives == 2
        assert len(_traces(task)) == 2
        assert first.driven_runs[0].task_run_id != second.driven_runs[0].task_run_id

        judged = _runner([cfg], run_config, session_manager)
        await _drain(judged)

    assert drive.drives == 2
    assert len(_traces(task)) == 2
    [score] = cfg.runs(readonly=True)
    assert score.scored_run_id == second.driven_runs[0].task_run_id


async def test_drive_only_redrives_a_scored_item_and_a_new_judge_scores_the_drive(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """A trace that was already scored is driven again, and a later judged job with
    another judge scores the new trace, not the scored one."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="noted:1"))
    other_cfg = _config(
        eval_, ExactMatchProperties(expected_value="noted:1"), name="other"
    )
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(TaskRunGenerator, "run_task", new=generator), _judge_patch():
        await _drain(_runner([cfg], run_config, session_manager))
        assert len(_traces(task)) == 1
        drive_only = _runner([cfg], run_config, session_manager, judge=False)
        await _drain(drive_only)
        await _drain(_runner([other_cfg], run_config, session_manager))

    assert len(_traces(task)) == 2
    assert len(cfg.runs(readonly=True)) == 1
    [driven] = drive_only.driven_runs
    new_trace = next(t for t in _traces(task) if t.id == driven.task_run_id)
    assert new_trace.openenv_episode is not None
    assert new_trace.openenv_episode.final_state["notes"] == ["note"]
    [other_score] = other_cfg.runs(readonly=True)
    assert other_score.scored_run_id == driven.task_run_id


async def test_drive_only_fails_an_item_that_would_be_skipped(
    project, task, openenv_server, run_config, eval_, session_manager
):
    """A drive-only run has no score record to hold a skip, so the item fails and
    says why."""
    EvalInput(
        id="ei_nodrive",
        parent=task,
        data=MultiTurnSyntheticEvalInputData(
            first_message=UserMessage(text="hi"),
            synthetic_user_info=SyntheticUserInfo(persona="p", goal="g"),
            drive_config=None,
        ),
        openenv_reset=_reset(openenv_server, "a"),
    ).save_to_file()
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    runner = _runner([cfg], run_config, session_manager, judge=False)
    errors: list[Exception] = []

    class Recorder(AsyncJobRunnerObserver[EvalJob]):
        async def on_error(self, job, error):
            errors.append(error)

    async for progress in runner.run(observers=[Recorder()]):
        last = progress
    assert last.errors == 1
    assert "can't be driven" in str(errors[0])
    assert "no synthetic user configuration" in str(errors[0])
    assert cfg.runs(readonly=True) == []
    assert runner.driven_runs == []


# ---------------------------------------------------------------------------
# Finalize, validity, strictness
# ---------------------------------------------------------------------------


async def test_end_episode_settles_record_before_grading(
    project, task, openenv_server, syn_tool_id, run_config, eval_, session_manager
):
    """Finalize runs after generation and before any grader: scorers read the
    environment's state, judges see the ids and facts, and the trace persists the
    settled record."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    judge = _config(eval_, ExactMatchProperties(expected_value="x"), name="judge")
    scorer = _config(
        eval_, CodeEvalProperties(code=STATE_SCORER, timeout_seconds=30), name="s"
    )
    generator = ToolCallingGenerator(task, syn_tool_id)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _drain(_runner([scorer], run_config, session_manager))

    (trace,) = _traces(task)
    assert trace.openenv_episode is not None
    assert trace.openenv_episode.final_state["notes"] == ["note"]
    assert trace.openenv_episode.final_state["step_count"] == 1

    scorer_run = scorer.runs(readonly=True)[0]
    assert scorer_run.skipped_reason is None
    assert scorer_run.scores == {"accuracy": 1.0}

    # A judge reusing the trace sees the whole episode, state included.
    with patch.object(BaseV2EvalBridge, "run_task", new=generator), _judge_patch():
        await _drain(_runner([judge], run_config, session_manager))
    assert len(_traces(task)) == 1
    judge_run = judge.runs(readonly=True)[0]
    assert judge_run.skipped_reason is None
    (seen,) = RecordingJudge.seen
    assert seen.openenv_episode is not None
    assert seen.openenv_episode.episode_id == trace.openenv_episode.episode_id
    assert seen.openenv_episode.final_state["notes"] == ["note"]


async def test_project_versions_of_served_tools_are_refused(
    project,
    task,
    openenv_server,
    project_tool,
    project_run_config,
    eval_,
    session_manager,
):
    """An input with an environment never meets the project's own version of a tool
    its environment serves: such a run config is refused before anything runs, whether or
    not it also lists the environment's tools."""
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, build_code_tool_id(project_tool.id))
    with (
        patch.object(BaseV2EvalBridge, "run_task", new=generator),
        patch.object(
            session_manager, "start_episode", wraps=session_manager.start_episode
        ) as start_episode,
    ):
        await _expect_job_error(
            _runner([cfg], project_run_config, session_manager),
            "runs in OpenEnv server 'Environment', but run config 'real rc' lists "
            "the project's own version of tools the OpenEnv server serves: "
            + re.escape(build_code_tool_id(project_tool.id))
            + r" \(append_note\)",
            session_manager,
            task,
        )
    assert generator.outputs == {}
    start_episode.assert_not_called()


async def test_project_tools_the_openenv_does_not_serve_are_allowed(
    project, task, openenv_server, syn_tool_id, other_tool, eval_, session_manager
):
    """A project tool outside the environment's coverage (a web search, a docs lookup) may sit
    beside the environment's tools; it runs for real while the environment's tools run in the
    episode."""
    run_config = _run_config(
        task, [syn_tool_id, build_code_tool_id(other_tool.id)], name="mixed rc"
    )
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, build_code_tool_id(other_tool.id))
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _drain(_runner([cfg], run_config, session_manager))
    assert generator.outputs["ei_a"] == "real-write"
    (trace,) = _traces(task)
    assert trace.openenv_episode is not None
    assert trace.openenv_episode.final_state["notes"] == []


async def test_tool_error_reaches_the_model_and_ends_the_episode(
    project, task, openenv_server, eval_, session_manager
):
    tool_id = build_openenv_tool_id(openenv_server.id, "explode")
    run_config = _run_config(task, [tool_id])
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    generator = ToolCallingGenerator(task, tool_id, allow_error=True)
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        await _drain(_runner([cfg], run_config, session_manager))
    # The environment's `error_type` is rendered for the model alongside the message;
    # `error_message` stays the message alone so an eval matching on error text is not
    # perturbed by the type.
    assert json.loads(generator.outputs["ei_a"]) == {
        "error": {"code": "execution_error", "message": "boom", "details": None}
    }
    assert generator.errors["ei_a"] == "boom"
    (trace,) = _traces(task)
    assert trace.openenv_episode.final_state["notes"] == []
    assert trace.openenv_episode.final_state["step_count"] == 1


# -- validate_openenv_readiness -------------------------------------------------
#
# The check needs no environment: every environment here points at an address where
# nothing listens, so a test that reached the environment would fail.

UNREACHABLE_URL = "http://127.0.0.1:1"


@pytest.fixture
def offline_openenv_server(project):
    openenv_server = OpenEnvServer(name="Offline", parent=project, url=UNREACHABLE_URL)
    openenv_server.save_to_file()
    return openenv_server


@pytest.fixture
def offline_run_config(task, offline_openenv_server):
    tool_id = build_openenv_tool_id(offline_openenv_server.id, "append_note")
    return _run_config(task, [tool_id], name="environment rc")


def _readiness_runner(eval_, run_configs, item_ids=None, config=None, judge=True):
    task = eval_.parent_task()
    return EvalRunner(
        eval_configs=[
            config or _config(eval_, ExactMatchProperties(expected_value="x"))
        ],
        run_configs=run_configs,
        eval_run_type="task_run_eval",
        split=resolve_split(task, eval_, "test"),
        item_ids=item_ids,
        judge=judge,
    )


def _readiness_error(eval_, run_configs, **kwargs) -> str:
    with pytest.raises(ValueError) as error:
        _readiness_runner(eval_, run_configs, **kwargs).validate_openenv_readiness()
    message = str(error.value)
    assert message.startswith("Cannot run this eval's items in their OpenEnv servers. ")
    assert message.endswith(".") and ".." not in message
    return message


def _unreset_multi_turn_input(task, id, drive_config):
    ei = EvalInput(
        id=id,
        parent=task,
        data=MultiTurnSyntheticEvalInputData(
            first_message=UserMessage(text="first note"),
            synthetic_user_info=SyntheticUserInfo(
                persona="a technician", goal="log two notes", behavior_guidance=None
            ),
            drive_config=drive_config,
        ),
    )
    ei.save_to_file()
    return ei


def test_openenv_readiness_passes_for_items_in_the_run_configs_openenv_server(
    task, offline_openenv_server, offline_run_config, eval_
):
    _input(task, "a", _reset(offline_openenv_server, "a"), id="ei_a")
    _input(task, "b", _reset(offline_openenv_server, "b"), id="ei_b")

    _readiness_runner(eval_, [offline_run_config]).validate_openenv_readiness()


def test_openenv_readiness_follows_code_tools(
    project, task, offline_openenv_server, eval_
):
    tool_id = build_openenv_tool_id(offline_openenv_server.id, "append_note")
    code_tool = _code_tool_reaching(project, tool_id)
    run_config = _run_config(task, [build_code_tool_id(code_tool.id)])
    _input(task, "a", _reset(offline_openenv_server, "a"), id="ei_a")
    _input(task, "plain", id="ei_plain")

    message = _readiness_error(eval_, [run_config])

    assert (
        f"uses OpenEnv server(s) ({offline_openenv_server.id}), but these eval inputs "
        "have no openenv_reset: ei_plain" in message
    )
    assert "ei_a" not in message


def test_openenv_readiness_groups_inputs_without_an_openenv_server(
    task, offline_openenv_server, offline_run_config, eval_
):
    _input(task, "a", _reset(offline_openenv_server, "a"), id="ei_a")
    _input(task, "plain 1", id="ei_plain_1")
    _input(task, "plain 2", id="ei_plain_2")

    message = _readiness_error(eval_, [offline_run_config])

    # One sentence for the run config and its kind, naming both items once.
    assert message.count("Run config 'environment rc'") == 1
    assert "these eval inputs have no openenv_reset: " in message
    assert "ei_plain_1" in message and "ei_plain_2" in message
    assert "ei_a" not in message
    assert "leave them out with item_ids" in message


def test_openenv_readiness_refuses_openenv_tools_from_another_openenv_server(
    project, task, offline_run_config, eval_
):
    other = OpenEnvServer(name="Other", parent=project, url=UNREACHABLE_URL)
    other.save_to_file()
    _input(task, "a", _reset(other, "a"), id="ei_a")

    message = _readiness_error(eval_, [offline_run_config])

    assert "these eval inputs run in another OpenEnv server: ei_a" in message
    assert "A job runs in one OpenEnv server" in message


def test_openenv_readiness_refuses_a_deleted_openenv_named_by_openenv_tools(
    task, eval_
):
    # The common case: the run config lists the tools of an environment that is not in the
    # project (deleted, or never synced), and the items reset that same environment.
    run_config = _run_config(
        task, [build_openenv_tool_id("missing_openenv", "append_note")]
    )
    _input(
        task,
        "a",
        OpenEnvReset(openenv_server_id="missing_openenv", reset_kwargs={}),
        id="ei_a",
    )

    message = _readiness_error(eval_, [run_config])

    assert "OpenEnv server missing_openenv not found in project" in message
    assert "these items run in it: ei_a" in message


def test_openenv_readiness_refuses_a_missing_openenv_for_a_project_tools_run_config(
    task, project_run_config, eval_
):
    # A project-tools run config still resolves the item's environment, to refuse the
    # project's own version of a served tool. A missing environment fails every such job.
    _input(
        task,
        "a",
        OpenEnvReset(openenv_server_id="missing_openenv", reset_kwargs={}),
        id="ei_a",
    )

    message = _readiness_error(eval_, [project_run_config])

    assert "OpenEnv server missing_openenv not found in project" in message


def test_openenv_readiness_names_a_missing_openenv_once_and_first(
    task, project_run_config, offline_run_config, eval_
):
    # Several items and two run configs name one missing environment: one sentence, before
    # the per-run-config problems, so the cap on ids never hides it.
    for i in range(3):
        _input(
            task,
            f"a {i}",
            OpenEnvReset(openenv_server_id="missing_openenv", reset_kwargs={}),
            id=f"ei_{i}",
        )

    message = _readiness_error(eval_, [project_run_config, offline_run_config])

    assert message.count("OpenEnv server missing_openenv not found") == 1
    assert message.index("OpenEnv server missing_openenv not found") < message.index(
        "Run config"
    )
    missing = message[: message.index("Run config")]
    assert all(f"ei_{i}" in missing for i in range(3))


def test_openenv_readiness_ignores_an_openenv_no_job_resolves(task, eval_):
    # A run config with no tools never needs the item's environment, so the runner never
    # looks it up, and neither does the check.
    _input(
        task,
        "a",
        OpenEnvReset(openenv_server_id="missing_openenv", reset_kwargs={}),
        id="ei_a",
    )

    bare = _run_config(task, [], name="bare rc")
    _readiness_runner(eval_, [bare]).validate_openenv_readiness()


def test_unrunnable_items_are_the_ones_an_openenv_run_config_cannot_run(
    task, offline_openenv_server, offline_run_config, eval_
):
    _input(task, "a", _reset(offline_openenv_server, "a"), id="ei_a")
    _input(task, "plain", id="ei_plain")
    plain_run_config = _run_config(task, [])

    assert _readiness_runner(
        eval_, [plain_run_config, offline_run_config]
    ).openenv_unrunnable_item_ids() == ["ei_plain"]
    # A run config with no OpenEnv tools runs every item against project tools.
    assert (
        _readiness_runner(eval_, [plain_run_config]).openenv_unrunnable_item_ids() == []
    )
    # Once left out, the rest pass the readiness check.
    _readiness_runner(
        eval_, [offline_run_config], item_ids={"ei_a"}
    ).validate_openenv_readiness()


def test_openenv_readiness_checks_only_the_selected_items(
    task, offline_openenv_server, offline_run_config, eval_
):
    good = _input(task, "a", _reset(offline_openenv_server, "a"), id="ei_a")
    _input(task, "plain", id="ei_plain")

    _readiness_runner(
        eval_, [offline_run_config], item_ids={good.id}
    ).validate_openenv_readiness()


def test_openenv_readiness_skips_multi_turn_inputs_that_cannot_be_driven(
    task, offline_run_config, eval_
):
    # The runner skips this item before its environment lane, so the check does too.
    _unreset_multi_turn_input(task, "ei_undrivable", drive_config=None)

    _readiness_runner(eval_, [offline_run_config]).validate_openenv_readiness()


def test_openenv_readiness_checks_multi_turn_inputs_that_can_be_driven(
    task, offline_run_config, eval_
):
    _unreset_multi_turn_input(
        task,
        "ei_drivable",
        drive_config=MultiTurnDriveConfig(
            model_name="claude_4_5_haiku", model_provider="openrouter", turns=2
        ),
    )

    message = _readiness_error(eval_, [offline_run_config])

    assert "have no openenv_reset: ei_drivable" in message


def _stored_run(task, id, parent_task_run_id=None):
    run = TaskRun(
        id=id,
        parent=task,
        input="x",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "test"}
        ),
        output=TaskOutput(output="y"),
        tags=["stored"],
        parent_task_run_id=parent_task_run_id,
    )
    run.save_to_file()
    return run


def _stored_eval(task):
    e = Eval(
        name="stored eval",
        splits={"test": TaskRunSplit(filter_id="tag::stored")},
        eval_configs_filter_id="all",
        output_scores=[
            EvalOutputScore(
                name="Accuracy",
                instruction="is it accurate",
                type=TaskOutputRatingType.pass_fail,
            )
        ],
        parent=task,
    )
    e.save_to_file()
    return e


@pytest.fixture
def stored_eval(task):
    return _stored_eval(task)


def test_openenv_readiness_names_stored_task_runs_as_task_runs(
    task, offline_run_config, stored_eval
):
    _stored_run(task, "tr_1")

    message = _readiness_error(stored_eval, [offline_run_config])

    assert (
        "these items are stored task runs, which can't run in an OpenEnv server: tr_1"
        in (message)
    )
    assert "eval input" not in message
    assert "openenv_reset" not in message


def test_openenv_readiness_skips_stored_multi_turn_chains(
    project, offline_openenv_server
):
    # The runner skips a stored chain before its environment lane, so the check does too.
    chat = Task(
        name="chat", instruction="chat", turn_mode=TurnMode.multiturn, parent=project
    )
    chat.save_to_file()
    run_config = _run_config(
        chat,
        [build_openenv_tool_id(offline_openenv_server.id, "append_note")],
        name="environment rc",
    )
    parent = _stored_run(chat, "tr_parent")
    parent.tags = []
    parent.save_to_file()
    _stored_run(chat, "tr_chain", parent_task_run_id=parent.id)

    _readiness_runner(_stored_eval(chat), [run_config]).validate_openenv_readiness()


@pytest.fixture
def legacy_config(eval_):
    legacy = EvalConfig(
        name="legacy",
        config_type=EvalConfigType.g_eval,
        model_name="gpt-4",
        model_provider="openai",
        properties={"eval_steps": ["step"]},
        parent=eval_,
    )
    legacy.save_to_file()
    return legacy


def test_openenv_readiness_for_legacy_config_depends_on_judging(
    task, offline_run_config, eval_, legacy_config
):
    _input(task, "plain", id="ei_plain")
    assert "ei_plain" in _readiness_error(
        eval_, [offline_run_config], config=legacy_config, judge=False
    )
    _readiness_runner(
        eval_, [offline_run_config], config=legacy_config
    ).validate_openenv_readiness()


@pytest.mark.parametrize(("count", "suffix"), [(10, ""), (12, " (and 2 more)")])
def test_openenv_readiness_names_ten_items_and_counts_the_rest(
    task, offline_run_config, eval_, count, suffix
):
    for i in range(count):
        _input(task, f"plain {i}", id=f"ei_plain_{i:02d}")

    message = _readiness_error(eval_, [offline_run_config])

    assert message.count("ei_plain_") == 10
    assert ("and 0 more" not in message) and (suffix in message)


# -- eval generation never opens the adapter's own session ---------------------------


@contextmanager
def _adapter_session_spy(session_manager):
    """Points the adapter's own session setup at `session_manager` and records any
    episode it starts."""
    with (
        patch(
            "kiln_ai.openenv.run_session.shared_session_manager",
            return_value=session_manager,
        ),
        patch.object(
            session_manager, "start_episode", wraps=session_manager.start_episode
        ) as start_episode,
    ):
        yield start_episode


async def test_eval_reaching_an_openenv_server_through_a_kiln_task_tool_runs_in_its_episode(
    project, task, openenv_server, syn_tool_id, eval_, session_manager
):
    """The run config lists only a Kiln task tool whose run config lists the environment's
    tool. The runner starts the input's episode, and the sub-run uses it rather than
    opening a session of its own."""
    sub_task = Task(name="sub", instruction="look it up", parent=project)
    sub_task.save_to_file()
    sub_run_config = _run_config(sub_task, [syn_tool_id], name="sub rc")
    server = ExternalToolServer(
        name="lookup_server",
        type=ToolServerType.kiln_task,
        properties={
            "name": "lookup",
            "description": "looks it up",
            "task_id": sub_task.id,
            "run_config_id": sub_run_config.id,
            "is_archived": False,
        },
        parent=project,
    )
    server.save_to_file()
    run_config = _run_config(task, [build_kiln_task_tool_id(server.id)])
    _input(task, "note", _reset(openenv_server, "a"), id="ei_a")
    cfg = _config(eval_, ExactMatchProperties(expected_value="done"))

    sub_run_errors: list[BaseException] = []
    original_run = KilnTaskTool.run

    async def recording_run(self, context=None, **kwargs):
        try:
            return await original_run(self, context, **kwargs)
        except BaseException as e:
            sub_run_errors.append(e)
            raise

    call_lookup = ModelResponse(
        model="gpt-4",
        choices=[
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "lookup",
                                "arguments": json.dumps({"input": "x"}),
                            },
                        }
                    ],
                }
            }
        ],
    )
    with (
        _real_model_adapter(
            (call_lookup, call_lookup.choices[0]),
            _model_reply(note="hi"),
            _model_reply(content="noted"),
            _model_reply(content="done"),
        ),
        _adapter_session_spy(session_manager) as start_episode,
        patch("kiln_ai.tools.kiln_task_tool.project_from_id", return_value=project),
        patch.object(KilnTaskTool, "run", new=recording_run),
        patch(
            "kiln_ai.adapters.eval.registry.v2_eval_adapter_from_config",
            side_effect=lambda config, run_config, skills: RecordingJudge(
                config, run_config, skills
            ),
        ),
    ):
        runner = _runner([cfg], run_config, session_manager)
        await runner.run_job(runner.collect_tasks()[0])

    start_episode.assert_called_once()
    assert sub_run_errors == []
    (trace,) = _traces(task)
    assert trace.openenv_episode is not None
    assert trace.openenv_episode.final_state["notes"] == ["hi"]


async def test_v1_run_task_with_openenv_tools_fails_outside_an_episode(
    task, run_config, eval_, session_manager
):
    """The V1 generation path runs the run config with no episode set, so a listed
    environment tool fails to resolve rather than running in a default-reset session."""
    cfg = _config(eval_, ExactMatchProperties(expected_value="x"))
    evaluator = RecordingJudge(cfg, run_config.run_config_properties)
    item = _input(task, "note", None, id="ei_v1")

    with (
        _real_model_adapter(_model_reply(note="hi")),
        _adapter_session_spy(session_manager) as start_episode,
    ):
        with pytest.raises(KilnRunError, match="can only be used while an episode"):
            await evaluator.run_task(item)

    start_episode.assert_not_called()


def test_openenv_readiness_passes_a_run_config_without_openenv_tools_on_a_grounded_eval(
    task, offline_openenv_server, eval_
):
    """No OpenEnv tools: the grounded cases run on the run config's own tools, so the
    server's state (here, offline) doesn't matter."""
    eval_.openenv_server_id = offline_openenv_server.id
    eval_.save_to_file()
    _input(task, "a", _reset(offline_openenv_server, "a"), id="ei_a")
    _input(task, "plain", id="ei_plain")

    _readiness_runner(
        eval_, [_run_config(task, [], name="plain rc")]
    ).validate_openenv_readiness()


def test_openenv_readiness_passes_a_run_config_without_openenv_tools_on_an_ungrounded_eval(
    task, offline_openenv_server, eval_
):
    _input(task, "a", _reset(offline_openenv_server, "a"), id="ei_a")

    _readiness_runner(
        eval_, [_run_config(task, [], name="plain rc")]
    ).validate_openenv_readiness()

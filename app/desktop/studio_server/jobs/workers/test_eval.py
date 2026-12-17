from __future__ import annotations

import asyncio
import json
import threading
from contextlib import contextmanager
from typing import AsyncIterator
from unittest.mock import patch

import pytest
from kiln_ai.adapters.errors import KilnRunError
from kiln_ai.adapters.eval.base_eval import BaseV2EvalBridge, TaskRunGenerator
from kiln_ai.adapters.ml_model_list import ModelProviderName
from kiln_ai.datamodel import (
    DataSource,
    DataSourceType,
    Project,
    Task,
    TaskOutput,
    TaskOutputRatingType,
    TaskRun,
)
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalConfigType,
    EvalInput,
    EvalInputSplit,
    EvalOutputScore,
    EvalRun,
    ExactMatchProperties,
    LlmJudgeProperties,
    SingleTurnEvalInputData,
    TaskRunSplit,
    UserMessage,
)
from kiln_ai.datamodel.openenv import OpenEnvReset, OpenEnvServer
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties, ToolsRunConfig
from kiln_ai.datamodel.task import StructuredOutputMode, TaskRunConfig
from kiln_ai.datamodel.tool_id import build_openenv_tool_id
from kiln_ai.openenv.session_manager import shutdown_shared_session_manager
from kiln_ai.openenv.testing import serve_in_thread
from kiln_ai.tools.base_tool import ToolCallContext
from kiln_ai.tools.tool_registry import tool_from_id
from kiln_ai.utils.async_job_runner import Progress, RetryableError
from pydantic import ValidationError

from app.desktop.studio_server.jobs.models import (
    JOB_TRANSIENT_ERROR_MAX_RETRIES,
    JOB_TRANSIENT_ERROR_RETRY_DELAY_SECONDS,
    BackgroundJobStatus,
)
from app.desktop.studio_server.jobs.registry import JobRegistry
from app.desktop.studio_server.jobs.workers.eval import (
    DrivenTaskRun,
    EvalJobParams,
    EvalJobProperties,
    EvalJobResult,
    EvalJobWorker,
    _error_detail,
)


@pytest.fixture
def project(tmp_path):
    project = Project(
        id="project1", name="Test Project", path=tmp_path / "project.kiln"
    )
    project.save_to_file()
    return project


@pytest.fixture
def task(project):
    task = Task(
        id="task1",
        name="Test Task",
        description="test",
        instruction="do the thing",
        parent=project,
    )
    task.save_to_file()
    return task


@pytest.fixture
def eval(task):
    eval = Eval(
        id="eval1",
        name="Test Eval",
        description="test",
        eval_set_filter_id="tag::eval_set",
        eval_configs_filter_id="tag::golden",
        output_scores=[
            EvalOutputScore(
                name="Accuracy",
                instruction="Check accuracy",
                type=TaskOutputRatingType.pass_fail,
            ),
        ],
        parent=task,
    )
    eval.save_to_file()
    return eval


@pytest.fixture
def input_backed_eval(task):
    """An eval whose test split is EvalInput-backed, with a config, ready to run."""
    input_backed_eval = Eval(
        id="eval_v2",
        name="EvalInput Backed",
        description="test",
        splits={"test": EvalInputSplit(filter_id="tag::inputs")},
        eval_configs_filter_id="tag::golden",
        output_scores=[
            EvalOutputScore(
                name="Accuracy",
                instruction="Check accuracy",
                type=TaskOutputRatingType.pass_fail,
            ),
        ],
        parent=task,
    )
    input_backed_eval.save_to_file()
    EvalConfig(
        id="eval_config_v2",
        name="Test Eval Config",
        model_name="gpt-4",
        model_provider="openai",
        properties={"eval_steps": ["step1"]},
        parent=input_backed_eval,
    ).save_to_file()
    return input_backed_eval


def _input_backed_params(**overrides) -> EvalJobParams:
    return EvalJobParams(
        project_id="project1",
        task_id="task1",
        eval_id="eval_v2",
        eval_config_id="eval_config_v2",
        run_config_id="run_config1",
        **{"split": "test", **overrides},
    )


@pytest.fixture
def eval_config(eval):
    eval_config = EvalConfig(
        id="eval_config1",
        name="Test Eval Config",
        model_name="gpt-4",
        model_provider="openai",
        properties={"eval_steps": ["step1", "step2"]},
        parent=eval,
    )
    eval_config.save_to_file()
    return eval_config


@pytest.fixture
def run_config(task):
    run_config = TaskRunConfig(
        id="run_config1",
        name="Test Run Config",
        description="test",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
        parent=task,
    )
    run_config.save_to_file()
    return run_config


@pytest.fixture
def data_source():
    return DataSource(
        type=DataSourceType.synthetic,
        properties={
            "model_name": "gpt-4",
            "model_provider": "openai",
            "adapter_name": "test_adapter",
        },
    )


def _params(**overrides) -> EvalJobParams:
    return EvalJobParams(
        **{
            "project_id": "project1",
            "task_id": "task1",
            "eval_id": "eval1",
            "eval_config_id": "eval_config1",
            "run_config_id": "run_config1",
            "split": "test",
            **overrides,
        }
    )


@pytest.fixture
def params():
    return _params()


@pytest.fixture
def resolve_project(project):
    """Make the eval_api entity helpers resolve the on-disk project by id.

    task_from_id binds project_from_id into kiln_server.task_api, so we patch it
    there (the name as looked up), not at its definition site.
    """
    with patch("kiln_server.task_api.project_from_id", return_value=project):
        yield project


def _make_task_run(task, data_source, tag: str) -> TaskRun:
    task_run = TaskRun(
        parent=task,
        input="test",
        input_source=data_source,
        tags=[tag],
        output=TaskOutput(output="test"),
    )
    task_run.save_to_file()
    return task_run


def _make_eval_run(eval_config, dataset_id, run_config_id) -> EvalRun:
    eval_run = EvalRun(
        parent=eval_config,
        dataset_id=dataset_id,
        task_run_config_id=run_config_id,
        input="test",
        output="test",
        scores={"accuracy": 1.0},
    )
    eval_run.save_to_file()
    return eval_run


def _make_eval_input(task, tag: str, **overrides) -> EvalInput:
    eval_input = EvalInput(
        data=SingleTurnEvalInputData(user_message=UserMessage(text="hi")),
        tags=[tag],
        parent=task,
        **overrides,
    )
    eval_input.save_to_file()
    return eval_input


def _make_eval_input_run(eval_config, eval_input_id, run_config_id) -> EvalRun:
    eval_run = EvalRun(
        parent=eval_config,
        eval_input_id=eval_input_id,
        task_run_config_id=run_config_id,
        input="test",
        output="test",
        scores={"accuracy": 1.0},
    )
    eval_run.save_to_file()
    return eval_run


class _RecordingCtx:
    """A JobContext stand-in that records the progress and errors a run reports."""

    job_id = "j_test"
    probe_session = None
    run_id = "run_test"

    def __init__(self) -> None:
        self.progress: list[tuple[int, int, int | None]] = []
        self.errors: list[tuple[str, dict]] = []

    async def report_progress(self, success, error=0, total=None, message=None):
        self.progress.append((success, error, total))

    async def report_error(self, error_message, **extra):
        self.errors.append((error_message, extra))


@contextmanager
def _stub_eval_runner_run(progresses: list[Progress]):
    async def fake_run(
        self, concurrency: int = 25, observers=None, max_retries=0, retry_delay=1.0
    ) -> AsyncIterator[Progress]:
        for progress in progresses:
            yield progress

    with patch(
        "kiln_ai.adapters.eval.eval_runner.EvalRunner.run",
        new=fake_run,
    ):
        yield


# -- compute_state -----------------------------------------------------------


async def test_compute_state_no_eval_runs(
    resolve_project, task, eval_config, run_config, data_source, params
):
    for _ in range(3):
        _make_task_run(task, data_source, "eval_set")
    # A task run outside the eval-set filter must not be counted toward total.
    _make_task_run(task, data_source, "other")

    state = await EvalJobWorker().compute_state(params)

    assert state.total == 3
    assert state.success == 0
    # error is not derivable from entities; compute_state leaves it None so the
    # registry keeps the live count rather than clobbering it on reconcile.
    assert state.error is None
    assert state.is_complete is False


async def test_compute_state_counts_already_scored(
    resolve_project, task, eval_config, run_config, data_source, params
):
    task_runs = [_make_task_run(task, data_source, "eval_set") for _ in range(3)]
    _make_eval_run(eval_config, task_runs[0].id, run_config.id)
    _make_eval_run(eval_config, task_runs[1].id, run_config.id)

    state = await EvalJobWorker().compute_state(params)

    assert state.total == 3
    assert state.success == 2
    assert state.is_complete is False


async def test_compute_state_is_complete(
    resolve_project, task, eval_config, run_config, data_source, params
):
    task_runs = [_make_task_run(task, data_source, "eval_set") for _ in range(2)]
    for task_run in task_runs:
        _make_eval_run(eval_config, task_run.id, run_config.id)

    state = await EvalJobWorker().compute_state(params)

    assert state.total == 2
    assert state.success == 2
    assert state.is_complete is True


async def test_compute_state_ignores_other_run_config(
    resolve_project, task, eval_config, run_config, data_source, params
):
    task_runs = [_make_task_run(task, data_source, "eval_set") for _ in range(2)]
    # Scored under a different run config — must not be counted.
    _make_eval_run(eval_config, task_runs[0].id, "some_other_run_config")

    state = await EvalJobWorker().compute_state(params)

    assert state.total == 2
    assert state.success == 0
    assert state.is_complete is False


async def test_compute_state_ignores_scored_items_out_of_filter(
    resolve_project, task, eval_config, run_config, data_source, params
):
    # Two items in the eval-set filter, both scored.
    in_filter = [_make_task_run(task, data_source, "eval_set") for _ in range(2)]
    for task_run in in_filter:
        _make_eval_run(eval_config, task_run.id, run_config.id)

    # An item that was scored under this run config but is NOT in the eval-set
    # filter (e.g. it drifted out / was tagged differently). EvalRunner would
    # never work it, so it must not count toward success or flip is_complete.
    out_of_filter = _make_task_run(task, data_source, "other")
    _make_eval_run(eval_config, out_of_filter.id, run_config.id)

    state = await EvalJobWorker().compute_state(params)

    # total reflects only in-filter items; the out-of-filter scored item is
    # neither counted in total nor in success.
    assert state.total == 2
    assert state.success == 2
    assert state.is_complete is True


async def test_compute_state_out_of_filter_does_not_short_circuit(
    resolve_project, task, eval_config, run_config, data_source, params
):
    # Three in-filter items; only one scored. Two remain to be worked.
    in_filter = [_make_task_run(task, data_source, "eval_set") for _ in range(3)]
    _make_eval_run(eval_config, in_filter[0].id, run_config.id)

    # Extra scored items that are out-of-filter. A naive count would inflate
    # success to 3 and falsely report is_complete, short-circuiting a resume.
    for _ in range(5):
        out_of_filter = _make_task_run(task, data_source, "other")
        _make_eval_run(eval_config, out_of_filter.id, run_config.id)

    state = await EvalJobWorker().compute_state(params)

    assert state.total == 3
    assert state.success == 1
    assert state.is_complete is False


async def test_compute_state_missing_eval_config_raises(
    resolve_project, task, run_config, data_source
):
    # No EvalConfig (or Eval) with this id exists on disk: the entity loader
    # raises rather than silently reporting "no progress", so the failure is
    # visible to the registry during reconciliation.
    bad_params = _params(eval_id="missing_eval", eval_config_id="missing_eval_config")

    with pytest.raises(Exception):
        await EvalJobWorker().compute_state(bad_params)


async def test_compute_state_counts_an_eval_input_backed_split(
    resolve_project, task, run_config, data_source, input_backed_eval
):
    # Progress is measured in the split's own store. Counting TaskRuns here would
    # report a zero total and let a resume short-circuit to "complete" with no work
    # done — which is what this worker did before the split resolution was shared.
    for _ in range(3):
        _make_eval_input(task, "inputs")
    # An EvalInput outside the split's filter must not be counted.
    _make_eval_input(task, "other")
    # Nor must TaskRuns, which are a different store entirely.
    _make_task_run(task, data_source, "inputs")

    state = await EvalJobWorker().compute_state(_input_backed_params())

    assert state.total == 3
    assert state.success == 0
    assert state.is_complete is False


async def test_compute_state_counts_scored_eval_inputs(
    resolve_project, task, run_config, data_source, input_backed_eval
):
    eval_inputs = [_make_eval_input(task, "inputs") for _ in range(3)]
    eval_config = input_backed_eval.configs()[0]
    _make_eval_input_run(eval_config, eval_inputs[0].id, run_config.id)
    _make_eval_input_run(eval_config, eval_inputs[1].id, run_config.id)

    state = await EvalJobWorker().compute_state(_input_backed_params())

    assert state.total == 3
    assert state.success == 2
    assert state.is_complete is False


async def test_compute_state_does_not_credit_a_task_run_scored_under_an_eval_inputs_id(
    resolve_project, task, run_config, data_source, input_backed_eval
):
    # Ids come from one generator shared by every model type, so a TaskRun and an
    # EvalInput can carry the same id. Membership keyed on the bare id would count
    # this TaskRun's result as the EvalInput's, reporting the split complete when
    # nothing in it has been scored.
    colliding_id = "111222333444"
    _make_eval_input(task, "inputs", id=colliding_id)
    task_run = TaskRun(
        id=colliding_id,
        parent=task,
        input="test",
        input_source=data_source,
        tags=["inputs"],
        output=TaskOutput(output="test"),
    )
    task_run.save_to_file()
    _make_eval_run(input_backed_eval.configs()[0], colliding_id, run_config.id)

    state = await EvalJobWorker().compute_state(_input_backed_params())

    assert state.total == 1
    assert state.success == 0
    assert state.is_complete is False


async def test_compute_state_measures_the_requested_split(
    resolve_project, task, eval, eval_config, run_config, data_source, params
):
    eval.set_split("train", TaskRunSplit(filter_id="tag::train_set"))
    eval.save_to_file()
    for _ in range(2):
        _make_task_run(task, data_source, "eval_set")
    train_runs = [_make_task_run(task, data_source, "train_set") for _ in range(4)]
    # Scored train items count; the test split's items are irrelevant to this job.
    _make_eval_run(eval_config, train_runs[0].id, run_config.id)

    state = await EvalJobWorker().compute_state(
        params.model_copy(update={"split": "train"})
    )

    assert state.total == 4
    assert state.success == 1
    assert state.is_complete is False


def test_split_is_required():
    # No default: a caller that forgets the split must not silently run test.
    with pytest.raises(ValidationError):
        EvalJobParams.model_validate(
            {
                "project_id": "project1",
                "task_id": "task1",
                "eval_id": "eval1",
                "eval_config_id": "eval_config1",
                "run_config_id": "run_config1",
            }
        )


def test_empty_item_ids_rejected():
    # An empty list would otherwise be indistinguishable from "the whole split".
    with pytest.raises(ValidationError):
        _input_backed_params(item_ids=[])


async def test_compute_state_missing_split_raises(
    resolve_project, task, eval_config, run_config, data_source, params
):
    # The eval has no val split. The message names the split as the caller spelled
    # it and the eval, not an internal field name.
    with pytest.raises(ValueError, match="Eval 'eval1' has no 'val' split"):
        await EvalJobWorker().compute_state(params.model_copy(update={"split": "val"}))


# -- describe ----------------------------------------------------------------


async def test_describe_returns_properties(
    resolve_project, task, eval_config, run_config, params
):
    props = await EvalJobWorker().describe(params)

    assert props == EvalJobProperties(
        eval_name="Test Eval",
        run_config_name="Test Run Config",
        run_config_model_name="gpt-4",
        run_config_model_provider="openai",
        # prompt_id "simple_prompt_builder" maps to its generator label.
        run_config_prompt_name="Basic (Zero Shot)",
        run_config_tools_count=0,
        run_config_skills_count=0,
        judge_name="Test Eval Config",
        # EvalConfig.config_type defaults to g_eval.
        judge_algorithm="g_eval",
        judge_model_name="gpt-4",
        judge_model_provider="openai",
    )


async def test_describe_v2_llm_judge_reads_model_from_properties(
    resolve_project, task, eval, run_config, params
):
    # A V2 config has no root-level model; an LLM judge keeps it in its properties.
    EvalConfig(
        id="eval_config_v2",
        name="V2 Judge",
        config_type=EvalConfigType.v2,
        properties=LlmJudgeProperties(
            model_name="gpt-4o",
            model_provider="openai",
            prompt_template="Evaluate: {{ final_message }}",
        ),
        parent=eval,
    ).save_to_file()

    props = await EvalJobWorker().describe(
        params.model_copy(update={"eval_config_id": "eval_config_v2"})
    )

    assert props.judge_algorithm == "v2"
    assert props.judge_v2_type == "llm_judge"
    assert props.judge_model_name == "gpt-4o"
    assert props.judge_model_provider == "openai"


async def test_describe_v2_judge_without_model(
    resolve_project, task, eval, run_config, params
):
    # V2 types other than an LLM judge use no model: the type is still published.
    EvalConfig(
        id="eval_config_exact",
        name="Exact",
        config_type=EvalConfigType.v2,
        properties=ExactMatchProperties(expected_value="yes"),
        parent=eval,
    ).save_to_file()

    props = await EvalJobWorker().describe(
        params.model_copy(update={"eval_config_id": "eval_config_exact"})
    )

    assert props.judge_v2_type == "exact_match"
    assert props.judge_model_name == ""
    assert props.judge_model_provider == ""


async def test_describe_counts_tools_skills_and_frozen_prompt(
    resolve_project, task, eval, eval_config, data_source
):
    # A run config with a frozen prompt, one regular tool, and two skills.
    from kiln_ai.datamodel.prompt import BasePrompt
    from kiln_ai.datamodel.run_config import ToolsRunConfig

    run_config = TaskRunConfig(
        id="run_config_tools",
        name="Tools Run Config",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="task_run_config::p::t::frozen1",
            structured_output_mode=StructuredOutputMode.json_schema,
            tools_config=ToolsRunConfig(
                tools=[
                    "kiln_tool::add_numbers",
                    "kiln_tool::skill::abc",
                    "kiln_tool::skill::def",
                ],
            ),
        ),
        prompt=BasePrompt(name="Frozen Prompt", prompt="do it"),
        parent=task,
    )
    run_config.save_to_file()

    params = _params(run_config_id="run_config_tools")

    props = await EvalJobWorker().describe(params)

    assert props.run_config_prompt_name == "Frozen Prompt"
    assert props.run_config_tools_count == 1
    assert props.run_config_skills_count == 2


async def test_describe_resolves_custom_prompt_name(
    resolve_project, task, eval, eval_config, data_source
):
    # A custom prompt saved under the task, referenced by "id::<prompt_id>".
    from kiln_ai.datamodel.prompt import Prompt

    prompt = Prompt(id="myprompt", name="My Custom Prompt", prompt="do it", parent=task)
    prompt.save_to_file()

    run_config = TaskRunConfig(
        id="run_config_custom_prompt",
        name="Custom Prompt Run Config",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="id::myprompt",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
        parent=task,
    )
    run_config.save_to_file()

    params = _params(run_config_id="run_config_custom_prompt")

    props = await EvalJobWorker().describe(params)

    # Resolved to the saved name, not the raw "id::myprompt".
    assert props.run_config_prompt_name == "My Custom Prompt"


async def test_describe_resolves_reused_frozen_prompt_name(
    resolve_project, task, eval, eval_config, data_source
):
    # One run config carries a frozen prompt; a second run config reuses it via
    # a "task_run_config::<proj>::<task>::<run_config_id>" prompt_id and has no
    # own prompt — exercising the cross-run-config resolution branch.
    from kiln_ai.datamodel.prompt import BasePrompt

    owner = TaskRunConfig(
        id="frozen_owner",
        name="Frozen Owner",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
        prompt=BasePrompt(name="Shared Frozen Prompt", prompt="do it"),
        parent=task,
    )
    owner.save_to_file()

    reuser = TaskRunConfig(
        id="frozen_reuser",
        name="Frozen Reuser",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="task_run_config::project1::task1::frozen_owner",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
        parent=task,
    )
    reuser.save_to_file()

    params = _params(run_config_id="frozen_reuser")

    props = await EvalJobWorker().describe(params)

    # Resolved from the owning run config's frozen prompt, not the raw id.
    assert props.run_config_prompt_name == "Shared Frozen Prompt"


async def test_describe_resolves_fine_tune_prompt_name(
    resolve_project, task, eval, eval_config, data_source
):
    run_config = TaskRunConfig(
        id="run_config_finetune",
        name="Fine-Tune Run Config",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="fine_tune_prompt::project1::task1::ft123",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
        parent=task,
    )
    run_config.save_to_file()

    params = _params(run_config_id="run_config_finetune")

    props = await EvalJobWorker().describe(params)

    assert props.run_config_prompt_name == "Fine-Tune Prompt"


async def test_describe_falls_back_to_raw_id_when_unresolvable(
    resolve_project, task, eval, eval_config, data_source
):
    # An "id::" prompt referencing a prompt that doesn't exist on the task — the
    # resolver exhausts every branch and falls back to the raw id rather than
    # raising.
    run_config = TaskRunConfig(
        id="run_config_missing_prompt",
        name="Missing Prompt Run Config",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="id::doesnotexist",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
        parent=task,
    )
    run_config.save_to_file()

    params = _params(run_config_id="run_config_missing_prompt")

    props = await EvalJobWorker().describe(params)

    assert props.run_config_prompt_name == "id::doesnotexist"


async def test_describe_mcp_run_config_blanks_agent_fields(
    resolve_project, task, eval, eval_config, data_source
):
    # An MCP (agentless) run config has no model/prompt/tools. describe() must
    # still return valid properties — eval/judge info intact, agent fields blank.
    from kiln_ai.datamodel.run_config import (
        McpRunConfigProperties,
        MCPToolReference,
    )

    run_config = TaskRunConfig(
        id="run_config_mcp",
        name="MCP Run Config",
        run_config_properties=McpRunConfigProperties(
            tool_reference=MCPToolReference(
                tool_id="mcp::local::my_server::my_tool",
                tool_name="my_tool",
            ),
        ),
        parent=task,
    )
    run_config.save_to_file()

    params = _params(run_config_id="run_config_mcp")

    props = await EvalJobWorker().describe(params)

    # Eval/judge info preserved; agent-specific fields blanked, counts zeroed.
    assert props.eval_name == "Test Eval"
    assert props.run_config_name == "MCP Run Config"
    assert props.judge_name == "Test Eval Config"
    assert props.run_config_model_name == ""
    assert props.run_config_model_provider == ""
    assert props.run_config_prompt_name == ""
    assert props.run_config_tools_count == 0
    assert props.run_config_skills_count == 0


async def test_describe_missing_entity_raises(resolve_project, task, run_config):
    # Mirrors compute_state: the entity loader raises rather than silently
    # returning partial info. The registry guard (_describe) swallows this.
    bad_params = _params(eval_id="missing_eval", eval_config_id="missing_eval_config")

    with pytest.raises(Exception):
        await EvalJobWorker().describe(bad_params)


async def test_registry_create_populates_properties(
    resolve_project, task, eval_config, run_config, params
):
    registry = JobRegistry()
    registry.register_type(EvalJobWorker)

    job = await registry.create("eval", params, project_id=params.project_id)
    await registry._tasks[job.id]

    assert job.properties == {
        "eval_name": "Test Eval",
        "run_config_name": "Test Run Config",
        "run_config_model_name": "gpt-4",
        "run_config_model_provider": "openai",
        "run_config_prompt_name": "Basic (Zero Shot)",
        "run_config_tools_count": 0,
        "run_config_skills_count": 0,
        "judge_name": "Test Eval Config",
        "judge_algorithm": "g_eval",
        "judge_model_name": "gpt-4",
        "judge_model_provider": "openai",
        "judge_v2_type": None,
    }


async def test_registry_create_guards_describe_failure(
    resolve_project, task, run_config
):
    # describe() raises (eval/eval_config missing): create must still succeed,
    # leaving properties unset rather than failing the whole job creation.
    bad_params = _params(eval_id="missing_eval", eval_config_id="missing_eval_config")

    registry = JobRegistry()
    registry.register_type(EvalJobWorker)

    job = await registry.create("eval", bad_params, project_id="project1")
    await registry._tasks[job.id]

    assert job.properties is None


# -- run ---------------------------------------------------------------------


@pytest.mark.parametrize("concurrency", [None, 3, 25])
async def test_run_forwards_concurrency_to_runner(
    resolve_project, task, eval_config, run_config, data_source, concurrency
):
    # The job's concurrency param (None -> runner default) flows straight to
    # EvalRunner.run, and the job overrides the runner's default retry schedule
    # with the more patient job one (non-job endpoints keep the defaults).
    received: dict[str, int | float | None] = {}

    async def fake_run(
        self, concurrency=None, observers=None, max_retries=0, retry_delay=1.0
    ) -> AsyncIterator[Progress]:
        received["concurrency"] = concurrency
        received["max_retries"] = max_retries
        received["retry_delay"] = retry_delay
        for _ in ():
            yield  # pragma: no cover — never yields; typed as a generator

    params = _params(concurrency=concurrency)

    with patch("kiln_ai.adapters.eval.eval_runner.EvalRunner.run", new=fake_run):
        await EvalJobWorker().run(params, _RecordingCtx())

    assert received["concurrency"] == concurrency
    assert received["max_retries"] == JOB_TRANSIENT_ERROR_MAX_RETRIES
    assert received["retry_delay"] == JOB_TRANSIENT_ERROR_RETRY_DELAY_SECONDS


@pytest.mark.parametrize("bad_value", [0, -1])
def test_concurrency_below_one_rejected(bad_value):
    # ge=1 surfaces invalid concurrency as a 422 at the API boundary rather than a
    # runner-side ValueError (mirrors max_samples / stop_after_failures validation).
    with pytest.raises(ValidationError):
        _params(concurrency=bad_value)


async def test_run_maps_progress_and_returns_result(
    resolve_project, task, eval_config, run_config, data_source, params
):
    progresses = [
        Progress(complete=0, total=3, errors=0),
        Progress(complete=1, total=3, errors=0),
        Progress(complete=2, total=3, errors=1),
    ]

    ctx = _RecordingCtx()

    with _stub_eval_runner_run(progresses):
        result = await EvalJobWorker().run(params, ctx)

    assert ctx.progress == [(0, 0, 3), (1, 0, 3), (2, 1, 3)]
    assert result == EvalJobResult(total=3, success=2, error=1)


async def test_run_no_items_returns_zero_summary(
    resolve_project, task, eval_config, run_config, data_source, params
):
    # Real EvalRunner with an empty dataset yields only the initial Progress(0,0,0).
    result = await EvalJobWorker().run(params, _RecordingCtx())

    assert result == EvalJobResult(total=0, success=0, error=0)


@pytest.fixture
def torn_eval_run_reads(monkeypatch):
    """Make the next N EvalRun file loads raise what a load raises on a file that
    another writer has truncated and not yet written: JSONDecodeError. Set the
    count on the returned list; it holds the number of torn reads left."""
    monkeypatch.setattr("kiln_ai.utils.torn_read.TORN_READ_RETRY_DELAY_SECONDS", 0)
    remaining = [0]
    original = EvalRun.load_from_file

    def load_from_file(cls, path, readonly=False, parent=None):
        if remaining[0] > 0:
            remaining[0] -= 1
            raise json.JSONDecodeError("Expecting value", "", 0)
        return original(path, readonly=readonly, parent=parent)

    monkeypatch.setattr(EvalRun, "load_from_file", classmethod(load_from_file))
    return remaining


async def test_compute_state_reads_again_after_a_torn_read(
    resolve_project,
    task,
    eval_config,
    run_config,
    data_source,
    params,
    torn_eval_run_reads,
):
    task_runs = [_make_task_run(task, data_source, "eval_set") for _ in range(3)]
    _make_eval_run(eval_config, task_runs[0].id, run_config.id)
    torn_eval_run_reads[0] = 1

    state = await EvalJobWorker().compute_state(params)

    assert torn_eval_run_reads[0] == 0
    assert state.total == 3
    assert state.success == 1


async def test_run_fails_when_the_read_is_still_torn_after_the_retry(
    resolve_project,
    task,
    eval_config,
    run_config,
    data_source,
    params,
    torn_eval_run_reads,
):
    # A file that stays unreadable is not a write in progress. The job fails, as
    # it did before the retry.
    task_runs = [_make_task_run(task, data_source, "eval_set") for _ in range(3)]
    _make_eval_run(eval_config, task_runs[0].id, run_config.id)
    torn_eval_run_reads[0] = 2

    with pytest.raises(json.JSONDecodeError):
        await EvalJobWorker().run(params, _RecordingCtx())


async def test_run_builds_the_runner_again_after_a_torn_read(
    resolve_project, task, eval_config, run_config, data_source, params, monkeypatch
):
    # A run with jobs to do seeds its TraceIndex from every TaskRun of the task, in a
    # worker thread, while another job can be saving a trace.
    monkeypatch.setattr("kiln_ai.utils.torn_read.TORN_READ_RETRY_DELAY_SECONDS", 0)
    from kiln_ai.adapters.eval import eval_runner

    # Only a v2 judge looks a trace up, so only its run seeds the index.
    EvalConfig(
        id="eval_config_exact",
        name="Exact",
        config_type=EvalConfigType.v2,
        properties=ExactMatchProperties(expected_value="yes"),
        parent=eval_config.parent_eval(),
    ).save_to_file()
    params = params.model_copy(update={"eval_config_id": "eval_config_exact"})
    _make_task_run(task, data_source, "eval_set")
    original = eval_runner.TraceIndex
    builds: list[int] = []

    def trace_index(task, registry=None, *, load_existing=True):
        builds.append(1)
        if len(builds) == 1:
            raise json.JSONDecodeError("Expecting value", "", 0)
        return original(task, registry, load_existing=load_existing)

    monkeypatch.setattr(eval_runner, "TraceIndex", trace_index)

    async def fake_run_job(self, job) -> bool:
        EvalRun(
            parent=job.eval_config,
            dataset_id=job.item.id,
            task_run_config_id=job.task_run_config.id,
            input="test",
            output="test",
            scores={"accuracy": 1.0},
        ).save_to_file()
        return True

    with patch(
        "kiln_ai.adapters.eval.eval_runner.EvalRunner.run_job",
        new=fake_run_job,
    ):
        result = await EvalJobWorker().run(params, _RecordingCtx())

    assert len(builds) == 2
    assert result == EvalJobResult(total=1, success=1, error=0)


def test_runners_of_one_worker_share_a_trace_index_registry(
    resolve_project, task, eval_config, run_config, data_source, params
):
    _make_task_run(task, data_source, "eval_set")
    worker = EvalJobWorker()

    first = worker._build_eval_runner(params, None)
    second = worker._build_eval_runner(params, None)

    assert first._trace_index_registry is not None
    assert first._trace_index_registry is second._trace_index_registry


async def test_run_idempotent_skips_already_scored(
    resolve_project, task, eval_config, run_config, data_source, params
):
    task_runs = [_make_task_run(task, data_source, "eval_set") for _ in range(3)]
    # Two of three already scored.
    _make_eval_run(eval_config, task_runs[0].id, run_config.id)
    _make_eval_run(eval_config, task_runs[1].id, run_config.id)

    processed_dataset_ids: list = []

    async def fake_run_job(self, job) -> bool:
        processed_dataset_ids.append(job.item.id)
        EvalRun(
            parent=job.eval_config,
            dataset_id=job.item.id,
            task_run_config_id=job.task_run_config.id,
            input="test",
            output="test",
            scores={"accuracy": 1.0},
        ).save_to_file()
        return True

    with patch(
        "kiln_ai.adapters.eval.eval_runner.EvalRunner.run_job",
        new=fake_run_job,
    ):
        result = await EvalJobWorker().run(params, _RecordingCtx())

    # Only the single not-yet-scored item should have been processed.
    assert processed_dataset_ids == [task_runs[2].id]
    # Totals are reported against the FULL eval-set size (3), not just the work
    # remaining for this run. Two were already scored (baseline), one processed.
    assert result.total == 3
    assert result.success == 3

    # No duplicate EvalRuns: three task runs, three EvalRuns total.
    assert len(eval_config.runs(readonly=True)) == 3


async def test_run_reports_full_set_totals_on_partial_resume(
    resolve_project, task, eval_config, run_config, data_source, params
):
    # 5-item eval set, 2 already scored (baseline). The stubbed runner only sees
    # the remaining 3 items, so its Progress.total is 3 — but the worker must add
    # the baseline back and report against the full set of 5.
    task_runs = [_make_task_run(task, data_source, "eval_set") for _ in range(5)]
    _make_eval_run(eval_config, task_runs[0].id, run_config.id)
    _make_eval_run(eval_config, task_runs[1].id, run_config.id)

    # EvalRunner.run() yields counts relative to the unfinished remainder (3).
    progresses = [
        Progress(complete=0, total=3, errors=0),
        Progress(complete=1, total=3, errors=0),
        Progress(complete=2, total=3, errors=0),
        Progress(complete=3, total=3, errors=0),
    ]

    ctx = _RecordingCtx()

    with _stub_eval_runner_run(progresses):
        result = await EvalJobWorker().run(params, ctx)

    # Reported success = baseline (2) + complete; total = baseline (2) + 3 = 5.
    # The snapshot must not regress below the baseline of 2 already-scored items.
    assert ctx.progress == [(2, 0, 5), (3, 0, 5), (4, 0, 5), (5, 0, 5)]
    assert result == EvalJobResult(total=5, success=5, error=0)


async def test_run_reports_totals_against_the_requested_split(
    resolve_project, task, eval, eval_config, run_config, data_source, params
):
    # Functional spec 4.3: a partial run of one split, resumed, must not
    # short-circuit against a different split's item count. The runner's work and
    # the baseline it is offset by both come from the requested split, so the two
    # numbers describe the same universe.
    eval.set_split("train", TaskRunSplit(filter_id="tag::train_set"))
    eval.save_to_file()
    # A bigger test split, fully scored — a baseline read from it would report this
    # train job as already complete.
    for _ in range(9):
        scored = _make_task_run(task, data_source, "eval_set")
        _make_eval_run(eval_config, scored.id, run_config.id)
    train_runs = [_make_task_run(task, data_source, "train_set") for _ in range(3)]
    _make_eval_run(eval_config, train_runs[0].id, run_config.id)

    ctx = _RecordingCtx()

    # The runner sees the 2 unscored train items.
    with _stub_eval_runner_run(
        [
            Progress(complete=0, total=2, errors=0),
            Progress(complete=1, total=2, errors=0),
            Progress(complete=2, total=2, errors=0),
        ]
    ):
        result = await EvalJobWorker().run(
            params.model_copy(update={"split": "train"}), ctx
        )

    assert ctx.progress == [(1, 0, 3), (2, 0, 3), (3, 0, 3)]
    assert result == EvalJobResult(total=3, success=3, error=0)


async def test_run_over_an_eval_input_backed_split_works_its_items(
    resolve_project, task, run_config, data_source, input_backed_eval
):
    # End to end with a real EvalRunner: an EvalInput-backed eval must report its
    # own store's universe and actually work its items. Progress measured over
    # TaskRuns would report 0/0 here, and the job would succeed having done nothing.
    eval_inputs = [_make_eval_input(task, "inputs") for _ in range(3)]

    processed_item_ids: list = []

    async def fake_run_job(self, job) -> bool:
        processed_item_ids.append(job.item.id)
        return True

    with patch(
        "kiln_ai.adapters.eval.eval_runner.EvalRunner.run_job",
        new=fake_run_job,
    ):
        result = await EvalJobWorker().run(_input_backed_params(), _RecordingCtx())

    assert sorted(processed_item_ids) == sorted(item.id for item in eval_inputs)
    assert result == EvalJobResult(total=3, success=3, error=0)


async def test_run_logs_failed_items_to_error_log(
    resolve_project, task, eval_config, run_config, data_source, params
):
    # An in-filter item whose eval job raises: the worker's observer must forward
    # the exception to ctx.report_error so /api/jobs/{id}/errors is populated —
    # progress.errors is only a count, not the messages.
    task_run = _make_task_run(task, data_source, "eval_set")

    async def failing_run_job(self, job) -> bool:
        raise ValueError("scoring exploded")

    ctx = _RecordingCtx()

    with patch(
        "kiln_ai.adapters.eval.eval_runner.EvalRunner.run_job",
        new=failing_run_job,
    ):
        result = await EvalJobWorker().run(params, ctx)

    assert result.error == 1
    assert len(ctx.errors) == 1
    message, extra = ctx.errors[0]
    assert "scoring exploded" in message
    assert extra["dataset_id"] == task_run.id
    assert extra["item_source"] == "task_run"
    assert extra["run_config_id"] == run_config.id


async def test_run_logs_the_item_source_for_an_eval_input_backed_split(
    resolve_project, task, run_config, data_source, input_backed_eval
):
    # dataset_id is named for TaskRuns but carries an EvalInput id here, and ids
    # collide across the two stores — so the log says which store it came from.
    eval_input = _make_eval_input(task, "inputs")

    async def failing_run_job(self, job) -> bool:
        raise ValueError("scoring exploded")

    ctx = _RecordingCtx()

    with patch(
        "kiln_ai.adapters.eval.eval_runner.EvalRunner.run_job",
        new=failing_run_job,
    ):
        result = await EvalJobWorker().run(_input_backed_params(), ctx)

    assert result.error == 1
    _message, extra = ctx.errors[0]
    assert extra["dataset_id"] == eval_input.id
    assert extra["item_source"] == "eval_input"


@pytest.mark.asyncio
async def test_run_logs_original_error_for_kiln_run_error(
    resolve_project, task, eval_config, run_config, data_source, params
):
    # The model adapter wraps failures in KilnRunError, whose own message is the
    # genericized format_error_message text. The error log must surface the
    # underlying .original detail, not "An unexpected error occurred."
    task_run = _make_task_run(task, data_source, "eval_set")

    original = RuntimeError("provider 500: model is overloaded right now")

    async def failing_run_job(self, job) -> bool:
        raise KilnRunError(
            message="An unexpected error occurred.",
            partial_trace=None,
            original=original,
        )

    ctx = _RecordingCtx()

    with patch(
        "kiln_ai.adapters.eval.eval_runner.EvalRunner.run_job",
        new=failing_run_job,
    ):
        result = await EvalJobWorker().run(params, ctx)

    assert result.error == 1
    assert len(ctx.errors) == 1
    message, extra = ctx.errors[0]
    assert message == "provider 500: model is overloaded right now"
    assert "An unexpected error occurred." not in message
    assert extra["dataset_id"] == task_run.id
    assert extra["run_config_id"] == run_config.id


def test_error_detail_unwraps_kiln_run_error():
    original = ValueError("real underlying detail")
    wrapped = KilnRunError(
        message="An unexpected error occurred.",
        partial_trace=None,
        original=original,
    )
    assert _error_detail(wrapped) == "real underlying detail"


def test_error_detail_falls_back_to_original_class_name_when_empty():
    original = RuntimeError("")
    wrapped = KilnRunError(
        message="An unexpected error occurred.",
        partial_trace=None,
        original=original,
    )
    assert _error_detail(wrapped) == "RuntimeError"


def test_error_detail_passes_through_plain_exception():
    assert _error_detail(ValueError("scoring exploded")) == "scoring exploded"


def test_error_detail_surfaces_retryable_error_message():
    # The most common real eval failure path: EvalRunner.run_job re-raises transient
    # failures (rate limits, 5xx, schema errors) as RetryableError(str(original)).
    # After retries are exhausted, that instance — not a KilnRunError — reaches
    # _error_detail, which must surface the wrapped message, not a generic one.
    assert _error_detail(RetryableError("rate limit exceeded")) == "rate limit exceeded"


def test_error_detail_falls_back_to_class_name_for_empty_plain_exception():
    assert _error_detail(ValueError("")) == "ValueError"


def test_error_detail_does_not_crash_on_buggy_str():
    # The observer runs in AsyncJobRunner's unguarded on_error path, so a buggy
    # __str__ must degrade to the class name rather than take down the run.
    class BoomError(Exception):
        def __str__(self) -> str:
            raise RuntimeError("str blew up")

    assert _error_detail(BoomError()) == "BoomError"


def test_error_detail_handles_kiln_run_error_with_buggy_original_str():
    class BoomError(Exception):
        def __str__(self) -> str:
            raise RuntimeError("str blew up")

    wrapped = KilnRunError(
        message="An unexpected error occurred.",
        partial_trace=None,
        original=BoomError(),
    )
    assert _error_detail(wrapped) == "BoomError"


# -- save_context wiring -----------------------------------------------------


async def _run_and_capture_the_build(params, save_context) -> dict:
    """Run the job with a stubbed EvalRunner.run. Return the runner that run() built,
    the thread that built it, and the thread and arguments of the save context lookup."""
    captured: dict = {}
    build = EvalJobWorker._build_eval_runner

    def spy_build(self, params, save_context):
        captured["build_thread"] = threading.get_ident()
        captured["runner"] = build(self, params, save_context)
        return captured["runner"]

    def spy_save_context_for_project(project_id, context):
        captured["save_context_thread"] = threading.get_ident()
        captured["save_context_args"] = (project_id, context)
        return save_context

    with (
        patch.object(EvalJobWorker, "_build_eval_runner", spy_build),
        patch(
            "app.desktop.studio_server.jobs.workers.eval.save_context_for_project",
            side_effect=spy_save_context_for_project,
        ),
        _stub_eval_runner_run([]),
    ):
        await EvalJobWorker().run(params, _RecordingCtx())
    return captured


async def test_run_builds_the_runner_off_the_event_loop(
    resolve_project, task, eval_config, run_config, params
):
    loop_thread = threading.get_ident()

    captured = await _run_and_capture_the_build(params, save_context=None)

    # The entity loads and the split resolution are blocking IO.
    assert captured["build_thread"] != loop_thread
    # The save context lookup wakes the git background sync through an asyncio.Event,
    # which is only safe to set from the event loop thread.
    assert captured["save_context_thread"] == loop_thread


async def test_run_passes_save_context_when_git_sync_enabled(
    resolve_project, task, eval_config, run_config, params
):
    sentinel = object()

    captured = await _run_and_capture_the_build(params, save_context=sentinel)

    assert captured["save_context_args"] == (
        params.project_id,
        f"eval job {params.eval_id}/{params.run_config_id}",
    )
    # The helper's SaveContext is threaded straight into the runner.
    assert captured["runner"]._save_context is sentinel


async def test_run_defaults_to_noop_save_context_when_not_git_sync(
    resolve_project, task, eval_config, run_config, params
):
    from kiln_ai.utils.git_sync_protocols import default_save_context

    captured = await _run_and_capture_the_build(params, save_context=None)

    # EvalRunner coalesces None to the no-op default_save_context.
    assert captured["runner"]._save_context is default_save_context


# -- split resolution --------------------------------------------------------


def test_build_eval_runner_passes_the_evals_resolved_test_split(
    resolve_project, task, eval_config, run_config, data_source, params
):
    """The runner is handed items, so the worker is what decides which split runs."""
    in_split = _make_task_run(task, data_source, "eval_set")
    _make_task_run(task, data_source, "golden")

    runner = EvalJobWorker()._build_eval_runner(params, None)

    assert runner.split is not None
    assert runner.split.name == "test"
    assert runner.split.source == "task_run"
    assert [item.id for item in runner.split.items] == [in_split.id]


def test_build_eval_runner_resolves_an_eval_input_backed_test_split(
    resolve_project, task, run_config, data_source, input_backed_eval
):
    """An EvalInput-backed eval reaches the runner with its EvalInputs, not an empty set —
    the item source is the split's, not the eval's."""
    eval_input = _make_eval_input(task, "inputs")

    runner = EvalJobWorker()._build_eval_runner(_input_backed_params(), None)

    assert runner.split is not None
    assert runner.split.source == "eval_input"
    assert [item.id for item in runner.split.items] == [eval_input.id]


def test_build_eval_runner_passes_the_requested_split(
    resolve_project, task, eval, eval_config, run_config, data_source, params
):
    """A requested split reaches the runner as its items. Functional spec 4.2: a split
    request that is accepted and then dropped is the worst outcome in this project, so
    the runner is handed the val items themselves rather than a filter to re-resolve."""
    eval.set_split("val", TaskRunSplit(filter_id="tag::val_set"))
    eval.save_to_file()
    _make_task_run(task, data_source, "eval_set")
    in_val = _make_task_run(task, data_source, "val_set")

    runner = EvalJobWorker()._build_eval_runner(
        params.model_copy(update={"split": "val"}), None
    )

    assert runner.split is not None
    assert runner.split.name == "val"
    assert [item.id for item in runner.split.items] == [in_val.id]


def test_build_eval_runner_missing_split_raises(
    resolve_project, task, eval_config, run_config, data_source, params
):
    with pytest.raises(ValueError, match="Eval 'eval1' has no 'val' split"):
        EvalJobWorker()._build_eval_runner(
            params.model_copy(update={"split": "val"}), None
        )


# -- end-to-end via registry -------------------------------------------------


async def test_eval_job_through_registry(
    resolve_project, task, eval_config, run_config, data_source, params
):
    for _ in range(2):
        _make_task_run(task, data_source, "eval_set")

    progresses = [
        Progress(complete=0, total=2, errors=0),
        Progress(complete=1, total=2, errors=0),
        Progress(complete=2, total=2, errors=0),
    ]

    registry = JobRegistry()
    registry.register_type(EvalJobWorker)

    with _stub_eval_runner_run(progresses):
        job = await registry.create("eval", params, project_id=params.project_id)
        task_handle = registry._tasks[job.id]
        await task_handle

    final = registry._jobs[job.id]
    assert final.status == BackgroundJobStatus.SUCCEEDED
    assert final.result == {"total": 2, "success": 2, "error": 0, "driven_runs": None}
    assert final.progress.success == 2
    assert final.progress.total == 2
    assert final.project_id == "project1"


async def test_eval_job_missing_entity_marks_failed(
    resolve_project, task, run_config, data_source
):
    # A job whose eval/eval_config does not exist marks failed. The launch-time
    # reconcile swallows compute_state's exception (best-effort, falls back to
    # last-known state), but run() then calls compute_state for its baseline,
    # which raises and is caught by _supervise -> the job fails rather than
    # treating the missing entity as "no progress".
    bad_params = _params(eval_id="missing_eval", eval_config_id="missing_eval_config")

    registry = JobRegistry()
    registry.register_type(EvalJobWorker)

    job = await registry.create("eval", bad_params, project_id="project1")
    task_handle = registry._tasks[job.id]
    await task_handle

    final = registry._jobs[job.id]
    assert final.status == BackgroundJobStatus.FAILED
    assert final.error is not None


async def test_eval_job_pause_then_resume_works_each_item_once(
    resolve_project, task, eval_config, run_config, data_source, params
):
    # One item stores its EvalRun at once; the others wait on a gate. Pausing
    # cancels the waiting ones, which store nothing. Resuming runs only those.
    items = [_make_task_run(task, data_source, "eval_set") for _ in range(3)]
    first = str(items[0].id)
    gate = asyncio.Event()
    seen: list[str] = []

    async def gated_run_job(self, job) -> bool:
        item_id = str(job.item.id)
        seen.append(item_id)
        if item_id != first:
            await gate.wait()
        _make_eval_run(job.eval_config, job.item.id, job.task_run_config.id)
        return True

    registry = JobRegistry()
    registry.register_type(EvalJobWorker)

    with patch(
        "kiln_ai.adapters.eval.eval_runner.EvalRunner.run_job", new=gated_run_job
    ):
        job = await registry.create("eval", params, project_id=params.project_id)
        for _ in range(200):
            if len(eval_config.runs()) == 1 and len(seen) == 3:
                break
            await asyncio.sleep(0.01)
        assert len(eval_config.runs()) == 1
        # All three items reached the gate, so two are provably in flight.
        assert len(seen) == 3

        paused = await registry.pause(job.id)
        assert paused.status == BackgroundJobStatus.PAUSED
        assert paused.progress.total == 3
        assert paused.progress.success == 1
        assert len(eval_config.runs()) == 1

        seen.clear()
        gate.set()
        await registry.resume(job.id)
        await registry._tasks[job.id]

    final = registry._jobs[job.id]
    assert final.status == BackgroundJobStatus.SUCCEEDED
    assert sorted(seen) == sorted(str(item.id) for item in items[1:])
    assert final.progress.total == 3
    assert final.progress.success == 3
    assert final.progress.error == 0
    assert final.result == {"total": 3, "success": 3, "error": 0, "driven_runs": None}
    stored = [run.dataset_id for run in eval_config.runs()]
    assert sorted(stored) == sorted(item.id for item in items)


async def test_compute_state_measures_only_the_named_items(
    resolve_project, task, run_config, data_source, input_backed_eval
):
    # `item_ids` narrows the job to a subset of the split: a trial of a run config
    # on a few named items. Progress and completion are measured over the subset,
    # so a scored item outside it neither counts nor completes the job.
    inputs = [_make_eval_input(task, "inputs") for _ in range(3)]
    outside = _make_eval_input(task, "other")
    eval_config = input_backed_eval.configs()[0]
    _make_eval_input_run(eval_config, inputs[0].id, "run_config1")
    _make_eval_input_run(eval_config, inputs[2].id, "run_config1")

    state = await EvalJobWorker().compute_state(
        _input_backed_params(item_ids=[inputs[0].id, inputs[1].id, outside.id, "nope"])
    )

    # The API refuses ids outside the split at create time. An item can still leave
    # the split before the job runs, and the worker then ignores it.
    assert state.total == 2
    assert state.success == 1  # inputs[2] is scored but not in the subset
    assert state.is_complete is False

    done = await EvalJobWorker().compute_state(
        _input_backed_params(item_ids=[inputs[0].id])
    )
    assert done.total == 1 and done.success == 1 and done.is_complete is True


# -- environments ------------------------------------------------------------------


@pytest.fixture
def openenv_server(project):
    with serve_in_thread() as base_url:
        openenv_server = OpenEnvServer(
            id="openenv1", name="Notes", parent=project, url=base_url
        )
        openenv_server.save_to_file()
        yield openenv_server


@pytest.fixture
async def shared_openenv_sessions(openenv_server):
    """The worker runs on the process-wide session manager, as the server does. It
    starts empty, and its sessions close before the test server stops (this fixture
    depends on `openenv_server`, so it tears down first)."""
    await shutdown_shared_session_manager()
    yield
    await shutdown_shared_session_manager()


@pytest.fixture
def openenv_run_config(task, openenv_server):
    run_config = TaskRunConfig(
        id="rc_openenv",
        name="Environment Run Config",
        parent=task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
            tools_config=ToolsRunConfig(
                tools=[build_openenv_tool_id(openenv_server.id, "append_note")]
            ),
        ),
    )
    run_config.save_to_file()
    return run_config


@pytest.fixture
def openenv_eval_config(input_backed_eval):
    eval_config = EvalConfig(
        id="eval_config_openenv",
        name="Exact Match",
        config_type=EvalConfigType.v2,
        properties=ExactMatchProperties(expected_value="noted:1"),
        parent=input_backed_eval,
    )
    eval_config.save_to_file()
    return eval_config


class _OpenEnvToolGenerator:
    """Stands in for the model: calls the run config's environment tool once, through the
    tool registry, so the call reaches the episode the job started."""

    def __init__(self, task: Task, tool_id: str) -> None:
        self.task = task
        self.tool_id = tool_id

    async def __call__(self, item, run_config_id=None) -> TaskRun:
        tool = tool_from_id(self.tool_id, self.task)
        result = await tool.run(ToolCallContext(), note=item.data.user_message.text)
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
        )
        run.id = None
        return run


async def test_run_works_an_item_in_its_openenv_and_logs_a_refused_reset(
    resolve_project,
    task,
    openenv_server,
    openenv_run_config,
    openenv_eval_config,
    shared_openenv_sessions,
):
    # End to end on the job path: the worker builds a real EvalRunner, which starts
    # an episode per item on the environment. One item runs and is scored
    # with its episode on the trace; the environment refuses the other's reset,
    # which must reach the job's error log and leave no score.
    ok = _make_eval_input(
        task,
        "inputs",
        openenv_reset=OpenEnvReset(
            openenv_server_id=openenv_server.id, reset_kwargs={"fixture_id": "a"}
        ),
    )
    refused = _make_eval_input(
        task,
        "inputs",
        openenv_reset=OpenEnvReset(
            openenv_server_id=openenv_server.id, reset_kwargs={"fail_reset": True}
        ),
    )
    generator = _OpenEnvToolGenerator(
        task, build_openenv_tool_id(openenv_server.id, "append_note")
    )
    ctx = _RecordingCtx()

    # The real exact-match judge scores the trace: it passes only if the environment tool's
    # answer ("noted:1") became the run's output.
    with patch.object(BaseV2EvalBridge, "run_task", new=generator):
        result = await EvalJobWorker().run(
            EvalJobParams(
                **{
                    **_input_backed_params().model_dump(),
                    "eval_config_id": openenv_eval_config.id,
                    "run_config_id": openenv_run_config.id,
                }
            ),
            ctx,
        )

    assert result == EvalJobResult(total=2, success=1, error=1)

    (score,) = openenv_eval_config.runs(readonly=True)
    assert score.eval_input_id == ok.id
    assert score.scores == {"accuracy": 1.0}
    (trace,) = [
        run
        for run in task.runs(readonly=True, include_eval_generated=True)
        if run.eval_source is not None
    ]
    assert trace.openenv_episode is not None
    assert trace.openenv_episode.reset.openenv_server_id == openenv_server.id
    # The item's reset kwargs reached the environment.
    assert trace.openenv_episode.final_state["fixture_id"] == "a"
    assert trace.openenv_episode.final_state["notes"] == ["hi"]

    (error,) = ctx.errors
    message, extra = error
    assert "reset refused" in message
    assert extra["dataset_id"] == refused.id
    assert extra["item_source"] == "eval_input"
    assert extra["run_config_id"] == openenv_run_config.id


# -- drive-only (judge=False) ------------------------------------------------


def _openenv_params(
    openenv_eval_config, openenv_run_config, **overrides
) -> EvalJobParams:
    return EvalJobParams(
        **{
            **_input_backed_params().model_dump(),
            "eval_config_id": openenv_eval_config.id,
            "run_config_id": openenv_run_config.id,
            **overrides,
        }
    )


def _eval_traces(task) -> list[TaskRun]:
    return [
        run
        for run in task.runs(readonly=True, include_eval_generated=True)
        if run.eval_source is not None
    ]


@pytest.mark.parametrize("legacy", [True, False])
async def test_drive_only_job_drives_in_the_openenv_and_names_its_task_runs(
    resolve_project,
    task,
    openenv_server,
    openenv_run_config,
    openenv_eval_config,
    shared_openenv_sessions,
    input_backed_eval,
    legacy,
):
    # End to end on the job path: each item runs in a fresh episode, its trace is
    # saved with the episode, no judge runs and no score is stored, and the result
    # names the task run of each drive so the caller can read its usage.
    items = [
        _make_eval_input(
            task,
            "inputs",
            openenv_reset=OpenEnvReset(
                openenv_server_id=openenv_server.id,
                reset_kwargs={"fixture_id": fixture},
            ),
        )
        for fixture in ("a", "b")
    ]
    generator = _OpenEnvToolGenerator(
        task, build_openenv_tool_id(openenv_server.id, "append_note")
    )
    ctx = _RecordingCtx()

    config = (
        EvalConfig.from_id_and_parent_path("eval_config_v2", input_backed_eval.path)
        if legacy
        else openenv_eval_config
    )
    assert config is not None
    with patch.object(TaskRunGenerator, "run_task", new=generator):
        result = await EvalJobWorker().run(
            _openenv_params(config, openenv_run_config, judge=False),
            ctx,
        )

    assert config.runs(readonly=True) == []
    traces = {str(run.id): run for run in _eval_traces(task)}
    assert len(traces) == 2
    assert result.total == 2 and result.success == 2 and result.error == 0
    assert result.driven_runs is not None
    assert sorted(run.item_id for run in result.driven_runs) == sorted(
        str(item.id) for item in items
    )
    for driven in result.driven_runs:
        assert driven.item_source == "eval_input"
        trace = traces[driven.task_run_id]
        assert trace.eval_source is not None
        assert trace.eval_source.source_id == driven.item_id
        assert trace.openenv_episode is not None
        assert trace.openenv_episode.final_state["notes"] == ["hi"]
    assert ctx.progress[-1] == (2, 0, 2)


async def test_drive_only_job_drives_scored_items_again(
    resolve_project,
    task,
    openenv_server,
    openenv_run_config,
    openenv_eval_config,
    shared_openenv_sessions,
):
    # A drive-only job measures its own drives: an item that a judged job scored is
    # driven again, and a later judged job finds nothing left to drive or score.
    item = _make_eval_input(
        task,
        "inputs",
        openenv_reset=OpenEnvReset(
            openenv_server_id=openenv_server.id, reset_kwargs={"fixture_id": "a"}
        ),
    )
    generator = _OpenEnvToolGenerator(
        task, build_openenv_tool_id(openenv_server.id, "append_note")
    )
    worker = EvalJobWorker()

    with patch.object(TaskRunGenerator, "run_task", new=generator):
        judged = await worker.run(
            _openenv_params(openenv_eval_config, openenv_run_config),
            _RecordingCtx(),
        )
        assert judged == EvalJobResult(total=1, success=1, error=0)
        driven = await worker.run(
            _openenv_params(openenv_eval_config, openenv_run_config, judge=False),
            _RecordingCtx(),
        )

    assert driven.driven_runs is not None
    [run] = driven.driven_runs
    assert run == DrivenTaskRun(
        item_source="eval_input", item_id=str(item.id), task_run_id=run.task_run_id
    )
    assert len(_eval_traces(task)) == 2
    assert len(openenv_eval_config.runs(readonly=True)) == 1


async def test_drive_only_job_has_no_derived_state(
    resolve_project, task, run_config, input_backed_eval
):
    # Its progress is what the job reports: a score on disk says nothing about it.
    _make_eval_input(task, "inputs")
    assert (
        await EvalJobWorker().compute_state(_input_backed_params(judge=False)) is None
    )


def test_drive_only_job_is_not_deduplicated_or_pausable():
    worker = EvalJobWorker()
    assert worker.dedupe_key(_params(judge=False)) is None
    assert worker.pausable(_params(judge=False)) is False
    assert worker.dedupe_key(_params()) is not None
    assert worker.pausable(_params()) is True


async def test_drive_only_jobs_through_the_registry_are_separate_and_unpausable(
    resolve_project, task, eval, run_config, data_source
):
    EvalConfig(
        id="eval_config_v2",
        name="Exact Match",
        config_type=EvalConfigType.v2,
        properties=ExactMatchProperties(expected_value="x"),
        parent=eval,
    ).save_to_file()
    params = _params(eval_config_id="eval_config_v2", judge=False)
    gate = asyncio.Event()

    async def gated_run(
        self, concurrency=None, observers=None, max_retries=0, retry_delay=1.0
    ) -> AsyncIterator[Progress]:
        await gate.wait()
        yield Progress(complete=0, total=0, errors=0)

    registry = JobRegistry()
    registry.register_type(EvalJobWorker)
    with patch("kiln_ai.adapters.eval.eval_runner.EvalRunner.run", new=gated_run):
        first = await registry.create("eval", params)
        second = await registry.create("eval", params)
        assert first.id != second.id
        assert first.supports_pause is False
        with pytest.raises(Exception, match="does not support pause"):
            await registry.pause(first.id)
        gate.set()
        await registry.wait(first.id, timeout=10)
        await registry.wait(second.id, timeout=10)

    final = registry._jobs[first.id]
    assert final.status == BackgroundJobStatus.SUCCEEDED
    assert final.result == {"total": 0, "success": 0, "error": 0, "driven_runs": []}

import asyncio
import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import litellm
import pytest
from litellm.types.utils import ModelResponse
from litellm.types.utils import Usage as LiteLlmUsage

from kiln_ai import datamodel
from kiln_ai.adapters.adapter_registry import adapter_for_task
from kiln_ai.adapters.errors import KilnRunError
from kiln_ai.adapters.litellm_utils.tool_calls import MISSING_TOOL_NAME_ERROR
from kiln_ai.adapters.ml_model_list import (
    KilnModelProvider,
    ModelName,
    built_in_models,
    get_model_by_name,
)
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig
from kiln_ai.adapters.model_adapters.litellm_adapter import (
    LiteLlmAdapter,
    ModelTurnResult,
)
from kiln_ai.adapters.model_adapters.litellm_config import LiteLlmConfig
from kiln_ai.adapters.model_adapters.test_adapter_stream import (
    _make_model_response,
    _make_raw_tool_call,
)
from kiln_ai.adapters.model_adapters.test_paid_utils import (
    OPENAI_RESPONSES_TOOL_MODELS,
    skip_if_missing_provider_keys,
)
from kiln_ai.adapters.retry_classification import unwrap_kiln_run_error
from kiln_ai.adapters.test_prompt_adaptors import get_all_models_and_providers
from kiln_ai.datamodel import PromptId
from kiln_ai.datamodel.datamodel_enums import ModelProviderName, StructuredOutputMode
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties, ToolsRunConfig
from kiln_ai.datamodel.task_output import TASK_OUTPUT_SCHEMA_ERROR_PREFIX
from kiln_ai.datamodel.tool_id import KilnBuiltInToolId, ToolId
from kiln_ai.openenv.session_manager import (
    OpenEnvError,
    OpenEnvRejectedError,
    OpenEnvTransientError,
)
from kiln_ai.tools.base_tool import (
    ToolCallContext,
    ToolCallError,
    ToolCallResult,
    UnmanagedKilnTool,
)
from kiln_ai.tools.built_in_tools.math_tools import (
    AddTool,
    DivideTool,
    MultiplyTool,
    SubtractTool,
)
from kiln_ai.tools.kiln_task_tool import KilnTaskToolResult
from kiln_ai.utils.open_ai_types import ChatCompletionMessageParam


def build_test_task(tmp_path: Path):
    project = datamodel.Project(name="test", path=tmp_path / "test.kiln")
    project.save_to_file()
    assert project.name == "test"

    r1 = datamodel.TaskRequirement(
        name="BEDMAS",
        instruction="You follow order of mathematical operation (BEDMAS)",
    )
    r2 = datamodel.TaskRequirement(
        name="only basic math",
        instruction="If the problem has anything other than addition, subtraction, multiplication, division, and brackets, you will not answer it. Reply instead with 'I'm just a basic calculator, I don't know how to do that'.",
    )
    r3 = datamodel.TaskRequirement(
        name="use tools for math",
        instruction="Always use the tools provided for math tasks",
    )
    r4 = datamodel.TaskRequirement(
        name="Answer format",
        instruction="The answer can contain any content about your reasoning, but at the end it should include the final answer in numerals in square brackets. For example if the answer is one hundred, the end of your response should be [100].",
    )
    task = datamodel.Task(
        parent=project,
        name="test task",
        instruction="You are an assistant which performs math tasks provided in plain text using functions/tools.\n\nYou must use function calling (tools) for math tasks or you will be penalized. For example if requested to answer 2+2, you must call the 'add' function with a=2 and b=2 or the answer will be rejected.",
        requirements=[r1, r2, r3, r4],
    )
    task.save_to_file()
    assert task.name == "test task"
    assert len(task.requirements) == 4
    return task


async def run_simple_task_with_tools(
    task: datamodel.Task,
    model_name: str,
    provider: str,
    simplified: bool = False,
    prompt_id: PromptId | None = None,
    thinking_level: str | None = None,
) -> datamodel.TaskRun:
    # An explicit thinking_level=None counts as set, and the adapter then sends no
    # level instead of the provider's default.
    level_override: dict[str, Any] = (
        {"thinking_level": thinking_level} if thinking_level is not None else {}
    )
    adapter = adapter_for_task(
        task,
        KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name=model_name,
            model_provider_name=ModelProviderName(provider),
            prompt_id=prompt_id or "simple_prompt_builder",
            **level_override,
        ),
    )

    # Create tools with MultiplyTool wrapped in a spy
    multiply_tool = MultiplyTool()
    multiply_spy = Mock(wraps=multiply_tool)
    add_tool = AddTool()
    add_spy = Mock(wraps=add_tool)
    mock_math_tools = [add_spy, SubtractTool(), multiply_spy, DivideTool()]

    with patch.object(adapter, "available_tools", return_value=mock_math_tools):
        if simplified:
            run = await adapter.invoke("what is 2+2")

            # Verify that AddTool.run was called with correct parameters
            add_spy.run.assert_called()
            add_call_args = add_spy.run.call_args
            assert add_call_args.args[0].allow_saving  # First arg is ToolCallContext
            add_kwargs = add_call_args.kwargs
            assert add_kwargs.get("a") == 2
            assert add_kwargs.get("b") == 2

            assert "4" in run.output.output

            trace = run.trace
            assert trace is not None
            assert len(trace) == 5
            assert trace[0]["role"] == "system"
            assert trace[1]["role"] == "user"
            assert trace[2]["role"] == "assistant"
            assert trace[3]["role"] == "tool"
            assert trace[3]["content"] in ["4", "4.0"]
            assert trace[3]["tool_call_id"] is not None
            assert trace[4]["role"] == "assistant"
            assert "[4]" in trace[4]["content"]  # type: ignore

            # Deep dive on tool_calls, which we build ourselves
            tool_calls = trace[2].get("tool_calls", None)
            assert tool_calls is not None
            assert len(tool_calls) == 1
            assert tool_calls[0]["id"]  # not None or empty
            assert tool_calls[0]["function"]["name"] == "add"
            json_args = json.loads(tool_calls[0]["function"]["arguments"])
            assert json_args["a"] == 2
            assert json_args["b"] == 2
        else:
            run = await adapter.invoke(
                "You should answer the following question: four plus six times 10"
            )

            # Verify that MultiplyTool.run was called with correct parameters
            multiply_spy.run.assert_called()
            multiply_call_args = multiply_spy.run.call_args
            assert multiply_call_args.args[
                0
            ].allow_saving  # First arg is ToolCallContext
            multiply_kwargs = multiply_call_args.kwargs
            # Check that multiply was called with a=6, b=10 (or vice versa)
            assert (
                multiply_kwargs.get("a") == 6 and multiply_kwargs.get("b") == 10
            ) or (multiply_kwargs.get("a") == 10 and multiply_kwargs.get("b") == 6), (
                f"Expected multiply to be called with a=6, b=10 or a=10, b=6, but got {multiply_kwargs}"
            )

            # Verify that AddTool.run was called with correct parameters
            add_spy.run.assert_called()
            add_call_args = add_spy.run.call_args
            assert add_call_args.args[0].allow_saving  # First arg is ToolCallContext
            add_kwargs = add_call_args.kwargs
            # Check that add was called with a=60, b=4 (or vice versa)
            assert (add_kwargs.get("a") == 60 and add_kwargs.get("b") == 4) or (
                add_kwargs.get("a") == 4 and add_kwargs.get("b") == 60
            ), (
                f"Expected add to be called with a=60, b=4 or a=4, b=60, but got {add_kwargs}"
            )

            assert "64" in run.output.output
            assert (
                run.input
                == "You should answer the following question: four plus six times 10"
            )
            assert "64" in run.output.output

            trace = run.trace
            assert trace is not None
            assert len(trace) == 7
            assert trace[0]["role"] == "system"
            assert trace[1]["role"] == "user"
            assert trace[2]["role"] == "assistant"
            assert trace[3]["role"] == "tool"
            assert trace[3]["content"] == "60"
            assert trace[4]["role"] == "assistant"
            assert trace[5]["role"] == "tool"
            assert trace[5]["content"] == "64"
            assert trace[6]["role"] == "assistant"
            assert "[64]" in trace[6]["content"]  # type: ignore

        assert run.id is not None
        source_props = run.output.source.properties if run.output.source else {}
        assert source_props["adapter_name"] in [
            "kiln_langchain_adapter",
            "kiln_openai_compatible_adapter",
        ]
        assert source_props["model_name"] == model_name
        assert source_props["model_provider"] == provider
        if prompt_id is None:
            assert source_props["prompt_id"] == "simple_prompt_builder"
        else:
            assert source_props["prompt_id"] == prompt_id
        return run


@pytest.mark.paid
@pytest.mark.prerelease
async def test_tools_gpt_4_1_mini(tmp_path):
    task = build_test_task(tmp_path)
    await run_simple_task_with_tools(task, "gpt_4_1_mini", ModelProviderName.openai)


@pytest.mark.paid
async def test_tools_gpt_4_1_mini_simplified(tmp_path):
    task = build_test_task(tmp_path)
    await run_simple_task_with_tools(
        task, "gpt_4_1_mini", ModelProviderName.openai, simplified=True
    )


@pytest.mark.paid
async def test_tools_store_false_gpt_5_4_pro(tmp_path):
    # LiteLLM routes gpt-5.4-pro to /v1/responses, so each tool round replays the
    # previous round's encrypted reasoning, which OpenAI must accept under store: false.
    task = build_test_task(tmp_path)
    with patch("litellm.acompletion", wraps=litellm.acompletion) as acompletion_spy:
        await run_simple_task_with_tools(task, "gpt_5_4_pro", ModelProviderName.openai)

    store_values = [call.kwargs.get("store") for call in acompletion_spy.call_args_list]
    assert store_values == [False, False, False]


def openai_responses_tool_levels() -> list[object]:
    params: list[object] = []
    for model_name in OPENAI_RESPONSES_TOOL_MODELS:
        [provider] = [
            provider
            for provider in get_model_by_name(model_name).providers
            if provider.name == ModelProviderName.openai
        ]
        for level in (provider.available_thinking_levels or {}).values():
            params.append(
                pytest.param(model_name.value, level, id=f"{model_name.value}-{level}")
            )
    return params


@pytest.mark.paid
@pytest.mark.parametrize(
    ("model_name", "thinking_level"), openai_responses_tool_levels()
)
async def test_openai_tools_every_thinking_level_paid(
    tmp_path, model_name: str, thinking_level: str
):
    # LiteLLM keeps tool runs at `none` on Chat Completions and sends every other level
    # to Responses. The gpt_6_1_terra-none case checks OpenAI's docs, which say GPT-6.1
    # Terra needs Responses for any tool use.
    skip_if_missing_provider_keys(ModelProviderName.openai)
    task = build_test_task(tmp_path)
    await run_simple_task_with_tools(
        task,
        model_name,
        ModelProviderName.openai,
        simplified=True,
        thinking_level=thinking_level,
    )


NARRATION_PROMPT = (
    "Before you call any tool, write one short sentence saying what you are about to "
    "calculate. Then use the tools to compute 11 + 50 and 50 * 85, and use the add "
    "tool to add the two results."
)


@pytest.mark.paid
@pytest.mark.parametrize("model_name", OPENAI_RESPONSES_TOOL_MODELS)
async def test_openai_narration_then_tool_call_paid(tmp_path, model_name: ModelName):
    # LiteLLM before 1.103.5 split a Responses reply with text and tool calls into two
    # choices, and Kiln lost the tool calls. Medium sends these models to Responses.
    skip_if_missing_provider_keys(ModelProviderName.openai)
    task = build_test_task(tmp_path)
    adapter = adapter_for_task(
        task,
        KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name=model_name,
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            thinking_level="medium",
        ),
    )
    add_spy = Mock(wraps=AddTool())
    multiply_spy = Mock(wraps=MultiplyTool())
    tools = [add_spy, SubtractTool(), multiply_spy, DivideTool()]

    with patch.object(adapter, "available_tools", return_value=tools):
        run = await adapter.invoke(NARRATION_PROMPT)

    assert run.trace is not None
    narrated_tool_turns = [
        message
        for message in run.trace
        if message["role"] == "assistant"
        and message.get("content")
        and message.get("tool_calls")
    ]
    assert narrated_tool_turns, (
        f"{model_name} wrote no text in the same reply as its tool calls, "
        "so this run did not test that case"
    )
    multiply_spy.run.assert_called()
    add_spy.run.assert_called()
    assert "4311" in run.output.output.replace(",", "")


def check_supports_structured_output(model_name: str, provider_name: str):
    for model in built_in_models:
        if model.name != model_name:
            continue
        for provider in model.providers:
            if provider.name != provider_name:
                continue
            if not provider.supports_function_calling:
                pytest.skip(
                    f"Skipping {model.name} {provider.name} because it does not support function calling"
                )
            return
    raise RuntimeError(f"No model {model_name} {provider_name} found")


@pytest.mark.paid
@pytest.mark.ollama
@pytest.mark.parametrize("model_name,provider_name", get_all_models_and_providers())
async def test_tools_all_built_in_models(tmp_path, model_name, provider_name):
    check_supports_structured_output(model_name, provider_name)
    task = build_test_task(tmp_path)
    # For the test of all models run the simplified test, we're checking if it can handle any tool calls, not getting fancy with it
    await run_simple_task_with_tools(task, model_name, provider_name, simplified=True)


async def test_tools_simplied_mocked(tmp_path):
    task = build_test_task(tmp_path)

    # Usage should add up, not just return the last one.
    usage = LiteLlmUsage(
        prompt_tokens=10,
        completion_tokens=20,
        total_tokens=30,
        cost=0.5,
    )

    # Mock 2 responses using tool calls adding 2+2
    # First response: requests add tool call for 2+2
    # Second response: final answer: 4
    # this should trigger proper asserts in the run_simple_task_with_tools function

    # First response: requests add tool call
    mock_response_1 = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "tool_call_add",
                            "type": "function",
                            "function": {
                                "name": "add",
                                "arguments": '{"a": 2, "b": 2}',
                            },
                        }
                    ],
                }
            }
        ],
        usage=usage,
    )

    # Second response: final answer
    mock_response_2 = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": "The answer is [4]",
                    "tool_calls": None,
                    "reasoning_content": "I used a tool",
                }
            }
        ],
        usage=usage,
    )

    # Mock the Config.shared() method to return a mock config with required attributes
    mock_config = Mock()
    mock_config.open_ai_api_key = "mock_api_key"
    mock_config.open_ai_reasoning_summaries = False
    mock_config.user_id = "test_user"

    responses = [mock_response_1, mock_response_2]

    async def mock_acompletion_checking_response(self, **kwargs):
        response = responses.pop(0)
        return response, response.choices[0]

    with (
        patch.object(
            LiteLlmAdapter,
            "acompletion_checking_response",
            new=mock_acompletion_checking_response,
        ),
        patch("kiln_ai.utils.config.Config.shared", return_value=mock_config),
    ):
        task_run = await run_simple_task_with_tools(
            task, "gpt_4_1_mini", ModelProviderName.openai, simplified=True
        )
        assert task_run.usage is not None
        assert task_run.usage.input_tokens == 20
        assert task_run.usage.output_tokens == 40
        assert task_run.usage.total_tokens == 60
        assert task_run.usage.cost == 1.0

        # Check reasoning content in the trace
        trace = task_run.trace
        assert trace is not None
        assert len(trace) == 5
        assert trace[4].get("reasoning_content") == "I used a tool"


async def test_tools_mocked(tmp_path):
    task = build_test_task(tmp_path)

    # Usage should add up, not just return the last one.
    usage = LiteLlmUsage(
        prompt_tokens=10,
        completion_tokens=20,
        total_tokens=30,
        cost=0.5,
    )

    # Mock 3 responses using tool calls for BEDMAS operations matching the test math problem: (6*10)+4
    # First response: requests multiply tool call for 6*10
    # Second response: requests add tool call for 60+4
    # Third response: final answer: 64
    # this should trigger proper asserts in the run_simple_task_with_tools function

    # First response: requests multiply tool call
    mock_response_1 = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "tool_call_multiply",
                            "type": "function",
                            "function": {
                                "name": "multiply",
                                "arguments": '{"a": 6, "b": 10}',
                            },
                        }
                    ],
                }
            }
        ],
        usage=usage,
    )

    # Second response: requests add tool call
    mock_response_2 = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "tool_call_add",
                            "type": "function",
                            "function": {
                                "name": "add",
                                "arguments": '{"a": 60, "b": 4}',
                            },
                        }
                    ],
                }
            }
        ],
        usage=usage,
    )

    # Third response: final answer
    mock_response_3 = ModelResponse(
        model="gpt-4o-mini",
        choices=[{"message": {"content": "The answer is [64]", "tool_calls": None}}],
        usage=usage,
    )

    # Mock the Config.shared() method to return a mock config with required attributes
    mock_config = Mock()
    mock_config.open_ai_api_key = "mock_api_key"
    mock_config.open_ai_reasoning_summaries = False
    mock_config.user_id = "test_user"

    with (
        patch.object(
            LiteLlmAdapter,
            "acompletion_checking_response",
            new=AsyncMock(
                side_effect=[
                    (mock_response_1, mock_response_1.choices[0]),
                    (mock_response_2, mock_response_2.choices[0]),
                    (mock_response_3, mock_response_3.choices[0]),
                ]
            ),
        ),
        patch("kiln_ai.utils.config.Config.shared", return_value=mock_config),
    ):
        task_run = await run_simple_task_with_tools(
            task, "gpt_4_1_mini", ModelProviderName.openai
        )
        assert task_run.usage is not None
        assert task_run.usage.input_tokens == 30
        assert task_run.usage.output_tokens == 60
        assert task_run.usage.total_tokens == 90
        assert task_run.usage.cost == 1.5


async def test_run_model_turn_parallel_tools(tmp_path):
    """Test _run_model_turn with multiple parallel tool calls in a single response."""
    task = build_test_task(tmp_path)
    # Cast to LiteLlmAdapter to access _run_model_turn
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    # Mock multiple parallel tool calls
    mock_response = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": "I'll solve this step by step using the tools.",
                    "tool_calls": [
                        {
                            "id": "tool_call_multiply",
                            "type": "function",
                            "function": {
                                "name": "multiply",
                                "arguments": '{"a": 6, "b": 10}',
                            },
                        },
                        {
                            "id": "tool_call_add",
                            "type": "function",
                            "function": {
                                "name": "add",
                                "arguments": '{"a": 2, "b": 3}',
                            },
                        },
                    ],
                }
            }
        ],
    )

    # Mock final response after tool execution
    final_response = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {"message": {"content": "The results are 60 and 5", "tool_calls": None}}
        ],
    )

    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt_4_1_mini")

    prior_messages: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "Calculate 6*10 and 2+3"}
    ]

    # Create tools with spies
    multiply_tool = MultiplyTool()
    multiply_spy = Mock(wraps=multiply_tool)

    add_tool = AddTool()
    add_spy = Mock(wraps=add_tool)

    with patch.object(
        litellm_adapter, "cached_available_tools", return_value=[multiply_spy, add_spy]
    ):
        with patch(
            "litellm.acompletion",
            side_effect=[mock_response, final_response],
        ):
            with patch.object(
                litellm_adapter, "build_completion_kwargs", return_value={}
            ):
                with patch.object(
                    litellm_adapter,
                    "acompletion_checking_response",
                    side_effect=[
                        (mock_response, mock_response.choices[0]),
                        (final_response, final_response.choices[0]),
                    ],
                ):
                    result = await litellm_adapter._run_model_turn(
                        provider, prior_messages, None, False
                    )

    # Verify both tools were called in parallel
    # The context is passed as the first positional argument, not as a keyword argument
    multiply_spy.run.assert_called_once()
    multiply_call_args = multiply_spy.run.call_args
    assert multiply_call_args.args[0].allow_saving  # First arg is ToolCallContext
    assert multiply_call_args.kwargs == {"a": 6, "b": 10}

    add_spy.run.assert_called_once()
    add_call_args = add_spy.run.call_args
    assert add_call_args.args[0].allow_saving  # First arg is ToolCallContext
    assert add_call_args.kwargs == {"a": 2, "b": 3}

    # Verify the result structure
    assert isinstance(result, ModelTurnResult)
    assert result.assistant_message == "The results are 60 and 5"
    assert (
        len(result.all_messages) == 5
    )  # user + assistant + 2 tool results + final assistant


async def test_run_model_turn_sequential_tools(tmp_path):
    """Test _run_model_turn with sequential tool calls across multiple turns."""
    task = build_test_task(tmp_path)
    # Cast to LiteLlmAdapter to access _run_model_turn
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    # First response: requests multiply tool call
    mock_response_1 = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "tool_call_multiply",
                            "type": "function",
                            "function": {
                                "name": "multiply",
                                "arguments": '{"a": 6, "b": 10}',
                            },
                        }
                    ],
                }
            }
        ],
    )

    # Second response: requests add tool call using result from first
    mock_response_2 = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "tool_call_add",
                            "type": "function",
                            "function": {
                                "name": "add",
                                "arguments": '{"a": 60, "b": 4}',
                            },
                        }
                    ],
                }
            }
        ],
    )

    # Final response with answer
    mock_response_3 = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {"message": {"content": "The final answer is 64", "tool_calls": None}}
        ],
    )

    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt_4_1_mini")

    prior_messages: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "Calculate (6*10)+4"}
    ]

    # Create tools with spies
    multiply_tool = MultiplyTool()
    multiply_spy = Mock(wraps=multiply_tool)

    add_tool = AddTool()
    add_spy = Mock(wraps=add_tool)

    with patch.object(
        litellm_adapter, "cached_available_tools", return_value=[multiply_spy, add_spy]
    ):
        with patch(
            "litellm.acompletion",
            side_effect=[mock_response_1, mock_response_2, mock_response_3],
        ):
            with patch.object(
                litellm_adapter, "build_completion_kwargs", return_value={}
            ):
                with patch.object(
                    litellm_adapter,
                    "acompletion_checking_response",
                    side_effect=[
                        (mock_response_1, mock_response_1.choices[0]),
                        (mock_response_2, mock_response_2.choices[0]),
                        (mock_response_3, mock_response_3.choices[0]),
                    ],
                ):
                    result = await litellm_adapter._run_model_turn(
                        provider, prior_messages, None, False
                    )

    # Verify tools were called sequentially
    # The context is passed as the first positional argument, not as a keyword argument
    multiply_spy.run.assert_called_once()
    multiply_call_args = multiply_spy.run.call_args
    assert multiply_call_args.args[0].allow_saving  # First arg is ToolCallContext
    assert multiply_call_args.kwargs == {"a": 6, "b": 10}

    add_spy.run.assert_called_once()
    add_call_args = add_spy.run.call_args
    assert add_call_args.args[0].allow_saving  # First arg is ToolCallContext
    assert add_call_args.kwargs == {"a": 60, "b": 4}

    # Verify the result structure
    assert isinstance(result, ModelTurnResult)
    assert result.assistant_message == "The final answer is 64"
    # Messages: user + assistant1 + tool1 + assistant2 + tool2 + final assistant
    assert len(result.all_messages) == 6


async def test_run_model_turn_max_tool_calls_exceeded(tmp_path):
    """Test _run_model_turn raises error when MAX_TOOL_CALLS_PER_TURN is exceeded."""
    task = build_test_task(tmp_path)
    # Cast to LiteLlmAdapter to access _run_model_turn
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    # Mock response that always returns a tool call (creates infinite loop)
    mock_response = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "tool_call_add",
                            "type": "function",
                            "function": {
                                "name": "add",
                                "arguments": '{"a": 1, "b": 1}',
                            },
                        }
                    ],
                }
            }
        ],
    )

    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt_4_1_mini")

    prior_messages: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "Keep adding 1+1"}
    ]

    # Create tool with spy
    add_tool = AddTool()
    add_spy = Mock(wraps=add_tool)

    with patch.object(
        litellm_adapter, "cached_available_tools", return_value=[add_spy]
    ):
        with patch(
            "litellm.acompletion",
            return_value=mock_response,
        ):
            with patch.object(
                litellm_adapter, "build_completion_kwargs", return_value={}
            ):
                with patch.object(
                    litellm_adapter,
                    "acompletion_checking_response",
                    return_value=(mock_response, mock_response.choices[0]),
                ):
                    with pytest.raises(RuntimeError, match="Too many tool calls"):
                        await litellm_adapter._run_model_turn(
                            provider, prior_messages, None, False
                        )


async def test_run_model_turn_no_tool_calls(tmp_path):
    """Test _run_model_turn with a simple response that doesn't use tools."""
    task = build_test_task(tmp_path)
    # Cast to LiteLlmAdapter to access _run_model_turn
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    # Mock response without tool calls
    mock_response = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {"message": {"content": "This is a simple response", "tool_calls": None}}
        ],
    )

    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt_4_1_mini")

    prior_messages: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "Hello, how are you?"}
    ]

    with patch.object(litellm_adapter, "build_completion_kwargs", return_value={}):
        with patch.object(
            litellm_adapter,
            "acompletion_checking_response",
            return_value=(mock_response, mock_response.choices[0]),
        ):
            result = await litellm_adapter._run_model_turn(
                provider, prior_messages, None, False
            )

    # Verify the result structure
    assert isinstance(result, ModelTurnResult)
    assert result.assistant_message == "This is a simple response"
    assert len(result.all_messages) == 2  # user + assistant


# Unit tests for process_tool_calls method
class MockToolCall:
    """Mock class for ChatCompletionMessageToolCall"""

    def __init__(self, id: str, function_name: str, arguments: str):
        self.id = id
        self.function = Mock()
        self.function.name = function_name
        self.function.arguments = arguments
        self.type = "function"


class MockTool:
    """Mock tool class for testing"""

    def __init__(
        self,
        name: str,
        raise_on_run: BaseException | None = None,
        return_value: str = "test_result",
    ):
        self._name = name
        self._raise_on_run = raise_on_run
        self._return_value = return_value

    async def name(self) -> str:
        return self._name

    async def toolcall_definition(self) -> dict:
        return {
            "function": {
                "parameters": {
                    "type": "object",
                    "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                    "required": ["a", "b"],
                }
            }
        }

    async def run(
        self, context: ToolCallContext | None = None, **kwargs
    ) -> ToolCallResult:
        if self._raise_on_run:
            raise self._raise_on_run
        return ToolCallResult(output=self._return_value)

    async def id(self) -> ToolId:
        """Mock implementation of id for testing."""
        return f"mock_tool_{self._name}"


class MockNoArgumentsTool(MockTool):
    async def toolcall_definition(self) -> dict:
        return {"function": {"parameters": {"type": "object", "properties": {}}}}


class MockNoArgsTool(MockTool):
    """A tool whose parameters schema has no properties, like no-argument MCP tools."""

    async def toolcall_definition(self) -> dict:
        return {"function": {"parameters": {"type": "object"}}}


class MockExplicitArgsTool(MockTool):
    """A tool whose run takes named arguments instead of **kwargs."""

    async def run(
        self, context: ToolCallContext | None = None, *, a: float, b: float
    ) -> ToolCallResult:
        return ToolCallResult(output=str(a + b))


class MockVarArgsTool(MockTool):
    """A tool whose run takes *args and **kwargs, like an undecorated wrapper."""

    async def run(self, *args, **kwargs) -> ToolCallResult:
        return ToolCallResult(output=self._return_value)


class MockKilnTaskTool:
    """Mock tool class that returns KilnTaskToolResult for testing"""

    def __init__(
        self,
        name: str,
        raise_on_run: Exception | None = None,
        output: str = "kiln_task_output",
        kiln_task_tool_data: str = "project_id:::tool_id:::task_id:::run_id",
    ):
        self._name = name
        self._raise_on_run = raise_on_run
        self._output = output
        self._kiln_task_tool_data = kiln_task_tool_data

    async def name(self) -> str:
        return self._name

    async def toolcall_definition(self) -> dict:
        return {
            "function": {
                "parameters": {
                    "type": "object",
                    "properties": {"input": {"type": "string"}},
                    "required": ["input"],
                }
            }
        }

    async def run(
        self, context: ToolCallContext | None = None, **kwargs
    ) -> KilnTaskToolResult:
        if self._raise_on_run:
            raise self._raise_on_run
        return KilnTaskToolResult(
            output=self._output,
            kiln_task_tool_data=self._kiln_task_tool_data,
        )

    async def id(self) -> ToolId:
        """Mock implementation of id for testing."""
        return f"mock_kiln_task_tool_{self._name}"


async def test_process_tool_calls_none_input(tmp_path):
    """Test process_tool_calls with None input"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    assistant_output, tool_messages = await litellm_adapter.process_tool_calls(None)

    assert assistant_output is None
    assert tool_messages == []


async def test_process_tool_calls_empty_list(tmp_path):
    """Test process_tool_calls with empty tool calls list"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    assistant_output, tool_messages = await litellm_adapter.process_tool_calls([])

    assert assistant_output is None
    assert tool_messages == []


async def test_process_tool_calls_task_response_only(tmp_path):
    """Test process_tool_calls with only task_response tool call"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    tool_calls = [MockToolCall("call_1", "task_response", '{"answer": "42"}')]

    assistant_output, tool_messages = await litellm_adapter.process_tool_calls(
        tool_calls  # type: ignore
    )

    assert assistant_output == '{"answer": "42"}'
    assert tool_messages == []


async def test_process_tool_calls_multiple_task_response(tmp_path):
    """Test process_tool_calls with multiple task_response calls - should keep the last one"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    tool_calls = [
        MockToolCall("call_1", "task_response", '{"answer": "first"}'),
        MockToolCall("call_2", "task_response", '{"answer": "second"}'),
    ]

    assistant_output, tool_messages = await litellm_adapter.process_tool_calls(
        tool_calls  # type: ignore
    )

    # Should keep the last task_response
    assert assistant_output == '{"answer": "second"}'
    assert tool_messages == []


async def test_process_tool_calls_normal_tool_success(tmp_path):
    """Test process_tool_calls with successful normal tool call"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    mock_tool = MockTool("add", return_value="5")
    tool_calls = [MockToolCall("call_1", "add", '{"a": 2, "b": 3}')]

    with patch.object(
        litellm_adapter, "cached_available_tools", return_value=[mock_tool]
    ):
        assistant_output, tool_messages = await litellm_adapter.process_tool_calls(
            tool_calls  # type: ignore
        )

    assert assistant_output is None
    assert len(tool_messages) == 1
    assert tool_messages[0] == {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": "5",
        "kiln_task_tool_data": None,
        "is_error": None,
        "error_message": None,
    }


class _RunnableUnmanagedKilnToolForTest(UnmanagedKilnTool):
    async def run(
        self, context: ToolCallContext | None = None, **kwargs
    ) -> ToolCallResult:
        return ToolCallResult(output="from_unmanaged")


async def test_process_tool_calls_unmanaged_tool_success(tmp_path):
    """process_tool_calls resolves and runs tools from AdapterConfig.unmanaged_tools."""
    task = build_test_task(tmp_path)
    ext = _RunnableUnmanagedKilnToolForTest(
        tool_id="kiln_unmanaged::proc_test",
        name="unmanaged_do",
        description="test unmanaged",
        parameters_schema={
            "type": "object",
            "properties": {"x": {"type": "number"}},
            "required": ["x"],
        },
    )
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(
        config=config,
        kiln_task=task,
        base_adapter_config=AdapterConfig(unmanaged_tools=[ext]),
    )
    tool_calls = [MockToolCall("call_1", "unmanaged_do", '{"x": 1}')]

    with patch.object(litellm_adapter, "cached_available_tools", return_value=[]):
        assistant_output, tool_messages = await litellm_adapter.process_tool_calls(
            tool_calls  # type: ignore
        )

    assert assistant_output is None
    assert len(tool_messages) == 1
    assert tool_messages[0]["content"] == "from_unmanaged"
    assert tool_messages[0]["tool_call_id"] == "call_1"


async def test_process_tool_calls_multiple_normal_tools(tmp_path):
    """Test process_tool_calls with multiple normal tool calls"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    mock_tool_add = MockTool("add", return_value="5")
    mock_tool_multiply = MockTool("multiply", return_value="6")
    tool_calls = [
        MockToolCall("call_1", "add", '{"a": 2, "b": 3}'),
        MockToolCall("call_2", "multiply", '{"a": 2, "b": 3}'),
    ]

    with patch.object(
        litellm_adapter,
        "cached_available_tools",
        return_value=[mock_tool_add, mock_tool_multiply],
    ):
        assistant_output, tool_messages = await litellm_adapter.process_tool_calls(
            tool_calls  # type: ignore
        )

    assert assistant_output is None
    assert len(tool_messages) == 2
    assert tool_messages[0]["tool_call_id"] == "call_1"
    assert tool_messages[0]["content"] == "5"
    assert tool_messages[0].get("kiln_task_tool_data") is None
    assert tool_messages[1]["tool_call_id"] == "call_2"
    assert tool_messages[1]["content"] == "6"
    assert tool_messages[1].get("kiln_task_tool_data") is None


def _tool_error(tool_call_id: str, text: str) -> dict:
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": text,
        "is_error": True,
        "error_message": text,
    }


def _tool_success(tool_call_id: str, content: str) -> dict:
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": content,
        "kiln_task_tool_data": None,
        "is_error": None,
        "error_message": None,
    }


def _tool_call_response(
    *calls: tuple[str, str, str], content: str | None = None
) -> ModelResponse:
    return ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": content,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": name, "arguments": arguments},
                        }
                        for call_id, name, arguments in calls
                    ],
                }
            }
        ],
    )


@contextmanager
def _offline_tools_adapter(
    task: datamodel.Task,
    structured_output_mode: StructuredOutputMode,
    tools_config: ToolsRunConfig | None = None,
) -> Iterator[LiteLlmAdapter]:
    adapter = LiteLlmAdapter(
        config=LiteLlmConfig(
            run_config_properties=KilnAgentRunConfigProperties(
                structured_output_mode=structured_output_mode,
                model_name="gpt_4_1_mini",
                model_provider_name=ModelProviderName.openai,
                prompt_id="simple_prompt_builder",
                tools_config=tools_config,
            )
        ),
        kiln_task=task,
        base_adapter_config=AdapterConfig(allow_saving=False),
    )
    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt_4_1_mini")
    with patch.object(adapter, "model_provider", return_value=provider):
        yield adapter


@pytest.fixture
def tools_adapter(tmp_path):
    with _offline_tools_adapter(
        build_test_task(tmp_path), StructuredOutputMode.json_schema
    ) as adapter:
        yield adapter


@pytest.fixture
def structured_tools_adapter(tmp_path):
    task = build_test_task(tmp_path)
    task.output_json_schema = json.dumps(
        {
            "type": "object",
            "properties": {"answer": {"type": "number"}},
            "required": ["answer"],
        }
    )
    with _offline_tools_adapter(task, StructuredOutputMode.function_calling) as adapter:
        yield adapter


UNEXPECTED_ADD_FAILURE = (
    "Error: tool 'add' failed unexpectedly and couldn't complete this call."
)


@pytest.mark.parametrize(
    "tools, calls, expected_tool_messages",
    [
        pytest.param(
            [MockTool("add"), MockTool("multiply")],
            [("call_1", "power", '{"a": 2, "b": 2}')],
            [
                _tool_error(
                    "call_1",
                    "Error: no tool named 'power'. Available tools: add, multiply.",
                )
            ],
            id="unknown_tool",
        ),
        pytest.param(
            [MockTool("add")],
            [("call_1", "", '{"a": 2, "b": 2}')],
            [_tool_error("call_1", "Error: no tool named ''. Available tools: add.")],
            id="empty_tool_name",
        ),
        pytest.param(
            [MockTool("add")],
            [("call_1", "add", '{"a": 2,')],
            [
                _tool_error(
                    "call_1",
                    "Error: arguments for 'add' are not valid JSON: {\"a\": 2,. Call it again with a JSON object.",
                )
            ],
            id="invalid_json",
        ),
        pytest.param(
            [MockTool("add")],
            [("call_1", "add", '{"a": 2}')],
            [
                _tool_error(
                    "call_1",
                    "Error: arguments for 'add' don't match its schema: 'b' is a required property. Call it again with corrected arguments.",
                )
            ],
            id="schema_mismatch",
        ),
        pytest.param(
            [MockExplicitArgsTool("add")],
            [("call_1", "add", '{"a": 2, "b": 2, "c": 3}')],
            [
                _tool_error(
                    "call_1",
                    "Error: 'add' doesn't accept these arguments: got an unexpected keyword argument 'c'. Call it again with only the arguments in its schema.",
                )
            ],
            id="extra_argument",
        ),
        pytest.param(
            [MockTool("add")],
            [("call_1", "add", '{"a": 2, "b": 2, "context": "x"}')],
            [
                _tool_error(
                    "call_1",
                    "Error: 'add' doesn't accept these arguments: 'context' is a reserved argument name. Call it again with only the arguments in its schema.",
                )
            ],
            id="context_argument",
        ),
        pytest.param(
            [MockVarArgsTool("add")],
            [("call_1", "add", '{"a": 2, "b": 2, "context": "x"}')],
            [
                _tool_error(
                    "call_1",
                    "Error: 'add' doesn't accept these arguments: 'context' is a reserved argument name. Call it again with only the arguments in its schema.",
                )
            ],
            id="context_argument_with_var_args_run",
        ),
        pytest.param(
            [MockNoArgsTool("ping", return_value="pong")],
            [("call_1", "ping", "{}")],
            [_tool_success("call_1", "pong")],
            id="tool_without_parameters",
        ),
        pytest.param(
            [MockTool("add", raise_on_run=ToolCallError("b must be positive."))],
            [("call_1", "add", '{"a": 2, "b": -2}')],
            [_tool_error("call_1", "b must be positive.")],
            id="tool_call_error",
        ),
        pytest.param(
            [MockTool("add", raise_on_run=ToolCallError())],
            [("call_1", "add", '{"a": 2, "b": 2}')],
            [_tool_error("call_1", "Error: tool 'add' couldn't complete this call.")],
            id="tool_call_error_without_message",
        ),
        pytest.param(
            [MockTool("add", raise_on_run=OSError("disk /srv/secret is full"))],
            [("call_1", "add", '{"a": 2, "b": 2}')],
            [_tool_error("call_1", UNEXPECTED_ADD_FAILURE)],
            id="unexpected_exception",
        ),
        pytest.param(
            [
                MockTool(
                    "add",
                    raise_on_run=OpenEnvRejectedError(
                        "The environment rejected a 'step' message: bad"
                    ),
                )
            ],
            [("call_1", "add", '{"a": 2, "b": 2}')],
            [_tool_error("call_1", UNEXPECTED_ADD_FAILURE)],
            id="openenv_rejected_call_keeps_session",
        ),
        pytest.param(
            [
                MockTool("multiply", return_value="4"),
                MockTool("add", raise_on_run=RuntimeError("boom")),
            ],
            [
                ("call_1", "multiply", '{"a": 2, "b": 2}'),
                ("call_2", "add", '{"a": 2, "b": 2}'),
            ],
            [
                _tool_success("call_1", "4"),
                _tool_error("call_2", UNEXPECTED_ADD_FAILURE),
            ],
            id="one_good_one_failing",
        ),
    ],
)
async def test_failing_tool_call_returns_error_and_run_continues(
    tools_adapter, tools, calls, expected_tool_messages
):
    tool_call_response = _tool_call_response(*calls)
    final_response = ModelResponse(
        model="gpt-4o-mini",
        choices=[{"message": {"content": "The answer is [4]", "tool_calls": None}}],
    )

    with (
        patch.object(tools_adapter, "cached_available_tools", return_value=tools),
        patch.object(tools_adapter, "build_completion_kwargs", return_value={}),
        patch.object(
            tools_adapter,
            "acompletion_checking_response",
            side_effect=[
                (tool_call_response, tool_call_response.choices[0]),
                (final_response, final_response.choices[0]),
            ],
        ),
    ):
        run = await tools_adapter.invoke("what is 2+2")

    assert run.output.output == "The answer is [4]"
    assert run.trace is not None
    assert [m["role"] for m in run.trace] == ["system", "user", "assistant"] + [
        "tool"
    ] * len(expected_tool_messages) + ["assistant"]
    assert run.trace[3:-1] == expected_tool_messages


@pytest.mark.parametrize(
    "tools, arguments, expected_text",
    [
        pytest.param(
            [],
            '{"a": 2, "b": 3}',
            "Error: no tool named 'add'. Available tools: none.",
            id="no_tools_available",
        ),
        pytest.param(
            [MockTool("add")],
            "",
            "Error: arguments for 'add' are not valid JSON: . Call it again with a JSON object.",
            id="empty_arguments",
        ),
        pytest.param(
            [MockTool("add")],
            "x" * 600,
            f"Error: arguments for 'add' are not valid JSON: {'x' * 500}.... Call it again with a JSON object.",
            id="long_arguments_truncated",
        ),
        pytest.param(
            [MockTool("add")],
            "[2, 3]",
            "Error: arguments for 'add' don't match its schema: [2, 3] is not of type 'object'. Call it again with corrected arguments.",
            id="arguments_not_an_object",
        ),
        pytest.param(
            [MockTool("add")],
            '{"a": "two", "b": 2}',
            "Error: arguments for 'add' don't match its schema: 'two' is not of type 'number' (at $.a). Call it again with corrected arguments.",
            id="nested_mismatch_names_field",
        ),
        pytest.param(
            [MockTool("add")],
            json.dumps({"a": "x" * 600, "b": 2}),
            f"Error: arguments for 'add' don't match its schema: '{'x' * 499}... (at $.a). Call it again with corrected arguments.",
            id="long_mismatch_reason_truncated",
        ),
    ],
)
async def test_process_tool_calls_bad_arguments_return_error(
    tools_adapter, tools, arguments, expected_text
):
    tool_calls = [MockToolCall("call_1", "add", arguments)]

    with patch.object(tools_adapter, "cached_available_tools", return_value=tools):
        assistant_output, tool_messages = await tools_adapter.process_tool_calls(
            tool_calls  # type: ignore
        )

    assert assistant_output is None
    assert tool_messages == [_tool_error("call_1", expected_text)]


@pytest.mark.parametrize(
    "error, expect_stack_trace",
    [
        pytest.param(ToolCallError("b must be positive."), False, id="tool_call_error"),
        pytest.param(OSError("disk /srv/secret is full"), True, id="unexpected"),
    ],
)
async def test_process_tool_calls_logs_stack_trace_only_for_unexpected_errors(
    tools_adapter, caplog, error, expect_stack_trace
):
    tool_calls = [MockToolCall("call_1", "add", '{"a": 2, "b": 3}')]

    with (
        patch.object(
            tools_adapter,
            "cached_available_tools",
            return_value=[MockTool("add", raise_on_run=error)],
        ),
        caplog.at_level(logging.DEBUG),
    ):
        _, tool_messages = await tools_adapter.process_tool_calls(tool_calls)  # type: ignore

    logged_errors = [r for r in caplog.records if r.exc_info]
    if expect_stack_trace:
        assert len(logged_errors) == 1
        assert "'add'" in logged_errors[0].getMessage()
        assert logged_errors[0].exc_info[1] is error  # type: ignore[index]
        assert "secret" not in str(tool_messages[0]["content"])
    else:
        assert logged_errors == []


@pytest.mark.parametrize(
    "definition_mock_kwargs",
    [
        pytest.param(
            {"return_value": {"function": {"parameters": {"type": "array"}}}},
            id="schema_not_an_object",
        ),
        pytest.param(
            {
                "return_value": {
                    "function": {
                        "parameters": {
                            "type": "object",
                            "properties": {"a": {"type": "nope"}},
                        }
                    }
                }
            },
            id="invalid_schema",
        ),
        pytest.param(
            {"side_effect": ConnectionError("server down")},
            id="definition_unavailable",
        ),
    ],
)
async def test_process_tool_calls_broken_tool_schema_fails_run(
    tools_adapter, definition_mock_kwargs
):
    broken_tool = MockTool("add")
    broken_tool.toolcall_definition = AsyncMock(**definition_mock_kwargs)  # type: ignore[method-assign]
    tool_calls = [MockToolCall("call_1", "add", '{"a": 2, "b": 3}')]

    with patch.object(
        tools_adapter, "cached_available_tools", return_value=[broken_tool]
    ):
        with pytest.raises(
            RuntimeError,
            match="Couldn't validate arguments for tool 'add' against its parameters schema",
        ):
            await tools_adapter.process_tool_calls(tool_calls)  # type: ignore


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(
            OpenEnvTransientError("connection dropped"),
            id="openenv_session_dropped",
        ),
        pytest.param(
            OpenEnvError("The environment sent invalid JSON: <html>"),
            id="openenv_session_broken",
        ),
        pytest.param(
            litellm.RateLimitError(
                message="slow down", llm_provider="openai", model="gpt-4o"
            ),
            id="provider_rate_limit",
        ),
        pytest.param(
            KilnRunError(
                "The run failed.",
                partial_trace=None,
                original=litellm.Timeout(
                    message="timed out", llm_provider="openai", model="gpt-4o"
                ),
            ),
            id="sub_task_run_timed_out",
        ),
    ],
)
async def test_run_ending_tool_error_fails_run(tools_adapter, error):
    """A transient error the retry layers retry, or an environment error that ended the
    session, fails the run on the first call with that same error instead of
    going back to the model."""
    tool_call_response = _tool_call_response(("call_1", "add", '{"a": 2, "b": 2}'))

    with (
        patch.object(
            tools_adapter,
            "cached_available_tools",
            return_value=[MockTool("add", raise_on_run=error)],
        ),
        patch.object(tools_adapter, "build_completion_kwargs", return_value={}),
        patch.object(
            tools_adapter,
            "acompletion_checking_response",
            side_effect=[(tool_call_response, tool_call_response.choices[0])],
        ) as model_call,
    ):
        with pytest.raises(KilnRunError) as exc_info:
            await tools_adapter.invoke("what is 2+2")

    assert unwrap_kiln_run_error(exc_info.value) is unwrap_kiln_run_error(error)
    assert model_call.call_count == 1


@pytest.mark.parametrize(
    "tool, expected_tool_message",
    [
        pytest.param(
            MockTool("add"),
            _tool_error(
                "call_1",
                "Error: arguments for 'add' don't match its schema: 'a' is a required property. Call it again with corrected arguments.",
            ),
            id="tool_with_required_arguments",
        ),
        pytest.param(
            MockNoArgumentsTool("add"),
            _tool_success("call_1", "test_result"),
            id="tool_without_arguments",
        ),
    ],
)
@pytest.mark.parametrize(
    "arguments", [pytest.param(None, id="null"), pytest.param("", id="empty")]
)
async def test_null_or_empty_tool_arguments_become_empty_object_and_run_saves(
    tools_adapter, tool, expected_tool_message, arguments
):
    tool_call_response = _make_model_response(
        content=None, tool_calls=[_make_raw_tool_call("call_1", "add", arguments)]
    )
    final_response = _make_model_response(content="The answer is [4]")
    tools_adapter.base_adapter_config.allow_saving = True

    with (
        patch.object(tools_adapter, "cached_available_tools", return_value=[tool]),
        patch.object(
            tools_adapter, "build_completion_kwargs", return_value={}
        ) as build_completion_kwargs,
        patch.object(
            tools_adapter,
            "acompletion_checking_response",
            side_effect=[
                (tool_call_response, tool_call_response.choices[0]),
                (final_response, final_response.choices[0]),
            ],
        ),
    ):
        run = await tools_adapter.invoke("what is 2+2")

    second_call_messages = build_completion_kwargs.call_args_list[1].args[1]
    replayed_tool_call = second_call_messages[-2].tool_calls[0]
    assert replayed_tool_call.function.arguments == "{}"

    assert run.output.output == "The answer is [4]"
    assert run.trace is not None
    assert run.trace[2].get("tool_calls") == [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "add", "arguments": "{}"},
        }
    ]
    assert run.trace[3] == expected_tool_message
    assert run.path is not None
    assert datamodel.TaskRun.load_from_file(run.path).trace == run.trace


async def test_tool_call_without_name_fails_run_before_any_tool_runs(tools_adapter):
    tool_call_response = _make_model_response(
        content=None,
        tool_calls=[
            _make_raw_tool_call("call_1", "add", '{"a": 2, "b": 2}'),
            _make_raw_tool_call("call_2", None, '{"a": 2, "b": 2}'),
        ],
    )

    with (
        patch.object(
            tools_adapter, "cached_available_tools", return_value=[MockTool("add")]
        ),
        patch.object(tools_adapter, "build_completion_kwargs", return_value={}),
        patch.object(
            tools_adapter,
            "acompletion_checking_response",
            side_effect=[(tool_call_response, tool_call_response.choices[0])],
        ) as model_call,
        patch.object(
            tools_adapter, "process_tool_calls", wraps=tools_adapter.process_tool_calls
        ) as process_tool_calls,
    ):
        with pytest.raises(KilnRunError) as exc_info:
            await tools_adapter.invoke("what is 2+2")

    original = unwrap_kiln_run_error(exc_info.value)
    assert isinstance(original, ValueError)
    assert str(original) == MISSING_TOOL_NAME_ERROR
    assert model_call.call_count == 1
    process_tool_calls.assert_not_called()


@pytest.mark.parametrize("content", [None, "some text"])
@pytest.mark.parametrize(
    "arguments", [pytest.param(None, id="null"), pytest.param("", id="empty")]
)
async def test_task_response_with_null_or_empty_arguments_is_checked_against_output_schema(
    structured_tools_adapter, content, arguments
):
    tool_call_response = _make_model_response(
        content=content,
        tool_calls=[_make_raw_tool_call("call_1", "task_response", arguments)],
    )

    with (
        patch.object(
            structured_tools_adapter,
            "cached_available_tools",
            return_value=[MockTool("add")],
        ),
        patch.object(
            structured_tools_adapter, "build_completion_kwargs", return_value={}
        ),
        patch.object(
            structured_tools_adapter,
            "acompletion_checking_response",
            side_effect=[(tool_call_response, tool_call_response.choices[0])],
        ) as model_call,
    ):
        with pytest.raises(KilnRunError) as exc_info:
            await structured_tools_adapter.invoke("what is 2+2")

    original = unwrap_kiln_run_error(exc_info.value)
    assert isinstance(original, ValueError)
    assert str(original).startswith(TASK_OUTPUT_SCHEMA_ERROR_PREFIX)
    assert "'answer' is a required property" in str(original)
    assert model_call.call_count == 1


async def test_process_tool_calls_cancellation_propagates(tools_adapter):
    tool_calls = [MockToolCall("call_1", "add", '{"a": 2, "b": 3}')]
    cancelling_tool = MockTool("add", raise_on_run=asyncio.CancelledError())

    with patch.object(
        tools_adapter, "cached_available_tools", return_value=[cancelling_tool]
    ):
        with pytest.raises(asyncio.CancelledError):
            await tools_adapter.process_tool_calls(tool_calls)  # type: ignore


async def test_run_model_turn_always_failing_tool_hits_tool_call_limit(tools_adapter):
    failing_response = _tool_call_response(("call_1", "add", '{"a": 1, "b": 1}'))
    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt_4_1_mini")
    messages: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "Keep adding 1+1"}
    ]

    with (
        patch.object(
            tools_adapter,
            "cached_available_tools",
            return_value=[MockTool("add", raise_on_run=RuntimeError("broken"))],
        ),
        patch.object(tools_adapter, "build_completion_kwargs", return_value={}),
        patch.object(
            tools_adapter,
            "acompletion_checking_response",
            return_value=(failing_response, failing_response.choices[0]),
        ),
        patch(
            "kiln_ai.adapters.model_adapters.litellm_adapter.MAX_TOOL_CALLS_PER_TURN",
            3,
        ),
    ):
        with pytest.raises(RuntimeError, match="Too many tool calls"):
            await tools_adapter._run_model_turn(provider, messages, None, False)

    tool_messages = [m for m in messages if isinstance(m, dict) and m["role"] == "tool"]
    assert tool_messages == [
        _tool_error("call_1", UNEXPECTED_ADD_FAILURE) for _ in range(3)
    ]


async def test_process_tool_calls_complex_result(tmp_path):
    """Test process_tool_calls when tool returns complex object"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    complex_result = json.dumps(
        {"status": "success", "result": 42, "metadata": [1, 2, 3]}
    )
    mock_tool = MockTool("add", return_value=complex_result)
    tool_calls = [MockToolCall("call_1", "add", '{"a": 2, "b": 3}')]

    with patch.object(
        litellm_adapter, "cached_available_tools", return_value=[mock_tool]
    ):
        assistant_output, tool_messages = await litellm_adapter.process_tool_calls(
            tool_calls  # type: ignore
        )

    assert assistant_output is None
    assert len(tool_messages) == 1
    assert tool_messages[0]["content"] == complex_result
    assert tool_messages[0].get("kiln_task_tool_data") is None


async def test_process_tool_calls_task_response_with_normal_tools_error(tmp_path):
    """Test process_tool_calls raises error when mixing task_response with normal tools"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    class CountingTool(MockTool):
        runs = 0

        async def run(
            self, context: ToolCallContext | None = None, **kwargs
        ) -> ToolCallResult:
            self.runs += 1
            return await super().run(context, **kwargs)

    mock_tool = CountingTool("add", return_value="5")
    tool_calls = [
        MockToolCall("call_1", "task_response", '{"answer": "42"}'),
        MockToolCall("call_2", "add", '{"a": 2, "b": 3}'),
    ]

    with patch.object(
        litellm_adapter, "cached_available_tools", return_value=[mock_tool]
    ):
        with pytest.raises(
            RuntimeError,
            match="task_response tool call and other tool calls were both provided",
        ):
            await litellm_adapter.process_tool_calls(tool_calls)  # type: ignore
    # Its result would be discarded, and a paid sub-agent call would be lost.
    assert mock_tool.runs == 0


async def test_run_model_turn_return_on_tool_call_mixed_task_response_raises(
    tmp_path: Path,
):
    """return_on_tool_call must not short-circuit when task_response is mixed with other tools."""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(
        config=config,
        kiln_task=task,
        base_adapter_config=AdapterConfig(return_on_tool_call=True),
    )

    mock_response = ModelResponse(
        model="gpt-4o-mini",
        choices=[
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_tr",
                            "type": "function",
                            "function": {
                                "name": "task_response",
                                "arguments": '{"answer": "42"}',
                            },
                        },
                        {
                            "id": "call_add",
                            "type": "function",
                            "function": {
                                "name": "add",
                                "arguments": '{"a": 1, "b": 2}',
                            },
                        },
                    ],
                }
            }
        ],
    )

    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt_4_1_mini")
    prior_messages: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "hello"}
    ]

    with patch.object(
        litellm_adapter, "cached_available_tools", return_value=[AddTool()]
    ):
        with patch.object(litellm_adapter, "build_completion_kwargs", return_value={}):
            with patch.object(
                litellm_adapter,
                "acompletion_checking_response",
                return_value=(mock_response, mock_response.choices[0]),
            ):
                with pytest.raises(
                    RuntimeError,
                    match="task_response tool call and other tool calls were both provided",
                ):
                    await litellm_adapter._run_model_turn(
                        provider, prior_messages, None, False
                    )


async def test_process_tool_calls_kiln_task_tool_result(tmp_path):
    """Test process_tool_calls with KilnTaskToolResult - tests the new if statement branch"""
    task = build_test_task(tmp_path)
    config = LiteLlmConfig(
        run_config_properties=KilnAgentRunConfigProperties(
            structured_output_mode=StructuredOutputMode.json_schema,
            model_name="gpt_4_1_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
        )
    )
    litellm_adapter = LiteLlmAdapter(config=config, kiln_task=task)

    mock_kiln_task_tool = MockKilnTaskTool(
        "kiln_task_tool",
        output="Task completed successfully",
        kiln_task_tool_data="proj123:::tool456:::task789:::run101",
    )
    tool_calls = [MockToolCall("call_1", "kiln_task_tool", '{"input": "test input"}')]

    with patch.object(
        litellm_adapter, "cached_available_tools", return_value=[mock_kiln_task_tool]
    ):
        assistant_output, tool_messages = await litellm_adapter.process_tool_calls(
            tool_calls  # type: ignore
        )

    assert assistant_output is None
    assert len(tool_messages) == 1
    assert tool_messages[0]["role"] == "tool"
    assert tool_messages[0]["tool_call_id"] == "call_1"
    assert tool_messages[0]["content"] == "Task completed successfully"
    assert (
        tool_messages[0].get("kiln_task_tool_data")
        == "proj123:::tool456:::task789:::run101"
    )


SHOW_SUGGESTIONS_ID = "kiln_tool::code::101"
SUGGESTIONS_ARGUMENTS = '{"suggestions": ["Tell me more"]}'
REPLY = "Paris is the capital of France."


class ShowSuggestionsTool(UnmanagedKilnTool):
    """A display-only tool: the app shows the suggestions as buttons, and the
    model needs nothing from its result."""

    def __init__(self) -> None:
        super().__init__(
            tool_id=SHOW_SUGGESTIONS_ID,
            name="show_suggestions",
            description="Show follow-up questions to the user as buttons.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "suggestions": {"type": "array", "items": {"type": "string"}}
                },
                "required": ["suggestions"],
            },
        )

    async def run(
        self, context: ToolCallContext | None = None, **kwargs
    ) -> ToolCallResult:
        return ToolCallResult(output="shown")


def _text_response(text: str) -> ModelResponse:
    return ModelResponse(
        model="gpt-4o-mini",
        choices=[{"message": {"content": text, "tool_calls": None}}],
    )


def _completions(*responses: ModelResponse) -> list[tuple[ModelResponse, Any]]:
    return [(response, response.choices[0]) for response in responses]


@contextmanager
def _end_turn_adapter(
    tmp_path: Path, end_turn_tools: list[ToolId]
) -> Iterator[LiteLlmAdapter]:
    tools_config = ToolsRunConfig(
        tools=[SHOW_SUGGESTIONS_ID, KilnBuiltInToolId.ADD_NUMBERS],
        end_turn_tools=end_turn_tools,
    )
    with (
        _offline_tools_adapter(
            build_test_task(tmp_path), StructuredOutputMode.json_schema, tools_config
        ) as adapter,
        patch.object(
            adapter,
            "cached_available_tools",
            return_value=[ShowSuggestionsTool(), AddTool()],
        ),
        patch.object(adapter, "build_completion_kwargs", return_value={}),
    ):
        yield adapter


async def test_end_turn_tool_with_text_ends_the_turn_after_one_model_call(tmp_path):
    reply = _tool_call_response(
        ("call_1", "show_suggestions", SUGGESTIONS_ARGUMENTS), content=REPLY
    )
    with _end_turn_adapter(tmp_path, [SHOW_SUGGESTIONS_ID]) as adapter:
        with patch.object(
            adapter, "acompletion_checking_response", side_effect=_completions(reply)
        ) as completion:
            run = await adapter.invoke("What is the capital of France?")

    assert completion.call_count == 1
    assert run.output.output == REPLY
    assert run.trace is not None
    assert [m["role"] for m in run.trace] == ["system", "user", "assistant", "tool"]
    assert run.trace[-1]["content"] == "shown"
    assert not run.is_toolcall_pending


async def test_end_turn_tool_beside_another_tool_continues_the_loop(tmp_path):
    first = _tool_call_response(
        ("call_1", "show_suggestions", SUGGESTIONS_ARGUMENTS),
        ("call_2", "add", '{"a": 2, "b": 2}'),
        content="Let me add that.",
    )
    final = _text_response("2 + 2 is [4].")
    with _end_turn_adapter(tmp_path, [SHOW_SUGGESTIONS_ID]) as adapter:
        with patch.object(
            adapter,
            "acompletion_checking_response",
            side_effect=_completions(first, final),
        ) as completion:
            run = await adapter.invoke("What is 2+2?")

    assert completion.call_count == 2
    assert run.output.output == "2 + 2 is [4]."
    assert run.trace is not None
    assert run.trace[-1]["role"] == "assistant"


@pytest.mark.parametrize("content", [None, "", " \n "])
async def test_end_turn_tool_without_text_continues_the_loop(tmp_path, content):
    first = _tool_call_response(
        ("call_1", "show_suggestions", SUGGESTIONS_ARGUMENTS), content=content
    )
    with _end_turn_adapter(tmp_path, [SHOW_SUGGESTIONS_ID]) as adapter:
        with patch.object(
            adapter,
            "acompletion_checking_response",
            side_effect=_completions(first, _text_response(REPLY)),
        ) as completion:
            run = await adapter.invoke("What is the capital of France?")

    assert completion.call_count == 2
    assert run.output.output == REPLY


async def test_tool_not_in_end_turn_tools_continues_the_loop(tmp_path):
    first = _tool_call_response(
        ("call_1", "show_suggestions", SUGGESTIONS_ARGUMENTS), content=REPLY
    )
    with _end_turn_adapter(tmp_path, []) as adapter:
        with patch.object(
            adapter,
            "acompletion_checking_response",
            side_effect=_completions(first, _text_response("Anything else?")),
        ) as completion:
            run = await adapter.invoke("What is the capital of France?")

    assert completion.call_count == 2
    assert run.output.output == "Anything else?"


async def test_conversation_continues_after_a_turn_that_an_end_turn_tool_ended(
    tmp_path,
):
    first = _tool_call_response(
        ("call_1", "show_suggestions", SUGGESTIONS_ARGUMENTS), content=REPLY
    )
    second = _text_response("About two million people live in Paris.")
    with _end_turn_adapter(tmp_path, [SHOW_SUGGESTIONS_ID]) as adapter:
        with patch.object(
            adapter,
            "acompletion_checking_response",
            side_effect=_completions(first, second),
        ):
            run_1 = await adapter.invoke("What is the capital of France?")
            run_2 = await adapter.invoke(
                "How many people live there?", prior_trace=run_1.trace
            )
        sent_messages = adapter.build_completion_kwargs.call_args.args[1]

    assert [m["role"] for m in sent_messages] == [
        "system",
        "user",
        "assistant",
        "tool",
        "user",
    ]
    assert run_2.output.output == "About two million people live in Paris."
    assert run_2.trace is not None
    assert [m["role"] for m in run_2.trace] == [
        "system",
        "user",
        "assistant",
        "tool",
        "user",
        "assistant",
    ]


@pytest.mark.paid
async def test_end_turn_tool_skips_the_extra_model_call_paid(tmp_path):
    """Without `end_turn_tools`, Kiln calls the model again after show_suggestions,
    and that call has nothing to add. With it, the turn ends after one model call,
    and the next user turn continues after the tool result."""
    skip_if_missing_provider_keys(ModelProviderName.anthropic)
    project = datamodel.Project(name="test", path=tmp_path / "test.kiln")
    project.save_to_file()
    task = datamodel.Task(
        parent=project,
        name="geography helper",
        instruction=(
            "Answer the user's question in one or two sentences. Write your reply, "
            "then call show_suggestions in the same message with two short "
            "follow-up questions. After that, write nothing more."
        ),
    )
    task.save_to_file()

    def adapter_with(end_turn_tools: list[ToolId]) -> LiteLlmAdapter:
        adapter = adapter_for_task(
            task,
            KilnAgentRunConfigProperties(
                model_name=ModelName.claude_haiku_5_5,
                model_provider_name=ModelProviderName.anthropic,
                prompt_id="simple_prompt_builder",
                structured_output_mode=StructuredOutputMode.default,
                tools_config=ToolsRunConfig(
                    tools=[SHOW_SUGGESTIONS_ID], end_turn_tools=end_turn_tools
                ),
            ),
        )
        assert isinstance(adapter, LiteLlmAdapter)
        return adapter

    without = adapter_with([])
    with (
        patch.object(without, "available_tools", return_value=[ShowSuggestionsTool()]),
        patch.object(
            without,
            "acompletion_checking_response",
            wraps=without.acompletion_checking_response,
        ) as completion,
    ):
        try:
            run = await without.invoke("What is the capital of France?")
            outcome = f"output={run.output.output!r}"
        except Exception as error:
            outcome = f"error={unwrap_kiln_run_error(error)!r}"
    print(f"\nwithout end_turn_tools: {completion.call_count} model calls, {outcome}")
    assert completion.call_count >= 2

    with_option = adapter_with([SHOW_SUGGESTIONS_ID])
    with (
        patch.object(
            with_option, "available_tools", return_value=[ShowSuggestionsTool()]
        ),
        patch.object(
            with_option,
            "acompletion_checking_response",
            wraps=with_option.acompletion_checking_response,
        ) as completion,
    ):
        run = await with_option.invoke("What is the capital of France?")
        first_turn_calls = completion.call_count
        print(
            f"with end_turn_tools: {first_turn_calls} model call, "
            f"output={run.output.output!r}"
        )
        assert first_turn_calls == 1
        assert run.trace is not None
        assert run.trace[-1]["role"] == "tool"
        assert run.output.output == run.trace[-2]["content"]

        next_run = await with_option.invoke(
            "And the capital of Italy?", prior_trace=run.trace
        )
        print(
            f"next turn: {completion.call_count - first_turn_calls} model call(s), "
            f"output={next_run.output.output!r}"
        )
        assert "Rome" in next_run.output.output

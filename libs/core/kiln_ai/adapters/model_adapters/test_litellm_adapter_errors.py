"""Tests that LiteLlmAdapter preserves the partial trace when the underlying
LLM call fails. Exercises the interaction between the caller-owned `messages`
list (allocated in BaseAdapter) and the in-place mutation contract in
`LiteLlmAdapter._run()`.
"""

from __future__ import annotations

import json
from typing import Callable
from unittest.mock import AsyncMock, Mock, patch

import litellm
import pytest
from litellm.types.utils import Choices, ModelResponse
from litellm.types.utils import Message as LiteLLMMessage

from kiln_ai.adapters.errors import (
    KilnRunError,
    MaxOutputTokensReachedError,
    StructuredOutputParseError,
)
from kiln_ai.adapters.ml_model_list import ModelProviderName
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig
from kiln_ai.adapters.model_adapters.litellm_adapter import LiteLlmAdapter
from kiln_ai.adapters.model_adapters.litellm_config import LiteLlmConfig
from kiln_ai.adapters.model_adapters.test_adapter_stream import (
    FakeStreamingCompletion,
    _make_streaming_chunk,
)
from kiln_ai.adapters.retry_classification import (
    is_retryable_error,
    unwrap_kiln_run_error,
)
from kiln_ai.datamodel import Project, Task, TaskRun
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.utils.config import Config


@pytest.fixture
def simple_task(tmp_path):
    project_path = tmp_path / "p" / "project.kiln"
    project_path.parent.mkdir()
    project = Project(name="P", path=str(project_path))
    project.save_to_file()

    task = Task(
        name="T",
        instruction="Do a thing.",
        parent=project,
    )
    task.save_to_file()
    return task


@pytest.fixture
def config():
    return LiteLlmConfig(
        base_url=None,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt_4o_mini",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        ),
        default_headers=None,
        additional_body_options={"api_key": "test_key"},
    )


def _make_rate_limit_error():
    try:
        return litellm.RateLimitError(
            message="upstream rate limit",
            model="gpt-4o-mini",
            llm_provider="openai",
        )
    except TypeError:
        return litellm.RateLimitError("upstream rate limit")  # type: ignore[call-arg]


@pytest.mark.asyncio
async def test_litellm_adapter_wraps_error_with_partial_trace(simple_task, config):
    """When acompletion throws, the resulting KilnRunError carries the initial
    system + user messages built by the chat formatter."""
    adapter = LiteLlmAdapter(config=config, kiln_task=simple_task)

    mock_config_obj = Mock()
    mock_config_obj.open_ai_api_key = "mock_api_key"
    mock_config_obj.user_id = "test_user"
    mock_config_obj.autosave_runs = False

    rate_limit = _make_rate_limit_error()

    with (
        patch.object(
            LiteLlmAdapter,
            "acompletion_checking_response",
            new=AsyncMock(side_effect=rate_limit),
        ),
        patch("kiln_ai.utils.config.Config.shared", return_value=mock_config_obj),
    ):
        with pytest.raises(KilnRunError) as ei:
            await adapter.invoke("hello world")

    err = ei.value
    assert err.error_type == "RateLimitError"
    assert str(err) == "Rate limit exceeded. Wait a moment and try again."
    assert err.original is rate_limit

    # The chat formatter produces at least a system message + the user input;
    # verify both survived the exception boundary.
    assert err.partial_trace is not None
    assert len(err.partial_trace) >= 2
    roles = [m["role"] for m in err.partial_trace]
    assert "system" in roles
    assert "user" in roles
    # And the user message contains our input.
    user_messages = [m for m in err.partial_trace if m["role"] == "user"]
    assert any("hello world" in json.dumps(m.get("content")) for m in user_messages)


@pytest.mark.asyncio
async def test_litellm_adapter_passes_through_kiln_run_error(simple_task, config):
    """If _run raises an already-wrapped KilnRunError, it's not re-wrapped."""
    adapter = LiteLlmAdapter(config=config, kiln_task=simple_task)

    inner = RuntimeError("inner")
    pre_wrapped = KilnRunError(
        message="pre-wrapped",
        partial_trace=[{"role": "user", "content": "u"}],
        original=inner,
    )

    mock_config_obj = Mock()
    mock_config_obj.open_ai_api_key = "mock_api_key"
    mock_config_obj.user_id = "test_user"
    mock_config_obj.autosave_runs = False

    async def raise_pre_wrapped(self, input, messages, prior_trace=None):
        raise pre_wrapped

    with (
        patch.object(LiteLlmAdapter, "_run", new=raise_pre_wrapped),
        patch("kiln_ai.utils.config.Config.shared", return_value=mock_config_obj),
    ):
        with pytest.raises(KilnRunError) as ei:
            await adapter.invoke("hello")

    assert ei.value is pre_wrapped


CUT_OFF_JSON = '{"result": 21, "sente'


@pytest.fixture
def structured_task(tmp_path):
    project_path = tmp_path / "p" / "project.kiln"
    project_path.parent.mkdir()
    project = Project(name="P", path=str(project_path))
    project.save_to_file()
    task = Task(
        name="T",
        instruction="Do a thing.",
        parent=project,
        output_json_schema=json.dumps(
            {
                "type": "object",
                "properties": {"result": {"type": "integer"}},
                "required": ["result"],
            }
        ),
    )
    task.save_to_file()
    return task


@pytest.fixture(params=[False, True], ids=["invoke", "stream"])
def streaming(request) -> bool:
    return request.param


@pytest.fixture
def limited_adapter() -> Callable[[Task, int | None], LiteLlmAdapter]:
    Config.shared().open_ai_api_key = "sk-test-openai-key"

    def make(task: Task, max_output_tokens: int | None) -> LiteLlmAdapter:
        return LiteLlmAdapter(
            config=LiteLlmConfig(
                run_config_properties=KilnAgentRunConfigProperties(
                    model_name="gpt_4o_mini",
                    model_provider_name=ModelProviderName.openai,
                    prompt_id="simple_prompt_builder",
                    structured_output_mode="json_schema",
                    max_output_tokens=max_output_tokens,
                ),
            ),
            kiln_task=task,
            base_adapter_config=AdapterConfig(allow_saving=False),
        )

    return make


def _reply(content: str | None, finish_reason: str) -> ModelResponse:
    choice = Choices(
        index=0,
        message=LiteLLMMessage(content=content, role="assistant"),
        finish_reason=finish_reason,
    )
    return ModelResponse(id="test-response", choices=[choice])


async def _run_with_reply(
    adapter: LiteLlmAdapter, reply: ModelResponse, streaming: bool
) -> TaskRun:
    if streaming:
        fake_stream = FakeStreamingCompletion(
            reply, [_make_streaming_chunk(finish_reason=reply.choices[0].finish_reason)]
        )
        with patch(
            "kiln_ai.adapters.model_adapters.adapter_stream.StreamingCompletion",
            return_value=fake_stream,
        ):
            stream = adapter.invoke_openai_stream("hello world")
            async for _ in stream:
                pass
            return stream.task_run
    with patch.object(
        LiteLlmAdapter,
        "acompletion_checking_response",
        new=AsyncMock(return_value=(reply, reply.choices[0])),
    ):
        return await adapter.invoke("hello world")


@pytest.mark.parametrize(
    "task_fixture,content",
    [("simple_task", None), ("structured_task", CUT_OFF_JSON)],
    ids=["empty_reply", "cut_off_structured_reply"],
)
async def test_unusable_reply_at_max_output_tokens_names_the_limit_and_is_not_retried(
    request, streaming, limited_adapter, task_fixture, content
):
    adapter = limited_adapter(request.getfixturevalue(task_fixture), 50)

    with pytest.raises(Exception) as exc_info:
        await _run_with_reply(adapter, _reply(content, "length"), streaming)

    assert isinstance(
        unwrap_kiln_run_error(exc_info.value), MaxOutputTokensReachedError
    )
    assert "max_output_tokens limit (50 tokens)" in str(exc_info.value)
    assert is_retryable_error(exc_info.value) is False


@pytest.mark.parametrize(
    "max_output_tokens,finish_reason",
    [(None, "length"), (50, "stop")],
    ids=["no_limit_set", "limit_set_but_not_reached"],
)
@pytest.mark.parametrize(
    "task_fixture,content,expected_error",
    [
        ("simple_task", None, ValueError),
        ("structured_task", CUT_OFF_JSON, StructuredOutputParseError),
    ],
    ids=["empty_reply", "unparseable_structured_reply"],
)
async def test_unusable_reply_not_cut_off_by_the_run_config_limit_stays_retryable(
    request,
    streaming,
    limited_adapter,
    max_output_tokens,
    finish_reason,
    task_fixture,
    content,
    expected_error,
):
    adapter = limited_adapter(request.getfixturevalue(task_fixture), max_output_tokens)

    with pytest.raises(Exception) as exc_info:
        await _run_with_reply(adapter, _reply(content, finish_reason), streaming)

    cause = unwrap_kiln_run_error(exc_info.value)
    assert type(cause) is expected_error
    assert is_retryable_error(exc_info.value) is True


async def test_plain_text_reply_cut_off_at_max_output_tokens_is_kept(
    simple_task, streaming, limited_adapter
):
    adapter = limited_adapter(simple_task, 50)

    run = await _run_with_reply(adapter, _reply("The answer is", "length"), streaming)

    assert run.output.output == "The answer is"

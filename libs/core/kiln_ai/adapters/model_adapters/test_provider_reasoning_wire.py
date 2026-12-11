"""Offline wire tests: signed reasoning in a saved trace reaches the provider when the
conversation continues from that trace.

Each test runs real LiteLLM through LiteLlmAdapter, with respx standing in for the
provider: the first reply calls a tool and carries a signature, Kiln saves the trace,
and a second adapter resumes from the saved trace with the tool result. The test
then reads the signature off the second request, so it catches LiteLLM upgrades that
change where a provider's signature is read from or written to.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from unittest.mock import patch

import httpx
import litellm
import pytest
import respx

from kiln_ai.adapters.adapter_registry import adapter_for_task
from kiln_ai.adapters.ml_model_list import ModelName, ModelProviderName
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig, BaseAdapter
from kiln_ai.adapters.model_adapters.litellm_adapter import (
    restore_provider_reasoning,
)
from kiln_ai.datamodel import Project, Task
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.tools.built_in_tools.math_tools import AddTool
from kiln_ai.utils.config import Config
from kiln_ai.utils.open_ai_types import (
    ChatCompletionMessageParam,
    sanitize_messages_for_provider,
    serialize_trace,
)

THINKING = "Add the two numbers."
ADD_ARGS = {"a": 2, "b": 2}
ADD_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "add",
        "parameters": {
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
        },
    },
}

ANTHROPIC_THINKING = [
    {"type": "thinking", "thinking": THINKING, "signature": "SIG_ANTHROPIC"},
    {"type": "redacted_thinking", "data": "REDACTED_ANTHROPIC"},
]
OPENROUTER_REASONING_DETAILS = [
    {
        "type": "reasoning.text",
        "text": THINKING,
        "signature": "SIG_OPENROUTER",
        "format": "anthropic-claude-v1",
        "index": 0,
    }
]


def anthropic_reply(content: list[dict[str, Any]], stop_reason: str) -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-4-5",
        "content": content,
        "stop_reason": stop_reason,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


def openrouter_reply(message: dict[str, Any], finish_reason: str) -> dict:
    return {
        "id": "gen-1",
        "object": "chat.completion",
        "created": 1759000000,
        "model": "anthropic/claude-haiku-4.5",
        "choices": [{"index": 0, "finish_reason": finish_reason, "message": message}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def gemini_reply(parts: list[dict[str, Any]]) -> dict:
    return {
        "candidates": [
            {"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}
        ],
        "usageMetadata": {
            "promptTokenCount": 10,
            "candidatesTokenCount": 5,
            "totalTokenCount": 15,
        },
    }


def anthropic_signatures(body: dict) -> list[str]:
    [assistant] = [m for m in body["messages"] if m["role"] == "assistant"]
    return [
        block.get("signature") or block.get("data")
        for block in assistant["content"]
        if block["type"] in ("thinking", "redacted_thinking")
    ]


def openrouter_signatures(body: dict) -> list[str]:
    [assistant] = [m for m in body["messages"] if m["role"] == "assistant"]
    return [detail["signature"] for detail in assistant.get("reasoning_details", [])]


def gemini_signatures(body: dict) -> list[str]:
    [model_turn] = [c for c in body["contents"] if c["role"] == "model"]
    return [
        part["thoughtSignature"]
        for part in model_turn["parts"]
        if "thoughtSignature" in part
    ]


@dataclass
class ProviderCase:
    model_name: ModelName
    provider: ModelProviderName
    api_key_setting: str
    url: str
    tool_call_reply: dict
    final_reply: dict
    signatures: Callable[[dict], list[str]]
    expected: list[str]


ANTHROPIC_CASE = ProviderCase(
    model_name=ModelName.claude_4_5_haiku,
    provider=ModelProviderName.anthropic,
    api_key_setting="anthropic_api_key",
    url="https://api.anthropic.com/v1/messages",
    tool_call_reply=anthropic_reply(
        [
            *ANTHROPIC_THINKING,
            {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "add",
                "input": ADD_ARGS,
            },
        ],
        "tool_use",
    ),
    final_reply=anthropic_reply(
        [{"type": "text", "text": "The answer is [4]"}], "end_turn"
    ),
    signatures=anthropic_signatures,
    expected=["SIG_ANTHROPIC", "REDACTED_ANTHROPIC"],
)

PROVIDER_CASES = [
    pytest.param(ANTHROPIC_CASE, id="anthropic"),
    pytest.param(
        ProviderCase(
            model_name=ModelName.claude_4_5_haiku,
            provider=ModelProviderName.openrouter,
            api_key_setting="open_router_api_key",
            url="https://openrouter.ai/api/v1/chat/completions",
            tool_call_reply=openrouter_reply(
                {
                    "role": "assistant",
                    "content": None,
                    "reasoning": THINKING,
                    "reasoning_details": OPENROUTER_REASONING_DETAILS,
                    "tool_calls": [
                        {
                            "id": "toolu_1",
                            "type": "function",
                            "function": {
                                "name": "add",
                                "arguments": json.dumps(ADD_ARGS),
                            },
                        }
                    ],
                },
                "tool_calls",
            ),
            final_reply=openrouter_reply(
                {"role": "assistant", "content": "The answer is [4]"}, "stop"
            ),
            signatures=openrouter_signatures,
            expected=["SIG_OPENROUTER"],
        ),
        id="openrouter",
    ),
    pytest.param(
        ProviderCase(
            model_name=ModelName.gemini_3_flash,
            provider=ModelProviderName.gemini_api,
            api_key_setting="gemini_api_key",
            url="https://generativelanguage.googleapis.com/",
            tool_call_reply=gemini_reply(
                [
                    {
                        "text": THINKING,
                        "thought": True,
                        "thoughtSignature": "SIG_THOUGHT",
                    },
                    {
                        "functionCall": {"name": "add", "args": ADD_ARGS},
                        "thoughtSignature": "SIG_CALL",
                    },
                ]
            ),
            final_reply=gemini_reply([{"text": "The answer is [4]"}]),
            signatures=gemini_signatures,
            # The function call's signature travels in the saved tool call id, which
            # LiteLLM encodes; the thought part's comes from the restored blocks.
            expected=["SIG_THOUGHT", "SIG_CALL"],
        ),
        id="gemini_api",
    ),
]


@pytest.fixture(autouse=True)
def use_httpx_transport(monkeypatch):
    # LiteLLM sends through aiohttp by default, which respx can't intercept.
    monkeypatch.setattr(litellm, "disable_aiohttp_transport", True)


@pytest.fixture
def plain_task(tmp_path):
    project = Project(name="Test Project", path=str(tmp_path / "project.kiln"))
    project.save_to_file()
    task = Task(name="Test Task", instruction="Use tools for math", parent=project)
    task.save_to_file()
    return task


def thinking_adapter(task: Task, case: ProviderCase) -> BaseAdapter:
    return adapter_for_task(
        task,
        KilnAgentRunConfigProperties(
            model_name=case.model_name,
            model_provider_name=case.provider,
            prompt_id="simple_prompt_builder",
            structured_output_mode="default",
            thinking_level="low",
        ),
        base_adapter_config=AdapterConfig(allow_saving=False, return_on_tool_call=True),
    )


async def save_tool_call_trace(
    task: Task, case: ProviderCase
) -> list[ChatCompletionMessageParam]:
    """Runs until the model calls the tool, then returns the trace as a TaskRun saves it."""
    adapter = thinking_adapter(task, case)
    with patch.object(adapter, "available_tools", return_value=[AddTool()]):
        _, run_output = await adapter.invoke_returning_run_output("what is 2+2")
    assert run_output.is_toolcall_pending
    assert run_output.trace is not None
    return json.loads(serialize_trace(run_output.trace))


async def resume_with_tool_result(
    task: Task, case: ProviderCase, saved_trace: list[ChatCompletionMessageParam]
) -> str:
    adapter = thinking_adapter(task, case)
    [tool_call] = saved_trace[-1].get("tool_calls") or []
    with patch.object(adapter, "available_tools", return_value=[AddTool()]):
        run = await adapter.invoke(
            {"tool_call_id": tool_call["id"], "content": "4"}, prior_trace=saved_trace
        )
    return run.output.output


def last_request_body(route: respx.Route) -> dict:
    return json.loads(route.calls[-1].request.content)


@respx.mock
@pytest.mark.parametrize("case", PROVIDER_CASES)
async def test_resumed_trace_sends_saved_signatures(plain_task, case):
    Config.shared().save_setting(case.api_key_setting, "test-key")
    route = respx.post(url__startswith=case.url).mock(
        side_effect=[
            httpx.Response(200, json=case.tool_call_reply),
            httpx.Response(200, json=case.final_reply),
        ]
    )

    saved_trace = await save_tool_call_trace(plain_task, case)
    output = await resume_with_tool_result(plain_task, case, saved_trace)

    assert output == "The answer is [4]"
    assert case.signatures(last_request_body(route)) == case.expected


@respx.mock
async def test_resumed_trace_from_another_model_sends_no_signature(plain_task):
    case = ANTHROPIC_CASE
    Config.shared().save_setting(case.api_key_setting, "test-key")
    route = respx.post(url__startswith=case.url).mock(
        side_effect=[
            httpx.Response(200, json=case.tool_call_reply),
            httpx.Response(200, json=case.final_reply),
        ]
    )
    saved_trace = await save_tool_call_trace(plain_task, case)
    reasoning = saved_trace[-1].get("provider_reasoning")
    assert reasoning is not None
    reasoning["model_id"] = "anthropic/another-model"

    await resume_with_tool_result(plain_task, case, saved_trace)

    body = last_request_body(route)
    assert anthropic_signatures(body) == []
    assert "provider_reasoning" not in json.dumps(body)


@respx.mock
async def test_bedrock_converse_request_carries_restored_signature():
    """Kiln lists no Bedrock reasoning models, so this checks the restored message
    against LiteLLM's Bedrock Converse transform directly."""
    model = "bedrock/converse/us.anthropic.claude-haiku-4-5-20251001-v1:0"
    route = respx.post(url__startswith="https://bedrock-runtime.").mock(
        return_value=httpx.Response(400, json={"message": "request recorded"})
    )
    messages = [
        {"role": "user", "content": "what is 2+2"},
        {
            "role": "assistant",
            "reasoning_content": THINKING,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "add", "arguments": json.dumps(ADD_ARGS)},
                }
            ],
            "provider_reasoning": {
                "model_id": model,
                "thinking_blocks": ANTHROPIC_THINKING[:1],
            },
        },
        {"role": "tool", "tool_call_id": "call_1", "content": "4"},
    ]

    with pytest.raises(litellm.BadRequestError):
        await litellm.acompletion(
            model=model,
            messages=sanitize_messages_for_provider(
                restore_provider_reasoning(messages, model)
            ),
            tools=[ADD_TOOL_SCHEMA],
            thinking={"type": "enabled", "budget_tokens": 1024},
            aws_access_key_id="test",
            aws_secret_access_key="test",
            aws_region_name="us-east-1",
            num_retries=0,
        )

    [assistant] = [
        m for m in last_request_body(route)["messages"] if m["role"] == "assistant"
    ]
    assert assistant["content"][0] == {
        "reasoningContent": {
            "reasoningText": {"text": THINKING, "signature": "SIG_ANTHROPIC"}
        }
    }

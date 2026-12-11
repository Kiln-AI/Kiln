import asyncio
import json
import random
import re
from unittest.mock import patch

import httpx
import litellm
import pytest
import respx

from kiln_ai.adapters.adapter_registry import adapter_for_task
from kiln_ai.adapters.ml_model_list import ModelProviderName
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig, BaseAdapter
from kiln_ai.adapters.model_adapters.litellm_adapter import (
    prompt_cache_injection_points,
)
from kiln_ai.adapters.model_adapters.test_paid_utils import (
    skip_if_missing_provider_keys,
)
from kiln_ai.datamodel import Project, Task, TaskRun
from kiln_ai.datamodel.datamodel_enums import StructuredOutputMode, TurnMode
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.tools.built_in_tools.math_tools import AddTool
from kiln_ai.utils.config import Config
from kiln_ai.utils.usage import MessageUsage

# Repeated to exceed minimum token thresholds for cache eligibility (e.g. 1024 tokens for Anthropic)
CACHE_SEED_SYSTEM_PROMPT = ("You are a helpful assistant. " * 1000).strip()


def build_caching_test_task(
    tmp_path, turn_mode: TurnMode = TurnMode.single_turn
) -> Task:
    project = Project(name="test", path=tmp_path / "test.kiln")
    project.save_to_file()
    task = Task(
        parent=project,
        name="caching test",
        instruction=CACHE_SEED_SYSTEM_PROMPT,
        turn_mode=turn_mode,
    )
    task.save_to_file()
    return task


@pytest.mark.paid
@pytest.mark.prerelease
@pytest.mark.parametrize(
    ("provider_name", "model_name"),
    [
        pytest.param(
            ModelProviderName.anthropic,
            "claude_opus_4_6",
            id="anthropic/claude_opus_4_6",
        ),
        pytest.param(
            ModelProviderName.anthropic,
            "claude_sonnet_4_6",
            id="anthropic/claude_sonnet_4_6",
        ),
        pytest.param(
            ModelProviderName.openai,
            "gpt_5_4_mini",
            id="openai/gpt_5_4_mini",
        ),
        pytest.param(
            ModelProviderName.openrouter,
            "gpt_5_4_mini",
            id="openrouter/gpt_5_4_mini",
        ),
        pytest.param(
            ModelProviderName.gemini_api,
            "gemini_3_flash",
            id="gemini_api/gemini_3_flash",
        ),
        pytest.param(
            ModelProviderName.fireworks_ai,
            "qwen_3p6_plus",
            id="fireworks_ai/qwen_3p6_plus",
        ),
        pytest.param(
            ModelProviderName.together_ai,
            "minimax_m2_7",
            id="together_ai/minimax_m2_7",
        ),
    ],
)
async def test_prompt_caching_cache_hit(
    tmp_path, test_output_dir, provider_name, model_name
):
    skip_if_missing_provider_keys(provider_name)

    task = build_caching_test_task(tmp_path, TurnMode.multiturn)

    adapter = adapter_for_task(
        task,
        KilnAgentRunConfigProperties(
            model_name=model_name,
            model_provider_name=provider_name,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_instructions,
            temperature=1,
        ),
        base_adapter_config=AdapterConfig(automatic_prompt_caching=True),
    )

    # First call seeds the cache
    run1 = await adapter.invoke("What is 2+2?")

    # sleep for 10 seconds (async)
    await asyncio.sleep(10)

    trace = run1.trace
    has_cached_tokens_at_least_once = False
    log_path = test_output_dir / "prompt_caching_cache_hit.log"
    for i in range(10):
        lines: list[str] = [f"Request #{i}...\n"]
        rand_num = random.randint(0, 100)
        run2 = await adapter.invoke(f"What is 3 + {rand_num}?", prior_trace=trace)
        trace = run2.trace
        if (
            run2.usage is not None
            and run2.usage.cached_tokens is not None
            and run2.usage.cached_tokens > 0
        ):
            has_cached_tokens_at_least_once = True
            lines.append(f"Cached tokens found for request #{i}\n")
            lines.append(
                f"Usage: {json.dumps(run2.usage.model_dump(mode='json'), indent=2)}\n"
            )
        else:
            lines.append(f"No cached tokens found for request #{i}\n")
        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.writelines(lines)
        await asyncio.sleep(10)

    assert has_cached_tokens_at_least_once


@pytest.mark.paid
@pytest.mark.prerelease
async def test_prompt_caching_cache_hit_on_openai_tool_run(tmp_path, test_output_dir):
    """A GPT-5.6+ run with tools and reasoning on goes to /v1/responses. With automatic
    prompt caching on, a later call that re-sends the same prefix reads OpenAI's cache.

    Before Kiln stopped marking OpenAI calls, every one of these calls reported zero
    cached tokens: LiteLLM sent explicit cache mode with no breakpoint.
    """
    skip_if_missing_provider_keys(ModelProviderName.openai)

    task = build_caching_test_task(tmp_path)
    adapter = adapter_for_task(
        task,
        KilnAgentRunConfigProperties(
            model_name="gpt_6_1_sol",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.default,
            thinking_level="low",
        ),
        base_adapter_config=AdapterConfig(automatic_prompt_caching=True),
    )

    cached_per_call: list[int | None] = []
    log_path = test_output_dir / "prompt_caching_openai_tool_run.log"
    trace = None
    with patch.object(adapter, "available_tools", return_value=[AddTool()]):
        for i in range(4):
            run = await adapter.invoke(
                f"What is 3 + {i}? Reply with the number only.", prior_trace=trace
            )
            trace = run.trace
            usage = run.usage
            cached_per_call.append(usage.cached_tokens if usage else None)
            with log_path.open("a", encoding="utf-8") as log_file:
                usage_json = usage.model_dump(mode="json") if usage else None
                log_file.write(f"Request #{i}: {json.dumps(usage_json)}\n")
            await asyncio.sleep(5)

    # The first call seeds the cache; every later call re-sends its prefix.
    assert any(cached for cached in cached_per_call[1:]), cached_per_call


@pytest.mark.paid
@pytest.mark.prerelease
async def test_prompt_caching_single_turn_cache_hit(tmp_path):
    """Runs of one task share only the system prompt; each run after the first reads it from cache."""
    skip_if_missing_provider_keys(ModelProviderName.anthropic)

    adapter = adapter_for_task(
        build_caching_test_task(tmp_path),
        KilnAgentRunConfigProperties(
            model_name="claude_sonnet_4_6",
            model_provider_name=ModelProviderName.anthropic,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_instructions,
        ),
        base_adapter_config=AdapterConfig(automatic_prompt_caching=True),
    )

    cold_run = await adapter.invoke("What is 2+2?")
    assert cold_run.usage is not None
    system_prompt_tokens = cold_run.usage.cache_write_tokens
    assert system_prompt_tokens

    for i in range(4):
        warm_run = await adapter.invoke(f"What is 3+{i}?")
        assert warm_run.usage is not None
        assert warm_run.usage.cached_tokens == system_prompt_tokens, i
        assert warm_run.usage.cache_write_tokens == 0, i


def assistant_call_usages(run: TaskRun) -> list[MessageUsage]:
    return [
        message["usage"]
        for message in run.trace or []
        if message.get("role") == "assistant" and message.get("usage") is not None
    ]


@pytest.mark.paid
@pytest.mark.prerelease
async def test_prompt_caching_chain_of_thought_cache_hit(tmp_path):
    """The final call of a chain-of-thought run reads all that the thinking call cached, and writes nothing."""
    skip_if_missing_provider_keys(ModelProviderName.anthropic)

    adapter = adapter_for_task(
        build_caching_test_task(tmp_path),
        KilnAgentRunConfigProperties(
            model_name="claude_sonnet_4_6",
            model_provider_name=ModelProviderName.anthropic,
            prompt_id="simple_chain_of_thought_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_instructions,
        ),
        base_adapter_config=AdapterConfig(automatic_prompt_caching=True),
    )

    for i in range(3):
        run = await adapter.invoke(f"What is 3+{i}? Think it through briefly.")
        thinking_call, final_call = assistant_call_usages(run)
        thinking_prompt_tokens = (thinking_call.cached_tokens or 0) + (
            thinking_call.cache_write_tokens or 0
        )
        assert thinking_prompt_tokens, i
        if i > 0:
            assert thinking_call.cached_tokens, i
        assert final_call.cached_tokens == thinking_prompt_tokens, i
        assert final_call.cache_write_tokens == 0, i


ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODEL_ID = "claude-sonnet-4-5-20250929"
GEMINI_GENERATE_URL = re.compile(
    r"https://generativelanguage\.googleapis\.com/.*:generateContent"
)
EPHEMERAL = {"type": "ephemeral"}
SYSTEM_MARK = {"location": "message", "index": 0}
LAST_MESSAGE_MARK = {"location": "message", "index": -1}

UNCACHED_INPUT_TOKENS = 12
SYSTEM_PROMPT_TOKENS = 2400
OUTPUT_TOKENS = 5


def anthropic_reply(cache_usage: dict[str, int]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": ANTHROPIC_MODEL_ID,
            "content": [{"type": "text", "text": "4"}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {
                "input_tokens": UNCACHED_INPUT_TOKENS,
                "output_tokens": OUTPUT_TOKENS,
                **cache_usage,
            },
        },
    )


CACHE_WRITE = {
    "cache_creation_input_tokens": SYSTEM_PROMPT_TOKENS,
    "cache_read_input_tokens": 0,
}
CACHE_READ = {
    "cache_creation_input_tokens": 0,
    "cache_read_input_tokens": SYSTEM_PROMPT_TOKENS,
}


def gemini_reply() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {"text": "Adding the numbers.", "thought": True},
                            {"text": "4"},
                        ],
                    },
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 10,
                "candidatesTokenCount": 1,
                "totalTokenCount": 11,
            },
        },
    )


def offline_adapter(
    task: Task,
    provider_name: ModelProviderName,
    model_name: str,
    automatic_prompt_caching: bool,
    prompt_id: str = "simple_prompt_builder",
) -> BaseAdapter:
    return adapter_for_task(
        task,
        KilnAgentRunConfigProperties(
            model_name=model_name,
            model_provider_name=provider_name,
            prompt_id=prompt_id,
            structured_output_mode=StructuredOutputMode.default,
        ),
        base_adapter_config=AdapterConfig(
            allow_saving=False, automatic_prompt_caching=automatic_prompt_caching
        ),
    )


def request_bodies(route: respx.Route) -> list[dict]:
    return [json.loads(call.request.content) for call in route.calls]


def marked_message_texts(anthropic_request: dict) -> list[str]:
    """The text of each message whose last content block carries a cache marker."""
    return [
        message["content"][-1]["text"]
        for message in anthropic_request["messages"]
        if isinstance(message["content"], list)
        and "cache_control" in message["content"][-1]
    ]


@pytest.fixture
def offline_providers(monkeypatch) -> None:
    """Model calls can only reach respx routes, with fake provider keys."""
    # LiteLLM sends through aiohttp by default, which respx can't intercept.
    monkeypatch.setattr(litellm, "disable_aiohttp_transport", True)
    Config.shared().anthropic_api_key = "sk-ant-test-key"
    Config.shared().gemini_api_key = "test-gemini-key"


@pytest.fixture
def offline_task(tmp_path, offline_providers) -> Task:
    return build_caching_test_task(tmp_path)


@pytest.fixture
def offline_multi_turn_task(tmp_path, offline_providers) -> Task:
    return build_caching_test_task(tmp_path, TurnMode.multiturn)


ONE_SHOT_MESSAGES = [
    {"role": "system", "content": "instructions"},
    {"role": "user", "content": "hi"},
]
SECOND_TURN_MESSAGES = [
    *ONE_SHOT_MESSAGES,
    {"role": "assistant", "content": "hello"},
    {"role": "user", "content": "and now?"},
]
TOOL_RESULT_MESSAGES = [
    *ONE_SHOT_MESSAGES,
    {"role": "assistant", "content": None, "tool_calls": []},
    {"role": "tool", "tool_call_id": "call_1", "content": "4"},
]
FIRST_USER_MESSAGE_MARK = {"location": "message", "index": 1}


@pytest.mark.parametrize(
    ("litellm_model_id", "messages", "expects_later_call", "expected_points"),
    [
        pytest.param(model_id, ONE_SHOT_MESSAGES, False, [SYSTEM_MARK], id=model_id)
        for model_id in (
            "anthropic/claude-sonnet-4-5-20250929",
            "openrouter/anthropic/claude-sonnet-4.5",
            "bedrock/us.anthropic.claude-sonnet-4-5-20250929-v1:0",
            "vertex_ai/claude-sonnet-4-5@20250929",
        )
    ]
    + [
        pytest.param(model_id, ONE_SHOT_MESSAGES, False, [], id=model_id)
        for model_id in (
            "openai/gpt-5-mini",
            "gemini/gemini-2.5-flash",
            "openrouter/google/gemini-2.5-flash",
            "fireworks_ai/accounts/fireworks/models/qwen3-235b-a22b",
        )
    ]
    + [
        pytest.param(
            "anthropic/claude-sonnet-4-5-20250929",
            ONE_SHOT_MESSAGES,
            True,
            [SYSTEM_MARK, LAST_MESSAGE_MARK],
            id="claude_later_call_expected",
        ),
        pytest.param(
            "anthropic/claude-sonnet-4-5-20250929",
            SECOND_TURN_MESSAGES,
            False,
            [SYSTEM_MARK, FIRST_USER_MESSAGE_MARK],
            id="claude_after_a_model_reply_reads_the_earlier_mark",
        ),
        pytest.param(
            "anthropic/claude-sonnet-4-5-20250929",
            SECOND_TURN_MESSAGES,
            True,
            [SYSTEM_MARK, FIRST_USER_MESSAGE_MARK, LAST_MESSAGE_MARK],
            id="claude_after_a_model_reply_with_later_call_expected",
        ),
        pytest.param(
            "anthropic/claude-sonnet-4-5-20250929",
            TOOL_RESULT_MESSAGES,
            True,
            [SYSTEM_MARK, FIRST_USER_MESSAGE_MARK, LAST_MESSAGE_MARK],
            id="claude_tool_loop",
        ),
        pytest.param(
            "anthropic/claude-sonnet-4-5-20250929",
            SECOND_TURN_MESSAGES[1:],
            False,
            [{"location": "message", "index": 0}],
            id="claude_without_system_prompt_after_a_model_reply",
        ),
        pytest.param(
            "anthropic/claude-sonnet-4-5-20250929",
            ONE_SHOT_MESSAGES[1:],
            False,
            [],
            id="claude_without_system_prompt",
        ),
        pytest.param(
            "gemini/gemini-2.5-flash",
            SECOND_TURN_MESSAGES,
            True,
            [],
            id="gemini_second_turn_with_later_call_expected",
        ),
        pytest.param(
            "openai/llama3.2",
            SECOND_TURN_MESSAGES,
            True,
            [],
            id="openai_compatible_second_turn_with_later_call_expected",
        ),
    ],
)
def test_prompt_cache_injection_points(
    litellm_model_id, messages, expects_later_call, expected_points
):
    points = prompt_cache_injection_points(
        litellm_model_id, messages, expects_later_call
    )
    assert points == expected_points


@respx.mock
async def test_single_turn_claude_run_caches_system_prompt(offline_task):
    route = respx.post(ANTHROPIC_URL).mock(
        side_effect=[anthropic_reply(CACHE_WRITE), anthropic_reply(CACHE_READ)]
    )
    adapter = offline_adapter(
        offline_task, ModelProviderName.anthropic, "claude_sonnet_4_5", True
    )

    cold_run = await adapter.invoke("What is 2+2?")
    warm_run = await adapter.invoke("What is 3+3?")

    for body in request_bodies(route):
        assert body["system"][-1]["cache_control"] == EPHEMERAL
        # Nothing re-sends the user message of a one-shot run, so it is not cached.
        assert "cache_control" not in json.dumps(body["messages"])

    rates = litellm.model_cost[ANTHROPIC_MODEL_ID]
    fixed_cost = (
        UNCACHED_INPUT_TOKENS * rates["input_cost_per_token"]
        + OUTPUT_TOKENS * rates["output_cost_per_token"]
    )
    assert cold_run.usage is not None and warm_run.usage is not None
    for usage in (cold_run.usage, warm_run.usage):
        assert usage.input_tokens == UNCACHED_INPUT_TOKENS + SYSTEM_PROMPT_TOKENS
    assert cold_run.usage.cached_tokens == 0
    assert cold_run.usage.cache_write_tokens == SYSTEM_PROMPT_TOKENS
    assert cold_run.usage.cost == pytest.approx(
        fixed_cost + SYSTEM_PROMPT_TOKENS * rates["cache_creation_input_token_cost"]
    )
    assert warm_run.usage.cached_tokens == SYSTEM_PROMPT_TOKENS
    assert warm_run.usage.cache_write_tokens == 0
    assert warm_run.usage.cost == pytest.approx(
        fixed_cost + SYSTEM_PROMPT_TOKENS * rates["cache_read_input_token_cost"]
    )


@respx.mock
async def test_multi_turn_claude_task_marks_system_prompt_and_each_new_turn(
    offline_multi_turn_task,
):
    route = respx.post(ANTHROPIC_URL).mock(
        side_effect=[anthropic_reply(CACHE_WRITE), anthropic_reply(CACHE_READ)]
    )
    adapter = offline_adapter(
        offline_multi_turn_task, ModelProviderName.anthropic, "claude_sonnet_4_5", True
    )

    first_turn = await adapter.invoke("What is 2+2?")
    await adapter.invoke("What is 3+3?", prior_trace=first_turn.trace)

    first_request, second_request = request_bodies(route)
    for request in (first_request, second_request):
        assert request["system"][-1]["cache_control"] == EPHEMERAL
    assert marked_message_texts(first_request) == ["What is 2+2?"]
    assert marked_message_texts(second_request) == ["What is 2+2?", "What is 3+3?"]


@respx.mock
async def test_chain_of_thought_final_call_reads_the_thinking_call_entry(offline_task):
    route = respx.post(ANTHROPIC_URL).mock(
        side_effect=[anthropic_reply(CACHE_WRITE), anthropic_reply(CACHE_READ)]
    )
    adapter = offline_adapter(
        offline_task,
        ModelProviderName.anthropic,
        "claude_sonnet_4_5",
        True,
        prompt_id="simple_chain_of_thought_prompt_builder",
    )

    await adapter.invoke("What is 2+2?")

    thinking_request, final_request = request_bodies(route)
    thinking_marks = marked_message_texts(thinking_request)
    assert len(thinking_marks) == 1
    assert marked_message_texts(final_request) == thinking_marks


@respx.mock
async def test_claude_run_without_caching_sends_no_cache_marks(offline_task):
    route = respx.post(ANTHROPIC_URL).mock(return_value=anthropic_reply({}))
    adapter = offline_adapter(
        offline_task, ModelProviderName.anthropic, "claude_sonnet_4_5", False
    )

    await adapter.invoke("What is 2+2?")

    assert b"cache_control" not in route.calls.last.request.content


@respx.mock
async def test_gemini_request_is_the_same_with_and_without_caching(offline_task):
    # Only generateContent is routed, so a call to Gemini's cachedContents API fails.
    route = respx.post(GEMINI_GENERATE_URL).mock(return_value=gemini_reply())

    for automatic_prompt_caching in (False, True):
        adapter = offline_adapter(
            offline_task,
            ModelProviderName.gemini_api,
            "gemini_2_5_flash",
            automatic_prompt_caching,
        )
        await adapter.invoke("What is 2+2?")

    without_caching, with_caching = request_bodies(route)
    assert with_caching == without_caching

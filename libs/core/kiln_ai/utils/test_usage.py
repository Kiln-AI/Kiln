"""Tests for the Usage / MessageUsage models.

Covers the MessageUsage / Usage split, the ``__add__`` semantics on both
classes, and ``MessageUsage.from_trace``.

The back-compat surface of ``kiln_ai.datamodel.usage`` (which re-exports
these classes) is covered in ``datamodel/test_usage.py``. Field-level
validation tests live in ``datamodel/test_example_models.py``.
"""

import pytest

from kiln_ai.utils.open_ai_types import ChatCompletionMessageParam
from kiln_ai.utils.usage import MessageUsage, Usage


def test_usage_is_message_usage_subclass():
    assert issubclass(Usage, MessageUsage)
    assert isinstance(Usage(), MessageUsage)


def test_message_usage_has_no_latency_field():
    """The base class intentionally does not carry total_llm_latency_ms."""
    assert "total_llm_latency_ms" not in MessageUsage.model_fields
    assert "total_llm_latency_ms" in Usage.model_fields


def test_message_usage_add_returns_message_usage_without_latency():
    a = MessageUsage(input_tokens=10, output_tokens=5, total_tokens=15, cost=0.01)
    b = MessageUsage(input_tokens=3, output_tokens=2, total_tokens=5, cost=0.005)

    result = a + b

    # Returns the base class — no latency field, no Usage-narrowing.
    assert type(result) is MessageUsage
    assert result.input_tokens == 13
    assert result.output_tokens == 7
    assert result.total_tokens == 20
    assert result.cost == pytest.approx(0.015)


def test_message_usage_add_handles_none_fields():
    a = MessageUsage(input_tokens=10, output_tokens=None, cost=None)
    b = MessageUsage(input_tokens=None, output_tokens=4, cost=0.5)

    result = a + b

    assert result.input_tokens == 10
    assert result.output_tokens == 4
    assert result.cost == 0.5


@pytest.mark.parametrize("usage_class", [MessageUsage, Usage])
def test_add_sums_cache_tokens(usage_class):
    cold_call = usage_class(cached_tokens=0, cache_write_tokens=2400)
    warm_call = usage_class(cached_tokens=2400, cache_write_tokens=None)

    result = cold_call + warm_call

    assert result.cached_tokens == 2400
    assert result.cache_write_tokens == 2400


def test_message_usage_add_rejects_non_message_usage():
    with pytest.raises(TypeError, match="Cannot add MessageUsage with"):
        MessageUsage() + 5  # type: ignore[operator]


def test_usage_plus_usage_sums_latency():
    a = Usage(input_tokens=1, total_llm_latency_ms=200)
    b = Usage(input_tokens=2, total_llm_latency_ms=300)

    result = a + b

    assert isinstance(result, Usage)
    assert result.input_tokens == 3
    assert result.total_llm_latency_ms == 500


def test_usage_plus_message_usage_carries_latency_through():
    """Right-hand side has no latency to contribute, so the accumulator's
    latency passes through unchanged."""
    accumulator = Usage(input_tokens=10, total_llm_latency_ms=400)
    increment = MessageUsage(input_tokens=2)

    result = accumulator + increment

    assert isinstance(result, Usage)
    assert result.input_tokens == 12
    assert result.total_llm_latency_ms == 400


def test_message_usage_plus_usage_returns_message_usage_without_latency():
    """Left-hand side is the base class — `MessageUsage.__add__` must drop
    any latency the right-hand `Usage` carries. Documents that the only
    place latency is preserved is when `self` is a `Usage`. Guards against
    a future regression where `MessageUsage.__add__` is changed to delegate
    to a more permissive code path."""
    base = MessageUsage(input_tokens=1)
    sub = Usage(input_tokens=2, total_llm_latency_ms=999)
    result = base + sub
    assert type(result) is MessageUsage
    assert not isinstance(result, Usage)
    assert result.input_tokens == 3
    assert not hasattr(result, "total_llm_latency_ms")


def test_usage_plus_message_usage_with_none_latency_left_side():
    accumulator = Usage(input_tokens=0, total_llm_latency_ms=None)
    increment = MessageUsage(input_tokens=5)

    result = accumulator + increment

    assert isinstance(result, Usage)
    assert result.total_llm_latency_ms is None
    assert result.input_tokens == 5


def test_usage_add_rejects_non_message_usage():
    with pytest.raises(TypeError, match="Cannot add Usage with"):
        Usage() + "not_usage"  # type: ignore[operator]


def test_message_usage_from_trace_returns_message_usage():
    trace: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": "yo",
            "usage": MessageUsage(input_tokens=4, output_tokens=2, cost=0.01),
        },
    ]
    result = MessageUsage.from_trace(trace)

    # Always MessageUsage — never a Usage (the trace doesn't carry latency).
    assert type(result) is MessageUsage
    assert result.input_tokens == 4


def test_from_trace_none_returns_empty_message_usage():
    result = MessageUsage.from_trace(None)
    assert type(result) is MessageUsage
    assert result == MessageUsage()


def test_from_trace_empty_list_returns_empty_message_usage():
    result = MessageUsage.from_trace([])
    assert type(result) is MessageUsage
    assert result == MessageUsage()


def test_from_trace_skips_non_assistant_messages():
    trace: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hi"},
        {"role": "tool", "content": "{}", "tool_call_id": "c1"},
    ]
    assert MessageUsage.from_trace(trace) == MessageUsage()


def test_from_trace_counts_usage_on_tool_messages():
    model_call = MessageUsage(
        input_tokens=10, output_tokens=5, total_tokens=15, cost=0.01
    )
    sub_agent = MessageUsage(
        input_tokens=100, output_tokens=50, total_tokens=150, cost=0.1
    )
    trace: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "calling", "usage": model_call},
        {"role": "tool", "content": "{}", "tool_call_id": "c1", "usage": sub_agent},
        {"role": "tool", "content": "{}", "tool_call_id": "c2"},
        {"role": "assistant", "content": "done", "usage": model_call},
    ]

    assert MessageUsage.from_trace(trace) == MessageUsage(
        input_tokens=120, output_tokens=60, total_tokens=180, cost=0.12
    )


def test_price_coverage_survives_loading_a_mixed_generation_trace():
    priced = {
        "role": "assistant",
        "content": "done",
        "usage": {"cost": 0.0, "cost_complete": True},
    }
    legacy_tool = {
        "role": "tool",
        "content": "done",
        "tool_call_id": "k",
        "kiln_task_tool_data": "p:::k:::t:::r",
    }
    for usage in [None, {"cost": 0.01}]:
        trace = [{**legacy_tool, "usage": usage}, priced]
        combined = MessageUsage.from_trace(trace)  # type: ignore[arg-type]
        assert combined.cost_complete is False
        assert combined.cost == (0.01 if usage else 0.0)
        assert MessageUsage.model_validate_json(combined.model_dump_json()) == combined


def test_from_trace_single_assistant_with_usage():
    usage = MessageUsage(input_tokens=10, output_tokens=5, total_tokens=15, cost=0.01)
    trace: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "yo", "usage": usage},
    ]

    result = MessageUsage.from_trace(trace)

    assert result.input_tokens == 10
    assert result.output_tokens == 5
    assert result.total_tokens == 15
    assert result.cost == 0.01


def test_from_trace_multiple_assistants_sums_usage():
    u1 = MessageUsage(input_tokens=10, output_tokens=5, total_tokens=15, cost=0.01)
    u2 = MessageUsage(input_tokens=3, output_tokens=2, total_tokens=5, cost=0.005)
    trace: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "first", "usage": u1},
        {"role": "user", "content": "more"},
        {"role": "assistant", "content": "second", "usage": u2},
    ]

    result = MessageUsage.from_trace(trace)

    assert result.input_tokens == 13
    assert result.output_tokens == 7
    assert result.total_tokens == 20
    assert result.cost == 0.015


def test_from_trace_skips_assistants_without_usage():
    u1 = MessageUsage(input_tokens=10, output_tokens=5, total_tokens=15, cost=0.01)
    trace: list[ChatCompletionMessageParam] = [
        {"role": "assistant", "content": "no usage here"},
        {"role": "assistant", "content": "with usage", "usage": u1},
    ]

    result = MessageUsage.from_trace(trace)

    assert result.input_tokens == 10
    assert result.cost == 0.01


def test_from_trace_handles_assistant_with_usage_set_to_none():
    u1 = MessageUsage(input_tokens=10, output_tokens=5, total_tokens=15, cost=0.01)
    trace: list[ChatCompletionMessageParam] = [
        {"role": "assistant", "content": "explicit none", "usage": None},
        {"role": "assistant", "content": "real", "usage": u1},
    ]

    result = MessageUsage.from_trace(trace)

    assert result.input_tokens == 10
    assert result.cost == 0.01


def test_from_trace_accepts_usage_as_dict():
    """After a JSON round-trip, per-message `usage` may arrive as a plain
    dict rather than a MessageUsage instance. from_trace must handle both."""
    trace: list[ChatCompletionMessageParam] = [
        {
            "role": "assistant",
            "content": "from json",
            "usage": {
                "input_tokens": 7,
                "output_tokens": 3,
                "total_tokens": 10,
                "cost": 0.002,
            },
        },
    ]

    result = MessageUsage.from_trace(trace)

    assert result.input_tokens == 7
    assert result.output_tokens == 3
    assert result.total_tokens == 10
    assert result.cost == 0.002


def test_from_trace_partial_none_fields_in_usage():
    u1 = MessageUsage(input_tokens=10, output_tokens=None, total_tokens=None, cost=None)
    u2 = MessageUsage(
        input_tokens=None, output_tokens=None, total_tokens=None, cost=0.5
    )
    trace: list[ChatCompletionMessageParam] = [
        {"role": "assistant", "content": "a", "usage": u1},
        {"role": "assistant", "content": "b", "usage": u2},
    ]

    result = MessageUsage.from_trace(trace)

    assert result.input_tokens == 10
    assert result.output_tokens is None
    assert result.total_tokens is None
    assert result.cost == 0.5


def test_from_trace_returns_message_usage_instance_never_none():
    """from_trace always returns a MessageUsage — callers detect 'unknown'
    by looking at the optional field on TaskRun (cumulative_usage), not at
    the return value of this function."""
    assert isinstance(MessageUsage.from_trace(None), MessageUsage)
    assert isinstance(MessageUsage.from_trace([]), MessageUsage)
    assert isinstance(
        MessageUsage.from_trace([{"role": "user", "content": "x"}]),
        MessageUsage,
    )


def test_from_trace_ignores_non_dict_entries():
    """Traces can mix TypedDict messages with LiteLLM Message pydantic
    objects (the `else` branch in all_messages_to_trace). from_trace
    must skip the latter without crashing."""

    class FakeLiteLLMMessage:
        role = "assistant"

    trace = [
        FakeLiteLLMMessage(),
        {
            "role": "assistant",
            "content": "real",
            "usage": MessageUsage(input_tokens=4),
        },
    ]

    result = MessageUsage.from_trace(trace)  # type: ignore[arg-type]

    assert result.input_tokens == 4


def test_from_trace_accepts_usage_with_legacy_latency_key():
    """Old per-message ``usage`` payloads may include a leftover
    ``total_llm_latency_ms`` key. Pydantic's default ``extra='ignore'`` (on
    BaseModel) silently drops it during model_validate."""
    trace: list[ChatCompletionMessageParam] = [
        {
            "role": "assistant",
            "content": "legacy",
            "usage": {
                "input_tokens": 3,
                "cost": 0.01,
                "total_llm_latency_ms": 400,  # not on MessageUsage
            },
        },
    ]

    result = MessageUsage.from_trace(trace)

    assert type(result) is MessageUsage
    assert result.input_tokens == 3
    assert result.cost == 0.01


def test_usage_without_latency_keeps_tokens_and_cost():
    usage = Usage(
        input_tokens=10,
        output_tokens=5,
        total_tokens=15,
        cost=0.01,
        cached_tokens=3,
        total_llm_latency_ms=900,
    )

    result = usage.without_latency()

    assert type(result) is MessageUsage
    assert result == MessageUsage(
        input_tokens=10, output_tokens=5, total_tokens=15, cost=0.01, cached_tokens=3
    )

import json

import pytest

from kiln_server.trace_text import (
    parse_trace,
    render_trace_text,
    summary_line,
    trace_stats,
)


def test_trace_text_includes_complete_messages_and_only_named_fields():
    big_result = "row\n" * 8000
    usage = {
        "input_tokens": 901,
        "output_tokens": 40,
        "cached_tokens": 800,
        "cost": 0.00123456789,
    }

    def call(call_id, question):
        return {
            "role": "assistant",
            "usage": usage,
            "latency_ms": 700,
            "reasoning_content": "consider tools",
            "tool_calls": [
                {
                    "id": call_id,
                    "function": {"name": "kestrel_api", "arguments": {"q": question}},
                }
            ],
        }

    messages = [
        {"role": "system", "content": "follow the depot rules"},
        {"role": "user", "content": [{"type": "text", "text": "question"}]},
        call("c1", 1),
        {"role": "tool", "tool_call_id": "c1", "content": big_result},
        call("c2", 2),
        {
            "role": "tool",
            "tool_call_id": "c2",
            "content": "404",
            "error_message": "missing",
            "unknown": "secret",
        },
        {"role": "assistant", "content": "answer"},
    ]
    trace = {"messages": messages, "tools": [{"function": {"name": "tool_89"}}]}

    def render(raw):
        return render_trace_text(
            title="Run",
            fields=[("task_cost_usd", 0.02), ("input_tokens", 2700)],
            raw_trace=raw,
            run_usage=None,
            sections=[("Input", "in"), ("Output", "out")],
        )

    text = render(trace)
    assert text == render(json.dumps(messages, ensure_ascii=False)) == render(messages)
    assert parse_trace(json.dumps(trace, ensure_ascii=False)) == (
        messages,
        trace["tools"],
    )
    assert text.count("follow the depot rules") == 1
    assert "system: 22 chars, in the section below" in text
    assert "tool_89" not in text and "secret" not in text
    assert "# System prompt\n\n## [0] system" in text
    assert "task_cost_usd: 0.02\ninput_tokens: 2700\nassistant_turns: 3" in text
    body = text.split("# Messages\n", 1)[1]
    heads = [line for line in body.splitlines() if line.startswith("## [")]
    assert [h.split("]")[0] for h in heads] == [f"## [{n}" for n in range(7)]
    assert heads[0].endswith("(22 chars, in the section above)")
    assert (
        "turn 1, input_tokens=901, output_tokens=40, cached_tokens=800, cost=0.00123457, latency_ms=700"
        in heads[2]
    )
    assert not heads[3].endswith("TOOL_ERROR") and heads[5].endswith(" TOOL_ERROR")
    assert "### reasoning\n\nconsider tools" in body
    assert "### tool call kestrel_api (id c1)" in body and big_result in body
    assert "error_message: missing" in body
    stats = trace_stats(messages, {"cost": 0.02})
    assert stats["usage_source"] == "per_turn"
    assert stats["run_usage"]["cost"] == 0.02
    assert stats["turn_usage"][0]["input_tokens"] == 901
    assert stats["tools"]["kestrel_api"] == {
        "calls": 2,
        "errors": 1,
        "result_chars": len(big_result) + 3,
        "max_result_chars": len(big_result),
    }
    assert (
        summary_line(stats)
        == "3 assistant turns, 1 user turns, 2 tool calls (1 tool errors), final reply 6 chars"
    )


def test_unstructured_trace_is_a_single_message():
    messages, tools = parse_trace("unstructured trace")
    assert messages == [{"role": "trace", "content": "unstructured trace"}]
    assert tools == []


def test_incomplete_tool_calls_leave_unmatched_results_unattributed():
    stats = trace_stats(
        [
            {"role": "assistant", "tool_calls": True},
            {
                "role": "assistant",
                "tool_calls": [None, {"function": {"name": "lookup"}}],
            },
            {"role": "tool", "content": "orphan", "is_error": True},
        ]
    )
    assert stats["tool_calls"] == 1
    assert stats["tool_errors"] == 1
    assert stats["tools"]["lookup"]["result_chars"] == 0
    assert stats["tools"]["?"]["result_chars"] == len("orphan")


@pytest.mark.parametrize(
    "text_with_tool_call, expected_chars",
    [("Here is the summary.", len("Here is the summary.")), (None, 0)],
)
def test_final_reply_of_a_turn_that_ends_with_an_empty_message(
    text_with_tool_call, expected_chars
):
    """A model can write its reply with a tool call, then end the turn with an
    empty message after the tool result. Text from an earlier turn does not count."""
    stats = trace_stats(
        [
            {"role": "user", "content": "summarize my day"},
            {"role": "assistant", "content": "Your day was quiet."},
            {"role": "user", "content": "summarize my week"},
            {
                "role": "assistant",
                "content": text_with_tool_call,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "show_suggestions", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": "shown"},
            {"role": "assistant", "content": None},
        ]
    )
    assert stats["final_reply_chars"] == expected_chars

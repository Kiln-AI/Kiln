"""Human-readable text and usage statistics for one task run."""

import json
from collections.abc import Iterable
from typing import Any

from kiln_ai.datamodel.task_run import TaskRun
from kiln_ai.utils.open_ai_types import serialize_trace

_SYSTEM_ROLES = ("system", "developer")
_USAGE_KEYS = ("input_tokens", "output_tokens", "cached_tokens", "cost")


def parse_trace(raw: Any) -> tuple[list[dict[str, Any]], list[Any]]:
    """Read a message list, its JSON text, or an object with messages and tools."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return [{"role": "trace", "content": raw}], []
    tools = []
    if isinstance(raw, dict):
        if isinstance(raw.get("tools"), list):
            tools = raw["tools"]
        raw = raw.get("messages")
    messages = [m for m in raw if isinstance(m, dict)] if isinstance(raw, list) else []
    return messages, tools


def _text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if (
                isinstance(part, dict)
                and part.get("type") in ("text", "refusal")
                and isinstance(part.get(part["type"]), str)
            ):
                parts.append(part[part["type"]])
            else:
                parts.append(_text(part))
        return "\n".join(parts)
    return json.dumps(content, ensure_ascii=False)


def message_text(message: dict[str, Any]) -> str:
    text = _text(message.get("content"))
    if message.get("role") != "assistant":
        return text
    parts = [text] if text else []
    if refusal := message.get("refusal"):
        parts.append(refusal)
    if audio := message.get("audio"):
        parts.append(json.dumps({"audio": audio}, ensure_ascii=False))
    return "\n".join(parts)


def first_user_message(raw: Any) -> str | None:
    """The text of the first user message in anything parse_trace reads. None without one."""
    messages, _ = parse_trace(raw)
    return next(
        (
            message_text(message)
            for message in messages
            if message.get("role") == "user"
        ),
        None,
    )


def _function_call(
    function: dict[str, Any], call_id: str | None
) -> tuple[str | None, str, str]:
    args = function.get("arguments", "")
    return (
        call_id,
        str(function.get("name") or "?"),
        (args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)),
    )


def tool_calls(message: dict[str, Any]) -> Iterable[tuple[str | None, str, str]]:
    calls = message.get("tool_calls")
    if isinstance(calls, list):
        for call in calls:
            if not isinstance(call, dict):
                continue
            function = call.get("function")
            call_id = call.get("id")
            yield _function_call(
                function if isinstance(function, dict) else {},
                call_id if isinstance(call_id, str) and call_id else None,
            )
    legacy = message.get("function_call")
    if isinstance(legacy, dict):
        yield _function_call(legacy, None)


def tool_result_name(message: dict[str, Any], names: dict[str, str]) -> str:
    if message.get("role") == "function":
        return str(message.get("name") or "?")
    call_id = message.get("tool_call_id")
    return names.get(call_id, "?") if isinstance(call_id, str) else "?"


def is_tool_error(message: dict[str, Any]) -> bool:
    return message.get("is_error") is True or bool(message.get("error_message"))


def _number(value: Any) -> float | int | None:
    return (
        value
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else None
    )


def _usage(usage: Any, latency: Any) -> dict[str, float | int | None]:
    usage = usage if isinstance(usage, dict) else {}
    return {
        **{k: _number(usage.get(k)) for k in _USAGE_KEYS},
        "latency_ms": _number(latency),
    }


def trace_stats(
    messages: list[dict[str, Any]], run_usage: dict[str, Any] | None = None
) -> dict[str, Any]:
    names: dict[str, str] = {}
    tools: dict[str, dict[str, int]] = {}
    chars: dict[str, int] = {}
    turns: list[dict[str, Any]] = []
    assistant = user = calls = errors = final_reply = 0

    def tool(name: str) -> dict[str, int]:
        return tools.setdefault(
            name, {"calls": 0, "errors": 0, "result_chars": 0, "max_result_chars": 0}
        )

    for index, message in enumerate(messages):
        role = str(message.get("role") or "?")
        text = message_text(message)
        chars[role] = chars.get(role, 0) + len(text)
        if role == "assistant":
            assistant += 1
            made = list(tool_calls(message))
            for call_id, name, _ in made:
                if call_id is not None:
                    names[call_id] = name
                tool(name)["calls"] += 1
            calls += len(made)
            if text.strip() and not made:
                final_reply = len(text)
            usage = _usage(message.get("usage"), message.get("latency_ms"))
            if any(v is not None for v in usage.values()):
                turns.append({"message": index, **usage, "tool_calls": len(made)})
        elif role == "user":
            user += 1
        elif role in ("tool", "function"):
            counts = tool(tool_result_name(message, names))
            counts["result_chars"] += len(text)
            counts["max_result_chars"] = max(counts["max_result_chars"], len(text))
            if is_tool_error(message):
                counts["errors"] += 1
                errors += 1

    usage = _usage(run_usage, (run_usage or {}).get("total_llm_latency_ms"))
    return {
        "assistant_turns": assistant,
        "user_turns": user,
        "tool_calls": calls,
        "tool_errors": errors,
        "final_reply_chars": final_reply,
        "tools": tools,
        "chars_by_role": chars,
        "turn_usage": turns,
        "run_usage": usage,
        "usage_source": "per_turn"
        if turns
        else ("per_run_only" if any(v is not None for v in usage.values()) else "none"),
    }


def summary_line(stats: dict[str, Any]) -> str:
    return (
        f"{stats['assistant_turns']} assistant turns, {stats['user_turns']} user turns, "
        f"{stats['tool_calls']} tool calls ({stats['tool_errors']} tool errors), "
        f"final reply {stats['final_reply_chars']} chars"
    )


def _value(value: Any) -> str:
    return f"{value:.6g}" if isinstance(value, float) else str(value)


def _messages_text(messages: list[dict[str, Any]]) -> str:
    names: dict[str, str] = {}
    lines: list[str] = []
    turn = 0
    for index, message in enumerate(messages):
        role = str(message.get("role") or "?")
        text = message_text(message)
        heading = f"## [{index}] {role}"
        if role in _SYSTEM_ROLES:
            lines.append(f"{heading} ({len(text)} chars, in the section above)")
        elif role == "assistant":
            turn += 1
            usage = _usage(message.get("usage"), message.get("latency_ms"))
            bits = [
                f"turn {turn}",
                *(f"{k}={_value(v)}" for k, v in usage.items() if v is not None),
            ]
            lines.append(f"{heading} ({', '.join(bits)})")
            reasoning = message.get("reasoning_content")
            if isinstance(reasoning, str) and reasoning:
                lines.extend(["### reasoning", reasoning])
            if text:
                lines.append(text)
            for call_id, name, args in tool_calls(message):
                if call_id is not None:
                    names[call_id] = name
                identifier = f" (id {call_id})" if call_id is not None else ""
                lines.extend([f"### tool call {name}{identifier}", args])
        elif role in ("tool", "function"):
            call_id = message.get("tool_call_id")
            identifier = f"id {call_id}, " if call_id is not None else ""
            name = tool_result_name(message, names)
            mark = " TOOL_ERROR" if is_tool_error(message) else ""
            lines.append(
                f"{heading} result {name} ({identifier}{len(text)} chars){mark}"
            )
            if detail := message.get("error_message"):
                lines.append(f"error_message: {detail}")
            lines.append(text)
        else:
            lines.extend([heading, text])
    return "\n\n".join(lines)


def render_trace_text(
    *,
    title: str,
    fields: Iterable[tuple[str, Any]],
    raw_trace: Any,
    run_usage: dict[str, Any] | None,
    sections: Iterable[tuple[str, str | None]],
) -> str:
    messages, _ = parse_trace(raw_trace)
    stats = trace_stats(messages, run_usage)
    system = [
        (i, m["role"], _text(m.get("content")))
        for i, m in enumerate(messages)
        if m.get("role") in _SYSTEM_ROLES
    ]
    metrics = (
        "assistant_turns",
        "user_turns",
        "tool_calls",
        "tool_errors",
        "final_reply_chars",
    )
    system_description = (
        f"{sum(len(text) for _, _, text in system)} chars, in the section below"
        if system
        else "none in the stored trace"
    )
    header = [
        *fields,
        *((key, stats[key]) for key in metrics),
        ("system", system_description),
        ("messages", len(messages)),
    ]
    parts = [
        f"# {title}",
        "\n".join(
            f"{key}: {_value(value)}" for key, value in header if value is not None
        ),
    ]
    if system:
        parts.append("# System prompt")
        for index, role, text in system:
            parts.extend([f"## [{index}] {role}", text])
    for name, value in sections:
        if value is not None:
            parts.extend([f"# {name}", value])
    parts.extend(["# Messages", _messages_text(messages)])
    return "\n\n".join(parts) + "\n"


def task_run_trace_text(run: TaskRun) -> str:
    usage = run.usage.model_dump() if run.usage else {}
    return render_trace_text(
        title=f"Task run {run.id}",
        fields=[
            ("task_run_id", run.id),
            ("item_id", run.eval_source.source_id if run.eval_source else None),
            ("task_cost_usd", usage.get("cost")),
            ("latency_ms", usage.get("total_llm_latency_ms")),
            *(
                (k, usage.get(k))
                for k in ("input_tokens", "output_tokens", "cached_tokens")
            ),
        ],
        raw_trace=serialize_trace(run.trace) if run.trace else None,
        run_usage=usage,
        sections=[("Input", run.input), ("Output", run.output.output)],
    )

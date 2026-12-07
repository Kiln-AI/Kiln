"""Shared fixtures for the E harness: prompts, tool schemas, targets, HTTP recorder and checks.

Every library adapter (E_adapters.py) receives the same prompts, tool definitions and
pydantic schema from here, and returns normalised results that the shared checks in this
module grade, so no library is graded by its own code.
"""

from __future__ import annotations

import base64
import io
import json
import os
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import httpx
from pydantic import BaseModel, Field

OR_BASE = "https://openrouter.ai/api/v1"
OR_KEY = os.environ.get("OPENROUTER_QA_KEY", "")
CF_BASE = f"https://api.cloudflare.com/client/v4/accounts/{os.environ.get('CF_ACCOUNT_ID', '')}/ai/v1"
CF_KEY = os.environ.get("CF_AI_TOKEN", "")
TIMEOUT = 120.0
MAX_TOKENS = 2000
REASONING_MAX_TOKENS = 4000


@dataclass(frozen=True)
class Target:
    """A (route, model) pair. `route` names the code path inside each library."""

    route: str  # openrouter | oai_compat | bedrock | cloudflare | openai | anthropic | gemini
    label: str  # short model family label used in the matrix
    model: str  # provider-side model id
    region: str | None = None


OPENROUTER_MODELS = [
    ("gpt-5.4-mini", "openai/gpt-5.4-mini"),
    ("claude-haiku-5.5", "anthropic/claude-haiku-5.5"),
    ("gemini-3.5-flash-lite", "google/gemini-3.5-flash-lite"),
]

TARGETS: list[Target] = (
    [Target("openrouter", lbl, mid) for lbl, mid in OPENROUTER_MODELS]
    + [Target("oai_compat", lbl, mid) for lbl, mid in OPENROUTER_MODELS]
    + [
        Target(
            "bedrock",
            "claude-haiku-4.5",
            "us.anthropic.claude-haiku-4-5-20251001-v1:0",
            "us-east-1",
        ),
        Target("bedrock", "nova-lite", "us.amazon.nova-lite-v1:0", "us-east-1"),
        Target(
            "cloudflare", "llama-3.3-70b", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
        ),
        Target("openai", "gpt-5.4-mini", "gpt-5.4-mini"),
        Target("anthropic", "claude-haiku-4.5", "claude-haiku-4-5"),
        Target("gemini", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"),
    ]
)

CASES = [
    "1_parallel_tools",
    "1b_tool_roundtrip",
    "2_stream_tools",
    "2b_stream_roundtrip",
    "3_reasoning",
    "3b_thinking_tool_multiturn",
    "4_structured",
    "5_image",
]

# ---------------------------------------------------------------- prompts and tools

TOOLS_PROMPT = (
    "I need the current weather AND the current local time for both Paris and Tokyo. "
    "Call the tools for all four lookups at once, in parallel in a single response, before answering."
)
REASONING_PROMPT = (
    "How many times does the letter 'r' appear in the words 'strawberry raspberry' combined? "
    "Think it through, then answer with just the number."
)
THINKING_TOOL_PROMPT = (
    "I'm packing for a day in Paris and can only take one of: umbrella, sunglasses, or a warm scarf. "
    "First think carefully about which weather facts decide this, then call get_weather for Paris, "
    "then answer in one sentence."
)
# Adaptive-thinking models skip thinking before a tool call at low effort, which leaves no
# thinking block to replay, so the multi-turn case asks for more.
THINKING_TOOL_EFFORT = "high"
STRUCTURED_PROMPT = (
    "Create a short plan for the project 'Launch a bakery website' with exactly 3 tasks. "
    "Each task needs a title, a priority (low, medium or high) and 1-3 short tags."
)
IMAGE_PROMPT = "What number is written in this image? Reply with just the number."

TOOL_SPECS = [
    {
        "name": "get_weather",
        "description": "Get the current weather for a city.",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "City name, e.g. Paris"}
            },
            "required": ["city"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_time",
        "description": "Get the current local time in a city.",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "City name, e.g. Paris"}
            },
            "required": ["city"],
            "additionalProperties": False,
        },
    },
]
OPENAI_TOOLS = [{"type": "function", "function": spec} for spec in TOOL_SPECS]
OPENAI_WEATHER_TOOL = [OPENAI_TOOLS[0]]


def fake_tool_result(name: str, args: dict[str, Any]) -> str:
    city = str(args.get("city", "unknown"))
    if name == "get_weather":
        return json.dumps({"city": city, "temp_c": 17, "conditions": "light rain"})
    return json.dumps({"city": city, "local_time": "14:05"})


class Priority(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class Task(BaseModel):
    title: str
    priority: Priority
    tags: list[str] = Field(description="1-3 short tags")


class Plan(BaseModel):
    project: str
    tasks: list[Task]


def make_png() -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (160, 160), (220, 20, 20))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=80)
    draw.text((80, 80), "42", fill=(255, 255, 255), font=font, anchor="mm")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


PNG_BYTES = make_png()
PNG_B64 = base64.b64encode(PNG_BYTES).decode()
PNG_DATA_URL = f"data:image/png;base64,{PNG_B64}"

# ---------------------------------------------------------------- normalised result shapes


@dataclass
class ToolCall:
    id: str | None
    name: str | None
    args: str | None  # raw JSON string as the library exposes it
    index: int | None = None


@dataclass
class StepResult:
    """One graded row: one library x target x case."""

    status: str  # PASS | FAIL | ERROR | UNSUPPORTED | SKIPPED | BLOCKED
    detail: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    latency_s: float | None = None
    raw: str | None = None


def parse_args(s: str | None) -> tuple[bool, Any]:
    if s is None:
        return False, None
    try:
        v = json.loads(s)
        return isinstance(v, dict), v
    except Exception:
        return False, None


def grade_tool_calls(calls: list[ToolCall]) -> tuple[str, dict[str, Any]]:
    valid = [
        c
        for c in calls
        if parse_args(c.args)[0] and c.name in ("get_weather", "get_time")
    ]
    ids = [c.id for c in calls]
    detail = {
        "n_calls": len(calls),
        "n_valid_json": len(valid),
        "calls": [
            {"id": c.id, "name": c.name, "args": c.args, "index": c.index}
            for c in calls
        ],
        "unique_ids": len(set(ids)) == len(ids) and all(ids),
    }
    ok = len(valid) >= 2 and len(valid) == len(calls) and detail["unique_ids"]
    return ("PASS" if ok else "FAIL"), detail


def grade_roundtrip_text(text: str | None) -> tuple[str, dict[str, Any]]:
    t = text or ""
    ok = bool(t.strip()) and "paris" in t.lower() and "tokyo" in t.lower()
    return ("PASS" if ok else "FAIL"), {"final_text": t[:300]}


def grade_structured(text: str | None) -> tuple[str, dict[str, Any]]:
    try:
        plan = Plan.model_validate_json(text or "")
    except Exception as e:
        return "FAIL", {"validation_error": str(e)[:300], "text": (text or "")[:300]}
    return "PASS", {
        "n_tasks": len(plan.tasks),
        "priorities": [t.priority.value for t in plan.tasks],
    }


def grade_image(text: str | None) -> tuple[str, dict[str, Any]]:
    t = (text or "").strip()
    return ("PASS" if "42" in t else "FAIL"), {"answer": t[:100]}


# ---------------------------------------------------------------- HTTP recorder

_REC_LOCK = threading.Lock()
_RECORDS: list[dict[str, Any]] = []
_PATCHED = False


def _scrub(obj: Any) -> Any:
    """Replace long base64 payloads and signatures so recorded request bodies stay small."""
    if isinstance(obj, dict):
        return {k: _scrub(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    if isinstance(obj, str) and len(obj) > 400:
        return f"<str len={len(obj)} head={obj[:40]!r}>"
    return obj


def _record(request: Any, status: int | None) -> None:
    host = request.url.host
    if not any(h in host for h in ("openrouter.ai", "amazonaws.com", "cloudflare.com")):
        return
    try:
        body = json.loads(request.content or b"{}")
    except Exception:
        body = {"<non-json>": len(request.content or b"")}
    with _REC_LOCK:
        _RECORDS.append(
            {"url": f"{host}{request.url.path}", "status": status, "body": _scrub(body)}
        )


def install_http_recorder() -> None:
    """Patch httpx (and its fork httpx2, used by openai>=3) so the harness sees what went on the wire.

    Only host, path, status and the JSON body are kept; headers (which carry keys) are never stored.
    Libraries that bypass both (aiohttp, botocore) are not captured.
    """
    global _PATCHED
    if _PATCHED:
        return
    mods = [httpx]
    try:
        import httpx2  # type: ignore[import-not-found]

        mods.append(httpx2)
    except ImportError:
        pass
    for mod in mods:
        _patch_module(mod)
    _PATCHED = True


def _patch_module(mod: Any) -> None:
    orig_send = mod.Client.send
    orig_asend = mod.AsyncClient.send

    def send(self: Any, request: Any, *a: Any, **kw: Any) -> Any:
        try:
            resp = orig_send(self, request, *a, **kw)
        except Exception:
            _record(request, None)
            raise
        _record(request, resp.status_code)
        return resp

    async def asend(self: Any, request: Any, *a: Any, **kw: Any) -> Any:
        try:
            resp = await orig_asend(self, request, *a, **kw)
        except Exception:
            _record(request, None)
            raise
        _record(request, resp.status_code)
        return resp

    mod.Client.send = send
    mod.AsyncClient.send = asend


def records_since(mark: int) -> list[dict[str, Any]]:
    with _REC_LOCK:
        return list(_RECORDS[mark:])


def record_mark() -> int:
    with _REC_LOCK:
        return len(_RECORDS)


def structured_mode_from_body(body: dict[str, Any]) -> str:
    rf = body.get("response_format")
    if isinstance(rf, dict) and rf.get("type"):
        return f"response_format={rf['type']}"
    tc = body.get("tool_choice")
    if tc not in (None, "auto", "none"):
        return f"tool_forcing(tool_choice={json.dumps(tc)[:80]})"
    if body.get("tools"):
        return "tools_offered(no forcing)"
    return "prompt_only/unknown"


def echoed_reasoning_in_body(body: dict[str, Any]) -> dict[str, Any]:
    """Inspect the follow-up request: did the assistant turn carry the reasoning/signature back?"""
    out: dict[str, Any] = {}
    for m in body.get("messages", []):
        if m.get("role") != "assistant":
            continue
        keys = sorted(k for k in m.keys() if k not in ("role", "content"))
        out["assistant_keys"] = keys
        rd = m.get("reasoning_details")
        s = json.dumps(m)
        out["has_reasoning_details"] = bool(rd)
        out["has_signature"] = '"signature"' in s
        out["has_reasoning_text"] = bool(
            m.get("reasoning") or m.get("reasoning_content")
        )
        # Anthropic-style content blocks inside content
        if isinstance(m.get("content"), list):
            out["content_block_types"] = [
                b.get("type") for b in m["content"] if isinstance(b, dict)
            ]
    return out


def is_transient(err: BaseException) -> bool:
    s = f"{type(err).__name__} {err}".lower()
    code = getattr(err, "status_code", None) or getattr(
        getattr(err, "response", None), "status_code", None
    )
    if isinstance(code, int) and (code == 429 or code >= 500):
        return True
    return any(
        k in s
        for k in (
            "429",
            "rate limit",
            "ratelimit",
            "overloaded",
            " 502",
            " 503",
            " 504",
            "timeout",
            "timed out",
        )
    )


def now() -> float:
    return time.perf_counter()

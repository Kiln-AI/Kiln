"""Live probes for `ai` 0.10.3 beyond the X_E matrix (OpenRouter only; key from OPENROUTER_QA_KEY, never printed).

A. Responses route with `store` left unset (the documented default) on a stateless server: does the follow-up turn
   still come back empty with no exception (X_E notable behaviour 3)?
B. Anthropic route WITHOUT the Vercel gateway: `ai.get_provider("anthropic", base_url=OpenRouter Anthropic Skin)`.
   OpenRouter documents an Anthropic-Messages-compatible endpoint at https://openrouter.ai/api (the SDK appends
   /v1/messages), authenticated with a Bearer token.
   B0 auth via api_key (x-api-key header) and via a user-built AsyncAnthropic(auth_token=...)
   B1 reasoning text with default params vs reasoning_summary set
   B2 thinking + tool round trip: is the signature replayed on turn 2?
   B3 redacted_thinking (Anthropic's documented test trigger string): raw SDK vs ai
   B4 structured output, B5 usage fields, B6 bad key -> typed error, B7 streamed tool calls via the hydrator

Run: .venvs/harness_ai_latest/bin/python scripts/V_py_probes.py > data/V_py_raw_probes.json
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import ai
import pydantic
from E_common import install_http_recorder, record_mark, records_since

KEY = os.environ["OPENROUTER_QA_KEY"]
OR_OPENAI = "https://openrouter.ai/api/v1"
OR_ANTHROPIC = "https://openrouter.ai/api"
CLAUDE = "anthropic/claude-haiku-5.5"
GPT = "openai/gpt-5.4-mini"
# Anthropic's documented trigger for a redacted_thinking block (extended-thinking docs).
# Run 1 used "auto" (the OpenAI value), which Anthropic rejects with a 400; run 2 used "summarized".
SUMMARY = os.environ.get("V_PY_SUMMARY", "summarized")
# Comma-separated probe-name prefixes to run (default: all).
# Effort for B1/B2. Runs 1-2 used "low": Haiku 5.5's adaptive thinking then skipped thinking entirely.
EFFORT = os.environ.get("V_PY_EFFORT", "low")
ONLY = tuple(x for x in os.environ.get("V_PY_ONLY", "").split(",") if x)
REDACT_TRIGGER = (
    "ANTHROPIC_MAGIC_STRING_TRIGGER_REDACTED_THINKING_"
    "46C9A13E193C177646C7398A98432ECCCE4C1253D5E2D82641AC0E52CC2876CB"
)

WEATHER = ai.Tool(
    kind="function",
    name="get_weather",
    spec=ai.types.tools.ToolSpec(
        description="Current weather for a city.",
        params={
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
            "additionalProperties": False,
        },
    ),
)


class Plan(pydantic.BaseModel):
    steps: list[str]
    days: int


def bodies(mark: int) -> list[dict[str, Any]]:
    out = []
    for r in records_since(mark):
        out.append(
            {"path": r.get("url"), "status": r.get("status"), "body": r.get("body")}
        )
    return out


def parts_summary(msg: Any) -> list[dict[str, Any]]:
    out = []
    for p in msg.parts:
        d: dict[str, Any] = {"type": type(p).__name__}
        text = getattr(p, "text", None)
        if text is not None:
            d["text_chars"] = len(text)
        pm = getattr(p, "provider_metadata", None)
        if pm:
            d["provider_metadata"] = {
                ns: {
                    k: (
                        f"<{len(str(v))} chars>"
                        if isinstance(v, str) and len(v) > 40
                        else v
                    )
                    for k, v in vals.items()
                }
                if isinstance(vals, dict)
                else vals
                for ns, vals in pm.items()
            }
        out.append(d)
    return out


def tool_result_msg(msg: Any) -> Any:
    return ai.tool_message(
        *[
            ai.tool_result_part(
                p.tool_call_id,
                result={"temp_c": 17, "sky": "light rain"},
                tool_name=p.tool_name,
            )
            for p in msg.tool_calls
        ]
    )


async def guarded(name: str, results: dict[str, Any], coro_fn: Any) -> None:
    if ONLY and not name.startswith(ONLY):
        return
    mark = record_mark()
    try:
        results[name] = await coro_fn()
    except Exception as e:
        results[name] = {
            "exception": type(e).__name__,
            "mro": [c.__name__ for c in type(e).__mro__[:6]],
            "http_status": getattr(
                getattr(e, "http_context", None), "status_code", None
            ),
            "is_retryable": getattr(e, "is_retryable", None),
            "message": str(e)[:300],
            "tb_tail": traceback.format_exc()[-400:],
        }
    results[name]["wire"] = bodies(mark)


def anthropic_provider(mode: str) -> Any:
    if mode == "api_key":
        return ai.get_provider("anthropic", base_url=OR_ANTHROPIC, api_key=KEY)
    import anthropic

    client = anthropic.AsyncAnthropic(
        base_url=OR_ANTHROPIC, auth_token=KEY, api_key=None
    )
    return ai.get_provider("anthropic", client=client)


async def main() -> None:
    install_http_recorder()
    res: dict[str, Any] = {
        "ai_version": __import__("importlib.metadata").metadata.version("ai")
    }

    # ---- A: Responses default store on a stateless server
    async def probe_a() -> dict[str, Any]:
        prov = ai.get_provider("openai", base_url=OR_OPENAI, api_key=KEY)
        model = ai.Model(id=GPT, provider=prov)
        params = ai.InferenceRequestParams(output=ai.OutputParams(max_tokens=400))
        msgs = [
            ai.user_message(
                "Use the tool: what's the weather in Paris? Then answer in one sentence."
            )
        ]
        m1 = await ai.generate(model, msgs, tools=[WEATHER], params=params)
        m2 = await ai.generate(
            model, [*msgs, m1, tool_result_msg(m1)], tools=[WEATHER], params=params
        )
        return {
            "turn1_calls": len(m1.tool_calls),
            "turn2_text_chars": len(m2.text or ""),
            "turn2_parts": parts_summary(m2),
            "turn2_provider_metadata_status": (
                m2.parts[0].provider_metadata if m2.parts else None
            ),
            "turn2_message_provider_metadata": getattr(m2, "provider_metadata", None),
            "raised": False,
        }

    await guarded("A_responses_default_store", res, probe_a)

    # ---- B0: auth modes on the Anthropic Skin
    params_plain = ai.InferenceRequestParams(output=ai.OutputParams(max_tokens=200))
    for mode in ("api_key", "auth_token_client"):

        async def b0(mode: str = mode) -> dict[str, Any]:
            model = ai.Model(id=CLAUDE, provider=anthropic_provider(mode))
            m = await ai.generate(
                model, [ai.user_message("Say OK.")], params=params_plain
            )
            return {"text": m.text, "usage": m.usage.model_dump() if m.usage else None}

        await guarded(f"B0_auth_{mode}", res, b0)

    ok_mode = (
        "api_key"
        if "exception" not in res.get("B0_auth_api_key", {})
        else "auth_token_client"
    )
    res["anthropic_auth_mode_used"] = ok_mode
    model = ai.Model(id=CLAUDE, provider=anthropic_provider(ok_mode))

    # ---- B1: reasoning text, default vs summary requested
    for label, summary in (("default", None), (f"summary_{SUMMARY}", SUMMARY)):

        async def b1(summary: str | None = summary) -> dict[str, Any]:
            out_kw: dict[str, Any] = {"max_tokens": 1200}
            if summary is not None:
                out_kw["reasoning_summary"] = summary
            p = ai.InferenceRequestParams(
                reasoning=ai.ReasoningParams(effort=EFFORT),
                output=ai.OutputParams(**out_kw),
            )
            m = await ai.generate(
                model,
                [
                    ai.user_message(
                        "How many prime numbers are below 14? Answer with a number."
                    )
                ],
                params=p,
            )
            return {
                "answer": m.text,
                "reasoning_chars": len(m.reasoning or ""),
                "parts": parts_summary(m),
            }

        await guarded(f"B1_reasoning_{label}", res, b1)

    # ---- B2: thinking + tool round trip, signature replay
    async def b2() -> dict[str, Any]:
        p = ai.InferenceRequestParams(
            reasoning=ai.ReasoningParams(effort=EFFORT),
            output=ai.OutputParams(max_tokens=1500, reasoning_summary=SUMMARY),
        )
        msgs = [
            ai.user_message(
                "Think carefully: plan a 3-city trip (Paris, Oslo, Rome) next week. First check the weather in Paris with the tool, then decide whether Paris should be first and explain the trade-offs."
            )
        ]
        m1 = await ai.generate(model, msgs, tools=[WEATHER], params=p)
        mark = record_mark()
        m2 = await ai.generate(
            model, [*msgs, m1, tool_result_msg(m1)], tools=[WEATHER], params=p
        )
        turn2_req = [b for b in bodies(mark) if b["body"]]
        assistant_blocks: list[str] = []
        sig_replayed = False
        for b in turn2_req:
            for msg in (b["body"] or {}).get("messages", []):
                if msg.get("role") == "assistant" and isinstance(
                    msg.get("content"), list
                ):
                    for blk in msg["content"]:
                        assistant_blocks.append(blk.get("type"))
                        if blk.get("type") == "thinking" and blk.get("signature"):
                            sig_replayed = True
        return {
            "turn1_parts": parts_summary(m1),
            "turn2_request_assistant_blocks": assistant_blocks,
            "signature_replayed": sig_replayed,
            "turn2_text": (m2.text or "")[:200],
            "turn2_parts": parts_summary(m2),
        }

    await guarded("B2_thinking_tool_roundtrip", res, b2)

    # ---- B3: redacted thinking, raw SDK first (does the wire carry it?), then ai
    async def b3_raw() -> dict[str, Any]:
        import anthropic

        c = anthropic.AsyncAnthropic(
            base_url=OR_ANTHROPIC, auth_token=KEY, api_key=None
        )
        r = await c.messages.create(
            model=CLAUDE,
            max_tokens=1500,
            thinking={"type": "enabled", "budget_tokens": 1024},
            messages=[{"role": "user", "content": REDACT_TRIGGER}],
        )
        return {"block_types": [b.type for b in r.content]}

    await guarded("B3_redacted_raw_sdk", res, b3_raw)

    async def b3_ai() -> dict[str, Any]:
        p = ai.InferenceRequestParams(
            reasoning=ai.ReasoningParams(effort="low"),
            output=ai.OutputParams(max_tokens=1500, reasoning_summary=SUMMARY),
        )
        msgs = [ai.user_message(REDACT_TRIGGER)]
        m1 = await ai.generate(model, msgs, params=p)
        mark = record_mark()
        m2 = await ai.generate(
            model, [*msgs, m1, ai.user_message("Reply with OK.")], params=p
        )
        replay = [
            blk.get("type")
            for b in bodies(mark)
            for msg in ((b["body"] or {}).get("messages", []))
            if msg.get("role") == "assistant" and isinstance(msg.get("content"), list)
            for blk in msg["content"]
        ]
        return {
            "turn1_parts": parts_summary(m1),
            "turn2_replayed_assistant_blocks": replay,
            "turn2_text": m2.text,
        }

    await guarded("B3_redacted_ai", res, b3_ai)

    # ---- B4 structured output
    async def b4() -> dict[str, Any]:
        m = await ai.generate(
            model,
            [
                ai.user_message(
                    "A 3-step plan to learn to juggle, and how many days it takes."
                )
            ],
            output_type=Plan,
            params=ai.InferenceRequestParams(output=ai.OutputParams(max_tokens=600)),
        )
        plan = m.get_output(Plan)
        return {"plan": plan.model_dump()}

    await guarded("B4_structured", res, b4)

    # ---- B5 usage is captured in B0/B1 rows; B6 bad key
    async def b6() -> dict[str, Any]:
        bad = "sk" + "-ant-" + "0" * 40  # dummy, built at runtime
        prov = ai.get_provider("anthropic", base_url=OR_ANTHROPIC, api_key=bad)
        await ai.generate(
            ai.Model(id=CLAUDE, provider=prov),
            [ai.user_message("hi")],
            params=params_plain,
        )
        return {"raised": False}

    await guarded("B6_bad_key", res, b6)

    # ---- B7 streamed tool calls through ai.stream + hydrator
    async def b7() -> dict[str, Any]:
        kinds: dict[str, int] = {}
        async with ai.stream(
            model,
            [
                ai.user_message(
                    "Get the weather for Paris and for Tokyo using the tool (two calls)."
                )
            ],
            tools=[WEATHER],
            params=ai.InferenceRequestParams(output=ai.OutputParams(max_tokens=400)),
        ) as s:
            async for ev in s:
                kinds[type(ev).__name__] = kinds.get(type(ev).__name__, 0) + 1
        return {
            "event_counts": kinds,
            "tool_calls": [(p.tool_name, p.tool_args) for p in s.message.tool_calls],
            "usage": s.usage.model_dump() if s.usage else None,
        }

    await guarded("B7_stream_tools", res, b7)

    print(json.dumps(res, indent=1, default=str))


asyncio.run(main())

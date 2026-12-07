"""One adapter per library, each written in that library's own documented style.

Adapters only make calls and normalise what came back (ToolCall lists, text, reasoning text).
Grading lives in E_common.py so every library is held to the same checks.

- litellm: `litellm.completion(...)`, OpenAI-shaped messages, `stream_chunk_builder` to accumulate.
- any-llm: `AnyLLM.create(...)` / `AnyLLM.create_openai_compatible(...)` then `.completion(...)`,
  `ChatCompletionAccumulator` to accumulate streams (per its quickstart).
- pydantic-ai: `pydantic_ai.direct.model_request` / `model_request_stream` with `ModelRequest`
  parts, `ModelRequestParameters(function_tools=...)`, and `ModelSettings(thinking=...)`.
- openai-sdk (control): the plain `openai` client pointed at OpenRouter, used to tell provider
  behaviour apart from library behaviour.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from E_common import (
    CF_BASE,
    CF_KEY,
    IMAGE_PROMPT,
    MAX_TOKENS,
    OPENAI_TOOLS,
    OPENAI_WEATHER_TOOL,
    OR_BASE,
    OR_KEY,
    PNG_BYTES,
    PNG_DATA_URL,
    REASONING_MAX_TOKENS,
    REASONING_PROMPT,
    STRUCTURED_PROMPT,
    THINKING_TOOL_EFFORT,
    THINKING_TOOL_PROMPT,
    TIMEOUT,
    TOOL_SPECS,
    TOOLS_PROMPT,
    Plan,
    Target,
    ToolCall,
    fake_tool_result,
)


def trim(obj: Any, n: int = 1500) -> str:
    try:
        if hasattr(obj, "model_dump_json"):
            s = obj.model_dump_json(exclude_none=True)
        else:
            s = repr(obj)
    except Exception:
        s = repr(obj)
    if "base64," in s:
        s = s.split("base64,")[0] + "base64,<trimmed>"
    return s[:n]


def _image_user_msg() -> dict[str, Any]:
    return {
        "role": "user",
        "content": [
            {"type": "text", "text": IMAGE_PROMPT},
            {"type": "image_url", "image_url": {"url": PNG_DATA_URL}},
        ],
    }


def _oai_calls(msg: Any) -> list[ToolCall]:
    out = []
    for i, tc in enumerate(getattr(msg, "tool_calls", None) or []):
        out.append(
            ToolCall(
                tc.id, tc.function.name, tc.function.arguments, getattr(tc, "index", i)
            )
        )
    return out


def _tool_result_msgs(calls: list[ToolCall]) -> list[dict[str, Any]]:
    msgs = []
    for c in calls:
        try:
            args = json.loads(c.args or "{}")
        except Exception:
            args = {}
        msgs.append(
            {
                "role": "tool",
                "tool_call_id": c.id,
                "content": fake_tool_result(c.name or "", args),
            }
        )
    return msgs


# ====================================================================== litellm


class LiteLLMAdapter:
    name = "litellm"

    def __init__(self) -> None:
        import litellm

        self.litellm = litellm

    def _route(self, t: Target) -> dict[str, Any]:
        if t.route == "openrouter":
            return {"model": f"openrouter/{t.model}", "api_key": OR_KEY}
        if t.route == "oai_compat":
            return {
                "model": f"openai/{t.model}",
                "api_base": OR_BASE,
                "api_key": OR_KEY,
            }
        if t.route == "cloudflare":
            return {
                "model": f"openai/{t.model}",
                "api_base": CF_BASE,
                "api_key": CF_KEY,
            }
        if t.route == "bedrock":
            return {"model": f"bedrock/{t.model}", "aws_region_name": t.region}
        raise ValueError(t.route)

    def _call(self, t: Target, **kw: Any) -> Any:
        kw.setdefault("max_tokens", MAX_TOKENS)
        return self.litellm.completion(**self._route(t), timeout=TIMEOUT, **kw)

    def tools(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": TOOLS_PROMPT}]
        r = self._call(t, messages=msgs, tools=OPENAI_TOOLS)
        msg = r.choices[0].message
        return _oai_calls(msg), (msgs, msg), trim(r)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        msgs, msg = state
        msgs = [*msgs, msg, *_tool_result_msgs(calls)]
        r = self._call(t, messages=msgs, tools=OPENAI_TOOLS)
        return r.choices[0].message.content, trim(r)

    def stream_tools(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": TOOLS_PROMPT}]
        chunks, deltas = [], []
        for chunk in self._call(t, messages=msgs, tools=OPENAI_TOOLS, stream=True):
            chunks.append(chunk)
            if not chunk.choices:
                continue
            for tc in chunk.choices[0].delta.tool_calls or []:
                deltas.append(
                    {
                        "index": tc.index,
                        "id": tc.id,
                        "name": tc.function.name,
                        "args": tc.function.arguments,
                    }
                )
        built = self.litellm.stream_chunk_builder(chunks, messages=msgs)
        msg = built.choices[0].message
        return deltas, _oai_calls(msg), (msgs, msg), trim(built)

    def _reasoning_fields(self, msg: Any) -> dict[str, Any]:
        blocks = getattr(msg, "thinking_blocks", None) or []
        psf = getattr(msg, "provider_specific_fields", None) or {}
        return {
            "reasoning_text": getattr(msg, "reasoning_content", None),
            "field": "message.reasoning_content / message.thinking_blocks",
            "signature_present": any(
                b.get("signature") for b in blocks if isinstance(b, dict)
            )
            or "signature" in json.dumps(psf, default=str),
            "n_thinking_blocks": len(blocks),
        }

    def reasoning(self, t: Target):
        r = self._call(
            t,
            messages=[{"role": "user", "content": REASONING_PROMPT}],
            reasoning_effort="low",
            max_tokens=REASONING_MAX_TOKENS,
        )
        msg = r.choices[0].message
        return {**self._reasoning_fields(msg), "answer": msg.content}, trim(r)

    def thinking_tool(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": THINKING_TOOL_PROMPT}]
        kw = {
            "reasoning_effort": THINKING_TOOL_EFFORT,
            "max_tokens": REASONING_MAX_TOKENS,
            "tools": OPENAI_WEATHER_TOOL,
        }
        r1 = self._call(t, messages=msgs, **kw)
        msg = r1.choices[0].message
        calls = _oai_calls(msg)
        info = {**self._reasoning_fields(msg), "calls": calls}

        def turn2():
            r2 = self._call(t, messages=[*msgs, msg, *_tool_result_msgs(calls)], **kw)
            m2 = r2.choices[0].message
            return (
                m2.content,
                trim(r2),
                len(self._reasoning_fields(m2)["reasoning_text"] or ""),
            )

        return info, turn2, trim(r1)

    def structured(self, t: Target):
        r = self._call(
            t,
            messages=[{"role": "user", "content": STRUCTURED_PROMPT}],
            response_format=Plan,
        )
        return r.choices[0].message.content, trim(r)

    def image(self, t: Target):
        r = self._call(t, messages=[_image_user_msg()])
        return r.choices[0].message.content, trim(r)


# ====================================================================== any-llm


class AnyLLMAdapter:
    name = "any-llm"

    def __init__(self) -> None:
        from any_llm import AnyLLM
        from any_llm.utils.streaming import ChatCompletionAccumulator

        self.AnyLLM = AnyLLM
        self.Acc = ChatCompletionAccumulator
        self._clients: dict[str, Any] = {}

    def _client(self, t: Target) -> Any:
        key = f"{t.route}:{t.region}"
        if key not in self._clients:
            if t.route == "openrouter":
                c = self.AnyLLM.create("openrouter", api_key=OR_KEY)
            elif t.route == "oai_compat":
                c = self.AnyLLM.create_openai_compatible(
                    name="openrouter-compat", api_base=OR_BASE, api_key=OR_KEY
                )
            elif t.route == "cloudflare":
                c = self.AnyLLM.create_openai_compatible(
                    name="cloudflare", api_base=CF_BASE, api_key=CF_KEY
                )
            elif t.route == "bedrock":
                c = self.AnyLLM.create("bedrock", client_args={"region_name": t.region})
            else:
                raise ValueError(t.route)
            self._clients[key] = c
        return self._clients[key]

    def _call(self, t: Target, **kw: Any) -> Any:
        kw.setdefault("max_tokens", MAX_TOKENS)
        return self._client(t).completion(model=t.model, timeout=TIMEOUT, **kw)

    def tools(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": TOOLS_PROMPT}]
        r = self._call(t, messages=msgs, tools=OPENAI_TOOLS)
        msg = r.choices[0].message
        return _oai_calls(msg), (msgs, msg), trim(r)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        msgs, msg = state
        r = self._call(
            t, messages=[*msgs, msg, *_tool_result_msgs(calls)], tools=OPENAI_TOOLS
        )
        return r.choices[0].message.content, trim(r)

    def stream_tools(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": TOOLS_PROMPT}]
        acc = self.Acc()
        deltas = []
        for chunk in self._call(t, messages=msgs, tools=OPENAI_TOOLS, stream=True):
            acc.add(chunk)
            if not chunk.choices:
                continue
            for tc in chunk.choices[0].delta.tool_calls or []:
                fn = tc.function
                deltas.append(
                    {
                        "index": tc.index,
                        "id": tc.id,
                        "name": fn.name if fn else None,
                        "args": fn.arguments if fn else None,
                    }
                )
        comp = acc.completion
        msg = comp.choices[0].message
        return deltas, _oai_calls(msg), (msgs, msg), trim(comp)

    def _reasoning_fields(self, msg: Any) -> dict[str, Any]:
        reasoning = getattr(msg, "reasoning", None)
        extra = getattr(msg, "extra_content", None) or {}
        model_extra = getattr(msg, "model_extra", None) or {}
        return {
            "reasoning_text": reasoning.content if reasoning else None,
            "field": "message.reasoning.content (+ message.extra_content for signatures)",
            "signature_present": "signature" in json.dumps(extra, default=str),
            "extra_content_keys": sorted(extra.keys())
            if isinstance(extra, dict)
            else None,
            "unmapped_extra_fields": sorted(model_extra.keys()),
        }

    def reasoning(self, t: Target):
        r = self._call(
            t,
            messages=[{"role": "user", "content": REASONING_PROMPT}],
            reasoning_effort="low",
            max_tokens=REASONING_MAX_TOKENS,
        )
        msg = r.choices[0].message
        return {**self._reasoning_fields(msg), "answer": msg.content}, trim(r)

    def thinking_tool(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": THINKING_TOOL_PROMPT}]
        kw = {
            "reasoning_effort": THINKING_TOOL_EFFORT,
            "max_tokens": REASONING_MAX_TOKENS,
            "tools": OPENAI_WEATHER_TOOL,
        }
        r1 = self._call(t, messages=msgs, **kw)
        msg = r1.choices[0].message
        calls = _oai_calls(msg)
        info = {**self._reasoning_fields(msg), "calls": calls}

        def turn2():
            r2 = self._call(t, messages=[*msgs, msg, *_tool_result_msgs(calls)], **kw)
            m2 = r2.choices[0].message
            return (
                m2.content,
                trim(r2),
                len(self._reasoning_fields(m2)["reasoning_text"] or ""),
            )

        return info, turn2, trim(r1)

    def structured(self, t: Target):
        r = self._call(
            t,
            messages=[{"role": "user", "content": STRUCTURED_PROMPT}],
            response_format=Plan,
        )
        return r.choices[0].message.content, trim(r)

    def image(self, t: Target):
        r = self._call(t, messages=[_image_user_msg()])
        return r.choices[0].message.content, trim(r)


# ====================================================================== pydantic-ai (direct API)


class PydanticAIAdapter:
    name = "pydantic-ai"

    def __init__(self) -> None:
        import pydantic_ai as pa
        from pydantic_ai import direct, messages
        from pydantic_ai.models import ModelRequestParameters
        from pydantic_ai.output import OutputObjectDefinition

        self.pa = pa
        self.direct = direct
        self.m = messages
        self.MRP = ModelRequestParameters
        self.OOD = OutputObjectDefinition
        # One loop for the whole run: providers cache async HTTP clients bound to a loop.
        self.loop = asyncio.new_event_loop()
        self._models: dict[Target, Any] = {}

    def _run(self, coro: Any) -> Any:
        return self.loop.run_until_complete(coro)

    def _model(self, t: Target) -> Any:
        if t in self._models:
            return self._models[t]
        if t.route == "openrouter":
            from pydantic_ai.models.openrouter import OpenRouterModel
            from pydantic_ai.providers.openrouter import OpenRouterProvider

            m = OpenRouterModel(t.model, provider=OpenRouterProvider(api_key=OR_KEY))
        elif t.route in ("oai_compat", "cloudflare"):
            from pydantic_ai.models.openai import OpenAIChatModel
            from pydantic_ai.providers.openai import OpenAIProvider

            base, key = (
                (OR_BASE, OR_KEY) if t.route == "oai_compat" else (CF_BASE, CF_KEY)
            )
            m = OpenAIChatModel(
                t.model, provider=OpenAIProvider(base_url=base, api_key=key)
            )
        elif t.route == "bedrock":
            from pydantic_ai.models.bedrock import BedrockConverseModel
            from pydantic_ai.providers.bedrock import BedrockProvider

            m = BedrockConverseModel(
                t.model, provider=BedrockProvider(region_name=t.region)
            )
        else:
            raise ValueError(t.route)
        self._models[t] = m
        return m

    def _tools(self, specs: list[dict[str, Any]]) -> Any:
        return self.MRP(
            function_tools=[
                self.pa.ToolDefinition(
                    name=s["name"],
                    description=s["description"],
                    parameters_json_schema=s["parameters"],
                )
                for s in specs
            ],
            allow_text_output=True,
        )

    def _settings(self, **kw: Any) -> dict[str, Any]:
        return {"max_tokens": MAX_TOKENS, "timeout": TIMEOUT, **kw}

    def _calls(self, resp: Any) -> list[ToolCall]:
        return [
            ToolCall(p.tool_call_id, p.tool_name, p.args_as_json_str(), i)
            for i, p in enumerate(resp.parts)
            if isinstance(p, self.m.ToolCallPart)
        ]

    def _returns(self, calls: list[ToolCall]) -> Any:
        parts = []
        for c in calls:
            try:
                args = json.loads(c.args or "{}")
            except Exception:
                args = {}
            parts.append(
                self.m.ToolReturnPart(
                    tool_name=c.name or "",
                    content=fake_tool_result(c.name or "", args),
                    tool_call_id=c.id or "",
                )
            )
        return self.m.ModelRequest(parts=parts)

    def tools(self, t: Target):
        msgs = [self.m.ModelRequest.user_text_prompt(TOOLS_PROMPT)]
        mrp = self._tools(TOOL_SPECS)
        resp = self._run(
            self.direct.model_request(
                self._model(t),
                msgs,
                model_settings=self._settings(),
                model_request_parameters=mrp,
            )
        )
        return self._calls(resp), (msgs, resp, mrp), trim(resp)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        msgs, resp, mrp = state
        r2 = self._run(
            self.direct.model_request(
                self._model(t),
                [*msgs, resp, self._returns(calls)],
                model_settings=self._settings(),
                model_request_parameters=mrp,
            )
        )
        return r2.text, trim(r2)

    def stream_tools(self, t: Target):
        msgs = [self.m.ModelRequest.user_text_prompt(TOOLS_PROMPT)]
        mrp = self._tools(TOOL_SPECS)

        async def go():
            deltas = []
            async with self.direct.model_request_stream(
                self._model(t),
                msgs,
                model_settings=self._settings(),
                model_request_parameters=mrp,
            ) as stream:
                async for ev in stream:
                    if isinstance(ev, self.m.PartStartEvent) and isinstance(
                        ev.part, self.m.ToolCallPart
                    ):
                        a = ev.part.args
                        deltas.append(
                            {
                                "index": ev.index,
                                "id": ev.part.tool_call_id,
                                "name": ev.part.tool_name,
                                "args": a
                                if isinstance(a, str) or a is None
                                else json.dumps(a),
                                "event": "start",
                            }
                        )
                    elif isinstance(ev, self.m.PartDeltaEvent) and isinstance(
                        ev.delta, self.m.ToolCallPartDelta
                    ):
                        a = ev.delta.args_delta
                        deltas.append(
                            {
                                "index": ev.index,
                                "id": ev.delta.tool_call_id,
                                "name": ev.delta.tool_name_delta,
                                "args": a
                                if isinstance(a, str) or a is None
                                else json.dumps(a),
                                "event": "delta",
                            }
                        )
                return deltas, stream.get()

        deltas, resp = self._run(go())
        return deltas, self._calls(resp), (msgs, resp, mrp), trim(resp)

    def _reasoning_fields(self, resp: Any) -> dict[str, Any]:
        thinking = [p for p in resp.parts if isinstance(p, self.m.ThinkingPart)]
        return {
            "reasoning_text": "\n".join(p.content for p in thinking if p.content)
            or None,
            "field": "ModelResponse.parts[ThinkingPart].content (.signature)",
            "signature_present": any(p.signature for p in thinking),
            "n_thinking_parts": len(thinking),
        }

    def reasoning(self, t: Target):
        msgs = [self.m.ModelRequest.user_text_prompt(REASONING_PROMPT)]
        resp = self._run(
            self.direct.model_request(
                self._model(t),
                msgs,
                model_settings=self._settings(
                    thinking="low", max_tokens=REASONING_MAX_TOKENS
                ),
            )
        )
        return {**self._reasoning_fields(resp), "answer": resp.text}, trim(resp)

    def thinking_tool(self, t: Target):
        msgs = [self.m.ModelRequest.user_text_prompt(THINKING_TOOL_PROMPT)]
        mrp = self._tools(TOOL_SPECS[:1])
        settings = self._settings(
            thinking=THINKING_TOOL_EFFORT, max_tokens=REASONING_MAX_TOKENS
        )
        r1 = self._run(
            self.direct.model_request(
                self._model(t),
                msgs,
                model_settings=settings,
                model_request_parameters=mrp,
            )
        )
        calls = self._calls(r1)
        info = {**self._reasoning_fields(r1), "calls": calls}

        def turn2():
            r2 = self._run(
                self.direct.model_request(
                    self._model(t),
                    [*msgs, r1, self._returns(calls)],
                    model_settings=settings,
                    model_request_parameters=mrp,
                )
            )
            return (
                r2.text,
                trim(r2),
                len(self._reasoning_fields(r2)["reasoning_text"] or ""),
            )

        return info, turn2, trim(r1)

    def structured(self, t: Target):
        # The direct API leaves the output mode to the caller. 'native' (JSON-schema response_format)
        # is the like-for-like match for the other libraries' response_format=Plan.
        mrp = self.MRP(
            output_mode="native",
            output_object=self.OOD(
                json_schema=Plan.model_json_schema(), name="Plan", strict=True
            ),
            allow_text_output=False,
        )
        msgs = [self.m.ModelRequest.user_text_prompt(STRUCTURED_PROMPT)]
        resp = self._run(
            self.direct.model_request(
                self._model(t),
                msgs,
                model_settings=self._settings(),
                model_request_parameters=mrp,
            )
        )
        return resp.text, trim(resp)

    def image(self, t: Target):
        msgs = [
            self.m.ModelRequest(
                parts=[
                    self.m.UserPromptPart(
                        content=[
                            IMAGE_PROMPT,
                            self.m.BinaryContent(
                                data=PNG_BYTES, media_type="image/png"
                            ),
                        ]
                    )
                ]
            )
        ]
        resp = self._run(
            self.direct.model_request(
                self._model(t), msgs, model_settings=self._settings()
            )
        )
        return resp.text, trim(resp)


# ====================================================================== openai SDK control


class OpenAISDKControl:
    """Plain openai client against OpenRouter: shows what the provider itself returns."""

    name = "openai-sdk(control)"

    def __init__(self) -> None:
        from openai import OpenAI

        self.client = OpenAI(base_url=OR_BASE, api_key=OR_KEY, timeout=TIMEOUT)

    def _call(self, t: Target, **kw: Any) -> Any:
        if t.route != "openrouter":
            raise ValueError(t.route)
        kw.setdefault("max_tokens", MAX_TOKENS)
        return self.client.chat.completions.create(model=t.model, **kw)

    def tools(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": TOOLS_PROMPT}]
        r = self._call(t, messages=msgs, tools=OPENAI_TOOLS)
        msg = r.choices[0].message
        return _oai_calls(msg), (msgs, msg), trim(r)

    def _as_dict(self, msg: Any) -> dict[str, Any]:
        # model_dump keeps OpenRouter's extra fields (reasoning, reasoning_details) for the replay.
        return msg.model_dump(exclude_none=True)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        msgs, msg = state
        r = self._call(
            t,
            messages=[*msgs, self._as_dict(msg), *_tool_result_msgs(calls)],
            tools=OPENAI_TOOLS,
        )
        return r.choices[0].message.content, trim(r)

    def stream_tools(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": TOOLS_PROMPT}]
        deltas: list[dict[str, Any]] = []
        acc: dict[int, dict[str, Any]] = {}
        for chunk in self._call(t, messages=msgs, tools=OPENAI_TOOLS, stream=True):
            if not chunk.choices:
                continue
            for tc in chunk.choices[0].delta.tool_calls or []:
                fn = tc.function
                d = {
                    "index": tc.index,
                    "id": tc.id,
                    "name": fn.name if fn else None,
                    "args": fn.arguments if fn else None,
                }
                deltas.append(d)
                slot = acc.setdefault(tc.index, {"id": None, "name": None, "args": ""})
                slot["id"] = slot["id"] or tc.id
                slot["name"] = slot["name"] or d["name"]
                slot["args"] += d["args"] or ""
        calls = [
            ToolCall(v["id"], v["name"], v["args"], k) for k, v in sorted(acc.items())
        ]
        msg = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": c.args},
                }
                for c in calls
            ],
        }
        return deltas, calls, (msgs, msg), json.dumps(deltas)[:1500]

    def stream_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        msgs, msg = state
        r = self._call(
            t, messages=[*msgs, msg, *_tool_result_msgs(calls)], tools=OPENAI_TOOLS
        )
        return r.choices[0].message.content, trim(r)

    def _reasoning_fields(self, msg: Any) -> dict[str, Any]:
        extra = msg.model_extra or {}
        return {
            "reasoning_text": extra.get("reasoning"),
            "field": "message.model_extra['reasoning'] (untyped)",
            "signature_present": "signature"
            in json.dumps(extra.get("reasoning_details") or [], default=str),
            "reasoning_details_types": [
                d.get("type") for d in extra.get("reasoning_details") or []
            ],
        }

    def reasoning(self, t: Target):
        r = self._call(
            t,
            messages=[{"role": "user", "content": REASONING_PROMPT}],
            max_tokens=REASONING_MAX_TOKENS,
            extra_body={"reasoning": {"effort": "low"}},
        )
        msg = r.choices[0].message
        return {**self._reasoning_fields(msg), "answer": msg.content}, trim(r)

    def thinking_tool(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": THINKING_TOOL_PROMPT}]
        kw = {
            "max_tokens": REASONING_MAX_TOKENS,
            "tools": OPENAI_WEATHER_TOOL,
            "extra_body": {"reasoning": {"effort": THINKING_TOOL_EFFORT}},
        }
        r1 = self._call(t, messages=msgs, **kw)
        msg = r1.choices[0].message
        calls = _oai_calls(msg)
        info = {**self._reasoning_fields(msg), "calls": calls}

        def turn2():
            r2 = self._call(
                t, messages=[*msgs, self._as_dict(msg), *_tool_result_msgs(calls)], **kw
            )
            m2 = r2.choices[0].message
            return (
                m2.content,
                trim(r2),
                len(self._reasoning_fields(m2)["reasoning_text"] or ""),
            )

        return info, turn2, trim(r1)

    def structured(self, t: Target):
        r = self.client.chat.completions.parse(
            model=t.model,
            messages=[{"role": "user", "content": STRUCTURED_PROMPT}],
            response_format=Plan,
            max_tokens=MAX_TOKENS,
        )
        return r.choices[0].message.content, trim(r)

    def image(self, t: Target):
        r = self._call(t, messages=[_image_user_msg()])
        return r.choices[0].message.content, trim(r)


ADAPTERS = {
    "litellm": LiteLLMAdapter,
    "any-llm": AnyLLMAdapter,
    "pydantic-ai": PydanticAIAdapter,
    "openai-sdk": OpenAISDKControl,
}

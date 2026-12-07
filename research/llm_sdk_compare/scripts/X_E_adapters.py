"""Adapters for six more libraries, run through the same cases as E_adapters.py.

Each adapter follows the method contract that E_harness's case runners call
(tools / tools_roundtrip / stream_tools / reasoning / thinking_tool / structured / image),
plus three methods the X runner adds:

- `last_usage` / `last_stream_usage`: the library's own usage object from the reasoning call
  (or, for Instructor, the structured call) and from the streamed tool call, normalised to a dict.
- `err_bad_model(t)` / `err_bad_key(t)`: make a call that must fail; the runner grades the exception.

A method raises `NotExpressible` when the library has no API for the case; the runner turns that
into an n.a. cell, keeping the reason. Grading lives in E_common / X_E_harness, never here.

Libraries and the code paths used (route names match E_common.Target.route):

- langchain   openrouter: `init_chat_model("openrouter:<id>")` -> langchain_openrouter.ChatOpenRouter
              oai_compat: `langchain_openai.ChatOpenAI(base_url=OpenRouter)`
- llamaindex  openrouter: `llama_index.llms.openrouter.OpenRouter`
              oai_compat: `llama_index.llms.openai_like.OpenAILike(api_base=OpenRouter)`
- strands     oai_compat: `strands.models.openai.OpenAIModel(client_args={"base_url": ...})`, `model.stream()`
- instructor  openrouter: `instructor.from_provider("openrouter/<id>")`
              oai_compat: `instructor.from_openai(OpenAI(base_url=OpenRouter))`
- ai          oai_compat: `ai.get_provider("openai", base_url=OpenRouter)` (documented custom-base pattern;
                          the "openai" provider defaults to the Responses API)
              oai_compat_chat: same provider with `protocol=OpenAIChatCompletionsProtocol()`
- aisuite     openrouter: `aisuite.Client()` model "openrouter:<id>"
              oai_compat: `aisuite.Client(provider_configs={"openai": {"base_url": OpenRouter}})` model "openai:<id>"
- openai-sdk  control (E_adapters.OpenAISDKControl) with usage capture and the error cases added.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from typing import Annotated, Any, get_type_hints

from E_common import (
    IMAGE_PROMPT,
    MAX_TOKENS,
    OPENAI_TOOLS,
    OPENAI_WEATHER_TOOL,
    OR_BASE,
    OR_KEY,
    PNG_B64,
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
from pydantic import BaseModel, Field

BAD_MODEL = "openai/no-such-model-x9"
BAD_KEY = (
    "sk-or-v1-" + "0" * 64
)  # well-formed but invalid; built at runtime so secret scanners skip it
ERROR_PROMPT = "Say hi."


class NotExpressible(Exception):
    """The library has no API for this case; the runner records n.a. with this reason."""


class ImageAnswer(BaseModel):
    number: str = Field(description="The number written in the image")


def trim(obj: Any, n: int = 1500) -> str:
    try:
        s = (
            obj.model_dump_json(exclude_none=True)
            if hasattr(obj, "model_dump_json")
            else repr(obj)
        )
    except Exception:
        s = repr(obj)
    if "base64," in s:
        s = s.split("base64,")[0] + "base64,<trimmed>"
    return s[:n]


def norm_usage(
    inp: Any, out: Any, reasoning: Any = None, total: Any = None, **extra: Any
) -> dict[str, Any]:
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "reasoning_tokens": reasoning,
        "total_tokens": total,
        **extra,
    }


def openai_usage(u: Any) -> dict[str, Any] | None:
    """Usage from an openai-SDK CompletionUsage object (used by libraries that return it raw)."""
    if u is None:
        return None
    cd = getattr(u, "completion_tokens_details", None)
    extra = getattr(u, "model_extra", None) or {}
    return norm_usage(
        u.prompt_tokens,
        u.completion_tokens,
        getattr(cd, "reasoning_tokens", None),
        u.total_tokens,
        cost=extra.get("cost"),
    )


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """A strict-mode JSON schema by hand, for libraries that pass response_format through untouched."""

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    schema = model.model_json_schema()
    walk(schema)
    return schema


def _args_json(args: Any) -> str | None:
    if args is None:
        return None
    return args if isinstance(args, str) else json.dumps(args)


def _oai_tool_result_msgs(calls: list[ToolCall]) -> list[dict[str, Any]]:
    out = []
    for c in calls:
        try:
            args = json.loads(c.args or "{}")
        except Exception:
            args = {}
        out.append(
            {
                "role": "tool",
                "tool_call_id": c.id,
                "content": fake_tool_result(c.name or "", args),
            }
        )
    return out


def _parsed(c: ToolCall) -> dict[str, Any]:
    try:
        v = json.loads(c.args or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


# ====================================================================== LangChain


class LangChainAdapter:
    name = "langchain"
    routes = {
        "openrouter": "init_chat_model('openrouter:<id>') -> ChatOpenRouter (langchain-openrouter)",
        "oai_compat": "ChatOpenAI(base_url=OpenRouter) (langchain-openai)",
    }

    def __init__(self) -> None:
        from langchain_core import messages as lcm

        self.lcm = lcm
        self.last_usage: dict[str, Any] | None = None
        self.last_stream_usage: dict[str, Any] | None = None

    def _llm(
        self,
        t: Target,
        effort: str | None = None,
        model: str | None = None,
        key: str | None = None,
        **kw: Any,
    ) -> Any:
        model = model or t.model
        key = key or OR_KEY
        kw.setdefault("max_tokens", REASONING_MAX_TOKENS if effort else MAX_TOKENS)
        if t.route == "openrouter":
            from langchain.chat_models import init_chat_model

            if effort:
                kw["reasoning"] = {"effort": effort}
            return init_chat_model(f"openrouter:{model}", api_key=key, **kw)
        if t.route == "oai_compat":
            from langchain_openai import ChatOpenAI

            if effort:
                kw["reasoning_effort"] = effort
            return ChatOpenAI(
                model=model, base_url=OR_BASE, api_key=key, timeout=TIMEOUT, **kw
            )
        raise NotExpressible(f"route {t.route} not implemented for langchain")

    def _calls(self, msg: Any) -> list[ToolCall]:
        calls = [
            ToolCall(tc.get("id"), tc.get("name"), _args_json(tc.get("args")), i)
            for i, tc in enumerate(msg.tool_calls or [])
        ]
        # Unparseable arguments land in invalid_tool_calls; keep them so the grader sees them.
        calls += [
            ToolCall(tc.get("id"), tc.get("name"), tc.get("args"), None)
            for tc in getattr(msg, "invalid_tool_calls", None) or []
        ]
        return calls

    def _usage(self, msg: Any) -> dict[str, Any] | None:
        um = getattr(msg, "usage_metadata", None)
        if not um:
            return None
        od = um.get("output_token_details") or {}
        return norm_usage(
            um.get("input_tokens"),
            um.get("output_tokens"),
            od.get("reasoning"),
            um.get("total_tokens"),
            cost=(getattr(msg, "response_metadata", None) or {}).get("cost"),
        )

    def _tool_msgs(self, calls: list[ToolCall]) -> list[Any]:
        return [
            self.lcm.ToolMessage(
                content=fake_tool_result(c.name or "", _parsed(c)),
                tool_call_id=c.id or "",
            )
            for c in calls
        ]

    def tools(self, t: Target):
        llm = self._llm(t).bind_tools(OPENAI_TOOLS)
        msgs = [self.lcm.HumanMessage(TOOLS_PROMPT)]
        msg = llm.invoke(msgs)
        return self._calls(msg), (msgs, msg, llm), trim(msg)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        msgs, msg, llm = state
        r = llm.invoke([*msgs, msg, *self._tool_msgs(calls)])
        return r.text, trim(r)

    def stream_tools(self, t: Target):
        llm = self._llm(t).bind_tools(OPENAI_TOOLS)
        msgs = [self.lcm.HumanMessage(TOOLS_PROMPT)]
        full, deltas = None, []
        for chunk in llm.stream(msgs):
            for tc in chunk.tool_call_chunks or []:
                deltas.append(
                    {
                        "index": tc.get("index"),
                        "id": tc.get("id"),
                        "name": tc.get("name"),
                        "args": tc.get("args"),
                    }
                )
            full = chunk if full is None else full + chunk
        self.last_stream_usage = self._usage(full)
        return deltas, self._calls(full), (msgs, full, llm), trim(full)

    def _reasoning_fields(self, msg: Any) -> dict[str, Any]:
        blocks = [
            b
            for b in (getattr(msg, "content_blocks", None) or [])
            if isinstance(b, dict) and b.get("type") == "reasoning"
        ]
        text = "".join(b.get("reasoning") or "" for b in blocks) or None
        ak = msg.additional_kwargs or {}
        return {
            "reasoning_text": text or ak.get("reasoning_content"),
            "field": "AIMessage.content_blocks[type=reasoning] (fallback additional_kwargs['reasoning_content'])",
            "n_reasoning_blocks": len(blocks),
            "additional_kwargs_keys": sorted(ak.keys()),
            "signature_present": '"signature"'
            in json.dumps(ak.get("reasoning_details") or [], default=str),
        }

    def reasoning(self, t: Target):
        msg = self._llm(t, effort="low").invoke(
            [self.lcm.HumanMessage(REASONING_PROMPT)]
        )
        self.last_usage = self._usage(msg)
        return {**self._reasoning_fields(msg), "answer": msg.text}, trim(msg)

    def thinking_tool(self, t: Target):
        llm = self._llm(t, effort=THINKING_TOOL_EFFORT).bind_tools(OPENAI_WEATHER_TOOL)
        msgs = [self.lcm.HumanMessage(THINKING_TOOL_PROMPT)]
        msg = llm.invoke(msgs)
        calls = self._calls(msg)
        info = {**self._reasoning_fields(msg), "calls": calls}

        def turn2():
            r2 = llm.invoke([*msgs, msg, *self._tool_msgs(calls)])
            return (
                r2.text,
                trim(r2),
                len(self._reasoning_fields(r2)["reasoning_text"] or ""),
            )

        return info, turn2, trim(msg)

    def structured(self, t: Target):
        plan = (
            self._llm(t)
            .with_structured_output(Plan)
            .invoke([self.lcm.HumanMessage(STRUCTURED_PROMPT)])
        )
        return plan.model_dump_json(), trim(plan)

    def image(self, t: Target):
        msg = self.lcm.HumanMessage(
            content=[
                {"type": "text", "text": IMAGE_PROMPT},
                {"type": "image", "base64": PNG_B64, "mime_type": "image/png"},
            ]
        )
        r = self._llm(t).invoke([msg])
        return r.text, trim(r)

    def err_bad_model(self, t: Target):
        self._llm(t, model=BAD_MODEL).invoke(ERROR_PROMPT)

    def err_bad_key(self, t: Target):
        self._llm(t, key=BAD_KEY).invoke(ERROR_PROMPT)


# ====================================================================== LlamaIndex


def get_weather(
    city: Annotated[str, Field(description="City name, e.g. Paris")],
) -> str:
    """Get the current weather for a city."""
    return fake_tool_result("get_weather", {"city": city})


def get_time(city: Annotated[str, Field(description="City name, e.g. Paris")]) -> str:
    """Get the current local time in a city."""
    return fake_tool_result("get_time", {"city": city})


# `from __future__ import annotations` leaves these as strings that LlamaIndex cannot resolve
# when it builds the tool schema, so resolve them here.
for _fn in (get_weather, get_time):
    _fn.__annotations__ = get_type_hints(_fn, include_extras=True)


class LlamaIndexAdapter:
    name = "llamaindex"
    routes = {
        "openrouter": "llama_index.llms.openrouter.OpenRouter",
        "oai_compat": "llama_index.llms.openai_like.OpenAILike(api_base=OpenRouter, is_chat_model=True, is_function_calling_model=True)",
    }

    def __init__(self) -> None:
        from llama_index.core import PromptTemplate
        from llama_index.core.base.llms.types import (
            ChatMessage,
            ImageBlock,
            TextBlock,
            ThinkingBlock,
        )
        from llama_index.core.tools import FunctionTool

        self.ChatMessage, self.ImageBlock, self.TextBlock = (
            ChatMessage,
            ImageBlock,
            TextBlock,
        )
        self.ThinkingBlock = ThinkingBlock
        self.PromptTemplate = PromptTemplate
        self.FunctionTool = FunctionTool
        self.last_usage: dict[str, Any] | None = None
        self.last_stream_usage: dict[str, Any] | None = None

    def _llm(
        self,
        t: Target,
        effort: str | None = None,
        model: str | None = None,
        key: str | None = None,
    ) -> Any:
        kw: dict[str, Any] = {
            "model": model or t.model,
            "api_key": key or OR_KEY,
            "max_tokens": REASONING_MAX_TOKENS if effort else MAX_TOKENS,
            "timeout": TIMEOUT,
        }
        if effort:
            kw["reasoning_effort"] = effort
        if t.route == "openrouter":
            from llama_index.llms.openrouter import OpenRouter

            return OpenRouter(**kw)
        if t.route == "oai_compat":
            from llama_index.llms.openai_like import OpenAILike

            return OpenAILike(
                api_base=OR_BASE,
                is_chat_model=True,
                is_function_calling_model=True,
                **kw,
            )
        raise NotExpressible(f"route {t.route} not implemented for llamaindex")

    def _tools(self, specs: list[dict[str, Any]]) -> list[Any]:
        fns = {"get_weather": get_weather, "get_time": get_time}
        return [
            self.FunctionTool.from_defaults(
                fn=fns[s["name"]], name=s["name"], description=s["description"]
            )
            for s in specs
        ]

    def _calls(self, llm: Any, resp: Any) -> list[ToolCall]:
        sel = llm.get_tool_calls_from_response(resp, error_on_no_tool_call=False)
        return [
            ToolCall(s.tool_id, s.tool_name, _args_json(s.tool_kwargs), i)
            for i, s in enumerate(sel)
        ]

    def _usage(self, resp: Any) -> dict[str, Any] | None:
        ak = resp.additional_kwargs or {}
        if "prompt_tokens" not in ak:
            return None
        return norm_usage(
            ak.get("prompt_tokens"),
            ak.get("completion_tokens"),
            ak.get("reasoning_tokens"),
            ak.get("total_tokens"),
        )

    def _tool_msgs(self, calls: list[ToolCall]) -> list[Any]:
        return [
            self.ChatMessage(
                role="tool",
                content=fake_tool_result(c.name or "", _parsed(c)),
                additional_kwargs={"tool_call_id": c.id, "name": c.name},
            )
            for c in calls
        ]

    def tools(self, t: Target):
        llm, tools = self._llm(t), self._tools(TOOL_SPECS)
        user = self.ChatMessage(role="user", content=TOOLS_PROMPT)
        # allow_parallel_tool_calls defaults to False, which truncates the reply to one call.
        resp = llm.chat_with_tools(
            tools, chat_history=[user], allow_parallel_tool_calls=True
        )
        return self._calls(llm, resp), (llm, tools, user, resp), trim(resp.message)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        llm, tools, user, resp = state
        r = llm.chat_with_tools(
            tools,
            chat_history=[user, resp.message, *self._tool_msgs(calls)],
            allow_parallel_tool_calls=True,
        )
        return r.message.content, trim(r.message)

    def stream_tools(self, t: Target):
        llm, tools = self._llm(t), self._tools(TOOL_SPECS)
        user = self.ChatMessage(role="user", content=TOOLS_PROMPT)
        deltas, last = [], None
        for r in llm.stream_chat_with_tools(
            tools, chat_history=[user], allow_parallel_tool_calls=True
        ):
            last = r
            raw = r.raw
            choices = getattr(raw, "choices", None) or []
            for tc in (choices[0].delta.tool_calls or []) if choices else []:
                fn = tc.function
                deltas.append(
                    {
                        "index": tc.index,
                        "id": tc.id,
                        "name": fn.name if fn else None,
                        "args": fn.arguments if fn else None,
                    }
                )
        self.last_stream_usage = self._usage(last) if last else None
        return (
            deltas,
            self._calls(llm, last),
            (llm, tools, user, last),
            trim(last.message),
        )

    def _reasoning_fields(self, resp: Any) -> dict[str, Any]:
        blocks = [b for b in resp.message.blocks if isinstance(b, self.ThinkingBlock)]
        return {
            "reasoning_text": "".join(b.content or "" for b in blocks) or None,
            "field": "ChatResponse.message.blocks[ThinkingBlock].content",
            "n_thinking_blocks": len(blocks),
            "signature_present": False,
        }

    def reasoning(self, t: Target):
        resp = self._llm(t, effort="low").chat(
            [self.ChatMessage(role="user", content=REASONING_PROMPT)]
        )
        self.last_usage = self._usage(resp)
        return {
            **self._reasoning_fields(resp),
            "answer": resp.message.content,
        }, trim(resp.message)

    def thinking_tool(self, t: Target):
        llm, tools = (
            self._llm(t, effort=THINKING_TOOL_EFFORT),
            self._tools(TOOL_SPECS[:1]),
        )
        user = self.ChatMessage(role="user", content=THINKING_TOOL_PROMPT)
        r1 = llm.chat_with_tools(tools, chat_history=[user])
        calls = self._calls(llm, r1)
        info = {**self._reasoning_fields(r1), "calls": calls}

        def turn2():
            r2 = llm.chat_with_tools(
                tools, chat_history=[user, r1.message, *self._tool_msgs(calls)]
            )
            return (
                r2.message.content,
                trim(r2.message),
                len(self._reasoning_fields(r2)["reasoning_text"] or ""),
            )

        return info, turn2, trim(r1.message)

    def structured(self, t: Target):
        plan = self._llm(t).structured_predict(
            Plan, self.PromptTemplate(STRUCTURED_PROMPT)
        )
        return plan.model_dump_json(), trim(plan)

    def image(self, t: Target):
        msg = self.ChatMessage(
            role="user",
            blocks=[
                self.TextBlock(text=IMAGE_PROMPT),
                self.ImageBlock(image=PNG_BYTES, image_mimetype="image/png"),
            ],
        )
        r = self._llm(t).chat([msg])
        return r.message.content, trim(r.message)

    def err_bad_model(self, t: Target):
        self._llm(t, model=BAD_MODEL).chat(
            [self.ChatMessage(role="user", content=ERROR_PROMPT)]
        )

    def err_bad_key(self, t: Target):
        self._llm(t, key=BAD_KEY).chat(
            [self.ChatMessage(role="user", content=ERROR_PROMPT)]
        )


# ====================================================================== Strands Agents (model layer)


class StrandsAdapter:
    name = "strands"
    routes = {
        "oai_compat": "strands.models.openai.OpenAIModel(client_args={'base_url': OpenRouter}) via model.stream()",
    }
    no_route_reason = {
        "openrouter": "Strands has no OpenRouter model class; its LiteLLMModel would route through litellm, which defeats the comparison",
    }

    def __init__(self) -> None:
        from strands.event_loop.streaming import process_stream
        from strands.models.openai import OpenAIModel

        self.OpenAIModel = OpenAIModel
        self.process_stream = process_stream
        self.loop = asyncio.new_event_loop()
        self.last_usage: dict[str, Any] | None = None
        self.last_stream_usage: dict[str, Any] | None = None

    def _model(
        self,
        t: Target,
        stream: bool = False,
        model: str | None = None,
        key: str | None = None,
        **params: Any,
    ) -> Any:
        if t.route != "oai_compat":
            raise NotExpressible(self.no_route_reason.get(t.route, t.route))
        params.setdefault("max_tokens", MAX_TOKENS)
        return self.OpenAIModel(
            client_args={
                "base_url": OR_BASE,
                "api_key": key or OR_KEY,
                "timeout": TIMEOUT,
            },
            model_id=model or t.model,
            params=params,
            stream=stream,
        )

    def _specs(self, specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "name": s["name"],
                "description": s["description"],
                "inputSchema": {"json": s["parameters"]},
            }
            for s in specs
        ]

    def _run(self, model: Any, messages: list[Any], specs: list[Any] | None = None):
        """Drive model.stream() and Strands' own accumulator (process_stream)."""
        raw: list[dict[str, Any]] = []

        async def tee():
            async for ev in model.stream(messages, specs):
                raw.append(ev)
                yield ev

        async def go():
            last = None
            async for ev in self.process_stream(tee()):
                last = ev
            return last

        last = self.loop.run_until_complete(go())
        _stop_reason, message, usage, _metrics = last["stop"]
        return raw, message, usage

    def _calls(self, message: dict[str, Any]) -> list[ToolCall]:
        return [
            ToolCall(
                c["toolUse"]["toolUseId"],
                c["toolUse"]["name"],
                _args_json(c["toolUse"]["input"]),
                i,
            )
            for i, c in enumerate(b for b in message["content"] if "toolUse" in b)
        ]

    def _usage(self, usage: Any) -> dict[str, Any] | None:
        if not usage or not (usage.get("inputTokens") or usage.get("outputTokens")):
            return None
        return norm_usage(
            usage.get("inputTokens"),
            usage.get("outputTokens"),
            None,
            usage.get("totalTokens"),
            strands_usage_keys=sorted(usage.keys()),
        )

    def _results_msg(self, calls: list[ToolCall]) -> dict[str, Any]:
        return {
            "role": "user",
            "content": [
                {
                    "toolResult": {
                        "toolUseId": c.id,
                        "status": "success",
                        "content": [
                            {"text": fake_tool_result(c.name or "", _parsed(c))}
                        ],
                    }
                }
                for c in calls
            ],
        }

    @staticmethod
    def _text(message: dict[str, Any]) -> str:
        return "".join(b.get("text", "") for b in message["content"] if "text" in b)

    def tools(self, t: Target):
        model, specs = self._model(t), self._specs(TOOL_SPECS)
        msgs = [{"role": "user", "content": [{"text": TOOLS_PROMPT}]}]
        _, message, _ = self._run(model, msgs, specs)
        return self._calls(message), (model, specs, msgs, message), trim(message)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        model, specs, msgs, message = state
        _, m2, _ = self._run(model, [*msgs, message, self._results_msg(calls)], specs)
        return self._text(m2), trim(m2)

    def stream_tools(self, t: Target):
        model, specs = self._model(t, stream=True), self._specs(TOOL_SPECS)
        msgs = [{"role": "user", "content": [{"text": TOOLS_PROMPT}]}]
        raw, message, usage = self._run(model, msgs, specs)
        deltas, ordinal, cur = [], -1, None
        for ev in raw:
            start = ev.get("contentBlockStart", {}).get("start", {}).get("toolUse")
            if start:
                ordinal += 1
                cur = start["toolUseId"]
                deltas.append(
                    {"index": ordinal, "id": cur, "name": start["name"], "args": None}
                )
            d = ev.get("contentBlockDelta", {}).get("delta", {}).get("toolUse")
            if d is not None:
                deltas.append(
                    {"index": ordinal, "id": None, "name": None, "args": d.get("input")}
                )
        self.last_stream_usage = self._usage(usage)
        # Strands buffers tool-call deltas until the provider's finish_reason, then emits them in a burst.
        return (
            deltas,
            self._calls(message),
            (model, specs, msgs, message),
            trim(message),
        )

    def _reasoning_fields(self, message: dict[str, Any]) -> dict[str, Any]:
        rc = [
            b["reasoningContent"] for b in message["content"] if "reasoningContent" in b
        ]
        text = "".join((r.get("reasoningText") or {}).get("text", "") for r in rc)
        return {
            "reasoning_text": text or None,
            "field": "message.content[reasoningContent].reasoningText.text",
            "signature_present": any(
                (r.get("reasoningText") or {}).get("signature") for r in rc
            ),
        }

    def reasoning(self, t: Target):
        model = self._model(t, reasoning_effort="low", max_tokens=REASONING_MAX_TOKENS)
        _, message, usage = self._run(
            model, [{"role": "user", "content": [{"text": REASONING_PROMPT}]}]
        )
        self.last_usage = self._usage(usage)
        return {**self._reasoning_fields(message), "answer": self._text(message)}, trim(
            message
        )

    def thinking_tool(self, t: Target):
        model = self._model(
            t, reasoning_effort=THINKING_TOOL_EFFORT, max_tokens=REASONING_MAX_TOKENS
        )
        specs = self._specs(TOOL_SPECS[:1])
        msgs = [{"role": "user", "content": [{"text": THINKING_TOOL_PROMPT}]}]
        _, m1, _ = self._run(model, msgs, specs)
        calls = self._calls(m1)
        info = {**self._reasoning_fields(m1), "calls": calls}

        def turn2():
            _, m2, _ = self._run(model, [*msgs, m1, self._results_msg(calls)], specs)
            return (
                self._text(m2),
                trim(m2),
                len(self._reasoning_fields(m2)["reasoning_text"] or ""),
            )

        return info, turn2, trim(m1)

    def structured(self, t: Target):
        model = self._model(t)

        async def go():
            out = None
            async for ev in model.structured_output(
                Plan, [{"role": "user", "content": [{"text": STRUCTURED_PROMPT}]}]
            ):
                out = ev
            return out["output"]

        plan = self.loop.run_until_complete(go())
        return plan.model_dump_json(), trim(plan)

    def image(self, t: Target):
        msgs = [
            {
                "role": "user",
                "content": [
                    {"text": IMAGE_PROMPT},
                    {"image": {"format": "png", "source": {"bytes": PNG_BYTES}}},
                ],
            }
        ]
        _, message, _ = self._run(self._model(t), msgs)
        return self._text(message), trim(message)

    def err_bad_model(self, t: Target):
        self._run(
            self._model(t, model=BAD_MODEL),
            [{"role": "user", "content": [{"text": ERROR_PROMPT}]}],
        )

    def err_bad_key(self, t: Target):
        self._run(
            self._model(t, key=BAD_KEY),
            [{"role": "user", "content": [{"text": ERROR_PROMPT}]}],
        )

    def agent_roundtrip_probe(self, t: Target) -> dict[str, Any]:
        """Tool round trip through strands.Agent (the loop executes the tools itself)."""
        from strands import Agent, tool

        @tool
        def get_weather_tool(city: str) -> str:
            """Get the current weather for a city."""
            return fake_tool_result("get_weather", {"city": city})

        @tool
        def get_time_tool(city: str) -> str:
            """Get the current local time in a city."""
            return fake_tool_result("get_time", {"city": city})

        agent = Agent(
            model=self._model(t, stream=True),
            tools=[get_weather_tool, get_time_tool],
            callback_handler=None,
        )
        res = agent(TOOLS_PROMPT)
        text = str(res)
        return {
            "final_text": text[:300],
            "mentions_both": "paris" in text.lower() and "tokyo" in text.lower(),
            "tool_calls": sum(
                1 for m in agent.messages for b in m["content"] if "toolUse" in b
            ),
            "usage": dict(res.metrics.accumulated_usage),
        }


# ====================================================================== Instructor


class InstructorAdapter:
    name = "instructor"
    routes = {
        "openrouter": "instructor.from_provider('openrouter/<id>') (default Mode.TOOLS)",
        "oai_compat": "instructor.from_openai(OpenAI(base_url=OpenRouter)) (default Mode.TOOLS)",
    }
    usage_source = "structured"

    def __init__(self) -> None:
        import instructor

        self.instructor = instructor
        self.last_usage: dict[str, Any] | None = None
        self.last_stream_usage: dict[str, Any] | None = None

    def _client(
        self, t: Target, mode: Any = None, key: str | None = None
    ) -> tuple[Any, dict[str, Any]]:
        key = key or OR_KEY
        kw = {"mode": mode} if mode is not None else {}
        if t.route == "openrouter":
            return (
                self.instructor.from_provider(
                    f"openrouter/{t.model}", api_key=key, **kw
                ),
                {},
            )
        if t.route == "oai_compat":
            from openai import OpenAI

            return (
                self.instructor.from_openai(
                    OpenAI(base_url=OR_BASE, api_key=key, timeout=TIMEOUT), **kw
                ),
                {"model": t.model},
            )
        raise NotExpressible(t.route)

    def tools(self, t: Target):
        # Instructor turns tool calls into validated objects. PARALLEL_TOOLS returns an
        # Iterable[Union[...]] with no tool-call ids, and nothing sends tool results back.
        class GetWeather(BaseModel):
            """Get the current weather for a city."""

            city: str

        class GetTime(BaseModel):
            """Get the current local time in a city."""

            city: str

        client, kw = self._client(t, mode=self.instructor.Mode.PARALLEL_TOOLS)
        objs = list(
            client.create(
                response_model=Iterable[GetWeather | GetTime],
                messages=[{"role": "user", "content": TOOLS_PROMPT}],
                max_tokens=MAX_TOKENS,
                **kw,
            )
        )
        got = [f"{type(o).__name__}({o.city})" for o in objs]
        raise NotExpressible(
            "no tool-calling API: Mode.PARALLEL_TOOLS extracts Iterable[Union[...]] objects "
            f"without call ids and cannot send results back (probe returned {len(objs)}: {got})"
        )

    def tools_roundtrip(self, t: Target, state, calls):
        raise NotExpressible("no API for sending tool results back")

    def stream_tools(self, t: Target):
        raise NotExpressible(
            "streams partial structured objects (create_partial), not tool-call deltas"
        )

    def reasoning(self, t: Target):
        raise NotExpressible(
            "no reasoning knob or reasoning field; only the raw openai completion "
            "from create_with_completion carries it, untyped"
        )

    def thinking_tool(self, t: Target):
        raise NotExpressible("no reasoning or tool-result API")

    def structured(self, t: Target):
        client, kw = self._client(t)
        plan, completion = client.create_with_completion(
            response_model=Plan,
            messages=[{"role": "user", "content": STRUCTURED_PROMPT}],
            max_tokens=MAX_TOKENS,
            **kw,
        )
        self.last_usage = openai_usage(getattr(completion, "usage", None))
        return plan.model_dump_json(), trim(plan)

    def structured_mode(self, t: Target, mode_name: str):
        client, kw = self._client(t, mode=getattr(self.instructor.Mode, mode_name))
        plan = client.create(
            response_model=Plan,
            messages=[{"role": "user", "content": STRUCTURED_PROMPT}],
            max_tokens=MAX_TOKENS,
            **kw,
        )
        return plan.model_dump_json()

    def image(self, t: Target):
        client, kw = self._client(t)
        ans = client.create(
            response_model=ImageAnswer,
            messages=[
                {
                    "role": "user",
                    "content": [
                        IMAGE_PROMPT,
                        self.instructor.Image.from_raw_base64(PNG_B64),
                    ],
                }
            ],
            max_tokens=MAX_TOKENS,
            **kw,
        )
        return ans.number, trim(ans)

    def _err(self, t: Target, model: str | None = None, key: str | None = None):
        client, kw = self._client(t, key=key)
        if model:
            if t.route == "openrouter":
                client, kw = (
                    self.instructor.from_provider(
                        f"openrouter/{model}", api_key=OR_KEY
                    ),
                    {},
                )
            else:
                kw["model"] = model
        client.create(
            response_model=ImageAnswer,
            messages=[{"role": "user", "content": ERROR_PROMPT}],
            max_tokens=50,
            **kw,
        )

    def err_bad_model(self, t: Target):
        self._err(t, model=BAD_MODEL)

    def err_bad_key(self, t: Target):
        self._err(t, key=BAD_KEY)


# ====================================================================== Vercel AI SDK for Python (`ai`)


class VercelAIAdapter:
    name = "ai"
    routes = {
        "oai_compat": "ai.get_provider('openai', base_url=OpenRouter) -> OpenAIResponsesProtocol (the 'openai' default), OpenAIParams(store=False)",
        "oai_compat_chat": "ai.get_provider('openai', base_url=OpenRouter, protocol=OpenAIChatCompletionsProtocol())",
    }
    no_route_reason = {
        "openrouter": "ai 0.10.1 has no OpenRouter provider: get_model('openrouter:...') raises UnsupportedProviderError "
        "(models.dev lists @openrouter/ai-sdk-provider, which the Python SDK does not register)",
    }

    def __init__(self) -> None:
        import ai

        self.ai = ai
        self.loop = asyncio.new_event_loop()
        self._models: dict[tuple[str, str, str], Any] = {}
        self.last_usage: dict[str, Any] | None = None
        self.last_stream_usage: dict[str, Any] | None = None

    def _run(self, coro: Any) -> Any:
        return self.loop.run_until_complete(coro)

    def _model(
        self, t: Target, model: str | None = None, key: str | None = None
    ) -> Any:
        if t.route not in self.routes:
            raise NotExpressible(self.no_route_reason.get(t.route, t.route))
        k = (t.route, model or t.model, key or OR_KEY)
        if k not in self._models:
            from ai.providers.openai import OpenAIChatCompletionsProtocol

            proto = (
                OpenAIChatCompletionsProtocol()
                if t.route == "oai_compat_chat"
                else None
            )
            provider = self.ai.get_provider(
                "openai", base_url=OR_BASE, api_key=key or OR_KEY, protocol=proto
            )
            self._models[k] = self.ai.Model(id=model or t.model, provider=provider)
        return self._models[k]

    def _params(self, effort: str | None = None, store: bool | None = False) -> Any:
        ai = self.ai
        from ai.providers.openai import OpenAIParams

        kw: dict[str, Any] = {}
        # OpenRouter's Responses API keeps no state. With store left unset the protocol replays
        # earlier output as item_reference ids, which OpenRouter cannot resolve (see probes).
        if store is not None:
            kw["provider_params"] = {OpenAIParams: OpenAIParams(store=store)}
        if effort:
            return ai.InferenceRequestParams(
                reasoning=ai.ReasoningParams(effort=effort),
                output=ai.OutputParams(max_tokens=REASONING_MAX_TOKENS),
                **kw,
            )
        return ai.InferenceRequestParams(
            output=ai.OutputParams(max_tokens=MAX_TOKENS), **kw
        )

    def _tools(self, specs: list[dict[str, Any]]) -> list[Any]:
        from ai.types.tools import ToolSpec

        return [
            self.ai.Tool(
                kind="function",
                name=s["name"],
                spec=ToolSpec(description=s["description"], params=s["parameters"]),
            )
            for s in specs
        ]

    @staticmethod
    def _calls(msg: Any) -> list[ToolCall]:
        return [
            ToolCall(p.tool_call_id, p.tool_name, p.tool_args, i)
            for i, p in enumerate(msg.tool_calls)
        ]

    @staticmethod
    def _usage(u: Any) -> dict[str, Any] | None:
        if u is None:
            return None
        return norm_usage(
            u.input_tokens,
            u.output_tokens,
            u.reasoning_tokens,
            u.total_tokens,
            raw=u.raw,
        )

    def _tool_msg(self, calls: list[ToolCall]) -> Any:
        return self.ai.tool_message(
            *[
                self.ai.tool_result_part(
                    c.id or "",
                    result=fake_tool_result(c.name or "", _parsed(c)),
                    tool_name=c.name or "",
                )
                for c in calls
            ]
        )

    def _gen(self, t: Target, msgs: list[Any], **kw: Any) -> Any:
        kw.setdefault("params", self._params())
        return self._run(self.ai.generate(self._model(t), msgs, **kw))

    def tools(self, t: Target):
        tools = self._tools(TOOL_SPECS)
        msgs = [self.ai.user_message(TOOLS_PROMPT)]
        msg = self._gen(t, msgs, tools=tools)
        return self._calls(msg), (msgs, msg, tools), trim(msg)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        msgs, msg, tools = state
        r = self._gen(t, [*msgs, msg, self._tool_msg(calls)], tools=tools)
        return r.text, trim(r)

    def stream_tools(self, t: Target):
        tools = self._tools(TOOL_SPECS)
        msgs = [self.ai.user_message(TOOLS_PROMPT)]
        ev_mod = self.ai.events

        async def go():
            deltas: list[dict[str, Any]] = []
            order: dict[str, int] = {}
            async with self.ai.stream(
                self._model(t), msgs, tools=tools, params=self._params()
            ) as s:
                async for ev in s:
                    if isinstance(ev, ev_mod.ToolStart):
                        order.setdefault(ev.tool_call_id, len(order))
                        deltas.append(
                            {
                                "index": order[ev.tool_call_id],
                                "id": ev.tool_call_id,
                                "name": ev.tool_name,
                                "args": None,
                            }
                        )
                    elif isinstance(ev, ev_mod.ToolDelta):
                        order.setdefault(ev.tool_call_id, len(order))
                        deltas.append(
                            {
                                "index": order[ev.tool_call_id],
                                "id": ev.tool_call_id,
                                "name": None,
                                "args": ev.chunk,
                            }
                        )
            return deltas, s.message, s.usage

        deltas, msg, usage = self._run(go())
        self.last_stream_usage = self._usage(usage)
        return deltas, self._calls(msg), (msgs, msg, tools), trim(msg)

    def _reasoning_fields(self, msg: Any) -> dict[str, Any]:
        from ai.types.messages import ReasoningPart

        parts = [p for p in msg.parts if isinstance(p, ReasoningPart)]
        return {
            "reasoning_text": msg.reasoning or None,
            "field": "Message.reasoning / parts[ReasoningPart] (.provider_metadata)",
            "n_reasoning_parts": len(parts),
            "reasoning_provider_metadata_keys": sorted(
                {k for p in parts for k in (p.provider_metadata or {}).keys()}
            ),
            "signature_present": '"signature"'
            in json.dumps([p.provider_metadata for p in parts], default=str)
            or "encrypted"
            in json.dumps([p.provider_metadata for p in parts], default=str),
        }

    def reasoning(self, t: Target):
        msg = self._gen(
            t, [self.ai.user_message(REASONING_PROMPT)], params=self._params("low")
        )
        self.last_usage = self._usage(msg.usage)
        return {**self._reasoning_fields(msg), "answer": msg.text}, trim(msg)

    def thinking_tool(self, t: Target):
        tools = self._tools(TOOL_SPECS[:1])
        msgs = [self.ai.user_message(THINKING_TOOL_PROMPT)]
        params = self._params(THINKING_TOOL_EFFORT)
        m1 = self._gen(t, msgs, tools=tools, params=params)
        calls = self._calls(m1)
        info = {**self._reasoning_fields(m1), "calls": calls}

        def turn2():
            m2 = self._gen(
                t, [*msgs, m1, self._tool_msg(calls)], tools=tools, params=params
            )
            return m2.text, trim(m2), len(m2.reasoning or "")

        return info, turn2, trim(m1)

    def structured(self, t: Target):
        msg = self._gen(t, [self.ai.user_message(STRUCTURED_PROMPT)], output_type=Plan)
        plan = msg.get_output(Plan)
        return plan.model_dump_json(), trim(msg)

    def image(self, t: Target):
        msg = self._gen(
            t,
            [
                self.ai.user_message(
                    IMAGE_PROMPT, self.ai.file_part(PNG_BYTES, media_type="image/png")
                )
            ],
        )
        return msg.text, trim(msg)

    def err_bad_model(self, t: Target):
        self._run(
            self.ai.generate(
                self._model(t, model=BAD_MODEL),
                [self.ai.user_message(ERROR_PROMPT)],
                params=self._params(),
            )
        )

    def err_bad_key(self, t: Target):
        self._run(
            self.ai.generate(
                self._model(t, key=BAD_KEY),
                [self.ai.user_message(ERROR_PROMPT)],
                params=self._params(),
            )
        )


# ====================================================================== aisuite


class AISuiteAdapter:
    name = "aisuite"
    routes = {
        "openrouter": "aisuite.Client(provider_configs={'openrouter': {...}}) model 'openrouter:<id>'",
        "oai_compat": "aisuite.Client(provider_configs={'openai': {'base_url': OpenRouter}}) model 'openai:<id>'",
    }

    def __init__(self) -> None:
        import aisuite

        self.aisuite = aisuite
        self.last_usage: dict[str, Any] | None = None
        self.last_stream_usage: dict[str, Any] | None = None

    def _client(self, key: str | None = None) -> Any:
        cfg = {"api_key": key or OR_KEY, "timeout": TIMEOUT}
        return self.aisuite.Client(
            provider_configs={
                "openrouter": dict(cfg),
                "openai": {**cfg, "base_url": OR_BASE},
            }
        )

    def _mid(self, t: Target, model: str | None = None) -> str:
        prefix = {"openrouter": "openrouter", "oai_compat": "openai"}.get(t.route)
        if not prefix:
            raise NotExpressible(t.route)
        return f"{prefix}:{model or t.model}"

    def _call(
        self, t: Target, key: str | None = None, model: str | None = None, **kw: Any
    ) -> Any:
        kw.setdefault("max_tokens", MAX_TOKENS)
        return self._client(key).chat.completions.create(self._mid(t, model), **kw)

    @staticmethod
    def _calls(msg: Any) -> list[ToolCall]:
        return [
            ToolCall(tc.id, tc.function.name, tc.function.arguments, i)
            for i, tc in enumerate(getattr(msg, "tool_calls", None) or [])
        ]

    def tools(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": TOOLS_PROMPT}]
        r = self._call(t, messages=msgs, tools=OPENAI_TOOLS)
        msg = r.choices[0].message
        return self._calls(msg), (msgs, msg), trim(r)

    def tools_roundtrip(self, t: Target, state, calls: list[ToolCall]):
        msgs, msg = state
        r = self._call(
            t, messages=[*msgs, msg, *_oai_tool_result_msgs(calls)], tools=OPENAI_TOOLS
        )
        return r.choices[0].message.content, trim(r)

    def stream_tools(self, t: Target):
        msgs: list[Any] = [{"role": "user", "content": TOOLS_PROMPT}]
        deltas: list[dict[str, Any]] = []
        acc: dict[int, dict[str, Any]] = {}
        usage = None
        # aisuite passes OpenAI chunks through and ships no accumulator, so this joins them by hand.
        for chunk in self._call(t, messages=msgs, tools=OPENAI_TOOLS, stream=True):
            if getattr(chunk, "usage", None):
                usage = chunk.usage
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
        self.last_stream_usage = openai_usage(usage)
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

    def _reasoning_fields(self, msg: Any) -> dict[str, Any]:
        extra = getattr(msg, "model_extra", None) or {}
        return {
            "reasoning_text": getattr(msg, "reasoning_content", None),
            "field": "message.reasoning_content (aisuite fills it only from <think> tags)",
            "untyped_model_extra_reasoning_chars": len(extra.get("reasoning") or ""),
            "signature_present": "signature"
            in json.dumps(extra.get("reasoning_details") or [], default=str),
        }

    def reasoning(self, t: Target):
        r = self._call(
            t,
            messages=[{"role": "user", "content": REASONING_PROMPT}],
            reasoning_effort="low",
            max_tokens=REASONING_MAX_TOKENS,
        )
        self.last_usage = openai_usage(r.usage)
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
        calls = self._calls(msg)
        info = {**self._reasoning_fields(msg), "calls": calls}

        def turn2():
            r2 = self._call(
                t, messages=[*msgs, msg, *_oai_tool_result_msgs(calls)], **kw
            )
            m2 = r2.choices[0].message
            return (
                m2.content,
                trim(r2),
                len(self._reasoning_fields(m2)["reasoning_text"] or ""),
            )

        return info, turn2, trim(r1)

    def structured(self, t: Target):
        # aisuite has no structured-output API; response_format is passed through untouched.
        rf = {
            "type": "json_schema",
            "json_schema": {
                "name": "Plan",
                "schema": strict_schema(Plan),
                "strict": True,
            },
        }
        r = self._call(
            t,
            messages=[{"role": "user", "content": STRUCTURED_PROMPT}],
            response_format=rf,
        )
        return r.choices[0].message.content, trim(r)

    def image(self, t: Target):
        msgs = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": IMAGE_PROMPT},
                    {"type": "image_url", "image_url": {"url": PNG_DATA_URL}},
                ],
            }
        ]
        r = self._call(t, messages=msgs)
        return r.choices[0].message.content, trim(r)

    def err_bad_model(self, t: Target):
        self._call(
            t, model=BAD_MODEL, messages=[{"role": "user", "content": ERROR_PROMPT}]
        )

    def err_bad_key(self, t: Target):
        self._call(t, key=BAD_KEY, messages=[{"role": "user", "content": ERROR_PROMPT}])


# ====================================================================== openai SDK control


def _control_cls() -> type:
    from E_adapters import OpenAISDKControl

    class OpenAIControlX(OpenAISDKControl):
        """E_adapters' control plus usage capture and the error cases."""

        name = "openai-sdk"
        routes = {"openrouter": "openai.OpenAI(base_url=OpenRouter) (control)"}

        def __init__(self) -> None:
            super().__init__()
            self.last_usage = None
            self.last_stream_usage = None

        def reasoning(self, t: Target):
            orig = self._call
            captured: list[Any] = []

            def spy(t2: Target, **kw: Any) -> Any:
                r = orig(t2, **kw)
                captured.append(r)
                return r

            self._call = spy  # type: ignore[method-assign]
            try:
                out = super().reasoning(t)
            finally:
                self._call = orig  # type: ignore[method-assign]
            self.last_usage = openai_usage(captured[-1].usage) if captured else None
            return out

        def stream_tools(self, t: Target):
            # The E control does not ask for stream usage; record that it arrives anyway.
            usage = None
            orig = self._call

            def spy(t2: Target, **kw: Any) -> Any:
                nonlocal usage
                for chunk in orig(t2, **kw):
                    if getattr(chunk, "usage", None):
                        usage = chunk.usage
                    yield chunk

            self._call = spy  # type: ignore[method-assign]
            try:
                out = super().stream_tools(t)
            finally:
                self._call = orig  # type: ignore[method-assign]
            self.last_stream_usage = openai_usage(usage)
            return out

        def err_bad_model(self, t: Target):
            self.client.chat.completions.create(
                model=BAD_MODEL, messages=[{"role": "user", "content": ERROR_PROMPT}]
            )

        def err_bad_key(self, t: Target):
            from openai import OpenAI

            OpenAI(base_url=OR_BASE, api_key=BAD_KEY).chat.completions.create(
                model=t.model, messages=[{"role": "user", "content": ERROR_PROMPT}]
            )

    return OpenAIControlX


ADAPTERS = {
    "langchain": LangChainAdapter,
    "llamaindex": LlamaIndexAdapter,
    "strands": StrandsAdapter,
    "instructor": InstructorAdapter,
    "ai": VercelAIAdapter,
    "aisuite": AISuiteAdapter,
    "openai-sdk": _control_cls,
}

LIB_DISTS = {
    "langchain": "langchain-core",
    "llamaindex": "llama-index-core",
    "strands": "strands-agents",
    "instructor": "instructor",
    "ai": "ai",
    "aisuite": "aisuite",
    "openai-sdk": "openai",
}

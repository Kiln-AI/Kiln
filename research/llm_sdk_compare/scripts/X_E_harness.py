"""Extension of the E harness: the same cases through six more libraries (see X_E_adapters.py).

Usage (from research/llm_sdk_compare/):
    .venvs/harness_x/bin/python scripts/X_E_harness.py run --lib langchain --out data/X_E_parts/langchain.json
    .venvs/harness_x_aisuite/bin/python scripts/X_E_harness.py run --lib aisuite --out data/X_E_parts/aisuite.json
    .venvs/harness_x/bin/python scripts/X_E_harness.py probes      # -> data/X_E_probes.json
    .venvs/harness_x/bin/python scripts/X_E_harness.py merge       # -> data/X_E_results.json
    .venvs/harness_x/bin/python scripts/X_E_harness.py report      # markdown matrix on stdout

aisuite needs its own venv: it pins openai<2, the others need openai>=2/3.

Cases 1-5 are E_harness's own runners, imported unchanged. This file adds:
- 6_usage: the library's typed usage from the case-3 reasoning call (Instructor: from the case-4
  structured call) against the usage OpenRouter put in the HTTP response body. PASS when input and
  output tokens match the wire; the detail says whether reasoning tokens and cost were surfaced.
- 6b_stream_usage: usage the library exposes after the case-2 stream. PASS when input and output
  tokens are both > 0 (no wire ground truth for streams: the response recorder skips SSE bodies).
- 7a_err_bad_model / 7b_err_bad_key: a call with an unknown model id and one with an invalid key.
  PASS when an exception is raised and the HTTP status is a typed attribute of the raised exception;
  "P chain" when it is only reachable through __cause__/__context__; FAIL when it is only in the
  message text or nowhere. Run once per library and route (model label gpt-5.4-mini).
- NA: the adapter raised X_E_adapters.NotExpressible, the library has no API for the case.
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import re
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import E_harness
from E_common import (
    OPENROUTER_MODELS,
    StepResult,
    Target,
    install_http_recorder,
    now,
    record_mark,
    records_since,
)

ROOT = Path(__file__).resolve().parent.parent
PARTS = ROOT / "data" / "X_E_parts"
ROUTES = ("openrouter", "oai_compat", "oai_compat_chat")
X_TARGETS = [Target(r, lbl, mid) for r in ROUTES for lbl, mid in OPENROUTER_MODELS]
ERROR_MODEL_LABEL = "gpt-5.4-mini"

X_CASES = [
    *E_harness.CASES,
    "6_usage",
    "6b_stream_usage",
    "7a_err_bad_model",
    "7b_err_bad_key",
]

# ---------------------------------------------------------------- response-body recorder
# E_common's recorder keeps request bodies only. Usage grading needs what OpenRouter returned,
# so non-streamed JSON response bodies (usage and error objects only) are kept here as well.

_RESP_LOCK = threading.Lock()
_RESPS: list[dict[str, Any]] = []


def _keep_response(request: Any, resp: Any, streamed: bool) -> None:
    if "openrouter.ai" not in request.url.host or streamed:
        return
    try:
        body = json.loads(resp.content or b"{}")
    except Exception:
        return
    if not isinstance(body, dict):
        return
    with _RESP_LOCK:
        _RESPS.append(
            {
                "url": f"{request.url.host}{request.url.path}",
                "status": resp.status_code,
                "usage": body.get("usage"),
                "error": body.get("error"),
            }
        )


def install_response_recorder() -> None:
    import httpx

    mods: list[Any] = [httpx]
    try:
        import httpx2  # type: ignore[import-not-found]

        mods.append(httpx2)
    except ImportError:
        pass
    for mod in mods:
        orig_send, orig_asend = mod.Client.send, mod.AsyncClient.send

        def send(
            self: Any, request: Any, *a: Any, _o: Any = orig_send, **kw: Any
        ) -> Any:
            resp = _o(self, request, *a, **kw)
            _keep_response(request, resp, bool(kw.get("stream")))
            return resp

        async def asend(
            self: Any, request: Any, *a: Any, _o: Any = orig_asend, **kw: Any
        ) -> Any:
            resp = await _o(self, request, *a, **kw)
            _keep_response(request, resp, bool(kw.get("stream")))
            return resp

        mod.Client.send = send
        mod.AsyncClient.send = asend


def resp_mark() -> int:
    with _RESP_LOCK:
        return len(_RESPS)


def resps_since(mark: int) -> list[dict[str, Any]]:
    with _RESP_LOCK:
        return list(_RESPS[mark:])


# ---------------------------------------------------------------- adapter proxy


class UsageWindow:
    """Wraps an adapter so the response bodies of its usage-source call are kept for case 6."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.wire: list[dict[str, Any]] = []
        self.source = getattr(inner, "usage_source", "reasoning")
        self.stream_na = False

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._inner, name)
        if name == "stream_tools":

            def stream_wrapped(*a: Any, **kw: Any) -> Any:
                try:
                    return attr(*a, **kw)
                except Exception as e:
                    self.stream_na = type(e).__name__ == "NotExpressible"
                    raise

            return stream_wrapped
        if name != self.source:
            return attr

        def wrapped(*a: Any, **kw: Any) -> Any:
            m = resp_mark()
            try:
                return attr(*a, **kw)
            finally:
                self.wire = resps_since(m)

        return wrapped


# ---------------------------------------------------------------- new case runners


def _wire_usage(u: dict[str, Any]) -> dict[str, Any]:
    """Normalise chat-completions or Responses-API usage from the response body."""
    inp = u.get("prompt_tokens", u.get("input_tokens"))
    out = u.get("completion_tokens", u.get("output_tokens"))
    det = u.get("completion_tokens_details") or u.get("output_tokens_details") or {}
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "reasoning_tokens": det.get("reasoning_tokens"),
        "cost": u.get("cost"),
    }


def run_usage(ad: UsageWindow, t: Target) -> dict[str, tuple[StepResult, Any, list]]:
    out: dict[str, tuple[StepResult, Any, list]] = {}
    lib = getattr(ad._inner, "last_usage", None)
    wire_rows = [r for r in ad.wire if r.get("usage")]
    if lib is None and not wire_rows:
        out["6_usage"] = (
            StepResult(
                "SKIPPED", {"reason": f"no usage-source call ({ad.source}) ran"}
            ),
            None,
            [],
        )
    elif lib is None:
        out["6_usage"] = (
            StepResult(
                "FAIL",
                {
                    "reason": "library exposed no usage",
                    "wire": _wire_usage(wire_rows[-1]["usage"]),
                },
            ),
            None,
            [],
        )
    else:
        wire = _wire_usage(wire_rows[-1]["usage"]) if wire_rows else None
        raw = lib.pop("raw", None)
        detail: dict[str, Any] = {
            "source_case": ad.source,
            "library": lib,
            "wire": wire,
        }
        if wire is None and isinstance(raw, dict):
            # The library only streams, so no JSON body was captured; its own unmodified copy
            # of the provider's usage payload stands in as ground truth.
            wire = _wire_usage(raw)
            detail["wire"], detail["wire_source"] = (
                wire,
                "library raw usage passthrough (streamed)",
            )
        if wire is None:
            # The library streamed internally, so there is no JSON body to compare with.
            ok = bool(lib.get("input_tokens")) and bool(lib.get("output_tokens"))
            status = "PASS" if ok else "FAIL"
            detail["unverified"] = (
                "no non-streamed response body captured; checked > 0 only"
            )
            detail["cost_surfaced"] = lib.get("cost") is not None
        else:
            match = (
                lib.get("input_tokens") == wire["input_tokens"]
                and lib.get("output_tokens") == wire["output_tokens"]
            )
            status = "PASS" if match else "FAIL"
            detail["tokens_match_wire"] = match
            detail["wire_reasoning_tokens"] = wire["reasoning_tokens"]
            detail["reasoning_tokens_surfaced"] = (
                lib.get("reasoning_tokens") == wire["reasoning_tokens"]
                if wire["reasoning_tokens"]
                else None
            )
            detail["cost_surfaced"] = lib.get("cost") is not None
        out["6_usage"] = (StepResult(status, detail), None, [])

    su = getattr(ad._inner, "last_stream_usage", None)
    if su:
        su = {k: v for k, v in su.items() if k != "raw"}
    if ad.stream_na:
        out["6b_stream_usage"] = (
            StepResult("NA", {"reason": "case 2 is not expressible"}),
            None,
            [],
        )
    elif su is None:
        out["6b_stream_usage"] = (
            StepResult("FAIL", {"reason": "no usage exposed after the case-2 stream"}),
            None,
            [],
        )
    else:
        ok = bool(su.get("input_tokens")) and bool(su.get("output_tokens"))
        out["6b_stream_usage"] = (
            StepResult("PASS" if ok else "FAIL", {"library": su}),
            None,
            [],
        )
    return out


def _status_attr(e: BaseException) -> int | None:
    for obj in (e, getattr(e, "response", None), getattr(e, "http_context", None)):
        if obj is None:
            continue
        for attr in ("status_code", "status", "http_status", "code"):
            v = getattr(obj, attr, None)
            if isinstance(v, int) and 100 <= v < 600:
                return v
    return None


def grade_error(
    e: BaseException, wire: list[dict[str, Any]]
) -> tuple[str, dict[str, Any]]:
    chain: list[BaseException] = []
    cur: BaseException | None = e
    while cur is not None and len(chain) < 6 and cur not in chain:
        chain.append(cur)
        cur = cur.__cause__ or cur.__context__
    top_status = _status_attr(e)
    chain_status = next((s for s in map(_status_attr, chain[1:]) if s), None)
    wire_err = next(
        (r for r in reversed(wire) if r.get("error") or r["status"] >= 400), None
    )
    wire_msg = ""
    if wire_err and isinstance(wire_err.get("error"), dict):
        wire_msg = str(wire_err["error"].get("message") or "")
    msg = str(e)
    detail = {
        "exception": f"{type(e).__module__}.{type(e).__qualname__}",
        "chain": [f"{type(x).__module__}.{type(x).__qualname__}" for x in chain],
        "status_on_exception": top_status,
        "status_in_chain_only": chain_status if not top_status else None,
        "wire_status": wire_err["status"] if wire_err else None,
        "wire_message": wire_msg[:160],
        "message_has_wire_text": bool(wire_msg) and wire_msg[:40] in msg,
        "message_head": msg[:240],
    }
    if top_status:
        return "PASS", detail
    if chain_status:
        detail["grade_note"] = "chain"
        return "PASS", detail
    return "FAIL", detail


def run_errors(ad: UsageWindow, t: Target) -> dict[str, tuple[StepResult, Any, list]]:
    out: dict[str, tuple[StepResult, Any, list]] = {}
    for case, fn_name in (
        ("7a_err_bad_model", "err_bad_model"),
        ("7b_err_bad_key", "err_bad_key"),
    ):
        fn = getattr(ad, fn_name, None)
        mark, rmark, t0 = record_mark(), resp_mark(), now()
        if fn is None:
            out[case] = (
                StepResult("NA", {"reason": "adapter has no error case"}),
                None,
                [],
            )
            continue
        try:
            fn(t)
            status, detail, err = "FAIL", {"reason": "no exception raised"}, None
        except Exception as e:  # noqa: BLE001 - the exception is the thing under test
            status, detail = grade_error(e, resps_since(rmark))
            err = f"{type(e).__name__}: {str(e)[:300]}"
        http = records_since(mark)
        detail["n_http_requests"] = len(http)
        out[case] = (StepResult(status, detail, err, now() - t0), None, http)
    return out


X_GROUPS = [
    *E_harness.GROUPS,
    (("6_usage", "6b_stream_usage"), run_usage),
    (("7a_err_bad_model", "7b_err_bad_key"), run_errors),
]

# ---------------------------------------------------------------- main


def scrub_ids(text: str) -> str:
    """OpenRouter error bodies echo the account's user id; keep it out of the saved files."""
    return re.sub(r"user_[A-Za-z0-9]{16,}", "user_<redacted>", text)


def _na_fix(rows: list[dict[str, Any]]) -> None:
    """Turn NotExpressible errors (and the round-trip they block) into NA rows."""
    by_case = {r["case"]: r for r in rows}
    for r in rows:
        if r["error"] and r["error"].startswith("NotExpressible"):
            r["status"] = "NA"
            r["detail"] = {"reason": r["error"].split(": ", 1)[-1]}
            r["error"] = None
    for parent, child in (
        ("1_parallel_tools", "1b_tool_roundtrip"),
        ("2_stream_tools", "2b_stream_roundtrip"),
    ):
        if by_case.get(parent, {}).get("status") == "NA" and child in by_case:
            by_case[child]["status"] = "NA"
            by_case[child]["detail"] = {"reason": "depends on " + parent}


def cmd_run(a: argparse.Namespace) -> None:
    from X_E_adapters import ADAPTERS, LIB_DISTS

    install_http_recorder()
    install_response_recorder()
    E_harness.LIB_DISTS.update(LIB_DISTS)  # E_harness.row() looks versions up here
    inner = ADAPTERS[a.lib]()
    if isinstance(inner, type):
        inner = inner()
    ad = UsageWindow(inner)
    routes = set(a.routes.split(",")) if a.routes else None
    models = set(a.models.split(",")) if a.models else None
    cases = set(a.cases.split(",")) if a.cases else None
    rows: list[dict[str, Any]] = []
    for t in X_TARGETS:
        if (routes and t.route not in routes) or (models and t.label not in models):
            continue
        if t.route not in inner.routes:
            reason = getattr(inner, "no_route_reason", {}).get(t.route)
            if reason:
                for c in X_CASES:
                    rows.append(
                        E_harness.row(
                            a.lib, t, c, StepResult("NA", {"reason": reason}), None, []
                        )
                    )
            continue
        ad.wire, ad.stream_na = [], False
        inner.last_usage = inner.last_stream_usage = None
        for case_names, fn in X_GROUPS:
            if cases and not (set(case_names) & cases):
                continue
            if case_names[0].startswith("7") and t.label != ERROR_MODEL_LABEL:
                continue
            print(f"[{a.lib}] {t.route}/{t.label} {case_names[0]} ...", flush=True)
            try:
                results = fn(ad, t)
            except Exception as e:  # a runner bug must not lose the other groups
                results = {
                    c: (
                        StepResult(
                            "ERROR",
                            {"traceback_tail": traceback.format_exc()[-600:]},
                            f"runner: {e}",
                        ),
                        None,
                        [],
                    )
                    for c in case_names
                }
            group_rows = []
            for c, (r, att, http) in results.items():
                row = E_harness.row(a.lib, t, c, r, att, http)
                row["route_impl"] = inner.routes[t.route]
                group_rows.append(row)
            _na_fix(group_rows)
            for row in group_rows:
                print(
                    f"    {row['case']}: {row['status']} "
                    f"{('- ' + row['error'][:200]) if row['error'] else ''}",
                    flush=True,
                )
            rows.extend(group_rows)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(scrub_ids(json.dumps(rows, indent=1, default=str)))
    print(f"wrote {len(rows)} rows to {out}")


def cmd_probes(_: argparse.Namespace) -> None:
    """Follow-ups that explain matrix cells; see X_E_harness.md."""
    from X_E_adapters import InstructorAdapter, LlamaIndexAdapter, StrandsAdapter

    install_http_recorder()
    install_response_recorder()
    res: dict[str, Any] = {}

    def body_keys(mark: int) -> list[dict[str, Any]]:
        return [
            {
                k: v
                for k, v in r["body"].items()
                if k
                in (
                    "reasoning",
                    "reasoning_effort",
                    "response_format",
                    "tool_choice",
                    "max_tokens",
                    "max_completion_tokens",
                    "parallel_tool_calls",
                    "stream_options",
                )
            }
            for r in records_since(mark)
        ]

    # 1. Instructor's other structured modes, to show what each puts on the wire.
    ins = InstructorAdapter()
    res["instructor_modes"] = []
    for route, mode in (
        ("oai_compat", "JSON_SCHEMA"),
        ("openrouter", "OPENROUTER_STRUCTURED_OUTPUTS"),
        ("oai_compat", "TOOLS_STRICT"),
    ):
        for lbl, mid in OPENROUTER_MODELS:
            mark = record_mark()
            try:
                ins.structured_mode(Target(route, lbl, mid), mode)
                ok, err = True, None
            except Exception as e:
                ok, err = False, f"{type(e).__name__}: {str(e)[:200]}"
            res["instructor_modes"].append(
                {
                    "route": route,
                    "mode": mode,
                    "model": lbl,
                    "ok": ok,
                    "error": err,
                    "wire": body_keys(mark),
                }
            )

    # 2. LlamaIndex: reasoning_effort only reaches the wire for model names in O1_MODELS.
    li = LlamaIndexAdapter()
    res["llamaindex_reasoning_effort"] = []
    for name in ("gpt-5-mini", "openai/gpt-5.4-mini"):
        llm = li._llm(Target("oai_compat", name, name), effort="low")
        kw = llm._get_model_kwargs()
        res["llamaindex_reasoning_effort"].append(
            {
                "model": name,
                "reasoning_effort_in_request": kw.get("reasoning_effort"),
                "keys": sorted(kw),
            }
        )
    # The documented escape hatch: additional_kwargs={"extra_body": {...}}.
    from E_common import OR_KEY, REASONING_PROMPT
    from llama_index.core.base.llms.types import ChatMessage
    from llama_index.llms.openrouter import OpenRouter

    llm = OpenRouter(
        model="anthropic/claude-haiku-5.5",
        api_key=OR_KEY,
        max_tokens=4000,
        additional_kwargs={"extra_body": {"reasoning": {"effort": "low"}}},
    )
    mark = record_mark()
    r = llm.chat([ChatMessage(role="user", content=REASONING_PROMPT)])
    res["llamaindex_extra_body_reasoning"] = {
        "wire": body_keys(mark),
        "thinking_chars": sum(
            len(b.content or "")
            for b in r.message.blocks
            if type(b).__name__ == "ThinkingBlock"
        ),
        "default_parallel_tool_calls": "chat_with_tools(allow_parallel_tool_calls=False) by default -> force_single_tool_call",
    }

    # 3. Strands Agent loop: tool round trip with the agent executing tools itself.
    st = StrandsAdapter()
    res["strands_agent_roundtrip"] = []
    for lbl, mid in OPENROUTER_MODELS:
        try:
            res["strands_agent_roundtrip"].append(
                {
                    "model": lbl,
                    **st.agent_roundtrip_probe(Target("oai_compat", lbl, mid)),
                }
            )
        except Exception as e:
            res["strands_agent_roundtrip"].append(
                {"model": lbl, "error": f"{type(e).__name__}: {str(e)[:300]}"}
            )

    # 4. ai on the Responses route: the default (store unset) replays history as item_reference ids,
    #    and reasoning text needs OutputParams(reasoning_summary=...).
    from X_E_adapters import VercelAIAdapter

    va = VercelAIAdapter()
    t = Target("oai_compat", "gpt-5.4-mini", "openai/gpt-5.4-mini")
    orig_params = va._params
    va._params = lambda effort=None, store=None: orig_params(effort, store=None)  # type: ignore[method-assign]
    calls, state, _ = va.tools(t)
    mark = record_mark()
    msgs, msg, tools = state
    m2 = va._run(
        va.ai.generate(
            va._model(t),
            [*msgs, msg, va._tool_msg(calls)],
            tools=tools,
            params=va._params(),
        )
    )
    res["ai_responses_default_store_roundtrip"] = {
        "turn2_text": m2.text,
        "turn2_provider_metadata": m2.provider_metadata,
        "input_item_types": [
            i.get("type", i.get("role"))
            for i in records_since(mark)[-1]["body"].get("input", [])
        ],
        "raised": False,
    }
    va._params = orig_params  # type: ignore[method-assign]
    p = va.ai.InferenceRequestParams(
        reasoning=va.ai.ReasoningParams(effort="low"),
        output=va.ai.OutputParams(max_tokens=4000, reasoning_summary="auto"),
    ).with_provider_params(
        __import__("ai.providers.openai", fromlist=["OpenAIParams"]).OpenAIParams(
            store=False
        )
    )
    m3 = va._run(
        va.ai.generate(va._model(t), [va.ai.user_message(REASONING_PROMPT)], params=p)
    )
    res["ai_responses_reasoning_summary_auto"] = {
        "reasoning_chars": len(m3.reasoning or ""),
        "answer": m3.text,
    }

    (ROOT / "data" / "X_E_probes.json").write_text(
        scrub_ids(json.dumps(res, indent=1, default=str))
    )
    print(json.dumps(res, indent=1, default=str)[:6000])


def cmd_merge(_: argparse.Namespace) -> None:
    rows: list[dict[str, Any]] = []
    for p in sorted(PARTS.glob("*.json")):
        rows.extend(json.loads(p.read_text()))
    # aisuite's OpenRouter provider declares streaming unsupported; count that as U, not a crash.
    unsupported = {
        (r["library"], r["route"], r["model_label"])
        for r in rows
        if r["case"] == "2_stream_tools"
        and "does not support streaming" in (r["error"] or "")
    }
    for r in rows:
        if (r["library"], r["route"], r["model_label"]) in unsupported and r[
            "case"
        ] in ("2_stream_tools", "2b_stream_roundtrip", "6b_stream_usage"):
            r["status"] = "UNSUPPORTED"
    versions = {r["library"]: r["library_version"] for r in rows}
    deps = {}
    for dep in (
        "langchain",
        "langchain-openai",
        "langchain-openrouter",
        "openrouter",
        "llama-index-llms-openrouter",
        "llama-index-llms-openai-like",
        "llama-index-llms-openai",
        "openai",
        "httpx",
        "pydantic",
    ):
        try:
            deps[dep] = md.version(dep)
        except md.PackageNotFoundError:
            pass
    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": sys.version.split()[0],
        "versions": versions,
        "deps_harness_x_venv": deps,
        "cases": X_CASES,
        "rows": rows,
    }
    (ROOT / "data" / "X_E_results.json").write_text(
        json.dumps(out, indent=1, default=str)
    )
    print(f"merged {len(rows)} rows")


SHORT = {
    "PASS": "P",
    "FAIL": "**F**",
    "ERROR": "**E**",
    "UNSUPPORTED": "U",
    "SKIPPED": "skip",
    "NA": "n.a.",
}
COLS = [
    ("1_parallel_tools", "1 tools"),
    ("1b_tool_roundtrip", "1b rt"),
    ("2_stream_tools", "2 stream"),
    ("2b_stream_roundtrip", "2b rt"),
    ("3_reasoning", "3 reason"),
    ("3b_thinking_tool_multiturn", "3b think+tool"),
    ("4_structured", "4 schema"),
    ("5_image", "5 image"),
    ("6_usage", "6 usage"),
    ("6b_stream_usage", "6b stream usage"),
    ("7a_err_bad_model", "7a bad model"),
    ("7b_err_bad_key", "7b bad key"),
]


def cell(r: dict[str, Any]) -> str:
    s = SHORT.get(r["status"], r["status"])
    d = r["detail"] or {}
    if r["case"] == "3b_thinking_tool_multiturn" and r["status"] == "PASS":
        first = (r.get("http_requests") or [{}])[0].get("body", "")
        if '"reasoning' not in first:
            s += " (no thinking sent)"
        else:
            last = (r.get("http_requests") or [{}])[-1].get("body", "")
            if "responses" in r.get("endpoints", []):
                # Responses API: replay is a reasoning input item carrying encrypted_content or a signature.
                replayed = '"type": "reasoning"' in last and (
                    "encrypted_content" in last or "signature" in last
                )
                s += " r+" if replayed else " r-"
            else:
                s += (
                    " r+"
                    if (d.get("turn2_request_echo") or {}).get("has_reasoning_details")
                    else " r-"
                )
    if (
        r["case"] == "3_reasoning"
        and r["status"] == "FAIL"
        and not d.get("request_reasoning_params")
    ):
        s += " (knob dropped)"
    if (
        r["case"] == "2_stream_tools"
        and r["status"] == "PASS"
        and d.get("multi_fragment_args")
    ):
        s += " frag"
    if r["case"] == "4_structured" and r["status"] == "PASS":
        mode = d.get("mode_on_wire", "")
        first = (r.get("http_requests") or [{}])[-1].get("body", "")
        if (
            mode == "prompt_only/unknown"
            and '"format": {"type": "json_schema"' in first
        ):
            mode = "response_format=json_schema"
        if "tool_forcing" in mode and '"tools"' not in first:
            mode = "prompt_only/unknown"  # tool_choice sent with no tools: schema went in the prompt
        s += " " + {
            "response_format=json_schema": "js",
            "prompt_only/unknown": "prompt",
        }.get(mode, "tool" if "tool_forcing" in mode else mode)
    if r["case"] == "6_usage" and r["status"] == "PASS":
        if d.get("unverified"):
            s += " unv"
        if d.get("reasoning_tokens_surfaced") is False:
            s += " -rt"
        if not d.get("cost_surfaced"):
            s += " -cost"
    if (
        r["case"].startswith("7")
        and r["status"] == "PASS"
        and d.get("grade_note") == "chain"
    ):
        s += " chain"
    if r["case"].startswith("7") and d.get("n_http_requests", 0) > 1:
        s += f" x{d['n_http_requests']}"
    if "responses" in r.get("endpoints", []):
        s += " (resp-API)"
    if r.get("retries"):
        s += f" retry{r['retries']}"
    return s


def cmd_report(_: argparse.Namespace) -> None:
    data = json.loads((ROOT / "data" / "X_E_results.json").read_text())
    rows = data["rows"]
    grid: dict[tuple[str, str, str], dict[str, dict[str, Any]]] = {}
    na_routes: dict[tuple[str, str], str] = {}
    for r in rows:
        if "route_impl" not in r:  # the library has no code path for this route
            na_routes[(r["library"], r["route"])] = r["detail"].get("reason", "")
        grid.setdefault((r["library"], r["route"], r["model_label"]), {})[r["case"]] = r
    print(
        "Versions: "
        + ", ".join(f"{k} {v}" for k, v in data["versions"].items())
        + f"; Python {data['python']}\n"
    )
    print("| library | route | model | " + " | ".join(c[1] for c in COLS) + " |")
    print("|---|---|---|" + "---|" * len(COLS))
    for (lib, route, model), cases in grid.items():
        if (lib, route) in na_routes:
            continue
        cells = [cell(cases[c]) if c in cases else "-" for c, _ in COLS]
        print(f"| {lib} | {route} | {model} | " + " | ".join(cells) + " |")
    print()
    for (lib, route), reason in sorted(na_routes.items()):
        if (lib, route, OPENROUTER_MODELS[0][0]) in grid:
            print(f"- `{lib}` / `{route}`: **n.a.** - {reason}")


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--lib", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--routes")
    r.add_argument("--models")
    r.add_argument("--cases")
    sub.add_parser("merge")
    sub.add_parser("report")
    sub.add_parser("probes")
    a = p.parse_args()
    {"run": cmd_run, "merge": cmd_merge, "report": cmd_report, "probes": cmd_probes}[
        a.cmd
    ](a)


if __name__ == "__main__":
    main()

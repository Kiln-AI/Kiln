"""Practical test harness: identical cases through litellm, any-llm and pydantic-ai (direct API).

Usage (from research/llm_sdk_compare/):
    .venvs/harness/bin/python scripts/E_harness.py run --lib litellm --out data/E_parts/litellm.json
    .venvs/harness/bin/python scripts/E_harness.py merge     # -> data/E_results.json

Optional filters for `run`: --routes openrouter,oai_compat  --models claude-haiku-5.5  --cases 4_structured

Each library runs in its own process so the httpx recorder (see E_common.install_http_recorder)
only ever sees one library's traffic. Cases run once; a transient error (429/5xx/timeout) gets
one retry, and the retry is recorded.
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import os
import sys
import time
import traceback
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).parent))

os.environ.setdefault(
    "LITELLM_LOCAL_MODEL_COST_MAP", "True"
)  # skip litellm's import-time GitHub fetch

from E_common import (
    CASES,
    CF_BASE,
    CF_KEY,
    TARGETS,
    StepResult,
    Target,
    echoed_reasoning_in_body,
    grade_image,
    grade_roundtrip_text,
    grade_structured,
    grade_tool_calls,
    install_http_recorder,
    is_transient,
    now,
    parse_args,
    record_mark,
    records_since,
    structured_mode_from_body,
)

ROOT = Path(__file__).resolve().parent.parent
PARTS = ROOT / "data" / "E_parts"
LIB_DISTS = {
    "litellm": "litellm",
    "any-llm": "any-llm-sdk",
    "pydantic-ai": "pydantic-ai-slim",
    "openai-sdk": "openai",
}

# ---------------------------------------------------------------- preflight


def preflight() -> dict[str, tuple[str, str]]:
    """Return {route: (status, reason)} for routes that cannot run at all."""
    out: dict[str, tuple[str, str]] = {}
    for route, env in (
        ("openai", "OPENAI_API_KEY"),
        ("anthropic", "ANTHROPIC_API_KEY"),
        ("gemini", "GEMINI_API_KEY"),
    ):
        if not os.environ.get(env):
            out[route] = (
                "SKIPPED",
                f"no {env} in environment (no direct key available)",
            )
    try:
        import boto3

        rt = boto3.client("bedrock-runtime", region_name="us-east-1")
        rt.converse(
            modelId="us.amazon.nova-lite-v1:0",
            messages=[{"role": "user", "content": [{"text": "hi"}]}],
            inferenceConfig={"maxTokens": 5},
        )
    except Exception as e:
        out["bedrock"] = (
            "BLOCKED",
            f"preflight Converse failed: {type(e).__name__}: {str(e)[:200]}",
        )
    try:
        import httpx

        r = httpx.post(
            f"{CF_BASE}/chat/completions",
            headers={"Authorization": f"Bearer {CF_KEY}"},
            json={
                "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 5,
            },
            timeout=30,
        )
        if r.status_code != 200:
            out["cloudflare"] = (
                "BLOCKED",
                f"preflight HTTP {r.status_code}: {r.text[:160]}",
            )
    except Exception as e:
        out["cloudflare"] = (
            "BLOCKED",
            f"preflight failed: {type(e).__name__}: {str(e)[:200]}",
        )
    return out


# ---------------------------------------------------------------- retry / error helpers

UNSUPPORTED_ERRORS = (
    "UnsupportedParamsError",
    "UnsupportedParameterError",
    "NotImplementedError",
    "UnsupportedCapability",
)


class Attempted:
    def __init__(self) -> None:
        self.attempts = 0
        self.transient: list[str] = []


def with_retry(fn: Callable[[], Any], att: Attempted) -> Any:
    try:
        att.attempts += 1
        return fn()
    except Exception as e:
        if not is_transient(e):
            raise
        att.transient.append(f"{type(e).__name__}: {str(e)[:200]}")
        time.sleep(5)
        att.attempts += 1
        return fn()


def error_result(e: BaseException, latency: float | None) -> StepResult:
    name = type(e).__name__
    status = "UNSUPPORTED" if any(u in name for u in UNSUPPORTED_ERRORS) else "ERROR"
    return StepResult(
        status,
        {"traceback_tail": traceback.format_exc()[-600:]},
        f"{name}: {str(e)[:600]}",
        latency,
    )


def last_body(mark: int) -> dict[str, Any]:
    recs = records_since(mark)
    return recs[-1]["body"] if recs else {}


# ---------------------------------------------------------------- case runners


def run_tools(ad: Any, t: Target) -> dict[str, tuple[StepResult, Attempted, list]]:
    out: dict[str, tuple[StepResult, Attempted, list]] = {}
    att, mark, t0 = Attempted(), record_mark(), now()
    try:
        calls, state, raw = with_retry(lambda: ad.tools(t), att)
        status, detail = grade_tool_calls(calls)
        out["1_parallel_tools"] = (
            StepResult(status, detail, None, now() - t0, raw),
            att,
            records_since(mark),
        )
    except Exception as e:
        out["1_parallel_tools"] = (
            error_result(e, now() - t0),
            att,
            records_since(mark),
        )
        out["1b_tool_roundtrip"] = (
            StepResult("SKIPPED", {"reason": "case 1 errored"}),
            Attempted(),
            [],
        )
        return out
    if not calls:
        out["1b_tool_roundtrip"] = (
            StepResult("SKIPPED", {"reason": "no tool calls to answer"}),
            Attempted(),
            [],
        )
        return out
    att2, mark2, t1 = Attempted(), record_mark(), now()
    try:
        text, raw2 = with_retry(lambda: ad.tools_roundtrip(t, state, calls), att2)
        status, detail = grade_roundtrip_text(text)
        out["1b_tool_roundtrip"] = (
            StepResult(status, detail, None, now() - t1, raw2),
            att2,
            records_since(mark2),
        )
    except Exception as e:
        out["1b_tool_roundtrip"] = (
            error_result(e, now() - t1),
            att2,
            records_since(mark2),
        )
    return out


def grade_stream(
    deltas: list[dict[str, Any]], calls: list[Any]
) -> tuple[str, dict[str, Any]]:
    status, detail = grade_tool_calls(calls)
    by_index: dict[Any, dict[str, Any]] = defaultdict(
        lambda: {"ids": [], "names": [], "frags": []}
    )
    for d in deltas:
        slot = by_index[d.get("index")]
        if d.get("id"):
            slot["ids"].append(d["id"])
        if d.get("name"):
            slot["names"].append(d["name"])
        if d.get("args"):
            slot["frags"].append(d["args"])
    manual = {}
    for idx, slot in by_index.items():
        joined = "".join(slot["frags"])
        ok, _ = parse_args(joined)
        manual[str(idx)] = {
            "n_arg_fragments": len(slot["frags"]),
            "distinct_ids": sorted(set(slot["ids"])),
            "name": "".join(slot["names"])
            if len(set(slot["names"])) > 1
            else (slot["names"][0] if slot["names"] else None),
            "manual_join_valid_json": ok,
        }
    acc_ids = {c.id for c in calls}
    delta_ids = {i for m in manual.values() for i in m["distinct_ids"]}
    detail.update(
        {
            "n_delta_events": len(deltas),
            "per_index": manual,
            "distinct_indexes": len(by_index),
            "multi_fragment_args": any(
                m["n_arg_fragments"] > 1 for m in manual.values()
            ),
            "ids_consistent": bool(acc_ids)
            and acc_ids <= delta_ids
            and all(len(m["distinct_ids"]) <= 1 for m in manual.values()),
        }
    )
    ok = (
        status == "PASS"
        and len(deltas) >= len(calls)
        and detail["distinct_indexes"] == len(calls)
        and all(m["manual_join_valid_json"] for m in manual.values())
        and detail["ids_consistent"]
    )
    return ("PASS" if ok else "FAIL"), detail


def run_stream(ad: Any, t: Target) -> dict[str, tuple[StepResult, Attempted, list]]:
    out: dict[str, tuple[StepResult, Attempted, list]] = {}
    att, mark, t0 = Attempted(), record_mark(), now()
    try:
        deltas, calls, state, raw = with_retry(lambda: ad.stream_tools(t), att)
        status, detail = grade_stream(deltas, calls)
        out["2_stream_tools"] = (
            StepResult(status, detail, None, now() - t0, raw),
            att,
            records_since(mark),
        )
    except Exception as e:
        out["2_stream_tools"] = (error_result(e, now() - t0), att, records_since(mark))
        out["2b_stream_roundtrip"] = (
            StepResult("SKIPPED", {"reason": "case 2 errored"}),
            Attempted(),
            [],
        )
        return out
    if not calls:
        out["2b_stream_roundtrip"] = (
            StepResult("SKIPPED", {"reason": "no tool calls to answer"}),
            Attempted(),
            [],
        )
        return out
    rt = getattr(ad, "stream_roundtrip", ad.tools_roundtrip)
    att2, mark2, t1 = Attempted(), record_mark(), now()
    try:
        text, raw2 = with_retry(lambda: rt(t, state, calls), att2)
        status, detail = grade_roundtrip_text(text)
        out["2b_stream_roundtrip"] = (
            StepResult(status, detail, None, now() - t1, raw2),
            att2,
            records_since(mark2),
        )
    except Exception as e:
        out["2b_stream_roundtrip"] = (
            error_result(e, now() - t1),
            att2,
            records_since(mark2),
        )
    return out


def run_reasoning(ad: Any, t: Target) -> dict[str, tuple[StepResult, Attempted, list]]:
    out: dict[str, tuple[StepResult, Attempted, list]] = {}
    att, mark, t0 = Attempted(), record_mark(), now()
    try:
        info, raw = with_retry(lambda: ad.reasoning(t), att)
        text = info.get("reasoning_text")
        detail = {k: v for k, v in info.items() if k != "reasoning_text"}
        detail["reasoning_chars"] = len(text or "")
        detail["reasoning_head"] = (text or "")[:160]
        detail["answer_correct(6)"] = "6" in str(info.get("answer") or "")
        body = last_body(mark)
        detail["request_reasoning_params"] = {
            k: body.get(k)
            for k in ("reasoning", "reasoning_effort", "thinking")
            if k in body
        }
        out["3_reasoning"] = (
            StepResult("PASS" if text else "FAIL", detail, None, now() - t0, raw),
            att,
            records_since(mark),
        )
    except Exception as e:
        out["3_reasoning"] = (error_result(e, now() - t0), att, records_since(mark))

    att, mark, t0 = Attempted(), record_mark(), now()
    try:
        info, turn2, raw1 = with_retry(lambda: ad.thinking_tool(t), att)
        calls = info.pop("calls")
        rtext = info.pop("reasoning_text", None)
        detail = {
            **info,
            "turn1_reasoning_chars": len(rtext or ""),
            "turn1_n_calls": len(calls),
        }
        if not calls:
            out["3b_thinking_tool_multiturn"] = (
                StepResult(
                    "FAIL",
                    {**detail, "reason": "model did not call the tool in turn 1"},
                    None,
                    now() - t0,
                    raw1,
                ),
                att,
                records_since(mark),
            )
            return out
        mark2 = record_mark()
        text, raw2, turn2_reasoning_chars = with_retry(turn2, att)
        detail["turn2_text"] = (text or "")[:200]
        detail["turn2_reasoning_chars"] = turn2_reasoning_chars
        detail["turn2_request_echo"] = echoed_reasoning_in_body(last_body(mark2))
        status = "PASS" if (text or "").strip() else "FAIL"
        out["3b_thinking_tool_multiturn"] = (
            StepResult(status, detail, None, now() - t0, raw2),
            att,
            records_since(mark),
        )
    except Exception as e:
        out["3b_thinking_tool_multiturn"] = (
            error_result(e, now() - t0),
            att,
            records_since(mark),
        )
    return out


def run_structured(ad: Any, t: Target) -> dict[str, tuple[StepResult, Attempted, list]]:
    att, mark, t0 = Attempted(), record_mark(), now()
    try:
        text, raw = with_retry(lambda: ad.structured(t), att)
        status, detail = grade_structured(text)
        body = last_body(mark)
        detail["mode_on_wire"] = (
            structured_mode_from_body(body) if body else "not captured"
        )
        rf = (
            body.get("response_format")
            if isinstance(body.get("response_format"), dict)
            else None
        )
        if rf and rf.get("json_schema"):
            detail["json_schema_strict"] = rf["json_schema"].get("strict")
        return {
            "4_structured": (
                StepResult(status, detail, None, now() - t0, raw),
                att,
                records_since(mark),
            )
        }
    except Exception as e:
        return {"4_structured": (error_result(e, now() - t0), att, records_since(mark))}


def run_image(ad: Any, t: Target) -> dict[str, tuple[StepResult, Attempted, list]]:
    att, mark, t0 = Attempted(), record_mark(), now()
    try:
        text, raw = with_retry(lambda: ad.image(t), att)
        status, detail = grade_image(text)
        return {
            "5_image": (
                StepResult(status, detail, None, now() - t0, raw),
                att,
                records_since(mark),
            )
        }
    except Exception as e:
        return {"5_image": (error_result(e, now() - t0), att, records_since(mark))}


GROUPS = [
    (("1_parallel_tools", "1b_tool_roundtrip"), run_tools),
    (("2_stream_tools", "2b_stream_roundtrip"), run_stream),
    (("3_reasoning", "3b_thinking_tool_multiturn"), run_reasoning),
    (("4_structured",), run_structured),
    (("5_image",), run_image),
]

# ---------------------------------------------------------------- main


def row(
    lib: str, t: Target, case: str, r: StepResult, att: Attempted | None, http: list
) -> dict[str, Any]:
    return {
        "library": lib,
        "library_version": md.version(LIB_DISTS[lib]),
        "route": t.route,
        "model_label": t.label,
        "model": t.model,
        "case": case,
        "status": r.status,
        "latency_s": round(r.latency_s, 2) if r.latency_s is not None else None,
        "retries": len(att.transient) if att else 0,
        "transient_errors": att.transient if att else [],
        "error": r.error,
        "detail": r.detail,
        "raw_response_trimmed": r.raw,
        "endpoints": [h["url"].rsplit("/v1/", 1)[-1] for h in http],
        "http_requests": [
            {
                "url": h["url"],
                "status": h["status"],
                "body": json.dumps(h["body"])[:2500],
            }
            for h in http
        ],
    }


def cmd_run(a: argparse.Namespace) -> None:
    from E_adapters import ADAPTERS

    install_http_recorder()
    lib = a.lib
    ad = ADAPTERS[lib]()
    pre = preflight()
    routes = set(a.routes.split(",")) if a.routes else None
    models = set(a.models.split(",")) if a.models else None
    cases = set(a.cases.split(",")) if a.cases else None
    rows: list[dict[str, Any]] = []
    for t in TARGETS:
        if routes and t.route not in routes:
            continue
        if models and t.label not in models:
            continue
        if lib == "openai-sdk" and t.route != "openrouter":
            continue
        for case_names, fn in GROUPS:
            if cases and not (set(case_names) & cases):
                continue
            if t.route in pre:
                status, reason = pre[t.route]
                for c in case_names:
                    rows.append(
                        row(lib, t, c, StepResult(status, {"reason": reason}), None, [])
                    )
                continue
            print(f"[{lib}] {t.route}/{t.label} {case_names[0]} ...", flush=True)
            for c, (r, att, http) in fn(ad, t).items():
                rows.append(row(lib, t, c, r, att, http))
                print(
                    f"    {c}: {r.status} {('- ' + r.error[:160]) if r.error else ''}",
                    flush=True,
                )
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=1, default=str))
    print(f"wrote {len(rows)} rows to {out}")


def cmd_merge(_: argparse.Namespace) -> None:
    rows: list[dict[str, Any]] = []
    for p in sorted(PARTS.glob("*.json")):
        rows.extend(json.loads(p.read_text()))
    versions = {}
    for lib, dist in LIB_DISTS.items():
        try:
            versions[dist] = md.version(dist)
        except md.PackageNotFoundError:
            pass
    for dep in ("openai", "anthropic", "boto3", "httpx", "pydantic"):
        versions[dep] = md.version(dep)
    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": sys.version.split()[0],
        "versions": versions,
        "cases": CASES,
        "rows": rows,
    }
    (ROOT / "data" / "E_results.json").write_text(
        json.dumps(out, indent=1, default=str)
    )
    print(f"merged {len(rows)} rows")


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--lib", required=True, choices=list(LIB_DISTS))
    r.add_argument("--out", required=True)
    r.add_argument("--routes")
    r.add_argument("--models")
    r.add_argument("--cases")
    sub.add_parser("merge")
    a = p.parse_args()
    {"run": cmd_run, "merge": cmd_merge}[a.cmd](a)


if __name__ == "__main__":
    main()

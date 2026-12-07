"""Render the library x provider x case matrix from data/E_results.json as markdown.

Also compares against data/E_parts_run1/ (an earlier identical pass) to flag cases whose
outcome changed between runs. Prints markdown to stdout; E_harness.md embeds it.
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASE_COLS = [
    ("1_parallel_tools", "1 tools"),
    ("1b_tool_roundtrip", "1b rt"),
    ("2_stream_tools", "2 stream"),
    ("2b_stream_roundtrip", "2b rt"),
    ("3_reasoning", "3 reason"),
    ("3b_thinking_tool_multiturn", "3b think+tool"),
    ("4_structured", "4 schema"),
    ("5_image", "5 image"),
]
SHORT = {
    "PASS": "P",
    "FAIL": "**F**",
    "ERROR": "**E**",
    "UNSUPPORTED": "U",
    "SKIPPED": "skip",
    "BLOCKED": "blocked",
}


def cell(r: dict) -> str:
    s = SHORT.get(r["status"], r["status"])
    d = r["detail"]
    if r["case"] == "3b_thinking_tool_multiturn" and r["status"] == "PASS":
        echo = d.get("turn2_request_echo") or {}
        first_body = (r.get("http_requests") or [{}])[0].get("body", "")
        if '"reasoning' not in first_body:
            s += " (no thinking sent)"
        else:
            s += " r+" if echo.get("has_reasoning_details") else " r-"
    if (
        r["case"] == "2_stream_tools"
        and r["status"] == "PASS"
        and d.get("multi_fragment_args")
    ):
        s += " frag"
    if "responses" in r.get("endpoints", []):
        s += " (resp-API)"
    if r.get("retries"):
        s += f" retry{r['retries']}"
    return s


def main() -> None:
    data = json.loads((ROOT / "data" / "E_results.json").read_text())
    rows = data["rows"]
    run1 = {}
    for p in (ROOT / "data" / "E_parts_run1").glob("*.json"):
        for r in json.loads(p.read_text()):
            run1[(r["library"], r["route"], r["model_label"], r["case"])] = r["status"]

    grid: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        grid[(r["library"], r["route"], r["model_label"])][r["case"]] = r

    print(
        "Versions: "
        + ", ".join(f"{k} {v}" for k, v in data["versions"].items())
        + f"; Python {data['python']}\n"
    )
    print("| library | route | model | " + " | ".join(c[1] for c in CASE_COLS) + " |")
    print("|---|---|---|" + "---|" * len(CASE_COLS))
    collapsed: dict[tuple, set[str]] = defaultdict(set)
    for (lib, route, model), cases in grid.items():
        statuses = {r["status"] for r in cases.values()}
        if statuses <= {"SKIPPED", "BLOCKED"}:
            collapsed[(route, next(iter(statuses)))].add(lib)
            continue
        cells = []
        for case, _ in CASE_COLS:
            r = cases.get(case)
            if not r:
                cells.append("-")
                continue
            c = cell(r)
            prev = run1.get((lib, route, model, case))
            if prev and prev != r["status"]:
                c += f" (run1: {SHORT.get(prev, prev)})"
            cells.append(c)
        print(f"| {lib} | {route} | {model} | " + " | ".join(cells) + " |")
    print()
    for (route, status), libs in sorted(collapsed.items()):
        reason = next(
            r["detail"].get("reason")
            for r in rows
            if r["route"] == route and r["status"] == status
        )
        print(f"- `{route}`: **{status}** for {', '.join(sorted(libs))} - {reason}")

    print(
        "\nMedian latency (s) per library over PASS rows, OpenRouter + oai_compat routes:\n"
    )
    lat: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        if (
            r["status"] == "PASS"
            and r["latency_s"] is not None
            and r["case"] in ("1_parallel_tools", "4_structured", "5_image")
        ):
            lat[r["library"]].append(r["latency_s"])
    for lib, xs in sorted(lat.items()):
        print(
            f"- {lib}: {statistics.median(xs):.2f}s (n={len(xs)}, single-call cases 1/4/5)"
        )


if __name__ == "__main__":
    main()

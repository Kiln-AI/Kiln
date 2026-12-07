"""Cyclomatic complexity (radon cc), maintainability index (radon mi) and function-length
distribution (ast end_lineno - lineno + 1) for each library package (tests excluded).

Run: .venvs/tools/bin/python scripts/C_complexity.py
Writes data/C_complexity.json and data/C_complexity_top.txt
"""

import ast
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from radon.complexity import cc_rank, cc_visit
from radon.metrics import mi_visit
from radon.raw import analyze

SRC = Path("/home/user/src")
DATA = Path("/home/user/Kiln/research/llm_sdk_compare/data")
PACKAGES = {
    "litellm": SRC / "litellm/litellm",
    "litellm_excl_proxy": SRC / "litellm/litellm",
    "any-llm": SRC / "any-llm/src/any_llm",
    "pydantic-ai": SRC / "pydantic-ai/pydantic_ai_slim/pydantic_ai",
    "llm": SRC / "llm/llm",
}


def is_test(p: Path) -> bool:
    return bool(set(p.parts) & {"tests", "test"}) or p.name.startswith("test_")


def analyse_file(path: str) -> dict:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    res: dict = {"path": path, "funcs": [], "lens": [], "mi": None, "sloc": 0, "err": None}
    try:
        res["sloc"] = analyze(text).sloc
        # cc_visit lists functions and methods flat (plus Class blocks, whose methods are
        # already in the flat list); closures hang off their parent function.
        for b in cc_visit(text):
            if not hasattr(b, "closures"):
                continue
            res["funcs"].append((b.fullname, b.lineno, b.complexity))
            for c in b.closures:
                res["funcs"].append((f"{b.fullname}.{c.name}", c.lineno, c.complexity))
        res["mi"] = mi_visit(text, multi=True)
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                res["lens"].append((node.name, node.lineno, node.end_lineno - node.lineno + 1))
    except Exception as e:  # noqa: BLE001 - record and continue
        res["err"] = repr(e)
    return res


def main() -> None:
    out: dict = {}
    top_txt: list[str] = []
    for name, root in PACKAGES.items():
        files = [str(f) for f in root.rglob("*.py") if not is_test(f)]
        if name == "litellm_excl_proxy":
            files = [f for f in files if "/litellm/litellm/proxy/" not in f and "/litellm/litellm/enterprise/" not in f]
        with ProcessPoolExecutor() as ex:
            results = list(ex.map(analyse_file, files, chunksize=16))
        funcs = [(r["path"], *f) for r in results for f in r["funcs"]]
        lens = [(r["path"], *f) for r in results for f in r["lens"]]
        grades = Counter(cc_rank(c) for *_, c in funcs)
        sloc = sum(r["sloc"] for r in results)
        mis = [(r["mi"], r["sloc"]) for r in results if r["mi"] is not None]
        mi_avg = sum(m for m, _ in mis) / len(mis)
        mi_w = sum(m * s for m, s in mis) / max(1, sum(s for _, s in mis))
        mi_grade_c = sum(1 for m, _ in mis if m < 10)  # radon MI rank C (<10) = "extremely low"
        def_ = sum(grades[g] for g in "DEF")
        worst = sorted(funcs, key=lambda t: -t[3])[:15]
        longest = sorted(lens, key=lambda t: -t[3])[:10]
        n_over100 = sum(1 for *_, n in lens if n > 100)
        n_over200 = sum(1 for *_, n in lens if n > 200)
        rel = lambda p: p.replace(str(SRC) + "/", "")  # noqa: E731
        out[name] = {
            "files": len(files),
            "parse_errors": [r["path"] for r in results if r["err"]],
            "sloc": sloc,
            "n_functions": len(funcs),
            "cc_grades": dict(sorted(grades.items())),
            "cc_DEF": def_,
            "cc_DEF_per_KSLOC": round(def_ / (sloc / 1000), 3),
            "cc_F": grades["F"],
            "cc_ge_50": sum(1 for *_, c in funcs if c >= 50),
            "cc_ge_100": sum(1 for *_, c in funcs if c >= 100),
            "cc_mean": round(sum(c for *_, c in funcs) / max(1, len(funcs)), 2),
            "mi_avg_unweighted": round(mi_avg, 1),
            "mi_avg_sloc_weighted": round(mi_w, 1),
            "files_mi_rank_C": mi_grade_c,
            "files_mi_rank_C_pct": round(100 * mi_grade_c / len(mis), 1),
            "fn_len_n": len(lens),
            "fn_over_100": n_over100,
            "fn_over_200": n_over200,
            "fn_over_100_per_KSLOC": round(n_over100 / (sloc / 1000), 3),
            "fn_over_200_per_KSLOC": round(n_over200 / (sloc / 1000), 3),
            "fn_len_p50": sorted(n for *_, n in lens)[len(lens) // 2],
            "fn_len_p95": sorted(n for *_, n in lens)[int(len(lens) * 0.95)],
            "worst_cc": [f"{rel(p)}:{ln} {fn} CC={c}" for p, fn, ln, c in worst],
            "longest_functions": [f"{rel(p)}:{ln} {fn} {n} lines" for p, fn, ln, n in longest],
        }
        o = out[name]
        top_txt.append(f"===== {name}  sloc={sloc} funcs={len(funcs)} grades={o['cc_grades']}")
        top_txt.append(f"DEF={def_} ({o['cc_DEF_per_KSLOC']}/KSLOC)  MI avg={o['mi_avg_unweighted']} weighted={o['mi_avg_sloc_weighted']} rankC files={mi_grade_c} ({o['files_mi_rank_C_pct']}%)")
        top_txt.append(f"CC>=50: {o['cc_ge_50']}  CC>=100: {o['cc_ge_100']}")
        top_txt.append(f">100 lines: {n_over100}  >200 lines: {n_over200}  p50={o['fn_len_p50']} p95={o['fn_len_p95']}")
        top_txt.append("-- worst CC")
        top_txt += o["worst_cc"]
        top_txt.append("-- longest")
        top_txt += o["longest_functions"]
        print("\n".join(top_txt[-30:]))
    (DATA / "C_complexity.json").write_text(json.dumps(out, indent=1))
    (DATA / "C_complexity_top.txt").write_text("\n".join(top_txt) + "\n")


if __name__ == "__main__":
    main()

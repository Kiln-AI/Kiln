"""Cyclomatic complexity, MI and function length for the translation-layer scopes of the six extension libraries,
plus translation-only reference scopes of litellm / any-llm / pydantic-ai. Same metrics as C_complexity.py
(its `analyse_file` is reused unchanged); only the file sets differ (X_C_scopes.py).

Run: .venvs/tools/bin/python scripts/X_C_complexity.py
Writes data/X_C_complexity.json and data/X_C_complexity_top.txt
"""

import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from C_complexity import analyse_file, cc_rank  # noqa: E402
from X_C_scopes import ALL_SCOPES, DATA, rel, translation_files  # noqa: E402


def main() -> None:
    out: dict = {}
    top_txt: list[str] = []
    for name in ALL_SCOPES:
        files = [str(f) for f in translation_files(name)]
        with ProcessPoolExecutor() as ex:
            results = list(ex.map(analyse_file, files, chunksize=8))
        funcs = [(r["path"], *f) for r in results for f in r["funcs"]]
        lens = [(r["path"], *f) for r in results for f in r["lens"]]
        grades = Counter(cc_rank(c) for *_, c in funcs)
        sloc = sum(r["sloc"] for r in results)
        mis = [(r["mi"], r["sloc"]) for r in results if r["mi"] is not None]
        mi_avg = sum(m for m, _ in mis) / len(mis)
        mi_w = sum(m * s for m, s in mis) / max(1, sum(s for _, s in mis))
        mi_grade_c = sum(1 for m, _ in mis if m < 10)
        def_ = sum(grades[g] for g in "DEF")
        worst = sorted(funcs, key=lambda t: -t[3])[:12]
        longest = sorted(lens, key=lambda t: -t[3])[:8]
        n_over100 = sum(1 for *_, n in lens if n > 100)
        n_over200 = sum(1 for *_, n in lens if n > 200)
        out[name] = {
            "files": len(files),
            "parse_errors": [rel(r["path"]) for r in results if r["err"]],
            "sloc": sloc,
            "n_functions": len(funcs),
            "cc_grades": dict(sorted(grades.items())),
            "cc_DEF": def_,
            "cc_DEF_per_KSLOC": round(def_ / (sloc / 1000), 3),
            "cc_ge_50": sum(1 for *_, c in funcs if c >= 50),
            "cc_ge_100": sum(1 for *_, c in funcs if c >= 100),
            "cc_mean": round(sum(c for *_, c in funcs) / max(1, len(funcs)), 2),
            "mi_avg_unweighted": round(mi_avg, 1),
            "mi_avg_sloc_weighted": round(mi_w, 1),
            "files_mi_rank_C": mi_grade_c,
            "fn_over_100": n_over100,
            "fn_over_200": n_over200,
            "fn_over_100_per_KSLOC": round(n_over100 / (sloc / 1000), 3),
            "fn_len_p50": sorted(n for *_, n in lens)[len(lens) // 2],
            "fn_len_p95": sorted(n for *_, n in lens)[int(len(lens) * 0.95)],
            "worst_cc": [f"{rel(p)}:{ln} {fn} CC={c}" for p, fn, ln, c in worst],
            "longest_functions": [f"{rel(p)}:{ln} {fn} {n} lines" for p, fn, ln, n in longest],
        }
        o = out[name]
        top_txt.append(f"===== {name}  sloc={sloc} funcs={len(funcs)} grades={o['cc_grades']}")
        top_txt.append(f"DEF={def_} ({o['cc_DEF_per_KSLOC']}/KSLOC)  MI avg={o['mi_avg_unweighted']} weighted={o['mi_avg_sloc_weighted']} rankC files={mi_grade_c}")
        top_txt.append(f"CC>=50: {o['cc_ge_50']}  CC>=100: {o['cc_ge_100']}  mean={o['cc_mean']}")
        top_txt.append(f">100 lines: {n_over100}  >200 lines: {n_over200}  p50={o['fn_len_p50']} p95={o['fn_len_p95']}")
        top_txt.append("-- worst CC")
        top_txt += o["worst_cc"]
        top_txt.append("-- longest")
        top_txt += o["longest_functions"]
    print("\n".join(top_txt))
    (DATA / "X_C_complexity.json").write_text(json.dumps(out, indent=1))
    (DATA / "X_C_complexity_top.txt").write_text("\n".join(top_txt) + "\n")


if __name__ == "__main__":
    main()

"""Summarise data/C_pyright/<lib>_<mode>.json -> data/C_pyright_summary.json (errors, per-KLOC, top rules)."""
import json
from collections import Counter
from pathlib import Path
D = Path("/home/user/Kiln/research/llm_sdk_compare/data")
loc = json.load(open(D / "C_type_escapes.json"))  # non-blank non-comment lines per package
LINES = {"litellm": loc["litellm_excl_proxy"]["lines"], "any-llm": loc["any-llm"]["lines"],
         "pydantic-ai": loc["pydantic-ai"]["lines"], "llm": loc["llm"]["lines"]}
out = {}
for f in sorted((D / "C_pyright").glob("*_*.json")):
    if f.name.endswith(".config.json"):
        continue
    lib, mode = f.stem.rsplit("_", 1)
    d = json.load(open(f))
    diags = [x for x in d["generalDiagnostics"] if x["severity"] == "error"]
    rules = Counter(x.get("rule", "(none)") for x in diags)
    files = Counter(x["file"].split(f"/{lib.replace('-', '_') if lib != 'pydantic-ai' else 'pydantic_ai'}/")[-1] for x in diags)
    out[f"{lib}_{mode}"] = {"files_analyzed": d["summary"]["filesAnalyzed"], "errors": d["summary"]["errorCount"],
        "errors_per_KLOC": round(d["summary"]["errorCount"] / (LINES[lib] / 1000), 2),
        "top_rules": dict(rules.most_common(8)), "top_files": dict(files.most_common(5))}
    print(f"{lib:12s} {mode:6s} files={d['summary']['filesAnalyzed']:5d} errors={d['summary']['errorCount']:6d} perKLOC={out[f'{lib}_{mode}']['errors_per_KLOC']}  {dict(rules.most_common(4))}")
json.dump(out, open(D / "C_pyright_summary.json", "w"), indent=1)

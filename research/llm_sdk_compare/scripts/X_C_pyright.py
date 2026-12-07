"""Uniform pyright run (basic and strict) over each extension library's translation-layer files, same settings as
C_pyright.sh (pyright 1.1.414, Python 3.13, reportMissingImports/ModuleSource/TypeStubs off, type-ignore comments
honoured). Differences forced by the scopes spanning several repos:

* files are passed on the command line (the config holds only the settings);
* the repo source roots go in `extraPaths`, so imports between the scoped packages resolve to the analysed source,
  and third-party imports resolve against the X_<lib> venv built by X_C_deps_footprint.sh (latest PyPI versions).

The reference scopes of the original libraries are not re-run here (section C has whole-package numbers for them).
Output: data/X_C_pyright/<lib>_<mode>.json (+ .config.json); summary data/X_C_pyright_summary.json.
Run: .venvs/tools/bin/python scripts/X_C_pyright.py
"""

import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from X_C_scopes import DATA, LIBS, SRC2, rel, translation_files  # noqa: E402

ROOT = Path("/home/user/Kiln/research/llm_sdk_compare")
PYRIGHT = ROOT / ".venvs/tools/bin/pyright"
OUT = DATA / "X_C_pyright"

EXTRA_PATHS = {
    "langchain": [
        "langchain-ai_langchain/libs/core",
        "langchain-ai_langchain/libs/partners/openai",
        "langchain-ai_langchain/libs/partners/anthropic",
        "langchain-ai_langchain-google/libs/genai",
        "langchain-ai_langchain-aws/libs/aws",
        "langchain-ai_langchain/libs/langchain_v1",
    ],
    "llamaindex": [
        "run-llama_llama_index/llama-index-core",
        "run-llama_llama_index/llama-index-integrations/llms/llama-index-llms-openai",
        "run-llama_llama_index/llama-index-integrations/llms/llama-index-llms-anthropic",
        "run-llama_llama_index/llama-index-integrations/llms/llama-index-llms-google-genai",
        "run-llama_llama_index/llama-index-integrations/llms/llama-index-llms-bedrock-converse",
    ],
    "strands": ["strands-agents_harness-sdk/strands-py/src"],
    "instructor": ["567-labs_instructor"],
    "ai": ["vercel-labs_ai-python/src"],
    "aisuite": ["andrewyng_aisuite"],
}
VENV = {
    "langchain": "X_langchain",
    "llamaindex": "X_llamaindex",
    "strands": "X_strands",
    "instructor": "X_instructor",
    "ai": "X_ai",
    "aisuite": "X_aisuite",
}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    env = {**os.environ, "NODE_OPTIONS": "--max-old-space-size=12000", "PYRIGHT_PYTHON_IGNORE_WARNINGS": "1"}
    loc = json.loads((DATA / "X_C_type_escapes.json").read_text())
    summary = {}
    for mode in ("basic", "strict"):
        for lib in LIBS:
            files = [str(f) for f in translation_files(lib)]
            cfg = {
                "pythonVersion": "3.13",
                "typeCheckingMode": mode,
                "reportMissingImports": False,
                "reportMissingModuleSource": False,
                "reportMissingTypeStubs": False,
                "enableTypeIgnoreComments": True,
                "extraPaths": [str(SRC2 / p) for p in EXTRA_PATHS[lib]],
            }
            with tempfile.TemporaryDirectory() as d:
                cp = Path(d) / "pyrightconfig.json"
                cp.write_text(json.dumps(cfg, indent=1))
                py = ROOT / f".venvs/{VENV[lib]}/bin/python"
                res = subprocess.run(
                    [str(PYRIGHT), "--pythonpath", str(py), "-p", str(cp), "--outputjson", *files],
                    capture_output=True,
                    text=True,
                    env=env,
                )
            (OUT / f"{lib}_{mode}.config.json").write_text(json.dumps(cfg, indent=1))
            (OUT / f"{lib}_{mode}.json").write_text(res.stdout)
            d_ = json.loads(res.stdout)
            diags = [x for x in d_["generalDiagnostics"] if x["severity"] == "error"]
            rules = Counter(x.get("rule", "(none)") for x in diags)
            per_file = Counter(rel(x["file"]) for x in diags)
            lines = loc[lib]["lines"]
            n = d_["summary"]["errorCount"]
            summary[f"{lib}_{mode}"] = {
                "files_analyzed": d_["summary"]["filesAnalyzed"],
                "errors": n,
                "errors_per_KLOC": round(n / (lines / 1000), 2),
                "unknown_share_pct": round(100 * sum(v for k, v in rules.items() if "Unknown" in k) / max(1, n), 1),
                "top_rules": dict(rules.most_common(8)),
                "top_files": dict(per_file.most_common(5)),
            }
            s = summary[f"{lib}_{mode}"]
            print(f"{lib:11s} {mode:6s} files={s['files_analyzed']:4d} errors={n:6d} perKLOC={s['errors_per_KLOC']} unknown%={s['unknown_share_pct']} {dict(rules.most_common(4))}")
    (DATA / "X_C_pyright_summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()

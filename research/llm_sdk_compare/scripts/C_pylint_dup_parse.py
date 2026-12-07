"""Parse pylint R0801 output (data/C_pylint_dup/*.txt): union of reported [start:end] line ranges per
module, as % of the package's non-blank non-comment lines. Note: pylint's `similar` only finds
duplication ACROSS files, never within one file. Writes data/C_pylint_dup.json."""
import json, re
from collections import defaultdict
from pathlib import Path
D = Path("/home/user/Kiln/research/llm_sdk_compare/data")
ROOTS = {"any-llm": "/home/user/src/any-llm/src/any_llm", "pydantic-ai": "/home/user/src/pydantic-ai/pydantic_ai_slim/pydantic_ai",
         "llm": "/home/user/src/llm/llm", "litellm_llms": "/home/user/src/litellm/litellm/llms", "litellm_excl_proxy": "/home/user/src/litellm/litellm"}
def nb_lines(root, excl=()):
    n = 0
    for f in Path(root).rglob("*.py"):
        if {"tests", "test"} & set(f.parts) or any(e in str(f) for e in excl): continue
        n += sum(1 for l in f.read_text(errors="replace").splitlines() if l.strip() and not l.strip().startswith("#"))
    return n
out = {}
for name, root in ROOTS.items():
    ranges = defaultdict(set)
    blocks = 0
    for line in (D / f"C_pylint_dup/{name}.txt").read_text().splitlines():
        if "Similar lines in" in line: blocks += 1
        m = re.match(r"==([\w.]+):\[(\d+):(\d+)\]", line)
        if m: ranges[m[1]].update(range(int(m[2]), int(m[3])))
    dup = sum(len(v) for v in ranges.values())
    tot = nb_lines(root, ("/proxy/", "/enterprise/") if name == "litellm_excl_proxy" else ())
    out[name] = {"similar_blocks": blocks, "dup_lines": dup, "nonblank_lines": tot, "dup_pct_cross_file": round(100 * dup / tot, 1)}
    print(name, out[name])
json.dump(out, open(D / "C_pylint_dup.json", "w"), indent=1)

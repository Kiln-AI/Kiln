"""Same parsing as C_importtime_parse.py, for the X_C rows: sum top-level cumulative -X importtime entries and list
the heaviest top-level packages by self time. Writes data/X_C_importtime_summary.json (never the original file).
Usage: .venvs/tools/bin/python scripts/X_C_importtime_parse.py data/X_C_deps/*_importtime_warm.txt
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

OUT = Path("/home/user/Kiln/research/llm_sdk_compare/data/X_C_importtime_summary.json")
out = {}
for path in sys.argv[1:]:
    tot = 0
    selfby: dict[str, int] = defaultdict(int)
    for line in open(path):
        m = re.match(r"import time:\s+(\d+) \|\s+(\d+) \|( +)(\S+)", line)
        if not m:
            continue
        self_us, cum, ind, name = int(m[1]), int(m[2]), len(m[3]), m[4]
        if ind == 1:
            tot += cum
        selfby[name.split(".")[0]] += self_us
    top = sorted(selfby.items(), key=lambda kv: -kv[1])[:8]
    out[path.split("/")[-1]] = {"total_ms": round(tot / 1000), "top_self_ms_by_toplevel_pkg": {k: round(v / 1000) for k, v in top}}
OUT.write_text(json.dumps(out, indent=1))
for k, v in out.items():
    print(k, v["total_ms"], v["top_self_ms_by_toplevel_pkg"])

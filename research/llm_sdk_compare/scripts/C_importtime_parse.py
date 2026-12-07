"""Sum top-level cumulative -X importtime entries (= total import time incl. stdlib) and list heaviest 3rd-party top-level packages.
Usage: python scripts/C_importtime_parse.py data/C_deps/*_importtime_*.txt  -> data/C_importtime_summary.json"""
import json, re, sys
from collections import defaultdict
out = {}
for path in sys.argv[1:]:
    tot = 0
    selfby = defaultdict(int)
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
json.dump(out, open("data/C_importtime_summary.json", "w"), indent=1)
for k, v in out.items():
    print(k, v["total_ms"], v["top_self_ms_by_toplevel_pkg"])

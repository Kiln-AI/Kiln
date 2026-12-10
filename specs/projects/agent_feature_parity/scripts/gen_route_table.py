import collections
import json
import sys

r = json.load(open(sys.argv[1]))
by = collections.defaultdict(list)
for x in r:
    by[(x["tags"] or ["(untagged)"])[0]].append(x)


def mcp(x):
    rl = x["roles"] or []
    if "chat" in rl:
        return "chat" + (" +tuner" if len(rl) > 2 else "")
    if rl:
        return "tuner only (" + ", ".join(rl) + ")"
    return "✗"


def asst(x):
    if x["approval"]:
        return "approval"
    return x["policy"] or "—"


L = [
    "# API route inventory",
    "",
    "Generated from `make_app()` routes on this branch (`route_inventory.json` holds the raw data). Columns:",
    "",
    "- **MCP**: which `/mcp` connection roles can call the route through `call_kiln_api`. `chat` means the default connection a coding agent uses (`chat` and `open`). `✗` means no MCP connection can call it.",
    "- **Assistant**: the in-app Kiln Assistant policy (`x-agent-policy`): allow, deny, or allow with user approval.",
    "- **Split rule**: the `eval_data` check applied to held-out (val/test) data.",
    "",
]
tot = collections.Counter()
for x in r:
    tot[mcp(x).split(" ")[0]] += 1
L += (
    ["| | Routes |", "|---|---:|"]
    + [f"| {k} | {v} |" for k, v in sorted(tot.items())]
    + [f"| total | {len(r)} |", ""]
)
for tag in sorted(by):
    L += [
        f"## {tag}",
        "",
        "| Method | Path | Summary | MCP | Assistant | Split rule |",
        "|---|---|---|---|---|---|",
    ]
    for x in sorted(by[tag], key=lambda x: (x["path"], x["method"])):
        s = (x["summary"] or "").replace("|", "\\|")
        L.append(
            f"| {x['method']} | `{x['path']}` | {s} | {mcp(x)} | {asst(x)} | {x['eval_data'] or ''} |"
        )
    L.append("")
open(sys.argv[2], "w").write("\n".join(L))

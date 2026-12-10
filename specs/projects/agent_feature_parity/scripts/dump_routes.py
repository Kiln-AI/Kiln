import json
import sys

from kiln_server.utils.agent_checks.roles import ROLES_KEY

from app.desktop.desktop_server import make_app

out = []
for r in make_app().routes:
    methods = getattr(r, "methods", None)
    if not methods:
        continue
    ex = getattr(r, "openapi_extra", None) or {}
    pol = ex.get("x-agent-policy", {})
    rl = ex.get(ROLES_KEY, {})
    ep = getattr(r, "endpoint", None)
    for m in sorted(methods):
        if m in ("HEAD", "OPTIONS"):
            continue
        out.append(
            dict(
                method=m,
                path=r.path,
                tags=list(getattr(r, "tags", []) or []),
                summary=getattr(r, "summary", None) or (getattr(r, "name", None)),
                desc=(getattr(r, "description", "") or "").strip().split("\n")[0][:200],
                in_schema=getattr(r, "include_in_schema", True),
                policy=pol.get("permission"),
                approval=pol.get("approval_description"),
                roles=rl.get("roles"),
                eval_data=rl.get("eval_data"),
                module=getattr(ep, "__module__", None),
            )
        )
json.dump(out, open(sys.argv[1], "w"), indent=1)
print(len(out))

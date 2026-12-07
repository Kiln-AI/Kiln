"""Print the OpenRouter key's usage counters (no key material). Run: python -I scripts/V_py_or_usage.py"""

import json
import os
import urllib.request

req = urllib.request.Request(
    "https://openrouter.ai/api/v1/key",
    headers={"Authorization": "Bearer " + os.environ["OPENROUTER_QA_KEY"]},
)
with urllib.request.urlopen(req, timeout=30) as r:
    d = json.load(r)["data"]
print(
    json.dumps(
        {
            k: d.get(k)
            for k in (
                "usage",
                "usage_daily",
                "usage_weekly",
                "limit",
                "limit_remaining",
            )
        }
    )
)

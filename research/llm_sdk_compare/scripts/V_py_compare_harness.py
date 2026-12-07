"""Compare the `ai` harness rows of 0.10.1 (data/X_E_parts/ai.json) with 0.10.3 (data/V_py_raw_harness_ai_0_10_3.json).

Uses X_E_harness.cell() so cells read exactly like the X_E matrix.
Run: python scripts/V_py_compare_harness.py > data/V_py_raw_harness_compare.txt
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import X_E_harness

ROOT = Path(__file__).resolve().parent.parent
old = json.loads((ROOT / "data/X_E_parts/ai.json").read_text())
new = json.loads((ROOT / "data/V_py_raw_harness_ai_0_10_3.json").read_text())


def key(r: dict) -> tuple[str, str, str]:
    return (
        r["route"],
        r["model_label"] if "model_label" in r else r.get("model"),
        r["case"],
    )


o = {key(r): r for r in old}
n = {key(r): r for r in new}
print(
    "versions old:",
    sorted({r.get("library_version") for r in old}),
    "new:",
    sorted({r.get("library_version") for r in new}),
)
diff = same = 0
for k in sorted(set(o) | set(n)):
    co = X_E_harness.cell(o[k]) if k in o else "-"
    cn = X_E_harness.cell(n[k]) if k in n else "-"
    if co != cn:
        diff += 1
        print(f"DIFF {k}: 0.10.1={co!r} 0.10.3={cn!r}")
    else:
        same += 1
print(f"same cells: {same}, differing cells: {diff}")

"""Duplication proxy (b): pylint duplicate-code (R0801) over each translation-layer file list, with the same
options as C_pylint_dup.sh (min 6 lines; ignoring signatures, imports, comments, docstrings), then the same parsing
as C_pylint_dup_parse.py: union of reported line ranges per module as % of non-blank non-comment lines.
pylint only reports duplication ACROSS files. Raw output: data/X_C_pylint_dup/<scope>.txt; summary
data/X_C_pylint_dup.json.
Run: .venvs/tools/bin/python scripts/X_C_pylint_dup.py
"""

import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from X_C_scopes import ALL_SCOPES, DATA, translation_files  # noqa: E402

PL = Path("/home/user/Kiln/research/llm_sdk_compare/.venvs/tools/bin/pylint")
ARGS = [
    "--disable=all",
    "--enable=duplicate-code",
    "--min-similarity-lines=6",
    "--ignore-signatures=yes",
    "--ignore-imports=yes",
    "--ignore-comments=yes",
    "--ignore-docstrings=yes",
    "-j",
    "1",  # similarity checking needs all files in one process
]


def main() -> None:
    (DATA / "X_C_pylint_dup").mkdir(exist_ok=True)
    out = {}
    for name in ALL_SCOPES:
        files = translation_files(name)
        txt_path = DATA / f"X_C_pylint_dup/{name}.txt"
        res = subprocess.run([str(PL), *ARGS, *map(str, files)], capture_output=True, text=True)
        txt_path.write_text(res.stdout + res.stderr)
        ranges: dict[str, set[int]] = defaultdict(set)
        blocks = 0
        for line in res.stdout.splitlines():
            if "Similar lines in" in line:
                blocks += 1
            m = re.match(r"==([\w.]+):\[(\d+):(\d+)\]", line)
            if m:
                ranges[m[1]].update(range(int(m[2]), int(m[3])))
        dup = sum(len(v) for v in ranges.values())
        tot = sum(
            sum(1 for line in f.read_text(errors="replace").splitlines() if line.strip() and not line.strip().startswith("#")) for f in files
        )
        out[name] = {
            "similar_blocks": blocks,
            "dup_lines": dup,
            "nonblank_lines": tot,
            "dup_pct_cross_file": round(100 * dup / tot, 1),
            "distinct_modules_reported": len(ranges),
        }
        print(name, out[name])
    (DATA / "X_C_pylint_dup.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

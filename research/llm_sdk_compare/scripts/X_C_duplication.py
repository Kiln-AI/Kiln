"""Duplication proxy (a) for the translation-layer scopes: same normalized-line-window hashing as C_duplication.py
(its `normalized_lines` and window size are reused), applied to the file lists from X_C_scopes.py.
Writes data/X_C_duplication.json.
Run: .venvs/tools/bin/python scripts/X_C_duplication.py
"""

import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from C_duplication import W, normalized_lines  # noqa: E402
from X_C_scopes import ALL_SCOPES, DATA, rel, translation_files  # noqa: E402


def run(files: list[Path]) -> dict:
    per_file = {f: normalized_lines(f) for f in files}
    occ: dict[bytes, list[tuple[Path, int]]] = defaultdict(list)
    for f, lines in per_file.items():
        for k in range(len(lines) - W + 1):
            h = hashlib.blake2b("\n".join(s for _, s in lines[k : k + W]).encode(), digest_size=12).digest()
            occ[h].append((f, k))
    dup: dict[Path, set[int]] = defaultdict(set)
    xdup: dict[Path, set[int]] = defaultdict(set)
    for locs in occ.values():
        if len(locs) > 1:
            cross = len({f for f, _ in locs}) > 1
            for f, k in locs:
                dup[f].update(range(k, k + W))
                if cross:
                    xdup[f].update(range(k, k + W))
    total = sum(len(v) for v in per_file.values())
    dup_n = sum(len(v) for v in dup.values())
    top_files = sorted(((rel(f), len(v), len(per_file[f])) for f, v in dup.items()), key=lambda t: -t[1])[:10]
    return {
        "files": len(files),
        "normalized_lines": total,
        "duplicated_lines": dup_n,
        "duplicated_pct": round(100 * dup_n / max(1, total), 1),
        "cross_file_duplicated_pct": round(100 * sum(len(v) for v in xdup.values()) / max(1, total), 1),
        "top_files": [f"{p}: {d}/{n} lines dup" for p, d, n in top_files],
    }


def main() -> None:
    out = {"method": f"window={W} normalized non-trivial lines, comments/imports/blank dropped (as C_duplication.py)"}
    for name in ALL_SCOPES:
        out[name] = run(translation_files(name))
        o = out[name]
        print(f"{name:25s} files={o['files']:4d} lines={o['normalized_lines']:7d} dup={o['duplicated_pct']}% cross-file={o['cross_file_duplicated_pct']}%")
        for t in o["top_files"][:4]:
            print("     ", t)
    (DATA / "X_C_duplication.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

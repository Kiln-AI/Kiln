"""Duplication proxy: normalized-line-window hashing (same idea as pylint's `similar` / jscpd).

For each non-test .py file in a package:
  * drop comments (tokenize), blank lines, import lines, and "trivial" lines with < 4
    non-space characters (`)`, `],`, `else:` ...), then strip indentation;
  * slide a window of W=6 consecutive normalized lines, hash it;
  * a normalized line counts as duplicated if it is covered by any window whose hash
    occurs >= 2 times in the package (within or across files).
Reports % of normalized lines duplicated, plus the files with the most duplicated lines
and the most-repeated windows. Writes data/C_duplication.json.

Run: .venvs/tools/bin/python scripts/C_duplication.py
"""

import hashlib
import io
import json
import tokenize
from collections import defaultdict
from pathlib import Path

SRC = Path("/home/user/src")
DATA = Path("/home/user/Kiln/research/llm_sdk_compare/data")
W = 6
PACKAGES = {
    "litellm": (SRC / "litellm/litellm", None),
    "litellm_excl_proxy": (SRC / "litellm/litellm", ("/proxy/", "/enterprise/")),
    "litellm_llms_only": (SRC / "litellm/litellm/llms", None),
    "any-llm": (SRC / "any-llm/src/any_llm", None),
    "any-llm_providers_only": (SRC / "any-llm/src/any_llm/providers", None),
    "pydantic-ai": (SRC / "pydantic-ai/pydantic_ai_slim/pydantic_ai", None),
    "pydantic-ai_models_only": (SRC / "pydantic-ai/pydantic_ai_slim/pydantic_ai/models", None),
    "llm": (SRC / "llm/llm", None),
}


def normalized_lines(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    comment_cols: dict[int, int] = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                comment_cols[tok.start[0]] = tok.start[1]
    except (tokenize.TokenError, SyntaxError, IndentationError):
        pass
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if i in comment_cols:
            line = line[: comment_cols[i]]
        s = " ".join(line.split())
        if len(s.replace(" ", "")) < 4:
            continue
        if s.startswith(("import ", "from ")) and " import " in s or s.startswith("import "):
            continue
        out.append((i, s))
    return out


def run(root: Path, exclude: tuple[str, ...] | None) -> dict:
    files = [f for f in root.rglob("*.py") if not ({"tests", "test"} & set(f.parts)) and not f.name.startswith("test_")]
    if exclude:
        files = [f for f in files if not any(e in str(f) for e in exclude)]
    per_file = {f: normalized_lines(f) for f in files}
    occ: dict[bytes, list[tuple[Path, int]]] = defaultdict(list)
    for f, lines in per_file.items():
        for k in range(len(lines) - W + 1):
            h = hashlib.blake2b("\n".join(s for _, s in lines[k : k + W]).encode(), digest_size=12).digest()
            occ[h].append((f, k))
    dup: dict[Path, set[int]] = defaultdict(set)
    xdup: dict[Path, set[int]] = defaultdict(set)  # only windows repeated in >= 2 distinct files
    for h, locs in occ.items():
        if len(locs) > 1:
            cross = len({f for f, _ in locs}) > 1
            for f, k in locs:
                dup[f].update(range(k, k + W))
                if cross:
                    xdup[f].update(range(k, k + W))
    total = sum(len(v) for v in per_file.values())
    dup_n = sum(len(v) for v in dup.values())
    rel = lambda p: str(p).replace(str(SRC) + "/", "")  # noqa: E731
    top_files = sorted(((rel(f), len(v), len(per_file[f])) for f, v in dup.items()), key=lambda t: -t[1])[:12]
    top_windows = sorted((locs for locs in occ.values() if len(locs) > 1), key=len, reverse=True)[:5]
    tw = []
    for locs in top_windows:
        f, k = locs[0]
        tw.append({"count": len(locs), "first": f"{rel(f)}:{per_file[f][k][0]}", "text": [s for _, s in per_file[f][k : k + W]]})
    return {
        "files": len(files),
        "normalized_lines": total,
        "duplicated_lines": dup_n,
        "duplicated_pct": round(100 * dup_n / max(1, total), 1),
        "cross_file_duplicated_pct": round(100 * sum(len(v) for v in xdup.values()) / max(1, total), 1),
        "top_files": [f"{p}: {d}/{n} lines dup" for p, d, n in top_files],
        "most_repeated_windows": tw,
    }


def main() -> None:
    out = {"method": f"window={W} normalized non-trivial lines, comments/imports/blank dropped"}
    for name, (root, excl) in PACKAGES.items():
        out[name] = run(root, excl)
        print(f"{name:25s} files={out[name]['files']:5d} lines={out[name]['normalized_lines']:8d} dup={out[name]['duplicated_pct']}% cross-file={out[name]['cross_file_duplicated_pct']}%")
    (DATA / "C_duplication.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

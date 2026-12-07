"""Type-checker escape hatches per KLOC for the translation-layer scopes. Same counting rules as C_type_escapes.py
(`# type: ignore`, `# pyright: ignore`, `# noqa`, `Any` references, `cast(` calls, functions missing annotations);
only the file sets differ (X_C_scopes.py). Writes data/X_C_type_escapes.json.
Run: .venvs/tools/bin/python scripts/X_C_type_escapes.py
"""

import ast
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from C_type_escapes import RE  # noqa: E402
from X_C_scopes import ALL_SCOPES, DATA, translation_files  # noqa: E402


def count(files: list[Path]) -> dict:
    c = dict.fromkeys(list(RE) + ["Any", "cast", "funcs", "funcs_fully_unannotated", "funcs_missing_return"], 0)
    lines = 0
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        lines += sum(1 for line in text.splitlines() if line.strip() and not line.strip().startswith("#"))
        for k, rx in RE.items():
            c[k] += len(rx.findall(text))
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "Any":
                c["Any"] += 1
            elif isinstance(node, ast.Attribute) and node.attr == "Any" and isinstance(node.value, ast.Name) and node.value.id in ("typing", "t"):
                c["Any"] += 1
            elif isinstance(node, ast.Call) and (
                (isinstance(node.func, ast.Name) and node.func.id == "cast")
                or (isinstance(node.func, ast.Attribute) and node.func.attr == "cast" and isinstance(node.func.value, ast.Name) and node.func.value.id == "typing")
            ):
                c["cast"] += 1
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                c["funcs"] += 1
                args = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
                args = [a for a in args if a.arg not in ("self", "cls")]
                if node.args.vararg:
                    args.append(node.args.vararg)
                if node.args.kwarg:
                    args.append(node.args.kwarg)
                if node.returns is None:
                    c["funcs_missing_return"] += 1
                    if all(a.annotation is None for a in args):
                        c["funcs_fully_unannotated"] += 1
    k = lines / 1000
    return {
        "files": len(files),
        "lines": lines,
        **c,
        "per_KLOC": {key: round(c[key] / k, 2) for key in list(RE) + ["Any", "cast"]},
        "pct_funcs_missing_return": round(100 * c["funcs_missing_return"] / max(1, c["funcs"]), 1),
        "pct_funcs_fully_unannotated": round(100 * c["funcs_fully_unannotated"] / max(1, c["funcs"]), 1),
    }


def main() -> None:
    out = {}
    for name in ALL_SCOPES:
        out[name] = count(translation_files(name))
        o = out[name]
        print(f"{name:24s}", o["per_KLOC"], "missing ret%", o["pct_funcs_missing_return"], "unannot%", o["pct_funcs_fully_unannotated"])
    (DATA / "X_C_type_escapes.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

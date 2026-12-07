"""Count type-checker escape hatches per KLOC (non-test package code).

* `# type: ignore` (any form), `# pyright: ignore`, `# mypy: ignore` / `# noqa`
* `Any` used as a name in annotations/code (AST: Name/Attribute `Any`, i.e. typing.Any references)
* `cast(` calls
* functions with no annotations at all (no arg nor return annotations, excluding self/cls-only no-arg)
Writes data/C_type_escapes.json.
"""

import ast
import json
import re
from pathlib import Path

SRC = Path("/home/user/src")
DATA = Path("/home/user/Kiln/research/llm_sdk_compare/data")
PACKAGES = {
    "litellm": (SRC / "litellm/litellm", ()),
    "litellm_excl_proxy": (SRC / "litellm/litellm", ("/proxy/", "/enterprise/")),
    "any-llm": (SRC / "any-llm/src/any_llm", ()),
    "pydantic-ai": (SRC / "pydantic-ai/pydantic_ai_slim/pydantic_ai", ()),
    "llm": (SRC / "llm/llm", ()),
}
RE = {
    "type_ignore": re.compile(r"#\s*type:\s*ignore"),
    "pyright_ignore": re.compile(r"#\s*pyright:\s*ignore"),
    "noqa": re.compile(r"#\s*noqa"),
}


def main() -> None:
    out = {}
    for name, (root, excl) in PACKAGES.items():
        files = [
            f
            for f in root.rglob("*.py")
            if not ({"tests", "test"} & set(f.parts)) and not any(e in str(f) for e in excl)
        ]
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
        out[name] = {
            "files": len(files),
            "lines": lines,
            **c,
            "per_KLOC": {key: round(c[key] / k, 2) for key in list(RE) + ["Any", "cast"]},
            "pct_funcs_missing_return": round(100 * c["funcs_missing_return"] / max(1, c["funcs"]), 1),
            "pct_funcs_fully_unannotated": round(100 * c["funcs_fully_unannotated"] / max(1, c["funcs"]), 1),
        }
        print(name, out[name]["per_KLOC"], "missing ret%", out[name]["pct_funcs_missing_return"], "fully unannot%", out[name]["pct_funcs_fully_unannotated"])
    (DATA / "C_type_escapes.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

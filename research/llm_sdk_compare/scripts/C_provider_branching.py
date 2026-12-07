"""Count provider-name branching via AST.

Two kinds of comparisons are counted in every non-test module of each package:

1. provider_compare: a Compare (==, !=, in, not in) between an expression whose name
   contains "provider" (custom_llm_provider, provider, self.provider_name, ...) and a str
   constant / tuple|list|set of str constants / `LlmProviders.X` / `LLMProvider.X`.
   `match <...provider...>: case "x"` arms are counted too.
2. model_sniff: `"<str>" in <expr named *model*>`, `<*model*>.startswith/endswith("...")`,
   and `<*model*> == "<str>"` -- model-name string sniffing.

Also reports the longest `if/elif` chain whose tests contain a provider_compare
(file:line, length) and the longest `match` on a provider expression.
Writes data/C_provider_branching.json.

Run: .venvs/tools/bin/python scripts/C_provider_branching.py
"""

import ast
import json
from collections import Counter
from pathlib import Path

SRC = Path("/home/user/src")
DATA = Path("/home/user/Kiln/research/llm_sdk_compare/data")
PACKAGES = {
    "litellm": SRC / "litellm/litellm",
    "any-llm": SRC / "any-llm/src/any_llm",
    "pydantic-ai": SRC / "pydantic-ai/pydantic_ai_slim/pydantic_ai",
    "llm": SRC / "llm/llm",
}
ENUM_NAMES = {"LlmProviders", "LLMProvider", "LiteLLMProviders"}


def ident(node: ast.AST) -> str:
    """Rightmost identifier of a Name / Attribute / Call-of-attr / Subscript chain, lower-case."""
    if isinstance(node, ast.Name):
        return node.id.lower()
    if isinstance(node, ast.Attribute):
        return node.attr.lower()
    if isinstance(node, ast.Subscript):
        # kwargs["custom_llm_provider"], optional_params.get(...) handled below
        sl = node.slice
        if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
            return sl.value.lower()
        return ident(node.value)
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr == "get" and node.args:
            a = node.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                return a.value.lower()
        if isinstance(f, ast.Attribute) and f.attr in ("lower", "strip", "value"):
            return ident(f.value)
    if isinstance(node, ast.BoolOp):
        return ident(node.values[0])
    return ""


def is_str_const(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in ENUM_NAMES:
        return True
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute) and node.value.attr in ENUM_NAMES:
        return True
    if isinstance(node, ast.Attribute) and node.attr == "value":
        return is_str_const(node.value)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)) and node.elts:
        return all(is_str_const(e) for e in node.elts)
    return False


def is_providerish(node: ast.AST) -> bool:
    n = ident(node)
    return "provider" in n and "providers" != n


def is_modelish(node: ast.AST) -> bool:
    n = ident(node)
    return "model" in n and "provider" not in n


def provider_compares(test: ast.AST) -> int:
    c = 0
    for node in ast.walk(test):
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, right = node.left, node.comparators[0]
            if isinstance(node.ops[0], (ast.Eq, ast.NotEq, ast.In, ast.NotIn, ast.Is, ast.IsNot)):
                if (is_providerish(left) and is_str_const(right)) or (is_providerish(right) and is_str_const(left)):
                    c += 1
    return c


def model_sniffs(tree: ast.AST) -> list[int]:
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, right = node.left, node.comparators[0]
            op = node.ops[0]
            if isinstance(op, (ast.In, ast.NotIn)) and isinstance(left, ast.Constant) and isinstance(left.value, str) and is_modelish(right):
                lines.append(node.lineno)
            elif isinstance(op, (ast.Eq, ast.NotEq)) and (
                (is_modelish(left) and isinstance(right, ast.Constant) and isinstance(right.value, str))
                or (is_modelish(right) and isinstance(left, ast.Constant) and isinstance(left.value, str))
            ):
                lines.append(node.lineno)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("startswith", "endswith"):
            if is_modelish(node.func.value) and node.args and is_str_const(node.args[0]):
                lines.append(node.lineno)
    return lines


def if_chains(tree: ast.AST) -> list[tuple[int, int]]:
    """(lineno, length) for each maximal if/elif chain where >=1 test has a provider compare.

    Length counts consecutive arms whose test contains a provider compare."""
    elif_nodes: set[int] = set()
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and id(node) not in elif_nodes:
            n, length, best = node, 0, 0
            while True:
                if provider_compares(n.test):
                    length += 1
                    best = max(best, length)
                else:
                    length = 0
                if len(n.orelse) == 1 and isinstance(n.orelse[0], ast.If):
                    n = n.orelse[0]
                    elif_nodes.add(id(n))
                else:
                    break
            if best:
                out.append((node.lineno, best))
    return out


def match_arms(tree: ast.AST) -> list[tuple[int, int]]:
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Match) and is_providerish(node.subject):
            out.append((node.lineno, len(node.cases)))
    return out


def main() -> None:
    res = {}
    for name, root in PACKAGES.items():
        files = [f for f in root.rglob("*.py") if not ({"tests", "test"} & set(f.parts)) and not f.name.startswith("test_")]
        total_cmp = 0
        cmp_in_if = 0
        sniff = 0
        per_file: Counter = Counter()
        sniff_file: Counter = Counter()
        chains = []
        matches = []
        sloc = 0
        for f in files:
            text = f.read_text(encoding="utf-8", errors="replace")
            sloc += sum(1 for line in text.splitlines() if line.strip() and not line.strip().startswith("#"))
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            rel = str(f).replace(str(SRC) + "/", "")
            n_all = provider_compares(tree)
            total_cmp += n_all
            per_file[rel] += n_all
            for node in ast.walk(tree):
                if isinstance(node, (ast.If, ast.IfExp, ast.While)):
                    cmp_in_if += provider_compares(node.test)
            s = model_sniffs(tree)
            sniff += len(s)
            sniff_file[rel] += len(s)
            chains += [(f"{rel}:{ln}", n) for ln, n in if_chains(tree)]
            matches += [(f"{rel}:{ln}", n) for ln, n in match_arms(tree)]
        chains.sort(key=lambda t: -t[1])
        matches.sort(key=lambda t: -t[1])
        res[name] = {
            "files": len(files),
            "nonblank_noncomment_lines": sloc,
            "provider_compares_total": total_cmp,
            "provider_compares_in_if_tests": cmp_in_if,
            "provider_compares_per_KLOC": round(total_cmp / (sloc / 1000), 2),
            "model_name_sniffs": sniff,
            "model_name_sniffs_per_KLOC": round(sniff / (sloc / 1000), 2),
            "if_chains_with_provider_tests": len(chains),
            "longest_if_elif_chains": chains[:8],
            "longest_provider_match": matches[:5],
            "top_files_provider_compares": per_file.most_common(10),
            "top_files_model_sniffs": sniff_file.most_common(8),
        }
        r = res[name]
        print(f"{name}: provider_cmp={total_cmp} (in if: {cmp_in_if}) per KLOC={r['provider_compares_per_KLOC']} sniffs={sniff} chains={len(chains)}")
        print("   longest chains:", chains[:4], " match:", matches[:2])
        print("   top files:", per_file.most_common(5))
    (DATA / "C_provider_branching.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()

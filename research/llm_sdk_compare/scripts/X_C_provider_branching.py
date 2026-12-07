"""Provider-name branching for the translation-layer scopes: the AST helpers of C_provider_branching.py are reused
unchanged (provider_compares / model_sniffs / if_chains / match_arms); only the file sets differ (X_C_scopes.py).
Writes data/X_C_provider_branching.json.
Run: .venvs/tools/bin/python scripts/X_C_provider_branching.py
"""

import ast
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from C_provider_branching import if_chains, match_arms, model_sniffs, provider_compares  # noqa: E402
from X_C_scopes import ALL_SCOPES, DATA, rel, translation_files  # noqa: E402


def main() -> None:
    res = {}
    for name in ALL_SCOPES:
        files = translation_files(name)
        total_cmp = cmp_in_if = sniff = sloc = 0
        per_file: Counter = Counter()
        sniff_file: Counter = Counter()
        chains: list = []
        matches: list = []
        for f in files:
            text = f.read_text(encoding="utf-8", errors="replace")
            sloc += sum(1 for line in text.splitlines() if line.strip() and not line.strip().startswith("#"))
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            r = rel(f)
            n_all = provider_compares(tree)
            total_cmp += n_all
            per_file[r] += n_all
            for node in ast.walk(tree):
                if isinstance(node, (ast.If, ast.IfExp, ast.While)):
                    cmp_in_if += provider_compares(node.test)
            s = model_sniffs(tree)
            sniff += len(s)
            sniff_file[r] += len(s)
            chains += [(f"{r}:{ln}", n) for ln, n in if_chains(tree)]
            matches += [(f"{r}:{ln}", n) for ln, n in match_arms(tree)]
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
            "longest_if_elif_chains": chains[:6],
            "longest_provider_match": matches[:3],
            "top_files_provider_compares": [x for x in per_file.most_common(6) if x[1]],
            "top_files_model_sniffs": [x for x in sniff_file.most_common(6) if x[1]],
        }
        r_ = res[name]
        print(f"{name}: provider_cmp={total_cmp} ({r_['provider_compares_per_KLOC']}/KLOC) sniffs={sniff} ({r_['model_name_sniffs_per_KLOC']}/KLOC) chains={len(chains)} longest={chains[:2]} match={matches[:1]}")
        print("    top cmp:", r_["top_files_provider_compares"][:3], " top sniff:", r_["top_files_model_sniffs"][:3])
    (DATA / "X_C_provider_branching.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()

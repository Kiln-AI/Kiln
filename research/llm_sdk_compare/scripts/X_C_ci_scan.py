"""Scan .github/workflows of each repo for: runner OSes, python versions, secrets referenced,
coverage thresholds, publishing/attestation/signing, action pinning (SHA vs tag), and security tooling.
Writes data/X_C_ci_scan.json (copy of C_ci_scan.py pointed at the six extension libraries, /home/user/src2).
Also records type-checker and coverage config lines found in pyproject/setup files and workflow runs of mypy/pyright/ty.
"""

import json
import re
from collections import Counter
from pathlib import Path

SRC = Path("/home/user/src2")
DATA = Path("/home/user/Kiln/research/llm_sdk_compare/data")
REPOS = [
    "langchain-ai_langchain",
    "langchain-ai_langchain-google",
    "langchain-ai_langchain-aws",
    "run-llama_llama_index",
    "strands-agents_harness-sdk",
    "567-labs_instructor",
    "vercel-labs_ai-python",
    "andrewyng_aisuite",
]

USES = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.M)
SHA = re.compile(r"@[0-9a-f]{40}$")


def main() -> None:
    out = {}
    for repo in REPOS:
        wf_dir = SRC / repo / ".github/workflows"
        wfs = sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml")))
        runners: Counter = Counter()
        pyvers: set[str] = set()
        secrets: Counter = Counter()
        uses_total = uses_sha = uses_local = 0
        unpinned: Counter = Counter()
        flags: dict[str, list[str]] = {
            k: []
            for k in [
                "pypi_publish_action",
                "id_token_write",
                "attestations",
                "sigstore",
                "twine_or_token_upload",
                "uv_publish",
                "codeql",
                "zizmor",
                "scorecard",
                "osv",
                "dependency_review",
                "harden_runner",
                "coverage_fail_under",
                "typecheck_mypy",
                "typecheck_pyright",
                "typecheck_ty",
                "make_lint_or_check",
            ]
        }
        for wf in wfs:
            t = wf.read_text(errors="replace")
            name = wf.name
            for m in re.finditer(r"runs-on:\s*(.+)", t):
                runners[m.group(1).strip()] += 1
            for m in re.finditer(r"\b(?:os|runner|platform)\s*:\s*\[([^\]]+)\]", t):
                for x in m.group(1).split(","):
                    runners["matrix:" + x.strip().strip("'\"")] += 1
            for m in re.finditer(r"(windows-[\w.]+|macos-[\w.]+)", t):
                runners["mention:" + m.group(1)] += 1
            for m in re.finditer(r"python-version\s*:\s*(\[[^\]]+\]|['\"]?[\d.]+['\"]?)", t):
                for v in re.findall(r"3\.\d+", m.group(1)):
                    pyvers.add(v)
            for m in re.finditer(r"secrets\.([A-Z0-9_]+)", t):
                secrets[m.group(1)] += 1
            for m in USES.finditer(t):
                ref = m.group(1)
                if ref.startswith("./"):
                    uses_local += 1
                    continue
                uses_total += 1
                if SHA.search(ref):
                    uses_sha += 1
                else:
                    unpinned[ref] += 1
            checks = {
                "pypi_publish_action": "pypa/gh-action-pypi-publish" in t,
                "id_token_write": re.search(r"id-token:\s*write", t) is not None,
                "attestations": re.search(r"attestations:\s*true|attest-build-provenance|actions/attest", t) is not None,
                "sigstore": "sigstore" in t.lower(),
                "twine_or_token_upload": re.search(r"twine upload|PYPI_(API_)?TOKEN|TWINE_PASSWORD|password:\s*\$\{\{\s*secrets", t) is not None,
                "uv_publish": "uv publish" in t,
                "codeql": "github/codeql-action" in t,
                "zizmor": "zizmor" in t,
                "scorecard": "ossf/scorecard-action" in t,
                "osv": "osv-scanner" in t or "google/osv" in t,
                "dependency_review": "dependency-review-action" in t,
                "harden_runner": "step-security/harden-runner" in t,
                "coverage_fail_under": re.search(r"fail[-_]under|--cov-fail-under|fail_under", t) is not None,
                "typecheck_mypy": re.search(r"\bmypy\b", t) is not None,
                "typecheck_pyright": re.search(r"\b(based)?pyright\b", t) is not None,
                "typecheck_ty": re.search(r"\bty check\b|\buvx? ty\b|\bty==", t) is not None,
                "make_lint_or_check": re.search(r"make (lint|check|typecheck|type)", t) is not None,
            }
            for k, v in checks.items():
                if v:
                    flags[k].append(name)
        repo_root = SRC / repo
        extra_files = {
            p: (repo_root / p).exists()
            for p in [
                "uv.lock",
                "poetry.lock",
                "requirements.txt",
                ".github/dependabot.yml",
                ".github/dependabot.yaml",
                ".github/renovate.json",
                "renovate.json",
                "SECURITY.md",
                ".github/SECURITY.md",
                ".github/zizmor.yml",
                "zizmor.yml",
                ".github/CODEOWNERS",
                "codecov.yml",
                ".github/codecov.yml",
            ]
        }
        cov_cfg = []
        for p in ["pyproject.toml", "codecov.yml", ".github/codecov.yml", ".coveragerc", "setup.cfg", "Makefile"]:
            f = repo_root / p
            if f.exists():
                for line in f.read_text(errors="replace").splitlines():
                    if re.search(r"fail_under|fail-under|target:\s*\d|threshold", line):
                        cov_cfg.append(f"{p}: {line.strip()}")
        # type-checker configuration anywhere in the repo's pyproject.toml / mypy.ini / pyrightconfig / ty.toml files
        tc_cfg = []
        for f in sorted(
            list(repo_root.rglob("pyproject.toml")) + list(repo_root.rglob("mypy.ini")) + list(repo_root.rglob("pyrightconfig.json")) + list(repo_root.rglob("ty.toml"))
        ):
            if any(x in f.parts for x in ("node_modules", ".venv", "tests", "test", "examples", "docs", "cookbooks")):
                continue
            for line in f.read_text(errors="replace").splitlines():
                if re.search(r"^\[tool\.(mypy|pyright|basedpyright|ty)|^strict\s*=|typeCheckingMode|disallow_untyped_defs|disallow_any|warn_return_any", line.strip()):
                    tc_cfg.append(f"{f.relative_to(repo_root)}: {line.strip()}")
        out[repo] = {
            "typecheck_config_lines": tc_cfg[:60],
            "typecheck_config_lines_total": len(tc_cfg),
            "n_workflows": len(wfs),
            "runners": dict(runners.most_common()),
            "python_versions_mentioned": sorted(pyvers, key=lambda v: int(v.split(".")[1])),
            "secrets_referenced": dict(secrets.most_common()),
            "actions_uses_external": uses_total,
            "actions_pinned_by_sha": uses_sha,
            "actions_pinned_pct": round(100 * uses_sha / max(1, uses_total), 1),
            "actions_unpinned_examples": dict(unpinned.most_common(8)),
            "local_actions": uses_local,
            "flags": flags,
            "files_present": extra_files,
            "coverage_config_lines": cov_cfg[:12],
        }
        print(repo, json.dumps({k: out[repo][k] for k in ["n_workflows", "python_versions_mentioned", "actions_pinned_pct"]}))
    (DATA / "X_C_ci_scan.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

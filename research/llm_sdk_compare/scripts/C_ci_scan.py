"""Scan .github/workflows of each repo for: runner OSes, python versions, secrets referenced,
coverage thresholds, publishing/attestation/signing, action pinning (SHA vs tag), and security tooling.
Writes data/C_ci_scan.json. Regex-level scan; findings are then spot-checked by hand in C_architecture.md.
"""

import json
import re
from collections import Counter
from pathlib import Path

SRC = Path("/home/user/src")
DATA = Path("/home/user/Kiln/research/llm_sdk_compare/data")
REPOS = ["litellm", "any-llm", "pydantic-ai", "llm"]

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
        out[repo] = {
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
    (DATA / "C_ci_scan.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

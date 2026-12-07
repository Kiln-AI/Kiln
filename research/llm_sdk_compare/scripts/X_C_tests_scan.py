"""Test-suite size for the six extension libraries, scoped like the translation layer (section C §9 analogue).

Counts `def test_` / `async def test_` in test files under each scope's test directories and the number of committed
VCR-style cassette files (yaml/json under a directory whose name contains "cassette"). Writes data/X_C_tests_scan.json.
Run: .venvs/tools/bin/python scripts/X_C_tests_scan.py
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from X_C_scopes import DATA, SRC2  # noqa: E402

LC = "langchain-ai_langchain/libs"
LII = "run-llama_llama_index/llama-index-integrations/llms"
TEST_DIRS: dict[str, list[str]] = {
    "langchain": [
        f"{LC}/core/tests",
        f"{LC}/partners/openai/tests",
        f"{LC}/partners/anthropic/tests",
        "langchain-ai_langchain-google/libs/genai/tests",
        "langchain-ai_langchain-aws/libs/aws/tests",
        f"{LC}/langchain_v1/tests",
        f"{LC}/standard-tests",
    ],
    "llamaindex": [
        "run-llama_llama_index/llama-index-core/tests",
        f"{LII}/llama-index-llms-openai/tests",
        f"{LII}/llama-index-llms-anthropic/tests",
        f"{LII}/llama-index-llms-google-genai/tests",
        f"{LII}/llama-index-llms-bedrock-converse/tests",
    ],
    "strands": [
        "strands-agents_harness-sdk/strands-py/tests",
        "strands-agents_harness-sdk/strands-py/tests_integ",
    ],
    "instructor": ["567-labs_instructor/tests"],
    "ai": ["vercel-labs_ai-python/tests"],
    "aisuite": ["andrewyng_aisuite/tests"],
}
# Provider-specific test subsets (unit + integration) where the layout makes it easy.
TEST_RX = re.compile(r"^\s*(?:async\s+)?def\s+test_", re.M)


def main() -> None:
    out = {}
    for lib, dirs in TEST_DIRS.items():
        files = 0
        tests = 0
        sloc = 0
        cassettes = 0
        per_dir = {}
        for d in dirs:
            p = SRC2 / d
            if not p.exists():
                per_dir[d] = "missing"
                continue
            n_t = 0
            for f in p.rglob("*.py"):
                txt = f.read_text(encoding="utf-8", errors="replace")
                k = len(TEST_RX.findall(txt))
                if k or f.name.startswith("test_"):
                    files += 1
                n_t += k
                sloc += sum(1 for line in txt.splitlines() if line.strip() and not line.strip().startswith("#"))
            tests += n_t
            c = sum(
                1
                for f in p.rglob("*")
                if f.is_file() and f.suffix in (".yaml", ".yml", ".json", ".gz") and any("cassette" in x.lower() for x in f.parts)
            )
            cassettes += c
            per_dir[d] = {"test_functions": n_t, "cassettes": c}
        out[lib] = {"test_files": files, "test_functions": tests, "test_nonblank_lines": sloc, "cassette_files": cassettes, "per_dir": per_dir}
        print(lib, {k: v for k, v in out[lib].items() if k != "per_dir"})
    (DATA / "X_C_tests_scan.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

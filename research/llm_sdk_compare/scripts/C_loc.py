"""LOC per library package and per provider (Anthropic / OpenAI / Google / Bedrock).

SLOC = radon raw `sloc` (source lines: non-blank, non-comment, docstrings excluded as
multi-line strings are counted in `multi`). Also reports physical `loc`.
Run with the tools venv:  .venvs/tools/bin/python scripts/C_loc.py
Writes data/C_loc.json.
"""

import json
from pathlib import Path

from radon.raw import analyze

SRC = Path("/home/user/src")
OUT = Path("/home/user/Kiln/research/llm_sdk_compare/data/C_loc.json")

PACKAGES = {
    "litellm": SRC / "litellm/litellm",
    "any-llm": SRC / "any-llm/src/any_llm",
    "pydantic-ai": SRC / "pydantic-ai/pydantic_ai_slim/pydantic_ai",
    "llm": SRC / "llm/llm",
}

# Sub-scopes of the litellm package, since `litellm/proxy` is an entire gateway product.
LITELLM_SCOPES = {
    "proxy": ["proxy"],
    "enterprise": ["enterprise"],
    "llms": ["llms"],
    "litellm_core_utils": ["litellm_core_utils"],
    "integrations": ["integrations"],
    "types": ["types"],
}

P = "pydantic_ai_slim/pydantic_ai/"
PROVIDERS: dict[str, dict[str, list[str]]] = {
    "litellm": {
        "anthropic_all": ["litellm/llms/anthropic"],
        "anthropic_chat": ["litellm/llms/anthropic/chat"],
        "openai_all": ["litellm/llms/openai"],
        "openai_chat": ["litellm/llms/openai/chat", "litellm/llms/openai/openai.py"],
        "google_all": ["litellm/llms/gemini", "litellm/llms/vertex_ai"],
        "google_chat": [
            "litellm/llms/gemini/chat",
            "litellm/llms/vertex_ai/gemini",
            "litellm/llms/vertex_ai/vertex_llm_base.py",
        ],
        "bedrock_all": ["litellm/llms/bedrock"],
        "bedrock_chat": ["litellm/llms/bedrock/chat", "litellm/llms/bedrock/base_aws_llm.py"],
        # shared provider-specific message conversion lives outside llms/
        "prompt_templates_factory": ["litellm/litellm_core_utils/prompt_templates/factory.py"],
        "streaming_handler": ["litellm/litellm_core_utils/streaming_handler.py"],
        "utils.py": ["litellm/utils.py"],
        "main.py": ["litellm/main.py"],
    },
    "any-llm": {
        "anthropic_all": ["src/any_llm/providers/anthropic"],
        "openai_all": ["src/any_llm/providers/openai"],
        "google_all": ["src/any_llm/providers/gemini", "src/any_llm/providers/vertexai"],
        "bedrock_all": ["src/any_llm/providers/bedrock"],
    },
    "pydantic-ai": {
        "anthropic_all": [
            P + "models/anthropic",
            P + "models/_anthropic_max_tokens.py",
            P + "models/_anthropic_sampling.py",
            P + "models/_anthropic_schema_limits.py",
            P + "providers/anthropic.py",
        ],
        "openai_all": [
            P + "models/openai",
            P + "models/openai_decisions.py",
            P + "providers/openai.py",
            P + "providers/openai_decisions.py",
        ],
        "google_all": [
            P + "models/google.py",
            P + "models/google_decisions.py",
            P + "models/_google_common.py",
            P + "models/_google_batch.py",
            P + "models/_google_computer.py",
            P + "models/google_interactions",
            P + "providers/google.py",
            P + "providers/google_cloud.py",
        ],
        "bedrock_all": [P + "models/bedrock.py", P + "providers/bedrock.py", P + "providers/_bedrock_model_names.py"],
        "messages.py": [P + "messages.py"],
        "direct.py": [P + "direct.py"],
        "models/__init__.py": [P + "models/__init__.py"],
    },
    "llm": {
        "openai_all": ["llm/default_plugins/openai_models.py"],
        "models.py": ["llm/models.py"],
        "cli.py": ["llm/cli.py"],
    },
}
REPO_ROOT = {
    "litellm": SRC / "litellm",
    "any-llm": SRC / "any-llm",
    "pydantic-ai": SRC / "pydantic-ai",
    "llm": SRC / "llm",
}


def is_test(p: Path) -> bool:
    parts = set(p.parts)
    return bool(parts & {"tests", "test"}) or p.name.startswith("test_") or p.name.endswith("_test.py")


def py_files(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        if p.is_file() and p.suffix == ".py":
            files.append(p)
        elif p.is_dir():
            files.extend(f for f in p.rglob("*.py") if not is_test(f))
    return files


def measure(files: list[Path]) -> dict[str, int]:
    tot = {"files": 0, "loc": 0, "sloc": 0, "comments": 0, "multi": 0, "blank": 0}
    for f in files:
        try:
            r = analyze(f.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            # radon can fail on new syntax; fall back to physical/non-blank lines
            txt = f.read_text(encoding="utf-8", errors="replace").splitlines()
            tot["files"] += 1
            tot["loc"] += len(txt)
            tot["sloc"] += sum(1 for line in txt if line.strip() and not line.strip().startswith("#"))
            continue
        tot["files"] += 1
        tot["loc"] += r.loc
        tot["sloc"] += r.sloc
        tot["comments"] += r.comments
        tot["multi"] += r.multi
        tot["blank"] += r.blank
    return tot


def main() -> None:
    out: dict = {"packages": {}, "litellm_scopes": {}, "providers": {}}
    for name, path in PACKAGES.items():
        out["packages"][name] = measure(py_files([path]))
    lit = PACKAGES["litellm"]
    scoped_total = 0
    for scope, subs in LITELLM_SCOPES.items():
        m = measure(py_files([lit / s for s in subs]))
        out["litellm_scopes"][scope] = m
        if scope in ("proxy", "enterprise"):
            scoped_total += m["sloc"]
    out["litellm_scopes"]["sdk_excluding_proxy_enterprise_sloc"] = out["packages"]["litellm"]["sloc"] - scoped_total
    for lib, scopes in PROVIDERS.items():
        out["providers"][lib] = {}
        for scope, rels in scopes.items():
            out["providers"][lib][scope] = measure(py_files([REPO_ROOT[lib] / r for r in rels]))
    OUT.write_text(json.dumps(out, indent=2))
    for k, v in out["packages"].items():
        print(f"{k:12s} files={v['files']:5d} sloc={v['sloc']:8d} loc={v['loc']:8d}")
    print("litellm scopes:", {k: (v["sloc"] if isinstance(v, dict) else v) for k, v in out["litellm_scopes"].items()})
    for lib, d in out["providers"].items():
        print(lib, {k: v["sloc"] for k, v in d.items()})


if __name__ == "__main__":
    main()

"""Shared scope definitions for the X_C_* scripts (extension of section C to six more libraries).

Each library is scoped to its provider-translation ("call any LLM") layer, not the whole framework:

* ``translation``: the union of files measured for complexity, duplication, branching, type escapes and pyright.
* ``providers``: per-provider subsets (Anthropic / OpenAI / Google / Bedrock), for LOC only.
* ``package``: a broader context scope (the full distribution(s) that must be installed), for LOC only.

Paths are relative to SRC2 (/home/user/src2, shallow clones). ``REFERENCE`` holds translation-only scopes for
three of the original libraries (under /home/user/src) so that the new numbers can be compared like for like:
the original section C measured whole packages.

Not a runnable script: imported by the other X_C_* scripts.
"""

from pathlib import Path

SRC2 = Path("/home/user/src2")
SRC = Path("/home/user/src")
DATA = Path("/home/user/Kiln/research/llm_sdk_compare/data")

LC = "langchain-ai_langchain/libs"
LCC = f"{LC}/core/langchain_core"
LCO = f"{LC}/partners/openai/langchain_openai"
LCAN = f"{LC}/partners/anthropic/langchain_anthropic"
LCG = "langchain-ai_langchain-google/libs/genai/langchain_google_genai"
LCA = "langchain-ai_langchain-aws/libs/aws/langchain_aws"
BT = f"{LCC}/messages/block_translators"

LI = "run-llama_llama_index"
LIC = f"{LI}/llama-index-core/llama_index/core"
LII = f"{LI}/llama-index-integrations/llms"

ST = "strands-agents_harness-sdk/strands-py/src/strands"
IN = "567-labs_instructor/instructor"
AI = "vercel-labs_ai-python/src/ai"
AS = "andrewyng_aisuite/aisuite"

LIBS: dict[str, dict] = {
    "langchain": {
        "providers": {
            # Partner chat code plus the matching langchain-core v1 block translator.
            "anthropic": [
                f"{LCAN}/chat_models.py",
                f"{LCAN}/_client_utils.py",
                f"{LCAN}/_compat.py",
                f"{LCAN}/_sdk_compat.py",
                f"{LCAN}/_stream_timeout.py",
                f"{LCAN}/output_parsers.py",
                f"{BT}/anthropic.py",
            ],
            "openai": [f"{LCO}/chat_models", f"{LCO}/_compat.py", f"{BT}/openai.py"],
            "google": [
                f"{LCG}/chat_models.py",
                f"{LCG}/_common.py",
                f"{LCG}/_compat.py",
                f"{LCG}/_function_utils.py",
                f"{LCG}/_image_utils.py",
                f"{LCG}/_enums.py",
                f"{LCG}/utils.py",
                f"{BT}/google_genai.py",
            ],
            "bedrock": [
                f"{LCA}/chat_models/bedrock_converse.py",
                f"{LCA}/chat_models/_compat.py",
                f"{LCA}/chat_models/_anthropic_utils.py",
                f"{LCA}/function_calling.py",
                f"{LCA}/utils.py",
                f"{BT}/bedrock_converse.py",
            ],
            "core_shared": [
                f"{LCC}/language_models",
                f"{LCC}/messages",
                f"{LCC}/outputs",
                f"{LC}/langchain_v1/langchain/chat_models",
            ],
        },
        # translation = union of the provider lists above (computed)
        "package": {
            "langchain_core (whole)": [LCC],
            "langchain_openai (whole)": [LCO],
            "langchain_anthropic (whole)": [LCAN],
            "langchain_google_genai (whole)": [LCG],
            "langchain_aws (whole)": [LCA],
            "langchain v1 (whole)": [f"{LC}/langchain_v1/langchain"],
        },
    },
    "llamaindex": {
        "providers": {
            "anthropic": [f"{LII}/llama-index-llms-anthropic/llama_index/llms/anthropic"],
            "openai": [f"{LII}/llama-index-llms-openai/llama_index/llms/openai"],
            "google": [f"{LII}/llama-index-llms-google-genai/llama_index/llms/google_genai"],
            "bedrock": [f"{LII}/llama-index-llms-bedrock-converse/llama_index/llms/bedrock_converse"],
            "core_shared": [f"{LIC}/llms", f"{LIC}/base/llms"],
        },
        "package": {
            "llama_index.core (whole)": [LIC],
            "4 llms integrations": [
                f"{LII}/llama-index-llms-anthropic/llama_index",
                f"{LII}/llama-index-llms-openai/llama_index",
                f"{LII}/llama-index-llms-google-genai/llama_index",
                f"{LII}/llama-index-llms-bedrock-converse/llama_index",
            ],
        },
    },
    "strands": {
        "providers": {
            "anthropic": [f"{ST}/models/anthropic.py"],
            "openai": [
                f"{ST}/models/openai.py",
                f"{ST}/models/openai_responses.py",
                f"{ST}/models/_openai_bedrock.py",
                f"{ST}/models/_openai_cache.py",
                f"{ST}/models/_openai_errors.py",
            ],
            "google": [f"{ST}/models/gemini.py"],
            "bedrock": [f"{ST}/models/bedrock.py"],
            "other_models_and_shared": [f"{ST}/models"],  # remainder of models/ (dedup in union)
            "types": [f"{ST}/types"],
        },
        "package": {"strands (whole)": [ST]},
    },
    "instructor": {
        "providers": {
            "anthropic": [f"{IN}/v2/providers/anthropic", f"{IN}/v2/providers/claude.py"],
            "openai": [f"{IN}/v2/providers/openai", f"{IN}/v2/core/openai_endpoints.py"],
            "google": [f"{IN}/v2/providers/genai", f"{IN}/v2/providers/gemini", f"{IN}/v2/providers/vertexai"],
            "bedrock": [f"{IN}/v2/providers/bedrock"],
            "core_shared": [f"{IN}/v2"],  # rest of v2: auto_client (from_provider), core, dsl, validation
        },
        "package": {"instructor (whole)": [IN]},
    },
    "ai": {
        "providers": {
            "anthropic": [f"{AI}/providers/anthropic"],
            "openai": [f"{AI}/providers/openai"],
            "google": [],  # no direct provider; only via providers/ai_gateway
            "bedrock": [],  # no direct provider; only via providers/ai_gateway
            "ai_gateway": [f"{AI}/providers/ai_gateway"],
            "core_shared": [
                f"{AI}/providers",
                f"{AI}/models",
                f"{AI}/types",
                f"{AI}/ops",
                f"{AI}/errors.py",
                f"{AI}/_modelsdev.py",
            ],
        },
        "package": {"ai (whole)": [AI]},
    },
    "aisuite": {
        "providers": {
            "anthropic": [f"{AS}/providers/anthropic_provider.py"],
            "openai": [f"{AS}/providers/openai_provider.py"],
            "google": [f"{AS}/providers/gemini_provider.py", f"{AS}/providers/google_provider.py"],
            "bedrock": [f"{AS}/providers/aws_provider.py"],
            "core_shared": [
                f"{AS}/client.py",
                f"{AS}/provider.py",
                f"{AS}/framework",
                f"{AS}/providers",
                f"{AS}/utils/tools.py",
            ],
        },
        "package": {"aisuite (whole)": [AS]},
    },
}

# Translation-layer scopes for the original libraries, measured with the same X_C scripts for a like-for-like row.
REFERENCE: dict[str, list[str]] = {
    "ref_litellm_4providers": [
        "litellm/litellm/llms/anthropic",
        "litellm/litellm/llms/openai",
        "litellm/litellm/llms/gemini",
        "litellm/litellm/llms/vertex_ai",
        "litellm/litellm/llms/bedrock",
        "litellm/litellm/litellm_core_utils/prompt_templates/factory.py",
        "litellm/litellm/litellm_core_utils/streaming_handler.py",
        "litellm/litellm/main.py",
    ],
    "ref_any-llm": ["any-llm/src/any_llm"],
    "ref_pydantic-ai_models": [
        "pydantic-ai/pydantic_ai_slim/pydantic_ai/models",
        "pydantic-ai/pydantic_ai_slim/pydantic_ai/providers",
        "pydantic-ai/pydantic_ai_slim/pydantic_ai/messages.py",
        "pydantic-ai/pydantic_ai_slim/pydantic_ai/direct.py",
    ],
}


def is_test(p: Path) -> bool:
    parts = set(p.parts)
    return bool(parts & {"tests", "test"}) or p.name.startswith("test_") or p.name.endswith("_test.py")


def expand(base: Path, rels: list[str]) -> list[Path]:
    files: list[Path] = []
    for r in rels:
        p = base / r
        if p.is_file() and p.suffix == ".py":
            files.append(p)
        elif p.is_dir():
            files.extend(f for f in p.rglob("*.py") if not is_test(f))
        elif not p.exists():
            raise FileNotFoundError(p)
    return sorted(set(files))


def translation_files(lib: str) -> list[Path]:
    """Union of all provider/core scopes of a library, deduplicated."""
    if lib in REFERENCE:
        return expand(SRC, REFERENCE[lib])
    rels = [r for rs in LIBS[lib]["providers"].values() for r in rs]
    return expand(SRC2, rels)


ALL_SCOPES = list(LIBS) + list(REFERENCE)


def rel(p: Path | str) -> str:
    return str(p).replace(str(SRC2) + "/", "").replace(str(SRC) + "/", "")

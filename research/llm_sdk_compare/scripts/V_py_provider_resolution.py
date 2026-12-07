"""Offline probe: which of Kiln's providers does `ai` (Vercel AI SDK for Python) resolve to a direct adapter?

For every models.dev provider id that maps to a Kiln provider, call `ai.get_provider(id)` and record the concrete
provider class, or the error. Also records each models.dev provider's `npm` package (the TS AI SDK package name that
ai-python uses as a dispatch key) and the full count of models.dev providers by outcome.
No network: models.dev data ships inside the `modelsdotdev` wheel. No real keys are used.

Run: .venvs/harness_ai_latest/bin/python -I scripts/V_py_provider_resolution.py > data/V_py_raw_provider_resolution.txt
"""

import collections
import importlib.metadata as md

import ai
import modelsdotdev

KILN_TO_MODELSDEV = {
    "openai": "openai",
    "anthropic": "anthropic",
    "gemini_api": "google",
    "vertex": "google-vertex",
    "amazon_bedrock": "amazon-bedrock",
    "azure_openai": "azure",
    "groq": "groq",
    "ollama": "ollama",
    "openrouter": "openrouter",
    "together_ai": "togetherai",
    "cerebras": "cerebras",
    "huggingface": "huggingface",
    "fireworks_ai": "fireworks-ai",
    "cloudflare": "cloudflare-workers-ai",
    "typesafe": "typesafe",
    "siliconflow_cn": "siliconflow-cn",
    "docker_model_runner": "(none: OpenAI-compatible base_url)",
    "featherless_ai": "featherless",
    "openai_compatible": "(none: OpenAI-compatible base_url)",
    "kiln_custom_registry": "(none: OpenAI-compatible base_url)",
    "vercel (gateway)": "vercel",
}


def outcome(pid: str) -> str:
    try:
        p = ai.get_provider(pid)
    except Exception as exc:
        return f"ERROR {type(exc).__name__}: {exc}"
    return f"{type(p).__name__} base_url={getattr(p, 'default_base_url', '?')}"


def main() -> None:
    print("ai", md.version("ai"), "modelsdotdev", md.version("modelsdotdev"))
    providers = {p.id: p for p in modelsdotdev.iter_providers()}
    print(
        f"\n== Kiln providers -> ai.get_provider()  (models.dev entries: {len(providers) or 'n/a'})"
    )
    for kiln, pid in KILN_TO_MODELSDEV.items():
        if pid.startswith("("):
            print(f"{kiln:22} {pid:28} use ai.get_provider('openai', base_url=...)")
            continue
        mp = providers.get(pid) or modelsdotdev.get_provider_by_id(pid)
        npm = getattr(mp, "npm", None) if mp else "NOT IN models.dev"
        print(f"{kiln:22} {pid:28} npm={npm!s:34} -> {outcome(pid)}")

    if providers:
        tally: collections.Counter[str] = collections.Counter()
        npm_tally: collections.Counter[str] = collections.Counter()
        for pid, mp in sorted(providers.items()):
            res = outcome(pid)
            kind = (
                res.split(" ")[0] if not res.startswith("ERROR") else res.split(":")[0]
            )
            tally[kind] += 1
            npm_tally[f"{getattr(mp, 'npm', None)} -> {kind}"] += 1
        print("\n== all models.dev providers by outcome")
        for k, n in tally.most_common():
            print(f"  {k}: {n}")
        print("\n== npm package -> outcome (top 40)")
        for k, n in npm_tally.most_common(40):
            print(f"  {n:4} {k}")

    print("\n== bare and prefixed model ids")
    for mid in [
        "anthropic/claude-haiku-5.5",
        "openai:gpt-5.4-mini",
        "google:gemini-3.5-flash-lite",
        "groq:llama-3.3-70b-versatile",
        "openrouter:openai/gpt-5.4-mini",
        "amazon-bedrock:anthropic.claude",
    ]:
        try:
            m = ai.get_model(mid)
            print(f"  {mid:40} -> provider={type(m.provider).__name__} id={m.id}")
        except Exception as exc:
            print(f"  {mid:40} -> ERROR {type(exc).__name__}: {exc}")


main()

"""Count models.dev providers by the npm (TS AI SDK) package they declare, and map Kiln's providers.

The Python port routes a models.dev provider directly only when its npm package is one it has a Python
equivalent for (src/ai/providers/openai/provider.py:44-48, anthropic/provider.py:47); everything else raises
UnsupportedProviderError (src/ai/providers/base.py:691-712) unless the caller uses the gateway or sets base_url.
Usage: python3 -I scripts/V_ts_modelsdev.py <path to https://models.dev/api.json>
Output: data/V_ts_raw_modelsdev_npm.json
"""
import collections, json, os, sys

d = json.load(open(sys.argv[1]))
PY_DIRECT = {"@ai-sdk/openai", "@ai-sdk/openai-compatible", "@ai-sdk/anthropic"}
c = collections.Counter(p.get("npm") for p in d.values())
kiln = ["openai", "anthropic", "google", "google-vertex", "amazon-bedrock", "azure", "groq", "ollama-cloud",
        "openrouter", "togetherai", "cerebras", "huggingface", "fireworks-ai", "cloudflare-workers-ai",
        "siliconflow-cn"]
out = {
    "fetched": "2026-12-07 from https://models.dev/api.json",
    "providers": len(d),
    "by_npm": c.most_common(),
    "python_direct_by_npm": sum(n for k, n in c.items() if k in PY_DIRECT),
    "first_party_ai_sdk_npm": sum(n for k, n in c.items() if k and k.startswith("@ai-sdk/")),
    "kiln_providers": {k: {"npm": (d.get(k) or {}).get("npm"), "api": (d.get(k) or {}).get("api"),
                           "python_direct": (d.get(k) or {}).get("npm") in PY_DIRECT} for k in kiln},
}
json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "data", "V_ts_raw_modelsdev_npm.json"), "w"), indent=1)
print({k: v for k, v in out.items() if k not in ("by_npm",)})

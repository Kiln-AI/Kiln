"""Build npm downloads API URLs (point = monthly totals) for the TS AI SDK comparison.

api.npmjs.org is blocked from the sandbox, so these URLs were fetched through the Exa fetch tool and the
JSON responses transcribed into data/V_ts_raw_npm_downloads.json. Bulk point queries only work for unscoped packages.
"""
import calendar

MONTHS = [f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13) if not (y == 2026 and m == 12)]
KEY_MONTHS = ["2025-01", "2025-06", "2025-11", "2026-03", "2026-06", "2026-09", "2026-11"]
UNSCOPED = ["ai", "openai", "langchain"]
SCOPED = ["@ai-sdk/openai", "@ai-sdk/anthropic", "@ai-sdk/google", "@ai-sdk/amazon-bedrock",
          "@ai-sdk/openai-compatible", "@ai-sdk/gateway", "@ai-sdk/provider", "@anthropic-ai/sdk",
          "@langchain/core", "@mastra/core", "@openrouter/ai-sdk-provider", "@google/genai"]


def rng(month):
    y, m = map(int, month.split("-"))
    return f"{month}-01:{month}-{calendar.monthrange(y, m)[1]:02d}"


if __name__ == "__main__":
    for mo in MONTHS:
        print(f"https://api.npmjs.org/downloads/point/{rng(mo)}/{','.join(UNSCOPED)}")
    for mo in KEY_MONTHS:
        for p in SCOPED:
            print(f"https://api.npmjs.org/downloads/point/{rng(mo)}/{p}")
    print("https://api.npmjs.org/downloads/point/last-week/ai,openai,langchain")
    for p in SCOPED:
        print(f"https://api.npmjs.org/downloads/point/last-week/{p}")

"""Follow-up probes that explain failures seen in the main E harness run.

1. gemini_low_effort_rate: is "no reasoning returned" on google/gemini-3.5-flash-lite a model
   behaviour? Repeats the reasoning prompt through the plain openai SDK (control) 6 times.
2. pydantic_oai_compat_thinking: pydantic-ai's generic OpenAIChatModel pointed at OpenRouter.
   Does the unified `thinking` setting reach the wire, and does the provider-specific
   `openai_reasoning_effort` setting work instead?

Writes data/E_probes.json.
"""

from __future__ import annotations

import asyncio
import json
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from E_common import (
    OR_BASE,
    OR_KEY,
    REASONING_PROMPT,
    install_http_recorder,
    record_mark,
    records_since,
)

ROOT = Path(__file__).resolve().parent.parent


def gemini_low_effort_rate(n: int = 6) -> list[dict]:
    from openai import OpenAI

    client = OpenAI(base_url=OR_BASE, api_key=OR_KEY, timeout=120)
    out = []
    for effort in ("low", "medium"):
        for _ in range(n):
            r = client.chat.completions.create(
                model="google/gemini-3.5-flash-lite",
                messages=[{"role": "user", "content": REASONING_PROMPT}],
                max_tokens=4000,
                extra_body={"reasoning": {"effort": effort}},
            )
            extra = r.choices[0].message.model_extra or {}
            out.append(
                {
                    "effort": effort,
                    "reasoning_chars": len(extra.get("reasoning") or ""),
                    "reasoning_tokens": getattr(
                        getattr(r.usage, "completion_tokens_details", None),
                        "reasoning_tokens",
                        None,
                    ),
                    "answer": r.choices[0].message.content,
                }
            )
    return out


async def pydantic_oai_compat_thinking() -> list[dict]:
    from pydantic_ai import ModelRequest
    from pydantic_ai.direct import model_request
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    out = []
    for name in (
        "anthropic/claude-haiku-5.5",
        "openai/gpt-5.4-mini",
        "google/gemini-3.5-flash-lite",
    ):
        model = OpenAIChatModel(
            name, provider=OpenAIProvider(base_url=OR_BASE, api_key=OR_KEY)
        )
        for settings in ({"thinking": "low"}, {"openai_reasoning_effort": "low"}):
            mark = record_mark()
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                resp = await model_request(
                    model,
                    [ModelRequest.user_text_prompt(REASONING_PROMPT)],
                    model_settings={"max_tokens": 4000, **settings},
                )
            body = records_since(mark)[-1]["body"]
            out.append(
                {
                    "model": name,
                    "settings": settings,
                    "profile_supports_thinking": model.profile.get("supports_thinking"),
                    "request_reasoning_keys": {
                        k: v for k, v in body.items() if "reason" in k or "think" in k
                    },
                    "response_parts": [type(p).__name__ for p in resp.parts],
                    "warnings": [
                        str(w.message)[:200]
                        for w in caught
                        if not issubclass(w.category, ResourceWarning)
                    ],
                }
            )
    return out


def main() -> None:
    install_http_recorder()
    result = {
        "gemini_low_effort_rate": gemini_low_effort_rate(),
        "pydantic_oai_compat_thinking": asyncio.run(pydantic_oai_compat_thinking()),
    }
    (ROOT / "data" / "E_probes.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()

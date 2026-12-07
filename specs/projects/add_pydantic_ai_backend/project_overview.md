---
status: draft
---

# Add Pydantic AI Backend

Add Pydantic AI as a model-calling backend for Kiln, competing with LiteLLM, and find out which is better.

The goal: build it at ship quality, then run a series of live evaluations across all features to determine if it's good, bad or better, and the details.

## Why we are considering this change

The research on branch `claude/festive-mayer-f94o51` (`research/llm_sdk_compare/REPORT.md`) recommends moving off LiteLLM to Pydantic AI (`pydantic-ai-slim` + `pydantic_ai.direct`), but only after a native-provider spike passes. In short:

- **LiteLLM supply-chain and governance risk.** Two malicious releases in seven months (1.82.7/1.82.8 in March 2026, 1.107.0 in October 2026). The second came out of LiteLLM's own Trusted Publishing pipeline. Most 2026 releases are not attested.
- **LiteLLM weight and platform risk for the desktop app.** The proxy ships inside the SDK: 60 packages, 271 MB, 3.8 s warm import. A compiled Rust extension since July 2026, and a verified Windows wheel bug in Kiln's pinned version (CRLF tokenizer files).
- **LiteLLM code quality.** Vibe-coded feel: a 1,225-line `completion()` with complexity 214, 1,476 provider-name string comparisons, and slow issue closing (16% within 7 days).
- **Pydantic AI's strengths.** A typed message model in which reasoning signatures round-trip for Anthropic (including redacted thinking), Gemini and Bedrock. A 100% coverage gate, pyright strict, every 2026 release attested, a light install (17 packages, 27 MB, 0.6 s import), and fast-rising adoption.
- **What could make it wrong.** Native-provider translation was not tested live in the research (OpenRouter only). Pydantic AI has no rerank and fewer providers. There is migration cost, because LiteLLM types are Kiln's internal model. And LiteLLM's supply-chain risk is partly mitigable by pinning and a cooldown.

This project should settle that question with evidence from Kiln's own tests on native providers.

## Scope

### 1. Improve our testing first

- Lock in, during planning, the list of capabilities our tests must cover. Things like prompt caching, reasoning, reasoning summaries for providers that summarize, etc. That list is the key thing to get right.
- Test suites of various sizes, balancing cost and coverage:
  - "daily": checks the most important models daily.
  - "pre-release": goes deeper, and is also run for core adapter changes.
  - Today we never run the full paid suite because it's too expensive.
- Tests can run against any adapter (LiteLLM, Pydantic AI, and future ones).

### 2. Pydantic AI adapter

A competing adapter to LiteLLM:

- A `pydantic_ai_adapter.py`, parallel to the LiteLLM adapter.
- A test plan for reusing our existing tests, plus any new tests needed.
- A one-off paid sanity-check plan (an agent-run phase).
- A plan for switching over new run configs: a new default version (v1.1 or similar). Old run configs continue to use LiteLLM; new ones use Pydantic AI.
- Get the upsides of dropping LiteLLM while keeping the option:
  - Desktop: import LiteLLM only if a project uses it (lazy load).
  - Library: make LiteLLM an optional extra, `kiln[litellm]` or similar.

### 3. Compare

Run the deep tests on both adapters:

- Does one fare better than the other?
- Does one need fewer hacks to do well?
- Which would require less maintenance?

---
status: complete
---

# Functional Spec: Overhaul Our Adapter

Decisions from Q&A rounds 1 and 2. Research behind these decisions: [research summary](./research/model-layer-migration/summary.md).

## What we are building

1. **Better adapter tests (part 1).** A capability list, test suites that run against any adapter, and live tiers sized by cost. Ships whichever adapter wins.
2. **A Pydantic AI adapter (part 2)** that competes with the LiteLLM adapter, built to ship quality.
3. **A comparison (part 3)** of the two adapters on the same tests, ending in a scorecard and a decision.
4. **Closing the gaps (part 4, conditional)**, built only if Pydantic AI wins *and* we decide to pull LiteLLM out entirely. Today that means rerank. The implementation plan carries it as a final phase that is not started until then.

## Adapter coverage

- The Pydantic AI adapter covers **chat** (including streaming, tools and structured output) and **embeddings**.
- **Rerank and extraction stay on LiteLLM**, lazy-loaded. Rerank may be rewritten later (part 4).

## Adapter selection and run config versions

- Run configs gain an adapter selection, versioned (working name "v1.1").
- A run config with no adapter set means **LiteLLM**. Every existing run config keeps working exactly as today.
- During the comparison, the Pydantic AI adapter is selectable from code and tests only. It is not shown to users.
- **Only if Pydantic AI wins:** new run configs default to Pydantic AI, and the adapter ships to users. If it does not win, it does not ship.

## Capabilities

Each capability is tested against any adapter. "In" means the adapter-agnostic suite covers it and both adapters are scored on it.

| # | Capability | Decision | Notes |
|---|---|---|---|
| 1 | Embeddings, with optional custom dimensions | In | |
| 2 | File and PDF inputs | In for the extractor path, unchanged: files are sent directly to the model, as today | OpenRouter's PDF plugin: out. File inputs in chat tasks: out. |
| 3 | Reasoning effort | In, levels only | No numeric budgets or ranges. Providers are moving to levels, and budgets are rejected on Claude 4.7+ and Gemini 4. |
| 4 | Reasoning summary vs raw reasoning | Out | Kiln does not tell them apart today, and no layer reports it per response. It would only be a guess from provider and model, which are already stored on each run, so nothing new is stored. |
| 5 | Reasoning round-trip (signatures, redacted or encrypted reasoning, Gemini thought signatures) | In | Investigated separately for the LiteLLM adapter; fixing it inside LiteLLM is known to be large. |
| 6 | Sampling params (temperature, top_p) | In, as tests | Tests send non-default values to each model and check that the call succeeds, or that the adapter did not send a value the model forbids. No new capability layer or UI changes: existing model-list flags stay, and small flag fixes are allowed. How much Kiln-side handling each adapter needs is a scorecard row. |
| 7 | Prompt caching | In | |
| 8 | Unknown or invalid params | In, as tests | Same approach as 6: tests fail if an adapter sends a param the model rejects or silently ignores. No new layer. |
| 9 | Streaming | In | Kiln-owned stream events so `AdapterStream` works with any adapter. |
| 10 | Structured output modes | In | |
| 11 | Tool calling | In | |
| 12 | Logprobs | In | Kiln-owned type, replacing the LiteLLM type in `RunOutput`. |
| 13 | Usage and cost | In, at parity with today | Only OpenRouter reports dollar cost in its API response; every other provider returns token counts only ([cost-reporting.md](./research/model-layer-migration/cost-reporting.md)). Today Kiln stores OpenRouter's reported cost there, and LiteLLM's cache-aware price-map estimate elsewhere (none when the model is unpriced, about 287 of 410 live pairs). The Pydantic AI adapter must match that, using OpenRouter's reported cost and genai-prices elsewhere. Proper cost (capturing cache-write and reasoning tokens, a reported/estimated/unknown marker, broader price coverage) is a scorecard row, not a requirement. |
| 14 | Errors, retries, rate limits | In | Kiln-owned exception types, plus handling for context-window overflow, which is new. |
| 15 | Rerank | Out | Stays on LiteLLM. Part 4 if needed. |
| 16 | `<think>` tag parsing | Keep | Still needed by about 28 live model entries and R1-style fine-tunes. |

## Test strategy

- **Keep all existing tests** and build the new system in parallel. Old tests are retired one by one, never in bulk.
- **Deletion gate:** an old test is deleted only after the new suite is shown to catch the same breaks:
  - **Planned mutants:** re-introduce each fixed bug (41 identified, in [regression-bugs-and-mutants.md](./research/model-layer-migration/test-coverage-inventory/regression-bugs-and-mutants.md)) and confirm the new suite fails.
  - **Generated mutants:** run mutmut over the adapter code against the old and new free suites, and diff the kill sets. A mutant only the old suite kills is a gap to close first. Measured at about 4 minutes for `litellm_adapter.py`.
  - Paid tests are checked with planned mutants only.
- **Provider balance.** OpenRouter is one of about 15 providers and gets no special weight. Each tier samples across providers, with native providers (OpenAI, Anthropic, Gemini/Vertex, Bedrock, and the OpenAI-compatible hosts) covered directly rather than through OpenRouter. OpenRouter-specific behaviour (its reported cost) is tested as one provider's feature, not as the default path.
- **Live tiers:**
  - **Daily:** budget under $5 a run (lower is better if it still catches what matters).
  - **Pre-release:** budget under $30 a run. Also run for core adapter changes.
  - Both run from the CLI only (by a person or an agent skill). Running them in CI is a separate project.
- **Offline tier design** (what free tests assert against, and with what fake or recorded responses) is decided in the architecture step.

## Comparison

- A scorecard per adapter, plus judgement. Measurable rows:
  - pass rate per capability on the deep tests;
  - Kiln-side hacks each adapter needs, including for sampling and unknown params;
  - cost correctness: whether either adapter gets proper cost (cache-aware, broad coverage) beyond today's parity;
  - adapter lines of code;
  - install size and import time.
- Judgement rows that are hard to quantify, scored by hand: maintenance burden ("hacks per month"), code quality ("slop-o-meter"), and how often upstream changes break us.
- The final call is made by a person.

## Clean-ups and fixes included

- Stop collecting the 256 deprecated model × provider pairs in the paid tests.
- Restore a live usage-and-cost paid test (deleted in `ebb3af0fa`).
- Fix small bugs the new tests find as part of this project, in whichever adapter has them, including LiteLLM. Larger fixes inside LiteLLM are discussed case by case.
- **Last implementation phase, before the project's PR:** trim `research/llm_sdk_compare/` to the report, charts, summary data and scripts. Drop the raw dumps (import-time traces, pip freezes, raw API pulls, about 28 MB) and leave a pointer to the commit on `claude/festive-mayer-f94o51` that still holds them. The project needs the raw data until then.

## Out of scope

- Rerank in the Pydantic AI adapter (part 4 only).
- File inputs in chat tasks, and OpenRouter's PDF plugin.
- Numeric reasoning budgets or ranges.
- A summary-vs-raw reasoning flag.
- A new per-model capability layer, and UI changes for sampling params.
- Running live tiers in CI, and provider keys in CI.

## Open Questions

None open. Ready for review.

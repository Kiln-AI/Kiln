---
status: draft
---

# Functional Spec: Overhaul Our Adapter

Draft in progress: decisions from Q&A round 1 are recorded, and open questions are listed at the end. Research behind these decisions: [research summary](./research/model-layer-migration/summary.md).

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
- **New run configs default to Pydantic AI.**
- Open: how and when the default flips relative to the comparison (see Open Questions).

## Capabilities

Each capability is tested against any adapter. "In" means the adapter-agnostic suite covers it and both adapters must pass it to score.

| # | Capability | Decision | Notes |
|---|---|---|---|
| 1 | Embeddings, with optional custom dimensions | In | |
| 2 | File and PDF inputs | In for the extractor path, where Kiln sends files today | OpenRouter's PDF plugin: open question. File inputs in chat tasks: out. |
| 3 | Reasoning effort | In, levels only | No numeric budgets or ranges. Providers are moving to levels, and budgets are rejected on Claude 4.7+ and Gemini 4. |
| 4 | Reasoning summary vs raw reasoning | P2, leaning no | Kiln does not tell them apart today. If the UI needs it, infer it at display time from the provider and model on the run, rather than storing a flag. |
| 5 | Reasoning round-trip (signatures, redacted or encrypted reasoning, Gemini thought signatures) | In | A separate fix for the LiteLLM adapter may exist on another branch; this project may make it moot. Fixing it inside LiteLLM is known to be large. |
| 6 | Sampling params (temperature, top_p) | In | Through a per-model capability description in Kiln's model list. Behaviour when a model forbids a value the user set: open question. |
| 7 | Prompt caching | In | |
| 8 | Unknown or invalid params | In | Kiln's model list is the source of truth. Tests fail if an adapter sends a param the model does not support. |
| 9 | Streaming | In | Kiln-owned stream events so `AdapterStream` works with any adapter. |
| 10 | Structured output modes | In | |
| 11 | Tool calling | In | |
| 12 | Logprobs | In | Kiln-owned type, replacing the LiteLLM type in `RunOutput`. |
| 13 | Usage and cost | In, details to confirm | Must match what Kiln stores today: provider-reported cost where the provider reports it, and the same kind of price-table cost elsewhere. See Open Questions. |
| 14 | Errors, retries, rate limits | In | Kiln-owned exception types, plus handling for context-window overflow, which is new. |
| 15 | Rerank | Out | Stays on LiteLLM. Part 4 if needed. |
| 16 | `<think>` tag parsing | Keep | Still needed by about 28 live model entries and R1-style fine-tunes. |

## Test strategy

- **Keep all existing tests** and build the new system in parallel. Old tests are retired one by one, never in bulk.
- **Deletion gate:** an old test is deleted only after the new suite is shown to catch the same breaks:
  - **Planned mutants:** re-introduce each fixed bug (41 identified, in [regression-bugs-and-mutants.md](./research/model-layer-migration/test-coverage-inventory/regression-bugs-and-mutants.md)) and confirm the new suite fails.
  - **Generated mutants:** run mutmut over the adapter code against the old and new free suites, and diff the kill sets. A mutant only the old suite kills is a gap to close first. Measured at about 4 minutes for `litellm_adapter.py`.
  - Paid tests are checked with planned mutants only.
- **Provider balance.** OpenRouter is one of about 15 providers and gets no special weight. Each tier samples across providers, with native providers (OpenAI, Anthropic, Gemini/Vertex, Bedrock, and the OpenAI-compatible hosts) covered directly rather than through OpenRouter. OpenRouter-specific behaviour (its reported cost, its PDF plugin) is tested as one provider's feature, not as the default path.
- **Live tiers:**
  - **Daily:** budget under $5 a run (lower is better if it still catches what matters).
  - **Pre-release:** budget under $30 a run. Also run for core adapter changes.
  - Both are run from the CLI (by a person or an agent skill). No provider keys in GitHub Actions.
  - When each tier runs: to be decided later.
- **Offline tier design** (what free tests assert against, and with what fake or recorded responses): open, to discuss.

## Comparison

- A scorecard per adapter, plus judgement. Measurable rows:
  - pass rate per capability on the deep tests;
  - Kiln-side hacks each adapter needs;
  - adapter lines of code;
  - install size and import time.
- Judgement rows that are hard to quantify, scored by hand: maintenance burden ("hacks per month"), code quality ("slop-o-meter"), and how often upstream changes break us.
- The final call is made by a person.

## Clean-ups included

- Stop collecting the 256 deprecated model × provider pairs in the paid tests.
- Restore a live usage-and-cost paid test (deleted in `ebb3af0fa`).
- Fix small bugs the new tests find as part of this project. Log larger ones as separate work.

## Out of scope

- Rerank in the Pydantic AI adapter (part 4 only).
- File inputs in chat tasks.
- Numeric reasoning budgets or ranges.
- Provider keys in CI.

## Open Questions

1. **Adapter-neutral fixes and LiteLLM.** Which improvements also go into the LiteLLM adapter if LiteLLM wins? Small fixes, yes. Large ones (such as reasoning signatures inside LiteLLM) need discussion.
2. **Offline test design.** Owning a mock of every provider is a large commitment. Options include asserting only on the outgoing request (via an HTTP hook), recorded real responses, or cassettes. If we do something other platforms don't, we need to say why.
3. **Default flip.** New run configs default to Pydantic AI. Does that default apply from the start (during the comparison), or only once Pydantic AI wins?
4. **Sampling params a model forbids.** What happens when the user set temperature or top_p on a model that does not accept it?
5. **Cost source.** Confirm cost behaviour for the Pydantic AI adapter (see capability 13).
6. **OpenRouter PDF plugin.** In or out for the extractor tests.
7. **When the live tiers run.**

---
status: complete
---

# Overhaul Our Adapter

Improve how we test Kiln's model-calling adapter, then build a Pydantic AI adapter that competes with LiteLLM, and find out which is better.

The goal: build it at ship quality, then run a series of live evaluations across all features to determine if it's good, bad or better, and the details.

## Why we are considering this change

The research on branch `claude/festive-mayer-f94o51` (`research/llm_sdk_compare/REPORT.md`) recommends moving off LiteLLM to Pydantic AI (`pydantic-ai-slim` + `pydantic_ai.direct`), but only after a native-provider spike passes. In short:

- **LiteLLM supply-chain and governance risk.** Two malicious releases in seven months (1.82.7/1.82.8 in March 2026, 1.107.0 in October 2026). The second came out of LiteLLM's own Trusted Publishing pipeline. Most 2026 releases are not attested.
- **LiteLLM weight and platform risk for the desktop app.** The proxy ships inside the SDK: 60 packages, 271 MB, 3.8 s warm import. A compiled Rust extension since July 2026, and a verified Windows wheel bug in Kiln's pinned version (CRLF tokenizer files).
- **LiteLLM code quality.** Vibe-coded feel: a 1,225-line `completion()` with complexity 214, 1,476 provider-name string comparisons, and slow issue closing (16% within 7 days).
- **Pydantic AI's strengths.** A typed message model in which reasoning signatures round-trip for Anthropic (including redacted thinking), Gemini and Bedrock. A 100% coverage gate, pyright strict, every 2026 release attested, a light install (17 packages, 27 MB, 0.6 s import), and fast-rising adoption.
- **What could make it wrong.** Native-provider translation was not tested live in the research (OpenRouter only). Pydantic AI has no rerank and fewer providers. There is migration cost, because LiteLLM types are Kiln's internal model. And LiteLLM's supply-chain risk is partly mitigable by pinning and a cooldown.

This project should settle that question with evidence from Kiln's own tests on native providers.

## Research phase (after this overview, before the functional spec)

- **Gaps:** does Pydantic AI miss anything we need? We support about 12 providers.
- **Mining the codebase:** read all the code where we import LiteLLM.
  - Where do we have hacks (`if openai...`, etc.)? Any provider-specific logic.
  - Track anything in LiteLLM we rely on.
  - Anything we are doing manually, we should consider removing (`<thinking>` tags, etc.).
  - Look at `AdapterStream` too, as it depends specifically on LiteLLM.

## Scope

### 1. Improve our testing first

- Lock in, during planning, the list of capabilities our tests must cover. Things like prompt caching, reasoning, reasoning summaries for providers that summarize, etc. That list is the key thing to get right.
- Test suites of various sizes, balancing cost and coverage:
  - "daily": checks the most important models daily.
  - "pre-release": goes deeper, and is also run for core adapter changes.
  - Today we never run the full paid suite because it's too expensive.
- Tests can run against any adapter (LiteLLM, Pydantic AI, and future ones).

#### Capabilities to consider (decide in or out of scope during planning)

From Leonard:

- Embeddings, with optional custom dimensions.
- Files: OpenRouter adds its own preprocessing for PDFs to extract text.
- Reasoning effort: some models map reasoning effort in different ways, with different levels and different defaults.
- Sampling params: some APIs prevent passing both temperature and top_p; some only for some models.
- Prompt caching management.
- Invalid args: some APIs reject invalid args (that we pass unknowingly), others ignore them silently. LiteLLM drops the params it knows don't exist for a model, but sometimes LiteLLM is wrong.

From me:

- Reasoning levels: support passing a range of values?
- Reasoning summaries: some providers hide reasoning (anti-distillation) and return summaries instead. We want to get these back and show them inline, but know they are not real reasoning content. Does the API let us do that?
- Streaming: there are some odd places where we stream even when not needed, to get results the way we want. I can't recall exactly what this was; maybe the Responses API?
- Vintage `<thinking>` tag parsing that Kiln does: maybe we can just remove this. It's API-level now.

#### Test strategy

Test strategy is important. Keep all existing tests and build the new system in parallel. Changing all our hard-earned tests and the test method at the same time could re-introduce 20 bugs we've already fixed. The goal is to deprecate the old tests by the end, but not to lose their coverage.

Prove that each new test catches the same breaks before we delete the old test it replaces:

1. Break the code on purpose.
2. Confirm that both the old test and the new test fail.
3. Delete the old test and restore the code.
4. Repeat for the next break.

This is mutation testing, done by hand, and partly automatable:

- **Planned mutants (manual):** re-introduce each of the ~20 fixed bugs by reverting its fix commit. These are the breaks that matter most and that a generic tool will not invent.
- **Generated mutants (automated):** run a mutation tool such as `mutmut` or `cosmic-ray` over the adapter code, against each suite. The new suite must kill every mutant the old suite kills. A mutant only the old suite kills names a gap to close before that old test goes.
- **Cost:** mutation runs re-run the suite once per mutant, so they run against the free tests (mocked or recorded responses), not paid ones. Paid tests are checked only with the planned mutants.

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

## Possible outcomes

Either outcome ships:

- **Pydantic AI wins:** new run configs (v1.1) use the Pydantic AI adapter, and LiteLLM becomes an optional, lazy-loaded dependency.
- **LiteLLM wins:** we keep LiteLLM and ship only the testing improvements from part 1, which are worth having either way. The Pydantic AI adapter is not shipped.

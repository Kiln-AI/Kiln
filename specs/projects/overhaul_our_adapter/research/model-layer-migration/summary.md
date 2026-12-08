# Research: Model-layer migration (LiteLLM → Pydantic AI)

## Bottom Line

Pydantic AI (pydantic-ai-slim v2.79.0, through `pydantic_ai.direct`) can take over Kiln's chat-completion path for every provider Kiln supports. It also handles several things Kiln currently works around in LiteLLM: stream accumulation, Responses-API reasoning summaries, typed errors including context overflow, cache-write tokens, and reasoning signatures. It does not take over everything:

- **Rerank** has no Pydantic AI support. Kiln uses it on Together, Vertex and Bedrock.
- **Cost** is not filled by `direct`, and genai-prices has no data for four of Kiln's providers.
- **Unknown or rejected parameters.** Neither library gets these right, because providers split between rejecting them with a 400 and ignoring them silently.

The newest models (Claude 4.7+ and 5.x, OpenAI reasoning models, Gemini 3.6+ and 4) reject or ignore sampling and reasoning parameters that Kiln sends today. Kiln already ships many of them. So the migration needs a per-model capability description that Kiln owns. It cannot lean on `drop_params` or on library profiles alone.

The harder work is inside Kiln:
- LiteLLM types leak into the public API (logprobs, stream chunks, embedding usage).
- Errors are classified by LiteLLM exception classes.
- `AdapterStream` is LiteLLM-only.
- Saved traces drop reasoning signatures.
- About 280 free tests assert LiteLLM's input dict or chunk types.

The test design follows a common pattern across mature LLM libraries:
1. An adapter-agnostic suite that asserts the wire request against a local fake provider on every PR.
2. A daily live run on the cheapest model per provider.
3. A capability-sampled live gate before release.
4. A mutation-testing diff to prove the new suite catches what the old one did before old tests are deleted.

## Key Findings

- **LiteLLM is the call layer, a type layer and an error layer.** It handles chat, streaming, embeddings, rerank and extraction for about 16 providers. `RunOutput.output_logprobs`, the stream items and `EmbeddingResult.usage` are LiteLLM types, and retry and abort logic keys on its exceptions. Persisted traces are mostly LiteLLM-free. ([litellm-coupling](./litellm-coupling/summary.md))
- **Of 66 provider-specific branches, about 35 encode real provider behaviour** that any adapter must reproduce. About 20 exist only because of LiteLLM bugs or gaps and can be removed after a live re-test; examples are Gemini `xhigh`, OpenAI-direct `max`, and 9 embedding entries with dimensions disabled. The rest are Kiln policy. ([litellm-coupling](./litellm-coupling/summary.md))
- **The "stream only to get the shape" case is OpenAI reasoning summaries**, which works around LiteLLM keeping only the last reasoning item. Pydantic AI treats `openai:` as the Responses API, returns summaries and raw reasoning separately, and accumulates streams into the same `ModelResponse` type as non-streamed calls. ([litellm-coupling](./litellm-coupling/summary.md), [pydantic-ai-fit](./pydantic-ai-fit/summary.md))
- **Sampling parameters are now a correctness problem, not a tuning one:**
  - Anthropic returns a 400 for any temperature or top_p on API version 2026-10-21, and for non-default values on Claude 4.7+ and 5.x.
  - OpenAI reasoning models accept them only with effort `none`.
  - Gemini 3.6+ and 4 ignore them, and Google says these will become 400s.
  - Pydantic AI filters these per model for OpenAI-family and Claude (Anthropic, Bedrock) models, but not on OpenRouter's Claude routes.

  ([provider-behavior](./provider-behavior/summary.md), [pydantic-ai-fit](./pydantic-ai-fit/summary.md))
- **Unknown parameters:**
  - Providers: OpenAI, Anthropic, Bedrock and Groq reject them. OpenRouter, Together and Gemini (for sampling) ignore them.
  - LiteLLM: `drop_params` decides from a cost map fetched from GitHub at import, with four manual whitelist entries where the map is wrong.
  - Pydantic AI: unknown keys are dropped silently, and `extra_body` goes out unchecked.

  ([provider-behavior](./provider-behavior/summary.md), [litellm-coupling](./litellm-coupling/summary.md), [pydantic-ai-fit](./pydantic-ai-fit/summary.md))
- **Reasoning round-trip is broken across saved traces today.** Signatures survive only inside one run, because live LiteLLM objects are replayed. A run continued from `prior_trace` loses them. Providers require exact replay: Anthropic returns a 400 for a modified block, and Gemini 3+ returns a 400 when a thought signature is missing. Pydantic AI carries `ThinkingPart.signature` for all four major providers. Only OpenAI Responses round-trip has a test. ([litellm-coupling](./litellm-coupling/summary.md), [provider-behavior](./provider-behavior/summary.md), [pydantic-ai-fit](./pydantic-ai-fit/summary.md), [test-coverage-inventory](./test-coverage-inventory/summary.md))
- **Summary or raw reasoning: no layer gives a per-response flag.**
  - Kiln puts both into one `reasoning_content` string.
  - Pydantic AI marks the difference only on OpenAI Responses and OpenRouter.
  - Providers say closed models return summaries (Anthropic: "never the raw chain of thought"), while open-weight hosts return raw reasoning.
  - Claude 4.7+ defaults to returning no reasoning at all on Anthropic, but returns a summary through OpenRouter.
- **The paid matrix is large, unbudgeted and never run in CI.** It has 14,255 cases over 759 model × provider pairs, 256 of them deprecated but still collected. A live cloud run is estimated at $150–$400 and 6–7 hours. The paid fan-outs go through `adapter_for_task` and assert on the saved `TaskRun`, so they port unchanged. ([test-coverage-inventory](./test-coverage-inventory/summary.md))
- **The free tier is the migration risk.** About 280 cases are bound to LiteLLM dicts or chunks, and only about 95 assert the wire request. Of 41 re-introduced bug fixes, 34 fail a free test, but 16 of those fail only through LiteLLM-dict asserts, which will be deleted with the adapter. Six fixes have no free guard. ([test-coverage-inventory](./test-coverage-inventory/summary.md))
- **Prior art for the test design.** Pydantic AI (about 2,700 cassettes plus an httpx request-capture hook, because replay ignores request bodies), LiteLLM (a scripted upstream and a 24-hour VCR), LangChain (one inherited suite with capability opt-ins, run live nightly and before release) and any-llm (one test body parametrized over providers) all split offline wire tests from scheduled live runs. Each retries only on transport errors. None enforces a dollar budget. ([live-test-strategy](./live-test-strategy/summary.md))
- **Mutation testing is practical on Kiln's code.** mutmut 3.10 ran 1,265 mutants of `litellm_adapter.py` in 250 s on 4 cores, killing 80.3 %. Diffing kill sets between two suites was tested and works. ([live-test-strategy](./live-test-strategy/summary.md))
- **Pydantic AI's stability policy promises no breaking changes in minor releases, but behaviour changes still land in them.** It ships about 3.5 minor releases a week; v2.60 and v2.62 changed behaviour. New message parts and stream events count as non-breaking, so Kiln's code needs a default branch for them. ([pydantic-ai-fit](./pydantic-ai-fit/summary.md))

## Implications

- **A Kiln-owned model capability layer is the core of the spec.** For each model it needs: reasoning parameter and levels, how to turn reasoning off, whether sampling is allowed, cache rules, logprobs, file types, embedding dimensions, and round-trip state. The model list already holds part of this (`available_thinking_levels`, `temp_top_p_exclusive`). LiteLLM's cost map and Pydantic AI's profiles are inputs to it, not the source of truth.
- **The datamodel needs these additions:**
  - reasoning signatures or encrypted content in the saved trace;
  - a summary-or-raw flag, which can probably be derived from the provider and model, since no layer gives it per response;
  - reasoning-token and cache-write fields in `MessageUsage`;
  - Kiln-owned logprob, stream-event and exception types to replace the LiteLLM ones.

  The Kiln exception taxonomy also enables lazy loading. Today LiteLLM loads on every start, at about 2 s plus a blocking cost-map fetch.
- **Adapter choice must move to the run config to test both adapters side by side.** Today it is per model-list entry. litellm-coupling locates the switch: a new field on `KilnAgentRunConfigProperties`, dispatched at `adapter_registry.py:307`. Outputs already store `adapter_name`, so runs from the two adapters can be compared.
- **LiteLLM, or a replacement written by Kiln, is still needed for:**
  - rerank;
  - cost on providers genai-prices does not price (ollama, siliconflow, featherless, docker);
  - computing cost from `direct` calls.

  Cost coverage is thin under both libraries: LiteLLM's map prices only 123 of 410 live pairs.
- **Before old tests are deleted:**
  - Rewrite the 16 fixes guarded only by LiteLLM-dict asserts as wire-level tests.
  - Add guards for the six unguarded fixes.
  - Use the planned bug mutants plus a mutmut kill-set diff as the deletion gate.
- **A daily live tier is needed** to catch both provider drift and Pydantic AI behaviour changes in minor releases. Pin the Pydantic AI version and bump it deliberately.
- **Some items have nothing to port today.** There is no OpenRouter PDF plugin and no file input in task runs, because files are sent only by the extractor. Whether to add these is a product choice. OpenRouter's OCR fallback costs $2 per 1,000 pages, even with your own provider key.

## Conflicts and Uncertainty

- **OpenRouter Claude sampling.** Pydantic AI does not filter it; that finding comes from grep. OpenRouter's docs say upstreams ignore unknown parameters, but not whether parameters a model rejects are stripped. Kiln has 14 Claude entries with temperature and top_p exclusive. Leans toward a risk; unverified.
- **Pydantic AI's Claude no-sampling list** (Fable 5, Mythos 5, Opus 4.7/4.8/5, Sonnet 5, Haiku 5.5) does not obviously cover the new Anthropic API version's rule that rejects sampling on every model. The research did not show which API version Pydantic AI sends, or whether Kiln's Opus 5.5 and Sonnet 5.5 match the flags by prefix.
- **Sources disagree on provider facts:**
  - Opus 4.7 cache minimum: Anthropic says 2,048, AWS says 4,096.
  - Automatic Claude caching on Bedrock: Anthropic says it returns a 400, AWS says it works through `additionalModelRequestFields`.
  - OpenRouter's Gemini cache minimums and its list of Groq cache models look stale against Google's and Groq's own docs.
- **Weak sources.** OpenAI, Anthropic and Groq strictness on unknown parameters comes from user and issue reports, not written policy.
- **Version dependence.** All provider facts are as of 2026-12-07 and change quickly, for example Google's planned 400s for sampling parameters. Pydantic AI findings are pinned to v2.79.0 and LiteLLM findings to 1.105.7.
- **Unverified items from the subtopics:**
  - Whether Kiln's Gemini `reasoning.enabled` does anything on native routes. litellm-coupling did not verify it, and its mutant survives the free suite.
  - Whether hosted `r1_thinking` entries still return raw `<think>` text.
  - How Kiln's `R1ThinkingParser` would interact with Pydantic AI's built-in `thinking_tags` splitting, which supports one tag pair per profile.

## Gaps

- **No live calls anywhere.** Pydantic AI findings come from source reading only. Paid-test cost and runtime are estimates. The ~20 "remove after re-test" hacks are unconfirmed. Closing this needs a small live run per provider, which is also the first job of the daily tier.
- **Unknown-parameter behaviour is undocumented** for Fireworks, Cerebras, Hugging Face, SiliconFlow, Featherless, Cloudflare, Docker Model Runner and generic OpenAI-compatible hosts; Azure documents only the error string. These are mostly the providers on Pydantic AI's generic route. Closing it needs a live probe that sends a bogus field to each.
- **Model currency.** provider-behavior flagged that its docs cite models newer than Kiln's list. A grep of `ml_model_list.py` during this summary found that Kiln already lists GPT-5.6/6.x, Claude 5.x and Fable, and Gemini 3.6 and 4; it did not find Mythos. The gap is therefore smaller than reported, and the hard-400 findings already apply to shipped models.
- **Wire capture for both adapters.** No subtopic checked whether LiteLLM accepts an injected HTTP client for every provider. Pydantic AI accepts a custom `httpx2` transport. A local fake-provider server avoids the question.
- **Unverified provider details:**
  - Gemini logprobs per model;
  - Gemini and Fireworks cache usage fields;
  - Bedrock Cohere embedding dimensions and Converse logprobs;
  - Nova reasoning config;
  - whether OpenRouter's Claude effort-to-budget formula applies to Claude 4.7+.
- **Other open items:**
  - LiteLLM's own default retries and timeouts, which apply because Kiln sets none;
  - Cloudflare AI Gateway through Pydantic AI;
  - Pydantic AI's possible reranker (PR #5303);
  - the 2 mutmut timeouts;
  - fixes whose commit messages lack fix or bug wording, which may be missing from the bug list.

## Subtopics

- [LiteLLM coupling](./litellm-coupling/summary.md): every LiteLLM touchpoint, the 66 provider hacks classed as keep, port or remove, adapter selection and startup cost. Headline: types and errors leak beyond the call layer, and run configs have no adapter field.
- [Test coverage inventory](./test-coverage-inventory/summary.md): free and paid tests, how they bind to LiteLLM, the paid matrix and its estimated cost, and 41 fixed bugs as mutants. Headline: paid tests port unchanged, but about 280 free tests and 16 regression guards are LiteLLM-bound.
- [Pydantic AI fit](./pydantic-ai-fit/summary.md): provider coverage and all 16 capabilities in v2.79.0, extension points, stability and dependencies. Headline: covers chat on every Kiln provider; no rerank, no cost in `direct`, no summary flag.
- [Provider behavior](./provider-behavior/summary.md): provider × capability ground truth from official docs. Headline: new models return a 400 for or ignore sampling and reasoning parameters, and reasoning state must be sent back exactly.
- [Live test strategy](./live-test-strategy/summary.md): prior art for tiered, adapter-agnostic live suites and for mutation testing. Headline: offline wire tests on every PR, a daily cheap live run, a sampled pre-release gate, and a mutmut kill-set diff, measured working on Kiln.

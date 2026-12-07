# Research Plan: Model-layer migration (LiteLLM → Pydantic AI)

## Goal

Feeds the functional spec of the `add_pydantic_ai_backend` project. It answers four questions. What does Kiln actually depend on in LiteLLM, including its hacks and manual workarounds? What behaviour do our existing tests lock in? Can Pydantic AI cover all of it for the providers we support? What do the providers themselves do? The capability list for the new test suites, and the test-tier design, are decided from this.

## Run

- Model: inherit the current model (Opus 5.5) for subtopic and summary agents.
- Two subtopics (1, 2) read only this codebase and need no web tools. Three (3, 4, 5) use web search and fetch.

## Subtopics

- [ ] litellm-coupling: every place Kiln touches LiteLLM, its provider-specific hacks and manual workarounds, and how the adapter is chosen.
- [ ] test-coverage-inventory: what our current tests cover, which fixed bugs they guard, how paid tests are selected and what they cost.
- [ ] pydantic-ai-fit: Pydantic AI's coverage of Kiln's providers and of each capability on the list.
- [ ] provider-behavior: ground truth from provider docs for each capability on the list.
- [ ] live-test-strategy: prior art for tiered, adapter-agnostic live LLM test suites.

## Capability list (shared by subtopics 3 and 4; subtopics 1 and 2 map to it)

1. Embeddings, with optional custom dimensions.
2. File and PDF inputs, including OpenRouter's PDF text-extraction preprocessing.
3. Reasoning effort: how models map levels, which levels exist, what the defaults are, and whether a range can be passed.
4. Reasoning content: raw versus summarized reasoning (anti-distillation). Can a summary be told apart from real reasoning and shown inline?
5. Reasoning round-trip: signatures, redacted or encrypted reasoning, Gemini thought signatures.
6. Sampling params: temperature and top_p exclusivity, per provider and per model.
7. Prompt caching: implicit and explicit, cache_control, TTL, and how to verify a hit from usage.
8. Unknown or invalid params: rejected or silently ignored. LiteLLM's `drop_params` and where it is wrong.
9. Streaming, including any place we stream only to get results in the shape we want (Responses API?), and stream accumulation.
10. Structured output modes: JSON schema, tool-forced, JSON mode.
11. Tool calling: parallel calls, streamed argument deltas, tool_choice.
12. Logprobs.
13. Usage and cost: tokens, reasoning tokens, cached tokens, cost.
14. Errors, retries and rate limits: typed exceptions, context-window overflow.
15. Rerank.
16. Legacy `<thinking>` tag parsing: still needed anywhere?

## Focus Details

### litellm-coupling

Codebase only, no web. Read every non-test file in `libs/core`, `libs/server` and `app/desktop` that imports or references LiteLLM (about 43 files). Start with `libs/core/kiln_ai/adapters/model_adapters/` (`litellm_adapter.py`, `litellm_config.py`, `base_adapter.py`, `adapter_stream.py`, `stream_events.py`), then the provider and model config (`ml_model_list.py`, provider tools), embeddings, rerank, fine-tune, eval and server code. Produce an inventory with file:line for each of the following:

- (a) LiteLLM types used as Kiln's internal model, and where they leak (datamodel, API responses, UI).
- (b) LiteLLM functions and features relied on: `acompletion`, `stream_chunk_builder`, `completion_cost` and the cost map, `drop_params`, `supports_*` and `get_model_info`, exceptions, `CustomLogger` and callbacks, `aembedding`, `arerank`, files, and anything else.
- (c) Every provider- or model-specific branch or hack (`if provider == ...`, model-name sniffing, extra_body tweaks), with the reason for each where it can be found in comments or git log (`git log -S` / `git blame` on the line).
- (d) Manual workarounds Kiln does itself: `<thinking>` parsing, streaming used only to get the result shape, Responses API handling, reasoning extraction, retries.
- (e) How AdapterStream and stream_events depend on LiteLLM chunk types.
- (f) How an adapter is chosen today for a run config, whether run configs carry any version or adapter field, and where a "v1.1 run config" switch would have to go.
- (g) LiteLLM imports at module load in desktop and server startup paths, which bear on lazy loading and on making it an optional extra.

Classify each item: keep (adapter-neutral), port (each adapter must provide it), or remove (obsolete). Map items to the capability list numbers. Not in scope: test files, which belong to test-coverage-inventory.

### test-coverage-inventory

Codebase only, no web. Inventory all tests that exercise model calls, unit and paid: everything in `libs/core/kiln_ai/adapters/model_adapters/test_*.py` (including `test_openai_responses_wire.py`, `test_prompt_caching.py`, `test_thinking_level_paid.py`, `test_structured_output.py`, `test_paid_utils.py`), adapter-related tests elsewhere (embeddings, rerank, extraction, evals), and any pytest fixtures or markers for paid tests.

For each, record what behaviour it locks in, whether it is LiteLLM-specific (mocks LiteLLM internals or chunk types) or could run against any adapter, and how it parametrizes over models and providers from `ml_model_list.py`. Mine `git log` for fix commits touching the adapters and their tests over the last 18 months, and list the bugs guarded by regression tests (this is "the 20 bugs we've fixed"). Note any fixed bugs that have no test. For each guarded bug, record the fix commit and whether reverting just the production part of it is a clean, self-contained break: these become the planned mutants used to prove that new tests catch what old tests catch before an old test is deleted.

Describe how paid tests are marked, selected and run today, how many model × provider combinations the full paid matrix has, and estimate its cost and runtime where possible (look for docs, comments, CI config, and the `kiln-prerelease-check` and `kiln-model-sweep` skills under `.agents/skills/`). Map coverage to the capability list and name the gaps. Not in scope: non-test production code, which belongs to litellm-coupling.

### pydantic-ai-fit

Pydantic AI at its latest release (pydantic-ai-slim, `pydantic_ai.direct`, model and provider classes). Use the docs (ai.pydantic.dev) and the source on GitHub (pydantic/pydantic-ai; cloning it is fine).

For each provider in Kiln's `ModelProviderName` enum (`libs/core/kiln_ai/datamodel/datamodel_enums.py` or wherever it lives): is there native support, an OpenAI-compatible route, or nothing? For each capability on the list: how does Pydantic AI expose it (settings fields, `extra_body`, model-specific settings, profiles), does it work for each major provider, and what is missing? Specifically check the following, citing file:line in the Pydantic AI source:

- embeddings and dimensions;
- file and PDF input types;
- reasoning effort mapping per provider;
- whether a thinking summary is distinguishable from raw thinking;
- whether temperature and top_p are filtered per model through profiles;
- prompt caching settings;
- how unknown settings are handled;
- streaming APIs and accumulation;
- structured output modes in `direct`;
- logprobs;
- usage and cost (genai-prices);
- exception types;
- rerank.

Also cover: extension points for adding or patching a provider without forking; the `direct` API's stability and versioning policy (v1 → v2 history, deprecation policy); and the minimum dependency set for Kiln's providers. Not in scope: what the provider APIs themselves do (provider-behavior), and Kiln's code.

### provider-behavior

Ground truth from official provider docs (API references, model pages, changelogs from 2025–2026) for the providers Kiln supports. Prioritise:

- OpenAI (Chat Completions and Responses)
- Anthropic
- Google Gemini API and Vertex AI
- AWS Bedrock (Converse)
- OpenRouter
- Fireworks, Together, Groq, Cerebras
- the remaining OpenAI-compatible hosts Kiln lists, briefly

For each provider and each capability on the list, record:

- **Reasoning:** effort or budget parameters, valid levels and defaults per model family, and whether a range or numeric budget is allowed. Whether reasoning comes back raw, summarized or hidden, and how a summary is labelled (for example OpenAI `reasoning.summary`, Anthropic summarized thinking on newer Claude models, Gemini thought summaries). What must be sent back across turns.
- **Sampling:** temperature and top_p rules, including mutual exclusivity and models that forbid them.
- **Prompt caching:** mechanics, minimum sizes, TTLs, and the usage fields that show hits.
- **Unknown parameters:** does the API reject them (400) or ignore them silently?
- **Inputs and outputs:** PDF and file inputs (OpenRouter's PDF plugin engines and pricing), logprobs availability, and embedding dimension parameters.

Produce a provider × capability matrix with links. Not in scope: library behaviour (Pydantic AI, LiteLLM).

### live-test-strategy

Prior art for live LLM integration test suites, to design Kiln's "daily" and "pre-release" tiers and adapter-agnostic tests. Study how these structure provider tests:

- Pydantic AI: VCR cassettes, the `--record` workflow, how many cassettes, how it handles drift.
- LiteLLM's tests.
- LangChain's standard tests: `langchain-tests` `ChatModelIntegrationTests`, run against any provider.
- The Vercel AI SDK, any-llm, and well-known evaluation harnesses where relevant.

Cover: record/replay versus live; nightly, per-PR and pre-release tiers; cost budgeting and model sampling; flaky-test handling and retries; asserting on the wire request versus the response; and making one test body run against several backends; and mutation testing to prove a replacement suite catches what the old suite caught (`mutmut`, `cosmic-ray` or similar: whether they work with pytest-xdist and async code, runtime on a module the size of `litellm_adapter.py`, scoping to changed files, and how to compare the kill sets of two suites). Recommend patterns, with links. Not in scope: Kiln's current tests (test-coverage-inventory) and provider API facts (provider-behavior).

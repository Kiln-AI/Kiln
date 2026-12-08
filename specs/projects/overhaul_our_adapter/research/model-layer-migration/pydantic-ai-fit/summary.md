# Pydantic AI fit (pydantic-ai-slim v2.79.0)

## Bottom Line

Pydantic AI can serve as Kiln's model layer for chat completions on every provider in `ModelProviderName`.
- 15 of Kiln's 21 providers have a native provider class.
- SiliconFlow, Docker Model Runner and Featherless have only the generic `OpenAICompatibleProvider` route.
- The other three are Kiln meta-providers that resolve to one of the above.

What it covers well:
- a unified `thinking` effort setting, mapped per model through profiles
- per-model filtering of sampling params for OpenAI reasoning models and Claude
- a unified `cache` setting, with cache-read and cache-write token counts normalised across providers
- typed errors, including context-window overflow
- built-in stream accumulation through `StreamedResponse.get()`
- embeddings with `dimensions`

Gaps:
- no rerank
- no flag saying a thinking part is a summary; it can only be told apart on OpenAI Responses and OpenRouter
- OpenRouter's PDF plugin has no typed setting and has to go through `extra_body`
- logprobs are provider-specific and dropped while the model is reasoning
- `direct` does not fill `usage.cost`
- unknown settings are dropped silently; there is no `drop_params`-style rejection
- OpenRouter's Claude routes skip the Claude sampling filter

The `direct` function signatures have not changed since v1.0.0. The library ships about 3.5 minor releases a week, and behaviour and message-shape changes do land in minors.

## Key Findings

- **Provider coverage.**
  - Native: openai, groq, amazon_bedrock, ollama, openrouter, fireworks_ai, anthropic, gemini_api, azure_openai, huggingface, vertex (`google-cloud:`), together_ai, cerebras, cloudflare (Workers AI), typesafe (as a decision model).
  - OpenAI-compatible only: siliconflow_cn, docker_model_runner, featherless_ai.
  - Meta: kiln_fine_tune, kiln_custom_registry, openai_compatible.
  - The bare `openai:` prefix now means the Responses API.
  - Fireworks fine-tunes (`accounts/<user>/...`) and OpenAI `ft:` reasoning models fall back to generic profiles.
  - See [provider-coverage.md](./provider-coverage.md), `providers/__init__.py:290` and `models/__init__.py:4062`.
- **Embeddings and dimensions.**
  - `Embedder` with `EmbeddingSettings.dimensions` (`embeddings/settings.py:17`).
  - Mapped for OpenAI and every OpenAI-compatible host, Google, Bedrock (Titan v2, Cohere v4, Nova), Cohere, VoyageAI and sentence-transformers.
  - Ignored silently on Titan v1 and Cohere v3.
  - See [capabilities.md §1](./capabilities.md#1-embeddings-with-optional-custom-dimensions).
- **File and PDF input.**
  - Input types: `DocumentUrl`, `BinaryContent` and `UploadedFile`, with a documented matrix of which model takes what.
  - Azure Chat Completions cannot take PDFs.
  - OpenRouter's `file-parser` engine is only reachable through `extra_body={'plugins': [...]}`.
  - See [capabilities.md §2](./capabilities.md#2-file-and-pdf-inputs-including-openrouters-pdf-preprocessing).
- **Reasoning effort.**
  - Unified `thinking: bool | 'minimal'…'max'` (`settings.py:647`), which snaps to the nearest level each model accepts.
  - The per-model tables include OpenAI's `_REASONING_SUPPORT_BY_PREFIX` (`profiles/openai.py:156`, live-verified dates in comments), Anthropic adaptive or budget thinking, Gemini levels or budgets, and per-vendor Bedrock mappings.
  - The unified field takes no numeric range; token budgets go through provider-specific settings.
  - See [capabilities.md §3](./capabilities.md#3-reasoning-effort).
- **Summary vs raw thinking.**
  - `ThinkingPart` has no summary flag (`messages.py:4248`).
  - OpenAI Responses puts summaries in `content` and raw chain-of-thought in `provider_details['raw_content']` (`models/openai/_reasoning.py:154-189`).
  - OpenRouter keeps `reasoning.summary` vs `reasoning.text` in `provider_details['type']` (`models/_reasoning_details.py:55-78`).
  - On other providers the distinction is implicit.
  - `thinking_summary: bool` controls whether readable thinking is requested (`settings.py:693`).
  - See [capabilities.md §4](./capabilities.md#4-reasoning-content-raw-vs-summarized).
- **Temperature and top_p filtered per model.**
  - Filtered for OpenAI-family models while reasoning (`models/openai/_reasoning.py:90-122`), with a `UserWarning`.
  - Filtered silently for Claude on Anthropic and Bedrock (`models/_anthropic_sampling.py`; flags at `profiles/anthropic.py:508-522`).
  - Not filtered on OpenRouter's Claude routes (inferred from grep).
  - See [capabilities.md §6](./capabilities.md#6-sampling-params-temperature-and-top_p-exclusivity).
- **Prompt caching.**
  - Unified `cache` (`settings.py:747`) maps to breakpoints on Anthropic, Bedrock (Claude and Nova), OpenRouter (Anthropic and Gemini) and OpenAI GPT-5.6+.
  - Gemini caches implicitly, or explicitly via `google_cached_content`.
  - Hits show as `cache_read_tokens` / `cache_write_tokens`, and `input_tokens` includes them.
  - See [capabilities.md §7](./capabilities.md#7-prompt-caching).
- **Unknown settings.**
  - Ignored silently.
  - Only `timeout`, `max_retries`, `stop_sequences`, `parallel_tool_calls=False`, `extra_headers` and `extra_body` emit `UnsupportedSettingWarning`, which can be turned into an error (`settings.py:153-161`, `_unsupported_settings.py:20-27`).
  - `extra_body` goes out unchecked.
  - See [capabilities.md §8](./capabilities.md#8-unknown-or-invalid-params).
- **Streaming.**
  - `direct.model_request_stream()` yields typed part events.
  - `StreamedResponse.get()` accumulates them into the same `ModelResponse` type as the non-streamed call (`models/__init__.py:3568`).
  - The `openai_responses_requires_streaming` profile flag hides endpoints that only stream.
  - See [capabilities.md §9](./capabilities.md#9-streaming-and-stream-accumulation).
- **Structured output in `direct`.**
  - `ModelRequestParameters.output_mode` is `native` (JSON schema), `prompted` (instructions plus JSON mode where supported), `tool` or `auto` (`output.py:63`).
  - An unsupported native mode raises `ModelFeatureUnsupportedError` (`models/__init__.py:2068`).
  - `direct` does not parse or validate the output.
  - See [capabilities.md §10](./capabilities.md#10-structured-output-modes-in-direct).
- **Logprobs.**
  - Provider-specific settings only: `openai_logprobs`, `google_logprobs`, `huggingface_logprobs`, `xai_logprobs`. Results go in `provider_details['logprobs']`.
  - None for Anthropic, Bedrock or Groq.
  - OpenAI's logprobs are dropped while reasoning.
  - See [capabilities.md §12](./capabilities.md#12-logprobs).
- **Usage and cost.**
  - `RequestUsage` has input, output, cache read and write, reasoning tokens, `details` and `cost` (`usage.py:122-202`).
  - Cost comes from genai-prices (`_genai_prices.py:177`), but only the Agent graph fills it.
  - With `direct`, `usage.cost` is `None` except on OpenRouter and the Pydantic AI Gateway, which report cost themselves.
  - Otherwise call `ModelResponse.cost()`, which raises `LookupError` when the model is unpriced.
  - genai-prices has no data for ollama, siliconflow, featherless or docker.
  - See [capabilities.md §13](./capabilities.md#13-usage-and-cost).
- **Exceptions.**
  - `ModelAPIError` has subclasses for rate limit, quota, overloaded, server, timeout, context window, authentication, not found, schema too complex and feature unsupported.
  - They carry `status_code`, `headers`, `retry_after` and `in_stream` (`exceptions.py:664-1370`).
  - See [capabilities.md §14](./capabilities.md#14-errors-retries-and-rate-limits).
- **Rerank.** Not supported: "Pydantic AI does not ship a reranker provider class, so you bring your own" (`docs/embeddings.md`).
- **Extension without forking**, in order of effort:
  1. `extra_body` / `extra_headers`
  2. `profile=`, as a partial dict or a callable
  3. `OpenAICompatibleProvider(profile=fn)`
  4. a custom `httpx2` transport
  5. the `validate_completion` / `validate_chunks` subclass hooks
  6. `WrapperModel`
  7. custom `Model`, `StreamedResponse` or `EmbeddingModel` subclasses
- **Stability.**
  - Policy: no intentional breaking changes in minors. Deprecated items are removed only at the next major, which comes no sooner than 3 months after V2.0 (2026-06-23).
  - V1 gets security fixes for at least 6 months.
  - There have been 88 V2 releases in about 5.5 months.
  - Minors have still carried behaviour-change "Breaking Changes" entries (v2.60, v2.62).
  - New message parts and stream events are explicitly non-breaking, so consuming code needs a default branch.
- **Minimum dependencies.**
  - `pydantic-ai-slim[openai,anthropic,google,bedrock,groq,huggingface]`, plus `typesafe` optionally.
  - The core HTTP client is `httpx2`, not `httpx`.
  - Provider SDKs are capped: `openai<4`, `anthropic<3`, `google-genai<3`, `boto3<2`.

## Details

- [provider-coverage.md](./provider-coverage.md) — table mapping each Kiln provider to a Pydantic AI provider, model class and extra, with notes on fine-tunes, Azure PDFs, Cloudflare AI Gateway and generic-route profiles.
- [capabilities.md](./capabilities.md) — capability items 1–16 in detail, with file:line citations.
- [stability-extension-dependencies.md](./stability-extension-dependencies.md) — what `direct` does and does not do, version policy and release history, extension points, and extras and SDK caps.

## Open Questions / Gaps

- No live or recorded calls were made. All findings come from source and docs at v2.79.0. The `direct`-has-no-cost and OpenRouter-Claude-not-filtered findings are inferred from call graphs and grep.
- Cloudflare AI Gateway (`cf-aig-gateway-id`) through `CloudflareProvider(base_url=...)` is unverified.
- No V3 date was found.
- PR #5303 (a possible reranker) was not inspected.
- What providers do with unknown or disallowed params is left to the provider-behavior subtopic.
- `docs/contributing.md` (the policy for upstreaming new providers) was not read in detail.

## Sources

- [pydantic/pydantic-ai @ v2.79.0](https://github.com/pydantic/pydantic-ai/tree/v2.79.0) — source of all file:line citations; cloned 2026-12-07, v2.79.0 released 2026-12-04.
- [pydantic-ai-slim on PyPI](https://pypi.org/project/pydantic-ai-slim/) — confirms v2.79.0 is the latest release, and its dependencies.
- [Direct Model Requests docs](https://ai.pydantic.dev/direct/)
- [docs/version-policy.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/version-policy.md) and [docs/changelog.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/changelog.md)
- [docs/capabilities/thinking.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/capabilities/thinking.md) and [docs/capabilities/caching.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/capabilities/caching.md)
- [docs/models/compatible-apis.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/compatible-apis.md), [docs/models/openrouter.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/openrouter.md), [docs/input.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/input.md)
- [docs/embeddings.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/embeddings.md) and [PR #5162](https://github.com/pydantic/pydantic-ai/pull/5162)
- genai-prices 0.3.0 — provider list taken from the installed package's data snapshot.

# Cost reporting across providers

Follow-up research (2026-12-08): why Kiln stores real, provider-reported cost only for OpenRouter. Facts marked "(memory)" were not re-fetched from provider docs and should be spot-checked. LiteLLM, Kiln, pydantic-ai and genai-prices facts were read from installed source (LiteLLM 1.105.7, pydantic-ai-slim 2.79.0, genai-prices 0.3.0). No paid calls were made.

## Bottom line

- **Only OpenRouter returns a dollar cost.** Of the 16 provider APIs Kiln uses, only OpenRouter returns cost in the response body ([usage accounting docs](https://openrouter.ai/docs/guides/guides/usage-accounting)). The others return token counts only. Several (OpenAI, Anthropic, Azure, Bedrock, Vertex/GCP) offer billing or usage APIs that give exact cost after the fact, with delays of minutes to a day; none is per request.
- **Kiln is not "OpenRouter real, others nothing".** Kiln stores `response._hidden_params["response_cost"]` (`litellm_adapter.py:1063-1066`). For other providers LiteLLM fills that with its own price-map estimate when the model is mapped. The 123-of-410 coverage figure is the count of pairs that get an estimate; the rest store `cost=None`.
- **Kiln drops cache-write and reasoning tokens.** It captures `cached_tokens` (cache reads) in `MessageUsage` but never uses it for cost, and captures neither cache-write nor reasoning tokens. Nothing in Kiln recomputes or corrects cost.
- **LiteLLM's estimates are cache-aware** when its price map has the cache and reasoning rates for a model. When a rate is missing it falls back to the plain input or output rate, so the cost is mispriced rather than missing.
- **Pydantic AI has the same shape:** provider-reported cost only for OpenRouter (and its own Gateway), a genai-prices estimate otherwise. genai-prices looks broader than LiteLLM's map for some of Kiln's providers.

## Provider table

| Provider | Cost in response? | Usage fields returned | Exact cost after the fact |
|---|---|---|---|
| OpenRouter | **Yes.** `usage.cost`, plus `cost_details.upstream_inference_cost` (and a BYOK variant). Always included now, so Kiln's `usage: {include: true}` at `litellm_adapter.py:848` is a deprecated no-op. | prompt/completion tokens, `cached_tokens`, `cache_write_tokens`, `reasoning_tokens` | `GET /api/v1/generation?id=` (memory) |
| OpenAI Chat Completions | No | `prompt_tokens` (includes cached), `cached_tokens`, `completion_tokens` (includes reasoning), `reasoning_tokens`. No cache-write field; writes are not billed separately. (memory) | Org Costs and Usage APIs (admin key); bucketed, delayed (memory) |
| OpenAI Responses | No | `input_tokens_details.cached_tokens`, `output_tokens_details.reasoning_tokens` (memory) | Same |
| Anthropic | No | `input_tokens` (excludes cached), `cache_read_input_tokens`, `cache_creation_input_tokens` (5m/1h split), `output_tokens` (includes thinking) (memory) | [Usage and Cost API](https://docs.anthropic.com/en/api/usage-cost-api) (admin key, org level) |
| Gemini API | No | `promptTokenCount` (includes cached), `cachedContentTokenCount`, `candidatesTokenCount`, `thoughtsTokenCount` (billed as output, not in candidates), `toolUsePromptTokenCount` (memory) | Billing page only |
| Vertex AI | No | Same as Gemini; Claude on Vertex uses Anthropic fields (memory) | Cloud Billing export to BigQuery, hours of delay (memory) |
| AWS Bedrock Converse | No | `inputTokens`, `outputTokens`, `cacheReadInputTokens`, `cacheWriteInputTokens` (memory) | Cost Explorer / CUR / invocation logs, up to ~24 h (memory) |
| Fireworks | No | OpenAI-style usage with `cached_tokens` (memory) | Dashboard/export only |
| Together | No | OpenAI-style usage, cached tokens for some models (memory) | Dashboard only |
| Groq | No | OpenAI-style usage, `cached_tokens` on supported models (memory) | Dashboard only |
| Cerebras | No | OpenAI-style usage, cached tokens, `time_info` (memory) | Dashboard only |
| Hugging Face | No; central billing passes the provider rate through, but the response has no cost | Underlying provider's usage | Billing page (memory) |
| SiliconFlow | No | OpenAI-style usage, `reasoning_tokens` for reasoning models (memory) | Dashboard only |
| Featherless | No | OpenAI-style usage (memory) | Dashboard only |
| Cloudflare Workers AI | No | Basic prompt/completion tokens (memory) | Dashboard; AI Gateway logs show a price-list estimate (memory) |
| Azure OpenAI | No | Same as OpenAI (memory) | Azure Cost Management API, up to a day (memory) |
| Ollama | N/A, local | `prompt_eval_count`, `eval_count` (memory) | Cost is zero |

The OpenRouter and Anthropic rows were checked against their docs. For the others, the absence of cost is consistent with LiteLLM 1.105.7 having cost-extraction code only in its OpenRouter transformer.

## LiteLLM 1.105.7

- **OpenRouter:** `llms/openrouter/chat/transformation.py` ~198-210 reads `usage.cost` into a hidden header; `cost_calculator.py:2048-2062` reads it back, and `response_cost_calculator` (`:2132-2136`) returns it ahead of any price-map calculation.
- **Others:** `litellm_logging.py:1862-1876` reuses an existing `response_cost`, otherwise calls `response_cost_calculator` (`:1920`) → `completion_cost` (`cost_calculator.py:2138`) → `generic_cost_per_token` (`litellm_core_utils/llm_cost_calc/utils.py:1325`).
- **Cache and reasoning:** cache reads priced at `cache_read_input_token_cost` (`utils.py:649-665`, `:1119`); cache creation at `cache_creation_input_token_cost` with a separate 1-hour rate (`:1162-1169`); reasoning at `output_cost_per_reasoning_token` or the output rate (`:1042-1057`, `:1488-1495`). A guard avoids double-billing cached tokens included in prompt totals (`:162`, `:1387-1416`). The Anthropic transformer folds cache tokens into prompt token details (~2398-2424). Fireworks gets a default cache-read rate. Gemini and Bedrock cache mapping was not traced line by line.
- **Unmapped model:** `None`, not 0 and not an exception (`cost_calculator.py:2037-2044`, `litellm_logging.py:1949-1970`). A mapped model with no cost keys can produce 0.0, which Kiln would store as a real cost.

## Pydantic AI and genai-prices

- `ModelResponse.cost()` (`pydantic_ai/messages.py:6287`) calls `genai_prices.calc_price` (`_genai_prices.py:86`). It raises `ValueError` without a model name or usage, and `LookupError` for an unpriced provider or model. `RequestUsage.cost` is `None` when unpriced (`usage.py:194-202`), so unknown stays distinct from zero.
- `RequestUsage` carries `cache_write_tokens`, `cache_read_tokens` and `output_reasoning_tokens`, populated by the Anthropic, Google and OpenAI model classes (for example `models/anthropic/_response.py:251-261`). genai-prices has matching price keys, including 5m/1h cache writes and reasoning.
- The price snapshot is bundled and can be refreshed at runtime (`pydantic_ai.prices.update_in_background()`).
- Coverage: openai, anthropic, google, aws, azure, cerebras, cloudflare, fireworks, groq, together, openrouter and several `huggingface_*` sub-providers. Missing: Featherless, SiliconFlow, Ollama (free). Matching rules for Vertex, Bedrock-hosted third-party models and Azure deployment names were not verified.
- Provider-reported cost: only OpenRouter (`models/openrouter.py:730-784`, including BYOK `upstream_inference_cost`) and the Pydantic AI Gateway. `direct` adds nothing beyond that.

## Kiln today

- `MessageUsage` (`libs/core/kiln_ai/utils/usage.py:56-95`): `input_tokens`, `output_tokens`, `total_tokens`, `cost`, `cached_tokens`.
- Only `prompt_tokens_details.cached_tokens` is read (`litellm_adapter.py:1075-1082`). No cache-write or reasoning tokens.
- Cost is never corrected. `MessageUsage.__add__` sums with None-tolerant addition, so a trace where some calls have no cost reports a partial total with no flag that it is partial.

## What "proper cost" would look like

1. **OpenRouter:** keep the reported cost; capture `cache_write_tokens` and `reasoning_tokens`. Small.
2. **Everything else, one shared estimator:** capture the full token breakdown (uncached input, cache read, cache write 5m/1h, output, reasoning) and price it from one table (LiteLLM's map, genai-prices, or both unioned), with overrides in `ml_model_list.py` for models in neither. Store a `cost_source` marker (`reported` / `estimated` / `unknown`) so sums can tell exact from estimated and avoid a silent partial total. Roughly 150-300 lines in core, new `MessageUsage` fields, schema regeneration and tests: a medium task.
3. **Per-provider pricing notes:** Anthropic and Bedrock bill cache writes as a surcharge and exclude cached tokens from input; OpenAI, Azure, Gemini and Vertex include cached tokens in the prompt count, so subtract before multiplying; Gemini and Vertex bill thought tokens as output outside the candidates count.
4. **Exact after-the-fact cost** from billing APIs is org-level, needs admin keys and arrives minutes to a day late. Not worth building for per-run cost.
5. **Order:** token fields and `cost_source` first, then OpenRouter field capture, then the shared estimator, then a coverage test that fails when a Kiln model×provider pair has no price.

# Pydantic AI v2.79.0: capability by capability

Each section answers three questions: how Pydantic AI exposes the capability, which providers it works for, and what is missing. The numbering follows the capability list in the research plan. Paths are relative to `pydantic_ai_slim/pydantic_ai/`, with line numbers at tag `v2.79.0`. Base URL for links: `https://github.com/pydantic/pydantic-ai/blob/v2.79.0/pydantic_ai_slim/pydantic_ai/`. Docs paths (`docs/...`) are in the same repo at the same tag; the rendered docs now live at <https://pydantic.dev/docs/ai/> (`ai.pydantic.dev` redirects there).

Two global rules decide most of the answers below.

1. **Settings are a `TypedDict` with unified fields plus provider-prefixed fields.** `ModelSettings` (`settings.py:136`) holds the cross-provider knobs: `max_tokens`, `temperature`, `top_p`, `top_k`, `seed`, penalties, `logit_bias`, `stop_sequences`, `thinking`, `thinking_summary`, `cache`, `service_tier`, `tool_choice`, `parallel_tool_calls`, `max_retries`, `timeout`/`request_timeout`, `extra_headers` and `extra_body`. Each model has its own `XxxModelSettings` subclass whose extra keys carry a provider prefix, for example `openai_reasoning_effort`, `anthropic_thinking`, `google_thinking_config`, `openrouter_reasoning` and `bedrock_additional_model_requests_fields`. A provider-specific key always beats the unified one.
2. **Profiles describe per-model behaviour.** `ModelProfile` is a `TypedDict` since V2 (`profiles/__init__.py`). It is resolved as `DEFAULT_PROFILE` → `Provider.model_profile(name)` → the user's `profile=` argument ([docs/changelog.md "ModelProfile is now a TypedDict"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/changelog.md)). Profiles carry facts like `supports_json_schema_output`, `supports_thinking`, `thinking_always_enabled`, `openai_reasoning_efforts`, `anthropic_disallows_sampling_settings` and `openai_unsupported_model_settings`. They are what filter or translate settings for each model.

---

## 1. Embeddings, with optional custom dimensions

**Exposed as:** a separate `pydantic_ai.embeddings` package with `Embedder("provider:model")` and `embed_query()`, `embed_documents()`, `embed()` and sync variants (`embeddings/__init__.py:269-364`). Settings are `EmbeddingSettings`, with `dimensions: int` (`embeddings/settings.py:17`), `truncate`, `extra_headers` and `extra_body` (`embeddings/settings.py:60`, OpenAI and Cohere only). The result is an `EmbeddingResult` with `embeddings`, `usage: RequestUsage`, `provider_details` and a `cost()` method that uses genai-prices (`embeddings/result.py:103-122`).

**How `dimensions` is sent per provider:**

| Embedding model class | Wire field | Source |
|---|---|---|
| `OpenAIEmbeddingModel` (OpenAI and **every** OpenAI-compatible provider: Azure, OpenRouter, Together, Fireworks, Ollama, Cerebras, ...) | `dimensions=settings.get('dimensions') or OMIT` | `embeddings/openai.py:139` |
| `GoogleEmbeddingModel` (Gemini API and Google Cloud) | `output_dimensionality` | `embeddings/google.py:303`, `:324` |
| `BedrockEmbeddingModel` | Titan v2 `dimensions` (Titan v1 silently ignores it), Cohere v4 `output_dimension` (v3 silently ignores it), Nova `dimensions` | `embeddings/bedrock.py:303-313`, `:362-375`, `:453-454` |
| `CohereEmbeddingModel` | `output_dimension` | `embeddings/cohere.py:220` |
| `VoyageAIEmbeddingModel` | `output_dimension` | `embeddings/voyageai.py:171` |
| `SentenceTransformerEmbeddingModel` (local) | `truncate_dim` | `embeddings/sentence_transformers.py:133-146` |
| `CloudflareEmbeddingModel` | "Unsupported dimensions are rejected by the API" | `embeddings/cloudflare.py:31` |

Routing: `infer_embedding_model()` (`embeddings/__init__.py:76-139`) sends every name in `OpenAIChatCompatibleProvider ∪ OpenAIResponsesCompatibleProvider` to `OpenAIEmbeddingModel`. The code comment says so: "we assume that every chat and completions-compatible provider also supports the embeddings endpoint, as at worst the user would get an `ModelHTTPError`" (`embeddings/__init__.py:70-72`).

**Gaps:**
- No `huggingface` (Inference Providers) embedding model, and no `groq` or `anthropic` embedding route.
- Gemini via `gemini_api` and `vertex` uses `GoogleEmbeddingModel`, not the OpenAI-compatible endpoint, which is good. Kiln's own embedding model list decides whether that matters.
- `dimensions=0` becomes "omit" because of the `or OMIT` on the OpenAI path, which is harmless.
- When a provider does not support dimensions, the setting is dropped silently, e.g. Titan v1 and Cohere v3 on Bedrock (comments at `embeddings/bedrock.py:308`, `:366`). This is not an error.

## 2. File and PDF inputs, including OpenRouter's PDF preprocessing

**Exposed as:** user-content types in `messages.py`: `ImageUrl` (`:560`), `AudioUrl` (`:511`), `VideoUrl` (`:443`), `DocumentUrl` (`:608`), `BinaryContent` (`:807`, raw bytes plus media type), `UploadedFile` (`:1097`, a provider Files-API id) and `TextContent` (`:653`). `UserContent` is the union (`messages.py:1259`). Profiles say which media each model takes: `supports_document_input`, `supported_document_media_types`, `supports_image_input`, `supports_audio_file_input` and `supports_video_input` (`profiles/__init__.py:120-199`).

**Per model class** (quoted from the table in [docs/input.md "User-side download vs. direct file URL"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/input.md)):

| Model | URL sent directly | Downloaded and sent as bytes | Unsupported |
|---|---|---|---|
| `OpenAIChatModel` | `ImageUrl` | `AudioUrl` (audio models only), `DocumentUrl` | `VideoUrl`. `DocumentUrl` is not supported with `AzureProvider` or `AlibabaProvider` |
| `OpenAIResponsesModel` | `ImageUrl`, `AudioUrl`, `DocumentUrl` | — | `VideoUrl` |
| `AnthropicModel` | `ImageUrl`, `DocumentUrl` (PDF) | `DocumentUrl` (`text/plain`) | `AudioUrl`, `VideoUrl` |
| `GoogleModel` (Google Cloud) | All URL types | — | — |
| `GoogleModel` (Gemini API) | YouTube, Files API | All other URLs | — |
| `BedrockConverseModel` | `s3://` URLs | `ImageUrl`, `DocumentUrl`, `VideoUrl` (Nova only) | `AudioUrl`, and `VideoUrl` outside Nova |
| `OpenRouterModel` | `ImageUrl`, `DocumentUrl`, `VideoUrl` | `AudioUrl` | — |

On the Chat Completions route, a PDF becomes a `{"type": "file", "file": {"file_data": <data URI>, "filename": "filename.pdf"}}` part (`models/openai/_chat_model.py:1551-1560`). A `DocumentUrl` is sent as a URL only when the profile sets `openai_chat_supports_file_urls` (OpenRouter does, `providers/openrouter.py:424`); otherwise it is downloaded (`models/openai/_chat_model.py:1579-1586`). Text-like documents are inlined as text. When a profile has `openai_chat_supports_document_input=False`, non-text documents are refused with an error rather than sent (`models/openai/_chat_model.py:405-415`). Files from URLs go through an SSRF-guarded downloader with per-file and per-request byte budgets (`models/__init__.py`, `_download_within_request_budget`).

**OpenRouter PDF preprocessing.** There is **no typed setting** for OpenRouter's `plugins: [{"id": "file-parser", "pdf": {"engine": ...}}]`. `OpenRouterModelSettings` has `openrouter_models`, `openrouter_provider`, `openrouter_preset`, `openrouter_transforms`, `openrouter_reasoning`, `openrouter_usage` and `openrouter_cache_*` (`models/openrouter.py:388-461`), but no plugins field. Plugins go through `extra_body`, as the docs show for the `web` plugin: `OpenRouterModelSettings(extra_body={'plugins': [{'id': 'web'}]})` ([docs/models/openrouter.md, Web Search](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/openrouter.md#web-search)). The docs also note that OpenRouter "accepts PDFs on any model, and turns them into text for a model that doesn't read files", so `supports_document_input` is left on for every OpenRouter model ([openrouter.md "File input"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/openrouter.md#file-input)). OpenRouter's file annotations come back in the response (`models/openrouter.py:511-515`).

**Gaps:** the OpenRouter PDF engine has to be set through `extra_body`. `OpenRouterModel` builds its own `extra_body`, and its derived keys win on a collision (`settings.py:825+` docstring), but `plugins` is not one of those keys. Azure Chat cannot take PDFs; use `azure-responses:` instead.

## 3. Reasoning effort

**Exposed as:** the unified `thinking: ThinkingLevel` setting (`settings.py:647`). `ThinkingLevel = bool | Literal['minimal','low','medium','high','xhigh','max']` (`settings.py:17-29`). Semantics: `True` uses the provider's default effort. `False` disables thinking, or uses the lowest effort the model accepts if it cannot be disabled. A level "maps to the closest available value" (`settings.py:24-29`). Provider-specific settings override it (`openai_reasoning_effort`, `anthropic_thinking` / `anthropic_effort`, `google_thinking_config`, `groq_reasoning_format`, `openrouter_reasoning`, Bedrock's `bedrock_additional_model_requests_fields`). When the override comes from a broader scope, a `UserWarning` names both (`settings.py:663-667`). `Model.prepare_request()` resolves `thinking` into `ModelRequestParameters.thinking` and strips it from the settings, but only when the profile supports thinking (`models/__init__.py:1959+`, the "Resolve unified thinking setting" block).

**Mapping per provider.** The full table is in [docs/capabilities/thinking.md "Provider translation"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/capabilities/thinking.md). Highlights for Kiln's providers:

- **OpenAI.** `OPENAI_REASONING_EFFORT_MAP` (`profiles/openai.py:40-49`): `True`→`medium`, `False`→`none`, `max`→`xhigh`, except that `max` is sent on the Responses API for models that accept it. Accepted efforts are pinned per model prefix in `_REASONING_SUPPORT_BY_PREFIX` (`profiles/openai.py:156-262`): o-series `low`–`high`; GPT-5 `minimal`–`high`; GPT-5.x-pro `medium`/`high`/`xhigh`; GPT-6 Astra `low`–`max` and cannot be disabled; and so on. `closest_accepted_reasoning_effort()` picks "the lowest accepted effort at or above the requested one, else the highest" (`models/openai/_reasoning.py:44-61`). `thinking=False` on an always-reasoning model sends its lowest effort (`_reasoning.py:51-53`). The comment says every cell was "verified against the live Responses API (2026-07; the GPT-6 family 2026-09 ...)" (`profiles/openai.py:249-254`).
- **Anthropic.** On adaptive-thinking models, `{type:'adaptive', display:'summarized'}` plus `effort`; `xhigh` only on models that support it, and `max`→`effort='max'`. Older models are budget-based: `low`→2048 tokens, default 10000, `high` 16384, `xhigh`/`max` 32768 (thinking.md table). `thinking=False`→`disabled`, except on models that cannot disable it (Opus 5.5, Fable, Mythos get `adaptive` + `low`).
- **Gemini (Google).** Gemini 3+ snaps to the nearest `thinking_level` the model supports. Gemini 2.5 uses `thinking_budget` (`high`=24576, `minimal`=128 or 512). `thinking=False`→budget 0 or the lowest level (2.5 Pro and 3.1 Pro cannot turn thinking off).
- **Bedrock.** Claude 4.6+ uses `thinking={type:'adaptive'}` plus `output_config.effort`; older Claude is budget-based. There are separate mappings for DeepSeek, gpt-oss (`low`/`medium`/`high` only, `False`→`low`), GPT-5.6/6 (Responses-shaped `reasoning`), Qwen (`reasoning_config`), Grok and GLM.
- **OpenRouter.** `extra_body['reasoning']={'effort':..., 'enabled': True}`. `False`→`effort='none'`, or `low`/`minimal` where the route forbids disabling. `max` is passed through and OpenRouter lowers it.
- **Groq.** `reasoning_format='parsed'`; gpt-oss also gets `reasoning_effort` (`low`/`medium`/`high`); qwen3 `False`→`reasoning_effort='none'`.
- **Cerebras.** Only `False` is forwarded (`reasoning_effort='none'`, or `low` on gpt-oss); levels are not sent.
- **Ollama, Fireworks, Together and generic OpenAI-compatible.** Inherited from `OpenAIChatModel` and follow the resolved family profile. `thinking=False`→`'none'` only where that profile accepts it.

**Ranges and numbers.** The unified field takes only the enum plus bool, not a numeric budget. A raw budget is set through the provider-specific setting, e.g. `anthropic_thinking={'type':'enabled','budget_tokens':N}` or `google_thinking_config={'thinking_budget':N}`.

**Defaults.** When `thinking` is omitted, "the model uses its default behavior" (`settings.py:657-658`). Profiles record `thinking_enabled_by_default` / `thinking_always_enabled` (`profiles/__init__.py:393-400`), so a caller can tell whether a model will think by default.

**Gaps:** a model unknown to the profile tables, such as a new model, a fine-tune, or a generic-route model, gets no effort translation, or the shared profile's guess. Per-model accuracy depends on Pydantic AI keeping these tables current. They are maintained actively (live-verified dates in the comments), but this is the same treadmill Kiln has with LiteLLM.

## 4. Reasoning content: raw vs summarized

**Exposed as:** `ThinkingPart(content, id, signature, provider_name, provider_details)` (`messages.py:4248-4300`). **There is no first-class "is summary" field on `ThinkingPart`.** Whether thinking comes back readable is controlled by the unified `thinking_summary: bool` (`settings.py:693`): "Whether the model should return readable thinking: a summary of its reasoning, or the raw reasoning on open models." If it is unset and `thinking` is enabled, summaries are requested for Anthropic, Claude on Bedrock, Google and Groq. They are not requested on OpenAI Responses, because summaries "may require organization verification" (`settings.py:701-706`).

**Telling summary from raw today, by route:**

| Route | What `ThinkingPart.content` holds | How to tell |
|---|---|---|
| OpenAI Responses | The `summary[]` text. Raw CoT (gpt-oss etc.) goes to `provider_details['raw_content']`, **not** `content` | `map_reasoning_item()` (`models/openai/_reasoning.py:154-189`). The docs say raw reasoning is deliberately kept out of `content`, "Following OpenAI's guidance that raw reasoning should not be shown directly to users" ([thinking.md, note "Raw reasoning without summaries"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/capabilities/thinking.md)) |
| OpenRouter | Text from `reasoning_details` | `provider_details['type']` keeps `reasoning.text` vs `reasoning.summary` vs `reasoning.encrypted` (`models/_reasoning_details.py:55-78`) |
| Anthropic / Bedrock Claude | The summarized thinking (with `display='summarized'`) or empty (with `'omitted'`). Redacted thinking becomes `ThinkingPart(id='redacted_thinking', content='', signature=data)` | `models/anthropic/__init__.py:2683`; nothing marks content as "summary", which is implied by the model and the `display` setting |
| Google | Thought-summary parts (`include_thoughts=True`) | Implied: Gemini returns only summaries; no flag |
| OpenAI-compatible Chat (Fireworks, Together, Ollama, vLLM, DeepSeek, ...) | `reasoning` / `reasoning_content` field, or `<think>` tags in text | Implied raw by provider; no flag |

**Answer:** you can tell a summary from raw reasoning on OpenAI Responses (raw sits in a separate field) and on OpenRouter (detail `type`). Elsewhere it is implicit in the provider and model, and Kiln would need its own per-provider table to label it. Summaries are inline, ordered `ThinkingPart`s in `ModelResponse.parts`, so they can be shown inline.

## 5. Reasoning round-trip

`ThinkingPart.signature` maps to Anthropic and Bedrock `signature`, Google `thought_signature`, and OpenAI `encrypted_content` (`messages.py:4262-4273`). "Signatures are only sent back to the same provider", gated by `provider_name` (`messages.py:4278-4281`). Since V2, a part whose signature cannot be verified by the target ("another canonical system") is not dropped: "Pydantic AI then writes the reasoning out as text in the model's thinking tags" ([thinking.md "Thinking in message history"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/capabilities/thinking.md)). Redacted Anthropic thinking round-trips as `redacted_thinking` blocks (`models/anthropic/__init__.py:3746-3749`). OpenAI Responses `reasoning.context='all_turns'` is set by default where supported (`models/openai/_reasoning.py:125-151`). For history coming from another provider through an OpenAI-compatible gateway, `canonical_system` / `compatible_systems` on the provider decide what is sent back ([compatible-apis.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/compatible-apis.md#custom-openai-compatible-provider)).

## 6. Sampling params: temperature and top_p exclusivity

**Yes, they are filtered per model through profiles**, in three places:

- **OpenAI (Chat and Responses, and every `OpenAIChatModel` subclass).** `drop_sampling_params_for_reasoning()` (`models/openai/_reasoning.py:90-122`) pops `SAMPLING_PARAMS = ('temperature','top_p','presence_penalty','frequency_penalty','logit_bias','openai_logprobs','openai_top_logprobs')` (`profiles/openai.py:57-71`) whenever the profile says the model reasons and reasoning is active for this request. A model that accepts `effort='none'` keeps them while reasoning is off. Dropping emits a `UserWarning` (`_reasoning.py:114-119`). Called at `models/openai/_chat_model.py:599`. In addition, `drop_unsupported_params()` removes anything in the profile's `openai_unsupported_model_settings` (`models/openai/_settings.py:34-43`); only Cerebras uses it (`logit_bias`, `providers/cerebras.py:108`).
- **Anthropic and Bedrock-Claude.** `drop_conflicting_sampling_settings()` (`models/_anthropic_sampling.py`). With thinking on, `temperature` is kept only at 1, `top_p` only from 0.95, and `top_k` is dropped. On models with `anthropic_disallows_temperature_with_top_p` (Haiku 4.5, Sonnet 4.5/4.6, Opus 4.5/4.6), `top_p` is dropped when both are set (`profiles/anthropic.py:519-522`). Models with `anthropic_disallows_sampling_settings` drop `temperature`, `top_p` and `top_k` entirely: Fable 5, Mythos 5, Opus 4.7, 4.8 and 5, Sonnet 5, Haiku 5.5 (`profiles/anthropic.py:508-518`). These are dropped "silently" because they are "tuning knobs" (docstring). Used at `models/anthropic/__init__.py:1579` and `models/bedrock.py:1222`.
- **GitHub Copilot's Claude routes** reuse the Anthropic flag (`providers/github_copilot.py:121`).

**Gap (inference from grep):** `OpenRouterModel` does not call the Anthropic filter. No reference to `anthropic_disallows_*` or `drop_conflicting_sampling_settings` appears in `models/openrouter.py`. So `openrouter:anthropic/claude-opus-4.8` with `temperature` set is forwarded, and whether OpenRouter drops or rejects it is up to OpenRouter (see provider-behavior). The OpenAI reasoning filter does apply on OpenRouter `openai/` routes, because they get the OpenAI profile (`providers/openrouter.py:318`).

## 7. Prompt caching

**Exposed as:** the unified `cache: CacheSetting` (`settings.py:747`), where `CacheSetting = bool | CacheRetention | CacheConfig`; `CacheRetention = '5m'|'30m'|'1h'|'12h'` (`settings.py:32`); and `CacheConfig(retention, messages)` (`settings.py:43-65`). Explicit `CachePoint` markers can go in user content. Provider-specific settings take precedence and switch the unified field off entirely if set (`settings.py:770-774`):

- Anthropic: `anthropic_cache`, `anthropic_cache_instructions`, `anthropic_cache_tool_definitions`, `anthropic_cache_messages`, each `bool | '5m' | '1h'` (`models/anthropic/__init__.py:615-650`), plus `anthropic_cache_diagnostics`.
- Bedrock: `bedrock_cache_instructions`, `bedrock_cache_tool_definitions`, `bedrock_cache_messages` (`models/bedrock.py:860-879`), for Claude and Nova only.
- OpenRouter: `openrouter_cache_instructions`, `openrouter_cache_messages`, `openrouter_cache_tool_definitions` (`models/openrouter.py:427-461`), for Anthropic and Gemini routes only.
- OpenAI: `openai_prompt_cache_key`, `openai_prompt_cache_retention`, `openai_prompt_cache_options` (mode and TTL, GPT-5.6+), `openai_cache_instructions` (`models/openai/_settings.py:154-182`).
- Google: implicit caching only, plus `google_cached_content` for an explicit cached-content resource (`models/google.py:301`). `CachePoint` is ignored ([docs/capabilities/caching.md "Google"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/capabilities/caching.md)).

**Verifying a hit:** `RequestUsage.cache_read_tokens` and `cache_write_tokens` are normalised across providers (`usage.py:140-147`). `input_tokens` *includes* cache reads and writes, and `cache_hit_ratio` gives `cache_read_tokens / input_tokens` ([caching.md "Monitoring cache efficiency"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/capabilities/caching.md)). "Some providers, such as OpenAI before GPT-5.6, report only cache reads."

**In `direct`:** `cache` is a `ModelSettings` field that `Model.prepare_request()` resolves (`ModelRequestParameters.cache`, `models/__init__.py`), so it works without an `Agent`. The breakpoint placement after "static instructions" relies on `instruction_parts`. `direct` fills these from the last `ModelRequest.instructions` when they are not set (`direct.py:53-71`). Those synthesized parts use `InstructionPart`'s default `dynamic=False` (`messages.py:3563`), so they count as *static* instructions and get the instruction breakpoint, which is what Kiln's fixed system prompts want.

## 8. Unknown or invalid params

The rule, quoted from the `ModelSettings` docstring (`settings.py:153-161`):

> "A model ignores a setting it doesn't support, so the same settings work across models. For the settings whose absence changes what the request guarantees (`timeout`, `max_retries`, `stop_sequences`, `parallel_tool_calls=False`, `extra_headers` and `extra_body`), it emits an `UnsupportedSettingWarning`; the others, like `temperature`, are ignored silently. A model class declares what it ignores in `Model.unsupported_settings`."

and:

> "Being listed means Pydantic AI sends the setting, not that the service honors it: the OpenAI-compatible model classes forward whatever the OpenAI schema accepts, and an individual provider behind one of them may ignore a field its own API doesn't define, or reject it."

Mechanics:
- `Model.unsupported_settings: ClassVar[frozenset[ModelSettingName]]` (`models/__init__.py:1040`). Anthropic ignores `frequency_penalty`, `logit_bias`, `presence_penalty` and `seed` (`models/anthropic/__init__.py:898`). Bedrock ignores `extra_body`, the penalties, `logit_bias`, etc. (`models/bedrock.py:931`), and you use `bedrock_additional_model_requests_fields` instead (`models/bedrock.py:840`).
- The warning list is `GUARANTEE_SETTINGS` (`_unsupported_settings.py:20-27`). `raise_warnings()` turns them into exceptions, for a `FallbackModel` (`_unsupported_settings.py:60-72`). `suppress_warnings()` silences them (`:79-101`).
- **Unknown keys** (a key that is not a `ModelSettings` field and has no model prefix) are not forwarded. The OpenAI Chat request is built from explicit `model_settings.get('...')` calls (`models/openai/_chat_model.py:612-656`), and only `extra_body` is a pass-through. So a typo is dropped silently at runtime; only the type checker catches it, since `ModelSettings` is a `TypedDict`. This is inferred from reading the request builders of OpenAI Chat, Anthropic and Bedrock. No code path that spreads raw settings into a request was found.
- **Contrast with LiteLLM `drop_params`:** there is no global "drop what the provider would reject" switch. Filtering is per model and per profile (§6), and anything sent through `extra_body` goes out unchecked.

## 9. Streaming and stream accumulation

**Exposed as:** `direct.model_request_stream()` returns an async context manager yielding a `StreamedResponse` (`direct.py:515-577`). Iterating it yields `ModelResponseStreamEvent`s: `PartStartEvent`, `PartDeltaEvent` (with `TextPartDelta`, `ThinkingPartDelta` or `ToolCallPartDelta`), `PartEndEvent` and `FinalResultEvent` (`messages.py:8421-8574`). Accumulation is built in. `StreamedResponse.get()` builds a full `ModelResponse` from what has arrived so far, with parts, usage, finish reason and `state` (`complete`, `incomplete`, `interrupted`, `suspended`) (`models/__init__.py:3568-3600`). `StreamedResponse.usage` gives the running usage (`:3613`). A `ModelResponsePartsManager` merges deltas per part index (`_parts_manager.py`). A sync variant is `model_request_stream_sync()` → `StreamedResponseSync` with `.response` and `.usage` (`direct.py:580-733`).

Notes relevant to Kiln:
- **No LiteLLM-style `stream_chunk_builder` is needed**: `get()` is the accumulator, and the result has the same type as the non-streamed result.
- Providers that only stream: the `openai_responses_requires_streaming` profile flag makes a non-streamed request stream internally and aggregate it, so callers see an ordinary non-streamed `ModelResponse` (`profiles/openai.py:692-698`). Pydantic AI uses it for Codex; it is the generic version of the "stream only to get the shape" trick.
- Streams that end without a terminal `finish_reason` count as complete unless the profile sets `openai_chat_streaming_requires_finish_reason=True` ([compatible-apis.md "Detect incomplete streamed responses"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/compatible-apis.md)).
- `FinalResultEvent` is emitted inside the model stream (a v1.0 change, [changelog v1.0.0 entry referencing #2458](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/changelog.md)).

## 10. Structured output modes in `direct`

`ModelRequestParameters` (`models/__init__.py:399`) carries `output_mode: OutputMode = 'text'` (`:488`), `output_object: OutputObjectDefinition`, `output_tools: list[ToolDefinition]`, `prompted_output_template`, `allow_text_output` and `allow_image_output`. `OutputMode = 'text'|'tool'|'native'|'prompted'|'tool_or_text'(deprecated)|'image'|'auto'` (`output.py:63`). `StructuredOutputMode = 'tool'|'native'|'prompted'` (`output.py:69`).

- **`native`**: JSON schema response format. Chat Completions sends `response_format={'type':'json_schema', 'json_schema':{name, schema, strict?}}` (`models/openai/_chat_model.py:588`, `:1441-1447`). `prepare_request()` raises `ModelFeatureUnsupportedError` ("Native structured output is not supported by this model.") when `supports_json_schema_output` is false (`models/__init__.py:2068`). On profiles with `native_output_requires_schema_in_instructions`, the schema is also put in the instructions.
- **`prompted`**: the schema goes into the instructions through `prompted_output_template`, plus `response_format={'type':'json_object'}` where the profile has `supports_json_object_output` (`models/openai/_chat_model.py:592-596`). This is JSON mode.
- **`tool`**: forced output tool(s) in `output_tools`; `allow_text_output=False`.
- **`auto`**: resolved to the profile's `default_structured_output_mode` (`ModelRequestParameters.with_default_output_mode`, `models/__init__.py:608`).

**Caveat:** `direct` does *not* parse or validate the output. "the higher-level `Agent` API provides ... structured output parsing" ([docs/direct.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/direct.md)). Kiln would read `TextPart` or `ToolCallPart.args` and validate them itself, as it does today. The `json_schema_transformer` in the profile rewrites the schema per provider (e.g. strict-mode rules, inlined `$defs`).

## 11. Tool calling

`function_tools: list[ToolDefinition]` on `ModelRequestParameters`. Settings: `tool_choice: 'none'|'auto'|'required'|list[str]|ToolOrOutput` and `parallel_tool_calls` (`settings.py:430-500`). Per-provider support is listed there, e.g. "Anthropic (`'required'` and specific tools not supported with thinking enabled)" and "Ollama (sent, but Ollama documents `tool_choice` as unsupported)". Streamed argument deltas arrive as `ToolCallPartDelta.args_delta: str | dict` (`messages.py:8091`). Profiles carry `supports_forced_tool_choice`, `supports_forced_tool_choice_with_thinking` and `forced_tool_choice_disables_thinking` (`profiles/__init__.py:408-427`).

## 12. Logprobs

**Provider-specific only**; there is no unified field.
- OpenAI: `openai_logprobs` and `openai_top_logprobs` (`models/openai/_settings.py:72-79`). Chat puts them in `ModelResponse.provider_details['logprobs']` (`models/openai/_chat_completions.py:177`); Responses puts them in `TextPart.provider_details['logprobs']` (`models/openai/_responses_model.py:1396-1397`). They are in `SAMPLING_PARAMS`, so they are **silently dropped (with a `UserWarning`) when reasoning is active** (§6). Because `OpenRouterModel`, `OllamaModel`, `CerebrasModel` and the Fireworks/Together routes subclass or reuse `OpenAIChatModel`, the same keys are forwarded there. `OpenRouterModelSettings` does not declare them, so it is a typing gap only (`models/openai/_chat_model.py:638-639`).
- Google: `google_logprobs` and `google_top_logprobs` → `provider_details['logprobs']` (`models/google.py:317-334`, `:2728`).
- HuggingFace: `huggingface_logprobs`; xAI: `xai_logprobs`.
- **None** for Anthropic, Bedrock, Groq or Mistral. No setting exists in their model classes (grep for `logprobs:` over `models/`).
- The shape is "OpenAI-like" across OpenAI, xAI and HF (`models/huggingface.py:731`), but it is an untyped `dict`.

## 13. Usage and cost

`RequestUsage` (`usage.py:326`, base fields `usage.py:122-194`) has `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `output_reasoning_tokens` (included in `output_tokens`), audio token fields, `details: dict[str,int]` (raw provider extras), `unmeasured_requests`, and `cost: Decimal | None`.

**Cost:**
- `usage.cost` is "Best-effort cost in USD, or `None` if no cost could be determined. Calculated with genai-prices" (`usage.py:194-202`). `fill_response_cost()` sets it (`_genai_prices.py:177-199`), and `best_effort_price()` turns `LookupError`/`ValueError` into `None` (`_genai_prices.py:133-174`).
- **Important for `direct`:** `fill_response_cost` is called from `_agent_graph.py` and `_model_request_attempts.py` only. `direct.model_request()` calls `model.request()` directly (`direct.py:131-184`) and never calls it. So **with `direct`, `usage.cost` stays `None`** unless the model class sets it at extraction time. OpenRouter does: it uses the cost OpenRouter reports, including BYOK upstream cost (`models/openrouter.py:784`; [openrouter.md "Request cost"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/openrouter.md#request-cost)). The Pydantic AI Gateway does too. Otherwise call `ModelResponse.cost()` (`messages.py:6287-6330`). It raises `LookupError` for an unknown provider or model, and `pricing_provider` can be set to point at the right genai-prices provider. (Inference from code reading; not exercised at runtime.)
- Price data is bundled at release. `pydantic_ai.prices.update_in_background()` downloads updates hourly (`prices.py:10-30`). The genai-prices 0.3.0 snapshot includes anthropic, aws, azure, cerebras, cloudflare, fireworks, google, groq, openai, openrouter, together, typesafe, and the huggingface_* inference providers. It has **no** ollama, siliconflow, featherless or docker entry (listed from the installed package).
- Reasoning tokens: `output_reasoning_tokens`, "0 when the model didn't reason or the provider doesn't report the count separately" ([thinking.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/capabilities/thinking.md)).

## 14. Errors, retries and rate limits

A typed hierarchy in `exceptions.py`: `ModelAPIError` (`:664`) has `model_name`, `body`, `provider_error_code`, `retry_after` (`:719`) and `in_stream`. Its category subclasses are `ModelRateLimitError` (`:762`), `ModelQuotaExceededError` (`:775`), `ModelUnavailableError` / `ModelOverloadedError` (`:785`, `:794`), `ModelServerError` (`:803`), `ModelConnectionError` / `ModelTimeoutError` (`:821`, `:869`), and `ModelRequestRejectedError` (`:881`) with `ModelContextWindowExceededError` (`:899`), `ModelAuthenticationError` (`:916`), `ModelNotFoundError` (`:932`), `ModelSchemaTooComplexError` (`:943`) and `ModelFeatureUnsupportedError` (`:973`, also a `UserError`). `ModelHTTPError` (`:1117`) has `status_code` and lowercased `headers`. An HTTP error that matches a category is an instance of both, e.g. `except ModelRateLimitError` catches a 429 (`exceptions.py:1117-1130`). Errors inside an open stream are mapped to the same status as before the stream (`in_stream=True`). `ModelInvalidResponseError` / `ModelEmptyResponseError` (`:1067-1091`) cover malformed responses. `OutputTokenLimitExceeded` / `IncompleteToolCall` (`:1526-1542`) cover truncation.

Context-window overflow is recognised per provider, including OpenRouter's wrapped `Provider returned error` with `metadata.raw` ([openrouter.md "Errors"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/openrouter.md#errors)) and OpenAI-compatible message sniffing (`models/openai/_errors.py:129`, `:169`).

Retries: the `max_retries` setting overrides the provider SDK client's retry count per request. Defaults are 2 for the OpenAI, Anthropic, Groq and Cohere clients and none for Google's (`settings.py:388-395`). Bedrock is not in the supported list. Higher-level retries are `RetryOnModelErrors` / `ModelFallback` capabilities (Agent-level) or a retrying HTTP transport ([docs/retries.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/retries.md)). With `direct` there is no Pydantic AI retry loop beyond the SDK's.

## 15. Rerank

**Not supported.** "Pydantic AI does not ship a reranker provider class, so you bring your own", with a `sentence-transformers` `CrossEncoder` recipe and pointers to Cohere, VoyageAI and Jina rerank HTTP APIs ([docs/embeddings.md "Two-stage retrieval with rerankers"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/embeddings.md); added in [PR #5162](https://github.com/pydantic/pydantic-ai/pull/5162), merged 2026-04-22). The Cloudflare page explicitly excludes "standalone reranking". Kiln would keep its own rerank client (or LiteLLM's `arerank`) for this.

## 16. Legacy `<thinking>` / `<think>` tag parsing

Built in. Profiles carry `thinking_tags: tuple[str, str]` (`profiles/__init__.py:437`, default `DEFAULT_THINKING_TAGS`). Tags in text content are split into `ThinkingPart`s in OpenAI Chat streaming (`models/openai/_chat_streaming.py:329`), non-streamed Chat (`models/openai/_citations.py:198`), Groq (`models/groq.py:581`, `:748`), HuggingFace (`models/huggingface.py:366`, `:514`) and xAI. The reverse also exists: thinking that cannot go back through a provider channel is "written out as text in the model's thinking tags" (§5). The default is `DEFAULT_THINKING_TAGS = ('<think>', '</think>')` (`profiles/__init__.py:57`). A model that emits `<thinking>...</thinking>` would need `profile=ModelProfile(thinking_tags=('<thinking>', '</thinking>'))`. Only one tag pair per profile is supported.

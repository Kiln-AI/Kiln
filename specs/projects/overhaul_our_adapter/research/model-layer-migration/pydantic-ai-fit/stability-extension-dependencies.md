# `direct` API stability, extension points, and the minimum dependency set

Version: pydantic-ai-slim v2.79.0 (2026-12-04). Paths are relative to `pydantic_ai_slim/pydantic_ai/` at tag `v2.79.0` unless they start with `docs/`.

## 1. The `direct` API

`pydantic_ai.direct` (`direct.py`) exports `model_request`, `model_request_sync`, `model_request_stream`, `model_request_stream_sync`, `model_request_batch` and `StreamedResponseSync` (`direct.py:44-51`). The module docstring calls them "imperative requests to language models with minimal abstraction ... the only abstraction is input and output schema translation" (`direct.py:1-7`).

Signature, unchanged since v1.0.0 (compared `git show v1.0.0:.../direct.py` against v2.0.0 and v2.79.0):

```python
async def model_request(
    model: models.Model | models.KnownModelName | str,
    messages: Sequence[messages.ModelMessage],
    *,
    model_settings: settings.ModelSettings | None = None,
    model_request_parameters: models.ModelRequestParameters | None = None,
    instrument: instrumented_models.InstrumentationSettings | bool | None = None,
) -> messages.ModelResponse
```

What it does (`direct.py:131-184`):
1. `infer_model()` and optional instrumentation.
2. `check_resumable` (batch/suspended-response guard).
3. `_ensure_instruction_parts`: copies the most recent `ModelRequest.instructions` into `instruction_parts` (`direct.py:53-71`). The docs warn that "Instructions are not cumulative across message history ... the direct API uses the most recent one".
4. A request deadline from `request_timeout` / `first_event_timeout`.
5. `model.request(...)`, which runs `Model.prepare_request()`: thinking and cache resolution, output-mode defaulting and validation, unsupported-setting warnings.

What it does **not** do, compared with `Agent`: no output parsing or validation, no retry loop beyond the SDK's `max_retries`, no tool execution, no `fill_response_cost` (so `usage.cost` is `None` unless the provider reports cost, see capabilities §13), and no fallback. Those are Agent or capability features.

`model_request_batch` (added in V2) sends work through provider batch APIs (Anthropic, OpenAI, Gemini) "at about half the price" ([docs/models/overview.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/overview.md)). That may interest Kiln for bulk eval and synthetic-data jobs.

## 2. Version and deprecation policy

From [docs/version-policy.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/version-policy.md), quoted:

> "Pydantic AI V1 was released in September 2025, and the stable V2.0 was released on June 23, 2026 ..."
>
> "We will not intentionally make breaking changes in minor releases. Functionality marked as deprecated in a release is not removed until the next major version, which we won't release sooner than 3 months after V2.0."
>
> "We'll continue to provide security fixes for V1 for at least 6 months after V2's stable release ..."

Explicitly **not** considered breaking (same page), which matters for an adapter built on `direct`:
- "Adding new message parts, stream events, or optional fields ... on existing message (part) and event types. Always code defensively when consuming message parts or event streams." A Kiln adapter that switches on part types must have a default branch.
- Changing OpenTelemetry span attributes, `__repr__`, and the `KnownModelName` literals.
- "Bug fixes that may result in existing code breaking, provided that such code was relying on undocumented features."
- Beta features under a `beta` module "may not be stable".
- "When one of these permitted changes requires existing code to change, its pull request and release note will include a prominent **compatibility impact** warning."

**History** (from git tags and [docs/changelog.md](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/changelog.md)):
- v1.0.0: 2025-09-04/05. 148 v1.x.y tags; v1.100.0 on 2026-05-20, from which the V2 betas were forked.
- v2.0.0b1: 2026-05-20; v2.0.0 stable: 2026-06-23. 88 v2.x.y tags by v2.79.0 (2026-12-04), about **3.5 minor releases a week**. Sample dates: v2.10.0 2026-07-14, v2.30.0 2026-08-13, v2.50.0 2026-09-24, v2.70.0 2026-11-17.
- The V3 floor is "not sooner than 3 months after V2.0", so V3 could ship any time from about 2026-09-23. Deprecated-in-V2 items (e.g. `RetryPromptPart`, `tool_or_text` output mode, legacy `httpx` retry helpers marked `TODO(v3)` in pyproject) show what V3 will remove. No V3 date was found.
- Breaking changes listed for V2 that touch an adapter built on `direct`:
  - `ModelProfile` became a `TypedDict`. A user `profile=` now *merges* over the provider default; a hard replace needs `profile=lambda _default: full`. The `Callable[[str], ModelProfile]` shape for `profile=` was removed.
  - The bare `openai:` prefix now means the Responses API.
  - Slimmer default extras, and the `vertexai` extra was removed.
  - `BuiltinToolCallEvent` was removed, and output-tool events were renamed.
- Minor releases list "Breaking Changes" entries even after 2.0: v2.60.0 (2026-10-22) stopped recording `RetryPromptPart`; v2.62.0 (2026-10-26) added a `ModelSettingsDeltaEvent`. Both are described as behaviour changes for message-history readers and durable workflows, not removals. **Inference:** in practice "no breaking changes in minors" means "no removals". Behaviour and message-shape changes do land in minors, so Kiln should pin a minor range and run its live suite on upgrades.
- The `direct` function signatures themselves have not changed from v1.0.0 to v2.79.0. The types they take and return have grown: `ModelRequestParameters` gained `native_tools`, tool visibility, `thinking`, `cache` and `instruction_parts`, and `ModelResponse` gained `state`, `failed_attempts` and `pricing_provider`. The one v1-era breaking note about `direct` is that `StreamedResponse` began yielding `FinalResultEvent` ([changelog v1.0.0, #2458](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/changelog.md)).
- Model-name additions and removals are non-breaking; deprecated models emit `DeprecatedModelWarning` (`exceptions.py:1595`), driven by `providers/_model_deprecations.py`.

## 3. Extension points (add or patch a provider without forking)

In order of increasing effort:

1. **Settings pass-through.** `extra_body` and `extra_headers` are supported on the OpenAI-family classes, Anthropic, Groq, HuggingFace and others (`settings.py:825-855`). Caveat: "On the models that build their own `extra_body` (Groq, and the OpenAI-derived Cerebras, OpenRouter, Snowflake and Z.AI), the model's own derived keys overwrite yours when the keys collide." Bedrock has no `extra_body`; use `bedrock_additional_model_requests_fields`.
2. **Profile override.** `profile=` on any model takes a partial `ModelProfile`/`OpenAIModelProfile` (merged) or a `Callable[[ModelProfile], ModelProfile]` (full control). `OpenAICompatibleProvider(profile=...)` takes a model-name → profile function to cover a whole gateway ([docs/models/compatible-apis.md "Model profile" and "Gateways that serve several model families"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/compatible-apis.md#model-profile)). This is how Kiln would encode per-model facts it already keeps in `ml_model_list.py`: reasoning efforts, thinking field name, JSON-schema transformer, structured-output default, document support, sampling restrictions, thinking tags.
3. **Generic OpenAI-compatible provider.** `OpenAICompatibleProvider(name, base_url, api_key, profile=..., canonical_system=..., compatible_systems=...)`. The `name` becomes `provider_name` and decides which response IDs and encrypted reasoning are sent back (compatible-apis.md "Other endpoints").
4. **HTTP-level patching.** Every `httpx2`-based provider takes `http_client=`; `create_async_httpx2_client(timeout, limits, transport=...)` keeps defaults and User-Agent ([overview.md "Configuring the HTTP client"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/overview.md)). A custom transport can rewrite requests and responses, add retries, or record traffic (VCR). Groq, Cohere and GitHub take a legacy `httpx.AsyncClient` instead.
5. **Subclass hooks for non-conforming APIs.** Override `OpenAIChatModel.validate_completion()` to repair a response before parsing, `OpenAIStreamedResponse.validate_chunks()` for streams, and `streamed_response_cls` to plug the stream subclass in ([docs/models/openai.md "Repairing non-conforming responses"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/openai.md)). `openai_include_unmapped_response_data` keeps vendor fields in `provider_details['unmapped']`.
6. **Wrap a model.** `WrapperModel` (`models/wrapper.py:99`) delegates to an inner model. The same pattern is used for instrumentation, concurrency limiting and fallback, so request and response interception needs no fork.
7. **New model class.** Subclass `Model` (implement `request`, and `request_stream` with a `StreamedResponse` whose `_get_event_iterator` feeds `_parts_manager`) and, optionally, `Provider` ([overview.md "Custom Models"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/models/overview.md#custom-models); `models/__init__.py` `StreamedResponse._get_event_iterator`). `EmbeddingModel` subclasses work the same way for embeddings ([docs/embeddings.md "Building Custom Embedding Models"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/embeddings.md)).
8. **Cost.** Set `ModelResponse.pricing_provider` to map an unknown endpoint to a genai-prices provider (`messages.py:6287+`), or use `UpdatePrices` with your own price URL (`prices.py`). Note the code comment that a provider-level cost hook does not exist yet: "We can allow some kind of hook on the provider level ... but I'm not sure how would the API look like" (`_genai_prices.py:168-170`).

Contribution policy for new providers is in [docs/contributing.md "new model rules"](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/contributing.md) (not read in detail).

## 4. Minimum dependency set for Kiln's providers

Core `pydantic-ai-slim` hard dependencies (from `pydantic_ai_slim/pyproject.toml`, matching PyPI): `anyio>=4.7.0`, `griffelib>=2.0`, `httpx2>=2.7`, `truststore>=0.10.5` (non-emscripten), `pydantic>=2.12`, `pydantic-graph==<same version>`, `opentelemetry-api>=1.28.0`, `typing-inspection>=0.4.0`, `genai-prices>=0.2.4`.

Notable: the core HTTP client is **`httpx2`**, not `httpx`. Legacy `httpx` is only pulled in by SDKs that still use it (e.g. `groq`) or the `retries` extra (`tenacity`, `httpx>=0.27`, marked `TODO(v3): remove`).

Extras needed to cover Kiln's 21 providers (see [provider-coverage.md](./provider-coverage.md)):

| Extra | Pulls | Covers Kiln providers |
|---|---|---|
| `openai` | `openai>=3.50.0,<4`, `tiktoken>=0.12.0` | openai, azure_openai, openrouter, fireworks_ai, together_ai, ollama, cerebras, cloudflare (chat and embeddings), siliconflow_cn, docker_model_runner, featherless_ai, openai_compatible, kiln_custom_registry, OpenAI/Fireworks/Together fine-tunes |
| `anthropic` | `anthropic>=1.15.0,<3` | anthropic |
| `google` | `google-genai>=2.34.0,<3` | gemini_api, vertex |
| `bedrock` | `boto3>=1.42.63,<2` | amazon_bedrock |
| `groq` | `groq>=0.25.0,<2` | groq |
| `huggingface` | `huggingface-hub>=1.3.4,<2`, `hf-xet<1.5.0` (some platforms) | huggingface |
| `typesafe` | `typesafe-sdk>=0.6.0,<1` | typesafe (only if Kiln uses Pydantic AI's decision model; Kiln already has its own adapter) |

So: `pydantic-ai-slim[openai,anthropic,google,bedrock,groq,huggingface]` (plus `typesafe` optionally). `cerebras` and `openrouter` are just aliases for the `openai` SDK floor. The `logfire` extra is not needed: instrumentation uses only `opentelemetry-api`, which is a core dependency.

Version caps to know about (from pyproject comments): provider SDKs are "capped below the next major we haven't tested (#11919)"; `google-genai<3` because 3.0 "moves the Gemini API default from `v1beta` to `v1`"; `openai>=3.50.0` (a 3.x SDK major). **Inference:** Kiln's own pins of `openai`, `anthropic`, `google-genai` and `boto3` must fit inside these ranges. Kiln's current SDK versions were not checked here (out of scope).

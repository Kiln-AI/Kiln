# X-C. Architecture and code quality of six more "call any LLM" layers

Extension of `C_architecture.md` (same methods, same metrics) to: **LangChain chat models**, **LlamaIndex LLMs**,
**Strands Agents model layer**, **Instructor**, **Vercel AI SDK for Python** (PyPI `ai`, "public beta"), and
**aisuite**.

Snapshots (shallow clones under `/home/user/src2`, Dec 2026): langchain-ai/langchain `e11ad78` (langchain-core 1.9.2,
langchain-openai 1.8.7, langchain-anthropic 1.9.0, langchain 1.5.2), langchain-ai/langchain-google `e5cf989`
(langchain-google-genai 4.5.4), langchain-ai/langchain-aws `002d47e` (langchain-aws 1.10.0), run-llama/llama_index
`abf5e30` (llama-index-core 0.14.27), strands-agents/harness-sdk `7fbb3f8` (strands-py), 567-labs/instructor `b01fff4`
(1.18.0), vercel-labs/ai-python `9ba5917`, andrewyng/aisuite `66c7890` (0.2.0, last commit 18 Sep 2026). File:line
references below are to those commits; paths are shortened to the package directory.

**Scope differs from section C.** Section C measured whole packages. Here each library is cut down to its provider
translation layer (file lists in `scripts/X_C_scopes.py`):

| Library | Translation layer measured |
|---|---|
| LangChain | langchain-core `language_models/`, `messages/` (incl. the v1 `block_translators/`), `outputs/`; `langchain_v1/langchain/chat_models` (`init_chat_model`); chat code of langchain-openai (`chat_models/`), langchain-anthropic (`chat_models.py` + helpers), langchain-google-genai (`chat_models.py` + helpers), langchain-aws (`chat_models/bedrock_converse.py` + helpers). Model-profile data files excluded. |
| LlamaIndex | `llama_index/core/llms`, `core/base/llms` (incl. `types.py`), and the four packages llama-index-llms-openai / -anthropic / -google-genai / -bedrock-converse. |
| Strands | `strands/models/*` (all providers, routing) and `strands/types/*`. |
| Instructor | `instructor/v2/*` (all real code lives there; the top-level `instructor/providers/*` files are 3-8-line re-export shims). |
| ai | `ai/providers`, `ai/models`, `ai/types`, `ai/ops`, `errors.py`, `_modelsdev.py` (agents, UI streaming, telemetry and external-harness bridges excluded). |
| aisuite | `client.py`, `provider.py`, `framework/`, `providers/`, `utils/tools.py` (agents, MCP, toolkits, tracing excluded). |

To keep the comparison fair, the same X_C scripts were also run on translation-only scopes of three of the original
libraries ("ref" rows): LiteLLM `llms/{anthropic,openai,gemini,vertex_ai,bedrock}` + `factory.py` +
`streaming_handler.py` + `main.py`; any-llm (whole package, which is already only translation); Pydantic AI
`models/`, `providers/`, `messages.py`, `direct.py`.

Scripts: `scripts/X_C_*.py`, `scripts/X_C_deps_footprint.sh` (the originals are reused by import where possible and
are unchanged). Raw outputs: `data/X_C_*.json`, `data/X_C_deps/`, `data/X_C_pylint_dup/`, `data/X_C_pyright/`
(per-run configs are kept; the large pyright JSON outputs are git-ignored like `data/C_pyright/`).

---

## Summary table

"LiteLLM (ref)" is the translation-only LiteLLM scope measured with the same scripts; its install and import numbers
are copied from section C. Bold marks a value that matters for Kiln.

| Metric | LangChain | LlamaIndex | Strands | Instructor | ai (Vercel) | aisuite | LiteLLM (ref) |
|---|---|---|---|---|---|---|---|
| Transport | official SDKs (openai, anthropic, google-genai, boto3) | official SDKs | official SDKs | official SDKs (wraps the client you pass) | official SDKs for OpenAI/Anthropic; Gemini and Bedrock **only through the hosted Vercel AI Gateway** | official SDKs | httpx (OpenAI via SDK) |
| Canonical model | pydantic `AIMessage` with provider-native content blocks; lazy v1 standard blocks (TypedDicts) | pydantic `ChatMessage` + typed blocks | Bedrock-Converse-shaped TypedDicts | none: the provider's own request/response objects | own pydantic `Message`/parts + typed stream events | OpenAI-shaped pydantic objects (OpenAI responses passed through raw) | OpenAI dicts + side-fields |
| Providers | 30 in `init_chat_model`, each a separate package | 100 `llama-index-llms-*` packages | 11 model modules (+ OpenAI-compatible base_url, LiteLLM wrapper) | 24 `from_provider` prefixes | 3 direct + models.dev OpenAI-compatible + Gateway | 28 | 199 |
| Translation SLOC (files) | 31.1 K (65) | 11.3 K (27) | 10.7 K (53) | 18.7 K (113) | 11.0 K (60) | 4.5 K (41) | 122.3 K (321) |
| Anthropic / OpenAI / Google / Bedrock SLOC | 3.6 / 7.4 / 5.4 / 4.4 K | 1.7 / 2.8 / 1.3 / 1.9 K | 1.1 / 1.6 / 0.5 / 1.5 K | 1.1 / 1.8 / 2.4 / 0.8 K | 1.3 / 2.4 / – / – | 0.3 / 0.2 / 0.8 / 0.2 K | see §2 of C |
| CC D/E/F per KSLOC | **2.51** | 1.59 | 1.87 | 0.80 | 1.82 | 0.22 | 0.94 |
| Functions CC ≥ 50 / ≥ 100 | 15 / **3** | 1 / 0 | 2 / 0 | 0 / 0 | 3 / 1 | 0 / 0 | 24 / 5 |
| Functions > 200 lines | **28** | 9 | 5 | 3 | 4 | 0 | 34 |
| MI average | 54.3 | 52.2 | 60.0 | 67.7 | 65.0 | 77.4 | 53.7 |
| Duplication, window / pylint cross-file | 15.8% / 4.9% | **33.7%** / 3.6% | 10.1% / 7.0% | 24.4% / 3.8% | 17.5% / **12.9%** | 13.2% / 7.6% | 14.9% / 2.8% |
| Provider-string compares per KLOC; model sniffs per KLOC | 1.29; 2.36 | 0; 1.15 | 0.32; 1.43 | 0; 0.14 | 0.89; 0.73 | 0.58; 0.96 | 2.60; 1.93 |
| Type checker in CI | mypy (strict on core and genai; `disallow_untyped_defs` on partners) | mypy on core only | mypy (strict-ish flags) | **ty `--error-on-warning`** | **mypy strict + ty** | none | basedpyright strict, ratchet |
| `Any` / `type: ignore` per KLOC | 25.4 / 4.3 | 37.0 / 1.0 | 29.7 / 1.4 | **67.6** / 3.7 | 29.5 / 0 | 8.9 / 0 (but 72% of functions unannotated) | 0.6 / 0 (+1.2 pyright-ignore) |
| pyright basic / strict errors per KLOC (uniform run, noisy) | 2.8 / 78 | 18.5 / 98 | 7.2 / 65 | 3.9 / 61 | **1.0 / 42** | 6.6 / **645** | 2.8 / 69 (SDK, section C) |
| Anthropic thinking signature / redacted_thinking round-trip | yes / yes | yes / **no (dropped)** | yes / **no on receive** (Anthropic provider) | n/a (raw SDK objects) | yes / **no (dropped)** | **no / no (thinking discarded)** | yes / yes |
| Gemini thought signature | yes (+ skip-validator sentinel) | yes, positional list (fragile) | yes | n/a (raw) | Gateway only | **no** | yes |
| OpenAI Responses encrypted reasoning | yes, opt-in `include` | **captured but never replayed** | yes, auto-requested when stateless | n/a | yes, opt-in `include` | no Responses API | yes |
| Bedrock reasoning signature / redactedContent | yes / yes | yes / **no** | yes / yes | n/a | Gateway only | **no / no** (text-only parsing) | yes / yes |
| Streamed tool-call args | per-chunk deltas, merged by index | cumulative re-parsed JSON per chunk | Anthropic/Bedrock deltas; OpenAI chat buffered until finish | raw SDK stream | per-chunk deltas by id | OpenAI-shaped deltas | deltas |
| Stream accumulator | `AIMessageChunk.__add__` (typed) | each chunk carries the full message so far | `process_stream` / `stream_messages` (typed dicts) | none for raw text (Partial models for structured) | `MessageHydrator` (typed) | **none** | `stream_chunk_builder` |
| Logprobs | OpenAI Chat Completions only (raw dicts) | OpenAI Chat, non-streaming only | **none** | raw SDK only | **none** | OpenAI raw passthrough only | yes |
| Embeddings / rerank | yes (per-package `Embeddings`, `init_embeddings`) / per-package compressors (e.g. `BedrockRerank`), no common API | yes (separate `llama-index-embeddings-*`) / yes (separate postprocessor packages) | no / no | no / no | `embed`/`rerank` API exists but **only the hosted Gateway implements it** | no / no | yes / yes |
| Normalised exceptions | yes (`ModelRateLimitError` etc., subclassing SDK errors) for OpenAI/Anthropic/Google; Bedrock only context overflow | no (raw SDK errors) | partial (`ModelThrottledException`, `ContextWindowOverflowException`) | instructor errors for validation; raw SDK errors otherwise | yes (`ai/errors.py`, per-provider `errors.py`) | **everything wrapped into `LLMError(str)`** | yes |
| Install, 4 providers: packages / MB | 65 / 215 | **90 / 275** | 62 / 126 | 62 / 131 | 19 / 50 (2 providers) | 37 / 88 | 60 / 271 |
| Warm import: base / 4 providers | 0.51 s / 2.33 s | 1.05 s / **2.93 s** | 0.48 s / 1.95 s | 0.02 s / 1.84 s | 0.34 s / 1.31 s (2 providers) | 0.17 s / 0.81 s | 3.8 s |
| Test functions (scoped) | 6.8 K (143 cassettes) | 1.7 K | 8.4 K | 2.3 K | 1.1 K | 0.5 K | 96 K (whole repo) |
| Windows CI | no | build-only | **full unit suite, Py 3.10-3.14** | no | no | no | smoke only |
| Coverage gate | none | 50% on changed packages | none | **99% combined, 100% statements** | none | none | Codecov, no drop |
| Actions SHA-pinned | 84% / 19% / 0% (core / google / aws repos) | 100% | 10% | 100% | 30% | 0% | 100% |

## 1. Translation approach

| | LangChain | LlamaIndex | Strands | Instructor | ai | aisuite |
|---|---|---|---|---|---|---|
| Transport | Official SDKs inside each partner package: `openai` (`langchain_openai/chat_models/base.py:49`), `anthropic`, `google-genai`, `boto3` Converse (`bedrock_converse.py:27`). | Official SDKs per integration package. | Official SDKs; Bedrock through boto3 (`strands` base dependency). | Patches the official client you pass or that `from_provider` builds (`v2/auto_client.py:95`, builders `:1446-1471`). | `openai` and `anthropic` SDKs loaded lazily (`providers/anthropic/_sdk.py`). Everything else goes through Vercel's AI Gateway HTTP protocol (`providers/ai_gateway/protocol/v3.py`, `v4.py`); model ids without a `provider:` prefix route to the Gateway by default (`README.md:77`). | Official SDKs (`providers/anthropic_provider.py:5`, etc.). |
| Internal model | `AIMessage`/`AIMessageChunk` are pydantic models whose `content` holds **provider-native** block dicts by default; `.content_blocks` lazily translates them into v1 **standard content blocks** (TypedDicts: `ReasoningContentBlock`, `ToolCall`, `ToolCallChunk`, `ServerToolCall`, `NonStandardContentBlock`, `messages/content.py:207-872`), via per-provider translators in `messages/block_translators/`. `output_version="v1"` (`language_models/chat_models.py:421`) stores the standard form in `content`. Provider-specific state rides in `extras` (e.g. `extras.signature`). | pydantic `ChatMessage` with a `blocks` list of typed blocks (`TextBlock`, `ThinkingBlock`, `ToolCallBlock`, `CitationBlock`, ..., `core/base/llms/types.py:249-1159`). Provider state goes into `ThinkingBlock.additional_information` (a free dict) and `ChatMessage.additional_kwargs`. `ThinkingBlock` has no provider tag (`types.py:1094-1117`). | TypedDicts modelled on the Bedrock Converse API (`types/streaming.py:1-6`, `types/content.py`). Reasoning is `ReasoningContentBlock{reasoningText{text, signature}, redactedContent, providerData{provider, modelId, data}}` (`types/content.py:44-86`): a provider-tagged envelope. | No canonical model. With `response_model=None` the provider's own response object comes back unchanged (`v2/core/response.py:185-186`, `v2/core/client.py:781-783`). Structured outputs are your pydantic model with `_raw_response` attached. | pydantic `Message` with typed parts (`TextPart`, `ToolCallPart`, `ReasoningPart`, `BuiltinToolCallPart`, ..., `types/messages.py:77-495`), each with a `provider_metadata` dict keyed by provider; streaming uses typed events (`types/events.py`). | OpenAI-Chat-Completions-shaped pydantic classes (`framework/message.py`, `framework/chat_completion_*.py`); `Message.reasoning_content` is a plain string (`framework/message.py:30`). The OpenAI provider returns the raw `openai` response object instead (`providers/openai_provider.py:40-52`). |
| Canonical format | provider-native + lazy standard view | own typed blocks | Bedrock Converse | provider-native | own typed parts | OpenAI Chat (mixed with raw OpenAI objects) |
| Providers | 30 keys in `init_chat_model` (`langchain_v1/langchain/chat_models/base.py:55`), each needing its own package; prefix inference for 11 families (`:546-600`, e.g. `gemini*` → `google_vertexai`). | 100 `llama-index-llms-*` packages in the monorepo. | anthropic, bedrock, gemini, litellm, llamaapi, llamacpp, mistral, ollama, openai (+ Responses), sagemaker, writer. | openai, anyscale, together, azure, azure_openai, databricks, anthropic, google, gemini, mistral, cohere, perplexity, groq, writer, bedrock, cerebras, fireworks, vertexai, generative-ai, ollama, deepseek, xai, openrouter, litellm. | openai, anthropic, typesafe directly; OpenAI-/Anthropic-compatible ids resolved through the bundled models.dev registry (`_modelsdev.py`); the rest via the Gateway. | 28 provider modules (anthropic, aws, azure, cerebras, cohere, deepseek, fireworks, gemini, google (Vertex), groq, huggingface, mistral, ollama, openai, openrouter, together, xai, ...). |

## 2. Size (radon SLOC, tests excluded) — `data/X_C_loc.json`

| | LangChain | LlamaIndex | Strands | Instructor | ai | aisuite |
|---|---|---|---|---|---|---|
| Translation layer SLOC (files) | 31,051 (65) | 11,316 (27) | 10,689 (53) | 18,663 (113) | 11,018 (60) | 4,479 (41) |
| Anthropic | 3,602 (incl. 579-line core translator) | 1,663 | 1,120 | 1,085 | 1,270 | 337 |
| OpenAI (Chat + Responses) | 7,426 (incl. 1,161-line core translator) | 2,789 | 1,573 | 1,834 | 2,442 | 201 (Chat only) |
| Gemini / Vertex | 5,438 | 1,303 | 546 | 2,432 (genai + gemini + vertexai handlers) | – (Gateway) | 800 |
| Bedrock | 4,378 | 1,925 | 1,475 | 821 | – (Gateway) | 211 |
| Rest (core, other providers) | 10,207 | 3,636 | 5,975 | 12,491 | 7,306 (incl. Gateway 2.4 K) | 2,930 |
| Context: packages that must be installed | langchain_core 40.8 K, langchain_openai 12.2 K, langchain_anthropic 5.5 K, langchain_google_genai 6.9 K, langchain_aws 24.6 K, langchain 9.6 K | llama_index.core 52.9 K + 7.7 K for the 4 integrations | strands 46.5 K | instructor 23.0 K | ai 21.7 K | aisuite 10.3 K |

Reference rows (same script): LiteLLM translation-only 122.3 K SLOC, any-llm 23.7 K, Pydantic AI models/providers/messages
53.1 K. LangChain's four providers together (20.8 K + 10.2 K shared) are the largest of the six, about a quarter of
LiteLLM's comparable scope. aisuite is tiny because it does very little (see §7).

## 3. Complexity — `data/X_C_complexity.json`, `data/X_C_complexity_top.txt`

| | LangChain | LlamaIndex | Strands | Instructor | ai | aisuite | LiteLLM ref | any-llm ref | Pydantic AI ref |
|---|---|---|---|---|---|---|---|---|---|
| Functions | 1,076 | 490 | 580 | 897 | 483 | 219 | 7,253 | 1,287 | 3,385 |
| CC D/E/F (>20) | 33/21/24 = **78** | 18 | 20 | 15 | 20 | 1 | 115 | 25 | 15 |
| D+E+F per KSLOC | **2.51** | 1.59 | 1.87 | 0.80 | 1.82 | **0.22** | 0.94 | 1.06 | 0.28 |
| CC ≥ 50 / ≥ 100 | 15 / 3 | 1 / 0 | 2 / 0 | 0 / 0 | 3 / 1 | 0 / 0 | 24 / 5 | 2 / 0 | 0 / 0 |
| Mean CC | 6.84 | 4.35 | 5.11 | 4.11 | 4.83 | 3.84 | 4.34 | 4.44 | 4.15 |
| MI average | 54.3 | 52.2 | 60.0 | 67.7 | 65.0 | 77.4 | 53.7 | 74.3 | 57.0 |
| Functions >100 / >200 lines | 80 / 28 | 27 / 9 | 19 / 5 | 24 / 3 | 17 / 4 | 3 / 0 | 152 / 34 | 20 / 1 | 24 / 1 |
| >100-line functions per KSLOC | **2.58** | 2.39 | 1.78 | 1.29 | 1.54 | 0.67 | 1.24 | 0.85 | 0.45 |
| p95 function length | 133 | 103 | 80 | 69 | 63 | 68 | 60 | 61 | 48 |

Worst functions (file:line, CC):

* LangChain: `langchain_core/messages/block_translators/openai.py:712 _convert_to_v1_from_responses._iter_blocks` (129,
  403 lines), `langchain_anthropic/chat_models.py:734 _format_messages` (118, 371 lines),
  `langchain_google_genai/chat_models.py:745 _convert_to_parts` (102, 406 lines), `langchain_core/messages/utils.py:1607
  convert_to_openai_messages` (96, 424 lines), `chat_models.py:2155 ChatAnthropic._get_request_payload` (83),
  `langchain_google_genai/chat_models.py:1871 _parse_response_candidate` (72), `bedrock_converse.py:3254
  _lc_content_to_bedrock` (65), `langchain_openai/chat_models/base.py:5708 _convert_responses_chunk_to_generation_chunk`
  (63, 383 lines). `langchain_openai/chat_models/base.py` alone is 6,090 lines.
* LlamaIndex: `llms/openai/utils.py:614 to_openai_responses_message_dict` (50), `:426 to_openai_message_dict` (48),
  `llms/anthropic/base.py:493` and `:750` (`stream_chat.gen` / `astream_chat.gen`, 42 each: the same code twice).
* Strands: `models/openai_responses.py:357 OpenAIResponsesModel.stream` (63, 257 lines),
  `models/bedrock.py:1476 _format_request_message_content` (60), `models/anthropic.py:1261 AnthropicModel.stream` (45).
* Instructor: `v2/providers/bedrock/handlers.py:331 _prepare_bedrock_converse_kwargs_internal` (40),
  `v2/dsl/iterable.py:42` (38), `v2/providers/xai/client.py:238`/`:406` (37 each, the sync/async twins of a 423-line
  `from_xai`).
* ai: `providers/openai/protocol.py:1383 _stream_responses` (**123, 518 lines**), `providers/ai_gateway/protocol/_shared.py:211
  request_options` (90), `types/events.py:280 MessageHydrator.feed` (55).
* aisuite: `providers/gemini_provider.py:86 convert_request` (30); nothing else above 19.

**Reading.** On a like-for-like (translation-only) basis LangChain has the highest density of complex and long
functions of anything measured, including LiteLLM (2.51 vs 0.94 D/E/F per KSLOC; 2.6 vs 1.2 >100-line functions per
KSLOC). Its complexity is in the cross-format converters (native ↔ v1 standard blocks ↔ OpenAI dicts), which is the
cost of its "native content plus lazy standard view" design. Instructor and aisuite are simple, but aisuite is simple
because it skips most of the hard cases. Pydantic AI remains the cleanest on this measure.

## 4. Duplication — `data/X_C_duplication.json`, `data/X_C_pylint_dup.json`

Same two proxies as section C: (a) 6-line normalised window hash (catches within-file sync/async copies), (b) pylint
`duplicate-code` (cross-file only).

| | LangChain | LlamaIndex | Strands | Instructor | ai | aisuite | LiteLLM ref | any-llm ref | Pydantic AI ref |
|---|---|---|---|---|---|---|---|---|---|
| (a) dup % | 15.8 | **33.7** | 10.1 | 24.4 | 17.5 | 13.2 | 14.9 | 15.8 | 6.3 |
| (a) cross-file only | 6.8 | 9.7 | 9.3 | 9.3 | 13.6 | 7.7 | 6.5 | 9.9 | 4.7 |
| (b) pylint cross-file % | 4.9 | 3.6 | 7.0 | 3.8 | **12.9** | 7.6 | 2.8 | 3.4 | 1.1 |

Where it sits: LlamaIndex's integrations implement every sync method and its async twin by copy (`anthropic/base.py`
496/935 normalised lines duplicated, `bedrock_converse/base.py` 413/832, `openai/base.py` 411/961), and
`core/llms/callbacks.py` has two near-identical 250-line decorators. LangChain's `language_models/chat_models.py`
(926/2,093) and `llms.py` (742/1,210) are sync/async pairs. Instructor duplicates sync/async in `v2/core/retry.py`,
`core/client.py`, `auto_client.py` and the per-provider clients. ai's cross-file duplication is the two Gateway
protocol versions (`ai_gateway/protocol/v3.py` 362/420 lines duplicated, `v4.py` 389/658).

## 5. Provider-name branching — `data/X_C_provider_branching.json`

| | LangChain | LlamaIndex | Strands | Instructor | ai | aisuite | LiteLLM ref |
|---|---|---|---|---|---|---|---|
| Provider-string comparisons | 49 (1.29/KLOC) | 0 | 5 | 0 | 11 | 3 | 348 (2.6/KLOC) |
| Longest provider `if/elif` chain | 4 (`langchain_anthropic/_compat.py:113`) | – | 1 | – | 2 | 1 | 67 (`main.py:6982`) |
| Model-name sniffs | 90 (2.36/KLOC; `bedrock_converse.py` 41) | 14 | 22 (`bedrock.py` 12) | 3 | 9 | 5 | 259 |

Every one of the six dispatches by class (one class or module per provider) or a dict of builders
(`init_chat_model` `_BUILTIN_PROVIDERS`, instructor `_PROVIDER_BUILDERS`), not by central string switches. LangChain's
provider comparisons are mostly `model_provider == "anthropic"` checks that decide whether a replayed block came from
the same provider; its model sniffs concentrate in Bedrock Converse, which keys behaviour on model-id substrings
(`bedrock_converse.py:3213-3233`, which also still carries a `TODO` in shipped code at `:3226`).

## 6. Type checking

Config and CI (from `data/X_C_ci_scan.json`, checked by hand):

* **LangChain**: langchain-core mypy `strict = true` (`libs/core/pyproject.toml:95-97`); partners only
  `disallow_untyped_defs` (`partners/openai/pyproject.toml:86-87`, `partners/anthropic/pyproject.toml:75-82`);
  langchain-google-genai `strict = true` with `disallow_any_generics = false`, `warn_return_any = false`
  (`libs/genai/pyproject.toml:127-130`); langchain-aws `disallow_untyped_defs` only (`libs/aws/pyproject.toml:86-88`).
  CI runs `make lint_package` → mypy (`.github/workflows/_lint.yml:64`, `partners/openai/Makefile:69-76`).
* **LlamaIndex**: mypy `disallow_untyped_defs` per package; CI type-checks **only llama-index-core**
  (`.github/workflows/core-typecheck.yml:24-25`). The integration packages are not type-checked in CI.
* **Strands**: mypy with `disallow_untyped_defs`, `disallow_incomplete_defs`, `warn_return_any`,
  `warn_unused_ignores`, `warn_unreachable` (`strands-py/pyproject.toml:253-270`), run in CI through `hatch fmt --check`
  → `lint-check` = `ruff check` + `mypy ./src ./tests_typing` (`.github/workflows/python-test-lint.yml:171`,
  `pyproject.toml:173-176`). Root has a pyright `standard` config (`pyproject.toml:49`) not run in CI.
* **Instructor**: Astral `ty` with `--error-on-warning`, on Python 3.10 and 3.14 and all platforms
  (`.github/workflows/ty.yml:46-67`). No mypy/pyright.
* **ai**: mypy `strict = true` with the pydantic plugin over `src`, `tests`, `examples` (`pyproject.toml:94-100`) **and**
  `ty check`, on Python 3.12-3.14 and again against minimum and latest provider SDK versions
  (`.github/workflows/ci.yml:31-32`, `:62-69`).
* **aisuite**: no type checker anywhere (no config, nothing in CI); 72% of functions lack a return annotation.

Escape hatches per KLOC (`data/X_C_type_escapes.json`):

| | LangChain | LlamaIndex | Strands | Instructor | ai | aisuite | LiteLLM ref | any-llm ref | Pydantic AI ref |
|---|---|---|---|---|---|---|---|---|---|
| `# type: ignore` | 4.28 | 0.98 | 1.43 | 3.67 | **0** | 0 | 0 | 2.06 | 0.48 |
| `# pyright: ignore` | 0 | 0 | 0 | 0 | 0 | 0 | 1.15 | 0 | 6.91 |
| `Any` references | 25.4 | 37.0 | 29.7 | **67.6** | 29.5 | 8.9 | 0.6 | 56.4 | 8.9 |
| `cast(` | 5.35 | 2.30 | 3.63 | 4.62 | 2.50 | 0 | 3.80 | 3.30 | 3.60 |
| Functions missing a return annotation | 0% | 1.6% | 1.9% | 5.2% | 0% | **72.2%** | 4.1% | 0.2% | 1.9% |

Uniform pyright run (`scripts/X_C_pyright.py`; pyright 1.1.414, Python 3.13, same settings as `C_pyright.sh`;
third-party packages from the `.venvs/X_<lib>` venvs; repo source roots in `extraPaths`). Same caveats as section C:
the counts include SDK version skew (the venvs hold the latest PyPI SDKs, e.g. google-genai 2.34 for LlamaIndex and
Strands, whose extras cap it below 3) and missing optional extras, so read only the ordering.

| | LangChain | LlamaIndex | Strands | Instructor | ai | aisuite |
|---|---|---|---|---|---|---|
| pyright **basic** errors (per KLOC) | 108 (2.8) | 225 (18.5) | 111 (7.2) | 81 (3.9) | **12 (1.0)** | 34 (6.6) |
| pyright **strict** errors (per KLOC) | 2,978 (78) | 1,201 (98) | 1,005 (65) | 1,272 (61) | **516 (42)** | 3,350 (**645**) |
| share of strict errors that are `reportUnknown*` | 72% | 64% | 75% | 72% | 87% | 87% |

Top basic-mode rules: LangChain `reportTypedDictNotRequiredAccess` 41 (TypedDict content blocks read without
`.get`); LlamaIndex `reportArgumentType` 66, `reportIndexIssue` 36 (mostly `llms/anthropic/utils.py` and
`google_genai/*`, partly SDK skew); Strands `reportTypedDictNotRequiredAccess` 102 (Bedrock-shaped TypedDicts are
`total=False`). For comparison, section C's whole-package basic/strict rates were LiteLLM SDK 2.8/69, any-llm
6.4/119, Pydantic AI 1.2/33.

## 7. Tool calling, streaming, reasoning round-trip, logprobs, usage, embeddings

### LangChain

* **Anthropic thinking.** Replay keeps `thinking` + `signature` (`langchain_anthropic/chat_models.py:890-898`) and
  `redacted_thinking` with its `data` (`:899-906`). Reasoning blocks from another provider (`reasoning`,
  `function_call` with a different `model_provider`) are skipped (`:801-806`). Streaming emits `thinking_delta` and
  `signature_delta` as content-block chunks keyed by Anthropic's block index (`:2761-2768`), and `redacted_thinking`
  arrives on `content_block_start` and is kept (`:2662-2706`). With `output_version="v1"` the standard
  `reasoning` block carries the signature in `extras.signature` and is turned back into a `thinking` block only when
  `model_provider == "anthropic"` (`_compat.py:182-189`); redacted blocks travel as `non_standard` and are unwrapped
  for Anthropic (`_compat.py:233-238`).
* **Streamed tool-call args.** Anthropic: `tool_call_chunk(index=event.index, ...)` on block start and each
  `input_json_delta` (`chat_models.py:2693`, `:2782`), so the index is the Anthropic content-block index (1 or 2 after
  a thinking block), like any-llm. This is harmless here because chunks are merged by `index` key, not list position
  (`langchain_core/messages/ai.py:673`, `utils/_merge.py:98`). OpenAI Chat: `index=rtc["index"]`
  (`langchain_openai/chat_models/base.py:585`). Gemini: `index=function_call.get("index")` is always `None` because the
  dict never has that key (`langchain_google_genai/chat_models.py:2077-2083`, with a `# type: ignore`); it works only
  because Gemini sends each function call complete in one chunk. Bedrock: `contentBlockIndex`
  (`bedrock_converse.py:2951-2982`).
* **OpenAI Responses.** Encrypted reasoning is opt-in through `include=["reasoning.encrypted_content"]`
  (`base.py:1250-1258`); with `store=False`, reasoning items are replayed only when they carry `encrypted_content`
  (`:5130-5150`, `:5253-5255`); streaming takes the encrypted payload from the `output_item.done` event only, so it is
  not duplicated by chunk merging (`:6002-6026`).
* **Gemini thought signatures.** Kept in v0/v1/Vertex locations (`_block_signature`, `chat_models.py:484-491`) and a
  legacy per-function-call map (`:202`, `:1622`). When a Gemini 3 function call has no signature (replayed or
  cross-provider history), the documented `skip_thought_signature_validator` sentinel is injected on the first
  function call of the turn (`:1241-1250`, `:1754-1766`), the same approach LiteLLM and any-llm take.
* **Bedrock Converse.** `reasoningContent.signature` and `redactedContent` are kept (`bedrock_converse.py:3236-3251`);
  unsigned reasoning is dropped unless the model is on an allow-list (`:3240-3246`); reasoning from a different provider
  is dropped (`_drop_foreign_reasoning`, `:2490-2510`).
* **Logprobs.** OpenAI Chat Completions only: `logprobs`/`top_logprobs` fields (`base.py:965-972`), returned as raw
  OpenAI dicts in `response_metadata["logprobs"]` (`:1735-1737`, `:2217-2218`). Streamed per-chunk logprobs are
  concatenated when chunks are added (verified in the venv: `merge_dicts` concatenates the `content` lists). Nothing for
  the Responses API, Gemini (no `logprob` in langchain-google-genai at all) or Bedrock.
* **Usage / cost.** `usage_metadata` with `input_token_details.cache_read`/`cache_creation` (e.g.
  `chat_models.py:3679-3698`); no cost calculation in the library (LangSmith does that).
* **Embeddings / rerank.** `Embeddings` classes per partner and `init_embeddings` (`langchain_v1/langchain/embeddings/base.py:191`);
  rerank only as per-package document compressors (e.g. `langchain_aws/document_compressors/rerank.py`), no
  provider-neutral rerank call.
* **Errors.** `langchain_core/exceptions.py:90-154` defines `ModelRateLimitError`, `ModelTimeoutError`,
  `ContextOverflowError` and so on; OpenAI, Anthropic and Google raise subclasses that also inherit the SDK's error
  (`langchain_anthropic/chat_models.py:1278-1290`). Bedrock maps only context overflow (`bedrock_converse.py:2367`).

### LlamaIndex

* **Anthropic thinking.** Non-streaming keeps the signature (`ThinkingBlock.additional_information` = the block
  minus its text, `llms/anthropic/base.py:424-433`). **`redacted_thinking` is dropped**: there is no handling for it
  anywhere in the package (no occurrence of "redacted"), so the block falls through the `if/elif` in both paths.
  Replay sends any `ThinkingBlock` with text as `thinking` with `signature=additional_information.get("signature", "")`
  (`utils.py:296-303`), so a thinking block that came from OpenAI or Gemini history is sent to Anthropic with an empty
  signature, which the API rejects; a thinking block with a signature but no text (omitted display) is not replayed.
* **Streaming.** Each streamed `ChatResponse` carries the whole message so far plus a `delta` string; tool arguments
  are re-parsed from the accumulated partial JSON on every chunk (`base.py:573-584`). Streaming usage keeps only
  input/output tokens, not cache tokens (`base.py:655-670`). OpenAI Chat streaming uses `update_tool_calls`, which reads
  only `tool_calls_delta[0]` of each chunk and assumes calls arrive one after another (`llms/openai/utils.py:1103-1118`),
  so a chunk carrying deltas for two calls loses the second.
* **OpenAI Responses.** `ResponseReasoningItem` (including `encrypted_content`) is stored in
  `ThinkingBlock.additional_information` (`responses.py:512-527`), but replay sends only `id` + `summary` and only when
  `store` is true (`utils.py:668-680`): **encrypted reasoning is never sent back**, so stateless/ZDR reasoning
  continuity is not supported.
* **Gemini.** Thought signatures go into a positional list `additional_kwargs["thought_signatures"]` aligned with
  blocks by index (`google_genai/utils.py:191-231`) and are re-attached by position on replay (`:426-432`). Function-call
  signatures are appended only if the same value is not already in the list (`:224-231`), which can shift positions.
  No skip-validator sentinel for history without signatures.
* **Bedrock Converse.** Signature kept (`bedrock_converse/base.py:439-450`; streaming `:565-572`); `redactedContent` is
  dropped in both paths although the comment says it is "stored" (`:566-567`); streaming concatenates all reasoning text
  and signatures of a turn into one block (`:557-572`); replay drops a `ThinkingBlock` with empty text
  (`utils.py:416-429`).
* **Logprobs.** Typed `LogProb` and `ChatResponse.logprobs` exist (`core/base/llms/types.py:1273-1288`); only
  llama-index-llms-openai fills them, and only for non-streaming calls (`llms/openai/base.py:518-521`; the streaming
  generator `:531-611` never sets them).
* **Embeddings / rerank.** Separate packages (`llama-index-embeddings-openai`, `-bedrock`, `-google-genai`; rerankers as
  `llama-index-postprocessor-*-rerank`, e.g. bedrock, cohere, google). Errors are the raw SDK exceptions.

### Strands Agents

* **Standalone use.** `Model.stream()` is a public abstract async generator (`models/model.py:354-407`) and the
  docstring allows calling it without an Agent (`agent_metadata` is "None when the model is streamed directly without
  an agent", `:392-393`). It yields raw Bedrock-shaped `StreamEvent` dicts. The accumulation into a `Message`
  (`process_stream`, `event_loop/streaming.py:450`) and the history normalisation that strips foreign reasoning
  (`ModelProxy`, `models/_model_proxy.py:1-17`, `:245-275`) live outside the model; `event_loop.streaming.stream_messages(model, ...)`
  (`streaming.py:550`) runs both without an `Agent`, but it is in the event-loop module rather than a documented
  standalone API. So: usable standalone, with some reaching into internals for the same behaviour the Agent gets.
* **Reasoning design.** Reasoning blocks carry `providerData.provider` ("anthropic", "google", "openai_responses");
  the proxy sends a tagged block as-is only to a model whose `reasoning_provider` matches, and as plain text otherwise
  (`_model_proxy.py:256-275`). This is the closest of the six to Pydantic AI's cross-provider replay rules.
* **Anthropic.** Replay keeps signature and redacted data (`models/anthropic.py:474-490`); `signature_delta` is tagged
  with providerData (`:1119-1133`). But **an incoming `redacted_thinking` block is lost**: `content_block_start` for any
  non-`tool_use` block becomes an empty start event (`:1113`) and there is no delta for redacted data. Usage includes
  cache read/write (`:75-90`).
* **OpenAI.** Chat Completions buffers tool-call deltas by index until `finish_reason` and only then emits them
  (`models/openai.py:848-866`): correct, but tool arguments are not streamed live. Responses: when the request is
  stateless, `reasoning.encrypted_content` is added to `include` automatically (`openai_responses.py:719-725`) and the
  encrypted item is replayed (`:1192-1194`).
* **Gemini.** Thought signatures on reasoning text and on `toolUse.reasoningSignature` round-trip
  (`models/gemini.py:255-284`), including signatures that arrive on parts without text (`:783-811`).
* **Bedrock.** Claude reasoning tagged (`bedrock.py:1189-1199`); blocks the target model would reject are dropped by
  explicit rules (`:1201-1222`); `redactedContent` kept (`:1582-1583`, `:2152-2155`).
* **Logprobs, embeddings, rerank.** None (only a `logprobs` pass-through option for llama.cpp, `models/llamacpp.py:489-490`).
  Errors: `ModelThrottledException`, `ContextWindowOverflowException` (`types/exceptions.py:41-58`); other errors are
  raw SDK errors. Cost: optional `cost-estimator` plugin using genai-prices (`vended_plugins/cost_estimator/plugin.py`).

### Instructor

* **What it normalises.** The request side only: `from_provider("anthropic/...")` builds the native client, and each
  handler maps OpenAI-style kwargs (system messages to Anthropic `system`, `anthropic/handlers.py:361-375`;
  `max_tokens`/`temperature`/`stop` into Bedrock `inferenceConfig` and OpenAI image parts into Converse content,
  `bedrock/handlers.py:273-372`). The response side is normalised **only for structured output**: with
  `response_model=None` the raw provider object is returned (`v2/core/response.py:185-186`, `v2/core/client.py:781-783`),
  so plain text, tool calls, streaming and reasoning all come back in each provider's own shape. Streaming is normalised
  only as `Partial[...]`/`Iterable[...]` of your pydantic model.
* **Reasoning.** Not modelled. The only thinking-related logic switches tool forcing to `tool_choice: auto` when
  Anthropic thinking is on (`anthropic/handlers.py:404-417`), and maps a few Bedrock/Gemini thinking params.
* **Logprobs, embeddings, rerank.** None (no `logprob` in `instructor/v2`; "embedding" occurs only in the CLI's price
  table, `cli/usage.py:76-78`).
* Instructor is a structured-output layer on top of SDKs (or on top of LiteLLM: `litellm` is one of its providers),
  not a replacement for a provider-translation layer.

### ai (Vercel AI SDK for Python)

* **Anthropic.** Replay sends a `ReasoningPart` as `thinking` only when its `provider_metadata["anthropic"]` holds a
  signature (`providers/anthropic/protocol.py:259-273`), so foreign reasoning is skipped by construction. Streaming
  buffers `signature_delta` per block and attaches it at `ReasoningEnd` (`:737`, `:790-794`, `:815-823`). **`redacted_thinking`
  is not handled** (no case for it on `content_block_start`, no occurrence of "redacted" in the provider). Usage
  includes cache read tokens (`:888-896`).
* **OpenAI.** Separate Chat Completions and Responses protocols (`openai/protocol.py:754`, `:2079`). Responses keeps
  `encrypted_content` in part metadata (`:1514`) and replays it (`:1064-1077`); the `include` must be requested by the
  caller (`:503-505`). Chat tool deltas are keyed by `tc.index`. `_stream_responses` is a single 518-line function with
  CC 123 (`:1383`).
* **Gemini and Bedrock**: no direct providers. They are reachable only through the hosted AI Gateway (Vercel account,
  `AI_GATEWAY_API_KEY` or Vercel OIDC), so translation for them happens on Vercel's servers, not in this library.
* **Stream accumulator**: typed `MessageHydrator` (`types/events.py:257-280`).
* **Logprobs**: none anywhere. **Embeddings / rerank**: `ai.embed`/`ai.rerank` exist (`ops/embeddings.py`,
  `ops/reranking.py`), but the base protocol raises `NotImplementedError` (`providers/base.py:246-287`) and only the
  Gateway protocol implements them (`ai_gateway/protocol/v4.py:637`, `:751`).
* Public beta (`README.md:6`; classifier "Development Status :: 4 - Beta").

### aisuite

* **Anthropic**: thinking deltas are explicitly discarded in streaming ("Returns None for ... thinking deltas",
  `providers/anthropic_provider.py:62-71`, `:98-123`), and the non-streaming converter builds only text and `tool_use`.
  Reasoning is recognised only as `<think>...</think>` text (`client.py:219-245`). Extended thinking with tool use cannot
  round-trip.
* **Bedrock**: no streaming (the base class raises `LLMError`, `provider.py:46-56`); async runs the sync call in a
  thread (`provider.py:36-44`); the response parser reads `content[0]["text"]` (`providers/aws_provider.py:180-182`), so
  a response that starts with a `reasoningContent` block would raise `KeyError` (code reading, not executed).
* **Gemini**: no thought-signature handling anywhere, so Gemini 3 multi-turn tool use is expected to be rejected
  (inferred from the API's documented requirement; not tested).
* **OpenAI**: Chat Completions only; the raw `openai` response is returned (logprobs pass through for OpenAI only), and
  every exception is re-raised as `LLMError(f"An error occurred: {e}")` (`providers/openai_provider.py:40-52`), losing the
  exception type that retry logic needs.
* **Streaming accumulator, embeddings, rerank**: none.
* **Dependencies**: `openai ^1.107` (< 2) and `anthropic >=0.40,<1.0` (`pyproject.toml:12`, `:28`). The resolver
  installed openai 1.109 and anthropic 0.125, two majors behind current SDKs; Kiln's lock has openai 2.41.

## 8. Dependency footprint — `data/X_C_deps_footprint.json`, `data/X_C_deps/*`, `data/X_C_importtime_summary.json`

Fresh `uv venv --python 3.13` per library under `.venvs/X_<lib>`, `uv pip install`, same timing method as section C
(cold = first import in that venv, warm = median of 5). Several import rows share a venv, so only the first row's
"cold" is a true cold start; the later rows reuse `.pyc` files for shared modules. Size is measured right after
install.

| Target (versions installed) | Packages | site-packages | Import | Cold | Warm | Modules | Heaviest by import self-time / notable deps |
|---|---|---|---|---|---|---|---|
| LangChain: langchain-core 1.8.5, -openai 1.8.5, -anthropic 1.7.13, -google-genai 4.5.3, -aws 1.10.0, langchain 1.5.2 | 65 | 215 MB | `langchain_core.language_models` | 1.24 s | **0.51 s** | 806 | **langsmith is a mandatory dependency** of langchain-core (0.14 s of import); `langchain` pulls in langgraph, numpy, zstandard |
| | | | 4 chat classes | – | 2.33 s | 4,985 | anthropic 0.66 s, google 0.20 s, openai 0.19 s |
| | | | `init_chat_model` | – | 0.55 s | 809 | partner packages imported lazily on first use |
| LlamaIndex: core 0.14.26 + 4 llms packages | **90** | **275 MB** | `llama_index.core.llms` | 2.65 s | **1.05 s** | 1,309 | sqlalchemy (0.13 s), llama-index-workflows, numpy, nltk, networkx, pillow, griffe, banks, tiktoken |
| | | | 4 provider classes | – | **2.93 s** | 5,345 | anthropic 0.72 s, google 0.33 s, openai 0.31 s |
| Strands 1.68.0 `[anthropic,openai,gemini]` | 62 | 126 MB | `strands.models.bedrock` | 1.30 s | 0.48 s | 946 | mcp, starlette, uvicorn, opentelemetry-sdk, watchdog, jsonschema are base deps |
| | | | 4 model classes | – | 1.95 s | 4,868 | anthropic 0.64 s |
| Instructor 1.18.0 `[anthropic,google-genai,bedrock]` | 62 | 131 MB | `import instructor` | 0.02 s | 0.02 s | 49 | fully lazy package `__init__` |
| | | | `from_provider` + 4 handlers + 4 SDKs | – | 1.84 s | 4,022 | anthropic 0.50 s; base deps include aiohttp, rich, typer, jinja2, requests; **the `anthropic` extra pins `anthropic==2.3.0` exactly** (`pyproject.toml:89`) |
| ai 0.10.1 `[anthropic,openai]` | **19** | **50 MB** | `import ai` | 0.62 s | 0.34 s | 435 | modelsdotdev, httpx2 |
| | | | + both provider SDKs | – | 1.31 s | 3,388 | anthropic 0.54 s (Gemini/Bedrock need no SDK: Gateway) |
| aisuite 0.2.0 `[anthropic,openai,gemini,aws]` | 37 | 88 MB | `import aisuite` | 0.44 s | 0.17 s | 326 | old SDK majors (openai 1.109, anthropic 0.125) |
| | | | 4 provider modules | – | 0.81 s | 2,327 | |

Section C for comparison: litellm 60 packages / 271 MB / 3.8 s warm; any-llm with 4 extras 53 / 125 MB / 1.8 s;
pydantic-ai-slim with 4 extras 46 / 131 MB / 3.0 s (0.6 s base). The resolver's mirror lagged PyPI by a few days
(langchain-core 1.8.5 installed vs 1.9.2 at HEAD; llama-index-core 0.14.26 vs 0.14.27).

## 9. Tests and CI — `data/X_C_ci_scan.json`, `data/X_C_tests_scan.json`

| | LangChain (3 repos) | LlamaIndex | Strands | Instructor | ai | aisuite |
|---|---|---|---|---|---|---|
| Test functions (scoped dirs) | 6,837 (core whole + 4 partners + langchain_v1 + standard-tests) | 1,669 (core + 4 llms) | 8,439 (strands-py unit + integ) | 2,335 | 1,120 | 506 |
| Recorded HTTP | 143 cassette files (`.yaml.gz`, partners/openai, anthropic, groq, ollama, langchain_v1) | none found | none | none | none | none |
| Live provider tests | Daily scheduled integration run (`integration_tests.yml:57-58`), keys for OpenAI, Azure, Google, Anthropic; langchain-google and -aws have their own integration workflows with `GOOGLE_API_KEY` / AWS keys | none visible in workflows | `python-integration-test.yml` on `pull_request_target` with an AWS role (provider keys not visible in the workflow) | provider jobs with `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY` (`test.yml:117-130`) | none | none (`pytest -m "not integration"`) |
| OS matrix | ubuntu only (`_test.yml:31`, `_lint.yml:37`) | tests ubuntu; **Windows only builds and installs the wheel** (`build_package.yml:16-39`) | **ubuntu + Windows for Python 3.10-3.14, macOS 3.14** (`python-test-lint.yml:19-54`) | ubuntu | ubuntu, Python 3.12-3.14 | ubuntu, Python 3.10-3.12 |
| Type check in CI | mypy (§6) | mypy, core only | mypy | ty | mypy strict + ty | none |
| Coverage gate | none found | `--cov-fail-under=50` on changed packages (`coverage_check.yml:10`, `:46`) | none (coverage reported only) | **`--fail-under=99` combined plus a 100% statement check** (`test.yml:113-115`) | none | none |
| Actions SHA-pinned | 84% (langchain), 19% (langchain-google), 0% (langchain-aws) | 100% | 10% | 100% | 30% | 0% |
| Lockfile | none at root; per-package `uv.lock` | `uv.lock` | none at root | `uv.lock` | `uv.lock` | `poetry.lock` |
| Other | CODEOWNERS, dependabot | CodeQL, zizmor, renovate + dependabot, SECURITY.md | dependency-review action, CODEOWNERS, SECURITY.md; Rust/TS/Python monorepo with 61 workflows | mutation testing workflow, secret scan | `uv publish` with OIDC | black + pytest only |

Strands is the only one of the twelve libraries studied (with section C) that runs its full unit suite on Windows
across all supported Python versions. PyPI provenance and release-pipeline details for these packages are covered by
the section-D data (`data/X_D_raw_pypi_provenance.json`, `data/X_D_raw_release_workflows.txt`), not repeated here.

## 10. Fit for Kiln

Kiln today: `litellm.acompletion` for chat, tools, structured output and reasoning across 21 providers (several of
them OpenAI-compatible endpoints); streaming plus `stream_chunk_builder`; logprobs with `top_logprobs`; `aembedding`;
`arerank`; `CustomLogger` callbacks; LiteLLM exception classes for retry classification; LiteLLM's `ModelResponse`
types used as Kiln's internal model in about 50 places (`data/kiln_usage_and_coverage.md`).

**LangChain.** The broadest serious option after LiteLLM, and the only one of the six with a normalised exception
hierarchy, embeddings via `init_embeddings`, and reasoning round-trips that hold up for Anthropic (including redacted
thinking), Gemini 3 and Bedrock. Against it: it is the most complex code measured (2.5 complex functions per KSLOC,
three CC ≥ 100 converters, 28 functions over 200 lines in the translation layer), each provider is a separately
versioned package from three repos with different CI quality (langchain-aws: 0% SHA-pinned actions, mypy without
strict), langsmith is a hard dependency, logprobs exist only for OpenAI Chat Completions and are raw dicts, there is no
common rerank API, and the default message content is provider-native, so Kiln would need to adopt v1 standard blocks
(`output_version="v1"`) to get a provider-neutral internal model. Replacing LiteLLM types with LangChain message types
would be at least as large a migration as any other option, and would add a framework dependency. Not recommended as
the core layer.

**LlamaIndex.** Typed blocks are a reasonable internal model, but the integrations are lossy where Kiln needs them:
Anthropic `redacted_thinking` and Bedrock `redactedContent` are dropped, OpenAI Responses encrypted reasoning is never
replayed, foreign thinking blocks are sent to Anthropic with an empty signature, Gemini signatures ride in a
positional list, and logprobs work only for non-streaming OpenAI. The heaviest install (90 packages, 275 MB, about
1 s just for `llama_index.core.llms`), a third of the translation code duplicated as sync/async copies, and no type
checking of integration packages in CI. Not a fit.

**Strands.** The best-designed reasoning model of the six (provider-tagged `providerData`, explicit replay and drop
rules, automatic encrypted reasoning for stateless Responses, Gemini signatures) and the best Windows CI of all twelve
libraries studied. But it has no logprobs, embeddings or rerank, it drops incoming Anthropic redacted thinking on the
direct Anthropic provider, its Chat Completions path buffers tool calls rather than streaming them, the canonical
format is Bedrock-shaped TypedDicts (not typed objects), and getting the agent-equivalent behaviour without an
`Agent` means calling `event_loop.streaming.stream_messages`. The base install drags in MCP, Starlette, Uvicorn and the
OpenTelemetry SDK. Worth borrowing design ideas from; not a drop-in for Kiln's needs.

**Instructor.** Not a provider-translation layer: outside structured output it hands back each provider's native
response and stream, so Kiln would still have to translate text, tool calls, reasoning, usage and streams per provider
itself. No logprobs, embeddings or rerank. Its CI is strong (ty with `--error-on-warning`, 99%/100% coverage gates,
100% SHA-pinned actions), but it pins `anthropic==2.3.0` exactly in its extra, which would constrain Kiln's SDK
upgrades. At most an optional structured-output helper on top of whatever layer Kiln uses (it already supports LiteLLM
as a provider).

**ai (Vercel).** The cleanest typing of the six (mypy strict plus ty, no `type: ignore`, lowest pyright error rate) and
the smallest install (19 packages, 50 MB) with a typed part model and stream hydrator. But it is a public beta, has only
OpenAI-compatible and Anthropic-compatible providers directly, and routes Gemini, Bedrock, Vertex, embeddings and rerank
through Vercel's hosted AI Gateway, which is not acceptable for a local-first desktop app whose users bring their own
keys for 21 providers. No logprobs; Anthropic redacted thinking is dropped. Not a fit today; worth re-checking if direct
Gemini and Bedrock providers land.

**aisuite.** The smallest and simplest (4.5 K SLOC, CC D/E/F 0.22 per KSLOC), but because it does little: Anthropic
thinking is discarded, Gemini thought signatures and Bedrock reasoning are not handled, Bedrock has no streaming, there
is no stream accumulator, embeddings, rerank or type checking (72% of functions unannotated, 645 strict pyright errors
per KLOC), all errors collapse into `LLMError(str)`, the SDK pins are two majors old (openai < 2 conflicts with Kiln's
lock), and the last commit is from September 2026. Not a fit.

**Overall.** None of the six beats the section-C shortlist for Kiln's requirements. On reasoning round-trips, Strands
and LangChain are at Pydantic AI's level for most cases; none of them covers logprobs + embeddings + rerank + 21
providers the way LiteLLM does, and only LangChain comes close on breadth, at the cost of the most complex code measured
and a framework dependency.

## Measurement limits

* Scopes are judgement calls (`scripts/X_C_scopes.py`); LangChain's includes all of `langchain_core/messages`
  (e.g. `trim_messages`), which adds generic message utilities to its numbers.
* Translation-behaviour claims come from reading the code at the cited lines; nothing in §7 was run against live
  APIs. The aisuite Bedrock `KeyError` and the Gemini 3 rejection are inferences from the code and API docs.
* pyright counts include SDK version skew and missing extras (§6). Import times were measured on the same machine as
  section C, but under different background load, so treat sub-100 ms differences as noise.
* Test counts use different scopes per library (LangChain's include all of langchain-core's tests) and are not
  comparable to section C's whole-repo counts.

# Provider- and model-specific branches and hacks

Every place Kiln branches on provider or model, or tweaks the request for one, in non-test code. Reasons come from the code comment at the line, or from the introducing commit (`git log -S"<string>" --reverse`). Commit `56f94431b` (2025-05-16, "tweak design") is the oldest commit in this clone's history, so "56f94431b" means "existed before history starts; no recorded reason".

Repo at `db575fa0f`. `core/` = `libs/core/kiln_ai/`. Counts of model-list flags are over non-deprecated provider entries of `built_in_models` (computed by loading `ml_model_list` in this checkout).

Classification: **keep** = Kiln-side and adapter-neutral; **port** = a new adapter must reproduce the effect (maybe differently); **remove** = exists only because of a LiteLLM bug or LiteLLM's interface; re-test before deleting. "Cap" = capability-list number.

## 1. Request building in `LiteLlmAdapter.build_extra_body` (`core/adapters/model_adapters/litellm_adapter.py:787-917`)

The author's own note at `:788-790`: "Don't love having this logic here … Should figure out how I want to isolate this sort of logic so it's config driven and can be overridden".

| # | Line | Branch | What it sends | Reason (source) | Class | Cap |
|---|---|---|---|---|---|---|
| H1 | 795-799 | `"thinking_level" in run_config.model_fields_set` | falls back to `provider.default_thinking_level` | Legacy run configs without the field (comment). A de facto version check on run configs. | keep | 3 |
| H2 | 801-805 | `provider.available_thinking_levels is None` | skip | "stale configs may still have one set" | keep | 3 |
| H3 | 807-811 | `provider == openrouter and provider.openrouter_reasoning_object` (61 entries) | `reasoning: {effort}` instead of `reasoning_effort` | OpenRouter reasoning-object format for Anthropic models (comment; commit `4df39ea27` 2026-02-27). Also used to dodge a LiteLLM rewrite: "LiteLLM rewrites reasoning_effort="max" to "xhigh" for OpenRouter, so the effort goes in the reasoning object" (`ml_model_list.py:12842-12844`, commit `911c9b3bb`). | port | 3 |
| H4 | 812-820 | `provider == anthropic and thinking_level == "none"` | omit `reasoning_effort` | "passing it makes litellm map thinking to None and then crash. Omitting reasoning_effort disables extended thinking, which also frees temperature from the temperature=1 requirement" (comment; commit `57fbcd4b4` 2026-06-18). | remove the LiteLLM crash workaround, port the "none = no thinking param" mapping | 3, 6 |
| H5 | 822 | default | `reasoning_effort: <level>` | LiteLLM translates per provider. | port | 3 |
| H6 | 823-834 | `provider == anthropic and provider.anthropic_summarized_thinking` (9 entries) | `thinking: {type: adaptive, display: summarized}` | "Opus 4.7/4.8 default thinking display to "omitted", returning empty thinking text. Request the summary so reasoning is surfaced" (comment; commit `57fbcd4b4`). | port | 4 |
| H7 | 836-840 | `provider.require_openrouter_reasoning` (13 entries) | `reasoning: {exclude: false}` | Make OpenRouter return reasoning (link to OpenRouter docs). 56f94431b. | port | 4 |
| H8 | 842-845 | `provider.gemini_reasoning_enabled` (14 gemini_api, 13 vertex, 14 openrouter) | `reasoning: {enabled: true}` | commit `a3805873e` (2025-07-18) "fix: missing reasoning in gemini models", no body. Sent to the native Gemini/Vertex routes too, where LiteLLM must translate or drop it; not verified which. | port (re-test per route) | 4 |
| H9 | 847-849 | `provider == openrouter` | `usage: {include: true}` | Cost (comment; commit `56b3d2d2e` 2025-06-28 "Fix cost for openrouter"). | port | 13 |
| H10 | 851-872 | `provider == openrouter` and model id lacks `:floor`/`:nitro` (`OPENROUTER_ROUTING_SUFFIXES`, `:86-87`) | `provider.order = [fireworks, parasail, together, deepinfra, novita, groq, amazon-bedrock, azure, nebius]` | Deterministic routing (commit `7a163743b` 2025-11-03, #767); suffix skip in `51bc073f8` (2026-10-31) because "an explicit order would override the price/throughput sorting they ask for". | keep (provider policy; must be expressible in each adapter) | — |
| H11 | 874-875 | `provider.anthropic_extended_thinking` | `thinking: {type: enabled, budget_tokens: 4000}` | 56f94431b. Only set on one entry, which is deprecated (`ml_model_list.py:3910`). | remove (dead) | 3 |
| H12 | 877-883 | `provider.r1_openrouter_options` (7 entries) | `provider.require_parameters=True`, `order=[fireworks, together]`, `ignore=[deepinfra]` | "Prefer R1 providers with reasonable perf/quants", "R1 providers with unreasonable quants" (comments). 56f94431b. | port (keep as data) | 3, 4 |
| H13 | 885-893 | `provider.logprobs_openrouter_options` (3) and `top_logprobs` set | `require_parameters=True`, `ignore=[deepinfra]` | "DeepInfra silently fails to return logprobs consistently" (comment). | port | 12 |
| H14 | 895-897 | `provider.openrouter_skip_required_parameters` | `require_parameters=False` | "R1 14/8/1.5B fail with this param". Only on 3 deprecated entries (`ml_model_list.py:8307,8357,8445`). | remove (dead) | — |
| H15 | 899-901 | `provider.siliconflow_enable_thinking is not None` (4) | `enable_thinking: bool` | SiliconFlow's bool flag for Qwen3/Hunyuan (`ml_model_list.py:518-521`, commit `deefcb383` 2025-08-09). | port | 3 |
| H16 | 903-905 | `provider == openai` | `store: false` | "Responses stores requests for 30 days by default; Kiln opts out on both endpoints." Commit `6419e862e` (2026-11-04): needed "because … LiteLLM picks the endpoint per call". Not sent to OpenRouter, Azure, openai_compatible. | port (data-retention policy) | — |
| H17 | 907-912 | `provider.openai_reasoning_summary` (14 OpenAI entries) and the user's `open_ai_reasoning_summaries` setting | `reasoning_summary: <mode>` | LiteLLM routes the call to `/v1/responses` as `reasoning.summary` (comment; commit `738fd3a47`). | port | 4 |
| H18 | 914-915 | any `provider_options` | `provider: {...}` | OpenRouter provider-routing object. | port | — |

Latent bug noted while reading: `extra_body["reasoning"]` is assigned at H3, H7 and H8 in turn, so an entry with `openrouter_reasoning_object` and either `require_openrouter_reasoning` or `gemini_reasoning_enabled` would lose its effort. No non-deprecated entry combines them today (checked by script).

## 2. Request building in `build_completion_kwargs` and helpers (`litellm_adapter.py`)

| # | Line | Branch | Effect | Reason | Class | Cap |
|---|---|---|---|---|---|---|
| H19 | 978 | `ensure_ollama_tags_fresh(provider.name)` | Refreshes the installed Ollama tag cache so `get_litellm_provider_info` can pick the installed variant (`core/utils/litellm.py:150-156`, `ollama_model_aliases`). | keep | — |
| H20 | 986-987 | always | sends `temperature` and `top_p` (defaults 1.0) | Relies on `drop_params` to remove them for models that reject them. | port | 6, 8 |
| H21 | 997-1003 | `automatic_prompt_caching` | `cache_control_injection_points=[{"location":"message","index":-1}]` | LiteLLM's `AnthropicCacheControlHook` (comment). | port | 7 |
| H22 | 1011-1024 | `provider.temp_top_p_exclusive` (14 entries, all native `anthropic`) | delete whichever of `top_p`/`temperature` is 1.0; raise if both custom | "Claude Opus 4.1 and Sonnet 4.5, where we can only specify top_p or temp, not both" (comment; commit `713dca5eb` 2025-09-29). Not set on the OpenRouter/Bedrock/Vertex Claude entries. | keep (Kiln policy) / port the flag | 6 |
| H23 | 1047-1052 | `provider.litellm_allowed_openai_params` (3 OpenRouter, 1 Fireworks) | `allowed_openai_params` | LiteLLM's `drop_params` drops `reasoning_effort` for models missing from its cost map (`ml_model_list.py:498-503`, `:6650`; commit `c773ca2e2`). | remove | 8 |
| H24 | 1057-1058 | `provider == cerebras` | `strip_assistant_fields_for_cerebras` drops `reasoning_content`, `provider_specific_fields` from prior assistant turns (`:89-112`) | "Cerebras validates assistant messages strictly and rejects the reasoning fields LiteLLM attaches to responses from reasoning models" (comment; commit `e285d8840` 2026-10-01: "broke every multi-turn flow"). | port (each adapter must not echo reasoning fields Cerebras rejects) | 5 |
| H25 | 162-170, 1132 | every user tool | adds `strict: false` unless set | "OpenAI's Responses API … treats a function tool as strict unless told otherwise … the model invents values" (comment; commit `7b23d5f3e` 2026-10-19, which adds "LiteLLM drops the key for Anthropic, Gemini/Vertex and Fireworks, and Bedrock Converse only forwards strict when true"). | port | 11 |
| H26 | 191-243, 1054-1056 | assistant tool calls whose arguments are not a JSON object | replaced by `"{}"` before sending | "some providers (e.g. Anthropic, Gemini) need every tool call in the history to be a JSON object and fail the next request otherwise" (docstring; commit `725b34025`). | keep (neutral pre-send sanitizer) | 11 |
| H27 | 714-726 | `StructuredOutputMode.default` and provider `ollama` / `docker_model_runner` | `json_schema` | "Ollama added json_schema to all models" (comment, 56f94431b); DMR "uses OpenAI-compatible API with JSON schema support" (`64eb5f3c1`). | keep | 10 |
| H28 | 722-726 | `default` mode on other providers | forced `task_response` tool call, `strict = (provider == openai)` | "Default to function calling -- it's older … Strict isn't widely supported yet" (comment). | keep | 10 |
| H29 | 739-746 | `json_schema` mode, all providers | `close_object_schemas(strict=True)`, `strip_numeric_bounds` | Claude via OpenRouter maps to Anthropic `output_config.format.schema`, which 400s on numeric bounds (comment; commit `4c4cca3b1`, #1549). | keep (applies to the wire schema for all adapters) | 10 |
| H30 | 757-764 | tool-call structured output | `close_object_schemas(strict=strict)` | "OpenAI requires this for some models" (comment). | keep | 10 |

## 3. Provider mapping and connection (`core/utils/litellm.py`, `core/adapters/provider_tools.py`)

| # | Line | Branch | Reason | Class |
|---|---|---|---|---|
| H31 | `utils/litellm.py:98-101` | Ollama → `openai/` + `/v1` base URL (`provider_tools.py:704-717`) | "We don't let litellm use the Ollama API and muck with our requests … want lower level control" for `json_schema`. | port |
| H32 | `utils/litellm.py:102-105` | Docker Model Runner → `openai/` | Same reason as Ollama. | port |
| H33 | `utils/litellm.py:126-128` | Cloudflare → `openai/` + account URL + `cf-aig-gateway-id` header (`provider_tools.py:618-640`) | "LiteLLM's built-in cloudflare/ provider drops most request params and the gateway header" (comment; commit `d222f506f` 2026-09-28). | port |
| H34 | `utils/litellm.py:124-125,129-134` | SiliconFlow, openai_compatible, custom registry, fine-tune → `openai/` | OpenAI-compatible hosts. | port |
| H35 | `utils/litellm.py:135-136`, `provider_tools.py:832-835` | TypeSafe raises: "TypeSafe AI models do not run through LiteLLM" | Served by `JevAdapter`. | keep |
| H36 | `provider_tools.py:655-667,668-679,782-793` | OpenRouter, SiliconFlow, Featherless: `HTTP-Referer` and `X-Title` headers | Attribution ("Featherless recommends these headers", `:784-785`). | port |
| H37 | `provider_tools.py:700-701` | Bedrock region hard-coded `us-west-2` | "The only region that's widely supported for bedrock". 56f94431b. | port |
| H38 | `provider_tools.py:767` | Azure `api_version="2025-02-01-preview"` | none given | port |
| H39 | `provider_tools.py:714-716,727-728,818-819` | placeholder `api_key` for Ollama/DMR/openai_compatible | "LiteLLM errors without an api_key" | remove (re-test; the OpenAI SDK also errors without a key, `provider_api.py:2505`) |
| H40 | `provider_tools.py:364-369` | Vertex fine-tunes: model id `openai/<endpoint_id>` | "LiteLLM tries to infer which to use. This works on current LiteLLM version." | port |
| H41 | `provider_tools.py:374-381` | Legacy fine-tunes without `structured_output_mode`: OpenAI → `json_schema`, others → `json_mode` | Legacy fallback (comment). | keep |
| H42 | `provider_tools.py:271-285` | Legacy `provider::model` ids: strip prefix because "litellm only needs the bare model id (it builds "openai/<model_id>")" | port (neutral parsing, LiteLLM framing) |

## 4. Embeddings, rerank and extraction

| # | Line | Branch | Reason | Class | Cap |
|---|---|---|---|---|---|
| H43 | `core/adapters/ml_embedding_model_list.py:9-22` | OpenRouter embedding slug `openrouter/…` → `openai/…` | "temporary workaround until LiteLLM supports OpenRouter embeddings natively" (commit `d48a1fca4` 2025-11-11) | remove | 1 |
| H44 | `core/adapters/embedding/litellm_embedding_adapter.py:166-169` | OpenRouter: `encoding_format="float"` | "OpenRouter rejects encoding_format=None … we cannot set it for all providers, because the other ones fail if it is set" (commit `eedba9b9e` 2026-03-13) | port | 1 |
| H45 | `litellm_embedding_adapter.py:24-28` | batch ≤ 100 | "some providers impose lower limits that LiteLLM does not know about … Gemini … 100" | keep | 1 |
| H46 | `ml_embedding_model_list.py` 9 entries "litellm rejecting - but model itself supports it" (e.g. `:164`), 8 citing `github.com/BerriAI/litellm/issues/11940` (e.g. `:293-294`) | `supports_custom_dimensions=False` although the model supports custom dimensions | LiteLLM rejects `dimensions` for these (commit `72fa9c974` 2025-10-01) | remove (re-enable dimensions after testing a new adapter) | 1 |
| H47 | `core/adapters/extractors/litellm_extractor.py:75-98` | OpenRouter audio → `input_audio`, video → `video_url` | "OpenRouter rejects the generic `file` block for audio and video" (commit `5c8e4d57a` 2026-06-10) | port | 2 |
| H48 | `litellm_extractor.py:219-235` | `provider.multimodal_requires_pdf_as_image` (89 OpenRouter, 15 Ollama, 7 Fireworks, 5 SiliconFlow, 4 Together, 2 OpenAI entries) | render each PDF page to PNG before sending (commit `99a329254` 2025-09-30) | keep | 2 |
| H49 | `litellm_extractor.py:391-400` | every PDF split page by page | Kiln-side, cached per page. | keep | 2 |

No code sets OpenRouter's PDF `plugins` / `file-parser` engine (grep for `file-parser`, `plugins`, `pdf-text`, `mistral-ocr` finds nothing), so OpenRouter's default PDF handling applies to whatever PDFs reach it.

## 5. Model-list constraints caused by LiteLLM (data, `core/adapters/ml_model_list.py`)

These are not code branches, but levels or modes withheld because LiteLLM, not the provider, fails. A new adapter could restore them after a live test.

| # | Line | Constraint | Source | Class | Cap |
|---|---|---|---|---|---|
| H50 | 645-663 | GPT-6 Astra/Sol/Luna and 6.1 Sol/Terra on OpenAI direct hide `max` | "/v1/chat/completions rejects `max` … only /v1/responses accepts it. LiteLLM sends a call to Responses only when tools are attached or a reasoning summary is requested … Restore `max` once every call … goes to Responses." Commit `e7f86dd70`. | remove (if the new adapter always uses Responses) | 3 |
| H51 | 715-721 | Gemini 4 Hydrogen/Neon on Gemini API and Vertex omit `xhigh` | "Google lists xhigh too, but LiteLLM rejects `xhigh` as a Gemini reasoning_effort" (commit `f4b15e594`) | remove | 3 |
| H52 | 12842-12844 | MiniMax M4 on OpenRouter uses the reasoning object | LiteLLM rewrites `max` → `xhigh` for OpenRouter (commit `911c9b3bb`) | remove | 3 |
| H53 | 7152-7156 | phi-4 not offered on Featherless | "LiteLLM's featherless_ai provider rejects response_format entirely" (commit `228c5e05c`) | remove | 10 |
| H54 | 11066-11068 | Qwen 2.5 VL: video MIME type left out | "supports video, but LiteLLM fails request validation" (commit `b58eef329`) | remove | 2 |
| H55 | 4067, 4275, 4370, 6650 | `litellm_allowed_openai_params=["reasoning_effort"]` | see H23 | remove | 8 |

Provider-quirk constraints in the model list that are about the provider, not LiteLLM, and stay (keep), for example: Groq Qwen 3.6 only `none`/`default` (`:905-910`); Groq Qwen 3.8 drops `high` because Groq caps output at 2048 tokens (`:935-942`); Claude 5.5 has no `none` because `thinking={"type":"disabled"}` is a 400 (`:823-835`); OpenRouter maps unlisted efforts to listed ones (`:845-847`). 192 provider entries carry `available_thinking_levels` (192 occurrences in the file).

## 6. Response-side branches

| # | Line | Branch | Reason | Class | Cap |
|---|---|---|---|---|---|
| H56 | `litellm_adapter.py:664-672` | `"reasoning_summary" in kwargs` → stream instead of a plain call | "LiteLLM keeps only the last reasoning item of a non-streamed Responses reply; the streamed reply carries all of them" (commit `738fd3a47`) | remove (LiteLLM bug) | 4, 9 |
| H57 | `core/adapters/litellm_utils/litellm_streaming.py:107-140` | move reasoning deltas from choice N to choice 0, add blank line between summary parts | LiteLLM's `OpenAiResponsesToChatCompletionStreamIterator` puts "part N on choice N" (docstring, names the LiteLLM source file; commit `49e3aeaee`) | remove | 4, 9 |
| H58 | `litellm_streaming.py:95-104,143-160` | re-attach `reasoning_items` dropped by `stream_chunk_builder`; rebuild `reasoning_content` from all summary parts | "so LiteLLM can replay them on the next tool round" | remove the patch, port the behaviour (all summary parts kept; items replayed) | 4, 5 |
| H59 | `core/adapters/model_adapters/adapter_stream.py:43-84` | content-filter finish reasons (`content_filter`, `refusal`) and OpenAI `message.refusal` → specific error | "Anthropic's stop_reason "refusal", which LiteLLM maps to finish_reason='content_filter'" (docstring; commit `056e33bcc` #1550) | port | 14 |
| H60 | `core/adapters/errors.py:41-43,190-193` | OpenAI 400 containing "must be verified to generate reasoning summaries" → `REASONING_SUMMARY_VERIFICATION_ERROR_MESSAGE` | commit `738fd3a47` | port | 4, 14 |
| H61 | `core/eval_grounding/agent.py:494-510` | 400s whose text says "context_length_exceeded", "maximum context length", "context window", "prompt is too long" count as context overflow | "litellm maps only some providers' wording to ContextWindowExceededError; OpenRouter, Fireworks and newer OpenAI models reach Kiln as BadRequestError" (commit `0e0a5a042` 2026-12-02) | port | 14 |
| H62 | `app/desktop/studio_server/provider_api.py:1909-1936` | Bedrock connect test: fake model id, `BadRequestError` = valid key, `AuthenticationError` = bad key | comment | port | 14 |
| H63 | `app/desktop/studio_server/provider_api.py:1433-1440` | Vertex connect test via `litellm.acompletion("vertex_ai/gemini-3.5-flash")` | — | port | — |

## 7. Parsers and formatters keyed by model (Kiln-side)

| # | Where | Entries | Class | Cap |
|---|---|---|---|---|
| H64 | `parser=r1_thinking` / `optional_r1_thinking` → `R1ThinkingParser` (`core/adapters/parsers/parser_registry.py`, `r1_parser.py`) | 28 non-deprecated entries: Ollama 8, OpenRouter 11, Docker 3, Featherless 4, SiliconFlow 1, Together 1; plus fine-tunes via `parser_from_finetune` | keep for local/open hosts that return raw `<think>` text; see workarounds.md | 16 |
| H65 | `formatter=qwen3_style_no_think` appends `/no_think` (`core/adapters/parsers/request_formatters.py:17-27`) | 12 entries: Ollama 7, OpenRouter 4, SiliconFlow 1 | keep | 3 |
| H66 | `reasoning_optional_for_structured_output` (7 SiliconFlow) relaxes the "reasoning required" check (`base_adapter.py:341-357,570-584`) | "some reasoning models on siliconflow do not return any reasoning for structured output" (`ml_model_list.py:522-525`) | keep | 4 |

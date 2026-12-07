# OpenAI (Chat Completions and Responses): provider behaviour

All facts were fetched from developers.openai.com on 2026-12-07, unless a line says otherwise. The docs name models (GPT-5.6, GPT-6 Astra/Sol/Luna, GPT-6.1, GPT-6.2) that may be newer than Kiln's model list.

## Reasoning

Source: [Reasoning guide](https://developers.openai.com/api/docs/guides/reasoning)

### Parameter

- Responses uses `reasoning.effort`; Chat Completions uses `reasoning_effort`.
- Values depend on the model: `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`. There is no numeric budget; effort is a level only.
- Defaults and rejections differ by model:
  - gpt-5.5, GPT-5.6, GPT-6 Sol, GPT-6 Luna and GPT-6.1 Sol default to `medium`.
  - GPT-5.2 and GPT-5.4 default to `none` ([gpt-5.4 guide](https://developers.openai.com/api/docs/guides/latest-model/gpt-5.4.md)).
  - "GPT-6 Astra does not support `none` ... returns HTTP 400."
  - "GPT-6.1 Sol does not support `none` or `minimal` and defaults to `medium`."
  - GPT-6.2 Astra and GPT-6.2 Sol "reject requests that set ... `none`".
- Chat Completions vs function calling:
  - "Use the Responses API for function calling. Chat Completions does not support function calling with GPT-6 Astra or GPT-6.1 Sol."
  - "GPT-6 Sol and Luna support function calling in Chat Completions only with `reasoning_effort: none`" ([latest-model guide](https://developers.openai.com/api/docs/guides/latest-model.md)).
  - **Implication (inference):** on the newest models, a Chat-Completions-only adapter cannot do tool calls with reasoning on.
- Newer controls, Responses only:
  - `reasoning.mode`: `standard` | `pro`, on GPT-5.6 and GPT-6.
  - `reasoning.context`: `auto` | `current_turn` | `all_turns`. GPT-5.6 defaults to `all_turns`; earlier models use `current_turn`.
  - On GPT-6+, a `configuration_update` input item changes effort mid-conversation.

### Output visibility

- Raw reasoning is **hidden**. "reasoning items remain opaque, API does not return reasoning text."
- Summaries are opt-in through `reasoning.summary`: `auto` | `concise` | `detailed`. They come back in the reasoning item's `summary[]` array as parts with `type: "summary_text"`. They are not included unless you request them, and they may require organization verification.
- Chat Completions returns no reasoning text or summary. Only the token count is reported.
- Usage field: `usage.output_tokens_details.reasoning_tokens` (Responses). Reasoning tokens are billed as output.
- If the output limit is hit, the response has `status: "incomplete"` with reason `max_output_tokens`.
- GPT-5.4 and 5.5 put `phase: commentary | final_answer` on assistant message items.

### What must round-trip

- Reasoning items must be passed back with function calls and their tool outputs, "in their original order".
- Stateless use (`store=false` or ZDR): reasoning items carry `encrypted_content` by default. The legacy `include: ["reasoning.encrypted_content"]` is still accepted.
- The server may drop reasoning items, and reports this in `input_transformations`:
  - Reasons on all models: `model_mismatch`, `organization_mismatch`, `turn_boundary`.
  - GPT-6.2+ adds `prefix_mismatch` and `end_user_mismatch`; the second is tied to `safety_identifier`.
  - The doc describes the removal "as one of our safeguards against distillation".
  - **Implication:** replaying reasoning items to a different model is safe because they are dropped, but they give no benefit.

## Sampling (temperature / top_p)

- API reference (Chat): `temperature` 0–2, default 1; `top_p` 0–1, default 1. "We generally recommend altering this or top_p but not both". This is advice only; the API does not reject requests that set both.
- GPT-5.2 and 5.4: temperature, top_p and logprobs work only with effort `none`. "Requests that include these fields will raise an error for GPT-5.4 or GPT-5.2 with any other reasoning effort setting, or for older GPT-5 models such as gpt-5, gpt-5-mini, gpt-5-nano." ([gpt-5.4 guide](https://developers.openai.com/api/docs/guides/latest-model/gpt-5.4.md))
- GPT-6: "When reasoning effort is not none, remove temperature, top_p, and top_logprobs. For Chat Completions, also remove logprobs. For Responses, remove message.output_text.logprobs from include." ([latest-model guide](https://developers.openai.com/api/docs/guides/latest-model.md))
- **Rule (inference from both pages):** on any OpenAI reasoning model, sampling params and logprobs are valid only when effort is `none`. Otherwise they return an error.

## Prompt caching

Source: [Prompt caching guide](https://developers.openai.com/api/docs/guides/prompt-caching.md)

### General

- On by default; no opt-in is needed.
- Minimum: 1,024 visible input tokens on GPT-5.6+. On earlier models the minimum varies with request settings such as tools, images, schemas, effort and verbosity.
- The cache key prefix includes: model, tools, parallel_tool_calls, text.format, reasoning.effort, text.verbosity and context_management. **Changing effort breaks the cache.**

### GPT-5.6 and later (implicit plus explicit)

- `prompt_cache_options.mode`: `implicit` | `explicit`.
- `prompt_cache_breakpoint` `{"mode":"explicit","ttl":...}` goes on content blocks. Up to 4 cache writes per request. Top-level `instructions` cannot hold a breakpoint.
- TTL:
  - `prompt_cache_options.ttl` `"30m"` is the default, with writes at 1.25×.
  - `"12h"` is Responses only, with writes at 2.5×.
  - Reads cost 0.1×, or 0.05× on GPT-6.2 Astra/Sol and 6.1 Sol/Terra.
  - Unsupported TTL values return 400 `invalid_request_error`.
- `prompt_cache_options.prewarm: true` warms the cache.
- "GPT-6.2+ appends top-level instructions after input". Those instructions are therefore uncached on every request.
- `prompt_cache_key` affects routing before 5.6; on 5.6+ it is used only for accounting.

### Earlier models (implicit only)

- `prompt_cache_retention`: `in_memory` | `24h`. Non-ZDR orgs default to 24h.
- 24h retention is listed for: gpt-5.5, 5.5-pro, 5.4, 5.2, 5.1(-codex/-codex-max/-codex-mini/-chat-latest), gpt-5, gpt-5-codex and gpt-4.1.
- No write charge. `cached_tokens` is rounded down to a multiple of 128.
- GPT-5.5 places implicit breakpoints every 2,048 tokens.

### Usage fields

- Responses: `usage.input_tokens_details.cached_tokens`, `cache_write_tokens`, `cache_write_tokens_details.{ttl_30m_tokens, ttl_12h_tokens}`.
- Chat Completions: `usage.prompt_tokens_details.cached_tokens`. This is the long-standing field; I did not re-verify it on the 2026 page.

## Unknown parameters

The API returns a **400**. Typical body:

```json
{"message":"Unknown parameter: 'reasoning_effort'.","type":"invalid_request_error","param":"reasoning_effort","code":"unknown_parameter"}
```

- Source: user report, o1-mini, 2025-03, [community.openai.com](https://community.openai.com/t/setting-reasoning-effort-with-the-new-gpt-5-search-api-chatcompletions-model/1362548).
- Azure and older deployments use another form: "Unrecognized request argument supplied: reasoning_effort" ([Cursor forum, Azure o3-mini](https://forum.cursor.com/t/azure-with-o3-mini-error-unrecognized-request-argument-supplied-reasoning-effort/64033)).
- Not officially documented as a policy. The behaviour comes from user reports and is consistent across reports.

## PDF and file inputs

Source: [File inputs](https://developers.openai.com/api/docs/guides/file-inputs.md)

- Responses: `input_file` with `file_data` (base64), `file_id` or `file_url`. Many file types are accepted. `detail` can be set on `input_file`.
- Chat Completions: **PDF only**, as a `{"type":"file","file":{...}}` part with `file_data` or `file_id`. URLs are not accepted.
- Limits: each file under 50 MB, 50 MB combined per request.
- PDFs are parsed into extracted text plus page images, which needs a vision-capable model.

## Logprobs

- Chat: `logprobs` (bool) and `top_logprobs` 0–20, which requires `logprobs=true`.
- Responses: `include: ["message.output_text.logprobs"]` plus `top_logprobs`.
- Not available on reasoning models unless effort is `none` (see Sampling).

## Embeddings

Source: [Embeddings guide](https://developers.openai.com/api/docs/guides/embeddings.md)

- text-embedding-3-small: 1536 dimensions. text-embedding-3-large: 3072.
- The `dimensions` param shortens the output.
- Whether ada-002 rejects `dimensions` was not re-verified.

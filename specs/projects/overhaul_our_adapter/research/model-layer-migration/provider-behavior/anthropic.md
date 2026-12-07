# Anthropic (Messages API): provider behaviour

All facts were fetched from platform.claude.com on 2026-12-07. The doc examples send `anthropic-version: 2026-10-21`. Model names (Claude 5.x, Fable/Mythos, Opus 5.5, Haiku 5.5) may be newer than Kiln's model list.

## Reasoning

### Extended thinking with `budget_tokens` (deprecated)

Source: [Extended thinking](https://platform.claude.com/docs/en/build-with-claude/extended-thinking.md)

- "Extended thinking (`thinking.type: enabled` with `budget_tokens`) is deprecated. Claude 4.7 and later models do not support it and reject requests that use it, returning a 400 error."
- `budget_tokens`: minimum 1,024, and it must be below `max_tokens` (except with interleaved manual thinking). It is a target, not a strict cap.
- Some models support **only** extended thinking: Opus 4.5, Sonnet 4.5, Haiku 4.5, Opus 4.1, Sonnet 4, Opus 4. On these, `type: adaptive` returns 400. Opus 4.5 is the only extended-thinking-only model that also takes `effort`.
- Opus 4.6 and Sonnet 4.6 accept both modes; budget mode is deprecated there.
- Interleaved manual thinking needs the beta header `interleaved-thinking-2025-05-14`.
- Usage: `usage.output_tokens_details.thinking_tokens`. When streaming, it appears only in the final `message_delta`.

### Adaptive thinking and effort (current)

Sources: [Thinking](https://platform.claude.com/docs/en/build-with-claude/thinking.md), [Effort](https://platform.claude.com/docs/en/build-with-claude/effort.md)

Request shape: `thinking: {type: "adaptive"}` plus `output_config: {effort: ...}`.

**Effort:**
- Levels: `low` | `medium` | `high` | `xhigh` | `max`. There is no numeric range.
- Default is `high`. Opus 5.5 and Haiku 5.5 default to `medium`.
- `max` exists from Opus 4.6 / Sonnet 4.6 onward; `xhigh` from Opus 4.7 onward. Not every model with `max` has `xhigh`.

**Defaults when no `thinking` field is sent:**
- Claude 5+ and Mythos Preview think adaptively.
- Opus 4.8, 4.7, 4.6 and Sonnet 4.6 do not think.

**Turning thinking off with `disabled`:**

| Model | Behaviour |
|---|---|
| Opus 5.5, Fable/Mythos 5.x | 400 |
| Haiku 5.5, Opus 5 | Allowed at effort `high` or below |
| Sonnet 5 | Allowed |
| Sonnet 5.5 | Rejected; use `"between_tools"` (effort `high` or below) |

- Support can be discovered in the Models API: `capabilities.thinking.types.disabled.supported` and `...between_tools.supported`.
- Bedrock gives this error for xhigh/max with thinking disabled: "output_config.effort 'xhigh' is not supported when thinking is disabled on this model" ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/claude-messages-adaptive-thinking.html)).

### Output visibility

These quotes are from [Thinking](https://platform.claude.com/docs/en/build-with-claude/thinking.md).

- "what you see is never the raw chain of thought: the text in a thinking block is a summary". "No display setting returns the raw chain of thought." A different model writes the summaries.
- `thinking.display` has three values:
  - `summarized` is the default on Opus 4.6, Sonnet 4.6 and earlier.
  - `omitted` is the default on the Claude 5.x family, Opus 4.8, Opus 4.7, Mythos Preview and Haiku 5.5. Thinking blocks come back with an empty `thinking` field and a signature. They are billed the same.
  - `updates` is beta, behind header `thinking-display-updates-2026-08-18`.
- **Labelling:** summaries arrive in ordinary `type: "thinking"` blocks. Nothing in a block marks it as a summary.
  - On Fable 5.x, Opus 5.5, Sonnet 5.5 and Mythos 5.x, progress-update blocks under `summarized` are "not distinguishable from a reasoning block".
  - **Implication (inference):** with the default display, Kiln gets no reasoning text from Claude 5.x unless it sends `display: "summarized"`.
- If the prompt asks the model to put its reasoning in the response text, the model refuses with `stop_details.category: "reasoning_extraction"`.
- Streaming sends `thinking_delta` events, then a single `signature_delta` before `content_block_stop`.

### What must round-trip

- Within a tool-use turn, pass back thinking blocks **complete and unmodified**. A modified block returns 400.
- `redacted_thinking` blocks (with a `data` field) must also be passed back. Code that filters on `type == "thinking"` drops them.
- Preserved thinking (Fable/Mythos 5.1/5.2, Opus 5.5, Sonnet 5.5, Haiku 5.5):
  - The API checks the prefix. Changing system, tools or earlier messages ahead of thinking blocks may return 400, for example "The block is bound to a different conversation".
  - Some models' blocks work only in the account that produced them.
- Cross-model: a model drops thinking blocks it cannot read, **silently**.
- Toggling thinking mid-turn gives no error; thinking is silently disabled.
- Forced `tool_choice`:
  - Manual thinking allows only `auto` or `none`.
  - Opus 5.5, Sonnet 5.5 and Fable/Mythos 5.1/5.2 reject forced tool choice with 400.
- Prefilling the final assistant turn returns 400 on Claude 4.6+ and Mythos Preview.

## Sampling

Quotes are verbatim from [Thinking](https://platform.claude.com/docs/en/build-with-claude/thinking.md).

- "On Claude Fable 5.2, Mythos 5.2, Fable 5.1, Mythos 5.1, Fable 5, Mythos 5, Mythos Preview, Opus 5.5, Opus 5, Opus 4.8, Opus 4.7, Sonnet 5.5, Sonnet 5, Haiku 5.5, non-default temperature, top_p, or top_k values return a 400 error on every request, regardless of whether thinking is used. On these models, the top_p default is 0.99, so a top_p of 1 returns a 400 error, and so does a request that includes both temperature and top_p, even at their defaults."
- "Starting with API version 2026-10-21, a request that includes temperature, top_p, or top_k at any value returns a 400 error on every model."
- Older models on older API versions: the restriction applies only while thinking is on. Temperature and top_k are incompatible with thinking; top_p is allowed in 0.95–1.
- **Implication:** an adapter that always sends `temperature`, even at its default, fails on every current Claude model.

## Prompt caching

Source: [Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching.md)

### Mechanics

- Two modes:
  - **Automatic:** a top-level `cache_control` puts a breakpoint on the last cacheable block.
  - **Explicit:** `cache_control` on blocks, at most 4 breakpoints.
- 20-block lookback: "The lookback can only find entries that earlier requests already wrote."
- TTL:
  - `5m` is the default; writes cost 1.25×.
  - `1h` writes cost 2×.
  - Reads cost 0.1×; some models are cheaper at 0.05× or 0.025×.
- Thinking config and resolved effort are part of the prompt, so changing them invalidates the cache. Effort set per message through a `role: "system"` message inside `messages` keeps the cache ([Effort](https://platform.claude.com/docs/en/build-with-claude/effort.md)).

### Platforms

- "Automatic caching is available on every platform except Amazon Bedrock (`bedrock-runtime`). There, the API returns a 400 error for a top-level `cache_control` field".
- AWS documents a different route for automatic caching on Bedrock. See [bedrock.md](bedrock.md) and [discrepancies.md](discrepancies.md).

### Minimum cacheable length

Applies on the Claude API, Claude Platform on AWS, Google-managed Vertex and Foundry.

| Minimum | Models |
|---|---|
| 512 | Claude 5.x family, Haiku 5.5 |
| 1,024 | Opus 4.8, Sonnet 5, Sonnet 4.6, Opus 4.1/4, Sonnet 4 |
| 2,048 | Mythos Preview, Opus 4.7 |
| 4,096 | Opus 4.6, Opus 4.5, Haiku 4.5 |

- **Below the minimum, the request fails silently:** "Any requests to cache fewer than this number of tokens are processed without caching, and no error is returned."

### Usage fields

- `cache_creation_input_tokens`, `cache_read_input_tokens`, and `cache_creation.{ephemeral_5m_input_tokens, ephemeral_1h_input_tokens}`.
- `input_tokens` counts only tokens after the last breakpoint. Total input = read + creation + input_tokens.

## Unknown parameters

- Strict. The API returns 400 `invalid_request_error` with a message like `"<field>: Extra inputs are not permitted"`. Error types are on the [errors page](https://platform.claude.com/docs/en/api/errors).
- The exact message is confirmed in third-party issue reports (not in Anthropic's docs): Effect-TS#8076, BerriAI/litellm#21407 and #25931, Kilo-Org/kilocode#5873, anthropics/anthropic-sdk-python#1112.
- Bedrock also returns this message for Claude, for example "thinking.adaptive.effort: Extra inputs are not permitted" ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/claude-messages-adaptive-thinking.html)).

## PDF and file inputs

Source: [PDF support](https://platform.claude.com/docs/en/build-with-claude/pdf-support.md)

- `document` content block with source `url`, `base64` or `file_id` (Files API).
- "Maximum request size: 128 MB on the first-party Claude API (varies by platform)". "Maximum pages per request: 600 (100 when the request's context window is under 1M tokens)".
- Platform notes:
  - Amazon Bedrock (both endpoints) and Google-managed Vertex: "Base64 sources only."
  - Foundry: "`file_id` sources need a Hosted on Anthropic deployment."
- "Binary formats such as .xlsx or .docx are not supported in document blocks". Plain text (.txt, .csv, .md) works through a Files API upload with MIME `text/plain`.

## Context window

- On Claude 4.5+, a request whose input plus `max_tokens` exceeds the window is accepted. It stops with `stop_reason: "model_context_window_exceeded"`.

## Logprobs and embeddings

- No logprobs parameter is documented for the Messages API.
- Anthropic has no embeddings endpoint. This was not researched further: out of lane.

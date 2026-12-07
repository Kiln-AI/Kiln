# OpenRouter: provider behaviour

All facts were fetched from openrouter.ai/docs on 2026-12-07. Each docs page is also served as markdown at `<path>.md`. OpenRouter sits between Kiln and many upstream providers. Most "silent" behaviour comes from its routing, not from the upstream API.

## Reasoning

Source: [Reasoning tokens](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)

### Request parameter

- One unified `reasoning` object:
  - `effort`: `max` | `xhigh` | `high` | `medium` | `low` | `minimal` | `none`
  - `max_tokens`: a numeric budget, Anthropic-style
  - `enabled`: inferred by default
  - `exclude`: Chat Completions only; "Responses ignores it"
- Send **either** `effort` **or** `max_tokens`, not both.

### Per-model discovery

`GET /api/v1/models` returns a `reasoning` object per model with these fields:
- `supported_efforts` (`null` means all)
- `default_effort`
- `default_enabled`
- `supports_max_tokens`
- `mandatory` (rejects effort `none`)

### Conversion between effort and budget

When a model accepts only a budget, OpenRouter converts effort to a ratio of `max_tokens`:

| Effort | Ratio |
|---|---|
| `max`, `xhigh` | 0.95 |
| `high` | 0.8 |
| `medium` | 0.5 |
| `low` | 0.2 |
| `minimal` | 0.1 |

- When a model accepts only effort, OpenRouter converts `max_tokens` to an effort level.
- For Anthropic the formula is `budget_tokens = max(min(max_output_tokens * {effort_ratio}, 128000), 1024)`. **Possibly stale:** Claude 4.7+ reject `budget_tokens` (see [anthropic.md](anthropic.md)). Whether OpenRouter now sends adaptive thinking with effort to those models is not stated. Unverified.
- Gemini 3: effort maps straight to `thinkingLevel`, except `xhigh`, which maps down to `high`. `reasoning.max_tokens` is sent as `thinkingBudget`, and Gemini 3 converts it to a level.

### Claude summaries

- "For Claude models that support the `thinking.display` field, OpenRouter defaults to **summarized thinking** (`thinking.display: 'summarized'`)."
- This differs from Anthropic's own default, `omitted` on Claude 5.x. The same request can return reasoning through OpenRouter and none through Anthropic directly.

### Reasoning output

- Reasoning is returned by default when the model produces it.
- Chat Completions:
  - `message.reasoning` (a string; alias `reasoning_content`)
  - `message.reasoning_details[]`, typed:
    - `reasoning.summary {summary}`
    - `reasoning.encrypted {data}`
    - `reasoning.text {text, signature}`
  - Streaming sends `delta.reasoning_details`. Encrypted content may appear as `[REDACTED]`.
- Responses API: reasoning items. The doc example's comment says: "Raw reasoning arrives in content; OpenAI models return a summary in summary instead." So:
  - raw reasoning arrives as `content[]` of type `reasoning_text`
  - summaries arrive as `summary[]` of type `summary_text`

### What must round-trip

- Chat Completions: pass back `message.reasoning` or the `reasoning_details` array. "entire sequence of consecutive reasoning blocks must match original".
- Responses: replay output items unchanged, including content, summary, signature and `encrypted_content`. OpenRouter requests encrypted reasoning automatically.

### Model-specific fields

- `reasoning.context`: OpenAI GPT-5.6+ only.
- `reasoning.mode: pro`: GPT-5.6+ through OpenAI or Azure only. "Amazon Bedrock's OpenAI-compatible API accepts the field but silently ignores it".
- Changing effort mid-conversation:
  - Extension: `{"role":"system","content":"","configuration_update":{"reasoning":{"effort":"low"}}}`.
  - On a model that does not support it, this returns 400; it is not dropped silently.
- Legacy: `include_reasoning`.

## Sampling

Source: [Parameters](https://openrouter.ai/docs/api/reference/parameters)

- Ranges: `temperature` 0–2, `top_p` 0–1, `top_k`, `logprobs`, `top_logprobs` 0–20.
- Parameters you leave out are not sent upstream, so the provider's default applies.
- Upstream rules still apply. For example, Claude 4.7+ rejects non-default temperature. Whether OpenRouter strips these fields or passes the 400 through was **not verified**.

## Unknown and unsupported parameters

Source: [Provider selection](https://openrouter.ai/docs/guides/routing/provider-selection)

- **Silently ignored by default.** "With the default routing strategy, providers that don't support all the LLM parameters specified in your request can still receive the request, but will ignore unknown parameters. When you set `require_parameters` to `true`, the request won't even be routed to that provider."
- Soft preference, even with `require_parameters: false`:
  - Covers `tools`, `response_format` / `text.format`, and `verbosity`.
  - Requests go only to providers that support them, when such providers exist.
  - If no provider supports the parameter, "the request is still routed to that model and the parameter is ignored".
- Parameters doc: "You may send any parameters from the following list, as well as others".

## Prompt caching

Source: [Prompt caching](https://openrouter.ai/docs/guides/best-practices/prompt-caching)

### Usage fields

- Chat: `usage.prompt_tokens_details.cached_tokens`, `cache_write_tokens`.
- Responses: `input_tokens_details`.
- The response body also has `cache_discount`.

### Sticky routing

- Keyed on account + model + conversation. The conversation is a hash of the first system message and the first non-system message. `session_id` or `prompt_cache_key` overrides it.
- Expires after 60 minutes of inactivity.
- Applies only when a cache read is cheaper.
- Not used together with `provider.order`.

### Per upstream provider

- **OpenAI:**
  - Automatic caching, minimum 1,024.
  - GPT-5.6+ `prompt_cache_breakpoint` and `prompt_cache_options` are passed through.
  - `cache_control` and `prompt_cache_breakpoint` are translated into each other. TTLs are not translated.
- **Anthropic:**
  - Automatic caching (top-level `cache_control`) on Anthropic, Vertex, Azure and Bedrock. On Bedrock it is translated into a trailing breakpoint.
  - Explicit caching: at most 4 breakpoints. TTL 5m by default, or 1h.
  - On the Responses API only a top-level `cache_control` is accepted; per-block caching uses `prompt_cache_breakpoint`.
- **Gemini:**
  - Implicit caching on 2.5+: no write cost, reads at 0.25×, TTL 3–5 min.
  - Explicit caching through `cache_control` breakpoints, but **only the last breakpoint is used**. Write cost is input plus 5 minutes of storage. The 5-minute TTL is not refreshed.
  - OpenRouter lists minimums of 1,024 for 2.5 Flash and 4,096 for 2.5 Pro. This **conflicts** with Google's 2,048.
- **Others:**
  - Groq: "automatic, Kimi K2 models". This **conflicts** with Groq's docs, which name only gpt-oss.
  - Grok: automatic.
  - Alibaba: explicit `cache_control`, 5 minutes.

## PDF and files

Source: [PDF inputs](https://openrouter.ai/docs/guides/overview/multimodal/pdfs)

### Sending files

- PDFs work on any model:
  - Chat: a `file` content part.
  - Responses: `input_file` with `file_url` or `file_data`.
- If the model handles files natively, the file is forwarded. Otherwise OpenRouter parses it first.

### Choosing a parser

Plugin shape: `plugins: [{"id": "file-parser", "pdf": {"engine": "cloudflare-ai" | "mistral-ocr" | "native"}}]`.

| Engine | Pricing | Notes |
|---|---|---|
| `mistral-ocr` | "$2 per 1,000 pages", or "$2.2 per 1,000 pages" when pinned to the US region | "Best for scanned documents or PDFs with images" |
| `cloudflare-ai` | Free | Converts PDFs to markdown using Cloudflare Workers AI |
| `native` | Billed as input tokens | The file is forwarded to the model |

- "The `pdf-text` engine is deprecated and automatically redirected to `cloudflare-ai`."
- **Default:** "If you don't explicitly specify an engine, OpenRouter will default first to the model's native file processing capabilities, and if that's not available, we will use the `mistral-ocr` engine." **Implication:** a model without native PDF support is billed for OCR by default.
- "OCR costs apply to all requests, including BYOK. OpenRouter uses its own Mistral key for OCR".
- With `mistral-ocr`, at most **8 images per PDF** are forwarded to the model. Extra images are dropped and all text is kept. Images are also stripped when the model cannot take image input.

### Reusing parsed content

- Chat Completions returns file annotations on the assistant message. Sending them back skips re-parsing and its cost.
- The Responses API returns `file_citation` annotations, which cannot be reused.
- The `native` engine produces no annotations.

## Logprobs

- `logprobs` and `top_logprobs` 0–20 are accepted. Whether they work depends on the upstream provider, and by default the routing above drops them silently.

## Embeddings

- `dimensions`: an integer ≥ 1 ([create embeddings API reference](https://openrouter.ai/docs/api/api-reference/embeddings/create-embeddings)).

# Provider × capability matrix

As of 2026-12-07. Each cell is a short summary; the details and verbatim quotes are in the per-provider docs: [openai.md](openai.md), [anthropic.md](anthropic.md), [gemini-vertex.md](gemini-vertex.md), [bedrock.md](bedrock.md), [openrouter.md](openrouter.md), [openai-compatible-hosts.md](openai-compatible-hosts.md). "?" means not verified.

## Reasoning control

| Provider | Parameter | Values | Numeric budget? | Default | Can be turned off? |
|---|---|---|---|---|---|
| OpenAI | `reasoning_effort` (Chat) / `reasoning.effort` (Resp.) | none, minimal, low, medium, high, xhigh, max (varies by model) | No | medium (5.5, 5.6, 6.x); none (5.2, 5.4) | `none`, except GPT-6 Astra, 6.1 Sol and 6.2 (400) |
| Anthropic | `thinking:{type:adaptive}` + `output_config.effort` | low, medium, high, xhigh (4.7+), max (4.6+) | Deprecated `budget_tokens` (≥1,024); 400 on 4.7+ | Effort high (Opus 5.5 and Haiku 5.5: medium); thinking on by default on Claude 5+ | `disabled`: varies by model; 400 on Opus 5.5 and Fable/Mythos |
| Gemini / Vertex | `thinkingLevel` (3+) / `thinkingBudget` (2.5) | minimal, low, medium, high, xhigh (4 Neon/Hydrogen) | 2.5 only (Flash 1–24,576; Pro 128–32,768; Lite 512–24,576; -1 = dynamic) | See table in gemini-vertex.md | 2.5 Flash and Lite only (budget 0); not on 3 or 4 |
| Bedrock (Converse) | `additionalModelRequestFields` (Claude: thinking + output_config; Nova: reasoningConfig.maxReasoningEffort) | Per model family | Claude ≤4.5 only | Per model | Per model |
| OpenRouter | `reasoning: {effort \| max_tokens, enabled, exclude}` | max … none | Yes, `max_tokens` (converted per model) | `/models` → `default_effort` | `effort: none` unless the model is `mandatory` |
| Groq | `reasoning_effort` + `reasoning_format` | Qwen: none, default, low, medium, high; GPT-OSS: low, medium, high | No | default | Qwen: `none` |
| Fireworks | `reasoning_effort` (string, bool, int) or `thinking.budget_tokens` | low … max, none, adaptive | Yes (int cap, or budget ≥1,024) | Per model | Per model (GPT-OSS and MiniMax M2: no) |
| Together | `reasoning_effort` (GPT-OSS, GLM) / `reasoning.enabled` / `chat_template_kwargs` | low, medium, high (max on GLM-5.3) | No | Per model | `reasoning.enabled=false` on hybrid models |
| Cerebras | `reasoning_effort` + `reasoning_format` | low, medium, high, max, none | No | Per model | `none` on qwen-3.8-27b and gemma-4-31b only |
| Ollama | `reasoning_effort` / `reasoning.effort` | Model-defined (see `/api/show`) | No | Thinking on for capable models | `none` |

## Reasoning output and round-trip

| Provider | Text returned | Summary label | Must send back |
|---|---|---|---|
| OpenAI | Hidden. Summary only if `reasoning.summary` is set (Responses). Chat returns no text. | `summary[]` parts of `type: "summary_text"` | Reasoning items (with `encrypted_content` when stateless), in order, alongside function calls |
| Anthropic | Always a summary, never raw. `display: omitted` by default on 4.7+ and 5.x returns empty text. | None; ordinary `thinking` blocks | Thinking and `redacted_thinking` blocks unmodified, with signatures, within a tool turn |
| Gemini | Summaries only (`includeThoughts`) | Parts with `thought: true` (generateContent); `summary[]` (Interactions) | `thoughtSignature` on the first functionCall part of each step of the current turn (otherwise 400 on Gemini 3+) |
| Bedrock | `reasoningContent.reasoningText` (Claude: a summary or empty); `redactedContent` | None | Text, signature and all prior messages, unmodified |
| OpenRouter | Returned by default; Claude is set to `summarized` | `reasoning_details[].type`: `reasoning.summary`, `reasoning.text`, `reasoning.encrypted` | `reasoning` or `reasoning_details`, exact and in order |
| Groq | `message.reasoning` (parsed) or `<think>` in content (raw) | None | ? |
| Fireworks | `reasoning_content` (or `<think>`) | None | `reasoning_content` in tool loops |
| Together | `reasoning` or `reasoning_content`, depending on the model | None | Same key, exact (GLM preserved thinking) |
| Cerebras | parsed, raw or hidden | None | Controlled by `clear_thinking` |

## Sampling

| Provider | Rule |
|---|---|
| OpenAI | temperature 0–2, top_p 0–1; setting both is not rejected. On reasoning models, sampling params and logprobs → **error unless effort is `none`** |
| Anthropic | Claude 4.7+ and 5.x: any non-default value → **400**; `top_p` default is 0.99. API version 2026-10-21: any value on any model → **400**. Older: only while thinking (top_p 0.95–1) |
| Gemini | 3.6+ and 4: **ignored**, with a warning header; 400 later. 3.0 and 3.1: keep temperature 1.0. Hydrogen: penalties → 400 |
| Bedrock | Underlying model's rules apply (inference) |
| OpenRouter | Passes values through; leaves out any not sent |
| Groq | temperature 0 → 1e-8; n=1 |
| Others | Not documented as restricted |

## Prompt caching

| Provider | Mechanism | Minimum | TTL | Usage fields showing hits |
|---|---|---|---|---|
| OpenAI | Implicit (all); explicit `prompt_cache_breakpoint` (5.6+) | 1,024 | 5.6+: 30m / 12h (Resp.); earlier: in_memory / 24h | `input_tokens_details.cached_tokens`, `cache_write_tokens` (Resp.); `prompt_tokens_details.cached_tokens` (Chat) |
| Anthropic | Automatic (top-level `cache_control`) or explicit (≤4 breakpoints) | 512 / 1,024 / 2,048 / 4,096 by model; **silent below** | 5m (1.25× write) / 1h (2×) | `cache_creation_input_tokens`, `cache_read_input_tokens`, `cache_creation.ephemeral_{5m,1h}_input_tokens` |
| Gemini | Implicit (2.5+); explicit `cachedContent` (not on Gemini 4 or Interactions) | 4,096 (4, 3.x), 2,048 (2.5) | Implicit | `total_cached_tokens` (Interactions); `cachedContentTokenCount` (generateContent, ?) |
| Bedrock | `cachePoint {type, ttl}` (Converse) | By model, AWS table; **silent below** | 5m / 1h (Claude); 30m (GPT); 5m (Nova) | `cacheReadInputTokens`, `cacheWriteInputTokens`, `cacheDetails` |
| OpenRouter | Translates `cache_control` and `prompt_cache_breakpoint`; sticky routing | Upstream's | Upstream's (TTLs not translated) | `prompt_tokens_details.cached_tokens`, `cache_write_tokens`, `cache_discount` |
| Groq | Automatic, gpt-oss only | ? | 2h idle | ? |
| Fireworks | Automatic; `prompt_cache_key` | ? | Minutes to hours | `prompt_tokens_details.cached_tokens` (?) |
| Together | Automatic | ? | ? | Nested **or flat** `cached_tokens` |
| Cerebras | Automatic | ? | 5m guaranteed, up to 1h | `prompt_tokens_details.cached_tokens` |

## Unknown parameters

| Provider | Behaviour |
|---|---|
| OpenAI | **400** `unknown_parameter` (Azure: "Unrecognized request argument supplied") |
| Anthropic | **400** "X: Extra inputs are not permitted" |
| Gemini | 400 for specific misuses; sampling on 3.6+ and 4 is **ignored**; compat images endpoint **ignores** |
| Bedrock | **400** ValidationException ("extraneous key [X] is not permitted" or "Extra inputs are not permitted"); gpt-oss tolerated an unknown field |
| OpenRouter | **Ignored** by default; `provider.require_parameters: true` filters providers instead |
| Groq | **400** "property 'X' is unsupported" |
| Fireworks | ? (not documented) |
| Together | Some fields **ignored** (service_tier, store, metadata, prediction); invalid GLM effort **ignored** |
| Cerebras | ? (not documented) |
| Ollama | Unsupported effort → model default |

## PDF and file inputs

| Provider | How | Limits |
|---|---|---|
| OpenAI | Resp.: `input_file` (data, id or url; many types). Chat: `file` part, **PDF only**, no URL | 50 MB per file, 50 MB in total |
| Anthropic | `document` block (url, base64 or file_id); binary office formats are not supported | 128 MB per request; 600 pages (100 if the context window is under 1M) |
| Gemini | inline_data or File API | 50 MB, 1,000 pages |
| Bedrock | `DocumentBlock` (pdf, csv, doc, docx, xls, xlsx, html, txt, md); `name` required; Claude: base64 only | 5 docs × 4.5 MB (PDF exempt on Claude 4+ and Nova); Claude 100 pages |
| OpenRouter | Any model; `file-parser` plugin: native (input tokens), mistral-ocr ($2 per 1,000 pages, **default fallback**, billed even with BYOK), cloudflare-ai (free) | mistral-ocr forwards at most 8 images |

## Logprobs and embedding dimensions

| Provider | Logprobs | Embedding dimension parameter |
|---|---|---|
| OpenAI | `logprobs`, `top_logprobs` 0–20; reasoning models only with effort none | `dimensions` (3-small: 1536, 3-large: 3072) |
| Anthropic | Not documented | No embeddings endpoint |
| Gemini | `responseLogprobs`, `logprobs` 0–20 (per-model support ?) | `output_dimensionality` (default 3072; embedding-2: 128–3072, auto-normalized) |
| Bedrock | ? | Titan V2: `dimensions` 1024, 512 or 256; Cohere: ? |
| OpenRouter | `logprobs`, `top_logprobs` (dropped silently if the provider lacks them) | `dimensions` ≥ 1 |
| Groq | **400** | — |
| Fireworks | Yes; top_logprobs ≤ deployment limit (default 5) | `dimensions` on resizable models only |
| Together | Own shape | ? |
| Cerebras | Yes (computed before temperature) | — |

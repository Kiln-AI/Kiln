# OpenAI-compatible hosts: Groq, Fireworks, Together, Cerebras, Ollama and others

All facts were fetched on 2026-12-07. The hosts below all expose `/v1/chat/completions`, but they differ in how they handle reasoning parameters, where reasoning comes back, and whether unknown fields cause errors. There is no common behaviour to rely on.

## Groq

### Reasoning

Source: [Reasoning](https://console.groq.com/docs/reasoning)

- `reasoning_format` controls how reasoning is returned:
  - `parsed`: reasoning goes in `message.reasoning`.
  - `raw`: reasoning stays in `content`, wrapped in `<think>` tags.
  - `hidden`: only the final answer is returned.
- The default is `raw` or `parsed`. With JSON mode or tools it defaults to `parsed`. Setting `raw` explicitly together with JSON mode or tools returns **400**.
- `include_reasoning` (default true) cannot be combined with `reasoning_format`.
- `reasoning_effort`:
  - Qwen 3.8 27B: `none` | `default` | `low` | `medium` | `high`. On this model `default` returns no reasoning tokens.
  - GPT-OSS 20B/120B: `low` | `medium` | `high`.

### Compatibility gaps

Source: [OpenAI compatibility](https://console.groq.com/docs/openai)

- These return **400**: `logprobs`, `logit_bias`, `top_logprobs`, `messages[].name`.
- `n` must be 1.
- `temperature: 0` is converted to 1e-8.

### Unknown parameters: strict

- Returns **400** with `"property 'X' is unsupported"`.
- Seen for top-level `reasoning`, `chat_template_kwargs` and `web_search_options`. Also seen for message-level `metadata` and `provider_specific_fields`.
- Sources are GitHub issue reports: musistudio/claude-code-router#1458 (2026-06), morpheus65535/bazarr#3705 (2026-11), BerriAI/litellm#25595 and PR #34971. Groq's docs do not state this as a policy.

### Prompt caching

Source: [Prompt caching](https://console.groq.com/docs/prompt-caching)

- Automatic. Only on gpt-oss-20b, gpt-oss-120b and gpt-oss-safeguard-20b.
- 50% discount. The cache expires after 2 hours without use. The discount does not stack with the batch discount.

## Fireworks

### Reasoning

Source: [Reasoning guide](https://docs.fireworks.ai/guides/reasoning)

- Reasoning comes back in `message.reasoning_content`. Some models return it in `content` as `<think>` tags instead.
- Two controls:
  - `reasoning_effort`.
  - Anthropic-style `thinking {type: "enabled", budget_tokens >= 1024}`.
  - Sending both is a validation error.
- Interleaved thinking: you "MUST include reasoning_content from previous assistant turns in tool loops". Models that do not support this ignore it.

### `reasoning_effort` values

Source: [Chat completions API reference](https://docs.fireworks.ai/api-reference/post-chatcompletions)

- Accepted forms:
  - A string: `low` | `medium` | `high` | `xhigh` | `max` | `none`, plus `adaptive` (MiniMax M3 only).
  - A boolean (Fireworks extension).
  - An **integer**, which is a hard cap on thinking tokens. On DeepSeek V4.1, values below 1024 are not a cap.
- Per-model behaviour:

| Model | Behaviour |
|---|---|
| MiniMax M2 | Reasoning is required; default `medium`; `none` and booleans are rejected |
| DeepSeek V3.1 | On or off only; off by default |
| Kimi K3 | Low/High/Max tiers, default Max; **`medium` silently promoted to `high`, `xhigh` silently promoted to `max`** |
| GPT-OSS | Only `low` / `medium` / `high`; `none`, `false` or an integer → error "Invalid reasoning effort: none"; default `medium` |
| Qwen3 | Integers are caps; levels are model-specific and not hard budgets |

- `reasoning_history`: `disabled` | `interleaved` | `preserved`. This controls how earlier reasoning is formatted into the prompt.

### Other behaviour

- Logprobs: `logprobs` (int or bool). `top_logprobs` goes up to the deployment's `--max-logprobs`, which defaults to 5.
- If `max_tokens` exceeds the context, it is **truncated by default**. `context_length_exceeded_behavior` is `truncate` (default) or `error` ([OpenAI compatibility](https://docs.fireworks.ai/tools-sdks/openai-compatibility)).

### Prompt caching

Source: [Prompt caching](https://docs.fireworks.ai/guides/prompt-caching)

- Automatic, using the longest matching prefix. Entries last at least several minutes and up to hours.
- Serverless cached tokens get a 50% discount by default; this varies by model.
- Sticky routing uses `prompt_cache_key`, `user` or `x-session-affinity`. `prompt_cache_isolation_key` is also available.
- Usage field: assumed to be `prompt_tokens_details.cached_tokens`. Not verified.

### Embeddings

Source: [Querying embeddings models](https://docs.fireworks.ai/guides/querying-embeddings-models)

- `dimensions` works only on resizable models (Qwen3 embeddings, nomic-embed-text-v1.5).
- Other models return "model: <x> is not resizable".

### Unknown parameters

- **Not documented.** This is a gap.

## Together

### OpenAI compatibility

Source: [OpenAI compatibility](https://docs.together.ai/docs/inference/openai-compatibility)

- Ignored fields: "service_tier, store, metadata, and prediction are accepted but ignored".
- Not supported on every model: `n` (some models), `logit_bias` (most models). `seed` is best effort.
- Logprobs use Together's own, richer shape.
- `reasoning_effort` works on GPT-OSS only (`low` / `medium` / `high`). Other models use `reasoning={"enabled": ...}` or `chat_template_kwargs`.
- Reasoning comes back in a field named `reasoning` **or** `reasoning_content`, depending on the model. Pass it back under the same key.
- Usage field shape varies by model:
  - Reasoning models nest `prompt_tokens_details.cached_tokens` and `completion_tokens_details.reasoning_tokens`.
  - Some non-reasoning models (Llama-3.3-70B-Turbo) put `cached_tokens` flat at the top of `usage`.
  - The doc warns: "A client configured for only one shape will return 0 ... with no error."

### Reasoning by model

Source: [Reasoning guide](https://docs.together.ai/docs/inference/chat/reasoning)

- Hybrid models: turn reasoning off with `reasoning={"enabled": False}`.
- Qwen3.5: `chat_template_kwargs {"thinking": True}` or `enable_thinking`.
- GLM-5.2: thinking is on by default.
- DeepSeek V3.1: function calling works only in non-reasoning mode.

### GLM-5.3

Source: [GLM-5.3 quickstart](https://docs.together.ai/docs/glm-5.3-quickstart)

- `reasoning_effort`: `low` | `medium` | `high` | `max`. Thinking cannot be disabled.
- "Invalid effort strings are accepted silently instead of returning an error".
- Preserved thinking: `chat_template_kwargs {"clear_thinking": false}`, and return `reasoning_content` exactly as received.
- The API reference enum lists only `low` | `medium` | `high` ([chat completions reference](https://docs.together.ai/reference/chat-completions)). This is a minor inconsistency inside Together's own docs.

## Cerebras

### Reasoning

Source: [Chat completions API reference](https://inference-docs.cerebras.ai/api-reference/chat-completions)

- `reasoning_effort`: `low` | `medium` | `high` | `max` | `none`. Values and defaults vary by model. "Effort levels don't reserve or guarantee an exact reasoning-token budget."
- Per-model behaviour:
  - qwen-3.8-27b: `high` selects the model's native xhigh. `none` turns reasoning off.
  - gemma-4-31b: `low`, `medium` and `high` behave the same. `none` turns reasoning off.
  - kimi-k2.7-code: "all accepted values, including none, are ignored and reasoning stays enabled."
  - Other listed models do not support `none`.
  - gpt-oss-120b defaults to `medium`, and rejects `tools` combined with `response_format`.
- `reasoning_format`: `parsed` | `raw` | `hidden` | `none`. "none doesn't disable reasoning".
  - kimi-k3: `parsed` only.
  - gpt-oss `raw` joins reasoning and answer with no separators.
- `clear_thinking` controls whether earlier reasoning is removed from history.
  - Not supported on gemma-4-31b, kimi-k2.7-code, kimi-k3 or kimi-k3.1-pro: "Do not send this field".
- Do not send Qwen-native parameters: `disable_reasoning`, `enable_thinking`, `preserve_thinking`, `thinking_budget`.

### Other behaviour

- Logprobs are computed before temperature scaling (changelog).
- Unknown parameters: **not documented**. Non-standard parameters are passed through `extra_body`. This is a gap.

### Prompt caching

Source: [Prompt caching](https://inference-docs.cerebras.ai/capabilities/prompt-caching)

- Automatic. TTL is guaranteed for 5 minutes and can last up to 1 hour.
- Usage field: `usage.prompt_tokens_details.cached_tokens`.
- `prompt_cache_key` longer than 1,024 characters returns 400.

## Ollama

Source: [OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility#reasoning-effort)

- "`reasoning_effort` and `reasoning.effort` control model thinking. Use `/api/show` to discover each model's supported values and default. When a model uses its metadata to resolve named levels, supported names are applied exactly and **unsupported names resolve to the model default**. Boolean-only models that support enabling thinking map recognized compatibility efforts to `true`, while `"none"` requests `false`."
- Ollama turns thinking on automatically for capable models when no `reasoning_effort` is sent. The native `think` parameter does not work on `/v1/chat/completions` ([ollama#14820](https://github.com/ollama/ollama/issues/14820)).
- `/v1/responses` accepts `think` as an Ollama extension. Stateful fields (`previous_response_id`, `conversation`) are not supported.

## Hosts not researched in this pass

These hosts were not covered:
- Azure OpenAI. The only finding: unknown parameters return "Unrecognized request argument supplied: X" ([Cursor forum](https://forum.cursor.com/t/azure-with-o3-mini-error-unrecognized-request-argument-supplied-reasoning-effort/64033)).
- Hugging Face, SiliconFlow (CN), Featherless, Cloudflare Workers AI, Docker Model Runner, and the generic `openai_compatible` provider.

**Inference:** treat each of these as unknown for parameter strictness and for where reasoning comes back, and test them.

Claude on Vertex follows Anthropic's rules for Google-managed Vertex: base64-only PDFs, same cache minimums (see [anthropic.md](anthropic.md)).

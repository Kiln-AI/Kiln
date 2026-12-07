# Discrepancies between sources, and silent-failure cases

All items were checked on 2026-12-07. A silent failure is a request that succeeds but does not do what was asked. Kiln cannot catch these from an error. It has to check the usage fields or the output.

## Places where sources disagree

| # | Topic | Source A | Source B | Read |
|---|---|---|---|---|
| 1 | Opus 4.7 minimum cacheable tokens | Anthropic: **2,048** ([prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching.md)); OpenRouter agrees | AWS Bedrock: **4,096** ([Bedrock prompt caching](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html)) | Anthropic's page says Bedrock has its own minimums and points to the AWS page. Both may be correct for their own platform. |
| 2 | Automatic (top-level) Claude caching on Bedrock | Anthropic: "available on every platform except Amazon Bedrock (`bedrock-runtime`). There, the API returns a 400 error for a top-level `cache_control` field" | AWS: works through Converse `additionalModelRequestFields={"cache_control":{"type":"ephemeral"}}` on listed models; other models return ValidationException | **Inference:** they describe different endpoints or dates. Use explicit `cachePoint` on Bedrock, which both sources support. |
| 3 | Gemini 2.5 cache minimums | Google: 2,048 for 2.5 Flash and Pro ([caching](https://ai.google.dev/gemini-api/docs/caching)) | OpenRouter: 1,024 (2.5 Flash) and 4,096 (2.5 Pro) ([OR caching](https://openrouter.ai/docs/guides/best-practices/prompt-caching)) | Trust Google. The OpenRouter page is probably stale. |
| 4 | Groq models that cache | Groq: gpt-oss-20b, gpt-oss-120b, gpt-oss-safeguard-20b only ([Groq caching](https://console.groq.com/docs/prompt-caching)) | OpenRouter: "Kimi K2 models" | Trust Groq. |
| 5 | OpenRouter effort→budget for Claude | OpenRouter documents `budget_tokens = max(min(max_output_tokens*ratio,128000),1024)` | Anthropic: `budget_tokens` returns 400 on Claude 4.7+ | Either the OpenRouter doc is stale, or the formula applies only to older Claude models. Unverified. |
| 6 | Together GLM-5.3 effort values | Quickstart: low/medium/high/**max** | API reference enum: low/medium/high | Minor. Within Together's own docs. |
| 7 | Default Claude thinking display | Anthropic: `omitted` by default on Claude 5.x, Opus 4.8 and 4.7 | OpenRouter: sends `summarized` by default | Both are correct for their own platform. The same model returns reasoning text through OpenRouter but none through Anthropic directly. |

## Silent ignores and silent degradations

### Sampling

- **Gemini 3.6+ and 4.** Temperature, top_p and top_k are ignored. A deprecation warning header is returned, and these will become 400s later ([troubleshooting](https://ai.google.dev/gemini-api/docs/troubleshooting)).

### Unknown or unsupported parameters

- **OpenRouter.** By default, providers ignore parameters they do not support. Setting `provider.require_parameters: true` turns this into a routing filter ([provider selection](https://openrouter.ai/docs/guides/routing/provider-selection)).
- **Together.** `service_tier`, `store`, `metadata` and `prediction` are accepted and ignored ([compat](https://docs.together.ai/docs/inference/openai-compatibility)).
- **Gemini OpenAI-compat images endpoint.** Unknown parameters are dropped silently ([compat](https://ai.google.dev/gemini-api/docs/openai)).
- **Bedrock OpenAI-compatible API.** `reasoning.mode: pro` is ignored silently (OpenRouter doc). gpt-oss on Bedrock accepted an unknown field (litellm PR #35967).

### Reasoning effort

- **Together GLM-5.3.** Invalid effort strings are accepted silently ([quickstart](https://docs.together.ai/docs/glm-5.3-quickstart)).
- **Fireworks Kimi K3.** `medium` is promoted to `high`, and `xhigh` to `max` ([API ref](https://docs.fireworks.ai/api-reference/post-chatcompletions)).
- **Cerebras kimi-k2.7-code.** Every effort value is ignored, including `none` ([API ref](https://inference-docs.cerebras.ai/api-reference/chat-completions)).
- **Ollama.** Effort names the model does not support resolve to the model default ([compat](https://docs.ollama.com/api/openai-compatibility#reasoning-effort)).
- **Gemini 3 and 4.** Thinking cannot be turned off. `reasoning_effort: none` disables it only on 2.5 ([compat](https://ai.google.dev/gemini-api/docs/openai)).

### Reasoning output and round-trip

- **Anthropic.** Turning thinking on or off mid-turn is ignored silently. Thinking blocks the target model cannot read are dropped silently ([thinking](https://platform.claude.com/docs/en/build-with-claude/thinking.md)).
- **Bedrock Claude.** "Setting summarized doesn't guarantee that reasoning text is returned."
- **OpenAI.** Reasoning items are dropped on model or organization mismatch and at turn boundaries. The drops are reported only in `input_transformations`.

### Prompt caching

- **Anthropic and Bedrock, below the minimum.** The prompt is not cached and no error is returned. The only sign is that both cache usage fields are 0.
- **Nova implicit cache hits.** They do not appear in usage fields.

### Usage and limits

- **Together usage shape.** A client that reads only one shape "will return 0 ... with no error".
- **Fireworks `max_tokens`.** Values over the context window are truncated by default.

## Hard 400s that a permissive adapter would hit

These requests always fail. A model layer that sends the same parameters to every model will hit them.

### Sampling

- **Anthropic.** Any temperature, top_p or top_k on API version 2026-10-21. Non-default values on Claude 4.7+ and 5.x on any version.
- **OpenAI.** Temperature, top_p or logprobs on reasoning models when effort is not `none`.

### Reasoning parameters

- **Anthropic.** `budget_tokens` on Claude 4.7+. `type: adaptive` on Claude 4.5 and earlier. `disabled` on Opus 5.5 and Fable/Mythos.
- **OpenAI.** `none` on GPT-6 Astra, GPT-6.1 Sol and GPT-6.2.
- **Gemini.** `thinking_budget` on Gemini 4. `thinking_level` on 2.5. Both sent together.
- **Fireworks.** GPT-OSS with effort `none`.
- **Groq.** `raw` reasoning format together with JSON mode or tools.

### Unknown or unsupported fields

- **Groq.** Any unknown field. Also `logprobs`.
- **Bedrock.** Unknown keys in `additionalModelRequestFields`.

### Round-trip state

- **Anthropic.** A modified thinking block.
- **Gemini 3.** A missing thought signature on the first functionCall part.

# Provider behavior

## Bottom Line

Provider behaviour is too different for one request shape to work everywhere. The model layer needs a description of each model's capabilities: its reasoning parameter and how to turn reasoning off, whether sampling parameters are allowed, its cache rules, and what reasoning state must be sent back on the next turn.

- **Strict providers:** OpenAI, Anthropic, Bedrock and Groq reject unknown or wrong fields with a 400.
- **Silent providers:** OpenRouter, Together, Gemini 3.6+/4 (for sampling parameters) and several open-weight hosts ignore or change unsupported values without an error.
- **The newest models already break today's habit of always sending temperature.** Anthropic API version 2026-10-21 returns a 400 for temperature, top_p or top_k at any value. OpenAI reasoning models accept sampling parameters only when effort is `none`. Gemini 3.6+/4 ignore them now, and Google says they will start returning 400s later.

## Key Findings

1. **Sampling parameters:**
   - Anthropic: on Claude 4.7+ and 5.x, any non-default value returns a 400 (the top_p default is 0.99). From API version 2026-10-21 on, any value on any model returns a 400.
   - OpenAI: temperature, top_p and logprobs are allowed only with effort `none`.
   - Gemini 3.6+/4: values are ignored, with a deprecation header; 400s are coming.
2. **Reasoning controls:**
   - Most providers now use levels, not numeric budgets. Budgets remain on Gemini 2.5, Claude 4.5 and earlier (deprecated on 4.6), OpenRouter `max_tokens` and Fireworks.
   - Budgets are rejected on Claude 4.7+ and Gemini 4.
   - Whether reasoning can be turned off varies:
     - `none` returns a 400 on GPT-6 Astra, 6.1 and 6.2.
     - Gemini 3 and 4 cannot turn reasoning off.
     - Claude `disabled` returns a 400 on Opus 5.5 and Fable/Mythos.
3. **Visible reasoning is almost always a summary.**
   - OpenAI: summaries are opt-in, returned as `summary[]` parts of type `summary_text`.
   - Anthropic: "never the raw chain of thought". Claude 4.7+ and 5.x default to `display: omitted`, which returns an empty block. OpenRouter instead defaults Claude to summarized.
   - Gemini: parts marked `thought: true`.
   - Open-weight hosts return raw reasoning in `reasoning_content`, `reasoning` or `<think>` tags, depending on the model or a format setting.
4. **Reasoning state must be sent back exactly.**
   - Anthropic: thinking blocks and redacted_thinking blocks, unmodified. Changed blocks return a 400; blocks from another model are dropped silently.
   - Gemini 3+: the thought signature on the first functionCall part of each step, or the request returns a 400.
   - OpenAI: reasoning items, which the server may drop. Drops are reported in `input_transformations`.
   - Bedrock: the signature and all earlier messages, unmodified.
5. **Caching mechanics, minimums and usage fields differ on every provider.**
   - On Anthropic and Bedrock, prompts below the minimum are not cached and no error is returned.
   - Changing effort or thinking settings breaks the cache on OpenAI and Anthropic.
   - Together's cached-token field shape varies by model.
6. **OpenRouter:**
   - By default, upstream providers "will ignore unknown parameters". Set `provider.require_parameters` to avoid that.
   - For models without native PDF support, PDFs fall back to mistral-ocr at $2 per 1,000 pages, billed even with BYOK. cloudflare-ai is free, and pdf-text is deprecated.
7. **Files:**
   - OpenAI Chat Completions accepts PDF only, with no URL. Responses accepts many types.
   - Anthropic accepts PDFs by URL, base64 or file_id, but only base64 on Bedrock and Google-managed Vertex.
   - Bedrock's DocumentBlock takes 9 formats and requires a name.
8. **Embedding dimensions:**
   - OpenAI and OpenRouter: `dimensions`.
   - Gemini: `output_dimensionality` (default 3072).
   - Titan V2: 1024, 512 or 256.
   - Fireworks: works only on resizable models.
9. **Logprobs:** Groq returns a 400. OpenAI reasoning models allow them only with effort none. Together returns its own shape.

## Details

Start with [capability-matrix.md](./capability-matrix.md), the provider × capability matrix.

- [openai.md](./openai.md) — Chat Completions and Responses.
- [anthropic.md](./anthropic.md)
- [gemini-vertex.md](./gemini-vertex.md) — Gemini API and Vertex AI.
- [bedrock.md](./bedrock.md) — Converse.
- [openrouter.md](./openrouter.md)
- [openai-compatible-hosts.md](./openai-compatible-hosts.md) — Fireworks, Together, Groq, Cerebras and the remaining OpenAI-compatible hosts.
- [discrepancies.md](./discrepancies.md) — where sources disagree.

## Open Questions / Gaps

- **The docs (2026-12) cite models newer than Kiln's list:** GPT-5.6/6.x, Claude 5.x/Fable/Mythos and Gemini 4. Re-check them against the models Kiln ships.
- **No documented behaviour for unknown parameters** on Fireworks, Cerebras, Hugging Face, SiliconFlow, Featherless, Cloudflare, Docker Model Runner or generic OpenAI-compatible hosts. For Azure only the error string was found.
- **Weaker sources:** OpenAI, Anthropic and Groq strictness comes from user and issue reports, not a written policy.
- **Not verified:**
  - Gemini logprobs per model.
  - The Gemini generateContent cache usage field.
  - OpenAI Chat `cached_tokens` on the 2026 docs pages.
  - The Fireworks cache usage field.
  - Bedrock Cohere embedding dimensions and Converse logprobs.
  - Nova `reasoningConfig` (from a secondary source only).
  - Whether OpenRouter strips or passes through sampling parameters that a model rejects.
  - Whether OpenRouter's Claude effort-to-budget formula still applies to Claude 4.7+.
- **Sources disagree:**
  - Opus 4.7 cache minimum: Anthropic says 2,048, AWS says 4,096.
  - Automatic Claude caching on Bedrock: Anthropic says it returns a 400; AWS says it works through `additionalModelRequestFields`.
  - OpenRouter's Gemini 2.5 cache minimums and its list of Groq cache models conflict with Google's and Groq's own docs.

## Sources

Every doc lists links inline. Main sources:
- developers.openai.com: guides for reasoning, latest-model, gpt-5.4, prompt-caching, file-inputs and embeddings
- platform.claude.com: thinking, extended-thinking, effort, prompt-caching, pdf-support and errors
- ai.google.dev: thinking, caching, openai, troubleshooting, gemini-3, embeddings and document-processing
- docs.cloud.google.com: Vertex thinking, thought-signatures and the gemini-4-hydrogen guide
- docs.aws.amazon.com: Bedrock prompt-caching, conversation-inference, claude-messages-adaptive-thinking, inference-api-restrictions, Converse API and Titan embed
- openrouter.ai/docs: reasoning-tokens, pdfs, prompt-caching, provider-selection, parameters and embeddings
- console.groq.com: reasoning, openai and prompt-caching
- docs.fireworks.ai: reasoning, chat completions API reference, prompt-caching and embeddings
- docs.together.ai: openai-compatibility, reasoning, glm-5.3-quickstart and API reference
- inference-docs.cerebras.ai: chat completions and prompt-caching
- docs.ollama.com: openai-compatibility

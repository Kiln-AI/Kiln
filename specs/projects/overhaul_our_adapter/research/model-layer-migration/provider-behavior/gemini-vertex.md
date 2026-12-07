# Gemini API and Vertex AI (Gemini models): provider behaviour

All facts were fetched on 2026-12-07 from ai.google.dev and docs.cloud.google.com. The Vertex thinking page says it was updated on 2026-12-05. The Gemini API docs are now written around the **Interactions API**; `generateContent` is labelled "(Legacy)" ([Gemini 3 guide](https://ai.google.dev/gemini-api/docs/generate-content/gemini-3)). Model names (Gemini 4 Carbon/Argon/Neon/Hydrogen, 3.6–3.8 Flash) may be newer than Kiln's model list.

## Reasoning

Sources:
- [Gemini API thinking](https://ai.google.dev/gemini-api/docs/thinking)
- [Vertex thinking](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/thinking)
- [generateContent API reference](https://aistudio.google.com/api-reference/generate-content)

### Parameters

- **Gemini 3+:** `thinkingConfig.thinkingLevel`, which takes levels only. On Vertex the values are uppercase: `MINIMAL`, `LOW`, `MEDIUM`, `HIGH`, `XHIGH`.
  - `MINIMAL` is not available on Gemini 4 or 3.8 Flash. On Vertex, MINIMAL "requires thought signatures in multi-turn" or you get a 400.
  - `XHIGH` is only on Gemini 4 Neon (including Neon cyber) and Hydrogen.
- **Gemini 2.5:** `thinkingConfig.thinkingBudget`, which is a **numeric range**. The range depends on the model:

| Model | Budget range | Can it be turned off? |
|---|---|---|
| 2.5 Flash | 1–24,576 | Yes, with 0 |
| 2.5 Pro | 128–32,768 | No |
| 2.5 Flash-Lite | 512–24,576 | Yes, with 0. Thinking is off by default. |

  - `-1` means dynamic thinking. The default is dynamic, up to 8,192.
  - The budget is a soft limit.

**Wrong parameter for the model returns an error (Vertex):**
- `thinking_budget` on Gemini 4 returns 400 INVALID_ARGUMENT.
- `thinking_budget` on Gemini 3 is deprecated and may return an intermittent 400.
- Sending both level and budget is an error.
- `thinking_level` on 2.5 is an error.
- API reference: thinkingConfig on a non-thinking model: "An error will be returned if this field is set for models that don't support thinking."

### Default levels

From the Gemini API table:

| Model | Default | Levels |
|---|---|---|
| gemini-4-carbon, gemini-4-argon | medium | low, medium, high |
| gemini-4-neon, gemini-4-hydrogen | high | low to xhigh |
| gemini-3.8-flash | medium | low, medium, high |
| gemini-3.6-flash | medium | minimal to high |
| gemini-3.5-flash-lite | minimal | minimal to high |
| gemini-3.1-pro-preview | high | low, medium, high |
| gemini-3.1-flash-lite | minimal | minimal to high |
| gemini-3-flash-preview | high | minimal to high |
| gemini-3-pro-preview | high | low, high |
| gemini-2.5-flash-lite | thinking off | — |

- "Reasoning cannot be turned off for Gemini 3 or Gemini 4 models" ([OpenAI compat page](https://ai.google.dev/gemini-api/docs/openai)).
- Vertex: "thinking isn't guaranteed for every request... might respond without thinking and return no thought parts."

### Output visibility

- **Summaries only.** Thought tokens are billed in full, but only a summary is returned.
- generateContent:
  - `includeThoughts: true` returns parts marked `thought: true`. These are thought summaries.
  - "there are no dedicated thought blocks... signatures are metadata that can be attached to any part, such as living inside functionCall parts or the final part of a response."
  - A signature can come without a summary.
- Interactions API:
  - Thought steps carry a signature (always) and a `summary[]` (optional).
  - Summaries are controlled by `generation_config.thinking_summaries` = `auto` | `none`.
  - Usage field: `usage.total_thought_tokens`.

### What must round-trip

Source: [Vertex thought signatures](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/thought-signatures)

- Gemini 3 validates signatures strictly. The **first `functionCall` part in each step of the current turn** must carry its `thoughtSignature`, or the request returns 400.
- A "turn" runs from the most recent user message that is not a `functionResponse`.
- For parallel calls, only the first functionCall part has a signature. Omitting it, duplicating it or interleaving calls returns 400 ([Hydrogen guide](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/guides/gemini-4-hydrogen)).
- Signatures on text parts are not validated.
- `skip_thought_signature_validator` is a "last resort". Stripping earlier signatures lowers quality and can cause `MALFORMED_FUNCTION_CALL`.
- Interactions API, stateless: you "MUST resend all thought blocks exactly", including when you switch models.

## Sampling

- **Gemini 3.6+ and 4: values are ignored, then rejected later.**
  - "Gemini 4 and Gemini 3.6+ models ignore custom values for temperature, top_p, and top_k and return deprecation warning headers (and will return 400 errors in a future release)." ([Troubleshooting](https://ai.google.dev/gemini-api/docs/troubleshooting))
  - Hydrogen: "Ignored sampling parameters (temperature, top_k, top_p): The backend ignores custom values." and "frequency_penalty, presence_penalty, candidate_count > 1 ... returns an HTTP 400 error." ([Hydrogen guide](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/guides/gemini-4-hydrogen))
- **Gemini 3.0 and 3.1:** "we strongly recommend keeping the temperature parameter at its default value of 1.0... below 1.0 may lead to looping" ([Gemini 3 guide](https://ai.google.dev/gemini-api/docs/generate-content/gemini-3)).
- `candidateCount` is unsupported on Gemini 3 and 4.
- **Implication:** temperature set by a Kiln user is ignored silently today on the newest Gemini models, and will become a 400 later.

## Prompt caching

Source: [Gemini API caching](https://ai.google.dev/gemini-api/docs/caching)

- **Implicit caching is on by default** for 2.5 and later.
- Minimum prompt size:
  - 4,096 tokens on Gemini 4, 3.8 Flash, 3.6 Flash and 3.1 Pro preview.
  - 2,048 tokens on 2.5 Flash and 2.5 Pro.
  - Vertex Hydrogen: 4,096, "reduced from 6,144 tokens on gemini-3.8-flash".
- **Explicit caching** (a `cachedContent` resource) "not supported in Interactions API or for Gemini 4 models". Hydrogen: "Explicit context caching (cached_content) isn't supported."
- In multi-turn use, Gemini 4 caches the full previous request only when the new request adds at least 2,050 tokens.
- Usage fields:
  - Interactions: `usage.total_cached_tokens`.
  - generateContent: `usageMetadata.cachedContentTokenCount`. This is the long-standing field and was **not re-verified** this session.

## OpenAI-compatible endpoint

Source: [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)

`reasoning_effort` maps to native settings as follows:

| reasoning_effort | Gemini 4 | Gemini 3 (3.1 Flash-Lite, 3 Flash) | 2.5 budget |
|---|---|---|---|
| minimal | low | minimal | 1,024 |
| low | low | low | 1,024 |
| medium | medium | medium | 8,192 |
| high | high | high | 24,576 |
| xhigh | xhigh, on Neon and Hydrogen only | — | — |

- `none` disables thinking only on 2.5.
- Native settings can be passed through `extra_body: {"google": {"cached_content": ..., "thinking_config": ...}}`.
- Unknown parameters on the images endpoint are dropped silently: "Any other parameters not listed here or in the extra_body section will be silently ignored by the compatibility layer." The chat endpoint's behaviour was not confirmed.

## Unknown parameters (native API)

- Not stated as a general policy. Specific cases that return 400:
  - thinkingConfig on a non-thinking model
  - thinkingLevel on an older model
  - a budget on Gemini 4
  - penalties or candidate_count > 1 on Hydrogen
- Sampling parameters on 3.6+ and 4 are **ignored silently**, with a warning header.

## PDF and documents

Source: [Document processing](https://ai.google.dev/gemini-api/docs/document-processing)

- Up to 50 MB and 1,000 pages per PDF.
- Tokens per page:
  - Gemini 3 and 4: about 280, 560 or 1,120, depending on media resolution.
  - Gemini 2.5: 258.

## Logprobs

- generationConfig has `responseLogprobs` and `logprobs` (0–20).
- Which models support them was **not verified**. This is a gap.

## Embeddings

Source: [Embeddings](https://ai.google.dev/gemini-api/docs/embeddings)

- Set the size with `output_dimensionality`. The default is 3072.
- gemini-embedding-2 supports 128–3072 and normalizes the output automatically.
- gemini-embedding-001 must be normalized by hand below 3072.

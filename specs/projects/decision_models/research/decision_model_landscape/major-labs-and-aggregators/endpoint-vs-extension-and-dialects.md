# Key Question: New Endpoint or Chat Extension? Distinct Model or Mode? Which Dialect?

This file draws the answers together from the per-host files. The cross-provider standards analysis belongs to the "Standards and convergence" subtopic. This file only records what the major labs and aggregators chose.

## 1. New endpoint, not an extension of chat completions or Responses

Every major host exposes decision models on a **dedicated endpoint**. None adds per-choice probability fields to chat completions or Responses.

| Host | Endpoint | Chat/Responses with a decision model? |
|---|---|---|
| OpenAI | `POST /v1/decisions` | Decisions is its own endpoint. `gpt-6-luna` itself also runs on Responses, but that is generation, not decisions ([guide](https://developers.openai.com/api/docs/guides/decisions)) |
| Azure OpenAI | `POST /openai/v1/decisions` | same as OpenAI ([Learn](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/decisions)) |
| Google Gemini API | `POST /v1beta/decisions` | "general-purpose Gemini text generation models aren't supported" ([guide](https://aistudio.google.com/docs/decisions-api)) |
| Google Vertex | `.../locations/{loc}/decisions` | `generateContent` / `chat/completions` on `gemini-decision-2` "returns an error" ([GCP docs](https://docs.cloud.google.cn/gemini/platform/models/capabilities/decisions)) |
| Microsoft Foundry (first-party) | `/providers/microsoft/v1/systemone` | n/a ([Learn](https://learn.microsoft.com/en-us/AZURE/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)) |
| OpenRouter | `/api/v1/decisions` (+ alpha, + `/api/v1/systemone`) | decision models are listed only with `endpoints: ["/api/v1/decisions"]` (Models API) |
| Fireworks | `/inference/v1/systemone` and `/inference/v1/decisions` | "chat completions and completions against it return a `400`" ([docs](https://docs.fireworks.ai/api-reference/post-systemone)) |
| Cloudflare | generic `/ai/run/@cf/cloudflare/clef` with a System One body | Workers AI uses one run endpoint for all models; the body shape differs ([model page](https://developers.cloudflare.com/workers-ai/models/clef/)) |
| DeepInfra | `/v1/decisions` (System One body) | ([API ref](https://docs.deepinfra.com/api-reference/decisions/systemone)) |
| Vercel AI Gateway | `/v1/decisions` (OpenAI body) | "not supported through Chat Completions, Responses ..." ([Vercel](https://vercel.com/docs/ai-gateway/modalities/decision)) |
| LiteLLM | `/v1/decisions` and `/v1/systemone`; SDK `litellm.decisions` and `litellm.systemone` | a Bedrock-hosted Luna on chat "return[s] `Unknown Decisions provider`" ([docs](https://docs.litellm.ai/docs/decisions)) |

The older logprobs-on-chat mechanism, which Kiln's G-Eval already uses, still exists. It is the basis of self-hosted `/v1/systemone` in vLLM ([docs](https://docs.vllm.ai/en/v0.32.0/serving/online_serving/structured_decisions)). None of the big labs markets it as their decision product.

## 2. Distinct model, or a mode on an existing model? Both exist

| Pattern | Examples |
|---|---|
| **Mode on a general model**: the same weights serve chat elsewhere, and the decisions endpoint is a separate serving path | OpenAI `gpt-6-luna` ("Built with GPT‑6 Luna ... up to 10x faster than GPT‑6 Luna through the Responses API", [blog](https://openai.com/index/decisions-api/)); self-hosted vLLM/SGLang logprob readout |
| **Dedicated decision-only model** | Google `gemini-decision-1/2` (decisions endpoint only); Microsoft-Decision-1/1.1 (Qwen3.5-9B / Gemma 4 26B-A4B post-trained); Fireworks `rune` ("serves this API and the Decisions API only"); Cloudflare Clef; NVIDIA Nemotron 3.5 Decision; Together Tev1 |

Aggregators make the distinction visible in model IDs. OpenRouter uses a separate slug, `openai/gpt-6-luna-decisions`, for the decisions mode of Luna. *Inference for Kiln:* a model catalog entry for a decision model should be keyed by (model, decisions endpoint), not by model alone. For OpenAI, the same model name means a different product on a different endpoint.

## 3. Two wire dialects, and Google sits between them

Both dialects share one concept model: shared input, N named questions, and three closed-set question types (yes/no, unordered choice, ordered score). Each answer carries a probability distribution, and a score is the expected value over 0-based level indices.

| Aspect | System One / Jev dialect | OpenAI dialect | Google Gemini |
|---|---|---|---|
| Shared input field | `state` (string / object / array) | `input` (string or Responses-style items) | `input` (string / Content / Content[]) |
| Questions container | map keyed by name | **list**; `name` optional | map keyed by name |
| Yes/no type name | `noul` | `predicate` | `noul` |
| Yes/no criteria | `{"true":..,"false":..}` | none | `{"true_description":..,"false_description":..}` |
| Choice options | `criteria`: map key → description | `choices`: `[{value, description}]`; value can be a boolean | `criteria`: map key → description |
| Score levels | `criteria`: list of descriptions | `levels`: `[{label, description}]` | `criteria`: list of descriptions |
| Answers container | map keyed by name | list in question order | map keyed by name |
| Yes/no answer field | `noul` | `probability` | `noul` (+ `confidence`) |
| Probabilities | map | list of `{value, probability}` (score adds `label`) | map |
| Score `legend` | yes | no (label is inside probabilities) | yes |
| Per-question refusal | OpenRouter adds `refusal`; Jev has none | `refusal` | none; a safety block is a whole-request 400 |
| Per-question images | in `state` / `assets` (varies) | `instructions` can carry `input_image` | text-only instructions |
| Usage fields | `input_tokens`, `output_tokens` | OpenAI `usage` with details and `total_tokens` | `total_input_tokens`, `input_tokens_by_modality`, ... |
| Who uses it | TypeSafe, OpenRouter (unified API), Microsoft Foundry first-party, Cloudflare, DeepInfra, Databricks, Fireworks (also), Ollama, vLLM, LiteLLM `/v1/systemone` | OpenAI, Azure OpenAI, Vercel AI Gateway HTTP, Fireworks (also), LiteLLM `/v1/decisions` | Google only |

Limits differ per host:

| Host | Questions per request | Choice options | Score levels |
|---|---|---|---|
| OpenAI | ≤ 400 | 2–255 | 2–10 |
| Google | ≤ 1,000 | 2–255 | 2–255 |
| Fireworks | 256 | ≤ 208 | 2–10 |
| Cloudflare Clef | 64 | | |
| LiteLLM | 128 (client-side) | | |

`confidence` also has a different definition at each host:

| Host or model | `confidence` |
|---|---|
| Google Decision 1 | `max(p)` |
| Google Decision 2 | spread-aware (score only) |
| Fireworks | 0 when the distribution is uniform, 1 when one option has all the probability |
| OpenAI | undefined; its example gives 0.55 where `max(p)` = 0.7 |
| OpenAI `predicate` | none |

Sources: the per-host files in this directory.

## 4. What this implies for Kiln

These are inferences, offered for the spec. They are not findings.

- **A primitive that is independent of the endpoint is warranted.** Big labs treat decisions as a separate API surface from chat. Kiln's chat-centric adapter path does not fit, and neither does a "decision task" tied to one vendor's wire format. The three-type core (`noul`/`predicate`, `choice`, `score`) is portable across every host above.
- **Normalize to one internal shape and translate at the edge**, as LiteLLM (internal IR) and OpenRouter (per-provider adapters) already do. Kiln's pinned LiteLLM 1.105.7 already provides `litellm.systemone` and `litellm.decisions` for OpenAI, OpenRouter, Azure AI (MS-Decision), Perplexity, TypeSafe, Cloudflare, Strands and vLLM, but not Gemini. Gemini needs a LiteLLM bump to ≥ 1.111 (or the 1.108.16 LTS) or a native client.
- **Store the raw distribution; treat `confidence` as opaque.** For eval judges (P1), the per-level probability map is what replaces G-Eval logprob weighting. `confidence` cannot be compared across vendors or versions, and Google warns that thresholds must be recalibrated between Decision 1 and 2.
- **Handle missing answers.** OpenAI and OpenRouter can return a per-question `refusal`. OpenRouter marks `probabilities` as optional for some providers. Google fails the whole request on a safety block.
- **OpenRouter alone reaches about 58 decision models through one shape**, including OpenAI's and Google's. One OpenRouter integration in the System One shape would cover most of the landscape. The caveat is that the route is young: v1 was declared on 2026-12-15, after an alpha that started 2026-09-18.

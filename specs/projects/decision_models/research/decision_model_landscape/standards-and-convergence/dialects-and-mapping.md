# The Wire Dialects and How They Map

Read on 2026-12-16. There are two dominant request shapes, System One (TypeSafe) and OpenAI Decisions, plus Google's hybrid. A long tail of vendors copy System One, sometimes with small extensions.

## Who speaks what

| Vendor / server | Path | Dialect | Source |
|---|---|---|---|
| TypeSafe (Jev 1.13 / 1.14 / 1.16) | `POST /v1/systemone` | System One (origin) | [TypeSafe API ref](https://docs.typesafe.ai/api/system-one) |
| Cloudflare Clef / Clef-flash / Clef-omni | Workers AI `…/ai/run/@cf/cloudflare/clef` | System One + `images` extension; Cloudflare `{result: …}` envelope (per LiteLLM) | [Clef model page](https://developers.cloudflare.com/workers-ai/models/clef/), [LiteLLM](https://docs.litellm.ai/docs/decisions) |
| Microsoft Foundry (Microsoft-Decision-1 / 1.1) | `<resource>/providers/microsoft/v1/systemone` | System One; image refs written as `image:<name>` | [Microsoft Learn](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision) |
| Portkey gateway | `POST /v1/decisions` | System One body at an OpenAI-named path | [Portkey API ref](https://portkey.ai/docs/api-reference/inference-api/decisions.md) |
| OpenRouter | `POST /api/v1/decisions` (and `/api/alpha/decisions`) | System One superset; also accepts `predicate` as an alias of `noul` | [OpenRouter guide](https://openrouter.ai/docs/guides/features/decisions) |
| vLLM ≥0.32 | `POST /v1/systemone` | System One (logprob-based, for any generative model, or native heads for Clef/Liquid) | [vLLM docs](https://docs.vllm.ai/en/latest/serving/online_serving/structured_decisions/) |
| vLLM ≥0.33 (secondary sources) | `POST /v1/decisions` | OpenAI shape, text only | search summary of vLLM docs; PR #60465 not read directly |
| OpenAI (gpt-6-luna) | `POST /v1/decisions` | **OpenAI Decisions** (origin) | [OpenAI API ref](https://developers.openai.com/api/reference/resources/decisions/methods/create/index.md) |
| Azure OpenAI (gpt-6-luna) | `/openai/v1/decisions` | OpenAI Decisions | [LangChain Azure docs](https://docs.langchain.com/oss/python/integrations/decision_models/azure_ai) |
| Google Gemini (gemini-decision-1/2) | `POST /v1beta/decisions` | **Hybrid**: System One question vocabulary, Gemini envelope | [Gemini API ref](https://aistudio.google.com/api-reference/decisions/create-decision) |
| LiteLLM proxy | `/v1/decisions` **and** `/v1/systemone` | Both, translated | [LiteLLM](https://docs.litellm.ai/docs/decisions) |
| Vercel AI Gateway | `/v1/decisions` (OpenAI-compatible); `/typesafe` (TypeSafe-compatible); `/v1/evaluate` (deprecated, System One-like) | Both | [Vercel docs](https://vercel.com/docs/ai-gateway/modalities/decision.md) |

Secondary comparison pages say the same split covers vendors I did not check directly. Perplexity, Inception, Liquid, Upstage, Fastino, Nace, and AWS Strands Decider all speak System One; Perplexity and Inception use a `/v1/decisions` path with System One question names and add their own types (`locate`, `extract`). Sources: [whichmodelhq (2026-11-26, "partially verified")](https://whichmodelhq.com/guides/decision-models-compared) and [infro.io (2026-10-13)](https://infro.io/blog/decision-models-compared-2026). Treat these as unverified.

**The path does not identify the dialect.** `/v1/decisions` carries the OpenAI shape at OpenAI, LiteLLM, Vercel and vLLM, and the System One shape at Portkey, OpenRouter, Perplexity and Inception. A client cannot infer the body shape from a URL.

## Field-by-field mapping

| Concept | System One (TypeSafe) | OpenAI Decisions | Gemini Decisions |
|---|---|---|---|
| Shared input | `state`: string, object or array (any JSON) | `input`: string, or array of messages (user/developer/system/assistant, function calls and outputs) with `input_text`, `input_image`, `input_json` parts | `input`: string, `Content`, or `Content[]` (text, image, audio, video, document blocks) |
| Questions container | object keyed by caller ID | **array**, each with optional `name` | object keyed by caller ID (`[A-Za-z0-9_-]+`, ≤64 chars) |
| Yes/no type name | `noul` | `predicate` | `noul` |
| Yes/no criteria | `criteria: {true, false}` (optional, any JSON) | **none**; write criteria into `instructions` | `criteria: {true_description, false_description}` |
| Choice options | `criteria: {label: description \| null}` | `choices: [{value: string \| boolean, description?}]` | `criteria: {option_id: description}` |
| Score levels | `criteria: [desc, …]`, index = level | `levels: [{label, description?}]` | `criteria: [desc, …]` |
| Instructions | optional; string/object/array | required; string or parts (text, image, JSON) | required; text only |
| Media | `assets` map, referenced by placeholder string (images behind `TypeSafe-Danger-Zone-Images` header) | inline `input_image` (data URL or HTTPS URL) in input and in instructions | content blocks in `input` only; no media in questions |
| Answers container | object keyed by question ID | **array in question order**, echoing `name` (null if unnamed) | object keyed by question ID |
| Yes/no answer | `{type: "noul", noul: p}` | `{type: "predicate", probability: p}` | `{type: "noul", noul: p, confidence}` |
| Choice answer | `choice`, `confidence`, `probabilities: {label: p}` | `choice`, `confidence`, `probabilities: [{value, probability}]` | `choice`, `confidence`, `probabilities: {id: p}` |
| Score answer | `score`, `confidence`, `legend: {"0": desc}`, `probabilities: {"0": p}` | `score`, `confidence`, `probabilities: [{value: int, label, probability}]` (no `legend`) | `score`, `confidence`, `legend`, `probabilities: {"0": p}` |
| Refusal | none on TypeSafe; OpenRouter adds `{type: "refusal"}` | `{type: "refusal", name}` per question | input-filter block returns HTTP 400 (guide) or `prompt_feedback.block_reason` with empty `answers` (reference) |
| Usage | `{input_tokens, output_tokens}` | `{input_tokens, input_tokens_details, output_tokens, output_tokens_details, total_tokens}` | `{total_input_tokens, input_tokens_by_modality, …, total_output_tokens}` (always 0) |
| Model echo | resolved version (`jev-1.13.0`) | `model` | not echoed (per OpenInference spec) |

Sources: [TypeSafe API ref](https://docs.typesafe.ai/api/system-one), Kiln's [Jev research](../../../../jev_provider/research/jev_api/summary.md), [OpenAI create-decision reference](https://developers.openai.com/api/reference/resources/decisions/methods/create/index.md), [Gemini guide](https://aistudio.google.com/docs/decisions-api) and [reference](https://aistudio.google.com/api-reference/decisions).

## Translation is mechanical, with a few losses

The same list of things that change shows up in LiteLLM, Vercel, and the AI SDK. Vercel's own migration table from its old `/v1/evaluate` (System One-like) to `/v1/decisions` (OpenAI) is the clearest statement ([Vercel docs](https://vercel.com/docs/ai-gateway/modalities/decision.md)):

| `/v1/evaluate` | `/v1/decisions` |
|---|---|
| `state: 'text'` | `input: 'text'` |
| `state` as an object or an array of objects | `input: [{ role: 'user', content: [{ type: 'input_json', data: state }] }]` |
| `questions: { refund: { ... } }` | `questions: [{ name: 'refund', ... }]` |
| `instructions` as JSON | `instructions` as a string |
| `boolean` with `criteria: { true, false }` | `predicate` with the criteria written into `instructions` |
| `choice` with `criteria: { billing: '…' }` | `choice` with `choices: [{ value: 'billing', description: '…' }]` |
| `score` with `criteria: ['Low', 'High']` | `score` with `levels: [{ label: 'Low' }, { label: 'High' }]` |
| `answers` object keyed by question ID | `answers` array in question order, each with its `name` |

What does not translate cleanly:

- **Yes/no criteria into OpenAI:** there is no field for them, so they must be folded into the instruction text. This changes the prompt the model sees.
- **Structured JSON instructions and criteria:** System One accepts objects and arrays. OpenAI instructions are strings or parts, and Gemini instructions are text only.
- **Typed choice values:** OpenAI choice values may be `boolean` ("a string and a boolean with the same text are distinct"). System One labels are string keys.
- **Interleaving text and images:** LiteLLM notes that "Cloudflare receives the text parts joined into `state` and the images as a separate list, so the model does not see which text sat next to which image" ([LiteLLM](https://docs.litellm.ai/docs/decisions)).
- **Message history:** OpenAI accepts role-tagged messages and tool calls natively. LiteLLM joins "text parts of an OpenAI `input` … into the System One `state`". Pydantic AI builds a structured state (`history`, `text`, `done`) for System One and sends real messages to OpenAI ([Pydantic AI docs](https://pydantic.dev/docs/ai/models/decision/)).
- **Score `legend`:** OpenAI returns `label` per probability entry instead of a `legend` map. They are equivalent.
- **Refusal semantics:** see [concept-comparison.md](./concept-comparison.md#refusals-and-partial-results).

## Version drift is real

- OpenRouter's alpha endpoint (`/api/alpha/decisions`) was superseded by `/api/v1/decisions`. OpenRouter says "Every `/api/alpha/decisions` body works here unchanged" ([OpenRouter OpenAPI](https://openrouter.ai/openapi.json)).
- Vercel renamed "evaluation models" to "decision models", deprecated `/v1/evaluate` and `experimental_evaluate`, and moved its HTTP surface to the OpenAI shape ([Vercel docs](https://vercel.com/docs/ai-gateway/modalities/decision.md)).
- Open System One made a breaking change two days after its first release (it dropped the fixed path).
- In a single model-family bump, Gemini changed answer *semantics* without changing the request: "Boolean probabilities now span the full 0 to 1 range, and Score confidence reflects how tightly predictions cluster around the returned score. Recheck existing probability and confidence thresholds when upgrading." ([Vercel changelog, 2026-12-15](https://vercel.com/changelog/gemini-decision-2-now-available-on-ai-gateway)). An older read of the Gemini reference gave noul as "`[0.01, 0.99]`" and score confidence as "`p_max`". The current one says noul is `[0, 1]` and score confidence is "depending on the model".

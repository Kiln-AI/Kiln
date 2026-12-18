# OpenRouter Decisions API

## Summary

- **OpenRouter proxies almost every decision model through one unified API, and that API uses the Jev/System One shape.** Requests carry `state`, a keyed `questions` map, `noul`/`choice`/`score` types, and `criteria`. OpenAI's and Google's models are called the same way, and OpenRouter translates for each upstream provider.
- **Endpoints:**
  - `POST https://openrouter.ai/api/v1/decisions`: v1, announced 2026-12-15 ([blog](https://openrouter.ai/blog/announcements/decisions-api-v1/)).
  - `POST /api/alpha/decisions`: the original alpha route, still working.
  - `POST /api/v1/systemone`: a "TypeSafe-compatible" route, so the TypeSafe SDK works with a base-URL change ([Jev hub](https://openrouter.ai/docs/guides/community/jev); [third-party guide](https://jev-ai.org/blog/jev-openrouter/)).
  - None of these is chat completions: "These models do not run on the familiar chat endpoint" ([digitalapplied](https://www.digitalapplied.com/blog/decision-models-probabilities-not-text-api), secondary). The OpenRouter catalog lists `endpoints: ["/api/v1/decisions"]` for every decision model.
- **Discovery:** `GET /api/v1/models?output_modalities=decisions`. On 2026-12-16 it returned **58 entries**; see [openrouter-decision-model-catalog.md](./openrouter-decision-model-catalog.md).
- **History:**
  - Jev was added on 2026-09-18 with the alpha endpoint, three days after TypeSafe's launch ([jevaiguide](https://jevaiguide.com/channels/openrouter/); [betonai](https://betonai.net/what-jev-actually-costs-typesafe-decision-model-vs-gpt-5-mini-claude-haiku-4-5-gemini-flash-2026/) citing OpenRouter's X post). This history comes from secondary sources.
  - `openai/gpt-6-luna-decisions` was listed 2026-10-06, `google/gemini-decision-1` 2026-11-11, and `google/gemini-decision-2` 2026-12-15 (catalog `created`).

## Request (v1)

From the [v1 guide](https://openrouter.ai/docs/guides/features/decisions-v1) and the [schema reference](https://openrouter.ai/docs/guides/features/decisions-schema):

| Field | Notes |
|---|---|
| `model` | Slug, e.g. `typesafe/jev-1.14`, `openai/gpt-6-luna-decisions`, `google/gemini-decision-2` |
| `state` | string, object, or array; the array can hold media parts `image_url`, `input_audio`, `video_url`, `file` (support varies by provider) |
| `questions` | map key → question. "Every question has a `type` and `instructions`, which are optional on every type except `box`." |
| `assets` | optional map of image key → `{format, data_base64}` (PNG/JPEG), referenced by key from `state`/`instructions` |
| `provider` | OpenRouter routing prefs (`order`, `only`, `ignore`, `allow_fallbacks`), plus `provider.options` |
| `session_id`, `trace`, `user` | observability |
| `reference_date` | v1, for date extraction |

Question types:

| `type` | `criteria` | Notes |
|---|---|---|
| `noul` | optional `{ "true": ..., "false": ... }` | |
| `predicate` | same as `noul` | "`predicate` is accepted as another name for `noul`", added for OpenAI users; the answer comes back typed `noul` ([v1 guide](https://openrouter.ai/docs/guides/features/decisions-v1)) |
| `choice` | map of option keys → descriptions | |
| `score` | ordered list of N levels | |
| `box` | none | bounding box; "Served by TypeSafe Jev only" |
| `extract_text`, `extract_number`, `extract_date`, `extract_time`, `extract_datetime`, `extract_duration`, `extract_estimate`, `extract_forecast`, `multi_extract_text/number/date` | settings in `criteria` | v1 merged the old `/api/alpha/extractions` API into Decisions ([v1 blog](https://openrouter.ai/blog/announcements/decisions-api-v1/)) |

Some providers restrict question keys. A key of "1 to 64 ASCII letters, digits, underscores, and hyphens passes all of these rules" ([schema ref](https://openrouter.ai/docs/guides/features/decisions-schema)). This matches Google's limit.

## Response

From the [schema reference](https://openrouter.ai/docs/guides/features/decisions-schema):

| Field | Notes |
|---|---|
| `id` | `gen-dec-...` |
| `model` | served model, e.g. `typesafe/jev-1.14-20261014` |
| `provider` | upstream that answered |
| `answers` | map key → typed answer (`noul`, `choice`, `score`, `box`, `refusal`, plus extraction answer types) |
| `annotations` | optional url citations |
| `usage` | `input_tokens`, `output_tokens`, optional `cost` (credits), `is_byok`, `input_tokens_details.cached_tokens`, `cost_details` |

Answer shape: "`noul` (number ...), optional `confidence`"; "`choice` (string, winning key), **optional** `probabilities` ..., optional `confidence`"; "`score` ..., optional `probabilities` ..., optional `legend` ..., optional `confidence`". Some models also return an `evidence` array of supporting excerpts with offsets into `state`.

Two consequences:

1. **Probabilities are optional in the unified shape.** The v1 guide says choice and score return per-option probabilities "when the provider returns them". A client cannot assume a distribution exists for every model.
2. **Refusals are normalized.** "If a provider declines to answer an individual question ... the response returns `type: "refusal"` for that question." OpenRouter's advice: "Treat a refusal, a question key missing from `answers`, or an unexpected `type` as 'not answered', never as a safe or negative verdict" ([v1 guide](https://openrouter.ai/docs/guides/features/decisions-v1)).

A live example in the guide shows Jev 1.14 reporting `"output_tokens": 74` with zero output cost. *Inference:* the `output_tokens` count is not a reliable zero across providers, so cost should come from `usage.cost`.

## How OpenRouter normalizes providers: per-provider adapters

The [Multimodal Decisions guide](https://openrouter.ai/docs/guides/community/multimodal-decisions) publishes the adapter registry: "Every Decisions endpoint is served by one adapter, chosen by the endpoint's provider. The adapter decides, before anything is sent upstream, which question types it accepts, how an `assets` reference is read, which media parts it lifts out of the top-level `state` array ... A request the adapter cannot serve fails with a `400` from OpenRouter, and routing tries another endpoint of the same model when one can serve it."

Adapters named there include `OpenAIDecisionsAdapter`, `GoogleAIStudioDecisionsAdapter`, `AzureDecisionsAdapter`, `AzureOpenAIDecisionsAdapter`, `CloudflareDecisionsAdapter`, `DeepInfraSystemOneDecisionsAdapter`, `BasetenDecisionsAdapter`, `TogetherTevDecisionsAdapter`, `PerplexityDecisionsAdapter`, `LiquidDecisionsAdapter`, `HeyGenDecisionsAdapter`, `InceptionDecisionsAdapter`, `MorphDecisionsAdapter`, `ParallelDecisionsAdapter`, `PrimeIntellectDecisionsAdapter`, `ScaleDownDecisionsAdapter`, `SubquadraticDecisionsAdapter`, `RespanDecisionsAdapter`, and `TypeSafeFirstPartyDecisionsAdapter`. A generic `TypeSafeDecisionsAdapter` covers "Every provider not named in another row", meaning providers that speak System One natively.

Capability facts from that table that matter for Kiln:

- "`noul`, `choice`, and `score` work everywhere." This is the portable core.
- `box` works only on TypeSafe endpoints.
- Some adapters are narrow:
  - **Respan** takes only `noul`, with plain-string criteria and a special span `state`.
  - **Morph Prism** takes exactly one fixed `noul`, "This text was written by an AI model.", plus one fixed `choice`. It is an AI-text detector packaged as a decision model.
- Media support varies by adapter. OpenAI takes `image_url` only. Google AI Studio takes `image_url`, `input_audio`, `video_url` and `file`. DeepInfra allows at most 4 inline images. Many text-only adapters reject media with 400.
- Capability errors are structured. A 400 includes `accepted_question_types` ([v1 guide](https://openrouter.ai/docs/guides/features/decisions-v1)), e.g. `["noul", "predicate", "choice", "score", "extract_text", "multi_extract_text"]` for Perplexity.

*Inference:* OpenRouter's portable surface is the three-type System One core. Everything else (`box`, extraction, media, evidence) is a per-model capability that a client must discover or handle as a 400.

## Jev Router (decision model used for routing)

The user's routing example maps directly onto this product: "Jev Router (`typesafe/jev-router`) selects a model and reasoning effort for each request. Jev, TypeSafe's decision model, assesses the task, its difficulty, and the potential benefit of a stronger model ... Jev makes the routing decision; the selected model generates the response." It is usable as a model slug or as the `jev-router` plugin (alias `decisions-router`) on chat requests ([OpenRouter docs](https://openrouter.ai/docs/guides/routing/routers/jev-router)).

A third-party write-up dates the release to 2026-09-25, says the listing price is $0, and reports an OpenRouter benchmark of "237/423 tasks vs 130/423 for OpenRouter Auto Router", noted as platform-reported ([ai-on-mac](https://ai-on-mac.com/articles/jev-router-typesafe-openrouter-en)). How routing systems integrate decision models belongs to the "Use cases" subtopic.

## Sources

- [Decisions API guide, OpenRouter](https://openrouter.ai/docs/guides/features/decisions): endpoint, discovery, examples. Fetched 2026-12-16.
- [Decisions API v1 guide](https://openrouter.ai/docs/guides/features/decisions-v1): v1 shape, `predicate` alias, extraction types, refusals, capability errors.
- [Decisions schema reference](https://openrouter.ai/docs/guides/features/decisions-schema): request/response fields, optional probabilities, key rules.
- [Multimodal Decisions guide](https://openrouter.ai/docs/guides/community/multimodal-decisions): the adapter registry table (markdown fetched 2026-12-16).
- [Decisions API v1 announcement](https://openrouter.ai/blog/announcements/decisions-api-v1/): 2026-12-15.
- [Submit a Decisions request (alpha), API reference](https://openrouter.ai/docs/api/api-reference/alphadecisions/submit-a-decisions-request): alpha route, "Alpha: the shape may change".
- [Jev Router docs](https://openrouter.ai/docs/guides/routing/routers/jev-router): routing product built on a decision model.
- OpenRouter Models API (`/api/v1/models?output_modalities=decisions`, `/endpoints`): live catalog, 2026-12-16.

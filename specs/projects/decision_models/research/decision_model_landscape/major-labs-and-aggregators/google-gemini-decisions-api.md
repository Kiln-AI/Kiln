# Google Gemini Decisions API (Gemini Developer API and Vertex / Gemini platform)

## Summary

- **New dedicated endpoint plus new dedicated models.** The endpoint is `POST https://generativelanguage.googleapis.com/v1beta/decisions`, called through the SDK as `client.decisions.create(...)` (`google-genai` ≥ 3.2, `@google/genai`). It accepts only the Gemini Decision models: "general-purpose Gemini text generation models aren't supported" ([Decisions API guide](https://aistudio.google.com/docs/decisions-api)). The reverse also holds. On Vertex, "`gemini-decision-2` is supported only on the `decisions` endpoint. Calling `generateContent`, `streamGenerateContent`, `interactions.create`, or `chat/completions` against `gemini-decision-2` returns an error" ([Gemini platform docs](https://docs.cloud.google.cn/gemini/platform/models/capabilities/decisions)). Google therefore differs from OpenAI, whose endpoint is a mode on a general model.
- **Models and dates:**
  - `gemini-decision-1`, released 2026-11-11 ([changelog](https://aistudio.google.com/docs/changelog), [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)).
  - `gemini-decision-2`, released 2026-12-15 "alongside Gemini Decision 1" ([changelog](https://aistudio.google.com/docs/changelog)).
  - OpenRouter also lists an alias, `~google/gemini-decision-latest` (OpenRouter Models API, 2026-12-16).
- **Pricing:** "$0.10 per 1M input tokens and $0 for output tokens, with an API no-cost tier" ([blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)). Both models have the same price; the free tier's data "Used to improve our products: Yes" ([Decision 1 model page](https://aistudio.google.com/docs/models/gemini-decision-1), [Decision 2 model page](https://aistudio.google.com/docs/models/gemini-decision-2)). "The Decisions API doesn't support context caching, Batch API, or Flex or Priority inference" ([guide](https://aistudio.google.com/docs/decisions-api)).
- **Latency claim:** "150-250 ms end-to-end latency" for Decision 1 ([blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)). This is a vendor figure.
- **The wire format is Jev-dialect with Gemini input blocks.** It keeps Jev's `noul`/`choice`/`score` names, keyed `questions`/`answers` maps, `criteria`, and `legend`. It renames `state` to `input` and uses Interactions API content blocks. One detail differs from Jev: noul criteria use `true_description`/`false_description`.

## Request

From the [guide's reference table](https://aistudio.google.com/docs/decisions-api) and the [API reference](https://aistudio.google.com/api-reference/decisions):

| Field | Type | Notes |
|---|---|---|
| `model` | string | `gemini-decision-2` or `gemini-decision-1` |
| `input` | string, `Content`, or `Content[]` | "same content block schema as the Interactions API (tool-call, tool-result, and thought blocks aren't supported)". Blocks: `text`, `image`, `audio`, `video`, `document` (PDF), each with `data` (base64) or `uri` (Files API, YouTube, public/signed HTTPS) plus `mime_type` and optional `resolution`. "Conversation history ... aren't supported as input blocks. Serialize multi-turn context as text." |
| `questions` | map of string → Question | "1 to 1,000 questions. You choose the keys (`[A-Za-z0-9_-]+`, up to 64 characters). Answers come back under the same keys." "The model never sees question keys, so write the full question in the instructions field." |

Every question has `type` (`noul` / `choice` / `score`), `instructions` (required, **text only**), and `criteria`:

| type | `criteria` |
|---|---|
| `noul` | optional `{"true_description": ..., "false_description": ...}` |
| `choice` | required map of option ID → description (use `""` when the ID is self-explanatory); 2–255 options; option key 1–128 chars |
| `score` | required ordered array of 2–255 non-empty level descriptions ("2 to 10 recommended") |

Two quirks to note:

- Choice ordering: "Before evaluation, the API sorts option keys alphabetically in UTF-8 byte order ... exact probability ties break to the alphabetically first key." Google warns against `none_of_the_above` keys for this reason ([guide](https://aistudio.google.com/docs/decisions-api)).
- Structured data: Google says to "Serialize JSON objects and arrays to a string and pass them as text." There is no native JSON part, unlike OpenAI's `input_json` or Jev's object `state` ([guide](https://aistudio.google.com/docs/decisions-api)).

## Response

```json
{
  "answers": {
    "is_damaged": { "type": "noul", "noul": 0.99, "confidence": 0.99 }
  },
  "usage": {
    "total_input_tokens": 100,
    "input_tokens_by_modality": [{ "modality": "text", "tokens": 100 }],
    "total_output_tokens": 0,
    "total_tokens": 100
  }
}
```

| Answer `type` | Fields |
|---|---|
| `noul` | `noul` (P(true)), `confidence` = `max(noul, 1-noul)` |
| `choice` | `choice`, `probabilities` (map option → p, sums to 1), `confidence` = p of winner |
| `score` | `score` (Σ k·p_k), `probabilities` (map "0".."K-1" → p), `legend` (index → description), `confidence` |

The `usage` object differs from both Jev (`input_tokens`/`output_tokens`) and OpenAI (`input_tokens`, `*_details`, `total_tokens`).

There is no per-question refusal type. Safety blocks fail the **whole request**: "When input safety filters block a request, the API returns an HTTP `400 Bad Request` error instead of `answers`", with `code` ∈ `safety`, `prohibited_content`, `blocklist`, `image_safety`, `content_blocked` ([guide](https://aistudio.google.com/docs/decisions-api)).

## Version-dependent semantics (Decision 1 vs Decision 2)

These differences matter for anyone storing thresholds, such as eval judges ([guide, "Model calibration and migration"](https://aistudio.google.com/docs/decisions-api)):

- `noul` range: Decision 1 clips to 0.01–0.99. Decision 2 covers the full [0, 1].
- `score.confidence`: Decision 1 uses `max(probabilities)`. Decision 2 uses a "spread-aware confidence ... closer to 1.0 when probability concentrates on one or adjacent levels, lower when it splits across distant extremes."
- "Upgrading from Gemini Decision 1 to Gemini Decision 2 isn't a drop-in swap for thresholded logic ... Recalibrate thresholds."
- "On Gemini Decision 2, adding or removing sibling questions in a multi-question request can introduce small numeric shifts due to unaligned batch packing."

*Inference:* `confidence` means different things per vendor and per model version. A Kiln abstraction should keep the raw distribution and treat `confidence` as vendor-opaque.

## Vertex AI / Gemini platform (Google Cloud)

- Status: "The Decisions API and `gemini-decision-2` are available in Preview on the Gemini platform" ([docs](https://docs.cloud.google.cn/gemini/platform/models/capabilities/decisions), dated 2026-12-16). Only Decision 2 is listed there.
- Endpoints: `https://aiplatform.googleapis.com/v1beta1/projects/PROJECT_ID/locations/global/decisions`, plus `us`/`eu` multi-region hosts. Both `v1` and `v1beta1` are served.
- Billing: Standard PayGo; Priority PayGo via header `X-Vertex-AI-LLM-Shared-Request-Type: priority`. There is "no Data residency commitment during Preview."
- Request shape matches the Developer API. One wording difference: the Vertex page describes `noul` as "unclipped in (0, 1)".
- OpenRouter routes `google/gemini-decision-2` to both `google-vertex/global` and `google-ai-studio` (OpenRouter `/endpoints`, 2026-12-16).
- Note: `cloud.google.com/gemini/platform/...` returned 404 when fetched. The `docs.cloud.google.cn` mirror served the page.

## Other Google surfaces

- `gemini-api decide` CLI command for `POST /v1beta/decisions` ([google-gemini/gemini-api-cli commit fc0084d, 2026-12-08](https://github.com/google-gemini/gemini-api-cli/commit/fc0084dc514288e563b5a068ade3bc264e8c30a4)).
- A Decisions Playground and sample apps in AI Studio ([Decision 2 page](https://aistudio.google.com/docs/models/gemini-decision-2)).
- Pydantic AI ships `pydantic_ai.models.google_decisions` ([docs](https://pydantic.dev/docs/ai/api/models/google_decisions/)). This belongs to the "Standards and convergence" subtopic.

## Sources

- [Decisions API guide, Google AI Studio docs](https://aistudio.google.com/docs/decisions-api): schema, limits, calibration and migration notes. Fetched 2026-12-16.
- [Gemini Decisions API reference](https://aistudio.google.com/api-reference/decisions): `POST /v1beta/decisions`, answer definitions.
- [Gemini Decision 1 model page](https://aistudio.google.com/docs/models/gemini-decision-1) and [Gemini Decision 2 model page](https://aistudio.google.com/docs/models/gemini-decision-2): specs and pricing.
- [Gemini API release notes](https://aistudio.google.com/docs/changelog): 2026-11-11 Decision 1 and 2026-12-15 Decision 2 entries.
- [Google blog: Gemini Decisions API](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/): launch 2026-11-11, price, latency.
- [Decisions API overview, Gemini platform (Google Cloud)](https://docs.cloud.google.cn/gemini/platform/models/capabilities/decisions): Vertex preview, endpoints, model-only-on-decisions rule.

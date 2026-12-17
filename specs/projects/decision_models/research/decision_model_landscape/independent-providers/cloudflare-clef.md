# Cloudflare Clef family

Clef is the decision-model family the user called "Clef". It is built by Cloudflare's Workers AI team, released as
open weights (Apache 2.0), and hosted on Workers AI. Cloudflare's AI Gateway also proxies TypeSafe's Jev.

## Models

From [Workers AI: Decision models concept page](https://developers.cloudflare.com/workers-ai/concepts/decision-models/)
(read 2026-12-16) and per-model pages:

| Model | Workers AI ID | `model` body selector | Backbone (HF card) | Inputs | Hosted context | Price / 1M input | Released |
|---|---|---|---|---|---|---|---|
| Clef 2 | `@cf/cloudflare/clef-2` | `clef-2` | Qwen4-35B-A3B MoE, "57B params" on HF | text, JSON, up to 32 images | 65,536 | $0.24 | 2026-12-11 |
| Clef | `@cf/cloudflare/clef` | `clef` | Qwen3.8-27B | text, JSON, up to 4 images | 65,536 | $0.24 | 2026-10-01 |
| Clef-flash | `@cf/cloudflare/clef-flash` | `clef-flash` | Qwen3.5-9B | text, JSON, up to 4 images | 24,576 (cut from 64k on 2026-10-09) | $0.038 (was $0.09) | 2026-10-01 |
| Clef-omni | `@cf/cloudflare/clef-omni` | `clef-omni` | 30B MoE, 3B active (Qwen3-Omni-30B-A3B per a directory site) | text, JSON, images, audio, video | 64,000 | $0.15 | 2026-10-09 |

Output tokens are free on all of them. Sources: [clef-2 page](https://developers.cloudflare.com/workers-ai/models/clef-2/),
[clef-omni page](https://developers.cloudflare.com/workers-ai/models/clef-omni/), the `.md` versions of the clef and
clef-flash pages, [Clef 2 changelog 2026-12-11](https://developers.cloudflare.com/changelog/post/2026-12-11-clef-2-workers-ai/index.md),
[launch changelog 2026-10-01](https://developers.cloudflare.com/changelog/post/2026-10-01-clef-workers-ai/),
[blog 2026-10-09](https://blog.cloudflare.com/clef-faster-cheaper-multimodal/).

The concept page also lists `typesafe/jev` (Jev 1.13) and `typesafe/jev-1.14.0` "via AI Gateway".

Docs disagree: the concept page says Clef and Clef-flash accept "Text, JSON, images, video", but their JSON input
schema has only `images` (no `videos`); only Clef-omni's schema has `audio` and `videos`. The HF Python API for Clef
takes `videos` (frame arrays) locally. Treat hosted video as Clef-omni only.

## Hosting

- Workers AI: binding `env.AI.run("@cf/cloudflare/clef", {...})` or REST
  `POST https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/run/@cf/cloudflare/clef`, `Authorization: Bearer <token>`.
- Open weights on Hugging Face: [Cloudflare/clef](https://huggingface.co/Cloudflare/clef),
  [Cloudflare/clef-2](https://huggingface.co/Cloudflare/clef-2), clef-flash, clef-omni. Apache 2.0.
- Self-host: SGLang (`lmsysorg/sglang:dev-clef`), "The server answers Jev/SystemOne requests at `/v1/systemone`"
  (HF card). Clef support upstreamed in SGLang PR #42721, "released in SGLang 0.5.22" ([blog](https://blog.cloudflare.com/clef-faster-cheaper-multimodal/)).
- Third-party hosts seen: DeepInfra (`POST https://api.deepinfra.com/v1/decisions`, also `/v1/systemone` and
  `/typesafe/v1/systemone`, model `Cloudflare/clef`; [docs](https://docs.deepinfra.com/integrations/clef)), Sarvam
  (`POST https://api.sarvam.ai/v2/systemone`, model `clef`, ₹20/1M input; [docs](https://docs.sarvam.ai/api/token-factory/models/clef)).
  Aggregators are the other subtopic's lane.
- Fine-tuning: Cloudflare announced an RL fine-tuning service, design-partner only at launch ([blog 2026-10-01](https://blog.cloudflare.com/clef-decision-models/)).

## Architecture (HF card, verbatim)

> "Joint schema head: a small transformer head that reads the backbone's final hidden states, routes evidence from the
> state to each question, and scores all options of all questions jointly.
> Output: one logit per allowed option for each question. Apply a softmax per question to get probabilities."

"Jointly" implies questions in one request are not independent. Cloudflare's concept page warns: "Separate questions
in one request should not be assumed to be statistically independent".

## Wire format

Cloudflare calls it the System One API with Clef extensions. The raw JSON Schemas are published per model:
`https://developers.cloudflare.com/workers-ai/models/<model>/schema-input.json` and `schema-output.json` (downloaded
this session; the output schema is byte-identical across all four models).

### Request

```json
{
  "model": "clef",                          // required; must match the URL model, regex ^\s*(clef|clef-flash)\s*$
  "state": "<string | object | array>",     // required; "Long text state is truncated to fit the model's token limit."
  "questions": {                            // 1..64 entries; ids: letters, digits, _ . - ; max 100 chars
    "urgent":   {"type": "noul",   "instructions": "...", "criteria": {"true": "...", "false": "..."}},
    "team":     {"type": "choice", "instructions": "...", "criteria": {"billing": "...", "technical": null}},
    "severity": {"type": "score",  "instructions": "...", "criteria": ["No impact", "Minor", "Major", "Critical"]}
  },
  "images": ["data:image/png;base64,..." | {"content_type": "image/png", "base64": "..."}],   // Clef extension
  "audio":  [...],   // Clef-omni only
  "videos": [...]    // Clef-omni only
}
```

Schema rules worth noting (from `schema-input.json`):

- `instructions` is **required** on all three types in the hosted schema ("Required. The yes/no question to
  evaluate"). The HF card says "`instructions` is optional, and the question ID is used when it is omitted" for the
  local Python API. Jev's wire model has it optional. A portable client should always send it.
- `choice.criteria`: "2 to 255 options"; descriptions may be string, object, array, or `null`.
- `score.criteria`: `minItems: 2`, `maxItems: 10`.
- Images: "PNG, JPEG, or WebP images placed before the state", max 4 (Clef/flash/omni) or 32 (Clef 2), "Remote URLs
  are not accepted". Clef/flash: "4 MiB and 16 megapixels each, 8 MiB total decoded; whole request body max 13 MiB".
- Clef-omni audio: max 4 clips, 8 MiB and 300 s each; video: max 2, 16 MiB and 60 s each, "sampled at 2 frames per
  second".
- State truncation: hosted Clef **truncates** long text state silently ("Otherwise, the text `state` is truncated to
  fit the remaining space"); media over the window fails. Contrast Jev, Sarvam and Baseten, which reject.

Image tokens: resize to multiples of 32 px, clamp area to ~65k–1M px, one token per 32×32 patch plus 3 markers, max
1,024 tokens per image. Audio ~780 tokens/min; video up to ~15,400 tokens/min.

### Response (`schema-output.json`)

```json
{
  "model": "clef",
  "answers": {
    "urgent":   {"type": "noul", "noul": 0.93},
    "team":     {"type": "choice", "choice": "billing", "probabilities": {"billing": 0.88, "...": 0.1}, "confidence": 0.88},
    "severity": {"type": "score", "score": 1.67, "legend": {"0": "...", "1": "..."}, "probabilities": {"0": 0.04, "...": 0.0}, "confidence": 0.45}
  },
  "usage": {"input_tokens": 96, "output_tokens": 3}
}
```

Identical field names to Jev. `confidence`: "How certain the model is, derived from the probabilities" (formula not
published by Cloudflare). Sarvam's docs for hosted Clef say "identical requests return identical probabilities".

## Latency and quality (vendor-reported)

- Launch: median 209 ms / p95 239 ms (Clef), 38.8 / 122 ms (Clef-flash), versus Jev 524 / 536 ms on the same suite
  ([changelog 2026-10-01](https://developers.cloudflare.com/changelog/post/2026-10-01-clef-workers-ai/)).
- After 2026-10-09 serving changes, Clef median ~152 ms at ~800 input tokens, ~1.6 s at ~16k tokens ([blog](https://blog.cloudflare.com/clef-faster-cheaper-multimodal/)).
- Clef 2: "responds in about 100 ms on a typical request" ([changelog](https://developers.cloudflare.com/changelog/post/2026-12-11-clef-2-workers-ai/index.md)).
- Independent: Artificial Analysis Decision Index v2.1 (2026-12-14 snapshot, mirrored by
  [BenchLM](https://benchlm.ai/benchmarks/artificial-analysis-decision-index)) ranks Clef 28th of 31 (60.3) and
  Clef-Omni 31st (57.8); Clef costs $863 per 1M tasks there, the most expensive on the board. Clef 2 was not yet on
  that snapshot.

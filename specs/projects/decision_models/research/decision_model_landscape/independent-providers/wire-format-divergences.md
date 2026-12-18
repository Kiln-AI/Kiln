# How independent providers' wire formats diverge

Every independent provider profiled in [provider-catalog.md](./provider-catalog.md) implements TypeSafe's System One
request and response core. This file lists where they differ, because those differences decide how thin a Kiln
client can be. Cross-provider standards analysis is the "Standards and convergence" subtopic; this is the raw
per-provider evidence. Sources are the provider docs cited in the catalog (read 2026-12-16).

## The shared core (holds everywhere checked)

```json
// request
{"model": "...", "state": <string|object|array>,
 "questions": {"<name>": {"type": "noul|choice|score", "instructions": ..., "criteria": ...}}}
// response
{"model": "...", "answers": {"<name>": {"type": ..., ...}}, "usage": {"input_tokens": n, "output_tokens": n}}
```

- `noul` → `{"noul": P(yes)}`; criteria optional `{"true", "false"}`.
- `choice` → `{"choice", "probabilities": {option: p}, "confidence"}`; criteria `{option: description|null}`.
- `score` → `{"score", "legend", "probabilities": {"0": p, ...}, "confidence"}`; criteria ordered array, level 0 first.
- Billing on input tokens only, at every provider found.

Two providers also speak OpenAI's Decisions shape on `/v1/decisions` (Celeris, Sciforium); so do local stacks (H2O
shim, NVIDIA Dynamo). OpenAI's own shape is documented in the Major labs subtopic.

## Endpoint path and auth

| Provider | Path | Note |
|---|---|---|
| TypeSafe, Fastino, SubQ, Baseten, Nace, Upstage, Celeris, Clef self-hosted | `/v1/systemone` | |
| Liquid | `/decisions/v1/systemone` | base URL `https://api.liquid.ai/decisions` for the TypeSafe SDK |
| Sarvam | `/v2/systemone` | |
| Perplexity, Inception | `/v1/decisions` | **System One body**, not OpenAI's. Same path as OpenAI, different contract. |
| Cloudflare Workers AI | `/client/v4/accounts/{id}/ai/run/@cf/cloudflare/<model>` | plus `model` selector in body that must match URL |
| Celeris | `/celeris-1-decision/v1/systemone` and `/v1/decisions` | model in the URL path and body |

A `/v1/decisions` path therefore does not tell you which contract a server speaks. AI/ML API notes OpenAI's own
endpoint "serves two contracts and gives no hint which it got — sending the wrong one is a plain `400`"
([aimlapi docs](https://docs.aimlapi.com/api-references/decision-models/openai/gpt-6-luna)).

Auth: Bearer almost everywhere. Exceptions: Fastino `X-API-Key`; Baseten library examples `Authorization: Api-Key`;
Sarvam `api-subscription-key` (Bearer also accepted); Perplexity rejects `x-api-key`.

## `instructions` required or optional

| Optional | Required |
|---|---|
| TypeSafe wire model (all types), Baseten (type-specific default question), Inception, Clef local HF API, Sarvam for choice/score | Cloudflare hosted schema (all types), Fastino (all), Upstage (all), Liquid (doc says "Each has a `type` and `instructions`"), Sarvam/Perplexity for `noul` (needs instructions or criteria) |

Portable rule: always send `instructions`.

## Option and level limits

| Provider | choice options | score levels | questions / request |
|---|---|---|---|
| TypeSafe | ≤255 | 2–10 | no cap (token limits) |
| Cloudflare Clef | 2–255 | 2–10 | 1–64 |
| Liquid | 2–255 | 2–10 | ≤128 |
| Fastino | 1–255 | ≤255 | (not stated) |
| SubQ Snap 1.3 | 2–2,500 | 2–10 | 1–256 |
| Baseten | 1–255, ≤512 options total per request (noul = 2) | 1–10 | (option budget) |
| Perplexity | 1–255 | 1–10 | no cap (≤100 with web grounding) |
| Nace Drex | ≤255 | ≤255 | 1–512 |
| Inception | 1–255 | 1–10 | (not stated) |
| Celeris | ≤512 | ≤64 | ≤512 |
| Sarvam Prism | 2–255 | 2–10 | no cap |
| Upstage | **2–26** | 2–10 | (not stated) |

Kiln's eval scales (pass/fail, pass/fail/critical, 1–5 stars) fit every provider.

## Semantics that differ under the same field name

### `score.score`

- Expected value (sum of index × probability): TypeSafe, Cloudflare, Liquid, SubQ, Baseten, Perplexity, Nace,
  Inception, Celeris, Sarvam, Upstage.
- **Fastino: `score` is the argmax level; the expected value is `expected_level`.** A client that reads `score` as an
  expectation gets wrong numbers on Fastino.

### `confidence`

| Provider | Definition |
|---|---|
| TypeSafe | Not published in the wire model ("Higher values indicate greater certainty"). |
| Cloudflare | "derived from the probabilities" (not specified). |
| Sarvam, Perplexity (choice), Celeris | `(p_top − 1/n) / (1 − 1/n)` |
| Perplexity (score) | `1 − spread / baseline`, an ordinal-distance measure |
| Fastino | choice/score `top1 − top2`; noul `|2p − 1|` |
| Baseten, Upstage | "concentration" of the distribution, 0 = uniform (formula not given) |
| Together Tev1 (vllm.cpp/Ollama) | `1 − H(p)/ln(N)` (normalized entropy) |
| H2O shim | choice normalized max; score = probability of most likely level |

Conclusion (inference): `confidence` is not comparable across providers. Kiln should compute anything it needs from
`probabilities`, which every provider returns.

### `noul` confidence

Absent at TypeSafe, Cloudflare, Upstage ("no separate confidence field"); present at Fastino and Nace Drex.

### `score.legend`

Object keyed `"0"`, `"1"`… everywhere except Nace Drex, which returns an **array** unless the client's User-Agent
looks like a known SDK or it sends `X-Nace-Legend: object`.

### `usage.output_tokens`

Always 0: Liquid, SubQ, Sarvam, Celeris, Cloudflare (example shows 3). One per question: Baseten, Upstage, Inception
example. Nonzero arbitrary: Fastino (252 in an example), Nace (212). It is never billed.

### Determinism

Cloudflare Clef (per Sarvam): identical probabilities for identical requests. Sarvam Prism and Perplexity: can vary
in the second decimal. SubQ 1.2+ and Sarvam Prism: invariant to option order (claimed).

### Question independence

TypeSafe, Baseten, Fastino, Inception: each question evaluated independently against the shared state. Cloudflare
Clef's joint head and Perplexity v1.2: questions see each other. Upshot: batching unrelated questions into one call
can change answers on some providers.

## Media inputs: five incompatible designs

| Design | Providers | Shape |
|---|---|---|
| Reference-replace `assets` map | TypeSafe | `"assets": {"<uuid>": {"type": "image", "format": "png", "data_base64": "..."}}`, uuid written inside any string; header `TypeSafe-Danger-Zone-Images: true` |
| Top-level `images` array (data URL or `{content_type, base64}`) | Cloudflare, Liquid, Sarvam (clef), Nace | placed before the state; Liquid/Cloudflare also `audio`, Cloudflare `videos` |
| Top-level `images` with different keys | SubQ | `{"mediaType": "image/jpeg", "base64": "..."}`, no data: prefix |
| OpenAI-style `image_url` parts inside `state` | Fastino, Perplexity, Inception (also in `instructions`), Liquid (alt) | `{"type": "image_url", "image_url": {"url": "data:..."}}` |
| Chat messages in `state` | Baseten | `"state": {"messages": [{"role": "user", "content": [...image_url parts]}]}` |
| Vendor-namespaced | Celeris | `x_celeris.images` |

Text-and-JSON-only is the only fully portable input today.

## Extra question types (non-portable)

| Type | Providers |
|---|---|
| `box` | TypeSafe (1.14+, opt-in), Liquid (`box`, `boxes`) |
| multi-label `choice` + `multiple: true` | Liquid |
| ranking `choice` + `order: true` | Liquid (d1.3-ultra) |
| extraction: `text`/`number`/`date`/`spans` | Liquid |
| `locate` (spans) | Perplexity |
| `extract` (fields → spans) | Inception |
| numeric estimate `number` + `range` | Liquid |
| explanations | Celeris (`x_celeris.explain`) |

No provider other than Liquid offers multi-label or ranking; Fastino states "There is no multi-label primitive".

## Errors and strictness

- Unknown top-level fields: rejected by Fastino, Perplexity (`400`), Celeris; ignored by Nace and Sarvam (top level);
  Sarvam rejects unknown keys inside a question.
- Error body: FastAPI list (TypeSafe, Celeris `/systemone`), `{"detail": {"error_type", "message"}}` (SubQ),
  `{"error": {...}}` (Sarvam, Upstage), `{"error": "..."}` (Fastino local).
- Over-long input: rejected (TypeSafe, Sarvam, Baseten, SubQ, Fastino) vs **silently truncated** (Cloudflare hosted
  Clef text state).
- Generation params: Sarvam returns `422` on `temperature`; Clef on Sarvam ignores `max_tokens`/`stream`.

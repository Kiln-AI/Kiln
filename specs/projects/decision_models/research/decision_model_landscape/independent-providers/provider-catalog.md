# Independent decision-model providers: catalog

Read 2026-12-16. One profile per provider that hosts its own decision model behind an API. TypeSafe and Cloudflare
have their own files ([typesafe-jev-updates.md](./typesafe-jev-updates.md), [cloudflare-clef.md](./cloudflare-clef.md));
they are summarized in the table only.

Name check: the user's "Luna" is **OpenAI's GPT-6 Luna** on OpenAI's `POST /v1/decisions` (launched 2026-10-06, GA
2026-10-22, [OpenAI guide](https://developers.openai.com/api/docs/guides/decisions)). It belongs to the "Major labs"
subtopic. "Gemini Decision 1/2" (Google) and "Microsoft-Decision-1/1.1" also appear on leaderboards and belong there.

## At a glance

All prices are per 1M input tokens. Output is free everywhere unless noted. "SysOne" means the request is
`{model, state, questions: {name: {type, instructions, criteria}}}` and the response is
`{model, answers: {name: {...}}, usage}`, the shape TypeSafe introduced. "OAI-Dec" means OpenAI's Decisions shape
(`input`, `questions: [...]` with `name`, `predicate`, `choices`, `levels`, `answers: [...]`).

| Provider | Models (current) | Endpoint | Shape | Auth header | Price | Extra question types | Open weights |
|---|---|---|---|---|---|---|---|
| TypeSafe | `jev-1.16.0`, `jev-1.14.0`, `jev-1.13.0` | `api.typesafe.ai/v1/systemone` | SysOne (origin) | `Authorization: Bearer` | $0.042 ($0.021 promo on 1.16) | `box` | No |
| Cloudflare | `clef-2`, `clef`, `clef-flash`, `clef-omni` | `api.cloudflare.com/client/v4/accounts/{id}/ai/run/@cf/cloudflare/<m>` | SysOne + `images`/`audio`/`videos` | Bearer | $0.038–$0.24 | — | Yes, Apache 2.0 |
| Liquid AI | `d1.3-ultra`, `d1.3`, `d1.2-ultra`, `d1.2` | `api.liquid.ai/decisions/v1/systemone` | SysOne + `images`/`audio` | Bearer | $0.02 / $0.042 (ultra) | many (see below) | Small ones (LFM Open License) |
| Fastino | `fastino/GLiDE` (v1.3 on AA) | `api.fastino.ai/v1/systemone` | SysOne, images as `image_url` parts in `state` | `X-API-Key` | $0.04 | — | Yes, Fastino Community License |
| Subquadratic | `subq-snap-1.3` | `api.subq.ai/v1/systemone` | SysOne + `images` | Bearer | $0.04 text, $0.08 image (docs list "Free" currently) | — | No |
| Base Labs (Baseten) | `bison-1`, `groundhog-1`, `mammoth-1`, `elephant-1`, `joey-1` | `inference.baseten.co/v1/systemone` | SysOne; images in `state.messages` | `Api-Key` / Bearer | $0.01–$0.10 | — | Yes, MIT |
| Perplexity | `pplx-decider-v1.3`, `pplx-decider-flash-v1.3` | `api.perplexity.ai/v1/decisions` | SysOne body on a `/decisions` path | Bearer | $0.02 / $0.01 | `locate` | Listed as open (GGUF for Mac app) |
| Nace.AI | `drex-max-v2`, `drex-max-v1.2` | `console.nace.ai/v1/systemone` | SysOne + `images` | Bearer | $0.04 | — | Not for Max |
| Inception | `mercury-decide` | `api.inceptionlabs.ai/v1/decisions` | SysOne body on a `/decisions` path | Bearer | $0.02 promo ($0.04 list) | `extract` | No |
| Sciforium | Solon 1.0 | `/v1/decisions` **and** `/v1/systemone` | both OAI-Dec and SysOne | (not read) | $0.021 (per AA) | — | Gated on HF |
| Celeris | `celeris-1.1-decision` | `inference.celeris.ai/celeris-1-decision/v1/{systemone,decisions}` | both | Bearer | $0.004 | optional explanations | No |
| Sarvam | `sarvam-prism` (+ hosts `clef`) | `api.sarvam.ai/v2/systemone` | SysOne | `api-subscription-key` or Bearer | ₹4 (~$0.04–0.05) | — | Yes, Apache 2.0 (105B) |
| Upstage | `solar-decide`, `solar-decide-flash` (beta) | `api.upstage.ai/v1/systemone` | SysOne | Bearer | (not found) | — | No |

## TypeSafe (Jev)

See [typesafe-jev-updates.md](./typesafe-jev-updates.md). The originator: Cloudflare, Sarvam, Liquid and others cite
it as the category's source ("TypeSafe created this category last month", [Sarvam blog 2026-11-03](https://www.sarvam.ai/blogs/sarvam-prism)).
Official SDKs: Python `typesafe-sdk` 0.7.6, JS `@typesafe-ai/sdk` 0.7.0. Several competitors document using the
TypeSafe SDK against their own base URL (Liquid, Celeris, DeepInfra).

## Liquid AI (d1 family)

Sources: [Hosted d1 Models](https://docs.liquid.ai/lfm/models/d1), [Make decisions API ref](https://docs.liquid.ai/api/reference/decision-models/make-decisions),
[Decisions guide](https://docs.liquid.ai/api/guides/decisions), [Decision Models overview](https://docs.liquid.ai/lfm/models/decision-models),
[Liquid API page](https://www.liquid.ai/api), [d1-ultra blog 2026-10-15](https://www.liquid.ai/blog/d1-ultra).

- Company: Liquid AI (LFM models).
- Hosted models: `d1.3-ultra` ($0.042), `d1.3` ($0.02), `d1.2-ultra` ($0.042), `d1.2` ($0.02). Aliases `d1:latest`,
  `d1-ultra:latest`. Deprecated: `d1`, `d1.1`, `d1-ultra`. Timeline from the API page: d1-ultra 2026-10-15, d1.1
  2026-10-30, d1.2 / d1.2-ultra 2026-11-16; d1.3 by 2026-12-11.
- Open weights: `d1-2B` (LFM3-VL-2B), `d1-omni-2B`, `d1-omni-600M`, "under the LFM Open License".
- Endpoint: `POST https://api.liquid.ai/decisions/v1/systemone`; "implements TypeSafe's System One API, so the
  official TypeSafe SDKs work with the base URL `https://api.liquid.ai/decisions`." Model list at
  `GET /decisions/v1/models` with `input_modalities`.
- Limits: "Up to 128 named questions"; 65,536 input tokens and 250,000 text bytes per question; 4.5 MB body;
  `choice` 2–255; `score` 2–10; images up to 8 (base64 data URL or `{content_type, base64}`, no remote URLs); audio up
  to 8 clips / 300 s total. Validation errors `422`.
- Also accepts "As in Perplexity's Decisions API" OpenAI-style `{"type": "image_url", "image_url": {"url": "data:…"}}`
  parts inside an array `state`.
- **Widest question vocabulary of any provider.** On d1.2/d1.3 families, beyond noul/choice/score:
  - `choice` with `"multiple": true` (multi-label): returns `choices` (options with P ≥ 0.5) and independent
    per-option `probabilities` (do not sum to 1).
  - `choice` with `"order": true` and optional `top` (ranking; d1.3-ultra only per API ref).
  - `text`, `number` (with `unit`), `date`: extraction, returning the value, `text`, `span`, `found`.
  - `number` with `range: [low, high]` and optional `step`: estimate, returning median `number`, `interval` [p10, p90], `unit`.
  - `spans`, `box`, `boxes` (`max` 1–64, default 16): return arrays with `count`, `at_least`, `presence`.
  - `number`/`date` with `parts: true` (digit-by-digit reads), `time`/`times` (audio timestamps): d1.3-ultra only.
- Answer extras: `usage.cost` in USD when priced; `output_tokens` always 0.
- SDK note: "The TypeSafe SDKs support Noul, Score, and Choice without `multiple` or `order` … The TypeSafe SDKs can't
  read these answers yet: they drop them from the response, and a multiple-choice question makes the call fail."

## Fastino (GLiDE)

Sources: [Call GLiDE](https://docs.fastino.ai/inference/systemone), [GLiDE capabilities](https://docs.fastino.ai/concepts/glide-capabilities),
[HF fastino/GLiDE-27B README](https://huggingface.co/fastino/GLiDE-27B/blob/main/README.md), paper arXiv:2611.26509 (not read).

- Company: Fastino (also makes GLiNER). Model "GLiDE (Generalized Lightweight Decision Engine)".
- Hosted: `POST https://api.fastino.ai/v1/systemone`, `model: "fastino/GLiDE"` (or a customer-trained deployment ID).
  Response echoes `"model": "glide"`. $0.04/1M input. Auth `X-API-Key: $FASTINO_API_KEY` (not Bearer).
- Open weights: GLiDE-27B (Qwen3.8-27B), "Fastino Community License". Local server speaks `/v1/systemone`.
- Version on leaderboards: GLiDE v1.3 tops Artificial Analysis Decision Index v2.1 (79.1, 2026-12-14 snapshot).
- Limits: 65,536 tokens per rendered question; choice 1–255; **score up to 255 levels**; up to 4 images in `state` as
  `image_url` parts (HTTPS URL or data URL, JPEG/PNG/GIF/WebP, 3.75 MiB, 25 MP). "There is no multi-label primitive."
  No streaming, no batch of states, "Extra top-level request fields are rejected."
- Extra request field: a boolean (name not captured in the extract) controlling whether Fastino stores input/output.
- **Semantic divergences**:
  - `noul` answers include `confidence = |2 × noul − 1|` (Jev has none).
  - `choice`/`score` `confidence = top1 − top2` (margin), not Jev/Sarvam's rescaled top probability.
  - **`score` is the most probable level (an integer); the expected value is a separate `expected_level` field.**
    Every other provider documents `score` as the probability-weighted expectation. Example from the docs:
    `"score": 0, "expected_level": 0.276`.
  - Response adds `token_usage` (total) next to `usage`; docs example shows nonzero `output_tokens`.

## Subquadratic (SubQ Snap)

Sources: [Decisions API](https://docs.subq.ai/endpoints/decisions-api/), [Models](https://docs.subq.ai/using-the-api/models/),
[llms-full.txt release notes](https://docs.subq.ai/llms-full.txt), [subq.ai/snap](https://subq.ai/snap).

- Models: `subq-snap-1.3` (2026-12-07), alias `subq-snap-latest`. 1.1 (2026-10-22), 1.2 (2026-11-11) retired and
  routed to 1.3. The same company has a text model line (`subq-savant-1.4`).
- `POST https://api.subq.ai/v1/systemone`, Bearer.
- **Largest limits:** 384K-token context; 1–256 questions; **2–2,500 options per choice**; score 2–10; up to 16
  images as `{"mediaType": "image/jpeg", "base64": "..."}` (no data: prefix, no URLs); 32 MiB body.
- Price: release notes say text $0.04, images $0.08 per 1M; the models page currently says "Free" for all rates.
- Errors: `{"detail": {"error_type": "validation_error", "message": "..."}}` (an object, not FastAPI's list);
  `402` insufficient credits; `529 overloaded_error`.
- Release note for 1.2: "Choice questions now return identical decisions regardless of option ordering."

## Base Labs at Baseten (bison, groundhog, mammoth, elephant, joey)

Sources: [Baseten Decision models](https://docs.baseten.co/inference/model-apis/decision-models),
[System One API ref](https://docs.baseten.co/reference/inference-api/system-one), [HF baselabs/bison-1](https://huggingface.co/baselabs/bison-1),
Baseten library pages for [mammoth-1](https://www.baseten.co/library/mammoth-1/), [bison-1](https://www.baseten.co/library/bison-1/),
[elephant-1](https://www.baseten.co/library/elephant-1/); [changelog 2026-10-21](https://www.baseten.co/resources/changelog/elephant-1-and-mammoth-1-available-on-baseten/).

- Models (slug → context): `decision-models/baseten-bison-latest` (31B, Gemma-4-31B base, 131k, $0.10),
  `baseten-groundhog-latest` (26B MoE ~4B active, 131k), `baseten-mammoth-27b-latest` (16k, $0.10),
  `baseten-elephant-9b-latest` (16k, $0.035), `baseten-joey-2b-latest` (16k, $0.01). Leaderboards label bison as
  "Base Labs" or "Baseten Bison 1"; both refer to the same model.
- Open weights on HF (`baselabs/*`), MIT on top of base-model licenses.
- `POST https://inference.baseten.co/v1/systemone`. Docs header says `Authorization: Bearer`; library page curl uses
  `Authorization: Api-Key $BASETEN_API_KEY`.
- Extensions: `service_tier` (`default` / `flex` ~90% price / `priority` 2×); `max_len` per-question token cap;
  `state` may be `{"messages": [...]}` (roles `user`/`assistant`), images only as `image_url` parts inside user
  messages (data URL or S3/GCS/Azure HTTPS URL), max 16 images.
- Limits: "at most 512 options across all questions. Each `noul` question counts as two options"; choice 1–255;
  score 1–10. Over-limit prompts are rejected, never truncated.
- Defaults: omitted `instructions` gets a type-specific default question.
- `usage.output_tokens`: "One token per question". Batch helper in Baseten's Performance Client
  (`batch_system_one()`).

## Perplexity (Decider)

Sources: [Decisions guide](https://docs.perplexity.ai/docs/decisions/decisions), [API ref](https://docs.perplexity.ai/api-reference/decisions-post),
[changelog](https://docs.perplexity.ai/docs/resources/changelog), [Decider for Mac](https://docs.perplexity.ai/docs/decisions/decider-for-mac).

- Models: `pplx-decider-v1.3` (27B, $0.02), `pplx-decider-flash-v1.3` (4B, $0.01), aliases `pplx-decider-latest`,
  `pplx-decider-flash-latest`; older v1.2, v1-27b; `pplx-decider-flash-v1.2` sunsets 2026-12-28. Also
  `guardian-1-decider` (security).
- `POST https://api.perplexity.ai/v1/decisions`, Bearer only ("an `x-api-key` header is not read"). **Path says
  "decisions" but the body is System One** (`state`, keyed `questions`, keyed `answers`).
- Extra type `locate` (v1.3 only): span extraction from a string `state`, returns `spans: [{start, end, text, score}]`.
- `mode: "web_grounding"`: fetches a URL-only state and runs one web search per question; billed $0.001/search,
  $0.0005/fetch; returns `search_results`, `fetched_results`.
- Batch API support for v1.3.
- Limits: <256K tokens for state + any one question; questions that don't fit are grouped and state re-billed; choice
  1–255; score 1–10; 8 images per request on 27B models, images as `image_url` parts anywhere in `state`; 32 MiB body.
  Rate limits 10 rps, 15M TPM (27B).
- Confidence formulas documented: choice `(p_top − 1/n)/(1 − 1/n)`; score `1 − spread/baseline` (an ordinal spread
  measure). Response `model` echoes the name sent (not the resolved version).
- Behavioral note: "`pplx-decider-v1.2` answers all questions in a request together, and each question sees the
  others." "Identical requests usually return identical numbers, but they can differ in the second decimal place."

## Nace.AI (Drex)

Sources: [Drex API](https://console.nace.ai/docs/drex), [API ref](https://console.nace.ai/docs/drex/api-reference/systemone),
[Models](https://console.nace.ai/docs/drex/reference/models), [Pricing](https://console.nace.ai/docs/drex/reference/pricing).

- Models: `drex-max-v2` (2026-12-11), `drex-max-v1.2` (2026-11-25), alias `drex-latest`; many retired IDs.
- `POST https://console.nace.ai/v1/systemone`, Bearer `nace_sk_...`. `model` is optional (defaults to drex-latest);
  `jev-latest` returns `422`.
- Limits: 1–512 questions, 255 options/levels, 262,144 tokens whole request, 4 MiB body, up to 8 top-level `images`.
  "Unknown top-level keys are ignored."
- Divergences: **score `legend` is an array by default**, switched to an object keyed by level index when the
  `User-Agent` identifies the TypeSafe SDK, LangChain.js, Vercel AI SDK, or pydantic-ai, or via header
  `X-Nace-Legend`. `noul` answers carry `confidence`. Responses add `evaluation_time_ms` and `request_id`.
  `usage.output_tokens` nonzero but unbilled.
- $0.04/1M (`drex-max-finance` $0.03); $5 signup credit.

## Inception (Mercury Decide)

Sources: [Decisions](https://docs.inceptionlabs.ai/capabilities/decisions), [Create a decision](https://docs.inceptionlabs.ai/api-reference/decisions/create-a-decision),
[Models](https://docs.inceptionlabs.ai/get-started/models). OpenAPI at `https://api.inceptionlabs.ai/openapi.json` (blocked here).

- `POST https://api.inceptionlabs.ai/v1/decisions`, model `mercury-decide`, Bearer. System One body on a `/decisions`
  path.
- Extra type `extract`: `criteria` is a map of 1–26 field names; returns `spans` per field with offsets and
  confidence, plus `not_stated` probabilities.
- Images: `image_url` parts anywhere in `state` or a question's `instructions` (not `criteria`), base64 only, 10 MiB
  each, 16 per request, 20 MiB body.
- choice 1–255, score 1–10, instructions optional. $0.02 promo / $0.04 list.

## Sciforium (Solon)

Sources: [Solon 1.0 page](https://www.sciforium.ai/models/solon-1-0), [HF sciforium/Solon-1.0](https://huggingface.co/sciforium/Solon-1.0),
[Artificial Analysis page](https://artificialanalysis.ai/decision-models/solon-1-0).

- Solon 1.0 (31B dense, Gemma 4 31B base, 256K context, text only) and Solon 1.0 Flash. Serves "POST /v1/decisions
  (OpenAI Decisions format) and POST /v1/systemone". AMD MI325X/MI355X. HF weights gated. $0.021/1M per Artificial
  Analysis; Sciforium's own page prints no price. I did not find a Sciforium API reference page.

## Celeris

Sources: [Decisions](https://docs.celeris.ai/decisions), [Models](https://docs.celeris.ai/models), [Pricing](https://docs.celeris.ai/pricing).

- `celeris-1.1-decision`, 131,072 context, text + images, **$0.004/1M** (cheapest found). Base URL is per-model:
  `https://inference.celeris.ai/celeris-1-decision/v1/...`.
- Serves **both** `POST /v1/systemone` (System One, "code written for Jev with the Jev SDK runs against it") and
  `POST /v1/decisions` (OpenAI Decisions, "Point the OpenAI SDK at the Celeris base URL", `openai>=3.26.0`).
- Extension `x_celeris.explain: true` returns one-sentence explanations per question (`x_celeris.explanations`).
  Images on SysOne via `x_celeris.images` (named base64 data URLs). Limits: 512 questions (64 with explain), 512
  options, 64 score levels, 8 images, 8 MiB body. Probabilities rounded to 2 decimals.

## Sarvam (Prism)

Sources: [Prism docs](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism), [Decision API ref](https://docs.sarvam.ai/api-reference/decisions/systemone.md),
[blog 2026-11-03](https://www.sarvam.ai/blogs/sarvam-prism), [HF sarvamai/prism](https://huggingface.co/sarvamai/prism).

- `sarvam-prism`: LoRA fine-tune of Sarvam 105B MoE, Apache 2.0 open weights (FP8, ~120 GB GPU). English, 10 Indian
  languages, Hinglish. Text only. ₹4/1M input. Also hosts Cloudflare's `clef` (₹20/1M).
- `POST https://api.sarvam.ai/v2/systemone` (note `/v2`). Auth `api-subscription-key` or Bearer. SDK
  `sarvamai` (`client.decisions.create`).
- Limits: 32,768 tokens per question, no cap on question count, 60 s timeout; choice 2–255, score 2–10. Unknown keys in
  a question return `422`; `temperature` returns `422`.
- Publishes an exact `confidence` definition for choice: `(p_top − 1/n)/(1 − 1/n)`.

## Upstage (Solar Decide, beta)

Source: [System One API](https://console.upstage.ai/api/systemone.md), [model page](https://console.upstage.ai/docs/models/solar-decide).

- `solar-decide`, `solar-decide-flash`, "served as a System One endpoint on Solar Mini 4", 512K context.
  `POST https://api.upstage.ai/v1/systemone`, Bearer. Beta; opt-in to beta terms required from 2026-12-23.
- **Choice limited to 2–26 options** because it reads logits of single-token labels A–Z. `instructions` required.
  `noul` "carries no separate confidence field". Price not found.

## Long tail (not profiled)

Seen on [LLM Reference's decision-model roster](https://www.llmreference.com/decision-models) and the
[Decision Models Digest directory](https://decisionmodelsdigest.com/models/) (84 entries) but not researched further:
Jina AI "Decision v1", Intern-AI "Sage Decision 1.5", China Telecom "Xing VL 2.0 Decision", Sber "CHORUS Router",
H2O.ai "H2O-Lightning" (local shim serves both `/v1/systemone` and `/v1/decisions`,
[HF commit](https://huggingface.co/h2oai/h2o-lightning-4b/commit/a06fa2be41c226d7e8985b306259474f829d1b74)), Together AI
"Tev1" (open, served by Ollama and vllm.cpp at `/v1/systemone`, [vllm.cpp doc](https://github.com/localai-org/vllm.cpp/blob/main/docs/models/tev1.md)),
Vectify "TypeLLM", Strands, Torchcast, Olaverse PurpleMIST, plus hundreds of community fine-tunes on the
[HF Decision Index board](https://huggingface.co/datasets/multimodalart/decision-index-leaderboard) (384 entries).
NVIDIA Dynamo and Ollama serve any model behind both contracts ([Dynamo docs](https://docs.nvidia.com/dynamo/decision-model/apis.md));
serving stacks and gateways belong to the other subtopics.

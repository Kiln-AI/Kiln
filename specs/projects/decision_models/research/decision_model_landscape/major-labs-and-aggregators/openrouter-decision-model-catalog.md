# OpenRouter Decision-Model Catalog (snapshot 2026-12-16)

Pulled live from OpenRouter's public Models API on 2026-12-16:

```
GET https://openrouter.ai/api/v1/models?output_modalities=decisions
GET https://openrouter.ai/api/v1/models/<slug>/endpoints
```

The catalog filter `output_modalities=decisions` is OpenRouter's documented way to discover decision models ([Decisions guide](https://openrouter.ai/docs/guides/features/decisions)). 58 entries came back (including `~` aliases and `:free` variants). This is the broadest single list of decision models I found anywhere, and it is the practical answer to "who are the big ones": OpenAI, Google, Microsoft, NVIDIA, Cloudflare, Perplexity, Together, Baseten, LangChain, HeyGen and a long tail of startups are all here.

Notes on reading the table:

- **"Listed" is OpenRouter's `created` timestamp**, i.e. when OpenRouter added the model, not necessarily the vendor's launch date. It matches vendor launch dates where I cross-checked (Jev 1.13 2026-09-18 vs TypeSafe launch 09-15; `openai/gpt-6-luna-decisions` 2026-10-06 = OpenAI public beta; `google/gemini-decision-1` 2026-11-11 = Google launch; `google/gemini-decision-2` 2026-12-15 = Google changelog).
- **Price** is OpenRouter's `pricing.prompt` × 1e6. `pricing.completion` is `0` for every entry. Two models also charge per request (`parallel/decisions-fast`, `langchain/raven-1`).
- **Open weights** is OpenRouter's `is_open_weight` / `hugging_face_id` metadata, not independently verified on Hugging Face.
- **AA decision_index** is the `benchmarks.artificial_analysis.decision_index` field OpenRouter returns (Artificial Analysis appears to publish a "Decision Index"; I did not research its methodology — belongs to "Use cases"/"Standards").
- Every entry lists `endpoints: ["/api/v1/decisions"]` (a few also `/api/alpha/extractions`); none is callable on chat completions.

## Serving providers (from `/endpoints`)

| Model family | Served on OpenRouter by |
|---|---|
| `openai/gpt-6-luna-decisions` | OpenAI |
| `google/gemini-decision-1` | Google AI Studio |
| `google/gemini-decision-2` | Google Vertex (`google-vertex/global`) and Google AI Studio |
| `microsoft/microsoft-decision-1`, `-1.1` | Azure |
| `nvidia/nemotron-3.5-decision-8b` | DeepInfra (bf16) |
| `cloudflare/clef`, `clef-flash` | Cloudflare, DeepInfra (fp8), PrimeIntellect |
| `cloudflare/clef-2`, `clef-omni`, `clairic` | Cloudflare |
| `togethercomputer/tev1-4b-experimental` | Together |
| `baseten/*` (joey, elephant, mammoth, bison, groundhog) | BaseTen |
| `nace-ai/drex-*` | DeepInfra |
| `typesafe/jev-*` | TypeSafe (plus a `typesafe/zdr` endpoint) |
| `upstage/solar-decide*` | Upstage (plus ZDR endpoint) |
| `jaredpalmer/kev-4b` | SiliconFlow |
| others (Perplexity, Liquid, HeyGen, Morph, Respan, ScaleDown, Parallel, LangChain) | their own vendor |

So the big inference hosts that actually serve decision models today are **OpenAI, Google (AI Studio + Vertex), Azure, Cloudflare, Together, DeepInfra, BaseTen, PrimeIntellect, SiliconFlow** — but every one of them reaches OpenRouter through a per-provider Decisions adapter, not chat completions (see [openrouter-decisions-api.md](./openrouter-decisions-api.md)).

## Full table

| Listed (UTC) | OpenRouter ID | Name | Context | Input $/M | Per-request | Input modalities | Open weights (HF id) | AA decision_index |
|---|---|---|---|---|---|---|---|---|
| 2026-09-18 | `typesafe/jev-1.13` | TypeSafe: Jev 1.13 | 262144 | $0.042 |  | text, image | no |  |
| 2026-09-18 | `~typesafe/jev-latest` | TypeSafe: Jev Latest | 262144 | $0.042 |  | text, image | no |  |
| 2026-09-25 | `jaredpalmer/kev-4b` | Jared Palmer: Kev 4B | 8192 | $0.042 |  | text | yes (`jaredpalmer/kev-4b`) |  |
| 2026-09-26 | `respan/span-01-lite` | Respan: Span-01 Lite | 0 | $0 |  | text | no |  |
| 2026-09-26 | `respan/span-01-lite:free` | Respan: Span-01 Lite (free) | 0 | $0 |  | text | no |  |
| 2026-09-26 | `respan/span-01` | Respan: Span-01 | 0 | $0.02 |  | text | no |  |
| 2026-09-28 | `upstage/solar-decide` | Upstage: Solar Decide | 524288 | $0.05 |  | text | no |  |
| 2026-09-30 | `togethercomputer/tev1-4b-experimental` | Together: Tev1 4B Experimental | 32768 | $0.042 |  | text | yes (`togethercomputer/Tev1-4B-experimental`) |  |
| 2026-10-01 | `cloudflare/clef` | Cloudflare: Clef | 65537 | $0.192 |  | text, image | yes (`Cloudflare/clef`) | 60 |
| 2026-10-01 | `cloudflare/clef-flash` | Cloudflare: Clef Flash | 24576 | $0.038 |  | text, image | yes (`Cloudflare/clef-flash`) |  |
| 2026-10-06 | `openai/gpt-6-luna-decisions` | OpenAI: GPT-6 Luna Decisions | 1050000 | $0.1 |  | text, image | no | 60 |
| 2026-10-08 | `upstage/solar-decide-flash` | Upstage: Solar Decide Flash | 524288 | $0.05 |  | text | no |  |
| 2026-10-09 | `cloudflare/clef-omni` | Cloudflare: Clef Omni | 65536 | $0.15 |  | text, image, audio, video | yes (`Cloudflare/clef-omni`) | 58 |
| 2026-10-09 | `microsoft/microsoft-decision-1` | Microsoft: Microsoft-Decision-1 | 32768 | $0.042 |  | text | no | 62 |
| 2026-10-13 | `scaledown/classify-1` | ScaleDown: Classify-1 | 1000000 | $0.04 |  | text, image, file | no |  |
| 2026-10-14 | `~perplexity/pplx-decider-latest` | Perplexity: Decider Latest | 262144 | $0.02 |  | text, image | no |  |
| 2026-10-14 | `~perplexity/pplx-decider-latest:free` | Perplexity: Decider Latest (free) | 262144 | $0 |  | text, image | no |  |
| 2026-10-14 | `typesafe/jev-1.14` | TypeSafe: Jev 1.14 | 262144 | $0.042 |  | text, image | no | 66 |
| 2026-10-15 | `liquid/d1-ultra` | LiquidAI: d1-ultra | 32768 | $0.042 |  | text, image | no | 71 |
| 2026-10-16 | `respan/span-02` | Respan: Span-02 | 131072 | $0.01 |  | text, image | no |  |
| 2026-10-16 | `~perplexity/pplx-decider-flash-latest` | Perplexity: Decider Flash Latest | 262144 | $0.01 |  | text, image | no |  |
| 2026-10-16 | `~perplexity/pplx-decider-flash-latest:free` | Perplexity: Decider Flash Latest (free) | 262144 | $0 |  | text, image | no |  |
| 2026-10-16 | `perplexity/pplx-decider-v1.2` | Perplexity: Decider V1.2 | 262144 | $0.02 |  | text, image | yes (`perplexity-ai/pplx-decider-v1.2`) | 70 |
| 2026-10-16 | `perplexity/pplx-decider-flash-v1.2` | Perplexity: Decider Flash V1.2 | 262144 | $0.01 |  | text, image | yes (`perplexity-ai/pplx-decider-flash-v1.2`) | 60 |
| 2026-10-21 | `nace-ai/drex-max` | Nace.AI: Drex Max | 262144 | $0.06 |  | text, image | no |  |
| 2026-10-21 | `baseten/elephant-1` | Baseten: Elephant 1 | 16384 | $0.035 |  | text, image | yes (`baselabs/elephant-1`) | 66 |
| 2026-10-21 | `baseten/mammoth-1` | Baseten: Mammoth 1 | 16384 | $0.1 |  | text, image | yes (`baselabs/mammoth-1`) | 71 |
| 2026-10-27 | `~liquid/d1-latest` | LiquidAI: d1 Latest | 65536 | $0.02 |  | text, image | no |  |
| 2026-10-27 | `~liquid/d1-ultra-latest` | LiquidAI: d1-ultra Latest | 65536 | $0.042 |  | text, image | no |  |
| 2026-10-29 | `baseten/joey-1` | Baseten: Joey 1 | 16384 | $0.01 |  | text, image | yes (`baselabs/joey-1`) |  |
| 2026-11-03 | `cloudflare/clairic` | Cloudflare: Clairic | 65536 | $0.1 |  | text, image | yes (`Cloudflare/clairic`) |  |
| 2026-11-03 | `morph/reflex` | Morph: Reflex | 65536 | $0.042 |  | text, image | no |  |
| 2026-11-06 | `parallel/decisions-fast` | Parallel: Decisions Fast | 32000 | $0 | $0.001 | text | no |  |
| 2026-11-10 | `nace-ai/drex-max-finance` | Nace.AI: Drex Max Finance | 262144 | $0.06 |  | text, image | no |  |
| 2026-11-11 | `google/gemini-decision-1` | Google: Gemini Decision 1 | 262144 | $0.1 |  | text, image, audio, video, file | no | 66 |
| 2026-11-12 | `perplexity/pplx-decider-v1.3:free` | Perplexity: Decider V1.3 (free) | 262144 | $0 |  | text, image | no | 70 |
| 2026-11-12 | `perplexity/pplx-decider-flash-v1.3:free` | Perplexity: Decider Flash V1.3 (free) | 262144 | $0 |  | text, image | no | 64 |
| 2026-11-13 | `heygen/heygen-decision-1` | HeyGen: HeyGen Decision 1 | 262144 | $0.14 |  | text, image, video, audio | no |  |
| 2026-11-13 | `heygen/heygen-decision-1-turbo` | HeyGen: HeyGen Decision 1 Turbo | 262144 | $0.09 |  | text, image, video, audio | no |  |
| 2026-11-16 | `liquid/d1.2` | LiquidAI: d1.2 | 65536 | $0.02 |  | text, image | no | 69 |
| 2026-11-17 | `microsoft/microsoft-decision-1.1` | Microsoft: Microsoft-Decision-1.1 | 32768 | $0.042 |  | text, image | no | 68 |
| 2026-11-20 | `baseten/bison-1` | Baseten: Bison 1 | 135168 | $0.1 |  | text, image | yes (`baselabs/bison-1`) |  |
| 2026-11-20 | `baseten/groundhog-1` | Baseten: Groundhog 1 | 131072 | $0.035 |  | text, image | yes (`baselabs/groundhog-1`) |  |
| 2026-11-26 | `antdigital/lingdt-decision-fast-1.0:free` | Ant Digital: LingDT Decision Fast 1.0 (free) | 32768 | $0 |  | text | yes (`antdigital-ai/LingDT-Decision-Fast-1.0`) |  |
| 2026-11-30 | `liquid/d1.3-ultra` | LiquidAI: d1.3-ultra | 65536 | $0.042 |  | text, image | no | 76 |
| 2026-12-08 | `morph/prism` | Morph: Prism | 16384 | $0.042 |  | text | no |  |
| 2026-12-11 | `cloudflare/clef-2` | Cloudflare: Clef 2 | 65536 | $0.24 |  | text, image | yes (`cloudflare/clef-2`) |  |
| 2026-12-14 | `nace-ai/drex-max-v2` | Nace.AI: Drex Max v2 | 262144 | $0.06 |  | text, image | no | 77 |
| 2026-12-15 | `liquid/d1.3` | LiquidAI: d1.3 | 65536 | $0.02 |  | text, image | no |  |
| 2026-12-15 | `~google/gemini-decision-latest` | Google: Gemini Decision Latest | 262144 | $0.1 |  | text, image, audio, video, file | no |  |
| 2026-12-15 | `google/gemini-decision-2` | Google: Gemini Decision 2 | 262144 | $0.1 |  | text, image, audio, video, file | no | 79 |
| 2026-12-15 | `~perplexity/guardian-decider-latest` | Perplexity: Guardian Decider Latest | 262144 | $0.02 |  | text, image | no |  |
| 2026-12-16 | `nvidia/nemotron-3.5-decision-8b` | NVIDIA: Nemotron 3.5 Decision 8B | 131072 | $0.042 |  | text | yes (`nvidia/NVIDIA-Nemotron-3.5-Decision-8B-BF16`) |  |
| 2026-12-16 | `nvidia/nemotron-3.5-decision-8b:free` | NVIDIA: Nemotron 3.5 Decision 8B (free) | 131072 | $0 |  | text | yes (`nvidia/NVIDIA-Nemotron-3.5-Decision-8B-BF16`) |  |
| 2026-12-16 | `perplexity/guardian-1-decider` | Perplexity: Guardian 1 Decider | 262144 | $0.02 |  | text, image | no |  |
| 2026-12-16 | `langchain/raven-1` | LangChain: raven-1 | 5000000 | $0.0025 | $0.00075 | text | no |  |
| 2026-12-16 | `langchain/raven-1:free` | LangChain: raven-1 (free) | 5000000 | $0 |  | text | no |  |
| 2026-12-16 | `typesafe/jev-1.16` | TypeSafe: Jev 1.16 | 262144 | $0.021 |  | text, image | no |  |

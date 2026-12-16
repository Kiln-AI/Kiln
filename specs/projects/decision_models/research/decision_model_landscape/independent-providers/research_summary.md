# Independent providers

## Bottom Line

The independent decision-model market is large (a dozen hosted providers, hundreds of open-weight community models)
and has converged on TypeSafe's **System One** wire format: `POST …/systemone` with `{model, state, questions:
{name: {type, instructions, criteria}}}` returning `{model, answers: {name: …}, usage}`, with `noul` / `choice` /
`score` as the shared question types. Every provider profiled implements that core, most say outright they are
"Jev-compatible", and several document using TypeSafe's own SDK against their base URL. The rest diverges: media
inputs (five incompatible designs), extra question types (box, multi-label, ranking, extraction, locate), the meaning
of `confidence`, and even of `score` at one provider. Paths and auth also differ, and two providers (Perplexity,
Inception) put a System One body on a `/v1/decisions` path, which is also the path OpenAI uses for its own different
contract. The user's "Clef" is Cloudflare's open-weight family. "Luna" is OpenAI's GPT-6 Luna on OpenAI's Decisions
API, so it belongs to the Major labs subtopic. For Kiln, a single System One client with per-provider base URL, auth
header and small quirks would cover almost every independent provider for text-only noul/choice/score, and those
types are all that eval judges need.

## Key Findings

- **System One is the de facto standard among independents.** Cloudflare Clef, Liquid d1, Fastino GLiDE, SubQ Snap,
  Baseten/Base Labs, Perplexity Decider, Nace Drex, Inception Mercury Decide, Sarvam Prism, Upstage Solar Decide and
  Celeris all accept the System One body and return the System One answers ([catalog](./provider-catalog.md)).
  Liquid: "implements TypeSafe's System One API, so the official TypeSafe SDKs work"
  ([Liquid docs](https://docs.liquid.ai/api/guides/decisions)). Cloudflare: "fully Jev-API compatible"
  ([blog](https://blog.cloudflare.com/clef-decision-models/)).
- **Some independents also speak OpenAI's Decisions shape.** Celeris and Sciforium serve both `/v1/systemone` and
  OpenAI-format `/v1/decisions` ([Celeris](https://docs.celeris.ai/decisions), [Sciforium](https://www.sciforium.ai/models/solon-1-0));
  so do H2O's shim and NVIDIA Dynamo. A dual-contract world is forming, with System One the larger camp among
  independents.
- **The path does not identify the contract.** Perplexity and Inception use `/v1/decisions` with System One bodies
  ([Perplexity](https://docs.perplexity.ai/api-reference/decisions-post), [Inception](https://docs.inceptionlabs.ai/capabilities/decisions)).
- **Core semantics mostly agree, but `confidence` does not.** At least five definitions are in use (rescaled top
  probability, top1−top2 margin, normalized entropy, ordinal spread, unspecified), and Fastino's `score` is the argmax
  level, with the expectation in `expected_level` ([Fastino](https://docs.fastino.ai/inference/systemone)). Every
  provider returns full `probabilities`, so Kiln should derive what it needs from those ([divergences](./wire-format-divergences.md)).
- **Jev has moved since Kiln's integration.** Jev 1.14 (2026-10-14) added an opt-in `box` type and images via an
  `assets` reference map. Jev 1.16 launched today (2026-12-16) as the first 24-month LTS model. Pricing is now
  primary-sourced ($0.042/1M input), and there is no question-count cap, only 64k per-request / 32k per-question token
  limits, raisable to 262k by header ([TypeSafe models](https://docs.typesafe.ai/models), [updates](./typesafe-jev-updates.md)).
- **Clef is Cloudflare's, open-weight (Apache 2.0), four models.** Clef 2, Clef, Clef-flash and Clef-omni on Workers
  AI ($0.038–$0.24/1M), up to 64 questions, multimodal through `images`/`audio`/`videos` extensions. Hosted Clef
  silently truncates long text state, where others reject. Also hosted by DeepInfra and Sarvam ([clef doc](./cloudflare-clef.md)).
- **Liquid d1 has the richest type system:** multi-label choice, ranked choice, numeric estimates with intervals, text,
  number and date extraction, spans, boxes, and audio timestamps. The TypeSafe SDK cannot parse those answers
  ([Liquid d1](https://docs.liquid.ai/lfm/models/d1)).
- **Quality leadership has left the originator.** On the Artificial Analysis Decision Index v2.1 (2026-12-14), Fastino
  GLiDE v1.3 (79.1), SubQ Snap 1.3, Liquid d1.3-ultra and Base Labs Bison lead. Jev 1.14 is 20th (66.2), GPT-6 Luna is
  29th, and Clef is 28th ([BenchLM mirror](https://benchlm.ai/benchmarks/artificial-analysis-decision-index), [benchmarks](./benchmarks-and-pricing.md)).
- **Cheap, fast, input-only billing everywhere.** $0.004–$0.24 per 1M input tokens, output free, 60–360 ms per task
  on AA. Open weights exist for Clef, GLiDE, Base Labs, Sarvam Prism, small Liquid models and many community models,
  so local serving via SGLang, Ollama or vLLM at `/v1/systemone` is realistic.
- **Version churn is high.** Liquid and SubQ deprecated or silently rerouted versions within weeks. Every vendor
  warns probabilities shift between versions. Pinning versions and re-calibrating thresholds belongs in Kiln's design.

## Details

- [provider-catalog.md](./provider-catalog.md): per-provider profile (company, model IDs, endpoint, auth, limits,
  pricing, extensions, SDKs, open weights) for Liquid, Fastino, SubQ, Base Labs/Baseten, Perplexity, Nace, Inception,
  Sciforium, Celeris, Sarvam and Upstage, plus a long-tail list. Read it when choosing which providers to support.
- [typesafe-jev-updates.md](./typesafe-jev-updates.md): what changed in Jev and `typesafe-sdk` since Kiln's
  integration (1.14, 1.16 LTS, box, images, pricing, limits, zstd default). Read it before touching the Jev adapter.
- [cloudflare-clef.md](./cloudflare-clef.md): Clef models, hosting, raw JSON-schema-level request and response,
  media limits, latency. Read it for Clef specifics.
- [wire-format-divergences.md](./wire-format-divergences.md): field-by-field differences across System One
  implementations (paths, auth, required fields, limits, confidence and score semantics, media designs, extra types,
  errors). Read it when designing a provider-agnostic client or primitive.
- [benchmarks-and-pricing.md](./benchmarks-and-pricing.md): AA Decision Index and community board, price ladder,
  lifecycle and deprecation behavior.

## Open Questions / Gaps

- TypeSafe's OpenAPI (`api.typesafe.ai/openapi.json`), Inception's OpenAPI, and Hugging Face API calls were blocked
  by the sandbox proxy. TypeSafe's schema was read through the SDK's generated models (0.7.6) instead; HF model cards
  through a fetch tool.
- Sciforium's API reference was not found; its auth and request specifics are unverified beyond "serves both
  `/v1/decisions` (OpenAI format) and `/v1/systemone`".
- Pricing for Upstage Solar Decide was not found. SubQ's pricing is contradictory ($0.04 per the release notes,
  "Free" on the models page).
- Calibration quality per provider (ECE/Brier) is only partly covered (Bison Brier 0.14, Jev ECE 0.074, from vendor
  or mirror pages). That analysis belongs to the Use-cases subtopic.
- The leaderboard numbers come from mirrors (BenchLM, ModelChoice) and Cloudflare's self-run board, not from
  Artificial Analysis's own table.
- Perplexity's open-weight status is unclear: a roster lists it as open source, but I found only a GGUF shipped
  inside a Mac app, not a public weights repo.
- Whether TypeSafe intends System One as an open spec (governance, versioning) was not researched. That is the
  Standards subtopic's question.

## Sources

- [TypeSafe docs: Models](https://docs.typesafe.ai/models) — Jev versions, pricing, limits, aliases, LTS; read 2026-12-16
- [TypeSafe model changelog](https://docs.typesafe.ai/changelog) — Jev 1.14 (2026-10-14), 1.16 (2026-12-16)
- [TypeSafe images doc](https://docs.typesafe.ai/images) — `assets` design, image limits
- [TypeSafe Python SDK changelog](https://docs.typesafe.ai/go/python-changelog) — 0.7.x changes
- `typesafe-sdk` 0.7.6 on PyPI (2026-11-25) — generated wire models (`box`, `assets`)
- [TypeSafe blog: Jev 1.14](https://typesafe.ai/blog/jev-1-14) — 2026-10-14
- [Cloudflare Workers AI: Decision models](https://developers.cloudflare.com/workers-ai/concepts/decision-models/) — Clef family, Jev via AI Gateway
- Cloudflare model pages and raw schemas for [clef-2](https://developers.cloudflare.com/workers-ai/models/clef-2/), [clef-omni](https://developers.cloudflare.com/workers-ai/models/clef-omni/), clef, clef-flash — request and response schema, limits, price
- [Cloudflare blog: Introducing Clef](https://blog.cloudflare.com/clef-decision-models/) — 2026-10-01; [Clef-omni](https://blog.cloudflare.com/clef-faster-cheaper-multimodal/) — 2026-10-09; [Clef 2 changelog](https://developers.cloudflare.com/changelog/post/2026-12-11-clef-2-workers-ai/index.md) — 2026-12-11
- [HF Cloudflare/clef](https://huggingface.co/Cloudflare/clef), [HF Cloudflare/clef-2](https://huggingface.co/Cloudflare/clef-2) — architecture, license, self-hosting
- [Liquid AI: Make decisions](https://docs.liquid.ai/api/reference/decision-models/make-decisions) (2026-11-18), [Hosted d1](https://docs.liquid.ai/lfm/models/d1), [Decisions guide](https://docs.liquid.ai/api/guides/decisions) (2026-12-11)
- [Fastino: Call GLiDE](https://docs.fastino.ai/inference/systemone), [GLiDE capabilities](https://docs.fastino.ai/concepts/glide-capabilities), [HF GLiDE-27B](https://huggingface.co/fastino/GLiDE-27B/blob/main/README.md)
- [SubQ Decisions API](https://docs.subq.ai/endpoints/decisions-api/), [SubQ release notes](https://docs.subq.ai/llms-full.txt) — Snap 1.1 to 1.3
- [Baseten decision models](https://docs.baseten.co/inference/model-apis/decision-models), [Baseten System One ref](https://docs.baseten.co/reference/inference-api/system-one), [HF baselabs/bison-1](https://huggingface.co/baselabs/bison-1)
- [Perplexity Decisions guide](https://docs.perplexity.ai/docs/decisions/decisions), [API ref](https://docs.perplexity.ai/api-reference/decisions-post)
- [Nace Drex API ref](https://console.nace.ai/docs/drex/api-reference/systemone), [Models](https://console.nace.ai/docs/drex/reference/models), [Pricing](https://console.nace.ai/docs/drex/reference/pricing)
- [Inception Decisions](https://docs.inceptionlabs.ai/capabilities/decisions), [Create a decision](https://docs.inceptionlabs.ai/api-reference/decisions/create-a-decision)
- [Sciforium Solon 1.0](https://www.sciforium.ai/models/solon-1-0), [AA Solon page](https://artificialanalysis.ai/decision-models/solon-1-0)
- [Celeris Decisions](https://docs.celeris.ai/decisions), [Celeris Pricing](https://docs.celeris.ai/pricing)
- [Sarvam Prism docs](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism), [Sarvam Decision API ref](https://docs.sarvam.ai/api-reference/decisions/systemone.md), [Sarvam blog](https://www.sarvam.ai/blogs/sarvam-prism) — 2026-11-03
- [Upstage System One API](https://console.upstage.ai/api/systemone.md) — beta
- [DeepInfra Clef integration](https://docs.deepinfra.com/integrations/clef) — third-party hosting of Clef
- [BenchLM mirror of AA Decision Index v2.1](https://benchlm.ai/benchmarks/artificial-analysis-decision-index) — 2026-12-14 snapshot
- [HF Decision Index leaderboard dataset](https://huggingface.co/datasets/multimodalart/decision-index-leaderboard) — community board v0.4.1
- [Cloudflare Clef leaderboard](https://clef-evals.workers-ai-mle.workers.dev) — Decision Index 0.2.1, built 2026-10-01
- [OpenAI Decisions guide](https://developers.openai.com/api/docs/guides/decisions) — only to identify "Luna" (details in Major labs subtopic)

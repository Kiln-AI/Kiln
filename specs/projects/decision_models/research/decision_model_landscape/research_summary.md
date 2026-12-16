# Research: Decision Model Landscape

## Bottom Line

Decision models are now a mainstream model type. OpenAI (`gpt-6-luna`), Google (`gemini-decision-1/2`), Microsoft, Cloudflare (Clef) and about a dozen startups ship them, and OpenRouter lists 58 of them. Every provider uses a **dedicated endpoint**, not a chat-completions extension. All of them share one core: one input state, N named questions of type yes/no (`noul`/`predicate`), `choice` or `score`, and answers that carry a probability distribution. Billing is on input tokens only.

No standards body governs the API. The de facto standard is TypeSafe's **System One** wire shape, which most independents, Microsoft's own models, Cloudflare, OpenRouter, vLLM and SGLang speak. **OpenAI's Decisions shape** is the one real rival. Vercel AI Gateway adopted it, and Google uses a hybrid that is closer to System One. Translating between the two is mechanical. The thing that does not port is `confidence`, which means something different at nearly every provider. The distribution is the only signal that compares across providers.

For Kiln's design question, the ecosystem points to **both shapes, layered**. Build a low-level `(state, questions) → typed answers + distributions` primitive, which routing needs. Build the task adapter and eval judges (P1) as thin layers that map output schemas onto questions. LiteLLM, which Kiln already depends on, supports both dialects natively. Kiln's pinned version lacks the Gemini provider.

## Key Findings

- **Each offering is a new endpoint and a new model type, not a chat mode.** OpenAI `/v1/decisions` (GA 2026-10-22) runs as a mode of `gpt-6-luna`. Google's decision models are dedicated and error on `generateContent`. Microsoft serves both dialects on Azure. Anthropic and AWS Bedrock have no decision models. ([major labs](./major-labs-and-aggregators/research_summary.md))
- **The project overview's names, resolved.** "Luna" is OpenAI's GPT-6 Luna on the Decisions API. "Clef" is Cloudflare's open-weight (Apache 2.0) family of four models on Workers AI, also hosted by DeepInfra and Sarvam. ([independent providers](./independent-providers/research_summary.md))
- **System One is the de facto standard; OpenAI's shape is the rival.** The two shapes differ:
  - System One: `state`, a keyed `questions` map, `noul`/`choice`/`score` with `criteria`, and keyed answers.
  - OpenAI: `input`, a question array, `predicate`/`choice`/`score` with `choices`/`levels`, an answer array, and per-question refusals.

  The only written spec is Open System One, a superset with one contributor and no adoption. ([standards](./standards-and-convergence/research_summary.md))
- **The URL path does not identify the dialect.** `/v1/decisions` carries OpenAI bodies at OpenAI, LiteLLM, Vercel and vLLM. It carries System One bodies at OpenRouter, Perplexity, Inception, DeepInfra and Portkey. Kiln must configure the dialect per provider. ([standards](./standards-and-convergence/research_summary.md), [independent providers](./independent-providers/research_summary.md))
- **`confidence` is not portable, and semantics drift between versions.** There are at least five definitions: rescaled top probability, margin, entropy, spread, and undocumented (OpenAI, TypeSafe). Gemini Decision 1 → 2 changed yes/no clipping and the meaning of score confidence under an unchanged request. Liquid and SubQ silently rerouted model versions. Kiln has to pin thresholds to model versions. ([all three API subtopics](./standards-and-convergence/research_summary.md))
- **Gateways and SDKs treat decision models as a separate model type.**
  - LiteLLM has `litellm.decisions` and `litellm.systemone` since v1.104.2. This overturns the Jev research's finding that LiteLLM had no SDK support.
  - OpenRouter has one System One superset API, with adapters for each provider and capability errors.
  - Vercel AI SDK has `DecisionModelV4`.
  - LangChain has `BaseDecisionModel`.
  - OpenInference has a `DECISION` span kind.

  ([standards](./standards-and-convergence/research_summary.md), [major labs](./major-labs-and-aggregators/research_summary.md))
- **Frameworks mostly built a primitive; a minority map schemas onto questions.** LangChain, AI SDK, LangSmith, Langfuse and Opik expose a standalone primitive or a dedicated evaluator type. DSPy, Pydantic AI and MLflow map an output schema onto questions, the way Kiln's Jev adapter does. Several frameworks let an LLM answer a decision request through structured output, so the "decision model" works as an interface over any LLM. ([use cases](./use-cases-and-integration/research_summary.md))
- **As eval judges, decision models are cheaper but trail on harder tasks.**
  - On closed criteria they tie LLM judges at roughly 5–350× lower cost, with lower latency and lower variance.
  - They trail on ordinal rubrics and agent traces, and they give no rationale.
  - Calibration depends on the task and is often overconfident. Platt scaling helps.
  - A Score answer is the same probability-weighted expected level that G-Eval reads from logprobs.
  - The recommended pattern is screen-then-judge, which mainly saves cost.
  - Microsoft Foundry previewed a decision model as a built-in judge.

  ([use cases](./use-cases-and-integration/research_summary.md), [major labs](./major-labs-and-aggregators/research_summary.md))
- **Routing by difficulty or reasoning effort is built and shipping, with mixed results.** Examples are OpenRouter's Jev Router, LangChain `ModelRouterMiddleware` and a Gemini `thinking_level` router. Savings on benchmarks did not fully carry over to real traffic. One study found OpenAI's zero-shot difficulty signals worse than a tiny local router. Decision models work as one input to a threshold-and-cost policy. They are not a drop-in router. ([use cases](./use-cases-and-integration/research_summary.md))
- **Jev has moved on since Kiln's integration.** Jev 1.14 added `box` and images. Jev 1.16 LTS launched 2026-12-16. Jev has no question-count cap, only token limits. It now ranks 20th on the AA Decision Index, led by Fastino GLiDE, SubQ Snap, Liquid d1 and Base Labs Bison. ([independent providers](./independent-providers/research_summary.md))

## Implications

- **Neutral model.** Use the System One vocabulary internally. Write an adapter for each dialect: System One-compatible (base URL, auth, small quirks), OpenAI, and Gemini. LiteLLM or OpenRouter can serve as an optional single backend. Kiln's LiteLLM pin needs ≥1.108.16 LTS for Gemini.
- **First-class data.** Make P(true), the full distribution and the expected score first-class. Store the provenance of each probability (native, logprob or verbalized). Keep `confidence` as provider metadata and never use it for portable thresholds. Carry a capability profile per model: question types, maximum options, levels and questions, and media. Validate requests against it before sending.
- **Layering.** The primitive takes questions per call, works for routing, and can be backed by an LLM. The task adapter and eval judges sit on top of it as schema-to-question mappings. This keeps the Jev "as task" path, so users can compare against LLMs, without making it the only entry point.
- **Evals (P1).** Compute the G-Eval-style weighted score from the native distribution. Support per-judge thresholds and optional recalibration. Strip LLM-only prompt parts such as CoT and output-format instructions. Decide whether an LLM should explain failures or uncertain items.
- **For the spec to settle:**
  - which normalised score to store per eval output type (the tools disagree)
  - whether LLM-backed decision calls are in scope
  - whether to build a cascade or escalation feature
  - version pinning and recalibration when a provider updates a model
  - media and extra question types (`box`, multi-label, extraction), which are not portable
- **Text-only `noul`/`choice`/`score` is all eval judges need.** Only those three types work everywhere.

## Conflicts and Uncertainty

- **Whether probabilities are always returned.** The independent-providers subtopic says every System One provider returns full `probabilities`. OpenRouter's unified shape makes them optional, returned "when the provider returns them", and OpenAI `predicate` returns a bare probability. The evidence leans toward treating the distribution as near-universal but not guaranteed through gateways.
- **System One adoption.** The standards subtopic sourced several adopters only from blogs. The independent-providers subtopic confirmed Perplexity, Inception, Liquid, Upstage, Fastino and Nace from their own docs. Strands Decider is still unconfirmed by a primary source, though LiteLLM lists a `strands_decider` provider.
- **`score` semantics.** The converged core is the expected level. Fastino returns the argmax level, with the expectation in `expected_level`.
- **Primary docs that conflict.** Gemini's guide says safety blocks return HTTP 400, while its reference describes `prompt_feedback` with empty answers. Fireworks `rune` is Serverless according to Fireworks but private preview according to LiteLLM; the research used Fireworks. SubQ pricing is listed as both $0.04 and free.
- **The aggregators disagree on dialect.** OpenRouter uses System One and Vercel uses OpenAI's shape, so neither dialect has won outright. The market is moving fast: OpenRouter v1 and Gemini Decision 2 both launched on 2026-12-15.

## Gaps

- **No vendor defines its `confidence` formula** (OpenAI and TypeSafe included). Closing this needs vendor statements or controlled API calls.
- **No authenticated API calls were made.** All shapes come from docs, SDK sources and OpenRouter's public models list. A spike of live calls per dialect would confirm the shapes and OpenRouter's translation behaviour.
- **Sources blocked by the sandbox proxy:** TypeSafe's and Inception's OpenAPI files, Open System One's OpenAPI, and several GitHub repos and PRs. Schemas were read through SDK sources and other routes instead.
- **Bedrock decisions endpoint.** LiteLLM docs imply one exists. AWS docs show none. Unresolved.
- **No measured comparison of G-Eval logprobs against native decision-model distributions** on the same rubric. The link between them is analytical only. A Kiln-side experiment would close this.
- **Calibration data is thin and mostly about Jev.** OpenAI and Gemini have little independent data. Judge benchmarks are small, often with labels produced by LLMs.
- **Leaderboard figures come from mirror sites**, not from Artificial Analysis directly.
- **Missing or uncertain provider details:** the Sciforium API reference, Upstage pricing, Together and Groq native endpoints (absence inferred from searches), and whether OpenAI Batch accepts `/v1/decisions`.
- **No evidence on whether TypeSafe intends to open-govern System One.**

## Subtopics

- [Independent providers](./independent-providers/research_summary.md): TypeSafe, Cloudflare Clef, Liquid, Fastino, SubQ, Perplexity and the others. Nearly all speak System One. `confidence` and extra types diverge. Jev is no longer the quality leader.
- [Major labs and aggregators](./major-labs-and-aggregators/research_summary.md): OpenAI, Google and Microsoft each ship a dedicated endpoint. OpenRouter (System One, 58 models) and Vercel (OpenAI shape) aggregate. LiteLLM supports both dialects. Anthropic and Bedrock have none.
- [Standards and convergence](./standards-and-convergence/research_summary.md): there is no formal standard. System One is the de facto shape and OpenAI's is the rival. Every SDK and gateway treats decision models as a separate model type, and `confidence` is the unportable part.
- [Use cases and integration patterns](./use-cases-and-integration/research_summary.md): eval judging, guardrails, cascades and routing. Most frameworks expose a primitive, and some map schemas onto questions. Judges are cheap and tie on closed criteria but trail on rubrics. Routing results are mixed.

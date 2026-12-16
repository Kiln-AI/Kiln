# Research Plan: Decision Model Landscape

## Goal

Feed the functional spec for the `decision_models` project (`specs/projects/decision_models/`). Kiln integrated TypeSafe's Jev as a one-off; we now need to know who offers "decision models" (models that return typed answers — choice, score, boolean — with probabilities/confidence, not free text), how their APIs are exposed, and whether a standard API shape is emerging. That decides whether Kiln models these as a task/adapter (the Jev approach), a lower-level primitive callable from other code (e.g. routing), or both — with evals/judges as the P1 use case.

## Run

- Model: claude-opus-5-5 (inherited; not the frontier tier, so no step-down)

## Subtopics

- [ ] Independent providers — Jev/TypeSafe, Clef, Luna and other startups: who they are, what they offer, how they're hosted, their API wire format
- [ ] Major labs and aggregators — OpenAI, Google Gemini, OpenRouter (and any other big host): how each exposes decision models
- [ ] Standards and convergence — is there a standard or de-facto common shape, and how SDKs/gateways abstract across providers
- [ ] Use cases and integration patterns — evals/judging, routing, classification; how other tools fit decision models into their design

## Focus Details

### Independent providers

Catalog the startup/independent decision-model providers: TypeSafe (Jev / System One), Clef, Luna, and any others found. For each: company, model names and versions, hosting (own API, cloud marketplaces, open weights?), pricing and latency, and the API in detail — endpoint, request shape (how the input/state and the question are expressed), supported question/answer types (choice, score, boolean/noul, multi-label, ranking, numeric range…), what comes back (answer, per-option probabilities, confidence, explanations), limits (input size, options count, multi-turn, images), auth, SDKs, OpenAPI specs. Prefer primary sources (docs, OpenAPI files, SDK source on PyPI/npm/GitHub). Jev is already documented in `specs/projects/jev_provider/research/jev_api/summary.md` — read it, only add what's new since (new versions, new question types, changed API). The big labs and aggregators belong to "Major labs and aggregators", not here.

### Major labs and aggregators

How OpenAI, Google (Gemini), OpenRouter, and any other large host (Anthropic, AWS Bedrock, Azure, Together, Fireworks, Groq, Vertex…) expose decision models, if they do. Key question: is it a new endpoint/model type with its own API, or an extension of chat completions / responses (new params, response fields such as per-choice probabilities)? Is it a distinct model, or a mode on existing models? Does OpenRouter proxy the independent providers' decision models, and with what unified shape? Does LiteLLM support any of it? Capture model names, endpoints, request/response examples, pricing, and dates launched. Use primary docs and changelogs. The independent startups belong to "Independent providers"; cross-provider standards analysis belongs to "Standards and convergence".

### Standards and convergence

Is there a standard for decision-model APIs — a published spec, an OpenAPI shared by several vendors, a working group or consortium, an "OpenAI-compatible" convention for this, or a de-facto shape that later entrants copied from Jev? How do SDKs and gateways (OpenRouter, LiteLLM, Vercel AI SDK, LangChain, Pydantic AI, etc.) abstract decision models across providers, if they do? Produce a comparison of the common concepts across whatever providers you can find (question types, how options are declared, probability/confidence semantics, input format, batch support) and note where they diverge. Per-provider deep API detail belongs to the provider subtopics; focus here on cross-provider shape and any standard effort.

### Use cases and integration patterns

What decision models are used for and how they're wired into systems: LLM-as-judge and eval scoring (calibrated probabilities vs G-Eval logprob weighting), routing (e.g. difficulty classification to pick a model or reasoning effort), guardrails/classification, agent control flow. How do eval and agent frameworks (Braintrust, promptfoo, LangSmith, DSPy, Inspect, Arize, etc.) and vendor docs/cookbooks integrate decision models — as a model you run a prompt against, as a standalone "classifier/scorer" primitive, as a tool, or as a router? Any published results on accuracy, calibration, latency, cost versus general LLM judges. This informs Kiln's "task vs lower-level primitive" design question. Per-provider API detail belongs to the provider subtopics.

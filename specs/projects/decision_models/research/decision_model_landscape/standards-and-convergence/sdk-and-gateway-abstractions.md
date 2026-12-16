# How SDKs and Gateways Abstract Decision Models

Read on 2026-12-16. Every major gateway and agent SDK now has a first-class decision-model abstraction that is **separate from chat/LLM models**. None of them treats decision models as a chat-completions variant. Nearly all of them use the System One vocabulary (state, map of questions, `criteria`) as their internal or neutral model. The exceptions are the OpenAI-shaped HTTP surfaces and the AI SDK's `boolean` rename.

## Gateways (HTTP)

### OpenRouter

- **Shape:** System One superset at `POST /api/v1/decisions` (the alpha `/api/alpha/decisions` is still served). `predicate` is accepted as another name for `noul` and "its answer has type `noul`". It adds `box`, `refusal`, `evidence`, a `provider` routing object, `reference_date`, `assets`, and value questions (`extract_*`, `multi_extract_*`). Source: [OpenRouter guide](https://openrouter.ai/docs/guides/features/decisions), [OpenAPI](https://openrouter.ai/openapi.json) (schemas `DecisionsV1Request`, `Decisions*Answer`).
- **Unifies OpenAI and Google behind System One.** OpenRouter lists `openai/gpt-6-luna-decisions` and `google/gemini-decision-1`/`-2` as Decisions models, so it translates from System One to their native shapes. I inferred this from the model list; the translation code was not read.
- **Discovery:** `GET /api/v1/models?output_modalities=decisions`. A live call on 2026-12-16 returned **58 models from 20 vendors**: perplexity 10, liquid 6, baseten 5, cloudflare 5, respan 4, typesafe 4, google 3, nace-ai 3, and one or two each from antdigital, heygen, jaredpalmer, langchain, microsoft, morph, nvidia, openai, parallel, scaledown, togethercomputer and upstage. Decision models are a separate `output_modality`, not a chat model flag.
- **Answer fields are looser than TypeSafe's.** In OpenRouter's OpenAPI only `type` and the value (`noul`, `choice`, `score`) are required. `probabilities` and `confidence` are optional. A client written against OpenRouter must handle missing distributions.
- **Capability errors:** "A request with a type the model can't serve fails with a `400` that lists the types it does take."

### LiteLLM

- **Both dialects, one provider list:** `POST /v1/decisions` (OpenAI format) and `POST /v1/systemone` (System One format). "LiteLLM translates between the two formats, so the route you call does not limit which provider you can use. OpenAI receives OpenAI-format bodies, Gemini receives its native Decisions format and the other providers receive System One bodies. The answers come back in the format of the route you called." Available "Since v1.104.2" ([LiteLLM docs](https://docs.litellm.ai/docs/decisions)).
- **Python SDK:** `litellm.decisions` / `litellm.adecisions` and `litellm.systemone` / `litellm.asystemone`, called with `model="typesafe/jev-latest"` and similar. **This supersedes the statement in Kiln's 2026 Jev research** that "LiteLLM supports Jev only as a proxy pass-through route … not in the Python SDK".
- **Providers:** OpenAI, Azure OpenAI, Gemini, TypeSafe, OpenRouter, Fireworks (private preview), Perplexity, Cloudflare, Databricks (including `ai_decide`), Microsoft Foundry, Nace, Strands Decider, vLLM, Laya, Bespoke Nimble, and LiteLLM proxy chaining.
- **Normalizes envelopes:** unwraps Cloudflare's `{"result": …}` and expands `@cf/` model names.
- **Capability gating through a cost-map flag:** `supports_box_questions`, `supports_audio_input`, `supports_video_input`, and `drop_params` to drop unsupported parts instead of returning a 400.
- Gateway-level limits: 1–128 questions, and score 1–10 (System One route) or 2–10 (OpenAI route).
- Streaming: "No."
- Cost tracking, load balancing and fallbacks work as they do for chat. Decision models can also act as guardrails, Auto Router classifiers and judges (that is the use-cases subtopic).

### Vercel AI Gateway

- **HTTP:** `POST /v1/decisions` is "AI Gateway's OpenAI-compatible Decisions API … point the OpenAI SDK at `https://ai-gateway.vercel.sh/v1`, with any decision model answering". `/typesafe` accepts TypeSafe's own shapes. `/v1/evaluate` (System One-like) is deprecated. "Decision models were previously called evaluation models." ([Vercel docs](https://vercel.com/docs/ai-gateway/modalities/decision.md))
- **LLMs as decision models:** "String entries in `providerOptions.gateway.models` can name native decision models or language models, and a language model answers through structured output."
- **Decision fallbacks** (opt-in): rerun with another model "when a Choice or Score has low confidence, a Boolean probability falls inside an uncertain band, or a compound condition matches". Both stages are billed. Confidence-driven escalation is a gateway feature here.

### Portkey

`POST /v1/decisions` with a **System One** body (`state`, map `questions`, `noul`/`choice`/`score`) ([Portkey API ref](https://portkey.ai/docs/api-reference/inference-api/decisions.md)). The path is OpenAI-like, but the body is System One.

### Others seen, not verified in depth

- The Bkper AI gateway (Open System One implementer).
- respan.ai (documents the OpenAI contract, per search snippets).
- MixRoute (Google Decisions passthrough).
- llmgateway.io, and TrueFoundry (documents both routes per search snippets: "OpenAI receives OpenAI-format bodies; every other provider receives System One bodies").
- jevtypesafeai.com: a third-party reseller with a "Unified Decision API" over Jev, Clef and OpenAI, which normalizes `predicate` to `noul` and returns `provider_data`. I could not establish who runs it or whether TypeSafe endorses it. Treat it as unofficial.
- HansKristoffer/decision-api: a small OSS client ("One client for decision models") across Jev, Clef, Luna and Gemini.

## Client SDKs / frameworks

### Vercel AI SDK (`ai` ≥ 7.0.128) — the most formal provider spec

- **Core call:** `experimental_decide({ model, state, questions })`. `state` is a string, a JSON object, or an array of text/file/json parts. Questions are a map of `choice | score | boolean | box`. Note the **rename of `noul` to `boolean`** ([AI SDK docs](https://ai-sdk.dev/docs/ai-sdk-core/decisions)).
- **Provider interface:** `Experimental_DecisionModelV4` in `@ai-sdk/provider` ([type defs, v4.0.39](https://cdn.jsdelivr.net/npm/@ai-sdk/provider@4.0.39/dist/index.d.ts)):

  ```ts
  type DecisionModelV4 = {
    readonly specificationVersion: 'v4';
    readonly provider: string;
    readonly modelId: string;
    /** Supported question types, used to reject unsupported calls before any I/O. */
    readonly supportedQuestionTypes: readonly DecisionModelV4Question['type'][];
    /** Decide every answer against the same state. No partial results. */
    doDecide(options: DecisionModelV4CallOptions): PromiseLike<DecisionModelV4Result>;
  };
  ```

  Answers are `choice {choice, probabilities?}`, `score {score, probabilities?}`, `box {box}`, `boolean {probability}` ("Model-estimated P(true) … Not confidence in either outcome"), and `refusal`. **Confidence is not in the portable type.** It goes in `providerMetadata.<provider>.confidence`, along with `legend`.
- **Separate from language models:** "Decision models are isolated from stable `ProviderV4`." Each provider exposes `provider.decisionModel(id)`, the same pattern as `languageModel`/`embeddingModel`.
- **Providers:** TypeSafe, Perplexity, OpenAI, Google, Google Vertex, HeyGen, Liquid, SubQ, and **Anthropic as an LLM adapter**: "Anthropic adapts structured language-model output for all three types … Its Boolean answers contain prompted estimates of P(true), and Choice and Score answers omit probability distributions."
- **Validation:** the core checks that distributions sum to 1 and that the weighted score matches the distribution, with declared rounding tolerances. "Invalid output is rejected; native values are preserved, never silently normalized."
- **No partial success; refusal throws; no multi-state batching; no multilabel.**
- The API is experimental and "may change in patch releases".

### LangChain (`langchain_core.decisions`, Python ≥1.8 / JS ≥1.4 per search summary)

- **Neutral base class:** `BaseDecisionModel`, a `Runnable[ClassifierRequest, ClassifierResponse]`. Subclasses implement `_classify(state, questions)` and optionally `_aclassify` ([reference](https://reference.langchain.com/python/langchain-core/decisions)).
- **Vocabulary is System One:** `Noul`, `Choice`, `Score`, `Box`, `NoulCriteria`, `state`, `questions`, `criteria`. "Noul answers do not include a separate confidence value." The response has filtered views: `nouls`, `choices`, `scores`, `boxes`.
- **Provider-native classes beside it.** The OpenAI integration has `OpenAIDecisions`, which speaks OpenAI's vocabulary (`Predicate`, `Choice`, `Score` with `Level`, `.predicates`, `.refusals`). It also has `OpenAIClassifier`, which implements the neutral interface ([LangChain OpenAI Decisions](https://docs.langchain.com/oss/python/integrations/decision_models/openai.md)). Microsoft Foundry ships `AzureAIMicrosoftDecisionsClassifier` (System One path) and `AzureAIOpenAIApiDecisionsClassifier` (OpenAI path), both on the neutral `BaseDecisionModel` ([LangChain Azure](https://docs.langchain.com/oss/python/integrations/decision_models/azure_ai)). TypeSafe ships `TypeSafeClassifier`.
- **Agent hooks (beta):** `OpenAIModelRouterMiddleware`, which picks which model handles a run (exactly the routing use case Kiln is considering), and `OpenAIAutoModeMiddleware`, which gates risky tool calls.
- **Proposal:** a LangChain forum post (Oct 2026) proposes "provider-neutral typed decisions for LangGraph". It was not read.

### Pydantic AI — decisions mapped onto the existing agent and model abstraction

- **`DecisionModel`** maps an agent run onto decision questions. "Each field of the `output_type` becomes one question, the prompt is the text, and the answers come back as the output" ([Pydantic AI docs](https://pydantic.dev/docs/ai/models/decision/)).
  - `bool` → yes/no
  - `Literal`/`Enum` → choice
  - bounded `float` → P(yes)
  - `IntEnum` with a description per level → score
  - `list[Literal]` → one yes/no per option
  - nested models → dotted questions
  - unsupported field types (`str`, unbounded numbers) raise `UserError` before any request is sent
- **Backends:** `TypeSafeModel` (`typesafe:`), `SystemOneModel` for **any** `/v1/systemone` server (`system-one:`), `OpenAIDecisionsModel`, `GoogleDecisionsModel`, `CloudflareDecisionsModel`, `OpenRouterDecisionsModel`. "To use another backend, implement `decide`." `SystemOneModel` existing at all shows that System One works as a de facto protocol.
- **Backend contract:** "Every question in `request.questions` needs an answer of the matching kind under the same name: a `NoulAnswer` … a `ChoiceAnswer` … or a `ScoreAnswer`". Backends should return calibrated probabilities "or document that its bars need tuning of their own". The internal types use System One names.
- **Routing and escalation:** tools and output types become a route `choice`. An unfillable route raises `UnfillableRoute`, and `ModelFallback` hands that step to an LLM, which can also take low-confidence steps.
- **Evals:** "`StructuredJudge` gives a Pydantic Evals suite" a decision-model judge: "the case's output is the prompt, the measures are the fields, and a decision model answers all of them in one request." This is directly relevant to Kiln's P1 (evals).
- **Confidence:** reported per field in `provider_details['confidence']`. For a yes/no, Pydantic AI defines it itself as the margin from the threshold.

### vLLM — turning any LLM into a System One endpoint

- `/v1/systemone` is "available by default on generation models". Each question is "one read" of the first token's logprobs over single-token labels, followed by a softmax ([vLLM docs](https://docs.vllm.ai/en/latest/serving/online_serving/structured_decisions/)). The response adds `diagnostics.label_mass`, the probability mass on valid labels. Native heads exist for Clef-Flash, Clef-Omni and Liquid d1.
- The docs list its questions as `choice`, `noul` and `score`, and they all use the System One body. An OpenAI-shaped `/v1/decisions` reportedly followed in 0.33 (secondary source).
- **This is the logprob approach Kiln's G-Eval already uses**, packaged behind the decision API. It shows that "decision model" is an interface any LLM can sit behind. The quality and calibration of that interface depend on the model.

### Observability

OpenInference defines `DECISION` spans with `decision.system` for the dialect and `decision.provider` for the host ([spec](https://github.com/Arize-ai/openinference/blob/main/spec/spans/decision.md)). The TypeSafe instrumentors for Python and JS have migrated to it. See [standard-efforts.md](./standard-efforts.md#2-openinference-decision-spans-arize).

## Patterns across the abstractions

1. **A new model type beside LLMs, not a chat mode.** AI SDK `decisionModel()` is "isolated from stable `ProviderV4`". LangChain has a separate `BaseDecisionModel`. OpenRouter has `output_modalities=decisions`. OpenInference has a separate `DECISION` span. LiteLLM has separate routes and a "Decisions" mode in its Admin UI.
2. **The neutral type set is System One's.** State plus a map of typed questions keyed by ID; yes/no, choice, score, and optional box; atomic results. Only the names vary: `noul`, `boolean`, or `predicate` as an alias.
3. **A capability declaration per model:** `supportedQuestionTypes` (AI SDK), max options and levels (Pydantic AI profiles), and per-deployment flags for box, audio and video (LiteLLM).
4. **Confidence is treated as provider-specific.** The AI SDK moves it to metadata; Pydantic AI redefines it; Open System One leaves it undefined.
5. **LLMs can sit behind the interface.** AI SDK has an Anthropic adapter; Vercel Gateway lets language models answer through structured output; vLLM reads logprobs. Pydantic AI goes the other way: a decision model with an LLM fallback.
6. **Two kinds of usage:**
   - *Low-level call:* `decide(state, questions)` in the AI SDK, LangChain `invoke`, `litellm.systemone`.
   - *High-level mapping:* agent output types onto questions in Pydantic AI; middleware for routing and tool gating in LangChain.

   Both exist side by side in the same ecosystems. This bears on Kiln's "task vs primitive" question (inference).

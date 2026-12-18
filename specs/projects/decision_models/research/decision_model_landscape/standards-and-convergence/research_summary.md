# Standards and Convergence

## Bottom Line

No standards body, consortium or multi-vendor working group defines decision-model APIs. There is a strong **de facto** standard instead: TypeSafe's System One body. It has a `state`, a map of named questions of type `noul`/`choice`/`score` (plus `box`), and answers keyed by the same names with P(true), a distribution over the options, or an expected level. Cloudflare, Microsoft, Portkey, OpenRouter, vLLM and most startups speak it. Cloudflare calls its additions a "Clef extension to the System One API". **OpenAI's Decisions API is the one significant rival shape**: `input` plus an array of `predicate`/`choice`/`score` questions, with answers in an array. Google uses the System One question vocabulary inside its own envelope.

Every major gateway and SDK has made decision models a **new model type beside LLMs**, not a chat mode: LiteLLM, OpenRouter, Vercel AI Gateway and AI SDK, LangChain, Pydantic AI, and OpenInference tracing. They all translate between the two dialects, with System One vocabulary as the neutral model. The concepts have converged, but **`confidence` has not**: it means something different at nearly every provider, and the abstractions either drop it from the portable surface or redefine it.

## Key Findings

- **The only open spec is tiny.** [Open System One](https://github.com/bkper/open-systemone) (Apache-2.0, created 2026-11-07, releases up to 2026-11-12):
  - It is "a strict superset" of TypeSafe's format and adds normative answer guarantees, standard errors (`unsupported_question_type`, `unsupported_parameter`, `refused`), extraction types and `owner:type` extensions.
  - It had 0 stars, one contributor, and one implementer (its author's Bkper gateway) when read. It is a useful checklist, not an adopted standard.
  - Details: [standard-efforts.md](./standard-efforts.md).
- **OpenInference added a `DECISION` span kind** with `decision.system` naming the dialect (`typesafe`, `openai`, `google`), because "Decision models are not language models" ([spec](https://github.com/Arize-ai/openinference/blob/main/spec/spans/decision.md)). OpenTelemetry GenAI and Open Responses have nothing for decisions.
- **Two dialects, plus Google's hybrid.** Translation is mechanical but loses a few things: OpenAI has no yes/no `criteria`, instructions are text only at Gemini, and OpenAI choice values may be booleans. **The URL path does not tell you the dialect**: `/v1/decisions` carries OpenAI bodies at OpenAI, LiteLLM, Vercel and vLLM, and System One bodies at Portkey, OpenRouter and Perplexity. See [dialects-and-mapping.md](./dialects-and-mapping.md).
- **The converged core:**
  - one shared input with N typed questions in one request
  - yes/no answer is P(true)
  - choice answer is the argmax plus a closed-world distribution
  - score answer is the **probability-weighted expected 0-based level**, which can fall between levels
  - billing is input-token-centric
  - no rationale text
- **The divergences:**
  - `confidence` semantics (separate statistic at TypeSafe and OpenAI; `p_max` or `max(p,1-p)` at Gemini 1; "cluster tightness" for score at Gemini 2; label share × label mass at vLLM)
  - limits (questions per request: 64 at Clef, 400 at OpenAI, 1,000 at Gemini; score levels: 10 or 255; choice options: 26 at vLLM, 255 elsewhere)
  - refusals (per-question at OpenAI and OpenRouter, never at TypeSafe, whole-request at Open System One and the AI SDK)
  - extra types (`box`, extraction)
  - media input
  - See [concept-comparison.md](./concept-comparison.md).
- **Semantics drift between versions under an unchanged request.** Gemini Decision 2 widened the yes/no range from [0.01, 0.99] to [0,1] and changed what score confidence means: "Recheck existing probability and confidence thresholds when upgrading" ([Vercel changelog, 2026-12-15](https://vercel.com/changelog/gemini-decision-2-now-available-on-ai-gateway)). Thresholds must be pinned to a model version.
- **Multi-state batching is missing.** No provider accepts many states in one request. The AI SDK says to "Run separate calls for separate states". Many questions over one state is the batching unit.
- **Gateways:**
  - **OpenRouter** serves 58 decision models from 20 vendors (live, 2026-12-16), including OpenAI's and Google's, behind a System One superset, with `predicate` accepted as an alias of `noul`. Its answers make `probabilities` and `confidence` optional.
  - **LiteLLM** (≥v1.104.2) serves both `/v1/decisions` and `/v1/systemone` over one provider list, and has Python SDK functions `litellm.decisions` and `litellm.systemone`. This **supersedes** the line in Kiln's Jev research saying LiteLLM had no SDK support.
  - **Vercel AI Gateway** moved its HTTP surface to the OpenAI shape and kept a TypeSafe-compatible endpoint.
  - Details: [sdk-and-gateway-abstractions.md](./sdk-and-gateway-abstractions.md).
- **SDK abstractions:**
  - **Vercel AI SDK** has the most formal provider contract: `DecisionModelV4 { supportedQuestionTypes, doDecide() }`, with portable answers `choice`/`score`/`boolean`/`box`/`refusal` and **confidence moved to `providerMetadata`**. It also wraps LLMs (Anthropic) as decision models.
  - **LangChain** has `BaseDecisionModel` (`Noul`/`Choice`/`Score`/`Box`) plus routing and tool-gating middleware.
  - **Pydantic AI** maps an agent's `output_type` fields onto decision questions, with backends for TypeSafe, any `/v1/systemone` server, OpenAI, Google, Cloudflare and OpenRouter. Its `StructuredJudge` is a decision-model eval judge.
- **Any LLM can sit behind the interface.** vLLM's `/v1/systemone` reads first-token logprobs over label tokens for any generative model, which is the G-Eval idea behind a decision API. The AI SDK and Vercel Gateway adapt LLMs through structured output. So "decision model" is best seen as an interface (a typed question in, a distribution out), not only a model family.

### Implications for Kiln (inference, not from sources)

- Model decision calls on the System One vocabulary internally: state, a dict of named questions, `noul`/`choice`/`score`, and keyed answers. Add per-provider adapters for OpenAI (array, `predicate`, `choices`/`levels`) and Gemini (`input`, `true_description`), plus a generic "System One-compatible endpoint" adapter, the way Pydantic AI's `SystemOneModel` works. LiteLLM or OpenRouter could serve as an optional single backend.
- Make P(true), the distribution and the expected score first-class. Treat `confidence` as provider metadata, and do not use it for portable thresholds.
- Carry a capability profile per model: question types, max options, max levels, max questions, and media types. Validate before sending.
- The ecosystem supports both shapes Kiln is weighing. A low-level `decide(state, questions)` primitive (AI SDK, LangChain, LiteLLM) fits uses like routing. A higher-level mapping from task or eval output schemas onto questions (Pydantic AI `DecisionModel` and `StructuredJudge`) fits the P1 eval case. They layer: the mapping sits on the primitive.

## Details

- [standard-efforts.md](./standard-efforts.md): Open System One in depth (rules, errors, versioning, adoption), OpenInference `DECISION` spans, the OTel and Open Responses negative results, and vendor positioning. Read this to judge whether to target a "standard".
- [dialects-and-mapping.md](./dialects-and-mapping.md): who speaks which dialect at which path, a field-by-field mapping of System One, OpenAI and Gemini, what is lost in translation, and examples of version drift. Read this when designing adapters.
- [concept-comparison.md](./concept-comparison.md): the converged core and every divergence (extra types, option declaration, probability and confidence semantics table, input formats, limits, refusals, batching, usage). Read this when designing Kiln's neutral types and validation.
- [sdk-and-gateway-abstractions.md](./sdk-and-gateway-abstractions.md): how OpenRouter, LiteLLM, Vercel AI Gateway and AI SDK, Portkey, LangChain, Pydantic AI and vLLM abstract decision models, with interface signatures and the patterns they share. Read this for prior art on primitive versus task design.

## Open Questions / Gaps

- I could not read the GitHub repos directly: the gh API was blocked for repos not attached to the session. Open System One's SPEC.md came via raw.githubusercontent.com and its README via Exa; its OpenAPI JSON was not read. The vLLM PRs (#59299, #60465) and the OpenInference design issues (#3808, #3894) were not read. Their details come from docs pages or secondary sources.
- The claims that Perplexity, Inception, Liquid, Upstage, Fastino, Nace and Strands speak System One come from comparison blogs ([whichmodelhq](https://whichmodelhq.com/guides/decision-models-compared), [infro.io](https://infro.io/blog/decision-models-compared-2026)), not from their own docs. The provider subtopics should confirm them.
- How TypeSafe and OpenAI compute `confidence` is not documented in what I read. I inferred "not p_max" from example responses (LiteLLM's docs examples), not from a definition.
- I could not confirm whether OpenAI's Batch API accepts `/v1/decisions`.
- The Gemini guide says blocked input returns HTTP 400, while the API reference describes `prompt_feedback.block_reason` with empty `answers`. The two primary docs conflict.
- How OpenRouter translates System One requests for OpenAI and Gemini (yes/no criteria, `confidence` presence) was inferred from its model list, not observed in a call.
- No evidence of TypeSafe stating an intent to standardize or open-govern the System One API.

## Sources

- [Open System One README](https://github.com/bkper/open-systemone), [SPEC.md](https://raw.githubusercontent.com/bkper/open-systemone/main/SPEC.md), [CHANGELOG](https://raw.githubusercontent.com/bkper/open-systemone/main/CHANGELOG.md), [opensystemone.org](https://opensystemone.org/): the only open spec; releases 2026-11-07 to 2026-11-12.
- [OpenInference Decision Spans](https://github.com/Arize-ai/openinference/blob/main/spec/spans/decision.md): observability convention and dialect naming; development stability, read 2026-12-16.
- [TypeSafe System One API reference](https://docs.typesafe.ai/api/system-one), [System One concept](https://docs.typesafe.ai/concepts/system-one), [Models](https://docs.typesafe.ai/models), [Box](https://docs.typesafe.ai/primitives/box), [Images](https://docs.typesafe.ai/images): the origin dialect; Jev 1.13/1.14/1.16.
- [OpenAI Create a decision reference](https://developers.openai.com/api/reference/resources/decisions/methods/create/index.md): the OpenAI dialect; gpt-6-luna, GA.
- [Gemini Decisions API reference](https://aistudio.google.com/api-reference/decisions), [Create decision](https://aistudio.google.com/api-reference/decisions/create-decision), [Gemini Decisions guide](https://aistudio.google.com/docs/decisions-api), [Google blog: Gemini Decision 2 (2026-12-15)](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-decision-2/): the Google hybrid; limits and confidence definitions.
- [Cloudflare Clef model page](https://developers.cloudflare.com/workers-ai/models/clef/): "Clef extension to the System One API"; limits.
- [Microsoft Learn: Microsoft-Decision-1.1 (2026-12-08)](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision): `/providers/microsoft/v1/systemone`, "similar to a system-one API".
- [OpenRouter Decisions guide](https://openrouter.ai/docs/guides/features/decisions), [OpenRouter OpenAPI](https://openrouter.ai/openapi.json), [live models list](https://openrouter.ai/api/v1/models?output_modalities=decisions): gateway shape and model catalog, fetched 2026-12-16.
- [LiteLLM /v1/decisions and /v1/systemone](https://docs.litellm.ai/docs/decisions): dual-dialect gateway and SDK; translation rules; v1.104.2+.
- [Vercel AI Gateway Decision](https://vercel.com/docs/ai-gateway/modalities/decision.md), [Vercel changelog: Gemini Decision 2 (2026-12-15)](https://vercel.com/changelog/gemini-decision-2-now-available-on-ai-gateway): OpenAI-compatible gateway, migration table, semantic drift.
- [AI SDK Decisions](https://ai-sdk.dev/docs/ai-sdk-core/decisions), [experimental_decide reference](https://ai-sdk.dev/docs/reference/ai-sdk-core/decide), [@ai-sdk/provider 4.0.39 type defs](https://cdn.jsdelivr.net/npm/@ai-sdk/provider@4.0.39/dist/index.d.ts): `DecisionModelV4` provider contract.
- [LangChain core decisions reference](https://reference.langchain.com/python/langchain-core/decisions), [LangChain OpenAI Decisions integration](https://docs.langchain.com/oss/python/integrations/decision_models/openai.md), [LangChain Microsoft Foundry Decisions](https://docs.langchain.com/oss/python/integrations/decision_models/azure_ai): `BaseDecisionModel`, routing middleware.
- [Pydantic AI Decision models](https://pydantic.dev/docs/ai/models/decision/): `DecisionModel`, backends, `StructuredJudge`, confidence definition.
- [vLLM Structured Decisions](https://docs.vllm.ai/en/latest/serving/online_serving/structured_decisions/): logprob-based System One server for any LLM.
- [Portkey Decisions API reference](https://portkey.ai/docs/api-reference/inference-api/decisions.md): System One body at `/v1/decisions`.
- [whichmodelhq comparison (2026-11-26)](https://whichmodelhq.com/guides/decision-models-compared), [infro.io comparison (2026-10-13)](https://infro.io/blog/decision-models-compared-2026): secondary; dialect adoption among startups (unverified).
- Kiln's prior [Jev API research](../../../../jev_provider/research/jev_api/summary.md): baseline; its LiteLLM statement is now outdated.

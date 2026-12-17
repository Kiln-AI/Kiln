# Routing, Guardrails and Agent Control Flow

Non-eval uses of decision models: routing a request to a model or reasoning effort, escalating uncertain answers, guarding inputs/outputs/tool calls, and steering agents. Sources read 2026-12-16.

## The vendor framing: code owns control flow

TypeSafe's design guidance is the clearest statement of how decision models are meant to be wired in: "Jev is TypeSafe's model for building AI-powered software, not agents. It does not generate code or choose its own next action… code remains in control while the model handles common-sense judgments over unstructured data." Its five rules: "Keep control flow, deterministic rules, and side effects in code. Break broad judgments into narrow, typed questions… Give each question only the context it needs. Use probabilities and confidence to act, ask for review, or escalate. Ask independent questions together, then compose their answers in code." It recommends "speculative fan-out" (ask questions you may only need on some branches, in the same request, because they run in parallel), combining answers with weighted sums or feeding them as features to "a downstream classical machine-learning model", and starting Noul thresholds at "0.7 for yes and 0.3 for no". ([How to build with TypeSafe](https://docs.typesafe.ai/concepts/how-to-build-with-system-one))

OpenAI says the same in fewer words: "Decisions returns typed answers; your application runs any actions those answers select," and "For decisions that depend on an earlier answer, send separate requests." ([OpenAI Decisions guide](https://developers.openai.com/api/docs/guides/decisions))

Inference: the intended unit is a *call from code* that yields typed values for an `if` — not a step in a chat. That favours a lower-level primitive over a "task".

## TypeSafe's own catalogue of uses

From the [use-case map](https://docs.typesafe.ai/concepts/use-case-map): guardrails for LLM inputs and outputs (injection, harm, self-harm → allow/review/block/crisis path); citation checking; groundedness of an answer vs supplied paragraphs; reviewing finished agent runs; classifying RAG passages (relevance, contains-answer, contradicts, injected instructions); **model cascade: cheap first, escalate on failure** ("pays for a reasoning model only when a check fails"); skill selection for agents (194 skills, then top-3 re-ask); support-assistant next-action selection; simple memory ("does this request state a lasting fact"); function calling for enumerated arguments; tool-call and data-leak checks; and a **model router** ("Classify each prompt's intent and subject area. Estimate difficulty and risk.").

## Routing to a model or reasoning effort

This is the user's motivating example ("if the decision model says the question is hard, set thinking=extra-high"). Several public implementations exist; results are mixed.

### Implementations

- **LangChain `ModelRouterMiddleware`** (beta, `langchain>=1.5.0`): "Classifies the latest human message across your named models and uses the selected one for every model call in the run." Each `ModelChoice` pairs a model with a natural-language criterion; takes any `BaseDecisionModel` via `classifier=` ([LangChain TypeSafe integration](https://docs.langchain.com/oss/python/integrations/providers/typesafe)).
- **Vercel AI Gateway decision fallbacks**: not routing *to* a model by difficulty but re-running a decision on a stronger model when the first is unsure: `{"model": "openai/gpt-6-astra", "when": {"question": "intent", "confidenceBelow": 0.6}}`, with `probabilityBetween` for Boolean answers and `any`/`all`/`atLeast` combinators ([Vercel decision fallbacks](https://vercel.com/docs/ai-gateway/models-and-providers/decision-fallbacks), 2026-12-02). Notable: the fallback can be a *language model* answering via structured output, which then reports no confidence.
- **TrueFoundry AI Gateway auto-routing** offers three classifiers: heuristic, LLM classifier, and "Decision model classifier" (Jev, gpt-6-luna, Gemini Decision, Perplexity, Microsoft, Databricks, self-hosted vLLM). It sends one fixed `choice` question `tier` over `simple|medium|complex` ([TrueFoundry auto routing](https://www.truefoundry.com/docs/ai-gateway/auto-routing)).
- **`gemini-decision-router`** routes across a Gemini model ladder *and* `thinking_level` (`minimal`…`xhigh`) using Gemini Decisions in "a single zero-decoding prefill pass", with policies over the score/choice distribution (tail-mass escalation, conformal risk control, per-tier noul solvability probes) ([GitHub: kweinmeister/gemini-decision-router](https://github.com/kweinmeister/gemini-decision-router)). This is the closest public match to "difficulty → reasoning effort".
- **`JevRouting`** asks Jev a battery (difficulty score 6 levels, output size, agentic, needsHistory, risk, modelFit) and picks provider × effort by expected cost per successful task ([GitHub: CreativeMonke/JevRouting](https://github.com/CreativeMonke/JevRouting)).
- **`system-one-router`**: local regex pre-check, one decision call with 4 questions (topic choice, complexity score, risk score, private-data noul), deterministic arithmetic to pick the cheapest model clearing a quality floor; low confidence (<0.8) bumps complexity one level ([Mornati blog](https://blog.mornati.net/system-one-router-picking-the-right-llm-for-every-prompt/), 2026-09-23).
- Third-party recipe sites (not TypeSafe-official): a "model-route" recipe returning model + `low|medium|high` effort with `ready`/`ambiguous` status ([jev-recipes.com](https://jev-recipes.com/recipes/model-route/)); a gate policy (≥0.85 dispatch; 0.60–0.85 bump effort; <0.60 default mid model) ([jev-llm.com](https://www.jev-llm.com/use-cases/model-effort-choice/)).

### Results

| Source | Finding |
|---|---|
| [TrueFoundry](https://www.truefoundry.com/docs/ai-gateway/auto-routing) (Oct 2026, 1,279 prompts, Haiku/Sonnet/Opus 5.5 tiers) | Graded benchmarks: Jev routing 97.3% pass (= always-Opus) with 57.4% cost saved; RouterArena 86.8% vs Opus 90.4%, 74.6% saved; real traffic only 29.9% saved (sent 48% to Opus). Heuristic saved more (78–95%) but passed fewer medium/hard prompts. Jev overhead 137 ms p50, $0.025/1k, same tier on 3 repeats for 97% of prompts |
| [route-or-not](https://github.com/kemlow/route-or-not) | OpenAI Decisions zero-shot difficulty signals (AUROC 0.66–0.67) were *worse* than a tiny local router (0.732); `needs_reasoning` "carries no signal at all" (0.502); using the `tier` choice directly lost 8 points. "When the cheapest answer costs six cents, the decision itself has to be nearly free" |
| [system-one-router](https://blog.mornati.net/system-one-router-picking-the-right-llm-for-every-prompt/) (80 labelled prompts) | Jev 1.13: 89% topic accuracy, 70% same route as gold, ECE 0.080, 82% of answers ≥0.8 confidence with 95% of those right; errors skew to *pricier* model (19 vs 5). Weak on "tricky" prompts (43%) |
| [torana.sh](https://torana.sh/blog/local-decision-model-router/) (2026-10-15) | Local Laya never cleared a 0.8 threshold on 48 prompts across 5 question variants; leaned to the middle tier |
| [JevRouting](https://github.com/CreativeMonke/JevRouting) | 12 coding tasks, −66% cost vs Opus@medium, 12/12 pass (tiny, author-run) |

Synthesis: decision-model difficulty classification works as one *input* to a routing policy (with thresholds, escalation on low confidence, and code-side cost logic), not as a drop-in router. A generic "needs reasoning?" question can be uninformative; the value depends heavily on question design and on the decision call being cheap relative to the work routed. This supports exposing the decision call as a reusable primitive the routing code can call, rather than building routing into the decision feature.

## Guardrails and classification

- Red Hat implemented "Jev-style guardrails… in an experimental branch of NeMo Guardrails" and found Jev competitive (best on content safety at 86.2%) but not faster or better than an LLM judge or pre-trained classifiers overall; pre-trained small classifiers remain strong where training data exists ([Red Hat](https://developers.redhat.com/articles/2026/10/02/benchmarking-ai-decision-models-against-traditional-guardrails)).
- OpenAI's own training uses Decisions as an output guard: send the draft plus the policy and ask "Does this draft promise a delivery time the florist hasn't guaranteed?" to hold the reply ([OpenAI training: application rules](https://developers.openai.com/api/training/security-and-guardrails/2-application-rules)).
- Spam: Arize reports a developer's zero-shot Jev at 98.3% vs TF-IDF logistic regression 98.4% on 18,514 emails, with a usable reliability curve (sending the 4.6% in 0.3–0.7 to a person left 99.5% accuracy) ([Arize](https://arize.com/blog/typesafe-jev-llm-judge/); secondhand).

## Agent control flow

- **Tool-call gating:** LangChain `AutoModeMiddleware` hooks `wrap_tool_call`, "Asks for the probability that a tool call is risky or insufficiently authorized. Calls that are determined risky return an error `ToolMessage` instead of running the tool." Custom middleware can classify agent state at `before_agent`, `before_model` or `wrap_tool_call` ([LangChain TypeSafe](https://docs.langchain.com/oss/python/integrations/providers/typesafe)).
- **Decision model *as* the agent's model, with LLM escalation:** Pydantic AI lets an `Agent` run on a decision model. Tools and output types become "routes"; the model picks one via a choice question and fills enum/bool arguments with further questions. When a route needs a free-form `str`, it raises `UnfillableRoute` and `ModelFallback` hands "the whole step to the language model". "The same fallback can take the steps the decision model was unsure about." ([Pydantic AI decision models](https://pydantic.dev/docs/ai/models/decision/))
- **Function calling from plain-language requests** for enumerated arguments is a TypeSafe-listed use ([use-case map](https://docs.typesafe.ai/concepts/use-case-map)).

## Recurring wiring patterns (synthesis)

1. **Threshold on probability / confidence, escalate the middle band** (to a person, an LLM, or a stronger decision model). Present in TypeSafe docs, OpenAI training, Vercel Gateway, DeepEval, MLflow, Scorable.
2. **Many atomic questions in one call, composed in code** (weighted sums, rules, logistic regression).
3. **Cascade cheap → expensive** keyed on decision output.
4. **Decision as pre-step in a pipeline** (router middleware, guardrail, tool gate) where the result sets a parameter of a later LLM call.

Semantic details any primitive must expose for these patterns:

- `confidence` on Choice/Score is "the concentration of the answer's probability distribution. It is not the probability of a Boolean value" ([Vercel](https://vercel.com/docs/ai-gateway/models-and-providers/decision-fallbacks)); TypeSafe's confidence "is not the selected option's probability or a portable confidence measure" ([AI SDK](https://ai-sdk.dev/docs/ai-sdk-core/decisions)). Noul/predicate has no confidence; tools derive one (DeepEval `|2p − 1|`; DSPy distance from threshold).
- Language-model-backed decisions have no native confidence, so a gateway condition like `confidenceBelow` treats "confidence unavailable" as a match ([Vercel](https://vercel.com/docs/ai-gateway/models-and-providers/decision-fallbacks)).
- OpenAI answers can be a per-question `refusal`; tools differ on whether that fails the whole call (AI SDK, LangChain `OpenAIClassifier`) or one assertion (promptfoo) ([promptfoo OpenAI Decisions](https://www.promptfoo.dev/docs/providers/openai-decisions/)).

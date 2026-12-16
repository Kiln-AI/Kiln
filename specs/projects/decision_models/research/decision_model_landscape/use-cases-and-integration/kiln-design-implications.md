# Implications for Kiln: Task vs Lower-Level Primitive

This file is inference from the evidence in the other docs in this folder, not sourced fact. It is written to inform the functional spec's "as task, or a lower-level primitive?" question. Links point to the evidence.

## Kiln today

Kiln runs Jev as a model behind a Kiln task through a dedicated adapter: the task's output JSON schema is mapped to Jev questions (`JSONSchema2Jev`) and answers back to a JSON object (`libs/core/kiln_ai/adapters/jev/`, `specs/projects/jev_provider/functional_spec.md`). LLM judges (legacy and V2) work with a Jev judge because the eval score schema maps onto question types; probabilities are persisted but G-Eval-style weighting from them was an opt-in later phase.

## What the field did

- Peers that took the **schema-mapped model** route: DSPy (signature → questions; ordinary `dspy.LM`), Pydantic AI (`output_type` fields → questions; same `Agent`), MLflow (`make_judge` with a `typesafe:/` model URI), Inspect provider package. See [framework-integrations.md](./framework-integrations.md).
- Peers that built a **standalone primitive**: LangChain `BaseDecisionModel`, Vercel AI SDK `experimental_decide` (isolated from the stable provider interface), Vercel Gateway `/v1/decisions`. Their agent/router features (router middleware, tool gate, decision fallbacks) are built on that primitive.
- Peers with **both**: DSPy and Pydantic AI expose rich decision outputs and per-call thresholds, LangChain ships the portable primitive plus provider-native classes. Eval products (LangSmith, Langfuse, Opik) built a dedicated evaluator type rather than reusing LLM-judge config.

## Arguments the evidence supports

1. **The routing use case needs a primitive, not a task.** The user's example (decide difficulty → set reasoning effort) is a pre-step inside another run. Every public router (LangChain `ModelRouterMiddleware`, Gemini decision router, TrueFoundry, JevRouting, system-one-router) calls the decision model from code with code-defined questions and composes the answer with thresholds and cost logic ([routing-and-control-flow.md](./routing-and-control-flow.md)). Wrapping that in a user-visible Kiln task with a dataset and runs would be overhead; the router needs `(state, questions) → typed answers + probabilities`, synchronously, with low latency.
2. **The eval use case fits the existing judge slot, with a few changes.** Kiln's eval output schemas (pass/fail, 1–5, pass/fail/critical) map to noul/choice/score the same way Braintrust, Phoenix, promptfoo and MLflow map their judge configs. But the evidence says to:
   - Keep the raw distribution and record the probability's provenance (native vs logprob vs verbalized) — they are "not interchangeable" ([eval-judging.md](./eval-judging.md)).
   - Compute the G-Eval-style weighted score from the native distribution (it is the same readout as Score's expected value), so decision-model judges get the soft score without logprobs.
   - Allow per-judge thresholds and optionally recalibration (Platt scaling fixed much of Jev's overconfidence in one study); vendors do not publish calibration and every tool tells users to set thresholds from labelled data.
   - Strip LLM-only parts of the judge prompt (CoT steps, "output format" instructions) and treat "instructions vs state" separately: LangSmith and Pydantic AI both warn that grading instructions belong in questions, not in the state.
   - Expect no rationale; consider an optional "explain with an LLM" second pass for failures/uncertain items (the most-recommended pattern).
3. **A portable primitive should be implementable by an LLM too.** AI SDK, Vercel Gateway, DSPy and Pydantic AI all let an LLM answer the same decision request through structured output (without native distributions, or with prompted P(true)). For Kiln that means the routing primitive and decision judges could run on any structured-output model, with capabilities reporting whether distributions/confidence are native.
4. **Questions are per-call data; models are config.** LangChain moved questions from classifier config to invoke input. A Kiln primitive should take questions with each call, not bake them into a model or task definition.
5. **Provider semantics differ enough to need explicit normalisation decisions**: confidence meaning (concentration, not P(choice)), predicate/noul has no confidence, per-question refusals (OpenAI), Box answers (TypeSafe), option-order bias. LangChain's portable interface already loses OpenAI per-question refusals.

## Arguments for keeping the task path

- Peers (DSPy, Pydantic AI) show the schema-mapped approach is viable and lets the same task run on an LLM or a decision model for comparison — which matches how Kiln users compare run configs today.
- Kiln's evals are built on tasks and run configs; a judge that is "a model on a task" plugs in with least change (already proven by the Jev work).

## A shape consistent with the evidence (for the spec to evaluate)

- A low-level, provider-agnostic decision client in `libs/core` — `(state, questions) → answers with distributions/confidence/provenance` — with backends for the decision-model APIs and an LLM structured-output fallback. Callable from routing code and other library code.
- The existing task adapter and eval judges become thin layers over that client (schema → questions; answers → JSON / eval scores), rather than per-provider adapters.
- Evals (P1): native-probability scoring as the decision-model analogue of G-Eval; raw distributions stored; thresholds/calibration per judge.

## Questions the spec should resolve

- Which normalised score to store for each eval output type (probability, expected level, argmax, thresholded)? Tools disagree ([framework-integrations.md](./framework-integrations.md), observation 6).
- Is "LLM answering a decision request" in scope (useful for routing portability), and how is its lack of native probabilities surfaced?
- Does Kiln want a cascade/escalation feature (decision judge first, LLM judge on the uncertain band)? Evidence says it mostly saves cost rather than improving accuracy.

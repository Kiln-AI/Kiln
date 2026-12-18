# Use Cases and Integration Patterns

## Bottom Line

Decision models are used for four things: eval judging (the most mature use), guardrails and classification, cascades that send uncertain or failed cases to a stronger model or a person, and routing (including picking a model and reasoning effort). Vendors frame all four the same way: code owns the control flow and calls the model for narrow typed answers. By December 2026 nearly every major eval and agent framework had added support. Most treat a decision model as a separate kind of model with a `(state, questions) → typed answers + probabilities` primitive. The best examples are LangChain `BaseDecisionModel`, Vercel AI SDK `experimental_decide`, and dedicated "decision model evaluator" types in LangSmith, Langfuse and Opik. A minority keep one "model" slot and map a typed output schema to questions (DSPy, Pydantic AI, MLflow), which is Kiln's current Jev approach. Published results are consistent. On closed, read-off-the-text criteria, decision models tie LLM judges at roughly 5–350× lower cost (depending on which LLM they are compared with) and much lower latency, with far lower run-to-run variance. They trail on ordinal rubrics, long agent traces and multi-step verification, and they give no rationale. Their calibration depends on the task, is often overconfident, and is not published by most vendors. Routing results are mixed: decision models are useful as one input to a threshold-and-cost policy, not as a drop-in router. Taken together, the evidence argues for a low-level primitive, which routing needs, with the task adapter and the eval judges built as thin layers on top.

## Key Findings

- **Code-in-control framing from vendors.** TypeSafe: "Keep control flow, deterministic rules, and side effects in code… Use probabilities and confidence to act, ask for review, or escalate." OpenAI: "your application runs any actions those answers select." The intended unit is a call from code that feeds an `if`. ([TypeSafe how to build](https://docs.typesafe.ai/concepts/how-to-build-with-system-one), [OpenAI Decisions guide](https://developers.openai.com/api/docs/guides/decisions))
- **Most frameworks made it a separate model type.** LangChain added `langchain_core.decisions.BaseDecisionModel`. In the AI SDK, "Decision models are isolated from stable `ProviderV4`". LangSmith: "To switch between an LLM judge and a decision model, create a new evaluator". Braintrust shows Jev only in the scorer/classifier picker. ([LangChain](https://reference.langchain.com/python/langchain-core/decisions), [AI SDK](https://ai-sdk.dev/docs/reference/ai-sdk-core/decide), [LangSmith](https://docs.langchain.com/langsmith/decision-model-evaluator), [Braintrust](https://docs.braintrust.dev/integrations/ai-providers/typesafe))
- **The schema-mapped "model" approach also has peers.** DSPy maps signature fields and Pydantic AI maps `output_type` fields to questions. Both let the same program run on an LLM or a decision model. DSPy dropped its special Jev client to make Jev an ordinary `dspy.LM`. ([DSPy](https://dspy.ai/current/api/experimental/DecisionTypes/), [DSPy PR #10648](https://github.com/stanfordnlp/dspy/pull/10648), [Pydantic AI](https://pydantic.dev/docs/ai/models/decision/))
- **The primitive can be backed by an LLM.** The AI SDK's Anthropic adapter, Vercel Gateway language-model fallbacks, DSPy and Pydantic AI all answer decision requests with LLMs through structured output, without native distributions or with prompted P(true). ([AI SDK](https://ai-sdk.dev/docs/ai-sdk-core/decisions), [Vercel](https://vercel.com/docs/ai-gateway/models-and-providers/decision-fallbacks))
- **Judge accuracy ties on closed criteria and trails on rubrics and agents.** MLflow found 30/30 agreement for Jev, matching GPT-5.6 Terra and Luna, at about 1/4 the cost of Luna. In a 5,003-pair rubric study, Jev was significantly different from flash-tier LLM judges in only 8 of 27 comparisons, while the LLMs cost 16–357× more. On ~15k production requests, three.dev's verdict was "As a verdict, no. As a filter, yes": AUC 0.88 single-turn, 0.79 on agent traffic, and it could not name failure reasons. ([MLflow](https://mlflow.org/blog/jev-llm-judge/), [arXiv 2609.29769](https://arxiv.org/abs/2609.29769v3), [three.dev](https://three.dev/blog/jev-vs-the-llm-as-a-judge))
- **Calibration depends on the task and is not guaranteed.** ECE was 0.011–0.046 on factual yes/no checks but 0.108–0.284 on legal and rating tasks. Jev is overconfident on TREC relevance (only 66% of pairs scored above 0.9 are relevant), and Platt scaling fixed much of that. On math-answer checks, OpenAI Decisions did worse than a constant 0.5. Vendors mostly publish no calibration figures. ([Scorable](https://scorable.ai/post/decision-models-vs-llm-as-a-judge), [arXiv 2611.11480](https://arxiv.org/html/2611.11480), [Zenodo report](https://zenodo.org/records/24243017/files/report.pdf))
- **A Score answer is G-Eval's readout.** A decision-model Score is the probability-weighted expected level, the same quantity G-Eval derives from token logprobs. Logprobs are becoming unavailable or unreliable on frontier models, so native distributions are a sturdier source for the soft score. ([Jev survey](https://evan-py-chen.github.io/jev-survey/jev-survey.pdf), [arXiv 2610.20634](https://arxiv.org/html/2610.20634), [arXiv 2609.10996](https://arxiv.org/html/2609.10996))
- **The recommended pattern is screen-then-judge.** Run the decision model on all traffic and send the uncertain band or flagged items to an LLM judge for a rationale. Arize, MLflow, three.dev and Scorable all recommend this. A rubric study found such cascades "mainly save cost": they add at most 2.7 points of accuracy, because errors are correlated. ([Arize](https://arize.com/blog/typesafe-jev-llm-judge/), [arXiv 2609.29769](https://arxiv.org/abs/2609.29769v3))
- **Routing by difficulty or effort has been built, with mixed results.** Implementations include LangChain `ModelRouterMiddleware`, a Gemini decision router that picks `thinking_level`, a TrueFoundry gateway classifier, and Vercel conditional decision fallbacks. TrueFoundry kept Opus-level pass rates with 57–75% savings on benchmarks but only 30% on real traffic. Another study found OpenAI Decisions' zero-shot difficulty signals worse than a tiny local router, and `needs_reasoning` carried no signal. ([LangChain](https://docs.langchain.com/oss/python/integrations/providers/typesafe), [gemini-decision-router](https://github.com/kweinmeister/gemini-decision-router), [TrueFoundry](https://www.truefoundry.com/docs/ai-gateway/auto-routing), [route-or-not](https://github.com/kemlow/route-or-not))
- **Guardrails are competitive but not a clear win.** In Red Hat's benchmark Jev scored 86% on both tasks and was the best on content safety. They found decision models no faster, cheaper or better than an LLM judge, and pre-trained small classifiers were still strong. ([Red Hat](https://developers.redhat.com/articles/2026/10/02/benchmarking-ai-decision-models-against-traditional-guardrails))
- **Provider semantics need explicit decisions in any abstraction.**
  - Choice/Score `confidence` measures how concentrated the distribution is. It is not the probability of the chosen option.
  - Noul/predicate answers have no confidence.
  - OpenAI can refuse individual questions.
  - Choice answers are biased toward option order.
  - Tools disagree on how to turn an answer into a stored score: probability, threshold, mapped choice, or normalised expected level.

  ([Vercel](https://vercel.com/docs/ai-gateway/models-and-providers/decision-fallbacks), [framework-integrations.md](./framework-integrations.md))

## Details

- [eval-judging.md](./eval-judging.md): the published judge comparisons in one table, calibration evidence, the link to G-Eval, recurring eval patterns (cascade, hybrid, abstention) and limitations. Read it for the P1 eval design.
- [routing-and-control-flow.md](./routing-and-control-flow.md): routing to a model or reasoning effort (implementations and results), guardrails, agent tool gating and middleware, and wiring patterns. Read it for the "lower-level primitive for routing" question.
- [framework-integrations.md](./framework-integrations.md): a tool-by-tool table covering LangChain, AI SDK and Gateway, LangSmith, Langfuse, Opik, Braintrust, Phoenix, promptfoo, MLflow, DeepEval, DSPy, Pydantic AI, Inspect and TrueFoundry, with each one's integration shape and the conventions it uses. Read it to see how others structured the API.
- [kiln-design-implications.md](./kiln-design-implications.md): inference only. Arguments for and against task vs primitive, a shape consistent with the evidence, and open questions for the spec.

## Open Questions / Gaps

- I found no study comparing Kiln-style G-Eval (logprob-weighted) directly against native decision-model distributions on the same rubric. The link between them is analytical, not measured.
- Almost all judge benchmarks are small: 5 to a few thousand items, often with labels from an LLM or unaudited. The vendor numbers (TypeSafe workflow evals) use labels from other models.
- Calibration figures are mostly for Jev. Independent data for OpenAI Decisions and Gemini Decision is thin: one off-distribution report and Google's own 0.025 claim, which I saw only as cited.
- Several use-case sites (jevtypesafeai.com, jev-llm.com, jev-recipes.com) are third-party, not TypeSafe-official. I used them only as examples of patterns.
- I could not open the TypeSafe docs pages "Confidence" and "Routing by probability" directly. Their content reached me only through third-party summaries and the Vercel docs.
- I found no framework that exposes a decision model as a tool for an LLM to call, so the "as a tool" shape appears unused.

## Sources

- [TypeSafe: How to build with TypeSafe](https://docs.typesafe.ai/concepts/how-to-build-with-system-one): vendor design guidance on code-in-control, thresholds and fan-out (undated docs, read 2026-12-16)
- [TypeSafe: Use-case map](https://docs.typesafe.ai/concepts/use-case-map): vendor list of use cases
- [OpenAI Decisions guide](https://developers.openai.com/api/docs/guides/decisions): OpenAI's positioning and threshold guidance (GA)
- [OpenAI Graders guide](https://developers.openai.com/api/docs/guides/graders): hosted Evals graders shut down on 2026-11-30
- [LangChain decisions reference](https://reference.langchain.com/python/langchain-core/decisions) and [TypeSafe integration](https://docs.langchain.com/oss/python/integrations/providers/typesafe): the `BaseDecisionModel` primitive and router/tool-gate middleware
- [LangChain OpenAIClassifier](https://docs.langchain.com/oss/python/integrations/decision_models/openai_classifier): limits of the portable interface
- [LangSmith decision model evaluator](https://docs.langchain.com/langsmith/decision-model-evaluator) and [API](https://docs.langchain.com/langsmith/smith-api/run/create-decision-model-rule): the separate evaluator type
- [AI SDK Decisions](https://ai-sdk.dev/docs/ai-sdk-core/decisions) and [experimental_decide reference](https://ai-sdk.dev/docs/reference/ai-sdk-core/decide): the isolated primitive and the LLM adapter
- [Vercel AI Gateway decision fallbacks](https://vercel.com/docs/ai-gateway/models-and-providers/decision-fallbacks): conditional escalation and confidence semantics (2026-12-02)
- [Braintrust LLM-as-a-judge](https://docs.braintrust.dev/evaluate/llm-as-a-judge) and [TypeSafe integration](https://docs.braintrust.dev/integrations/ai-providers/typesafe): the judge-slot integration
- [Arize Phoenix: configuring the decision model](https://arize.com/docs/phoenix/evaluation/how-to-evals/configuring-the-decision-model): `DecisionModel` in the `llm` slot (evals 3.10.0, 2026-11)
- [promptfoo TypeSafe](https://www.promptfoo.dev/docs/providers/typesafe/) and [OpenAI Decisions](https://www.promptfoo.dev/docs/providers/openai-decisions/): grading assertions and their limitations
- [MLflow: Can Jev replace your LLM judge?](https://mlflow.org/blog/jev-llm-judge/): benchmark and `make_judge` integration (2026-09-22)
- [DeepEval eval modes](https://deepeval.com/docs/evaluation-eval-modes): hybrid and system_one modes
- [Langfuse decision model evaluators](https://langfuse.com/docs/evaluation/evaluation-methods/decision-models) and [PR #18389](https://github.com/langfuse/langfuse/pull/18389): evaluator type and canonical question shape
- [Opik online evaluation rules](https://www.comet.com/docs/opik/production/online-evaluation/rules): decision model evaluators
- [DSPy Decision types](https://dspy.ai/current/api/experimental/DecisionTypes/) and [PR #10648](https://github.com/stanfordnlp/dspy/pull/10648): the schema-mapped approach (2026-10-19)
- [Pydantic AI decision models](https://pydantic.dev/docs/ai/models/decision/): agent-on-a-decision-model with LLM fallback
- [inspect-typesafe](https://github.com/jasongwartz/inspect-typesafe) and [inspect-drex](https://github.com/nace-ai/inspect-drex): community Inspect provider and scorer
- [TrueFoundry auto routing](https://www.truefoundry.com/docs/ai-gateway/auto-routing): decision-model router benchmark (October 2026)
- [gemini-decision-router](https://github.com/kweinmeister/gemini-decision-router), [route-or-not](https://github.com/kemlow/route-or-not), [JevRouting](https://github.com/CreativeMonke/JevRouting), [system-one-router blog](https://blog.mornati.net/system-one-router-picking-the-right-llm-for-every-prompt/), [torana.sh](https://torana.sh/blog/local-decision-model-router/): routing implementations and results
- [three.dev: Jev vs the AI Judge](https://three.dev/blog/jev-vs-the-llm-as-a-judge): 15k-request production comparison (2026-09-23)
- [LangChain blog: Jev agent evals](https://www.langchain.com/blog/jev-agent-evals-langsmith): accuracy and variance (2026-09-20)
- [Arize: Can decision models replace LLM judges?](https://arize.com/blog/typesafe-jev-llm-judge/): positioning and the screen-then-judge pattern (2026-09-18)
- [Scorable: Decision models vs LLM-as-a-judge](https://scorable.ai/post/decision-models-vs-llm-as-a-judge): a survey of calibration and accuracy evidence (2026-10-22, updated 2026-11-07)
- [Rao & Callison-Burch, arXiv 2609.29769v3](https://arxiv.org/abs/2609.29769v3): rubric-judge comparison and cascades (2026-10-13)
- [Deußer et al., arXiv 2609.37647](https://arxiv.org/abs/2609.37647): broad Jev benchmark, calibration and rubric scoring (2026-09-29)
- [Zhuang et al., arXiv 2611.11480](https://arxiv.org/html/2611.11480): relevance calibration and Platt scaling (2026-11-08)
- [Do Rosario, arXiv 2610.20634](https://arxiv.org/html/2610.20634): probability provenance and a confidence-gated cascade (2026-09-30)
- [Hsiao, arXiv 2609.10996](https://arxiv.org/html/2609.10996): G-Eval logprobs vs verbalized confidence on GPT-5-era models (2026-09-10)
- [Orden, independent calibration check (Zenodo)](https://zenodo.org/records/24243017/files/report.pdf): Gemini, OpenAI and Jev calibration off-distribution (measured 2026-11-14/15)
- [Chen et al., Jev survey](https://evan-py-chen.github.io/jev-survey/jev-survey.pdf): survey of prior research (undated PDF)
- [Red Hat: decision models vs guardrails](https://developers.redhat.com/articles/2026/10/02/benchmarking-ai-decision-models-against-traditional-guardrails): guardrail benchmark (2026-10-02)

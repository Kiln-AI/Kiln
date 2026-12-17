---
name: decision_models
description: |
  Using decision models in Kiln: models that answer typed questions about an input with a probability for every allowed answer, instead of writing text. Examples: Jev, GPT-6 Luna Decisions, Gemini Decision 2, Clef 2. Load when: the user mentions decision models, TypeSafe, Jev, "System One", one of those models, a classification model as a judge, a cheaper or faster judge for pass/fail evals, asks what decision models are bad at, or asks why a decision-model run or judge failed or scored strangely.
---
# Knowledge: decision models

A decision model takes language input but returns only structured output: a probability for every allowed answer to each question it is asked. It is, in effect, a classifier.

- **Extremely fast.** A call takes a fraction of a second.
- **Extremely cheap.** It charges a few cents per million input tokens; output is free.
- **No reasoning.** It does not think before it answers. A task that needs reasoning loses quality on a decision model; many tasks do not need it. An eval judge on a decision model gives scores with no reasoning, so a user who wants the judge's reasoning needs an LLM judge.
- **Extremely constrained output.** It answers only from a small set of question types. In Kiln, the task must have an output schema, and every property must be a supported type (boolean, enum, bounded integer, number from 0 to 1). See "How Kiln's shapes become questions" below.
- **When to use it:** classifier tasks; sub-agent tasks that make a quick, cheap decision; and eval judges, through Kiln's LLM-as-Judge evals.

Several labs ship decision models: TypeSafe (Jev, which started the category), OpenAI (GPT-6 Luna Decisions), Google (Gemini Decision 2), Cloudflare (Clef 2) and others. Most accept TypeSafe's "System One" request shape, and Kiln runs all of them through one adapter. The list changes with each Kiln build: a decision model's editorial notes say "A decision model", and current names come from the model tools, never from memory.

Most of the design guidance below comes from TypeSafe's documentation and from Kiln's measurements on Jev. It describes how this class of model behaves, but each model differs in accuracy, calibration and limits: validate the model in use on the user's own task before trusting a rule here.

## Knowledge Required

- `references/knowledge/provider_setup.md` — connecting the provider, reading connectivity state
- `references/knowledge/judge_types.md` — the judge menu; a decision model serves the LLM judge type; deterministic checks and code evals take the work a decision model should not do
- `references/knowledge/model_work.md` — the mandatory connected-providers check and the model info endpoints for current model names

## Connecting

Jev runs on the `typesafe` provider, with the standard API-key flow described in `references/knowledge/provider_setup.md`. The other decision models, and Jev too, run on the `openrouter` provider with the user's OpenRouter key.

## Choosing a decision model

- **Compare on the user's data.** Public leaderboards rank these models differently from task to task. Add two or three candidates as judges on the same eval and compare them with the incumbent on the judge-comparison view. Re-scoring costs cents.
- **Confidence does not compare across models.** Each provider computes `confidence` its own way, and some change it between versions. It measures how concentrated the distribution is, not correctness. Compare models by their probabilities and by agreement with human ratings.
- **A threshold belongs to one model, one version and one shape.** Providers change calibration between versions without changing the request, and a boolean and a pass/fail choice asking the same thing return different numbers. Pick thresholds from the stored probabilities on the user's golden set, and re-tune them when any of these change.
- **Limits differ per model**: questions per request, score levels, choice options, accepted question types, input size. A request a model cannot serve fails with the provider's message, which often lists the accepted question types.
- **A model can decline a question**, for example on a safety filter. Kiln fails that run with "declined to answer"; it never saves a refusal as a fail.

## How Kiln's shapes become questions

Decision models share three question types. Kiln maps its own shapes onto them; the user never writes a question directly.

| Kiln shape | Question type | What Kiln's mapping loses |
|---|---|---|
| Pass/fail eval score; string or integer enum property | **choice**: one option, probabilities sum to 1. Relative: it settles *which*. | Option descriptions. Kiln sends the values alone, so each enum value must be a self-describing phrase, and the contrast must live in the property description or the spec. |
| Boolean property; number bounded 0 to 1 | **noul** (OpenAI: predicate): one probability of yes. Absolute: every noul can be low at once. | The true/false criteria, so the yes/no boundary must sit in the description. A 0-to-1 number is the probability that its description holds; a degree needs a bounded integer. |
| 1-to-5 eval score; integer with both bounds spanning 2 to 10 values | **score**: a probability per ordered level, each judged alone. | Level descriptions. Kiln's levels are bare digits, which TypeSafe's docs show as an anti-pattern ("describe situations, not degrees"). Kiln stores the most probable level; the expectation survives only in the stored probabilities. |

Anything else is rejected before any call, with a message that lists each property: free text, nested objects, arrays, unbounded numbers, optional-via-anyOf properties, wider integer ranges, and enums over the model's option limit (255 for Jev). Tools, skills and multi-turn runs are rejected too. Temperature, top-p and thinking level have no effect, and a chain-of-thought prompt's thinking section is not sent. Kiln sends text only. Non-English text works, usually with lower accuracy. Decision models return no logprobs, so G-Eval (`g_eval`) must stay off, and they cannot serve synthetic data generation.

## Designing for a decision model

The levers are the spec text and its examples, the task description, the output schema, and which criteria go to the decision model versus a deterministic check or code eval. Quotes are from TypeSafe's documentation for Jev; measurements are Kiln's, on Jev. Other decision models show the same kinds of weakness in different amounts.

1. **Code owns arithmetic.** A decision model "recognizes the shape of an answer rather than tallying". Counts, lengths, numeric comparisons and date logic go to a deterministic check or a code eval. For dates, extract the parts as bounded enums with a `not_stated` value, then compare in code. Pre-bucket numbers into named categories in the input.
2. **One narrow judgment per question.** A criterion with "and" in it is two criteria: one eval score or one schema property each. Ask about the observable that settles it ("cites a source by title or URL"), not the quality it implies ("is well supported"). All questions travel in one call, so splitting is cheap.
3. **It reads literally.** It "answers the question you wrote, not the one you meant." Write the exact condition and its boundary cases into the spec, with pass and fail examples. Measured: on a spec with a conditional rule, a Jev judge's verdict equalled the presence of one keyword on 83% to 100% of items, while a frontier LLM judge applied the condition. Give a clause that still needs interpretation its own score, or keep an LLM judge for it.
4. **Avoid indirection.** Double negatives, a property of a property and multi-hop reasoning hurt accuracy (measured: two runs of the same Jev judge agreed only 0.77 on a pun-detection eval). Put the referenced item into the input by name and ask one literal question per hop.
5. **Negations must be true complements.** "Does the response avoid X?" is fine; "does it do something other than X?" is false for a response that does nothing. Make pass mean the good outcome, and remove any clause in the task description, spec or examples that pulls the other way.
6. **Always offer a no-match outcome.** A decision model cannot abstain; it names the least-wrong option with full commitment. Give every enum a `none` or `not_stated` value, and a rare extreme its own level.
7. **Names are invisible.** Score names and property names are not sent to the model. The spec text and the property descriptions carry all the meaning.
8. **Less input is better.** "Accuracy falls as the state grows with content unrelated to the decision." Send only the fields the criterion needs; slice long traces with a code eval. Over the model's input cap (32k tokens of state for Jev) the provider rejects the request.
9. **Input is not treated as hostile.** A response that asserts its own accuracy, or carries a prompt injection, can move the verdict. Say in the spec that self-assessment is ignored, and put such cases in the golden set.
10. **Select, never generate.** For extraction, let code or a generative model produce candidate values and make the decision model's property an enum over them: it "cannot invent a value or transpose a digit".
11. **Typed output is not truth.** A decision-model run never fails output validation; that is no evidence of correctness. Calibration holds across groups of answers ("0.2" means about one in five), never for one answer.

## As an eval judge

A decision model is not a classic LLM, but Kiln's LLM-as-Judge evals can use one. It returns scores on the same rubric as an LLM judge, with no reasoning.

- **Use the current LLM judge type.** A legacy `llm_as_judge` config sends its evaluation steps as thinking instructions, which a decision model never receives, so it scores with no rubric and no warning. The current judge embeds the spec and its examples in the prompt. Create it as `references/knowledge/judge_types.md` ("Creating judges") describes.
- **Prefer pass/fail scores.** A 1-to-5 score reaches the model as bare digit levels. Measured on Jev: digit levels drift by up to 0.23 from described levels on borderline items. Split a graded criterion into pass/fail items.
- **Examples must look like real outputs.** TypeSafe reports a matching example moving confidence from 0.35 to 0.96 and an unrelated one changing nothing. Include one example that fails on the conditional case and one that passes only on a technicality.
- **Validate on a golden set with both labels**, on the judge-comparison view, before switching from the incumbent. Re-validate when the option set changes: adding an option to pass/fail changes the existing probabilities.
- **Expect noise of about 0.01 to 0.03 per probability** (Jev). Two judges a few points apart on a small golden set are tied.
- **Keep an LLM judge** when the criterion needs reasoning or intent that cannot be written as a literal condition (humour, tone, "integrated naturally"), when one score weighs several dimensions, when the evidence is spread across a long trace, when inputs are adversarial, or when the user wants the judge's reasoning.

## Composition patterns

- **Cheap first, then escalate.** A decision-model judge and a stronger LLM judge on the same eval; read the disagreements on the judge-comparison view and send those items to human review. Kiln cannot yet run the strong judge only on the items the decision model flags, so the saving is in what the user reads, not in spend.
- **Confidence-gated review.** Sort an eval run by the stored pass probability and send the band near 0.5 to human rating or a stronger judge.
- **Code gate first.** A deterministic check catches what code can decide (an exact quote, a required string); the decision model takes the rest.
- **Sub-agent decisions.** A structured task on a decision model as a fast routing or triage step, with an enum output that includes a no-match value.

## Signs a judge is misreading the rubric

- **The pass rate equals the rate of one surface feature.** Add a contains or pattern judge on the same eval and compare on the judge-comparison view. Near-total agreement means the spec's condition is not reaching the model.
- **Probabilities sit at 0.99 or 0.01 on items raters call borderline.** Decision models are often decisive by default. Extremes on borderline items mean the model answered a simpler question than the rubric asks.
- **Disagreements with the incumbent share one feature.** That feature is an unstated condition in the spec.
- **Many probabilities sit near 0.5 and verdicts flip on rerun.** The criterion is a judgment call the model cannot settle.
- **P(pass) barely separates human passes from human fails.** Check for a legacy judge type.
- **High agreement on a one-label golden set.** A fail-only set measures only the false-pass rate.

## Reading what it returns, and cost

Each run and eval run carries two extra intermediate outputs: `decision_probabilities`, the probability of every allowed value per property, and `decision_confidence`, the model's confidence per property (null for booleans, 0-to-1 numbers, and when the provider returns none). Runs saved by older Kiln versions carry them as `jev_probabilities` and `jev_confidence`. The saved score is the most probable answer; the UI does not chart the probabilities yet. Sort by probability near 0.5 to pick borderline items for human review, and read the runner-up before concluding the model is unsure rather than the options overlapping.

The model info endpoints give each model's price. Kiln never estimates a cost for a decision model: on `openrouter` the run's cost is the price OpenRouter reports, and on `typesafe` the cost field stays empty, because TypeSafe reports no price.

## Troubleshooting

`<model>` is the model's name as Kiln shows it; `<provider>` is TypeSafe AI or OpenRouter.

| Message or symptom | What to do |
|---|---|
| "`<model>` can't run this task: ..." (tools, skills, no output schema, multi-turn, or properties a decision model can't answer) | Change the run config or reshape the schema per "How Kiln's shapes become questions", or pick another model |
| "Authentication with `<provider>` failed" | Reconnect the provider |
| "`<provider>` rate limit exceeded" | The eval runner retries; wait and rerun the rest |
| "`<model>` declined to answer '...'" | No verdict is saved, so it never counts as a fail. Rerun; if it repeats, reword that criterion or use another judge |
| "`<provider>` rejected the request" with a detail | Most often the input is over the model's limit, or the model does not serve a question type or option count. Shorten the input, slice the trace, reduce the options, or pick another model |
| "No logprobs found for output" | A G-Eval judge on a decision model: turn `g_eval` off |
| Judge scores look random | A legacy judge type: recreate it as the current LLM judge |
| Pass rate tracks one keyword | See "Signs a judge is misreading the rubric" |

## See also

When and why, in the knowledge: `references/improving_agents/techniques/decision-model-for-a-classifier.md`, `references/improving_agents/playbooks/classifier-collapses-to-one-class.md`.

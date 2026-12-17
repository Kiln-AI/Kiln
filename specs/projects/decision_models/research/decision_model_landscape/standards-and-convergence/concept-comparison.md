# Cross-Provider Concept Comparison

Read on 2026-12-16. This compares concepts, not every field; per-provider detail belongs to the provider subtopics. Primary sources: [TypeSafe API](https://docs.typesafe.ai/api/system-one), [TypeSafe models](https://docs.typesafe.ai/models), [OpenAI create-decision](https://developers.openai.com/api/reference/resources/decisions/methods/create/index.md), [Gemini guide](https://aistudio.google.com/docs/decisions-api) and [reference](https://aistudio.google.com/api-reference/decisions), [Cloudflare Clef](https://developers.cloudflare.com/workers-ai/models/clef/), [vLLM Structured Decisions](https://docs.vllm.ai/en/latest/serving/online_serving/structured_decisions/), [Microsoft Learn](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision), [OpenRouter guide](https://openrouter.ai/docs/guides/features/decisions) and [OpenAPI](https://openrouter.ai/openapi.json), [LiteLLM](https://docs.litellm.ai/docs/decisions), [AI SDK](https://ai-sdk.dev/docs/ai-sdk-core/decisions).

## What every provider agrees on (the converged core)

1. **One shared input, many typed questions, one request.** Every provider evaluates N questions against one state or input in one call and returns one answer per question. Gemini: "Shared input prefix evaluated once across all decision questions." TypeSafe: questions "are evaluated in parallel and all see the same state."
2. **Three core question types:** yes/no, single-choice over caller-defined options, and score over an ordered rubric. The names differ (yes/no is `noul` in System One and Gemini, `predicate` in OpenAI, `boolean` in the AI SDK), but the semantics are the same.
3. **Answers are probabilities, not text:**
   - yes/no → P(true) in [0, 1]
   - choice → the argmax option plus a closed-world distribution over all options (sums to ~1)
   - score → the **probability-weighted expected level over 0-based indices**, which "may fall between" levels, plus the per-level distribution. OpenAI, Gemini, TypeSafe, LangChain, AI SDK, Microsoft and OpenRouter all define it this way.
4. **Caller-chosen question IDs** key the answers. OpenAI keys them by an array position plus an echoed `name`.
5. **Billing is input-token-centric.** Output is free or near zero. Gemini: "$0.10 per 1M input tokens with $0 output tokens" ([Google blog, 2026-12-15](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-decision-2/)). TypeSafe: "You pay per input token. Output tokens are free." Cloudflare: "Clef models do not charge for output tokens." Exception: OpenRouter notes "select endpoints use per-request or standard token pricing", and LLM-backed adapters bill normally.
6. **No explanation text.** No provider returns a rationale. OpenRouter adds an optional `evidence` excerpt array, which comes from LangChain's model per its schema description.

## Where they diverge

### Question types beyond the core three

| Extra type | Who |
|---|---|
| `box` (bounding box in an image) | TypeSafe Jev 1.14+ ("Dreamer-ready", needs the `TypeSafe-Danger-Zone-Images` header), OpenRouter, LiteLLM, AI SDK, LangChain core, Open System One. Not OpenAI, not Gemini ("Box questions return 400" via LiteLLM). |
| Extraction / value questions (`text`, `number`, `date`, `list`, `estimate`, `forecast`, …) | Open System One (unprefixed names), OpenRouter (`extract_*`, `multi_extract_*`, settings in `criteria`), Cloudflare Clairic (LiteLLM serves it on `/v1/extraction`) |
| `locate`, `extract` (spans) | Perplexity, Inception (secondary source: [whichmodelhq](https://whichmodelhq.com/guides/decision-models-compared)) |
| multi-label | **Nobody natively.** The AI SDK says it "does not … perform multilabel classification". Pydantic AI simulates it as one yes/no per option. |

### How options are declared

- **Choice:** a map `{label: description|null}` in System One, Gemini, Clef, Microsoft and OpenRouter. An array of `{value, description}` in OpenAI, where values may be booleans. vLLM labels options with letters A to Z internally, so it caps choices at 26.
- **Score:** an ordered array of level descriptions in System One and Gemini. An array of `{label, description}` in OpenAI. Level *names* are not sent in System One; Pydantic AI warns: "describe situations, not degrees".
- **Yes/no criteria:** `{true, false}` in System One; `{true_description, false_description}` in Gemini; not supported in OpenAI.
- **Instructions:** optional in System One (`JSONContent`); required in OpenAI and Gemini. Gemini allows text only. OpenAI allows text, image and JSON parts.
- **Rich content in instructions and criteria:** System One allows any JSON and (on TypeSafe) image placeholders. OpenAI allows image parts in instructions. Gemini allows text only.
- **Question IDs are not semantic:** "The model never sees question keys, so write the full question in the instructions field" (Gemini guide). Pydantic AI and LangChain's Microsoft guidance say the same.

### Probability and confidence semantics (the biggest portability hazard)

P(true), the choice distribution and the expected score mean the same thing everywhere. **`confidence` does not:**

| Provider | yes/no confidence | choice confidence | score confidence |
|---|---|---|---|
| TypeSafe | none (`noul` only) | separate statistic; per the AI SDK, "not the selected option's probability or a portable confidence measure" | same separate statistic |
| OpenAI | none ("the probability is the answer") | separate value; LiteLLM's example shows probs 0.99/0.01 with confidence 0.98 | example: max p 0.74, confidence 0.61, so not p_max |
| Gemini Decision 1 | `max(noul, 1-noul)` | `p_max` | `p_max` (older reference text) |
| Gemini Decision 2 | same | same | "how tightly predictions cluster around `score`" |
| vLLM `/v1/systemone` | returned | "the chosen option's probability over the whole vocabulary: its share of the labels times `label_mass`" | same |
| Cloudflare Clef | — | example: p 0.9908, confidence 0.9727 (via LiteLLM translation), so not p_max | — |
| OpenRouter | optional; its example shows `1-p` = `max(p,1-p)` | optional | optional |
| Pydantic AI (client-side) | its own definition: margin from the threshold, scaled 0 to 1 ("at the default of 0.5 that is the distance from the coin flip, doubled") | backend's value | backend's value |
| Open System One | n/a | "the confidence in the selected choice, from 0 to 1" (not defined further) | same |

How the abstractions respond:

- The **AI SDK** removes confidence from the portable answer type: "Provider-specific confidence statistics belong in `providerMetadata`." It also says: "The SDK does not promise calibration across providers."
- **Pydantic AI:** "Not every backend's probabilities are calibrated the same way, so a bar tuned on one backend does not carry over to another." It also recommends pinning the model version a threshold was tuned against.
- **Gemini 2 versus Gemini 1** changed the yes/no range (clamped to `[0.01, 0.99]` before, full `[0,1]` now) and the meaning of score confidence under the same request shape ([Vercel changelog](https://vercel.com/changelog/gemini-decision-2-now-available-on-ai-gateway)).

**Calibration claims differ.** TypeSafe trains for it ("trained with RLCD to return calibrated decisions", [TypeSafe models](https://docs.typesafe.ai/models)). Gemini calls its answers "calibrated". vLLM's generic logprob reader is plain softmax over label tokens, with no calibration step described on its docs page. A secondary source says vLLM notes the probabilities are "currently uncalibrated", which I did not confirm.

**Determinism:**
- vLLM: "Probabilities can differ between identical requests. They depend on which requests share a batch".
- Gemini 2: "adding or removing sibling questions … can still introduce small numeric shifts due to unaligned batch packing."

### Input format

| | Text | JSON / structured | Images | Audio / video / PDF | Messages / history |
|---|---|---|---|---|---|
| TypeSafe | yes | `state` is any JSON | `assets` + placeholders (opt-in header) | no | put it in `state` yourself |
| OpenAI | yes | `input_json` parts | `input_image` (data URL or HTTPS) | no (LiteLLM: "`openai/` … refuse clips") | native role messages, tool calls and tool outputs |
| Gemini | yes | serialized | yes | audio, video, PDF (and Office docs per the reference) | no |
| Cloudflare Clef | yes | any JSON | `images` list (≤4); Clef-omni audio and video | Clef-omni | no |
| Microsoft | yes | JSON | `assets`, referenced as `image:<name>` | no | no |
| vLLM | yes | sent as JSON text | model-dependent | model-dependent | no |

### Limits (headline numbers)

| | Questions / request | Choice options | Score levels | Context |
|---|---|---|---|---|
| TypeSafe Jev | context-bound; third-party figures vary (~32; "no fixed cap") | ≤255 | 2–10 per docs (the AI SDK says TypeSafe accepts 1) | 64k/request, 32k/question; 262k with the long-context header |
| OpenAI Luna | 1–400 | 2–255 | 2–10 | not stated in the reference |
| Gemini Decision | 1–1,000 | 2–255 | 2–255 (2–10 recommended) | 262,144 |
| Cloudflare Clef | 1–64 | not stated on the model page | not stated | 65,536 |
| vLLM generic | 64 | 26 | 10 | model |
| LiteLLM (gateway-enforced) | 1–128 | 2–255 (OpenAI route) / 1–255 (System One route) | 2–10 / 1–10 | — |

A portable client needs per-model capability limits. Pydantic AI does this with `decision_max_choice_options` and `decision_max_score_levels` in a model profile. The AI SDK uses `supportedQuestionTypes`.

### Refusals and partial results

- **TypeSafe:** always answers every question; there is no abstain (Kiln's [Jev research](../../../../jev_provider/research/jev_api/summary.md)).
- **OpenAI:** a per-question `{type: "refusal", name}`; "other questions can still receive answers."
- **OpenRouter:** a per-question `{type: "refusal"}`. Its guidance: "Treat a refusal … as 'not answered', never as a safe or negative verdict … fail closed".
- **Gemini:** blocked input gives "HTTP 400" (guide) or `prompt_feedback.block_reason` with empty answers (reference). The two pages disagree.
- **Open System One:** the whole request fails with 422 `refused`; "MUST NOT return a partial `answers` object".
- **AI SDK:** "If the model refuses any question, the call throws `Experimental_DecisionRefusalError`"; "there is no partial success".
- **LiteLLM** with `drop_params`: a dropped question comes back as `{"type": "refusal"}` on `/v1/decisions` and is left out of `answers` on `/v1/systemone`.

### Batch support

- **Many questions × one state** is universal, and it is the main cost lever: the state is read once.
- **Many states per request:** I found no provider that accepts it. The AI SDK: "It does not … batch unrelated states. Run separate calls for separate states." vLLM reuses the state prefix across questions through prefix caching, not across states.
- **Asynchronous batch APIs:** I could not confirm that OpenAI's Batch API accepts `/v1/decisions`. A search found no evidence either way.
- **Client-side batching:** LangChain's `Runnable.batch` is client-side concurrency.

### Usage reporting

TypeSafe reports `{input_tokens, output_tokens}` (output tokens are non-zero but free). OpenAI uses its Responses-style usage with cache details. Gemini uses `total_input_tokens` and per-modality breakdowns, with output always 0. OpenRouter adds `cost`. OpenInference maps them all to `decision.token_count.input/output`.

### Model identity and aliases

TypeSafe and OpenRouter resolve aliases (`jev-latest`, `~typesafe/jev-latest`) and echo the pinned version that answered. According to OpenInference, Gemini does not echo the model. Microsoft echoes the underlying model while the request uses the deployment name.

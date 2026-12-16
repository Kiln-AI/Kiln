# Standard Efforts for Decision-Model APIs

Read on 2026-12-16. Is there a formal standard, a shared OpenAPI, a working group, or a convention? Short answer: **no vendor-neutral standards body or consortium exists**. There is one small independent open spec (Open System One), one observability convention (OpenInference `DECISION` spans), and two vendor shapes that everyone else copies or translates between.

## 1. Open System One (opensystemone.org)

The only document that calls itself an open specification for decision-model APIs.

- Repo: [github.com/bkper/open-systemone](https://github.com/bkper/open-systemone) (GitHub org shown as `opensystemoneorg/opensystemone`), site [opensystemone.org](https://opensystemone.org/). Apache-2.0. Created 2026-11-07.
- **Adoption is very small.** At read time the repo had 0 stars, 0 forks, 0 open issues, and one listed contributor (34 contributions). The only listed implementation is the Bkper AI gateway (`https://ai.bkper.app/v1/systemone`), from the company that wrote it. The site says: "Open System One started at Bkper, a bookkeeping platform … Bkper wrote down the contract its gateway serves and published it as a separate, open specification."
- It says it is independent: "It is not affiliated with TypeSafe, Cloudflare, OpenAI, Google, or Open Responses."
- Self-description: "An open specification for System One model APIs: what Open Responses is for LLMs, for System One models."

### What it defines

From [SPEC.md](https://raw.githubusercontent.com/bkper/open-systemone/main/SPEC.md) (latest release `openapi/2026-11-12.json`):

- Request `{model, state, questions, assets}`. Response `{model, answers, usage}`. "Questions and answers are unions keyed on `type`."
- **A strict superset of TypeSafe's format:** "a valid TypeSafe request is a valid Open System One request, and TypeSafe answer shapes are unchanged." "Releases MUST NOT change TypeSafe's request or answer shapes." If TypeSafe adds a colliding type, "the next dated release adopts TypeSafe's shape". In practice TypeSafe is the upstream authority.
- **No fixed path** since release 2026-11-09 (a breaking change): "A client MUST take the full endpoint URL as configuration, not build it from a base URL, so that switching implementers changes only the URL and `model`."
- **Decision types:** `noul`, `choice`, `score`, `box`, which "keep TypeSafe's shapes exactly". **Extraction types:** `text`, `number`, `date`, `time`, `datetime`, `duration`, `list`, `estimate`, `forecast`.
- **Answer guarantees** (normative):
  - `noul` "is the probability of a yes answer or a true statement, from 0 to 1."
  - `choice` "MUST be one of the question's `criteria` names and SHOULD be the one with the highest probability." `confidence` is "the confidence in the selected choice, from 0 to 1". Its meaning is not defined further.
  - `score` "is within `[0, number of criteria - 1]`: the probability-weighted average of the levels".
- **Atomic success:** "A request either succeeds with every answer or fails. An implementer MUST NOT return a partial `answers` object."
- **Standard errors:** `unsupported_question_type` (400), `unsupported_parameter` (400), and `refused` (422, added in 2026-11-12). "The request fails as a whole: the other questions get no answers." This differs from OpenAI and OpenRouter, which return per-question refusal answers. See [concept-comparison.md](./concept-comparison.md#refusals-and-partial-results).
- **Extensions:** non-core types are named `owner:type`. A type is promoted to core "when at least two independent implementers support it with the same shape and a dated release adds it."
- **Versioning:** dated, immutable OpenAPI files. Clients "pin a release by vendoring its dated file".
- **Non-goals:** auth, billing, rate limits, and errors beyond the three standard codes.
- A conformance suite (`bun run conformance --url … --model …`) checks a live endpoint.

### How it diverges from what gateways actually ship

- OpenRouter's value questions are named `extract_text`, `extract_number`, `multi_extract_*`, with settings inside `criteria` (see [OpenRouter OpenAPI](https://openrouter.ai/openapi.json), schema `DecisionsV1Request`). Open System One names them `text`, `number`, `list`, with settings at question level. The two most visible "System One superset" efforts already disagree on extensions.
- OpenRouter and OpenAI return per-question `refusal` answers. Open System One fails the whole request with 422.

**Assessment (inference):** Open System One is a useful, carefully written reference: its answer guarantees and error codes are a good checklist for a client. It is not a standard anyone has adopted. Its importance is that it writes down what is already true: TypeSafe's body is the base shape that most vendors copy.

## 2. OpenInference `DECISION` spans (Arize)

An observability convention, not a wire format, but it is the most "standards-like" cross-vendor artifact found.

- Spec: [openinference/spec/spans/decision.md](https://github.com/Arize-ai/openinference/blob/main/spec/spans/decision.md). Design discussion in Arize-ai/openinference#3808 and #3894 (cited in the spec; not read directly). Attributes are at "Development" stability.
- It defines a new span kind `openinference.span.kind = "DECISION"` and a `decision.*` namespace parallel to `llm.*`, because "Decision models are not language models": "there are no input or output messages, output tokens are often absent or free, model names and pricing live in a separate catalogue from language models, and the interesting output is a distribution over caller-supplied options rather than generated text."
- **It names the API dialects explicitly** with `decision.system` ("which request/response shape the client speaks"). Well-known values are `typesafe`, `openai`, and `google`. It says: "TypeSafe's System One / Jev API, the OpenAI Decisions API, and vLLM's native `/v1/decisions` API are different systems even though all three return typed decisions." A self-hosted vLLM serving `/v1/systemone` is still `typesafe`.
- It says Gemini's "question vocabulary mirrors TypeSafe's System One, but the request envelope, endpoint, and `usage` field names differ, so it is a distinct decision system."
- Attributes: `decision.model_name`, `decision.request.model_name`, `decision.response.model_name`, `decision.provider`, `decision.token_count.input/output`, plus `input.value`/`output.value` holding the raw JSON request and response.

This matters for Kiln: if Kiln traces decision calls, there is a convention to follow. It also shows that observability vendors treat decision models as a new model type, separate from LLMs.

## 3. OpenTelemetry GenAI semantic conventions

I searched the OTel GenAI registry and spans pages. I found **no decision operation or attributes**. `gen_ai.operation.name` covers `chat`, `generate_content`, `text_completion`, agent operations, and so on ([OTel GenAI spans](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-spans/)). No OTel work on decision models showed up. This is a negative result from search, not an exhaustive read of the repo.

## 4. Open Responses

[openresponses.org](https://openresponses.org/specification) is the open, multi-provider spec for the Responses API. My search found no decisions endpoint in it. Open System One positions itself as the decision-model counterpart to it.

## 5. Vendor positioning (de facto convention)

- **TypeSafe** names the category and the API: "System One models are a class of AI models built to make fast, structured decisions … Call a System One model … `POST /v1/systemone`" ([docs.typesafe.ai/concepts/system-one](https://docs.typesafe.ai/concepts/system-one)). I found no TypeSafe statement that the API is an open standard, and no TypeSafe-published spec beyond its own OpenAPI.
- **Cloudflare** describes Clef's `images` field as a "Clef extension to the System One API" ([Clef model page](https://developers.cloudflare.com/workers-ai/models/clef/)). That is an explicit statement that Cloudflare treats System One as the base API.
- **Microsoft** calls `Microsoft-Decision-1.1`'s request pattern "similar to a system-one API" and serves it at `<resource>/providers/microsoft/v1/systemone` ([Microsoft Learn, 2026-12-08](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)).
- **OpenAI** designed its own shape (`POST /v1/decisions`, `input` + array of `predicate`/`choice`/`score`). It does not reference System One ([OpenAI API reference](https://developers.openai.com/api/reference/resources/decisions/methods/create/index.md)).
- **Google** uses System One's question vocabulary (`noul`/`choice`/`score`, `criteria`, map-keyed questions) inside its own envelope (`input`, Interactions content blocks, `true_description`/`false_description`) ([Gemini API reference](https://aistudio.google.com/api-reference/decisions)).

## Bottom line on "is there a standard?"

- **De jure:** no. No standards body, consortium, or multi-vendor working group. The one open spec (Open System One) has a single author and a single implementer.
- **De facto:** yes, mostly. TypeSafe's System One body (`state` + map of `noul`/`choice`/`score` questions, keyed answers) is the base that most vendors and every major gateway speak. OpenAI's Decisions shape is the only significant rival. Gateways (LiteLLM, Vercel, vLLM) also expose it, because OpenAI SDKs can point at it.

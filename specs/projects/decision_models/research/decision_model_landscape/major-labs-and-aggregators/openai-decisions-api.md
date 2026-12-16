# OpenAI Decisions API (and Azure OpenAI)

## Summary

- **A new, dedicated endpoint, not a chat/Responses extension:** `POST https://api.openai.com/v1/decisions`, SDK method `client.decisions.create(...)` in every official SDK (Python, Node, Go, Java, .NET, Ruby).
- **Not a new model; a new mode on an existing model.** The only supported model is `gpt-6-luna`, a general model that is also served through the Responses API. OpenAI describes the endpoint as "Built with GPT‑6 Luna, the Decisions API focuses Luna's intelligence on questions with bounded answers ... up to 10x faster than GPT‑6 Luna through the Responses API" ([GA blog, 2026-10-22](https://openai.com/index/decisions-api/)). OpenRouter lists it as a separate slug, `openai/gpt-6-luna-decisions`, described as "GPT-6 Luna served through OpenAI's Decisions API" (OpenRouter Models API, fetched 2026-12-16).
- **"Luna" is OpenAI's model, not a separate vendor.** The project overview lists "Luna" next to Jev, Gemini and Clef. In what I found, Luna is GPT‑6 Luna, the OpenAI model behind the Decisions API.
- **Dates:** public beta 2026-10-06 ([community announcement](https://community.openai.com/t/decisions-api-is-now-available-in-public-beta/1403877); [openai-node commit "add standalone Decisions support"](https://github.com/openai/openai-node/commit/7195644a4fa98d4d379903a00e6ba6350136ab02), 2026-10-06). GA 2026-10-22 ([OpenAI blog](https://openai.com/index/decisions-api/)).
- **Pricing:** "$0.10 per million input tokens. Cached input costs $0.01 per million tokens. ... You only pay for input tokens: there are no output-token charges" ([GA blog](https://openai.com/index/decisions-api/)). During the beta there was no caching ("there are no cache-read, cache-write, or output-token charges", [beta post](https://community.openai.com/t/decisions-api-is-now-available-in-public-beta/1403877)). The guide adds: "Regional processing premiums and long-context input pricing multipliers apply" ([guide](https://developers.openai.com/api/docs/guides/decisions)).
- **Its wire format is not Jev's.** It keeps OpenAI Responses conventions (`input` items, `input_text`/`input_image` parts, lists not maps) and renames the yes/no type to `predicate`. The details follow.

## Request

From the [API reference](https://developers.openai.com/api/reference/resources/decisions/methods/create/) (fetched 2026-12-16):

| Field | Type | Notes |
|---|---|---|
| `model` | string | "Only `gpt-6-luna` is supported." |
| `input` | string, or array of items | "Provide a text string or an ordered array of messages, function calls and outputs, or custom tool calls and outputs." Items: user / developer / system / assistant messages, `function_call`, `function_call_output`, `custom_tool_call`, `custom_tool_call_output`. User content parts: `input_text`, `input_image` (data URL or http(s) URL; `detail` low/high/auto/original), `input_json` ("Limited to 32 container levels, 10,000 values, and 256 KiB"). Files, audio and item references are not supported. |
| `questions` | array, 1–400 | "Ask 1–400 questions about the input. ... Answers come back in the same order." (200 during beta.) |
| `prompt_cache_key`, `prompt_cache_options` | optional | Caching was added at GA. Breakpoints can sit on `input` parts but not on question instructions. |
| `safety_identifier` | optional string | End-user id, as in Responses. |

Question objects (a discriminated union on `type`):

| `type` | Fields | Limits |
|---|---|---|
| `predicate` | `instructions`, optional `name` | — |
| `choice` | `instructions`, `choices: [{value, description?}]`, optional `name` | "Provide between 2 and 255 choices." `value` is a string **or boolean**: "Choice values are typed: a string and a boolean with the same text are distinct." |
| `score` | `instructions`, `levels: [{label, description?}]`, optional `name` | 2–10 levels, "arrange them from lowest to highest" |

`instructions` is a string or an array of `input_text` / `input_image` / `input_json` parts, so each question can carry its own images ("Images in question instructions", a GA feature).

`name` is **optional**. Answers come back as an ordered list, so a caller can match answers by position, and `name` is echoed back as a convenience. Jev and Google instead key both questions and answers by a map key.

## Response

```json
{
  "model": "gpt-6-luna",
  "answers": [
    {"type": "predicate", "name": "damaged", "probability": 0.95}
  ],
  "usage": {
    "input_tokens": 42,
    "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
    "output_tokens": 0,
    "output_tokens_details": {"reasoning_tokens": 0},
    "total_tokens": 42
  }
}
```
([reference example](https://developers.openai.com/api/reference/resources/decisions/methods/create/))

The answer types form a discriminated union on `type`:

| `type` | Fields |
|---|---|
| `predicate` | `name`, `probability` (no `confidence`) |
| `choice` | `name`, `choice` (string or bool), `probabilities: [{value, probability}]`, `confidence` |
| `score` | `name`, `score` (probability-weighted mean of level indices), `probabilities: [{value: int, label, probability}]`, `confidence` |
| `refusal` | `name` only. "Any question can return a refusal instead of an answer; other questions can still receive answers." |

Choice example from the [guide](https://developers.openai.com/api/docs/guides/decisions):

```json
{"type": "choice", "name": "department", "choice": "billing",
 "probabilities": [{"value": "billing", "probability": 0.95}, {"value": "technical", "probability": 0.02},
                   {"value": "shipping", "probability": 0.01}, {"value": "other", "probability": 0.02}],
 "confidence": 0.93}
```

Score example: `"score": 1.1` with probabilities 0.1 / 0.7 / 0.2 across levels 0 to 2, `"confidence": 0.55`. In this example `confidence` is **not** `max(p)`, which is 0.7. OpenAI does not define `confidence` precisely: "Choice and score answers return a probability distribution and a separate `confidence` field" ([guide](https://developers.openai.com/api/docs/guides/decisions)). *Inference:* it is a model-specific spread metric, so a caller should not assume `confidence == max(probabilities)`.

## Behaviour and caveats

- **Refusals are first-class.** Kiln's Jev integration assumes the model always answers. OpenAI can refuse individual questions.
- **Dependent questions need separate requests.** "For decisions that depend on an earlier answer, send separate requests" ([guide](https://developers.openai.com/api/docs/guides/decisions)).
- **Prompt sensitivity:** "The model sees each choice's `value` and its `description` ... changing a `value` can change the result even when its description stays the same" ([guide](https://developers.openai.com/api/docs/guides/decisions)).
- **Community calibration reports (anecdotal, unverified).** In the beta thread, a user reports that `predicate` reproduced a 70% biased coin, while `choice` put 98% on heads and choice order changed the probabilities ([thread, 2026-10-07](https://community.openai.com/t/decisions-api-is-now-available-in-public-beta/1403877)). Another user found Jev more accurate on nuanced judgments and faster (median 0.3 s vs 1.6 s per turn) at a 2–3× lower cost on a few hundred questions (same thread). Treat both as signals, not benchmarks.
- **Customer latency claims:** in the GA blog, Sierra reports "under 280 ms p95", Datadog "40x faster p95" than frontier models, Box "~5x faster route selection" ([GA blog](https://openai.com/index/decisions-api/)).
- **Other surfaces:** a Decisions Playground, "Decisions API training", org usage reporting at `GET /v1/organization/usage/decisions`, GPT‑Live `session.triggers` of `"type": "decisions"`, ZDR/HIPAA eligibility, and US/EU regional processing ([guide](https://developers.openai.com/api/docs/guides/decisions), [GA blog](https://openai.com/index/decisions-api/)).
- **When OpenAI says to use something else:** "Use Structured Outputs with the Responses API when you need to generate an object that follows your own JSON schema ... or function calling" ([guide](https://developers.openai.com/api/docs/guides/decisions)).

## Azure OpenAI (Microsoft Foundry)

- The same API on a dedicated path: "The Decisions API is a dedicated endpoint, `/openai/v1/decisions`, that you call with the OpenAI SDKs or REST. Currently, `gpt-6-luna` is the only supported model." `model` is "The name of your `gpt-6-luna` deployment" ([Microsoft Learn, updated 2026-11-06](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/decisions)).
- Rollout: "rolling out to regions where `gpt-6-luna` is available. East US 2 is excluded from the rollout" (same page).
- The Azure page documents `input` as "a text string, or one or more user messages" with `input_text`/`input_image` parts. It does not list `input_json` or tool items. *Inference:* Azure may lag OpenAI's GA feature set. LiteLLM's docs agree: "`azure/` deployments send the parts on as OpenAI does" for JSON input ([LiteLLM docs](https://docs.litellm.ai/docs/decisions)).
- Microsoft also sells its **own** decision models, which use the Jev wire shape, not OpenAI's. See [cloud-and-inference-hosts.md](./cloud-and-inference-hosts.md).

## Sources

- [Decisions guide, OpenAI](https://developers.openai.com/api/docs/guides/decisions): request/response, question types, caching, pricing. Fetched 2026-12-16 (GA version).
- [Create a decision, API reference](https://developers.openai.com/api/reference/resources/decisions/methods/create/): full schema and limits. Fetched 2026-12-16.
- [Build more responsive apps with the Decisions API, OpenAI blog](https://openai.com/index/decisions-api/): GA date 2026-10-22, pricing, customer claims.
- [Decisions API is now available in Public Beta, OpenAI community](https://community.openai.com/t/decisions-api-is-now-available-in-public-beta/1403877): beta date 2026-10-06, beta pricing, anecdotal comparisons.
- [openai-node commit 7195644](https://github.com/openai/openai-node/commit/7195644a4fa98d4d379903a00e6ba6350136ab02): SDK support, 2026-10-06.
- [Use the Azure OpenAI Decisions API, Microsoft Learn](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/decisions): Azure path and limits, updated 2026-11-06.

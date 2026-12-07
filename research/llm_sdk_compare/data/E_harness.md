# E. Practical harness: same cases through litellm, any-llm, pydantic-ai (direct API)

Run on 2026-12-07. Harness: `scripts/E_harness.py` (runner), `scripts/E_adapters.py` (one adapter per library),
`scripts/E_common.py` (prompts, tools, schema, grading, HTTP recorder), `scripts/E_report.py` (this matrix),
`scripts/E_probes.py` (follow-ups). Raw rows: `data/E_results.json` (312 rows; includes the request bodies each
library put on the wire, without headers). Earlier identical pass kept in `data/E_parts_run1/` for flakiness.
Spend for both passes and probes: about $0.15 of OpenRouter credit.

## Read this first: what was and was not tested

| Route | Status | What it exercises |
|---|---|---|
| `openrouter` | tested | Each library's dedicated OpenRouter integration (`openrouter/...` in litellm, `AnyLLM.create("openrouter")`, `OpenRouterModel`). |
| `oai_compat` | tested | Each library's generic "any OpenAI-compatible endpoint" path, pointed at `https://openrouter.ai/api/v1` (litellm `openai/<model>` + `api_base`, `AnyLLM.create_openai_compatible`, `OpenAIChatModel` + `OpenAIProvider(base_url=...)`). This stands in for Cloudflare Workers AI. |
| `bedrock` (Converse) | **BLOCKED** | `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` are 14-character placeholder values, not real IAM keys. STS `GetCallerIdentity` and Bedrock `Converse` (us-east-1 and us-west-2) both answer `UnrecognizedClientException`/`InvalidClientTokenId`. The adapters have Bedrock code paths, but they never ran. |
| `cloudflare` | **BLOCKED** | `CF_AI_TOKEN` is rejected: `/user/tokens/verify` returns `Invalid API Token`, and the AI endpoint returns 401 `Authentication error`. |
| native `openai` / `anthropic` / `gemini` | SKIPPED | There are no direct API keys. |

**Caveat that matters for the decision:** every PASS below went over the OpenAI chat-completions wire format to
OpenRouter. OpenRouter did the translation to Anthropic and Gemini, not the library. The paths where these libraries
differ most were not exercised: native Anthropic Messages, Gemini `generateContent`, and Bedrock Converse, where
thinking signatures must round-trip exactly. Treat this matrix as "parity on the OpenAI-compatible path", not as
evidence about native translation quality. To unblock Bedrock, supply real IAM keys or a Bedrock API key
(`AWS_BEARER_TOKEN_BEDROCK`) and rerun with `--routes bedrock`.

Models through OpenRouter, chosen as the cheapest current reasoning-capable models from each lab:
`openai/gpt-5.4-mini`, `anthropic/claude-haiku-5.5` (OpenRouter served it from "Claude Platform on AWS"),
`google/gemini-3.5-flash-lite`. A fourth column, **openai-sdk (control)**, sends the same cases with the plain
`openai` client to OpenRouter. It separates provider behaviour from library behaviour.

## Cases and pass criteria (identical prompts for every library; grading is shared code, not per-library)

1. **Parallel tools**: `get_weather(city)` and `get_time(city)` for Paris and Tokyo. Passes when the response has at least 2 calls, all with valid JSON args and unique ids. **1b** sends the faked tool results back and passes when the final text names both cities.
2. **Streaming tools**: case 1 with streaming. Passes when the library yields tool-call delta events and its own accumulator gives at least 2 valid calls, the harness's own join of the deltas by index also parses as JSON, the indexes are distinct, and the ids are stable. Accumulators used: litellm `stream_chunk_builder`, any-llm `ChatCompletionAccumulator`, pydantic-ai `stream.get()`. **2b** is the round trip from the streamed message.
3. **Reasoning**: thinking at "low" effort through each library's unified knob (`reasoning_effort`, or pydantic-ai `thinking`). Passes when reasoning text appears in the library's typed field. **3b**: thinking at "high" plus one tool. Turn 1 must call the tool, then turn 2 replays the library's own message object plus the tool result. Passes when turn 2 returns text. `r+` or `r-` says whether the replayed assistant message carried `reasoning_details` (the field OpenRouter reads for signatures and encrypted reasoning) at top level.
4. **Structured output**: `Plan{project, tasks: list[Task{title, priority: enum, tags: list}]}`. Passes when the output validates with pydantic. The mode on the wire was taken from the captured request.
5. **Image**: a 160x160 PNG of a red square with "42", made with PIL and sent as base64. Passes when the answer contains 42.

Every call was written in the library's documented style. Each case ran once, with one retry allowed on 429/5xx/timeout.
No retries were needed in either pass.

## Matrix

Legend: P pass, **F** fail, frag = the streamed args arrived split over several fragments, resp-API = the library
called `/responses` instead of `/chat/completions`, "(run1: X)" = the earlier identical pass gave X.

Versions: litellm 1.111.1, any-llm-sdk 1.55.0, pydantic-ai-slim 2.77.0, openai 3.60.0, anthropic 2.14.0, boto3 1.44.14, httpx 0.29.0, pydantic 2.14.4; Python 3.13.14

| library | route | model | 1 tools | 1b rt | 2 stream | 2b rt | 3 reason | 3b think+tool | 4 schema | 5 image |
|---|---|---|---|---|---|---|---|---|---|---|
| any-llm | openrouter | gpt-5.4-mini | P | P | P | P | P | P r+ | P | P |
| any-llm | openrouter | claude-haiku-5.5 | P | P | P frag | P | P | P r+ | P | P |
| any-llm | openrouter | gemini-3.5-flash-lite | P | P | P | P | P | P r+ | P | P |
| any-llm | oai_compat | gpt-5.4-mini | P | P | P | P | P | P r+ | P | P |
| any-llm | oai_compat | claude-haiku-5.5 | P | P | P frag | P | P | P r+ | P | P |
| any-llm | oai_compat | gemini-3.5-flash-lite | P | P | P | P | **F** (run1: P) | P r+ | P | P |
| litellm | openrouter | gpt-5.4-mini | P | P | P | P | P | P r- | P | P |
| litellm | openrouter | claude-haiku-5.5 | P | P | P frag | P | P | P r- | P | P |
| litellm | openrouter | gemini-3.5-flash-lite | P | P | P | P | **F** (run1: P) | P r- | P | P |
| litellm | oai_compat | gpt-5.4-mini | P | P | P | P | P | P r- (resp-API) | P | P |
| litellm | oai_compat | claude-haiku-5.5 | P | P | P frag | P | P | P r- | P | P |
| litellm | oai_compat | gemini-3.5-flash-lite | P | P | P | P | P | P r- | P | P |
| openai-sdk | openrouter | gpt-5.4-mini | P | P | P | P | P | P r+ | P | P |
| openai-sdk | openrouter | claude-haiku-5.5 | P | P | P frag | P | P | P r+ | P | P |
| openai-sdk | openrouter | gemini-3.5-flash-lite | P | P | P | P | **F** | P r+ | P | P |
| pydantic-ai | openrouter | gpt-5.4-mini | P | P | P | P | P | P r+ | P | P |
| pydantic-ai | openrouter | claude-haiku-5.5 | P | P | P frag | P | P | P r+ | P | P |
| pydantic-ai | openrouter | gemini-3.5-flash-lite | P | P | P | P | P | P r+ | P | P |
| pydantic-ai | oai_compat | gpt-5.4-mini | P | P | P | P | **F** | P (no thinking sent) | P | P |
| pydantic-ai | oai_compat | claude-haiku-5.5 | P | P | P frag | P | **F** | P (no thinking sent) | P | P |
| pydantic-ai | oai_compat | gemini-3.5-flash-lite | P | P | P | P | **F** | P (no thinking sent) | P | P |

- `anthropic`: **SKIPPED** for any-llm, litellm, pydantic-ai - no ANTHROPIC_API_KEY in environment (no direct key available)
- `bedrock`: **BLOCKED** for any-llm, litellm, pydantic-ai - preflight Converse failed: ClientError: An error occurred (UnrecognizedClientException) when calling the Converse operation: The security token included in the request is invalid.
- `cloudflare`: **BLOCKED** for any-llm, litellm, pydantic-ai - preflight HTTP 401: {"result":null,"success":false,"errors":[{"code":10000,"message":"Authentication error"}],"messages":[]}
- `gemini`: **SKIPPED** for any-llm, litellm, pydantic-ai - no GEMINI_API_KEY in environment (no direct key available)
- `openai`: **SKIPPED** for any-llm, litellm, pydantic-ai - no OPENAI_API_KEY in environment (no direct key available)

Median latency (s) per library over PASS rows, OpenRouter + oai_compat routes:

- any-llm: 0.92s (n=18, single-call cases 1/4/5)
- litellm: 1.00s (n=18, single-call cases 1/4/5)
- openai-sdk: 1.05s (n=9, single-call cases 1/4/5)
- pydantic-ai: 0.94s (n=18, single-call cases 1/4/5)

## Failures and notable behaviour, with root causes

1. **pydantic-ai, `oai_compat` route, case 3: FAIL on all 3 models (both passes). Cause: library design; the failure is silent.**
   `OpenAIChatModel` with a generic `OpenAIProvider` builds its model profile from the model name. A name like
   `anthropic/claude-haiku-5.5` or `openai/gpt-5.4-mini` gets `supports_thinking=False`, so the unified
   `thinking="low"` setting is dropped. No reasoning field is sent, and no warning or error is raised. The probe
   (`data/E_probes.json`) shows that `openai_reasoning_effort="low"` on the same model sends `reasoning_effort` and
   returns a typed `ThinkingPart`. So it works, but only through the provider-specific setting or a hand-set
   `profile=`. Through its dedicated `OpenRouterModel`, pydantic-ai passed every case.
2. **Gemini 3.5 Flash Lite, case 3: intermittent FAIL (any-llm `oai_compat` and litellm `openrouter` in pass 2; the control in both passes). Cause: provider.**
   Six repeat calls at low effort with the plain `openai` client returned no reasoning text twice, although reasoning
   tokens were billed each time. At medium effort, 6 of 6 returned reasoning text (`E_probes.json`). These are not
   library bugs.
3. **litellm does not replay `reasoning_details` where OpenRouter reads them (3b `r-` on every litellm row). Cause: library.**
   On replay, litellm sends `reasoning_content` plus a non-standard `provider_specific_fields: {reasoning_details: [...signature...]}`
   object in the assistant message. The signature is nested in a key OpenRouter does not read. The OpenRouter
   transformation (`litellm/llms/openrouter/chat/transformation.py`) maps `reasoning` to `reasoning_content` on
   responses, but has no inverse mapping for requests. On responses, the signature is reachable only through the untyped
   `provider_specific_fields`; `thinking_blocks` was empty for Claude through OpenRouter. Turn 2 still succeeded every time, because OpenRouter does not
   require the replay. The cost is invisible here, but it would matter where replay is enforced or useful: OpenAI
   encrypted reasoning continuity (the control saw `reasoning.encrypted` items for GPT), or Anthropic interleaved
   thinking. That last case was not testable here.
4. **any-llm gets `r+` by accident.** Its typed fields do not model OpenRouter's `reasoning_details`:
   `message.extra_content` was empty and no signature was reachable through a typed field. The data survived as an
   untyped pydantic extra field and was serialized back. It works today, but no type or test guarantees it.
   pydantic-ai exposes `ThinkingPart.signature` (typed) and replays `reasoning_details` correctly. It was the only
   library that showed a typed signature for all three model families.
5. **litellm quietly switches to the Responses API (`oai_compat`, gpt-5.4-mini, 3b).** With function tools plus an
   explicit `reasoning_effort` on a GPT-5.4+ model name, litellm calls `<api_base>/responses`, even on a custom
   OpenAI-compatible base (`litellm/responses/bridge_check.py`). It worked because OpenRouter serves `/responses`.
   An OpenAI-compatible server without that endpoint would fail. No reasoning text came back on that path.
6. **Streaming:** every library produced correct ids and indexes for 4 parallel calls. Only Claude split arguments
   into several fragments; GPT and Gemini sent each call's arguments whole. The control shows the same thing, so this
   is provider behaviour.
7. **Structured output:** every library sent `response_format: json_schema` with `strict: true`, on every route.
   None used tool-forcing. In pydantic-ai's direct API the caller picks the mode. I used `output_mode="native"`; the
   model profile's default is `"tool"`.
8. **Wire differences** (none of them changed an outcome). For the same `reasoning_effort="low"`, litellm sends
   top-level `reasoning_effort` plus `usage: {include: true}` to OpenRouter. any-llm sends `reasoning: {effort}`
   and renames `max_tokens` to `max_completion_tokens`. pydantic-ai sends `reasoning: {effort, enabled: true}`.
   Latency is dominated by the provider; medians for single-call cases were 0.9 to 1.05 s for all four clients.

## Harness notes and limits

- One canonical pass plus one earlier identical pass. With n=1 per cell, the only flakiness signal is run-to-run.
- The httpx recorder patches `httpx` and `httpx2`; the `openai>=3` SDK uses the `httpx2` fork. It stores host,
  path, status and the JSON body, never headers. Long strings such as base64 and signatures are truncated. botocore
  and aiohttp traffic would not be captured.
- `LITELLM_LOCAL_MODEL_COST_MAP=True` is set to skip litellm's import-time fetch of its cost map. litellm was not
  tested without it.
- Rerun: `uv venv --python 3.13 .venvs/harness && uv pip install --python .venvs/harness/bin/python litellm "any-llm-sdk[openai,openrouter,bedrock,anthropic]" "pydantic-ai-slim[openai,openrouter,bedrock,anthropic,google]" boto3 pillow`,
  then for each library `.venvs/harness/bin/python scripts/E_harness.py run --lib <litellm|any-llm|pydantic-ai|openai-sdk> --out data/E_parts/<lib>.json`,
  then `scripts/E_harness.py merge` and `scripts/E_report.py`.

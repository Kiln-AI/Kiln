# X_E. The E harness, extended to LangChain, LlamaIndex, Strands, Instructor, Vercel `ai` and aisuite

Run on 2026-12-07 through OpenRouter only, with the same three models as E (`openai/gpt-5.4-mini`,
`anthropic/claude-haiku-5.5`, `google/gemini-3.5-flash-lite`), the same prompts, tools, schema, image and
token caps, and the same grading code. Read `E_harness.md` first: its caveat still holds. Every call here went
over an OpenAI-shaped wire (chat completions, or Responses for `ai`) to OpenRouter. OpenRouter did any
translation to Anthropic or Gemini, so this tests each library's OpenAI-compatible path, not native adapters.

Files:
- `scripts/X_E_adapters.py`: one adapter per library, plus the openai SDK control with usage capture.
- `scripts/X_E_harness.py`: the runner. It imports E_harness's case runners for 1-5 (`E_harness.GROUPS`)
  unchanged, adds cases 6/7, and has `probes`, `merge` and `report` subcommands. No E_* file was changed.
- `data/X_E_results.json`: 456 rows (request bodies on the wire, no headers; OpenRouter account ids redacted).
- `data/X_E_parts/*.json`: per-library parts. `data/X_E_probes.json`: follow-up probes.
- `data/X_E_aisuite_without_mcp_extra.json`: the aisuite run without the `mcp` extra, which shows the NameError bug below.

The OpenRouter key's daily usage was $0.26 after these runs, and that figure includes the earlier E run.
This extension cost roughly $0.10.

## Routes and versions

| library | route `openrouter` (dedicated integration) | route `oai_compat` (generic OpenAI-compatible) |
|---|---|---|
| LangChain | `init_chat_model("openrouter:<id>")`, which resolves to `langchain_openrouter.ChatOpenRouter` (built on the `openrouter` SDK, not `openai`) | `langchain_openai.ChatOpenAI(base_url=OpenRouter)` |
| LlamaIndex | `llama_index.llms.openrouter.OpenRouter` (a thin `OpenAILike` subclass) | `OpenAILike(api_base=..., is_chat_model=True, is_function_calling_model=True)` |
| Strands | **n.a.**: no OpenRouter model class. `LiteLLMModel` exists, but it would test litellm | `strands.models.openai.OpenAIModel(client_args={"base_url": ...})`, driven through `model.stream()` and Strands' own `process_stream` accumulator |
| Instructor | `instructor.from_provider("openrouter/<id>")` | `instructor.from_openai(OpenAI(base_url=...))` |
| Vercel `ai` | **n.a.**: `ai.get_model("openrouter:...")` raises `UnsupportedProviderError`. models.dev maps OpenRouter to `@openrouter/ai-sdk-provider`, which the Python SDK does not register | `ai.get_provider("openai", base_url=...)`. The `openai` provider defaults to the **Responses API**, so the run used `OpenAIParams(store=False)` (see below). Route `oai_compat_chat` adds `protocol=OpenAIChatCompletionsProtocol()` |
| aisuite | `Client()` with model `"openrouter:<id>"` | `Client(provider_configs={"openai": {"base_url": ...}})` with model `"openai:<id>"` |
| openai SDK (control) | plain `openai.OpenAI(base_url=OpenRouter)`, same-day baseline | - |

Versions: langchain 1.5.2 / langchain-core 1.8.5 / langchain-openai 1.8.5 / langchain-openrouter 0.3.0 (openrouter SDK 1.3.213);
llama-index-core 0.14.26 / llms-openrouter 0.7.0 / llms-openai-like 0.9.0 / llms-openai 0.9.0; strands-agents 1.68.0;
instructor 1.18.0; ai 0.10.1; aisuite 0.2.0; openai 3.60.0 (aisuite venv: openai 1.109.1); Python 3.13.14.
The environment's uv `exclude-newer` cutoff (2026-11-30) held back strands-agents 1.69.0 and ai 0.10.3, so those
versions were not tested. aisuite pins `openai<2`, so it has its own venv, `.venvs/harness_x_aisuite`. Every
other library shares `.venvs/harness_x` with openai 3.60.0, the same version the E venv uses.

## Cases

Cases 1-5 use E's criteria and code (see E_harness.md). The new cases:

- **6 usage**: the library's typed usage from the case-3 call (Instructor: the case-4 call) against the `usage`
  object in OpenRouter's HTTP response body. Passes when input and output tokens match exactly. `-rt`: the wire
  reported reasoning tokens and the library did not surface them. `-cost`: OpenRouter's `usage.cost` is not on the
  library's usage object. `ai` only streams, so for `ai` the ground truth is its own unmodified `Usage.raw` copy
  of the provider payload.
- **6b stream usage**: after the case-2 stream, the library exposes usage with input and output tokens above 0.
- **7a bad model / 7b bad key**: `openai/no-such-model-x9` (OpenRouter answers 400) and a well-formed invalid
  key (401). Passes when an exception is raised and the HTTP status is a typed attribute of that exception.
  `chain`: the status is reachable only through `__cause__`/`__context__`. Runs once per library and route (on
  gpt-5.4-mini); `-` in those columns means not run. Every library raised, made exactly 1 HTTP request (no
  retry on 4xx), and failed in under 0.6 s.
- **n.a.**: the library has no API for the case. **U**: the library itself declares the case unsupported.

## Matrix

Legend: P pass, **F** fail, frag = Claude streamed args in several fragments (provider behaviour, as in E),
r+/r- = the turn-2 request did/did not replay the reasoning payload OpenRouter reads (`reasoning_details` on chat
completions; a `reasoning` input item with `encrypted_content`/`signature` on Responses), (no thinking sent) =
the reasoning knob never reached the wire, 4-schema mode on wire: js = `response_format` json_schema, tool =
forced tool call, prompt = schema in the prompt only, (resp-API) = called `/responses`.

| library | route | model | 1 tools | 1b rt | 2 stream | 2b rt | 3 reason | 3b think+tool | 4 schema | 5 image | 6 usage | 6b stream usage | 7a bad model | 7b bad key |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| langchain | openrouter | gpt-5.4-mini | P | P | P | P | P | P r+ | P tool | P | P | P | P | P |
| langchain | openrouter | claude-haiku-5.5 | P | P | P frag | P | P | P r+ | P tool | P | P | P | - | - |
| langchain | openrouter | gemini-3.5-flash-lite | P | P | P | P | P | P r+ | P tool | P | P | P | - | - |
| langchain | oai_compat | gpt-5.4-mini | P | P | P | P | **F** | P r- | P js | P | P -cost | P | P | P |
| langchain | oai_compat | claude-haiku-5.5 | P | P | P frag | P | **F** | P r- | P js | P | P -cost | P | - | - |
| langchain | oai_compat | gemini-3.5-flash-lite | P | P | P | P | **F** | P r- | P js | P | P -cost | P | - | - |
| llamaindex | openrouter | gpt-5.4-mini | P | P | P | P | **F** (knob dropped) | P (no thinking sent) | P prompt | P | P -cost | P | P | P |
| llamaindex | openrouter | claude-haiku-5.5 | P | P | P frag | P | **F** (knob dropped) | P (no thinking sent) | P prompt | P | P -rt -cost | P | - | - |
| llamaindex | openrouter | gemini-3.5-flash-lite | P | P | P | P | **F** (knob dropped) | P (no thinking sent) | P prompt | P | P -cost | P | - | - |
| llamaindex | oai_compat | gpt-5.4-mini | P | P | P | P | **F** (knob dropped) | P (no thinking sent) | P tool | P | P -cost | P | P | P |
| llamaindex | oai_compat | claude-haiku-5.5 | P | P | P frag | P | **F** (knob dropped) | P (no thinking sent) | P tool | P | P -rt -cost | P | - | - |
| llamaindex | oai_compat | gemini-3.5-flash-lite | P | P | P | P | **F** (knob dropped) | P (no thinking sent) | P tool | P | P -cost | P | - | - |
| strands | oai_compat | gpt-5.4-mini | P | P | P | P | P | P r- | P js | P | P -rt -cost | P | P | P |
| strands | oai_compat | claude-haiku-5.5 | P | P | P frag | P | P | P r- | P js | P | P -rt -cost | P | - | - |
| strands | oai_compat | gemini-3.5-flash-lite | P | P | P | P | **F** | P r- | P js | P | P -rt -cost | P | - | - |
| instructor | openrouter | gpt-5.4-mini | n.a. | n.a. | n.a. | n.a. | n.a. | n.a. | P tool | P | P | n.a. | P chain | P chain |
| instructor | openrouter | claude-haiku-5.5 | n.a. | n.a. | n.a. | n.a. | n.a. | n.a. | P tool | P | P | n.a. | - | - |
| instructor | openrouter | gemini-3.5-flash-lite | n.a. | n.a. | n.a. | n.a. | n.a. | n.a. | P tool | P | P | n.a. | - | - |
| instructor | oai_compat | gpt-5.4-mini | n.a. | n.a. | n.a. | n.a. | n.a. | n.a. | P tool | P | P | n.a. | P chain | P chain |
| instructor | oai_compat | claude-haiku-5.5 | n.a. | n.a. | n.a. | n.a. | n.a. | n.a. | P tool | P | P | n.a. | - | - |
| instructor | oai_compat | gemini-3.5-flash-lite | n.a. | n.a. | n.a. | n.a. | n.a. | n.a. | P tool | P | P | n.a. | - | - |
| ai | oai_compat | gpt-5.4-mini | P (resp-API) | P (resp-API) | P (resp-API) | P (resp-API) | **F** (resp-API) | P r+ (resp-API) | P js (resp-API) | P (resp-API) | P -cost | P | P (resp-API) | P (resp-API) |
| ai | oai_compat | claude-haiku-5.5 | P (resp-API) | P (resp-API) | P frag (resp-API) | P (resp-API) | P (resp-API) | P r+ (resp-API) | P js (resp-API) | P (resp-API) | P -cost | P | - | - |
| ai | oai_compat | gemini-3.5-flash-lite | P (resp-API) | P (resp-API) | P (resp-API) | P (resp-API) | P (resp-API) | P r+ (resp-API) | P js (resp-API) | P (resp-API) | P -cost | P | - | - |
| ai | oai_compat_chat | gpt-5.4-mini | P | P | P | P | P | P r- | P js | P | P -cost | P | P | P |
| ai | oai_compat_chat | claude-haiku-5.5 | P | P | P frag | P | P | P r- | P js | P | P -cost | P | - | - |
| ai | oai_compat_chat | gemini-3.5-flash-lite | P | P | P | P | P | P r- | P js | P | P -cost | P | - | - |
| aisuite | openrouter | gpt-5.4-mini | P | P | U | U | **F** | P r+ | P js | P | P | U | P chain | P chain |
| aisuite | openrouter | claude-haiku-5.5 | P | P | U | U | **F** | P r+ | P js | P | P | U | - | - |
| aisuite | openrouter | gemini-3.5-flash-lite | P | P | U | U | **F** | P r+ | P js | P | P | U | - | - |
| aisuite | oai_compat | gpt-5.4-mini | P | P | P | P | **F** | P r+ | P js | P | P | P | P chain | P chain |
| aisuite | oai_compat | claude-haiku-5.5 | P | P | P frag | P | **F** | P r+ | P js | P | P | P | - | - |
| aisuite | oai_compat | gemini-3.5-flash-lite | P | P | P | P | **F** | P r+ | P js | P | P | P | - | - |
| openai-sdk | openrouter | gpt-5.4-mini | P | P | P | P | P | P r+ | P js | P | P | P | P | P |
| openai-sdk | openrouter | claude-haiku-5.5 | P | P | P frag | P | P | P r+ | P js | P | P | P | - | - |
| openai-sdk | openrouter | gemini-3.5-flash-lite | P | P | P | P | P | P r+ | P js | P | P | P | - | - |

One-line reasons for the cells that are not a plain P:

- **langchain oai_compat 3 F**: `ChatOpenAI` sends `reasoning_effort`, and OpenRouter returns `reasoning`, but
  langchain-openai drops it. Its own docstring says non-standard fields such as `reasoning_content` and
  `reasoning_details` "are not extracted". Since nothing comes back, nothing is replayed either (3b r-).
  `ChatOpenRouter` keeps both: `content_blocks[type=reasoning]`, `additional_kwargs["reasoning_details"]`, a
  Claude signature, and a correct replay (r+). **Use ChatOpenRouter (or `init_chat_model("openrouter:...")`) if
  reasoning matters.**
- **llamaindex 3 F (knob dropped)**: `reasoning_effort="low"` is a constructor field, but
  `OpenAI._get_model_kwargs` sends it only when the model name is in its hard-coded `O1_MODELS` table. The probe
  found it sent for `gpt-5-mini` and dropped for `openai/gpt-5.4-mini`, with no warning, on both routes. The
  workaround works: `additional_kwargs={"extra_body": {"reasoning": {"effort": "low"}}}` sent it and returned a
  ThinkingBlock (probe). Even when reasoning does come back, `ThinkingBlock`s are not replayed on chat
  completions, so `reasoning_details` would still be lost.
- **strands gemini 3 F**: Gemini 3.5 Flash Lite at low effort sometimes returns no reasoning text. E's probes
  (`E_probes.json`) attribute this to the provider, not the library.
- **instructor n.a. (1-3b, 6b)**: Instructor only does structured extraction. `Mode.PARALLEL_TOOLS` with
  `Iterable[GetWeather | GetTime]` did return the 4 lookups for each model, but as objects with no call ids, and
  there is no API to send tool results back. It streams partial objects, not tool-call deltas. It has no
  reasoning knob or field: only the raw openai completion from `create_with_completion` carries reasoning, untyped.
- **ai oai_compat 3 F on gpt**: on the Responses API, OpenAI returns only encrypted reasoning unless a summary
  is requested. With `OutputParams(reasoning_summary="auto")`, the probe got 368 chars of reasoning.
- **aisuite 2/2b/6b U on openrouter**: `OpenrouterProvider` has no streaming implementation and raises
  `LLMError("... does not support streaming chat completions.")`. Its `openai` provider streams fine.
- **aisuite 3 F**: aisuite fills `message.reasoning_content` only by stripping `<think>` tags out of content.
  OpenRouter's `reasoning` field (0-417 chars here) stays in the untyped `model_extra`.
- **7 chain** (Instructor, aisuite): the status is not on the raised exception. Instructor raises
  `InstructorRetryException` even for a 400 or 401 that it never retried, with the `openai` error as its cause.
  aisuite raises a bare `LLMError(f"An error occurred: {e}")` and keeps the status only in the implicit
  `__context__` and the message string.

## Notable behaviours

1. **Reasoning is where the libraries differ most**, as it was in E. Only these routes return reasoning text in a typed
   field *and* replay OpenRouter's `reasoning_details`: LangChain via ChatOpenRouter, and the `ai` Responses route
   (it replays `reasoning` input items with `encrypted_content`/`signature`). aisuite also replays (r+), but only
   because it forwards the raw openai message object; the text is not in a typed field. `ai` on chat completions
   and Strands get the text but do not replay the signature: `ai` sends back only `reasoning` text, and Strands
   drops `reasoningContent` from multi-turn Chat Completions requests by design (it logs that it skips them).
   ChatOpenAI and LlamaIndex lose it outright.
2. **Silent parameter drops.** LlamaIndex's `reasoning_effort` (model-name gate, above). LlamaIndex's
   `chat_with_tools` also defaults to `allow_parallel_tool_calls=False`: it sends `parallel_tool_calls: false` and
   then calls `force_single_tool_call`, which truncates a multi-call reply to its first call. The harness passed
   `True`. With the default, case 1 would return 1 call out of 4.
3. **`ai` + Responses + a stateless server fails silently.** With the documented
   `get_provider("openai", base_url=...)` and `store` left unset, `ai` replays earlier turns as `item_reference`
   ids (`fc_tmp_...`). OpenRouter cannot resolve them, and the response comes back `status: "failed"`. `ai` raises
   nothing: `generate()` returns an empty message, and the failure shows only in
   `provider_metadata.openai.status`, or as `finish_reason="error"` on `StreamEnd` (probe
   `ai_responses_default_store_roundtrip`; the smoke run failed 1b, 2b and 3b this way). Setting
   `OpenAIParams(store=False)` fixes it, and the matrix uses that setting. Any OpenAI-compatible server without
   stored responses needs it.
4. **Structured output, mode on the wire.** ChatOpenRouter, Instructor (default `Mode.TOOLS`) and LlamaIndex
   `OpenAILike` with `is_function_calling_model=True` use **forced tool calls**. ChatOpenAI, Strands (`parse()`),
   `ai` and aisuite use `response_format` json_schema with strict mode. LlamaIndex's `OpenRouter` class leaves
   `is_function_calling_model=False`, so `structured_predict` falls back to **putting the schema in the prompt**
   and parsing the text. It also sends a stray `tool_choice: "required"` with no `tools`, which OpenRouter
   tolerated. On the tool path, LlamaIndex gives the tool the description `"Plan(*args: Any, **kwargs: Any) ->
   ~Model\nModel function."` and `strict: false`. Instructor's other modes worked on all 3 models (probe):
   `JSON_SCHEMA` and `OPENROUTER_STRUCTURED_OUTPUTS` send strict json_schema, `TOOLS_STRICT` sends a forced tool.
   aisuite has no structured-output API: `response_format` passes through untouched, and the harness had to build
   a strict schema by hand. A plain `model_json_schema()` was rejected with a 400 ("additionalProperties is
   required to be supplied and to be false"), so the strict-schema boilerplate falls on the caller.
5. **Usage.** Every library's input and output tokens matched the wire exactly. Reasoning tokens were dropped by
   Strands (its `Usage` has no reasoning field) and by LlamaIndex (`additional_kwargs` carries only
   prompt/completion/total). Where Claude actually reasoned, that is visible as `-rt`; on the GPT and Gemini rows
   the reasoning knob was dropped and the wire reported 0. OpenRouter's `cost` is surfaced by ChatOpenRouter
   (`response_metadata["cost"]`). aisuite, Instructor and the control expose it only through the raw openai
   object's untyped `model_extra`. ChatOpenAI, LlamaIndex, Strands and `ai` drop it, though `ai` keeps it in
   `Usage.raw`. Stream usage arrived for every library that streams. Strands reports `cacheRead`/`cacheWrite` keys.
6. **Exceptions.** LangChain's two routes raise unrelated hierarchies: ChatOpenRouter raises the `openrouter` SDK's
   `BadRequestResponseError`/`UnauthorizedResponseError`, and ChatOpenAI raises langchain-openai's
   `OpenAIInvalidRequestError`/`OpenAIAuthenticationError` (subclasses chained to `openai.*`). Code that switches
   route must catch both. `ai` maps errors into its own typed hierarchy (`ProviderBadRequestError`,
   `ProviderAuthenticationError`, plus `is_retryable` and `http_context`). LlamaIndex and Strands let raw `openai`
   errors through. Strands remaps only throttling and context overflow, to `ModelThrottledException` and
   `ContextWindowOverflowException`.
7. **Streaming shape.** Every streaming library rebuilt 4 calls with stable ids. Strands buffers tool-call deltas
   until `finish_reason` and then emits them in a burst, so a UI gets no incremental tool arguments. Its events
   have no index; the harness used the block order. aisuite passes raw OpenAI chunks through and has no
   accumulator. `ai` and Strands carry no index on tool deltas (keyed by call id or by block).
8. **aisuite 0.2.0 bug.** Passing tool *dicts* without the optional `mcp` extra raises
   `NameError: name 'is_mcp_config' is not defined` (`client.py` imports it inside `try/except ImportError` and
   then calls it unconditionally). Cases 1, 1b and 3b failed that way (`data/X_E_aisuite_without_mcp_extra.json`).
   The matrix was run after `pip install "aisuite[openai,mcp]"`, which only added packages.
9. **Strands Agent loop** (probe): `Agent(model=OpenAIModel(...), tools=[...])` ran the 4-call round trip on all 3
   models and mentioned both cities in the answer.
10. **Small gotchas.** ChatOpenRouter's `timeout` is in **milliseconds**. It sends attribution headers
    (`HTTP-Referer: docs.langchain.com`, `X-Title: LangChain`) unless they are overridden. LlamaIndex sends
    `temperature: 0.1` by default. LlamaIndex's `OpenRouter` defaults to `max_retries=5`, but 4xx errors were not retried.

## Harness notes and limits

- One pass, n=1 per cell, with E's retry rule (one retry on 429/5xx/timeout). No retries were needed. Smoke runs
  (not kept, apart from the aisuite file) agreed with the final pass, except where an adapter bug was fixed. Two
  adapter bugs were fixed before the final pass. The LlamaIndex tool functions needed their string annotations
  resolved, because of `from __future__ import annotations`. The aisuite strict schema was the other. The `ai`
  `store=False` change is a configuration choice and is documented above.
- The response-body recorder in `X_E_harness.py` keeps only `usage`/`error` from non-streamed OpenRouter
  responses, never headers. SSE bodies are not read, so case 6b checks only that the values are above 0.
- The adapters drive each library at its model layer (Strands `model.stream`, `ai.generate/stream`, LlamaIndex
  `chat_with_tools`, LangChain `invoke/stream`). Agent loops were tested only in the Strands probe.
- Rerun: `uv venv --python 3.13 .venvs/harness_x && uv pip install --python .venvs/harness_x/bin/python langchain-openrouter langchain-openai langchain llama-index-llms-openrouter llama-index-llms-openai-like "strands-agents[openai]" instructor "ai[openai]" pillow openai httpx`;
  `uv venv --python 3.13 .venvs/harness_x_aisuite && uv pip install --python .venvs/harness_x_aisuite/bin/python "aisuite[openai,mcp]" pillow httpx`;
  then `scripts/X_E_harness.py run --lib <langchain|llamaindex|strands|instructor|ai|openai-sdk> --out data/X_E_parts/<lib>.json`
  (aisuite with the aisuite venv's python), then `probes`, `merge` and `report`.

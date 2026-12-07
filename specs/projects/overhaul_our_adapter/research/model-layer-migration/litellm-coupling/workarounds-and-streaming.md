# Manual workarounds, and how streaming depends on LiteLLM

Repo at `db575fa0f`. `core/` = `libs/core/kiln_ai/`. Class: keep / port / remove as in the other files. Cap = capability-list number.

## (d) Things Kiln does itself

### `<think>` tag parsing (cap 16)

- `R1ThinkingParser` (`core/adapters/parsers/r1_parser.py:7-93`) splits `<think>…</think>` out of the output into `intermediate_outputs["reasoning"]`. It first checks whether reasoning already arrived parsed: "Upstream providers (litellm, openrouter, fireworks) parse reasoning for some models and not others, and this changes without notice. Use their parsed reasoning when present; otherwise parse the tags ourselves" (`:28-42`). A missing opening tag is allowed ("QwQ does this", `:59-62`); `optional_r1_thinking` allows no tags at all (commit `bbe7903ca`, "New R1 parser for Qwen /no_think, allow empty think tags").
- Selected per provider entry by `parser=` (28 live entries, mostly Ollama, Docker Model Runner, Featherless and OpenRouter open-weight models) and for fine-tunes trained with R1-style data (`provider_tools.py:317-343`).
- Applied adapter-neutrally in `BaseAdapter` after `_run` (`base_adapter.py:300-303`) and after streaming (`:537-539`).
- Verdict: **keep**. It is not a LiteLLM workaround. Local OpenAI-compatible hosts (Ollama, Docker Model Runner, llama.cpp) and some hosted open-weight models return raw `<think>` text in `content`; the parser is the only thing that handles them. It is cheap and already prefers API-level reasoning. Whether any hosted entry still needs it is a per-entry live-test question (provider-behavior / test-coverage subtopics). Note for streaming: `<think>` text streams to the UI as ordinary text deltas, because the parser runs only on the final output.
- Related Kiln-side prompting, all **keep**: the `/no_think` input formatter for Qwen3 (`core/adapters/parsers/request_formatters.py:17-27`, 12 entries); the chat strategies in `core/adapters/chat/chat_formatter.py:380-411` (`two_message_cot` makes a *second* model call asking for the final answer for non-reasoning models; `single_turn_r1_thinking` for `reasoning_capable` models).

### Reasoning extraction and the "reasoning required" check (cap 4)

- `_extract_reasoning_to_intermediate_outputs` (`litellm_adapter.py:646-659`) reads `final_choice.message.reasoning_content` (LiteLLM's normalized field), strips it, and stores it as `intermediate_outputs["reasoning"]`. Only the *final* model call's reasoning is kept there; reasoning from earlier tool rounds survives only in the trace (`reasoning_content` per assistant message, `:1313-1314`).
- `BaseAdapter` raises "Reasoning is required for this model, but no reasoning was returned." when `provider.reasoning_capable` and no reasoning came back, unless there were tool calls or `reasoning_optional_for_structured_output` applies (`base_adapter.py:341-357`, duplicated at `:570-584`).
- Kiln has no notion of "summary vs raw" reasoning: OpenAI summaries (H17), Anthropic summarized thinking (H6) and raw DeepSeek/Qwen reasoning all land in the same `reasoning_content` string, with nothing recording which kind it is.
- Verdict: extraction **port** (each adapter must fill `reasoning`); the check **keep**; a summary/raw marker is a gap to decide on.

### Streaming used only to get the result shape (cap 9, 4, 5)

- Non-streaming runs that carry `reasoning_summary` (OpenAI direct, user opted in) are executed as streams and drained: `acompletion_checking_response` (`litellm_adapter.py:661-683`), "LiteLLM keeps only the last reasoning item of a non-streamed Responses reply; the streamed reply carries all of them." Commit `738fd3a47` (2026-11-04): "Usage and cost match the non-streamed path, and a wire test checks this."
- This is the "odd place where we stream even when not needed" from the project overview. It is a LiteLLM bug workaround: **remove** with LiteLLM.
- `StreamingCompletion` then patches LiteLLM's output twice (`core/adapters/litellm_utils/litellm_streaming.py`): moves summary part N from choice N to choice 0 with a blank-line separator (`:107-140`), and re-attaches `reasoning_items` that `stream_chunk_builder` drops, rebuilding `reasoning_content` from every summary part (`:143-160`). Known limit, stated in the docstring: a one-part item followed by another item gets no separator on the live stream (`:122-125`). **remove**, but the behaviour (all summary parts kept, joined by blank lines; items replayed to the next tool round) is a **port** requirement.

### OpenAI Responses API handling (cap 3, 4, 5, 9, 11)

Kiln never calls `/v1/responses` itself. LiteLLM decides per call; the model list records that it does so "only when tools are attached or a reasoning summary is requested" (`ml_model_list.py:645-649`). Kiln's Responses-specific code:

| Item | Where | Class |
|---|---|---|
| `store: false` for OpenAI | `litellm_adapter.py:903-905` | port |
| `strict: false` on user tools | `litellm_adapter.py:162-170,1132` | port |
| reasoning summaries (`reasoning_summary`) + user setting + error text for unverified orgs | `litellm_adapter.py:907-912`; `core/adapters/provider_tools.py:680-688`; `app/desktop/studio_server/provider_api.py:959,1330-1357`; `core/adapters/errors.py:34-43,190-193` | port |
| drain-a-stream for summaries | `litellm_adapter.py:664-670` | remove |
| summary-index and reasoning-item patches | `litellm_streaming.py:95-160` | remove |
| `max` effort hidden on OpenAI direct | `ml_model_list.py:645-663` | remove once all calls use Responses |

The research branch for this project (`64cadbf87`, "Add research on OpenAI Responses API docs and prior art") is upstream context, not read here.

### Retries (cap 14)

- No retries are configured in LiteLLM (`num_retries`, `timeout`, Router: none set; grep confirms). Whatever the underlying SDK does by default applies (not verified here).
- Kiln retries at the job level: `AsyncJobRunner` (`core/utils/async_job_runner.py:42,75-89,186-192`, full-jitter backoff) re-runs a job that raises `RetryableError`. Pipelines convert errors with `is_retryable_error` (`core/adapters/retry_classification.py:39-85`): LiteLLM's rate-limit/connection/timeout/5xx/`JSONSchemaValidationError` classes, plus Kiln's own `StructuredOutputParseError`, schema-mismatch and empty-response errors. Users: eval runner (`core/adapters/eval/eval_runner.py:994-1032`), synthetic-user runner (`core/synthetic_user/runner.py:677-678`), grounding batch (`core/eval_grounding/batch.py:151-153`), desktop jobs (`app/desktop/studio_server/jobs/workers/eval.py:547,578`), data gen (`data_gen_api.py:502,555`), eval builder (`eval_builder_api.py:1263`).
- `is_batch_fatal_error` (`retry_classification.py:107-127`) aborts a batch on auth/permission/not-found/budget errors.
- `is_run_ending_tool_error` (`:95-104`) decides which tool exceptions fail the run instead of going back to the model; it reuses `is_retryable_error`, so a sub-agent's LiteLLM error inside a tool is classified by LiteLLM type too.
- Verdict: the retry loop **keep**; the classification **port** (needs adapter-neutral exception types).

### Tool-call normalization (cap 11)

All **keep**: they act on the OpenAI-shaped message and would apply to any adapter, though they are written against LiteLLM types today.
- Null/empty arguments become `"{}"`; nameless or custom tool calls raise (`core/adapters/litellm_utils/tool_calls.py:173-216`, commit `f837d2d68`).
- Unparseable arguments in history are sent as `"{}"` (`litellm_adapter.py:191-243`, H26).
- Arguments are validated against the tool schema and the `run()` signature; errors go back to the model as tool error messages (`:120-188,1206-1292`).
- `task_response` tool for structured output; mixing it with other calls is an error (`:1153-1165`).
- Parallel tool calls run concurrently with `asyncio.gather` and keep usage on cancellation (`:1167-1202`).
- Caps: `MAX_CALLS_PER_TURN = 10`, `MAX_TOOL_CALLS_PER_TURN = 100` (`litellm_adapter.py:84-85`, duplicated in `adapter_stream.py:30-31`; `core/eval_grounding/agent.py:26` imports the constant from `litellm_adapter`).

### Other workarounds

| Item | Where | Reason | Class | Cap |
|---|---|---|---|---|
| Deep-copy messages before each call | `litellm_adapter.py:348-349`, `adapter_stream.py:218-223` | "acompletion mutates objects and breaks types" (commit `f0a4e6b0d`) | remove (verify for the new client) | — |
| Strip Kiln-only fields before sending | `core/utils/open_ai_types.py:164-193` (`latency_ms`, `is_error`, `error_message`, `kiln_task_tool_data`, `usage`) | "Providers reject unknown keys" | keep | 8 |
| Empty-response and refusal detection | `adapter_stream.py:35-84` | Clear error instead of a generic one; empty responses retryable, refusals not (`retry_classification.py:76-83`) | keep (port the finish-reason mapping) | 14 |
| Logprobs-required check | `litellm_adapter.py:626-644` | Fail when `top_logprobs` asked but none returned | keep | 12 |
| Usage and cost extraction | `litellm_adapter.py:1063-1100` | Two cost sources; only `cached_tokens` from `prompt_tokens_details`. No reasoning-token or cache-write field exists in `MessageUsage` (`core/utils/usage.py:56-120`). | port; reasoning/cache-write tokens are a gap | 13 |
| Per-call latency and usage kept beside LiteLLM messages | `litellm_adapter.py:253-275,336-370`; `adapter_stream.py:120-125` | "Kept separate because we don't own the LiteLLM message objects" | port (simpler if the adapter owns its message type) | 13 |
| Context-overflow detection by message text | `core/eval_grounding/agent.py:494-530` | H61 | port | 14 |
| `temperature`/`top_p` exclusivity | `litellm_adapter.py:1011-1024` | H22 | keep | 6 |
| Numeric-bound stripping, closed object schemas | `litellm_adapter.py:733-785` | H29, H30 | keep | 10 |

## (e) How `AdapterStream` and `stream_events` depend on LiteLLM

### `AdapterStream` (`core/adapters/model_adapters/adapter_stream.py`)

`AdapterStream` is not a neutral orchestrator. It is a second copy of the LiteLLM adapter's turn loop, written against the LiteLLM adapter:

- Constructor takes `adapter: LiteLlmAdapter` (`:27-28,105-112`); only `LiteLlmAdapter._create_run_stream` builds one (`litellm_adapter.py:604-624`). `BaseAdapter._create_run_stream` raises `NotImplementedError` (`base_adapter.py:652-658`), so JevAdapter and MCPAdapter cannot stream.
- Calls LiteLLM-adapter internals: `build_completion_kwargs` (`:218-223`), `usage_from_response` (`:232`), `process_tool_calls` (`:354`), `_extract_and_validate_logprobs` (`:185`), `_extract_reasoning_to_intermediate_outputs` (`:188`), `all_messages_to_trace` (`:195`).
- Runs `StreamingCompletion(**completion_kwargs)` (`:225`) and re-yields each LiteLLM `ModelResponseStream` chunk unchanged (`:227-228`).
- Validates the built response as `ModelResponse`/`Choices` (`:231,383-395`), appends the LiteLLM `Message` to its list (`:245`), and carries `Choices` in `_ModelTurnComplete.model_choice` (`:373-380`).
- Reads tool calls as `ChatCompletionMessageToolCall` (`.id`, `.function.name`, `.function.arguments`) to build `ToolCallEvent`s (`:252-272,324-370,418-424`).
- Duplicates `MAX_CALLS_PER_TURN`/`MAX_TOOL_CALLS_PER_TURN` and the return-on-tool-call, `task_response` and usage-from-tool-messages logic of `_run_model_turn` (`litellm_adapter.py:316-456`). Differences: on interrupt, the streaming path yields `INPUT_AVAILABLE` events; the streaming path doesn't record usage before cancellation (`_RunRecords`) the way `_run` does.
- Adapter-neutral parts: the turn loop over `ChatFormatter`, `ToolCallEvent`, `AdapterStreamResult`, `raise_for_empty_model_response`, `_tool_output_event`.

### `stream_events.py` (`core/adapters/model_adapters/stream_events.py`)

- `AdapterStreamEvent = ModelResponseStream | ToolCallEvent` (`:8,193`): the stream's event type is the LiteLLM chunk.
- `AiSdkStreamConverter.convert_chunk(chunk: ModelResponseStream)` (`:209-295`) reads exactly these chunk fields:
  - `chunk.choices[i].finish_reason` (`:213-214`)
  - `choice.delta.reasoning_content` (via `getattr`, `:220`) → reasoning start/delta/end events
  - `choice.delta.content` (`:231`) → text start/delta/end events
  - `choice.delta.tool_calls[j].index`, `.id`, `.function.name`, `.function.arguments` (`:242-288`) → tool-input start/delta events
  - `chunk.usage.prompt_tokens/completion_tokens/total_tokens` on a chunk with no choices (`:290-293`, read in `finalize` `:347-354`)
- It depends on `StreamingCompletion` having moved reasoning parts to choice 0 (H57): the converter treats every choice the same but uses one reasoning id.
- Everything else in the file (AI SDK event models, `ToolCallEvent`, `convert_tool_event`, `close_open_blocks`, `finalize`, `reset_for_next_step`) is LiteLLM-free.

### Base adapter stream wrappers (`base_adapter.py:448-1056`)

- `OpenAIStreamResult.__aiter__` yields only `ModelResponseStream` events (`:964-973`): its public contract is "raw OpenAI-protocol chunks", which today means LiteLLM chunk objects, after Kiln's choice-index rewrite.
- `AiSdkStreamResult.__aiter__` dispatches on `isinstance(event, ModelResponseStream)` (`:1029-1040`).
- Neither has a caller in `libs/` or `app/desktop` outside tests; they are library API.

### What a neutral design needs (inferred)

Define a Kiln stream-delta event (text delta, reasoning delta with a raw/summary marker, tool-call delta with index/id/name/argument fragment, finish reason, usage) that each adapter emits, and make `AiSdkStreamConverter` consume it. Move the turn loop out of `AdapterStream` into `BaseAdapter` (or share it with `_run`) so that adapters provide only "one model call, streamed or not". `OpenAIStreamResult` would then either synthesize OpenAI chunk dicts from Kiln deltas or be deprecated; that is a product decision, since nothing in the repo uses it.

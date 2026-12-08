# LiteLLM coupling

Codebase only, repo at `db575fa0f`, LiteLLM 1.105.7.

## Bottom Line

LiteLLM is woven into Kiln's model layer in three ways. It is the call layer for chat, streaming, embeddings, rerank and extraction across about 16 providers. Its types are the in-flight message model and part of the public API: `RunOutput.output_logprobs`, the `ModelResponseStream` stream items, and `EmbeddingResult.usage`. Its exception classes drive retry, batch-abort and user-message logic.

Persisted data is mostly free of it: saved traces are OpenAI-SDK-shaped dicts plus a `reasoning_content` field. The exceptions are the persisted `"litellm"` extractor type and the `litellm`-named fields in the remote model list.

Of the 66 provider- and model-specific branches:
- about 20 exist only because of LiteLLM bugs or interface gaps, and could be removed after a live re-test;
- about 35 encode provider behaviour that any adapter must reproduce;
- the rest are Kiln policy.

Adapters are chosen per model-list provider entry (`KilnModelProvider.adapter`), not per run config. Run configs have no adapter or version field, so a "v1.1" switch needs a new field on `KilnAgentRunConfigProperties`, dispatched at `adapter_registry.py:307`.

LiteLLM loads on every server and desktop start, through `kiln_server/custom_errors.py` → `kiln_ai/adapters/errors.py:21`. The import costs about 2 s, plus a blocking fetch of LiteLLM's cost map from GitHub.

## Key Findings

- **The "stream only to get the shape" case is the OpenAI reasoning-summary path.**
  - `litellm_adapter.py:664-670` drains a stream whenever `reasoning_summary` is set, because "LiteLLM keeps only the last reasoning item of a non-streamed Responses reply".
  - Two more patches fix LiteLLM's streamed output: summary part N arrives on choice N (`litellm_streaming.py:107-140`), and `stream_chunk_builder` drops reasoning items (`:143-160`).
  - All three can be removed with LiteLLM, but the behaviour they protect must be ported.
- **Kiln never calls the OpenAI Responses API itself.** LiteLLM picks the endpoint per call. That forces `store: false`, `strict: false` on tools, and `max` effort hidden on OpenAI direct (`ml_model_list.py:645-649`; H16, H17, H25, H50).
- **`drop_params=True` (`litellm_adapter.py:992`) decides from LiteLLM's model cost map.**
  - The map is fetched from LiteLLM's GitHub `main` at import (`litellm/__init__.py:563`). Kiln never sets `LITELLM_LOCAL_MODEL_COST_MAP`.
  - When the map is wrong, Kiln whitelists params per entry via `litellm_allowed_openai_params` (4 entries).
  - `get_supported_openai_params` was tried and abandoned in June 2025 (`fe68b5ee6`).
- **Reasoning signatures round-trip only within one run** (cap 5). That works because live LiteLLM `Message` objects are replayed. The saved trace keeps only content, `reasoning_content` and `tool_calls` (`litellm_adapter.py:1294-1344`), so a run continued from `prior_trace` loses signatures. No code handles `thinking_blocks`, redacted thinking or Gemini thought signatures explicitly.
- **Summarized and raw reasoning can't be told apart** (cap 4). OpenAI summaries, Anthropic summarized thinking and raw DeepSeek/Qwen reasoning all go into one `reasoning_content` string.
- **`<think>` parsing is Kiln-side, adapter-neutral, and still needed** (cap 16). `R1ThinkingParser` already prefers API-parsed reasoning. It is used by 28 live entries (Ollama, Docker Model Runner, Featherless, OpenRouter open-weight models) and by R1-style fine-tunes. Keep it.
- **`AdapterStream` is LiteLLM-specific.**
  - It is a second copy of the LiteLLM turn loop, typed to `LiteLlmAdapter`, and re-yields LiteLLM `ModelResponseStream` chunks.
  - `AiSdkStreamConverter` reads `delta.reasoning_content`, `delta.content`, `delta.tool_calls[].index/id/function` and `chunk.usage`.
  - Only the LiteLLM adapter can stream. `invoke_openai_stream` and `invoke_ai_sdk_stream` have no in-repo callers outside tests.
- **About 20 model-list and code constraints exist only because of LiteLLM.** Examples: Gemini `xhigh`, MiniMax `max`, Featherless `response_format`, 9 embedding entries with dimensions disabled (BerriAI/litellm#11940), the OpenRouter embedding slug rewrite, and the Anthropic "none" crash workaround.
- **Errors and retries** (cap 14). Every retry and abort decision keys on LiteLLM exception classes (`errors.py:164-193`, `retry_classification.py:43-127`, `eval_grounding/agent.py:502-530`). Kiln configures no LiteLLM retries or timeouts; retries happen in `AsyncJobRunner`. A Kiln exception taxonomy is the first step to both a second adapter and lazy loading.
- **Adapter choice.**
  - `adapter_for_task` → `kiln_model_provider_from(...).adapter`, which is `litellm` or `jev`.
  - Embeddings, extraction and rerank bypass that and build `Litellm*` classes directly.
  - Each output already stores a run-config snapshot and `adapter_name`, so runs from two adapters can be compared.
  - The remote model list drops entries with an unknown adapter value on old clients.
- **Startup cost.**
  - Measured in this sandbox: `kiln_server.server` 5.9 s and the desktop server 10.1 s to import, with LiteLLM loaded in both.
  - Fixing `errors.py` alone is not enough, because `document_api`, `run_api` and `prompt_api` import `adapter_registry` → `litellm_adapter`.
  - There are no optional extras today.
  - The desktop build bundles LiteLLM with `--collect-all` and patches its Windows wheel's CRLF tiktoken files.
- **Not used at all:** `completion_cost`, `get_model_info`, `supports_*`, `token_counter`, Router and fallbacks, `num_retries`, LiteLLM caching, and the files/batch APIs. Cost comes from `response._hidden_params["response_cost"]`, falling back to OpenRouter's `usage.cost`.

## Details

- [types-and-functions.md](./types-and-functions.md): (a) and (b). Read it to size the type migration.
- [provider-hacks.md](./provider-hacks.md): (c), H1–H66. Read it for the "must reproduce" list and the "re-test and remove" list.
- [workarounds-and-streaming.md](./workarounds-and-streaming.md): (d) and (e), plus a neutral stream-event design.
- [adapter-selection-and-startup.md](./adapter-selection-and-startup.md): (f) and (g).
- [capability-map.md](./capability-map.md): everything by capability 1–16, plus uncovered coupling: provider routing and auth, OpenRouter routing, data retention, logging and telemetry, connection tests.

## Open Questions / Gaps

- **Retries and timeouts:** LiteLLM's own defaults were not checked. Kiln sets none, so they apply.
- **`gemini_reasoning_enabled`:** whether `reasoning: {enabled: true}` does anything on the native Gemini API and Vertex routes (27 entries) was not verified.
- **Headers on non-chat calls:** whether `default_headers` reaches the endpoint on embedding, rerank and extract calls is unclear. The chat adapter uses `headers` instead. This was read from LiteLLM source, not tested.
- **`<think>` entries:** which hosted `r1_thinking` entries still return raw `<think>` text needs live calls (provider-behavior and test-coverage subtopics).
- **Timings:** these come from this sandbox and depend on the network, so they are not user-machine numbers.
- **Tests:** out of scope (test-coverage-inventory).

## Sources

- The repository at `db575fa0f` and the installed LiteLLM 1.105.7 (`litellm/__init__.py:426-429,563`; `litellm_core_utils/get_model_cost_map.py:618-700`). No web sources were used.
- Each deep doc lists the files it read.
- Commit hashes are cited inline. History in this clone starts 2025-05-16.

# Adapter selection, run-config versioning, and LiteLLM at startup

Repo at `db575fa0f`. `core/` = `libs/core/kiln_ai/`.

## (f) How an adapter is chosen today

### The dispatch

`adapter_for_task` (`core/adapters/adapter_registry.py:284-323`) is the single entry point for task runs:

1. `run_config_properties.type == "mcp"` → `MCPAdapter` (`:290-297`).
2. `type == "kiln_agent"` → `kiln_model_provider_from(model_name, model_provider_name)` (`:303-306`), then `match model_provider.adapter` (`:307-321`):
   - `ModelAdapterId.jev` → `JevAdapter` (TypeSafe's System One API).
   - `ModelAdapterId.litellm` → `LiteLlmAdapter(config=litellm_core_provider_config(run_config_properties))`.

The adapter is therefore a property of the **provider entry**, not of the run config:

- `KilnModelProvider.adapter: ModelAdapterId = ModelAdapterId.litellm` (`core/adapters/ml_model_list.py:426-432,456,462`). Only one entry sets it (`:14006`, `jev`).
- Providers built at runtime get `default_adapter_for_provider` (`core/adapters/provider_tools.py:94-105`: `jev` for `typesafe`, else `litellm`): custom/untested models (`:259-266`), user-registry models (`:448`, and `adapter` is excluded from user overrides, `:467-470`).
- Fine-tunes (`finetune_provider_model`, `provider_tools.py:345-381`) and legacy openai_compatible models (`lite_llm_provider_model`, `:271-285`) never set it, so they get the `litellm` default.
- `litellm_core_provider_config` (`adapter_registry.py:231-281`) resolves the core provider (fine-tunes and custom registry map to their real provider via `core_provider`, `provider_tools.py:165-206`) and builds `LiteLlmConfig` (`core/adapters/model_adapters/litellm_config.py:7-17`: run config, `base_url`, `default_headers`, `additional_body_options`, `openai_reasoning_summaries`) from `LiteLlmCoreConfig` (`provider_tools.py:611-615,643-842`).

Callers outside the registry: every task-run path uses `adapter_for_task` (grep finds no other `LiteLlmAdapter(` construction outside tests). But **embeddings, extraction and rerank bypass `ModelAdapterId` entirely**: `embedding_registry.py:11-32`, `extractor_registry.py:13-44` (keyed by the persisted `ExtractorType.LITELLM`) and `reranker_registry.py:9-26` (keyed by `RerankerType.COHERE_COMPATIBLE`) each build a `Litellm*` class straight from `lite_llm_core_config_for_provider`.

### Do run configs carry a version or adapter field?

No.

- `KilnAgentRunConfigProperties` (`core/datamodel/run_config.py:48-110`) has `type` (discriminator `"kiln_agent"`), `model_name`, `model_provider_name`, `prompt_id`, `top_p`, `temperature`, `structured_output_mode`, `thinking_level`, `tools_config`, `input_transform`. No adapter, no version. Its docstring promises: "Running the same RunConfig with the same input should make identical calls to the model".
- `McpRunConfigProperties` (`:113-121`): `type`, `tool_reference`.
- The union discriminates on `type`, defaulting to `kiln_agent` when missing (`:124-136`).
- `TaskRunConfig` (`core/datamodel/task.py:65-125`) is a `KilnBaseModel` and so carries `v: int = 1` (`core/datamodel/basemodel.py:337`), but that is the file-schema version (`max_schema_version()` returns 1, `:650-651`; loading a file with a higher `v` fails, `:523-533`). It says nothing about runtime behaviour.
- Existing behaviour-versioning precedents:
  - `"thinking_level" in run_config.model_fields_set` in `build_extra_body` (`litellm_adapter.py:795-799`) treats a run config saved before the field existed as "use the provider default".
  - `TaskRunConfig.upgrade_old_entries` (`task.py:100-125`) fills `type` and `structured_output_mode=unknown` on load; `BaseAdapter.update_run_config_unknown_structured_output_mode` (`base_adapter.py:851-866`) resolves `unknown` at run time.
- What is recorded per run: each `TaskOutput.source` stores a full `run_config` snapshot and `run_config_id` (`base_adapter.py:784-792`), plus `properties["adapter_name"]` (`:827-847`), which is `"kiln_openai_compatible_adapter"` for LiteLLM (`litellm_adapter.py:685-686`). So outputs from a second adapter can already be told apart if it returns a different `adapter_name`.

### Remote model list

`KilnModelProvider` entries are also loaded from a remote JSON (`core/adapters/remote_config.py:93-150`, `refresh_model_list_background` at desktop startup, `app/desktop/desktop_server.py:169-170`). A provider entry that fails validation is skipped with a warning (`remote_config.py:139-146`). So an entry with a new `adapter` value (say `pydantic_ai`) would vanish on clients too old to know it, rather than run on the wrong adapter. Unknown *fields* are ignored (pydantic default), so renamed flags such as `litellm_allowed_openai_params` would silently stop applying on old clients.

### Where a "v1.1 run config" switch would have to go

Inferred options, from the code above:

1. **Run-config field** (persisted, per run config): add e.g. `adapter: ModelAdapterId | None = None` to `KilnAgentRunConfigProperties`; `None` means "legacy = the provider entry's adapter". Dispatch change at `adapter_registry.py:307`: `run_config.adapter or model_provider.adapter`. Consistent with the docstring promise of identical calls, and the run-config snapshot on each output would record it. Costs: OpenAPI regen (`app/web_ui/src/lib/api_schema.d.ts`), UI for run-config creation, validation that the adapter supports the provider, and every place that builds `KilnAgentRunConfigProperties` in code (e.g. `g_eval.py:281-295`, `eval_builder_api.py:1855-1862`, `synthetic_user/driver.py:86`) choosing a default.
2. **Provider-entry field** (already exists): flip `adapter=` on entries in `ml_model_list.py` or the remote list. No data migration, rolls out per model and per provider, can be reverted remotely. But it changes the behaviour of every existing run config on that entry, silently, which breaks the "same run config, same calls" promise.
3. **Global switch** (`Config` setting or env var) read in `adapter_for_task`: good for A/B comparison runs and paid test suites, not for users.

Whatever is chosen, these also need an adapter-neutral form before a second chat adapter can exist:

- `LiteLlmConfig` / `LiteLlmCoreConfig` → a neutral provider-connection config. `additional_body_options` today mixes LiteLLM call kwargs (`api_key`, `aws_*`, `vertex_*`, `api_version`) with request-body options.
- `get_litellm_provider_info` (`core/utils/litellm.py`) → each adapter maps `ModelProviderName` to its own provider/model id.
- The embedding, extractor and reranker registries, which need their own selection (rerank must stay on LiteLLM or another client if the new library has no rerank).
- `ExtractorType.LITELLM` is persisted; keep the id and change what it dispatches to.

The comparison the project wants (same run config, two adapters) fits option 3 for tests and option 1 for users. Option 2 is the cheapest rollout once the new adapter wins.

## (g) LiteLLM at module load in startup paths

### Modules that import LiteLLM at module level (non-test)

| Module | Line | Import |
|---|---|---|
| `core/adapters/errors.py` | 21 | `import litellm` (only for `isinstance` checks) |
| `core/adapters/retry_classification.py` | 10 | `import litellm` (only for `isinstance` checks) |
| `core/utils/logging.py` | 7-9 | `litellm`, `CustomLogger`, `Logging` |
| `core/adapters/run_output.py` | 4 | `ChoiceLogprobs` (a type annotation) |
| `core/adapters/chat/chat_formatter.py` | 8 | `Message` (a type alias) |
| `core/adapters/model_adapters/base_adapter.py` | 10 | `ModelResponseStream` (an `isinstance` check) |
| `core/adapters/model_adapters/stream_events.py` | 8 | `ModelResponseStream` |
| `core/adapters/model_adapters/adapter_stream.py` | 10 | tool call, `Choices`, `ModelResponse` |
| `core/adapters/model_adapters/litellm_adapter.py` | 11-19 | `litellm` + types |
| `core/adapters/litellm_utils/litellm_streaming.py` | 5-12 | `litellm` + types |
| `core/adapters/litellm_utils/tool_calls.py` | 3-6 | tool-call types |
| `core/adapters/embedding/base_embedding_adapter.py` | 5 | `Usage` |
| `core/adapters/embedding/litellm_embedding_adapter.py` | 4-5 | `litellm`, `EmbeddingResponse` |
| `core/adapters/extractors/litellm_extractor.py` | 8-9 | `litellm`, `Choices`, `ModelResponse` |
| `core/adapters/rerankers/litellm_reranker_adapter.py` | 3 | `litellm` |
| `core/adapters/eval/g_eval.py` | 3 | `ChatCompletionTokenLogprob` |
| `core/adapters/eval/eval_utils/scoring_utils.py` | 11 | `ChatCompletionTokenLogprob` |
| `core/eval_grounding/agent.py` | 12 | `litellm` (exception checks) |
| `core/adapters/eval/_heavy_main_bench.py` | 40 | deliberate, a benchmark harness |
| `app/desktop/studio_server/provider_api.py` | 10 | `litellm` (two connect tests) |
| `app/desktop/studio_server/services/eval_grounding.py` | 10 | `litellm` (one `isinstance`) |

### The first import on startup

Traced with an import hook that prints the stack when `litellm` is first imported:

- `kiln_server.server`: `libs/server/kiln_server/server.py:17` → `custom_errors.py:10` (`from kiln_ai.adapters.errors import ErrorWithTrace, KilnRunError`) → `core/adapters/errors.py:21` `import litellm`.
- `app.desktop.desktop_server`: `desktop_server.py:12` (`import kiln_server.server`) → same chain. `desktop_server.py:26` also imports `kiln_ai.utils.logging` and `make_app` calls `setup_litellm_logging()` at `:167`, and `:53` imports `provider_api` (`import litellm`).

Fixing `errors.py` alone would not defer the import: `server.py:18,22,23` import `document_api`, `prompt_api` and `run_api`, which import adapter modules (`adapter_registry` → `litellm_adapter`). `kiln_ai.adapters.adapter_registry` alone pulls LiteLLM (measured: `litellm` in `sys.modules` after importing it, not after `ml_model_list` or `provider_tools`).

### Measured cost (this sandbox, Python 3.13, LiteLLM 1.105.7, network through a proxy)

| Import in a fresh interpreter | Wall time | LiteLLM loaded |
|---|---|---|
| `kiln_ai.adapters.ml_model_list` (after `kiln_ai.datamodel`) | 0.02 s | no |
| `kiln_ai.adapters.errors` | 3.1 s | yes |
| `kiln_ai.utils.logging` | 3.5 s | yes |
| `kiln_server.server` | 5.9 s | yes |
| `app.desktop.desktop_server` | 10.1 s | yes |

`python -X importtime -c "import kiln_server.server"` reports `litellm` at 2.16 s cumulative. Absolute numbers on a user's machine will differ; the ratio is the point.

Part of that time is network: `import litellm` runs `model_cost = get_model_cost_map(url=model_cost_map_url)` (`site-packages/litellm/__init__.py:426-429,563`), a synchronous HTTP GET of `https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json` with a 5 s timeout and background retries, falling back to the bundled copy (`litellm_core_utils/get_model_cost_map.py:618-700`). It is skipped only when `LITELLM_LOCAL_MODEL_COST_MAP=true`, which Kiln never sets (grep finds it only in `research/llm_sdk_compare/scripts/E_harness.py:30`). Effects: an outbound request to GitHub at every app and server start, a startup delay of up to ~5 s when GitHub is slow or blocked, and `drop_params`/cost behaviour that depends on LiteLLM's `main` branch at that moment.

### Existing lazy-loading work to build on

- `core/adapters/__init__.py:1-68`: PEP 562 lazy submodules "to avoid pulling in heavy transitive dependencies (litellm, llama_index, numpy, etc.)".
- `core/sandbox/spawn.py:21-40`: swaps `__main__` for a stub so multiprocessing spawn children don't re-import "dev_server.py which transitively pulls in litellm".
- `core/adapters/eval/_heavy_main_bench.py:34-40`: benchmark that uses `import litellm` as the stand-in heavy import ("the single heaviest transitive dependency (~0.8-1.5 s)").

### Packaging

- `litellm` is a hard dependency of `kiln-ai` (`libs/core/pyproject.toml:51-53`); there are no optional extras in `libs/core`, `libs/server` or `app/desktop`.
- Desktop build: `--hidden-import=litellm --collect-all=litellm` (`app/desktop/build_desktop_app.sh:126-127`) and a pre-build fix for LiteLLM's Windows wheels shipping CRLF tiktoken files, which made "every LiteLLM request fail" under `C:\Program Files` (`app/desktop/fix_bundled_tokenizers.py:1-13`, `build_desktop_app.sh:110-112`, commit `9ace10434` 2026-12-04, upstream BerriAI/litellm#41855 and PR #50779).

### What making LiteLLM optional or lazy would take (inferred)

1. Exceptions: replace `isinstance(e, litellm.X)` in `errors.py`, `retry_classification.py`, `eval_grounding/agent.py`, `services/eval_grounding.py`, `provider_api.py` with a Kiln exception taxonomy (rate limit, auth, permission, not found, timeout, connection, provider 5xx, bad request, context overflow, content policy, budget) that each adapter maps into. This alone unblocks `kiln_server.server` startup from `custom_errors.py`.
2. Types: replace `ChoiceLogprobs`/`ChatCompletionTokenLogprob` (run_output, g_eval, scoring_utils), `Message` (chat_formatter), `ModelResponseStream` (base_adapter, stream_events), `litellm.Usage` (embedding result) with Kiln types, or keep them under `TYPE_CHECKING` only.
3. Logging: register the LiteLLM callback from inside the LiteLLM adapter on first use instead of in `make_app`.
4. Registries: import `LiteLlmAdapter` and the `Litellm*` embedding/extractor/reranker classes inside the dispatch branch, not at module top (`adapter_registry.py:10-13`, `embedding_registry.py:2`, `extractor_registry.py:2`, `extractors/__init__.py:8`, `reranker_registry.py:3`).
5. Desktop connect tests (`provider_api.py:1435,1911`): move behind the adapter or import lazily.
6. Set `LITELLM_LOCAL_MODEL_COST_MAP=true` (or decide to keep the remote map) whenever LiteLLM stays installed.

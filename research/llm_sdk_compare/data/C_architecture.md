# C. Architecture, code quality, tests/CI and supply chain

Scope: LiteLLM (baseline), any-llm (mozilla-ai, PyPI `any-llm-sdk`), Pydantic AI (`pydantic-ai-slim`, focus on
`models/*`, `messages.py`, `direct.py`), and Simon Willison's `llm` (lighter treatment).

Snapshots analysed (shallow clones, Dec 2026): litellm `1b47d91` (pyproject says 1.114.0), any-llm `d7306a3`,
pydantic-ai `52fa940`, llm `9badf01`. File:line references are to those commits. The dependency footprint was
measured on PyPI wheels, which the resolver served at litellm 1.111.1, any-llm-sdk 1.55.0, pydantic-ai-slim 2.77.0
and llm 0.38 (PyPI's newest were 1.112.2 / 1.57.0 / 2.79.0 / 0.38; the mirror lagged a few days).

"Package" means the importable library only, tests excluded: `litellm/litellm`, `any-llm/src/any_llm`,
`pydantic-ai/pydantic_ai_slim/pydantic_ai`, `llm/llm`. The `litellm` package ships the whole proxy server
(`litellm/proxy`, 369 KSLOC) in the same wheel, so most LiteLLM metrics are given twice: whole package, and
"SDK" (package minus `proxy/` and `enterprise/`).

All numbers come from the scripts in `scripts/C_*` and raw outputs in `data/C_*`.

---

## 1. Translation approach

| | LiteLLM | any-llm | Pydantic AI | llm |
|---|---|---|---|---|
| Transport | Mixed. OpenAI uses the `openai` SDK (`llms/openai/openai.py:542-573`). Anthropic, Gemini/Vertex and Bedrock are hand-rolled `httpx` calls through one shared handler (`llms/custom_httpx/llm_http_handler.py`, 15,093 lines). Bedrock signs with botocore SigV4 (`llms/bedrock/common_utils.py:3007-3034`) and does not use the `bedrock-runtime` client. | Official SDKs per provider: `anthropic`, `openai`, `google-genai`, `boto3` Converse (`providers/bedrock/bedrock.py:46,195`). About 17 OpenAI-compatible gateways are data rows in `providers/registry.py`. | Official SDKs per provider (`anthropic`, `openai`, `google-genai`, `boto3`), each wrapped by a `Model` subclass. | Plugins. Only OpenAI is in the core (`default_plugins/openai_models.py`, `openai` SDK). Anthropic, Gemini and Bedrock live in separate plugin repos that were not analysed. |
| Internal model | OpenAI-shaped dicts and TypedDicts (`AllMessageValues`) going in, and pydantic `ModelResponse`/`ModelResponseStream` objects coming out. Provider extras ride in `provider_specific_fields`, `thinking_blocks` and so on. Much of the code accepts "dict or object" (`streaming_chunk_builder_utils.py:762-808`). | OpenAI Chat Completions types: subclasses of `openai.types.chat.*` (`types/completion.py:1-60`). Input messages are `list[dict]`. Provider-specific state goes in `extra_content={"anthropic": {...}}` or `{"google": {...}}`. It also has a second, Anthropic-Messages-shaped API (`messages()`) and a Responses API. | Its own typed parts (dataclasses): `ModelRequest`/`ModelResponse` with `TextPart`, `ToolCallPart`, `ThinkingPart(signature, provider_name, id)` (`messages.py:4248`, `:6013`) and so on. Provider-neutral, and each part records which provider produced it. | Its own dataclasses: `Message`, `TextPart`, `ReasoningPart(redacted, provider_metadata)`, `ToolCallPart` (`parts.py:58-313`). |
| Canonical format | OpenAI Chat Completions dicts | OpenAI Chat Completions (pydantic types) | Its own provider-neutral parts | Its own parts |
| Providers | 199 `LlmProviders` enum members at HEAD; 190 in `litellm.provider_list` (1.111.1) | 58 (`AnyLLM.get_supported_providers()`, 1.55.0) | 46 public provider modules and 28 model classes | 1 built in, plus the plugin ecosystem |

## 2. Size (radon SLOC, non-blank, non-comment, docstrings excluded) — `data/C_loc.json`

| | LiteLLM | any-llm | Pydantic AI | llm |
|---|---|---|---|---|
| Package SLOC | **938,392** (3,837 files), or **557,551 without proxy/enterprise** | 23,666 (196 files) | 150,045 (529 files) | 13,355 (19 files) |
| Anthropic | 27,865 for the whole dir (6,576 in `chat/`) | 1,229 | 6,570 | – |
| OpenAI | 17,329 (5,930 chat) | 1,385 (mostly a thin pass-through) | 8,953 (Chat and Responses) | 2,977 |
| Gemini/Vertex | 31,569 (8,229 chat) | 3,383 | 5,029 | – |
| Bedrock | 28,298 (10,877 chat) | 1,989 | 2,944 | – |
| Shared translation hot spots | `prompt_templates/factory.py` 5,390; `streaming_handler.py` 2,902; `utils.py` 9,771; `main.py` 8,936 | – | `messages.py` 4,335; `models/__init__.py` 3,684; `direct.py` 375 | `models.py` 2,885 |

The "whole dir" figures include files, batches, images, passthrough and so on. LiteLLM's chat path alone for
Anthropic is about 5x any-llm's. The installed `litellm` wheel is 174 MB on disk and includes a Rust extension
(`litellm/rust_bridge/_native.abi3.so`) and a 5.4 MB `model_prices_and_context_window.json` with 7,342 model entries.

## 3. Complexity — `data/C_complexity.json`, `data/C_complexity_top.txt`

These are radon `cc`: functions, methods and closures, each counted once. MI is radon `mi` per file.

| | LiteLLM (all) | LiteLLM SDK | any-llm | Pydantic AI | llm |
|---|---|---|---|---|---|
| Functions | 54,353 | 34,182 | 1,287 | 10,310 | 581 |
| CC grade D/E/F (>20) | 441/142/133 = **716** | 374 | 25 | **29** | 26 |
| D+E+F per KSLOC | 0.76 | 0.67 | 1.06 | **0.19** | 1.95 |
| CC ≥ 50 / ≥ 100 | **90 / 23** | 51 / 16 | 2 / 0 | **0 / 0** | 4 / 2 |
| Mean CC | 4.02 | 3.82 | 4.44 | 3.67 | 5.33 |
| MI average (unweighted per file) | 60.6 | 62.2 | 74.3 | 60.0 | 57.0 |
| Files with MI rank C (<10) | 230 (6.0%) | 143 | 4 (2.0%) | 34 (6.4%) | 4 (21%) |
| Functions >100 lines / >200 lines | **949 / 177** | 484 / 86 | 20 / 1 | 105 / 11 | 25 / 7 |
| >100-line functions per KSLOC | 1.01 | 0.87 | 0.85 | 0.70 | 1.87 |
| p95 function length | 59 | 54 | 61 | 49 | 91 |

Worst functions (file:line, CC):

* LiteLLM: `main.py:7508 embedding` (217), `main.py:5991 completion` (214, **1,225 lines**),
  `litellm_logging.py:7104 build_custom_logger_compatible_class` (213), `utils.py:8902 validate_environment`
  (174), `get_llm_provider_logic.py:638 _get_openai_compatible_provider_info` (170),
  `proxy_server.py:6832 ProxyConfig.load_config` (162), `cost/entry.py:271 completion_cost` (162),
  `get_llm_provider_logic.py:217 _get_llm_provider` (153), `litellm_logging.py:8016` (147),
  `proxy_cli.py:1511 run_server` (141), `legacy_spend_log_rows.py:727` (126),
  `get_supported_openai_params.py:10` (125), `convert_dict_to_response.py:852` (120),
  `unified_guardrail.py:1200` (119), `utils.py:1470 function_setup` (116). Other hot spots on the translation
  path are `factory.py:3549 anthropic_messages_pt` (115) and `streaming_handler.py:1828 _dispatch_provider_chunk`
  (110). Longest functions: `completion` 1,225 lines, `embedding` 1,059, `pass_through_request` 983,
  `load_config` 861, `run_server` 781, `utils.py:2506 client` 720, `utils.py:6329 get_optional_params` 676.
* any-llm: `tools.py:148 _type_to_json_schema` (69), `openai/messages_responses.py:309` (50),
  `cohere/utils.py:93` (45), `gemini/utils.py:511 _convert_messages` (42). Longest is 217 lines.
* Pydantic AI: `providers/__init__.py:290 infer_provider_class` (45, a flat `match` factory),
  `realtime/_openai_protocol.py:911` (35), `models/__init__.py:4151 infer_model` (34),
  `models/anthropic/__init__.py:2613 _process_response` (30). Longest is `agent/__init__.py:2065 _prepare_run`,
  483 lines.
* llm: `cli.py:714 prompt` (118), `cli.py:1888 logs_list` (114). The worst of it is Click CLI code, not
  translation.

**Reading.** Normalised by size, LiteLLM's *density* of complex functions (0.67–0.76 per KSLOC) is *lower* than
any-llm's (1.06) or llm's (1.95). Pydantic AI is clearly the best (0.19). LiteLLM stands apart in the *tail*:
90 functions at CC ≥ 50 and 23 at ≥ 100, against 0–4 in the others. The central entry points
(`completion`, `embedding`, `get_llm_provider`, `get_optional_params`, `validate_environment`) are god-functions
with CC 125–217 and 500–1,225 lines. That is where the "vibe-coded" impression comes from, and it is real. It is
concentrated in the core dispatch, though, not spread evenly.

## 4. Duplication — `data/C_duplication.json`, `data/C_pylint_dup.json`

Two proxies:

* (a) **Window hash** (`scripts/C_duplication.py`). Drop comments, imports and trivial lines (<4 chars), hash
  every window of 6 consecutive normalised lines, and count a line as duplicated when one of its windows occurs
  at least twice. This catches boilerplate: repeated signatures, sync/async twins and `@overload` stubs.
* (b) **pylint `duplicate-code`**, at ≥6 lines and ignoring signatures, imports, comments and docstrings. Pylint
  only finds duplication *across* files, never within one.

| | LiteLLM all | LiteLLM SDK | LiteLLM `llms/` only | any-llm | Pydantic AI | Pydantic AI `models/` | llm |
|---|---|---|---|---|---|---|---|
| (a) dup % (any) | 11.8 | 15.2 | **23.0** | 15.8 | 9.4 | **5.5** | 14.7 |
| (a) dup %, cross-file only | 6.3 | 8.3 | 15.2 | 9.9 | 7.0 | 4.6 | 1.0 |
| (b) pylint cross-file dup % | – | 1.7 | 1.2 | 3.4 | 2.6 | – | 0.0 |

Where the duplication sits:

* LiteLLM: `llms/custom_httpx/llm_http_handler.py`, 7,159 of 11,568 normalised lines duplicated (sync/async copies
  of each endpoint); `llms/openai/openai.py` 1,550/2,850; `azure/assistants.py` 692/856; and 93 copies of the same
  `get_complete_url(self, api_base, api_key, ...)` block across provider configs.
* any-llm: mostly `api.py` (1,655/1,915), where the sync and async top-level functions repeat 25-parameter
  signatures.
* Pydantic AI: `@overload` stacks in `agent/abstract.py` and the three durable-exec agent wrappers
  (dbos/prefect/temporal).

Measure (a) inflates the libraries that rely on long keyword-only signatures (any-llm, Pydantic AI). Measure (b)
removes them, and then every library sits at ≤3.4% cross-file duplication. LiteLLM's distinctive duplication is
*within* files (the sync/async handler copies), which pylint does not see by design.

## 5. Provider-name branching — `data/C_provider_branching.json`

This is an AST scan of `Compare` nodes between an expression whose name contains "provider" and a string literal,
a tuple of literals or a `LlmProviders.X` member, plus `match <provider>` arms. A separate count covers
model-name sniffing: `"x" in model`, `model.startswith("x")` and `model == "x"`.

| | LiteLLM | any-llm | Pydantic AI | llm |
|---|---|---|---|---|
| Provider-string comparisons | **1,476** (1,399 inside `if`/ternary tests), 1.42 per KLOC | **0** | 44 (0.22/KLOC) | 0 |
| `if/elif` chains with provider tests | 438 | 0 | 21 (longest is 2 arms) | 0 |
| Longest chain | **69 arms**, `litellm_core_utils/get_llm_provider_logic.py:671`; **67**, `main.py:6982` (the `completion()` dispatch: `if custom_llm_provider == "azure": … elif … == "azure_text": …`); 63, `get_supported_openai_params.py:72`; 49, `utils.py:8936` | – | `match` with 44 arms in `providers/__init__.py:300` (the single name→class factory) | – |
| Files with the most comparisons | `utils.py` 460, `main.py` 169, `get_llm_provider_logic.py` 77 | – | `providers/openrouter.py` 9 | – |
| Model-name sniffs | 816 (`bedrock/chat/converse_transformation.py` 56, `utils.py` 48, `factory.py` 31) | 7 | 233 (mostly in `profiles/*.py`, i.e. capability profiles) | 0 |

any-llm dispatches through `importlib` and a folder-per-provider convention plus a registry (`any_llm.py:426`,
`providers/registry.py`). Pydantic AI dispatches through a `Model` subclass per API and a `Provider` per endpoint,
and keeps model-specific behaviour in profile objects. LiteLLM has a per-provider `BaseConfig` transformation
layer (`llms/*/chat/transformation.py`), but routing, parameter support, cost and env validation are still
centralised string switches. Adding a provider means touching several of those central switches.

## 6. Type checking

Config and CI:

* **LiteLLM**: `[tool.pyright]` is `typeCheckingMode = "strict"`, `reportAny = "error"`,
  `reportExplicitAny = "error"`, `enableTypeIgnoreComments = false` (`pyproject.toml:623-634`), run with
  basedpyright 1.39.7. CI gates it as a **ratchet** (`test-linting.yml:245-250`, `litellm/scripts/type_check_gate.py`),
  not at zero. A PR fails only if a rule's codebase-wide error count grows past the merge-base count, and `Any`
  has a hard cap (`type_check_gate.py:124`: `reportAny: 6150, reportExplicitAny: 1440`). So the strict config
  sits over a large existing error baseline. The repo also runs custom ratchets for "type discipline", "test
  quality", strict ruff rules and OpenAPI docs.
* **any-llm**: mypy `strict = true`, `disallow_untyped_defs`, `disallow_untyped_calls`,
  `enable_error_code = ["explicit-override"]` (`pyproject.toml:243-251`), run in CI through pre-commit
  (`lint.yaml:34-35`, `.pre-commit-config.yaml:33`).
* **Pydantic AI**: pyright `strict` (`pyproject.toml:544-549`, `reportUnnecessaryTypeIgnoreComment = true`),
  run in CI as a full pyright check (`ci.yml:446-449`, `make typecheck-pyright`). mypy strict runs only on
  `tests/typed_agent.py`.
* **llm**: `mypy.ini` has default (non-strict) mypy with two ignore-missing-imports sections. CI runs `mypy llm`
  on non-Windows legs (`test.yml`). 55% of functions have no return annotation and 52% have no annotations at all.

Escape hatches per KLOC (non-blank, non-comment lines; `data/C_type_escapes.json`):

| | LiteLLM all | LiteLLM SDK | any-llm | Pydantic AI | llm |
|---|---|---|---|---|---|
| `# type: ignore` | 0.02 | 0.01 | 2.06 | 0.31 | 0.62 |
| `# pyright: ignore` | 2.66 | 2.84 | 0 | 6.31 | 0 |
| `Any` references | **0.61** | 0.84 | **56.4** | 20.2 | 9.3 |
| `cast(` | 1.94 | 2.45 | 3.30 | 3.33 | 1.23 |
| Functions missing a return annotation | 5.9% | 5.3% | 0.2% | 2.0% | 55.4% |

LiteLLM's near-zero `Any` count is the result of the `reportAny` gate. In practice that means `object`, TypedDicts
and many `cast`s with `# cast-ok:` comments. any-llm is fully annotated but leans on `dict[str, Any]` everywhere,
because its messages are dicts.

Uniform pyright run (`scripts/C_pyright.sh`; config per run in `data/C_pyright/*.config.json`). Pyright 1.1.414,
Python 3.13, dependencies resolved from the latest-PyPI venvs of §8, and `reportMissingImports` off. LiteLLM
excludes `proxy/` and `enterprise/`. These counts include artefacts: missing optional extras resolve as modules
("Module cannot be used as a type"), and the PyPI SDK versions differ from what each repo's HEAD expects. They are
rough indicators only. The projects' own gates (above) are the stronger signal.

| | LiteLLM SDK | any-llm | Pydantic AI | llm |
|---|---|---|---|---|
| pyright **basic** errors (per KLOC) | 1,702 (2.8) | 180 (6.4) | 226 (1.2) | 104 (7.1) |
| pyright **strict** errors (per KLOC) | 41,701 (68.8) | 3,364 (119) | 6,424 (32.7) | 5,056 (346) |

In strict mode the counts are dominated by `reportUnknown*`: 84% for LiteLLM, 77% for any-llm, 94% for Pydantic AI and 79% for llm. Those errors are amplified
by extras that are not installed. Pydantic AI's 6,424 here, against 0 in its own CI environment, shows how much of
strict mode is environment noise. Read only the ordering: Pydantic AI < LiteLLM < any-llm < llm. LiteLLM's
41.7 k strict errors fit the picture of a large baseline sitting behind its ratchet (§6 config).

Top basic-mode rules:

* LiteLLM: `reportArgumentType` 623, `reportAttributeAccessIssue` 258, `reportInvalidTypeForm` 179 ("Variable not
  allowed in type expression"), `reportAssignmentType` 165.
* any-llm: `reportAttributeAccessIssue` 145, mostly google-genai/cohere SDK version skew.
* Pydantic AI: `reportAttributeAccessIssue` 68 and `reportInvalidTypeForm` 45 ("Module cannot be used as a type",
  from optional extras that were not installed).

## 7. Tool calling, streaming, reasoning round-trip, structured output

### Streamed tool-call argument deltas and parallel-call indexing

* **LiteLLM, Anthropic**: keeps its own counter, `self.tool_index += 1`, only for `tool_use` blocks (it skips
  `server_tool_use`) and emits `index=self.tool_index` (`llms/anthropic/chat/handler.py:1154-1163`).
  `input_json_delta` fragments are forwarded with that index (`handler.py:942-956`). Arguments are reassembled in
  `stream_chunk_builder`, keyed by `(choice_index, tool_call.index)` (`streaming_chunk_builder_utils.py:748-808`).
  That function handles "dict or object" at every step (`if isinstance(tool_call, dict): … else: getattr(...)`),
  which is a maintainability smell that comes from the untyped canonical format.
* **LiteLLM, Bedrock**: uses a "current tool" counter, not a map from `contentBlockIndex`
  (`bedrock/chat/invoke_handler.py:770`, `:823`, `:866`). This is correct as long as Bedrock streams blocks
  sequentially, which it does today.
* **any-llm, Anthropic**: uses Anthropic's *content-block* index as the OpenAI tool-call index
  (`providers/anthropic/utils.py:395-401`, `:413-419`). With a thinking or text block first, the first tool call
  gets `index=1` or `2`, not 0. That works for consumers that key by index and breaks consumers that use it as a
  list position. Each chunk also gets a different id, `f"chatcmpl-{hash(str(chunk))}"` (`utils.py:345`), where
  OpenAI's contract is one id per stream.
* **any-llm, Bedrock**: an explicit `contentBlockIndex → tool index` map (`bedrock/utils.py:1107-1138`).
* **any-llm, Gemini**: a per-stream counter passed in as a mutable single-element list (`gemini/utils.py:1064-1115`).
  The complete args come per chunk, as `json.dumps(args)`.
* **any-llm** has no stream accumulator. The caller must merge OpenAI-style deltas, including signature deltas in
  `extra_content`.
* **Pydantic AI**: every provider streams into one `ModelResponsePartsManager` keyed by a vendor part id:
  Anthropic `event.index` (`models/anthropic/_streaming.py:206-224`, `:359-368`), Bedrock `contentBlockIndex`
  (`models/bedrock.py:2651-2754`), OpenAI chat `dtc.index` (`models/openai/_chat_streaming.py:371-373`), Gemini
  UUIDs. `ToolCallPartDelta`s become `ToolCallPart`s once a name arrives (`_parts_manager.py:445-475`). There is a
  single accumulation implementation and it produces typed output.

### Reasoning and thinking preservation and round-trip

* **LiteLLM** preserves everything, using side channels on the OpenAI format:
  * Anthropic thinking text and `signature_delta` stream as `thinking_blocks` (`handler.py:958-982`), and
    `redacted_thinking` is kept (`handler.py:1009-1026`, `:1188`). The chunk builder segments blocks at each
    signature (`streaming_chunk_builder_utils.py:939-996`), and `factory.py` replays them, keeping their position
    relative to tool calls (`factory.py:3369-3472`).
  * Bedrock keeps `reasoningText.signature` and `redactedContent` (`converse_transformation.py:3145-3153`,
    `invoke_handler.py:718-725`).
  * For Gemini, LiteLLM by default **encodes the thought signature into the tool-call id**
    (`call_x__thought__<base64>`, `factory.py:1294-1311`, `vertex_and_google_ai_studio_gemini.py:4856-4875`). The
    default is on because `embeds_thought_signature_in_tool_call_id` returns `True` unless the flag is explicitly
    `False` (`model_param_helper.py:50-52`). Ids still round-trip through clients that drop unknown fields. The
    cost is ids that are kilobytes long, and history that leaks a Gemini-specific encoding into whatever provider
    you switch to next.
  * When a signature is missing, LiteLLM sends the dummy `skip_thought_signature_validator` signature
    (`factory.py:1398-1411`, `:1487-1488`).
* **any-llm**:
  * The Anthropic signature is kept in `extra_content["anthropic"]["signature"]` and replayed
    (`anthropic/utils.py:145-185`, `:276-277`). There are two fragile spots:
    1. Several thinking blocks in one response are **concatenated into one text, and only the last signature is
       kept** (`utils.py:490-499`). A replayed block whose text no longer matches its signature is likely to be
       rejected.
    2. **`redacted_thinking` is dropped** (`utils.py:500-503`; streaming emits nothing for it, `utils.py:389-407`).
       In a tool-use turn whose only thinking was redacted, the replay has no thinking block before `tool_use`,
       which Anthropic rejects when thinking is on.
  * **Bedrock via `completion()` keeps only `reasoningText.text`. The signature and `redactedContent` are
    discarded** (`bedrock/utils.py:963-968`, streaming `:1131-1132`), and `_convert_assistant` never emits
    `reasoningContent` on replay (`bedrock/utils.py:884-919`). The project says so itself: the Converse bridge
    "drops … thinking blocks with their signatures" (`bedrock/bedrock.py:625-626`). Only its separate
    Anthropic-shaped `messages()` API on Claude-on-Bedrock keeps them. So Claude-on-Bedrock with extended
    thinking plus tool use through the OpenAI-shaped API cannot round-trip.
  * The Gemini `thought_signature` is kept per tool call and per message in `extra_content["google"]`
    (`gemini/utils.py:343-371`, `:768-776`). It falls back to the dummy validator-skip signature on the first
    call of a turn (`:598-602`).
* **Pydantic AI**:
  * `ThinkingPart(content, signature, id, provider_name)` is a first-class part (`messages.py:4248-4280`).
    Redacted thinking becomes `ThinkingPart(id='redacted_thinking', signature=data)` on Anthropic
    (`models/anthropic/__init__.py:2683-2687`) and `id='redacted_content'` on Bedrock (`models/bedrock.py:1528-1540`).
  * Signatures go back only when the producing provider accepts them (`accepts_stateless_artifacts`). Otherwise
    the thinking is replayed as tagged text (`models/anthropic/__init__.py:3736-3760`, `bedrock.py:2092-2115`). It
    also maps Anthropic and Bedrock redacted forms onto each other.
  * This is the only design of the three that handles switching providers mid-conversation by construction.
  * Gemini thought signatures go into `provider_details` (`models/google.py:1947`).

### Structured output

* **LiteLLM, Anthropic**: native `output_format` json_schema when the *model-map JSON* flags
  `supports_native_structured_output`. Otherwise it forces a tool, `json_tool_call`
  (`anthropic/chat/transformation.py:2362-2384`, flag lookup at `:941-944`). So behaviour depends on a 7,342-entry
  data file, and a model missing from it silently gets tool-forcing.
  * Tool-forcing needs extra streaming machinery to unwrap the JSON envelope (`handler.py:137-226`, about 10
    "verdict" helpers).
  * Bedrock also uses `json_tool_call` (`invoke_handler.py:812-813`), and there is a `native_output_fallback.py`.
* **any-llm**:
  * Anthropic: native `output_config.format` json_schema (`anthropic/utils.py:690-716`). `json_object` is
    refused.
  * Bedrock: native `outputConfig` where it is supported, and forced synthetic tool for Claude
    (`bedrock/utils.py:317-360`, `bedrock.py:614-617`).
* **Pydantic AI**: the caller picks `output_mode` (`'native' | 'tool' | 'prompted' | 'text'`) through
  `ModelRequestParameters`. Each model maps it, for example Anthropic native `output_format`
  (`models/anthropic/__init__.py:4437-4440`), with a profile-driven default of native or prompted (`:1470`).

### Maintainability verdict for §7

* Pydantic AI has the cleanest abstraction: one typed part model, one stream accumulator and explicit
  cross-provider replay rules.
* LiteLLM is *functionally the most complete* (redacted thinking, signatures, server tools, compaction and
  citations all survive) and visibly hardened by bug reports. Examples are issue refs in comments (`handler.py:943`)
  and retry and repair modules (`rejected_thought_signature_retry.py`, `tool_use_ids.py`). It does all of this
  through ad-hoc side-fields on an OpenAI dict that the type system cannot describe.
* any-llm is the smallest and easiest to read, but its OpenAI-shaped `completion()` is lossy for reasoning state
  on Anthropic (redacted, multi-block) and Bedrock (signatures).

## 8. Dependency footprint — `data/C_deps_footprint.json`, `data/C_deps/*`, `data/C_importtime_summary.json`

Fresh `uv venv --python 3.13` per target, then `uv pip install`. "Cold" is the first import after install (it
includes `.pyc` compilation). "Warm" is the median of 5 later runs.

| Target (version installed) | Packages | site-packages | Cold import | Warm import | Modules loaded | Notable heavy deps |
|---|---|---|---|---|---|---|
| `litellm` 1.111.1 | **60** | **271 MB** (174 MB is litellm itself) | **7.6 s** | **3.8 s** | 3,030 | boto3/botocore 30 MB, openai 21 MB, tokenizers 12 MB, hf_xet 11 MB, aiohttp 8 MB, tiktoken, huggingface-hub, jinja2 |
| `any-llm-sdk` 1.55.0 | 26 | 56 MB | 3.1 s | 1.9 s | 4,216 | anthropic and openai are *mandatory*, and both are imported eagerly (anthropic alone is 0.8 s warm); rich |
| `any-llm-sdk[openai,anthropic,gemini,bedrock]` | 53 | 125 MB | 3.1 s | 1.8 s | 4,216 | + google-genai 3.6.1, google-cloud-storage, boto3 |
| `pydantic-ai-slim` 2.77.0 | **17** | **27 MB** | 1.7 s | **0.63 s** | 711 | griffelib, httpx2, genai-prices, logfire-api, opentelemetry-api |
| `pydantic-ai-slim[openai,anthropic,google,bedrock]` (all 4 model modules imported) | 46 | 131 MB | 5.2 s | 3.0 s | 4,860 | anthropic 36 MB, botocore 32 MB, openai 19 MB; importing only the model you use costs much less |
| `llm` 0.38 | 29 | 47 MB | 0.9 s | 0.26 s | 404 | openai, sqlite-utils, pluggy, plus **`pip` and `setuptools` as runtime deps** |

Exact pins installed are in `data/C_deps/*_freeze.txt`.

## 9. Tests and CI

Test counts (grep for `def test_` over the whole repo; `data/C_ci_scan.json`):

| | LiteLLM | any-llm | Pydantic AI | llm |
|---|---|---|---|---|
| Test files / test functions | 4,808 / **96,193** | 193 / 3,757 | 1,252 / 34,724 (the repo also tests evals/graph/harness) | 39 / 928 |
| Test SLOC (rough) | 2.43 M (2.6x the package) | 63 K (2.7x) | 865 K (≤5.8x) | 20 K (1.5x) |
| Recorded HTTP | VCR, but cassettes live **in Redis with a 24 h TTL**, not in git (`tests/VCR_TESTING.md:5-12`). The first run each day hits live providers. | None (unit tests use mocks) | **2,706 committed cassette files**; 184 test files use VCR | 12 cassettes |
| Live provider tests in CI | GitHub Actions has only `OPENAI_API_KEY`/`ANTHROPIC_API_KEY`, used in a scheduled record/replay e2e job (`e2e_record_replay.yml:4-6,47-48`). No Gemini/Bedrock/Vertex secrets appear in any workflow, so if live tests for those run, they run outside this repo. | Yes. `tests-integration.yaml` runs on push to main and on maintainer-labelled PRs with about 25 provider keys, including `GEMINI_API_KEY` and `AWS_BEARER_TOKEN_BEDROCK`. It uses a gated `pull_request_target` with a documented threat model (`:17-38`). | Provider tests replay cassettes. Live jobs cover sandboxes and services (Modal, E2B, Daytona), not LLM providers. | No |
| OS matrix | ubuntu for the unit shards. **Windows only for a small `tests/windows_tests` smoke** (`test-merge-smoke.yml:155-181`, `windows-2025`). No macOS. | ubuntu + **macOS** for unit tests, with Python 3.11–3.14 (`tests-unit.yaml:26-27`). **No Windows.** | Linux for the main suite on Python 3.11–3.15. macOS and Windows only for the Pax clipboard and a "Windows workspace" job (`ci.yml:1898`, `:1940`). | **ubuntu + macOS + Windows × Python 3.11–3.15** (`test.yml`) |
| Coverage gate | Codecov: project and patch `threshold: 0%` (`.github/codecov.yml:66-72`), plus mutation testing (`mutation-test.yml`) | Codecov upload only, no threshold | **`fail_under = 100`** (`pyproject.toml:738-739`) | none |

Kiln ships a Windows and macOS desktop app. Only `llm` runs its full suite on Windows. LiteLLM runs a Windows smoke
test. Pydantic AI and any-llm run no general Windows tests.

## 10. Supply chain — `data/C_ci_scan.json`, `data/C_pypi_provenance.json`

| | LiteLLM | any-llm | Pydantic AI | llm |
|---|---|---|---|---|
| PyPI publish in this repo | **No publish workflow in the repo.** Releases come from a separate repo, `BerriAI/project-releaser` (`.github/SECURITY.md:70`, `deploy/terraform/provider/RELEASING.md:11`). PyPI provenance confirms Trusted Publishing from `BerriAI/project-releaser/.github/workflows/release.yml`, environment `pypi-publish`, on every 1.112.2 file. The pipeline itself cannot be audited from this repo. | `pypa/gh-action-pypi-publish@release/v1` with `id-token: write`, environment `pypi` (`release.yaml:10-13,72`) | `gh-action-pypi-publish@7245906…` (SHA-pinned, `ci.yml:2968`) | `gh-action-pypi-publish@release/v1`, `id-token: write`, environment `release` (`publish.yml:32-34,51`) |
| PEP 740 attestations on PyPI (latest release) | Yes, all 8 files (platform wheels, since a Rust extension ships) | Yes | Yes | Yes |
| PyPI releases to date (release cadence) | 964 | 125 | 366 | 77 |
| Sigstore / cosign | Keyless cosign on releases since 15 Nov 2026 (container images and Helm chart; `SECURITY.md:66-87`) | – | – | – |
| Actions pinned by SHA | **100%** | 12.5% (`actions/checkout@v7` and others) | **100%** | 0% |
| Lockfile | `uv.lock` (CI checks `uv lock --check`) | **none** | `uv.lock` | none |
| Runtime deps | ranges with upper bounds, for example `openai>=2.20.0,<4.0.0`, `httpx[http2]>=0.28.0,<1.0` (`pyproject.toml:12-41`); exact pins only for sub-packages, the OTel trio and grpcio | `pydantic>2,<3`, `openai>=2.18.0,<4`, `openresponses-types>=2.4.0,<3`, `anthropic>=1.2.0,<3`, `rich`, `httpx`, `typing_extensions>=4.5.0` | `anyio>=4.7.0`, `griffelib>=2.0`, `httpx2>=2.7`, `truststore>=0.10.5`, `pydantic>=2.12`, `pydantic-graph==<same version>`, `opentelemetry-api>=1.28.0`, `typing-inspection>=0.4.0`, `genai-prices>=0.2.4` (floors only) | `click`, `httpx2`, `condense-json>=1.1`, `openai>3`, `click-default-group>=1.2.3`, `sqlite-utils>=4.0`, `pydantic>=2.0.0`, `typing-extensions`, `PyYAML`, `pluggy`, `python-ulid`, `setuptools`, `pip`, `puremagic` (mostly unbounded) |
| Security tooling | CodeQL, zizmor, OpenSSF Scorecard, OSV-scanner, dependabot, GitGuardian, semgrep rules, grype/trivy image scans, `guard-fork-dependencies.yml` | dependabot only | zizmor (on 21 workflows), dependabot, CODEOWNERS, `protect-github-dir.yml`, SECURITY.md, THREAT_MODEL.md | dependabot |

**LiteLLM after the March 2026 compromise (1.82.7/1.82.8).** No file in this repo mentions 1.82.7, 1.82.8 or the
March incident. The CHANGELOG and docs are not in this clone, and grep finds nothing. What the repo does show is a
pipeline rebuilt around the publishing threat:

* Releases are moved out to a separate `project-releaser` repo with a "release approval gate" (`RELEASING.md:11`)
  and PyPI Trusted Publishing behind a `pypi-publish` environment, which PyPI's provenance verifies.
* Supply-chain compromise is a P0 bounty class (`SECURITY.md:25-27`).
* Every action is pinned by SHA, and zizmor, Scorecard and OSV run in CI.
* AGENTS.md forbids `curl | bash` and requires checksum-verified tool downloads (`AGENTS.md:102`).
* Cosign signing was rotated after a **second incident on 21 Oct 2026**, a signing-key compromise affecting image
  signatures (`SECURITY.md:85`, "Trust a signature from the previous key only on an image published before
  v1.107.0 on October 21, 2026, as explained in the incident post"). Keyless cosign has been used since 15 Nov 2026.

A residual risk remains: the trust root is now a repo outsiders cannot inspect. The manual `twine upload` with an
API token is still documented for the `litellm-proxy-extras` sub-package (`proxy-extras/build_and_publish.md:79-89`).

---

## Testing the "vibe-coded" prior

The numbers partly support it:

* LiteLLM has god-functions in its core: `completion()` at 1,225 lines and CC 214, and 23 functions above CC 100.
* Provider dispatch is spread over 1,476 string comparisons and 69-arm `if/elif` chains.
* About 23% of `llms/` is window-duplicated, mostly sync/async copies.
* The proxy ships inside the SDK wheel: 271 MB installed and a 3.8 s warm import.
* Reasoning state round-trips through untyped side-fields, and in one case through the tool-call id.

The numbers also contradict it in several places:

* The *density* of complex functions per KSLOC is lower than any-llm's.
* Cross-file duplication as pylint measures it is 1.2–1.7%.
* `Any` usage is 0.6 per KLOC, against 56 for any-llm and 20 for Pydantic AI.
* It has the heaviest CI investment of the four: basedpyright-strict and test-quality ratchets, mutation testing,
  100% SHA pinning, CodeQL, zizmor, Scorecard, OSV, and Trusted Publishing with attestations.
* It has 96k test functions.
* It has the widest feature coverage (199 providers, 7.3k-model cost map, server tools, redacted thinking,
  compaction).

A better description is "a very large, fast-moving codebase whose core was grown by accretion and is now being
retro-fitted with strict gates", not careless code. The structural problems (central string dispatch, the OpenAI
dict as the lingua franca, the proxy bundled into the SDK) are architectural and will not go away under ratchets.

## Summary table

| Metric | LiteLLM | any-llm | Pydantic AI | llm |
|---|---|---|---|---|
| Transport | httpx hand-rolled (OpenAI uses its SDK) | official SDKs | official SDKs | official SDK, via plugins |
| Canonical message model | OpenAI dicts + side-fields | OpenAI pydantic types + `extra_content` | own typed parts | own typed parts |
| Providers | 199 | 58 | 46 | 1 (+ plugins) |
| Package SLOC | 938 K (558 K without proxy) | 24 K | 150 K | 13 K |
| Anthropic / OpenAI / Google / Bedrock SLOC | 27.9 / 17.3 / 31.6 / 28.3 K | 1.2 / 1.4 / 3.4 / 2.0 K | 6.6 / 9.0 / 5.0 / 2.9 K | – / 3.0 K / – / – |
| CC D/E/F per KSLOC | 0.76 | 1.06 | **0.19** | 1.95 |
| Functions with CC ≥ 100 | **23** | 0 | 0 | 2 |
| Functions >200 lines | 177 | 1 | 11 | 7 |
| MI average | 60.6 | 74.3 | 60.0 | 57.0 |
| Duplication, window / pylint cross-file | 11.8% (`llms/` 23%) / 1.7% | 15.8% / 3.4% | 9.4% / 2.6% | 14.7% / 0% |
| Provider-string comparisons; longest chain | **1,476; 69** | 0; – | 44; 2 (+ one 44-arm `match`) | 0 |
| Type-check config in CI | basedpyright strict, ratchet | mypy strict | pyright strict, 0 errors | mypy default |
| `Any` / `type: ignore` per KLOC | 0.6 / 0.02 (+2.7 pyright-ignore) | 56 / 2.1 | 20 / 0.3 (+6.3) | 9.3 / 0.6 |
| pyright basic / strict errors per KLOC (uniform run, noisy) | 2.8 / 69 | 6.4 / 119 | 1.2 / 33 | 7.1 / 346 |
| Anthropic redacted thinking round-trip | yes | **no (dropped)** | yes | n/a |
| Bedrock reasoning signature round-trip | yes | **no (in `completion()`)** | yes | n/a |
| Gemini thought signature | yes (encoded in the tool id by default) | yes (`extra_content`) | yes (`provider_details`) | n/a |
| Stream accumulator | `stream_chunk_builder` (dict/obj) | none | typed parts manager | own |
| Installed packages / MB | 60 / 271 | 26 / 56 (53 / 125 with extras) | 17 / 27 (46 / 131 with extras) | 29 / 47 |
| Warm import | 3.8 s | 1.9 s | 0.6 s (base) | 0.3 s |
| Test functions | 96 K | 3.8 K | 34.7 K | 0.9 K |
| Live provider tests in CI | OpenAI/Anthropic only (scheduled) | yes, about 25 providers | cassettes | no |
| Windows CI | smoke only | no | narrow | full |
| Coverage gate | Codecov, no drop | none | 100% | none |
| Trusted Publishing + attestations | yes (external releaser repo) | yes | yes | yes |
| Actions SHA-pinned | 100% | 12.5% | 100% | 0% |
| Lockfile | uv.lock | none | uv.lock | none |

## Five-bullet summary

* **The "vibe-coded" prior is half right.** LiteLLM's core has extreme god-functions (`completion()` is 1,225
  lines with CC 214, and 23 functions exceed CC 100), 1,476 provider-string comparisons (69-arm `if/elif`) and
  heavy within-file sync/async duplication. Per-KSLOC complexity density, cross-file duplication, `Any` usage and
  its CI and security gates are as good as or better than the alternatives. It is accreted, not careless, and it
  is by far the broadest.
* **Pydantic AI has the best engineering signals**: the lowest complex-function density (0.19 per KSLOC, nothing
  at CC ≥ 50), its own typed message parts with explicit cross-provider replay of thinking signatures and
  redacted thinking, one typed stream accumulator, 100% coverage gate, pyright strict and 2.7k committed cassettes.
  The direct API (`pydantic_ai.direct.model_request[_stream]`) is small (375 SLOC) but carries the 150 K-SLOC
  agent framework with it. The base install is the lightest of the four, though (17 packages, 27 MB, 0.6 s).
* **any-llm is the smallest and most readable** (24 K SLOC, official SDKs, zero provider string-branching, live
  integration tests against about 25 providers). Its OpenAI-shaped `completion()` is **lossy for reasoning
  state**: Anthropic `redacted_thinking` is dropped and multiple thinking blocks are merged under the last
  signature, while Bedrock Converse drops signatures entirely. That matters for Kiln's multi-turn tool use with
  thinking models. Its supply-chain hygiene is the weakest of the three serious options: no lockfile, and 12.5% of
  actions SHA-pinned.
* **Footprint**: LiteLLM installs 60 packages and 271 MB, and imports in 3.8 s warm (7.6 s cold), because the
  whole proxy ships in the SDK wheel. any-llm imports anthropic and openai eagerly (1.9 s, more than 4k modules,
  even with no extras). Pydantic AI-slim base takes 0.6 s and pays per provider only when that model module is
  imported.
* **Supply chain and CI**: all four now publish with PyPI Trusted Publishing and PEP 740 attestations. LiteLLM's
  post-incident posture is strong but opaque: the release pipeline lives in the separate `BerriAI/project-releaser`
  repo, the repo does not mention the March 1.82.7/1.82.8 compromise, and a second (cosign key) incident on
  21 Oct 2026 is referenced in SECURITY.md. Only `llm` runs its full suite on Windows. Kiln should expect to own
  Windows and macOS coverage whichever library it picks.

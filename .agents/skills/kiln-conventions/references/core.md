# Area reference: `libs/core` (the `kiln_ai` SDK)

`kiln_ai` is a library that third parties install. Code here runs inside someone else's process (the desktop app, kiln_server, a user's script or notebook), so the library rules (rules.md §F) apply with full force.

## Gotchas

### `Config` (`kiln_ai.utils.config.Config`)

- **Precedence: the stored value wins over the env var.** Each property is either in-memory (`ConfigProperty(in_memory=True)`) or file-backed. `Config.__getattr__` returns the stored value first (the in-memory value, or the value in `~/.kiln_ai/settings.yaml`), then the property's `env_var`, then its default. So a value saved in settings.yaml can't be overridden from the environment. This is the documented behaviour; don't change it in passing.
- **The file is read once.** `Config.__init__` loads settings.yaml into `_settings`, and reads never reload it. Edits by another process stay invisible to this one until it writes.
- **Assignment is disk I/O.** `Config.shared().foo = x` rewrites settings.yaml for a file-backed key (via `update_settings`) and only touches memory for an in-memory key. Prefer the explicit `save_setting(name, value)`.
- **Read-modify-write of lists and dicts isn't atomic.** `update_settings` locks one write, not the read before it. `projects = config.projects; projects.append(p); config.save_setting("projects", projects)` can lose a concurrent update.
- **`Config.shared()` is a lazy process singleton** (`Config._shared_instance`). The root `conftest.py` resets it before and after every test (`reset_config`) and points `Config.settings_path` at `tmp_path` (`use_temp_settings_dir`), so tests never touch the real file. Don't add new `patch("...Config.shared")` calls; pass the value in instead.
- **No new `Config.shared()` in `kiln_ai/`** (gate: `core-config-shared`). Credentials, base URLs, the autosave policy and the user id come in as parameters. `AdapterConfig.allow_saving` already exists for the autosave decision.

### The model list (`kiln_ai.adapters.ml_model_list`)

- **`built_in_models` is replaced at runtime.** `remote_config.refresh_model_list` swaps its contents in place (`built_in_models[:] = …`, under `refresh_lock`) from a background thread started by `refresh_model_list_background`. Treat the list as read-only, iterate it fresh each time, and never keep a reference to a slice or a filtered copy across calls. The embedding and reranker lists behave the same way.
- **`ModelName` is not the set of valid model names.** The remote list can add models whose names aren't members of the shipped `ModelName` enum, and `KilnModel.name` is a `str`. Compare against `KilnModel.name` strings; never validate or type user-provided model ids with `ModelName`. `ModelName` is fine for constants chosen at build time and inside the model list itself.
- **`built_in_providers` (`kiln_ai.adapters.ml_provider_list`) is not refreshed.** It is a tuple fixed at release. `serialize_config` publishes it as `provider_list` for agents outside Kiln, but `deserialize_config_data` does not load it. It is the one Python source of friendly provider names: `provider_name_from_id` reads it.
- `KILN_SKIP_REMOTE_MODEL_LIST=true` (`should_skip_remote_model_list`) turns the refresh off; the root `conftest.py` sets it for every test.

### Adapters are the hot path

- `BaseAdapter` and `LiteLlmAdapter` are the core run loop; a process may run hundreds of them concurrently. No blocking I/O, no per-call file reads, no per-call client construction. Read files once and pass the result in.
- `resolve_ollama_model_variant`, and so `get_litellm_provider_info`, reads only the installed-tag cache in `ollama_tools` and returns the primary model ID when nothing is cached. Async code that builds an Ollama model ID must `await ensure_ollama_tags_fresh(provider.name)` first, or an install that has only an alias tag silently gets the wrong ID.
- Each test starts with an empty installed-tag cache: the root `conftest.py` swaps in a new `OllamaTagCache` (`fresh_ollama_tag_cache`). Tests under `kiln_ai/adapters/` fake the Ollama server with the `ollama_api` and `ollama_installed` fixtures in `adapters/conftest.py`; don't write another `respx` setup for `/api/tags`.

### Datamodel

- Validators and `default_factory` are pure (rules.md D14). Existing exceptions to know about: `KilnBaseModel.created_by` defaults through `Config.shared().user_id`, `Eval.upgrade_old_reference_answer_eval_config` loads child files inside a validator, and `KilnParentedModel.parent` loads from disk on attribute access. Don't add more; put migrations in an explicit load step or a `cli/commands` migration.
- On-disk back-compat ("legacy" fields upgraded on load) is normal and stays. Describe the stored shape in the comment, not the history (rules.md A1).
- **The model cache (`datamodel/model_cache.py`) is off in the library.** Hosts start it in their startup with `apply_model_cache_setting(disable=...)`, passing their `disable_model_cache` setting (see `server_desktop.md`): it calls `set_model_cache_enabled(True)`, or `ModelCache.shared().disable()` when the setting is true. `disable()` is one-way: a later `set_enabled(True)` or `set_model_cache_enabled(True)` leaves the cache off. Library code never turns it on, at import or anywhere else. With it on, a readonly load (`load_from_file(..., readonly=True)`, `task.runs(readonly=True)`, the id lookups with `readonly=True`) returns the one shared cached record, which raises `ReadOnlyMutationError` on assignment. A mutable load returns a copy. Before serving a record, the cache stats its file, and each sibling file the load read (a code tool's `tool.py`, a code judge's `scorer.py`), and drops the entry if the modified time, size or file id of any of them changed, or one of them is gone. `read_code_from_sibling_file` records each sibling it reads in the load context, just before the read, so a new model that reads a file beside its `.kiln` goes through that helper, or the cache serves stale content after that file changes.
- **Large fields load lazily on cached records.** A field that can be huge is marked `Annotated[..., LargeField()]`, and its class puts `LazyFieldsMixin` first in its bases (`lazy_fields.py`; a `KilnBaseModel` subclass that forgets raises `TypeError` at import, and `test_all_datamodel_markers_have_mixin` checks plain `BaseModel` classes). The cache keeps those values apart from the record and drops them first under memory pressure; reading one after that reads the file again: a blocking read wherever it happens, `async def` included. Code that needs only something small about a large field (a preview, a length, whether it is set) reads a `summary_value` of the class instead, so list endpoints never touch the disk. Add one with `@summary_value` when a new caller needs it.
- **Bulk readers load readonly.** A loop over many runs, eval runs or embeddings that doesn't edit them passes `readonly=True`. A mutable bulk load copies every record and reads every large field back from disk at once. A caller that edits a few records scans readonly and calls `mutable_copy()` on the ones it edits.
- **Readonly misses on one file share a parse.** When threads miss on the same file at once, the first parses it and the others wait for that load, up to `LOAD_WAIT_TIMEOUT_SECONDS` (5 s), then read the record it cached. So a file load inside a validator stays editable, as the existing ones are: a readonly load there can wait on a thread that is waiting on this one, and both stall until the timeout.
- **Tests run with the cache off**, the library default. A test that needs it takes the root `conftest.py` fixture `model_cache_enabled` (a fresh cache with a fixed 1 GiB budget, removed after the test). `evict_large_values` drops the cached large values, as memory pressure does, and `large_field_restores` counts the file re-reads.

### The SDK must not mutate its host

- Host-level setup is exposed as a function the app calls, never run at import. `kiln_ai.utils.logging.setup_litellm_logging` is the example: the desktop app calls it from its startup. Don't call it from library code.
- Existing violations to avoid copying: `pdf_utils` registers an `atexit` hook at import, `utils/env.temporary_env` writes `os.environ` for the whole process, and the `pytest11` entry point (`kiln_ai.tool_testing.plugin`) loads in every pytest run of any environment that installs `kiln-ai`.

## Where things go

| You are adding | It goes in |
|---|---|
| A persisted model (task, run, eval, config) | `datamodel/`, one domain per module. `datamodel/__init__.py` re-exports the public names. |
| A model-calling adapter or a change to the run loop | `adapters/model_adapters/` |
| An eval, fine-tune, RAG, chunker, extractor, embedding or reranker implementation | the matching folder under `adapters/` |
| A tool an agent can call | `tools/` (built-ins in `tools/built_in_tools/`) |
| A model or provider entry | `adapters/ml_model_list.py`, `ml_embedding_model_list.py`, `reranker_list.py` |
| A provider's friendly name, models.dev id, notes or tags | `adapters/ml_provider_list.py` (`built_in_providers`) |
| A tag for agent notes and tags, with its meaning | `adapters/model_agent_info.py` |
| A CLI command | `cli/commands/`, registered in `cli/cli.py` |
| A small, dependency-free helper | `utils/`, only if no domain module owns it (rules.md E19) |
| Test support | `test_*.py` or `conftest.py`. The `pytest_*.py` modules in the package predate this rule; don't add more. |

**Dependency direction.** `utils/` is the bottom layer: it must not import `adapters/`, `tools/` or `datamodel/`. `utils/litellm.py` and `utils/project_utils.py` break this today; don't add more, and put helpers that need those packages in the layer that owns them. `utils/test_import_layering.py` guards the datamodel import cycle. `tools/` and `adapters/` import each other through function-local imports; don't add new cycles.

**Adding a provider** touches all of these today (grep for `ModelProviderName.<name>` to find any others):

1. `ModelProviderName` in `datamodel/datamodel_enums.py`
2. the key and env-var properties in `Config.__init__` (`utils/config.py`)
3. `provider_warnings` in `adapters/provider_tools.py`
4. the provider's item in `built_in_providers` (`adapters/ml_provider_list.py`), in enum order. `provider_name_from_id` reads its friendly name, and `test_ml_provider_list.py` fails until it exists.
5. `lite_llm_core_config_for_provider` in `adapters/provider_tools.py`. Every case there reads `Config.shared().<key>`, so a new case FAILs `core-config-shared` (and `env-access` if it reads a base-URL env var). That is an H24 case: don't allowlist it; report it in your summary and the PR with the rule id, `path:line`, and "waits on provider config injection".
6. `get_litellm_provider_info` in `utils/litellm.py`
7. any provider branches in `LiteLlmAdapter.build_extra_body`
8. the model entries in `ml_model_list.py`

## Startup

`kiln_ai` has no process of its own. Its only entry point is the `kiln_ai` CLI (`kiln_ai.cli:app`, a Typer app built in `cli/cli.py`). Hosts (the desktop app, kiln_server, scripts) are responsible for process setup: they call `setup_litellm_logging` and `refresh_model_list_background` if they want them. Nothing in the library may do that setup at import.

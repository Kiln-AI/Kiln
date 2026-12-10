# Tools (MCP, Kiln task tools, code tools, OpenEnv), Skills and Project Memory

## Overview

Project-level capabilities that agents (run configs) can call. **Tool servers** (`ExternalToolServer`, `libs/core/kiln_ai/datamodel/external_tool_server.py`) come in three types, `remote_mcp` (HTTP URL + headers), `local_mcp` (command + args + env vars, run over stdio) and `kiln_task` (a "Kiln task as tool" or sub-agent: a task plus one of its run configs). **Code tools** (`CodeTool`, `libs/core/kiln_ai/datamodel/code_tool.py`) are user-authored Python `run(...)` functions. Their functional fields cannot change after create, and running new code needs per-session **code trust**. **OpenEnv servers** (`OpenEnvServer`, `libs/core/kiln_ai/datamodel/openenv.py`) are saved pointers to an already-running OpenEnv environment that serves tools and has named reset presets. **Skills** (`Skill`, `libs/core/kiln_ai/datamodel/skill.py`) are agentskills.io-style instruction bundles: `skill.kiln` plus a `SKILL.md` sidecar, with optional `references/` and `assets/` folders. They cannot be edited after create. **Memories** (`Memory`, `libs/core/kiln_ai/datamodel/memory.py`) are short notes for agents working on the project. On disk, everything sits under the project folder as `<relationship>/<id> - <name>/<type>.kiln`. The folders are `external_tool_servers/`, `code_tools/` (with the source in a sibling `tool.py`), `openenv_servers/`, `skills/` (sibling `SKILL.md`, `references/`, `assets/`) and `assistant_memory/<id>/memory.kiln`. Values of tool-server secrets never go into project files. They are stored in the user's `~/.kiln_ai/settings.yaml` under `mcp_secrets` as `"<server_id>::<key>"` (`Config` key `MCP_SECRETS_KEY`, marked `sensitive=True`).

Tool IDs used in run configs (`tools_config.tools`) and code-tool allowlists are listed below (`libs/core/kiln_ai/datamodel/tool_id.py`):
- `mcp::remote::<server_id>::<tool_name>`
- `mcp::local::<server_id>::<tool_name>`
- `kiln_task::<tool_server_id>`
- `kiln_tool::code::<code_tool_id>`
- `kiln_tool::openenv::<openenv_server_id>::<tool_name>`
- `kiln_tool::skill::<skill_id>`
- `kiln_tool::rag::<rag_config_id>`
- `kiln_tool::memory::<op>`
- built-ins such as `kiln_tool::add_numbers` and the sandbox-only `llm` and `llm_judge`.

## UI surface

| Page route | Purpose |
|---|---|
| `/tools/[project_id]` | Tools home. A table of search tools (RAG summary row), Kiln task tools (summary row), code tools, MCP servers, OpenEnv servers and the demo math tools, with status (Ready, Archived, Action Required = missing secrets). "Add Tools" button. |
| `/tools/[project_id]/add_tools` | Chooser. "Suggested Tools" carousel (Math demo, RAG, Kiln Task as Tool, Code Tool, plus pre-made local MCP templates: Linux Sandbox `uvx kilntainers`, Firecrawl `npx -y firecrawl-mcp` with secret `FIRECRAWL_API_KEY`, Pydantic Run Python `deno run …`, Anthropic Memory `npx -y @modelcontextprotocol/server-memory`), and a "Custom Tools" list (RAG, Kiln Task, Code Tool, Remote MCP, Local MCP, OpenEnv). |
| `/tools/[project_id]/add_tools/remote_mcp` | Form: name, description, server URL, list of headers (key, value, Secret/Not Secret). No OAuth flow. |
| `/tools/[project_id]/add_tools/local_mcp` | Form: name, description, command, arguments (one whitespace-split string), list of env vars (key, value, Secret/Not Secret). Shows install instructions when opened from a template. |
| `/tools/[project_id]/add_tools/kiln_task` | Form: task (or "New Kiln Task", which goes to `/settings/create_task/{project_id}`), saved run config (Kiln-agent configs only, plus "create new" dialog), tool name, tool description. Accepts `?name=&description=&task_id=&run_config_id=` to pre-fill (Clone). |
| `/tools/[project_id]/add_tools/code_tool` | Two-step wizard. Step 1 (Define): display name, tool name (function), description, parameters (structured schema or plain text). Step 2 (Code & Test): code editor, Examples dialog, timeout, tool allowlist, test panel, "Create Code Tool". |
| `/tools/[project_id]/add_tools/openenv` | Form: name, description, URL. |
| `/tools/[project_id]/tool_servers/[tool_server_id]` | Detail for a remote or local MCP server. Properties, connection details, headers or env vars (secrets masked or flagged "Value missing"), Available Tools table with arguments. Per-tool menu: "Run Task with Tool" (dialog: run current task with tool access, or run tool directly) and "Create Task from Tool". Buttons: Edit, Archive/Unarchive. |
| `/tools/[project_id]/edit_tool_server/[tool_server_id]` | Edit form for remote or local MCP. Secret values show as `SECRET_VALUE` and must be re-entered. |
| `/tools/[project_id]/add_tool_to_task?tool_id=` | "Add MCP Tool As Run Config". Pick a compatible task, set the run config name, check "make default" if wanted. |
| `/tools/[project_id]/create_task_from_tool?tool_id=` | New task from an MCP tool's schemas. Task name and (under Advanced) instruction. |
| `/tools/[project_id]/kiln_task_tools` | List of Kiln task tools, with "Create New". |
| `/tools/[project_id]/kiln_task/[tool_server_id]` | Kiln task tool detail (tool, task, run config properties, input-transform modal). Buttons: Clone, Archive/Unarchive. **No Edit and no Delete.** |
| `/tools/[project_id]/code_tools/[code_tool_id]` | Code tool detail. Read-only code with Copy, properties, allowlist with links, test panel. Buttons: Edit (display name only, plus Delete inside the dialog), Clone, Archive/Unarchive. |
| `/tools/[project_id]/openenv_servers/[openenv_server_id]` | OpenEnv detail. Properties, version, served tools, Environment Presets table (Add, Edit, Clone, Remove). Buttons: Edit (name, description, URL), Archive/Unarchive. **No Delete.** |
| `/settings/trust_code/[project_id]` | Code trust page: the trust question, or "trusted". |
| `/skills/[project_id]` | Skills list, newest first, archived rows dimmed. Row menu: Clone. "Add Skill" button. |
| `/skills/[project_id]/create` | Form: name (kebab-case, auto-normalized), description, instructions (body). Accepts `?from=optimize&task_id=` to redirect afterwards to run-config create with the skill pre-selected. |
| `/skills/[project_id]/[skill_id]` | Skill detail. ID, name, created, description, instructions. Buttons: open folder icon, Clone, Archive/Unarchive. **No file browser, no Edit, no Delete.** |
| `/skills/[project_id]/clone/[skill_id]` | Create form pre-filled with `copy-of-<name>`, the description and the body. |
| (none) | **Memory has no UI.** |

## Actions

### List the project's tools (tools home)
- **UI:** `/tools/[project_id]` loads the table on mount.
- **API:** these calls run in parallel:
  - `GET /api/projects/{project_id}/available_tool_servers` (tool_api). MCP: chat ✓. Assistant: allow.
  - `GET /api/demo_tools` (tool_api). MCP: chat ✓. Assistant: deny.
  - `GET /api/projects/{project_id}/search_tools` (tool_api). MCP: chat ✓. Assistant: allow.
  - `GET /api/projects/{project_id}/kiln_task_tools` (tool_api). MCP: chat ✓. Assistant: allow.
  - `GET /api/projects/{project_id}/code_tools` (code_tool_api). MCP: chat ✓ (also tuner_build and tuner_plan). Assistant: allow.
  - `GET /api/projects/{project_id}/openenv_servers` (openenv_server_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `project_id`.
- **Effects:** Read-only. `available_tool_servers` does not connect to servers. Its `missing_secrets` is computed from settings plus in-memory values. It lists all three server types, archived ones last.
- **Agent notes:** The UI hides `kiln_task` rows from the server list and summarizes them from `kiln_task_tools`. `kiln_task_tools` silently skips tools whose task no longer exists. A row whose `missing_secrets` is non-empty shows as "Action Required".
- **Skill coverage:** `references/knowledge/tools.md` ("Checking Tool State"), `references/knowledge/code_tools.md`, and the API docs `get_api_projects_project_id_available_tool_servers.md`, `get_api_projects_project_id_kiln_task_tools.md`, `get_api_projects_project_id_openenv_servers.md`. Coverage is partial: no knowledge doc describes the OpenEnv list.

### List every tool callable by agents (tool picker catalog)
- **UI:** Not on these pages directly. The `load_available_tools` store in `lib/stores.ts` feeds every tool picker (run config, code tool allowlist) and the allowlist name resolution on code tool detail.
- **API:** `GET /api/projects/{project_id}/available_tools` (tool_api). MCP: chat ✓ (also tuner_build, tuner_plan, tuner_review). Assistant: allow.
- **Inputs:** `project_id`.
- **Effects:** Returns `ToolSetApiDescription[]`, each with `type` (one of `sandbox_code`, `search`, `kiln_task`, `mcp`, `openenv`, `skill`, `demo`, `code`), `set_name`, and `tools[{id, name, description, function_name}]`. **This call connects to every non-archived MCP server** (it spawns local MCP processes and makes network calls to remote ones) and asks each non-archived OpenEnv server for its tools in parallel (5 s timeout). Servers that fail are silently dropped. Archived items are excluded.
- **Agent notes:** The `sandbox_code` set (`llm`, `llm_judge`) only works inside code tool or code eval allowlists, never in agent run configs. The UI offers `llm_judge` only in code evals (`lib/stores/tools_store.ts` `is_tool_selectable_in_context`). The demo set appears only when demo tools are enabled. `kiln_tool::call_kiln_api` is intentionally not listed. The UI caches the result per project and drops the cache (`uncache_available_tools`) after any tool or skill mutation. An agent should simply re-fetch.
- **Skill coverage:** `references/knowledge/tools.md`, `references/levers/tool_config.md`, API doc `get_api_projects_project_id_available_tools.md`.

### Enable demo math tools
- **UI:** `/tools/[project_id]/add_tools`, "Math Tools Demo" card in the carousel.
- **API:** `POST /api/demo_tools?enable_demo_tools=true` (tool_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** Query param `enable_demo_tools` (bool, required).
- **Effects:** Sets the global app setting `enable_demo_tools` in `~/.kiln_ai/settings.yaml`. **The setting is not per project.** Afterwards `available_tools` lists `kiln_tool::add_numbers`, `subtract_numbers`, `multiply_numbers` and `divide_numbers`. Reversible.
- **Skill coverage:** `references/knowledge/tools.md` (demo tools section), `post_api_demo_tools.md`.

### Disable demo math tools
- **UI:** `/tools/[project_id]`, "Disable" link in the "Math Demo Tools" row.
- **API:** `POST /api/demo_tools?enable_demo_tools=false` (tool_api). MCP: chat ✓. Assistant: deny.
- **Effects:** Global setting, as above. Run configs that already reference demo tool IDs keep those IDs.
- **Skill coverage:** `references/knowledge/tools.md`.

### Connect a remote MCP server
- **UI:** `/tools/[project_id]/add_tools/remote_mcp`, "Connect" button.
- **API:** `POST /api/projects/{project_id}/connect_remote_mcp` (tool_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** Body `ExternalToolServerCreationRequest`:
  - `name` (required). `FilenameString`; the UI caps it at 120 characters.
  - `description` (optional). The UI sends `null` when empty.
  - `server_url` (required). Must be `http://` or `https://` with a host and no leading whitespace.
  - `headers` (dict of string to string, default `{}`). Each name must be an RFC token, each value must be non-empty, and neither may contain CR or LF.
  - `secret_header_keys` (list of strings, default `[]`). Must be names that are also in `headers`.
  - `is_archived` (**required**, bool; the UI sends `false`).
- **Effects:** Builds the server, then **validates connectivity with a live MCP `list_tools` call** (network). On success it writes `external_tool_servers/<id> - <name>/external_tool_server.kiln`. Secret header values are removed from `properties.headers` before the file is written and saved to `settings.yaml` under `mcp_secrets["<id>::<header>"]`. Returns the `ExternalToolServer`; its headers never include secret values. Reversible by archive or delete.
- **Preconditions:** The server must be reachable now. A failed connect saves nothing.
- **Agent notes:** UI client-side logic: rows whose key or value is blank after trim are dropped. `secret_header_keys` is built from rows marked Secret. There is **no OAuth or interactive auth**; auth is only through static headers. Tool IDs of the server's tools are built as `mcp::remote::<server_id>::<tool_name>`. Get the names from `GET .../tool_servers/{id}`.
- **Skill coverage:** `references/knowledge/tools.md` ("Wiring an MCP server", "Remote MCP — fields", secrets), `post_api_projects_project_id_connect_remote_mcp.md`.

### Connect a local MCP server (custom or from a pre-made template)
- **UI:** `/tools/[project_id]/add_tools/local_mcp`, "Connect" button. Templates on `/add_tools` pre-fill the form through navigation state.
- **API:** `POST /api/projects/{project_id}/connect_local_mcp` (tool_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** Body `LocalToolServerCreationRequest`:
  - `name` (required).
  - `description` (optional).
  - `command` (required, non-blank string).
  - `args` (list of strings).
  - `env_vars` (dict). Keys must match the POSIX pattern `^[A-Za-z_][A-Za-z0-9_]*$` (ASCII).
  - `secret_env_var_keys` (list).
  - `is_archived` (**required**).
- **Effects:** Clears the shell PATH cache, then **spawns the command as a subprocess** and runs MCP `list_tools` to validate it. Then it saves the file. Secret env values go to `settings.yaml` `mcp_secrets` and are kept out of the file. Any later list or get call on this server re-spawns the process.
- **Preconditions:** The command and its dependencies must be installed on the machine that runs Kiln (for example Node, Deno, uv, Docker for Linux Sandbox). A custom PATH can be set with `custom_mcp_path` in settings.
- **Agent notes:** UI client-side logic: the Arguments textarea is `args.trim().split(/\s+/)`, so **quoted arguments with spaces cannot be expressed in the UI**; the API accepts any list. Env rows that are blank after trim are dropped. The template definitions live only in the UI (`add_tools/+page.svelte` `sampleLocalMcpServers`); an agent must copy the command, args and env from there. Tool IDs: `mcp::local::<server_id>::<tool_name>`.
- **Skill coverage:** `references/knowledge/tools.md`. Partly stale: its demo list (Filesystem, Twelve Data, Github) does not match the UI templates (Linux Sandbox, Firecrawl, Pydantic Python, Anthropic Memory).

### Edit a remote MCP server (including re-entering secrets)
- **UI:** Detail page, "Edit", then `/tools/[project_id]/edit_tool_server/[id]` (remote form, "Connect" button).
- **API:**
  - `GET /api/projects/{project_id}/tool_servers/{tool_server_id}/config` to load the form (tool_api). MCP: chat ✓. Assistant: allow.
  - `PATCH /api/projects/{project_id}/edit_remote_mcp/{tool_server_id}` (tool_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** The same full body as connect. **The body replaces everything**: name, description and all properties.
- **Effects:** Re-validates connectivity live, then saves. 400 if the server is not `remote_mcp`. New secret values overwrite `mcp_secrets`. Note that this handler mutates the cached object before validating (`tool_api.py` `edit_remote_mcp`), unlike the local edit, which works on a deep copy.
- **Agent notes:** The UI pre-fills secret rows with the literal `SECRET_VALUE` and **refuses to submit until every secret is re-typed**. At the API level, a key listed in `secret_header_keys` with no value in `headers` keeps the stored secret, because `retrieve_secrets` falls back to `mcp_secrets["<id>::<key>"]`. An agent can therefore edit non-secret fields without knowing the secrets. This is also how a teammate who synced a project fills in a missing secret: send the key in both `secret_header_keys` and `headers`.
- **Skill coverage:** `references/knowledge/tools.md` (step 5, "Iterate"), `patch_api_projects_project_id_edit_remote_mcp_tool_server_id.md`. The "keep stored secret by omission" behavior is not documented.

### Edit a local MCP server (including re-entering secrets)
- **UI:** `/tools/[project_id]/edit_tool_server/[id]` (local form, "Save" button).
- **API:**
  - `GET .../tool_servers/{id}/config` to load the form.
  - `PATCH /api/projects/{project_id}/edit_local_mcp/{tool_server_id}` (tool_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** The same full body as connect-local.
- **Effects:** Works on a deep copy. Clears the PATH cache, re-spawns the process to validate, then saves. 400 if the server is not `local_mcp`.
- **Agent notes:** Same `SECRET_VALUE` UI rule and the same API-level secret fallback as the remote edit. Args are space-split in the UI.
- **Skill coverage:** `references/knowledge/tools.md`, `patch_api_projects_project_id_edit_local_mcp_tool_server_id.md`.

### View an MCP tool server and its live tools
- **UI:** `/tools/[project_id]/tool_servers/[id]`, on load.
- **API:**
  - `GET /api/projects/{project_id}/tool_servers/{tool_server_id}` (tool_api). MCP: chat ✓. Assistant: allow.
  - If that fails, the page falls back to `GET .../tool_servers/{id}/config` (no connect).
- **Effects:** If secrets are missing, returns `missing_secrets` and an empty `available_tools` without connecting. Otherwise it **connects** (spawns or makes a network call) and returns `available_tools[{name, description, inputSchema, outputSchema}]`. On MCP failure it returns 503 with a detail that includes the command or URL and up to 4 KB of the server's stderr. For `kiln_task` servers it returns one synthetic tool built from the task's input schema.
- **Agent notes:** `properties` never contains secret values. Secret keys are listed in `secret_header_keys` or `secret_env_var_keys`. The UI shows those values as `●●●●●●`, or "Value missing" with a link to the edit page.
- **Skill coverage:** `references/knowledge/tools.md` says that `/config` returns `available_tools[]`. **That is wrong**: `/config` always returns an empty `available_tools` (`tool_api.py` `get_tool_server_config`). The live list comes from `GET .../tool_servers/{id}`.

### Archive or unarchive an MCP tool server
- **UI:** `/tools/[project_id]/tool_servers/[id]`, "Archive"/"Unarchive" button (remote and local only).
- **API:** `POST /api/projects/{project_id}/tool_servers/{tool_server_id}/archive` (tool_api). MCP: chat ✓. Assistant: deny. The UI then re-fetches the server and `available_tools`.
- **Inputs:** `{is_archived: bool}`.
- **Effects:** Sets `properties.is_archived` and saves. The server's tools drop out of `available_tools` and pickers. Fully reversible.
- **Agent notes:** The endpoint accepts any server type, including `kiln_task`, but the UI uses PATCH `edit_kiln_task_tool` for those.
- **Skill coverage:** `references/knowledge/tools.md` (API table only), `post_api_projects_project_id_tool_servers_tool_server_id_archive.md`.

### Delete a tool server (any type)
- **UI:** None. No delete control exists for MCP or Kiln-task tool servers.
- **API:** `DELETE /api/projects/{project_id}/tool_servers/{tool_server_id}` (tool_api). MCP: chat ✓. Assistant: deny.
- **Effects:** Removes the server's `mcp_secrets` entries from `settings.yaml`, then deletes its folder. **Permanent.** It does not check for references: run configs, code-tool allowlists and Kiln task tools that use its tool IDs will fail at runtime.
- **Skill coverage:** API docs only (`delete_api_projects_project_id_tool_servers_tool_server_id.md`, listed in the `tools.md` table).

### Run the current task with an MCP tool attached
- **UI:** Tool server detail, a tool row's menu "Run Task with Tool", then the dialog card "Run Current Task with Tool Access". This navigates to `/run?tool_id=<id>` and pre-selects the tool on the Run page.
- **API:** None at click time. This is navigation only; the run itself belongs to the Run/run-config area.
- **Agent notes:** The UI builds the ID itself: `mcp::${type==="remote_mcp"?"remote":"local"}::<server_id>::<tool_name>`. The agent equivalent is to create a run config whose `tools_config.tools` includes that ID.
- **Skill coverage:** `references/knowledge/tools.md` ("Tool IDs", deep link `/run?tool_id=`), `references/knowledge/model_create_configs.md`.

### Add an MCP tool to an existing task as a direct (MCP) run config
- **UI:** Tool server detail, tool menu "Run Task with Tool", then "Run Tool Directly". This opens `/tools/[project_id]/add_tool_to_task?tool_id=…` with a task select, "Save", and a "Make default" option.
- **API:** in order:
  1. `GET /api/projects/{project_id}/tasks_compatible_with_tool?tool_id=` (run_config_api). MCP: chat ✓. Assistant: allow.
  2. If the tool is not cached, `GET /api/projects/{project_id}/tool_servers/{tool_server_id}` to get the name and schemas.
  3. `POST /api/projects/{project_id}/tasks/{task_id}/mcp_run_config` (run_config_api). MCP: chat ✓. Assistant: allow.
  4. If "make default" is checked, `PATCH /api/projects/{project_id}/tasks/{task_id}` with `{default_run_config_id}` (task_api). MCP: chat ✓. Assistant: approval("Allow agent to edit task? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `mcp_run_config` body:
  - `tool_id` (required; must be an MCP tool ID).
  - `name` (optional). The UI pre-fills `MCP <tool_name> - <memorable name>`; the server uses the same default when the field is omitted.
  - `description` (optional).
  - `provenance` (optional).
- **Effects:** The compatibility check and the create both connect to the MCP server. The task's input and output schemas must match the tool's (`_schemas_compatible`: the same keys, required fields present, `additionalProperties` ignored). A plaintext task needs a tool with exactly one string input. Writes a `TaskRunConfig` with `McpRunConfigProperties`.
- **Agent notes:** The UI disables Save when no task is compatible and links to "create task from tool". It parses the server ID from `tool_id.split("::")[2]` and the tool name from `parts.slice(3).join("::")`.
- **Skill coverage:** `references/knowledge/tools.md` ("Connecting an existing external agent via MCP", option 3), API docs.

### Create a new task from an MCP tool
- **UI:** Tool server detail, tool menu "Create Task from Tool", then `/tools/[project_id]/create_task_from_tool?tool_id=…`, "Create Task".
- **API:**
  - If not cached, `GET .../tool_servers/{tool_server_id}`.
  - `POST /api/projects/{project_id}/create_task_from_tool` (run_config_api). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `tool_id` (MCP tool ID).
  - `task_name` (required in the UI). The server sanitizes it and falls back to a memorable name if the result is empty.
  - `instruction` (required, min length 1). The UI defaults it to the tool's description.
  - `provenance` (optional; `derived_from_ids` must be empty, otherwise 400).
- **Effects:** Connects to the server. Creates a Task whose input schema comes from the tool (plaintext when the tool has a single string field) and whose output schema comes from the tool's `outputSchema` (if any). Creates an MCP run config `MCP <tool> - <name>` and sets it as the task's `default_run_config_id`. Rolls back on failure. The UI then sets `ui_state.current_task_id` and goes to `/run`.
- **Skill coverage:** `references/knowledge/tools.md`, `post_api_projects_project_id_create_task_from_tool.md`.

### List Kiln task tools
- **UI:** `/tools/[project_id]/kiln_task_tools` (table; click a row for detail; "Create New").
- **API:** `GET /api/projects/{project_id}/kiln_task_tools` (tool_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Read-only. Returns `tool_server_id`, `tool_name`, `tool_description`, `task_id`, `task_name`, `task_description`, `is_archived` and `created_at` for each tool. Tools whose task is missing are skipped.
- **Skill coverage:** `references/knowledge/subagents.md`.

### Create a Kiln task tool (sub-agent)
- **UI:** `/tools/[project_id]/add_tools/kiln_task`, "Add" button. Also reachable from the run config tools selector's "create Kiln task tool" shortcut.
- **API:**
  - `GET /api/projects/{project_id}/tasks` (task_api). MCP: chat ✓. Assistant: allow.
  - Run configs come from the run-config store.
  - Optionally, `POST /api/projects/{project_id}/tasks/{task_id}/run_configs` from the "create new run config" dialog.
  - `POST /api/projects/{project_id}/kiln_task_tool` (tool_api). MCP: chat ✓. Assistant: approval("Register a Kiln task as a tool (also called a sub-agent), making it callable by other agents and run configs.").
- **Inputs:** `{name, description, task_id, run_config_id, is_archived}`. All fields are required.
  - `name` is the tool name: snake_case `^[a-z0-9_]+$`, starts with a letter, no leading, trailing or double underscores, under 64 characters. It must also be a valid filename.
  - `description` must be 128 characters or less (datamodel check). The UI gives the textarea no cap.
  - `run_config_id` must belong to `task_id` (otherwise 400 "Run config not found for the specified task.").
- **Effects:** Saves an `ExternalToolServer` of type `kiln_task`. Its tool ID is `kiln_task::<tool_server_id>`. No network calls.
- **Agent notes:** UI client-side defaults and filters:
  - The default tool name is `to_snake_case(task.name)`.
  - The run-config dropdown shows only `kiln_agent` run configs (`isKilnAgentRunConfig`). The backend does not enforce this.
  - The UI requires a non-blank description.
  - Duplicate tool names across Kiln task tools are not checked by the server.
  - The UI's POST does not check the returned error (`add_kiln_task_tool.svelte`), so failures can look like success. An agent should check the response.
- **Skill coverage:** `references/knowledge/subagents.md` (5-step workflow), `references/levers/sub_agent.md`, `post_api_projects_project_id_kiln_task_tool.md`. The 128-character description limit is not stated in the knowledge docs.

### View a Kiln task tool
- **UI:** `/tools/[project_id]/kiln_task/[id]`.
- **API:**
  - `GET .../tool_servers/{tool_server_id}`.
  - `GET /api/projects/{project_id}/tasks/{task_id}`.
  - The task's prompts and run configs, available models and model info, and `available_tools` (to render run config properties).
- **Effects:** Read-only. The `available_tools` entry is the tool definition built from the task's input schema (plaintext tasks get a single string parameter).
- **Skill coverage:** `references/knowledge/subagents.md` (deep links).

### Clone a Kiln task tool
- **UI:** Kiln task tool detail, "Clone". This navigates to `/add_tools/kiln_task?name=&description=&task_id=&run_config_id=`.
- **API:** None at click time. Saving the form performs `POST .../kiln_task_tool`, as above.
- **Agent notes:** Equivalent to POSTing a new body built from the existing `properties`.
- **Skill coverage:** none (the subagents doc covers create only).

### Archive or unarchive a Kiln task tool
- **UI:** Kiln task tool detail, "Archive"/"Unarchive".
- **API:** `PATCH /api/projects/{project_id}/edit_kiln_task_tool/{tool_server_id}` (tool_api). MCP: chat ✓. Assistant: approval("Edit a Kiln task tool (also called a sub-agent), including its name, description, underlying task, or run config."). The UI then re-fetches the server and `available_tools`.
- **Inputs:** The full body `{name, description, task_id, run_config_id, is_archived}`, copied from the current `properties` with only `is_archived` flipped.
- **Effects:** Rewrites properties. Archived tools drop out of `available_tools`.
- **Agent notes:** `POST .../tool_servers/{id}/archive` with `{is_archived}` also works and is simpler, but its Assistant policy is deny. The UI PATCH does not check the error.
- **Skill coverage:** `references/knowledge/subagents.md` (step 5, PATCH gate).

### Edit a Kiln task tool (name, description, task, run config)
- **UI:** None. The detail page has no Edit button; the UI uses this route only for archive.
- **API:** `PATCH /api/projects/{project_id}/edit_kiln_task_tool/{tool_server_id}` (tool_api). MCP: chat ✓. Assistant: approval(see above).
- **Inputs:** The full body, with the same validation as create.
- **Effects:** Re-validates that the run config belongs to the task. Overwrites name, description and properties in place. 400 if the server is not `kiln_task`. The tool ID does not change, so run configs that reference it pick up the new behavior.
- **Skill coverage:** `references/knowledge/subagents.md`, `patch_api_projects_project_id_edit_kiln_task_tool_tool_server_id.md`.

### List code tools
- **UI:** Tools home table rows.
- **API:** `GET /api/projects/{project_id}/code_tools` (code_tool_api). MCP: chat ✓ (also tuner_build and tuner_plan). Assistant: allow.
- **Effects:** Read-only. Unarchived tools come first, then by `created_at`. Each item includes the full code.
- **Skill coverage:** `references/knowledge/code_tools.md`, `get_api_projects_project_id_code_tools.md`.

### Check code trust for a project
- **UI:** `/settings/trust_code/[project_id]` on load (`trust_code.ts` `load_trust_code`). The code-tool create and test buttons do not pre-check; they react to `not_trusted`.
- **API:**
  - `GET /api/projects/{project_id}` (project_api).
  - `GET /api/projects/{project_id}/add_code_trust` (eval_api). MCP: chat ✓. Assistant: deny.
- **Effects:** Returns `{trusted: bool}`. Trust is an **in-memory set of project paths** (`libs/core/kiln_ai/adapters/eval/v2_eval_code_eval.py` `_trusted_projects`). It is **cleared when Kiln restarts**.
- **Skill coverage:** `references/knowledge/code_tools.md` (step 1), `references/client_guidance/chat/using_kiln_from_chat.md` (code trust rule), `get_api_projects_project_id_add_code_trust.md`.

### Grant code trust for a project
- **UI:** `/settings/trust_code/[project_id]` trust button, or the "Trust Code and Project?" dialog ("Run — I Trust This Code") that opens when create or test returns `not_trusted`.
- **API:** `POST /api/projects/{project_id}/add_code_trust` (eval_api). **MCP: ✗ (not exposed; roles empty)**. Assistant: deny.
- **Effects:** Adds the project path to the in-memory trust set for this app session. After that, unsaved code can be saved or run. Saved code runs without trust.
- **Preconditions:** A human in the UI.
- **Agent notes:** By design an agent cannot grant trust. It must send the user to `http://localhost:8757/settings/trust_code/{project_id}`, then poll the GET.
- **Skill coverage:** `references/knowledge/code_tools.md`, `using_kiln_from_chat.md`.

### Test-run code tool code (dry run, nothing saved)
- **UI:** The test panel (`lib/components/code_tools/code_tool_test_panel.svelte`) on the create wizard's step 2 and on code tool detail. "Edit inputs" opens a dialog that builds params from the schema; then "Run Test" (cancellable).
- **API:** `POST /api/projects/{project_id}/test_code_tool` (code_tool_api). MCP: chat ✓. Assistant: approval("Allow agent to run Python code on your machine? It may call your tools, with side effects.").
- **Inputs:**
  - `tool_function_name` (required; must match `^[a-z][a-z0-9_]{0,63}$`).
  - `tool_description` (default `"test"`; the UI sends `|| "test"`).
  - `parameters_schema` (required; JSON Schema with an object root).
  - `code` (required).
  - `timeout_seconds` (default 60).
  - `tool_allowlist` (default `[]`).
  - `params` (required dict; validated against `parameters_schema`, 400 on mismatch).
- **Effects:** Validates the transient CodeTool (400 on bad syntax, missing `run`, a reserved-keyword parameter, a bad allowlist, or code over 2 MB). If the project is untrusted, returns `{not_trusted: true}` and runs nothing. Otherwise **executes the Python with no sandbox** (crash isolation and a timeout only). Nested allowlisted tool calls **run for real**, and so do any model calls (`llm`), which can cost money. Returns `result`, `error`, `traceback`, `stdout`, `stderr`, `tool_call_log[]` and `duration_ms`. Nothing is written.
- **Preconditions:** Code trust.
- **Agent notes:** The UI builds `params` from schema-driven input widgets, and only for fields the user filled in.
- **Skill coverage:** `references/knowledge/code_tools.md` (step 4), `references/knowledge/code_tool_authoring.md`, `post_api_projects_project_id_test_code_tool.md`.

### Create a code tool
- **UI:** `/tools/[project_id]/add_tools/code_tool`. Step 1 "Continue", then step 2 "Create Code Tool". If the code was not tested since the last edit, a "Save Without Testing?" dialog appears ("Save Anyway"). If the response is `not_trusted`, the trust dialog opens and the create retries after the grant.
- **API:** `POST /api/projects/{project_id}/code_tools` (code_tool_api). MCP: chat ✓. Assistant: approval("Allow agent to create and save a code tool (Python that runs on your machine)?").
- **Inputs:** `CodeToolCreateRequest`:
  - `name` (required, FilenameString).
  - `description` (optional; **the UI never sends it**).
  - `tool_function_name` (required; `^[a-z][a-z0-9_]{0,63}$`).
  - `tool_description` (required, min length 1).
  - `parameters_schema` (required object schema; parameter names must not be Python keywords).
  - `code` (required; must define a module-level `def run` or `async def run`; must compile; at most 2 MB in UTF-8).
  - `timeout_seconds` (int ≥ 1, default 60).
  - `tool_allowlist` (`ToolId[]`). No skill or `kiln_unmanaged` IDs, no duplicates. Function names must be unique across non-MCP tools. At most one OpenEnv server may be reached (`single_openenv_server_id`).
  - `provenance` (optional).
- **Effects:** If untrusted, returns `{not_trusted: true}` and saves nothing. Otherwise writes `code_tools/<id> - <name>/code_tool.kiln` plus `tool.py`. The tool ID is `kiln_tool::code::<id>`. The functional fields can never change afterwards.
- **Preconditions:** Code trust. The allowlisted tools must exist.
- **Agent notes:** UI client-side logic an agent must replicate:
  - **Plain-text parameter mode** sends the fixed schema `{"type":"object","properties":{"input":{"type":"string","title":"input","description":"Plain text input passed to the tool."}},"required":[],"additionalProperties":false}` (`lib/utils/code_tool_helpers.ts` `plainTextParamsSchema`).
  - An empty structured schema becomes `{type:object, properties:{}, required:[], additionalProperties:false}`.
  - The starter code is generated from the schema (`generateCodeToolPlaceholder`).
  - Adding an allowlisted tool prepends `from kiln import tools, async_tools` plus a usage comment when that import is missing.
  - The UI **always stamps** `provenance: {origin:"human"}`, or `{origin:"human", derived_from_ids:[<source_id>]}` for a clone.
  - The allowlist picker hides `llm_judge` (code-eval only).
  - The test-before-save gate exists only in the UI.
- **Skill coverage:** `references/knowledge/code_tools.md`, `references/knowledge/code_tool_authoring.md`, `references/levers/new_tool.md`, `references/knowledge/code_tool_wrappers/*`, `post_api_projects_project_id_code_tools.md`.

### View a code tool
- **UI:** `/tools/[project_id]/code_tools/[id]`. Read-only code editor, "Copy" code button (clipboard, client-only), properties, an allowlist table that resolves IDs to names and links through `available_tools`, and the test panel.
- **API:** `GET /api/projects/{project_id}/code_tools/{code_tool_id}` (code_tool_api). MCP: chat ✓ (also tuner roles). Assistant: allow. Also `GET .../available_tools`.
- **Effects:** Read-only.
- **Skill coverage:** `references/knowledge/code_tools.md`, `get_api_projects_project_id_code_tools_code_tool_id.md`.

### Rename a code tool or edit its notes
- **UI:** Code tool detail, "Edit" dialog (`EditDialog`). **Only "Display Name" (`name`) is editable.**
- **API:** `PATCH /api/projects/{project_id}/code_tools/{code_tool_id}` (code_tool_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `{name?, description?}`. Other fields are rejected (`extra="forbid"`, 422).
- **Effects:** Updates the metadata in place. The tool ID is unchanged. `description` (user notes, never shown to models) can be set only through the API.
- **Skill coverage:** `references/knowledge/code_tools.md` ("The code is fixed once created"), `patch_api_projects_project_id_code_tools_code_tool_id.md`.

### Clone a code tool (the only way to change its code)
- **UI:** Code tool detail, "Clone". This opens the create wizard pre-filled through navigation state: name `"<name> (copy)"`, tool name `<fn>_copy` (or the same name if the source is archived), plus description, schema, code, timeout and allowlist.
- **API:** None at click time. Saving performs `POST .../code_tools` with `provenance.derived_from_ids=[source_id]`.
- **Agent notes:** Run configs that reference the old ID are not updated. An agent must create new run configs with the new `kiln_tool::code::<id>`. Two tools with the same `tool_function_name` cannot share a run config or an allowlist.
- **Skill coverage:** `references/knowledge/code_tools.md` (step 7, "Iterate"), `references/levers/new_tool.md`.

### Archive or unarchive a code tool
- **UI:** Code tool detail, "Archive"/"Unarchive".
- **API:** `POST /api/projects/{project_id}/code_tools/{code_tool_id}/archive` (code_tool_api). MCP: chat ✓ (also tuner_build). Assistant: allow. The UI then re-fetches `available_tools`.
- **Inputs:** `{archived: bool}`. **The field name is `archived`, not `is_archived`.**
- **Effects:** Hides the tool from pickers. It still resolves where it is already referenced. Reversible.
- **Skill coverage:** `references/knowledge/code_tools.md`, `post_api_projects_project_id_code_tools_code_tool_id_archive.md`.

### Delete a code tool
- **UI:** Code tool detail, "Edit" dialog, Delete (confirm). Uses `lib/ui/delete_dialog.svelte` (fetch DELETE).
- **API:** `DELETE /api/projects/{project_id}/code_tools/{code_tool_id}` (code_tool_api). MCP: chat ✓. Assistant: deny.
- **Effects:** Deletes the folder (`.kiln` and `tool.py`). **Permanent.** It does not check for references: run configs and allowlists that use the ID will break.
- **Skill coverage:** API doc only (`delete_api_projects_project_id_code_tools_code_tool_id.md`).

### Connect an OpenEnv server
- **UI:** `/tools/[project_id]/add_tools/openenv`, "Connect" button.
- **API:** `POST /api/projects/{project_id}/openenv_servers` (openenv_server_api). MCP: chat ✓. Assistant: approval("Allow agent to create an OpenEnv server? Evals run in it will send their data to its URL.").
- **Inputs:** `extra="forbid"`.
  - `name` (FilenameString, required; the UI caps it at 120 characters).
  - `description` (optional; the UI sends `null` when empty).
  - `url` (optional at the API level and required in the UI; `http(s)://` with a host; the UI trims it).
  - `named_reset_kwargs[{name, description?, reset_kwargs: object}]` (default `[]`; names unique, 1 to 120 characters).
- **Effects:** If `url` is set, **contacts the server** (`check_reachable`) and returns 502 if it does not answer. A field error returns 400 with a friendly message. Writes `openenv_servers/<id> - <name>/openenv_server.kiln`. Kiln never starts the environment. Tool IDs are `kiln_tool::openenv::<server_id>::<tool_name>`.
- **Preconditions:** A running OpenEnv server. For evals, its `max_concurrent_envs` should be at least 25 (see `openenv.py` docstring).
- **Skill coverage:** API docs only (`openenv_servers_api_list.md`, `post_api_projects_project_id_openenv_servers.md`). [NO-SKILL] for the workflow.

### View an OpenEnv server (properties, served tools, version)
- **UI:** `/tools/[project_id]/openenv_servers/[id]`, on load.
- **API:** these calls run in parallel (all openenv_server_api, MCP: chat ✓, Assistant: allow):
  - `GET /api/projects/{project_id}/openenv_servers/{openenv_server_id}`
  - `GET .../openenv_servers/{id}/tools`
  - `GET .../openenv_servers/{id}/version`
- **Effects:** `tools` and `version` **contact the server fresh** (502 on failure). `tools` returns 400 if the server has no URL. `tools` returns `[{tool_id, name, description, input_schema}]`, with `tool_id` ready to use in run configs.
- **Skill coverage:** API docs only.

### Edit an OpenEnv server's name, description or URL
- **UI:** OpenEnv detail, "Edit" dialog, "Save".
- **API:** `PATCH /api/projects/{project_id}/openenv_servers/{openenv_server_id}` (openenv_server_api). MCP: chat ✓. Assistant: approval("Allow agent to update an OpenEnv server? Changing its URL changes where evals run in it send their data.").
- **Inputs:** A partial body. Only the fields sent are changed. The UI sends `{name, description||null, url.trim()}`.
- **Effects:** Applies the changes to a deep copy. A **new** URL is saved only if the server answers there (502 otherwise). The page re-reads tools and version only when the URL changed.
- **Skill coverage:** API docs only.

### Add, edit, clone or remove an Environment Preset (named reset kwargs)
- **UI:** OpenEnv detail, "Environment Presets" table, "Add" button, and the row menu "Edit" / "Clone" / "Remove". The preset dialog has name, description and Reset Arguments, edited either as raw JSON or as a form generated from the server's reset schema.
- **API:**
  - `GET .../openenv_servers/{id}/reset_schema` (openenv_server_api, contacts the server; MCP: chat ✓; Assistant: allow), used to build the form. Falls back to raw JSON when it fails or returns null.
  - `PATCH /api/projects/{project_id}/openenv_servers/{openenv_server_id}` with `{named_reset_kwargs: [...]}`. MCP: chat ✓. Assistant: approval (same as the edit).
- **Inputs:** **The whole list replaces the stored one.** Each item is `{name (unique, trimmed, 1–120 chars), description|null, reset_kwargs: JSON object}`. The first item is the default.
- **Effects:** Saves the list. Runs select a preset by name under Advanced Options on the run page. A run records the kwargs it used, not the name.
- **Agent notes:** UI client-side logic (`openenv_server_detail.ts`):
  - Edit replaces the item at its index; Add appends.
  - Clone appends a copy named `"<name> (copy)"`.
  - Remove filters by name.
  - Empty Reset Arguments text means `{}`.
  - Saves are serialized so that two saves cannot clobber each other.
  - An agent must GET the server, modify the list, and PATCH the full list.
- **Skill coverage:** API docs only.

### Archive or unarchive an OpenEnv server
- **UI:** OpenEnv detail, "Archive"/"Unarchive".
- **API:** `POST /api/projects/{project_id}/openenv_servers/{openenv_server_id}/archive` (openenv_server_api). MCP: chat ✓. Assistant: approval("Allow agent to archive or unarchive an OpenEnv server?"). The UI then re-fetches `available_tools`.
- **Inputs:** `{is_archived}`.
- **Effects:** The server's tools disappear from pickers and `available_tools`. Existing run configs still run. Reversible.
- **Skill coverage:** API docs only.

### Delete an OpenEnv server
- **UI:** None.
- **API:** `DELETE /api/projects/{project_id}/openenv_servers/{openenv_server_id}` (openenv_server_api). MCP: chat ✓. Assistant: approval("Allow agent to delete an OpenEnv server?").
- **Effects:** Returns 409 if any task's eval input has `openenv_reset.openenv_server_id` equal to this ID. Otherwise deletes the record permanently. Traces keep their own copy of each episode.
- **Skill coverage:** API docs only.

### Get an OpenEnv server's reset-arguments brief (planner text)
- **UI:** Not on the tools pages. The spec/eval builder uses it (`routes/(app)/specs/.../builder/+page.svelte`).
- **API:** `GET /api/projects/{project_id}/openenv_servers/{openenv_server_id}/reset_arguments_brief` (openenv_server_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Contacts the server. Returns `{brief: string|null}`.
- **Skill coverage:** API docs only.

### Resolve which OpenEnv server a set of tool IDs reaches
- **UI:** Not on the tools pages. The run page and the spec builder use it, through `lookup_run_openenv_server`.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/run_openenv_server` (openenv_server_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `{tool_ids: ToolId[]}`.
- **Effects:** Pure computation; contacts no server. Returns `{openenv_server|null, error|null}`. `error` is set when the tools reach more than one environment (directly, through code tools, or through Kiln task tools).
- **Skill coverage:** API docs only.

### Get a tool's model-facing definition
- **UI:** None in this area.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/tools/{tool_id}/definition` (tool_api). MCP: chat ✓ (also tuner roles). Assistant: allow.
- **Effects:** Instantiates the tool (MCP tools connect) and returns `{tool_id, function_name, description, parameters}`. Returns 404 on any failure.
- **Skill coverage:** `references/levers/tool_config.md`, `references/knowledge/tools.md` (API table).

### List skills
- **UI:** `/skills/[project_id]`, sorted newest first on the client.
- **API:** `GET /api/projects/{project_id}/skills` (skill_api). MCP: chat ✓ (also tuner_build and tuner_plan). Assistant: allow.
- **Effects:** Read-only. Archived skills are included, with `is_archived`.
- **Skill coverage:** `references/knowledge/adding_skills.md`.

### Create a skill (name, description, body)
- **UI:** `/skills/[project_id]/create`, "Add" button.
- **API:** `POST /api/projects/{project_id}/skills` (skill_api). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `name`: kebab-case `^[a-z0-9-]+$`, starts with a letter, no leading, trailing or double hyphens, 64 characters or fewer, not `"skill"`.
  - `description`: 1 to 1024 characters.
  - `body`: at least 1 character.
  - `provenance` (optional).
- **Effects:** Writes `skills/<id> - <name>/skill.kiln` plus `SKILL.md` (frontmatter and body). The tool ID is `kiln_tool::skill::<id>`; the response does not include `tool_id`, so the agent must build it. No references or assets.
- **Agent notes:** UI client-side logic:
  - The name field auto-normalizes as you type (`normalize_skill_name`: lowercase, spaces and underscores become hyphens, other characters stripped, sliced to 64).
  - The UI always stamps `provenance {origin:"human"}`.
  - With `?from=optimize&task_id=`, the UI redirects to `/optimize/{project_id}/{task_id}/run_config/create?skill_id=kiln_tool::skill::<id>`.
  - Name uniqueness is not enforced by the server.
- **Skill coverage:** `references/knowledge/adding_skills.md`, `references/levers/skill.md`, `post_api_projects_project_id_skills.md`.

### Create a skill from a folder on the Kiln machine (with references and assets)
- **UI:** None.
- **API:** `POST /api/projects/{project_id}/skills/from_folder` (skill_api). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `folder_path`: an absolute path, 1 to 4096 characters, on the machine that runs Kiln.
  - `provenance?`. Its `derived_from_ids` must be existing skill IDs (otherwise 400).
- **Effects:** Reads the folder. The root `SKILL.md` must have front matter with exactly `name` and `description`, and a non-blank body. Optional `references/` and `assets/` hold nested UTF-8 text files, at most 4 MiB each and 25 MiB in total. Symlinks are refused. Invalid input returns 422 with a list of errors. Writes a new skill with copies of the files. Returns `SkillFromFolderResponse` including `tool_id`.
- **Skill coverage:** `references/knowledge/adding_skills.md` (workflow step 1, "Editing limitation"), `post_api_projects_project_id_skills_from_folder.md`.

### Create a skill from a bundle of files
- **UI:** None.
- **API:** `POST /api/projects/{project_id}/skills/from_bundle` (skill_api). MCP: chat ✓ (also tuner_build). Assistant: allow.
- **Inputs:**
  - `files`: a dict mapping relative path to UTF-8 content. It must include `SKILL.md`; other paths only under `references/` and `assets/`; no `.`, `..`, backslashes or control characters.
  - `provenance?`.
- **Effects:** Same validation and limits as from-folder. Writes a new skill. Returns `tool_id`.
- **Skill coverage:** `references/knowledge/adding_skills.md`, `post_api_projects_project_id_skills_from_bundle.md`.

### View a skill (metadata and SKILL.md)
- **UI:** `/skills/[project_id]/[skill_id]`.
- **API:** these calls run in parallel:
  - `GET /api/projects/{project_id}/skills/{skill_id}` (skill_api). MCP: chat ✓. Assistant: allow.
  - `GET /api/projects/{project_id}/skills/{skill_id}/content` (skill_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Read-only. `content` returns `{skill_md, body}` (empty strings if `SKILL.md` is missing).
- **Skill coverage:** `references/knowledge/adding_skills.md`, API docs.

### List and read a skill's files (references and assets)
- **UI:** None. The detail page shows no files.
- **API:**
  - `GET /api/projects/{project_id}/skills/{skill_id}/files` (skill_api). MCP: chat ✓. Assistant: allow.
  - `GET /api/projects/{project_id}/skills/{skill_id}/files/{path}` (text/plain). MCP: chat ✓. Assistant: allow.
- **Inputs:** `path` is `SKILL.md`, or a relative path under `references/` or `assets/`.
- **Effects:** Read-only. Returns 422 for unsafe paths or non-UTF-8 files and 404 for files that do not exist.
- **Skill coverage:** `references/knowledge/adding_skills.md` (lists the endpoints and the "edit a copy" flow).

### Clone a skill (the only way to change its content)
- **UI:** Skill detail "Clone", or the list row menu "Clone". Opens `/skills/[project_id]/clone/[skill_id]` pre-filled with `copy-of-<name>`, the description and the body. Submitting does `POST .../skills` with `provenance {origin:"human", derived_from_ids:[source_id]}`.
- **API:**
  - `GET .../skills/{skill_id}`
  - `GET .../skills/{skill_id}/content`
  - `POST /api/projects/{project_id}/skills`
- **Effects:** Creates a new skill with a new ID. The source skill is untouched.
- **Agent notes:** **The UI clone copies only SKILL.md and drops `references/` and `assets/`.** To keep the resources, an agent must read every file (`/files`, `/files/{path}`) and `POST .../skills/from_bundle`. Run configs keep the old `kiln_tool::skill::<id>` until new run configs are created.
- **Skill coverage:** `references/knowledge/adding_skills.md` ("Editing limitation").

### Archive or unarchive a skill
- **UI:** Skill detail, "Archive"/"Unarchive".
- **API:** `PATCH /api/projects/{project_id}/skills/{skill_id}` (skill_api). MCP: chat ✓ (also tuner_build). Assistant: approval("Allow agent to edit skill? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `{is_archived: bool}`. This is the only editable field.
- **Effects:** Archived skills are excluded from `available_tools`. Reversible.
- **Skill coverage:** `references/knowledge/adding_skills.md`, `patch_api_projects_project_id_skills_skill_id.md`.

### Open a skill's folder in the OS file browser
- **UI:** Skill detail, folder icon button.
- **API:** `POST /api/projects/{project_id}/skills/{skill_id}/open_enclosing_folder` (skill_api). **MCP: ✗ (not exposed; NO_MCP)**. Assistant: deny.
- **Effects:** Opens Finder or Explorer on the machine that runs Kiln. This is how a user edits references by hand (`references/docs/skills.md`, "Adding References").
- **Skill coverage:** `references/docs/skills.md`.

### Save a memory
- **UI:** None (no Memory UI anywhere in `app/web_ui`).
- **API:** `POST /api/projects/{project_id}/memories` (libs/server memory_api). MCP: chat ✓ (also tuner_build and tuner_plan). Assistant: allow. eval_data: `memory`.
- **Inputs:**
  - `overview` (required; trimmed; non-empty; no newlines; 280 characters or fewer).
  - `scope` (required; 255 characters or fewer; convention `project` or `task::<task_id>`, not validated).
  - `content` (optional; 4000 characters or fewer; blank becomes null).
  - `tags` (snake_case, no spaces).
- **Effects:** Writes `assistant_memory/<id>/memory.kiln` atomically. A role's unwritable tags are refused with 403. For the chat role, no tag restrictions are configured (`libs/server/kiln_server/access/roles.py`); the tuner roles have them.
- **Skill coverage:** `references/knowledge/memory.md`, `references/knowledge/memory_formats/*`, `post_api_projects_project_id_memories.md`.

### List or search memories
- **UI:** None.
- **API:** `GET /api/projects/{project_id}/memories` (memory_api). MCP: chat ✓ (also all tuner roles). Assistant: allow.
- **Inputs:**
  - `scope?` (exact match).
  - `tags?` (repeat the parameter; matching is AND).
  - `content_match?` (case-insensitive regex over overview and content; 422 if invalid or too expensive).
  - `limit` (default 50, at least 1).
  - `offset` (default 0).
- **Effects:** Read-only. Returns summaries newest first (`content_length` 0 means the overview is the whole memory) and truncation hints. Tags that are hidden for the role are excluded.
- **Skill coverage:** `references/knowledge/memory.md`.

### Get a memory summary
- **UI:** None.
- **API:** `GET /api/projects/{project_id}/memories/summary?scope=` (memory_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Read-only. Per scope: counts, the newest timestamp and tag cardinalities.
- **Skill coverage:** `references/knowledge/memory.md`.

### Get memories by ID
- **UI:** None.
- **API:** `GET /api/projects/{project_id}/memories/by_ids?ids=…&ids=…` (memory_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Returns the full records. Unknown IDs are omitted.
- **Skill coverage:** `references/knowledge/memory.md`.

### Update a memory
- **UI:** None.
- **API:** `PATCH /api/projects/{project_id}/memories/{memory_id}` (memory_api). MCP: chat ✓ (also tuner_build and tuner_plan). Assistant: allow.
- **Inputs:** Partial `{overview?, content?, tags?, scope?}`. Only the fields provided are changed. An explicit null clears `content` and `tags` and is rejected for `overview` and `scope`.
- **Effects:** Last writer wins. 404 if the memory is not found.
- **Skill coverage:** `references/knowledge/memory.md`.

### Delete a memory
- **UI:** None.
- **API:** `DELETE /api/projects/{project_id}/memories/{memory_id}` (memory_api). MCP: chat ✓ (chat and open only). Assistant: allow.
- **Effects:** **Hard delete**; there is no archive for memories. 404 if not found.
- **Agent notes:** The skill tells chat agents to ask the user before deleting.
- **Skill coverage:** `references/knowledge/memory.md`.

## API routes with no UI

| Route | What it does | MCP |
|---|---|---|
| `DELETE /api/projects/{project_id}/tool_servers/{tool_server_id}` | Deletes any tool server and its stored secrets | chat ✓ (Assistant deny) |
| `PATCH /api/projects/{project_id}/edit_kiln_task_tool/{tool_server_id}` (the full edit) | Changes a Kiln task tool's name, description, task or run config. The UI uses it only to flip `is_archived` | chat ✓ (approval) |
| `PATCH /api/projects/{project_id}/code_tools/{code_tool_id}` `description` field | Sets code tool user notes. The UI edits `name` only | chat ✓ |
| `GET /api/projects/{project_id}/tasks/{task_id}/tools/{tool_id}/definition` | The model-facing definition of any tool ID | chat ✓ |
| `DELETE /api/projects/{project_id}/openenv_servers/{openenv_server_id}` | Deletes an OpenEnv server (409 if eval inputs reference it) | chat ✓ (approval) |
| `GET /api/projects/{project_id}/openenv_servers/{id}/reset_arguments_brief` | Reset-args brief for planners (used only by the spec builder, not the tools pages) | chat ✓ |
| `POST /api/projects/{project_id}/skills/from_folder` | Creates a skill with references and assets from a local folder | chat ✓ |
| `POST /api/projects/{project_id}/skills/from_bundle` | Creates a skill with references and assets from supplied files | chat ✓ |
| `GET /api/projects/{project_id}/skills/{skill_id}/files` | Lists a skill's files and their sizes | chat ✓ |
| `GET /api/projects/{project_id}/skills/{skill_id}/files/{path}` | Reads one skill file as text | chat ✓ |
| `POST /api/projects/{project_id}/memories` | Saves a memory | chat ✓ |
| `GET /api/projects/{project_id}/memories` | Lists or searches memories | chat ✓ |
| `GET /api/projects/{project_id}/memories/summary` | Per-scope memory counts and tags | chat ✓ |
| `GET /api/projects/{project_id}/memories/by_ids` | Fetches memories by ID | chat ✓ |
| `PATCH /api/projects/{project_id}/memories/{memory_id}` | Updates a memory | chat ✓ |
| `DELETE /api/projects/{project_id}/memories/{memory_id}` | Hard-deletes a memory | chat ✓ |
| `POST /api/projects/{project_id}/code_tools/save_tested` | Internal hand-off: saves a code tool the Harness Tuner staged locally (token receipt under `~/.kiln_ai/tested_tools/`; `include_in_schema=False`) | ✗ (roles empty, NO_MCP) |

## Gaps for agent parity

- [NO-API] **There is no route to delete a skill** (`skill_api.py` has no DELETE). Archive is the only removal, through the UI or the API.
- [NO-API] **A skill cannot be edited in place** (`PATCH` accepts only `is_archived`), and there are no skill "versions". A change is a new skill with a new ID plus new run configs. This is the same for the UI and the API.
- [NO-API] There is **no route to add or update a skill's `references/` or `assets/`** after creation. The documented user path is editing files on disk through "open folder", and that route is NO_MCP.
- [NO-API] Code tool functional fields (code, schema, allowlist, timeout, function name) cannot be changed. Changing them means clone plus create. This holds in the UI too.
- [NO-API] There is no OAuth or interactive auth for remote MCP servers in either the UI or the API. Auth is only through static headers.
- [NO-API] Enabling or disabling individual tools within an MCP server is not a feature. Selection happens per run config (`tools_config.tools`). The only server-level lever is archive.
- [NOT-MCP] `POST /api/projects/{project_id}/add_code_trust` (grant code trust) has empty roles. An agent can only `GET` trust state and must send the user to `/settings/trust_code/{project_id}`. Trust is in memory and cleared on app restart, so after a restart every `test_code_tool` and `code_tools` create returns `not_trusted: true` again.
- [NOT-MCP] `POST /api/projects/{project_id}/skills/{skill_id}/open_enclosing_folder` is NO_MCP. It is the UI's only path to a skill's files on disk.
- [NOT-MCP] `POST /api/settings` has empty roles, so an agent cannot write `mcp_secrets` directly. It *can* set secret values through the chat-exposed `connect_*_mcp` and `edit_*_mcp` bodies (value in `headers` or `env_vars`, key in `secret_*_keys`).
- [HUMAN-ONLY?] Secrets: the API never returns secret values (they are removed from `properties`, and `GET /api/settings` hides sensitive keys). Providing a value requires the user to share it with the agent. The skill tells agents to send users to the UI when they prefer not to share it. The UI forces secrets to be re-entered on every edit, but the API keeps the stored secret when the value is omitted. Flag: decide whether agent edits should keep that fallback.
- [HUMAN-ONLY?] Code trust grant is intentionally human-only (see above).
- [HUMAN-ONLY?] `connect_local_mcp`, `edit_local_mcp`, `connect_remote_mcp`, `edit_remote_mcp`, the tool-server archive and delete, `code_tools` delete, and `demo_tools` are Assistant-deny but chat-MCP ✓. An external coding agent can spawn arbitrary local commands through `connect_local_mcp` with no approval gate in Kiln.
- [UI-LOGIC] MCP tool ID construction: `mcp::{remote|local}::<server_id>::<tool_name>` is built on the client (`tool_servers/[id]/+page.svelte` `build_tool_id`) and parsed back with `split("::")` in `add_tool_to_task` and `create_task_from_tool`. Kiln task (`kiln_task::<id>`) and skill (`kiln_tool::skill::<id>`) IDs are also built by the client. Only `skills/from_*` and `openenv_servers/{id}/tools` return ready-made IDs. `available_tools` returns IDs for everything, but it connects to every server.
- [UI-LOGIC] "Run Tool Directly" is orchestrated across several calls: `tasks_compatible_with_tool`, then `mcp_run_config`, then optionally `PATCH tasks/{task_id}` `{default_run_config_id}` when "make default" is checked.
- [UI-LOGIC] Kiln task tool create: the UI defaults the name to `to_snake_case(task.name)`, shows only `kiln_agent` run configs (not enforced on the server), and requires a description. The server's 128-character description cap is not shown in the UI. The UI also ignores POST and PATCH errors on this page.
- [UI-LOGIC] Kiln task tool archive is done by re-PATCHing the full `edit_kiln_task_tool` body. Clone is a pre-filled form through query params.
- [UI-LOGIC] Code tool authoring:
  - Plain-text mode sends a fixed `{input: string}` schema, and an empty structured schema becomes `{type: object, properties: {}, required: [], additionalProperties: false}`.
  - Placeholder code is generated from the schema, and the `from kiln import tools, async_tools` import is injected automatically when an allowlist entry is added.
  - A clone suggests the name `<name> (copy)` and the function name `<fn>_copy`.
  - The provenance stamp is `{origin: "human"[, derived_from_ids]}`.
  - The "test before save" confirmation exists only in the UI.
  - `llm_judge` is hidden from the code-tool allowlist only in the UI.
- [UI-LOGIC] Local MCP args are a whitespace-split string in the UI, so arguments containing spaces cannot be entered there. The API takes a list. Blank header and env rows are dropped on the client.
- [UI-LOGIC] Pre-made MCP templates (Linux Sandbox, Firecrawl, Pydantic Python, Anthropic Memory) are hard-coded only in `add_tools/+page.svelte`, along with their install instructions. An agent has no API for them, and the skill's demo list is stale and does not match them.
- [UI-LOGIC] OpenEnv presets: PATCH replaces the whole list. The UI serializes saves, implements Add/Edit/Clone (`"<name> (copy)"`)/Remove on the client, and turns empty reset-args text into `{}`.
- [UI-LOGIC] UI skill clone loses `references/` and `assets/` (body only). Full-fidelity cloning needs `files`, then `files/{path}`, then `from_bundle`. Skill name normalization (`normalize_skill_name`) runs on the client.
- [NO-SKILL] There is no knowledge doc for **OpenEnv servers**: connect, the URL reachability rule, presets and their whole-list PATCH, the delete 409 rule, `max_concurrent_envs`, and tool IDs. Only the generated API docs exist (`openenv_servers_api_list.md`). The tool-ID list in `references/knowledge/tools.md` also omits the `kiln_tool::openenv::` and `kiln_tool::rag::` forms.
- [NO-SKILL] `references/knowledge/tools.md` says `GET .../tool_servers/{id}/config` returns `available_tools[]`. It always returns an empty list; the live tools come from `GET .../tool_servers/{id}`. The same doc says teammates re-enter secrets "in settings", but the real path is the tool server Edit page or the `edit_*_mcp` API.
- [NO-SKILL] Nothing documents secret handling for agents in detail: storage in `settings.yaml` under `mcp_secrets` as `"<id>::<key>"`, the API-level "omit value to keep stored secret" behavior, or how to supply secrets missing after a sync.
- [NO-SKILL] There is no skill guidance for deleting tool servers or code tools, or for the fact that these deletes, like OpenEnv's, do not check references (unlike OpenEnv's 409 for eval inputs).
- [NO-SKILL] Kiln task tool constraints are not in `subagents.md`: description at most 128 characters, snake_case name under 64 characters, and only Kiln-agent run configs in the UI.

# Projects, Tasks, Onboarding, Settings, Providers, Git Sync and the Kiln Assistant

## Overview

This area is the app shell. It covers onboarding (`/setup/*`), projects and tasks (CRUD, clone, import, select), AI provider connections and custom models, the model browser, app settings (registration, logs, update check, connect-agent, code trust), Git Auto Sync, and the in-app Kiln Assistant chat.

Key data model classes:
- `Project` in `libs/core/kiln_ai/datamodel/project.py`: `name` (FilenameString, at most 120 characters) and `description`.
- `Task` and `TaskRequirement` in `libs/core/kiln_ai/datamodel/task.py`. A `Task` has `name`, `description`, `instruction` (required, at least 1 character), deprecated `requirements[]`, `input_json_schema` and `output_json_schema` (JSON *strings*), `thinking_instruction`, `default_run_config_id`, and `turn_mode` (`single_turn` or `multiturn`, frozen).
- `UserModelEntry` in `libs/core/kiln_ai/adapters/user_model_entry.py`.
- `GitSyncProjectConfig` in `app/desktop/git_sync/config.py`.

Storage on disk:
- A new project lives at `~/Kiln Projects/<project name>/project.kiln` (`default_project_path()` in `libs/server/kiln_server/project_api.py`).
- A task lives at `<project dir>/tasks/<task id> - <first 32 chars of name>/task.kiln` (`build_child_dirname` in `libs/core/kiln_ai/datamodel/basemodel.py`).
- App-level state lives in `~/.kiln_ai/settings.yaml` (`Config`, `libs/core/kiln_ai/utils/config.py`). This includes the registered `projects` paths list, provider keys, `custom_models` and `user_model_registry`, `openai_compatible_providers`, `git_sync_projects`, `user_type`, and `work_use_contact` / `personal_use_contact`.
- Git-synced projects are cloned into the hidden folder `~/Kiln Projects/.git-projects/`.
- The "current project and task" is browser-only state: the `ui_state` key in localStorage (`app/web_ui/src/lib/stores.ts`).
- Kiln Assistant chat sessions are stored remotely by Kiln Copilot (api.kiln.tech), not on disk.

## UI surface

| Page route | Purpose |
|-|-|
| `/setup` | Welcome screen with a "Get Started" button and a EULA link |
| `/setup/intro` | Tutorial carousel. Continue or skip, then go to `/setup/select_account` |
| `/setup/select_account` | Choose personal or work use |
| `/setup/register_personal` | Full name and email for personal (non-commercial) use. Can switch to work |
| `/setup/register_work` | Full name and work email. Warns on personal email domains. Can switch to personal |
| `/setup/support` | "Star on GitHub" button, then continue to providers |
| `/setup/connect_providers` | Onboarding provider connection, using the shared `connect_providers.svelte` |
| `/setup/connect_providers/kiln_pro` | Kiln Pro sign-in during onboarding |
| `/setup/create_project` | Create the first project, with a "Create an example" prefill |
| `/setup/import_project` | Import a project, local or from git, during onboarding |
| `/setup/create_task/[project_id]` | Create the first task (simplified onboarding editor) |
| `/setup/select_task` | Pick a project and task (`select_tasks_menu.svelte`) |
| `/` (`(app)/+page.svelte`) | Redirects to `/run`. The root `+layout.svelte` runs onboarding redirects first |
| Sidebar task switcher (`(app)/select_tasks_menu.svelte`, in a dialog from `+layout.svelte`) | Switch the current project and task. Links to New Project, New Task and Import Project |
| `/settings` | Settings home: edit the current task or project, Manage Projects, AI Providers, Custom Models, Application Logs, Check for Update, docs, EULA, Connect-agent callout |
| `/settings/create_project` | Create a project, then go to `/settings/create_task/<id>` |
| `/settings/edit_project/[project_id]` | Edit a project's name and description, plus the Git Auto Sync status panel |
| `/settings/manage_projects` | Projects table: Add Task, Edit, Remove, Open Folder. Create and Import buttons |
| `/settings/import_project` | Import wizard (local file or Git Auto Sync) |
| `/settings/create_task/[project_id]` | Full task editor in create mode |
| `/settings/edit_task/[project_id]/[task_id]` | Task editor in edit mode, plus Delete and Clone buttons |
| `/settings/clone_task/[project_id]/[task_id]` | Task editor prefilled from an existing task, which creates a new task |
| `/settings/providers` | AI Providers: connect, disconnect, custom URLs, OpenAI-compatible providers |
| `/settings/providers/add_models` | Custom Models: list, add with overrides, remove |
| `/settings/providers/kiln_pro` | Kiln Pro sign-in (Kinde OAuth PKCE) |
| `/settings/connect_agent` | Shows the setup prompt and the MCP URL for external coding agents |
| `/settings/trust_code/[project_id]` | Grant session code trust to a project |
| `/settings/check_for_update` | Compare the app version with the latest GitHub release |
| `/settings/intro` | Re-show the tutorial |
| `/models` | Model browser: search, filter, sort and pricing. "Try" opens `/run?model=`. Clicking a model opens the create-run-config dialog |
| `/assistant` | Kiln Assistant chat: New Chat, History, tool approvals |
| `/assistant/pro_auth` | Kiln Pro sign-in for the Assistant |
| Chat side bar (`(app)/chat_bar.svelte`) | The same Assistant chat, docked on every page. New Chat and History |

## Actions

### Determine onboarding / setup state
- **UI:** root `app/web_ui/src/routes/+layout.svelte` `check_needs_setup()` runs on every app load.
- **API:**
  - `GET /api/projects` (kiln_server.project_api). MCP: chat ✓, Assistant: allow
  - `GET /api/projects/{project_id}/tasks/{task_id}` (kiln_server.task_api). MCP: chat ✓, Assistant: allow
  - `GET /api/settings` (studio_server.settings_api). MCP: chat ✓, Assistant: deny
- **Inputs:** none.
- **Effects:** read-only. The UI redirects as follows:
  - No projects: go to `/setup`.
  - No current project or task in localStorage: go to `/setup/select_task`.
  - `user_type` missing, or the matching `*_use_contact` missing: go to `/setup/select_account?home_after_registration=true`.
- **Agent notes:** an agent has no "current task". Every task-scoped route takes explicit `project_id` and `task_id`. Use `GET /api/task_summaries` to discover them.
- **Skill coverage:** `references/client_guidance/chat/project_operations.md` (Task Context Discovery).

### Select account type (personal / work)
- **UI:** `/setup/select_account`, the "Personal" and "Work" cards.
- **API:** `POST /api/settings` (studio_server.settings_api). MCP: ✗ (not exposed), Assistant: deny. On load the page also calls `GET /api/settings`, and skips ahead if already registered.
- **Inputs:** body `{"user_type": "personal" | "work"}`.
- **Effects:** writes `user_type` to `settings.yaml`.
- **Agent notes:** the UI skips this page when `user_type` and the matching contact are already set.
- **Skill coverage:** none.

### Register for personal or work use
- **UI:** `/setup/register_personal` or `/setup/register_work`, the form with Full Name and Email, then "Continue".
- **API:**
  1. `POST /api/settings` with `{"user_type": "personal", "personal_use_contact": email}` or `{"user_type": "work", "work_use_contact": email}`. MCP: ✗, Assistant: deny.
  2. An external call outside Kiln: `POST https://kiln.app/api/subscribe_to_newsletter` with `{email, full_name, work_use: "true"|"false"}`.
  3. `GET /api/settings` (PostHog identify).
- **Inputs:** `full_name` is required (UI only, never stored locally). `email` is free text.
- **Effects:** stores the contact in `settings.yaml`. Sends the name and email to kiln.app. Then redirects to `/setup/support`, or to `/` when `?home_after_registration=true`.
- **Agent notes:** the work form blocks a fixed list of personal domains (gmail, yahoo, hotmail, outlook, icloud, qq, 163 and more; `check_personal_email_domain`) unless the "This is my work email address" box is checked. This check is UI-only.
- **Skill coverage:** none.

### Switch registration type
- **UI:** the register pages' "switch to work/personal" link.
- **API:** `POST /api/settings` with `{"user_type": "work", "personal_use_contact": null}` (or the mirror). MCP: ✗, Assistant: deny.
- **Inputs:** none beyond the body above.
- **Effects:** clears the other contact field.
- **Skill coverage:** none.

### View intro tutorial / support step
- **UI:** `/setup/intro` and `/settings/intro` (tutorial carousel, Next/Back, Skip), and `/setup/support` ("Star on GitHub" opens github.com/kiln-ai/kiln, "Continue").
- **API:** none. These are client-only navigation plus a PostHog event.
- **Skill coverage:** n/a.

### List projects
- **UI:** loaded globally (`load_projects()` in `lib/stores.ts`). Shown in `/settings/manage_projects`, in the task switcher, and in `/setup/select_task`.
- **API:** `GET /api/projects` (kiln_server.project_api). MCP: chat ✓, Assistant: allow.
- **Inputs:** none.
- **Effects:** read-only. Returns every registered project. Each has `path` added, which is the absolute path to `project.kiln`. Unloadable paths are skipped silently.
- **Agent notes:**
  - `GET /api/task_summaries` returns projects and their tasks in one call.
  - Manage Projects treats a project as git-managed when its `path` contains `Kiln Projects/.git-projects/`. It then fetches `GET /api/git_sync/config/{id}` for the URL (not MCP).
- **Skill coverage:** `knowledge/api_docs/get_api_projects.md`, `client_guidance/chat/project_operations.md`.

### Get one project
- **UI:** `/settings/trust_code/[project_id]` (`trust_code.ts`). Other pages read the cached project list.
- **API:** `GET /api/projects/{project_id}`. MCP: chat ✓, Assistant: allow.
- **Effects:** read-only. Returns 404 if the project is not registered.
- **Skill coverage:** `knowledge/api_docs/get_api_projects_project_id.md`.

### Create project
- **UI:** `/setup/create_project` or `/settings/create_project`, form "Project Name" and "Project Description", button "Create Project". The `/setup` page also has a "Create an example" link that prefills the name "Example Project" and the description "This is an example project just to try things out."
- **API:** `POST /api/projects` (kiln_server.project_api). MCP: chat ✓, Assistant: allow.
- **Inputs:**
  - Body is a `Project`: `name` is required, `description` is optional. The UI sends only `{name, description}` (`v` defaults to 1).
  - `name` must be a valid FilenameString, 1 to 120 characters. It must not contain `/ \ ? % * : | " < > . , ;` `=` or a newline, must not have leading or trailing underscores or whitespace, and must not contain consecutive whitespace or underscores. Otherwise the server returns 422.
- **Effects:**
  - Creates the folder `~/Kiln Projects/<name>/` and writes `project.kiln`.
  - Appends the path to `settings.yaml` `projects`.
  - Returns 400 if the folder already exists.
  - After creation the UI redirects to the create-task page for the new id: `/setup/create_task/<id>` or `/settings/create_task/<id>`.
- **Agent notes:**
  - [UI-LOGIC] Before posting, the UI applies `normalize_filename_string` (trim, and collapse repeated whitespace to one space). It also runs `filename_string_validator_default` client-side.
  - The folder name is the raw project name.
- **Skill coverage:** `knowledge/create_task.md` (Create the Task, Name validation), `knowledge/api_docs/post_api_projects.md`.

### Edit project (name / description)
- **UI:** `/settings/edit_project/[project_id]`, button "Update Project". Reached from Settings "Edit Current Project" or from Manage Projects "Edit Project".
- **API:** `PATCH /api/projects/{project_id}`. MCP: chat ✓, Assistant: approval("Allow agent to edit project? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** a free-form dict merged with `model_copy(update=...)`, then re-validated as a `Project`. The UI sends exactly `{name, description}`, with the name normalized as on create.
- **Effects:** rewrites `project.kiln`. Renaming does not move or rename the folder: the path is kept.
- **Agent notes:** the server accepts any `Project` field in the dict. Send only `name` and `description` to match the UI.
- **Skill coverage:** `knowledge/api_docs/patch_api_projects_project_id.md` only (no knowledge guide).

### Remove project (unregister)
- **UI:** `/settings/manage_projects`, row menu "Remove Project", then a `confirm()` dialog ("won't delete files from your disk").
- **API:** `DELETE /api/delete_project/{project_id}` (module app.desktop.git_sync.git_sync_api, tag Projects). MCP: chat ✓, Assistant: deny.
- **Effects:**
  - Removes the path from `settings.yaml` `projects`.
  - Also drops its `git_sync_projects` entry and unregisters the in-memory git-sync manager.
  - Files stay on disk. Re-adding the project uses Import.
- **Agent notes:** this route sits outside `/api/projects/*` on purpose, so the git-sync middleware does not intercept it.
- **Skill coverage:** `knowledge/api_docs/delete_api_delete_project_project_id.md` only.

### Open project folder in OS file browser
- **UI:** `/settings/manage_projects`. Click the Path link, or use the row menu "Open Folder". Both are hidden for git-managed projects.
- **API:** `POST /api/open_project_folder/{project_id}`. MCP: ✗, Assistant: deny.
- **Effects:** opens Finder or Explorer on the local machine. Nothing changes on disk.
- **Agent notes:** an agent with filesystem access can read `path` from `GET /api/projects` instead.
- **Skill coverage:** `knowledge/working_with_project_files.md` covers reading project files from disk.

### Import project from a local project.kiln file
- **UI:** `/settings/import_project` or `/setup/import_project`, using `lib/components/import/import_project.svelte`. Steps:
  1. "Import from Local Folder".
  2. "Select project.kiln File", or type the path manually when the native picker is unavailable.
  3. Trust confirmation page (`#local-trust`).
  4. Import.
  5. On a 409 conflict, the user can replace the existing registration.
- **API:**
  1. `GET /api/select_kiln_file?title=Select project.kiln File` (studio_server.import_api). This opens a native tkinter file dialog and returns `{file_path|null}`. Returns 400 when not in app mode. MCP: ✗, Assistant: deny.
  2. `POST /api/import_project?project_path=<abs path>&trusted=true[&remove_conflicting_id=true]` (kiln_server.project_api). MCP: chat ✓, Assistant: approval("Allow agent to import a project? Kiln projects can contain code that runs on your machine.").
- **Inputs:**
  - `project_path` is the absolute path to `project.kiln`.
  - `trusted` must be `true`, or the server returns 400 "Import cancelled". The UI always sends `true`, after its trust page.
  - `remove_conflicting_id` defaults to false.
- **Effects:**
  - Adds the path to `settings.yaml` `projects`. Nothing is copied.
  - Returns 400 if the path does not exist, and 500 if the file is invalid.
  - Returns 409 `DuplicateProjectError` when the same ID is registered at another path, or "already imported" at the same path.
  - With `remove_conflicting_id=true`, the other registration is removed first.
- **Preconditions:** the user's trust confirmation. Kiln projects can contain code (code tools and code evals). `trusted=true` is the importer's confirmation only: it grants no code trust.
- **Agent notes:**
  - [UI-LOGIC] On setup, after import the UI calls `GET /api/projects/{id}/tasks`. It goes to `/setup/create_task/<id>` if there are no tasks, otherwise to `/setup/select_task`.
  - The agent must ask the user before sending `trusted=true`.
- **Skill coverage:** `knowledge/api_docs/post_api_import_project.md`. `client_guidance/chat/using_kiln_from_chat.md` deep-links users to `/settings/import_project`.

### Import project from a Git repository (Git Auto Sync setup wizard)
- **UI:** the import wizard, "Import from Git Repository". Steps (URL hash):
  1. `#git` (URL, with SSH-to-HTTPS conversion offered on SSH failure).
  2. `#git-trust`.
  3. `#git-credentials` (GitHub OAuth or PAT; GitLab or other hosts use PAT).
  4. `#git-branch` (pick a branch, defaulting to the remote HEAD, then clone and test write access).
  5. `#git-project` (auto-selected if exactly one project).
  6. `#git-complete` (rename the clone, save the config, and resolve a 409 conflict if needed).

  `/settings/import_project?url=<git url>` preloads the URL (a "Connect" share link).
- **API**, all in app.desktop.git_sync.git_sync_api, all MCP: ✗ and Assistant: deny:
  1. `POST /api/git_sync/test_access` with `{git_url, pat_token?, oauth_token?, auth_mode}`. Returns `{success, message, auth_required, write_denied, auth_method}`. `auth_mode` defaults to `system_keys`, which uses the user's SSH keys or credential helper.
  2. If `auth_required`: get credentials. For a PAT, `test_access` again with `auth_mode=pat_token`. For GitHub OAuth, see "Authorize GitHub via OAuth".
  3. `POST /api/git_sync/list_branches` returns `{branches[], default_branch}`.
  4. `POST /api/git_sync/clone` with `{git_url, branch, auth...}`. It clones into a temp dir `~/Kiln Projects/kiln_clone_*` and returns `{clone_path}`. Returns 401 on an auth failure.
  5. `POST /api/git_sync/test_write_access` with `{clone_path, auth...}`. It does a test push. `write_denied` means the token or account lacks push rights. `auth_required` sends the user back to credentials.
  6. `POST /api/git_sync/scan_projects` with `{clone_path}`. Returns `projects[{path (relative), name, description, id}]`.
  7. `POST /api/git_sync/rename_clone` with `{clone_path, project_name, project_id}`. Moves the clone to `~/Kiln Projects/.git-projects/<id> - <sanitized name>[N]` and returns `new_clone_path`.
  8. `POST /api/git_sync/save_config` with `{project_id, project_path (relative to clone), git_url, clone_path (renamed), branch, remote_name="origin", pat_token|oauth_token, auth_mode, sync_mode="auto", remove_conflicting_id, trusted: true}`.
- **Inputs:**
  - `clone_path` must be under `~/Kiln Projects`.
  - The `project_path` given to `save_config` must be relative and must not escape the clone.
  - `trusted` must be true.
  - The UI always uses `sync_mode: "auto"`.
- **Effects:**
  - Clones the repo.
  - Writes `git_sync_projects[<abs project.kiln path>]` in `settings.yaml`, with the tokens stored in plaintext there.
  - Registers the project.
  - From then on `GitSyncMiddleware` auto-commits and pushes every mutating `/api/projects/{id}/...` request. It also keeps the clone fresh, polling about every 15 seconds while the app is active.
- **Preconditions:** network access, and a repo that already contains a Kiln project.
- **Agent notes:** the multi-step orchestration (temp clone, then rename, then save) is entirely client-driven. A stale temp clone after an app restart gives a "clone path does not exist" error, and the wizard restarts.
- **Skill coverage:** `references/docs/collaboration/automatic-git-sync.md` (human doc). `client_guidance/chat/using_kiln_from_chat.md` deep-links to `/settings/import_project`. No API-level skill.

### Authorize GitHub via OAuth (git sync)
- **UI:** the import wizard credentials step, or Edit Project, Git Auto Sync, "Update Auth", "Connect with GitHub". Also "Install the Kiln GitHub App" when the app is not installed on the repo.
- **API** (all MCP: ✗, Assistant: deny):
  1. `POST /api/git_sync/oauth/start` with `{git_url}`. Returns `{authorize_url, install_url, state, owner_name, repo_name, owner_pre_selected, repo_pre_selected}`.
  2. The browser opens `authorize_url`. GitHub then redirects to `GET /api/git_sync/oauth/callback?state&code`, which exchanges the code via PKCE and shows an HTML page.
  3. The UI polls `GET /api/git_sync/oauth/status/{state}` every 2 seconds. It returns `{complete, oauth_token, error}`, and the token is consumed once.
  4. The UI calls `test_access(auth_mode=github_oauth)`. If access fails, it opens `install_url`. GitHub then redirects to `GET /api/git_sync/oauth/authorize`, a static "Install Complete" page, and the UI re-verifies.
- **Effects:** returns an OAuth token to the client. The token is stored only when `save_config` or `PATCH config` runs.
- **Agent notes:** this needs an interactive browser on the user's machine.
- **Skill coverage:** none.

### View Git Auto Sync status for a project
- **UI:** `/settings/edit_project/[project_id]`, the `GitSyncStatus` panel (`lib/git_sync/git_sync_status.svelte`), showing the branch and the URL. Manage Projects shows a "Git Auto Sync" tooltip with the URL.
- **API:** `GET /api/git_sync/config/{project_id}`. MCP: ✗, Assistant: deny.
- **Effects:** read-only. Returns `{sync_mode, auth_mode, remote_name, branch, clone_path, git_url, has_pat_token, has_oauth_token}` with tokens redacted. Returns 404 when the project is not synced.
- **Skill coverage:** none.

### Update Git Auto Sync credentials
- **UI:** Edit Project, Git Auto Sync, "Update Auth". Choose a PAT (with deep links to create a GitHub classic or fine-grained token, or a GitLab token) or GitHub OAuth. For `system_keys` projects it only shows a warning.
- **API:**
  1. For a PAT, the UI first validates with `POST /api/git_sync/test_access`.
  2. `PATCH /api/git_sync/config/{project_id}` with `{pat_token, auth_mode?:"pat_token"}` or `{oauth_token, auth_mode:"github_oauth"}`. MCP: ✗, Assistant: deny.
- **Inputs:** partial update. `null` means "unchanged". Setting `auth_mode` clears the tokens that belong to the other modes. `sync_mode` (`auto` or `manual`) can also be patched, but no UI exposes it.
- **Effects:** rewrites the `settings.yaml` entry.
- **Skill coverage:** none.

### Disable Git Auto Sync
- **UI:** Edit Project, Git Auto Sync, "Disable", then a confirm dialog.
- **API:** `DELETE /api/git_sync/config/{project_id}`. MCP: ✗, Assistant: deny.
- **Effects:** removes the `git_sync_projects` entry. The project stays registered at its hidden clone path but stops syncing. No git or file deletion happens.
- **Skill coverage:** none.

### Switch current project / task
- **UI:** the sidebar task switcher dialog or `/setup/select_task` (`select_tasks_menu.svelte`). Click a project in the left pane. Its tasks load via `GET /api/projects/{id}/tasks`. Click a task.
- **API:** `GET /api/projects/{project_id}/tasks` (read). MCP: chat ✓, Assistant: allow.
- **Effects:** sets `ui_state.current_project_id` and `current_task_id` in browser localStorage, then goes to `/` (which leads to `/run`). No server state changes.
- **Agent notes:** [NO-API] there is no server-side "current task" an agent could set or read. The agent passes IDs explicitly.
- **Skill coverage:** `client_guidance/chat/project_operations.md` (task discovery). The deep-links in `verified deep-link prefixes` let the user open a task.

### List tasks in a project
- **UI:** the task switcher, and the setup import post-check.
- **API:** `GET /api/projects/{project_id}/tasks`. MCP: chat ✓, Assistant: allow.
- **Effects:** read-only. Returns full `Task` objects.
- **Skill coverage:** `knowledge/api_docs/get_api_projects_project_id_tasks.md`.

### Get task summaries across all projects
- **UI:** none.
- **API:** `GET /api/task_summaries`. MCP: chat ✓, Assistant: allow.
- **Effects:** read-only. Returns `{projects:[{id,name,description,tasks:[{id,name,description,instruction (truncated to 100 words with a sentinel)}]}]}`.
- **Skill coverage:** `client_guidance/chat/project_operations.md`, `knowledge/api_docs/get_api_task_summaries.md`.

### Get task
- **UI:** the edit and clone task loaders (`load_task_editor.svelte`), the global current-task load (`load_task` in `stores.ts`), and the models page.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}`. MCP: chat ✓ (plus all tuner roles), Assistant: allow.
- **Effects:** read-only.
- **Skill coverage:** `knowledge/api_docs/get_api_projects_project_id_tasks_task_id.md`, `knowledge/project_status.md`.

### Get agent overview of a task
- **UI:** none.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/agent_overview` (studio_server.agent_api). MCP: chat ✓, Assistant: allow.
- **Effects:** read-only. Returns a snapshot with:
  - `project` and `task`, with the instruction truncated to 70 words.
  - `dataset` counts by tag, source and rating.
  - `docs` counts and `search_tools`.
  - `prompts` (capped), `specs`, `evals`, `tool_servers`, `run_configs` (starred ones plus up to 5), `fine_tunes`, `skills`, and `connected_providers`.
- **Skill coverage:** `client_guidance/chat/project_operations.md` (bootstrap step), `knowledge/api_docs/get_api_projects_project_id_tasks_task_id_agent_overview.md`.

### Create task
- **UI:** `/settings/create_task/[project_id]` (full editor) or `/setup/create_task/[project_id]` (onboarding: no requirements, then redirect to `/`). Also reachable from Manage Projects "Add Task" and the task switcher "+ New Task". The editor is `routes/(fullscreen)/setup/(setup)/create_task/edit_task.svelte`, with:
  - "Task Name"
  - "Prompt / Task Instructions"
  - "Task Description" (optional)
  - "'Thinking' Instructions" (optional)
  - a Task type radio: Single-turn or Multi-turn
  - Input Schema and Output Schema sections (Plain Text or Structured JSON, with a visual or raw editor), hidden for multi-turn
  - "Try an example", which prefills "Joke Generator" with input and output schemas (single-turn) or "Chat Assistant" (multi-turn)
  - the "Create Task" button
- **API:** `POST /api/projects/{project_id}/tasks` (kiln_server.task_api). MCP: chat ✓, Assistant: allow.
- **Inputs:** the body is a raw Task dict. The UI sends `{name, description, instruction, requirements: [], thinking_instruction, turn_mode, input_json_schema, output_json_schema}`.
  - `name` is required and must be a FilenameString of at most 120 characters. `instruction` is required, at least 1 character.
  - `turn_mode` defaults to `single_turn`. For `multiturn` both schemas must be null: the UI omits them, and the server validator rejects them.
  - The schemas are JSON **strings**. The output schema must be an object schema with `properties`. The input schema may be an object or an array.
  - Sending `id` returns 400.
  - Nested child relationships may also be included and are validated and saved together (`validate_and_save_with_subrelations`).
- **Effects:**
  - Creates `tasks/<id> - <name>/task.kiln`. This is a synchronous write, and is git-synced if the project is.
  - The UI then sets the new task as current in localStorage, reloads the current task and the rating options (`GET .../rating_options`), and redirects.
- **Agent notes:** [UI-LOGIC]
  - The name is normalized (trim and collapse whitespace).
  - The visual schema editor emits `{"type":"object","properties":{...},"required":[...],"additionalProperties":false}`. Property keys are derived from the titles, and `additionalProperties:false` is always forced, because some providers require it.
  - An agent writing schemas by hand should match that shape.
  - The schemas and `turn_mode` cannot be changed after creation.
- **Skill coverage:** `knowledge/create_task.md`, `knowledge/api_docs/post_api_projects_project_id_tasks.md`.

### Edit task
- **UI:** `/settings/edit_task/[project_id]/[task_id]` (Settings, "Edit Current Task"). The same editor, with the turn mode read-only and the input and output schemas shown read-only (with a "clone this task" link). Button "Save Task".
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}`. MCP: chat ✓, Assistant: approval("Allow agent to edit task? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** a partial dict merged into the task. The UI sends `{name, description, instruction, requirements, thinking_instruction}`.
  - Including `input_json_schema` or `output_json_schema` returns 400.
  - Changing `id` returns 400.
  - Changing `turn_mode` returns 400.
  - `default_run_config_id` must resolve to a saved run config, or to a `finetune_run_config::<project>::<task>::<finetune>` id. Otherwise the server returns 404.
- **Effects:** rewrites `task.kiln`. Changing the name does not rename the folder.
- **Skill coverage:** `knowledge/create_task.md` (default run config, frozen fields), `knowledge/api_docs/patch_api_projects_project_id_tasks_task_id.md`, `knowledge/prompt_audit.md` (thinking_instruction).

### Edit or remove legacy task requirements
- **UI:** the Edit Task page. A collapsed "Requirements" section, shown only when the task already has requirements, and never during onboarding. Each row has a Name (at most 32 characters), a Rating Type (`five_star`, `pass_fail`, `pass_fail_critical`), a Priority (P0 to P3, numbers 0 to 3) and an Instruction. Rows can be edited or removed. The add button is hidden (`hide_add_button`), because requirements are deprecated.
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}` with the full `requirements` array. MCP: chat ✓, Assistant: approval(as above).
- **Effects:** replaces the requirements list.
- **Agent notes:** the API still lets an agent add requirements, but the UI cannot. `requirements` is documented as "Deprecated: Use specs and prompts instead".
- **Skill coverage:** none (specs replace this).

### Set task default run config
- **UI:** this lives in other areas: the run-config UIs (`lib/stores/run_configs_store.ts` calls the PATCH).
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}` with `{"default_run_config_id": "<id>"|null}`. MCP: chat ✓, Assistant: approval(edit task).
- **Effects:** validated as in Edit task. On git-synced projects the middleware requires the original HEAD (`request.state.requires_original_head`).
- **Skill coverage:** `knowledge/create_task.md`, `knowledge/model_create_configs.md`.

### Clone task
- **UI:** Edit Task, "Clone Task" button, which opens `/settings/clone_task/[project_id]/[task_id]`. The editor is prefilled, with an editable turn mode and editable schemas. Button "Create Task". The UI then redirects to `/run`.
- **API:**
  1. `GET /api/projects/{project_id}/tasks/{task_id}`.
  2. `POST /api/projects/{project_id}/tasks` (same project).
- **Inputs:** [UI-LOGIC] the UI clears `id`, sets `name = "Copy of " + name`, and posts `{name, description, instruction, requirements (copied with their IDs), thinking_instruction, turn_mode, input_json_schema, output_json_schema}`.
- **Effects:** creates a new task with no runs, prompts, run configs, evals, specs or fine-tunes. `default_run_config_id` is not copied. This is how a user "changes" the schemas or the turn mode.
- **Agent notes:** there is no clone route. An agent must GET the task, then POST a new one. Watch the 120-character name limit when adding "Copy of ".
- **Skill coverage:** none. `create_task.md` notes that the schemas are immutable but does not describe cloning.

### Delete task
- **UI:** Edit Task, the trash icon, then `DeleteDialog` ("This cannot be undone. We suggest backing up your project before deleting.").
- **API:** `DELETE /api/projects/{project_id}/tasks/{task_id}`. The dialog sends a raw `fetch`. MCP: chat ✓, Assistant: deny.
- **Effects:**
  - **Permanent**: `rmtree` of the task folder, including all runs, evals, prompts, run configs, specs and fine-tune records.
  - Also archives every `kiln_task` tool server in the project whose `task_id` is this task (sets `properties.is_archived = true`).
  - The UI then clears `current_task_id` in localStorage and goes to `/setup/select_task`.
- **Agent notes:** this is reachable over chat MCP even though the Kiln Assistant policy denies it. On git-synced projects the deletion is committed and pushed, so it can be recovered from git history.
- **Skill coverage:** `knowledge/api_docs/delete_api_projects_project_id_tasks_task_id.md` only.

### Get rating options for a task
- **UI:** used across the dataset and run UIs (`lib/stores/rating_options_store.ts`). It is refreshed after a task save.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/rating_options`. MCP: chat ✓, Assistant: allow.
- **Effects:** read-only. Returns the task requirements (`show_for_all`) plus eval output scores. Eval scores are shown only for the golden-set `tag::` filter and dedupe by name.
- **Skill coverage:** `knowledge/api_docs/get_api_projects_project_id_tasks_task_id_rating_options.md` only.

### Create task from an MCP tool
- **UI:** this lives in the Tools area: `/tools/[project_id]/create_task_from_tool?tool_id=` (linked from a tool server page and from "add tool to task").
- **API:** `POST /api/projects/{project_id}/create_task_from_tool` (studio_server.run_config_api, tag Tasks). MCP: chat ✓, Assistant: allow.
- **Inputs:** `{tool_id (required), task_name, instruction (required, at least 1 character), provenance?}`. `provenance.derived_from_ids` must be empty.
- **Effects:**
  - Creates a task whose input and output schemas come from the tool. A tool with a single string input gives a plaintext task.
  - The name is sanitized, or a memorable name is generated if it sanitizes to empty.
  - Creates an MCP run config named `MCP <tool> - <random>` and sets it as `default_run_config_id`.
  - Rolls back on failure.
- **Skill coverage:** `knowledge/api_docs/post_api_projects_project_id_create_task_from_tool.md`, `knowledge/tools.md`.

### List tasks compatible with an MCP tool
- **UI:** the Tools area, `/tools/[project_id]/add_tool_to_task`.
- **API:** `GET /api/projects/{project_id}/tasks_compatible_with_tool?tool_id=`. MCP: chat ✓, Assistant: allow.
- **Effects:** read-only. Returns `[{task_id, task_name, compatible, incompatibility_reason}]`.
- **Skill coverage:** `knowledge/api_docs/get_api_projects_project_id_tasks_compatible_with_tool.md`.

### View provider connection status
- **UI:** `/settings/providers` and `/setup/connect_providers` (`connect_providers.svelte` `check_existing_providers`). Shows Connected badges and the custom Ollama or Docker URL.
- **API:** `GET /api/settings` (raw `fetch`). MCP: chat ✓, Assistant: deny. Then automatic `POST /api/provider/ollama/connect` and `POST /api/provider/docker_model_runner/connect` probes on mount.
- **Effects:** read-only. Secrets come back as `"[hidden]"`, and the UI treats a non-empty value as connected.
- **Agent notes:** [UI-LOGIC] the UI infers connection from which config keys are set:
  - fireworks needs a key and an account ID
  - bedrock needs an access key and a secret
  - vertex needs a project ID and a location
  - azure needs a key and an endpoint
  - cloudflare needs a key and an account ID
  - openai_compatible needs a non-empty list

  The agent-oriented equivalent is `GET /api/model_info/providers` (`connected` or `not_connected`, plus model counts) or `GET /api/available_models`.
- **Skill coverage:** `knowledge/provider_setup.md` (Reading Connectivity State).

### Connect a provider with an API key
- **UI:** `/settings/providers` or `/setup/connect_providers`. Click "Connect" on a provider card. A dialog shows step-by-step key instructions and the key fields, then "Connect". OpenAI has an extra checkbox, "Show reasoning summaries (requires Org verification)".
- **API:** `POST /api/provider/connect_api_key` (raw `fetch`). MCP: ✗ (not exposed), Assistant: deny.
- **Inputs:** `{provider: <id>, key_data: {<field label>: <value>}, options: {<id>: bool}}`. The field labels are literal strings:

  | Provider | `key_data` labels |
  |-|-|
  | openai, groq, openrouter, anthropic, gemini_api, huggingface, together_ai, siliconflow_cn, cerebras, featherless_ai, typesafe, kiln_copilot | `"API Key"` |
  | fireworks_ai | `"API Key"`, `"Account ID"` |
  | amazon_bedrock | `"Access Key"`, `"Secret Key"` |
  | azure_openai | `"API Key"`, `"Endpoint URL"` |
  | vertex | `"Project ID"`, `"Project Location"` |
  | cloudflare | `"API Token"`, `"Account ID"`, optional `"AI Gateway ID - Optional"` |
  | wandb | `"API Key"`, optional `"Base URL - Optional"`, optional `"Custom Entity - Optional"` |

  The OpenAI `options.reasoning_summaries` defaults to false. The UI drops empty optional fields and blocks empty required ones.
- **Effects:**
  - Each provider-specific connect function validates the key by calling the provider. A failure returns a non-200 with a message.
  - On success the key is saved to `settings.yaml` in plaintext.
  - The UI clears its available-models cache.
- **Preconditions:** a provider account or key.
- **Agent notes:** keys never pass through MCP by design. The skill tells agents to send the user to `/settings/providers`.
- **Skill coverage:** `knowledge/provider_setup.md` (Connect the Provider, which defers to the human).

### Disconnect a provider
- **UI:** `/settings/providers`, a provider card's "Disconnect", then `confirm()` ("connection details will be deleted and cannot be recovered"). Ollama cannot be disconnected: an alert explains that it auto-connects.
- **API:** `POST /api/provider/disconnect_api_key?provider_id=<id>`. MCP: ✗, Assistant: deny.
- **Effects:** nulls that provider's config keys. For openai it also resets `open_ai_reasoning_summaries`. For wandb it clears the key, entity and base URL. For kiln_copilot it clears `kiln_copilot_api_key`. The deletion is permanent.
- **Skill coverage:** `knowledge/provider_setup.md` (defers to the human).

### Connect Ollama (optionally with a custom URL)
- **UI:** `/settings/providers`. The Ollama card's "Connect", and a "Custom URL" dialog. The UI also auto-probes on page load.
- **API:** `POST /api/provider/ollama/connect[?custom_ollama_url=http(s)://...]`. MCP: chat ✓, Assistant: deny.
- **Inputs:** an optional URL that must start with `http://` or `https://`.
- **Effects:**
  - Calls `<url>/api/tags` and `/api/version`. Returns `{supported_models, untested_models, version}`.
  - A connection failure returns 417.
  - A custom URL that differs from the stored one is saved to `ollama_base_url`.
- **Agent notes:** [UI-LOGIC] the UI rejects Ollama versions below 0.5.0, and treats "no models installed" as an error (suggesting `ollama pull llama3.1`). The server returns 200 in both cases.
- **Skill coverage:** `knowledge/provider_setup.md`, `knowledge/local_private_on_prem.md`, `knowledge/api_docs/post_api_provider_ollama_connect.md`.

### Connect Docker Model Runner (optionally with a custom URL)
- **UI:** `/settings/providers`. The card's "Connect" and a custom-URL dialog. The UI also auto-probes on load.
- **API:** `POST /api/provider/docker_model_runner/connect[?docker_model_runner_custom_url=]`. MCP: chat ✓, Assistant: deny.
- **Effects:** probes the runner. The default URL is `http://localhost:12434/engines/llama.cpp`. Saves `docker_model_runner_base_url` when a custom URL differs from the stored one. The UI treats zero models as an error.
- **Skill coverage:** `knowledge/provider_setup.md`, `knowledge/api_docs/post_api_provider_docker_model_runner_connect.md`.

### Add an OpenAI-compatible provider
- **UI:** `/settings/providers`. "Custom API" card, "Connect" (or "Add"), then a dialog with Name, Base URL and API Key.
- **API:** `POST /api/provider/openai_compatible`. MCP: ✗, Assistant: deny.
- **Inputs:** `{name, base_url, api_key}`, all required. [UI-LOGIC] `base_url` must start with `http`, which is checked only in the UI.
- **Effects:** appends to `openai_compatible_providers` in `settings.yaml`. Returns 400 if the name already exists. Its models are then listed in `available_models` under that provider name.
- **Skill coverage:** `knowledge/provider_setup.md` (Custom Models, which defers to the human).

### Remove an OpenAI-compatible provider
- **UI:** `/settings/providers`, the custom API dialog list, "Remove".
- **API:** `DELETE /api/provider/openai_compatible?name=<name>`. MCP: ✗, Assistant: deny.
- **Effects:** removes the entry. The call succeeds even when the name is not present.
- **Skill coverage:** `knowledge/provider_setup.md` (defers to the human).

### Connect Kiln Pro (Kiln Copilot) account
- **UI:** `/settings/providers/kiln_pro`, `/setup/connect_providers/kiln_pro` and `/assistant/pro_auth`. These come from the "Kiln Pro" provider card, `AssistantProRequired`, and the copilot-required cards. Steps:
  1. "Connect" opens Kinde sign-in or sign-up (PKCE). The account domain defaults to `account.kiln.tech`.
  2. The page reloads with `?code=`.
  3. The UI gets the access token and exchanges it.
- **API:** `POST /api/provider/create_kiln_copilot_api_key` with `{access_token}`. MCP: ✗, Assistant: deny.
- **Effects:** the server calls the Kiln server's `create_api_key` and stores `kiln_copilot_api_key` in `settings.yaml`. Errors pass through the upstream status.
- **Agent notes:**
  - [HUMAN-ONLY?] This needs interactive OAuth.
  - There is an alternative: `connect_api_key` with `provider:"kiln_copilot"` and `{"API Key": ...}`. It is also not MCP.
- **Skill coverage:** `knowledge/provider_setup.md` (Kiln Pro: ask the user to sign in).

### Verify Kiln Pro key
- **UI:** automatic: `copilot_connection_store` and `checkKilnCopilotAvailable` (`lib/utils/copilot_utils.ts`) on the Assistant and the copilot features.
- **API:** `GET /api/provider/verify_kiln_copilot_api_key`. MCP: chat ✓, Assistant: allow.
- **Effects:** returns `{is_valid}`. **Side effect:** an upstream 401 or 403 clears the stored key. A network error returns false and keeps the key.
- **Skill coverage:** `knowledge/create_eval.md`, `knowledge/api_docs/get_api_provider_verify_kiln_copilot_api_key.md`.

### Check Kiln Pro entitlements
- **UI:** none.
- **API:** `GET /api/check_entitlements?feature_codes=a,b`. MCP: chat ✓, Assistant: deny.
- **Effects:** proxies to the Kiln server using the Copilot key. Returns `{code: bool}`.
- **Skill coverage:** `knowledge/app_help.md`, `knowledge/api_docs/get_api_check_entitlements.md`.

### List custom models (and the providers that accept them)
- **UI:** `/settings/providers/add_models` on load.
- **API:**
  - `GET /api/settings/available_providers` returns built-ins with keys set (`provider_type:"builtin"`) plus OpenAI-compatible providers (`"custom"`).
  - `GET /api/settings/user_models` returns registry entries plus legacy `custom_models` converted to entries without an `id`.

  Both are MCP: chat ✓, Assistant: deny.
- **Skill coverage:** `knowledge/provider_setup.md`, `knowledge/api_docs/get_api_settings_user_models.md`, `knowledge/api_docs/get_api_settings_available_providers.md`.

### Add custom model
- **UI:** `/settings/providers/add_models`. "Add Model" dialog with Provider (select), Model ID, optional Display Name, and "Advanced" overrides: Supports Structured Output, Structured Output Mode, Logprobs, Function Calling, Vision, Reasoning Capable, Parser.
- **API:** `POST /api/settings/user_models` (studio_server.provider_api). MCP: chat ✓, Assistant: deny.
- **Inputs:** a `UserModelEntry`: `{provider_type: "builtin"|"custom", provider_id, model_id, name?, overrides?, id? (auto uuid)}`.
  - For builtin, `provider_id` must be a `ModelProviderName` with its keys configured. For custom, it must be an existing OpenAI-compatible provider name.
  - An exact duplicate returns 400.
  - [UI-LOGIC] The UI sends `overrides.structured_output_mode: "json_schema"` **by default**, even when Advanced is not opened, because that override's default value is `json_schema`.
  - Other overrides are sent only when set. Possible values:
    - `supports_structured_output`, `supports_logprobs`, `supports_function_calling`, `supports_vision`, `reasoning_capable`: booleans.
    - `structured_output_mode`: one of `json_schema`, `function_calling`, `function_calling_weak`, `json_mode`, `json_instruction_and_object`, `json_instructions`, `json_custom_instructions`.
    - `parser`: `r1_thinking`.
  - `provider_type` is taken from the selected provider's `provider_type`.
- **Effects:** appends to `user_model_registry` in `settings.yaml`. The model appears in `available_models` as untested.
- **Skill coverage:** `knowledge/provider_setup.md` (Custom Models), `knowledge/api_docs/post_api_settings_user_models.md`.

### Remove custom model
- **UI:** `/settings/providers/add_models`, row menu "Remove".
- **API:** `DELETE /api/settings/user_models?id=<id>`. For legacy entries without an `id`, use `?provider_type=&provider_id=&model_id=`. MCP: chat ✓, Assistant: deny.
- **Effects:** removes the entry from the registry, or the legacy `custom_models` entry `"<provider>::<model>"`. Returns 404 if not found.
- **Agent notes:** [UI-LOGIC] use `id` when it is present, otherwise the tuple.
- **Skill coverage:** `knowledge/api_docs/delete_api_settings_user_models.md`.

### List available (runnable) models
- **UI:** global stores (`load_available_models`, `load_available_embedding_models`, `load_available_reranker_models` in `lib/stores.ts`) behind every model picker.
- **API:**
  - `GET /api/available_models`
  - `GET /api/available_embedding_models`
  - `GET /api/available_reranker_models`

  All MCP: chat ✓, Assistant: allow.
- **Effects:** read-only. Models are grouped by connected provider, with capability flags. The result includes Ollama and Docker installed models, fine-tunes, user models and OpenAI-compatible providers.
- **Skill coverage:** `knowledge/provider_setup.md`, `knowledge/model_work.md`, and the api_docs for each route.

### List Kiln's built-in model catalog (IDs and names)
- **UI:** `GET /api/providers/models` via `load_model_info()`, used for friendly names everywhere. The embedding and reranker variants have no UI caller.
- **API:**
  - `GET /api/providers/models`
  - `GET /api/providers/embedding_models`
  - `GET /api/providers/reranker_models`

  All MCP: chat ✓, Assistant: allow.
- **Skill coverage:** the api_docs for each route.

### Browse models (model browser page)
- **UI:** `/models`. Search box, provider filter, capability filter (default "featured"), sort by name, "Clear filters", and a per-model expandable list of providers. Models whose provider is not connected are dimmed, and a "Connect to Provider" dialog links to `/settings/providers`.
- **API:** none for the catalog. The page fetches `https://remote-config.getkiln.ai/kiln_config_v2.json` directly and prices from `https://models.dev/api.json`. It uses `available_models` and `GET .../tasks/{task_id}` for connection state and task context.
- **Agent notes:** [UI-LOGIC] the agent-side equivalent is the model_info service:
  - `GET /api/model_info/models` with `search`, `featured`, `provider`, `family`, `tags`, `supports_tools`, `supports_vision`, `has_thinking_levels`, `reasoning_model`, `open_weights`, `include_not_available`, `include_deprecated`, `include_notes`, `sort=featured|price|newest`, `limit` (at most 200) and `offset`.
  - `GET /api/model_info/model_details?model_id=&provider=`.
  - `GET /api/model_info/providers`.

  All MCP: chat ✓ (plus tuner_build and tuner_plan), Assistant: allow. Prices come from models.dev on the server.
- **Skill coverage:** `knowledge/model_work.md`, the api_docs for the `get_api_model_info_*` routes.

### Try a model / create a run config from the model browser
- **UI:** `/models`. "Try" goes to `/run?model=<provider>/<model>`. Clicking a model or provider row opens `CreateNewRunConfigDialog` for the current task, then goes to `/optimize/<project>/<task>`.
- **API:** run-config creation, documented in the Run Configs area (`POST /api/projects/{project_id}/tasks/{task_id}/run_configs`).
- **Agent notes:** the UI picks the first connected provider for the model (`findFirstConnectedProvider`).
- **Skill coverage:** `knowledge/model_create_configs.md`.

### Read app settings
- **UI:** used internally: onboarding checks, provider status, PostHog identify.
- **API:**
  - `GET /api/settings` returns every setting, with secrets as `"[hidden]"`. The nested `api_key` in `openai_compatible_providers` and `pat_token`/`oauth_token` in `git_sync_projects` are also hidden.
  - `GET /api/settings/{item_id}` returns `{item_id: value|null}`.

  Both MCP: chat ✓, Assistant: deny.
- **Skill coverage:** `knowledge/app_help.md`, `knowledge/api_docs/get_api_settings.md`, `knowledge/api_docs/get_api_settings_item_id.md`.

### Update app settings (generic)
- **UI:** onboarding registration only. There is no general settings editor.
- **API:** `POST /api/settings` with a dict of `str -> int|float|str|bool|list|null`. MCP: ✗, Assistant: deny.
- **Effects:** merges into `settings.yaml` and returns the settings with secrets hidden. It can write any key, including provider keys, `projects`, `autosave_runs`, `enable_demo_tools`, `skip_models_dev` and `custom_mcp_path`.
- **Agent notes:** some settings have no UI at all (for example `autosave_runs`, `disable_model_cache`, `enable_demo_tools`). They are settable only through this non-MCP route or by editing the file.
- **Skill coverage:** none.

### Open application logs folder
- **UI:** `/settings`, row "Application Logs" (`lib/utils/logs.ts`).
- **API:** `POST /api/open_logs`. MCP: ✗, Assistant: approval("This will open an external application to view logs. Allow?").
- **Effects:** opens the OS file browser at the log directory.
- **Skill coverage:** `knowledge/app_help.md` (ask the user to open the logs).

### Check for app update
- **UI:** `/settings/check_for_update` ("Check Again", and "Download" links to the release). A Settings home callout appears when an update exists. The check runs on every `(app)` layout mount.
- **API:** none. The page calls `https://api.github.com/repos/Kiln-AI/Kiln/releases/latest` directly and compares it with the bundled `lib/version`.
- **Skill coverage:** none.

### Get agent connection instructions (connect your agent)
- **UI:** `/settings/connect_agent` (and a Settings home callout). Shows the setup prompt `Install Kiln's app, skill, and MCP following the guide here: https://kiln.app/install.md`, plus the MCP URL when the server is not at `http://localhost:8757`. "Set Up Manually" shows the MCP server URL, which is `<origin>/mcp`.
- **API:** none. The prompt is computed client-side in `connect_agent.ts`. The related `GET /api/mcp/info` (default role, role URL paths, saved-files folders) is MCP: ✗ and Assistant: deny, and has no UI caller.
- **Skill coverage:** n/a (this is how agents arrive).

### Grant code trust to a project
- **UI:** `/settings/trust_code/[project_id]`. Agents link users here. The page loads the project name and the trust state, then the user clicks "I Trust This Code".
- **API:**
  - `GET /api/projects/{project_id}` (name).
  - `GET /api/projects/{project_id}/add_code_trust` (eval_api; MCP: chat ✓, Assistant: deny) returns `{trusted}`.
  - `POST /api/projects/{project_id}/add_code_trust` (MCP: ✗, Assistant: deny).
- **Effects:** in-memory trust for this app session only. It is lost on restart. It allows new code tools and code evals to run, with no sandbox.
- **Preconditions:** the user's consent.
- **Agent notes:** [HUMAN-ONLY?] Granting is intentionally not exposed over MCP. An agent can only read the state.
- **Skill coverage:** `client_guidance/chat/using_kiln_from_chat.md`, `knowledge/code_tools.md`, `knowledge/code_tool_authoring.md`.

### Ping server
- **UI:** none.
- **API:** `GET /ping` (kiln_server.server). MCP: chat ✓ (all roles), Assistant: allow.
- **Skill coverage:** `knowledge/api_docs/get_ping.md`.

### Open the Kiln Assistant and check access
- **UI:** `/assistant` and the docked chat bar. If Kiln Pro is not connected, the page shows `AssistantProRequired`, which links to `/assistant/pro_auth`. On load the UI checks the version policy and shows upgrade banners.
- **API:**
  - `GET /api/provider/verify_kiln_copilot_api_key` (chat ✓, allow).
  - `GET /api/chat/version_policy` (chat.routes; MCP: chat ✓, Assistant: deny) returns `{required, upgrade_nudge_version}` and degrades to "no banner" on any error.
- **Preconditions:** a Kiln Pro key.
- **Skill coverage:** `knowledge/api_docs/get_api_chat_version_policy.md`.

### Send a message to the Kiln Assistant
- **UI:** the chat input in `/assistant` or the chat bar (`routes/(app)/assistant/chat.svelte`, `lib/chat/streaming_chat.ts`). A cost disclaimer must be acknowledged once (localStorage `kiln_chat_cost_disclaimer_v1_ack`).
- **API:** `POST /api/chat` (SSE `text/event-stream`). MCP: ✗, Assistant: deny.
- **Inputs:** `{messages: [{role, content}] (usually only the new user turn), trace_id?}`. `trace_id` is the session id from the earlier `kiln_chat_trace` event, used for continuation.
- **Effects:**
  - Proxies to Kiln Copilot `/v1/chat/` with the Copilot key, and uses Kiln Pro.
  - Server-side tools run in up to 100 rounds. The main tool is `call_kiln_api` against this local server, gated by each route's `policy` and `approval`.
  - Tools that need approval are streamed as a `tool-calls-pending` event.
  - A `CHAT_CLIENT_VERSION_TOO_OLD` code means the app must be upgraded.
- **Agent notes:** this is another agent. An external agent should call the Kiln API directly rather than drive the Assistant.
- **Skill coverage:** none (out of scope for external agents).

### Approve or deny Assistant tool calls
- **UI:** `tool_approval_box.svelte`: Approve or Reject for each pending call, with the route's approval text.
- **API:** `POST /api/chat/execute-tools` with `{trace_id, tool_calls:[{toolCallId, toolName, input, requiresApproval}], decisions:{toolCallId: bool}}`. Returns a continued SSE stream. MCP: ✗, Assistant: deny.
- **Effects:** executes the approved calls locally. A denied call returns "The user did not accept the toolcall". The conversation then continues upstream.
- **Skill coverage:** none.

### Start a new Assistant chat
- **UI:** "New Chat" button (`/assistant`, chat bar).
- **API:** none. The client resets its state, and the next `POST /api/chat` is sent without `trace_id`.
- **Skill coverage:** n/a.

### Browse Assistant chat history / load a session
- **UI:** "History" button, then the `chat_history.svelte` list. Clicking an item loads it, and the chat continues with `trace_id = session id`.
- **API:**
  - `GET /api/chat/sessions?limit=50&offset=0`
  - `GET /api/chat/sessions/{session_id}` returns `{id, task_run:{trace:[messages]}}`.

  Both MCP: chat ✓, Assistant: deny.
- **Effects:** read-only. Proxies to Kiln Copilot. Needs Kiln Pro.
- **Skill coverage:** `knowledge/api_docs/get_api_chat_sessions.md`, `knowledge/api_docs/get_api_chat_sessions_session_id.md` (route docs only).

### Delete an Assistant chat session
- **UI:** the History list, delete icon on a row.
- **API:** `DELETE /api/chat/sessions/{session_id}` (returns 204). MCP: chat ✓, Assistant: deny.
- **Effects:** deletes the session on Kiln Copilot's server. This is permanent.
- **Skill coverage:** `knowledge/api_docs/delete_api_chat_sessions_session_id.md` only.

### Git Auto Sync behaviour on every write (implicit)
- **UI:** implicit. Every mutating call on a git-synced project.
- **API:** `GitSyncMiddleware` (`app/desktop/git_sync/middleware.py`) wraps `POST`, `PUT`, `PATCH` and `DELETE` under `/api/projects/{id}/...` when `sync_mode=="auto"`.
- **Effects:**
  - Takes a write lock, pulls, writes, commits and pushes.
  - On failure it rolls back the change.
  - Error mapping:
    - 401: git auth expired, re-import.
    - 503: remote unreachable, or another save is in progress.
    - 409: sync conflict, retry.
    - 500: corrupt repo.
- **Agent notes:**
  - An agent calling the API over MCP gets this behaviour automatically. It should retry on 409 or 503.
  - It must never edit files in `~/Kiln Projects/.git-projects/` directly.
- **Skill coverage:** none.

## API routes with no UI

| Route | What it does | MCP |
|-|-|-|
| `GET /ping` | Health check | chat ✓ |
| `GET /api/task_summaries` | Workspace-wide projects and tasks with truncated instructions | chat ✓ |
| `GET /api/projects/{project_id}/tasks/{task_id}/agent_overview` | Agent-tuned snapshot of a task and its components | chat ✓ |
| `GET /api/providers/embedding_models` | Built-in embedding model IDs and names | chat ✓ |
| `GET /api/providers/reranker_models` | Built-in reranker model IDs and names | chat ✓ |
| `GET /api/model_info/models` | Filterable, paged model catalog with prices and statuses | chat ✓ |
| `GET /api/model_info/model_details` | Full record for one model, per provider | chat ✓ |
| `GET /api/model_info/providers` | Providers with connected status and notes | chat ✓ |
| `GET /api/settings/{item_id}` | Read one setting | chat ✓ |
| `GET /api/check_entitlements` | Kiln Pro entitlement check | chat ✓ |
| `GET /api/mcp/info` | MCP role URLs and saved-files folders | ✗ |
| `GET /api/git_sync/oauth/callback`, `GET /api/git_sync/oauth/authorize` | Browser redirect targets for GitHub OAuth and App install (HTML) | ✗ |
| `PATCH /api/git_sync/config/{project_id}` with `sync_mode` | Switch auto or manual sync. The route has UI only for auth updates | ✗ |
| `POST /api/provider/connect_api_key` with `provider:"kiln_copilot"` | Connect Kiln Pro with a raw key. The UI uses OAuth instead | ✗ |

## Gaps for agent parity

**[NOT-MCP] gaps**
- Provider credentials:
  - `POST /api/provider/connect_api_key` and `POST /api/provider/disconnect_api_key` are not reachable.
  - Neither are `POST` and `DELETE /api/provider/openai_compatible`.
  - The agent cannot connect, disconnect or add OpenAI-compatible providers. The skill sends the user to `/settings/providers`. Also tagged [HUMAN-ONLY?] (secrets).
- `POST /api/provider/create_kiln_copilot_api_key` (Kiln Pro sign-in) is not reachable. Also tagged [HUMAN-ONLY?], because it needs Kinde OAuth in a browser.
- All 14 `/api/git_sync/*` routes have `roles: []`. An agent cannot:
  - import a project from git,
  - view, update or disable sync,
  - run the GitHub OAuth flow.

  The tokens and the OAuth flow suggest [HUMAN-ONLY?]. Read-only status (`GET /api/git_sync/config/{id}`, which is redacted) could be exposed safely.
- `POST /api/settings` is not reachable. The agent cannot:
  - set registration (`user_type`, `*_use_contact`),
  - change UI-less settings such as `autosave_runs`, `enable_demo_tools`, `disable_model_cache` or `skip_models_dev`.
- `POST /api/open_logs` and `POST /api/open_project_folder/{id}` are not reachable. They are local desktop side effects. An agent can read the project `path` from `GET /api/projects` instead, but nothing exposes the log file location.
- `GET /api/select_kiln_file` is not reachable. It is a native file dialog, and an agent passes `project_path` directly to `import_project`.
- `POST /api/projects/{project_id}/add_code_trust` is not reachable (only GET is). Also tagged [HUMAN-ONLY?] by design: the agent links the user to `/settings/trust_code/{project_id}`.
- `POST /api/chat` and `POST /api/chat/execute-tools` (the Kiln Assistant) are not reachable. External agents get only session list, get and delete.

**[NO-API] gaps**
- "Current project/task" is localStorage-only (`ui_state`). An agent cannot set the task the user sees in the UI. It can only deep-link, for example `/settings/edit_task/{p}/{t}`.
- There is no clone-task route: clone is UI orchestration (see [UI-LOGIC]).
- The model browser catalog and prices come from external URLs (remote-config.getkiln.ai, models.dev), not a Kiln route. Use `/api/model_info/*` instead.
- The update check uses the GitHub releases API directly. No Kiln route reports the app version or update status.
- Registration posts the name and email to `kiln.app/api/subscribe_to_newsletter` from the browser. No local route does this.

**[UI-LOGIC] gaps**
- Clone task: GET the task, set `name="Copy of <name>"`, drop `id`, and POST `{name, description, instruction, requirements, thinking_instruction, turn_mode, input_json_schema, output_json_schema}`. Runs, prompts, run configs, evals, specs and `default_run_config_id` are not copied.
- Task and project names: the UI trims and collapses whitespace (`normalize_filename_string`) before posting. Project rename keeps the old folder name.
- Task schemas: the visual editor always emits object schemas with `required[]` and `additionalProperties:false`, and keys derived from the property titles. Multi-turn tasks send no schemas.
- Add custom model: the UI injects `overrides.structured_output_mode: "json_schema"` by default. An agent posting without overrides gets different behaviour from the UI default.
- Provider "connected" state: the UI infers it from which `GET /api/settings` keys are non-null (some providers need two keys). The UI also rejects Ollama below 0.5.0 and providers with zero installed models, even though the server returns 200.
- Import (local): after import, setup checks the task count to decide between create-task and select-task. The UI always sends `trusted=true` after its own trust page, and retries with `remove_conflicting_id=true` only on user request after a 409.
- Git import wizard: an 8-call sequence with temp clone, then rename, then save, branch defaulting, auto-selecting a single project, and stale-clone recovery. It is all client-driven.
- Onboarding redirect rules (no projects, no current task, unregistered) live only in `routes/+layout.svelte`.
- The work registration form blocks a hard-coded list of personal email domains (UI only).

**[NO-SKILL] gaps**
- Clone task: not described anywhere in the skill.
- Delete task, and its side effect of archiving the `kiln_task` tool servers that point to the task: api_doc only.
- Remove (unregister) project, edit project, import project via API including the `trusted` and `remove_conflicting_id` semantics: api_docs only. The knowledge files only deep-link to `/settings/import_project`.
- Git Auto Sync: no knowledge file on its API behaviour for agents (409/503 retry, never editing `.git-projects`). There is only the human doc `references/docs/collaboration/automatic-git-sync.md`.
- Legacy task requirements, and `rating_options`: api_doc only.
- Kiln Assistant sessions (list, get, delete), version policy: api_docs only. No guidance on how they relate to the Assistant.
- App settings beyond reading (registration, generic settings keys) and the update check: no coverage.
- Embedding and reranker catalogs (`/api/providers/embedding_models`, `/api/available_reranker_models`): api_docs only. The `rag.md` knowledge file may reference them indirectly.

**[HUMAN-ONLY?] gaps**
- Provider API keys, Kiln Pro OAuth sign-in, GitHub OAuth and PATs for git sync, and granting code trust. These look deliberately excluded from MCP.
- `DELETE /api/projects/{project_id}/tasks/{task_id}` is chat-MCP reachable even though the Kiln Assistant policy is `deny`. It is a permanent `rmtree`, recoverable only via git sync history. The same pattern applies to these chat-reachable routes that the Assistant denies:
  - `DELETE /api/delete_project/{id}` (unregister only),
  - `DELETE /api/chat/sessions/{id}` (permanent, remote),
  - `POST` and `DELETE /api/settings/user_models`,
  - the Ollama and Docker connect routes.
- `POST /api/import_project` with `trusted=true` is chat-reachable. The external agent must obtain the user's trust confirmation itself, because no server-side approval gate exists for MCP callers.

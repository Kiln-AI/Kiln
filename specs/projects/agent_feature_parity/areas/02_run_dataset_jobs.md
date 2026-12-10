# Running Tasks, Dataset, Ratings/Feedback, Repairs, Data Import, Issues, and Background Jobs

## Overview

This area covers running a task against a model (single-turn and multi-turn conversations), the task's dataset of runs (list, sort, filter, tag, delete, import from CSV), per-run human review (overall and requirement ratings, written feedback, tags, repairs), and the in-memory background-job system (list, inspect, pause, resume, cancel, clear, wait). Every saved run is a `TaskRun` (`libs/core/kiln_ai/datamodel/task_run.py`) with a `TaskOutput` + `TaskOutputRating` + `DataSource` (`libs/core/kiln_ai/datamodel/task_output.py`). Written feedback is a `Feedback` child of the run (`libs/core/kiln_ai/datamodel/feedback.py`, `FeedbackSource` enum in `datamodel_enums.py`). Multi-turn conversations are chains of `TaskRun`s linked by `parent_task_run_id`. Each run's trace is the full transcript up to that turn. On disk, runs are stored at `<project>/tasks/<task>/runs/<run>/task_run.kiln` (relationship `filesystem_name="runs"`, `task.py:133`). Feedback is stored in a `feedback/` child folder of the run. Background jobs (`app/desktop/studio_server/jobs/`) are **in memory only**: `JobRecord` is never persisted, and a server restart loses every job. Per-attempt error logs are JSONL files at `$TMPDIR/kiln_jobs/<run_id>.job.jsonl` (`jobs/error_log.py`). "Issues" have no separate data model. An issue is a `Spec` whose `properties.spec_type == "issue"` (`libs/core/kiln_ai/datamodel/spec_properties.py:111`), backed by an `Eval`. Legacy issue evals use `EvalTemplateId.issue = "kiln_issue"` (`eval.py:76`). The full spec/eval lifecycle belongs to the Specs/Evals area.

## UI surface

| Page route | Purpose |
|-|-|
| `/run` (`routes/(app)/run/+page.svelte`) | Run the current task. Single-turn: input form (plaintext or schema form), Options sidebar (saved run config dropdown + run config component), output, trace, rating sidebar, repair. Multi-turn: chat composer that creates the root turn, then redirects to the dataset run page. URL params `?model=`, `?tool_id=`, `?run_config_id=` pre-fill the options. |
| `/dataset/[project_id]/[task_id]` (`+page.svelte`) | Dataset list built from run summaries. The UI sorts, filters by tag and paginates client-side. Select mode supports bulk Add Tags, Remove Tags and Delete. The "Add Data" button links to `add_data`. Shows an empty intro when the task has no runs. |
| `/dataset/[project_id]/[task_id]/[run_id]/run` | Run detail. Single-turn: input, properties, and the shared `Run` component (output, trace, raw data, rating, feedback, tags, repair). Multi-turn: chat transcript with an append composer, fork-from-turn, an OpenEnv-session check, "New Chat", and an Options sidebar. Toolbar: delete, prev/next (with keyboard shortcuts). |
| `/dataset/[project_id]/[task_id]/add_data` | Pick a data source: Synthetic Data (links to the `/generate` area), Add CSV (`upload_dataset_dialog.svelte`), Manually Run Task (links to `/run`), or Manually Tag Existing Data (instructions only). The `?reason=generic\|eval\|fine_tune`, `?splits=tag:0.8,tag2:0.2`, `?eval_id=`, `?template_id=`, `?tool_id=`, `?eval_link=` and `?finetune_link=` params change the options and the split tagging. |
| `/jobs` (`routes/(app)/jobs/+page.svelte`) | Temporary test page titled "Jobs (temporary test page)". It has a "Start test job" button (no-op job) and the `JobsTable`. |
| Jobs dialog (`lib/components/jobs_dialog.svelte`, opened from the sidebar rail or the user menu) | Global modal with `JobsTable` for the current project. Shown **only when `PUBLIC_ENABLE_JOBS === "true"`** (`routes/(app)/+layout.svelte:37`). |
| `/specs/[project_id]/[task_id]/spec_builder?type=issue` | Where issues are created (the Specs area). Listed here only because the Issues feature lives there. |

## Actions

### Run a task (single-turn)
- **UI:** `/run`. Fill in Input (plaintext textarea, or a generated form when the task has `input_json_schema`), pick options in the sidebar, then click **Run** (or press Cmd/Ctrl+Enter via `FormContainer` `keyboard_submit`).
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/run` (kiln_server.run_api). MCP: chat ✓. Assistant: approval("Run task with LLM?"). eval_data=item.
- **Inputs:** `run_config_properties` (required). This is either a `KilnAgentRunConfigProperties` (`type:"kiln_agent"`, `model_name`, `model_provider_name`, `prompt_id`, `top_p`, `temperature`, `structured_output_mode`, optional `thinking_level`, `tools_config.tools[]`, `input_transform`) or an `McpRunConfigProperties` (`type:"mcp"`, `tool_reference`) (`libs/core/kiln_ai/datamodel/run_config.py`). Send exactly one of `plaintext_input` (tasks without an input schema) or `structured_input` (a JSON object, for tasks with an input schema). The server picks the field by schema and returns 400 when the needed one is null (`run_api.py` `missing_run_input_text`). Optional fields: `tags`, `task_run_config_id`, `openenv_reset_kwargs`, `parent_task_run_id` (multi-turn only). **UI-injected defaults:** `tags: ["manual_run"]` always (`run/run_request.ts`). `task_run_config_id` is set to the selected saved config id, or null when "custom" is selected. The UI requires a selected model unless the config is MCP (client-side check). For MCP configs the UI never sends `openenv_reset_kwargs`.
- **Effects:** Synchronously calls the model (paid) and returns the `TaskRun`. The run is saved to disk only when `Config.autosave_runs` is true (default true, env `KILN_AUTOSAVE_RUNS`). Otherwise the returned run has `id: null` and cannot be rated or repaired (`base_adapter.py:375`). Adapter failures return HTTP 500 with an `ErrorWithTrace` body that holds the partial trace. OpenEnv errors map to 400/404/409/502/503 with `{"message","code"}` (`_OPENENV_RUN_ERROR_STATUS`).
- **Preconditions:** The provider for the model is connected. Any tools, skills or OpenEnv server named in the config exist.
- **Agent notes:** Get the task (`GET /api/projects/{p}/tasks/{t}`) to learn whether it has `input_json_schema` and to read `turn_mode`. When reusing a saved run config, pass its `run_config_properties` (from `GET .../run_configs`) plus `task_run_config_id`, as the UI does. Add `tags:["manual_run"]` to match UI-created runs. A response the UI received while you switched tasks is not shown in the UI, but it is still saved under the original task.
- **Skill coverage:** `references/knowledge/create_task.md` ("Run the task, and drive a multi-turn conversation"); endpoint doc `knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run.md`.

### Configure run options for a run (model, prompt, tools, params, OpenEnv preset)
- **UI:** `/run` and the multi-turn run detail Options sidebar: `SavedRunConfigurationsDropdown` + `RunConfigComponent` (`lib/ui/run_config_component/`).
- **API:** None at send time. The component assembles `run_config_properties` client-side (`run_options_as_run_config_properties()`). It reads models, prompts, tools and run configs through other areas' routes. For OpenEnv, `get_openenv_reset_kwargs()` resolves the environment preset to `openenv_reset_kwargs`.
- **Inputs:** See the Run Configs area for the full schema.
- **Effects:** None on disk.
- **Agent notes:** [UI-LOGIC] `reset_kwargs_for_send` (`lib/utils/openenv.ts:373`) throws if the run options changed while the preset was being resolved. An agent builds `run_config_properties` and, if wanted, `openenv_reset_kwargs` itself. `openenv_reset_kwargs` is refused when the config's tools reach no environment.
- **Skill coverage:** `references/levers/*` (model, prompt, params, tool_config, input_transform, output_mode).

### Save current run options as a new run config
- **UI:** `/run` (or the multi-turn Options sidebar) → Saved configurations dropdown → "Save current options".
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/run_configs` (app.desktop.studio_server.eval_api). MCP: chat ✓ (+tuner_build). Assistant: allow.
- **Inputs:** `name` (the UI generates a memorable name when the name field is hidden, then normalizes it to a filename string), `run_config_properties`, and `provenance` (the UI injects `{origin:"human"}`).
- **Effects:** Creates a `TaskRunConfig` on disk. The UI then reloads task prompts, because saving creates a frozen prompt.
- **Agent notes:** Owned by the Run Configs area. Listed because it is reachable from the run page.
- **Skill coverage:** `knowledge/api_docs/run_configs_api_list.md`.

### Set a run config as the task default
- **UI:** Saved configurations dropdown → "Set as task default".
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}` body `{default_run_config_id}` (kiln_server.task_api). MCP: chat ✓. Assistant: approval("Allow agent to edit task? Ensure you backup your project before allowing agentic edits.").
- **Effects:** Updates `task.kiln`.
- **Skill coverage:** `knowledge/api_docs/patch_api_projects_project_id_tasks_task_id.md`.

### Clear the run form
- **UI:** `/run` → "Clear All" button (single-turn only).
- **API:** None (client-only. It resets the input and hides the output).
- **Skill coverage:** N/A.

### Start a multi-turn conversation (first turn)
- **UI:** `/run` when `task.turn_mode == "multiturn"`. Type in the `MultiturnComposer` (`mode="append"`, `allow_root_turn`) and send. On success the UI navigates to `/dataset/{p}/{t}/{new_run_id}/run`.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/run` with `parent_task_run_id: null`. MCP: chat ✓. Assistant: approval("Run task with LLM?").
- **Inputs:** `plaintext_input` (multi-turn tasks have no input schema; the UI always sends `structured_input: null`), `run_config_properties`, `tags: ["manual_run"]` (UI default in `lib/services/multiturn_send.ts`), and `openenv_reset_kwargs` (root turn only). **Unlike single-turn, the multi-turn composer does not send `task_run_config_id`.**
- **Effects:** Paid model call. Saves the root `TaskRun`. When OpenEnv tools are used, opens an in-process OpenEnv session for the conversation.
- **Agent notes:** Keep the returned `id`. The next turn passes it as `parent_task_run_id`.
- **Skill coverage:** `references/knowledge/create_task.md` ("Drive conversations (multiturn)").

### Continue a multi-turn conversation (append a turn)
- **UI:** Run detail (multi-turn) → composer at the bottom → send. The UI first shows an optimistic message, then navigates (replaceState) to the new leaf run.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/run` with `parent_task_run_id = <current leaf run id>`. MCP: chat ✓. Assistant: approval("Run task with LLM?").
- **Inputs:** As for the first turn. `openenv_reset_kwargs` is not sent for later turns. The run config may differ per turn, because the sidebar is pre-filled from the current run's `output.source.run_config` model and prompt.
- **Effects:** Paid model call. Creates a new `TaskRun` whose trace = parent trace + the new turn. The server returns 400 if the task is not multi-turn or the parent has no trace, 404 if the parent is missing, 403 (chat role) if the parent is in a withheld split, and 409 if the conversation was deleted while generating (the new run is then removed). OpenEnv refusals use the `openenv_*` codes (for example session ended, 409).
- **Preconditions:** The task is multi-turn. The parent run exists and has a trace.
- **Agent notes:** Sending from a run that already has children starts a new branch. The UI warns about this using `has_children` from the chain endpoint. To keep a single conversation, always pass the newest leaf. `GET /runs` lists only leaves.
- **Skill coverage:** `references/knowledge/create_task.md`.

### Fork a conversation from an earlier turn
- **UI:** Run detail (multi-turn) → the "Fork from this turn" icon on an assistant message (`lib/ui/trace/chat_message_actions.svelte`) → a fork composer (`mode="fork"`) opens with the transcript truncated → send. The icon is disabled when the run has an `openenv_episode` (`FORK_DISABLED_WITH_OPENENV`). Cancel/discard prompts appear if the composer text is dirty.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/chain` (run_api; MCP: chat ✓; Assistant: allow; eval_data=item), then `POST .../run` with `parent_task_run_id = <run id of turn K-1>`.
- **Inputs:** Chain response: `chain[] {run_id, turn_index (1-based), trace_start_index}`, `chain_broken`, `has_children`. The chain endpoint returns 400 for non-multi-turn tasks.
- **Effects:** A new branch: a new child run of an intermediate turn. Existing continuations are kept.
- **Agent notes:** [UI-LOGIC] `compute_forkable_run_ids` / `fork_target_from_assistant_block` (`[run_id]/run/fork_helpers.ts`). Forking "after" assistant message N continues from the run of the turn that ends at N. That is the chain entry whose `trace_start_index - 1` equals N, minus one turn: `parent_run_id` = the chain entry with `turn_index` = K-1. Turn 1 is never forkable. When `chain_broken` is true, entries with `trace_start_index` null cannot be forked.
- **Skill coverage:** `create_task.md` mentions the chain endpoint only ("Inspect chain"). Fork semantics are not documented → partial.

### Check whether a multi-turn conversation can continue (OpenEnv session)
- **UI:** Run detail (multi-turn, run has `openenv_episode`). Checked automatically on load and when the tab becomes visible. If ended, a warning plus a "New Chat" button replace the composer.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/openenv_session` (run_api). MCP: chat ✓. Assistant: allow. eval_data=item.
- **Effects:** Read-only. Returns `{state: "none"|"open"|"ended", message}`. Sessions live in the server process, so every session reports "ended" after a restart.
- **Skill coverage:** Endpoint doc only (`get_api_..._openenv_session.md`). No explanation elsewhere.

### Start a new chat from a run
- **UI:** Run detail (multi-turn) → "New Chat" toolbar button (or the button shown after the session ended) → navigates to `/run`.
- **API:** None (navigation). The equivalent API call is a root-turn `POST .../run`.
- **Skill coverage:** N/A.

### View run output, trace, intermediate outputs, and raw JSON
- **UI:** `Run` component (`routes/(app)/run/run.svelte`): Output, "Structure Valid" badge, Message Trace (`lib/ui/trace/trace.svelte`) or intermediate outputs (reasoning/chain_of_thought), "Show/Hide Raw Data" toggle, and the Copy button on outputs (`lib/ui/output.svelte`, clipboard). Multi-turn: `ChatTrace` with a per-message usage dialog and a "Show Raw Data" modal.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}` (run_api). MCP: chat ✓ (+tuner_build, tuner_plan). Assistant: allow. eval_data=item.
- **Effects:** Read-only.
- **Agent notes:** Responses are large. Use a `jq_filter` (for example `{input, output: .output.output, rating: .output.rating, tags, usage}`). The chat role gets 403 for runs in the val/test split of any eval. For readable text use the trace-text route (below).
- **Skill coverage:** `references/knowledge/project_status.md` (jq example); endpoint doc.

### View a run's trace as plain text
- **UI:** None.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/trace_text` (run_api). MCP: chat ✓ (+tuner roles). Assistant: allow. eval_data=item.
- **Effects:** Read-only, `text/plain`. Starts with the run id, cost, latency and tokens, then the system prompt and messages (`kiln_server/trace_text.py:281`). Tool definitions are not included.
- **Skill coverage:** `client_guidance/harness_tuner/recipes/trace_evidence.md`, `client_guidance/harness_tuner/api_calls.md`.

### View a sub-task (Kiln task tool) trace
- **UI:** Trace → tool message → "Subtask Message Trace" link → `tool_messages_dialog.svelte`.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}` using the `project_id`/`task_id`/`run_id` taken from the tool message's `kiln_task_tool_data` (the sub-task's own task). MCP: chat ✓. Assistant: allow.
- **Agent notes:** The ids come from the parent run's trace tool message, not from any list route.
- **Skill coverage:** none specific (`knowledge/subagents.md` covers sub-agents in general).

### View run usage (cost, tokens, latency)
- **UI:** Rating sidebar → "Usage" / "Total Usage" property list (`lib/ui/run_sidebar.svelte`).
- **API:** `GET .../runs/{run_id}` and, for older sub-task tool messages without `usage`, one `GET .../runs/{sub_run_id}` per sub-task run (recursive).
- **Agent notes:** [UI-LOGIC] Single-turn cost/tokens come from `run.usage`. Multi-turn uses `run.cumulative_usage` (falling back to `run.usage`), and latency is the sum of `trace[].latency_ms`. Sub-task usage missing from older trace tool messages is fetched and added (`lib/utils/run_subtask_usage.ts` `calculate_subtask_usage`, which deduplicates repeated sub-runs).
- **Skill coverage:** `knowledge/experiment_costing.md` (cost concepts). The UI's aggregation is not documented.

### View run properties
- **UI:** Run detail → Properties list ("See All" toggles the advanced ones): ID, Parent ID (link), Input Source, Output Model, Prompt (link), Available Tools/Skills, MCP Tool/Server, Created At, Topic (`input_source.properties.topic_path` with `>>>>>` → ` > `), Model Provider, Temperature, Top P, JSON Mode, Created By.
- **API:** `GET .../runs/{run_id}`, plus prompts, tools and model-info routes to resolve names.
- **Agent notes:** Older runs store the prompt id in `output.source.properties.prompt_builder_name` instead of `prompt_id`.
- **Skill coverage:** none.

### Rate a run (overall and per-requirement ratings)
- **UI:** Rating sidebar (`lib/ui/run_sidebar.svelte`) on `/run` output and on run detail. Overall: 5-star (`run/rating.svelte`; clicking the current value clears it). Requirement rows: five_star / pass_fail (1, 0) / pass_fail_critical (1, 0, -1). Each click saves immediately.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/rating_options` (task_api; MCP: chat ✓; Assistant: allow), then `PATCH /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}` (run_api; MCP: chat ✓; Assistant: approval("Allow agent to edit run? Ensure you backup your project before allowing agentic edits."); eval_data=item).
- **Inputs:** PATCH body `{"output":{"rating":{"value": <1-5|null>, "type":"five_star", "requirement_ratings": {<req_id>: {"value": v, "type": <req.type>} | null}}}}`. Value rules (`TaskOutputRating`): five_star 1–5, pass_fail 1.0/0.0, pass_fail_critical 1.0/0.0/-1.0. Requirement ids are task requirement ids or, for eval output scores, `"named::<score name>"`.
- **Effects:** Rewrites `task_run.kiln`. Sync. The UI also fires a posthog `save_ratings` event.
- **Agent notes:** [UI-LOGIC] (1) Which requirements to show: `rating_options_for_sample` (`lib/stores.ts:606`) keeps options where `show_for_all` is true or any of `show_for_tags` is among the run's tags (eval golden-set tags come from `eval_configs_filter_id="tag::<tag>"`). (2) The UI always sends `type:"five_star"` for overall and the requirement's own `type` per requirement. It sends `null` for unrated requirements. (3) PATCH uses `deep_update` (`run_api.py`): nested dicts merge, a `null` value **deletes** the key, lists replace wholesale, and `eval_source` cannot be sent (400). A partial `{"output":{"rating":{...}}}` therefore keeps the rest of `output`. (4) When loading, the UI shows a requirement rating only if its stored `type` matches the requirement's current type.
- **Skill coverage:** `references/docs/reviewing-and-rating.md` (concepts and rating types). `create_task.md:135` notes "deep-merged". The rating PATCH body shape and the rating-options visibility rule are not documented → partial.

### Add written feedback to a run
- **UI:** Rating sidebar → "Add Feedback" → dialog textarea → Save.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback` (feedback_api). MCP: chat ✓. Assistant: allow. eval_data=item.
- **Inputs:** `feedback` (string, min length 1; the UI trims it), `source` (enum `FeedbackSource`: `"run-page"` | `"spec-feedback"`; **the UI injects `"run-page"`**).
- **Effects:** Creates a `Feedback` file under the run (with `created_by` = the user).
- **Skill coverage:** Endpoint doc + `knowledge/api_docs/feedback_api_list.md` only.

### View all feedback on a run
- **UI:** Rating sidebar shows the last 3 entries. Clicking opens the "All Feedback" dialog, with client-side sort by Created By or Created At.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback` (feedback_api). MCP: chat ✓. Assistant: allow. eval_data=item.
- **Skill coverage:** Endpoint doc only.

### Delete feedback
- **UI:** "All Feedback" dialog → row menu → Delete (no confirmation).
- **API:** `DELETE /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback/{feedback_id}` (feedback_api). MCP: chat ✓. Assistant: allow. No eval_data rule.
- **Effects:** Permanently deletes the feedback file.
- **Skill coverage:** Endpoint doc only.

### Edit tags on one run
- **UI:** Rating sidebar → "Tags" `TagPicker` (add or remove one tag). Each change saves the whole list.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/tags` (for suggestions; MCP: chat ✓; Assistant: allow), then `PATCH .../runs/{run_id}` body `{"tags":[...full list...]}` (Assistant: approval("Allow agent to edit run? ...")).
- **Inputs:** Tags cannot be empty or contain spaces (`TaskRun.validate_tags`). **[UI-LOGIC]** The UI trims and replaces whitespace with `_` (`lib/ui/tag_dropdown.svelte:43`).
- **Effects:** Rewrites the run file. A list in PATCH replaces the stored list.
- **Agent notes:** Use `POST .../runs/edit_tags` instead to add or remove without read-modify-write. It also has no Assistant approval.
- **Skill coverage:** `references/docs/organizing-datasets.md` (tag concepts).

### Generate a repair (LLM)
- **UI:** `Run` component. "Repair Output" appears when the overall rating is set, is not 5, and no repaired output exists. Enter "Repair Instructions" → "Attempt Repair". Only enabled when `output.source.type` is `human` or `synthetic` (`REPAIR_ENABLED_FOR_SOURCES`). Other sources show a warning.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/generate_repair` (app.desktop.studio_server.repair_api). MCP: chat ✓. Assistant: approval("Generate a repair using LLM?"). eval_data=item.
- **Inputs:** `evaluator_feedback` (required; the UI requires a non-empty trimmed value), and `model_name` + `provider` (optional, must be sent together, else 422). Without an override the server uses `output.source.properties.model_name`/`model_provider` (and `structured_output_mode`, `temperature`, `top_p`) of the original run. It returns 422 if those are missing. The prompt is always `simple_prompt_builder`.
- **Effects:** Paid model call. Returns a **non-persisted** `TaskRun` (the repair candidate). Nothing is written.
- **Preconditions:** The run is saved (has an id). The provider is connected.
- **Agent notes:** The rating gate (not 5 stars) and the source-type gate are UI-only. The API accepts any run. Keep the returned TaskRun object to pass to save_repair.
- **Skill coverage:** `references/docs/repairing-responses.md` (concept); endpoint doc.

### Choose a different repair model
- **UI:** "Repair Output" → "Select different model" → "Repair Model" dialog (`AvailableModelsDropdown`, Reset, Save).
- **API:** None. The override is stored in browser `localStorage` under the key `kiln_repair_model_override:{project_id}:{task_id}` and later sent as `model_name`/`provider` on generate_repair.
- **Agent notes:** [UI-LOGIC] This is a per-task, per-browser preference. An agent passes `model_name` + `provider` on each `generate_repair` call.
- **Skill coverage:** none.

### Accept a generated repair
- **UI:** After a repair is generated → review → "Accept Repair (5 Stars)".
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/save_repair` (repair_api). MCP: chat ✓. Assistant: allow. eval_data=item.
- **Inputs:** `repair_run` (the full TaskRun returned by generate_repair), `evaluator_feedback` (the same instructions; the UI sends `""` if missing).
- **Effects:** Sets `repair_instructions` and `repaired_output` on the run and saves it. If `repair_run.output.source` is missing or `human`, the server rewrites it to `{type:"human", properties:{created_by:<user_id>}}`. Validation: `repaired_output.rating` must be null, the output must match `output_json_schema`, and instructions and output must both be set (`task_run.py:333`). The overall rating is **not** changed. "5 Stars" is only UI wording: a repaired run counts as complete.
- **Skill coverage:** `docs/repairing-responses.md`; endpoint doc.

### Manually edit a repair, then save it
- **UI:** After a repair is generated → "Edit" → `output_repair_edit_form.svelte` (JSON is pretty-printed for structured tasks) → submit.
- **API:** `POST .../runs/{run_id}/save_repair` with `repair_run.output.output` = the edited text and `repair_run.output.source = {type:"human", properties:{created_by:"unknown"}}`. The server replaces `created_by` with the user id.
- **Agent notes:** The UI only allows editing a generated repair. An agent can send any TaskRun-shaped `repair_run` (it must validate as a `TaskRun`, so include `input` and `output`). It can also `PATCH` the run with `repair_instructions` + `repaired_output` together.
- **Skill coverage:** none beyond the endpoint doc.

### Retry a repair (discard the unsaved candidate)
- **UI:** "Retry Repair" button.
- **API:** None (it clears the in-memory candidate). Call generate_repair again.
- **Skill coverage:** N/A.

### Delete a saved repair
- **UI:** "Repair Output" (repair complete) → "Delete Repair" link → browser `confirm()`.
- **API:** `PATCH .../runs/{run_id}` body `{"repair_instructions": null, "repaired_output": null}`. Assistant: approval("Allow agent to edit run? ...").
- **Effects:** Removes both fields (with deep_update, null deletes the key). Cannot be undone.
- **Agent notes:** Both fields must be cleared together (validator).
- **Skill coverage:** none.

### List the dataset (run summaries)
- **UI:** `/dataset/{p}/{t}` table loads on page open.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs_summaries` (run_api). MCP: chat ✓. Assistant: allow. eval_data=exclude.
- **Inputs:** `exclude_eval_sets` (repeatable `train|val|test`). **The chat MCP role must pass at least `["val","test"]` or it gets 403** (`EvalAccess.require_excluded_splits`). The UI passes nothing.
- **Effects:** Read-only. Returns leaf runs only (multi-turn intermediates and eval-generated runs are hidden). Each `RunSummary` has `id, rating, created_at, input_preview, output_preview, repair_state ("Repaired"|"NA"|"No output"|"No repair needed"|"Repair needed"|"Unknown"), model_name, input_source, tags`.
- **Skill coverage:** `references/knowledge/project_status.md`; `docs/organizing-datasets.md`.

### List full runs (with optional filters)
- **UI:** Not on dataset pages (used internally by eval/spec flows: `lib/api/v2_eval_api.ts`, `lib/utils/task_sample_example.ts`).
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs` (run_api). MCP: chat ✓. Assistant: allow. eval_data=exclude.
- **Inputs:** `limit` (≥1, newest first), `run_ids` (repeatable), `exclude_eval_sets` (chat: must include val and test).
- **Skill coverage:** Endpoint doc; `calling_the_kiln_api.md` example.

### Sort the dataset
- **UI:** Click a column header (Rating, Repair State, Source, Model, Created At, Input Preview, Output Preview). Clicking again toggles direction. The state is stored in the URL (`?sort=&order=`). Default: `created_at desc`.
- **API:** None. Client-side sort (`sortFunction` in `dataset/[project_id]/[task_id]/+page.svelte`).
- **Agent notes:** [UI-LOGIC] Rating sorts by `rating.value` (missing = -1). Model sorts by display name. Preview columns sort case-insensitively. Empty values go last.
- **Skill coverage:** `docs/organizing-datasets.md` ("Sort and Filter", UI-level).

### Filter the dataset by tags
- **UI:** "Filter" button → `FilterTagsDialog` (add or remove filter tags; shows remaining tag counts). Stored in the URL as repeated `?tags=`.
- **API:** None. Client-side: a run must carry **all** filter tags (AND).
- **Agent notes:** [UI-LOGIC] Filter `runs_summaries` locally. Tag counts per task: `GET .../tags` (leaf runs only; includes held-out runs because that route has no eval_data rule).
- **Skill coverage:** `docs/organizing-datasets.md`.

### Paginate the dataset
- **UI:** Page buttons below the table (`?page=`), 1000 rows per page.
- **API:** None (client-side slice).
- **Skill coverage:** N/A.

### Select runs (multi, shift-range, select all)
- **UI:** "Select" toggles select mode. Row click toggles a run. Shift-click selects a range. The header checkbox selects or clears all *filtered* runs. Changing filters clears the selection.
- **API:** None (client-only. It produces the `run_ids` for the bulk actions).
- **Skill coverage:** `docs/organizing-datasets.md` ("Batch Editing").

### Bulk add tags to selected runs
- **UI:** Select mode → "Tag" menu → "Add Tags" → TagPicker → "Add Tags".
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/runs/edit_tags` (run_api). MCP: chat ✓. Assistant: allow. No eval_data rule.
- **Inputs:** `run_ids` (required list), `add_tags` (list), `remove_tags` (list or null). For "Add", the UI forces `remove_tags` to `[]`.
- **Effects:** Saves only runs whose tags change. Processes in batches of 500. If any id is not found, returns 500 with `{"failed_runs": [...], "error": "Runs not found"}`, but the found runs **are** still updated (partial success).
- **Agent notes:** The chat role can tag runs in withheld splits (no item check).
- **Skill coverage:** `references/knowledge/create_eval.md` (uses edit_tags for golden/split tags); endpoint doc.

### Bulk remove tags from selected runs
- **UI:** Select mode → "Tag" → "Remove Tags" → pick from the tags present on the selected runs (with counts) → "Remove Tags".
- **API:** `POST .../runs/edit_tags` with `remove_tags`. The UI forces `add_tags` to `[]`.
- **Agent notes:** [UI-LOGIC] The "available tags" list is computed client-side from the selected summaries.
- **Skill coverage:** endpoint doc.

### Bulk delete selected runs
- **UI:** Select mode → trash button → "Delete N Runs" dialog ("This cannot be undone.") → Delete.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/runs/delete` (run_api). Body = a JSON array of run ids. MCP: chat ✓. Assistant: **deny**.
- **Effects:** Permanent delete. Multi-turn cascade: ancestors whose only remaining children are being deleted are deleted too. The cascade stops at an ancestor that has a live sibling or that an eval needs (`_collect_cascade_delete_runs`). Runs with `eval_source` cannot be deleted. Partial failures return 500 `{"failed_runs":[...], "error":"<reasons>"}` after deleting the rest. Releases the OpenEnv sessions of the deleted turns.
- **Agent notes:** Deleting a leaf can silently remove its whole conversation. Ask the user first (destructive).
- **Skill coverage:** endpoint doc only.

### View all tags of one run in the list
- **UI:** Click the tag cell ("tag +N") → "Tags" dialog.
- **API:** None (data comes from the summaries).

### Open a run, and navigate prev/next
- **UI:** Row click → `/dataset/{p}/{t}/{run_id}/run`. The filtered list of ids is passed in navigation state, which enables the Prev/Next toolbar buttons (keys ArrowLeft/ArrowRight). The breadcrumb returns to the dataset with the URL filters kept.
- **API:** `GET .../runs/{run_id}` (plus the task, prompts, tools, models, and `.../chain` for multi-turn).
- **Skill coverage:** `project_status.md` (reading a run).

### Delete a single run
- **UI:** Run detail → trash toolbar button (or the Backspace key on macOS, Delete elsewhere) → `DeleteDialog`.
- **API:** `DELETE /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}` (run_api). MCP: chat ✓. Assistant: **deny**.
- **Effects:** Permanent. Same multi-turn ancestor cascade as bulk delete. Returns 409 if the run has `eval_source` ("needed for an eval").
- **Skill coverage:** endpoint doc only.

### Create a run directly (no model call)
- **UI:** None.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/runs` (run_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `input` (string), `output` (string), `model_name`, `model_provider`, `adapter_name` (all required strings), `tags` (default `[]`), `rating` (optional `TaskOutputRating`).
- **Effects:** Saves a TaskRun with `input_source` and `output.source` = `synthetic` carrying those three properties. No trace. Output is validated against the task's output schema.
- **Agent notes:** No `parent_task_run_id`, so it cannot create multi-turn chains. Use the CSV import or `/run` for that.
- **Skill coverage:** endpoint doc only.

### Import runs from CSV (single-turn)
- **UI:** `add_data` → "Add CSV" → `upload_dataset_dialog.svelte` → choose a `.csv` → Upload. Afterwards a "Data Added" screen links back to the dataset, eval or fine-tune.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/runs/bulk_upload` (run_api), **multipart/form-data** fields `file` and optional `splits`. MCP: chat ✓ **by roles, but not callable in practice**: `call_kiln_api` only sends JSON or string bodies (`prepare_api_request` in `libs/core/kiln_ai/tools/built_in_tools/kiln_api_call_tool.py`). Assistant: allow.
- **Inputs:** CSV with a header row. Required columns `input`, `output`. Optional `reasoning`, `chain_of_thought`, `tags` (comma-separated; no spaces inside a tag). Unknown or missing headers are rejected with 422 and the row number. A multi-turn-shaped CSV sent to a single-turn task is detected and rejected.
- **Effects:** All-or-nothing save (rolled back on failure). Each run gets tags `imported` and `imported_<unix_ts>`. Source type is `file_import`. Returns `{success, filename, imported_count, imported_conversation_count:null}`.
- **Skill coverage:** `docs/organizing-datasets.md` ("Importing Data"). The endpoint doc wrongly says `Content Type: application/json`.

### Import multi-turn conversations from CSV
- **UI:** The same dialog, titled "Add Multiturn CSV to Dataset" when the route task is multi-turn. It includes a "Download sample CSV" link (static `/sample_multiturn.csv`).
- **API:** `POST .../runs/bulk_upload` (same as above).
- **Inputs:** Columns `trace` (required: a JSON list of `{role, content}`; must alternate user/assistant and end with assistant; no system messages; `reasoning_content` only on assistant messages and non-empty) and `tags` (optional).
- **Effects:** One row → a chain of N TaskRuns (one per assistant turn) linked by `parent_task_run_id`. The response includes `imported_conversation_count`.
- **Skill coverage:** none beyond the endpoint doc.

### Import a CSV with split tags (train/val/test or eval/golden proportions)
- **UI:** `add_data?splits=train:0.8,val:0.1,test:0.1` (or an eval/fine-tune reason link) → Add CSV. The dialog passes `tag_splits` from the URL.
- **API:** `POST .../runs/bulk_upload` with form field `splits` = a JSON string `{"<tag>": <0..1>, ...}`.
- **Inputs:** [UI-LOGIC] The URL is parsed by `get_splits_from_url_param` (`lib/utils/splits_util.ts`): `name:value` pairs, each value 0–1, sum within 0.001 of 1, otherwise ignored. The server checks the types and the 0..1 range (422), and `ImportConfig.validate_tag_splits` checks sum≈1 (raises a ValueError, which is **not** mapped to 422).
- **Effects:** After validation, tags are assigned in exact proportions, randomly shuffled (`add_tag_splits`). The rounding remainder goes to the largest split.
- **Agent notes:** Without CSV upload over MCP, an agent can reproduce the split tagging with `POST .../runs` (Create Run) + `edit_tags`, computing the proportions itself.
- **Skill coverage:** `docs/organizing-datasets.md` ("Dataset Splits", concept); `knowledge/train_val_test.md`.

### Add data for an eval (plan the add-data flow from an eval)
- **UI:** `add_data?reason=eval&eval_id=...`. The page loads the eval, its spec, its current judge config and the project tools, then shows the options with the eval's splits. It may refuse with a message (for example an eval-input test split or a missing golden tag) and offer "Return to Eval".
- **API:** `GET /api/projects/{p}/tasks/{t}/evals/{eval_id}`, `GET .../specs`, `GET .../evals/{eval_id}/eval_config/{eval_config_id}`, and the available-tools route (`add_data/eval_add_data_flow.ts`). All are read-only and owned by other areas.
- **Agent notes:** [UI-LOGIC] `plan_eval_add_data` / `build_eval_generation_splits` / `allocate_splits` (`lib/utils/eval_add_data.ts`, `eval_generation_splits.ts`, `splits_util.ts`) compute the split tags and integer-percent proportions an agent would need to replicate.
- **Skill coverage:** `references/knowledge/create_eval.md`, `train_val_test.md` (partial).

### Manually tag existing data for a reason (instructions)
- **UI:** `add_data` (when splits are present) → "Manually Tag Existing Data" dialog → "Open Dataset" (new tab). It contains instructions only.
- **API:** None (the actual work is Bulk add tags).
- **Skill coverage:** `docs/organizing-datasets.md`.

### Go to synthetic data generation or manual run from add_data
- **UI:** `add_data` → "Synthetic Data" (navigates to `/generate/{p}/{t}` or `/generate/{p}/{t}/qna` for `template_id=rag`, forwarding `reason, template_id, eval_id, splits, tool_id, eval_link, fine_tuning_tools`), or "Manually Run Task" (navigates to `/run`; only offered for `reason=generic` with no splits).
- **API:** None (navigation). Synthetic data belongs to the Synthetic Data area.

### Create an issue (Kiln Issues)
- **UI:** Specs area: `/specs/{p}/{t}/select_template` → "Issue" (in "Task Behaviour") → `spec_builder?type=issue`. Fields: Issue Description (required), Issue Examples, Non-Issue Examples, priority, evaluate full trace. Can also be created through Kiln Pro copilot.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/specs` (kiln_server.spec_api; MCP: chat ✓; Assistant: allow) with `properties = {spec_type:"issue", issue_description, issue_examples?, non_issue_examples?}`, `definition`, `priority (0-3)`, `status:"active"`, `evaluate_full_trace`, `task_sample:null`. Copilot path: `POST .../spec_with_copilot` (Assistant: approval("Create spec with Copilot?")).
- **Effects:** Creates the Spec and its backing Eval (`build_spec_eval`). Legacy issue evals use `template:"kiln_issue"` with `template_properties.issue_prompt` (+ optional `failure_example`, `pass_example`).
- **Agent notes:** [UI-LOGIC] The UI builds `definition` client-side as `## <Field Label>\n<value>` sections joined by blank lines (`buildSpecDefinition`, `specs/.../spec_utils.ts:114`). Empty fields are dropped from `properties`. The name is normalized to a filename string. Listing, editing, prioritizing, archiving and deleting issues are spec/eval operations (Specs/Evals area). There is no issue-specific route.
- **Skill coverage:** `references/knowledge/create_eval.md` (issue spec type, builder link), `references/docs/issues.md` (concept).

### Open the jobs panel
- **UI:** Sidebar rail "Jobs" item or user-menu "Jobs" → Jobs dialog. "View full page →" goes to `/jobs`. Only when `PUBLIC_ENABLE_JOBS=true`.
- **API:** `GET /api/jobs/events?project_id=<current project>` (SSE) — see below.
- **Skill coverage:** N/A.

### Stream job events (live job list)
- **UI:** `lib/stores/jobs_store.ts` opens an `EventSource` (reconnects with backoff) whenever the jobs table is mounted.
- **API:** `GET /api/jobs/events` (app.desktop.studio_server.jobs.api), query `job_id`, `type`, `project_id`. MCP: **✗ (not exposed, roles [])**. Assistant: allow.
- **Effects:** A pure observer. Sends events `snapshot` (all matching jobs), `job` (upsert), `deleted`, and `: ping` keepalives every 15 s. Disconnecting never stops a job.
- **Agent notes:** Over MCP use `GET /api/jobs`, `GET /api/jobs/{id}`, or the wait routes instead.
- **Skill coverage:** none.

### List jobs
- **UI:** None directly (the UI uses the SSE snapshot).
- **API:** `GET /api/jobs` query `status` (pending|running|paused|succeeded|failed|cancelled), `type`, `project_id`, `since` (ISO-8601), `limit`. MCP: chat ✓. Assistant: allow.
- **Effects:** Read-only, newest first. For the chat role, eval jobs on a withheld split have `params`, `metadata`, `properties`, `progress_detail`, `error`, `result` and `progress.message` scrubbed (`_visible_job`).
- **Skill coverage:** `knowledge/api_docs/jobs_api_list.md`, `get_api_jobs.md`.

### Inspect a job (status, progress)
- **UI:** Jobs table rows: type, eval details (eval, run config, model, judge, algorithm from `job.properties`), status badge, progress `success/error/total`, inline failure summary.
- **API:** `GET /api/jobs/{id}`. MCP: chat ✓ (+tuner_build). Assistant: allow.
- **Effects:** Reconciles the stored state with the worker's `compute_state` before returning.
- **Skill coverage:** `knowledge/specs_and_evals.md` (eval-job flow); endpoint doc.

### View a job's result
- **UI:** Row menu → "View Results" (only for terminal jobs with a result) → dialog showing JSON.
- **API:** `GET /api/jobs/{id}/result`. MCP: chat ✓. Assistant: allow. Returns 404 unless the job is terminal and has a result.
- **Skill coverage:** endpoint doc; `specs_and_evals.md`.

### View a job's per-item errors
- **UI:** Row menu → "View Errors" (when `progress.error > 0` or status is failed) → dialog listing `error_message` entries plus the failure summary.
- **API:** `GET /api/jobs/{id}/errors`, query `run_id` (to read a retained earlier attempt). MCP: chat ✓. Assistant: allow.
- **Effects:** Read-only, best-effort. Returns `[]` when no log exists.
- **Agent notes:** **The chat MCP role always gets `[]` for `eval` jobs** (`if access.withholds_item_data and job.type == "eval": return []`, `jobs/api.py` `get_job_errors`), even though `specs_and_evals.md` step 5 tells the agent to read them. Tuner roles always get `[]`.
- **Skill coverage:** `knowledge/specs_and_evals.md` (contradicted for chat by the code).

### Pause a job
- **UI:** Row menu → "Pause" (running jobs whose `supports_pause` is true).
- **API:** `POST /api/jobs/{id}/pause` → 202. MCP: chat ✓. Assistant: approval("Allow agent to control background jobs (pause, resume, cancel, delete)?").
- **Effects:** Cancels the worker task and sets status `paused`. Returns 409 if the job is not running or not pausable. `noop` jobs and judged `eval` jobs can be paused. Drive-only eval jobs (`judge:false`) cannot (`EvalJobWorker.pausable`).
- **Agent notes:** A paused job never ends by itself, so waits time out (504).
- **Skill coverage:** endpoint doc; `specs_and_evals.md` (mentions resume).

### Resume a job
- **UI:** Row menu → "Resume" (paused jobs).
- **API:** `POST /api/jobs/{id}/resume` → 202. MCP: chat ✓. Assistant: approval("Allow agent to control background jobs ...").
- **Effects:** Re-queues as `pending`. If `compute_state` says the work is complete, it goes straight to `succeeded`. Returns 409 if the job is not paused.
- **Skill coverage:** `specs_and_evals.md`; endpoint doc.

### Cancel a job
- **UI:** Row menu → "Cancel" (pending, running or paused).
- **API:** `POST /api/jobs/{id}/cancel` → 202. MCP: chat ✓. Assistant: approval("Allow agent to control background jobs ...").
- **Effects:** Status becomes `cancelled`. Work already written (for example EvalRuns) stays. Returns 409 if the job is already terminal.
- **Skill coverage:** endpoint doc.

### Clear (delete) a finished job
- **UI:** Row menu → "Clear" (terminal jobs).
- **API:** `DELETE /api/jobs/{id}` → 204. MCP: chat ✓. Assistant: approval("Allow agent to control background jobs ...").
- **Effects:** Removes the in-memory record and deletes its error-log files. Returns 409 if the job is not terminal.
- **Skill coverage:** endpoint doc.

### Clear all completed jobs
- **UI:** Jobs table → "Clear Completed".
- **API:** `DELETE /api/jobs/{id}` once per terminal job, in parallel (`Promise.allSettled`).
- **Agent notes:** [UI-LOGIC] There is no bulk route. List the terminal jobs (`GET /api/jobs?status=...` for each terminal status, or filter a full list) and delete each.
- **Skill coverage:** none.

### Start a test (no-op) job
- **UI:** `/jobs` → "Start test job".
- **API:** `POST /api/jobs/noop` (`POST /api/jobs/{type}`). MCP: chat ✓. Assistant: allow.
- **Inputs:** Body `{params, project_id, metadata}`. UI-injected params: `{steps:20, sleep_per_step_seconds:1, error_at_steps:[4,12]}`, `project_id` = the current project. Params model `NoopJobParams`: `steps` (default 10), `sleep_per_step_seconds` (default 0.5), `fail_at_step`, `error_at_steps`. Query `wait` (bool) and `timeout` return the final `JobRecord` instead of `{job_id,status}`.
- **Effects:** In-memory simulated job. No disk or model cost.
- **Agent notes:** The generic route refuses types with a dedicated create path (`eval` → 400 "Create 'eval' jobs with POST /api/jobs/evals/run") and types without `generic_create_allowed`. An unknown type returns 404, and the message lists the registered types. Registered types: `noop`, `eval` (`jobs/api.py:264`).
- **Skill coverage:** `post_api_jobs_type.md` endpoint doc.

### Start an eval job (background eval run)
- **UI:** None in this area. No web UI calls `/api/jobs/evals/run`.
- **API:** `POST /api/jobs/evals/run` → 201 `{job_id,status}`. MCP: chat ✓ (+tuner_build). Assistant: approval("Run an eval in the background? This runs LLM calls across the eval's dataset split and uses AI credits.").
- **Inputs:** `EvalJobParams`: `project_id`, `task_id`, `eval_id`, `eval_config_id`, `run_config_id`, `split` (required: train|val|test), `item_ids` (optional, ≥1), `concurrency` (1–100), `judge` (default true; false = drive-only).
- **Effects:** Background job (paid). Skips items already scored. Deduplicates against an identical unfinished judged job (it may return a `paused` one without resuming it). Errors: 404, 422, 400, 503 (see the route docstring).
- **Skill coverage:** `knowledge/specs_and_evals.md` steps 2–5; endpoint doc.

### Wait for one or more jobs
- **UI:** None.
- **API:** `GET /api/jobs/{id}/wait?timeout=` (MCP: chat ✓; Assistant: allow; no timeout = unbounded) or `POST /api/jobs/wait` body `{ids:[...], timeout (default 600, max 3600)}` (MCP: chat ✓ + tuner_build; Assistant: allow; extra fields forbidden).
- **Effects:** Blocks until all jobs are terminal. A 504 means timed out (the jobs keep running). A paused job never ends.
- **Skill coverage:** `specs_and_evals.md` step 4; endpoint docs.

### Retry a failed job
- **UI:** None.
- **API:** None. There is no retry route. For eval jobs, re-POST `/api/jobs/evals/run` (scored items are skipped). For other types, create a new job.
- **Skill coverage:** `specs_and_evals.md` (re-run sweeps missing items).

## API routes with no UI

| Route | What it does | MCP |
|-|-|-|
| `GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/trace_text` | Run trace as plain text with usage header | chat ✓ |
| `POST /api/projects/{project_id}/tasks/{task_id}/runs` | Create a run directly (synthetic source, no model call) | chat ✓ |
| `GET /api/projects/{project_id}/tasks/{task_id}/runs` | Full runs (limit, run_ids, exclude_eval_sets). Not used by dataset pages; only used internally by eval/spec helpers | chat ✓ |
| `GET /api/jobs` | List jobs with filters (the UI uses SSE instead) | chat ✓ |
| `GET /api/jobs/{id}` | Get one job (the UI uses SSE instead) | chat ✓ |
| `GET /api/jobs/{id}/wait` | Block until the job is terminal | chat ✓ |
| `POST /api/jobs/wait` | Block until all listed jobs are terminal | chat ✓ |
| `POST /api/jobs/evals/run` | Start a background eval job | chat ✓ |
| `POST /api/jobs/{type}` with types other than `noop` | Generic job creation (only `noop` is creatable today; UI only uses it on the temporary `/jobs` test page) | chat ✓ |

## Gaps for agent parity

- [NOT-MCP] `POST .../runs/bulk_upload` (CSV import, single- and multi-turn, with `splits`) is multipart/form-data, but `call_kiln_api` only sends JSON or string bodies (`kiln_api_call_tool.py` `prepare_api_request`). Its roles include chat, but an MCP agent cannot upload a file. Multi-turn conversation import has no JSON equivalent at all: `POST .../runs` cannot set `parent_task_run_id` or a `trace`.
- [NO-SKILL] The `bulk_upload` endpoint doc (`knowledge/api_docs/post_api_..._runs_bulk_upload.md`) says `Content Type: application/json` with `file: string`, which is wrong (multipart). No skill doc explains the CSV columns, the multi-turn `trace` rules, the auto `imported_<ts>` tags, or the split semantics.
- [NOT-MCP] `GET /api/jobs/events` (SSE) has roles `[]`. Agents must poll `GET /api/jobs/{id}` or use the wait routes.
- [NOT-MCP] (effective) `GET /api/jobs/{id}/errors` returns `[]` for `eval` jobs to the chat role (`jobs/api.py` `get_job_errors`). Yet `references/knowledge/specs_and_evals.md` step 5 instructs reading it, so an MCP agent cannot see per-item eval-job failures.
- [UI-LOGIC] Rating: the agent must call `GET .../rating_options` and apply `rating_options_for_sample` (show_for_all OR run tag ∈ show_for_tags). It must send `type:"five_star"` for overall and each requirement's own `type`, use `"named::<score>"` ids for eval scores, and know that `null` deletes keys under PATCH `deep_update`. None of this is in the skill. The `patch_api_..._runs_run_id.md` doc has no body schema.
- [NO-SKILL] There is no skill doc for rating a run, adding, listing or deleting feedback (`source` must be `"run-page"` or `"spec-feedback"`), deleting a repair (PATCH both fields to null), or manual repairs. `docs/reviewing-and-rating.md` and `docs/repairing-responses.md` are UI-oriented product docs.
- [UI-LOGIC] UI-injected defaults an agent should replicate to match UI-created data: `tags:["manual_run"]` on every manual run and multi-turn turn, and `task_run_config_id` when a saved config is used (single-turn only; the multi-turn composer omits it).
- [UI-LOGIC] The repair gates are UI-only: offered only when the overall rating is set and not 5, no repaired output exists, and `output.source.type ∈ {human, synthetic}`. The repair-model override is browser `localStorage` (`kiln_repair_model_override:{p}:{t}`) and is not stored in the project, so an agent must pass `model_name`+`provider` on each call.
- [UI-LOGIC] Dataset sort, tag filter (AND), pagination (1000/page), shift-range selection, and the "removable tags" computation are all client-side over `runs_summaries`.
- [UI-LOGIC] Fork: mapping an assistant message to its fork parent needs `GET .../chain` plus `compute_forkable_run_ids` / `fork_target_from_assistant_block` (`fork_helpers.ts`). The fork parent is the run of turn K-1. Not documented in the skill beyond "Inspect chain".
- [UI-LOGIC] Usage totals: multi-turn uses `cumulative_usage` plus summed `trace[].latency_ms`. Older sub-task usage needs recursive `GET .../runs/{id}` (`run_subtask_usage.ts`).
- [UI-LOGIC] OpenEnv run sends: `reset_kwargs_for_send` resolves the environment preset to `openenv_reset_kwargs` (root turn only) and refuses if the options changed mid-resolve. The agent must build `openenv_reset_kwargs` itself.
- [UI-LOGIC] Split tagging for add-data flows: URL `splits` parsing and validation (`get_splits_from_url_param`) and eval-derived splits (`plan_eval_add_data`, `allocate_splits` largest-remainder rounding) are client-side. The server's sum-to-1 check raises an unmapped `ValueError` rather than a 422.
- [UI-LOGIC] Issue creation: the `definition` markdown is built client-side from the issue fields (`buildSpecDefinition`). Issues have no dedicated API or list. They are specs with `spec_type:"issue"`.
- [UI-LOGIC] "Clear Completed" jobs is a client loop of `DELETE /api/jobs/{id}`. There is no bulk route.
- [NO-API] No job retry route. No route to list registered job types (only the 404 message of `POST /api/jobs/{unknown}` lists them). No route to read or set the `autosave_runs` behavior per run (it is a global setting; with it off, runs return `id:null` and cannot be rated or repaired).
- [NO-API] Repair-model override preference, dataset sort/filter/page state, and fork-composer drafts exist only in the browser (URL or localStorage).
- [HUMAN-ONLY?] `DELETE .../runs/{run_id}` and `POST .../runs/delete` are Assistant `deny` but chat-MCP ✓. Both cascade-delete multi-turn ancestors permanently. `DELETE .../feedback/{id}` is `allow` with no confirmation in the UI either.
- [HUMAN-ONLY?] `POST .../runs/edit_tags`, `POST .../runs/delete`, `DELETE .../runs/{id}` and `GET .../tags` have no eval_data rule. The chat role can tag, delete and count runs in val/test splits it cannot read. Flag for review: tagging can move items between splits.
- [HUMAN-ONLY?] The jobs UI is feature-flagged (`PUBLIC_ENABLE_JOBS`), and the `/jobs` page is labeled "temporary test page ... will be removed before merging". Agents have fuller job control over MCP than most users have in the UI.
- [NO-SKILL] Jobs: there is no skill text on the job lifecycle in general (pause/resume/cancel/clear semantics, the in-memory-only store lost on restart, `supports_pause`, deduplication returning a paused job, error-log location). Only the eval-job recipe in `specs_and_evals.md` and the endpoint docs exist.
- [NO-SKILL] `GET .../openenv_session` and the multi-turn 409 cases ("conversation deleted while generating", OpenEnv session ended) have only endpoint docs.

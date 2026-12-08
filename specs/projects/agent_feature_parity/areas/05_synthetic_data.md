# Synthetic Data Generation and Data Guides

## Overview

Kiln generates synthetic data for one task in two ways. The **legacy staged flow** grows a topic tree, generates inputs per topic, runs the task to make outputs, and saves them. The **Kiln Pro batch flow** asks a planner for one prompt per input, then generates inputs and outputs in background batches. A separate **Q&A flow** builds query/answer pairs from Document Library documents for RAG evals. A per-task **Data Guide** (markdown that describes realistic inputs) shapes topic and input generation. It can be written by hand from examples or drafted by a Kiln Pro background job. **Multi-turn SDG** (persona cases plus synthetic-user drives) has API routes but no UI in this area.

Data model:
- `TaskRun`: `libs/core/kiln_ai/datamodel/task_run.py`. Saved generated samples are stored at `<project>/tasks/<task>/runs/<run_id>/task_run.kiln`. `input_source.type = "synthetic"`, and `properties` hold `model_name`, `model_provider`, `adapter_name` (`kiln_data_gen`, `kiln_qna_manual_save` or `kiln_synthetic_user_runner`) and optionally `topic_path` (joined with `>>>>>`).
- `DataGuide` (`guide: str`, `source: "manual" | "kiln_pro"`): `libs/core/kiln_ai/datamodel/data_guide.py`. It is a child of `Task`, stored at `<task>/data_guides/<id>/data_guide.kiln`, with at most one per task (`Task.current_data_guide()`).
- `EvalInput`: when a split tag belongs to an eval_input-backed eval split, the case is saved under the task as an eval input (`eval_inputs/<id>/eval_input.kiln`).
- The data-gen helper tasks are not saved: `DataGenCategoriesTask`, `DataGenSampleTask`, `DataGenSingleInputTask` (`libs/core/kiln_ai/adapters/data_gen/data_gen_task.py`) and `DataGenQnaTask` (`qna_gen_task.py`). Their prompts live in `data_gen_prompts.py`.
- Multi-turn runner: `libs/core/kiln_ai/synthetic_user/runner.py`. It saves chained `TaskRun`s, and the leaf gets the tags `synthetic_user_case` and `synthetic_user_batch:<tag>`.

Session state that is **not** on disk:
- Legacy synth session: browser IndexedDB, database `kiln_stores`, key `synth_data_{project}_{task}_v2`.
- Q&A session: IndexedDB key `qna_data_{project}_{task}`.
- Kiln Pro batch rows: component memory only.
- Data Guide draft job tracking: `localStorage` key `data_guide_job_v1_{project}_{task}`.
- Batch-job results: server process memory.

## UI surface

| Page route | Purpose |
|---|---|
| `/generate/[project_id]/[task_id]` | Generate home. It resumes an ongoing session (IndexedDB) by redirecting to `/synth` or `/qna`. It shows the goal chooser ("Generate Eval Data" picks an eval, "Generate Fine-Tuning Data" picks a tag) and a "Data Guide" button when a guide exists. For multi-turn tasks it shows a "not supported" notice. Query param `reason=eval|fine_tune|qna` forwards straight to synth/qna. |
| `/generate/[project_id]/[task_id]/synth` | Main SDG page. The Data Guide offer leads to the batch-mode chooser (Manual or Kiln Pro). Manual is the 4-step topic tree flow (Add Topics, Generate Inputs, Generate Outputs, Save Data). Kiln Pro is plan → inputs batch → outputs batch → save. It also has guidance templates, split editing and Reset. URL params: `reason`, `eval_id` (`project::task::eval`), `template_id`, `tool_id`, `splits` (`tag:0.4,tag2:0.6`), `eval_input_splits` (csv), `fine_tuning_tools` (csv, may be empty), `guide=skip`, `batch=manual\|pro`, `session_continued=true`. |
| `/generate/[project_id]/[task_id]/qna` | Q&A pair generation. Four steps: Select Documents, Extract, Generate Q&A, Save. It has splits, guidance templates, chunking options and Reset. URL params: `splits`, `reason`, `eval_id`, `template_id`. |
| `/generate/[project_id]/[task_id]/data_guide` | View the saved guide. Edit offers "Edit Manually" or "Review & Refine" (plain text dialog for multi-turn tasks). Also Delete. |
| `/generate/[project_id]/[task_id]/data_guide/refine` | Preview → rate → refine → save loop for a saved guide. Entered only through an in-memory handoff from `/data_guide`; a direct hit redirects back. |
| `/generate/[project_id]/[task_id]/data_guide_chooser` | Choose Manual (opens the Add Example dialog first) or Kiln Pro. If a draft job is tracked, the page redirects to its spinner. |
| `/generate/[project_id]/[task_id]/data_guide_setup` | Manual guide setup: example inputs, model choice, preview/refine loop, save (`source: "manual"`). Redirects to `/data_guide` if a guide exists. |
| `/generate/[project_id]/[task_id]/data_guide_setup_copilot` | Kiln Pro guide setup: up to 200 examples from uploads, library docs, dataset runs, CSV or manual structured entry, plus model choice. Starts the draft job; later it runs the review loop and saves (`source: "kiln_pro"`). |
| `/generate/[project_id]/[task_id]/data_guide_setup_copilot/[job_id]` | Spinner that polls the draft job. On success it hands the draft back to the setup page. |
| `/generate/data_guide_pro_auth` | Static Kiln Pro connect page (OAuth). Forwards to `data_guide_setup_copilot`. |
| `/generate/synth_data_pro_auth` | Static Kiln Pro connect page. Forwards to `/synth?batch=pro&session_continued=true`. |
| (global) `lib/ui/data_guide_progress_widget.svelte` | Task-wide progress widget for a running or finished Data Guide draft job. Built from localStorage. |
| `/specs/.../builder` (other area) | The Eval Builder also calls `copilot/batch_plan`, `generate_inputs_batch`, `multiturn_sdg/generate_cases` and `data_gen_guide`. It is documented by the evals area. |

## Actions

### Resume or route a generation session (Generate home)
- **UI:** `/generate/{p}/{t}` on load. Also the "Data Guide" header button.
- **API:** `GET /api/projects/{p}/tasks/{t}/data_gen_guide` (data_gen_api) decides whether the button shows. MCP: chat ✓. Assistant: allow. `GET /api/projects/{p}/tasks/{t}` (task_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** URL `reason=eval|fine_tune|qna`, which forwards all query params to `/synth` or `/qna`.
- **Effects:** None on disk. The page reads IndexedDB `qna_data_{p}_{t}` first: if it has any documents, it redirects to `/qna`. Otherwise it reads `synth_data_{p}_{t}_v2`: if `gen_type` is set, it redirects to `/synth`. Otherwise it shows the goal chooser.
- **Preconditions:** The task is single-turn. Multi-turn tasks get a notice and no flows.
- **Agent notes:** Session state lives only in browser IndexedDB, so an agent cannot see or resume a user's in-progress session, and its own work never appears there.
- **Skill coverage:** `references/knowledge/synthetic_data.md` (deep links only).

### Pick an eval to generate data for ("Generate Eval Data")
- **UI:** Generate home or `/synth` intro, Evals card, "Generate Eval Data" dialog, then pick an eval. A link to `/specs/.../select_template` creates a new one.
- **API:** `GET /api/projects/{p}/tasks/{t}/specs` (spec_api). MCP: chat ✓. Assistant: allow. `GET /api/projects/{p}/tasks/{t}/evals` (eval_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** The option list is specs that have `eval_id`, plus legacy evals that no spec references, de-duplicated by eval id (`eval_options.ts`).
- **Effects:** Navigation only. The page builds `splits` with `build_synth_generation_splits` (`lib/utils/eval_generation_splits.ts`). Weights are train 40, val 25, test 25, golden 10, applied only to splits whose `filter_id` is `tag::<tag>`. Golden comes from `eval_configs_filter_id` and is skipped for `template == "rag"`. The weights are rescaled to integer percents with a largest-remainder method (`allocate_splits`). `eval_input_splits` is the list of split tags whose `source == "eval_input"`. The page then navigates to `/synth?reason=eval&eval_id={p}::{t}::{eval_id}&template_id=…&splits=…&eval_input_splits=…`, or to `/qna?…` when `template == "rag"`.
- **Preconditions:** The eval exists. Its test split is tag-based; otherwise an alert refuses.
- **Agent notes:** The split allocation is client-side logic an agent must replicate before it tags data. This is eval data, and the skill forbids agents from making it (`synthetic_data.md` rule 1: "Never create eval data").
- **Skill coverage:** `synthetic_data.md` (policy). The split algorithm is not documented.

### Pick a fine-tune tag to generate data for ("Generate Fine-Tuning Data")
- **UI:** Generate home or synth intro, Fine-Tuning card, then pick a tag in the dialog. With only the `fine_tune_data` tag, the dialog is skipped.
- **API:** `GET /api/projects/{p}/tasks/{t}/finetune_dataset_info` (finetune_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** The tag list always includes `fine_tune_data` (count 0 if absent), sorted by count.
- **Effects:** Navigates to `/synth?reason=fine_tune&template_id=fine_tuning&splits=<tag>:1`.
- **Agent notes:** The UI maps `reason=fine_tune` to internal `gen_type: "training"`. Links from fine-tune or tool pages may add `fine_tuning_tools` or `tool_id`. These lock the tools and skills used at output generation (see Generate outputs).
- **Skill coverage:** `synthetic_data.md`, `fine_tuning.md` (links only).

### Set up or clear a synth session (goal, template, splits, session id)
- **UI:** `/synth` on load. The page handles 5 cases (`load_initial_state`). The "Clear Existing Session?" dialog offers Keep Current Session or New Session (Clear Existing). The "Existing Session" dialog offers Continue or New Session. The header "Reset" button asks for confirmation.
- **API:** `GET /api/projects/{p}/tasks/{t}` and `GET .../data_gen_guide`. For an eval goal it also calls `GET /api/projects/{p}/tasks/{t}/evals/{eval_id}`, `GET .../specs` and `GET .../evals/{eval_id}/eval_configs` (eval_api). MCP: chat ✓ for all. Assistant: allow.
- **Inputs:** `gen_type ∈ {training, eval}`, `template_id`, `eval_id`, `tool_id`, `splits`, `eval_input_splits`, `fine_tuning_tools`.
- **Effects:** Writes IndexedDB `synth_data_{p}_{t}_v2` = `{gen_type, template_id, eval_id, tool_id, splits, eval_input_splits, root_node:{topic,samples,sub_topics}, session_id, fine_tuning_tools}`. A new `session_id` is `Math.floor(Math.random()*1e12)` as a string. Reset clears it all, cannot be undone, and deletes nothing on disk. If a stored session has no topics and no samples, it is auto-reset unless `session_continued=true`.
- **Agent notes:** `session_id` only tags runs (`synthetic_session_<id>`). An agent must mint and track its own.
- **Skill coverage:** none.

### Choose or edit generation guidance (templates)
- **UI:** "Guidance" selector inside the Topics, Inputs and Outputs modals. It opens a dialog with a template dropdown, a textarea and a Clear button. The selected template shows in the page header.
- **API:** none. The guidance text is sent later as `guidance` on generate calls.
- **Inputs:** Static templates: `fine_tuning`, `toxicity`, `bias`, `maliciousness`, `jailbreak`, `factual_correctness` (this one has a custom warning). Eval-derived templates: `issue_eval_template` (eval `kiln_issue`), `desired_behaviour_eval_template` (spec), `requirements_eval_template` (`kiln_requirements`), `appropriate_tool_use_eval_template` (tool_call eval or tool_call_check judge), `programmatic_eval_template` (programmatic judge). `custom` clears all three stages. Each template sets separate topic, input and output guidance strings. All of this is in `synth_data_guidance_datamodel.ts` (1550 lines).
- **Effects:** In memory only. The template choice is persisted as `template_id`; the edited text is not persisted.
- **Agent notes:** [UI-LOGIC] The template bodies, and how they are built from an eval, spec or judge, exist only in the web UI. Toxicity, bias, maliciousness and jailbreak set `suggest_uncensored`, which filters the model dropdown to uncensored data-gen models. The server wraps `guidance` as a `# Template Guidance` block that overrides the Data Guide (`_combine_guidance` in `data_gen_api.py`).
- **Skill coverage:** none (user docs `references/docs/synthetic-data-generation.md` describe templates at a high level).

### Edit split tags for a session
- **UI:** `/synth` header "Tags" opens the edit splits dialog (add or remove rows, tag plus percent). `/qna` has the same feature in `edit_splits_dialog.svelte`.
- **API:** none.
- **Inputs:** Tag names must be non-empty and percents ≥ 0, summing to 100 (or no rows at all).
- **Effects:** Updates `splits` in IndexedDB. A split tag is drawn per sample at generate or save time.
- **Agent notes:** [UI-LOGIC] Each sample draws one tag weighted by `splits` (cumulative random draw). The draw happens once per sample, and a retry reuses it.
- **Skill coverage:** none.

### Respond to the Data Guide offer / choose a batch mode
- **UI:** `/synth` with an empty session and no guide shows the Data Guide offer: "Set Up Data Guide" goes to `/data_guide_chooser`, "Continue Without Data Guide" sets `?guide=skip`. Then the batch chooser offers Manual (`?batch=manual`) or Kiln Pro (`?batch=pro`).
- **API:** none.
- **Effects:** URL state only.
- **Skill coverage:** `data_guides.md` (links).

### Generate topics for a node (root or subtopic)
- **UI:** `/synth` step 1 "Add Topics", or a topic row menu "Add Subtopics". In the "Generate Topics" modal: Topic Count (IncrementUi 1–50, UI default 8), Guidance, and a model picker (RunConfigComponent with prompt selector hidden and tools under Advanced). The button reads "Generate N Topics".
- **API:** `POST /api/projects/{p}/tasks/{t}/generate_categories` (data_gen_api). MCP: chat ✓. Assistant: approval("Generate categories using LLM?").
- **Inputs:**
  - `node_path: list[str]` (default `[]`).
  - `num_subtopics: int` (server default 6; the UI always sends its counter value).
  - `gen_type: "eval" | "training"`, required.
  - `guidance: str | null`. The UI sends the topic-stage template guidance, or null when it is empty.
  - `data_guide: str | null`. The UI never sends it, so the saved guide is always used.
  - `existing_topics: list[str] | null`. The UI sends the current children, or null.
  - `run_config_properties: KilnAgentRunConfigProperties`, required. Requires `model_name`, `model_provider_name`, `prompt_id` and `structured_output_mode`. The server forces `prompt_id = simple`.
- **Effects:** Synchronous model call; nothing is saved. Returns a `TaskRun` whose `output.output` is JSON `{"subtopics": [...]}`. The UI parses it and appends non-empty, non-duplicate topics to the node in the IndexedDB tree.
- **Preconditions:** A model provider is connected. The UI filters to models with `supports_data_gen` and structured output; the server does not enforce this.
- **Agent notes:** The topic tree is client state. An agent must hold the tree itself, pass `node_path` as the full path from the root, and de-duplicate. Only the Data Guide's `# Semantics` section is applied at this stage (stage hint in `_DATA_GUIDE_STAGE_HINTS`). The UI never sends `data_guide` here, but the API accepts it (`""` means no guide, a string overrides the saved guide).
- **Skill coverage:** `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_generate_categories.md`, `synthetic_data.md` ("When the user insists" section). Note that `data_guides.md` says "Topic generation always uses the saved guide", which is only true of the UI.

### Add topics manually
- **UI:** Generate Topics modal, "or manually add topics", then a comma-separated list and "Add Custom Topics".
- **API:** none.
- **Effects:** Splits on commas, trims, skips duplicates and empty strings, and appends to the node in IndexedDB.
- **Agent notes:** [NO-API] This is pure client state. An agent just includes the topic in its own `topic` path.
- **Skill coverage:** none.

### Add subtopics to every leaf topic
- **UI:** `/synth` step 1 "Add Subtopics" opens the "Add Subtopics to Leaf Topics" dialog (count, guidance, model), then "Generate Subtopics".
- **API:** `POST .../generate_categories` once per leaf, **sequentially**. MCP: chat ✓. Assistant: approval("Generate categories using LLM?").
- **Inputs:** Same as Generate topics, with `node_path` set to the leaf path and `existing_topics` set to the leaf's children.
- **Effects:** Several paid calls. The tree is saved after each leaf, so partial progress survives an error.
- **Agent notes:** [UI-LOGIC] An agent iterates the leaves itself.
- **Skill coverage:** same as Generate topics.

### Delete a topic
- **UI:** Topic row menu, "Delete Topic".
- **API:** none.
- **Effects:** Removes the subtree, including unsaved samples, from IndexedDB. No confirmation. Already-saved runs remain on disk.
- **Skill coverage:** none.

### Generate inputs for a topic (or for all leaf subtopics)
- **UI:** Step 2 "Generate Inputs" / "Generate Additional Inputs" (cascade over all leaves). A topic row menu offers "Generate Inputs", "Generate Inputs (Only This Topic)" and "Generate Inputs (All Subtopics)". There is also an "add inputs" link at the root. In the modal: Sample Count (1–50, default 8), Guidance, a "Use Data Guide" checkbox (shown only if a guide is saved, default on, with a View link), and a model picker.
- **API:** `POST /api/projects/{p}/tasks/{t}/generate_inputs` (data_gen_api), once per target topic, with **5 concurrent browser workers**. MCP: chat ✓. Assistant: approval("Generate inputs using LLM?").
- **Inputs:**
  - `topic: list[str]` (the path).
  - `num_samples: int` (default 8).
  - `gen_type`, required.
  - `guidance: str | null` (input-stage template).
  - `data_guide: str | null`. The UI sends the guide text when "Use Data Guide" is on and `""` when it is off. On this endpoint `null` falls back to the saved guide and `""` means none.
  - `run_config_properties` (Kiln agent; the server forces the simple prompt).
- **Effects:** One synchronous model call per topic; nothing is saved. Response `output.output` is JSON `{"generated_samples": [...]}`. The UI appends each item to the topic as a `SampleData {input (objects are JSON-stringified), output:null, saved_id:null, model_name, model_provider}`.
- **Agent notes:** [UI-LOGIC] Cascade mode means every leaf under the node. The input model name and provider must be remembered, because `generate_sample` records them. The whole Data Guide applies (Semantics, Style, Presentation Defaults, Reference Inputs). Template guidance wins over the guide.
- **Skill coverage:** `api_docs/post_..._generate_inputs.md`, `synthetic_data.md`, `data_guides.md`.

### Remove a sample or its output
- **UI:** Sample row menu: "Remove Sample" (hidden once saved), "Remove Output" (hidden once saved or when there is no output), "View in Dataset" (opens `/dataset/{p}/{t}/{saved_id}/run`).
- **API:** none.
- **Effects:** Client state only. Removing an output makes the sample pending for output generation again.
- **Skill coverage:** none.

### Generate outputs for all pending inputs
- **UI:** Step 3 "Generate Outputs" opens a modal with status, output-stage Guidance and a full RunConfigComponent (prompt selector shown; tools and skills locked when the session has `tool_id` or `fine_tuning_tools`). Then "Generate".
- **API:** `POST /api/projects/{p}/tasks/{t}/generate_sample?session_id={session_id}` (data_gen_api), once per sample, with **5 concurrent workers**. MCP: chat ✓. Assistant: approval("Generate a sample using LLM?").
- **Inputs:**
  - `input`: a parsed JSON object when the task has an input schema, otherwise a string.
  - `topic_path: list[str]`.
  - `input_model_name`, `input_provider`.
  - `run_config_properties: RunConfigProperties` (the full task run config: prompt, tools, skills).
  - `guidance` (output-stage template; omitted if empty).
  - `tags`: `[split_tag]`, drawn client-side from `splits` once per sample.
  - Query `session_id`.
- **Effects:** The task runs once per sample. The run is **not saved**. The server appends `## Topic Path` to the guidance, sets `input_source` synthetic with `adapter_name: kiln_data_gen` and `topic_path`, sets tags `["synthetic", "synthetic_session_<id>", ...tags]`, and assigns a fresh `id`. The Data Guide is never used at this stage.
- **Preconditions:** The session has a `session_id`; the UI throws otherwise.
- **Agent notes:** The output of this call is the body for `save_sample`. Cases whose split tag is an eval_input split are still run here (paid), and the output is later discarded.
- **Skill coverage:** `api_docs/post_..._generate_sample.md`, `synthetic_data.md`.

### Save all generated samples (legacy flow)
- **UI:** Step 4 "Save All (N)" opens a modal, then "Save All". Saves run sequentially. The result dialog reports how many went to the dataset and how many to eval inputs.
- **API, per sample:**
  - If the split tag is in `eval_input_splits`: `POST /api/projects/{p}/tasks/{t}/eval_inputs` (eval_api). MCP: chat ✓. Assistant: allow.
  - Otherwise: `POST /api/projects/{p}/tasks/{t}/save_sample` (data_gen_api). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `save_sample` takes the `TaskRun` returned by `generate_sample`, verbatim. Any TaskRun body is accepted; the server only re-parents it to the task.
  - `eval_inputs` takes `{data:{type:"single_turn", user_message:{text: <input, JSON-stringified if object>}}, tags:["synthetic", "synthetic_session_<id>", <split_tag>]}`. The client adds these tags (`eval_input_save.ts`).
- **Effects:** Writes `runs/<id>/task_run.kiln` or an EvalInput. The sample's `saved_id` or `eval_input_id` is recorded in IndexedDB. Failures stay unsaved and can be retried. Undo means deleting the run (the runs area).
- **Agent notes:** Existing skill policy: "Never create eval data … no eval inputs" (`synthetic_data.md`, `benchmark_eval_inputs.md`). For non-eval data, the skill only allows `save_sample` after the user insists, and only after reading its doc.
- **Skill coverage:** `api_docs/post_..._save_sample.md`, `post_..._eval_inputs.md`, `synthetic_data.md`.

### Connect Kiln Pro (for batch flow / guide drafting)
- **UI:** `/generate/synth_data_pro_auth` or `/generate/data_guide_pro_auth` (CopilotAuthPage with the Kinde OAuth steps). These pages are reached when `verify_kiln_copilot_api_key` returns `is_valid: false`.
- **API:** `GET /api/provider/verify_kiln_copilot_api_key` (provider_api). MCP: chat ✓. Assistant: allow. `POST /api/provider/create_kiln_copilot_api_key` (provider_api). MCP: ✗ (not exposed). Assistant: deny.
- **Effects:** Stores the Kiln Pro key in the Kiln config.
- **Preconditions:** A Kiln Pro account.
- **Agent notes:** [HUMAN-ONLY?] Login and OAuth. The routes that need it fail with 401 ("This needs Kiln Pro, which is not connected…") from `get_copilot_api_key`.
- **Skill coverage:** `api_docs/get_api_provider_verify_kiln_copilot_api_key.md`, `data_guides.md` (link to the Kiln Pro settings).

### Plan a Kiln Pro batch
- **UI:** `/synth?batch=pro`, "Generate Synthetic Data Batch" form: Sample Count (max 200, default 50), Guidance (prefilled, with an undo to the template), Use Data Guide. Then "Generate Batch".
- **API:** `POST /api/projects/{p}/tasks/{t}/copilot/batch_plan` (batch_plan_api, proxies kiln_server `/v1/copilot/batch_plan`). MCP: chat ✓. Assistant: approval("Plan a synthetic batch with Copilot?").
- **Inputs:**
  - `guidance: str` (default `""`).
  - `count: int`, 1–200 (NUM_CASES_MAX).
  - `data_guide: str | null`. The UI sends the guide when Use Data Guide is on, otherwise null.
  - The server derives the task prompt (`_resolve_task_runtime_prompt`, which uses the default run config's prompt) and the input and output schemas.
- **Effects:** A remote Kiln Pro call; nothing is saved. Returns `{prompts: [count strings], summary}`.
- **Preconditions:** Kiln Pro connected.
- **Agent notes:** [UI-LOGIC] The default guidance comes from `kiln_pro_batch_plan_prefill()` (`synth_data_guidance_datamodel.ts`):
  - For training: a fixed "training set" text with about 20% edge cases.
  - For a spec-backed eval: `<eval_definition>` holding the spec definition.
  - For a legacy eval: `<judge_instructions>` holding the judge's eval steps, or `<judge_check>` for a programmatic judge.
- **Skill coverage:** `api_docs/post_..._copilot_batch_plan.md` only.

### Edit or discard a batch plan
- **UI:** Plan view: delete a prompt row, and "New Batch Plan" (back; asks for confirmation).
- **API:** none.
- **Effects:** Client state. The summary is flagged as possibly out of sync after an edit.
- **Skill coverage:** none.

### Generate inputs for a batch plan
- **UI:** Plan view "Generate Batch (N)" opens Generation Settings (model picker), then the inputs table. On the inputs screen, "Retry" covers failed inputs only, and "Regenerate" covers all inputs (asks for confirmation, discards outputs).
- **API:** `POST /api/projects/{p}/tasks/{t}/generate_inputs_batch` (data_gen_api). MCP: chat ✓. Assistant: approval("Generate a batch of inputs using LLM?"). Then poll `GET .../generate_inputs_batch/{job_id}` every 1 s (`lib/stores/kiln_pro_batch_store.ts`). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `prompts: list[str]`: one per input. A retry sends only the failed subset.
  - `data_guide: str | null`. **On this route `null` means no guide; it does NOT fall back to the saved guide** (the opposite of `generate_inputs`).
  - `run_config_properties` (Kiln agent; the server forces the simple prompt).
- **Effects:** An in-process asyncio job: concurrency 20, 1 retry. It is kept in memory (cap 100 finished jobs) and lost on server restart. It is not listed in `/api/jobs`, and there is no cancel route. Status returns `{status: running|complete|error, total, completed, errors, model_name, model_provider, results:[{index, input|null, error|null}]}`. The job status is `error` only if every item failed. Nothing is saved.
- **Agent notes:** Result `index` is the position within the submitted `prompts`, so a retry must map indices back to rows. The UI's "cancel" only stops polling. The UI draws a split tag per row when its input arrives.
- **Skill coverage:** `api_docs/post_..._generate_inputs_batch.md`, `get_..._generate_inputs_batch_job_id.md`.

### Generate outputs for a batch
- **UI:** Inputs screen "Generate Outputs" opens a model picker (full RunConfigComponent with output-schema structured mode; no tool lock), then the outputs run. "Remove Output" and "Remove Sample" are in the row menu.
- **API:** `POST /api/projects/{p}/tasks/{t}/generate_outputs_batch` (data_gen_api). MCP: chat ✓. Assistant: approval("Generate a batch of outputs using LLM?"). Then poll `GET .../generate_outputs_batch/{job_id}` every 1 s. MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `items: [{index, input}]`: rows with an input and no output.
  - `input_model_name`, `input_provider`.
  - `run_config_properties: RunConfigProperties`.
  - `guidance` (the UI sends none).
  - `session_id`.
  - `tags` (the UI sends none).
- **Effects:** The same in-memory job type, with concurrency 20. Each result is an **unsaved** `TaskRun` tagged `synthetic` and `synthetic_session_<id>`, with `adapter_name kiln_data_gen` and a fresh id. The route docstring says "saved runs", but the runs are not saved.
- **Agent notes:** The Kiln Pro flow does not apply template output guidance and does not lock tools.
- **Skill coverage:** `api_docs/post_..._generate_outputs_batch.md`, `get_..._generate_outputs_batch_job_id.md`.

### Save a Kiln Pro batch
- **UI:** Inputs screen "Save" opens a dialog with progress and an eval-input versus dataset breakdown. Saves run sequentially.
- **API:** `POST .../save_sample` for each run, or `POST .../eval_inputs` for eval_input splits. MCP: chat ✓. Assistant: allow.
- **Inputs:** The `task_run` from the outputs batch. **The client appends the row's split tag to `tags`** before posting. The eval-input body is the same as in the legacy flow.
- **Effects:** Writes runs or EvalInputs. Leaving the screen with unsaved rows discards them, after a confirmation.
- **Agent notes:** [UI-LOGIC] The split tag must be added client-side; it is not sent with the outputs batch. The same skill policies apply as for the legacy save.
- **Skill coverage:** `api_docs/post_..._save_sample.md`, `synthetic_data.md`.

### Select documents for Q&A generation
- **UI:** `/qna` step 1 opens the select documents dialog (choose document tags), then "Add".
- **API:** `GET /api/projects/{p}/check_library_state` (document_api). MCP: chat ✓. Assistant: allow. `GET /api/projects/{p}/documents?tags=a,b` (document_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Adds `{id, name, tags, extracted:false, parts:[]}` nodes to IndexedDB `qna_data_{p}_{t}` and resets the extractor selection.
- **Skill coverage:** none for the Q&A flow (`documents_api_list.md` for the routes).

### Run document extraction (Q&A step 2)
- **UI:** Step 2 "Run Extraction" opens the Document Extraction dialog: pick or create an extractor, then "Run Extraction". The dialog can be closed while the run continues.
- **API:**
  - `GET /api/projects/{p}/extractor_configs` (document_api). MCP: chat ✓. Assistant: allow.
  - `GET /api/projects/{p}/extractor_configs/{id}/run_extractor_config` (SSE, EventSource). MCP: chat ✓. Assistant: approval("Run document extractor? This processes all documents and may take significant time.").
  - On errors, `GET /api/projects/{p}/extractor_configs/{id}/extractions` (document_api). MCP: chat ✓. Assistant: allow.
- **Effects:** A streaming background extraction that writes Extraction records. Documents are marked extracted or failed in IndexedDB.
- **Agent notes:** Over MCP, SSE returns only `{event_count, message}` (`app/mcp/kiln_mcp_server/texts.py`), so the agent must re-read extractions afterwards. Extractor creation belongs to the documents area.
- **Skill coverage:** `rag.md` / documents API docs (extraction in general). Not for the Q&A flow.

### Configure Q&A guidance and chunking
- **UI:** The Generate Q&A Pairs dialog: Pairs per part (1–50, default 5), Guidance (templates `query_answer_generation` = `DEFAULT_QNA_GUIDANCE` in `qna/guidance.ts`, or `custom`), "Split documents into smaller chunks" (only when targeting all documents), chunk size and overlap tokens (size ≥ 1, overlap ≤ size), and a model picker.
- **API:** none until generation.
- **Effects:** Persisted in IndexedDB `generation_config` after a generation.
- **Agent notes:** [UI-LOGIC] The default guidance text lives only in the UI.
- **Skill coverage:** none.

### Generate Q&A pairs (all documents, one document, or one chunk)
- **UI:** Step 3 "Generate Q&A" for all documents (shows a re-chunk warning when parts already exist). Per-document menu "Generate Q&A Pairs". Per-chunk menu "Generate Q&A Pairs for Chunk".
- **API:**
  1. `POST /api/projects/{p}/extractor_configs/{extractor_id}/documents/{doc_id}/ephemeral_split` (document_api), for all or one document, with up to **5 concurrent** calls. MCP: chat ✓. Assistant: approval("Run ephemeral document split? This triggers backend processing.").
  2. `POST /api/projects/{p}/tasks/{t}/generate_qna` (data_gen_api), once per part, **sequentially**. MCP: chat ✓. Assistant: approval("Generate Q&A pairs using LLM?").
- **Inputs:**
  - `ephemeral_split` takes `{chunk_size: int|null, chunk_overlap: int|null}`. `null` returns one chunk with the full extraction text.
  - `generate_qna` takes `{document_id, part_text:[<chunk text>], num_samples (default 10, UI 5), run_config_properties (Kiln agent), guidance|null, tags:null}`, plus an optional query `session_id`. The UI does not send `session_id`.
- **Effects:** Paid calls; nothing is saved. Response `output.output` is JSON `{"generated_qna_pairs":[{query, answer}]}`. Non-string values are JSON-stringified client-side. Generating for all documents first clears every document's parts and re-chunks. Chunks are only re-fetched for documents with no parts, or when a chunk size is set.
- **Preconditions:** Documents are extracted and an extractor is selected.
- **Agent notes:** [UI-LOGIC] Chunking, the per-part loop and the pair bookkeeping are all client-side. The server tags the generated run with `synthetic`, `qna` and `synthetic_qna_session_<id>`, but the UI ignores that run.
- **Skill coverage:** `api_docs/post_..._generate_qna.md` only.

### Remove Q&A documents, chunks or pairs
- **UI:** Document menu "Remove Document". Chunk menu "Remove Chunk". Pair menu "Delete Q&A Pair" and "View in Dataset".
- **API:** none.
- **Effects:** Client state only.
- **Skill coverage:** none.

### Save all Q&A pairs
- **UI:** Step 4 "Save All" opens a dialog. Saves run sequentially.
- **API:** `POST /api/projects/{p}/tasks/{t}/save_qna_pair?session_id={id}` (data_gen_api), once per unsaved pair. MCP: chat ✓. Assistant: allow.
- **Inputs:** `{query, answer, model_name, model_provider, tags: [split_tag] | null}`. `session_id` is a required query param. The split tag is drawn client-side per pair from `splits`.
- **Effects:** Writes a `TaskRun`:
  - input = query, output = answer.
  - Both sources synthetic, with `adapter_name kiln_qna_manual_save`.
  - `trace = [system: task.instruction, user, assistant]`.
  - tags `["synthetic", "qna", "synthetic_qna_session_<id>", ...]`.
- **Agent notes:** The UI mints a new `session_id` on every page load. It is not persisted, so saves after a reload get a different session tag. The UI's text says the tag is `qna_session_<id>`, but the real tag is `synthetic_qna_session_<id>`. Q&A has no eval-input routing. When a Q&A session is launched for a rag eval, its splits come from the URL.
- **Skill coverage:** `api_docs/post_..._save_qna_pair.md`. Covered by `synthetic_data.md` only as "for a RAG task it generates Q&A pairs".

### Reset a Q&A session / resolve a splits conflict
- **UI:** `/qna` "Reset" (asks for confirmation). On load, if the URL `splits` differ from the saved splits and documents exist, a dialog offers Cancel or Continue (which clears the session).
- **API:** none.
- **Effects:** Clears IndexedDB `qna_data_*`. "Continue" in the conflict dialog applies the URL splits.
- **Skill coverage:** none.

### View the saved Data Guide
- **UI:** `/data_guide`. Shows the guide plus `created_at` and `created_by`. If no guide exists, it redirects to `/synth` (or to the eval builder when `return_to=builder`).
- **API:** `GET /api/projects/{p}/tasks/{t}/data_gen_guide` (data_gen_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Read-only. Returns the `DataGuide` or `null` (HTTP 200).
- **Skill coverage:** `data_guides.md`, `api_docs/get_..._data_gen_guide.md`.

### Edit the guide manually and save without verifying
- **UI:** `/data_guide` "Edit", then "Edit Manually": a dialog with the guide text and "Save Without Verifying" (or "Verify Changes"; see Review & refine). Multi-turn tasks get a plain "Edit Data Guide" text dialog (`data_guide_text_dialog.svelte`) instead.
- **API:** `POST /api/projects/{p}/tasks/{t}/data_gen_guide` (data_gen_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `guide: str` (a blank guide is rejected with 400) and `source: "manual"|"kiln_pro"|null`. The edit paths **omit `source`**, which preserves the existing value. The multi-turn dialog sends `guide.trim()`.
- **Effects:** Overwrites the one `DataGuide` file in place, or creates it with `source` defaulting to `manual`. Synchronous.
- **Agent notes:** Sending `source:"manual"` on an edit flips a Kiln Pro guide onto the manual refine branch. On multi-turn tasks, the guide is free text that describes users; the eval builder reads it.
- **Skill coverage:** `data_guides.md` ("Rigid facts", "Agent's role" step 2), `api_docs/post_..._data_gen_guide.md`.

### Delete the Data Guide
- **UI:** `/data_guide` delete icon (keyboard shortcut Delete or Backspace), then the confirm dialog.
- **API:** `DELETE /api/projects/{p}/tasks/{t}/data_gen_guide` (data_gen_api). MCP: chat ✓. Assistant: approval("Delete saved Data Guide?").
- **Effects:** Deletes the guide folder. Does nothing when no guide exists. Irreversible, except through git history.
- **Skill coverage:** `data_guides.md` ("ask the user first"), `api_docs/delete_..._data_gen_guide.md`.

### Preview inputs from a (draft) guide
- **UI:**
  - Manual setup "Continue".
  - `/data_guide` "Review & Refine", then Generation Settings and "Continue" (navigates to `/data_guide/refine` with an in-memory handoff).
  - "Verify Changes" in the edit dialog.
  - "Verify Edit" in the preview screen's guide editor.
  - "Regenerate Examples" after a failure.
  - Kiln Pro: automatic once the draft arrives.
- **API:** `POST /api/projects/{p}/tasks/{t}/data_gen_guide_preview` (data_gen_api). MCP: chat ✓. Assistant: approval("Generate preview samples using LLM?").
- **Inputs:** `guide: str`, `run_config_properties` (Kiln agent; the server forces the simple prompt), and `num_samples` 1–20 (server default 5; the UI always sends 5).
- **Effects:** `num_samples` parallel single-input model calls (`gen_type eval`, no topic). Returns `[{input}]`, with objects JSON-stringified. Calls that fail are dropped. If all fail, a 500 carries the provider's message. Nothing is saved.
- **Preconditions:** A model provider. The default model is the first with `suggested_for_data_gen && supports_structured_output && supports_data_gen && !deprecated && !untested_model` (`run_options_tiles.svelte`).
- **Agent notes:** The setup pages de-duplicate previews by input client-side (`dedupe_by_input`); the refine page does not.
- **Skill coverage:** `data_guides.md`, `api_docs/post_..._data_gen_guide_preview.md`.

### Rate previews and refine the guide
- **UI:** Preview screen. Each sample gets a "Realistic" or "Needs Work" rating, there is a general Feedback box, and a submit button whose label is Continue, Save Data Guide or Back to Data Guide. Secondary actions: "Save Without Refining Further" / "Save Without Verifying", and "Start Over". The guide can also be edited in place (Reset, Save, Verify Edit).
- **API:** If any sample is rated Needs Work or feedback is non-empty: `POST /api/projects/{p}/tasks/{t}/data_gen_guide_refine` (data_gen_api), then `POST .../data_gen_guide_preview`. If not (the guide was only edited), only the preview call runs. Refine: MCP: chat ✓, Assistant: approval("Refine guidance using LLM?"). Preview: MCP: chat ✓, Assistant: approval("Generate preview samples using LLM?").
- **Inputs:**
  - `current_guide`.
  - `source`: manual setup sends `"manual"`, Kiln Pro setup sends `"kiln_pro"`, and the refine page omits it (falls back to the saved guide's source).
  - `feedback: str`.
  - `preview_samples: [{input, looks_good: bool}]`: only the rated samples.
  - `run_config_properties`, used for the metaprompter call itself.
  - UI gating: submitting needs every sample rated, and feedback text is required if any sample is rated Needs Work.
- **Effects:** A metaprompter call using the task's runtime prompt and input schema (`generate_guidance_refinement_prompt`). Returns `{refined_guide}`, or the input guide unchanged if the model returns an empty guide. **Does not save.**
- **Agent notes:** For `kiln_pro` guides only the free-text feedback drives changes (`data_guides.md`). The refine page's handoff is memory-only.
- **Skill coverage:** `data_guides.md`, `api_docs/post_..._data_gen_guide_refine.md`.

### Save a guide from the review loop
- **UI:** Preview screen "Save Data Guide" or "Save Without Refining Further". The setup pages then show "Data Guide Saved" with Continue, which returns to synth (`session_continued=true`) or the eval builder.
- **API:** `POST .../data_gen_guide` (data_gen_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `{guide, source}`. Manual setup sends `"manual"`, Kiln Pro setup sends `"kiln_pro"`, and the refine page omits `source`.
- **Effects:** Creates or overwrites the guide.
- **Skill coverage:** `data_guides.md`.

### Choose a Data Guide workflow
- **UI:** `/data_guide_chooser` with a Manual versus Kiln Pro table. Manual opens the Add Example dialog and stashes the first example (`pending_example_store`), then goes to `/data_guide_setup`. Kiln Pro goes to `/generate/data_guide_pro_auth`, which forwards to setup.
- **API:** none. The page reads only localStorage for an in-flight job, which redirects to its spinner.
- **Agent notes:** `return_to=builder|synth` travels in the URL. It is stashed in sessionStorage `kiln_data_guide_return_to` across the OAuth hop.
- **Skill coverage:** `data_guides.md` (links).

### Add manual-setup example inputs
- **UI:** `/data_guide_setup` "+ Add Example" opens the dialog: either pick an existing non-synthetic run or enter one manually (a structured form for schema tasks). Each example row can be edited or removed. Then the model setting and "Continue".
- **API:** `GET /api/projects/{p}/tasks/{t}/runs_summaries` and/or `GET .../runs?limit=100` (`lib/utils/task_sample_example.ts`). MCP: chat ✓. Assistant: allow. `GET .../tasks/{t}`. MCP: chat ✓. Assistant: allow.
- **Effects:** Client state. On Continue the guide markdown is **built client-side** (`guide_setup_form.svelte`):
  ```
  # Reference Inputs

  ## Example 1
  ```input
  <text>
  ```
  ```
  The `## Example N` blocks are separated by blank lines. The rules sections are left to the refine metaprompter.
- **Agent notes:** [UI-LOGIC] An agent writing a manual guide must use this shape, because refine detects the manual flow by the `# Reference Inputs` heading.
- **Skill coverage:** `data_guides.md` (guide shapes).

### Gather Kiln Pro example inputs
- **UI:** `/data_guide_setup_copilot` "Add Inputs" opens a source picker:
  - Plaintext tasks: Upload Documents, Project Documents, Dataset, CSV Import.
  - Structured tasks: Dataset, CSV Import, Manual Entry.
  - "See All" opens a dialog with per-source filters and remove buttons.
- **API:**
  - Upload: `POST /api/projects/{p}/documents/bulk` (multipart; files are tagged `data_guide_example`) (document_api). MCP: chat ✓ (but see gaps). Assistant: allow.
  - Library: `GET /api/projects/{p}/documents`. MCP: chat ✓. Assistant: allow. Also `POST /api/projects/{p}/documents/edit_tags` only when auto-tags are configured, which the library path does not use. MCP: chat ✓. Assistant: allow.
  - Dataset: `GET .../runs_summaries` / `GET .../runs`, picked by tag and non-synthetic. MCP: chat ✓. Assistant: allow.
  - CSV: `POST /api/projects/{p}/tasks/{t}/copilot/parse_import_file` (multipart `file`) (copilot_api). MCP: chat ✓ (but see gaps). Assistant: allow.
- **Inputs:**
  - CSV must be UTF-8 and single-column, with an optional `input` header.
  - Structured tasks: each cell is a JSON object validated against the input schema.
  - Each example is at most 200,000 characters, and longer ones are skipped with a warning.
  - At most 200 entries in total (`MAX_TOTAL_ENTRIES`). When adding overflows, the client keeps the most recent or the first entries.
- **Effects:** Uploads create Document records (persisted). Everything else is client state. The parse route returns `{rows, error, warning}` and saves nothing.
- **Skill coverage:** `api_docs/post_..._copilot_parse_import_file.md`. No flow doc.

### Extract text for document examples (Kiln Pro setup)
- **UI:** On "Continue", if any document entries have no text, the extraction dialog opens and runs scoped by `document_ids`.
- **API:** `GET .../extractor_configs/{id}/run_extractor_config?document_ids=…` (SSE). MCP: chat ✓. Assistant: approval("Run document extractor? This processes all documents and may take significant time."). Then, per document, `GET /api/projects/{p}/documents/{doc_id}/extractions` (document_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Writes extractions. The client picks the newest extraction from the chosen extractor, falling back to the newest overall, and uses its `output_content` as the example text.
- **Agent notes:** [UI-LOGIC] The text hydration rule is client-side.
- **Skill coverage:** none for this flow.

### Start a Kiln Pro Data Guide draft job
- **UI:** `/data_guide_setup_copilot` "Continue" (after extraction). The client blocks if any example exceeds 200,000 characters.
- **API:** `POST /api/projects/{p}/tasks/{t}/copilot/data_guide_job/start` (copilot_api, proxies kiln_server). MCP: chat ✓. Assistant: approval("Draft a data guide from input examples with Copilot?").
- **Inputs:** `input_examples: list[str]`, 1–200 items, each ≤ 200,000 characters. For structured tasks every example must be JSON that matches the input schema (otherwise 422, naming each bad example). The server derives the prompt and input schema; the output schema is never sent.
- **Effects:** A **kiln_server background job** (job type `DATA_GUIDE_JOB`) that survives leaving the page. Returns `{job_id}`. The UI stores `{job_id, status, input_examples, run_config_properties, caller, created_at}` in localStorage and navigates to the spinner.
- **Preconditions:** Kiln Pro connected and no guide saved yet (the page redirects to `/data_guide` otherwise).
- **Agent notes:** Job ids cannot be listed (not in `/api/jobs`), so the agent must keep the `job_id`. The model chosen on the setup page is only used later, for previews.
- **Skill coverage:** `api_docs/post_..._copilot_data_guide_job_start.md`. `data_guides.md` says the draft "runs in the app".

### Poll the draft job and load its result
- **UI:** `/data_guide_setup_copilot/{job_id}` spinner. The global store polls every 3 s, and the progress widget can be dismissed (acknowledged). On success the draft is stashed and the page returns to setup, which generates 5 previews. On failure or cancellation the page returns with `?draft_failed=1` and the examples re-seeded. "Retry" and "Back to Setup" (which clears local tracking only) are offered.
- **API:** `GET .../copilot/data_guide_job/{job_id}/status` (copilot_api). MCP: chat ✓. Assistant: allow. `GET .../copilot/data_guide_job/{job_id}/result` (copilot_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Read-only. The status is held at `running` until the result is retrievable. The result returns 409 while the job is unfinished, 500 if the draft is empty, and otherwise `{draft_guide}`.
- **Agent notes:** No cancel route exists. After the result, the agent runs the preview, refine and save loop with `source: "kiln_pro"`.
- **Skill coverage:** `api_docs/get_..._data_guide_job_job_id_status.md`, `..._result.md`.

### Generate multi-turn synthetic-user cases
- **UI:** None in `/generate`. Used only by the Eval Builder (`/specs/.../builder`, other area).
- **API:** `POST /api/projects/{p}/tasks/{t}/multiturn_sdg/generate_cases` (multiturn_sdg_api, proxies kiln_server `/v1/synthetic_user/generate`). MCP: chat ✓. Assistant: approval("Generate synthetic-user cases? Uses an LLM call (cost).").
- **Inputs:** `target_specification: str` (min length 1) and `case_prompts: list[str]` (1–200, each non-empty; for example from `copilot/batch_plan`).
- **Effects:** The prompts are sent in chunks of 20, with 4 in flight, and nothing is saved. Returns `{cases: [{seed_prompt, synthetic_user_info: "<persona>…</persona><goal>…</goal><behavior_guidance>…</behavior_guidance>", scenario_index, …}]}`. Cases that fail are dropped. No cases at all gives a 502.
- **Preconditions:** Task `turn_mode == multiturn` (otherwise 400 `task_not_multiturn`) and Kiln Pro.
- **Skill coverage:** `api_docs/post_..._multiturn_sdg_generate_cases.md`. `benchmark_eval_inputs.md` mentions synthetic-user drives.

### Run a multi-turn synthetic-user batch
- **UI:** None.
- **API:** `POST /api/projects/{p}/tasks/{t}/multiturn_sdg/run_cases_batch` (SSE) (multiturn_sdg_api). MCP: chat ✓ (stream is collapsed). Assistant: approval("Run a multi-turn synthetic-user batch? Invokes the target model and the SU driver model for several turns per case (cost).").
- **Inputs:**
  - `cases` (1–200, the `generate_cases` shape, may be edited).
  - Exactly one of `target_run_config` (inline Kiln agent config) or `target_run_config_id`.
  - `turns`, 1–20 (default 5).
  - `su_driver: {model_name, model_provider}`.
  - `batch_tag` matching `[A-Za-z0-9_-]{1,64}` (auto-generated 12-hex if omitted).
- **Effects:** Streams `batch_started`, `turn_completed`, `case_completed`, `case_failed` and `batch_completed` events (`batch_failed` on a bug), then `data: complete`. Runs 4 cases at a time with 2 drive retries. **Saves** chained TaskRuns per conversation. The leaf is tagged `synthetic_user_case` and `synthetic_user_batch:<tag>` (plus `synthetic_user_ended_conversation` when the synthetic user ended early). Partial chains are deleted on failure. Costs real money for both models.
- **Agent notes:** Over MCP the stream returns only `{event_count, message}`. Pass your own `batch_tag` and then list runs by that tag to find the results.
- **Skill coverage:** `api_docs/post_..._multiturn_sdg_run_cases_batch.md` only.

## API routes with no UI

| Route | What it does | MCP |
|---|---|---|
| `POST /api/projects/{p}/tasks/{t}/multiturn_sdg/run_cases_batch` | SSE drive of synthetic-user conversations. Saves chained runs tagged `synthetic_user_batch:<tag>`. | chat ✓ (SSE collapsed to `{event_count,message}`) |
| `POST /api/copilot/generate_batch` | Kiln Pro: synthetic inputs (with outputs and a judgement) grouped by topic for a spec (`target_task_info`, `target_specification`, `num_samples_per_topic`, `num_topics`, `sdg_session_config`). Saves nothing. No UI references it. | chat ✓ |
| `POST /api/projects/{p}/tasks/{t}/multiturn_sdg/generate_cases` | No UI in this area; used by the Eval Builder. | chat ✓ |
| `POST .../generate_categories` with `data_guide` | The route accepts a per-call guide override. The UI never sends it. | chat ✓ |
| `POST .../generate_qna?session_id=` / `tags` | Server-side session tagging of the generated (unsaved) run. The UI sends neither. | chat ✓ |
| `POST .../generate_outputs_batch` `guidance` / `tags` | Output guidance and tags on batch outputs. The UI sends neither. | chat ✓ |

## Gaps for agent parity

- [UI-LOGIC] **The topic tree and the whole legacy session live in browser IndexedDB** (`synth_data_{p}_{t}_v2`). This includes topics, unsaved samples and outputs, the session id, splits and the per-sample split draws. There is no server model or API for a synth session. An agent cannot read, resume or contribute to a user's session, and must hold its own tree. The same is true of Q&A sessions (`qna_data_{p}_{t}`) and of Kiln Pro batch rows (memory only).
- [UI-LOGIC] **Guidance templates** (fine_tuning, toxicity, bias, maliciousness, jailbreak, factual_correctness, and the eval-derived issue, desired_behaviour, requirements, tool-use and programmatic templates) and **the Kiln Pro batch-plan prefill** are built in `synth_data_guidance_datamodel.ts` from the eval, spec and judge. No API returns them, so an agent cannot reproduce "pick the eval's template" without copying that code.
- [UI-LOGIC] **Split allocation and assignment:**
  - The eval split weights (train 40, val 25, test 25, golden 10, largest-remainder rounding; golden skipped for rag) are client-side (`eval_generation_splits.ts`).
  - So are the per-sample weighted random draw and the routing of eval_input-backed splits to `POST /eval_inputs` instead of `save_sample`.
  - In the Kiln Pro flow, the split tag is appended to `task_run.tags` client-side at save time.
- [UI-LOGIC] **Session tagging is inconsistent:**
  - Legacy and Kiln Pro sessions use a client-minted `session_id` stored in IndexedDB.
  - Q&A mints a new id on every page load, and the UI's copy shows `qna_session_<id>` while the real tag is `synthetic_qna_session_<id>`.
  - `/eval_inputs` saves get their session tags from the client.
- [UI-LOGIC] **`data_guide` null semantics differ by route.** On `generate_inputs` and `generate_categories`, `null` means use the saved guide and `""` means none. On `generate_inputs_batch` and `batch_plan`, `null` means none. The UI never sends `data_guide` on `generate_categories`. `data_guides.md` says "Topic generation always uses the saved guide", which is true of the UI but not the API.
- [UI-LOGIC] **Manual guide markdown** (`# Reference Inputs` / `## Example N` with an ```` ```input ```` fence) is built client-side. The `source` value differs by path (setup sends `manual`, Kiln Pro sends `kiln_pro`, edits omit it). The refine gating rules (every sample rated; feedback required when any is rated Needs Work; skip refine and only re-preview when the guide was just edited) are UI-only.
- [UI-LOGIC] **Q&A orchestration**: choose an extractor, run extraction (SSE), `ephemeral_split` per document (5 concurrent, `null` size gives the full document), `generate_qna` per chunk (sequential), parse `generated_qna_pairs`, then `save_qna_pair` with a client-drawn split tag. The default Q&A guidance text lives only in the UI (`qna/guidance.ts`).
- [UI-LOGIC] **Kiln Pro guide example hydration**: pick the newest extraction for the chosen extractor and use its `output_content`. There is also a 200-entry cap with keep-most-recent truncation.
- [UI-LOGIC] **Concurrency and batching**: the browser uses 5 workers for inputs and outputs, sequential leaf subtopics and sequential saves. Batch jobs use 20-way concurrency server-side. An agent calling the synchronous routes must pace itself.
- [NOT-MCP] **Background status over MCP:**
  - `generate_inputs_batch` / `generate_outputs_batch` jobs are in-process and memory-only: they are lost on restart, not listed in `/api/jobs`, and have no cancel.
  - Data Guide draft jobs live on kiln_server and are tracked only in browser localStorage, with no list route.
  - An agent must keep every `job_id` it starts.
  - `/api/jobs/events` (SSE) has `roles: []`.
- [NOT-MCP] **SSE routes collapse over `call_kiln_api`** to `{event_count, message}` (`app/mcp/kiln_mcp_server/texts.py`). For `run_cases_batch` this loses per-case run ids, failures and cost, and for `run_extractor_config` it loses progress and errors. The agent must re-query afterwards (runs by `synthetic_user_batch:<tag>`, document extractions).
- [NOT-MCP] **Multipart uploads**: `copilot/parse_import_file` and `documents/bulk` take `multipart/form-data` files. `call_kiln_api`'s `body` is `dict|list|str` (`app/mcp/kiln_mcp_server/api_tool/tool.py`), so CSV import and document upload appear unreachable over chat MCP even though `roles` includes chat. An agent would instead pass example strings directly to `data_guide_job/start`.
- [NOT-MCP] **Kiln Pro connection**: `POST /api/provider/create_kiln_copilot_api_key` has `roles: []` and is denied to the assistant. `batch_plan`, `data_guide_job/*`, `multiturn_sdg/generate_cases` and the copilot routes all need it.
- [NO-API] **Editing client-side items**: manual custom topics, delete topic, remove sample or output, delete plan prompt, remove Q&A document, chunk or pair. These only edit client state, and an agent does the same in its own state.
- [NO-API] **Cancelling or deleting jobs**: there is no route to cancel a running inputs or outputs batch job or a Data Guide draft job. The UI's back and cancel actions only stop polling or clear localStorage.
- [UI-LOGIC] **Model filters are UI-only.** The data-gen model filters (`requires_data_gen`, uncensored suggestion for adversarial templates, structured-output requirement) and the default data-gen model choice (`run_options_tiles.svelte`) are not enforced or exposed by the generate routes. Topic and input generation force `prompt_id = simple` server-side, but `prompt_id` is still required in the body.
- [NO-SKILL] **No flow documentation exists for:**
  - the Kiln Pro batch pipeline (batch_plan → generate_inputs_batch → generate_outputs_batch → save with split tag);
  - the Q&A pipeline;
  - the Kiln Pro Data Guide draft job flow (`data_guides.md` says it "runs in the app");
  - multi-turn SDG (`generate_cases` → `run_cases_batch`);
  - `copilot/generate_batch`;
  - templates, splits and eval-input routing.

  Only the auto-generated endpoint docs in `references/knowledge/api_docs/` cover these routes.
- [NO-SKILL] **Inaccurate API docs**: the `generate_outputs_batch` status route says it returns "saved runs", but the runs are unsaved and must go through `save_sample`. The `data_guides.md` claim about topic generation and the saved guide is inaccurate for the API.
- [HUMAN-ONLY?] **Existing skill policy**: `synthetic_data.md` and `benchmark_eval_inputs.md` say "Never create eval data", meaning no eval inputs and no runs tagged into an eval's splits. They also "advise strongly against an agent making" any other synthetic data, and make Data Guide creation "done in the app". The eval-goal routes (save to eval splits, `POST /eval_inputs`) are fully reachable over MCP, so parity here conflicts with current policy.
- [HUMAN-ONLY?] **Kiln Pro login** (OAuth) for the batch flow and guide drafting, and the human rating of preview samples (Realistic / Needs Work), which the refine loop is designed around.
- [UI-LOGIC] **Multi-turn tasks**: the generate pages refuse them ("not supported"), but the single-turn generate routes do not check `turn_mode`. The Data Guide for multi-turn tasks is plain text, saved through the same POST.

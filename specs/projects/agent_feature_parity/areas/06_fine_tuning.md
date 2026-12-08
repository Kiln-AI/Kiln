# Fine-tuning, dataset splits and dataset exports

## Overview

Fine-tuning trains a provider-hosted model (Fireworks, Together AI or Google Vertex) on a frozen subset of a task's runs, or exports that subset as JSONL for self-hosted training (Unsloth, Axolotl and others). The data model is `DatasetSplit` (`libs/core/kiln_ai/datamodel/dataset_split.py`): a frozen list of task-run IDs per split name (train/val/test/all), built from a dataset filter (`libs/core/kiln_ai/datamodel/dataset_filters.py`). The other class is `Finetune` (`libs/core/kiln_ai/datamodel/finetune.py`): a record of the provider job, the training system message, thinking instructions, data strategy and the run config used to call the tuned model. Provider adapters are in `libs/core/kiln_ai/adapters/fine_tune/`. The registry (`finetune_registry.py`) has only `fireworks_ai`, `together_ai` and `vertex`. Both classes are children of a Task and are saved under the task folder as `dataset_splits/<id> - <name>/dataset_split.kiln` and `finetunes/<id> - <name>/finetune.kiln`. Credentials are global Kiln settings (`Config`): `fireworks_api_key` + `fireworks_account_id`, `together_api_key`, `vertex_project_id` + `vertex_location` (plus Google ADC), and optionally `wandb_api_key`/`wandb_entity`/`wandb_base_url`.

## UI surface

| Page route | Purpose |
|---|---|
| `/fine_tune/[project_id]/[task_id]` | Lists the task's fine-tunes (name, type/data strategy, provider, base model, status, created). It refreshes provider status on load. The empty state links to create. Multi-turn tasks show a "not supported" warning and no create button. |
| `/fine_tune/[project_id]/[task_id]/create_finetune` | A 5-step wizard: base model/provider or download format; training prompt, data strategy, tools and skills; dataset (reuse, create split, or add data); advanced options (name, description, hyperparameters); then "Start Fine-Tune Job", or Step 5 "Download JSONL" for download formats. The form state is kept in IndexedDB (`create_finetune_state_<project>_<task>`). The selected model is kept in localStorage (`fine_tune_target_model`). |
| `/fine_tune/[project_id]/[task_id]/fine_tune/[finetune_id]` | Fine-tune detail: properties, training prompt, live status with "Reload Status", provider dashboard link, Edit (name/description), and "Run Fine Tune" (only when completed and a model ID is present). |
| Entry points (navigation only) | Optimize page "Fine-Tune" card (`routes/(app)/optimize/[project_id]/[task_id]/optimizers.ts`), sidebar Optimize group, `/settings/providers?highlight=finetune` (provider connection), `/dataset/[p]/[t]/add_data?reason=fine_tune...` (adding training data). |

## Actions

### List fine-tunes for a task (with status refresh)
- **UI:** `/fine_tune/[p]/[t]`, loads on page open. A table row click opens the detail page.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/finetunes?update_status=true` (app.desktop.studio_server.finetune_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `update_status` (bool, default `false`; the UI always sends `true`).
- **Effects:** Returns `Finetune[]`. With `update_status=true`, every fine-tune whose `latest_status` is not `completed`/`failed` is polled at its provider. The poll writes `latest_status`, and sometimes `fine_tune_model_id`, back to disk. For Fireworks, a poll that finds the job newly completed also runs a deploy (see "View a fine-tune"). Synchronous, one provider call per non-final tune.
- **Preconditions:** None to list. A status refresh needs each provider's credentials.
- **Agent notes:** The UI sorts by `created_at` descending on the client. `latest_status` is a cached value. Without `update_status` it can be stale. `TogetherFinetune.__init__` raises `ValueError("Together.ai API key not set")` (`together_finetune.py`). With `update_status=true`, a non-final Together tune and a missing Together key make the whole list call fail with HTTP 500. Fall back to `update_status=false`. Fine-tunes whose provider is not in the registry are skipped.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (endpoint table) plus `api_docs/get_api_projects_project_id_tasks_task_id_finetunes.md`.

### View a fine-tune and refresh its status
- **UI:** Detail page on load, and the "Reload Status" link.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/finetunes/{finetune_id}` (finetune_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** Path IDs only.
- **Effects:** Returns `{finetune: Finetune, status: {status: unknown|pending|running|completed|failed, message, error_details}}`. It always calls the provider live and persists `latest_status` and model-ID changes.
  - **Fireworks:** every call that finds the job `completed` also runs `_deploy()` (`fireworks_finetune.py`). Base models in `serverless_models` (Llama 3.1 8B/70B) get a serverless LoRA deploy. All others get a dedicated on-demand H100 deployment (`minReplicaCount: 0`, scale-to-zero after 300s), created if no READY/CREATING deployment exists. A dedicated deployment is billed at Fireworks while it is up. `fine_tune_model_id` is only set after a deploy succeeds.
  - **Together:** sets `fine_tune_model_id` from `output_name`.
  - **Vertex:** sets it from `tuned_model_endpoint_name`.
  - **Unknown provider:** returns status `unknown` with a message.
- **Preconditions:** Provider credentials. A missing Together key raises an error (500). Fireworks returns status `unknown` with a message instead. Vertex's `_status` has no try/except around `sft.SupervisedTuningJob`, so a credential or GCP error is likely to surface as a 500.
- **Agent notes:** Polling: no background job exists. The UI does not auto-poll. The user clicks "Reload Status". An agent should poll this GET on demand. A Fireworks tune can be used only after a GET status call has run the deploy, because that is what sets `fine_tune_model_id`. The detail page also builds client-side display values that the API does not return:
  - The job dashboard link. Together: `https://api.together.ai/jobs/{provider_id}`. Fireworks: `https://app.fireworks.ai/dashboard/fine-tuning/supervised/{last path segment}` when `properties.endpoint_version == "v2"`, else `/fine-tuning/v1/...`. Vertex: a console URL derived from the `provider_id` path.
  - The model link (Together only).
  - Fireworks IDs trimmed to their last path segment.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Step 7, "Status / Deployment Gotchas", including the Fireworks re-deploy). The skill does not say that this GET can create a paid dedicated Fireworks deployment.

### Edit a fine-tune's name and description
- **UI:** Detail page, "Edit" button, then EditDialog ("Fine Tune Name", "Description").
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}/finetunes/{finetune_id}` (finetune_api). MCP: chat ✓. Assistant: approval("Allow agent to edit fine-tune? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `name` (required, FilenameString: 1–120 chars, filename-safe). `description` (string|null, optional). The UI always sends both fields, with an empty string when blank.
- **Effects:** Overwrites both fields in `finetune.kiln`. Synchronous. Reversible by another PATCH. The provider job is not renamed.
- **Agent notes:** `description` is replaced, not merged. Omitting it sets it to `null`. Send the current description to keep it. These are the only mutable fields. Note that the fine-tune `name` is also the display name of its run config and model entry.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (endpoint table) plus `api_docs/patch_api_..._finetunes_finetune_id.md`.

### List fine-tune providers and base models
- **UI:** Create page, Step 1 "Model & Provider" fancy-select. Loaded through `lib/stores/fine_tune_store.ts`.
- **API:** `GET /api/finetune_providers` (finetune_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** None.
- **Effects:** Read-only. Returns `[{name, id, enabled, models: [{name, id, data_strategies_supported[], supports_function_calling}]}]`. Together and Vertex models come from `ml_model_list.py` entries with `provider_finetune_id`. Fireworks models are fetched live from the Fireworks API, only when a Fireworks key is set, filtered to `FIREWORKS_SUPPORTED_FINETUNE_MODELS`, with full IDs like `accounts/fireworks/models/qwen3-8b`. Together models are always `supports_function_calling=false`. `enabled` means the provider's required config keys are set.
- **Preconditions:** None. Without a Fireworks key the Fireworks model list is empty.
- **Agent notes:**
  - The UI value is `"<provider.id>/<model.id>"`, split at the first `/`, so it is `provider=id` and `base_model_id=model.id`. Use the fields directly.
  - The UI groups models into "with Tool Calling Support", "without Tool Calling Support" and "Requires API Key Configuration" (disabled, badge). It also adds a synthetic "Download Dataset" group (see the download action).
  - The server does not block creating a tune on a disabled provider. It fails later, at start.
  - `data_strategies_supported` is the allowed set for the create call: `final_only` + `two_message_cot` by default, `final_and_intermediate_r1_compatible` only for R1-parser models, and Fireworks `qwen3*` gets `final_only` + `final_and_intermediate_r1_compatible`.
  - OpenAI is not a fine-tune provider in code.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Step 3, provider breakdown). The provider breakdown is inaccurate: it lists OpenAI and says Vertex is not dispatched by Kiln.

### Connect a fine-tuning provider (credentials)
- **UI:** Create page, the "For 1-click fine-tuning connect Fireworks, Together, or Google Vertex" link. It sets a progress banner and goes to `/settings/providers?highlight=finetune`.
- **API:** `POST /api/provider/connect_api_key` (provider_api). MCP: ✗ (not exposed, roles `[]`). Assistant: deny. (Covered in the providers/settings area.)
- **Inputs (per provider):**
  - Fireworks: API key + account ID.
  - Together: API key.
  - Vertex: project ID + location. Google ADC must be set up beforehand with `gcloud auth application-default login`. Kiln checks with a test Gemini call.
  - Weights & Biases (optional): key, optional custom entity and base URL.
- **Effects:** Writes the keys to the Kiln settings file. Kiln makes a test call to each provider.
- **Agent notes:** This is a hard precondition for every paid fine-tune action. Without it, create fails (500) and status returns `unknown` or 500. W&B is used automatically when connected: Together always, Fireworks only when `wandb_base_url` is unset. If the W&B entity cannot be resolved, a Fireworks create fails.
- **Skill coverage:** `references/knowledge/provider_setup.md` (general). Fine-tune-specific credentials (Fireworks account ID, Vertex ADC + location) appear only indirectly.

### Get a provider's hyperparameters
- **UI:** Create page, Step 4 "Advanced Options" collapse. It loads when the provider changes (not for download options) and renders one text input per parameter, labeled `"<name> (<type>)"`, with an optional flag.
- **API:** `GET /api/finetune/hyperparameters/{provider_id}` (finetune_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `provider_id` ∈ `fireworks_ai | together_ai | vertex`. Others return 400 "Fine-tune provider ... not found".
- **Effects:** Read-only. Returns `[{name, type: string|int|float|bool, description, optional}]`. All current parameters are optional.
  - Fireworks: `epochs`, `learning_rate`, `batch_size`, `lora_rank`.
  - Together: `epochs`, `learning_rate`, `batch_size`, `num_checkpoints`, `min_lr_ratio`, `warmup_ratio`, `max_grad_norm`, `weight_decay`, `lora_rank`, `lora_dropout`, `lora_alpha`.
  - Vertex: `learning_rate_multiplier`, `epochs`, `adapter_size`.
- **Agent notes:** See "Set hyperparameters" for the type rules.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Step 4). Its example names `n_epochs`/`learning_rate_multiplier` are partly wrong: no provider has `n_epochs`, and only Vertex has `learning_rate_multiplier`.

### Get fine-tune dataset info (eligible tags and reusable datasets)
- **UI:** Create page, Step 3 (`select_finetune_dataset.svelte`). It reloads whenever the selected tools or skills change.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/finetune_dataset_info` (finetune_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `tool_ids` (repeated query param, tool and skill IDs). `empty_tool_filter` (bool, default false). With `true` and no `tool_ids`, the filter means "runs with no tools/skills". The UI always sends one of the two: `tool_ids=[...tools, ...skills]` when any are selected, else `empty_tool_filter=true`.
- **Effects:** Read-only. Returns:
  - `existing_datasets`: only splits that some fine-tune references. Splits never used by a fine-tune are hidden here.
  - `existing_finetunes`.
  - `finetune_tags`: per tag that starts with `fine_tune`, the `count`, `reasoning_count`, `high_quality_count` and `reasoning_and_high_quality_count`.
  - `eligible_finetune_tags`: the same counts, but only for runs whose exact tool set equals the filter.
  - `eligible_datasets`: existing datasets whose uniform tool set equals the filter.
- **Agent notes:**
  - Only tags with the prefix `fine_tune` are counted, for example `fine_tune`, `fine_tune_data` or `fine_tune_x`.
  - Tool matching is exact set equality.
  - UI warnings worth replicating: "only ineligible tags" means the tags exist but none match the tools. "Eligible tags but no eligible datasets" means the datasets exist but none match the tools.
  - The UI offers "Reuse Dataset" only when `eligible_datasets` is non-empty, and "Create a New Fine-Tuning Dataset" only when `eligible_finetune_tags` is non-empty.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Step 1, Tag Requirement) plus its api_doc. The tool-filter semantics are not explained in the knowledge file.

### Create a dataset split (filters and split strategy)
- **UI:** Create page, Step 3 "Create a New Fine-Tuning Dataset", which opens the "New Fine-Tuning Dataset" dialog:
  - "Dataset Filter Tag (Required)": fancy-select of `eligible_finetune_tags`, auto-selected when only one exists.
  - "Filter to Reasoning Samples" checkbox.
  - "Filter to Highly Rated Samples" checkbox.
  - Advanced "Dataset Splits" select.
  - Live sample count with warnings: 0 = error, under 25 red, under 50 = "suggest at least 50".
  - "Create Dataset" button, shown only when the count is greater than 0.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/dataset_splits` (finetune_api). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `dataset_split_type` (required): one of
    - `train_val`: 80% train / 20% val. UI default, "Recommended".
    - `train_test`: 80% train / 20% test. The UI mislabels it "80% Training, 10% Test, 10% Validation".
    - `train_test_val`: 60/20/20.
    - `train_test_val_80`: 80/10/10.
    - `all`: a single split named `all`.
  - `filter_id` (required, DatasetFilterId): one of
    - the static filters `all`, `high_rating`, `thinking_model`, `thinking_model_high_rated`;
    - `tag::<tag>`;
    - `multi_filter::<id>&<id>...` (AND; escape a literal `&` as `\&`).
  - `name` (optional; empty gives a generated memorable name). The UI never sends one.
  - `description` (optional). The UI never sends one.
- **Effects:**
  - Saves `dataset_split.kiln` synchronously. Matching leaf runs are shuffled at random, so the result is not reproducible. The last split takes the rounding remainder.
  - Only run IDs are stored. A run deleted later becomes "missing" and breaks export and training ("Task run ... not found").
  - The server accepts a filter that matches 0 runs and saves an empty split.
  - No eval-split exclusion is applied. Any run matching the filter is included.
  - Free; no provider call. No delete or rename route exists, so the split stays on disk.
- **Agent notes:**
  - Replicate the UI filter string: `"tag::" + tag`, or, when either checkbox is on, `"multi_filter::tag::" + tag` + `"&thinking_model"` if reasoning + `"&high_rating"` if highly rated.
  - `high_rating` means a repaired output, or an overall rating of 5-star ≥ 4 or pass/fail = pass.
  - `thinking_model` means the run has reasoning or chain-of-thought intermediate output.
  - Preview the count first with `finetune_dataset_info` (the `*_count` fields of the chosen tag). Do not create a split that holds 0 runs.
  - The UI only offers `fine_tune*` tags. The API accepts any tag.
  - The UI selects the new split as the dataset at once; there is no further call.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Step 2). It gives no `filter_id` grammar and no split-type mapping, and wrongly mentions "90/10".

### List dataset splits
- **UI:** None directly. The create page shows only splits that a fine-tune uses, through `finetune_dataset_info`.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/dataset_splits` (finetune_api). MCP: chat ✓. Assistant: allow.
- **Effects:** Read-only. Returns all `DatasetSplit` records, including orphan splits, with `splits` definitions, `split_contents` (run IDs per split) and `filter`.
- **Agent notes:** This is the only way to find a split created but not yet used. A split's tool uniformity is not returned. For a tools-matched split, use `finetune_dataset_info`'s `eligible_datasets`.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Confirmation Rule step 3) plus its api_doc.

### Reuse a dataset split from an existing fine-tune
- **UI:** Create page, Step 3 "Reuse Dataset from an Existing Fine-Tune", which opens a dialog of cards (name, created, size per split, "Tunes Using Dataset"). A click selects it. "Change Dataset" clears the selection.
- **API:** None beyond `finetune_dataset_info`. The selection is client-side. The chosen `id` is later sent as `dataset_id`.
- **Agent notes:** Any split ID from `GET dataset_splits` works as `dataset_id`, including orphans the UI hides. The UI also clears the selection when the tool selection changes and the split is no longer in `eligible_datasets`. Replicate this check yourself: the server does not compare a split's tools with the fine-tune's tools.
- **Skill coverage:** Partial: `references/knowledge/fine_tuning.md` ("Grid Search": one shared dataset).

### Add fine-tuning data (hand-off)
- **UI:** Create page, Step 3 "Add Fine-Tuning Data". It sets a progress banner and goes to `/dataset/{p}/{t}/add_data?reason=fine_tune&template_id=fine_tuning&splits=fine_tune_data:1.0&finetune_link=/fine_tune/{p}/{t}/create_finetune[&fine_tuning_tools=<ids>]`. The new data is tagged `fine_tune_data`.
- **API:** None in this area. The data-gen, CSV-upload or tagging areas handle it. Retagging existing runs uses `POST /api/projects/{project_id}/tasks/{task_id}/runs/edit_tags` (run_api; MCP: chat ✓; Assistant: allow).
- **Agent notes:** For data to count, runs must carry a tag that starts with `fine_tune` and must have been produced with exactly the tool and skill set the tune targets.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Tag Requirement) and `references/knowledge/synthetic_data.md`.

### Choose the training system prompt and thinking instructions
- **UI:** Create page, Step 2 PromptTypeSelector with `exclude_cot=true`. It offers prompt generators (chain-of-thought ones hidden; few-shot and repairs disabled when the task lacks rated or repaired data), "Custom Fine Tuning Prompt", and saved prompts (chain-of-thought ones hidden). With "custom" it shows a "Custom System Prompt" textarea. With custom and `two_message_cot` it also shows "Custom Thinking Instructions", default "Think step by step, explaining your reasoning.".
- **API:** Options come from `GET /api/projects/{project_id}/tasks/{task_id}/prompts` (prompt area). The values feed `POST .../finetunes` or `GET /api/download_dataset_jsonl`.
- **Inputs:**
  - `system_message_generator`: any PromptId, for example `simple_prompt_builder` (the UI default), `few_shot_prompt_builder`, `multi_shot_prompt_builder`, `repairs_prompt_builder` or a saved prompt ID. Sent only when not custom.
  - `custom_system_message`: sent only when the method is custom.
  - `custom_thinking_instructions`: sent only when the method is custom and the strategy is `two_message_cot`.
- **Effects:** `system_message_from_request`:
  - A non-empty `custom_system_message` wins. Otherwise the generator is required, else 400.
  - The generator is built with `include_json_instructions=False`. Selected skills are added to the prompt.
  - Thinking instructions: `None` for non-thinking strategies and for `final_and_intermediate_r1_compatible`. Otherwise the custom value, else the task's default chain-of-thought prompt.
  - The resolved text is frozen into `Finetune.system_message` / `thinking_instructions`.
  - Together adds "Return only JSON. Do not include any non JSON text." for tasks with an output schema.
- **Agent notes:** The server accepts chain-of-thought generators even though the UI hides them. Sending `custom_thinking_instructions` with a non-thinking strategy is ignored by the request builder (no error).
- **Skill coverage:** Not covered in `fine_tuning.md` (it does not say that one of generator/custom is required, or how they resolve). Prompt IDs are covered by the prompt docs.

### Choose the data strategy (standard vs reasoning/thinking training)
- **UI:** Create page, "Reasoning" select. Options are the model's `data_strategies_supported`, labeled "Final Response Only (Recommended)", "Thinking - Learn both thinking and final response" and so on. Changing the model resets the value to the first supported option. The dataset step warns when a thinking strategy is chosen without a `thinking_model` filter on the split.
- **API:** None (client-side). This sets `data_strategy` on create or download.
- **Inputs:** `final_only` | `two_message_cot` | `final_and_intermediate_r1_compatible`. `final_and_intermediate` is legacy. Pydantic (422) rejects it for new tunes because it is never in the allowed set.
- **Effects:** The create request is checked against `infer_data_strategies_for_model(provider, base_model_id)` (`finetune_api.py`). For downloads the UI offers `final_only`, `two_message_cot` and `final_and_intermediate_r1_compatible`. It intends to drop R1 for tool-call and Vertex formats, but `update_data_strategies_supported` returns early without updating the options (UI bug). The download API itself accepts any `ChatStrategy`.
- **Agent notes:** For R1-style strategies every training run must have thinking data, or formatting fails ("Thinking data is required..."). Use a `thinking_model` filter.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (archetypes). It wrongly says to use `final_and_intermediate` for reasoning tunes. The value to use is `two_message_cot` (or R1 for R1 models).

### Choose tools and skills to train on
- **UI:** Create page, RunConfigComponent with the model and prompt selectors hidden, showing the tools selector (no "create task tool" button, no OpenEnv tools) and the skills selector. Both are disabled and cleared when the selected model has `supports_function_calling=false`, which includes all Together models.
- **API:** Options come from `GET /api/projects/{project_id}/available_tools` and `GET /api/projects/{project_id}/skills` (other areas). The selection feeds `finetune_dataset_info` filtering and `run_config_properties.tools_config.tools`.
- **Agent notes:** Skill tool IDs use the prefix `kiln_tool::skill::`. The UI sends `tools_config.tools = [...tools, ...skills]`. The server does not check that the dataset's tool set matches, or that the model supports tools. The formatter uses each run's own recorded tools. Replicate the UI rules: pick only datasets from `eligible_datasets` for this tool set, and no tools for models where `supports_function_calling` is false.
- **Skill coverage:** Partial: `references/knowledge/fine_tuning.md` (Tool-Use archetype, exact-match rule). The API mechanics are not covered.

### Set hyperparameters, name and description
- **UI:** Create page, Step 4 "Advanced Options" collapse: "Name" (blank gives a generated name), "Description", one input per hyperparameter. Hidden for download options.
- **API:** None (client-side). Feeds `parameters`, `name` and `description` on create.
- **Inputs and validation:**
  - The UI drops empty values. It parses `int` with `parseInt` and rejects non-integer strings such as `1.1`. It parses `float` with `parseFloat`. `bool` must be the string `true` or `false`.
  - Server (`BaseFinetuneAdapter.validate_parameters`): unknown keys are rejected. `int` must be a JSON integer. `float` accepts an int or a float. `bool` must be a boolean. A failure surfaces as HTTP 500 with the ValueError message.
- **Agent notes:** Send typed JSON values (for example `{"epochs": 3, "learning_rate": 0.0001}`), not strings. Together ignores values of the wrong Python type when building its payload. Provider documentation of ranges appears only in each parameter's `description`. There is no server-side range check.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Step 4/5). The parameter names it cites are partly wrong.

### Start a fine-tune job
- **UI:** Create page, "Start Fine-Tune Job" (visible once a non-download model and a dataset are selected). On success it shows "Fine Tune Created" with a "View Fine Tune Job" link, reloads the run-configs store, clears the saved form state and sets a progress banner.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/finetunes` (finetune_api). MCP: chat ✓. Assistant: approval("Creating a fine-tune incurs cost. Allow agent to proceed?").
- **Inputs:**
  - `provider` (required; `fireworks_ai|together_ai|vertex`).
  - `base_model_id` (required; the model `id` from `/api/finetune_providers`).
  - `dataset_id` (required).
  - `train_split_name` (required). The UI sends `"train"` if the split has it, else `"all"`.
  - `validation_split_name`. The UI sends `"val"` only if the split defines `val`. Never `test`.
  - `parameters` (required object; `{}` allowed).
  - `data_strategy` (required).
  - `system_message_generator` or `custom_system_message` (at least one required).
  - `custom_thinking_instructions` (optional).
  - `name` and `description` (optional; a blank name gives a generated memorable name).
  - `run_config_properties`: optional in the schema, but `create_and_start` raises "Run config is required" (500) without it.
    - The UI builds it from RunConfigComponent: `{type:"kiln_agent", model_name:<last path segment of base_model_id>, model_provider_name:<provider>, prompt_id:"simple_prompt_builder" (component default), temperature:1.0, top_p:1.0, structured_output_mode:"default", thinking_level:null, input_transform:null, tools_config:{tools:[...tools,...skills]}}`.
    - The server then overwrites `model_provider_name="kiln_fine_tune"`, `model_name="<project_id>::<task_id>::<finetune_id>"` and `prompt_id="fine_tune_prompt::<project_id>::<task_id>::<finetune_id>"`.
    - For structured tasks it also sets `structured_output_mode`: Fireworks/Vertex `json_mode`, Together `json_custom_instructions`.
  - `provenance` (optional; validated before create).
- **Effects:**
  - Synchronous provider dispatch, then `finetune.kiln` is saved with `provider_id` (the job ID) and status `unknown`.
  - Fireworks creates and uploads a provider dataset (train split only; the validation split is not sent) and creates a `supervisedFineTuningJob` with optional W&B. It sets `properties.endpoint_version="v2"`.
  - Together uploads train (and val) JSONL and creates a LoRA job with suffix `kiln_ai_<id>` and optional W&B.
  - Vertex creates or uses a GCS bucket `kiln-ai-data-<vertex_project_id>`, uploads JSONL and starts `sft.train` with labels.
  - The training run is paid by the user at the provider and cannot be undone from Kiln: there is no cancel or delete route. Training runs in the background at the provider; track it with the GET status call.
- **Preconditions:**
  - A single-turn task (multi-turn returns 400).
  - Provider credentials (else a 500 ValueError at start).
  - An existing dataset split (404 otherwise) that contains the train and validation split names.
  - Referenced task runs still exist.
  - For structured-output tasks, every output must be valid JSON.
- **Agent notes:**
  - Order of calls that mirrors the UI: `GET /api/finetune_providers`, then `GET /api/finetune/hyperparameters/{provider}`, then `GET finetune_dataset_info` with the tool filter, then optionally `POST dataset_splits`, then `POST finetunes`, then poll `GET finetunes/{id}`.
  - Errors: pydantic and data-strategy errors return 422. A bad generator returns 400. Adapter and provider errors return 500 with the provider message. A partial failure after a provider dispatch can leave a provider job with no Kiln record.
  - The server checks neither `enabled` nor dataset-tool consistency.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Confirmation Rule, Prepare-the-Config, Step 6) plus `api_docs/post_api_..._finetunes.md`. The skill omits that `run_config_properties` is required in practice and what it must contain.

### Download a dataset split as JSONL (self-hosted / other infrastructure)
- **UI:** Create page, Step 1. Pick a "Download Dataset" option:
  - OpenAI chat (`openai_chat_jsonl`)
  - OpenAI chat with JSON response (`openai_chat_json_schema_jsonl`)
  - OpenAI chat with tool call response (`openai_chat_toolcall_jsonl`)
  - HuggingFace chat template (`huggingface_chat_template_jsonl`)
  - HuggingFace chat template with tool calls (`huggingface_chat_template_toolcall_jsonl`)
  - Vertex Gemini (`vertex_gemini`)

  The three structured-only formats are hidden when the task has no `output_json_schema`. Then pick the prompt, strategy, tools and dataset. Step 5 shows one "Download Split: <name> (<n> examples)" button per split in `split_contents`. Each opens `window.open(base_url + "/api/download_dataset_jsonl?...")`.
- **API:** `GET /api/download_dataset_jsonl` (finetune_api). MCP: chat ✓ by roles, but with `eval_data=bulk`: on the default `chat` role (which withholds val/test items) `require_no_withheld_items` always returns 403. It works only on the `open` role. Assistant: deny.
- **Inputs (query):**
  - `project_id`, `task_id`, `dataset_id`, `split_name` (required; must be a key of `split_contents`, else 404).
  - `format_type` (required; one of the DatasetFormat values above, else 400).
  - `data_strategy` (required; any ChatStrategy value, else 400).
  - `system_message_generator` / `custom_system_message` / `custom_thinking_instructions` (same rules as create; the UI sends them only when defined).
- **Effects:** Writes a temp file `"<dataset name> -- split-<split> -- format-<fmt> -- cot|no-cot.jsonl"` and streams it as `application/jsonl`, `Content-Disposition: attachment`. Read-only on project data. Free.
- **Preconditions:** A single-turn task (else 400). The dataset's runs must share one uniform tool set (else 400 "Dataset contains mixed tool/skill selections and cannot be exported"). Skills from that tool set are added to the system message. Structured formats need JSON outputs.
- **Agent notes:** A raw GET is enough; there is no orchestration. Through MCP, use `save_to_tmpfile`, because the body is JSONL, not JSON. Default MCP access refuses it, by design.
- **Skill coverage:** `references/knowledge/fine_tuning.md` (Self-hosted line and endpoint table note: "the user downloads it in the app") plus `api_docs/get_api_download_dataset_jsonl.md`. Format values are not listed in the skill.

### Reset the create-fine-tune form
- **UI:** Create page, "Reset" action button. After `confirm()` it clears the IndexedDB saved state and reloads the page.
- **API:** None (browser-local state only).
- **Agent notes:** An agent has no equivalent need. Note that the UI restores a previous draft (model, dataset ID, prompt, strategy, hyperparameters, tools) from IndexedDB, so a user may see stale selections.
- **Skill coverage:** none (not needed).

### Use a completed fine-tune (run it, or use it as a run config or model)
- **UI:** Detail page, "Run Fine Tune" (shown when `status == completed` and `fine_tune_model_id` is set). It sets `ui_state.selected_model = "kiln_fine_tune/<project_id>::<task_id>::<finetune_id>"` and goes to `/run`. There, RunConfigComponent picks the model's `model_specific_run_config` (`finetune_run_config::...`) and the PromptTypeSelector selects the "Fine-Tune Prompt" (`fine_tune_prompt::<p>::<t>::<f>`, badge "Recommended").
- **API:**
  1. `GET /api/projects/{project_id}/tasks/{task_id}/run_configs` (eval_api). MCP: chat ✓. Assistant: allow. It includes a synthetic run config `id="finetune_run_config::<p>::<t>::<f>"` for every fine-tune with `run_config` and `fine_tune_model_id`.
  2. Optionally, `GET /api/available_models` (provider_api). MCP: chat ✓. Assistant: allow. It includes a "Fine Tuned Models" group with `provider_id="kiln_fine_tune"`, model `id="<p>::<t>::<f>"`, `task_filter=[task_id]` and `model_specific_run_config`.
  3. `POST /api/projects/{project_id}/tasks/{task_id}/run` (run_api). MCP: chat ✓. Assistant: approval("Run task with LLM?"). Send `run_config_properties` set to the fine-tune's `run_config` (from GET finetune or run_configs), and optionally `task_run_config_id` set to the `finetune_run_config::...` ID.
- **Inputs:** Either the run config, or the equivalent hand-built properties: `model_provider_name:"kiln_fine_tune"`, `model_name:"<p>::<t>::<f>"`, `prompt_id:"fine_tune_prompt::<p>::<t>::<f>"`, the trained `tools_config`, and `structured_output_mode` from `run_config`. Legacy tunes fall back to the top-level `structured_output_mode`, else `json_instructions`.
- **Effects:** The run calls the provider's hosted fine-tuned model and is billed at the provider's inference price. Fireworks dedicated deployments scale to zero after 5 minutes idle. Fireworks may un-deploy idle tunes, and a later GET status call re-deploys them.
- **Preconditions:** Status completed, `fine_tune_model_id` set (for Fireworks only after a deploy-triggering GET), and the provider still connected.
- **Agent notes:** `finetune_run_config::` IDs can be used anywhere a run config ID is accepted (evals and comparisons; `resolve_task_run_config` in `libs/server/kiln_server/task_api.py`). They are not saved TaskRunConfig files, so they cannot be PATCHed, and they are hidden from the saved-configs list in some dropdowns. To vary temperature or prompt, create a new run config with `POST /api/projects/{project_id}/tasks/{task_id}/run_configs` using `model_provider_name="kiln_fine_tune"`. "Deploy" is automatic: Kiln has no explicit deploy endpoint; Fireworks deploys as a side effect of the status GET.
- **Skill coverage:** `references/knowledge/fine_tuning.md` ("After Fine-Tuning Completes") and `references/levers/model.md`. The skill's recipe is wrong: it says `model_name: {fine_tune_model_id}`, but the name must be the Kiln nested ID `<p>::<t>::<f>`. It also does not mention the ready-made `finetune_run_config::` ID or the `fine_tune_prompt::` prompt.

### Open the provider job dashboard or model page
- **UI:** Detail page, "Job Dashboard" button and linked "Model ID"/"Job ID" values (external links built on the client, see "View a fine-tune").
- **API:** None.
- **Agent notes:** An agent can build the same URLs from `provider_id`, `fine_tune_model_id` and `properties.endpoint_version`.
- **Skill coverage:** none.

## API routes with no UI

| Route | What it does | MCP |
|---|---|---|
| `GET /api/projects/{project_id}/tasks/{task_id}/dataset_splits` | Lists all dataset splits, including orphan splits that the UI never shows. | chat ✓ (Assistant: allow) |
| `GET /api/projects/{project_id}/tasks/{task_id}/finetunes` with `update_status=false` | Lists fine-tunes without provider polling (the UI always uses `true`). | chat ✓ (Assistant: allow) |
| `POST .../dataset_splits` with `name`, `description`, static filters (`all`, `high_rating`, `thinking_model`, `thinking_model_high_rated`), non-`fine_tune` tags or arbitrary `multi_filter::` combinations | The UI only builds `tag::<fine_tune*>` with optional `&thinking_model`/`&high_rating`, and never names a split. | chat ✓ (Assistant: allow) |
| `POST .../finetunes` with `provenance` | Records the fine-tune's lineage. The UI never sends it. | chat ✓ (Assistant: approval) |

## Gaps for agent parity

- [NO-API] There is no route to delete a fine-tune, cancel or stop a running provider job, or delete or rename a dataset split. The UI has none either, so this is not a parity gap. Records can only be removed by deleting files on disk. A job started by mistake cannot be stopped from Kiln.
- [NO-API] There is no explicit deploy or redeploy endpoint. Fireworks deployment is a side effect of `GET .../finetunes/{id}`. That GET can create a dedicated, billed H100 deployment for non-serverless base models, yet its Assistant policy is plain `allow` with no approval. Flag: a paid action hidden in a read.
- [NOT-MCP] Connecting fine-tune providers (Fireworks key + account ID, Together key, Vertex project/location, W&B) goes through `POST /api/provider/connect_api_key` (roles `[]`, Assistant deny). Vertex also needs `gcloud auth application-default login` on the host. [HUMAN-ONLY?] This is probably meant to be human-only (credentials).
- [NOT-MCP] `GET /api/download_dataset_jsonl` is listed with chat roles but always returns 403 on the default `chat` role (`eval_data=bulk`, chat withholds val/test items). It works only on the `open` role. [HUMAN-ONLY?] This is intentional data-protection behavior. In-app Assistant: deny.
- [UI-LOGIC] `run_config_properties` is optional in the schema but required in practice ("Run config is required", 500). An agent must build a valid `KilnAgentRunConfigProperties`: required `model_name`, `model_provider_name`, a valid `prompt_id` and `structured_output_mode`, plus `tools_config.tools` = selected tools + skills. The server then overwrites the model, provider and prompt.
- [UI-LOGIC] The dataset filter string is built on the client: `tag::<tag>` or `multi_filter::tag::<tag>&thinking_model&high_rating`. Choosing the train and validation split names (`train` else `all`; `val` if present) is also client-side.
- [UI-LOGIC] Tool and skill consistency checks happen only in the UI: datasets must come from `eligible_datasets` for the exact tool set, and tools are disabled for models without function calling (all Together models). The server checks neither at create time.
- [UI-LOGIC] Hyperparameter strings are parsed and typed on the client. An agent must send typed JSON. Server errors for wrong types come back as 500, not 422.
- [UI-LOGIC] Data-strategy defaults (first of `data_strategies_supported`), the warning that a thinking strategy should use a `thinking_model`-filtered split, the hiding of structured-only download formats for unstructured tasks, the zero-sample guard before creating a split, and the 50-sample recommendation are all UI-only. The server accepts empty splits.
- [UI-LOGIC] Prompt options: the UI hides chain-of-thought generators and prompts, and disables few-shot and repair generators when data is missing. The server accepts them all. `custom_thinking_instructions` is sent only for custom + `two_message_cot`, with a UI default of "Think step by step, explaining your reasoning.".
- [UI-LOGIC] The UI split-type labels are wrong: `train_test` is labeled "80% Training, 10% Test, 10% Validation" but creates 80% train / 20% test with no val, a duplicate label of `train_test_val_80`. In download mode, the R1-exclusion for tool-call and Vertex formats never applies (`update_data_strategies_supported` returns without assigning). An agent must use the server's mapping.
- [UI-LOGIC] Status is not pushed or polled automatically. The UI refreshes only on page load or "Reload Status". An agent must poll `GET .../finetunes/{id}`, and for Fireworks it must call that GET after completion to get `fine_tune_model_id` set.
- [UI-LOGIC] Running a tune from the UI uses the selection key `kiln_fine_tune/<p>::<t>::<f>`. Through the API, an agent must use `model_provider_name=kiln_fine_tune`, `model_name=<p>::<t>::<f>`, `prompt_id=fine_tune_prompt::<p>::<t>::<f>`, or the `finetune_run_config::<p>::<t>::<f>` run config ID.
- [NO-SKILL] `references/knowledge/fine_tuning.md` is inaccurate in several places:
  - It lists OpenAI as a fine-tune provider; it is not in `finetune_registry`.
  - It says Vertex is not dispatched or deployed by Kiln. Kiln starts Vertex jobs with `sft.train` and reads the endpoint.
  - It recommends `data_strategy: final_and_intermediate` for reasoning tunes, which create rejects. Use `two_message_cot`.
  - It cites the hyperparameter `n_epochs`, which does not exist.
  - Its run-config recipe uses `model_name: {fine_tune_model_id}` instead of the nested Kiln ID.
  - It mentions a "90/10" split option that does not exist.
- [NO-SKILL] The skill does not document:
  - the `filter_id` grammar;
  - the split-type to percentage mapping;
  - that one of `system_message_generator`/`custom_system_message` is required;
  - the required `run_config_properties`;
  - the `finetune_dataset_info` tool-filter semantics (`tool_ids` vs `empty_tool_filter`);
  - the download `format_type` values;
  - the `finetune_run_config::` and `fine_tune_prompt::` IDs;
  - that the status GET can create a paid Fireworks deployment;
  - that `PATCH` clears an omitted `description`.
- [UI-LOGIC] `existing_datasets`/`eligible_datasets` exclude splits that no fine-tune uses. An agent that creates a split and then looks in `finetune_dataset_info` will not see it. Use `GET .../dataset_splits` or keep the returned ID.
- [HUMAN-ONLY?] Fine-tune creation is MCP-reachable on the default chat role, with in-app Assistant approval ("Creating a fine-tune incurs cost..."). The skill tells agents to prefer handing the user a UI deep link. Flagged as a paid, irreversible action with no dry-run mode.

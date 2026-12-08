# Specs, evals, judges, eval runs, Eval Builder and eval inputs

## Overview

A **Spec** is a written requirement for a task (`libs/core/kiln_ai/datamodel/spec.py`, `Spec`). It has `name`, `definition`, typed `properties` (a `SpecProperties` union keyed by `spec_type`, 17 types, in `libs/core/kiln_ai/datamodel/spec_properties.py`), `priority` (p0–p3), `status` (active/future/deprecated/archived), `tags`, `eval_id`, `task_sample` and `synthetic_data_generation_session_config`. Each spec points at one **Eval** (`libs/core/kiln_ai/datamodel/eval.py`, `Eval`). The eval holds:
- `output_scores` (`EvalOutputScore`: five_star | pass_fail | pass_fail_critical);
- `splits`: train/val/test, each a `TaskRunSplit` or an `EvalInputSplit` that selects items by a filter ID such as `tag::test_<slug>`;
- `eval_configs_filter_id`: the golden set;
- `evaluation_data_type`: final_answer | full_trace | reference_answer;
- `current_config_id`: the default judge.

Each eval has **EvalConfigs**, the judges (`EvalConfig`, with `config_type` v2/g_eval/llm_as_judge). V2 properties are one of llm_judge, exact_match, pattern_match, set_check, tool_call_check, contains, step_count_check or code_eval. Each EvalConfig has **EvalRuns**: one scored item per run config (`EvalRun`). **EvalInputs** (`EvalInput`, same file) are dataset rows that are not task runs. They are single-turn or multi-turn synthetic rows with an optional `reference` dict, and the Eval Builder saves its splits as EvalInputs.

On disk everything sits under the task folder:
- `specs/<spec>/spec.kiln`
- `evals/<eval>/eval.kiln`, with `configs/<config>/eval_config.kiln` and `runs/<run>/eval_run.kiln` nested below it
- `eval_inputs/<id>/eval_input.kiln`

A code judge stores its source in a sibling `scorer.py` (`SCORER_CODE_FILENAME`). The creation helpers are in `libs/server/kiln_server/utils/spec_utils.py`. Access restrictions for the chat MCP role (ROWS/NUMBERS/ITEM/ITEMS/EXCLUDE/BULK) are in `libs/server/kiln_server/access/eval_access.py` and `roles.py`.

## UI surface

All routes are under `app/web_ui/src/routes/(app)/specs/`. `{spec_id}` is the literal `legacy` for an eval with no spec.

| Page route | Purpose |
|---|---|
| `/specs/[project_id]/[task_id]` | The specs list: spec rows and legacy eval rows. Supports sorting and tag filters (URL params), show/hide archived, inline priority and status, select mode (bulk add/remove tags, bulk archive/unarchive), a "Create Eval" / "Continue Eval Draft" button, and a link to Compare. |
| `/specs/[project_id]/[task_id]/select_template` | The Create Eval picker. It has a Kiln Pro area (a description plus a run config, then "Write My Eval" opens `builder`; "Connect Kiln Pro" opens `pro_auth`), LLM templates (open `spec_builder?type=X&judge=implied`), and programmatic judges (open `spec_builder?judge=X`). |
| `/specs/[project_id]/[task_id]/spec_builder` | A form for a template spec (LLM path, which creates the spec and eval but no judge) or for a programmatic judge (creates an eval with no spec, plus its judge). Includes a "Test Judge" pane. |
| `/specs/[project_id]/[task_id]/builder` | Eval Builder v2 (Kiln Pro). Steps: describe → clarify (questions) → refine → generate (plan, drive and judge) → review (claims, calibration rounds) → save. The draft is kept in IndexedDB. |
| `/specs/[project_id]/[task_id]/[spec_id]` | Spec detail. Archive/Unarchive, an Edit dialog (rename, delete), inline priority/status, a tag picker, read-only properties, progress, the score summary and the run-config comparison table (Run Eval, View Data, Add Run Config). |
| `/specs/[project_id]/[task_id]/[spec_id]/[eval_id]` | Eval detail and readiness checklist: add eval data, rate the golden set, compare judges, compare run configs. Legacy evals also get an Edit dialog (name, description, delete). |
| `/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/eval_configs` | Compare Judges. Shows each judge's correlation with human ratings on the golden set, a metric selector, Run calibration, Set as Default / clear default, Add Judge and an instructions dialog. |
| `/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/create_eval_config` | A judge-type picker. |
| `/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/create_eval_config/[eval_config_type]` | EvalConfigBuilder (`lib/components/eval_types/eval_config_builder.svelte`): build, test and save one judge type. Query params: `next_page`, `save_as_default`. |
| `/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/compare_run_configs` | Run configs compared under one selected judge: score summary, Run Eval, an inline "Set as default" (RAG evals only), and an add-run-config dialog. |
| `/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/[eval_config_id]/[run_config_id]/run_result` | Per-item results on the test split, with a "peek" leakage warning, trace and reasoning dialogs (`#trace-{id}` / `#reasoning-{id}`), and the judge trace. |
| `/specs/[project_id]/[task_id]/compare` | Cross-eval comparison of 2..MAX run configs (columns, models and hidden_evals are in the URL). Shows a % difference, cost rows, score display-name rename, Run Eval per cell and add-run-config. |
| `/specs/pro_auth` | Connect Kiln Pro (CopilotAuthPage). On success it redirects to `select_template`. |
| Entry points elsewhere | `/settings/trust_code/{project_id}` (grant code trust), `/dataset/{p}/{t}/add_data?reason=eval&eval_id=` (add eval data), the dataset filtered by `golden_<slug>` (rate the golden set), and `/generate/...` (synthetic data that saves into eval splits via `eval_input_save.ts`). |

## Actions

### List specs and evals for a task
- **UI:** `/specs/{p}/{t}` on load. It also shows a "N evals failed to load" notice from `load_error_count`.
- **API:**
  - `GET /api/projects/{project_id}/tasks/{task_id}/specs` (kiln_server.spec_api). MCP: chat ✓. Assistant: allow.
  - `GET /api/projects/{project_id}/tasks/{task_id}/evals` (app.desktop.studio_server.eval_api). MCP: chat ✓. Assistant: allow.
  - `GET /api/projects/{project_id}/tasks/{task_id}/eval_default_judge_types` (eval_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** Path IDs only.
- **Effects:**
  - Read-only.
  - `/evals` returns `{evals, load_error_count}`. It loads partially and skips unreadable eval files, logging each one. Each eval's `priority` and `status` are resolved from its spec when the eval's own value is None (`resolve_eval_display_fields`).
  - `eval_default_judge_types` maps `eval_id` → the default judge's type: the v2 `properties.type`, or the legacy `config_type`. Evals with no default judge are omitted.
- **Preconditions:** None.
- **Agent notes:**
  - The UI merges the two lists into one table. A spec row is linked to its eval by `spec.eval_id`. A "legacy" row is an eval that no spec references.
  - Sorting, tag filtering (`?tags=`), and show/hide archived (status `archived`) are client-side only.
  - Read priority and status from the eval: the UI shows the eval's values, which are synced from the spec.
- **Skill coverage:** `references/knowledge/specs_and_evals.md` (endpoint table) plus `api_docs/get_..._specs.md` and `get_..._evals.md`. There is no skill mention of `eval_default_judge_types` or `load_error_count`.

### View one spec
- **UI:** `/specs/{p}/{t}/{spec_id}` on load.
- **API:**
  - `GET /api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}` (spec_api). MCP: chat ✓. Assistant: allow.
  - `GET .../evals/{eval_id}` (eval_api). MCP: chat ✓. Assistant: allow.
  - `GET .../evals/{eval_id}/progress` (eval_api). MCP: chat ✓. Assistant: allow.
  - `GET .../evals/{eval_id}/eval_config/{eval_config_id}/score_summary?split=test` (see "View an eval's score summary").
- **Inputs:** Path IDs.
- **Effects:** Read-only. Returns the `Spec` and the linked `Eval`.
- **Preconditions:** The spec exists. 404 otherwise.
- **Agent notes:** Properties render read-only, by `spec_type`. Labels come from `spec_field_configs` in the web UI.
- **Skill coverage:** `specs_and_evals.md` plus `api_docs/get_..._specs_spec_id.md`.

### Check whether a spec name is available
- **UI:** Called implicitly. The template form and the Eval Builder call it through `resolve_available_name` (`spec_utils.ts`). Before the builder saves, it calls it again, and `was_taken` blocks the save.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/available_spec_name?name=` (spec_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `name`.
- **Effects:** Read-only. Returns an available name and whether the requested one was taken. Collision is checked on the derived test tag `test_<slug>`, where the slug is the lowercased name with spaces turned into `_`. Suffixes " 2".." 99" are tried in turn.
- **Preconditions:** None.
- **Agent notes:**
  - Two names that differ only in case or spaces vs underscores collide.
  - The UI also normalizes the name client-side: FilenameStringShort, max 32 characters.
- **Skill coverage:** Only `api_docs/get_..._available_spec_name.md` (API doc). No knowledge file mentions it.

### Create a spec from an LLM template (spec plus eval, no judge)
- **UI:** `select_template`, then pick a template (desired_behaviour, issue, reference_answer_accuracy, factual_correctness, toxicity, bias, maliciousness, jailbreak). This opens `spec_builder?type=X&judge=implied`. Fill in the fields, then click Create.
- **API:**
  - `GET .../available_spec_name` (spec_api). Assistant: allow.
  - `POST /api/projects/{project_id}/tasks/{task_id}/specs` (spec_api). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `name` (FilenameStringShort, ≤32)
  - `definition` (min 1)
  - `properties` (a SpecProperties object with `spec_type` and that type's required string fields)
  - `priority` (default 1)
  - `status` (default active)
  - `tags`
  - `evaluate_full_trace` (default false)
  - `task_sample` (optional)
- **Effects:** Creates the Eval, then the Spec, then sets `spec.eval_id`. If saving the spec fails, the eval is deleted. The eval gets:
  - `template` = `spec_eval_template(spec_type)` (tool use → None);
  - `evaluation_data_type` = reference_answer for reference_answer_accuracy, otherwise full_trace if `evaluate_full_trace`, else final_answer;
  - one `pass_fail` output score named after the spec;
  - TaskRun splits `tag::test_<slug>`, `tag::train_<slug>`, `tag::val_<slug>`;
  - golden `tag::golden_<slug>`.

  Priority and status are written to both the spec and the eval. **No judge (EvalConfig) is created.**
- **Preconditions:** The name is free on its test tag (409 otherwise).
- **Agent notes:** The UI builds two values client-side:
  - **definition:** `buildSpecDefinition` joins `"## <Label>\n<value>"` blocks with blank lines.
  - **properties:** empty values are dropped and `spec_type` is added.

  The UI sends `evaluate_full_trace=true` for appropriate_tool_use, and `task_sample: null`. The API also accepts tone, formatting, localization, hallucinations, completeness, nsfw, taboo and prompt_leakage, which the picker does not offer. The template picker hides appropriate_tool_use and offers `tool_call_check` instead. Next steps: add a judge ("Create a judge"), and add data.
- **Skill coverage:** `create_eval.md` step 3 (a fallback "when the user asks you to build the LLM judge in the chat") plus `api_docs/post_..._specs.md`. The skill does not explain how the definition is formatted.

### Create a programmatic-check eval (eval plus judge, no spec)
- **UI:** `select_template`, then a programmatic judge (code_eval, tool_call_check, exact_match, pattern_match, contains, set_check, step_count_check). This opens `spec_builder?judge=X`, where you configure the judge and click Create.
- **API:**
  - `GET /api/projects/{project_id}/add_code_trust` (eval_api). Code only. MCP: chat ✓. Assistant: deny.
  - `POST /api/projects/{project_id}/add_code_trust` (eval_api). Code only, after the dialog. MCP: ✗ (not exposed). Assistant: deny.
  - `POST /api/projects/{project_id}/tasks/{task_id}/create_evaluator` (eval_api). MCP: chat ✓. Assistant: allow.
  - `POST .../evals/{eval_id}/create_eval_config` (eval_api). MCP: chat ✓. Assistant: allow.
  - `POST .../evals/{eval_id}/set_current_eval_config/{eval_config_id}` (eval_api). MCP: chat ✓. Assistant: allow.
  - On failure: `DELETE .../evals/{eval_id}` (rollback). MCP: chat ✓. Assistant: deny.
- **Inputs:**
  - create_evaluator:
    - `name`
    - `description`
    - `template`: null in judge-only mode
    - `output_scores`: min 1; the default is one pass_fail named after the eval
    - `evaluation_data_type`: required. The UI uses full_trace for tool_call_check, step_count_check and tool use.
    - `priority`
    - `status` active
    - optional `eval_set_filter_id`, `eval_configs_filter_id`, `template_properties`
  - create_eval_config: `{type:"v2", properties:{type:X,...}, model_name:null, provider:null, provenance:{origin:"human"}}`.
- **Effects:**
  - Creates an Eval with no spec.
  - Without `eval_set_filter_id`, the eval gets tag splits test/train/val and golden `tag::golden_<slug>`. With `eval_set_filter_id`, it gets only a test TaskRunSplit.
  - Then creates the judge and makes it the default.
  - The UI then opens `/specs/{p}/{t}/legacy/{eval_id}`.
- **Preconditions:**
  - A code judge needs project code trust (403 otherwise).
  - `create_eval_config` calls `require_dataset_run_test_split_or_400`.
- **Agent notes:**
  - These are three calls in sequence. The UI rolls back by deleting the eval if a later step fails. An agent must do the same, but DELETE is Assistant-deny.
  - The judge form validates fields client-side.
- **Skill coverage:** `create_eval.md` step 2, `judge_types.md` ("Creating judges", menu, code-eval contract), and `api_docs/post_..._create_evaluator.md`.

### Create a judge for an existing eval (any v2 type)
- **UI:** Eval detail, eval_configs or compare_run_configs: "Add Judge" opens `create_eval_config`, then pick a type to open `create_eval_config/{type}`. Fill in EvalConfigBuilder and click Save.
- **API:**
  - `POST .../evals/{eval_id}/create_eval_config` (eval_api). MCP: chat ✓. Assistant: allow.
  - With `?save_as_default=true`, also `POST .../set_current_eval_config/{id}`.
- **Inputs:**
  - `name` (optional; a memorable name is generated)
  - `type`: v2 | g_eval | llm_as_judge
  - `properties`: a dict validated as the v2 union
  - `model_name` / `provider`: required for g_eval and llm_as_judge (400 otherwise); null for v2
  - `provenance`: validated
  - Type-specific properties:
    - code_eval: `code`, `timeout_seconds` 1–300 (default 180), `tool_allowlist`, `reference_keys`
    - the four extraction checks: `value_expression`, plus a literal or a `reference_key`
    - tool_call_check: match_mode and matchers
    - step_count_check: min_count / max_count
- **Effects:** Saves the EvalConfig, and `scorer.py` for code. The new judge is **not** made default unless requested.
- **Preconditions:**
  - The eval has a test split usable for dataset runs (400 otherwise).
  - Code judges need trust (403).
- **Agent notes:**
  - For code, the UI takes `reference_keys` from the advanced reference-data editor.
  - Before saving, the UI requires a successful test when the config uses reference data. Otherwise it shows a confirm dialog.
  - `next_page` controls the redirect.
- **Skill coverage:** `judge_types.md` ("Creating judges", full menu and contract) plus `api_docs/post_..._create_eval_config.md`.

### Create an LLM judge
- **UI:** `create_eval_config/llm_judge`. Pick the model and the algorithm (auto: g_eval if the model supports logprobs, else llm_as_judge), then edit the prompt, system prompt and instructions, and click Save.
- **API:**
  - `GET .../evals/{eval_id}/default_llm_judge_prompt` (eval_api). MCP: chat ✓. Assistant: allow.
  - `POST .../evals/{eval_id}/create_llm_judge_config` (eval_api). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `model_name`, `provider`
  - `g_eval` (bool)
  - `judge_prompt`
  - `system_prompt` (default "You are an evaluator.")
  - `judge_instructions`
  - `run_config` (LlmJudgeRunConfig: `thinking_level`, `temperature` 0–2, `top_p` 0–1)
  - `name`
  - `provenance`
- **Effects:** Creates a v2 `llm_judge` EvalConfig via `materialize_llm_judge_properties`. The default prompt endpoint returns `{judge_prompt, system_prompt, reference_keys}`.
- **Preconditions:** The prompt must reference the output (validated). The eval needs a test split.
- **Agent notes:**
  - The UI never sends `run_config`, so thinking, temperature and top_p can be set only via the API.
  - Skills say keep `g_eval: false`, but the UI auto-selects g_eval for models that support logprobs.
- **Skill coverage:** `judge_types.md` ("The v2 LLM judge", "Creating judges") plus `api_docs/post_..._create_llm_judge_config.md` and `get_..._default_llm_judge_prompt.md`.

### Test a judge on an existing eval (no save)
- **UI:** The EvalConfigBuilder test pane. llm_judge uses `testV2EvalLlmJudge` (`lib/api/v2_eval_api.ts`); other types send `properties`.
- **API:**
  - `GET /api/projects/{project_id}/tasks/{task_id}/runs?limit=` (kiln_server.run_api, to pick a sample). MCP: chat ✓ (EXCLUDE: must pass `exclude_eval_sets=val&exclude_eval_sets=test`). Assistant: allow.
  - `POST .../evals/{eval_id}/test_v2_eval` (eval_api). MCP: chat ✓. Assistant: deny.
- **Inputs:**
  - `properties`, or `llm_judge_builder_input`
  - `eval_input` (EvalTaskInput: `final_message`, `trace`, `reference_data`, `task_input`, `openenv_episode`)
- **Effects:**
  - Runs the judge once. Nothing is saved.
  - Returns `scores`, `skipped_reason`, `score_range_errors`, `intermediate_outputs`, `tool_call_log` and `judge_trace`.
  - A code judge in an untrusted project returns `skipped_reason: code_eval_not_trusted`.
- **Preconditions:** A model key for LLM judges. Trust for code.
- **Agent notes:** The UI builds EvalTaskInput from a chosen task run (output, input, trace) plus optional reference JSON. It also validates the result shape and score ranges client-side.
- **Skill coverage:** `judge_types.md` ("Trust and testing") plus `api_docs/post_..._test_v2_eval.md`.

### Test a draft judge before the eval exists
- **UI:** `spec_builder` "Test Judge" pane (`create_spec_judge_form.svelte`).
- **API:**
  - `GET .../runs?limit=` (run_api). Assistant: allow.
  - `POST /api/projects/{project_id}/tasks/{task_id}/test_v2_eval_draft` (eval_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** `properties`, `output_scores`, `eval_input` (EvalTaskInput).
- **Effects:** Builds a transient Eval in memory and scores once. Nothing is saved.
- **Preconditions:** As for test_v2_eval.
- **Agent notes:** As for test_v2_eval. Pass the same `output_scores` that the later create_evaluator will use, so the score keys match.
- **Skill coverage:** `judge_types.md` plus `api_docs/post_..._test_v2_eval_draft.md`.

### Check and grant code trust for a project
- **UI:** The spec_builder and EvalConfigBuilder trust dialogs, and `/settings/trust_code/{project_id}`.
- **API:**
  - `GET /api/projects/{project_id}/add_code_trust` (eval_api). MCP: chat ✓. Assistant: deny.
  - `POST /api/projects/{project_id}/add_code_trust` (eval_api). MCP: ✗ (not exposed). Assistant: deny.
- **Inputs:** `project_id`.
- **Effects:** GET reads the trust state. POST trusts the project's code for this app session only.
- **Preconditions:** None.
- **Agent notes:** Trust lasts for the session and is per project. Only the user can grant it, from the UI.
- **Skill coverage:** `judge_types.md` ("Trust and testing"), `code_tools.md` plus `api_docs/get_..._add_code_trust.md`.

### Create a legacy g_eval / llm_as_judge config
- **UI:** None. The UI creates only v2 configs.
- **API:** `POST .../evals/{eval_id}/create_eval_config` with `type: g_eval|llm_as_judge`, `model_name`, `provider` (eval_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** Legacy `properties` (`eval_steps`, `task_description`), plus `model_name` and `provider` (required, else 400).
- **Effects:** Saves a legacy EvalConfig.
- **Preconditions:** A test split.
- **Agent notes:** `specs_and_evals.md` says never use g_eval. A V1 judge cannot score some items, which fails `require_dataset_run_items_or_400` at run time.
- **Skill coverage:** Not covered as a creation path. The "never g_eval" rule is in `specs_and_evals.md`.

### List and view an eval's judges
- **UI:** `eval_configs`, `compare_run_configs` (judge select), eval detail.
- **API:**
  - `GET .../evals/{eval_id}/eval_configs` (eval_api). MCP: chat ✓. Assistant: allow.
  - `GET .../evals/{eval_id}/eval_config/{eval_config_id}` (eval_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** Path IDs.
- **Effects:** Read-only.
- **Preconditions:** None.
- **Agent notes:** The default judge is `eval.current_config_id`. The UI's "comparable configs" filter (`judge_comparison_gate.ts`) is client-side.
- **Skill coverage:** `specs_and_evals.md`, `eval_scores.md` ("Viewing and Editing Judge Prompts"), and api_docs.

### Set or clear an eval's default judge
- **UI:** `eval_configs`: "Set as Default" or clear. `compare_run_configs`: inline "Set as default" (RAG evals only). EvalConfigBuilder with `save_as_default=true`. `spec_builder` after a judge-only create.
- **API:** `POST .../evals/{eval_id}/set_current_eval_config/{eval_config_id}` (eval_api, via `lib/stores/evals_store.ts`). MCP: chat ✓. Assistant: allow.
- **Inputs:** `eval_config_id`, or the literal `None` to clear.
- **Effects:** Writes `eval.current_config_id`.
- **Preconditions:** The config exists.
- **Agent notes:** Scores of different judges are not comparable. The default decides what score summaries and the compare page show.
- **Skill coverage:** `judge_types.md`, `specs_and_evals.md`, and `api_docs/post_..._set_current_eval_config_....md`.

### Run calibration (score the golden set with every judge)
- **UI:** `eval_configs`: the Run button (`lib/components/run_eval.svelte`, eval_type `eval_config`).
- **API:** `GET .../evals/{eval_id}/run_calibration` (eval_api, SSE). MCP: chat ✓. Assistant: approval("Run eval calibration? This runs LLM calls across all eval configs and uses AI credits.").
- **Inputs:** Path IDs.
- **Effects:**
  - For every comparable eval config, runs `eval_config_eval` EvalRuns over the golden set (`eval_configs_filter_id`).
  - Streams `data: {progress,total,errors,skipped_run_configs,skipped_item_ids}` frames, then `data: complete`.
  - Saves EvalRuns.
- **Preconditions:** A golden set filter exists (else 422) and is non-empty (else 400). Configs must be comparable (`comparable_eval_configs_or_422`).
- **Agent notes:**
  - This is an SSE GET. The client must read the stream to the end. There is no job form for calibration.
  - The golden items must be human-rated, which is done on the dataset pages (another area).
- **Skill coverage:** Only api_docs (`get_..._run_calibration.md`). `benchmark_eval_inputs.md` says to use jobs instead, but no job type covers calibration.

### Compare judges against human ratings
- **UI:** `eval_configs` table. The metric selector (kendalltau, spearman, norm_mse, mse, norm_mae, mae, pearson) is client-side. A warning appears when the golden set has fewer than 25 items.
- **API:** `GET .../evals/{eval_id}/eval_configs_score_summary` (eval_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** Path IDs.
- **Effects:** Read-only. Returns:
  - `results` {config_id: {score_key: CorrelationResult}}, computed from calibration runs only;
  - `eval_config_percent_complete`;
  - `dataset_size`;
  - the not/partially/fully rated counts.
- **Preconditions:** Calibration runs and human ratings exist.
- **Agent notes:** No eval-data restriction applies, because it reads the golden set, not train/val/test.
- **Skill coverage:** `eval_scores.md` ("eval_configs_score_summary"), `judge_types.md` ("Reading results").

### View eval detail and readiness
- **UI:** `/specs/{p}/{t}/{spec_id}/{eval_id}`. The checklist has 5 steps (3 for RAG).
- **API:**
  - `GET .../evals/{eval_id}` (eval_api). Assistant: allow.
  - `GET .../evals/{eval_id}/progress` (eval_api). MCP: chat ✓. Assistant: allow.
  - `GET .../evals/{eval_id}/eval_configs`. Assistant: allow.
- **Inputs:** Path IDs.
- **Effects:** Read-only. `progress` returns:
  - `dataset_size` (the test split);
  - `train_dataset_size`, `val_dataset_size`;
  - `golden_dataset_size` and the golden not/partially/fully rated counts;
  - `current_eval_method`.
- **Preconditions:** None.
- **Agent notes:** The step thresholds `MIN_DATASET_SIZE=25` and `MIN_GOLDEN_DATASET_SIZE=12` are client-side constants.
- **Skill coverage:** `specs_and_evals.md` (progress) and `benchmark_eval_inputs.md`.

### Add data to an eval's splits
- **UI:** Eval detail: "Add Eval Data" opens `/dataset/{p}/{t}/add_data?reason=eval&eval_id=` (`lib/utils/eval_add_data.ts`). It is hidden when the test split is eval_input-sourced. The generate flows save cases into eval_input splits via `eval_input_save.ts`.
- **API:** Outside this area: synthetic data gen, CSV import, or `POST .../runs/edit_tags` (kiln_server.run_api; MCP: chat ✓; Assistant: allow) with tags `test_<slug>`/`train_<slug>`/`val_<slug>`. For eval_input splits: `POST .../eval_inputs` (see below).
- **Inputs:** Tags taken from the eval's split filter IDs (`tag::<tag>`).
- **Effects:** The items join the split, because splits are live filters.
- **Preconditions:** The eval exists.
- **Agent notes:**
  - Split membership is entirely tag-driven for TaskRun splits. The add_data page reads the tags and shares from the eval.
  - Skills forbid agents from creating eval data themselves.
- **Skill coverage:** `create_eval.md` ("Adding the eval's data"), `train_val_test.md`.

### Rate the golden set
- **UI:** Eval detail: "Rate Golden Dataset" opens the dataset filtered by `golden_<slug>`.
- **API:** Rating writes are done on the dataset/run pages (another area). The counts come back via `GET .../evals/{eval_id}/progress`.
- **Inputs:** Not applicable here.
- **Effects:** Human ratings on golden runs feed `eval_configs_score_summary`.
- **Preconditions:** Golden-tagged runs exist.
- **Agent notes:** The golden set is TaskRun-only (`eval_configs_filter_id`).
- **Skill coverage:** `specs_and_evals.md` (tag scheme).

### Rename a spec
- **UI:** Spec detail: Edit dialog, name field (max_length 120 in the dialog).
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}` with `{name}` (spec_api). MCP: chat ✓. Assistant: approval("Allow agent to edit spec? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `name` (FilenameString).
- **Effects:** Renames the spec and syncs the name to the linked eval, with rollback. Decorated `@config_reference_write`.
- **Preconditions:** The spec exists.
- **Agent notes:** The tags and split filters are **not** renamed. The eval keeps `test_<old_slug>` etc.
- **Skill coverage:** `specs_and_evals.md` (PATCH spec), `api_docs/patch_..._specs_spec_id.md`.

### Set tags on a spec (single and bulk)
- **UI:**
  - Spec detail TagPicker.
  - Specs list select mode: "Add tags" / "Remove tags". This sends one PATCH per selected spec, with the new tag set computed client-side.
- **API:** `PATCH .../specs/{spec_id}` with `{tags}` (spec_api). MCP: chat ✓. Assistant: approval("Allow agent to edit spec? ...").
- **Inputs:** `tags`: the full replacement list. No empty values and no spaces.
- **Effects:** Replaces `spec.tags`.
- **Preconditions:** None.
- **Agent notes:**
  - There is no bulk endpoint. Read, merge and write per spec.
  - Spec tags are labels only. They are unrelated to the split tags on runs.
- **Skill coverage:** Only the api_docs PATCH spec doc. There is no knowledge text on spec tags.

### Set priority on a spec or eval
- **UI:** Inline priority select on the specs list (spec and legacy rows) and on spec detail (`updateEvalPriority` in `spec_utils.ts`).
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}` with `{priority}` (eval_api). MCP: chat ✓. Assistant: approval("Allow agent to edit eval? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `priority` 0–3.
- **Effects:** Writes `eval.priority`.
- **Preconditions:** None.
- **Agent notes:**
  - The UI patches the **eval**, not the spec. `PATCH /specs/{id}` with `priority` also works and syncs to the eval.
  - Display falls back to the spec value when the eval's is None.
- **Skill coverage:** `specs_and_evals.md` (priority levels, PATCH).

### Set status / archive or unarchive a spec or eval
- **UI:**
  - Inline status select (list, detail).
  - Spec detail Archive/Unarchive button.
  - List select mode: bulk Archive/Unarchive. Bulk works on spec rows only and sends one PATCH per spec.
- **API:** `PATCH .../evals/{eval_id}` with `{status}` (eval_api). MCP: chat ✓. Assistant: approval("Allow agent to edit eval? ...").
- **Inputs:** `status`: active | future | deprecated | archived.
- **Effects:** Writes `eval.status`. Archived items are hidden by default in the list, and `eval_detectability` skips them by default.
- **Preconditions:** None.
- **Agent notes:** `PATCH /specs/{id}` with `{status}` also works and syncs to the eval.
- **Skill coverage:** `specs_and_evals.md`.

### Edit a spec's definition or properties
- **UI:** None. Properties display is read-only and no page edits `definition`.
- **API:** `PATCH .../specs/{spec_id}` with `{definition, properties}` (spec_api). MCP: chat ✓. Assistant: approval("Allow agent to edit spec? ...").
- **Inputs:** `definition`, and `properties` (a full SpecProperties object).
- **Effects:** Overwrites the fields. Existing judges and judge prompts are **not** regenerated.
- **Preconditions:** None.
- **Agent notes:** Changing the spec text does not change what the eval scores. The judge prompt is separate.
- **Skill coverage:** Only the api_docs PATCH spec doc.

### Delete a spec
- **UI:** Spec detail: Edit dialog, Delete.
- **API:** `DELETE /api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}` (spec_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** Path IDs.
- **Effects:** Deletes the linked eval (with its judges and EvalRuns), then the spec. Irreversible. Tagged runs and EvalInputs remain.
- **Preconditions:** None.
- **Agent notes:** It is destructive and cannot be undone.
- **Skill coverage:** Only `api_docs/delete_..._specs_spec_id.md`.

### Edit a legacy eval's name and description
- **UI:** Eval detail for `legacy` evals: Edit dialog (name, description).
- **API:** `PATCH .../evals/{eval_id}` with `{name, description}` (eval_api). MCP: chat ✓. Assistant: approval("Allow agent to edit eval? ...").
- **Inputs:** `name`, `description`.
- **Effects:** Writes the fields. Decorated `@config_reference_write`.
- **Preconditions:** None.
- **Agent notes:** For a spec-backed eval, rename through the spec. A spec PATCH syncs the name, but an eval PATCH does not update the spec.
- **Skill coverage:** `specs_and_evals.md` (PATCH eval).

### Delete an eval
- **UI:** Legacy eval detail: Edit dialog, Delete. Also the `spec_builder` rollback.
- **API:** `DELETE .../evals/{eval_id}` (eval_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** Path IDs.
- **Effects:** Deletes the eval, its judges and their scores. Irreversible.
- **Preconditions:** None.
- **Agent notes:** The handler does not clear a spec's `eval_id`, so deleting a spec's eval directly leaves the spec pointing at a missing eval. Delete specs via DELETE spec instead.
- **Skill coverage:** Only `api_docs/delete_..._evals_eval_id.md`.

### Add a train split to an eval
- **UI:** None.
- **API:** `PATCH .../evals/{eval_id}` with `{train_set_filter_id}` (eval_api). MCP: chat ✓. Assistant: approval("Allow agent to edit eval? ...").
- **Inputs:** `train_set_filter_id`: a dataset filter ID, e.g. `tag::<tag>`.
- **Effects:** Adds `splits.train` as a TaskRunSplit.
- **Preconditions:** The eval has no train split (400 otherwise).
- **Agent notes:** It can be used once. No endpoint adds a val split, or changes the test split or the golden filter.
- **Skill coverage:** `train_val_test.md` ("An eval with only a test split").

### Rename an output score's display name
- **UI:** The compare page: the score name opens ScoreDisplayNameDialog (`lib/components/score_display_name_dialog.svelte`). The client limits it to 32 characters.
- **API:** `PATCH .../evals/{eval_id}` with `{output_score_display_names: {<json_key>: "<name>"|null}}` (eval_api). MCP: chat ✓. Assistant: approval("Allow agent to edit eval? ...").
- **Inputs:** A map from the score `json_key` to a new display name (max 32, unique), or `null` to reset.
- **Effects:** Cosmetic only. Score keys (`name`) are unchanged.
- **Preconditions:** The key exists.
- **Agent notes:** The output score `name`, `type`, `instruction` and the list itself cannot be changed after creation.
- **Skill coverage:** Only the api_docs PATCH eval doc.

### Run an eval on run configs (streaming, as the UI does)
- **UI:** "Run Eval" on the spec detail comparison table (all, or one row), on `compare_run_configs`, and per cell on `compare` (`lib/components/run_eval.svelte`). It has a re-run button and shows the skipped run configs and items.
- **API:** `GET .../evals/{eval_id}/eval_config/{eval_config_id}/run_comparison?run_config_ids=...&all_run_configs=true|false` (eval_api, SSE). MCP: chat ✓ but NUMBERS (test → 403 on chat). Assistant: approval("Run eval comparison?").
- **Inputs:** Repeated `run_config_ids`, or `all_run_configs=true`.
- **Effects:**
  - Drives (single-turn or multi-turn) and judges every test-split item for each run config.
  - Saves task runs and EvalRuns. Already-scored items are skipped.
  - Streams progress frames, then `data: complete`. Decorated `@no_write_lock`.
- **Preconditions:**
  - The eval has a test split.
  - Judge/item compatibility holds.
  - Multi-turn drive is ready.
  - OpenEnv fit: a hand-picked run config that does not fit → 400. With run-all, misfit configs are skipped.
- **Agent notes:**
  - It always uses the **test** split.
  - The chat MCP role cannot call it. Use the eval job instead (on train/val), which skill files recommend.
- **Skill coverage:** `specs_and_evals.md` mentions the Compare page Run Eval button. `benchmark_eval_inputs.md` says to use the job.

### Run an eval as a background job
- **UI:** None in this area. The UI uses `run_comparison` SSE; the jobs list UI belongs to another area.
- **API:** `POST /api/jobs/evals/run` (app.desktop.studio_server.jobs.api). MCP: chat ✓. Assistant: approval("Run an eval in the background? This runs LLM calls across the eval's dataset split and uses AI credits.").
- **Inputs:** `EvalJobParams`:
  - `project_id`, `task_id`, `eval_id`, `eval_config_id`, `run_config_id`
  - `split` (required: train/val/test)
  - `item_ids` (optional subset)
  - `concurrency`
  - `judge` (default true)
- **Effects:**
  - Creates job type `eval`. Already-scored items are skipped.
  - It is deduplicated: an identical pending, running or paused job is returned instead, possibly with status `paused`.
  - `judge=false` drives only: it re-drives every item, judges nothing, is never deduplicated and cannot be paused. Its result is in `result.driven_runs`.
  - Returns `{job_id, status}`.
- **Preconditions:**
  - 404: the eval, config or run config is missing.
  - 422: no such split, or an `item_ids` entry is outside the split.
  - 400: a V1 judge on unscorable items, multi-turn not drivable, or OpenEnv misfit.
  - 503: a torn read. Retry.
- **Agent notes:**
  - Chat may *start* a job on test but cannot read test numbers.
  - For withheld-data roles, error messages are made generic.
- **Skill coverage:** `specs_and_evals.md` ("Running an eval"), `benchmark_eval_inputs.md`, and `api_docs/post_api_jobs_evals_run.md`.

### Monitor and read an eval job
- **UI:** None in this area.
- **API:**
  - `GET /api/jobs/{id}` (jobs.api). MCP: chat ✓. Assistant: allow.
  - `GET /api/jobs/{id}/wait` (jobs.api). MCP: chat ✓. Assistant: allow.
  - `POST /api/jobs/wait` (jobs.api). MCP: chat ✓. Assistant: allow.
  - `GET /api/jobs/{id}/result` (jobs.api). MCP: chat ✓. Assistant: allow.
  - `GET /api/jobs/{id}/errors` (jobs.api). MCP: chat ✓. Assistant: allow.
  - `GET /api/jobs` (jobs.api). MCP: chat ✓. Assistant: allow.
  - `GET /api/jobs/events` (SSE; jobs.api). MCP: ✗ (not exposed). Assistant: allow.
- **Inputs:** `id`. POST wait takes `{ids, timeout}`. `errors` takes an optional `run_id`.
- **Effects:** Read-only. `EvalJobResult` is `{total, success, error, driven_runs}`. Per-item failures are in `/errors`.
- **Preconditions:** None.
- **Agent notes:**
  - A wait on a paused job times out (504).
  - For withheld-data roles (`_visible_job`), eval-job params, metadata, error and progress message are blanked, and ROWS/ITEMS checks apply to the job's split.
  - The generic `POST /api/jobs/{type}` refuses `eval` (400: "Create 'eval' jobs with POST /api/jobs/evals/run").
- **Skill coverage:** `specs_and_evals.md` (wait, errors) plus `api_docs/*jobs*`.

### Pause, resume, cancel or delete an eval job
- **UI:** None in this area.
- **API:**
  - `POST /api/jobs/{id}/pause` (jobs.api). MCP: chat ✓.
  - `POST /api/jobs/{id}/resume` (jobs.api). MCP: chat ✓.
  - `POST /api/jobs/{id}/cancel` (jobs.api). MCP: chat ✓.
  - `DELETE /api/jobs/{id}` (jobs.api). MCP: chat ✓.
  - All four: Assistant: approval("Allow agent to control background jobs (pause, resume, cancel, delete)?").
- **Inputs:** `id`.
- **Effects:** Lifecycle changes. EvalRuns that were already saved remain.
- **Preconditions:** A drive-only (`judge=false`) job cannot be paused.
- **Agent notes:** A deduplicated request can return a paused job. Resume it explicitly.
- **Skill coverage:** `api_docs/post_api_jobs_id_pause.md`, `post_api_jobs_id_resume.md`, `post_api_jobs_id_cancel.md`, `delete_api_jobs_id.md`.

### View an eval's score summary for one judge
- **UI:** Spec detail and `compare_run_configs` (for the selected judge, URL-synced as `selected_eval_config`).
- **API:** `GET .../evals/{eval_id}/eval_config/{eval_config_id}/score_summary?split=` (eval_api). MCP: chat ✓, NUMBERS (test → 403 on chat). Assistant: allow.
- **Inputs:** `split` (default `test`).
- **Effects:** Read-only. Per run config, the mean score per output score, `run_config_percent_complete` and `dataset_size`.
- **Preconditions:** None.
- **Agent notes:** The UI always uses test. The chat role must pass `split=train` or `split=val`.
- **Skill coverage:** `eval_scores.md` ("Approach 2").

### View per-item results for a judge × run config
- **UI:** "View Data" opens `run_result`, which hard-codes `split=test`. It has a peek warning dialog, trace and reasoning dialogs (URL hash), and the judge trace.
- **API:** `GET .../evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/results?split=` (eval_api). MCP: chat ✓, ROWS (val/test → 403 on chat). Assistant: allow.
- **Inputs:** `split` (required).
- **Effects:** Read-only. Returns `{results, eval, eval_config, run_config}`, filtered to visible items.
- **Preconditions:** None.
- **Agent notes:** The peek (leakage) warning is UI-only. The chat role can read only the train split.
- **Skill coverage:** `specs_and_evals.md` endpoint table, `benchmark_eval_inputs.md` (pairing on `eval_input_id`).

### View a judge's trace for one eval run
- **UI:** The `run_result` judge trace / reasoning dialog.
- **API:** `GET .../evals/{eval_id}/eval_config/{eval_config_id}/eval_run/{eval_run_id}/judge_trace` (eval_api). MCP: chat ✓, ITEM (403 if the item is in val/test of any eval). Assistant: allow.
- **Inputs:** Path IDs.
- **Effects:** Read-only. The judge's own model trace.
- **Preconditions:** The run has a judge trace.
- **Agent notes:** None.
- **Skill coverage:** Only api_docs (`get_..._judge_trace.md`).

### Compare run configs across all evals
- **UI:** `/specs/{p}/{t}/compare`. Columns, models and hidden_evals are kept in URL state. Shows a client-side % difference and cost rows. Offers Add Eval Data, Select Judge and Manage Eval Configs links, plus an Experiment Lineage link.
- **API:**
  - `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/eval_scores?split=` (eval_api). MCP: chat ✓, NUMBERS. Assistant: allow.
  - `GET .../run_configs/{run_config_id}/eval_scores?split=` (eval_api). MCP: chat ✓, NUMBERS. Assistant: allow.
  - `GET .../run_configs` (eval_api). Assistant: allow.
- **Inputs:** `split` (default test).
- **Effects:** Read-only. Scores per eval (default judge) per run config, plus `mean_usage` (cost).
- **Preconditions:** None.
- **Agent notes:** The percentage difference and the column choice are client-side. The chat role must use train/val.
- **Skill coverage:** `eval_scores.md` ("Approach 3"), `specs_and_evals.md` (Compare deep link).

### Add a run configuration from an eval page
- **UI:** The "Add Run Configuration" dialog on spec detail, `compare_run_configs`, `compare` and `select_template` (Pro area).
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/run_configs` (eval_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** A TaskRunConfig body. Run configs are covered in another area.
- **Effects:** Saves a run config that new eval runs can use.
- **Preconditions:** None.
- **Agent notes:**
  - The Eval Builder's drive run config must be a Kiln agent config (`resolve_drive_run_config`).
  - The Pro entry defaults to the task's default config, else the newest one.
- **Skill coverage:** `references/knowledge/model_create_configs.md` (another area).

### Read every eval's scores in one table
- **UI:** None found.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/eval_results_summary?split=` (eval_api). MCP: chat ✓, NUMBERS. Assistant: allow.
- **Inputs:** `split` (default test).
- **Effects:** Read-only. Every eval × run config on the split.
- **Preconditions:** None.
- **Agent notes:** The chat role needs `split=train|val`.
- **Skill coverage:** `eval_scores.md` ("Approach 1: eval_results_summary (Preferred)").

### Compare a candidate run config with a baseline (paired)
- **UI:** None.
- **API:** `GET .../evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison?baseline_run_config_id=&split=` (eval_api). MCP: chat ✓, NUMBERS. Assistant: allow.
- **Inputs:** The candidate in the path; `baseline_run_config_id`; `split`.
- **Effects:**
  - Read-only, and runs no jobs. Returns aggregates only (no item IDs).
  - Repeated scores are averaged per item before pairing.
  - A positive delta favours the candidate.
- **Preconditions:** Both sides have stored results on the split.
- **Agent notes:** Check coverage against the split size.
- **Skill coverage:** `eval_scores.md` ("Paired comparison").

### Report eval detectability for a run config
- **UI:** None.
- **API:** `GET .../run_configs/{run_config_id}/eval_detectability?eval_ids=` (eval_api). MCP: chat ✓, NUMBERS (requires train). Assistant: allow.
- **Inputs:** Optional repeated `eval_ids`. Without it, all unarchived evals are used.
- **Effects:** Read-only. Uses only stored train rows. Returns `room`, `fewest_wins`, `interval_wins`, and validation estimates at 95% confidence.
- **Preconditions:** Train results exist.
- **Agent notes:** None.
- **Skill coverage:** Only api_docs (`get_..._eval_detectability.md`). There is no knowledge-file guidance.

### Compute statistics on eval results
- **UI:** None.
- **API:** `POST /api/statistics` (kiln_server.statistics_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `operation`, one of:
  - `proportion_ci` (proportion, n)
  - `compare_proportions` (baseline/treatment proportions and n)
  - `mcnemar_paired` (outcomes_a/b)
  - `compare_paired` (values_a/b)
  - `significance_floor` (n, room, …)

  Also `confidence` (default 0.95).
- **Effects:** Pure computation. Nothing is saved.
- **Preconditions:** None.
- **Agent notes:** None.
- **Skill coverage:** `eval_scores.md` ("Significance and confidence"; send matched values to `/api/statistics`) plus `api_docs/post_api_statistics.md`.

### List eval inputs
- **UI:** None in the specs pages.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/eval_inputs?filter_id=` (eval_api). MCP: chat ✓, ITEMS. Assistant: allow.
- **Inputs:** Optional `filter_id` (e.g. `tag::test_<slug>`).
- **Effects:** Read-only. Items in val/test of any eval are withheld or 403 on chat.
- **Preconditions:** None.
- **Agent notes:** None.
- **Skill coverage:** `benchmark_eval_inputs.md` plus `api_docs/eval_inputs_api_list.md`.

### View one eval input
- **UI:** None.
- **API:** `GET .../eval_inputs/{eval_input_id}` (eval_api). MCP: chat ✓, ITEM. Assistant: allow.
- **Inputs:** `eval_input_id`.
- **Effects:** Read-only.
- **Preconditions:** None.
- **Agent notes:** Chat gets 403 for val/test items.
- **Skill coverage:** `benchmark_eval_inputs.md`.

### Create an eval input
- **UI:** Indirect. The `/generate` flows (`kiln_pro_inputs.svelte`, `synth/+page.svelte`) call `save_eval_input` when a dealt split is eval_input-sourced. The Eval Builder creates EvalInputs on save, server-side.
- **API:** `POST .../eval_inputs` (eval_api). MCP: chat ✓. Assistant: allow.
- **Inputs:**
  - `data`: either `single_turn {user_message:{text}}`, or `multi_turn_synthetic {first_message, synthetic_user_info{persona, goal, behavior_guidance}, drive_config{model_name, model_provider, turns 1–20}}`
  - `reference` (dict)
  - `tags`
  - `openenv_reset`
- **Effects:** Saves an EvalInput. The endpoint adds no tags itself; the client adds the session and split tags (`eval_input_tags`).
- **Preconditions:**
  - Tags are valid.
  - A multi-turn input needs `drive_config` and `first_message`.
  - An `openenv_reset` server must exist (else 422).
- **Agent notes:** Skills forbid agents from creating eval data. Membership in a split is by tag.
- **Skill coverage:** `benchmark_eval_inputs.md` (forbids it), plus api_docs.

### Update an eval input's tags or reference
- **UI:** None.
- **API:** `PATCH .../eval_inputs/{eval_input_id}` (eval_api). MCP: chat ✓, ITEM. Assistant: approval("Allow agent to edit eval inputs? Tags decide which slice an item falls into, and reference data is the ground truth an item is scored against, so both change what an eval reports. Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `tags` (send `[]` to clear; `null` → 422), and/or `reference` (`null` clears it; omitting it leaves it). `extra="forbid"`: sending `data` or `openenv_reset` → 422.
- **Effects:** Moves the item between splits (tags) or changes ground truth (reference).
- **Preconditions:** None.
- **Agent notes:** None.
- **Skill coverage:** `benchmark_eval_inputs.md` (rules: never edit an in-use item's data or reference).

### Delete an eval input
- **UI:** None.
- **API:** `DELETE .../eval_inputs/{eval_input_id}` (eval_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** `eval_input_id`.
- **Effects:** Deletes the EvalInput.
- **Preconditions:** Not referenced (409 otherwise).
- **Agent notes:** None.
- **Skill coverage:** Only api_docs.

### Check whether Kiln Pro is connected
- **UI:** `select_template` Pro area. The builder entry is gated by it.
- **API:** `GET /api/provider/verify_kiln_copilot_api_key` (app.desktop.studio_server.provider_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** None.
- **Effects:** Read-only. Returns `is_valid`.
- **Preconditions:** None.
- **Agent notes:** Every Copilot and eval-builder route calls `get_copilot_api_key()` and returns 401 without a key.
- **Skill coverage:** `create_eval.md` step 3, `specs_and_evals.md` ("What is Kiln Pro?").

### Connect Kiln Pro
- **UI:** `/specs/pro_auth` (CopilotAuthPage). On success it redirects to `select_template`. Also `/settings/providers/kiln_pro`.
- **API:** `POST /api/provider/create_kiln_copilot_api_key` (provider_api). MCP: ✗ (not exposed). Assistant: deny.
- **Inputs:** The sign-in flow is user-driven.
- **Effects:** Stores the Copilot key.
- **Preconditions:** A user account.
- **Agent notes:** Only the user can do it.
- **Skill coverage:** `create_eval.md` (sends the user to the link).

### Resume or discard an Eval Builder draft
- **UI:** The specs list button says "Continue Eval Draft" when an IndexedDB draft exists (key `builder_draft_key`); it opens `builder`. The builder also has a "create manually" link to `select_template`.
- **API:** None.
- **Inputs:** None.
- **Effects:** Browser-local state only.
- **Preconditions:** None.
- **Agent notes:** The draft is not visible to an agent: no API or disk state.
- **Skill coverage:** None.

### Generate clarifying questions for a draft spec
- **UI:** Builder "describe → clarify" step. `builder` opens with `?description=&run_config_id=` from `select_template`.
- **API:** `POST /api/copilot/question_spec` (app.desktop.studio_server.copilot_api). MCP: chat ✓. Assistant: approval("Run Copilot spec questioner?").
- **Inputs:**
  - `project_id`, `task_id`, `run_config_id` (optional; fills `target_task_info` tools and skills)
  - `target_task_info` {task_prompt, task_input_schema, task_output_schema}
  - `target_specification`
- **Effects:** Returns a QuestionSet. Nothing is saved.
- **Preconditions:** Kiln Pro (401).
- **Agent notes:**
  - `project_id` and `task_id` must be sent together.
  - The builder authors **issue** specs only (`spec_type: "issue"`, field `issue_description`).
- **Skill coverage:** Only api_docs (`post_api_copilot_question_spec.md`). No knowledge file describes the builder API path; skills send users to the UI.

### Refine a spec from answers to the questions
- **UI:** Builder "refine" step (submit answers).
- **API:**
  - `POST /api/copilot/refine_spec_with_question_answers` (copilot_api). MCP: chat ✓. Assistant: approval("Run Copilot spec refinement with question answers?").
  - Then `GET .../available_spec_name`.
- **Inputs:**
  - `task_prompt`
  - `specification` {spec_fields, spec_field_current_values}: the builder limits this to issue_description
  - `questions_and_answers`
- **Effects:** Returns `new_proposed_spec_edits`, `not_incorporated_feedback` and `suggested_name`. Nothing is saved.
- **Preconditions:** Kiln Pro.
- **Agent notes:**
  - The server falls back to the older upstream route on a 404.
  - The client passes `suggested_name` through `resolve_available_name` and filename validation.
- **Skill coverage:** Only api_docs.

### Clarify a spec with example outputs (legacy Copilot)
- **UI:** None.
- **API:** `POST /api/copilot/clarify_spec` (copilot_api). MCP: chat ✓. Assistant: approval("Run Copilot spec clarification?").
- **Inputs:** `target_task_info`, `target_specification`, `num_samples_per_topic`, `num_topics`, `providers`, `num_exemplars` (default 10).
- **Effects:** Returns `examples_for_feedback`, `judge_result` and `sdg_session_config`. Nothing is saved.
- **Preconditions:** Kiln Pro.
- **Agent notes:** It is the first step of the `sdg_session_config` save path of `spec_with_copilot`.
- **Skill coverage:** Only api_docs.

### Refine a spec from example feedback (legacy Copilot)
- **UI:** None.
- **API:** `POST /api/copilot/refine_spec` (copilot_api). MCP: chat ✓. Assistant: approval("Run Copilot spec refinement?").
- **Inputs:** `target_task_info`, `target_specification` (SpecApi), `examples_with_feedback`.
- **Effects:** Proposes field edits. Nothing is saved.
- **Preconditions:** Kiln Pro.
- **Agent notes:** None.
- **Skill coverage:** Only api_docs.

### Generate a topic batch for a spec (legacy Copilot)
- **UI:** None.
- **API:** `POST /api/copilot/generate_batch` (copilot_api). MCP: chat ✓. Assistant: approval("Run Copilot batch generation?").
- **Inputs:** `target_task_info`, `target_specification`, `num_samples_per_topic`, `num_topics`, `sdg_session_config`.
- **Effects:** Returns `data_by_topic`. Nothing is saved.
- **Preconditions:** Kiln Pro.
- **Agent notes:** None.
- **Skill coverage:** Only api_docs.

### Plan the builder's synthetic batch
- **UI:** Builder "generate" step. It reads the data guide (`GET .../data_gen_guide`), may offer drafting one (the data-guide routes belong to another area), then plans. The user approves, edits or deletes the planned prompts.
- **API:**
  - `GET /api/projects/{project_id}/tasks/{task_id}/data_gen_guide` (data_gen_api). MCP: chat ✓. Assistant: allow.
  - `POST .../copilot/batch_plan` (app.desktop.studio_server.batch_plan_api). MCP: chat ✓. Assistant: approval("Plan a synthetic batch with Copilot?").
- **Inputs:** `guidance` (default ""), `count` (1..NUM_CASES_MAX), `data_guide`.
- **Effects:** Returns `prompts[]` and `summary`. Nothing is saved.
- **Preconditions:** Kiln Pro.
- **Agent notes:**
  - `guidance` is composed client-side (`batch_plan_guidance.ts` / plan_flow).
  - The client trims prompts, drops empty ones and keeps at most `count`.
  - Batch sizes (`batch_profiles.ts`): standard 60, deep 120, smoke_test 20 (test-only), custom 35–120.
  - `planned_count` = dealt cases + GOLDEN_TARGET (6).
  - Split shares are an even three-way split, except smoke (test-only).
- **Skill coverage:** Only api_docs.

### Preflight a model lane
- **UI:** The builder's drive settings dialog. Every lane (judge, SU driver, input generator, grounding model) is checked in parallel.
- **API:** `POST .../eval_builder/preflight_model` (app.desktop.studio_server.eval_builder_api). MCP: chat ✓. Assistant: approval("Send a one-word test completion to verify a model config works? (negligible cost)").
- **Inputs:** `model_name`, `model_provider`.
- **Effects:** Makes one tiny completion. Returns ok, or 400 `preflight_failed`.
- **Preconditions:** A provider key.
- **Agent notes:**
  - Lanes are prefilled from the last saved eval's judge (GET evals plus eval_configs).
  - `turns_per_case` is clamped client-side.
- **Skill coverage:** Only api_docs.

### Author a judge prompt for the spec
- **UI:** Builder, before driving. It retries, validates and caches the result.
- **API:** `POST .../eval_builder/author_judge` (eval_builder_api). MCP: chat ✓. Assistant: approval("Author a judge prompt tailored to the spec?").
- **Inputs:** `target_specification`, `target_task_prompt`, `run_config_id`.
- **Effects:** Returns `judge_prompt`. Nothing is saved.
- **Preconditions:** Kiln Pro.
- **Agent notes:** The client checks the prompt with `validate_refined_judge_prompt`: non-empty, ≤20000 chars, and no `{{ }}`, `{% %}`, `{# #}` or ``` fences (code fences are stripped).
- **Skill coverage:** Only api_docs.

### Generate multi-turn synthetic-user cases
- **UI:** Builder (multi-turn tasks), cached.
- **API:** `POST .../multiturn_sdg/generate_cases` (app.desktop.studio_server.multiturn_sdg_api). MCP: chat ✓. Assistant: approval("Generate synthetic-user cases? Uses an LLM call (cost).").
- **Inputs:** `target_specification`, `case_prompts` (the planned prompts).
- **Effects:** Returns the cases (seed prompt and synthetic_user_info). Nothing is saved.
- **Preconditions:** Kiln Pro, and a multi-turn task.
- **Agent notes:** None.
- **Skill coverage:** Only api_docs.

### Ground planned cases in an OpenEnv server
- **UI:** Builder, optional, when the drive run config has an OpenEnv server.
- **API:** `POST .../eval_builder/ground_cases` (eval_builder_api, SSE via fetch). MCP: chat ✓. Assistant: approval("Check each planned case against the run config's OpenEnv server and fill it in with real data? Runs an agent on the judge model per case (cost) and starts episodes on the server.").
- **Inputs:**
  - `grounding_model`, `specification`, `data_guide`
  - `example_input` (single-turn)
  - `cases` (GroundCaseApi: scenario_index, scenario, seed_prompt, and synthetic_user_info for multi-turn)
  - target run config fields
- **Effects:** Streams `grounding_started`, `case_grounded`, `case_dropped`, `grounding_finished` or `grounding_failed`. Starts environment episodes.
- **Preconditions:** The run config has exactly one OpenEnv server (400 `no_openenv_server`). The case shape must match the task (422).
- **Agent notes:** The grounded data becomes `groundings` (single-turn), the case data, and `task_sample` at save.
- **Skill coverage:** Only api_docs.

### Generate single-turn inputs for the builder
- **UI:** Builder (single-turn tasks).
- **API:**
  - `POST .../generate_inputs_batch` (data_gen_api). MCP: chat ✓. Assistant: approval("Generate a batch of inputs using LLM?").
  - Poll `GET .../generate_inputs_batch/{job_id}` (data_gen_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `prompts`, `data_guide`, `run_config_properties` (the input-author lane).
- **Effects:** Returns generated inputs. Nothing is saved.
- **Preconditions:** A model key.
- **Agent notes:** Owned by the SDG area. Listed here for the builder sequence.
- **Skill coverage:** `synthetic_data.md` (another area).

### Drive and judge multi-turn cases (review pipeline)
- **UI:** Builder "generate" step, multi-turn (fetch SSE).
- **API:** `POST .../eval_builder/multi_turn_pipeline` (eval_builder_api). MCP: chat ✓. Assistant: approval("Drive multi-turn synthetic-user conversations and judge each? Invokes the target model, SU driver, and judge (cost).").
- **Inputs:** (`extra="forbid"`)
  - `cases`
  - `turns` (1–20)
  - `su_driver` {model_name, model_provider}
  - `batch_tag` (`^[A-Za-z0-9_-]{1,64}$`)
  - exactly one of `target_run_config_id` / `target_run_config`
  - `replace_batch_tags` (must not include its own `batch_tag`)
  - `judge` (JudgeConfig: prompt, model_name, model_provider, thinking_level)
- **Effects:**
  - Drives the conversations and saves task runs tagged with `batch_tag`. Runs from `replace_batch_tags` batches are replaced.
  - Judges each run.
  - Streams `batch_started`, `turn_completed`, `case_driven`, `case_judged` {case_index, leaf_run_id, raw_input, raw_output, judge_score, judge_reasoning, total_cost, trace}, `case_failed`, then `batch_completed` / `batch_aborted` / `batch_failed`, then `data: complete`.
- **Preconditions:** Kiln Pro, and a multi-turn task (400 `task_not_multiturn`).
- **Agent notes:** The client tracks the `replace_batch_tags` lifecycle across re-runs.
- **Skill coverage:** Only api_docs.

### Run and judge single-turn inputs (review pipeline)
- **UI:** Builder "generate" step, single-turn (fetch SSE).
- **API:** `POST .../eval_builder/single_turn_pipeline` (eval_builder_api). MCP: chat ✓. Assistant: approval("Run the task once per generated input and judge each result? Invokes the target model (tools live) and the judge (cost).").
- **Inputs:**
  - `inputs` (non-blank, ≤NUM_CASES_MAX)
  - `input_model_name`, `input_provider`
  - `batch_tag`
  - `judge`
  - `groundings` (same length as `inputs`)
  - `replace_batch_tags`
  - target run config fields
- **Effects:** Runs the task with live tools and saves runs tagged `batch_tag`. Same frame types (no `turn_completed`).
- **Preconditions:** Kiln Pro, and `guard_single_turn`.
- **Agent notes:** None.
- **Skill coverage:** Only api_docs.

### Build review claims for a judged trace
- **UI:** Builder "review": claims are built for each trace the user opens.
- **API:** `POST .../eval_builder/build_claims` (eval_builder_api). MCP: chat ✓. Assistant: approval("Build claim/evidence for a trace?").
- **Inputs:** `raw_input`, `raw_output`, `eval_rubric`, `judge_reasoning`, `judge_score`, `judge_guidance`.
- **Effects:** Returns `overview` {text, citations} and `claims` [{text, citations, is_verdict}]. Nothing is saved. No write lock.
- **Preconditions:** Kiln Pro.
- **Agent notes:** None.
- **Skill coverage:** Only api_docs.

### Grade claims on each trace
- **UI:** Builder "review": agree/disagree on each claim. A disagree needs a "why". `is_trace_reviewed` gates progress.
- **API:** None. The grades are client state until refine and save.
- **Inputs:** A verdict and feedback per claim.
- **Effects:** Feeds `refine_judge.graded_traces` and the save's `reviewed_chains` / `reviewed_runs` `claim_review`.
- **Preconditions:** Claims are built.
- **Agent notes:** `claim_review.human_verdict` must agree with `user_says_meets_spec` at save.
- **Skill coverage:** None.

### Refine the judge prompt from the grades
- **UI:** A builder calibration round.
- **API:** `POST .../eval_builder/refine_judge` (eval_builder_api). MCP: chat ✓. Assistant: approval("Refine the judge prompt from the reviewer's grades?").
- **Inputs:** `judge_prompt`, `graded_traces` (1–50 GradedTraceApi {trace_label, judge_score, judge_reasoning, overview, claims, human_verdict}).
- **Effects:** Returns `refined_judge_prompt`, `changes` [{change, rationale}] and `not_incorporated_feedback`. It is a proposal: nothing is saved.
- **Preconditions:** Kiln Pro.
- **Agent notes:** Validate the result with the same client rules as author_judge.
- **Skill coverage:** Only api_docs.

### Re-judge saved builder results with a new prompt
- **UI:** Builder calibration round (after refine). Then the user selects a subset and claims are rebuilt.
- **API:** `POST .../eval_builder/judge_traces` (eval_builder_api, SSE). MCP: chat ✓ but BULK (always 403 on chat). Assistant: approval("Re-judge saved eval-builder results with a judge prompt? Invokes the judge model per result (cost).").
- **Inputs:** `leaf_run_ids`, `judge`, `judge_guidance`.
- **Effects:** Streams new judgements. Writes nothing.
- **Preconditions:** Kiln Pro, and saved batch runs.
- **Agent notes:** Unavailable to the chat role. Use the open role.
- **Skill coverage:** Only api_docs.

### Save the Eval Builder result (spec, eval, judge and data)
- **UI:** Builder "save". It is refused client-side if the spec text changed since the review.
- **API:**
  - `GET .../available_spec_name`.
  - `POST /api/projects/{project_id}/tasks/{task_id}/spec_with_copilot` (copilot_api). MCP: chat ✓. Assistant: approval("Create spec with Copilot?").
- **Inputs:**
  - `name` (≤32, must yield a JSON key)
  - `definition`
  - `properties` (the builder sends {spec_type:"issue", issue_description})
  - `evaluate_full_trace` (must be true on the builder path)
  - `judge_info` (JudgeConfig)
  - `splits` (SplitShare[] {split, weight ≥1}; `test` exactly once)
  - exactly one of:
    - `multi_turn` {batch_tag, reviewed_chains [{leaf_run_id, user_says_meets_spec, feedback, claim_review}], cases, drive_config, openenv_server_id}
    - `single_turn` {batch_tag, reviewed_runs, inputs [{input, leaf_run_id, openenv_reset, judge_guidance}], openenv_server_id}
    - `sdg_session_config` (legacy path, with `reviewed_examples`, `run_config_id`)
  - `task_prompt_with_example`, `task_sample`
  - `provenance` (`derived_from_ids` must be empty)
- **Effects:** Atomic, with rollback (`persist_spec_save`). Creates:
  - the Eval, with test/train/val from eval_input on the builder path; unreviewed cases are dealt into splits by an RNG seeded with `batch_tag`;
  - a v2 llm_judge EvalConfig, set as the default;
  - the Spec (p1, active, tags []);
  - golden runs tagged `golden_<slug>` and rated, with claim reviews.
- **Preconditions:**
  - Kiln Pro.
  - 400 for a reference_answer spec.
  - 409 on a name collision.
  - 404 if the batch_tag has no runs.
  - 422 if every case was reviewed, or if the deal leaves no test case.
- **Agent notes:** The client computes `splits` (`shares_for(batch_size)`), `reviewed_chains`, `driven_cases` and `drive_config`.
- **Skill coverage:** `create_task.md` lists the api_doc. `create_eval.md` sends users to the builder UI. There is no skill for driving it by API.

### Run a multi-turn synthetic-user batch without judging
- **UI:** None. The builder uses `multi_turn_pipeline`.
- **API:** `POST .../multiturn_sdg/run_cases_batch` (multiturn_sdg_api). MCP: chat ✓. Assistant: approval("Run a multi-turn synthetic-user batch? Invokes the target model and the SU driver model for several turns per case (cost).").
- **Inputs:** RunCasesBatchApiInput: `cases`, `turns`, `su_driver`, `batch_tag`, target run config fields, `replace_batch_tags`.
- **Effects:** Drives the conversations and saves tagged runs (no judge).
- **Preconditions:** A multi-turn task (`guard_multiturn`).
- **Agent notes:** None.
- **Skill coverage:** Only api_docs.

## API routes with no UI

| Route | What it does | MCP |
|---|---|---|
| `POST /api/copilot/clarify_spec` | Generate example outputs to judge a draft spec (legacy Copilot) | chat ✓ (approval) |
| `POST /api/copilot/refine_spec` | Propose spec edits from example feedback | chat ✓ (approval) |
| `POST /api/copilot/generate_batch` | Generate topic-grouped synthetic inputs for a spec | chat ✓ (approval) |
| `POST /api/projects/{p}/tasks/{t}/spec_with_copilot` with `sdg_session_config` | The legacy (non-builder) save path | chat ✓ (approval) |
| `POST /api/projects/{p}/tasks/{t}/multiturn_sdg/run_cases_batch` | Drive multi-turn cases without judging | chat ✓ (approval) |
| `POST /api/statistics` | CI, proportion comparison, McNemar, paired comparison, significance floor | chat ✓ |
| `GET .../evals/{e}/eval_config/{c}/run_config/{r}/paired_comparison` | Candidate vs baseline paired stats from stored results | chat ✓ (NUMBERS) |
| `GET .../run_configs/{r}/eval_detectability` | What each eval can detect, from train rows | chat ✓ (NUMBERS, train) |
| `GET .../eval_results_summary` | All evals × run configs on a split | chat ✓ (NUMBERS) |
| `GET .../eval_inputs`, `GET .../eval_inputs/{id}` | Read eval inputs | chat ✓ (ITEMS/ITEM) |
| `PATCH .../eval_inputs/{id}` | Change an eval input's tags or reference | chat ✓ (approval, ITEM) |
| `DELETE .../eval_inputs/{id}` | Delete an unreferenced eval input | chat ✓ (Assistant deny) |
| `PATCH .../specs/{s}` with `definition` / `properties` / `priority` / `status` | Edit spec text or fields (the UI only renames, tags, and sets priority/status via the eval) | chat ✓ (approval) |
| `PATCH .../evals/{e}` with `train_set_filter_id` | Add a train split once | chat ✓ (approval) |
| `POST .../evals/{e}/create_eval_config` with `g_eval` / `llm_as_judge` | Legacy judge creation | chat ✓ |
| `POST .../evals/{e}/create_llm_judge_config` with `run_config` | LLM-judge thinking, temperature and top_p (the UI never sends them) | chat ✓ |
| `POST /api/jobs/evals/run` (and `judge=false`, `item_ids`) | Background eval and drive-only jobs | chat ✓ (approval) |
| `GET/POST /api/jobs/{id}/…`, `POST /api/jobs/wait` | Job status, result, errors, lifecycle | chat ✓ |

## Gaps for agent parity

- [NOT-MCP] The chat MCP role cannot do any of the following:
  - call `run_comparison` (NUMBERS on test), so it cannot reproduce the UI's Run Eval;
  - read test numbers (`score_summary`, `eval_results_summary`, both `run_configs/.../eval_scores`, `paired_comparison` on test);
  - read val/test rows (`results`);
  - read `judge_trace` or eval inputs for items in any eval's val/test;
  - call `eval_builder/judge_traces` (BULK, always 403), which breaks the builder's calibration loop on chat.
- [NOT-MCP] `POST /api/projects/{p}/add_code_trust`, `POST /api/provider/create_kiln_copilot_api_key` and `GET /api/jobs/events` have roles [] and are not exposed.
- [HUMAN-ONLY?] Code trust and Kiln Pro sign-in can be granted only by the user. Code judges and the whole Eval Builder / Copilot surface depend on them.
- [HUMAN-ONLY?] These are Assistant-deny although chat MCP exposes them:
  - `DELETE` spec, eval and eval_input;
  - `test_v2_eval` and `test_v2_eval_draft`.

  So the in-app Assistant cannot test a judge before saving, or roll back a failed create.
- [NO-API] There is no route to set `favourite` (`UpdateFavouriteRequest` exists, but no endpoint does).
- [NO-API] No route can add a val split, change the test split or the golden filter, or edit `output_scores` (name, type, instruction, add/remove) after creation. Renaming a spec does not rename its split tags.
- [NO-API] Calibration has no job form. It exists only as the SSE GET `run_calibration`.
- [NO-API] Eval Builder draft state (IndexedDB), compare-page column/model/hidden-eval selection and the selected judge are URL- or browser-only.
- [UI-LOGIC] The template form builds the definition client-side: `buildSpecDefinition` ("## Label\nvalue" blocks), properties with empties removed, plus name normalization and an `available_spec_name` check.
- [UI-LOGIC] A programmatic-check eval takes three calls: create_evaluator → create_eval_config → set_current_eval_config. If a later call fails, the eval must be deleted to roll back, and `evaluation_data_type` must be picked per judge type.
- [UI-LOGIC] The specs list has no bulk endpoints. Bulk tags and archive are client loops of PATCHes, and priority/status go to the **eval**, not the spec.
- [UI-LOGIC] Eval Builder orchestration is entirely client-side:
  - batch profiles (60/120/20/custom 35–120) and GOLDEN_TARGET 6;
  - even split shares;
  - `batch_plan` guidance composition and prompt trimming;
  - lane prefill and preflight;
  - judge-prompt validation (`validate_refined_judge_prompt`);
  - caching;
  - the `replace_batch_tags` lifecycle;
  - per-claim grading rules (`is_trace_reviewed`);
  - the refine → re-judge → subset → rebuild loop;
  - assembling `reviewed_chains` / `reviewed_runs` / `cases` / `drive_config` for `spec_with_copilot`.
- [UI-LOGIC] Other client-side rules:
  - readiness thresholds (MIN_DATASET_SIZE 25, MIN_GOLDEN 12);
  - correlation-metric choice on Compare Judges;
  - % difference on Compare;
  - the peek (test leakage) warning;
  - the comparable-judge filter (`judge_comparison_gate.ts`);
  - auto-selecting g_eval for logprob models, which contradicts the skill rule;
  - code `reference_keys` taken from the reference-data editor.
- [NO-SKILL] No knowledge file explains how to drive the Eval Builder or Copilot spec flow by API:
  - question_spec, refine_spec_with_question_answers, batch_plan, preflight, author_judge, generate_cases, ground_cases, the pipelines, build_claims, refine_judge, judge_traces, spec_with_copilot;
  - the legacy clarify_spec / refine_spec / generate_batch.

  Only per-endpoint api_docs exist, and skills send users to the UI.
- [NO-SKILL] These are covered only by api_docs, with no knowledge guidance:
  - `run_calibration`, `judge_trace`, `eval_detectability`, `available_spec_name`, `eval_default_judge_types`;
  - spec tag editing, spec delete and eval delete (including the orphaned `spec.eval_id` hazard when an eval is deleted directly);
  - output-score display-name rename.
- [NO-SKILL] There is no skill on spec types the picker hides (tone, formatting, localization, hallucinations, completeness, nsfw, taboo, prompt_leakage). The API accepts them, and `create_eval.md` lists some of them, but how to fill in their properties is not documented.
- Issues: Kiln Issues (`references/docs/issues.md`) are simply specs with `spec_type: "issue"` and the `kiln_issue` eval template. There are no separate issue routes in `route_inventory.json`. The Eval Builder authors only issue specs.

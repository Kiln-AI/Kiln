# Prompts, Run Configs and Optimize

## Overview

A **prompt** is the system-prompt text (plus optional chain-of-thought instructions) a task is run with; a **run config** is one complete way to run a task (model + provider, prompt id, sampling params, structured-output mode, thinking level, tools/skills, input transform), or an MCP tool that stands in for the model. The Optimize area lists run configs, lets the user create/clone/star them, set the task default, and browse their derivation lineage; the Prompts area lists saved and frozen prompts, renders prompt generators, and edits the task's base instruction.

Key data model classes:
- `BasePrompt` / `Prompt` — `libs/core/kiln_ai/datamodel/prompt.py` (`Prompt` adds `provenance`).
- `TaskRunConfig` (`name`, `description`, `run_config_properties`, frozen `prompt: BasePrompt|None`, `starred`, `provenance`) — `libs/core/kiln_ai/datamodel/task.py`.
- `KilnAgentRunConfigProperties`, `McpRunConfigProperties`, `ToolsRunConfig`, `MCPToolReference` — `libs/core/kiln_ai/datamodel/run_config.py`.
- `JinjaInputTransform` — `libs/core/kiln_ai/datamodel/input_transform.py`.
- `PromptId` grammar + `PromptGenerators` enum — `libs/core/kiln_ai/datamodel/prompt_id.py`; type labels — `prompt_type.py`.
- `KilnArtifactProvenance` (`notes`, `derived_from_ids`, `origin`) — `libs/core/kiln_ai/datamodel/provenance.py`.
- `Task.default_run_config_id`, `Task.instruction`, `Task.thinking_instruction` — `libs/core/kiln_ai/datamodel/task.py`.

On disk (inside the project folder): `tasks/<task_id> - <name>/prompts/<id> - <name>/prompt.kiln` and `tasks/<task_id> - <name>/run_configs/<id> - <name>/task_run_config.kiln`; the default run config id and base instruction live in `task.kiln`. Fine-tune run configs are **not** files: they are synthesized in memory from each completed `Finetune.run_config` with id `finetune_run_config::<project_id>::<task_id>::<finetune_id>` (`app/desktop/studio_server/eval_api.py:get_all_run_configs`, `libs/server/kiln_server/task_api.py:resolve_task_run_config`).

### Prompt ID grammar (needed for almost every action)
| Form | Meaning | Frozen? |
|---|---|---|
| `simple_prompt_builder`, `few_shot_prompt_builder`, `multi_shot_prompt_builder`, `repairs_prompt_builder`, `simple_chain_of_thought_prompt_builder`, `few_shot_chain_of_thought_prompt_builder`, `multi_shot_chain_of_thought_prompt_builder` | Dynamic prompt generator, rendered from task + dataset at call time | No |
| `id::<prompt_id>` | Saved custom prompt (`Prompt` file) | Yes (referenced, not copied) |
| `task_run_config::<project_id>::<task_id>::<run_config_id>` | The frozen `prompt` embedded in a run config | Yes |
| `fine_tune_prompt::<project_id>::<task_id>::<finetune_id>` | The prompt a fine-tune was trained with | Yes |

Validation: `_check_prompt_id` in `prompt_id.py`; anything else is a 422. `kiln_prompt_optimizer` appears only as a legacy `generator_id` label.

## UI surface

| Page route | Purpose |
|---|---|
| `/prompts/[project_id]/[task_id]` | List saved + frozen prompts (sortable table), base-prompt card, row menu (Create Run Configuration / Set as Base Prompt / Clone), "Create Prompt" button |
| `/prompts/[project_id]/[task_id]/prompt_generators` | Pick a generator (Few-Shot, Many-Shot, Repair Multi-Shot, CoT, CoT+Few, CoT+Many) or "Custom"; data-gated cards |
| `/prompts/[project_id]/[task_id]/create?generator_id=&from=` | Prompt form prefilled from a generator render or the task instruction |
| `/prompts/[project_id]/[task_id]/clone/[prompt_id]` | Prompt form prefilled from an existing prompt ("Copy of …") |
| `/prompts/[project_id]/[task_id]/edit_base_prompt` | Edit task `instruction` and `thinking_instruction` |
| `/prompts/[project_id]/[task_id]/saved/[prompt_id]` | Prompt detail; Clone; Edit (name/description) + Delete for `id::` prompts only |
| `/optimize/[project_id]/[task_id]` | Optimizer cards (navigation), run-config table (star, default badge, sort, Compare select ≤6, Create Run Config dialog, row menu: Clone / Set as Task Default / Show in Experiment Lineage) |
| `/optimize/[project_id]/[task_id]/run_config/create?model=&prompt_id=&skill_id=` | Full-page run-config creation form |
| `/optimize/[project_id]/[task_id]/run_config/[run_config_id]` | Run-config detail (property list, input-transform modal), Clone, Edit (rename) |
| `/optimize/[project_id]/[task_id]/experiment_lineage?selected=` | Read-only graph of run configs by `provenance.derived_from_ids`, change-kind filter chips, side panel |
| (cross-area) `/tools/[project_id]/add_tool_to_task`, `/tools/[project_id]/create_task_from_tool` | MCP run-config creation, task-from-tool |
| (cross-area) `/specs/[project_id]/[task_id]/compare` | Uses run-config eval-score endpoints |
| (cross-area) `/specs/.../builder`, `/generate/.../synth_kiln_pro.svelte` | Use `copilot/batch_plan` |

## Actions

### List prompts and prompt generators
- **UI:** `/prompts/[p]/[t]` page load (table sorted client-side by name/type/created_at, default created_at desc); also loaded by every run-config form's Prompt Method selector and the Optimize home.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/prompts` (kiln_server.prompt_api). MCP: chat ✓ (also tuner_build/plan/review). Assistant: allow.
- **Inputs:** path ids only.
- **Effects:** read-only. Returns `{generators: PromptGenerator[], prompts: ApiPrompt[]}`. `prompts` = every saved `Prompt` (id `id::<id>`) **plus** one entry per run config that has a frozen `prompt` (id `task_run_config::…`, `type: "Frozen"`). Fine-tune prompts are **not** listed. `generators` is a static list of 7 (`libs/server/kiln_server/prompt_api.py:prompt_generators`) with `id, name, short_description, description, chain_of_thought`.
- **Agent notes:** `type` is server-computed (`prompt_type_label`): "Fine-Tune", "Frozen", a generator label, "Custom", or "Unknown". On tuner roles (`protect_subject_evidence`) prompts whose example lineage can't be verified are silently omitted (`kiln_server/access/eval_access.py:stored_prompt_visible`); chat role sees everything.
- **Skill coverage:** `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_prompts.md`; `references/knowledge/model_create_configs.md` ("Getting the Prompt ID"); `references/levers/prompt.md`.

### View the base task prompt
- **UI:** `/prompts/[p]/[t]` "Base Task Prompt" card (shows `task.instruction`); click opens edit page.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}` (kiln_server.task_api). MCP: chat ✓. Assistant: allow.
- **Effects:** read-only.
- **Skill coverage:** `references/knowledge/prompt_audit.md`, `references/knowledge/prompt_rewrite.md`.

### Edit the base task prompt (instruction + thinking instruction)
- **UI:** `/prompts/[p]/[t]/edit_base_prompt` form: "Prompt / Task Instructions" textarea + optional "'Thinking' Instructions" textarea → Save.
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}` (kiln_server.task_api) with body `{instruction, thinking_instruction}`. MCP: chat ✓. Assistant: approval("Allow agent to edit task? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** body is a free `Dict[str, Any]` merged into the task. `instruction` min length 1. UI always sends both keys; an empty thinking field is sent as `""` (not null). Server rejects `input_json_schema`/`output_json_schema` changes, `id` change, and `turn_mode` change (400).
- **Effects:** rewrites `task.kiln` synchronously. Changes what every **dynamic generator** renders from now on (Basic, Few-Shot, CoT…); does not change frozen prompts or saved prompts. `thinking_instruction` feeds CoT generators (blank → default "think step by step" text). Not reversible except by another PATCH.
- **Agent notes:** Requirements (deprecated `task.requirements`) are appended by generators. After save UI navigates back to `/prompts/[p]/[t]`.
- **Skill coverage:** `references/knowledge/prompt_rewrite.md` ("Project Operations: Edit a Prompt in Place"); `references/knowledge/api_docs/patch_api_projects_project_id_tasks_task_id.md`.

### Set a saved prompt as the base prompt
- **UI:** `/prompts/[p]/[t]` row menu → "Set as Base Prompt".
- **API:** none on click. UI stores `prompt.prompt` in `sessionStorage["pending_base_prompt"]`, navigates to `edit_base_prompt`, which prefills the instruction field; user must then click Save → `PATCH /api/projects/{project_id}/tasks/{task_id}` as above.
- **Inputs:** only the prompt text is copied; the prompt's `chain_of_thought_instructions` are **not** copied into `thinking_instruction` (the thinking field keeps the task's current value).
- **Effects:** as "Edit the base task prompt".
- **Agent notes:** [UI-LOGIC] agent replicates by GET prompts → take `.prompt` → PATCH task `{instruction: <text>}` (optionally also `thinking_instruction`).
- **Skill coverage:** none (prompt_rewrite.md covers PATCH instruction generically, not this copy flow).

### Choose a prompt generator
- **UI:** `/prompts/[p]/[t]/prompt_generators` carousel. Cards: Few-Shot, Many-Shot, Repair Multi-Shot, Chain of Thought, CoT + Few Shot, CoT + Many Shot, Custom. Card selection navigates to `create?generator_id=<id>` (Custom omits it), carrying `from` through.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/runs_summaries` (kiln_server.run_api) for gating. MCP: chat ✓. Assistant: allow. eval_data: exclude.
- **Inputs:** none.
- **Effects:** read-only. Cards are disabled client-side when `requires_data` and no run has a non-null `rating.value`, or `requires_repairs` and no run has `repair_state == "repaired"` (`app/web_ui/src/lib/prompt_generators.ts`).
- **Agent notes:** [UI-LOGIC] the UI's generator list is hard-coded in `lib/prompt_generators.ts`, not read from `GET …/prompts.generators`; it **omits `simple_prompt_builder` (Basic)** from this page (Custom starts from the task instruction instead), but Basic is offered in the run-config Prompt Method selector. The API never refuses a generator for lack of data; few/many-shot simply render fewer examples (builder takes repaired runs first, then runs rated high quality (≥4 stars), `libs/core/kiln_ai/adapters/prompt_builders.py:MultiShotPromptBuilder.collect_examples`). UI gating ("any rated run") is looser than what the builder uses.
- **Skill coverage:** `references/docs/prompts/prompt-generators.md` (concepts). Not in a knowledge file: `prompt_rewrite.md` lists only `simple_prompt_builder` and `few_shot_prompt_builder`.

### Render a prompt id to text (generate prompt)
- **UI:** `create?generator_id=…` page load fills the Prompt and CoT fields.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/gen_prompt/{prompt_id}` (app.desktop.studio_server.prompt_api). MCP: chat ✓ (also tuner_build/plan/review). Assistant: allow.
- **Inputs:** `prompt_id` any valid PromptId (generators, `id::`, `task_run_config::`, `fine_tune_prompt::`) — URL-encode the `::` forms.
- **Effects:** read-only, no model call. Returns `{prompt, prompt_id, chain_of_thought_instructions}`; `prompt` is built with `include_json_instructions=False` and **without** CoT appended (CoT returned separately). 400 on bad id / missing prompt; 403 `PromptAccessError` on tuner roles.
- **Skill coverage:** `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_gen_prompt_prompt_id.md`; `references/levers/prompt.md`.

### Create a saved prompt from a generator
- **UI:** `/prompts/[p]/[t]/create?generator_id=<gen>` → PromptForm (Prompt Name, Prompt, CoT Instructions if the generator returned any) → "Create Prompt".
- **API:** (1) `GET …/gen_prompt/{generator_id}`; (2) `POST /api/projects/{project_id}/tasks/{task_id}/prompts` (kiln_server.prompt_api). MCP: chat ✓ (also tuner_build). Assistant: allow. (3) UI refreshes `GET …/prompts`.
- **Inputs (POST body):** `name` (required, FilenameString 1–120 chars, forbidden `. , ; : = / \ ? % * | < >`), `prompt` (required, min 1), `generator_id` (optional str; UI sends the generator id), `description` (optional; **UI never sends it**), `chain_of_thought_instructions` (optional; UI sends the edited CoT text if the generator returned CoT, else null), `provenance` (optional; UI always sends `{"origin": "human"}`).
  - UI-injected defaults: name = `generate_memorable_name() + " - " + <generator display name>`, then `normalize_filename_string` (trim + collapse whitespace).
  - Provenance: `origin` required whenever provenance is present (`human`|`agent`); `notes` ≤2000 chars; `derived_from_ids` must be existing sibling `Prompt` ids (with or without `id::`, stored without) else 400.
- **Effects:** writes `prompts/<id> - <name>/prompt.kiln` synchronously. Result is a **static snapshot** of the generator's output (`id::<id>`); it will not follow later dataset/instruction changes. Returns `ApiPrompt` (id `id::<id>`, `type` = generator label because `generator_id` is set). Reversible by DELETE.
- **Agent notes:** After create, UI navigates to `saved/<id>` — or if `from=optimize`, to `/optimize/[p]/[t]/run_config/create?prompt_id=<id>`. Agents that just want a run config with a generator can skip this and put the generator id directly in `prompt_id` (server freezes it, see Create run config).
- **Skill coverage:** `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_prompts.md`; `references/knowledge/prompt_rewrite.md`; `references/levers/prompt.md` (none describe the gen_prompt → POST "generator snapshot" flow explicitly).

### Create a custom prompt
- **UI:** `/prompts/[p]/[t]/create` (no generator_id): Prompt Name, Prompt (prefilled with `task.instruction`), "Chain of Thought" select (Disabled/Enabled, default Disabled), CoT Instructions textarea (shown when Enabled; default "Think step by step, explaining your reasoning.") → "Create Prompt".
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}` (prefill) then `POST /api/projects/{project_id}/tasks/{task_id}/prompts`. MCP: chat ✓. Assistant: allow.
- **Inputs:** as above; `generator_id: null`; `chain_of_thought_instructions` = text if Enabled else null; name default = `generate_memorable_name()`; provenance `{"origin":"human"}`.
- **Effects:** as above; `type` = "Custom".
- **Skill coverage:** `references/knowledge/prompt_rewrite.md`, `references/levers/prompt.md`, `references/knowledge/model_create_configs.md` (name rules).

### Clone a prompt
- **UI:** `/prompts/[p]/[t]` row menu "Clone", or `saved/[prompt_id]` "Clone" button → `/prompts/[p]/[t]/clone/[prompt_id]` → PromptForm ("Clone Prompt").
- **API:** `GET …/prompts` (find source by id) then `POST /api/projects/{project_id}/tasks/{task_id}/prompts`. MCP: chat ✓. Assistant: allow.
- **Inputs:** name default `Copy of <source name>`; prompt + CoT prefilled from source (CoT toggle shown, Enabled iff source had CoT).
  - [UI-LOGIC] provenance/generator mapping (`prompt_form.svelte`):
    - source id starts with `id::` → `generator_id: null`, `provenance: {origin:"human", derived_from_ids:[<source id without "id::">]}`.
    - any other source (`task_run_config::…`) → `generator_id: <full source prompt id>`, `provenance: {origin:"human"}` (frozen/fine-tune prompts are not sibling `Prompt`s so cannot be lineage parents).
- **Effects:** new `prompt.kiln`; resulting `type` is "Custom" (the clone's generator_id is null or an unrecognised id). Lineage via `derived_from_ids` only for saved-prompt sources.
- **Skill coverage:** none specific (levers/prompt.md describes "new prompt from parent text" but not provenance for prompts; `references/levers/skill.md` mentions derived_from_ids for skills only).

### View a saved/frozen prompt
- **UI:** `/prompts/[p]/[t]/saved/[prompt_id]` (row click; `fine_tune_prompt::` ids link to the fine-tune page instead — `lib/utils/link_builder.ts:prompt_link`). Shows prompt, CoT, ID, Name, Description, Type, Created By, Created At.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/prompts` (client-side find by id). MCP: chat ✓. Assistant: allow.
- **Agent notes:** no single-prompt GET exists; filter the list. Frozen (`task_run_config::`) prompts are viewable here but have no Edit/Delete.
- **Skill coverage:** get prompts API doc.

### Edit a saved prompt's name / description
- **UI:** `saved/[prompt_id]` "Edit" button (only when id starts `id::`) → EditDialog (Prompt Name, Prompt Description) → Save. Warning: body is locked.
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}/prompts/{prompt_id}` (kiln_server.prompt_api). MCP: chat ✓. Assistant: approval("Allow agent to edit prompt? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `prompt_id` must be `id::<id>` (else 400 "Only custom prompts…"); body `{name (required), description (optional, default null)}`. UI sends `description: ""` when blank. Prompt text and CoT are immutable.
- **Effects:** rewrites `prompt.kiln`; UI reloads page.
- **Agent notes:** PATCH replaces description — omitting it **clears** it (null). Send the existing description to keep it.
- **Skill coverage:** `references/knowledge/api_docs/patch_api_projects_project_id_tasks_task_id_prompts_prompt_id.md`; `prompt_rewrite.md`.

### Delete a saved prompt
- **UI:** `saved/[prompt_id]` → Edit dialog → trash header button → DeleteDialog confirm (only `id::` prompts).
- **API:** `DELETE /api/projects/{project_id}/tasks/{task_id}/prompts/{prompt_id}` (kiln_server.prompt_api). MCP: chat ✓. Assistant: deny.
- **Inputs:** `prompt_id` must be `id::<id>`.
- **Effects:** hard-deletes the prompt folder; **not reversible** (no archive/hide for prompts). No reference check: run configs whose `prompt_id` is `id::<deleted>` are not frozen copies and will fail to build their prompt (`SavedPromptBuilder` raises "Prompt ID not found"). Frozen run-config prompts and fine-tune prompts cannot be deleted.
- **Agent notes:** Before deleting, scan `GET …/run_configs` for `run_config_properties.prompt_id == "id::<id>"`.
- **Skill coverage:** `references/knowledge/api_docs/delete_api_projects_project_id_tasks_task_id_prompts_prompt_id.md` only.

### Start a run config from a prompt
- **UI:** `/prompts/[p]/[t]` row menu "Create Run Configuration" → `/optimize/[p]/[t]/run_config/create?prompt_id=<id>`; also automatic after prompt creation when `from=optimize`.
- **API:** navigation only; then see "Create a run config".
- **Agent notes:** on that page the prompt selector is hidden and `prompt_id` is fixed to the passed id.
- **Skill coverage:** `model_create_configs.md`, `levers/prompt.md`.

### Build a prompt with custom examples (no UI)
- **UI:** none.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/build_prompt_with_examples` (kiln_server.prompt_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `{examples: [{input: str, output: str}]}` (default `[]`).
- **Effects:** read-only, returns `{prompt}`. Base text = the task's **default run config's** prompt (rendered) if one resolves, else the task instruction (`default_run_config_prompt`), formatted like FewShotPromptBuilder with the given examples. Nothing is saved; POST the result to `/prompts` to keep it.
- **Skill coverage:** `references/knowledge/prompt_rewrite.md`; API doc `post_api_projects_project_id_tasks_task_id_build_prompt_with_examples.md`.

### Open an optimization strategy
- **UI:** `/optimize/[p]/[t]` "Optimization Strategies" carousel (`optimizers.ts`): Refine Prompt → `/prompts/[p]/[t]/prompt_generators?from=optimize`; Compare Models → `/models`; Fine-Tune → `/fine_tune/[p]/[t]`; Add Docs & Search (RAG) → `/docs/[p]`; Add Tools (MCP) → external docs URL; Add Sub-Agents → external docs URL; Add Skills → `/skills/[p]/create?from=optimize&task_id=<t>`.
- **API:** none (navigation). Impact/Cost/Ease scores are hard-coded display values.
- **Skill coverage:** `references/docs/optimizers.md`; levers/index.md covers the underlying levers.

### List run configs
- **UI:** `/optimize/[p]/[t]` table (always force-refreshed on load); columns star, name (+Default badge), prompt, model, tools, input transform, skills, type (Agent/MCP), created. Default config is pinned first; others sorted client-side.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/run_configs` (app.desktop.studio_server.eval_api). MCP: chat ✓ (all tuner roles too). Assistant: allow. Display also uses `GET /api/projects/{project_id}/tasks/{task_id}/prompts`, `GET /api/providers/models` (model names), `GET /api/projects/{project_id}/available_tools` (tool/skill names), `GET /api/projects/{project_id}/tasks/{task_id}` (default id) — all chat ✓/allow.
- **Effects:** read-only. Returns saved `TaskRunConfig`s **plus** synthesized fine-tune configs (`finetune_run_config::…`, only fine-tunes with `fine_tune_model_id` and a stored `run_config`; their `path` is null).
- **Agent notes:** [UI-LOGIC] display names are computed client-side: prompt name via `prompt_name_from_id` (looks up id in prompts list — frozen prompt names embed the generator label, e.g. "Gusty Forest - Basic (Zero Shot)"); tools vs skills split by prefix `kiln_tool::skill::` (`split_tool_and_skill_ids`). On tuner roles, a run config's frozen `prompt` may be nulled if unverifiable.
- **Skill coverage:** `references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md`; `model_create_configs.md`; `project_status.md`.

### Create a run config
- **UI:** `/optimize/[p]/[t]` "Create Run Config" button → dialog (`lib/ui/run_config_component/create_new_run_config_dialog.svelte`), or full page `/optimize/[p]/[t]/run_config/create` ("Create"). Both embed `RunConfigComponent` with fields: Name, Model, Prompt Method (hidden when `?prompt_id`), Tools, Skills, Advanced Options (Temperature, Top P, Structured Output [only if task has output schema], Thinking Level [only if the model lists levels], Input Transform).
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/run_configs` (app.desktop.studio_server.eval_api). MCP: chat ✓ (also tuner_build). Assistant: allow. Then UI refreshes `GET …/run_configs` and `GET …/prompts` (a new frozen prompt may appear). Supporting reads: `GET /api/available_models`, `GET /api/projects/{project_id}/available_tools`, `GET …/prompts`, `GET …/runs_summaries` (generator gating in selector).
- **Inputs:** body `{name?, description?, run_config_properties, provenance?}`.
  - `name`: FilenameString; server default `generate_memorable_name()` if omitted. UI default memorable name, normalized. **UI has no description field** (API-only).
  - `run_config_properties` (`type: "kiln_agent"`, discriminator default kiln_agent):
    - `model_name` (req), `model_provider_name` (req, `ModelProviderName` enum). UI holds one string `"<provider>/<model_id>"` and splits on the first `/`. UI default model = last-used `ui_state.selected_model`, or `?model=` param.
    - `prompt_id` (req, PromptId). UI default `simple_prompt_builder` (or `?prompt_id=`).
    - `temperature` 0–2 (default 1.0), `top_p` 0–1 (default 1.0) — validated client- and server-side.
    - `structured_output_mode` (req enum: `default, json_schema, function_calling_weak, function_calling, json_mode, json_instructions, json_instruction_and_object, json_custom_instructions, unknown`). [UI-LOGIC] UI default `"default"`; when the task has an output schema, on each model change the UI injects the model's `structured_output_mode` from `/api/available_models` (falls back to `"default"`). UI offers 7 modes (not `default`/`unknown`).
    - `thinking_level` (str|null, non-empty if set). [UI-LOGIC] on model change UI sets it to the model's `default_thinking_level`; options come from `available_thinking_levels` of the model entry in `/api/available_models`. Server does not validate the value against the model.
    - `tools_config` `{tools: ToolId[]}` | null. UI always sends `{tools:[...tools, ...skills]}` (possibly empty). Tool ids from `GET /api/projects/{project_id}/available_tools` (prefixes `mcp::local::`, `mcp::remote::`, `kiln_tool::rag::`, `kiln_task::`, `kiln_tool::skill::`, `kiln_tool::code::`, `kiln_tool::openenv::`, `kiln_tool::memory::`, built-ins). Server rejects (422) duplicate tool function names / duplicate skill names, unknown skills, or >1 OpenEnv server (`validate_run_config_tool_names`).
    - `input_transform` `{type:"jinja", template}` | null — template compiled on save; invalid → 422.
  - Or `type: "mcp"` with `tool_reference` (prefer the dedicated MCP endpoint below).
  - `provenance`: UI sends `{origin:"human"}` on plain create.
  - [UI-LOGIC] model dropdown filters: hides models whose `task_filter` excludes this task; puts models lacking function calling (when tools/skills selected) or structured output (when task has output schema) in an "unsupported" group; deprecated models disabled. **Server performs none of these capability checks.**
- **Effects:** writes `run_configs/<id> - <name>/task_run_config.kiln` synchronously; no model call. **Prompt freezing:** if `prompt_id` is a generator (not frozen), the server renders it now and either (a) reuses an existing run config's identical frozen prompt (same text + CoT) and rewrites `prompt_id` to that config's `task_run_config::…` id, or (b) embeds a new `BasePrompt` named `"<memorable> - <generator label>"`, `generator_id` = the generator, and rewrites `prompt_id` to `task_run_config::<project>::<task>::<new id>` (`eval_api.py:create_task_run_config`, `reusable_frozen_prompt_id`). Saved/frozen/fine-tune prompt ids are stored by reference. Run config properties are immutable afterwards; no delete or archive endpoint exists.
- **Preconditions:** provider for the model connected (not checked at create; first run fails otherwise); referenced tools/skills exist.
- **Agent notes:** read the returned body for the rewritten `prompt_id`. With tuner_build role + probe header the config is staged as a probe (tuner-internal).
- **Skill coverage:** `references/knowledge/model_create_configs.md` (full payload, name rules, prompt-id prerequisites); levers `model.md`, `params.md`, `output_mode.md`, `tool_config.md`, `skill.md`, `input_transform.md`, `rag.md`, `sub_agent.md`. Frozen-prompt **reuse/dedupe** is not documented (docs say a generator "gets frozen and rewritten" only).

### Validate an input transform template
- **UI:** Advanced Options → Input Transform select → "Create Template"/"Edit Template" action → modal textarea → "Create". Select "None" clears it (client-only).
- **API:** `POST /api/validate_input_transform_template` (app.desktop.studio_server.run_config_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `{template: str}`. UI blocks empty/whitespace-only templates client-side ("Template can't be empty").
- **Effects:** read-only; returns `{valid, error}` (always 200). On valid, UI sets `input_transform = {type:"jinja", template}` in the form (saved only when the run config is created).
- **Agent notes:** compile success ≠ render success (strict undefined; missing fields fail at run time). Detail page "Input Transformer" property opens a read-only modal of the template.
- **Skill coverage:** `references/levers/input_transform.md`; API doc `post_api_validate_input_transform_template.md`.

### Clone a run config
- **UI:** `/optimize/[p]/[t]` row menu "Clone" (hidden for MCP configs) or detail page "Clone" button (enabled for MCP too) → same dialog in clone mode, all fields prefilled from source, new memorable name.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/run_configs`. MCP: chat ✓. Assistant: allow.
- **Inputs:** [UI-LOGIC] UI copies every property of the source (`apply_run_config_properties`), user may edit any; for MCP sources the source's `McpRunConfigProperties` are sent unchanged. Provenance: `{origin:"human", derived_from_ids:[<source id>]}` unless source id starts `finetune_run_config::` (then `{origin:"human"}` — in-memory fine-tune configs can't be lineage parents; `run_configs_store.ts:run_config_clone_parent_id`). Server validates each `derived_from_ids` entry is an existing sibling run config (400 otherwise).
- **Effects:** new run config (frozen prompt handling as Create). Lineage edge appears in Experiment Lineage.
- **Agent notes:** if the user changes any field, the UI internally flips selection to "custom" but still sends the clone provenance.
- **Skill coverage:** `references/levers/index.md` + each lever ("copy every property of the parent"); `references/client_guidance/chat/running_an_experiment_from_chat.md` (provenance with parent in `derived_from_ids`).

### Star / unstar a run config
- **UI:** `/optimize/[p]/[t]` star icon in first column (click toggles).
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}` (app.desktop.studio_server.eval_api) body `{starred: bool}`. MCP: chat ✓ (also tuner_build). Assistant: approval("Allow agent to edit run config? Ensure you backup your project before allowing agentic edits.").
- **Effects:** rewrites `task_run_config.kiln`. UI updates store optimistically on success; failures only logged to console.
- **Agent notes:** fine-tune run configs (`finetune_run_config::…`) have no file → 400 "Cannot update this run config." (star silently fails in UI).
- **Skill coverage:** `model_create_configs.md` mentions PATCH covers starred; API doc `patch_api_projects_project_id_tasks_task_id_run_configs_run_config_id.md`.

### Set the task's default run config
- **UI:** `/optimize/[p]/[t]` row menu "Set as Task Default" (hidden on the current default). Also `/tools/[p]/add_tool_to_task` "make default" checkbox (cross-area).
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}` body `{default_run_config_id: "<id>"}` (kiln_server.task_api); then UI reloads task (`GET /api/projects/{project_id}/tasks/{task_id}`). MCP: chat ✓. Assistant: approval("Allow agent to edit task? …").
- **Inputs:** must be a string resolving to a saved run config **or** a `finetune_run_config::<this project>::<this task>::<ft>` id (404 otherwise); `null` clears it (no validation).
- **Effects:** rewrites `task.kiln`. The default is used by evals ("default run config"), by `build_prompt_with_examples`, by batch_plan/data-gen's runtime prompt, by the Harness Tuner as first baseline, and is pinned first in the table.
- **Skill coverage:** `references/knowledge/create_task.md` (PATCH default_run_config_id); `running_an_experiment_from_chat.md` (only change when user asks).

### View run config details
- **UI:** `/optimize/[p]/[t]/run_config/[run_config_id]` property list: ID, Name, Created At, Model, Prompt (link to prompt page), Input Transformer (opens modal), Available Tools, Available Skills, Temperature, Top P, Thinking Level (if set); for MCP: Type, MCP Tool (link), Tool Server, Tool ID.
- **API:** `GET …/run_configs` (client-side find), `GET …/prompts`, `GET /api/providers/models`, `GET /api/available_models`, `GET /api/projects/{project_id}/available_tools`, `GET …/tasks/{task_id}`. All chat ✓ / allow.
- **Agent notes:** no single-run-config GET exists; filter the list. Structured output mode and description are **not** shown on the detail page. The page has **no** eval scores, star toggle, set-default, archive or delete controls (despite these being plausible). Eval scores per run config are only on the Compare page.
- **Skill coverage:** get run_configs API doc; `project_status.md`.

### Rename a run config
- **UI:** detail page "Edit" → EditDialog "Run Configuration Name" (max 120) → Save (page reloads). No delete in this dialog.
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}` body `{name}`. MCP: chat ✓ (tuner_build). Assistant: approval("Allow agent to edit run config? …").
- **Inputs:** `name` (FilenameString). All `UpdateRunConfigRequest` fields optional; omitted ones untouched. Unknown fields (e.g. `run_config_properties`) are silently ignored (200).
- **Effects:** rewrites file; fine-tune configs → 400.
- **Skill coverage:** `model_create_configs.md`; `create_task.md` (warns PATCH ignores properties).

### Rename a run config's frozen prompt (no UI)
- **UI:** none.
- **API:** `PATCH /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}` body `{prompt_name}`. MCP: chat ✓. Assistant: approval(as above).
- **Effects:** updates `prompt.name` inside the run config; 400 if the run config has no embedded frozen prompt (e.g. it referenced a saved prompt or reused another config's frozen prompt).
- **Skill coverage:** `model_create_configs.md` mentions "prompt name" field only.

### Compare selected run configs
- **UI:** `/optimize/[p]/[t]` "Compare" → select mode (checkbox rows, max 6) → primary "Compare" → `/specs/[p]/[t]/compare?models=<id,id,…>&columns=<n>&from=optimize`. "Cancel Selection" exits. Lineage panel "Compare to others" link also opens compare.
- **API:** navigation only here; the compare page calls `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/eval_scores` and `GET …/run_configs/{run_config_id}/eval_scores` (see below).
- **Skill coverage:** `using_kiln_from_chat.md` (Compare link); `eval_scores.md`.

### Get eval scores for run configs
- **UI:** not in this area (Compare page `/specs/[p]/[t]/compare`).
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_scores?split=` and `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/eval_scores?split=` (app.desktop.studio_server.eval_api). MCP: chat ✓ (and tuner_val). Assistant: allow. eval_data: numbers.
- **Inputs:** `split` ∈ train|val|test, **default `test`**.
- **Effects:** read-only aggregates (per eval: scores, completeness, mean usage/cost).
- **Agent notes:** the chat role withholds test numbers → the default `split=test` returns **403** over MCP; pass `split=train` or `val`. The UI (no role) reads test.
- **Skill coverage:** `references/knowledge/eval_scores.md`, `train_val_test.md`, API docs.

### View experiment lineage
- **UI:** `/optimize/[p]/[t]/experiment_lineage` (link "See experiment history." on Optimize home, or row menu "Show in Experiment Lineage" → `?selected=<rc id>`). Canvas graph, filter chips "Changed from parent" (prompt, tools, skills, model, settings, copy; toggle + Clear), node click opens panel (changes vs parent with "was …", Run Configuration properties, "Compare to others" link, Notes from provenance, creator badge from origin, relatives dialog), Escape/close button closes panel. Empty-state "Create Run Config" button.
- **API:** `GET …/run_configs` (force refresh), `GET …/prompts`, `GET /api/providers/models`, `GET /api/projects/{project_id}/available_tools`. All chat ✓ / allow.
- **Effects:** read-only; selection is mirrored to the URL query.
- **Agent notes:** [UI-LOGIC] the graph is built entirely client-side (`lib/utils/lineage/lineage_graph.ts`, `lineage_changes.ts`): edges from `provenance.derived_from_ids` (first = primary parent); change kinds compare parent→child on model/provider (any MCP difference = "model"), prompt_id, tool ids, skill ids, and settings (temperature, top_p, thinking_level, structured_output_mode, input_transform); "copy" = no difference; "parent_deleted" when parent id missing. No API returns lineage or diffs.
- **Skill coverage:** `references/client_guidance/chat/using_kiln_from_chat.md` (page link only); `memory.md` (provenance division of labor). No doc of the diff algorithm.

### Use a fine-tuned model in a run config
- **UI:** any run-config form → Model dropdown "Fine Tuned Models" group (`kiln_fine_tune/<project>::<task>::<ft>`, only for this task via `task_filter`). [UI-LOGIC] selecting it (a) auto-selects the fine-tune's `model_specific_run_config` (`finetune_run_config::…`) and loads all its properties if the fine-tune stored one, and (b) sets Prompt Method to `fine_tune_prompt::<project>::<task>::<ft>` with a "Recommended" badge and a warning if the user picks another prompt; switching away resets a fine-tune prompt to `simple_prompt_builder`.
- **API:** `GET /api/available_models` (fine-tune entries with `model_specific_run_config`, `structured_output_mode`), then `POST …/run_configs` with `model_provider_name: "kiln_fine_tune"`, `model_name: "<project_id>::<task_id>::<finetune_id>"`, `prompt_id: "fine_tune_prompt::…"`. MCP: chat ✓. Assistant: allow. Alternatively use the synthesized `finetune_run_config::…` directly (in run/eval APIs, as default run config) without creating a file.
- **Preconditions:** fine-tune completed (`fine_tune_model_id` set).
- **Skill coverage:** `references/levers/model.md` ("A fine-tune … with the provider `kiln_fine_tune`"), `references/knowledge/fine_tuning.md`.

### Create an MCP run config (tool stands in for model)
- **UI:** cross-area `/tools/[p]/add_tool_to_task` (pick task, optional name, "make default") — not on Optimize pages; MCP configs display in Optimize with type "MCP".
- **API:** `GET /api/projects/{project_id}/tasks_compatible_with_tool?tool_id=` (chat ✓, allow) then `POST /api/projects/{project_id}/tasks/{task_id}/mcp_run_config` (app.desktop.studio_server.run_config_api; chat ✓, allow), optionally `PATCH …/tasks/{task_id}` default (approval).
- **Inputs:** `{tool_id (mcp::local|remote::…), name?, description?, provenance?}`; name default `"MCP <tool_name> - <memorable>"`.
- **Effects:** loads the tool's schemas live from the MCP server; validates task input/output schema compatibility (plaintext task ⇒ tool has exactly one string field); 400 on mismatch; writes run config with schema snapshots.
- **Skill coverage:** `references/knowledge/tools.md`; API docs.

### Create a task from an MCP tool
- **UI:** cross-area `/tools/[p]/create_task_from_tool?tool_id=`.
- **API:** `POST /api/projects/{project_id}/create_task_from_tool` (app.desktop.studio_server.run_config_api). MCP: chat ✓. Assistant: allow.
- **Inputs:** `{tool_id, task_name, instruction (min 1), provenance? (derived_from_ids must be empty)}`.
- **Effects:** creates task (schemas from tool), an MCP run config, and sets it as `default_run_config_id`; rolls back files on failure.
- **Skill coverage:** `references/knowledge/tools.md`.

### Check a run config for smells (no UI)
- **UI:** none.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/smell_check` (app.desktop.studio_server.smell_check_api). MCP: chat ✓. Assistant: allow.
- **Effects:** read-only, no tool sessions or model calls; reports configuration smells (long prompt >200k chars, long tool/skill descriptions, >40 tools, >20 skills, small skill bodies, model older than 8 months, …) with thresholds and sources (`libs/server/kiln_server/smell_checks.py`); unreadable tools listed in `unread_tools`.
- **Skill coverage:** API doc + `using_kiln_from_chat.md`; `references/improving_agents/smells/` explain each smell.

### Get eval detectability for a run config (no UI)
- **UI:** none.
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_detectability?eval_ids=…` (app.desktop.studio_server.eval_api). MCP: chat ✓. Assistant: allow. eval_data: numbers.
- **Inputs:** repeatable `eval_ids` (default: unarchived evals).
- **Effects:** read-only stats from stored train rows (room, fewest_wins, interval_wins, val estimates at 95%).
- **Skill coverage:** API doc + `using_kiln_from_chat.md`; `experiment_costing.md`.

### Get the agent overview (no UI)
- **UI:** none (the in-app assistant uses page `agentInfo`, not this).
- **API:** `GET /api/projects/{project_id}/tasks/{task_id}/agent_overview` (app.desktop.studio_server.agent_api). MCP: chat ✓. Assistant: allow.
- **Effects:** read-only compact snapshot: project, task (instruction truncated to 70 words, schemas, default_run_config_id), dataset counts, docs, search tools, prompts (capped, with generator count), specs, evals, tool servers, run configs (starred always included, capped to 5), fine-tune count, skills, connected providers.
- **Skill coverage:** `project_status.md`, `diagnose_an_agent.md`, `model_work.md`, others.

### Plan a synthetic batch with Copilot
- **UI:** cross-area: spec builder (`/specs/[p]/[t]/builder`) and Kiln Pro synth (`/generate/[p]/[t]/synth_kiln_pro.svelte`).
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/copilot/batch_plan` (app.desktop.studio_server.batch_plan_api). MCP: chat ✓. Assistant: approval("Plan a synthetic batch with Copilot?").
- **Inputs:** `{guidance: str = "", count: int 1–200 (NUM_CASES_MAX), data_guide: str|null}`. Task prompt/schemas derived server-side: the default run config's rendered prompt, else `task.instruction` (`data_gen_api.py:_resolve_task_runtime_prompt`).
- **Effects:** remote call to Kiln server (requires connected Kiln Copilot key; no write lock, writes nothing). Returns `{prompts: [count], summary}`.
- **Preconditions:** Kiln Copilot API key connected.
- **Skill coverage:** API doc `post_api_projects_project_id_tasks_task_id_copilot_batch_plan.md` only (note: `client_guidance/harness_tuner/batch_plan.md` is the tuner's wave planner, unrelated).

### Archive a tuner-owned config (tuner-internal)
- **UI:** none.
- **API:** `POST /api/projects/{project_id}/tasks/{task_id}/archive_tuner_config` (app.desktop.studio_server.run_config_api). MCP: ✗ (not exposed; roles []). Assistant: deny.
- **Inputs:** `{config_id, quarantine_digest (64 hex), eval_id?, probe_sessions?}`.
- **Effects:** deletes a tuner probe run config (or noise-judge eval config) whose files match a quarantine digest, only if unreferenced (`libs/server/kiln_server/tuner_config_archive.py`); 409 otherwise. Called by the tuner orchestrator over plain HTTP.
- **Agent notes:** this is the only code path that removes a run config; there is no general run-config delete/archive.
- **Skill coverage:** none (intentionally).

### Launch Kiln Harness Tuner
- **UI:** none — no button, link or page in the web UI references the tuner (grep of `app/web_ui/src` for "tuner" finds nothing). The Optimize home has no tuner entry point; the tuner's results surface in the UI only as run configs (with `provenance` notes/origin "agent"), the Experiment Lineage graph and the Compare page.
- **API:** the tuner is a CLI (`app/harness-tuner/`) that drives Kiln over the REST API with role-scoped MCP connections (`tuner_build`, `tuner_plan`, `tuner_review`, `tuner_val`) plus direct HTTP for `archive_tuner_config`.
- **How launched:** `uv run harness-tuner` from the Kiln repo root; `uv tool install harness-tuner` then `harness-tuner` (or `uvx harness-tuner`); a desktop build also accepts `Kiln harness-tuner <flags>` (`app/desktop/desktop.py`). `--demo-project` copies and tunes a bundled moderation task. Guided interactive start, or `--no-interaction`.
- **Levers exposed to the user (flags, `app/harness-tuner/docs/cli.md`):** target (`--project-id`, `--task-id`, `--project-path`, `--kiln-host`); objective `--objective quality|speed|cost`; model scope `--models keep|any` or `--model-policy <json>`; restrictions `--providers`, `--model-weights open|closed`, `--exclude-model-families`, `--zero-data-retention`, `--lock-tool` (repeatable), `--no-restrictions`; steering `--guidance`, `--ask-owner`, `--use-train-labels-for-open-questions`; limits `--budget-usd` (default 50), `--timeout-mins` (default 720); agent CLI `--agent-cli "claude -p"|"codex exec"|"opencode run"`, `--agent-model ROLE=MODEL`, `--agent-effort ROLE=EFFORT`, `--max-concurrent-agents`, `--max-turns`; measurement `--max-concurrent-evals`, `--coverage-floor`, `--gate-agent auto|always`, `--min-effect`, `--allow-underpowered`, `--noise-check N`; opt-outs `--no-recon`, `--no-baseline-audit`, `--no-design-review`, `--reference-check warn|refuse|off`, `--skip-model-preflight`; display `--no-progress`.
- **Effects:** starts from the task's default run config as baseline; creates many run configs, prompts, skills, code tools, sub-agent tasks and memories in the project; runs paid eval/model calls (task-model spend counted against budget; agent CLI usage on the user's subscription); writes a report to `~/.kiln_ai/harness_tuner/reports/kiln-harness-tuner-<run id>.md`. Does not change the task default run config (setup only reads `default_run_config_id`).
- **Preconditions:** Kiln desktop running at a matching release with tuner MCP roles; task with evals and train/val/test splits; provider keys in Kiln; a signed-in coding-agent CLI.
- **Skill coverage:** `references/client_guidance/harness_tuner/*` (procedures for the tuner's own agents, not for launching it). No skill doc tells a chat agent how to launch or configure the tuner.

## API routes with no UI

| Route | What it does | MCP |
|---|---|---|
| `POST /api/projects/{project_id}/tasks/{task_id}/build_prompt_with_examples` | Render default-run-config prompt (or instruction) + caller examples, few-shot format; no save | chat ✓ (allow) |
| `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/smell_check` | Configuration smell detections for a run config | chat ✓ (allow) |
| `GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_detectability` | What each eval can detect for this baseline, from train rows | chat ✓ (allow) |
| `GET /api/projects/{project_id}/tasks/{task_id}/agent_overview` | Token-efficient task snapshot for agents | chat ✓ (allow) |
| `POST /api/projects/{project_id}/tasks/{task_id}/archive_tuner_config` | Remove a quarantined tuner probe/noise config | ✗ (roles []; deny) |
| `PATCH …/run_configs/{run_config_id}` with `prompt_name` | Rename a run config's embedded frozen prompt (route has UI; this field does not) | chat ✓ (approval) |
| `POST …/prompts` with `description` / `provenance.notes` / `origin:"agent"` | Fields the UI never sends at creation | chat ✓ (allow) |
| `POST …/run_configs` with `description` / `provenance.notes` | Run-config description and notes are API-only | chat ✓ (allow) |

(`GET …/run_configs/eval_scores`, `GET …/run_configs/{id}/eval_scores`, `POST …/mcp_run_config`, `GET /api/projects/{project_id}/tasks_compatible_with_tool`, `POST /api/projects/{project_id}/create_task_from_tool`, `POST …/copilot/batch_plan` have UI, but in other areas.)

## Gaps for agent parity

- [NO-API] No run-config delete or archive exists at all (no `archived` field on `TaskRunConfig`, no DELETE route); UI has none either. Only the tuner-internal `archive_tuner_config` can remove one. Prompts can only be hard-deleted (no archive/hide). If "archive run config" is expected as a capability, it is missing on both sides.
- [NO-API] No single-object GET for a prompt or a run config: UI and agents must list and filter (`GET …/prompts`, `GET …/run_configs`).
- [NO-API] Experiment lineage graph and per-edge diffs (change kinds prompt/tools/skills/model/settings/copy, "parent_deleted") are computed only in `app/web_ui/src/lib/utils/lineage/*.ts`; no endpoint returns lineage.
- [UI-LOGIC] Prompt-generator snapshot flow: UI creates a saved prompt from a generator by `GET gen_prompt/{gen}` → user edit → `POST /prompts` with `generator_id`; agents must replicate (or reference the generator directly in a run config, which freezes server-side).
- [UI-LOGIC] Clone provenance rules: prompts — `derived_from_ids` only when source is `id::` (stripped), else `generator_id = <source prompt id>`; run configs — `derived_from_ids: [source]` except `finetune_run_config::` sources. Origin always `"human"` from UI (agents should set `"agent"` when autonomous).
- [UI-LOGIC] Run-config defaults injected by UI: memorable name; `simple_prompt_builder`; temperature/top_p 1.0; `structured_output_mode` = model's tested default from `/api/available_models` when the task has an output schema, else `"default"`; `thinking_level` = model's `default_thinking_level`; `tools_config` always an object. Server applies none of the model-derived defaults (it requires `structured_output_mode`, defaults thinking to null).
- [UI-LOGIC] Model capability filtering (function calling with tools/skills, structured output with schemas, `task_filter`, deprecated) is client-side only; the API accepts any (model, provider) pair and any thinking level string.
- [UI-LOGIC] Fine-tune selection: choosing `kiln_fine_tune/<nested id>` auto-loads `model_specific_run_config` and forces `fine_tune_prompt::<nested id>`; agents must construct these ids themselves.
- [UI-LOGIC] Prompt-generator availability gating (rated / repaired runs via `runs_summaries`) and the hard-coded generator list in `lib/prompt_generators.ts` (which omits Basic) are UI-only; API never refuses.
- [UI-LOGIC] "Set as Base Prompt" is a sessionStorage hand-off + manual Save; it copies prompt text only, not CoT.
- [UI-LOGIC] Display names (prompt name for a run config, frozen-prompt owner when reused, tool vs skill split by `kiln_tool::skill::`) are resolved client-side.
- [NOT-MCP] `POST …/archive_tuner_config` (roles []) — intentionally tuner-only.
- [NOT-MCP] (partial) `GET …/run_configs/{id}/eval_scores` and `…/run_configs/eval_scores` default to `split=test`, which the chat role refuses (403). Agents must pass `split=train|val`; the UI's Compare view shows test numbers that a chat agent cannot read. [HUMAN-ONLY?]
- [NO-SKILL] Frozen-prompt reuse/dedupe on run-config create (prompt_id may be rewritten to another config's `task_run_config::…`, and that config's `prompt` is then null) is undocumented in the skill.
- [NO-SKILL] Deleting a saved prompt breaks run configs that reference it by `id::`; no skill doc warns about this or about the absence of a reference check.
- [NO-SKILL] PATCH prompt replaces `description` (omit ⇒ cleared) — not called out.
- [NO-SKILL] Prompt cloning with provenance, "Set as base prompt", and the full generator list (7 ids incl. repairs and CoT variants) are not in a knowledge file (`prompt_rewrite.md` lists only two builders and says prompt pages "do not work as direct links", which looks stale given URL-scoped loading).
- [NO-SKILL] `PATCH …/run_configs/{id}` `prompt_name`, and the 400 on fine-tune run configs for any PATCH (rename/star), are not documented in a knowledge file.
- [NO-SKILL] Experiment Lineage diff semantics (what counts as a model/prompt/settings change) are not documented for agents.
- [NO-SKILL] Harness Tuner launch and flags: no skill doc lets a chat agent start or configure a tuner run (only the tuner's own agent procedures exist under `client_guidance/harness_tuner/`). [HUMAN-ONLY?] Launching is a local CLI with paid spend and coding-agent subscription use.
- [NO-SKILL] `POST …/copilot/batch_plan` has only its API doc; no knowledge file.
- [NO-API] Harness Tuner has no UI or API entry point (no Optimize-page button, no "start tuning" route); it is CLI-only. [HUMAN-ONLY?]
- [HUMAN-ONLY?] `DELETE …/prompts/{prompt_id}` is Assistant: deny (but chat ✓ over MCP).
- [HUMAN-ONLY?] Setting the default run config, editing the base instruction, renaming/starring run configs and editing prompts all require Assistant approval (`PATCH` task / run_config / prompt).

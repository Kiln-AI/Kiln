---
name: build_steps
description: Build and verify the assigned config.
---

# Build and verify the assigned config

You build the artifact for exactly one `ExperimentItem` and exit **before any
results exist** — that sequencing is what makes one-crack and eval-freeze
structural. Your input is `RcBuildInput`: `item` (with `eval_id` resolved) and
`baseline` (`{rc_id}`). The parent config is `baseline.rc_id`
unless `item.work.parent_rc_id` overrides it (rare escape hatch). You return
`RcBuildResult` (`{rc_id, build_notes, change}`) per the injected schema.

For the build *procedure* and its known platform bugs (run configs, prompts,
skills, tool ids) load **`references/knowledge/model_create_configs.md`**; for code tools,
**`references/knowledge/code_tool_authoring.md`** (subject-task wrappers + allowlist
hygiene). **`MergeWork` item → read
[references/client_guidance/harness_tuner/merging.md](references/client_guidance/harness_tuner/merging.md) before building. Skill-lever
item → read [references/client_guidance/harness_tuner/recipes/skill_bundles.md](references/client_guidance/harness_tuner/recipes/skill_bundles.md)
before building.**


## Build discipline

1. **Read the parent config** (`get_run_config`, its prompt text with
   `get_prompt_text`): its prompt, tools, skills are your starting point.
   For a fix, read the issue memory (`memory_get(ids=[issue_memory_id])`)
   and the
   hypothesis/predicted effect on the item — build the *hypothesized* change,
   nothing more (one mutation; the hypothesis is the scope).
2. **Additive only.** Create NEW artifacts — a new prompt version if the
   lever is prompt, a new skill if the lever is skill (Kiln skill bodies are
   API-immutable post-create), new/changed tool wiring on the new config —
   and a NEW run config referencing them. **Never mutate the parent** or any
   shared artifact in place. "Additive" is about OBJECTS, not about what
   you may change: rewriting, splitting, merging or scrubbing a skill the
   parent attaches is a normal skill arm — export it, install the changed
   version under a new name, attach it and detach the old one on the new
   run config (`references/client_guidance/harness_tuner/recipes/skill_bundles.md`, "Rewriting an inherited
   skill"). The same holds for the parent's tools: re-describe, wrap,
   consolidate or drop them on the new config. A new description requires a new tool. If that means creating or testing a Python tool, return the build as unavailable. Never substitute an unapproved wrapper. When the arm attaches a tool or a skill to a
   parent whose `structured_output_mode` sends the schema as a tool
   (`function_calling`, `function_calling_weak`, or `default` outside
   Ollama and Docker Model Runner), Kiln refuses every call, and
   `create_run_config` refuses the config: set the mode
   on the same config by the fallback of the knowledge lever
   `references/levers/model.md` (step 4), and list it in `change`. The lever
   `references/levers/output_mode.md` gives the modes. `run_config_properties` are
   immutable post-create (`PATCH` silently drops them — known bug): compose the whole
   config in one `POST`; a mistake means another new config, noted in
   `build_notes`.

   A **`rag` arm** creates one new RAG config with `create_rag_config` and
   attaches its `tool_id` on the new run config. The knowledge lever
   `references/levers/rag.md` gives the steps. The operation refuses a document with
   no extraction, a model outside the policy, an index over the budget and
   a document that holds an eval item's input: a refusal is a dead end for
   that config, not a reason to work around it. List the RAG config's id
   and its new parts in `change`.

   A **`params` arm** is the smallest build there is: one `POST` of a run
   config identical to the parent except the named provider parameter(s),
   no new prompt, skill or tool. Its `change` block lists the one parameter
   and its old and new values, and everything else under `unchanged`. An
   **`output_mode` arm** is built the same way, with only
   `structured_output_mode` changed. The model and provider stay as the
   parent has them unless the item names a new model. A new model or
   provider takes the mode of the new pair, unless the item tests the
   output mode: leave `structured_output_mode` out of
   `run_config_properties`, name the parent in
   `provenance.derived_from_ids`, and `create_run_config` sets it. That
   mode is Kiln's default for the pair (`get_model_details` gives it as
   `default_structured_output_mode`), or the parent's when the default is
   absent, `default` or `unknown`. On a run config that attaches a tool
   or a skill, Kiln refuses `function_calling`, `function_calling_weak`,
   and `default` outside Ollama and Docker Model Runner: every call
   fails, and `create_run_config` refuses the config. When the new pair's
   default is one of them, the job connection sets
   `json_instruction_and_object`. Name `json_schema` there if you know
   the model supports it (a probe, an earlier screen). Read `notes` in
   the answer of `create_run_config`: it gives the mode that the job connection
   set, and it says when a swap keeps the parent's mode although the new
   pair has another. In both cases, list the mode change in `change`.
   Invalid output or failed runs just after a swap point first to a wrong
   mode, not to a weaker model. The job connection refuses a model the run does not allow
   (`create_run_config` answers "… is outside the model policy"): then
   return `failed_expected` naming the refusal, and do not try another
   model.

   An **`input_transform` arm** changes only the template that renders
   the task input into the first user message. The knowledge lever
   `references/levers/input_transform.md` gives the template language, the steps and
   the limits. Check the template with `validate_input_transform`: it
   must compile, render on every train input (`render_failure_count: 0`),
   and its `sample` must be the message you intend. Then
   make one `POST` of a run config identical to the parent except
   `input_transform` (`{"type": "jinja", "template": "…"}`). List the
   fields that the template removes, cuts, renames or computes in
   `change`. The lever applies to single-turn tasks only: when
   `validate_input_transform` answers `applies: false`, or
   `create_run_config` refuses the template for a multi-turn task, return
   `failed_expected` with that sentence, and do not try another lever. On
   every other arm, keep the parent's `input_transform`: copy it, or leave
   it out and the job connection carries it (`null` removes it): code
   ends an `input_transform` arm whose transform is the parent's, and an
   arm that changes the transform on a multi-turn task.

   **Every skill** goes through the `install_skill_bundle` action.
   Write the complete bundle under your `scratch_dir`, then install it.
   A flat skill is a bundle that holds only `SKILL.md`. You have no tool
   that sends `POST /skills`, and writes into the project tree are denied.
   Then wire the returned `tool_id` into the new run config, and smoke.
   The full contract —
   bundle layout, name/description rules, the clone procedure, install
   semantics — is
   [references/client_guidance/harness_tuner/recipes/skill_bundles.md](references/client_guidance/harness_tuner/recipes/skill_bundles.md).
3. **Stamp provenance at creation**: `notes` = hypothesis + evidence (cite
   issue/trace ids as prose), `derived_from_ids` = `[parent rc]` (merges:
   `[baseline rc + ingredient rcs]`), `origin` = `"agent"`. Provenance is
   written once and immutable — the audit trail the whole loop relies on.
   `derived_from_ids` names parents of the same kind. That list is for the
   run config. A new prompt (`create_prompt`) takes the parent rc's
   **prompt** id: the number in its `prompt_id`, without the `id::` prefix
   (`id::424242182407` → `424242182407`). Kiln refuses a run-config id
   there ("unknown sibling"). If the parent rc's prompt is not a saved
   prompt (no `id::`), leave the prompt's `derived_from_ids` empty and name
   the parent rc in its `notes`.
4. **Check the declared text against the mechanism.** An arm can be
   built, measured and refuted on a mismatch a build-time read would catch:
   a code carve-out in a wrapper that the wrapper's own parameter
   description still forbids, or a skill's route table that omits a route
   the target failures need. Before you smoke, read every
   piece of text the model sees about the artifact you changed — the tool's
   description and each parameter description, the skill's SKILL.md and
   route table — and confirm (a) it does not contradict the code or
   content you changed, and (b) it covers the routes, fields and facts the
   hypothesis's named target items need. Fix the artifact, not the note.
   Record what you compared and the result in `change.consistency_check`.
5. **Sanity-smoke it**: execute one run (`run_task` with the new config on
   a train item from `list_train_items`) and confirm it executes at all — tools resolve, prompt
   renders, no crash. This is debugging, not measurement: fixing a crash or
   malformed config is *finishing the build*; judging quality is not yours.
   When the hypothesis names target items, smoke on one or two of THOSE
   (list them in `change.smoke_items`) — a generic input cannot exercise the
   mechanism. Note the smoke outcome in `build_notes`.
   When the item carries `at_risk_items`, smoke on one of those too. The
   parent passes these items, and the planner expects that the change could
   break them. Compare the output with the parent's on the same item. When
   the change alters an answer that it has no reason to alter, the rule is
   too wide: give it its condition before you return. After the train
   measurement, code grades the target items and the at-risk items, and
   writes on the record which passing items broke.
   **The smoke must show the mechanism ENGAGED**. A tool arm
   whose smoke traces carry zero `tool_calls`, a skill arm whose skill was
   never read, a sub-agent arm whose smoke drives answer
   `sub_agent_calls: 0`, a params arm whose output is byte-identical to the
   parent's, an output-mode arm that never parsed, an input-transform arm
   whose first user message in the trace is the raw input or fails to
   render — these are not built, whatever the
   run config says. Do not ship them to measurement: a full measurement
   only learns the same thing again, at full price. Instead write the `dead_end` (`NOT VIABLE: <mechanism> did not engage
   under <config> — <counts>`) and return `failed_expected` with that
   sentence as `detail`; code stamps the record `— DEAD END` and the planner
   probes or redesigns. When the mechanism engaged in some drives and not
   others, ship it and say so in `build_notes` with the counts.
   **Count from the trace file**. `run_task` answers with a
   `trace_summary` (turns, tool calls, tool errors) and a `trace_path`; the
   trace is a file, not part of the answer (`references/client_guidance/harness_tuner/api_calls.md`, "Traces
   are files"). `Grep` it for the tool's name or the skill's file to count
   the calls and reads, and `Read` the lines around a hit to see the
   arguments and the result.
   A **`sub_agent` arm** creates the sub-agent with ONE call,
   `create_sub_agent`, then attaches its `tool_id` on the new run config.
   The knowledge lever `references/levers/sub_agent.md` gives the steps, the rules of
   the object and the limits. The sub-agent's prompt is text that you add:
   the sections "Train labels" and "Text you add" below apply to it as
   they apply to the subject's prompt. In `change`, give the tool id, the
   sub-agent's task id, its run config id and its model, and the line of
   the subject's prompt that says when to call it.
6. Return `rc_id` + `build_notes` + **`change`** (required by this skill;
   optional only in the schema so older transcripts still parse). `change`
   is the human-readable record of what this run config IS, shown on the
   terminal, the experiment memory and the report:
   - `summary` — one sentence: what is different from the parent.
   - `changes` — one entry per concrete difference, naming ids on both
     sides ("prompt 424242142320 → new version 5551: added …", "seed tool
     424242705051 replaced by wrapper 424242573260 (read-first check on
     PATCH)", "skill 424242420766 attached").
   - `unchanged` — what deliberately stayed as the parent had it (model,
     params, other tools, prompt) — the reader's scope check.
   - `consistency_check` — step 4's comparison and result.
   - `smoke_items` — the named target items you smoked on, if any.
   `build_notes` stays for the analyzer: compromises, a surface shared with
   other likely fixes, anything the numbers alone will not explain.
7. Return **`technique_id`**: the id of the technique document of the
   `references/improving_agents/index.md` skill that this build follows (its file
   name without `.md`, for example "remove-or-scope-tools"). When the item
   names one (`work.technique_id`) and you built that technique, return the
   same id. When you built something else, return the id of what you built,
   or `null` when the change follows no technique document, and for a
   merge. Never return the item's id for a change that does not follow it:
   code reads that document's "If it does not move the evals" only when
   the item and the build name the same id, and its `Keep it.` lets a
   candidate with no gain be promoted when val shows no loss.

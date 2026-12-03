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

1. **Read the parent config** (the run-config list filtered to the parent ID, its prompt text with
   the prompt rendering route): its prompt, tools, skills are your starting point.
   For a fix, read the issue memory (the memory by-ID route with `ids=[issue_memory_id]`)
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
   version with the name the subject prompt uses, attach it and detach the old one on the new
   run config (`references/client_guidance/harness_tuner/recipes/skill_bundles.md`, "Rewriting an inherited
   skill"). The same holds for the parent's tools: re-describe, wrap,
   consolidate or drop them on the new config. Check whether a description change requires a new tool. For a pure Python function, follow `references/client_guidance/harness_tuner/recipes/python_tools.md`. When the arm attaches a tool or a skill to a
   parent whose `structured_output_mode` sends the schema as a tool
   (`function_calling`, `function_calling_weak`, or `default` outside
   Ollama and Docker Model Runner), Kiln refuses every call, and
   the create-run-config endpoint refuses the config: set the mode
   on the same config by the fallback of the knowledge lever
   `references/levers/model.md` (step 4), and list it in `change`. The lever
   `references/levers/output_mode.md` gives the modes. `run_config_properties` are
   immutable post-create (`PATCH` silently drops them — known bug): compose the whole
   config in one `POST`; a mistake means another new config, noted in
   `build_notes`.

A retrieval arm can attach an available retrieval tool with a verified corpus. For a new retrieval config or sub-agent read `references/client_guidance/harness_tuner/recipes/build_workflows.md`. A parameter or output-mode arm changes only the named property. On a model swap, read the provider's model details, choose the output mode explicitly, and keep the model policy. For unrelated changes, copy the parent's input transform. Preview a changed input template on the frozen train inputs before creating the candidate. Follow `references/client_guidance/harness_tuner/recipes/skill_bundles.md` to create a skill from text files.

3. **Stamp provenance at creation**: `notes` = hypothesis + evidence (cite
   issue/trace ids as prose), `derived_from_ids` = `[parent rc]` (merges:
   `[baseline rc + ingredient rcs]`), `origin` = `"agent"`. Provenance is
   written once and immutable — the audit trail the whole loop relies on.
   `derived_from_ids` names parents of the same kind. That list is for the
   run config. A new prompt (the create-prompt endpoint) takes the parent rc's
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
5. **Sanity-smoke the candidate.** Use `references/client_guidance/harness_tuner/recipes/train_evidence.md` to start a drive-only train job and keep the returned ID. Inspect the saved result and trace for the mechanism the hypothesis names. Count the relevant tool calls, resources actually read or output-shape evidence, and cite the train item and run IDs. Identify missing traces or unavailable usage. The trusted tuner owns full measurements.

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

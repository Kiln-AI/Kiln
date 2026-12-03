---
title: Skills
description: Skill bundles that a run config attaches as tools - a new skill, a new version of an inherited skill, or a skill attached or dropped on a new run config.
reviewed: 2026-12-02
api_docs:
  - references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id_files.md
  - references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id_files_path.md
  - references/knowledge/api_docs/post_api_projects_project_id_skills_from_folder.md
  - references/knowledge/api_docs/post_api_projects_project_id_skills_from_bundle.md
  - references/knowledge/api_docs/get_api_projects_project_id_skills.md
  - references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id.md
  - references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id_content.md
  - references/knowledge/api_docs/post_api_projects_project_id_skills.md
  - references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md
  - references/knowledge/api_docs/patch_api_projects_project_id_skills_skill_id.md
---

# Skills

## What it is

A skill is a document that the agent loads when it decides to. It has three
tiers, and each tier costs context only when the agent reaches it:

1. The **description**, in the tool list of every call while the skill is
   attached, opened or not. It decides whether the agent opens the skill.
2. The **`SKILL.md` body**, which loads when the agent opens the skill.
3. The **`references/` files**, each loaded on its own when the agent asks
   for it by path.

A run config attaches a skill as a tool, with the id
`kiln_tool::skill::<skill_id>` in `tools_config.tools`. Everything that the
baseline attaches is part of what you can change, the inherited
skills too.

## How to change it

- **Read** the skills:
  `references/knowledge/api_docs/get_api_projects_project_id_skills.md`,
  `references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id.md`,
  and
  `references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id_content.md`
  for the `SKILL.md` of one skill.
- **Read the files of one skill.** List their paths with
  `references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id_files.md`.
  Read each file as text with
  `references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id_files_path.md`.
- **Create a skill.** Submit UTF-8 files in `files` with their relative paths, including `SKILL.md`, plus optional provenance. Read `references/knowledge/api_docs/post_api_projects_project_id_skills_from_bundle.md`. The owner or an authorized chat client can also import a folder already on the Kiln machine using `references/knowledge/api_docs/post_api_projects_project_id_skills_from_folder.md`. Attach the returned `tool_id`.
- **Create a new version.** Read the old files, edit a copy in a new folder,
  and create it with the old skill ID in `provenance.derived_from_ids`. A new
  version commonly keeps the name so prompts can still refer to it. Attach its
  tool ID in place of the old one on the new run config.
- **Attach or drop** a skill: create a new run config with
  `references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md`,
  with the changed `tools_config.tools`.
- **A skill that was never attached** and is not needed can be archived with
  `references/knowledge/api_docs/patch_api_projects_project_id_skills_skill_id.md`.

Rules of the object:

- **Skills are immutable.** Each change creates a new version with its own ID.
- A refused folder creates no skill. For a folder with a regular `SKILL.md`,
  the response lists the validation problems together.

## Limits

- A name has at most 64 characters, lower case with `-`. The description has
  1 to 1,024 characters.
- At most 4 MiB per file and 25 MiB per folder. Use UTF-8 text in `SKILL.md`,
  `references/` and `assets/`. Use ordinary files and folders without links.
- No value from a train item goes into a skill (the leak rules of
  `references/knowledge/train_val_test.md`). Code compares each new
  version with the version that it replaces, and searches it for copies of
  train content.
- Whether a model opens a skill depends on the model. A quick check can answer
  it for this model before a skill experiment is measured.
- When the parent's output mode sends the schema as a tool
  (`function_calling`, `function_calling_weak`, or `default` outside Ollama
  and Docker Model Runner), Kiln refuses every call once a tool or a skill
  is attached. Set the mode on the same run config by the fallback of
  [model](references/levers/model.md), step 4, and list it in `change`. The lever
  [output_mode](references/levers/output_mode.md) gives the modes.

## See also

- `references/knowledge/adding_skills.md`: the skill endpoints, the name
  limits, and how to attach a skill to a run config.
- In a chat with a user:
  `references/client_guidance/chat/running_an_experiment_from_chat.md`.

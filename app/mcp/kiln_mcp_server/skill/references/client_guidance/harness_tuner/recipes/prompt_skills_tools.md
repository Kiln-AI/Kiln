---
name: prompt_skills_tools
description: Create a prompt or change the attached skills and tools.
---

# Create a prompt or change the attached skills and tools

## prompt

Read the mechanism in `references/levers/prompt.md`.

1. Read the prompt that the parent run config runs with:
   the run-config list filtered to the parent ID gives the `prompt_id` and the frozen prompt, and
   the prompt rendering route gives the text that a prompt id renders.
   the prompt list lists the task's saved prompts.
2. Write the new text. Start from the parent's text and change only what
   the experiment's hypothesis names.
3. Save it as a new prompt with the create-prompt endpoint (`name`, `prompt`, and
   `chain_of_thought_instructions` when the parent has them).
4. Create a new run config with the create-run-config endpoint. Copy every property of
   the parent, and set `prompt_id` to the new prompt (`id::<id>`).

Rules of the object:

- **A saved prompt is not changed in place.** A new text is a new prompt.
- **The properties of a run config are fixed when it is created.** A
  mistake means another new run config.
- **A prompt generator is frozen into the run config** when the config is
  created, so a config never follows a later change to a generator.

## Limits

- No value from a train item goes into the prompt: no item id, number,
  sentence or expected value. Code searches each build for copies before it
  measures the build.
- No text copied from an eval or its judge. The judge-copy check refuses it.
- The prompt is in the context of every call, so each line costs tokens on
  every item. A long prompt has its own smell:
  [very long prompt](references/improving_agents/smells/very-long-prompt.md).
- The input transform (`input_transform`) is not part of this lever. It
  is the template that turns the task input into the first user message,
  and it has its own lever: [input_transform](references/levers/input_transform.md). On a
  prompt change, copy it as the parent has it.

## skill

Read the mechanism in `references/levers/skill.md`.

- **Read** the skills: the skill list, the skill-metadata route, and the skill-content route
  for the `SKILL.md` of one skill.
- **Create or fork a skill** following `references/client_guidance/harness_tuner/recipes/skill_bundles.md`. Read an inherited skill's files, create a new version with provenance, then attach its tool ID on the new run config.

- **Attach or drop** a skill: create a new run config with
  the create-run-config endpoint, with the changed `tools_config.tools`.
- **A skill that was never attached** and is not needed can be archived
  with the skill update route.

Rules of the object:

- **A skill is immutable after install.** A change is a new version with a
  new immutable ID. Keep the existing name when the subject prompt uses it and swap the attached ID on the new config.
- **The install is atomic.** A refused bundle writes nothing, and the
  refusal lists every problem at once.

## Limits

- A name has at most 64 characters, lower case with `-`. The description has
  1 to 1,024 characters.
- At most 512 KB for one file, and 2 MB for one bundle. Text files only in
  `references/`.
- No value from a train item goes into a skill. Code compares each new
  version with the version that it replaces, and searches it for copies of
  train content.
- Whether a model opens a skill depends on the model. A probe can answer it
  for this model before a skill arm is measured.
- When the parent's output mode sends the schema as a tool
  (`function_calling`, `function_calling_weak`, or `default` outside Ollama
  and Docker Model Runner), Kiln refuses every call once a tool or a skill
  is attached. Set the mode on the same run config by the fallback of
  [model](references/levers/model.md), step 4, and list it in `change`. The lever
  [output_mode](references/levers/output_mode.md) gives the modes.

## tool_config

Read the mechanism in `references/levers/tool_config.md`.

1. Read the parent's list: the run-config list filtered to the parent ID gives `tools_config.tools`.
2. Read what can be attached: the available-tools route gives each tool set
   with its `type`, and each tool with its id, name and `function_name`.
   the tool-definition route gives the description and the parameters that
   the model sees. the code-tool list gives the project's code tools.
3. Create a new run config with the create-run-config endpoint. Copy every property
   of the parent, and set the changed `tools_config.tools`.

Rules of the object:

- **The properties of a run config are fixed when it is created.** A new
  list is a new run config.
- **A new description is not this lever.** The description of an attached
  tool cannot change on the run config. A new description is a new tool: a
  clone of a code tool, or a wrapper of any tool. That is the lever
  [new_tool](references/levers/new_tool.md). For a candidate job, use an
  eligible existing tool or skill, or author a pure function using
  `references/client_guidance/harness_tuner/recipes/python_tools.md`.
  Declare each wrapped subject tool in the allowlist.
- **Two tools with one job on one run config** give the model a choice.
  When a new tool replaces an old one, the old id is dropped on the same
  run config.

## Limits

- This lever attaches or drops only what exists. It cannot connect an MCP
  server. Two other levers create what this one can attach: a Kiln task
  tool with the task it calls is the lever [sub_agent](references/levers/sub_agent.md), and a
  RAG config is the lever [rag](references/levers/rag.md).
- The documents of a RAG config are checked for the inputs of eval items:
  the API refuses access to overlapping retrieval evidence, under this lever
  too.
- When a dropped tool is still named in the prompt or in an attached
  skill, the text points at nothing. Code looks for such names after the
  build (the reference check). The build searches the text for the name
  and changes each mention.
- A code tool can call a tool that it lists in its `tool_allowlist` when
  that tool is not attached. To drop a tool from the model's view does not
  remove it from a wrapper.
- Never attach a tool that can reach the Kiln server to the subject task.
  It gives the subject model a channel into the Kiln API.
- When the parent's output mode sends the schema as a tool
  (`function_calling`, `function_calling_weak`, or `default` outside Ollama
  and Docker Model Runner), Kiln refuses every call once a tool or a skill
  is attached. Set the mode on the same run config by the fallback of
  [model](references/levers/model.md), step 4, and list it in `change`. The lever
  [output_mode](references/levers/output_mode.md) gives the modes.

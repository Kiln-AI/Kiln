---
name: model_properties
description: Select and verify model and output properties.
---

# Select and verify model and output properties

## model

Read the mechanism in `references/levers/model.md`.

1. Read what the run allows: `list_models` gives each model with its
   `ready` provider entries: the pairs that the Kiln server offers and the
   run's model policy allows. Each row has the list price, the context
   window, the release date and the tags. `get_model_details` gives one
   model's notes for agents (`agent_notes`), and per provider entry the
   capability flags (tool calls, structured output, vision), the thinking
   levels and `default_structured_output_mode`. `list_providers` gives
   the notes on each provider, for example data retention or routing.
2. Change it in one of two ways:
   - **A screening round**: candidates with `overrides` of `model_name`
     and `model_provider_name`, and a thinking level when the new model
     needs one. Code makes and measures each candidate's run config.
   - **An arm**: the builder makes a new run config with
     `create_run_config`. It copies every property of the parent, changes
     the model and the provider, and leaves the output mode to step 4.
3. A thinking level comes from the new model's own list. A level of the
   old model can be missing on the new one.
4. **The output mode is the new pair's, and code sets it.** A mode is
   chosen for one model and provider: the new provider can refuse the
   parent's mode, or the new model can follow it less well. A screening
   candidate that changes the model or the provider and names no
   `structured_output_mode` takes the mode of the new pair. So does an
   arm, when its `create_run_config` call leaves `structured_output_mode`
   out. The mode of the new pair is the
   `default_structured_output_mode` of step 1. It is the parent's mode
   when step 1 gives none, or the legacy `default` or `unknown`. **On a
   run config that attaches a tool or a skill**, Kiln refuses the modes
   that send the schema as a tool (the lever
   [output_mode](references/levers/output_mode.md)). When the mode would be one of them,
   code sets `json_instruction_and_object`. Name `json_schema` there
   when a probe or an earlier screen shows that the new model supports
   it: step 1 gives only the default mode. The model preflight tests each
   allowed model in the mode that code sets. The one exception is an
   experiment that tests the output mode on the new model: it names the
   mode that it tests, and its hypothesis names both changes. Code keeps
   a named mode. When a swap names the parent's mode and the new pair has
   another, `create_run_config` says so in `notes`. On a task with no
   output schema, the mode has no effect.

Rules of the object:

- **The model policy is checked at create.** `create_run_config` refuses a
  model or a provider that the policy does not allow.
- **The properties of a run config are fixed when it is created.**
- **Code checks that the swap reached the call.** A drive that another
  model or provider served gives the verdict `lever not applied`.
- **Invalid output just after a swap points first to the output mode**,
  not to a weaker model. When a swap stops on invalid output, or every run
  fails, check its mode against step 4 before you record the model as
  refuted: the new pair's default, or the fallback on a run config with
  tools. Code also checks that the mode reached the call (the lever
  [output_mode](references/levers/output_mode.md)).

## Limits

- **The model is a lever only when `allowed_models` lists another
  model.** The owner chooses that list at start-up (`--models keep`,
  `--models any` or a model policy). When the list holds the baseline's
  model alone, the subject model is the environment that the task is tuned
  for, and the planner plans no model swap. Guidance that forbids a model
  change also excludes it.
- The tuner does not start a fine-tune. It can choose one that exists,
  when the policy allows `kiln_fine_tune` and the server lists it. A
  fine-tune can be made for another task, or carry its own prompt and
  output mode: read what it is before you plan it.
- The capability flags, the prices and the notes are Kiln's and
  models.dev's data. They can be missing or wrong for one pair. A probe or
  one drive shows what the pair does on the task.
- `create_run_config` refuses a pair that the policy refuses. Use `ready`
  pairs only: a pair that the server does not offer fails when it runs. A
  good model with the status `not_connected` is a finding for the report:
  the user can connect that provider for the next run.

## params

Read the mechanism in `references/levers/params.md`.

There are two ways.

**A params arm.** The builder makes one run config with
`create_run_config`. It is identical to the parent, except the named
settings. No new prompt, skill or tool. The `change` block of the build
lists each setting with its old and its new value, and everything else
under `unchanged`.

**A screening round.** The planner writes a plan with `screen` set and no
items. Each candidate has `overrides` (`thinking_level`, `temperature`,
`top_p`). Code makes each candidate's run config, measures all of them on
the same items, and gives each one a verdict. No agent builds them. A
survivor becomes an arm with `work.existing_rc_id`, and its judged rows are
used again.

Rules of the object:

- **The thinking levels come from `get_model_details`**: the
  `thinking_levels` of the model's provider entry, lowest first. For a pair
  that the server offers, they are the server's list. A level that is not
  in that list is refused.
- **The properties of a run config are fixed when it is created.** A
  mistake means another new run config.

## Limits

- A provider can accept a setting and not apply it. Code reads the drives
  for two things only: the thinking level, and the model and provider. A
  thinking level with no reasoning in any drive, and output tokens that
  did not move against the parent, gives the verdict `lever not applied`.
  So does a drive that another model or provider served. When no signal
  can show one of these two, the verdict is `lever unverified`. Code does
  not check `temperature` or `top_p`: a change to them gets the verdict
  `applied` with no check.
- A provider can refuse a setting. One failed call shows it.
  `get_model_details` gives `supports_temperature` for each provider entry,
  from models.dev: `false` says that the model does not take a temperature.
- The output mode is not part of this lever. It has its own lever,
  [output_mode](references/levers/output_mode.md).
- A newer Kiln can have `max_output_tokens`, `seed`,
  `frequency_penalty` and `presence_penalty`. They are not levers of the
  tuner yet: a candidate keeps the parent's value, and the job connection refuses
  a change. Kiln has no setting for `top_k`.

## output_mode

Read the mechanism in `references/levers/output_mode.md`.

1. Read the parent's mode: `get_run_config` gives `structured_output_mode`
   in `run_config_properties`.
2. Read the default mode of each model: `get_model_details` gives
   `default_structured_output_mode` for each provider entry. The planner's
   `allowed_models` input does not carry it.
3. Change it in one of three ways:
   - **A screening round**: a candidate with
     `overrides: {"structured_output_mode": "<value>"}`.
   - **A probe**: a `check` probe with the same override answers one
     mechanism question: does every output parse as JSON
     (`count: json_valid`), does the model still call an attached tool
     (`attach: probe_tool`, `count: tool_calls`). A probe can set the
     mode. It cannot set a model, a provider or a setting.
   - **An arm**: the builder makes a new run config with
     `create_run_config`. It copies every property of the parent and
     changes only `structured_output_mode`. The `technique` of the arm is
     `output_mode`.
4. A model swap changes the mode too. The lever [model](references/levers/model.md) gives
   the step.

Rules of the object:

- **A change of the mode is a model-level swap** (`items.SWAP_KEYS`). The
  arm gets judge-free timing drives, and the residual block of the
  parent's failures does not gate it. A screening candidate keeps the
  round's size: under speed and cost, only a model or provider change
  takes the larger count of baseline passes.
- **Code refuses a mode that cannot run.** `create_run_config` and a
  screening round refuse a value that is not in the table, and a mode that
  Kiln refuses with tools (Limits). A screening candidate that changes
  only the mode on a task with no output schema is a dead end.
- **Code checks that the mode reached the call**, on the timing drives of
  a candidate or an arm whose mode differs from its parent's. The mark in
  the trace is a call of the tool `task_response` (the two
  `function_calling` modes), or Kiln's block `# Format Instructions` in
  the system message (`json_instructions`,
  `json_instruction_and_object`). The other modes leave no mark: the proof
  is Kiln's record of the mode on the saved run, which shows that Kiln
  read the mode, not that the provider obeyed it. A drive that records
  another mode, or calls `task_response` in a mode without that tool,
  gives `lever not applied`. A missing mark gives `lever unverified`, and
  the candidate goes on.
- **The check of the result is the output-validity count** (the stop rule
  `invalid_output_rate`): the outputs that do not parse as JSON or do not
  match the schema. By default, one stops a candidate or an arm. In a
  smoke, count the runs that fail with Kiln's schema error too.
- **The properties of a run config are fixed when it is created.**

## Limits

- Kiln's model list gives one default mode for each pair, and no list of
  the modes that the pair supports. One failed call shows a refused mode.
- Under `json_schema`, Kiln removes the number bounds (`minimum`,
  `maximum` and the like) from the schema that it sends. The provider does
  not enforce a range. Kiln checks it only after the call.
- **On a run config with a tool or a skill, Kiln refuses
  `function_calling`, `function_calling_weak`, and `default` outside
  Ollama and Docker Model Runner**. Each sends the schema as a tool. A
  skill counts: Kiln loads it through a tool. Every run would fail.
- Under another mode, the model can call its tools less. The setup
  reconnaissance asks whether the baseline model calls an attached tool
  under its mode, and under `json_instructions` when the mode is
  `json_schema`. In every mode, it asks whether every baseline output
  parses as JSON. The answers are in `probe_results`.
- A fine-tune can carry the mode it was trained with. Read it before you
  change it (the lever [model](references/levers/model.md)).

---
name: model_properties
description: Select and verify model and output properties.
---

# Select and verify model and output properties

## model

Read `references/levers/model.md` and the native catalog in `references/client_guidance/harness_tuner/recipes/catalog.md`. Choose another model only when the supplied policy permits it. Compare provider-specific prices, capability notes and measured latency. Preserve unrelated properties and choose an explicit compatible output mode when the model changes. Confirm the effective pair and observed output in a train smoke.

## Limits

Catalog estimates can differ from measured task spend. For a policy that only permits the baseline model, choose a different lever.

## params

Read the mechanism in `references/levers/params.md`.

There are two ways.

**A params arm.** The builder makes one run config with
the create-run-config endpoint. It is identical to the parent, except the named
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

- **The thinking levels come from the model-details endpoint**: the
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
  the model-details endpoint gives `supports_temperature` for each provider entry,
  from models.dev: `false` says that the model does not take a temperature.
- The output mode is not part of this lever. It has its own lever,
  [output_mode](references/levers/output_mode.md).
- A newer Kiln can have `max_output_tokens`, `seed`,
  `frequency_penalty` and `presence_penalty`. They are not levers of the
  tuner yet: a candidate keeps the parent's value, for comparisons. Kiln has no setting for `top_k`.

## output_mode

Read the mechanism in `references/levers/output_mode.md`.

1. Read the parent's mode: the run-config list filtered to the parent ID gives `structured_output_mode`
   in `run_config_properties`.
2. Read the default mode of each model: the model-details endpoint gives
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
     the create-run-config endpoint. It copies every property of the parent and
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
- **Code refuses a mode that cannot run.** the create-run-config endpoint and a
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

---
name: kiln-harness-tuner-gateway
description: How a Kiln Harness Tuner agent reaches Kiln — the typed gateway operations (mcp__kiln_harness_tuner_gateway__<operation>) its role is given, each with its fields, its answer and an example. Load in any Kiln Harness Tuner agent session before the first Kiln read or write. Covers what "train only" means for every answer, the memory scopes, drives on train items, the models and providers with their prices and status, run configs under the model policy, the eval-build operations, and what to do when an operation is refused.
---

# kiln-harness-tuner-gateway

In a Kiln Harness Tuner session you reach Kiln through **gateway operations** and
nothing else. Each is a typed tool named `mcp__kiln_harness_tuner_gateway__<name>`;
your session has the operations your role needs (table below) and no others.
There is no generic Kiln API tool in a loop session: no `call_kiln_api`, no
HTTP from Bash (the sandbox has no network), no reading the project's files
(the file fence denies them).

**Every answer is train-only.** The gateway answers from records whose item
is in the run's TRAIN set — computed by the loop at start-up from every
eval's own splits — or that this run created on a train item. Anything
else is dropped before you see it: a results list may count `dropped` rows
you never see, and a record that is not provably train is refused ("not
provably a train record"). That answer is final; do not look for it
another way. Answers are the gateway's own shapes: only the fields named
below, never Kiln's raw response.

**A refusal is an answer.** "not available to the <role> role", "outside
the model policy", "the owner locked …", "not a train item", "scope must
be …": say what you needed in what you return, and go on with what you
have.

**The owner's restrictions.** The owner can state restrictions at the
start of the run: the providers, the origin of the models, the data
retention, and the tools that must not change. Code enforces each one, and
no agent can lift one. The restrictions on models are part of the model
policy. A locked tool is a tool id that every run config must keep
attached: `create_run_config` refuses a config that drops or replaces it,
or that attaches a code tool whose `tool_allowlist` names it (a wrapper).
`create_code_tool` refuses such a wrapper, and the archive operations
refuse a locked tool or skill. When a refusal names a restriction, do not
look for another way to the same change: return what you could not do.

## Calling an operation

Arguments are the operation's fields, by name. Examples:

```
mcp__kiln_harness_tuner_gateway__get_train_results(eval_id="424242100001",
    run_config_id="424242100003")
mcp__kiln_harness_tuner_gateway__memory_list(scope="task::424242770014",
    tags=["issue"], limit=50)
mcp__kiln_harness_tuner_gateway__run_task(run_config_id="424242100007",
    item_id="424242500010", tags=["smoke"])
```

A field marked `?` below is optional. An unknown field, a wrong type or a
value out of bounds is refused before Kiln is called.

## Traces are files, and answers are small

No answer is larger than 40,000 characters. Three rules keep each answer
under that cap:

- **A trace is a file, not an answer.** `get_train_results`,
  `get_task_run` and `run_task` write each train trace to a file under the
  run's trace folder (`runs/<run_id>/scratch/traces/`) and give you its
  path (`trace_path`) and a one-line `trace_summary`. Read the file with
  `Grep` and `Read` (with `offset` and `limit` for a line range; under
  OpenCode, `Read` only). Your role
  has an explicit read grant on that folder. You cannot write it; only the
  gateway does.
- **A list comes in pages.** `get_train_results`, `get_train_expected` and
  `get_failure_cards` give one page per call. When `next_offset` is not null, call again with
  `offset=next_offset`. A page also ends early when the next row would take
  the answer over the cap.
- **Any other answer over the cap comes in pieces.** The answer is then
  `{truncated: true, continuation, answer_chars, offset, next_offset,
  part}`: `part` is a piece of the answer's JSON text. Call
  `get_answer_part(continuation=…, offset=next_offset)` until
  `next_offset` is null, and join the pieces. The gateway keeps the last 16
  such answers of your session. A piece never runs the operation again.
  A narrower request (fewer ids, a smaller page) is usually better.

The trace folder:

```
traces/
  <run_config_id>/
    <eval_id>/<item_id>.md       one train result's trace
    _system/<hash>.md            the system prompt and the tool definitions
    _stats.md, _stats.json       counts per item and per tool (cost work)
  task_runs/<task_run_id>.md     a task run's trace (get_task_run, run_task)
  _expected/<item_id>.json       an expected output too large for an answer
```

A trace file starts with a header of `key: value` lines: `item_id`,
`eval_id`, `run_config_id`, `eval_run_id`, `scores`, the cost and latency,
`input_tokens`, `output_tokens`, `cached_tokens`, `assistant_turns`,
`tool_calls`, `tool_errors`, and `system` (the path of its `_system` file).
A `# Judge reason` section follows when the eval row has one, then
`# Input`, `# Output`, and `# Messages`: one block per message, in order,
each starting with a line `## [<n>] <role> …`. An assistant block names its
turn and its usage, and each tool call (`### tool call <name> (id …)`,
then its arguments). A tool result block (`## [<n>] tool result <name> (id
…, <chars> chars)`) holds the result in full, and ends its first line with
`TOOL_ERROR` when Kiln marks the result as an error. The system prompt and
the tool definitions are not repeated in each trace: the trace keeps a
one-line `## [0] system (moved out: …)` marker, and the text is in the
`_system` file, once.

To find a failure: `Grep` for `TOOL_ERROR` (or a tool name, or text from
the expected output) over the run config's folder with line numbers, then
`Read` the trace from a few lines above the hit. For a cost or speed
question, read `_stats.md` first. It lists per item the turns, the tool
calls, the tool errors, the tokens and the cost, and per tool the calls,
errors and result sizes. `_stats.json` has for each item the largest count
of one same call for each tool (`same_call_max`), the largest count of tool
steps in one turn (`max_tool_steps_in_turn`; a step is one model call that
asks for tools) and the skills opened
(`skills_opened`). It has the per-turn tokens
(`turn_usage`) when the stored trace carries them. Its `usage_source` says
whether it does (`per_turn`) or only the run total is known
(`per_run_only`).

## The operations

### Reading the task

| Operation | Fields | Answer |
|---|---|---|
| `ping` | — | `{ok}` — the Kiln server answers (preflight only) |
| `get_task` | — | name, description, instruction, thinking_instruction, requirements, input/output JSON schemas, `turn_mode` (`single_turn` or `multiturn`) |
| `list_run_configs` | — | every run config: id, name, description, model, provider, thinking level, prompt id, tools, properties, and the frozen prompt it runs with (`prompt`) |
| `get_run_config` | `id` | one run config |
| `list_prompts` | — | the task's saved prompts, with their text |
| `get_prompt_text` | `id` | the prompt text a prompt id renders (e.g. `simple_prompt_builder`, `id::…`) |

### Models and providers

The run fetches a model catalogue once, at its start: Kiln's published
model file, joined with models.dev. Every session of the run reads the
same snapshot. The three operations join that snapshot with what the Kiln
server offers now and with the run's model policy.

Each (provider, model) pair has a `status`:

| Status | Meaning |
|---|---|
| `ready` | The Kiln server offers the pair, and the run's model policy allows it. You can make a run config with it. |
| `blocked_by_policy` | The server offers the pair. The model policy refuses it. |
| `not_offered` | The provider is connected in Kiln, but the server does not offer this model on it. |
| `not_connected` | The server offers nothing on this provider. Usually Kiln has no API key for it. |

The status is information. `create_run_config` refuses a pair that the
model policy refuses. Use `ready` pairs only: a pair that the server does
not offer fails when it runs. When a good model is `not_connected`, say so
in your output, so that the report can ask the user to connect that
provider for the next run.

Every answer has `catalog`: `kiln` and `models_dev` (`ok` or
`unavailable`), and `fetched_at`. A source that is `unavailable` gives null
fields. With `kiln: "unavailable"`, the operations list only what the Kiln
server offers. A pair that the catalogue does not have (a fine-tune, a
custom model) is listed with null catalogue fields.

A price is a list price in USD per million tokens, from models.dev. The
price that the loop measures on the task wins over it. Each provider entry
has its own `input_price` and `output_price`. The model has
`median_input_price` and `median_output_price`: the median price across
the providers on models.dev, one price for each provider, without $0
prices. It is null with fewer than three priced providers.

- When one provider's price is far from the median, it can be a price
  error, for example a cheap host on OpenRouter that does not show the
  typical price.
- A $0 price is a free tier with rate limits, not the paid price.

| Operation | Fields | Answer |
|---|---|---|
| `list_models` | `family?`, `provider?`, `tags?` (≤12), `supports_tools?`, `supports_vision?`, `reasoning_model?`, `has_thinking_levels?`, `open_weights?`, `include_not_available?` (default false), `include_deprecated?` (default false), `sort?` (`featured`, `price` or `newest`; default `featured`), `limit?` (≤200, default 50), `offset?` | one row per model: `model`, `display_name`, `family`, `kiln_featured_rank` (Kiln's ranking, 1 first), `tags`, `release_date`, `context_window`, `open_weights`, `reasoning_model`, `has_thinking_levels`, `median_input_price`, `median_output_price`, and `providers` (per entry: `provider`, `status`, `input_price`, `output_price`, `tags`, `deprecated`); plus `catalog` and `total` (the rows after the filters, on every page) |
| `get_model_details` | `model`, `provider?` | everything about one model: the row's fields, `editorial_notes`, `agent_notes` (notes for an agent that chooses or configures the model), `knowledge_cutoff`, `max_output_tokens`, `release_date_estimated`, and per provider entry its status, the four prices (input, output, cache read, cache write), `context_window`, `max_output_tokens`, `tags`, `provider_model_id` (the provider's own id), `supports_tools`, `supports_structured_output`, `supports_vision`, `supports_temperature`, `thinking_levels` (lowest first) and `default_thinking_level`, `default_structured_output_mode`, `kiln_suggested_for`, `untested`, `deprecated` |
| `list_providers` | `include_not_available?` (default false) | per provider: `provider` (Kiln's id), `name`, `status` (`connected` or `not_connected`), `ready_model_count` (the count of `ready` pairs), `tags`, `notes` |

The fields of a model and of its provider entries:

- `reasoning_model`: the model reasons before it answers, also when the
  reasoning is always on (models.dev).
- `has_thinking_levels`: at least one listed provider entry has thinking
  levels that a run config can set (`thinking_level`).
- `untested`: Kiln has not tested this model, usually one a user added.
  The `supports_*` fields do not apply.
- `kiln_suggested_for`: the uses that Kiln suggests the model for:
  `eval_judge`, `synthetic_data`, `document_extraction`, `synthetic_user`.
- `release_date_estimated`: true when the release date came from a match
  on the model's name only.

`list_models` rules:

- Filters are joined with AND. `supports_tools`, `supports_vision`,
  `has_thinking_levels` and `provider` test each provider entry, and
  remove the entries that fail. A row with no entry left is not listed.
  An entry with an unknown value for a filter that tests it does not pass.
- `family`, `open_weights`, `reasoning_model` and `tags` test the row. A
  `tags` filter matches a tag on the model or on one of its listed
  entries. A row with an unknown value does not pass.
- Without `include_not_available`, a row lists its `ready` entries only.
- `featured` is Kiln's rank, then the order of Kiln's file. `price` is the
  model's median input + output price. Without a median, it is the lowest
  `input_price + output_price` of the row's listed entries, without $0
  prices. A `provider` filter does not change this: `price` sorts on the
  model's median, not on the price of that provider. `newest` is the
  release date. A row with no value is last.

`get_model_details` lists every entry of the model, of every status, and
deprecated entries too. For a pair that the server offers, the thinking
levels, the default level and `default_structured_output_mode` are the
server's. Kiln gives one default output mode for a pair. It does not list
the other modes that the pair supports.

Some providers have no models.dev data, so their entries have no price
and no limits. Then:

- Use the model's median price first. Say in your notes that it is a
  median, not the provider's price.
- With no median, call `get_model_details` without `provider`. The answer
  gives every provider entry of the model, also the entries on providers
  that are not connected. The price on another provider of the same model
  is a proxy. It is often close, but it is not the price that you will
  pay. Say in your notes that it is a proxy.
- A local provider (Ollama, Docker Model Runner) has no per-token price.
  Do not use the median or another provider's price as a proxy for it.
  Use the cost that the loop measures.
- The price that the loop measures on the task wins over a listed price,
  over the median and over a proxy.

A model that is in neither the catalogue nor the server's list is
refused.

Examples:

```
mcp__kiln_harness_tuner_gateway__list_models(supports_tools=true,
    sort="price")
mcp__kiln_harness_tuner_gateway__get_model_details(model="<model id>",
    provider="openrouter")
mcp__kiln_harness_tuner_gateway__list_providers(include_not_available=true)
```

### Reading the evals

| Operation | Fields | Answer |
|---|---|---|
| `list_evals` | — | every eval: id, name, description, current config id, output scores, and its TRAIN item count |
| `get_eval` | `id` | one eval |
| `get_eval_config` | `eval_id`, `eval_config_id` | the judge: type, model, properties (its prompt or steps) |
| `list_specs` / `get_spec` | — / `id` | specs: name, definition, priority, status, tags, eval id |
| `get_train_results` | `eval_id`, `run_config_id`, `item_ids?`, `limit?` (≤500, default 100), `offset?` | the run config's stored results on the eval's TRAIN items, one page: per item the scores, cost, latency, `output_preview` (the first 300 characters), `usage_note` when the run may have called a sub-agent (its latency is then null, because the latency of a run leaves the sub-agent's time out; its cost is null too unless the run holds the usage of each sub-agent call), `skipped_reason` when the run was skipped rather than scored, `trace_path` and `trace_summary`; plus `dropped` (rows not provably train), `total`, `next_offset`, `stats_path` (the run config's `_stats.md`) and `traces_dir` |
| `get_failure_cards` | `eval_id`, `run_config_id`, `item_ids?` (≤200), `limit?` (≤50, default 10), `offset?` | one card for each TRAIN item the run config fails on the eval, one page: see "Failure cards" below |

`get_train_results` always reads split `train` and the eval's current
(default) config — you never name a split or a config. Each call writes
the trace file of every train row it matched (all pages, not only the one
it returns) and rebuilds the run config's `_stats` files. A file whose
row changed is written again; the others are left as they are.

### Failure cards

A score alone does not say what to change. `get_failure_cards` gives one
card for each train item that a run config fails on an eval. Start from
the cards when you look for what to fix. Read a trace file when a card is
not enough.

A card has these parts:

| Part | Field | Who makes it |
|---|---|---|
| The input | `input` | code, from the stored result |
| The output | `output` | code, from the stored result |
| What was expected | `expected` (the item's reference, as JSON text) and `judge_reason` (what the judge wrote, when the row has it) | code |
| A matching success | `matching_success`: `item_id`, `match`, `input`, `output`, `trace_path` | code |
| The step that lost it | `lost_at` | a reader |
| The kind of failure | `failure_kind`, and `failure_pattern` | a reader |
| A defect outside the harness | `defect_ids` and `blocked_by_defect` | code, from the open `external_defect` records |

It also has `item_id`, `scores`, `failed_scores` (the scores that fail),
`trace_path` and `trace_summary`.

- **Each text is its first part.** `clipped` names the texts that are cut
  (`input`, `output`, `expected`, `judge_reason`). The trace file has the
  whole input and output, and `get_train_expected` has the whole reference.
- **A matching success is an item of the same kind that the same run
  config passes on the same eval.** `match` says how code chose it, in
  this order: `same expected output`; `shares tags: …` (tags that not
  every item has); `closest input (word overlap …)`. It is null when the
  run config passes no item. Compare its trace with the failing trace:
  the first place where they differ is often the step that lost the item.
- **The reader's parts are null until a reader writes them.** The
  analyzer writes a note for each failing item that it read on a
  candidate, and the planner for each failing item that it read on the
  baseline (`failure_notes` in what they return). `read_by` names the
  role. `read_on_run_config_id` names the run config whose trace the
  reader read: when it is not the run config of the card, the note is
  about the same item on another run config, so check it against this
  trace before you use it. `failure_kind` is `config`, `eval_data`,
  `judge`, `environment` or `noise`. A reader that read the trace of
  another run config than the one it was asked about names it in the
  note's `run_config_id`.
- **Pass and fail.** An item fails when a score with a direction is under
  half of its range, in the good direction. An `informational` score and a
  custom score are not read. A row with no score that code can read is
  counted in `unscored`, and has no card. Several stored rows of one item
  are replicates: a card reads the mean of their scores, as the
  measurement engine does, and a skipped row is not a score.
- **A defect outside the harness.** `defect_ids` names the open defect
  records (`record_external_defect`) that list the item. When
  `blocked_by_defect` is `true`, one of them says that no harness change
  can make the item pass: do not target it. A card of such an item can
  still have no note, or a note of another kind: the record is the
  evidence. When the read of the records fails, the fields are empty.

The page has `cards`, `failed`, `passed`, `unscored`, `dropped`, `kinds`
(the failing items by `failure_kind`, with `unread` for an item with no
note), `not_failed` (items you named that do not fail), `total`, `offset`,
`next_offset` and `traces_dir`. Like `get_train_results`, a call writes the
trace file of every train row of the run config on the eval.

```
mcp__kiln_harness_tuner_gateway__get_failure_cards(eval_id="424242100001",
    run_config_id="424242100003", limit=10)
```

### Items, drives and runs

| Operation | Fields | Answer |
|---|---|---|
| `list_train_items` | `eval_id?`, `limit?` (≤200), `offset?` | train items: id, the evals it is train for, its input. `multi_turn: true`: the input is the opening user message, and a simulated user writes the rest of the conversation when the item is driven |
| `get_train_expected` | `eval_id?`, `item_ids?` (≤200), `limit?` (≤200, default 10), `offset?` | one page `{items, total, offset, next_offset}` of train items' expected outputs: id, the evals it is train for, `reference` (what a code eval compares against; JSON text with `clipped: true` past 12,000 characters, and then the whole of it in the file `reference_path`), its tags. `offset` and `limit` page through `item_ids` too. A named item that is not train is refused |
| `run_task` | `run_config_id`, `item_id`, `tags?` | drives a SAVED run config on ONE train item; the input is the item's own. On a multi-turn task, a run config with an OpenEnv tool (its own, or one of a sub-agent that it attaches), or an item with an `openenv_reset`, the drive is a one-item train eval job: the whole conversation, in a fresh episode, and `tags` do not reach the task run. Answer: the task run (output, usage, `trace_path`, `trace_summary`). `sub_agent_calls` counts the calls of sub-agent tools (`kiln_task::`) in the trace. `sub_agent_usage` is the usage of the sub-agent calls, for information. `sub_agent_note` says whether `usage` already holds its tokens and cost (it does when the Kiln server writes them in the run), and when a call has no usage record. The latency in `usage` never includes a sub-agent's time. Refused when a sub-agent of the run config is outside the model policy |
| `get_task_run` | `id` | a task run — only when it ran on a train item, or this run created it: output, usage, `trace_path`, `trace_summary` |
| `get_answer_part` | `continuation`, `offset` | the next piece of an answer that was over the cap (every role but the preflight) |

There is no free-text drive: to drive a variant, create its run config
first (`create_run_config`), then `run_task` it on train items. A tag that
names a held-out split (`val`, `test`, `val_…`, `test_…`, `holdout…`, `heldout…`, any case) is refused.

### Memory

| Operation | Fields | Answer |
|---|---|---|
| `memory_list` | `scope`, `tags?`, `content_match?`, `limit?` (≤50), `offset?` | a page of records: id, overview, tags, scope, content length |
| `memory_get` | `ids` | the records, with content |
| `memory_summary` | `scope?` | counts per scope |
| `memory_create` | `overview` (≤280), `scope`, `content?`, `tags?` | the new record |
| `memory_update` | `id`, `overview?`, `content?`, `tags?` | the updated record |

`scope` is `project` or `task::<this task id>` — nothing else. The loop's
`val` record is not listed or fetched, except by the promotion agent and
the report writer. The memory operations refuse a record with the `val`
tag or the `baseline` tag. They also refuse any change to the `baseline`
record. Only the loop's code writes these records. The `kiln-harness-tuner-memory` skill says
what to write.

**A defect outside the harness** (batch_plan, analyze_experiment_results).
A tool that returns wrong data, stale data, or a quota is a defect that no
change to the harness can fix. Record it with its own operation, not with
`memory_create`:

| Operation | Fields | Answer |
|---|---|---|
| `record_external_defect` | `source` (the tool, by its name in the run config, or the data source), `kind` (`broken_tool`, `stale_data`, `quota` or `other`), `seen` (20 to 600 characters: the call, what came back, what a correct answer needs), `checked` (20 to 400: how you told it from a harness problem), `item_ids` (1 to 20 train items whose traces show it), `blocked_item_ids` (the items of `item_ids` that no harness change can make pass; `[]` when a harness change can still make each one pass), `rc_ids?`, `issue_ids?` (the issues whose failing items it explains), `harness_can_still?` | the record: `id`, `overview`, `merged`, its `item_ids`, `blocked_item_ids` and `eval_ids`, and `not_kept` |

```json
{"source": "lookup_order", "kind": "broken_tool",
 "seen": "lookup_order answers HTTP 500 for every order id that starts with 9. The expected answer needs the order status.",
 "checked": "The arguments match the tool's schema. The same call fails on the baseline and on the candidate, and on two runs.",
 "item_ids": ["424242000111", "424242000112"],
 "blocked_item_ids": ["424242000111", "424242000112"],
 "rc_ids": ["424242100003"], "issue_ids": ["424242300001"]}
```

- `item_ids` are train items only. Another id is refused.
- An open record of the same `source` and `kind` is not written again:
  your report is added to it, and `merged` is `true`. A record keeps at
  most 30 item ids, the blocked ones first; `not_kept` names the items of
  your report that it could not keep.
- Code reads the record back. The planner gets every open record in
  `external_defects`. Code removes the `blocked_item_ids` from the
  `target_items` of each later fix arm. The report names each record for
  the owner, with your `seen` text and the items.
- No operation changes or closes a defect record: `memory_create` refuses
  the tag `external_defect`, and `memory_update` refuses such a record. The
  owner resolves it after the fix.
- The playbook `references/playbooks/a-defect-outside-the-harness.md`
  of the `kiln-harness-tuner-knowledge` skill says how to tell such a
  defect from a harness problem. Follow it before you record one.

### Building a candidate

| Operation | Fields | Answer |
|---|---|---|
| `create_run_config` | `name`, `description?`, `run_config_properties`, `provenance?` | the new run config, with `notes` and with `carried_properties`: the parent's properties that you left out and that the tuner does not set itself, copied from the parent. Name the parent in `provenance.derived_from_ids` (for a merge, the baseline first): a request with no run config there is refused. Also refused when its model or provider is outside the run's model policy, when it is not a `kiln_agent` config, when it breaks the owner's tool lock (it drops, replaces or wraps a locked tool), when it adds a Kiln state tool that the baseline run config does not have (below), when its `structured_output_mode` cannot run (below), or when it changes `max_output_tokens`, `seed`, `frequency_penalty`, `presence_penalty` or `openrouter_routing` from the parent's value: these are not levers yet. On another model or provider you may unset one of them (`null`). On OpenRouter you may add `openrouter_routing.zero_data_retention: true`, and you may not drop it. `run_config_properties.input_transform` is null or `{"type": "jinja", "template": "…"}`: any other shape is refused, and so is a template that Kiln does not compile. On a multi-turn task a NEW input transform is refused. A NEW template that fails to render on a train input is refused too, with the item and the error. An input transform that a run config of the task already has is accepted on any task. A request that leaves `input_transform` out keeps the parent's (it is in `carried_properties`); `null` removes it. Each `kiln_task::` tool it attaches is checked too, and each sub-agent of that sub-agent, three levels down: refused when the id names no Kiln task tool, when the tool calls the subject task itself, when the run config the tool pins is gone, or when that run config's model is outside the model policy |
| `validate_input_transform` | `template` (at most 20,000 characters), `item_id?` (a train item) | `valid` (Kiln compiles the Jinja template), `error` (the compile error), `applies` (`false` on a multi-turn task, with a `note`). When it is valid and applies, code renders it on every train input: `train_items_rendered`, `render_failure_count`, `render_failures` (at most 5: `item_id`, `error`), and `sample` — the first user message the model would read for `sample_item_id` (`item_id`, else the first item that renders), clipped at 4,000 characters. It makes no run config and calls no model. A `note` says when nothing was rendered |
| `rename_run_config` | `id`, `name` | the renamed config |
| `create_prompt` | `name`, `prompt`, `chain_of_thought_instructions?`, `description?`, `provenance?` | the new prompt |
| `create_sub_agent` | `name`, `tool_name`, `tool_description` (≤128 characters), `instruction`, `run_config_properties`, `thinking_instruction?`, `input_json_schema?`, `output_json_schema?`, `description?`, `provenance?` | a new sub-agent of the subject task, made in one call: a new single-turn task in the same project with `instruction` as its prompt, ONE run config on it, and the Kiln task tool that calls it. Answer: `tool_id` (`kiln_task::<id>`, the id a new run config of the subject task attaches), `task_id`, `run_config_id`, the model. `tool_name` is the function name the subject model calls: snake_case, a letter first, at most 64 characters. `input_json_schema` is an object schema whose properties are the tool's parameters; without it the tool has one string parameter, `input`. `output_json_schema` is an object schema, the fixed form of what comes back; without it the sub-agent returns plain text. `run_config_properties` are as for `create_run_config` (`prompt_id` defaults to `simple_prompt_builder`, which sends `instruction`). Refused before any write when the model is outside the model policy, when `prompt_id` is a generator that builds its text from stored runs (few-shot, repairs), when the run config attaches a `kiln_task::` tool, `kiln_tool::call_kiln_api`, a `kiln_tool::memory::` tool or a code tool that reaches one, when its `structured_output_mode` cannot run (as for `create_run_config`), or when it sets `input_transform`. It takes nothing from a parent run config. It can attach an OpenEnv tool. Nothing existing changes, and the tool pins its run config: a change to a sub-agent is a new sub-agent |
| `list_code_tools` / `get_code_tool` | — / `id` | code tools, with their code |
| `create_code_tool` | `name`, `tool_function_name`, `tool_description`, `parameters_schema`, `code`, `description?`, `timeout_seconds?`, `tool_allowlist?`, `provenance?` | the new tool — refused when its `tool_allowlist` names a tool that the owner locked, or reaches a Kiln state tool (below) |
| `test_code_tool` | `tool_function_name`, `parameters_schema`, `code`, `params?`, `tool_allowlist?`, … | refused when `tool_allowlist` reaches a Kiln state tool (below); else a dry run: `result`, `error`, `traceback`, `stdout`, `stderr`, `not_trusted`, `tool_call_log`, `duration_ms` |
| `trust_code_tools` | — | trusts the project's code tools to run |
| `archive_code_tool` | `id`, `archived?` | the archived tool |
| `list_skills` / `get_skill` / `get_skill_content` | — / `id` / `id` | skills and their SKILL.md |
| `archive_skill` | `id`, `archived?` | the archived skill |
| `list_available_tools` / `get_tool_definition` | — / `id` | the tools a run config can attach: per set its `type`; per tool its id, name and `function_name`. An OpenEnv server's tools come as a set of `type` `openenv`, read from the running server; a server that does not answer has a `note` and no tools. `get_tool_definition` gives an OpenEnv tool's description and parameters too (from its server, not from Kiln) |
| `list_rag_configs` / `get_rag_config` | — / `id` (the RAG config id or its `kiln_tool::rag::` tool id) | a RAG search tool's config: its tool name and description, the document tags it indexes, and each stage (extractor, chunker, embedding, vector store, reranker) with its model and settings |
| `rag_search` | `id`, `query` | the chunks the RAG search tool returns for `query`: the same retrieval a model's call gets. Each search is one embedding call, which `--budget-usd` does not count: search only to answer a specific question |
| `list_documents` | — | the project's document library: name, description, kind, tags, file name, type and size. Not the text: the text reaches you as `rag_search` chunks |
| `list_rag_parts` | — | what a new RAG config can be made from: the project's extractor, chunker, embedding, vector store (search type) and reranker configs, each with its `id`, the RAG configs that use it and, for an extractor, `extracted_documents` and whether the model policy allows its model (`allowed`, `note`); the embedding and reranker models that Kiln offers, each with `allowed` and, when refused, the reason in `note`; the library's `document_tags`; and the limits `max_created_per_run`, `created_this_run` and `index_max_bytes` |
| `create_rag_config` | `name`, `tool_name` (lower case, digits and `_`), `tool_description` (128 characters at most), `extractor_config_id`, one of `chunker_config_id` / `new_chunker`, one of `embedding_config_id` / `new_embedding`, one of `vector_store_config_id` / `new_search`, at most one of `reranker_config_id` / `new_reranker`, `tags?`, `description?`, `provenance?` | a new RAG config, indexed: its `tool_id` (`kiln_tool::rag::<id>`), the config, `created_parts`, the `index` state, `paid_documents` and `paid_bytes` (what the index sent to the embedding model) and the `document_check` line. `new_chunker`: `chunker_type` `fixed_window` with `chunk_size` and `chunk_overlap`, or `semantic` with `buffer_size` and `breakpoint_percentile_threshold`. `new_embedding`: `model_provider_name`, `model_name`, `dimensions?`. `new_search`: `store_type` (`lancedb_fts`, `lancedb_hybrid` or `lancedb_vector`) and `similarity_top_k`. `new_reranker`: `model_provider_name`, `model_name`, `top_n`. The refusals are listed under this table |
| `index_rag_config` | `id` | runs the index of a RAG config that this run created again, and gives its state. Use it when a create answers `index.complete: false` |
| `archive_rag_config` | `id`, `archived?` | archives a RAG config that this run created and that no run config attaches |
| `get_kiln_task_tool` | `id` (`kiln_task::<id>` or the tool server id) | the Kiln task a task tool calls: the task's instruction and requirements, the run config the tool uses and its prompt (a saved or frozen prompt; a generator prompt such as few-shot is named in `note`, not shown, because it is built from stored runs). Never that task's runs or evals |

A skill is installed with the skill installer tool, not the gateway.

**Kiln state tools.** A Kiln state tool reads or writes Kiln's own state,
not the subject task's world. There are two kinds:

- Kiln's memory tools, `kiln_tool::memory::<operation>`. They reach the
  memory store that holds the loop's `baseline` and `val` records.
- A Kiln API tool: `kiln_tool::call_kiln_api`, or an MCP tool named
  `call_kiln_api`. It reaches every Kiln endpoint.

`create_code_tool` and `test_code_tool` refuse an allowlist with a Kiln
state tool in it. They also refuse a tool that reaches one, at any depth:
a code tool whose stored allowlist reaches one, and a Kiln task tool
(`kiln_task::<id>`) whose run config has a tool that reaches one.
`create_run_config` refuses a Kiln state tool, or a code tool or a Kiln
task tool that reaches one, when the baseline run config does not have
that tool. A tool that the baseline run config has may stay in the
candidate. The refusal names each refused tool and its path. Remove the
tool, and use the subject task's own tools.

`create_run_config` checks `structured_output_mode` (the knowledge levers
`levers/output_mode.md` and `levers/model.md` give the rules):

- **Left out**: the gateway sets it. With the parent's model and provider
  (the parent is the run config that `provenance.derived_from_ids` names),
  it is the parent's mode. With a new model or provider, it is Kiln's
  default for the new pair, or `json_instruction_and_object` when that
  default sends the schema as a tool and the run config attaches a tool or
  a skill. With no parent's mode and no default, the create is refused:
  name a mode.
- **Refused**: a value that is not a mode. On a task with an output
  schema, also a mode that sends the schema as a tool
  (`function_calling`, `function_calling_weak`, and `default` outside
  Ollama and Docker Model Runner) on a run config that attaches a tool or
  a skill: Kiln fails every run of such a config.
- **`notes`** in the answer: the mode that the gateway set, and a
  warning when a run config with a new model or provider names the
  parent's mode and the new pair has another one. A named mode is kept:
  the note is information.

`create_rag_config` makes every check before it writes. It is refused when:

- the run already created `max_created_per_run` RAG configs;
- the extractor config is not in the project. The gateway creates no
  extractor config and starts no extraction;
- a document to index has no extraction for the extractor config;
- the extractor, embedding or reranker model is outside the model policy,
  and no RAG config that existed before this run uses it in that role.
  The documents and every search query are sent to these models;
- the index would send more than `index_max_bytes` of extracted text to
  the embedding model. A document that already has embeddings for the same
  extractor, chunker and embedding config is not counted: Kiln uses them
  again;
- a document to index holds the whole input of an eval item of the task,
  or the check cannot read every document. The refusal names the
  documents, never the item.

The index is paid work that `--budget-usd` does not count: Kiln reports no
cost for an embedding call. `create_run_config` and `run_task` refuse a
`kiln_tool::rag::` tool that is not a RAG config of the project, that
searches a document that holds an eval item's input, or that this run
created and whose index is not complete. `rag_search` refuses a RAG config
whose documents hold an eval item's input.

### Building an eval (eval_build)

Eval building is experimental and off by default. The loop starts an
eval_build session only when the run turns eval building on; while it is
off, no session has these operations.

| Operation | Fields | Answer |
|---|---|---|
| `create_spec` | `name` (32 characters at most), `definition`, `properties`, `priority?`, `status?`, `tags?`, `evaluate_full_trace?` | the spec |
| `create_eval` | `name`, `output_scores`, `evaluation_data_type`, `description?`, `template?`, `template_properties?` | the eval — the GATEWAY assigns its splits |
| `add_eval_items` | `eval_id`, `split` (`train`/`val`/`test`), `items` (`input`, `output`) | the created items — for an eval created through the gateway only |
| `create_eval_config` | `eval_id`, `name`, `type`, `properties`, `model_name?`, `provider?` | the config — for an eval you created only |
| `set_current_eval_config` | `eval_id`, `eval_config_id` | makes it the eval's judge — for an eval you created only |
| `test_judge` | `eval_id`, `properties`, `final_message`, `task_input?` | the judge's scores on the output you give, or why it skipped (`skipped_reason`, `score_range_errors`) |
| `run_train_eval` | `eval_id`, `run_config_id`, `item_ids?` | an eval job on the eval's TRAIN items only; the job's counts, and `error_message` when it failed |

Val and test items you add are never readable back: `get_train_results`
shows the train items only. Read results with `get_train_results` after
`run_train_eval` returns.

### The val readers (promote_best, report_writer)

| Operation | Fields | Answer |
|---|---|---|
| `get_val_summary` | — | the latest promotion gate's code-assembled val tables |
| `compute_statistics` | `operation`, numbers… | a statistics operation's numbers (promote_best) |

## Which role has which operations

| Role | Operations |
|---|---|
| preflight | `ping` |
| describe_eval | `get_task`, `list_evals`, `get_eval`, `get_eval_config`, `list_specs`, `get_spec` |
| batch_plan | reading the task, models and providers, reading the evals, `get_train_results`, `get_train_expected`, `get_failure_cards`, the artifact reads (code tools, skills, tool definitions, RAG, documents, Kiln task tools), memory, `record_external_defect` |
| create_experiment_rc | batch_plan's without `record_external_defect`, plus `list_train_items`, `get_task_run`, `run_task`, `create_run_config`, `validate_input_transform`, `rename_run_config`, `create_prompt`, `create_sub_agent`, the code-tool writes, `archive_code_tool`, `archive_skill`, `create_rag_config`, `index_rag_config`, `archive_rag_config` |
| probe | reading the task, models and providers, `list_train_items`, `get_train_expected`, `run_task`, `get_task_run`, `create_run_config`, `validate_input_transform`, the code-tool writes, the artifact reads, memory (no update) |
| analyze_experiment_results | reading the task and the evals, `get_train_results`, `get_train_expected`, `get_failure_cards`, `get_task_run`, the artifact reads, memory, `record_external_defect` |
| promote_best | `get_task`, `list_run_configs`, `list_evals`, `get_eval`, memory reads, `get_val_summary`, `compute_statistics` |
| report_writer | `get_task`, `list_run_configs`, `list_evals`, memory reads, `get_val_summary` |
| eval_build | `get_task`, `list_run_configs`, reading the evals, `get_train_results`, memory, the eval-build operations, the code-tool writes |
| baseline_review | reading the task and the evals, `get_train_results`, `list_train_items`, `get_skill`, `get_skill_content`, `get_code_tool`, `list_available_tools`, `get_tool_definition`, memory reads (no write of any kind) |
| integrity_review | none: no MCP server and no tool; its input is all it reads |
| generality_review | none: no MCP server and no tool; its input is all it reads |

Every role that has operations, except the preflight, also has
`get_answer_part`. The roles that read trace files — batch_plan,
create_experiment_rc, probe, analyze_experiment_results, eval_build and
baseline_review — may `Read`, `Grep` and `Glob` the trace folder (under
OpenCode, `Read` only).

The exact lists are `kiln_harness_tuner/gateway/ops.py` (`ROLE_OPS`). A test checks that
this skill names every operation. No test checks this table.

## Related

`kiln-harness-tuner-memory` (what to write, and the record kinds) · `kiln-harness-tuner-batch-selection`
· `kiln-harness-tuner-experiment-build` · `kiln-harness-tuner-experiment-analysis` ·
`kiln-harness-tuner-probe` · `kiln-harness-tuner-promote` · `kiln-harness-tuner-report` ·
`kiln-harness-tuner-baseline-review`

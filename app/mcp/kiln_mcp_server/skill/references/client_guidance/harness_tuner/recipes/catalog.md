---
name: catalog
description: Read the assigned task and evaluate permitted model choices.
---

# Read the assigned task and evaluate permitted model choices

Operation names here identify entries in the job grant. Use the assigned method and path or scoped action from `references/client_guidance/harness_tuner/api_calls.md`. Use only the operations granted to your role.

### Reading the task

| Operation | Fields | Answer |
|---|---|---|
| `ping` | — | the response body is the string `pong` (preflight only) |
| `get_task` | — | name, description, instruction, thinking_instruction, requirements, input/output JSON schemas, `turn_mode` (`single_turn` or `multiturn`) |
| `list_run_configs` | — | run configs visible to this job: id, name, description, model, provider, thinking level, prompt id, tools, properties, and the frozen prompt it runs with (`prompt`) |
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

For details, use the exact `model` string in `list_models` → `models[]` and the exact `provider` in that row's `providers[]`. The `provider_model_id` identifies the model on that provider's service. The job action expects Kiln's catalog model in `body.model`.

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

```json
{"method":"POST","url_path":"/api/harness_tuner/actions/list_models","body":{"supports_tools":true,"sort":"price"}}
```

```json
{"method":"POST","url_path":"/api/harness_tuner/actions/get_model_details","body":{"model":"<model id>","provider":"openrouter"}}
```

```json
{"method":"POST","url_path":"/api/harness_tuner/actions/list_providers","body":{"include_not_available":true}}
```

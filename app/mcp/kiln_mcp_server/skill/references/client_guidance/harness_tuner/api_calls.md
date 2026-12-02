---
name: api_calls
description: Call the assigned candidate job's native reads and scoped actions with the Kiln API tool.
---

# Make a job-scoped API call

Dispatch gives you a procedure to read with the advertised skill tool and a list of operations you may call with `call_kiln_api`. Use the assigned project and task IDs and IDs from earlier allowed calls. Read only traces and saved results issued to this job.

## Look up an operation

When you need the fields for an unfamiliar operation, use its name from the grant. This read works for both native routes and private actions. For example, a job granted `get_model_details` can ask:

```json
{"method":"GET","url_path":"/api/harness_tuner/actions/get_model_details/schema"}
```

The response's `body` gives the operation's `method` and `url_path`. Substitute any remaining `{id}` using `path_params`. The `body` entry inside the schema is the JSON Schema for the **request body**. When it is null, omit the request body. `response_body` describes the normal, unfiltered success body. Follow local `$ref` entries into that schema's `$defs` for nested fields. Operations with a large-answer fallback also describe it in `continuation_body`. The job's schema accounts for the fields and nesting actually returned to you, including on native desktop paths.

A private action uses `POST /api/harness_tuner/actions/<operation>`. Put its arguments directly in `body`, using `{}` for a no-argument action. For model details, copy `model` from a `list_models` row and, if needed, `provider` from that row's `providers`. The request key is `model`. Run-config properties use the separate key `model_name`. The provider's own model ID and the model display name have different meanings. Substitute your catalog IDs in this example:

```json
{"method":"POST","url_path":"/api/harness_tuner/actions/get_model_details","body":{"model":"example-model","provider":"example-provider"}}
```

Two other lookups you may need:

- `memory_list` requires a storage `scope`, for example `{"scope":"task::<assigned task ID>","tags":["issue"]}`. Use `memory_get` with an array even for a single record: `{"ids":["<record ID>"]}`.
- For native `create_prompt`, put lineage inside `provenance`. Include its `origin` when sending it: `{"name":"Candidate","prompt":"<prompt text>","provenance":{"origin":"agent","derived_from_ids":["<parent prompt ID>"]}}`. The parent is a saved prompt from this task. Omit lineage for a new prompt without a parent.

## Role and split

The client agent chooses tool arguments. Kiln sets the HTTP role header (`X-Kiln-Role`) from the MCP connection. The tool has no headers argument. On the public desktop eval-results endpoint, a permitted caller selects `train`, `val`, or `test` using the required `split` query parameter. The server checks whether the role can read those rows.

On a bound tuner job, the grant fixes project, task and readable evidence. Bound calls accept no query parameters. Use `get_train_results` for assigned training rows or `get_val_summary` for the gate's validation aggregates when granted. The opt-in eval builder specifies a destination split in the body only when adding new items to its own eval.

## Reading a result

An inline API response has `status_code` and `body`. A successful `save_to_tmpfile: true` response instead gives `status_code`, `body_path`, and `size_bytes`. Open the issued `body_path` with your client's permitted file reader. For a long file, use the reader's offset and limit when available. A non-2xx response stays inline even when saving or filtering is requested. For a 422, read `body.detail`, check the granted operation's schema, and correct the indicated fields. A 403 means the requested access was refused. Stop that action. A tool-level error is text and may have no status envelope. On a write with an ambiguous outcome, verify the state before considering a retry.

## Filtering a response

Put `jq_filter` at the top level alongside `method`; it applies to the projected **body** of a successful JSON response, before returning or saving it. For example, given a `list_models` grant:

```json
{"method":"POST","url_path":"/api/harness_tuner/actions/list_models","body":{"limit":3},"jq_filter":"[.models[] | {model, display_name}]"}
```

Here the returned `body` is an array of model IDs and display names. Native `list_run_configs` already returns an array, so use `[.[] | {id, name}]`. A train-results page has a `rows` array. Use `[.rows[] | {item_id, scores}]` for a small, known page. Keep the original page if you need its `next_offset`, a continuation token, or a trace path. Filtering cannot recover fields omitted by the job.

Bound jobs support field paths, nonnegative array indexes and slices, iteration, a short pipeline, `keys`, `length`, object and array projections, `map`, and `select` with literal equality. For example, `[.[] | select(.id == "demo") | {id, name}]` returns an array even for zero or one match. A single output retains its JSON type. An uncollected stream of zero or multiple outputs is returned as text.

Use up to 1,024 expression characters and 16 projected object fields across the expression. A filtered input can contain at most 256 KiB of JSON, 10,000 values and 64 container levels. For a large response or unsupported expression, choose a supported projection, request a smaller page, or save an unfiltered read and inspect the issued `body_path` with the job's permitted file reader. Bound Claude Code and OpenCode jobs can read files in their grant. Run local jq only if your client explicitly grants shell access. A job refusal such as `{"ok":false,"errors":[...]}` remains visible in full when you request a projection. If a filter fails after a write, inspect the resource before retrying.

## Evidence

- `get_train_results` takes `eval_id`, `run_config_id` and optional `item_ids`, `limit` and `offset`. Use `rows` and `next_offset` for pagination. Each readable trace has a `trace_path`. For baseline review, request the supplied sample, in order, and use only its job-specific view.
- `get_failure_cards` takes the same identifier fields. A card connects a failing train item to its expected output, matching successful example and existing reader note. Only jobs with a failure-card grant can request it.
- `get_val_summary` takes an empty object. Its `candidates` and `note` come from the trusted gate. Promote and report consume this input without selecting a split. The desktop paired-comparison and trace-text routes are not substitutes for the job action.
- A large operation result, including a successful write such as `create_prompt`, can return the `continuation_body` described by its schema. Keep the `part` string. While `next_offset` is non-null, call `POST /api/harness_tuner/actions/get_answer_part` with the returned token in `body.continuation` and the returned number in `body.offset`. Append each `part` in order, then parse the combined JSON for the original result, including any newly created ID. Kiln preserves these envelopes when you request a projection. Saving to a file writes the current envelope, including its token and offsets. These reads retrieve the saved answer to that one call. Repeating the write to recover its answer could create a second artifact. A `next_offset` on a normal page of rows instead pages that read using its original arguments.

A job that can read training answers may preview a few-shot, multi-shot or repair prompt for its assigned task. The generator selects eligible dataset runs within that job’s training assignment. Eval inputs alone supply no dataset runs. A new config freezes the selected prompt. If an older prompt or subject result cannot be verified for the job, use other permitted evidence. Baseline review cannot request labelled examples.

## Building

- `create_run_config` takes `name`, `run_config_properties`, and the build's `provenance`, including `origin: agent` and the assigned parent run config in `derived_from_ids`. Start from the parent's settings. Set the managed fields explicitly, including `model_name`, `model_provider_name`, `prompt_id`, and `structured_output_mode`. Kiln carries omitted unmanaged properties forward. Its response includes the new `id`, `notes` and `carried_properties`. Check the effective properties before using the config. Do not create through the desktop endpoint.
- `run_task` takes `run_config_id`, `item_id` and optional `tags`. The granted job must supply an eligible train item ID. Code obtains the input from that item and enforces model restrictions.
- A builder exports an inherited skill with `export_skill_bundle` and `{skill_id, dest_path}`. Make edits under the assigned scratch directory. A builder or probe with the installer grant calls `install_skill_bundle` with `{bundle_path, provenance_notes, derived_from_ids}`. On success attach the returned `tool_id`. A probe cannot export. The general skill folder endpoints and the agent's own skill tool serve different purposes.

The dispatch input and its structured result schema are authoritative for the job. If a needed operation or job grant is missing, return the appropriate failure detail. A missing operation never authorizes direct HTTP or access to project files.

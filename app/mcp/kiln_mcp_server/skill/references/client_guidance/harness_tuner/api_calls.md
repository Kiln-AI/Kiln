---
name: api_calls
description: Call the assigned candidate job's native reads and scoped actions with the Kiln API tool.
---

# Make a job-scoped API call

Read the procedure supplied by dispatch using the advertised skill tool. Its example is an argument object for `call_kiln_api`. Replace sample IDs with the ones from your input or a preceding allowed call. The connection fixes the job, project, task, scratch and model policy. A successful API tool result carries `status_code` and `body`. On a refusal stop that action. The normal desktop catalog describes the underlying app, while your job's grant determines the calls you can make.

For an allowed native request, use the method and concrete path from the job procedure. Read its referenced desktop endpoint doc for the input fields. Job responses contain only the fields the job can see. A job uses no query parameters. A private action uses `POST /api/harness_tuner/actions/<operation>` with the operation's fields in `body`. Pass an empty object for a no-argument action. The job fixes the project, task and readable split. Do not add scope parameters to reads. The opt-in eval builder specifies a destination split only when adding new items to its own eval. Read only traces and saved results issued to this job.

## Evidence

- `get_train_results` takes `eval_id`, `run_config_id` and optional `item_ids`, `limit` and `offset`. Use `rows` and `next_offset` for pagination. Each readable trace has a `trace_path`. For baseline review, request the supplied sample, in order, and use only its job-specific view.
- `get_failure_cards` takes the same identifier fields. A card connects a failing train item to its expected output, matching successful example and existing reader note. Only jobs with a failure-card grant can request it.
- `get_val_summary` takes an empty object. Its `candidates` and `note` come from the trusted gate. Promote and report consume this input without selecting a split. The desktop paired-comparison and trace-text routes are not substitutes for the job action.
- A response over the size limit can carry a `continuation` and `next_offset`. When present, use `get_answer_part` with that continuation and the requested `offset`. Treat missing evidence as missing. Do not search another job's directory.

A job that can read training answers may preview a few-shot, multi-shot or repair prompt for its assigned task. The generator selects eligible dataset runs within that job’s training assignment. Eval inputs alone supply no dataset runs. A new config freezes the selected prompt. If an older prompt or subject result cannot be verified for the job, use other permitted evidence. Baseline review cannot request labelled examples.

## Building

- `create_run_config` takes `name`, `run_config_properties`, and the build's `provenance`, including the parent in `derived_from_ids`. Its response includes the new `id`, `notes` and `carried_properties`. Check the effective properties before using the config. Do not create through the desktop endpoint.
- `run_task` takes `run_config_id`, `item_id` and optional `tags`. The granted job must supply an eligible train item ID. Code obtains the input from that item and enforces model restrictions.
- A builder exports an inherited skill with `export_skill_bundle` and `{skill_id, dest_path}`. Make edits under the assigned scratch directory. A builder or probe with the installer grant calls `install_skill_bundle` with `{bundle_path, provenance_notes, derived_from_ids}`. On success attach the returned `tool_id`. A probe cannot export. The general skill folder endpoints and the agent's own skill tool serve different purposes.

The dispatch input and its structured result schema are authoritative for the job. If a needed operation or job grant is missing, return the appropriate failure detail. A missing operation never authorizes direct HTTP or access to project files.

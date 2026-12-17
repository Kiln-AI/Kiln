---
title: The input transform
description: The Jinja template on a run config that renders the task input into the first user message. A change is a new run config. Single-turn tasks only.
reviewed: 2026-11-25
api_docs:
  - references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id.md
  - references/knowledge/api_docs/get_api_projects_project_id_tasks_task_id_run_configs.md
  - references/knowledge/api_docs/post_api_validate_input_transform_template.md
  - references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md
  - references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run.md
---

# The input transform

## What it is

The input transform is a property of a run config: `input_transform`. It
is null, or `{"type": "jinja", "template": "<text>"}`. When it is set,
Kiln renders the template against the task input on each run, and the
result is the first user message that the model reads. When it is null,
the model reads the input as it is.

Kiln stores the original input on the task run. The rendered text is in
the trace, as the first user message. In a Kiln Harness Tuner trace file, the
`Input` of the header is the original, and the first `user` block is what
the model read. A judge or a code scorer that reads the task input reads
the original. A judge that reads the full trace also sees the rendered
message.

The template reads one variable, `input`:

- a structured input is the object itself, so a field is `input.field`;
- a plaintext input that parses as JSON is the parsed value;
- any other plaintext input is the text.

The template language is Jinja2 in a sandbox. It has the built-in Jinja
filters and tests (`truncate`, `length`, `join`, `sum`, `min`, `max`,
`sort`, `default`, `selectattr`, `tojson`) and two more filters:
`fromjson`, and `format_trace` for a conversation trace. It has no
import, no file and no network.

## How to change it

1. Read the parent run config's `input_transform`, the task's `turn_mode`
   and its input schema. Inspect real train inputs for field names, optional
   values and length.
2. Start from the parent's template, if present. Change only the part
   named in the hypothesis. Compile it with
   `references/knowledge/api_docs/post_api_validate_input_transform_template.md`.
   This returns `valid` and `error`. A template can compile and still fail
   on an input with a missing field.
3. Copy the parent's properties into a new run config and set
   `input_transform`. Render two or three train items and read the first
   user message in their traces.
4. Kiln Harness Tuner also checks whether the lever applies (`applies`)
   and renders it on train inputs before accepting a new config. Inspect
   `render_failures` and `sample`. Select a sample by `item_id`. This
   render check uses no model call.

Rules of the object:

- **The properties of a run config are fixed when it is created.** A new
  template is a new run config.
- **A field that the input does not have fails the run.** The template is
  strict: an expression that prints `input.note` on an input with no
  `note` is an error, and the item gets no output. Guard an optional field
  with `{% if input.note is defined %}` or with `| default("")`.
- **The template renders text.** Write an object with `| tojson` when the
  model must read JSON.
- **Whitespace**: a line that holds only a block tag (`{% if %}`,
  `{% for %}`) leaves no empty line.
- **`truncate` has a tolerance.** It leaves a text that is up to 5
  characters over the limit whole. A slice (`input.text[:500]`) cuts at
  the exact length.
- Copy the parent's transform when another property changes. In Kiln Harness
  Tuner, omitting the field inherits it. An explicit `null` removes it.

## Limits

- Kiln applies the transform to single-turn tasks. Kiln Harness Tuner
  reports `applies: false` on multi-turn tasks and refuses a new transform.
- Use only the task input. A template has no expected output or label,
  tool calls or model calls. Keep item IDs, example values, judge text,
  and conditions fitted to particular train items out of the template.
  Kiln Harness Tuner checks builds for copied train and eval text.
- The transform changes what the model reads. The output schema and output
  mode still determine the form it returns.
- Guard every field the schema makes optional. Rendering all train inputs
  cannot catch a field that is present there and missing in production.
- The template has no date parser. Uniform ISO dates can be compared as
  text. A difference in days requires a calculation outside this language.
- Kiln Harness Tuner caps the template at 20,000 characters. Keep
  instructions in the prompt and data and labels in the template.
- Kiln Harness Tuner reports `lever not applied` if the candidate keeps
  the parent template. For a changed template it compares the rendered
  first user message on each train item with a message from both the
  parent and candidate. Any differing pair gives `applied`. If every
  pair matches, at least two pairs give `lever not applied`. Zero or one
  matching pair gives `lever unverified`.

## See also

- [System prompt](references/levers/prompt.md).
- [Train, val and test](references/knowledge/train_val_test.md).

---
name: train_evidence
description: Read eval definitions, failure cards, train items and subject drives.
---

# Read eval definitions, failure cards, train items and subject drives

Operation names here identify entries in the job grant. Use the assigned method and path or scoped action from `references/client_guidance/harness_tuner/api_calls.md`. Use only the operations granted to your role. The evidence boundary is in `references/knowledge/train_val_test.md`.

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

```json
{"method":"POST","url_path":"/api/harness_tuner/actions/get_failure_cards","body":{"eval_id":"424242100001","run_config_id":"424242100003","limit":10}}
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

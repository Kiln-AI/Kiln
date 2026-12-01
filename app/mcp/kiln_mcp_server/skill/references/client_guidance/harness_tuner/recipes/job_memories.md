---
name: job_memories
description: Read and write the permitted memory formats.
---

# Read and write the permitted memory formats

Operation names here identify entries in the job grant. Use the assigned method and path or scoped action from `references/client_guidance/harness_tuner/api_calls.md`. Use only the operations granted to your role.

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
record. Only the loop's code writes these records. The `references/knowledge/memory.md` skill says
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
- The playbook `references/improving_agents/playbooks/a-defect-outside-the-harness.md`
  of the optimization index (`references/improving_agents/index.md`) says how to tell such a
  defect from a harness problem. Follow it before you record one.

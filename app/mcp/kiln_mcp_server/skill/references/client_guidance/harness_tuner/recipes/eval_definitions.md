---
name: eval_definitions
description: Read assigned eval definitions and current judges.
---

# Read assigned eval definitions and current judges

Operation names here identify entries in the job grant. Use the assigned method and path or scoped action from `references/client_guidance/harness_tuner/api_calls.md`. Use only the operations granted to your role. The evidence boundary is in `references/knowledge/train_val_test.md`.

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

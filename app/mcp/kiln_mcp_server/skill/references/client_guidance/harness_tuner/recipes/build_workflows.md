---
name: build_workflows
description: Request a build or preview that uses the tuning run's limits.
---

# Run-scoped build workflows

Continue to use `call_kiln_api` for ordinary Kiln reads, run configurations and train probes. The workflows below also need this run's model policy, locked tools, document checks or frozen train IDs. Request one by returning an intermediate fenced JSON response. The trusted loop acts on the request and resumes the same session with the result. Read the result before creating or attaching anything else. Then return the job's normal output. A request can take more than one turn. Use at most eight per session.

For example, to inventory retrieval components:

```json
{"status":"ok","data":{"workflow":"retrieval_parts","arguments":{}}}
```

- `retrieval_parts` takes no arguments. It returns the project's extractor, chunker, embedding, search and reranker settings, allowed models, document counts and index limits. Plan, build, probe and experiment analysis may request it.
- `build_retrieval` takes `name`, `tool_name`, `tool_description`, `extractor_config_id`, and one existing or new config for each stage. Use `chunker_config_id` or `new_chunker`, `embedding_config_id` or `new_embedding`, and `vector_store_config_id` or `new_search`. The optional reranker takes `reranker_config_id` or `new_reranker`. Limit documents with `tags`. Include `provenance`. The extractor must already have processed the selected documents. Code checks the corpus, allowed models and index budget before writing. The result names the parts, config and tool. Attach its `tool_id` only when the index is complete.
- For a new fixed-window chunker, set `chunker_type: "fixed_window"`, `chunk_size` and `chunk_overlap`. For a semantic chunker, set `chunker_type: "semantic"`, `buffer_size` and `breakpoint_percentile_threshold`. New embeddings and rerankers take `model_provider_name` and `model_name`. Rerankers also take `top_n`. New search takes `store_type` (lancedb_fts, lancedb_vector or lancedb_hybrid) and `similarity_top_k`.
- `retry_index` takes the `id` of this run's retrieval config. `archive_retrieval` takes the same `id` and an optional `archived` boolean. An attached config must remain available. Only the builder may create, index or archive. If indexing fails or stops, retry it before returning a candidate that attaches this run's tool. The loop checks the index again before measurement.
- `build_sub_agent` takes `name`, `tool_name`, `tool_description`, `instruction` and `run_config_properties`. Specify an allowed model, provider and compatible structured output mode. Optional `input_json_schema` and `output_json_schema` describe objects with properties. Supply `provenance`. The builder receives the new single-turn task ID, pinned run config and callable `tool_id`. Attach it to a candidate and check the tool call on a train item.
- `preview_transform` takes the Jinja `template` and an optional train `item_id`. Builder and probe can use it. The result reports Kiln's compile check, single-turn applicability, render failures and one rendered input. Fix any errors before putting the template in the candidate's `input_transform`. The loop also compiles the saved template and renders it on every frozen train input before measuring a changed transform, including a merge. See `references/knowledge/train_val_test.md`.

If a creation is interrupted, the loop records objects as Kiln creates them. Inspect the reported IDs before retrying. Never switch to broader permissions to complete a refused workflow.

For `build_python_tool`, use `references/client_guidance/harness_tuner/recipes/python_tools.md`. It is available to the build and probe jobs only when the owner enabled new Python task tools for the run.

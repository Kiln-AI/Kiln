---
title: RAG configs
description: A RAG config made from parts - chunker, embedding, search type, reranker - over the project's extracted documents, indexed, and attached as a search tool on a new run config.
reviewed: 2026-11-29
api_docs:
  - references/knowledge/api_docs/get_api_projects_project_id_documents.md
  - references/knowledge/api_docs/get_api_projects_project_id_rag_configs_rag_config_id.md
  - references/knowledge/api_docs/post_api_projects_project_id_rag_configs_create_rag_config.md
  - references/knowledge/api_docs/get_api_projects_project_id_rag_configs_rag_config_id_run.md
  - references/knowledge/api_docs/post_api_projects_project_id_rag_configs_progress.md
  - references/knowledge/api_docs/post_api_projects_project_id_rag_configs_rag_config_id_search.md
  - references/knowledge/api_docs/post_api_projects_project_id_tasks_task_id_run_configs.md
---

# RAG configs

## What it is

A RAG config indexes project documents and provides one search tool,
`kiln_tool::rag::<rag_config_id>`, with a name and a description that the
model reads. The tool takes one argument, `query`, and returns the chunks
that the search finds, as text. A RAG config has five parts:

- the **extractor**: the model that turned each document into text. Kiln Harness Tuner reuses a project extractor config.
- the **chunker**: `fixed_window` (`chunk_size` and `chunk_overlap`, in
  tokens) or `semantic` (it calls the embedding model to find the breaks).
- the **embedding**: the model that turns each chunk and each query into a
  vector.
- the **search type**, a vector store config: `lancedb_fts` (full text),
  `lancedb_vector` or `lancedb_hybrid`, and `similarity_top_k`, the number
  of chunks one search returns.
- the **reranker**, optional: a model that orders the chunks again and
  keeps `top_n` of them.

`tags` limits the config to the documents that carry one of the tags.
With no tags, it indexes every document of the library.

For an existing config, change its attachment with
[tool_config](references/levers/tool_config.md).

## How to change it

1. Read the library's documents and tags and the parts of existing RAG
   configs. Identify which documents have an extraction with the intended
   extractor. Check the model policy before sending documents or queries.
2. Select the extractor, chunker, embedding and vector store config IDs,
   and optionally a reranker. Reuse parts or create them as described in
   `references/knowledge/rag.md`. Create the RAG config, with any tag
   filter and its search tool name and description.
3. Run the index and check progress and errors. If incomplete, resume
   indexing with the same config. Search it with two or three queries
   that the agent would make and inspect the returned chunks.
4. Copy the parent's properties into a new run config. Add
   `kiln_tool::rag::<rag_config_id>` to `tools_config.tools`.

Kiln Harness Tuner can create missing parts and the config, run the index
and wait in one build operation. Its result includes `tool_id`, `index`
and `document_check`. Inspect `index.errors` if `index.complete` is false.
Record `technique: rag` on the experiment.

Rules of the object:

- **The indexing parts are fixed when the config is created.** Another chunker, search type, reranker or
  tag filter is a new RAG config. A run config that attaches the old one
  keeps it.
- **A part can be shared.** Kiln keeps the chunks and the embeddings of each
  document for each extractor, chunker and embedding config. A new config
  that uses those three again costs no index. A new search type or reranker
  on the same three parts needs no new chunking or embedding.
- **The search tool's name and description** are what the model reads to
  decide when to search. `tool_name` is lower case with `_`, at most 64
  characters. `tool_description` is at most 128 characters.

## Limits

Kiln Harness Tuner limits:

- **No extraction.** Creation is refused
  for a document with no extraction for the chosen extractor.
- **The model policy binds the extractor, embedding and reranker models.**
  The documents and every search query go to them. A model that the policy
  does not allow is refused, unless a RAG config that existed before the
  run uses it in the same role.
- **The index budget.** One create sends at most `index_max_bytes` of
  extracted text to the embedding model. One run creates at most
  `max_created_per_run` RAG configs. The list of available parts gives both numbers.
  Kiln counts no embedding or reranker call and no search time, so the
  index and the searches are in no measured cost or latency. Under the
  speed or cost objective, an experiment that adds or replaces a RAG tool ends
  before its measurement ("cost and latency not measured").
- **The document check.** A document that holds the whole input of an eval
  item makes the create fail. Kiln Harness Tuner also refuses to attach, drive or
  search a config of the project whose documents hold one, and code ends
  an experiment that attaches one. The check names documents, never items.
- **The lever check.** An experiment that attaches a new RAG tool and whose train
  traces never call it ends as "lever not applied". A call that returns an
  error still counts as a call.
- **A broken search.** A RAG config that existed before the run, whose
  search fails in the same way on several items (a server error or a
  quota), or whose documents are old, is a defect outside the harness: the
  playbook
  [a defect outside the harness](references/improving_agents/playbooks/a-defect-outside-the-harness.md)
  applies. A RAG config of this run that fails is a fault of its build:
  make another config, or drop the tool.
- A screen candidate and a quick check cannot attach a RAG tool.
- At the end of the run, code archives each RAG config of the run that no
  run config attaches. Nothing is deleted.

## See also

- [RAG setup and indexing](references/knowledge/rag.md).
- [Attached tools](references/levers/tool_config.md).

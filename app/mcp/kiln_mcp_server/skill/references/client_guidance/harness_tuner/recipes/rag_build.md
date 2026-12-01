---
name: rag_build
description: Build and index a scoped RAG config.
---

# Build and index a scoped RAG config

## rag

Read the mechanism in `references/levers/rag.md`.

1. Read the library: `list_documents` (names, kinds, tags),
   `list_rag_configs` and `get_rag_config` (the configs that exist, with
   their parts), and `list_rag_parts`: each part that a new config can use
   again, with its `id`; for an extractor, how many documents it has
   extracted; the embedding and reranker models, each with `allowed`.
2. Create the config with `create_rag_config`. Give the extractor config's
   id, and for the chunker, the embedding and the search type either the id
   of a config of the project or a new one (`new_chunker`, `new_embedding`,
   `new_search`). The reranker is optional (`reranker_config_id` or
   `new_reranker`). The operation creates the new parts and the RAG config,
   then runs the index and waits for it. The answer gives the `tool_id`,
   the state of the `index`, and the `document_check` line.
3. When `index.complete` is false, read `index.errors`, and call
   `index_rag_config` with the id. Kiln goes on from where it stopped.
4. Test the search with `rag_search` on two or three queries that the
   agent would make. Each search is one embedding call.
5. Create a new run config with `create_run_config`. Copy every property
   of the parent, and add the `tool_id` to `tools_config.tools`. Set
   `technique: rag` on the item.

Rules of the object:

- **A RAG config never changes.** Another chunker, search type, reranker or
  tag filter is a new RAG config. A run config that attaches the old one
  keeps it.
- **A part can be shared.** Kiln keeps the chunks and the embeddings of each
  document for each extractor, chunker and embedding config. A new config
  that uses those three again costs no index. A new search type or reranker
  on the same three parts is free to index.
- **The search tool's name and description** are what the model reads to
  decide when to search. `tool_name` is lower case with `_`, at most 64
  characters. `tool_description` is at most 128 characters.

## Limits

- **No extraction.** The tuner starts no extraction. A create is refused
  when a document to index has no extraction for the extractor config.
- **The model policy binds the extractor, embedding and reranker models.**
  The documents and every search query go to them. A model that the policy
  does not allow is refused, unless a RAG config that existed before the
  run uses it in the same role.
- **The index budget.** One create sends at most `index_max_bytes` of
  extracted text to the embedding model. One run creates at most
  `max_created_per_run` RAG configs. `list_rag_parts` gives both numbers.
  Kiln counts no embedding or reranker call and no search time, so the
  index and the searches are in no measured cost or latency. Under the
  speed or cost objective, an arm that adds or replaces a RAG tool ends
  before its measurement ("cost and latency not measured").
- **The document check.** A document that holds the whole input of an eval
  item makes the create fail. The job connection also refuses to attach, drive or
  search a config of the project whose documents hold one, and code ends
  an arm that attaches one. The check names documents, never items.
- **The lever check.** An arm that attaches a new RAG tool and whose train
  traces never call it ends as "lever not applied". A call that returns an
  error still counts as a call.
- **A broken search.** A RAG config that existed before the run, whose
  search fails in the same way on several items (a server error or a
  quota), or whose documents are old, is a defect outside the harness: the
  playbook
  [a defect outside the harness](references/improving_agents/playbooks/a-defect-outside-the-harness.md)
  applies. A RAG config of this run that fails is a fault of its build:
  make another config, or drop the tool.
- A screen candidate and a probe cannot attach a RAG tool.
- At the end of the run, code archives each RAG config of the run that no
  run config attaches. Nothing is deleted.

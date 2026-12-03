---
name: rag_build
description: Assess an existing eligible retrieval configuration.
---

# Retrieval configurations

## rag

Read `references/levers/rag.md`. Use `references/knowledge/api_docs/get_api_projects_project_id_rag_configs.md` or `references/knowledge/api_docs/get_api_projects_project_id_rag_configs_rag_config_id.md` to inspect a project configuration. Search a permitted existing config via `references/knowledge/api_docs/post_api_projects_project_id_rag_configs_rag_config_id_search.md`, following its request schema. A corpus refusal ends the search. Compare retrieved evidence with train failures to distinguish poor retrieval, weak use of a relevant result and a gap in the corpus.

## Limits

Use only existing eligible configurations and tools. The role cannot create, index or archive RAG stages, change document tags or read held-out content. If a proposed fix needs indexing, report what the owner would need to index and how to measure the result.

Read `references/knowledge/train_val_test.md` before inspecting eval evidence.

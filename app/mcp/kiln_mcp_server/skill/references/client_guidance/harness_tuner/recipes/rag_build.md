---
name: rag_build
description: Assess or build a retrieval configuration.
---

# Retrieval configurations

## rag

Read `references/levers/rag.md`. Use `references/knowledge/api_docs/get_api_projects_project_id_rag_configs.md` or `references/knowledge/api_docs/get_api_projects_project_id_rag_configs_rag_config_id.md` to inspect a project configuration. Search a permitted existing config via `references/knowledge/api_docs/post_api_projects_project_id_rag_configs_rag_config_id_search.md`, following its request schema. A corpus refusal ends the search. Compare retrieved evidence with train failures to distinguish poor retrieval, weak use of a relevant result and a gap in the corpus.

## Limits

Use `references/client_guidance/harness_tuner/recipes/build_workflows.md` to inspect the available components, build and index a configuration, and archive a configuration created during this run. Keep the same train inputs for the comparison.

Read `references/knowledge/train_val_test.md` before inspecting eval evidence.

---
name: job_memories
description: Read and write the permitted memory formats.
---

# Use project memory

### Memory

Read `references/knowledge/memory.md` for record formats. Scope queries to the assigned task using its actual scope (normally `task::<task_id>`). Use `references/knowledge/api_docs/get_api_projects_project_id_memories.md` with `scope`, repeated `tags`, `limit` and `offset`. It returns `listings`, `matched` and `remaining`. Retrieve full records using `references/knowledge/api_docs/get_api_projects_project_id_memories_by_ids.md` with an `ids` array. Read `references/knowledge/api_docs/get_api_projects_project_id_memories_summary.md` for aggregate counts.

Plan and build roles can write permitted memory. Use `references/knowledge/api_docs/post_api_projects_project_id_memories.md` to record a new fact with scope, overview, content and tags. Check existing issues first; update an existing record with `references/knowledge/api_docs/patch_api_projects_project_id_memories_memory_id.md` only where your procedure assigns the update. For an outside defect, look up task records tagged `external_defect`. Keep one open record per source and kind and preserve existing evidence on an update. Use an overview beginning `FIX ELSEWHERE:`. In the content write one `key: value` line for each of `source`, `defect` (broken_tool, stale_data, quota or other), `seen`, `checked`, `items`, `blocked items`, `evals`, `run configs` and `issues`. Use comma-separated IDs or `none`; blocked items are a subset of observed training items. State what a harness change could still do on an optional `harness` line. The loop parses these fields when building future assignments and reports. Trusted code owns promotion, owner-question, baseline and validation records. Review and validation roles only read. Use the baseline ID supplied by dispatch when your procedure excludes baseline memory.

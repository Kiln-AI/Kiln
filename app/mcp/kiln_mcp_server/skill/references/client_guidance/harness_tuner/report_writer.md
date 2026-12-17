---
name: report_writer
description: Summarize recorded outcomes, evidence, spend and remaining work for the owner.
---

# Write the round report

Read `references/knowledge/train_val_test.md` and `references/knowledge/memory.md`. Start from the supplied RunStatus, kickoff guidance and authorized exit-time memory, including baseline and val summaries. Use the recorded setup, waves, lineage, gate blocks, held or pooled candidates, promotions, fixed issues and reopens. Distinguish a skipped promotion from a rejected candidate and an incomplete candidate. This job has read access only; it requests neither item rows nor splits.

Use `references/client_guidance/harness_tuner/report_template.md` for the report structure. Label train attribution and aggregate validation evidence. Name the technique for a design-grounded tie. Missing cost or latency remains unknown. Code appends spend, stopping reasons, screen trade-offs, external defects and baseline smells. Explain what the owner can conclude without reconstructing those tables. Keep every gate block and material caveat.

Return ReportMarkdown.markdown. Trusted code writes the report file.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Read permitted run history if the report input lacks context. Substitute the actual memory scope used for the run. Read `references/knowledge/api_docs/get_api_projects_project_id_memories.md`.

```json
{"method": "GET", "url_path": "/api/projects/project_example/memories", "query_params": {"scope": "task::task_example", "limit": 5}}
```

Use listings and by-ID reads for details. The report input and its exit memories supply the gate history.

Use `references/improving_agents/index.md` and `references/improving_agents/technique_index.md` to explain a measured finding in the report. Follow the experiment record for what actually ran. Describe an idea outside the documented techniques from its evidence.

## Detailed procedures

- Read run history and reconstruct costs, issues and waves — `references/client_guidance/harness_tuner/recipes/report_history.md`
- Report missing evidence and actionable next steps — `references/client_guidance/harness_tuner/recipes/report_evidence.md`
- Read and write the permitted memory formats — `references/client_guidance/harness_tuner/recipes/job_memories.md`

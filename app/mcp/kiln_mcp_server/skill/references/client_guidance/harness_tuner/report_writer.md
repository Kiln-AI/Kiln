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

Read the aggregate validation tables already prepared by trusted code.

```json
{"method": "POST", "url_path": "/api/harness_tuner/actions/get_val_summary", "body": {}}
```

Label the current gate tables as validation evidence in the report. Response body fields: `candidates`, `note`.

Use `references/improving_agents/index.md` and `references/improving_agents/technique_index.md` to explain a measured finding in the report. Follow the experiment record for what actually ran. Describe an idea outside the documented techniques from its evidence.

## Detailed procedures

- Read run history and reconstruct costs, issues and waves — `references/client_guidance/harness_tuner/recipes/report_history.md`
- Report missing evidence and actionable next steps — `references/client_guidance/harness_tuner/recipes/report_evidence.md`
- Read and write the permitted memory formats — `references/client_guidance/harness_tuner/recipes/job_memories.md`

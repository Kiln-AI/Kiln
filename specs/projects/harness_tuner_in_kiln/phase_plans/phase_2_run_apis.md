---
status: draft
---

# Phase 2 run and trace APIs

1. Expose one stored run as plain text, including messages, system prompts and available usage. Test complete tool results, omissions, empty traces and eval-generated runs.
2. Give the eval runner a generation-only adapter for jobs with judging disabled. Exercise legacy and V2 configurations on both item stores, including OpenEnv drives, preflight and the returned task run IDs.
3. Filter both run lists by the actual split definitions of all task evals. Exercise shared and overlapping filters, archived and legacy evals, repeat query parameters, run IDs, limits and multi-turn leaves.
4. Generate the policy annotation, endpoint reference and typed client from the worktree's OpenAPI document and verify them against the application.

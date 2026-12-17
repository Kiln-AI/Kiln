---
status: complete
---

# Historical implementation: train examples in job-bound prompts

This record describes the previous private connection. See the [current role workflows](../components/job_operation_mapping.md) for shared profiles.

1. Bind the assigned task and training examples to internal desktop requests from the tuner.
2. Render and freeze scoped dataset generators with Kiln’s existing selection, ordering and prompt formatting. Keep legacy chat, owner and gateway rendering on the normal path.
3. Exercise a scoped preview and persisted config, including assignments, repaired output, withheld data and requests without a job.

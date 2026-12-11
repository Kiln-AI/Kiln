---
name: eval_building
description: How shared tuner roles handle an issue without a suitable existing eval.
---

# Evaluate with existing evals

The shared-role Harness Tuner connection evaluates the task with the owner's existing evals. When an important issue lacks a suitable eval, record the missing coverage and the evidence an owner could add. The planner can tune against a suitable existing proxy when it explains the limits of that evidence. The report carries unresolved coverage gaps to the owner.

An owner can create an eval in Kiln using `references/knowledge/create_eval.md`.

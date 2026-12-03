---
name: eval_building
description: How shared tuner roles handle an issue without a suitable existing eval.
---

# Evaluate with existing evals

The shared-role Harness Tuner connection evaluates the task with the owner's existing evals. When an important issue lacks a suitable eval, record the missing coverage and the evidence an owner could add. The planner can tune against a suitable existing proxy when it explains the limits of that evidence. The report carries unresolved coverage gaps to the owner.

The gateway baseline has a separate experimental eval-building option. Its installed planner and eval-builder procedures apply only to that baseline. General guidance on creating an eval in Kiln is in `references/knowledge/create_eval.md`.

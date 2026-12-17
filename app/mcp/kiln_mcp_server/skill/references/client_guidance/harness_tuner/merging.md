---
name: merging
description: Build a combined candidate and report ingredient-level attribution.
---

# Merge measured wins

Read the assigned baseline and each win's experiment memory and config. Reconstruct each change against its own parent and apply it to the current baseline. Keep inherited edits, eliminate duplicate changes and flag opposing instructions in the same scope. Verify the planner's conflict flags and name the resolution in build notes. Do not merge mutually exclusive members of a head-to-head group. Give the new artifact the baseline and ingredient RC IDs in its provenance and name all ingredient experiments.

Trusted code measures the allocated ingredient evals on train. The analyzer attributes each measured result to its ingredient using the supplied bundle. Each per_ingredient_outcomes row names issue_memory_id, landed and note. Map the issue from the experiment record or its eval link. An outcome that cannot be confirmed has landed false. A partial merge can succeed while specific issues remain open. A reopened issue gets a fresh fix against the new baseline. Code runs confirmation and handles issue states. See `references/knowledge/train_val_test.md`.

For ingredient order, partial attribution and resubmission, read `references/client_guidance/harness_tuner/recipes/merge_construction.md`.

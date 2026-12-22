# Backlog: Compare Page Redesign

- [ ] **B1 — Score endpoints re-read every task item once per eval**
  `resolve_split` re-reads the task's whole item store for each eval, so `run_configs/eval_scores` and `run_configs/comparison` get slow on large projects: about 10 s each with 100 evals, 10 run configs and 40 cases per eval (40,000 eval runs), and about 2 s each at 10 cases per eval. The Compare page sends both requests. In a profile of the comparison endpoint about 85% of the time was in `resolve_split`. Reading the store once per request should fix most of it, but that changes shared code. Found in Phase 2.

# Backlog: Compare Page Redesign

- [x] **B1 — Score endpoints re-read every task item once per eval**
  `resolve_split` re-reads the task's whole item store for each eval, so `run_configs/eval_scores` and `run_configs/comparison` get slow on large projects: about 10 s each with 100 evals, 10 run configs and 40 cases per eval (40,000 eval runs), and about 2 s each at 10 cases per eval. The Compare page sends both requests. In a profile of the comparison endpoint about 85% of the time was in `resolve_split`. Reading the store once per request should fix most of it, but that changes shared code. Found in Phase 2.
  - **Decision (2026-12-22):** fix: load the task's cases once per request, then pick out each eval's cases in memory
  - **Why:** the new page reopens 3 to 4 times slower than the old one with 30 or more evals, also with the memory cache warm. The two page requests stay parallel: only the reads change.
  - **Route:** Phase 7, after the first batch of UI feedback is committed
  - **Status:** closed, fixed in Phase 7
  - **Timings:** both page requests together, with a warm cache, 3 of the task's 10 run configs compared and 20 cases per eval: 10 evals 0.58 s before and 0.40 s after, 30 evals 3.1 s and 1.2 s, 100 evals 25.4 s and 3.8 s, 30 evals with dataset runs 22.7 s and 1.9 s

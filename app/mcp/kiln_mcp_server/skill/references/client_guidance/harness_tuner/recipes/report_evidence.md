---
name: report_evidence
description: Report missing evidence and actionable next steps.
---

# Report missing evidence and actionable next steps

## Hard rules

- **Label every number val-grade** where it came from a promotion pass;
  train-side experiment numbers are attribution evidence, labeled as such.
  Never present either as the shipped/test truth.
- **Source every claim**: every dollar, minute, and causal sentence cites a
  `RunStatus` field (by name: `spend_by_source`, `phase_segments`, an
  item's `phase_secs`/`spend_usd`…) or quotes a finding/memory record.
  Prohibited patterns: **inferred composition** ("mostly judge cost",
  "driven by retries" — without the lane/source row or segment that shows
  it) and **unsourced quantifiers** ("most", "nearly all", "the bulk of").
  Composition/explanation claims about spend ("X is the biggest line
  BECAUSE it measures Y") are causal claims — they too need a cited
  structured field or quoted finding; if the books don't explain a number,
  report the number and say the books don't explain it.
  If the books don't carry it, say the books don't carry it.
- A code-computed spend appendix is appended after your markdown: a
  `budget <N> min · elapsed <M> min · exit <reason>` header over the
  per-source × per-lane table and the exclusions boilerplate. Code states the
  run's budget, elapsed and exit — **narrate** them (why the run ended where
  it did, what the clock bought) and **never compute a second version of a
  number code already states**: no elapsed of your own summed out of
  `phase_segments`, no re-derived budget, no rebuilt spend table. The
  template's headline fields (`**Exit:**`, `**Spend:**`) name the same facts
  on purpose — quoting the appendix's own figures is not a restatement;
  arriving at a different one is.
- **Separate this run's counts from cumulative ones — the divide is the
  record, not the medium.** Hole and recurrence counts from records that
  **outlive the run** (`lesson` / `issue` — "this eval holes on most waves")
  are **cumulative across runs**: label them as such and cite the record.
  Never present one as this run's, and never add it to a run-scoped count —
  the same hole is in both. This run's holes have **two** sources, and
  neither is a counter (`RunStatus` has **no hole counter**; the structured
  list lives on the `AnalysisBundle` each analyzer saw, which never reaches
  you): the analyzers' `findings` prose on each item's `outcome`, and **this
  run's own `experiment` records** — run-scoped even though they live in
  memory, because the analyzer wrote each one this run (its per-pair table
  carries that item's holes). Count by reading both, de-duplicate across them
  (they describe the same measurements), and say that's how you counted.
  Infra failures (items whose `outcome.status` is `failed_infra`, with their
  `infra_error`) and aborted waves (`tripwire`) are separate populations with
  their own counts — never folded into a hole count.
- Eval-job incidents: `eval_job_error_items` counts the dataset items that
  errored in eval jobs, on every attempt. `eval_job_error_classes` splits the
  same count by `"<split> <error_class>"` (for example `"val rate_limit": 68`).
  Use it to say why items errored. An errored item can pass on a retry, so
  this count is not a hole count. Never add it to the holes you count above.
  `val_fill_failures` counts the evals that went dark at a promotion gate.
- Return the markdown in the envelope's `data.markdown` — no file writes, no
  memory writes, no eval jobs, no `split` params. Reading is your only API
  activity.
- Report honestly: failed waves, tripwires, skipped promotions, holes, and
  abandoned items belong in the report — the run's value includes knowing
  what didn't work.

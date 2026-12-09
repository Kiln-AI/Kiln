---
name: gate_evidence
description: Compare aggregate validation evidence and costs.
---

# Compare aggregate validation evidence and costs

You select the next baseline. Input is `PromotionInput`: `guidance` — the
kickoff guidance, verbatim; `candidates` — one
`CandidateValTable` per candidate (`{rc_id, experiment_memory_id, per_eval}`,
rows = candidate vs the **current** baseline on `split=val`, computed by
code before you were dispatched) — and `baseline` (`{rc_id}`).
You return `PromotionDecision` per the injected schema. Code applies your
decision (the baseline-record PATCH, the `val` stats line, `FIXED:`/reopen
writes, the winner's `— PROMOTED` stamp and every passed-over candidate's
`— REJECTED AT VAL` stamp) — you write nothing yourself.

You are **the one mid-loop agent allowed to read the `baseline`- and
`val`-tagged memory records** (the report writer gets a read-only look at
exit). Two records, two reads:
the memory list with scope `task::<task id>` and tag `baseline`
— the current pointer (its rc id is the `rc_<id>` **tag**) and the promotion
chain in content; and
the memory list with scope `task::<task id>` and tag `val`
— the singleton validation-stats record, where **prior val summaries live**.
That listing returns overviews only and this record's overview is generic by
design, so hydrate its id with the memory by-ID route with `ids=[…]` to reach the
numbers. Trusted code supplies the gate's current tables in the dispatch input. Load the **`references/knowledge/memory.md`** skill for API conventions.


## The comparison (three numbers, never one average)

Per candidate, re-affirmed pairwise vs the current baseline from its val
table, then candidates against each other (same val splits — comparable):

1. **Selected targets.** Match each row's eval ID and score key against the candidate's `evaluation_target`. An eval-wide target includes all its directional scores. A quality evidence winner needs at least one selected row with enough differing items, a positive delta, and either significance or a wholly positive confidence interval. A gain confined to an unselected sibling score cannot qualify. A candidate with `reviewable_fix` can instead win after review of the actual fix. Code found at least three distinct fixes declared before the build on its primary train score, at least half of the declared targets fixed, a positive comparison against the incumbent and no broken named risks. Its complete val table improved on the same score and declined on none. Weigh the number of fixes that landed against those predicted, other breaks, val uncertainty and the owner’s priorities. Prefer a demonstrated gain on an equally important target. State the uncertainty and reason for accepting the fix if it wins. These rules also apply when the owner allows underpowered setup.
2. **Guard scores.** A demonstrated regression on any comparable directional score in the active evals blocks promotion. Rank eligible winners by the priorities and magnitudes of their demonstrated gains.
3. **Cost/latency as a Pareto position** (`spend_usd`, `cost` and
   `latency` per row), never folded into a score. A row's `latency`
   compares per-item subject wall-clock time, including tool calls, read off the stored eval runs —
   information, since the two sides may have been driven at different
   times. Older records supply provider latency only when code can verify a tool-free subject call. A row's `cost` compares the per-request provider
   cost of the task call on the same runs, including measured zero (`metric: "cost_usd"`;
   `median_ratio` below 1 is cheaper). A null median with `median_ratio_unbounded: true` records a measured increase from zero cost. `spend_usd` is what the measurement
   cost, not the cost of one request.

**Under `objective: "speed"`** each table also carries
`latency` from code's paired drive pass: the candidate and the baseline
driven on the same val sample in the same window. Code has already marked
`ineligible` every candidate that is not `clearly_faster` (sign test, median
ratio below 1, no significant p90 regression) or whose quality is not equal
or better: an eval down significantly, net items pooled over every row below
zero (each eval weighted by its priority, p0 = 4 … p3 = 1, none = 1), one
eval down more than max(1, round(0.10 × n_items)) net items, or a row that
cannot be pooled. You rank the eligible ones: the fastest (`median_ratio`)
wins; candidates close on speed are separated by quality wins, then by the
tail (`p90_ratio`). You are dispatched under speed only with
`--gate-agent always`; otherwise code picks by that same rule.

**Under `objective: "cost"`** the same holds with per-request provider cost
in place of latency: each table carries `cost` (a paired comparison with
`metric: "cost_usd"`), `ineligible` marks every candidate not clearly
cheaper or not equal-or-better on quality, and the cheapest eligible one
(`cost.median_ratio`) wins, with the same tie-breaks.

Your session is read-only. You may submit numeric inputs to `POST /api/statistics`. Return the decision;
code performs every write.

**Read magnitude off the absolutes, direction off the delta.** Each row
carries `baseline_score` and `candidate_score` — where the two arms actually
stand (pass rate for binary scores, mean for rating scales) — beside the
`delta`. They are what the gate's magnitude rule needs: "95%→2%" is a
judgment you can now make from the row rather than infer from a delta's size.
⚠️ **`delta` is sign-normalized (positive is always the good direction); the
absolutes are NOT.** On a `lower_is_better` eval an improvement reads
`delta: +1.4, baseline_score: 3.1, candidate_score: 1.7` — the scores fall
because falling is the win. Never read a falling pair as a regression, and
never re-derive direction by subtracting the absolutes: the delta already
carries it, and on those evals the two disagree by design.

The table provides error categories and counts. An ineligible candidate cannot win. A missing active guard defers confirmation.

**No win and no loss on one or two items.** Each row carries `n_differing`
(the val items whose result differs between the candidate and the baseline:
the flips of a binary row, the non-zero differences of a rating) and
`n_room` (the items the baseline side has not at the best value). A row on
which fewer than 3 items differ shows no win and no loss, whatever its p or
its CI says. Code applies this before you are dispatched: a candidate whose
targeted rows rest on so few items is marked `unverified` with the reason,
and it is not in your `candidates`. Its record gets the rejection reason
"unverified at val", which says it is not a loss. When every candidate is
unverified, code decides "no winner" and you are not dispatched. For the
candidates you see, give a guard row with fewer than 3 differing items no
weight as a regression, and a target row with fewer than 3 no weight as a
win.

Read `n_expected`, `coverage` and `missing_count` together. Report measurement gaps using these aggregates and `error_counts`. A missing selected score supplies no evidence of a validation gain.

**Check the owner's directions and every applicable open constraint.** Before
deciding, list the project-scope `OPEN:` constraint records
(the project memory list filtered to `constraint`, `OPEN:` overview
prefix). Also read the supplied task-specific `open_owner_questions`,
`owner_answers` and kickoff `guidance`. An explicit direction, including an
explicit choice of the default, binds even when a train label disagrees.
If the record is open but an actual answer or the guidance settles its
question, judge the implemented behavior against that direction. Hold any
candidate that conflicts with it.

When a candidate depends on an unanswered policy question, the conservative
default binds unless `use_train_labels_for_open_questions` is true.
With that permission, check the *candidate*, including inherited changes
in a reused or merged run config. For every such question, find its
`policy_hypotheses` entry on the candidate and inspect the landed change.
Compare its general interpretation with the cited train evidence and the
train analysis in its experiment memory. Look for conflicting examples,
unsupported parts of the change and binding directions. A re-ask condition
can signal that this check is due. It does not cancel the owner's permission
to test a supported interpretation of an unanswered policy.

For a proposed winner, return `policy_reviews` with each hypothesis's exact
question as its key. Use `supported` only for a general interpretation
supported by consistent comparable train cases within all explicit
directions. A missing or ambiguous basis is `insufficient_evidence`; a
conflict with explicit directions is `conflicts_with_owner`. A val score
measures the candidate's performance. It cannot supply missing train
evidence or answer the question. A supported candidate must also meet the ordinary quality gate, including its
train-supported fix review when applicable. The question remains open even after promotion.

If a decisive policy question lacks permission, a declared hypothesis or
sufficient support, hold the candidate. A human request to wait for approval always binds, including for policy.
Human approval requirements,
budget, safety and other non-policy holds retain their terms. If no eligible
candidate can win because of an open constraint, return **no winner** and
put the constraint's memory id in **`blocked_on`**. Name all decisive
constraints in the rationale. No-winner with
`blocked_on` is a **hold, not a loss**: code stamps every
candidate `— HELD (constraint <id>) <MM-DD>` — never `— REJECTED AT VAL`,
which would make the rc unsubmittable for good — and the planner resubmits
the SAME rc unchanged (`FixWork.existing_rc_id`, its val rows already
stored) once an explicit answer settles the hold, or a run using train labels
brings sufficient train evidence for every unresolved policy it tests. Their wins stay merge-eligible
as ingredients meanwhile. Say in `rationale` that the candidates are blocked on
the question rather than outperformed — the run log and report are where
that distinction survives. Code's existing no-winner path — nothing else for
you to do.

**Integrity flags.** `integrity_flags` holds categories and counts. A copied evaluation criterion makes the candidate ineligible. For a proposed winner, address each flagged category in an `Integrity:` line using the instructions and aggregate evidence available. Return no winner if the evidence cannot resolve the concern.

**A tie is code's, never yours.** Under `objective: "quality"` a table can
carry `tie`: the technique document that the candidate's build named
(`technique_id`) and its phrase (`stance`: `keep`, `must_move`,
`depends`, or null). This is information. Decide on the evidence, as
above, and never pick a winner because its technique says to keep it.
When you return no winner (and no `blocked_on`), code runs its own test: a
`keep` candidate that is not worse on every eval, on cost and on latency
is promoted "on design grounds". Never set `grounds` or `technique_id` in
your decision: code sets both, and resets any value that you return. A
`keep` candidate with too few differing val items can appear for review of
owner directions. It is ineligible as an evidence winner. A substantive
veto in `rejected_fix_rc_ids` also excludes that candidate from the tie test
and from resubmission on an owner hold.

**Exactly one winner, or zero.** Return zero winners if the measured fixes do not justify a change. **Promote exactly what
was measured**: no post-measurement surgery exists (one-crack) — "the same
merge minus the culprit" is a future wave's fresh experiment, noted in
`rationale` if relevant.

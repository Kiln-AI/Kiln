# The agents

Ten agent roles. Each is one agent-CLI session (`claude -p` by default, or
the CLI `--agent-cli` names), dispatched fresh, given a
code-assembled input, and required to return one typed object. None of them
holds context from a previous session: durable state lives in Kiln memory
records, which is why a crashed run loses spend but not knowledge.

This document is written so that a reader whose run went wrong can tell which
agent to look at. Each section ends with a **Blame** paragraph naming what that
agent's failure looks like from the outside.

Connected agents read named procedures with `kiln_skill`. The two offline reviewers get their procedure and input in the prompt.

| Agent | Skill | Wall-clock cap | A failure costs |
|---|---|---|---|
| `describe_eval` | `describe_eval.md` | 10 min | the run — a failed description is fatal (an infrastructure failure is retried once first) |
| `batch_plan` | `batch_plan.md` | 15 min | the run |
| `probe` | `probe.md` | 15 min | one item |
| `create_experiment_rc` | `create_experiment_rc.md` | 30 min | one item |
| `analyze_experiment_results` | `analyze_experiment_results.md` | 30 min | one item |
| `promote_best` | `promote_best.md` | 15 min | this wave's promotion |
| `report_writer` | `report_writer.md` | 15 min | nothing — code renders a fallback report |
| `integrity_review` | Offline | 10 min | nothing — a failed review is itself a flag |
| `generality_review` | Offline | 10 min | nothing — the item is measured, and its record says the check did not run |
| `baseline_review` | `baseline_review.md` | 20 min | nothing — the run goes on with the code detections, and the report says the review did not run |

The caps are `AGENT_TIMEOUTS_SECS` in
[`dispatch/claude_cli.py`](../src/kiln_harness_tuner/dispatch/claude_cli.py). One more
entry, `preflight`, is the lane check rather than an agent role.

## `describe_eval`

**Dispatched when** setup finds an active eval with no issue memory bound to
it, or finds one whose source fingerprint has changed. One session per eval, in
parallel, bounded. This is a one-time cost per eval: a warm run dispatches
none.

The dispatcher asks the agent to read this procedure with `kiln_skill`. [Procedure for describe_eval](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/describe_eval.md).

**Blame.** A cold run that dies in pre-flight with a description failure. The
rule is deliberate: seeding a requirement set that is missing an entry means
paying the loop's cost twice, and this session is the cheapest thing the loop
dispatches. The template degrades rather than guessing — it reports failure
only after both a single-resource route *and* its collection fallback have
failed.

## `batch_plan`

**Dispatched** once per wave (`phase` `plan`). It is dispatched again in the
same wave when the first plan asked for a probe phase (`replan`, with the
probe answers), and after each screening round it asked for (`rescreen`,
with the screening table).

The dispatcher asks the agent to read this procedure with `kiln_skill`. [Procedure for batch_plan](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/batch_plan.md).

**Blame.** The most consequential agent in the loop, and the one whose failures
are least obvious. A plan that spends every slot on one surface; a plan that
exits while unpromoted wins are still pooled; a plan that predicts an effect
larger than the eval has headroom for, which later makes a real improvement
read as a miss. A planner hard-failure exits the run.

## `probe`

**Dispatched when** a plan carries a probe item with no `check`. A probe item
*with* a `check` is answered by code and never reaches an agent.

The dispatcher asks the agent to read this procedure with `kiln_skill`. [Procedure for probe](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/probe.md).

**Blame.** An answer the traces do not support: a `yes` the evidence does not
show, a `no` from drives that errored, or an `unclear` reported as either.
Check the `evidence` field — it must carry the counts the answer rests on, and
an answer that cannot cite them is the probe's fault. A probe that creates a
run config and does not report it in `ephemeral_rc_ids` leaves litter a later
planner may fork.

## `create_experiment_rc`

**Dispatched** once per `experiment` item, after the eval is resolved and
the experiment memory record is open.

The dispatcher asks the agent to read this procedure with `kiln_skill`. [Procedure for create_experiment_rc](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/create_experiment_rc.md).

**Blame.** An arm that measures something other than its hypothesis. The usual
shapes: a change that carried a second change with it, so the verdict cannot be
attributed; a wrapper whose declared parameter text does not match its code, so
the model calls it wrongly; a merge that combined two arms that were meant to
be mutually exclusive. The `RcChange` block's `unchanged` list is the reader's
scope check, and it is there because this failure is hard to see otherwise.

## `analyze_experiment_results`

**Dispatched** once per `experiment` item, after code has measured it.

The dispatcher asks the agent to read this procedure with `kiln_skill`. [Procedure for analyze_experiment_results](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/analyze_experiment_results.md).

**Blame.** A verdict that does not match its own numbers. Two shapes to look
for: a well-powered null read as a failure of the lever rather than as a signal
to enlarge the eval, and a screen-out row read as "the change hurt" when it
means "attribution was never measured". Both send the next planner in the wrong
direction, and both are visible in the experiment record.

## `promote_best`

**Dispatched** at the promotion gate, on every gate with `--gate-agent always`.
With `auto`:

The dispatcher asks the agent to read this procedure with `kiln_skill`. [Procedure for promote_best](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/promote_best.md).

**Blame.** The wrong run config becomes the baseline, and every later wave
branches from it. Look for a rationale that claims a clean sweep over a table
with holes in it, or an escalation on a constraint the guidance already
answered — the guidance is in the input precisely so that cannot happen.

## `report_writer`

**Dispatched** once, at a normal exit. A quota or auth stop, and a fatal
error after the first wave started, get a code-rendered fallback report with
no agent session. An interrupt (Ctrl-C) writes no report.

The dispatcher asks the agent to read this procedure with `kiln_skill`. [Procedure for report_writer](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/report_writer.md).

**Blame.** Least costly to get wrong: a hard failure still ships a report, code
rendered from `RunStatus`. The failure that matters is a report that restates
spend or the clock instead of narrating them — those numbers are code's, and
the appendix is authoritative.

## `integrity_review`

**Dispatched** at the promotion gate, once per candidate whose prompt text
or input transform differs from the baseline's.

Offline reviewers receive this canonical procedure and the relevant evidence in their prompt. [Procedure for integrity_review](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/integrity_review.md).

**Blame.** A missed paraphrase lets a gamed prompt reach the promotion agent
unflagged; the verbatim block in code still stands. A false flag costs the
promotion agent one `Integrity:` sentence.

## `generality_review`

**Dispatched** once per `experiment` item between the build and the train
measurement, when the built run config's prompt text, the template of its
input transform, the text of its attached skills, its attached code tools
or its attached sub-agents differ from its parent's
and the exact-match pre-check found no copy. Once more after a rebuild. And
once per baseline at setup, by the baseline audit: then `item_id` is `baseline-audit`, the parent
instructions are empty and every skill and code-tool file is shown whole, so
the baseline's own text is reviewed as if all of it were added.

Offline reviewers receive this canonical procedure and the relevant evidence in their prompt. [Procedure for generality_review](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/generality_review.md).

**Blame.** A missed leak lets a memorised prompt spend a train measurement and
reach the val gate, where `integrity_review` and val itself are the remaining
filters. A false leak costs one rebuild, and — when the rebuild is flagged
again — the arm. On a reused run config it costs the arm at once.

## `baseline_review`

The run's displays, the report and the flag call this step the **design
review**.

The dispatcher asks the agent to read this procedure with `kiln_skill`. [Procedure for baseline_review](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/baseline_review.md).

**Blame.** A missed smell is one design issue that the planner does not
read about. The code detections and the failures still reach it. A false finding costs one `smell` issue,
which the planner reads as evidence, not as a verdict, and which an arm
must still measure. A review that fails, or does not run, costs nothing
but the review: the run goes on with the code detections, and the report
states why. The report's `## Design review` section shows each finding with its
issue id, and the reviewer's reading of each detection.

## Role permissions

Connected jobs discover their assigned local Kiln MCP role, read their procedure with `kiln_skill`, and use `call_kiln_api` for routes available to that role. The tuner supplies the job identity, project, task and split constraints. Integrity and generality reviewers receive their instructions and evidence in the prompt and run offline.

## Per-role model and effort

Every dispatch runs at one model and one reasoning effort, pinned in code so
that runs do not differ across machines. Under `claude -p` the model is
`opus` for every role except `generality_review`, which is `sonnet`
(`AGENT_MODEL` and `AGENT_MODEL_DEFAULTS`). Under Codex and OpenCode the
model is the one named in `--agent-cli`, or the CLI's own default. A model
named in `--agent-cli` also replaces Claude's defaults
([client options](agent-cli.md#client-options)). The effort is `high` for
every role unless `--agent-cli` names one (`AGENT_EFFORT`). `--agent-model ROLE=MODEL` and
`--agent-effort ROLE=EFFORT` override per role, repeatably; an unknown role
fails at startup rather than silently keeping the default. The roles are the
keys of `AGENT_TIMEOUTS_SECS`, and `--agent-model`'s help text lists them.

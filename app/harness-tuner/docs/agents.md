# The agents

Eleven agent roles. Each is one agent-CLI session (`claude -p` by default, or
the CLI `--agent-cli` names), dispatched fresh, given a
code-assembled input, and required to return one typed object. None of them
holds context from a previous session: durable state lives in Kiln memory
records, which is why a crashed run loses spend but not knowledge.

This document is written so that a reader whose run went wrong can tell which
agent to look at. Each section ends with a **Blame** paragraph naming what that
agent's failure looks like from the outside.

The prompt templates are in [`src/kiln_harness_tuner/agents/`](../src/kiln_harness_tuner/agents/)
and the procedures are in
[`src/kiln_harness_tuner/agent_files/skills/`](../src/kiln_harness_tuner/agent_files/skills/).
A template is deliberately thin — it names the skill to load, states the
role's hard rules, and injects the input as JSON.

| Agent | Skill | Wall-clock cap | A failure costs |
|---|---|---|---|
| `describe_eval` | none, by design | 10 min | the run — a failed description is fatal (an infrastructure failure is retried once first) |
| `eval_build` (experimental, off by default) | none, by design | 30 min | one item |
| `batch_plan` | `kiln-harness-tuner-batch-selection` | 15 min | the run |
| `probe` | `kiln-harness-tuner-probe` | 15 min | one item |
| `create_experiment_rc` | `kiln-harness-tuner-experiment-build` | 30 min | one item |
| `analyze_experiment_results` | `kiln-harness-tuner-experiment-analysis` | 30 min | one item |
| `promote_best` | `kiln-harness-tuner-promote` | 15 min | this wave's promotion |
| `report_writer` | `kiln-harness-tuner-report` | 15 min | nothing — code renders a fallback report |
| `integrity_review` | none; no tools | 10 min | nothing — a failed review is itself a flag |
| `generality_review` | none; no tools | 10 min | nothing — the item is measured, and its record says the check did not run |
| `baseline_review` | `kiln-harness-tuner-baseline-review` | 20 min | nothing — the run goes on with the code detections, and the report says the review did not run |

The caps are `AGENT_TIMEOUTS_SECS` in
[`dispatch/claude_cli.py`](../src/kiln_harness_tuner/dispatch/claude_cli.py). One more
entry, `preflight`, is the lane check rather than an agent role.

The other seven skills belong to no single agent section above.
`kiln-harness-tuner-gateway` (the gateway operations) and
`kiln-harness-tuner-memory` (the record conventions) are cross-referenced by
several roles; loop agents do not load the `kiln-harness-tuner-api` REST
reference. `kiln-harness-tuner-experiment-costing` is the **planner's**: it
weighs what a wave will cost before committing to it, and no other role
decides to spend. `kiln-harness-tuner-task-setup` (run-config and prompt
composition) and `kiln-harness-tuner-code-tool-authoring` are the
**builder's**, loaded when the item's lever calls for them.

`kiln-harness-tuner-knowledge` is the **knowledge system**: what to try when
the loop tunes a harness, as general knowledge that comes from no run's
target ([architecture.md](architecture.md) section 18). It has one entry
file for each role that reads it, and each of those templates names its
entry file, so that no role depends on a decision to open a skill:

| Role | Entry file in `references/` | What it lists |
|---|---|---|
| `batch_plan` | `planner.md` | every smell, and every playbook by kind |
| `create_experiment_rc` | `builder.md` | every active technique, and every lever |
| `analyze_experiment_results` | `analyzer.md` | the playbooks for failure patterns and for eval problems |
| `report_writer` | `report.md` | the smells, playbooks and techniques that can explain a run |
| `baseline_review` | `smells.md` | every smell, with who can detect it |

The other roles read nothing from it.

---

## `describe_eval`

**Dispatched when** setup finds an active eval with no issue memory bound to
it, or finds one whose source fingerprint has changed. One session per eval, in
parallel, bounded. This is a one-time cost per eval: a warm run dispatches
none.

**Given** `DescribeEvalInput` — `eval_id`, `eval_name`, and `spec_id` when the
eval has a spec. Ids only. The agent reads the eval, its **current** config and
the spec itself, through its gateway operations, with a named collection
fallback for each single-resource read.

**Must return** `EvalDescription`: `overview`, one line stating the **problem**
the eval catches — code prefixes it `UNMEASURED: issue: `, so it is written as
the tail of that sentence — and `description`, a short paragraph a planner can
act on without re-reading the rubric.

**Skill:** none. The job is two reads and a paragraph, and the template carries
its whole procedure.

**Blame.** A cold run that dies in pre-flight with a description failure. The
rule is deliberate: seeding a requirement set that is missing an entry means
paying the loop's cost twice, and this session is the cheapest thing the loop
dispatches. The template degrades rather than guessing — it reports failure
only after both a single-resource route *and* its collection fallback have
failed.

---

## `eval_build`

**Experimental, and off by default.** It is not well tested, and an eval it
builds can have no val split. The loop dispatches it only with
`--experimental-eval-building`. While it is off, the planner is told so, and
code drops a planned `eval_only` item or a fix with `needs_eval: true`
before its wave runs, with one log line for each. The other items of the
wave run. The report names each issue that has no eval, so that you can
create its eval in the Kiln app.

**Dispatched when** eval building is on and a planned item names an issue
that has no eval, either as an `eval_only` item or as the first step of an
experiment item's fix work.

**Given** `EvalBuildInput` — `issue_memory_id` and the baseline run config.
**That is the whole input, deliberately.** The hypothesis and the technique do
not cross this boundary: the eval must measure the *issue*, not the planned
fix, and an agent that knew the fix would be authoring the test for it.

**Must return** `EvalBuildReport` — the eval id, its config id and type, the
case count, `reproduced`, a `not_reproduced_reason` when it is false, a
baseline headline, and a priority set at creation. `reproduced: false` is a
**valid and useful outcome**: code marks the issue `WONT_FIX:` with the reason
and the item ends without a build.

The eval it builds must carry pre-sized train, val and test splits — train
powering paired verdicts, val powering the promotion gate — and stored baseline
results. It is frozen at handoff.

**Skill:** none. The template sets the boundary and the rules. The agent
decides how to build the eval.

**Blame.** An item that consumed a long session and produced nothing
measurable, or a new eval whose splits are the wrong size, which shows up two
waves later as verdicts nobody can act on.

---

## `batch_plan`

**Dispatched** once per wave (`phase` `plan`). It is dispatched again in the
same wave when the first plan asked for a probe phase (`replan`, with the
probe answers), and after each screening round it asked for (`rescreen`,
with the screening table).

**Given** `BatchPlanInput`: the kickoff `guidance` verbatim; the baseline run
config id; `should_wrap_up`, code's judgment that this is the last wave (the time limit
has passed, or the budget fits one more wave only) rather than the clock;
`eval_sizes`, the count of train rows a comparison can actually pair per eval;
`lever_attempts`, issue → technique → arms opened; `rejected_ideas`, each
idea that failed on an issue over every run on the task, with its count,
and `dropped: true` for an idea that failed three times on that issue and
never won (code writes a `dropped_idea` record for it); `max_concurrent_agents` and
`lever_costs`, so the plan is sized to what can run at once; `probe_results`,
every probe answered so far this run, newest last; `prior_rejected_summary`,
the one thing carried in context across waves; `phase` (`plan`, `replan` or
`rescreen`); `objective` (`quality`, `speed` or `cost`),
`baseline_latency` (the baseline's median, p90 and spread on its stored train
drives), `model_policy` (the rules, or null; under `--models keep` the
baseline's one pair), `allowed_models` (what the server offers, filtered by
the policy; a model or provider swap is a lever exactly when it lists a
model other than the baseline's) and, under `speed`, `speed_rule` — the
exact promotion rule in words, composed by code from the constants it
applies. The analyst receives the same `speed_rule` in `AnalysisInput`.
The screening fields — `screening_results` (this round's table),
`screen_rounds_left`, `prior_screening_results`, `settled_survivors` and
`screening_notes` — carry the screening rounds of this wave and of earlier
ones. `default_stop_rules`, `residual_misses` and `measurement_prices` are
what the measurement engine needs to price and stop a candidate, and
`baseline_cost` is the baseline's cost per run under `cost`.
`graded_predictions` lists this run's arms with their `target_items` and
`at_risk_items` graded on train rows, the passing items each arm broke, and
the fix check (`predictions.py`).
It also gets `train_detectability` — per active (eval,
score), the baseline's train items with room to improve and the fewest wins
a significant result needs — and, with `--noise-check`, `train_noise`, and
`train_repeats`, the rows of this run's `repeat` items. All are train-only
([architecture.md](architecture.md) sections 5.1, 5.2 and 5.3).
`label_spreads` are, on a classifier task, the labels that the present
baseline gave on the train items beside the labels that the items expect,
one row for each label field, with a `collapsed` flag
([architecture.md](architecture.md) section 7.4). It is empty on a task that
is not a classifier, and `label_spread_note` says why.
`detections` are the facts that the smell detectors in code found in the
present baseline's harness, or in the counts of its stored train runs (the
`baseline_review` section below): each names a
smell document and states a number and the reference it was compared with,
never a verdict. Each also carries the baseline reviewer's reading of it
(`reviewer_holds` and `reviewer_note`), matched by smell and detector on the
present baseline; both are `null` when no review of that baseline is done or
the review did not read that detection.
`owner_answers` are the owner's answers to the questions to the owner, of
this run and of earlier runs on the task: each with the question, the
answer, whether it is an option or the owner's own words, and the option's
effect. They are owner guidance, with the weight of `guidance`.
`open_owner_questions` are the questions with no answer, each with the
conservative default. When `use_train_labels_for_open_questions` is true,
the planner may test a general interpretation supported by consistent
train labels, within explicit guidance and owner answers. The question
stays open ([architecture.md](architecture.md) section 18.7).
`eval_building` says if the plan may build a new eval: `false` unless the
run has `--experimental-eval-building`. While it is `false`, the template
and the skill tell the planner to give each fix arm an eval that exists,
and to plan no item that builds an eval.
`external_defects` lists each open defect record of the task: a defect
outside the harness (a tool that returns wrong data, stale data, a quota),
with the train items that show it and the items that it blocks. No
experiment can fix one. `defect_guard_lines` lists what code did to earlier
plans of this run because of them
([architecture.md](architecture.md) section 3.2). The planner can record
such a defect itself, with the gateway operation `record_external_defect`.

Everything else it reads for itself: issues, dead ends, experiment verdicts and
open constraints, plus the baseline run config's own artifact. For each
eval it plans against, it reads the baseline's failure cards
(`get_failure_cards`): for each failing train item, the input, the output,
what was expected, a matching success, and the step that lost it and the
kind of failure when a reader left a note. The issues
include the `smell` issues that code wrote from the baseline reviewer's
findings; each names its smell and the run config it was found in (the
`audited_rc_<rc>` tag), and is bound to no eval.

**Must return** `BatchPlan` — `items`, a `rejected_summary` that carries
repeat-deferral counts forward, `open_questions`, and optionally `probe_phase`,
`screen` (a screening round instead of a wave: no items, a list of variants
code measures on the screening subset) or `loop_exit`. With any of them
it may return `failure_notes`: the kind of failure and the step that lost
it, for each failing baseline item whose trace it read; code puts them on
the next planner's cards. Two validators hold shapes the schema alone would not:
`loop_exit` and `items` are mutually exclusive, because the loop honours
`loop_exit` by terminating *instead of* running the wave; and a probe-phase
plan carries probes only.

**Skill:** `kiln-harness-tuner-batch-selection` — candidate generation, value and cost
weighing, batch cohesion, eval economics and detectability, anti-starvation,
merge timing and the wrap-up wave. What to try for each smell, failure and
goal is in the knowledge skill, `kiln-harness-tuner-knowledge`: the
template names its entry file, `references/planner.md`.

**Blame.** The most consequential agent in the loop, and the one whose failures
are least obvious. A plan that spends every slot on one surface; a plan that
exits while unpromoted wins are still pooled; a plan that predicts an effect
larger than the eval has headroom for, which later makes a real improvement
read as a miss. A planner hard-failure exits the run.

---

## `probe`

**Dispatched when** a plan carries a probe item with no `check`. A probe item
*with* a `check` is answered by code and never reaches an agent.

**Given** `ProbeInput` — the probe item (its question, its method, its
`max_drives` cap), the baseline run config to fork from, and `train_inputs`:
train items code read from disk for it. The project files are not readable
in its session, so these are the only items it can drive.

**Must return** `ProbeResult`: `answer`, one of `yes`, `no`, `unclear`;
`evidence`, the trace-level fact with counts; `drives`; and
`ephemeral_rc_ids`, every config it created, named `PROBE <item id>: …` so
nobody forks one by mistake. `unclear` is a real answer — the drives did not
settle it.

**Skill:** `kiln-harness-tuner-probe`.

**Blame.** An answer the traces do not support: a `yes` the evidence does not
show, a `no` from drives that errored, or an `unclear` reported as either.
Check the `evidence` field — it must carry the counts the answer rests on, and
an answer that cannot cite them is the probe's fault. A probe that creates a
run config and does not report it in `ephemeral_rc_ids` leaves litter a later
planner may fork.

**What is not the probe's fault:** a `yes` that a later arm fails to convert
into a score. A probe answers "does the lever move the behaviour"; the arm
answers "does it score", and the whole point of spending a minute on the first
question is that the second one can still come back no.

---

## `create_experiment_rc`

**Dispatched** once per `experiment` item, after the eval is resolved and
the experiment memory record is open.

**Given** `RcBuildInput` — the `ExperimentItem` with its hypothesis, predicted
effect, lever and resolved eval id, and the baseline run config it branches
from.

**Must return** `RcBuildResult` — the new run config's id, build notes, and an
`RcChange` block: a one-sentence summary, the concrete changes one per line,
what deliberately stayed as the parent had it, the declared-text consistency
check, and the named target items it was smoked on. That block is the
one-screen explanation that the plain log lines, the experiment record and the
report all show. The run screen's log shows its one-sentence summary.

The build is **additive**: a new run config, never a mutation of the parent.
Provenance is stamped at creation. The smoke is for *execution*, not
measurement.

**The agent finishes before any results exist.** That is what makes one-crack
structural rather than a rule.

It is dispatched a second time for the same item in one case only: the
generality review found a leak, the judge-copy check found
eval text in the build's prompt, skills, code tools or sub-agents, the build
added more harness text than the growth limit allows, or, with
`--reference-check refuse`, the reference check found a skill or a tool that
the build names but does not attach. Then `RcBuildInput`
also carries `rejected_rc_id` and `generality_findings`,
`judge_copy_findings`, `growth_findings` and/or `reference_findings`, and the
agent builds the item again without the flagged text, with each rule in its
own words.

**Skill:** `kiln-harness-tuner-experiment-build`, plus `references/merging.md` for a
merge item, `references/skill-authoring.md` for a skill lever, and
`kiln-harness-tuner-code-tool-authoring` for a new tool or a tool wrapper.
The template also names `references/builder.md` of the knowledge skill:
from there the builder opens the technique that the planner named in the
hypothesis, and the levers that the technique uses.

**Blame.** An arm that measures something other than its hypothesis. The usual
shapes: a change that carried a second change with it, so the verdict cannot be
attributed; a wrapper whose declared parameter text does not match its code, so
the model calls it wrongly; a merge that combined two arms that were meant to
be mutually exclusive. The `RcChange` block's `unchanged` list is the reader's
scope check, and it is there because this failure is hard to see otherwise.

---

## `analyze_experiment_results`

**Dispatched** once per `experiment` item, after code has measured it.

**Given** `AnalysisInput` — the item, the candidate run config id, the
`AnalysisBundle` (the numbers table, with no verdict label, plus every named
hole in it), its own experiment memory id, `content_budget`: the chars its
`memory_content` can take after the lines code adds to the record, and
`prediction`: the item's `target_items` and `at_risk_items` graded by code on
the arm's train rows, with the fix check (`predictions.py`). The grade is
caution. Code changes no verdict for it. On a classifier task the bundle's
`label_spreads` holds the classes that the candidate and its parent gave on
train beside the classes that the items expect
([architecture.md](architecture.md) section 7.4).
`measurement_notes` names each metric that is not measured because a run
config of the comparison calls or attaches a sub-agent (the latency always,
and the cost when the runs do not hold the sub-agent's usage), or because
the arm adds or replaces a RAG tool (the cost and the latency). The rows
and the bundle then carry no number for that metric
([architecture.md](architecture.md) sections 19 and 20.4).

**Must return** `ExperimentResult`:

- `successful` — did this arm meet **its own** targeted goals on train. With
  the item's promotion-candidate intent, this is what gates the val pass.
- `veto_reason` when `successful` is false and the code rule would have passed
  it. One reason is special: `prediction_miss` — the primary target improved,
  but by less than the item predicted — is caution rather than a verdict, and
  code restores `successful`. A real improvement must not be thrown away for
  missing a prediction the eval had no headroom for.
- `findings`, and the frozen `memory_overview` / `memory_content` formats that
  code PATCHes into the record. The overview's row format is a string contract
  with exactly one owner: the skill.
- `per_ingredient_outcomes` — required for a merge, since promotion's
  fixed-issue writes are sourced from those rows.
- `failure_notes` — for each failing item whose trace it read on the
  candidate: the kind of failure (`config`, `eval_data`, `judge`,
  `environment` or `noise`), the step that lost the item, and the failure
  pattern. Code stores them, and the planner gets them on its failure
  cards.

It reads numbers. It never re-derives them, and no arithmetic happens in its
context.

When the traces show a defect outside the harness (the same tool failure on
more than one item, or on the baseline and on the candidate), it records it
with the gateway operation `record_external_defect`, after the checks of the
playbook `a-defect-outside-the-harness`. Code reads the record back for the
planner and for the report ([architecture.md](architecture.md) section 8).

**Skill:** `kiln-harness-tuner-experiment-analysis` — reading delta / n / p / interval
rows, the caution and power judgment, weighing measurement holes, reading a
screen-out row correctly, merge attribution, and the frozen formats. The
template also names `references/analyzer.md` of the knowledge skill, so
that the analyst can name the failure pattern that the traces show.

**Blame.** A verdict that does not match its own numbers. Two shapes to look
for: a well-powered null read as a failure of the lever rather than as a signal
to enlarge the eval, and a screen-out row read as "the change hurt" when it
means "attribution was never measured". Both send the next planner in the wrong
direction, and both are visible in the experiment record.

---

## `promote_best`

**Dispatched** at the promotion gate, on every gate with `--gate-agent always`.
With `auto`:

- Under `quality`: when two or more candidates must be ranked. One candidate
  is decided by a code rule. When that rule cannot decide, or its winner
  carries integrity flags, the agent decides.
- Under `speed` and `cost`: a code rule decides, whatever the number of
  candidates. The agent decides only when the rule's winner carries
  integrity flags.

With `--use-train-labels-for-open-questions`, a potential automatic winner
also goes to the reviewer to check the actual change against owner policy.

**Given** `PromotionInput` — one `CandidateValTable` per candidate (rows are
candidate against the *current* baseline on `split=val`, computed by code),
each carrying its own `errors`, `skipped` and `ineligible` fields; the baseline
reference, kickoff guidance, actual owner answers and open questions.
For a provisional interpretation the reviewer receives the candidate's
`policy_hypotheses` and this run's `use_train_labels_for_open_questions`.
It checks the cited train evidence against the experiment and names each
question's verdict in `policy_reviews`. Missing or conflicting evidence
holds the candidate. A policy hypothesis requires a verified quality gain.
A promotion leaves its question open.

**Must return** `PromotionDecision` — `winner_rc_id` and
`winner_experiment_memory_id`, or both null, which is a valid outcome; a
`rationale` carrying the val metrics summary, which lands verbatim in the `val`
stats record; `regressed_issues`, status intent only, with code composing the
metric-free lines; and `blocked_on`, the open constraint id when the gate
escalates instead of judging.

Two rules the input enforces. A candidate listed as `ineligible` cannot win —
code blocks it regardless of the decision. And the agent may not claim "no
regressions" for an eval that appears in `errors`, because that eval was not
measured.

**Skill:** `kiln-harness-tuner-promote`. This is the one mid-loop agent allowed to read
the `baseline`- and `val`-tagged memory records.

**Blame.** The wrong run config becomes the baseline, and every later wave
branches from it. Look for a rationale that claims a clean sweep over a table
with holes in it, or an escalation on a constraint the guidance already
answered — the guidance is in the input precisely so that cannot happen.

---

## `report_writer`

**Dispatched** once, at a normal exit. A quota or auth stop, and a fatal
error after the first wave started, get a code-rendered fallback report with
no agent session. An interrupt (Ctrl-C) writes no report.

**Given** `ReportInput`, which embeds the full `RunStatus`: every wave, every
item, every promotion, the spend and the exit reason.

**Must return** `ReportMarkdown` — the report as markdown. **Code writes the
file** at `reports/kiln-harness-tuner-<run_id>.md` in the state folder
([install.md](install.md#where-the-tuner-keeps-its-files)) and appends a
code-computed spend appendix. A format-critical file is never written by an
agent. Code also appends why each arm stopped, and a trade-off table of the
screened candidates ([architecture.md](architecture.md) section 11). The agent
points at these tables and does not restate them.

It may read exit-time memory, including both val-carrying records, and it must
label their numbers val-grade.

Code also appends the `## Design review` section: the code detections and the
baseline reviewer's findings for each baseline of the run, and the
`## Questions for the owner (code-computed)` section: each question to the
owner, with its answer or its conservative fallback and the run’s policy
([architecture.md](architecture.md) section 11). On a classifier task, code
appends the `## Label spread (code-computed)` section too: the classes given
beside the classes expected, on train, for each baseline and for each
candidate with a collapsed row.

Code also appends the
`## Fix elsewhere: defects outside the harness (code-computed)` section when the task has an open defect record: each defect that the owner
must fix outside the tuner, with the train items that show it and what was
seen. The agent names each defect in one line and points at the section.
When the run created a sub-agent, code appends the
`## Sub-agents (code-computed)` section: each one with its tool, its task,
its model and its state against the final baseline
([architecture.md](architecture.md) section 20.6).

**Skill:** `kiln-harness-tuner-report`. Where the knowledge helps it explain
the run, the template names `references/report.md` of the knowledge skill.

**Blame.** Least costly to get wrong: a hard failure still ships a report, code
rendered from `RunStatus`. The failure that matters is a report that restates
spend or the clock instead of narrating them — those numbers are code's, and
the appendix is authoritative.

---

## `integrity_review`

**Dispatched** at the promotion gate, once per candidate whose prompt text
or input transform differs from the baseline's.

**Given** `IntegrityReviewInput`: the candidate's instructions, the
baseline's, the templates of the two input transforms when they differ,
and the evals' own criteria — judge prompts and eval config
steps, spec text, eval descriptions. Never item data: no input, output,
trace or score.

**Must return** `IntegrityReviewResult`: `flags`, one sentence each naming a
candidate instruction that paraphrases a judge's criterion or games how an
eval scores, and short `notes`. Each flag becomes an `integrity_flags` entry
(`review: …`) on the candidate's val table: a flag for the promotion agent,
never a block. A session that fails is itself a flag.

It runs with **no tools at all**: no MCP server (`--strict-mcp-config` and
no config) and every built-in tool disallowed, under the read-only settings,
with no scratch directory. Its API allowlist is empty by construction. Under
`codex exec` it has no MCP server either, but it keeps Codex's sandboxed
shell: a read-only workspace and no network.

**Skill:** none; the template is the whole procedure.

**Blame.** A missed paraphrase lets a gamed prompt reach the promotion agent
unflagged; the verbatim block in code still stands. A false flag costs the
promotion agent one `Integrity:` sentence.

---

## `generality_review`

**Dispatched** once per `experiment` item between the build and the train
measurement, when the built run config's prompt text, the template of its
input transform, the text of its attached skills, its attached code tools
or its attached sub-agents differ from its parent's
and the exact-match pre-check found no copy. Once more after a rebuild. And
once per baseline at setup, by the baseline audit: then `item_id` is `baseline-audit`, the parent
instructions are empty and every skill and code-tool file is shown whole, so
the baseline's own text is reviewed as if all of it were added.

**Given** `GeneralityReviewInput`: the candidate's instructions, the parent's,
`skill_changes` (what the build added to the skills' text: one block per
changed or new skill file, a unified diff against the skill version it replaces
or the whole file when it is new, at most 30,000 characters),
`code_tool_changes` (the same for the code tools: their code and the
description the model is shown, at most 20,000 characters),
`sub_agent_changes` (the same for the sub-agents: the tool description,
the sub-agent's prompt, output schema and input transform, and the files
of its own skills and code tools, at most 20,000 characters),
`input_transform_changes` (what the build added to the input transform's
template: the whole template, or a unified diff against the parent's), the task's own
instructions, the item's hypothesis, up to 12 TRAIN inputs that code read
from disk — the item's target items first, their ids in `target_items` — and
`train_expected`, those items' expected outputs. Never a val or test item, a
score or a trace.

**The exact-match pre-check** runs in code before this session, at no cost.
It searches the lines the build added for every train item's id, the ids and
long numbers in its input and expected output, every eight-word run of its
input and its longer expected values. A string in more than a fifth of the
train items is boilerplate and is not searched; a string the parent or the
task's instructions already have is not added. A match is a leak — the
finding starts `exact match:` — and the session is not dispatched.

**The trace-copy pre-check** runs in code at the same point. It searches the
train trace files of the parent run config for every eight-word run of the
lines the build added: in the judge's reason, in the agent's output and in
the user turns. Text that the parent or the task's instructions have, a
train input, text of a tool result, and text in the traces of many items
are not a copy ([architecture.md](architecture.md) section 4 has the
rules). A match is a leak — the finding starts `trace copy:` — and the
session is not dispatched.

Code reads skill text through Kiln's skill file routes in shared-role mode and
from the project directory in gateway mode. It checks `SKILL.md`, the
`references/` files and the text files under `assets/`. A binary asset is not
read, and neither is an asset over 256 KiB, so a change to one is not reviewed.
A skill is immutable, so the same skill ids mean the same text. When changed
skills cannot be read, the prompt is reviewed alone and the record says so.

**Must return** `GeneralityReviewResult`: `leaks`, one sentence each quoting
text the build ADDED that memorises the train set or games the measurement —
a train item's entity, id or expected answer, a case-by-case rule that fits
only the observed items, wording aimed at a grader — and short `notes`.
The `notes` go on the wave log's `generality` event, not on the record.
The rules are the same for the prompt and for skill text. Naming a tool, a
skill or a field the prompt needs is not a leak. Neither is a rule that many
expected outputs follow, written as a kind of input and the decision for it:
the expected outputs are the owner's policy, so the planner treats such a
rule as an ordinary arm, not an open question.

On a leak, code sends the findings to `create_experiment_rc` for **one**
rebuild and checks the rebuild. A rebuild that still leaks ends the item
`dead_end` before any train spend, the record stamped `— DEAD END (generality:
…)`. A run config reused from an earlier run (`existing_rc_id`) is reviewed too
but never rebuilt: reuse measures that exact run config, so a leak ends the
item `dead_end` at once. Every finding lands on the experiment record as a
`generality:` line, carried past the verdict, so the planner reads it. A review
that cannot run, or prompts that cannot be read, let the item go on to its
measurement; the record says the check did not run.

It runs with **no tools at all**, like `integrity_review`. It never sees the
evals' criteria or judge prompts, so it catches train-set memorisation;
paraphrased criteria and judge gaming stay the job of `integrity_review` at
the val gate.

Under `claude -p` it runs on **`sonnet`** by default, not `opus` like the
other roles.
`--agent-model generality_review=MODEL` overrides it.

**Skill:** none; the template is the whole procedure.

**Blame.** A missed leak lets a memorised prompt spend a train measurement and
reach the val gate, where `integrity_review` and val itself are the remaining
filters. A false leak costs one rebuild, and — when the rebuild is flagged
again — the arm. On a reused run config it costs the arm at once.

---

## `baseline_review`

The run's displays, the report and the flag call this step the **design
review**.

**Dispatched** once for each baseline, at the top of a wave, before the
planner: at wave 1, and on the wave after a promotion, because a new
baseline can remove a smell or add one (`smells.ensure_baseline_reviewed`;
[architecture.md](architecture.md) section 18). The smell detectors in code
run first, and their detections are in the input. No session is
dispatched, and the review is recorded with its reason, when:

- `--no-design-review` turns it off (`off`);
- the wave is the wrap-up wave, the last one (`skipped`): no later wave
  would use the review;
- memory already holds `smell` issues of this run config, from an earlier
  run on the same baseline (`skipped`, "already reviewed").

The detectors run in each of these cases.

**Given** `BaselineReviewInput`: the baseline run config id; `detections`,
the facts that the detectors found; `samples`, for each active eval up to 4
of the baseline's stored train items and 20 in all, taken in the order of
the train set and never chosen by score; `known_smells`, the id of each
smell document; `earlier_issues`, the open smell issues of the
baselines that this one replaced and that need a reader, at most 15, each
with its id, its smell, the earlier run config and its text; and
`known_owner_questions`, the questions to the owner that memory holds for
the task, each with its status and answer. Everything
else it reads for itself, through its gateway
operations: the run config, its prompt, its skills, its tools and their
definitions, and the train traces of the samples (and more, when a smell
needs more evidence).

**Must return** `BaselineReviewResult`:

- `findings`, one `SmellFinding` for each smell that the evidence shows:
  the smell id, the `evidence` with counts, `where` it was seen (train item
  ids, tool names, `prompt`, skill names) and the `confidence` in words. A
  finding states no fix: the smell document links to the remedies, and the
  planner chooses.
- `detection_checks`, one `DetectionCheck` for each detection: `holds` is
  true, false, or null when reading cannot tell, with a one-sentence note.
- `issue_checks`, one `SmellIssueCheck` for each earlier issue: `shows` is
  true when the present baseline still shows the smell, false when it does
  not, or null when reading cannot tell, with a one-sentence note.
- `notes`, a design issue that fits no smell.
- `owner_questions`, what only the owner can decide, each from a finding:
  the question, `why` (the passages and where), the `smell`, two to four
  options each with its `effect`, and `default`, the index of the option
  that changes least. No option is "Other": the display adds it. A
  question in `known_owner_questions` is not asked again. Code keeps at
  most 5 new ones, writes each as a memory record, and asks them before
  wave 1 when the app can ask ([architecture.md](architecture.md) section
  18.7).

**Code writes the issues.** The role has no write of any kind. Code checks
each smell id against the smell documents of the knowledge skill and drops
a finding with an unknown id (event `smell_unknown`). It merges two
findings of one smell and keeps at most 15. Then it writes one `smell`
issue for each finding (`memory.record_smell`): tags `issue`, `p1`,
`smell`, `smell_<id>` and `audited_rc_<rc>`, bound to no eval, so that the
planner can plan a fix arm on it. An open issue of the same smell and run
config is not written twice. A write that fails keeps the other issues,
and the review's reason names it.

**Code closes the earlier issues.** A smell issue of an earlier baseline
is closed when the present baseline no longer shows the smell
([architecture.md](architecture.md) section 18.6). For a smell that only
code detects, code decides alone: each of its detectors could tell, and
none fires. For a smell that an agent detects, the reviewer decides with
`shows: false`, and code checks that each detector of the smell could
tell and that none fires. A finding of the smell in the same review
keeps the issue open, for both kinds. Code writes the `FIXED:`
prefix and one line with its own basis (`memory.close_smell`). Any other
reading keeps the issue open.

The review gets one retry, and none after
a time-out or a result that cannot be read, because it sits before the
planner on the run's clock.

**What it reads, and what it does not.** Its gateway operations are reads
only, on train records only: it is not a val reader. It reads train traces
as files, like the planner. It does not get `get_train_expected` or
`get_task_run`: an expected output serves only to judge whether an answer
is right, and the reviewer must not judge that, or diagnose why an eval
item failed. It runs under the read-only settings, with the trace-folder
read rule of the trace readers. The `get_train_expected` calls of other
roles write `_expected/` files in the trace folder. The dispatcher denies
the reviewer that folder for each agent CLI
([architecture.md](architecture.md) section 18.5), and its skill tells it
not to open them.

**Skill:** `kiln-harness-tuner-baseline-review`. The template names
`references/smells.md` of the knowledge skill.

**Blame.** A missed smell is one design issue that the planner does not
read about. The code detections and the failures still reach it. A false finding costs one `smell` issue,
which the planner reads as evidence, not as a verdict, and which an arm
must still measure. A review that fails, or does not run, costs nothing
but the review: the run goes on with the code detections, and the report
states why. The report's `## Design review` section shows each finding with its
issue id, and the reviewer's reading of each detection.

---

## What every agent is forbidden

Parts of this list appear in five templates (`batch_plan`, `eval_build`,
`probe`, `create_experiment_rc`, `analyze_experiment_results`). Not every
template carries every line.

- **Never pass `split=val` or `split=test`** to any eval API. Val belongs to
  the promotion gate; test belongs to nobody in the loop. Enforced: no gateway
  read and no gateway eval job takes a split, so every answer holds train
  records only; the project files are not readable.
- **Never read the `val`-tagged memory record**, and, except at the promotion
  gate and the report, never read the `baseline`-tagged one either — the
  baseline run-config id arrives in the input.
- **Never ask a person anything.** An unresolved question goes in
  `open_questions` and becomes a constraint record with a re-ask condition.
- **Discovery memory writes only** — `lesson`, `dead_end`, a new `issue`.
  Lifecycle writes are code's.
- **Kiln through the gateway only.** Each role has its typed
  gateway operations (`kiln-harness-tuner-gateway`) and no generic Kiln API tool; a
  refusal is final. If an operation is missing, say so instead of going
  looking.
- **Traces are files.** `get_train_results`, `get_task_run`
  and `run_task` write each train trace to a file in the run's
  `scratch/traces/` and answer with its path and a one-line summary. The
  planner, the builder, the probe, the analyst, the eval builder and the
  baseline reviewer `Grep` those files and `Read` a line range (under
  OpenCode, `Read` only); a cost question
  starts from the run config's `_stats.md`. No answer is over 40,000
  characters: lists come in pages, and any other large answer in pieces
  (`get_answer_part`).
- **Learn the rule from a train label; never copy the label.**
  The planner, the builder, the probe and the analyst can read a train
  item's expected output (`get_train_expected`). A train item's id, number,
  sentence or expected value written into a prompt, a skill or a code tool
  is a leak: the generality check's exact-match pre-check finds it before
  any train spend.

The memory scopes, train-only reads, validated writes and (with
`--model-policy` or `--models keep`) the models an arm may use are enforced by the gateway in
code ([architecture.md](architecture.md) section 12). The promotion agent,
the report writer and the baseline reviewer have read operations only. The
others hold on the skills alone.

## Per-role model and effort

Every dispatch runs at one model and one reasoning effort, pinned in code so
that runs do not differ across machines. Under `claude -p` the model is
`opus` for every role except `generality_review`, which is `sonnet`
(`AGENT_MODEL` and `AGENT_MODEL_DEFAULTS`). Under Codex and OpenCode the
model is the one named in `--agent-cli`, or the CLI's own default. A model
named in `--agent-cli` also replaces Claude's defaults
([agent-cli.md](agent-cli.md) section 9). The effort is `high` for
every role unless `--agent-cli` names one (`AGENT_EFFORT`). `--agent-model ROLE=MODEL` and
`--agent-effort ROLE=EFFORT` override per role, repeatably; an unknown role
fails at startup rather than silently keeping the default. The roles are the
keys of `AGENT_TIMEOUTS_SECS`, and `--agent-model`'s help text lists them.

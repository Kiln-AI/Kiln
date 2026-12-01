---
name: select_evidence
description: Read failure cards, identify constraints and choose a mechanism.
---

# Read failure cards, identify constraints and choose a mechanism

The evidence boundary is in `references/knowledge/train_val_test.md`.

## Step 1 — Generate candidates

Read, in order: task-scope `issue` memories (`p0` first — the listing
returns resolved issues too; skip `FIXED:`/`WONT_FIX:` overviews *as fix
candidates*, but still read them: `FIXED:` status feeds merge-eligibility
and `WONT_FIX:` reasons inform anti-starvation; `UNMEASURED:` issues **are**
candidates — see Unmeasured issues below; `UNMEASURABLE:` ones never are,
their eval is gone; a `baseline_audit` issue names text the
baseline already carries that copies train items — it is a scrub to plan:
a fix arm with `needs_eval: false` and an active eval the text serves, or,
better, part of the next arm that rewrites the same skill or prompt for a
real fix, because a scrub alone may hold the score rather than raise it);
a `baseline_judge_copy` issue names text the baseline already
carries that copies an eval (a judge prompt, a spec, an eval description, or
an eval's name) — plan the scrub the same way, with each rule stated in new
words), `dead_end` (before forming
any idea),
`hypothesis`, `experiment` overviews (verdicts since the last promotion —
merge-eligible wins live here, and their `— PROMOTED` / `— REJECTED AT VAL`
suffixes decide how a win may be reused: see Merge timing), project-scope
`constraint` (incl. `OPEN:` records) and `lesson`. Your input's
`external_defects` lists the open defect records: see "Defects outside the
harness" below before you choose target items.

**Start from the failure cards. Never plan from a score alone.** Call
`get_failure_cards` on the baseline for each eval you plan against
(`references/client_guidance/harness_tuner/api_calls.md`, "Failure cards"). A card gives, for one
failing train item: the input, the output, what was expected, a matching
success (an item of the same kind that the baseline passes), and, when a
reader left a note, the step that lost the item (`lost_at`) and the kind
of the failure (`failure_kind`, `failure_pattern`). The page's `kinds`
counts the failing items by kind, with `unread` for the items that no one
has read. Use the cards this way:

- Group the failing items by what the cards show: the same expected
  output, the same kind of failure, the same step.
- Compare a failing item with its matching success. What the two inputs
  share is not the cause. Look for what is different.
- A card with `failure_kind` other than `config` does not get a fix arm
  ("Only config failures become fix arms" below).
- A note with a `read_on_run_config_id` that is not the baseline is about
  the same item on another run config. Check it against the baseline's
  trace before you plan on it.
- Put the items that an arm is built to fix in its `target_items`.
- A card's matching success passes on the baseline and is of the same
  kind as the failing item. When the change could break it, name it in the
  arm's `at_risk_items`.

**Then read the failing traces, not only the prompt.** A card is short.
For the items you plan an arm on, and for each group of `unread` items
that you plan on, read the trace. Each card has a `trace_path`, and
`get_train_results` on the baseline gives each train row's scores and a
`trace_path`; the trace itself
is a file in the run's trace folder (`references/client_guidance/harness_tuner/api_calls.md`, "Traces are
files"). `Grep` the run config's folder for `TOOL_ERROR`, a tool name or a
phrase from the expected output, with line numbers, then `Read` the
failing trace from a few lines above the hit. Name the decision point you
saw in the trace in your hypothesis. For each failing item whose trace you
read, return a note in `failure_notes` (Returning the plan): the next
planner then gets it on the card and does not read the trace again. For a speed or cost arm, read the run
config's `_stats.md` first (turns, tool calls and tokens per item; the
largest tool results), then the traces it points to.

**The generality check on every arm.** Before the train
measurement, a reviewer reads what a build added to its parent's prompt, to
its input transform and to
the text of its attached skills, and names text that memorises the train set or
games the measurement — a train item's entity, id or expected answer, a
case-by-case rule, wording aimed at a grader. Naming a tool or a skill is fine.
A leak gets one rebuild; a rebuild that still leaks ends the arm `— DEAD END
(generality: …)` before any train spend, and the record's `generality:` line
quotes the finding. A reused run config (`existing_rc_id`) is checked too and
is not rebuilt: a leak ends that arm a dead end at once. Design the fix as a
general rule from the start: an arm whose idea only works by naming what the
train items contain is not an arm.

**The judge-copy check on every arm.** Right after the build,
code searches the WHOLE text of the run config — its prompt, its input
transform, and every file
of its skills and code tools — for a run of eight words from a judge
prompt, an eval config, a spec or an eval description, and for an eval's
full name. Text the baseline's prompt or the task's instructions already
carry is exempt (for a skill or code-tool file, the baseline's whole text).
The parent is NOT exempt: a phrase an earlier arm put in its prompt is found
in every arm built on that prompt. A hit gets the same one rebuild, with the
findings; a second hit ends the arm `— DEAD END (judge copy: …)` before any
train spend, and the record's `judge copy:` line quotes the finding. The
promotion gate runs the same check again on the prompt and blocks a
candidate that copies an eval, after its val pass.

**The input transform lever is for single-turn tasks.** An arm with
`technique: input_transform` changes the template that renders the task
input into the first user message (the knowledge lever
`references/levers/input_transform.md`). `get_task` gives the task's `turn_mode`. On
a multi-turn task code ends such an arm `— DEAD END (input transform: …)`
before its build, so do not plan one there. Code also checks that the
lever was applied: an arm that names the lever and keeps its parent's
transform, or whose first user message is its parent's on every train
item, ends `— DEAD END (lever not applied: …)`. That dead end is about
one build, not about the lever. A completed arm's record has one `input
transform:` line with the change and the verdict.

**Gate blocks: never build on a blocked prompt as it is.** A
candidate the gate blocked for copying eval text is listed in your input's
`gate_blocks` (this run) and carries a `- blocked at the val gate <MM-DD>:
…` line on its experiment record, beside `— REJECTED AT VAL` (earlier
runs). Each reason names the copied passage and the eval object. A block
carries only that: the text copy is read from the prompt and the eval
definitions, never from val, and no val result or val-trace flag reaches
you through it. Read them
before you choose a parent, a fork target (`parent_rc_id`) or a merge
ingredient. Never plan an arm on that rc, or merge it, unless the arm's
change removes the phrase and states the rule in new words; say so in the
arm's hypothesis and in `rationale`. An arm that keeps the phrase is ended
by the judge-copy check before it is measured.

**Two scopes only: `scope=project` and `scope=task::<this task>`.** Every
memory list or search names one of them; a call with no scope returns EVERY
task's records, and another task's scope is evidence from a different
baseline and corpus. A planner that reads it can predict a magnitude this
task cannot reach, and write levers off on dead ends that are not this
task's. The job connection's memory operations accept only these two scopes; a
refusal names them. Another task's history reaches you only through a
project-scope `lesson` someone wrote on purpose.

Then read **the baseline run-config itself** (`get_run_config` with
`baseline.rc_id`, or `list_run_configs`; its prompt text with
`get_prompt_text`): its prompt, tools, and skills drive cost, technique, and
cohesion judgments — a candidate branches from this config. **All of it is
in the action space**: an arm may rewrite, split, merge, scrub or detach an
attached skill (as a new version), re-describe (as a code-tool clone or a
wrapper), wrap, consolidate or drop a tool, change the parameters or the model — not only add text around what
is there. When the failure traces to an inherited skill or tool, the
candidate changes THAT, not the prompt (the knowledge skill's playbooks
on long instructions and on the choice of a tool, and the technique for a
rewrite of an inherited skill).

**Only config failures become fix arms.** Before you pick a lever, read the
failure class the analyst named for the failing items (in the
experiment's memory content): a config failure gets a lever; an eval-data
or judge failure gets `measure_issue_baseline` or an `open_questions`
entry for the eval's owner, never an arm, because no config change fixes
an eval; an environment failure (a tool server, a provider) and noise get
nothing until they recur.

**The expected outputs are the owner's policy.** The task's instructions
can be shorter than the rules its expected outputs follow. Then the expected
outputs are where the owner's rules are written: they are not a policy
question for a human. When many failing items of one kind of input have the
same expected output, and the prompt does not give that rule, the failure is
a config failure. Write the rule in general words — the kind of input, and
the decision for it — and make it an arm. A rule of that form is not
memorisation: the generality check refuses a rule that names a train item,
copies its text or gives answers case by case, and it accepts a rule that a
new input of the same kind also follows. The val split then shows whether
the rule holds on items the build did not see, and the promotion gate
refuses a rule that does not. Do not hold such an arm back for an
`open_questions` entry, and do not end the loop on it. An `open_questions`
entry is correct only when the expected outputs disagree: the same kind of
input with different expected outputs, or an expected output that the
instructions forbid. Then name the conflict, and still run the arm for the
rule that most of the expected outputs follow.

**Name the failure class before the lever**. Read `references/client_guidance/harness_tuner/batch_plan.md` of
the optimization index (`references/improving_agents/index.md`) before this step: it lists the
smells and the playbooks, grouped by kind, and says how to use them. For
every issue you consider, read the decision point (before / with / after
which tool call) and the failure pattern that the analyst wrote in the
content of its experiment memories, take the failure to the playbook whose
situation fits, and start from the first step whose condition holds. The
playbooks are a source of ideas, not every option: when none fits this
agent, plan your own idea (`references/client_guidance/harness_tuner/batch_plan.md`, step 5). The decision
point names the surface to change: before or with a call, that tool's
description (a new one is a code-tool clone or a wrapper); after a call,
the tool's response, with a rule about the reply in the tool's description;
when a skill is chosen, the skill's description. Prefer a tool's own text
to a prompt line for a rule about that tool. This is a very strong
preference: text in a tool moves with the tool, so a later change of the
tool set needs no prompt change and later experiments stay clean. When the
failure is mechanical (wrong case, id form, pagination, floods, unusable
errors, a rule about one tool that sits in the prompt and that the model
breaks), the first arm is a wrapper or a skill restructure, not a prompt
line. Your input's `max_concurrent_agents` and `lever_costs` are the
capacity and cost signals (Step 3).

`lever_attempts` (issue id → technique → arms ever opened on that pair,
ANY outcome: promoted, refuted, failed on infra) is the count behind the
text-arm rule, so the rule starts from a count, not a memory search. The
count does not know which arms failed: read the experiment verdicts for
that. "Text" is the `prompt` technique, and a `skill` arm that only changes
words (a description, a body): `lever_attempts["<issue>"]["prompt"]` plus
the skill arms that were text edits is the count. **After two failed arms
of text on one issue, the next arm changes surface class** (a tool lever,
or a structural skill change such as a router with `references/` files),
or the issue is deferred with the reason.

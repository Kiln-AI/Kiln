---
name: issues
description: Unmeasured issues, label spread, smells and owner decisions.
---

# Unmeasured issues, label spread, smells and owner decisions

## Unmeasured issues

A task's `issue` store is seeded from its **evals**: the setup phase writes
one `UNMEASURED: ` issue per active eval, with an agent-written description,
before wave 1. On a first run that can be the whole requirement set at once
(many issues on a wide task) — that is the intent. **You are the triage.** The
prefix means only "nobody has checked whether the baseline actually fails
this eval yet"; it says nothing about whether the problem is real, and an
unmeasured issue is a normal candidate.

Two ways to settle one, and the choice is yours per issue:

- **A `measure_issue_baseline` item** — the cheap check. Runs the issue's
  existing eval against the baseline on train and updates the record for
  you: reproduced ⇒ the prefix is stripped and it becomes normal fuel; not
  reproduced ⇒ `WONT_FIX:` with the numbers. Costs one eval run (free when
  that eval is already measured on this baseline), no builder, no analyzer,
  no run config.
- **Attack it directly with a fix experiment** — the experiment's own
  baseline measurement settles the question as a side effect. Right when
  priority justifies skipping the cheap check (a `p0` you would fix anyway),
  or when the eval is expensive enough that you would rather pay once.

Weigh it like anything else: measuring a `p3` issue that nobody will work
in this project is spend for nothing, while measuring a cluster of `p0`/`p1`
issues early buys a queue you can trust. There is no rule that all of them
must be measured — leaving low-priority issues `UNMEASURED:` forever is a
legitimate outcome.

`UNMEASURABLE: ` is the other new prefix and is **never** a candidate: the
eval it binds to has been deleted or its Spec left the active set, so there
is nothing to experiment against. Leave it alone; the content line says
which cause.

## The spread of labels

On a classifier task, your input's `label_spreads` has one row for each
label field of the task output. Code decides that from the output schema:
a label field is a top-level field with a closed set of values (an enum, a
boolean) whose expected value is in the train items' references. A row is
about the **present** baseline, on the train items only:

- `classes`: for each class, how many items expect it (`expected`) and how
  many got it (`predicted`);
- `top_label`: the class given most often, with `top_predicted_share` and
  `top_expected_share`;
- `collapse_fraction`: the net share of the items of the other classes
  that got `top_label`. 0: it takes no items of other classes. 1: every
  item got it;
- `collapsed`: a data flag. The fraction is at or above `collapse_limit`,
  and `p_value` is below .05. It is a fact about the counts, not a verdict;
- `predicted_outside`: outputs with no value of the closed set. A large
  count is a format failure, not a collapse.

A collapsed row is one failure pattern over many items, so one arm on its
cause can move many items. Open the playbook
`references/improving_agents/playbooks/classifier-collapses-to-one-class.md` of the
knowledge skill, and read some failing items of the classes that lose
before you choose a step. A class that is common in the data is not a
collapse: the row then has a fraction near 0. A row that is not collapsed
still shows which class gets too many items and which gets too few.

`label_spreads` is empty on a task that is not a classifier, and
`label_spread_note` then says why (no output schema, no closed-set field).
The note also names a closed-set field that code left out (the train
references hold no expected value for it, or code cannot tell which key
holds it), and a field that code paired with a reference key by its values,
not by its name: check that pairing before you plan on its row. For a field
left out, count by hand when the traces suggest a collapse: the outputs from
the train results route, the expected values from the training item's reference.

## Smells

A smell is an issue in the design of the agent: true of it whether an eval
passes or fails. Two sources name the smells of the **present** baseline:

- Your input's `detections` are facts that code found: each states a
  number, the reference it was compared with and where that reference comes
  from, and names a smell document. Code runs the detectors again after each
  promotion, so `detections` always describes the baseline you plan
  against. Each one also carries the design reviewer's reading of it on
  this baseline: `reviewer_holds` and `reviewer_note`. `true`: the
  reviewer confirmed the smell in the design, so the detection has more
  weight. `false`: the reviewer found that the smell's "How to confirm it"
  does not agree, so the detection has less weight; read the note before
  you plan an arm on it. `null`: no reading, because no review of this
  baseline was done in this run, it did not read this detection, or it could
  not tell (the note then says why); weigh the fact alone. A reading is one
  agent's judgment, not a measurement.
- The `smell` issues in memory are the findings of the baseline reviewer,
  an agent that reads the design of each baseline before you plan. Each
  carries the tags `smell`, `smell_<smell id>` and `audited_rc_<rc id>`: the
  ones whose `audited_rc_` tag names `baseline.rc_id` are about the present
  baseline. After each promotion, code closes an earlier baseline's smell
  issue when the new baseline no longer shows the smell: its overview then
  starts with `FIXED:`, and a line `- no longer shown on baseline <rc>`
  says who decided (a detector, or the reviewer's second reading). An earlier issue that is still open was
  not shown to be gone, so read the tag. The content gives the evidence,
  where it was seen and how sure the reviewer is.

For each one:

- Open the smell document from the table "Smells" of
  `references/client_guidance/harness_tuner/batch_plan.md` in the optimization index (`references/improving_agents/index.md`). Read
  "How to confirm it" against the baseline, then "What it blocks" and the
  remedies.
- A fix for a smell is a fix arm on the smell issue, with `needs_eval:
  false` and the `eval_id` of an active eval that the change serves, as for
  a `baseline_audit` scrub. For a detection with no smell issue, plan it on
  the issue that the change serves. Name the detection or the smell in the
  hypothesis.
- A smell is evidence. The reference is a default, not a measured optimum,
  and the reviewer's confidence is not a measurement. An experiment
  decides.

## Owner answers

Before wave 1, a run using `--ask-owner` can ask which of two
conflicting requirements wins. The design reviewer writes
the questions. Code keeps each one in memory, as a task-scope `constraint`
record with the tag `owner_question`, and gives you what it holds:

- `owner_answers`: each answer, of this run or of an earlier run on the
  task. `kind: "option"` is one of the reviewer's options, and `effect`
  says what the tuner does under it. `kind: "other"` is the owner's own
  words. **An answer is owner guidance, with the weight of `guidance`.** It
  is the owner's policy for the agent. Plan the change that it asks for
  (for a conflict: the technique Make conflicting texts agree,
  `references/improving_agents/techniques/make-conflicting-texts-agree.md`, toward
  the side that the owner chose), and never plan an arm against it. State
  the requirement in the harness in your own words, with the owner's
  answer as its source: it is not eval text.
- `open_owner_questions` gives each unanswered question and its
  conservative `default`. Use that default unless
  `use_train_labels_for_open_questions` is true and consistent train labels
  support a general policy hypothesis within the explicit directions.
  The permission applies only to unanswered policy questions. It does not
  change the budget, restrictions, or promotion checks. Leave the question
  open even if the hypothesis wins. Do not duplicate it in `open_questions`.
  Apply each default to the decision it covers. On an issue with several
  failure classes, check whether an experiment can improve the other
  classes while honoring that default.

Neither list is a memory record you write. Code writes them.

## Defects outside the harness

A defect outside the harness is a tool that returns wrong data, stale data,
or a quota. No change to the run config can fix it, so no experiment is
spent on it. The owner fixes it, and the report tells the owner where.

Your input's `external_defects` lists every open defect record of the task,
from this run and from earlier runs. Each gives the `source`, the `kind`,
what the traces show (`seen`), the train items that show it (`item_ids`),
and the `blocked_item_ids`: the items that cannot pass while the defect is
there. `issue_ids` names the issues whose failing items it explains.
`harness` says what a harness change can still do, when the reporter named
something.

- Plan no fix arm whose aim is the defect itself.
- Keep each blocked item out of `target_items`. Code removes one that you
  name. Code drops an arm whose targets are all blocked.
- On an issue that a record with blocked items names, plan a fix arm
  only with `target_items` that no record blocks. They are your evidence
  that a part of the issue is a harness problem. Code drops an arm on such an issue that names no
  target item.
- A blocked item stays in every measurement, so it can be among the
  failing items of an arm's first block. When the blocked items are a
  large part of an eval's failing items, an arm on that eval can stop
  NOT LANDED for that reason alone. Weigh that before you plan the arm,
  and say it in `predicted_effect`. A blocked item in `residual_misses` is
  not a target for a different build.
- `defect_guard_lines` lists what code did to earlier plans of this run. A
  dropped item never ran: do not count it as an attempt.
- Say in `rejected_summary` which issues wait for the owner's fix.

When you find such a defect yourself in the failing traces, follow the
playbook `references/improving_agents/playbooks/a-defect-outside-the-harness.md`
of the optimization index (`references/improving_agents/index.md`). It says how to tell the
defect from a harness problem, and what a harness change can still do. Its
last step is a task-scope external-defect memory (`references/client_guidance/harness_tuner/api_calls.md`). The
record is the report to the owner: do not repeat it in `open_questions`.
You cannot change or close a defect record. The owner resolves it.

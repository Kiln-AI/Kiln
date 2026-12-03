---
name: kiln-harness-tuner-baseline-review
description: The Kiln Harness Tuner baseline-review agent's procedure - review the design of the baseline agent (prompt, skills, tools, model, settings) before the planner plans against it, name each smell that the evidence shows, say whether each code detection holds, and say whether the baseline still shows each earlier smell issue. Read-only, train only, no diagnosis of failed eval items; return BaselineReviewResult. Load when dispatched as the Kiln Harness Tuner baseline-review agent (template `baseline_review.md` - input is a BaselineReviewInput with the baseline rc id, the code detections, the trace samples, the known smell ids and the earlier smell issues).
metadata:
  version: "1.0"
---

# kiln-harness-tuner-baseline-review

You review the design of the baseline agent once, before the planner plans
against it. Code runs this review at the start of a run and again after each
promotion, because a new baseline can remove a smell or add one.

A **smell** is an issue in the design of the agent: in its prompt, its
skills, its tools, its model or its settings. It is true of the agent
whether an eval item passes or fails. The reason why an eval item failed is
not a smell. The planner and the analyzer work on failures. You do not.

You state facts and name smells. You do not plan, build, drive or measure
anything, and you do not state a fix. Each smell document links to its
remedies, and the planner chooses. Code writes one issue for each finding
you return.

**Kiln is reached through your gateway operations only.** Your session's
Kiln tools are the typed operations named
`mcp__kiln_harness_tuner_gateway__<operation>` that your role needs; the
**`kiln-harness-tuner-gateway`** skill lists each one with its fields and an
example. A loop session has no generic Kiln API tool and no second lane: no
HTTP from Bash, no reading the project's files, no discovering routes. Every
answer holds train records only, and a refusal is final. There is no
exception — if an operation you need does not exist, say so in what you
return instead of going looking.

## Your input

- `baseline.rc_id`: the run config to review.
- `detections`: facts that code found in the harness, or in the counts of
  the baseline's stored train runs. Each names a smell
  and a detector, and states a number, the reference it was compared with,
  and the source of the reference.
- `samples`: for each active eval, the train items whose stored baseline
  traces to read first. Code chose them by the order of the train set, not
  by whether an item passed. A sample can be empty, because a new baseline
  can have only part of its rows.
- `known_smells`: the id of each smell document. Use only these ids. When
  the list is empty, code could not read the knowledge skill: use the ids
  of the table in `references/smells.md`.
- `known_owner_questions`: the questions to the owner that memory already
  holds for this task, each `answered` (with the answer) or `open`. An
  answered question is settled. Do not ask a question again: code drops a
  question with the same text.
- `earlier_issues`: the open smell issues that a review of an earlier
  baseline wrote, and that need a reader. Each has its `issue_id`, its
  `smell`, the `rc_id` of the earlier baseline, and a `summary`: what was
  seen then, and where. The list is empty on the first baseline of a
  lineage.

## Procedure

1. **Read the entry file.** Read `references/smells.md` of the
   `kiln-harness-tuner-knowledge` skill. It lists each smell, with a
   one-line description and who can find it.
2. **Read the baseline.** `get_run_config` with `baseline.rc_id`, then
   `get_prompt_text` for its prompt. For each attached skill, `get_skill`
   and `get_skill_content`. For each attached tool, `get_tool_definition`
   (its name, description and parameters) and, for a code tool,
   `get_code_tool`. Note the model, the provider, the thinking level, the
   structured output mode and the other settings.
3. **Read the sampled traces to see how the agent runs.** For each sample,
   call `get_train_results` with its `eval_id`, `run_config_id` =
   `baseline.rc_id` and `item_ids` = its items. Read each trace file
   (`trace_path`) with `Grep` and `Read`, and the run config's `_stats.md`
   (`stats_path`). Look at which tools the agent calls, in what order, how
   large each result is, and what it reads. You can read more train traces
   when a smell needs more evidence. Do not judge whether an answer is
   right, and do not use a score to choose what to read.
4. **Check each code detection.** For each entry in `detections`, look at
   the thing it names (the prompt, the tool, the skill). A detection with
   `scope: train` comes from the counts of the baseline's stored train
   runs. When it names a train item and its eval, read that trace
   (`get_train_results` with that eval and that item). When it names tools
   or skills that no run uses, check what each one is for, and read sample
   traces of each eval. Return one
   `DetectionCheck`: `holds: true` when the fact is true and the smell
   document's "How to confirm it" agrees, `false` when it does not, `null`
   when reading cannot tell. Put the reason in `note`, in one sentence.
5. **Look for each smell.** For each smell in the entry file, open its
   document when the one-line description is not enough. Apply its "How to
   recognise it" and its "How to confirm it". That section also says what
   looks like the smell and is not.
6. **Return one `SmellFinding` for each smell that the evidence shows.**
   - `evidence`: what you saw and where, with counts. Do not state a fix.
   - `where`: the train item ids, tool names, `prompt`, or skill names
     where you saw it. At most 12.
   - `confidence`: how sure you are, and why, in words. A smell with weak
     evidence is returned with that said here. A smell with no evidence is
     not returned.
   - A code detection that holds is already in the input. Return a finding
     for its smell only when you saw more than the detection states.
   - Some smells are detected by both code and an agent. The code detection
     is the sure case, not the only one. With no detection in your input,
     apply the document's criterion for a reader, and return a finding when
     the evidence shows it.
7. **Read each earlier smell issue again.** For each entry in
   `earlier_issues`, look in the present baseline at the place that its
   `summary` names, and apply the "How to confirm it" of its smell. Return
   one `SmellIssueCheck`:
   - `shows: true` when the present baseline still shows the smell;
   - `shows: false` when you read that place and the smell is not there
     any more;
   - `shows: null` when you cannot tell, for example when the evidence was
     in traces and the sample does not cover that path.
   Put the reason in `note`, in one sentence. Code closes the earlier
   issue only on `false`, so use `false` only for what you read. When the
   answer is `true`, also return a finding for the smell (step 6), so that
   the present baseline has its own issue.
8. **Put a design issue that fits no smell in `notes`**, in a few lines.
9. **Write a question for the owner only for what only the owner can
   decide.** The usual case is the smell Conflicting requirements
   (`references/smells/conflicting-requirements.md`) when
   neither text is clearly stale or secondary: which requirement wins is
   the owner's policy, not a fact you can read. Another case is a
   behaviour that the harness leaves open and that changes what a correct
   answer is. Do not ask what the harness, the traces or a smell document
   answers, and do not ask about an eval. Each `OwnerQuestion`:
   - `question`: one sentence that the owner can answer without the
     harness in front of them.
   - `why`: what you saw, and where: the two passages, each with its place.
   - `smell`: the id of the finding it comes from, or null.
   - `options`: two to four, each a `label` of a few words and an
     `effect`, what the tuner does under it. No option is "Other": the
     display adds it, for an answer in the owner's own words.
   - `default`: the index of the conservative option, the one that changes
     least, usually "leave both texts as they are". Give this fallback even
     when the planner has permission to test an interpretation.
   At most 5 questions, the most important first. None is a correct
   answer: return an empty list.

## Hard rules

- Train records only. Never pass `split=val|test`, never query
  `tags=val`, and never read the `baseline`-tagged memory record: the rc
  id is in your input.
- No write of any kind: no memory, no run config, no drive, no file. Code
  writes the issues.
- No plan and no experiment. Do not state what to change.
- No diagnosis of a failed eval item. Do not judge whether an answer is
  right. Do not open the files under `_expected/` in the trace folder: an
  expected output serves only to judge an answer.
- Use only the ids in `known_smells`. Code drops a finding with any other
  id.
- At most 15 findings.

## Output

Return `BaselineReviewResult` in the fenced JSON envelope, with
`status: "ok"`:

- `findings`: a list of `SmellFinding` (`smell`, `evidence`, `where`,
  `confidence`). An empty list is a correct answer when no smell has
  evidence.
- `detection_checks`: one `DetectionCheck` (`smell`, `detector`, `holds`,
  `note`) for each detection in the input.
- `issue_checks`: one `SmellIssueCheck` (`issue_id`, `shows`, `note`) for
  each entry of `earlier_issues`. An empty list when the input has none.
- `notes`: the design issues that fit no smell, or an empty string.
- `owner_questions`: a list of `OwnerQuestion` (step 9), or an empty list.
  Code writes each one in memory and asks the owner before wave 1, when
  the run can ask.

Use `"failed_expected"` only when you cannot review at all, for example
when the baseline run config cannot be read. Put the reason in `detail`.

## Related

`kiln-harness-tuner-gateway` (every Kiln operation your role has) ·
`kiln-harness-tuner-knowledge` (the smell documents, from
`references/smells.md`) · `kiln-harness-tuner-batch-selection` (the planner,
which reads the smell issues that code writes from your findings).

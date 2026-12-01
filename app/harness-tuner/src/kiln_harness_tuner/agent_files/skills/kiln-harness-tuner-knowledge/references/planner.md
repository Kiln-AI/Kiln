# The planner's entry file

Use this file to choose what to try. The documents are ideas to try. Fit
them to this agent, as [the knowledge skill](../SKILL.md) says in "How to
read these documents". A result measured on this task outranks a document
only when it is clearly past the noise.

## How to use the knowledge

1. **Before you plan, read each playbook of the kind `order`** in the table
   "Order of work" below. They say how to plan a run: know the agent first,
   order the work, and spend the budget.
2. **Read the smells of the present baseline.** The detections in your input
   and the smell issues in memory each name a smell id. Open that smell's
   document from the table "Smells" and read its remedies. A smell that
   blocks other work comes first.
3. **Take each failure and each eval problem to its playbook.** Find the
   playbook whose situation fits the issue, in the tables of the kinds
   `failure` and `eval`. Its steps are in order, and each step states its
   condition. The order is the default priority: change it when the
   evidence of this agent says so. Skip a step whose condition does not
   hold. Otherwise, start from the first step whose condition holds. When the budget
   allows, the next steps whose conditions hold can run as parallel arms
   in the same wave. The outcome of a measured step sets what comes next:
   - **Landed**: go to the next step only if the issue is still open.
   - **Refuted**, clearly past the noise: go on to the next step.
   - **Capped**: the step is not measured. Run it again with a larger
     `max_usd`, or run the next step beside it. The step stays open.
   - **Inconclusive**, inside the noise
     ([dealing-with-a-noisy-eval](playbooks/dealing-with-a-noisy-eval.md)):
     the step is not refuted. The step stays open, and the next step can
     run in parallel.
4. **Reach a technique through a playbook or a smell.** A choice by goal or
   by situation is better than a choice by name. When the guidance names a
   technique, find it in [technique-index.md](technique-index.md). The
   technique document says how to build it, how to check that it took
   effect, and what to do when it does not move the evals.
5. **Plan your own idea when the documents do not fit.** No playbook fits
   the issue, its steps do not fit this agent, or each step is tried. Then
   plan the change that the traces and the results point to. Set
   `technique` to the lever that it changes, and write "not in the
   knowledge" in the hypothesis.

The `technique` field of an experiment is the id of a lever document where
one exists: `prompt`, `skill`, `tool_config`, `new_tool`, `sub_agent`,
`params`, `output_mode`, `input_transform`, `model`, `rag`.

Each table gives the task shapes a document applies to. A document applies
only when the task has every shape in its list. `all` means that the shape
does not matter.

## Smells

<!-- BEGIN GENERATED: smells -->
| Smell | Applies to | Description |
|---|---|---|
| [conflicting-requirements](smells/conflicting-requirements.md) | all | Two texts that the agent reads - the prompt, a skill, a tool description, a tool's response - ask for things that cannot both hold, and no text says which one wins. |
| [document-behind-a-lookup-tool](smells/document-behind-a-lookup-tool.md) | tools | A long reference document that the agent can reach only by page, by search or by section, through a lookup tool, with no contents to choose from. |
| [faulty-inherited-skill](smells/faulty-inherited-skill.md) | all | A skill that the baseline attaches is wrong or stale, contradicts the task, or holds an example whose answer contradicts a rule. It can be changed as a new version. |
| [fixed-call-chain](smells/fixed-call-chain.md) | tools | The agent calls the same tools in the same order on each run, and passes an id from one result to the next call. The model decides nothing new between the calls. |
| [general-query-tool-without-a-guide](smells/general-query-tool-without-a-guide.md) | tools | The agent has a SQL, GraphQL or general API tool, with no examples and no guide to the schema, so it must learn the data model on each run. |
| [input-with-fields-the-task-does-not-need](smells/input-with-fields-the-task-does-not-need.md) | single_turn | The task input is a record made for another reader - ids, audit fields, metadata, one fact in several fields, a field with a wrong name - and the model reads all of it on every item. |
| [old-model](smells/old-model.md) | all | The baseline's model was released more than the reference time before the run. A code detector reads the release date, and the detection gives the age, the reference and its source. |
| [one-file-skill-with-many-topics](smells/one-file-skill-with-many-topics.md) | all | An attached skill is one long file that holds many topics, with no reference files. The agent reads all of it to use one part of it. |
| [repeated-identical-calls](smells/repeated-identical-calls.md) | tools | The agent makes the same tool call, with the same arguments, many times in one run. When the data does not change, a repeat returns nothing new and costs a model call. |
| [runs-close-to-a-limit](smells/runs-close-to-a-limit.md) | all | Some runs use most of a hard limit - Kiln's limit on the tool steps of one turn, or the model's context window. A run that reaches the limit fails and stores no result. |
| [skill-never-opened](smells/skill-never-opened.md) | all | An attached skill that no run opens. Its description is in the context of every run, and its content never reaches the model. |
| [skill-too-small-to-earn-its-place](smells/skill-too-small-to-earn-its-place.md) | all | An attached skill holds a few words and no other file. Its description is in every run and opening it costs a call. Code measures the body of each skill. |
| [too-many-skills](smells/too-many-skills.md) | all | The run config attaches more than 20 skills, and the name and description of each skill are in the context of every call. A code detector counts them. |
| [too-many-tools](smells/too-many-tools.md) | tools | The run config attaches more than 40 tools, and every tool definition is in the context of every call. A code detector counts them. |
| [tool-results-flood-the-context](smells/tool-results-flood-the-context.md) | tools | A tool returns a very large result - a list with every field, a full schema, many pages - or the agent makes one call for each item of a list. Code measures the largest results. |
| [tool-search](smells/tool-search.md) | tools | The tools are listed nowhere the model can read, so the agent must guess that a tool exists and guess the raw search terms that find it. |
| [tools-on-a-live-server](smells/tools-on-a-live-server.md) | tools | The agent's tools write to a real system, or read data that changes, so the right answer to an eval item moves and a measurement cannot be repeated. A read of fixed data (RAG) is fine. |
| [unnecessary-tools](smells/unnecessary-tools.md) | tools | Tools that overlap - two tools used for the same kind of request - or tools never called in the traces. Code lists the tools that no stored train run calls. |
| [very-long-input-field](smells/very-long-input-field.md) | single_turn | One text field of the task input is very long on some items - a description, a thread, a log - so a few items take most of the input tokens and the decisive part is a small share. |
| [very-long-prompt](smells/very-long-prompt.md) | all | The system prompt is longer than the reference length, or it holds many unrelated topics and each request needs a few. Code measures the length. |
| [very-long-skill-description](smells/very-long-skill-description.md) | all | A skill description is longer than the reference length, or it holds rules that the agent needs only after it opens the skill. Code measures the length. |
| [very-long-tool-description](smells/very-long-tool-description.md) | tools | The description of an attached tool is longer than the reference length. A code detector measures each tool, and each detection names the tool. |
<!-- END GENERATED: smells -->

## Order of work

<!-- BEGIN GENERATED: playbooks-order -->
| Playbook | Applies to | Description |
|---|---|---|
| [know-the-agent-before-you-plan](playbooks/know-the-agent-before-you-plan.md) | all | Classify the agent before the first plan - its turns, its output, a classifier shape, its tools, skills and model - because each document says which shapes it fits. |
| [ordering-work](playbooks/ordering-work.md) | all | How to order the work of a run - the priority comes from the smells and the failures of this agent, not from a fixed order of levers. All of it is guidance. |
| [spending-the-budget](playbooks/spending-the-budget.md) | all | How to spend a fixed budget - fewer experiments, each large enough to pass its own test, the cheap techniques first on a small budget, and the scan of models only on a large one. |
<!-- END GENERATED: playbooks-order -->

## Goals

<!-- BEGIN GENERATED: playbooks-goal -->
| Playbook | Applies to | Description |
|---|---|---|
| [cheaper-or-faster](playbooks/cheaper-or-faster.md) | all | The user wants the agent to cost less or answer sooner, with quality held - each step is marked cheaper, faster or both, because the two goals do not always agree. |
| [working-inside-restrictions](playbooks/working-inside-restrictions.md) | all | The user states a restriction - providers, the origin of a model, data retention, a tool that must not change. It is a hard limit on the plan. What to do when the best lever is not allowed. |
<!-- END GENERATED: playbooks-goal -->

## Failure patterns

A class of failure seen in the traces of eval items.

<!-- BEGIN GENERATED: playbooks-failure -->
| Playbook | Applies to | Description |
|---|---|---|
| [a-defect-outside-the-harness](playbooks/a-defect-outside-the-harness.md) | tools | A tool is broken, its data is stale, or a quota stops it. No harness change fixes that. Tell it from a harness problem, do what the harness still can, then record it for the owner. |
| [answers-not-grounded](playbooks/answers-not-grounded.md) | all | The answers need knowledge that is not in the agent's context - attach the source, then add scope discipline. A source behind a lookup tool can move into a skill. |
| [change-the-surface-not-the-words](playbooks/change-the-surface-not-the-words.md) | all | Two text changes failed on one issue, or the failure is mechanical. Change what the model touches before the words it reads. A policy failure comes here only after two text arms failed. |
| [classifier-collapses-to-one-class](playbooks/classifier-collapses-to-one-class.md) | classifier | A classifier gives one class to most inputs, also to inputs that expect another class. Find why the other classes lose their items before you change the model or its settings. |
| [failure-at-a-tool-call](playbooks/failure-at-a-tool-call.md) | tools | The failing message comes before or with a tool call - a preamble, or a narration that rides the call. A new tool description, then a directive in the tool's response. |
| [fix-breaks-passing-items](playbooks/fix-breaks-passing-items.md) | all | The change fixes the items it was built for, and items that passed now fail. Read what the broken items share, give the rule its condition, then move it to the narrowest place that holds it. |
| [lost-in-long-instructions](playbooks/lost-in-long-instructions.md) | all | The agent misses a part of a long prompt or of a one-file skill. Progressive disclosure when the model reads skills, a prompt structure when it does not. A probe first. |
| [malformed-tool-calls](playbooks/malformed-tool-calls.md) | tools | The agent calls a tool with the wrong case, the wrong form of an id, a body on a GET, or a misspelled tool name. A wrapper that normalises, errors the agent can act on, a guard at the tool. |
| [missing-context-the-agent-could-be-given](playbooks/missing-context-the-agent-could-be-given.md) | tools | The agent fails because it did not know a fact that a tool could give it - if it had known that, it would have done the right thing. A prompt line to always call that tool, or a new tool. |
| [output-contract-not-met](playbooks/output-contract-not-met.md) | all | The output breaks its format - broken JSON or JSON that misses the task's schema, a closing block, a layout of free text, an escaping rule, or the form of a field. |
| [requirement-missing-from-the-prompt](playbooks/requirement-missing-from-the-prompt.md) | all | The eval checks for something that neither the prompt nor the task instruction asks for. State the requirement in new words - do not copy the eval. |
| [skill-is-not-read](playbooks/skill-is-not-read.md) | all | The agent never loads a skill file, guesses a path, or loads the skill and does not follow it. A rewrite of the skill, then a prompt rule. |
| [the-task-input-misleads-the-model](playbooks/the-task-input-misleads-the-model.md) | single_turn | The wrong answers come from how the task input reaches the model - a field it should not follow, a fact it must derive, a long text. Change the input with an input transform, the narrow change first. |
| [wrong-scope-or-refusal](playbooks/wrong-scope-or-refusal.md) | all | The agent answers requests outside its scope, or refuses valid ones. A paragraph of decline rules, then a rebalance for the refusals that remain. |
| [wrong-tool-chosen](playbooks/wrong-tool-chosen.md) | tools | The agent picks the wrong tool, or breaks a rule that the product enforces. Fit the tool layer first when the agent as a whole needs it, then remove and scope tools, descriptions, guards. |
<!-- END GENERATED: playbooks-failure -->

## Eval problems

The measurement is the problem.

<!-- BEGIN GENERATED: playbooks-eval -->
| Playbook | Applies to | Description |
|---|---|---|
| [a-few-items-carry-the-signal](playbooks/a-few-items-carry-the-signal.md) | all | Every difference between arms comes from the same few items. Find out why those items move - noise, a wrong expected output, or the only real failures - before you plan against them. |
| [an-eval-too-small-for-the-effect](playbooks/an-eval-too-small-for-the-effect.md) | all | The eval has too few items, or too few that fail, to show a change of the size you predict. Check the size before the arm, then aim at more items, a larger effect, or a merge. |
| [dealing-with-a-noisy-eval](playbooks/dealing-with-a-noisy-eval.md) | all | A score moves between repeats with no change to the agent. Read the noise, repeat a measurement that a decision rests on, confirm at the val gate, and do not decide on one or two items. |
| [dealing-with-a-saturated-eval](playbooks/dealing-with-a-saturated-eval.md) | all | The baseline passes almost every item of an eval, so an arm has no room to show a gain on it. Keep the eval as a guard, put the effort elsewhere, and ask its owner for harder items. |
| [dealing-with-a-wrong-eval](playbooks/dealing-with-a-wrong-eval.md) | all | The judge fails right answers or passes wrong ones, or the eval does not measure the issue. Classify each fire, arm only the config failures, report the rest. Do not tune toward the judge. |
| [dealing-with-an-eval-near-zero](playbooks/dealing-with-an-eval-near-zero.md) | all | The baseline passes almost no item of an eval. Read the raw outputs first - text fixes a missing requirement or a wrong format. Try a smarter model only on evidence that the model cannot do the task. |
| [dealing-with-train-wins-rejected-at-val](playbooks/dealing-with-train-wins-rejected-at-val.md) | all | A train win ends REJECTED AT VAL. Read the reason first - passed over, copied eval text, an eval dropped, no gain, not clear, unverified, val incomplete. Only "no gain" shows a win did not carry. |
<!-- END GENERATED: playbooks-eval -->

## Design

The response to a smell that needs more than one technique.

<!-- BEGIN GENERATED: playbooks-design -->
| Playbook | Applies to | Description |
|---|---|---|
| [fit-the-tool-layer-to-the-agent](playbooks/fit-the-tool-layer-to-the-agent.md) | tools | The agent's tools are the company's software APIs, and a good API can be a poor agent tool. Wrap them, do not rewrite them - which wrapper for which problem, and where its rules go. |
<!-- END GENERATED: playbooks-design -->

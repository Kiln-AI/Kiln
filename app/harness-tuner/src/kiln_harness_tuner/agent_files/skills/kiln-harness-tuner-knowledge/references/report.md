# The report writer's entry file

Use this file when the knowledge helps you explain a run: why an experiment
was planned, what a smell means, or what a technique is.

- A smell names an issue in the design of the agent. A playbook names a
  problem or a goal. A technique names one optimisation.
- A document gives general knowledge and its conditions. The measured
  results of this run come from the run, not from a document.
- A prior in a technique or a playbook is one case from elsewhere. Do not
  present it as a result of this run.

The column "Applies to" gives the task shapes a document applies to. A
document applies only when the task has every shape in its list. `all`
means that the shape does not matter.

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

## Playbooks

<!-- BEGIN GENERATED: playbooks -->
| Playbook | Kind | Applies to | Description |
|---|---|---|---|
| [a-defect-outside-the-harness](playbooks/a-defect-outside-the-harness.md) | failure | tools | A tool is broken, its data is stale, or a quota stops it. No harness change fixes that. Tell it from a harness problem, do what the harness still can, then record it for the owner. |
| [a-few-items-carry-the-signal](playbooks/a-few-items-carry-the-signal.md) | eval | all | Every difference between arms comes from the same few items. Find out why those items move - noise, a wrong expected output, or the only real failures - before you plan against them. |
| [an-eval-too-small-for-the-effect](playbooks/an-eval-too-small-for-the-effect.md) | eval | all | The eval has too few items, or too few that fail, to show a change of the size you predict. Check the size before the arm, then aim at more items, a larger effect, or a merge. |
| [answers-not-grounded](playbooks/answers-not-grounded.md) | failure | all | The answers need knowledge that is not in the agent's context - attach the source, then add scope discipline. A source behind a lookup tool can move into a skill. |
| [change-the-surface-not-the-words](playbooks/change-the-surface-not-the-words.md) | failure | all | Two text changes failed on one issue, or the failure is mechanical. Change what the model touches before the words it reads. A policy failure comes here only after two text arms failed. |
| [cheaper-or-faster](playbooks/cheaper-or-faster.md) | goal | all | The user wants the agent to cost less or answer sooner, with quality held - each step is marked cheaper, faster or both, because the two goals do not always agree. |
| [classifier-collapses-to-one-class](playbooks/classifier-collapses-to-one-class.md) | failure | classifier | A classifier gives one class to most inputs, also to inputs that expect another class. Find why the other classes lose their items before you change the model or its settings. |
| [dealing-with-a-noisy-eval](playbooks/dealing-with-a-noisy-eval.md) | eval | all | A score moves between repeats with no change to the agent. Read the noise, repeat a measurement that a decision rests on, confirm at the val gate, and do not decide on one or two items. |
| [dealing-with-a-saturated-eval](playbooks/dealing-with-a-saturated-eval.md) | eval | all | The baseline passes almost every item of an eval, so an arm has no room to show a gain on it. Keep the eval as a guard, put the effort elsewhere, and ask its owner for harder items. |
| [dealing-with-a-wrong-eval](playbooks/dealing-with-a-wrong-eval.md) | eval | all | The judge fails right answers or passes wrong ones, or the eval does not measure the issue. Classify each fire, arm only the config failures, report the rest. Do not tune toward the judge. |
| [dealing-with-an-eval-near-zero](playbooks/dealing-with-an-eval-near-zero.md) | eval | all | The baseline passes almost no item of an eval. Read the raw outputs first - text fixes a missing requirement or a wrong format. Try a smarter model only on evidence that the model cannot do the task. |
| [dealing-with-train-wins-rejected-at-val](playbooks/dealing-with-train-wins-rejected-at-val.md) | eval | all | A train win ends REJECTED AT VAL. Read the reason first - passed over, copied eval text, an eval dropped, no gain, not clear, unverified, val incomplete. Only "no gain" shows a win did not carry. |
| [failure-at-a-tool-call](playbooks/failure-at-a-tool-call.md) | failure | tools | The failing message comes before or with a tool call - a preamble, or a narration that rides the call. A new tool description, then a directive in the tool's response. |
| [fit-the-tool-layer-to-the-agent](playbooks/fit-the-tool-layer-to-the-agent.md) | design | tools | The agent's tools are the company's software APIs, and a good API can be a poor agent tool. Wrap them, do not rewrite them - which wrapper for which problem, and where its rules go. |
| [fix-breaks-passing-items](playbooks/fix-breaks-passing-items.md) | failure | all | The change fixes the items it was built for, and items that passed now fail. Read what the broken items share, give the rule its condition, then move it to the narrowest place that holds it. |
| [know-the-agent-before-you-plan](playbooks/know-the-agent-before-you-plan.md) | order | all | Classify the agent before the first plan - its turns, its output, a classifier shape, its tools, skills and model - because each document says which shapes it fits. |
| [lost-in-long-instructions](playbooks/lost-in-long-instructions.md) | failure | all | The agent misses a part of a long prompt or of a one-file skill. Progressive disclosure when the model reads skills, a prompt structure when it does not. A probe first. |
| [malformed-tool-calls](playbooks/malformed-tool-calls.md) | failure | tools | The agent calls a tool with the wrong case, the wrong form of an id, a body on a GET, or a misspelled tool name. A wrapper that normalises, errors the agent can act on, a guard at the tool. |
| [missing-context-the-agent-could-be-given](playbooks/missing-context-the-agent-could-be-given.md) | failure | tools | The agent fails because it did not know a fact that a tool could give it - if it had known that, it would have done the right thing. A prompt line to always call that tool, or a new tool. |
| [ordering-work](playbooks/ordering-work.md) | order | all | How to order the work of a run - the priority comes from the smells and the failures of this agent, not from a fixed order of levers. All of it is guidance. |
| [output-contract-not-met](playbooks/output-contract-not-met.md) | failure | all | The output breaks its format - broken JSON or JSON that misses the task's schema, a closing block, a layout of free text, an escaping rule, or the form of a field. |
| [requirement-missing-from-the-prompt](playbooks/requirement-missing-from-the-prompt.md) | failure | all | The eval checks for something that neither the prompt nor the task instruction asks for. State the requirement in new words - do not copy the eval. |
| [skill-is-not-read](playbooks/skill-is-not-read.md) | failure | all | The agent never loads a skill file, guesses a path, or loads the skill and does not follow it. A rewrite of the skill, then a prompt rule. |
| [spending-the-budget](playbooks/spending-the-budget.md) | order | all | How to spend a fixed budget - fewer experiments, each large enough to pass its own test, the cheap techniques first on a small budget, and the scan of models only on a large one. |
| [the-task-input-misleads-the-model](playbooks/the-task-input-misleads-the-model.md) | failure | single_turn | The wrong answers come from how the task input reaches the model - a field it should not follow, a fact it must derive, a long text. Change the input with an input transform, the narrow change first. |
| [working-inside-restrictions](playbooks/working-inside-restrictions.md) | goal | all | The user states a restriction - providers, the origin of a model, data retention, a tool that must not change. It is a hard limit on the plan. What to do when the best lever is not allowed. |
| [wrong-scope-or-refusal](playbooks/wrong-scope-or-refusal.md) | failure | all | The agent answers requests outside its scope, or refuses valid ones. A paragraph of decline rules, then a rebalance for the refusals that remain. |
| [wrong-tool-chosen](playbooks/wrong-tool-chosen.md) | failure | tools | The agent picks the wrong tool, or breaks a rule that the product enforces. Fit the tool layer first when the agent as a whole needs it, then remove and scope tools, descriptions, guards. |
<!-- END GENERATED: playbooks -->

## Techniques

Dormant techniques are not listed.

<!-- BEGIN GENERATED: techniques -->
| Technique | Levers | Applies to | Cost | Description |
|---|---|---|---|---|
| [add-a-reranker](techniques/add-a-reranker.md) | rag | all | low | Put a reranker model on a RAG config - search for more candidates, keep the best few - when the right chunk is found but not near the top of the results. |
| [add-computed-input-features](techniques/add-computed-input-features.md) | input_transform | single_turn | low | An input transform that computes a fact in code - a combined flag, a count, a sum, a comparison - and gives it to the model as a named line, so the model does not derive it on each item. |
| [add-the-missing-requirement](techniques/add-the-missing-requirement.md) | prompt | all | low | One prompt rule, in new words, for a requirement that the eval checks and that neither the prompt nor the task instruction asks for. |
| [answer-only-from-the-source](techniques/answer-only-from-the-source.md) | prompt | all | low | A short prompt rule of scope discipline - answer from the attached source, and say so when the source does not cover the question. |
| [attach-the-knowledge-source](techniques/attach-the-knowledge-source.md) | tool_config, skill | all | medium | Give the agent the knowledge its answers need - attach an existing search or RAG tool, or write the knowledge into a skill - when the answers are not grounded. |
| [cap-and-preview-wrapper](techniques/cap-and-preview-wrapper.md) | new_tool | tools | medium | A wrapper that returns only what this agent needs from a large tool result - a trim that says when it cut and how to get more, a capped preview with a follow-up, or an error when it is too large. |
| [cheap-reader-for-a-large-source](techniques/cheap-reader-for-a-large-source.md) | sub_agent, tool_config, prompt | tools | high | A sub-agent on a cheap model reads a large source - a long document, a large search or tool result - and returns only the lines that the main agent needs. |
| [consolidate-tools](techniques/consolidate-tools.md) | new_tool, tool_config | tools | high | Replace many narrow or overlapping tools with a few general wrappers by job, each with the product's policy inside - its permission checks, guards and defaults. |
| [cut-long-input-text](techniques/cut-long-input-text.md) | input_transform | single_turn | low | An input transform that passes only the first part of a very long text field, and says in the message that the text was cut, when the task can be decided from that part. |
| [decision-model-for-a-classifier](techniques/decision-model-for-a-classifier.md) | model | single_turn, structured_output, classifier, no_tools | medium | Run a classifier-shaped task on a decision model - a fast, cheap model that returns a prediction from a fixed set, not text - when cost or latency matters. |
| [decline-rules-paragraph](techniques/decline-rules-paragraph.md) | prompt | all | low | One prompt paragraph that states the agent's scope as rules - what it does, what it declines, how it declines, and what is not a reason to decline. |
| [deep-work-in-a-stronger-sub-agent](techniques/deep-work-in-a-stronger-sub-agent.md) | sub_agent, prompt | all | high | A fast, cheap main agent hands one hard, well-scoped part of the work to a sub-agent on a stronger model or a higher thinking level, and gets a short report back. |
| [directive-in-the-tool-response](techniques/directive-in-the-tool-response.md) | new_tool | tools | medium | A wrapper whose response states the tool's own status for the reply - derived facts, a fixable error, or how the tool works - as facts about the result, not as orders to the agent. |
| [document-into-a-skill](techniques/document-into-a-skill.md) | skill, tool_config | tools | medium | Move a long reference document that sits behind a lookup tool into a skill - a contents body with key terms, one reference file per section - and drop the tool. |
| [errors-the-agent-can-act-on](techniques/errors-the-agent-can-act-on.md) | new_tool | tools | medium | A wrapper that turns a raw tool error into an error the agent can correct from - what was wrong, the valid values or nearest matches, and what to do next. |
| [faster-provider-for-the-same-model](techniques/faster-provider-for-the-same-model.md) | model | all | low | Serve the same model from another provider - a faster one, or a cheaper one - with the harness unchanged, when the run allows that provider and the goal is latency or cost. |
| [fixed-return-form-for-a-sub-agent](techniques/fixed-return-form-for-a-sub-agent.md) | sub_agent | all | low | Give a sub-agent an output schema, so the main agent gets the same named fields from each call - the result, the evidence, and what was not done or not found. |
| [guard-tool-calls-at-the-boundary](techniques/guard-tool-calls-at-the-boundary.md) | new_tool, prompt | tools | medium | A check in a wrapper that refuses a call which breaks a rule the product enforces, with an error that says why, and the rule moved from the prompt into the tool's description. |
| [guide-skill-for-a-tool-set](techniques/guide-skill-for-a-tool-set.md) | skill | tools | medium | A side skill that describes the agent's tools by progressive disclosure - which tool for which work, then one leaf file per tool or per query area. |
| [keep-only-the-fields-the-task-needs](techniques/keep-only-the-fields-the-task-needs.md) | input_transform | single_turn | low | An input transform that passes the model the fields that decide the answer, one field for each fact, and leaves out ids, audit data, metadata and empty fields. |
| [long-prompt-into-a-skill](techniques/long-prompt-into-a-skill.md) | skill, prompt | all | medium | Move the topics of a long prompt into a skill by progressive disclosure - a short prompt, a router body, one reference file per topic, a path index. |
| [make-conflicting-texts-agree](techniques/make-conflicting-texts-agree.md) | prompt, skill, new_tool | all | low | Settle a conflict between two texts that the agent reads - change the text that loses, so that the requirement is stated in one place - when it is known which text wins. |
| [model-swap-inside-a-class](techniques/model-swap-inside-a-class.md) | model | all | high | Lock one model of the class the task needs, tune the harness on it, then scan the class again for a model that is better, cheaper or faster with that harness. |
| [new-tool-description](techniques/new-tool-description.md) | new_tool | tools | low | A new description for a tool - a code-tool clone, or a wrapper - for a failure at a call. A rule in the tool moves with the tool, so the prompt does not change with the tool set. |
| [normalize-inputs-wrapper](techniques/normalize-inputs-wrapper.md) | new_tool | tools | medium | A wrapper that accepts the input forms the agent sends - case, aliases, display numbers, types - maps each to what the tool needs, and names the valid values when it cannot. |
| [one-general-rule-per-edit](techniques/one-general-rule-per-edit.md) | prompt, skill | all | low | A text edit states one general rule, with its reason and its source, and replaces text - not one rule for each failing case. |
| [policy-as-step-by-step-procedures](techniques/policy-as-step-by-step-procedures.md) | prompt, skill | all | low | Rewrite a policy that is written as prose into numbered procedures, one for each type of request, with yes-or-no conditions and a check after each fix. |
| [prune-one-group-at-a-time](techniques/prune-one-group-at-a-time.md) | prompt, skill, tool_config | all | low | Find what helps in a large harness - remove one group (a prompt section, a skill, a set of tools) on each arm and measure it, or add groups one at a time to a bare base. |
| [rag-or-a-skill-for-a-knowledge-source](techniques/rag-or-a-skill-for-a-knowledge-source.md) | rag, skill | all | medium | Choose how the agent gets a body of documents - all in the prompt, a skill with one level of contents, or a RAG search tool - by its size in tokens and by the kind of question. |
| [remove-a-misleading-input-field](techniques/remove-a-misleading-input-field.md) | input_transform | single_turn | low | An input transform that leaves out, or renames, one input field that leads the model to wrong answers - an earlier decision, a stale status, a field whose name does not say what it holds. |
| [remove-or-scope-tools](techniques/remove-or-scope-tools.md) | tool_config | tools | low | Drop the attached tools that this task does not need, or that overlap, so the agent chooses among fewer tools and reads fewer descriptions on every call. |
| [rewrite-an-inherited-skill](techniques/rewrite-an-inherited-skill.md) | skill | all | medium | A new version of a skill that the baseline attaches - split, merged, restructured or scrubbed - attached in place of the old one on a new run config. |
| [roll-up-tool](techniques/roll-up-tool.md) | new_tool, prompt | tools | medium | One code tool that does what the agent does in many calls - a fixed chain that passes an id along, a loop of one call per item, or the context the agent needs at the start. |
| [size-the-retrieved-context-in-tokens](techniques/size-the-retrieved-context-in-tokens.md) | rag | all | low | Set how much text one search returns as a token count - chunk size times top_k, or the reranker's top_n - against the model's context and the task, not as a number of documents. |
| [skill-into-the-prompt](techniques/skill-into-the-prompt.md) | prompt, skill | all | low | Move the content of a skill into the prompt and drop the skill - for a small skill, content that most runs need, or a skill the agent does not open. |
| [specialist-sub-agent-with-its-own-tools](techniques/specialist-sub-agent-with-its-own-tools.md) | sub_agent, tool_config, prompt | tools | high | Move one sub-job, with its tools and its instructions, out of the main agent into a sub-agent - the main agent then sees one tool and gets a short result. |
| [state-the-output-contract](techniques/state-the-output-contract.md) | prompt | all | low | One prompt line that states a format rule the model gets in no other way - a layout of free text, a closing block, an escaping rule, or a rule about a field. |
| [structure-a-long-prompt](techniques/structure-a-long-prompt.md) | prompt | all | low | Give a long prompt a structure - topics under headings, the must-include parts marked, and a last step that checks each required property before the answer. |
| [test-that-rag-helps-first](techniques/test-that-rag-helps-first.md) | rag | all | medium | Before any tuning of the chunker or the search type, build one plain RAG config from the parts that exist and measure whether a search tool helps at all. |
| [thinking-level-ladder](techniques/thinking-level-ladder.md) | params | all | low | Change the thinking level one rung at a time from the baseline's level - up only for hard cases, down for cost or latency once quality is stable - and temperature at most once. |
| [tune-the-search-type-and-the-chunker](techniques/tune-the-search-type-and-the-chunker.md) | rag | all | medium | When a RAG tool helps but its searches miss, change one part at a time - the search type for the kind of query, then the chunk size with the retrieved tokens held equal. |
<!-- END GENERATED: techniques -->

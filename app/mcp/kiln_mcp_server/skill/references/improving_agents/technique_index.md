# Technique index

## Techniques

<!-- BEGIN GENERATED: techniques -->
| Technique | Levers | Applies to | Cost | Description |
|---|---|---|---|---|
| `references/improving_agents/techniques/add-a-reranker.md` | rag | all | low | Put a reranker model on a RAG config - search for more candidates, keep the best few - when the right chunk is found but not near the top of the results. |
| `references/improving_agents/techniques/add-computed-input-features.md` | input_transform | single_turn | low | An input transform that computes a fact in code - a combined flag, a count, a sum, a comparison - and gives it to the model as a named line, so the model does not derive it on each item. |
| `references/improving_agents/techniques/add-the-missing-requirement.md` | prompt | all | low | One prompt rule, in new words, for a requirement that the eval checks and that neither the prompt nor the task instruction asks for. |
| `references/improving_agents/techniques/answer-only-from-the-source.md` | prompt | all | low | A short prompt rule of scope discipline - answer from the attached source, and say so when the source does not cover the question. |
| `references/improving_agents/techniques/attach-the-knowledge-source.md` | tool_config, skill | all | medium | Give the agent the knowledge its answers need - attach an existing search or RAG tool, or write the knowledge into a skill - when the answers are not grounded. |
| `references/improving_agents/techniques/cap-and-preview-wrapper.md` | new_tool | tools | medium | A wrapper that returns only what this agent needs from a large tool result - a trim that says when it cut and how to get more, a capped preview with a follow-up, or an error when it is too large. |
| `references/improving_agents/techniques/cheap-reader-for-a-large-source.md` | sub_agent, tool_config, prompt | tools | high | A sub-agent on a cheap model reads a large source - a long document, a large search or tool result - and returns only the lines that the main agent needs. |
| `references/improving_agents/techniques/consolidate-tools.md` | new_tool, tool_config | tools | high | Replace many narrow or overlapping tools with a few general wrappers by job, each with the product's policy inside - its permission checks, guards and defaults. |
| `references/improving_agents/techniques/cut-long-input-text.md` | input_transform | single_turn | low | An input transform that passes only the first part of a very long text field, and says in the message that the text was cut, when the task can be decided from that part. |
| `references/improving_agents/techniques/decision-model-for-a-classifier.md` | model | single_turn, structured_output, classifier, no_tools | medium | Run a classifier-shaped task on a decision model - a fast, cheap model that returns a prediction from a fixed set, not text - when cost or latency matters. |
| `references/improving_agents/techniques/decline-rules-paragraph.md` | prompt | all | low | One prompt paragraph that states the agent's scope as rules - what it does, what it declines, how it declines, and what is not a reason to decline. |
| `references/improving_agents/techniques/deep-work-in-a-stronger-sub-agent.md` | sub_agent, prompt | all | high | A fast, cheap main agent hands one hard, well-scoped part of the work to a sub-agent on a stronger model or a higher thinking level, and gets a short report back. |
| `references/improving_agents/techniques/directive-in-the-tool-response.md` | new_tool | tools | medium | A wrapper whose response states the tool's own status for the reply - derived facts, a fixable error, or how the tool works - as facts about the result, not as orders to the agent. |
| `references/improving_agents/techniques/document-into-a-skill.md` | skill, tool_config | tools | medium | Move a long reference document that sits behind a lookup tool into a skill - a contents body with key terms, one reference file per section - and drop the tool. |
| `references/improving_agents/techniques/errors-the-agent-can-act-on.md` | new_tool | tools | medium | A wrapper that turns a raw tool error into an error the agent can correct from - what was wrong, the valid values or nearest matches, and what to do next. |
| `references/improving_agents/techniques/faster-provider-for-the-same-model.md` | model | all | low | Serve the same model from another provider - a faster one, or a cheaper one - with the harness unchanged, when the run allows that provider and the goal is latency or cost. |
| `references/improving_agents/techniques/fixed-return-form-for-a-sub-agent.md` | sub_agent | all | low | Give a sub-agent an output schema, so the main agent gets the same named fields from each call - the result, the evidence, and what was not done or not found. |
| `references/improving_agents/techniques/guard-tool-calls-at-the-boundary.md` | new_tool, prompt | tools | medium | A check in a wrapper that refuses a call which breaks a rule the product enforces, with an error that says why, and the rule moved from the prompt into the tool's description. |
| `references/improving_agents/techniques/guide-skill-for-a-tool-set.md` | skill | tools | medium | A side skill that describes the agent's tools by progressive disclosure - which tool for which work, then one leaf file per tool or per query area. |
| `references/improving_agents/techniques/keep-only-the-fields-the-task-needs.md` | input_transform | single_turn | low | An input transform that passes the model the fields that decide the answer, one field for each fact, and leaves out ids, audit data, metadata and empty fields. |
| `references/improving_agents/techniques/long-prompt-into-a-skill.md` | skill, prompt | all | medium | Move the topics of a long prompt into a skill by progressive disclosure - a short prompt, a router body, one reference file per topic, a path index. |
| `references/improving_agents/techniques/make-conflicting-texts-agree.md` | prompt, skill, new_tool | all | low | Settle a conflict between two texts that the agent reads - change the text that loses, so that the requirement is stated in one place - when it is known which text wins. |
| `references/improving_agents/techniques/model-swap-inside-a-class.md` | model | all | high | Lock one model of the class the task needs, tune the harness on it, then scan the class again for a model that is better, cheaper or faster with that harness. |
| `references/improving_agents/techniques/new-tool-description.md` | new_tool | tools | low | A new description for a tool - a code-tool clone, or a wrapper - for a failure at a call. A rule in the tool moves with the tool, so the prompt does not change with the tool set. |
| `references/improving_agents/techniques/normalize-inputs-wrapper.md` | new_tool | tools | medium | A wrapper that accepts the input forms the agent sends - case, aliases, display numbers, types - maps each to what the tool needs, and names the valid values when it cannot. |
| `references/improving_agents/techniques/one-general-rule-per-edit.md` | prompt, skill | all | low | A text edit states one general rule, with its reason and its source, and replaces text - not one rule for each failing case. |
| `references/improving_agents/techniques/policy-as-step-by-step-procedures.md` | prompt, skill | all | low | Rewrite a policy that is written as prose into numbered procedures, one for each type of request, with yes-or-no conditions and a check after each fix. |
| `references/improving_agents/techniques/prune-one-group-at-a-time.md` | prompt, skill, tool_config | all | low | Find what helps in a large harness - remove one group (a prompt section, a skill, a set of tools) on each candidate and measure it, or add groups one at a time to a bare base. |
| `references/improving_agents/techniques/rag-or-a-skill-for-a-knowledge-source.md` | rag, skill | all | medium | Choose how the agent gets a body of documents - all in the prompt, a skill with one level of contents, or a RAG search tool - by its size in tokens and by the kind of question. |
| `references/improving_agents/techniques/remove-a-misleading-input-field.md` | input_transform | single_turn | low | An input transform that leaves out, or renames, one input field that leads the model to wrong answers - an earlier decision, a stale status, a field whose name does not say what it holds. |
| `references/improving_agents/techniques/remove-or-scope-tools.md` | tool_config | tools | low | Drop the attached tools that this task does not need, or that overlap, so the agent chooses among fewer tools and reads fewer descriptions on every call. |
| `references/improving_agents/techniques/rewrite-an-inherited-skill.md` | skill | all | medium | A new version of a skill that the baseline attaches - split, merged, restructured or scrubbed - attached in place of the old one on a new run config. |
| `references/improving_agents/techniques/roll-up-tool.md` | new_tool, prompt | tools | medium | One code tool that does what the agent does in many calls - a fixed chain that passes an id along, a loop of one call per item, or the context the agent needs at the start. |
| `references/improving_agents/techniques/scan-the-document-library-in-code.md` | new_tool | all | medium | A code tool reads every document of the project's library and returns the exact matches of a term or a pattern, for questions that need all the matches or a count, which a RAG search cannot give. |
| `references/improving_agents/techniques/size-the-retrieved-context-in-tokens.md` | rag | all | low | Set how much text one search returns as a token count - chunk size times top_k, or the reranker's top_n - against the model's context and the task, not as a number of documents. |
| `references/improving_agents/techniques/skill-into-the-prompt.md` | prompt, skill | all | low | Move the content of a skill into the prompt and drop the skill - for a small skill, content that most runs need, or a skill the agent does not open. |
| `references/improving_agents/techniques/specialist-sub-agent-with-its-own-tools.md` | sub_agent, tool_config, prompt | tools | high | Move one sub-job, with its tools and its instructions, out of the main agent into a sub-agent - the main agent then sees one tool and gets a short result. |
| `references/improving_agents/techniques/state-the-output-contract.md` | prompt | all | low | One prompt line that states a format rule the model gets in no other way - a layout of free text, a closing block, an escaping rule, or a rule about a field. |
| `references/improving_agents/techniques/structure-a-long-prompt.md` | prompt | all | low | Give a long prompt a structure - topics under headings, the must-include parts marked, and a last step that checks each required property before the answer. |
| `references/improving_agents/techniques/test-that-rag-helps-first.md` | rag | all | medium | Before any tuning of the chunker or the search type, build one plain RAG config from the parts that exist and measure whether a search tool helps at all. |
| `references/improving_agents/techniques/thinking-level-ladder.md` | params | all | low | Change the thinking level one rung at a time from the baseline's level - up only for hard cases, down for cost or latency once quality is stable - and temperature at most once. |
| `references/improving_agents/techniques/tune-the-search-type-and-the-chunker.md` | rag | all | medium | When a RAG tool helps but its searches miss, change one part at a time - the search type for the kind of query, then the chunk size with the retrieved tokens held equal. |
<!-- END GENERATED: techniques -->

## Dormant techniques

These are not suggested. They stay so that you can see what was tried and why
it is not suggested.

<!-- BEGIN GENERATED: techniques-dormant -->
None yet.
<!-- END GENERATED: techniques-dormant -->

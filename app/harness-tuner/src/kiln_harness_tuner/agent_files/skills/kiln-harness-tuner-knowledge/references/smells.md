# The baseline reviewer's entry file

Use this file to review the design of the baseline agent.

## How to review a design

1. **Read each smell in the table below.** When the one-line description is
   not enough, open its document.
2. **Look for each smell in the agent**: in the prompt, the skills, the
   tools, the model and its settings, and in the sampled traces.
3. **Apply "How to confirm it"** of the smell before you report it. That
   section also says what looks like the smell and is not.
4. **State the evidence**: what you saw, and where. Say how sure you are.
5. **Do not state a fix.** The smell document links to its remedies, and the
   planner chooses.

"Detected by" says who can find the smell: `code` (a detector in code, whose
detections are in your input) or `agent` (a reader of the design). A smell
with both has a sure case that code detects, and a criterion for a reader
that applies with no detection.

The column "Applies to" gives the task shapes a document applies to. A
document applies only when the task has every shape in its list. `all`
means that the shape does not matter.

## Smells

<!-- BEGIN GENERATED: smells-detail -->
| Smell | Applies to | Detected by | Description |
|---|---|---|---|
| [conflicting-requirements](smells/conflicting-requirements.md) | all | agent | Two texts that the agent reads - the prompt, a skill, a tool description, a tool's response - ask for things that cannot both hold, and no text says which one wins. |
| [document-behind-a-lookup-tool](smells/document-behind-a-lookup-tool.md) | tools | agent | A long reference document that the agent can reach only by page, by search or by section, through a lookup tool, with no contents to choose from. |
| [faulty-inherited-skill](smells/faulty-inherited-skill.md) | all | agent | A skill that the baseline attaches is wrong or stale, contradicts the task, or holds an example whose answer contradicts a rule. It can be changed as a new version. |
| [fixed-call-chain](smells/fixed-call-chain.md) | tools | agent | The agent calls the same tools in the same order on each run, and passes an id from one result to the next call. The model decides nothing new between the calls. |
| [general-query-tool-without-a-guide](smells/general-query-tool-without-a-guide.md) | tools | agent | The agent has a SQL, GraphQL or general API tool, with no examples and no guide to the schema, so it must learn the data model on each run. |
| [input-with-fields-the-task-does-not-need](smells/input-with-fields-the-task-does-not-need.md) | single_turn | agent | The task input is a record made for another reader - ids, audit fields, metadata, one fact in several fields, a field with a wrong name - and the model reads all of it on every item. |
| [old-model](smells/old-model.md) | all | code | The baseline's model was released more than the reference time before the run. A code detector reads the release date, and the detection gives the age, the reference and its source. |
| [one-file-skill-with-many-topics](smells/one-file-skill-with-many-topics.md) | all | agent | An attached skill is one long file that holds many topics, with no reference files. The agent reads all of it to use one part of it. |
| [repeated-identical-calls](smells/repeated-identical-calls.md) | tools | code, agent | The agent makes the same tool call, with the same arguments, many times in one run. When the data does not change, a repeat returns nothing new and costs a model call. |
| [runs-close-to-a-limit](smells/runs-close-to-a-limit.md) | all | code, agent | Some runs use most of a hard limit - Kiln's limit on the tool steps of one turn, or the model's context window. A run that reaches the limit fails and stores no result. |
| [skill-never-opened](smells/skill-never-opened.md) | all | code, agent | An attached skill that no run opens. Its description is in the context of every run, and its content never reaches the model. |
| [skill-too-small-to-earn-its-place](smells/skill-too-small-to-earn-its-place.md) | all | code, agent | An attached skill holds a few words and no other file. Its description is in every run and opening it costs a call. Code measures the body of each skill. |
| [too-many-skills](smells/too-many-skills.md) | all | code | The run config attaches more than 20 skills, and the name and description of each skill are in the context of every call. A code detector counts them. |
| [too-many-tools](smells/too-many-tools.md) | tools | code | The run config attaches more than 40 tools, and every tool definition is in the context of every call. A code detector counts them. |
| [tool-results-flood-the-context](smells/tool-results-flood-the-context.md) | tools | code, agent | A tool returns a very large result - a list with every field, a full schema, many pages - or the agent makes one call for each item of a list. Code measures the largest results. |
| [tool-search](smells/tool-search.md) | tools | agent | The tools are listed nowhere the model can read, so the agent must guess that a tool exists and guess the raw search terms that find it. |
| [tools-on-a-live-server](smells/tools-on-a-live-server.md) | tools | agent | The agent's tools write to a real system, or read data that changes, so the right answer to an eval item moves and a measurement cannot be repeated. A read of fixed data (RAG) is fine. |
| [unnecessary-tools](smells/unnecessary-tools.md) | tools | code, agent | Tools that overlap - two tools used for the same kind of request - or tools never called in the traces. Code lists the tools that no stored train run calls. |
| [very-long-input-field](smells/very-long-input-field.md) | single_turn | agent | One text field of the task input is very long on some items - a description, a thread, a log - so a few items take most of the input tokens and the decisive part is a small share. |
| [very-long-prompt](smells/very-long-prompt.md) | all | code, agent | The system prompt is longer than the reference length, or it holds many unrelated topics and each request needs a few. Code measures the length. |
| [very-long-skill-description](smells/very-long-skill-description.md) | all | code, agent | A skill description is longer than the reference length, or it holds rules that the agent needs only after it opens the skill. Code measures the length. |
| [very-long-tool-description](smells/very-long-tool-description.md) | tools | code | The description of an attached tool is longer than the reference length. A code detector measures each tool, and each detection names the tool. |
<!-- END GENERATED: smells-detail -->

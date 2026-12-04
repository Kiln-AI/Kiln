# Backlog

This file lists the known gaps (what Kiln or the tuner cannot do yet) and
the pending ideas (a technique, playbook, smell, lever, detector or code
change that is not written yet). It is the one place to debate the next
change with the highest leverage. Loop agents do not read it. To add an
entry, add it at the end of `Unranked`, in the format below, and do not
rank it: the owners rank, and to move an entry into `Ranked` is their
decision. The order under `Ranked` is the rank. Each entry has a unique
title (`###`), the four fields in this order, and one to three lines of
text, each at most 100 characters. `Kind` is one of gap, technique,
playbook, smell, lever, detector or code. `Where` is one or more of
knowledge, tuner or kiln, joined by `, `. `Depends on` is `None`, or the
titles of other entries joined by `; `. `Source` is a link, a short
reference or `None`. `tests/test_backlog.py` checks the format.

## Ranked

### Single-turn prompt caching in Kiln

- Kind: gap
- Where: kiln
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 3

The cost that Kiln measures can be wrong when a single-turn task gets no caching. It also decides
if `skill-into-the-prompt` can save money.

### Budget-aware planning

- Kind: code
- Where: tuner
- Depends on: None
- Source: overview 5 and 5.1

Size each experiment so that it can pass its own test; do not split a small budget over many
experiments; probe for room to improve before a wording change; measure the baseline again in each
wave; a gate that uses support across repeats. The knowledge side is `spending-the-budget`.

### OpenEnv worlds

- Kind: lever
- Where: knowledge, tuner
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 9; overview 7.7; owner

A world is hard to change, so the tuner does not change it: it wraps it in Kiln code tools. Teach
what a world is, which worlds and fixtures a project has, and how to read them. The vendored API
reference lacks the `/worlds` routes.

## Unranked

### All tools in one general API tool, with a skill

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/knowledge_system_design.md`

Replace many narrow tools with one general API tool, and add the skill that describes the API.

### A stronger model as an adviser to a cheap one

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 14

A cheap model calls a stronger model as a tool when it needs advice.

### A cheap model first, then a stronger one when it is not sure

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

A cascade: the cheap model answers, and a stronger model takes the cases where it is not sure.

### A short index of the reference material, always in context

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

A compact index of the reference material in the prompt, so that the agent knows what exists.

### One prompt for each type of input

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Send each type of input to its own prompt.

### A step outside the model that replaces a model step

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

A calculator, a date anchor or a rule table, in place of a step that the model does badly.

### A helper tool for what the agent works out again and again

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

A tool that returns what the traces show the agent computing on each run.

### A check step with one retry

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

The agent checks its answer once, and tries again once if the check fails.

### Rules for the agent's loop

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Stop when the goal is met. Do not repeat a call that returned nothing.

### A request sent to its own instruction set by its type

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Route each type of request to its own instruction set, with a review of the tool calls.

### A short hand-written version of a promoted change

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Rewrite a promoted change in fewer words, and measure that it keeps its effect.

### A rule written as a trigger and an action

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Write each rule as "when X, do Y", in the narrowest place that can hold it.

### A verbosity option on a tool

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

The agent asks for a short or a full result.

### Examples for complex tool parameters

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

An example call in the description of a tool with a complex parameter.

### Readable names in place of opaque ids

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

A tool result gives names that the agent can read, not only ids.

### Namespaced tool names

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Tool names with a common prefix for each service or group.

### Fine-tuning as a late step

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: overview 7.6

For cost and latency, after the harness is stable. Knowledge does not go in the weights. The tuner
does not start a fine-tune: an existing one is a model candidate.

### On-device models

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/knowledge_system_design.md`; owner, 2026-11-13

How to tune an agent whose model must run on end-user devices (laptops, phones): the small models
that fit, the limits of memory and speed, and the harness changes that help a small model most.

### On-prem open-weight models

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/knowledge_system_design.md`; owner, 2026-11-13

How to tune an agent whose model must run on the owner's own servers: open-weight models only, often
with a limit on model size, and the harness changes that help when the best hosted models are out.

### The conventions that a model was trained on

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Tool names, formats and the vendor's own prompt guide for the model.

### Prompt lines left from an older model

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Remove the workarounds that an older model needed and the current one does not.

### A small knowledge source in the prompt

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Put a small knowledge source in the prompt, and remove the search tool.

### Playbook: after a change of model

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Order: the same prompt, a new baseline, fix only what got worse, then remove old workarounds.

### Playbook: a first pass on a new agent

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Order: stable failures, items that flip, stable passes, and the spread of cost and latency.

### Playbook: the order of work for a support agent

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Order: the plan of a run for an agent that answers customers.

### Playbook: the order of work for an analyst over data

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Order: the plan of a run for an agent that queries data and reports on it.

### Playbook: a rule ignored in place, followed from a tool result

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Failure: the agent ignores a rule where it is, and follows it when it comes back in a tool result.

### Playbook: eval feedback with a score and no reason

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Eval: the judge gives a score and does not say why.

### Playbook: a structural change against plain retries

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Eval: measure a structural change against plain retries with the same number of calls.

### Playbook: outputs that break while the score rises

- Kind: playbook
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

Eval: the score goes up, and the outputs get worse in a way that the eval does not see.

### Smell: a long list of "must" and "never" lines

- Kind: smell
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

A prompt that is mostly absolute rules, with no reasons and no conditions.

### Smell: one loop for requests of different kinds

- Kind: smell
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

One prompt and one tool set for requests that need different handling.

### Smell: a low cache hit rate

- Kind: smell
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/v1_coverage.md`, section 7

The traces show that little of the prompt is read from the cache. Important for a long prompt or a
multi-turn agent, where the cache saves the most; less critical for a single turn with a short
prompt. The diagnosis is the technique `Prompt cache usage`.

### Smell: evals that do not cover the product

- Kind: smell
- Where: knowledge
- Depends on: None
- Source: `specs/projects/biological_bootloader/knowledge_system_design.md`

The evals test less than the agent does in production.

### Compaction and tool-result clearing in Kiln

- Kind: gap
- Where: kiln
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 8; overview 7.9

Not in Kiln. Compaction is planned. Tool-result clearing is not planned yet.

### Run config fields

- Kind: gap
- Where: kiln
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 15

No `max_tokens`, seed, `tool_choice`, `top_k` or penalties. Low value: settings are a late lever.

### OpenRouter routing controls

- Kind: gap
- Where: kiln
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 13

Kiln sets a fixed provider order and never sends `zdr` or `sort`. So a zero-data-retention
restriction cannot be enforced through OpenRouter. To confirm.

### The `llm` tool inside code tools

- Kind: gap
- Where: tuner
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 11

A code tool can probably call the built-in `llm` tool: a cheap reader inside a wrapper. Confirm,
then teach.

### Prompt generators and few-shot

- Kind: gap
- Where: tuner
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 12

Reachable and not taught. A few-shot generator can copy split items into the prompt. Confirm the
leak risk before anything teaches it.

### Multi-turn eval inputs

- Kind: gap
- Where: tuner
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 10

The v2 eval-input routes, multi-turn synthetic items and world resets are not reachable. Decide
what the tuner must read.

### Rename the code field `technique` to `lever`

- Kind: code
- Where: tuner
- Depends on: None
- Source: functional spec 2

The field on each experiment names the kind of surface it changes. That is a lever kind.


### Feature engineering on the data that reaches the model

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: owner, 2026-11-18; `specs/projects/feature-engineering/project_overview.md`

Fix the data before the model reads it. The `input_transform` lever and four techniques exist.
Left: wrap user text in tags, reformat, codes into words, the same moves on a tool result, and
the research list of the overview.

### Prompt cache usage

- Kind: technique
- Where: knowledge
- Depends on: None
- Source: owner, 2026-11-19; see also `Smell: a low cache hit rate`

On a long multi-turn trace that can use it, check that the prompt cache is used. If not, find why:
caching is off; the account or provider does not have it; the agent edits its own history. That
edit saves a few tokens, but it breaks the cache and can cost 10x more.

### The latency of a request that calls a sub-agent

- Kind: gap
- Where: kiln, tuner
- Depends on: None
- Source: `specs/projects/subagents/project_overview.md`, section 3; Kiln-AI/Kiln#2077

Kiln adds a sub-agent's cost to the calling run (Kiln#2077), not its time: a run has no wall-clock
time. So a candidate that calls a sub-agent cannot win on speed. Also open: an eval job saves no
run of the sub-agent, and a failed call that spent nothing has no `usage`, so its cost is withheld.

### Tune a sub-agent on its own evals

- Kind: code
- Where: tuner
- Depends on: None
- Source: `specs/projects/subagents/project_overview.md`, decision 4; overview 7.2

For a critical sub-agent: write its evals, tune it, then tune the main agent against it. It needs
a train set and a gateway scope for a second task.

### A new version of a sub-agent on the same task

- Kind: code
- Where: tuner
- Depends on: None
- Source: `specs/projects/subagents/project_overview.md`, decisions 3 and 5

Today each variant of a sub-agent is a new task. A version is a new run config and a new tool on
the task that exists, also for a sub-agent that the user made.

### Read the trace of a sub-agent's run

- Kind: code
- Where: tuner
- Depends on: None
- Source: `specs/projects/subagents/project_overview.md`, decision 14

The gateway shows the call and the returned text, not the sub-agent's own trace. A read needs a
proof that the parent run is a train drive of this run.
### The cost and latency of a RAG search

- Kind: gap
- Where: kiln
- Depends on: None
- Source: `specs/projects/rag-lever/project_overview.md`, section 3

Kiln records no cost for an embedding or reranker call and no time for a search in a run's usage,
and reports no cost for an index. Until it does, a RAG arm is not measured under speed or cost,
and an index is not in `--budget-usd`.

### One smell issue across baselines

- Kind: code
- Where: tuner
- Depends on: None
- Source: [architecture](../docs/architecture.md), section 18.6

A smell that a new baseline still shows gets a second issue, and the earlier issue stays open.
Carry one issue across baselines, or close the earlier one with a link to the new one.

### Failed drives as a detector input

- Kind: detector
- Where: tuner
- Depends on: None
- Source: [architecture.md](../docs/architecture.md), section 18.4

A drive that Kiln stops at a limit stores no trace, so `run_near_limit` cannot see it. Give the
detectors the train job errors of the baseline, and report a run that a limit stopped.

### A tie inside the variance

- Kind: code
- Where: tuner
- Depends on: None
- Source: `specs/projects/tie-promotion/functional_spec.md`, section 12

Promote a `Keep it.` candidate whose small val loss is inside the measured variance. Needs a val
noise pass of the baseline (new spend at each gate) and the floor of section 8.

### Output modes that a model supports

- Kind: gap
- Where: kiln
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 6

Kiln's model file gives one default output mode for each model and provider, and no list of the
modes that the pair supports. With a list, code can refuse a mode before a run config is made.

### Request parameters in a Kiln trace

- Kind: gap
- Where: kiln
- Depends on: None
- Source: `specs/projects/biological_bootloader/kiln_gaps.md`, gap 6

A Kiln trace holds the messages, not the request. So `json_schema` and `json_mode` leave no mark
in it, and code proves them only by Kiln's own record of the mode on the saved run.

### A holed win that comes back through a merge

- Kind: code
- Where: tuner
- Depends on: None
- Source: [PR 46](https://github.com/Kiln-AI/harness-tuner/pull/46), review finding M3

The limit on holed val gates counts by rc id, and a merge has a new id. A win with its own val hole
can come back in merge after merge, each one a full val pass. Fix: count a merge's holed gate
against each of its wins too, and stamp a win at the limit. The risk is a count on a good win.

### Blocked items out of an arm's first block

- Kind: code
- Where: tuner
- Depends on: None
- Source: [architecture](../docs/architecture.md), section 8, "Defect records"

A train item that a defect record blocks stays among the failing items of the discriminating
block. An arm can then stop NOT LANDED because of the defect. Take such items after the others.

### A check that a recorded defect is gone

- Kind: code
- Where: tuner
- Depends on: None
- Source: [architecture](../docs/architecture.md), section 8, "Defect records"

Only the owner resolves a defect record. A cheap drive of one blocked item at the start of a
run can show that the tool works again, and tell the owner that the record is out of date.

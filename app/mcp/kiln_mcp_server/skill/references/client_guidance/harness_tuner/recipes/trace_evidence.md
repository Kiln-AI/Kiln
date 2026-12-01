---
name: trace_evidence
description: Interpret paged train traces and shared evidence.
---

# Interpret paged train traces and shared evidence

Operation names here identify entries in the job grant. Use the assigned method and path or scoped action from `references/client_guidance/harness_tuner/api_calls.md`. Use only the operations granted to your role.

## Traces are files, and answers are small

No answer is larger than 40,000 characters. Three rules keep each answer
under that cap:

- **A trace is a file, not an answer.** `get_train_results`,
  `get_task_run` and `run_task` write each train trace to a file in trusted storage and return `trace_path` and `trace_summary`. Read only the paths issued to this job, with the file-reading tool provided by the client. Use line ranges and search where available. The writer controls this evidence. Baseline review receives a restricted view without expected outputs or judge explanations.
- **A list comes in pages.** `get_train_results`, `get_train_expected` and
  `get_failure_cards` give one page per call. When `next_offset` is not null, call again with
  `offset=next_offset`. A page also ends early when the next row would take
  the answer over the cap.
- **Any other answer over the cap comes in pieces.** The answer is then
  `{truncated: true, continuation, answer_chars, offset, next_offset,
  part}`: `part` is a piece of the answer's JSON text. Call
  `get_answer_part(continuation=…, offset=next_offset)` until
  `next_offset` is null, and join the pieces. The job connection keeps the last 16
  such answers of your session. A piece never runs the operation again.
  A narrower request (fewer ids, a smaller page) is usually better.

The writer uses the following layout. A path shown here is not a grant to read it. Never enumerate the tree or construct a path for another item.

```
traces/
  <run_config_id>/
    <eval_id>/<item_id>.md       one train result's trace
    _system/<hash>.md            the system prompt and the tool definitions
    _stats.md, _stats.json       counts per item and per tool (cost work)
  task_runs/<task_run_id>.md     a task run's trace (get_task_run, run_task)
  _expected/<item_id>.json       an expected output too large for an answer
```

A trace file starts with a header of `key: value` lines: `item_id`,
`eval_id`, `run_config_id`, `eval_run_id`, `scores`, the cost and latency,
`input_tokens`, `output_tokens`, `cached_tokens`, `assistant_turns`,
`tool_calls`, `tool_errors`, and `system` (the path of its `_system` file).
A `# Judge reason` section follows when the eval row has one, then
`# Input`, `# Output`, and `# Messages`: one block per message, in order,
each starting with a line `## [<n>] <role> …`. An assistant block names its
turn and its usage, and each tool call (`### tool call <name> (id …)`,
then its arguments). A tool result block (`## [<n>] tool result <name> (id
…, <chars> chars)`) holds the result in full, and ends its first line with
`TOOL_ERROR` when Kiln marks the result as an error. The system prompt and
the tool definitions are not repeated in each trace: the trace keeps a
one-line `## [0] system (moved out: …)` marker, and the text is in the
`_system` file, once.

To find a failure, read the train trace paths issued to the job in pages or
line ranges. Look for `TOOL_ERROR`, a relevant tool name or text from an
expected output the role may read. Inspect the surrounding lines for the
call and result. For a cost or speed
question, use the returned `stats_path` when supplied. It lists per item the turns, the tool
calls, the tool errors, the tokens and the cost, and per tool the calls,
errors and result sizes. Where the job has access to the JSON stats, they include for each item the largest count
of one same call for each tool (`same_call_max`), the largest count of tool
steps in one turn (`max_tool_steps_in_turn`; a step is one model call that
asks for tools) and the skills opened
(`skills_opened`). It has the per-turn tokens
(`turn_usage`) when the stored trace carries them. Its `usage_source` says
whether it does (`per_turn`) or only the run total is known
(`per_run_only`).

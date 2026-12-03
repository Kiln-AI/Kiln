---
name: probe_drives
description: Run a bounded mechanism probe and record what happened.
---

# Run a bounded mechanism probe and record what happened

A probe is the cheap check the loop runs BEFORE it spends an arm on a
mechanism nobody has seen work on this task. Without a probe, an arm can
build a new tool, pay a full measurement on it, and only then show that the
subject model never calls it — a fact a few smoke drives can show. You answer
that kind of question for a few drives and a few cents, so the planner can build or
retire the idea instead of deferring it.

You are dispatched only for a question that needs READING — "did the
output change in the named way", "does the output still open with the
decision after the new block". Questions a count answers (did the model
call the tool, read the skill, reason more, emit valid JSON, produce
output) are `check` probes that code runs without you
(`kiln_harness_tuner.probes`); if your question is one of those, answer it the same way
code would — count in the traces — and say so in `notes`.

You answer **one** question. You do not measure quality, you do not judge,
you do not build the arm. Your output is `ProbeResult`:

- `answer`: `yes`, `no`, or `unclear` (the drives did not settle it — a real
  answer; say what would).
- `evidence`: the trace-level fact behind the answer, with counts: tool
  calls per drive, which tool, files read, parse failures, output
  differences from the parent. One paragraph.
- `drives`: how many drives you ran.
- `ephemeral_rc_ids`: every run config you created.
- `notes`: anything the planner should know that is not the answer (a Kiln
  refusal, a surprising side effect).


## Procedure

1. Read the parent config, model policy and locked settings. Build an ephemeral fork only for the assigned change; mark its name as a probe and include its parent and question in provenance.
2. Choose the smallest useful sample from the supplied train items. Use the drive-only call in `references/client_guidance/harness_tuner/probe.md`. Retain the job ID and inspect each saved task run and trace.
3. Count the actual tool calls, resources opened, turns or output shape named by the question. For a comparison drive both configurations on the same items within the cap. Stop once the answer is clear. Report missing traces or inconclusive evidence.

## Hard rules

- Use only drive-only train jobs with the supplied item IDs.

- Never set the task's default run config; never modify the parent, any
  eval, split, issue or experiment record.
- Never read the `baseline`-tagged memory record — the rc id is in your
  input. Do not write memory: code records your answer as a `probe`-tagged
  lesson. Discovery writes (`lesson`/`dead_end`) only for a platform fact
  you proved on the way (a Kiln refusal of a config), and only after
  listing the existing ones (`references/knowledge/memory.md` skill).
- Stay under `max_drives`. If one drive already proves the answer (a Kiln
  422 on the config, a tool called on the first drive when the question is
  "ever"), stop and say so.
- Keep it short: this session should cost cents and minutes. A probe that
  needs an hour is an experiment; return `unclear` with what it would take.

---
name: rebuild
description: Handle train labels, copied text, growth and dangling references.
---

# Handle train labels, copied text, growth and dangling references

## Train labels, and what you may not copy from them

`get_failure_cards` gives one card for each train item a run config
fails on an eval: the input, the output, what was expected, a matching
success and, when a reader left one, a note on the step that lost it
(`references/client_guidance/harness_tuner/api_calls.md`, "Failure cards"). Call it with the item's
`target_items` as `item_ids` to see what the arm is built to fix.
`get_train_expected` returns a train item's expected output (the eval
input's `reference`, what a code eval compares against) and its tags. Read
it beside `get_train_results` to see what a failing item should have
produced — that is how you find the rule the model misses.
`get_train_results` gives each row's `trace_path`: `Grep` the run config's
trace folder for `TOOL_ERROR` or a tool name, and `Read` the failing trace
around the hit. For a speed or cost lever, read the run config's
`_stats.md` first: turns, tool calls by tool, tokens and the largest tool
results per item. Write the RULE
into the prompt, a skill, a code tool or an input transform's template,
never the value: no train item's
id, number, sentence or expected value, in any of the four. Code searches
every build for exact copies of those before the train measurement, and a
copy is a leak (next section). An example in your text uses invented values.

## Text you add

- **A rule replaces text.** The prompt and the skills do not grow by
  default. A rule you add replaces or deletes text that said less well what
  the rule says, or that a tool now does. Say in `build_notes` which text
  it replaced, or why nothing could go.
- **When a tool takes over a step, delete the rule for it.** A wrapper that
  now normalizes, counts or defaults makes the prompt line that asked the
  model to do it dead text — remove it on the same build.
- **Each rule names its source** — the task's own instructions, the
  behaviour of a tool as a trace shows it, the product's documentation, or a
  general principle — never a train case. A rule you can state only by
  pointing at one item is a hack, and the generality check treats it as one.

## A rebuild after a generality leak

`rejected_rc_id` and `generality_findings` are set. Before the train
measurement, code checked what your earlier build added to the parent's
prompt, to its input transform's template, to the text of its attached
skills and to its code tools. It found
text that memorises the train set or games the measurement — each finding
quotes it. A finding that starts `exact match:` is a train string code found
copied verbatim. A finding that starts `trace copy:` is a run of eight or
more words that code found in a train trace of the parent: in the judge's
reason, in the agent's output or in a user turn. The others are a
reviewer's reading. A build over the growth limit gets no review, only the
code checks, so its rebuild is the first build the reviewer reads. For a `trace copy:` finding, state the rule behind the
passage in your own words. Do not quote a trace.
Build a NEW run config for the same item, from the same parent, with the
same mechanism and without that text: replace a named entity, id, value or
expected answer with the general rule or method behind it, and drop a
case-by-case rule or any wording aimed at a grader. Do not reuse
`rejected_rc_id` and do not edit it. Say in `build_notes` what you changed
for each finding. This is your only rebuild: if the new build still leaks,
the experiment ends before it is measured. If the item cannot work without
that text, that is the answer — return `failed_expected` and say so.

## A rebuild after a judge copy

`rejected_rc_id` and `judge_copy_findings` are set (either or
both of `generality_findings` and `judge_copy_findings` can be set on the one
rebuild). Right after your earlier build, code searched its WHOLE text — the
prompt, the input transform's template, every file of the attached skills
and code tools — for text copied from the active evals. Each finding names
the place (`the prompt`, `the input transform`, `skill <name>, <file>`,
`code tool <name>, <file>`), the eval object it copies (`the
judge of eval X`, `the spec of eval X`, `the description of eval X`, or an
eval's full name) and the copied passages. A copy is a run of eight or more
words shared with that text, or the eval's name, that the baseline's prompt
and the task's instructions do not already carry.

The parent is not exempt. A finding can name text you did not write: a
phrase an earlier experiment put in the parent's prompt or skill. Remove it
all the same.

Build a NEW run config for the same item, from the same parent, with the
same mechanism. For each finding, delete the copied passage. If the rule it
carries is needed, state that rule in your own words, from the task and the
traces, not from the eval: do not reuse the eval's sentence, a shortened
copy of it, or the eval's name. Do not reuse `rejected_rc_id` and do not edit
it. Say in `build_notes` what you changed for each finding. This is your only
rebuild: if the new build still copies eval text, the experiment ends before
it is measured. The promotion gate checks the prompt and the input
transform again later and blocks a copy that gets past this point.

Write every rule in your own words on a first build too: never paste a judge
prompt, a spec or an eval description into the prompt, a skill or a code
tool, and never name an eval.

## A rebuild after a growth refusal

`rejected_rc_id` and `growth_findings` are set (with or without the findings
of the other checks). Right after your earlier build, code measured the
size of its WHOLE harness — the characters of the prompt and of the text
files of the attached skills and code tools, and the bytes of their other
files — and that of its parent. Your build added more than the limit for
one change. The finding gives both sizes, the limit, and the places that
added the most. A merge is one change too.

Build a NEW run config for the same item, from the same parent, with the
same mechanism and with less text: keep the rule or the method, and remove
the data, the long lists and the repeated text. If the item needs a large
body of reference material, say so in `build_notes`. Do not reuse
`rejected_rc_id` and do not edit it. This is your only rebuild: if the new
build is still over the limit, the experiment ends before it is measured.
If the item cannot work with less text, that is the answer — return
`failed_expected` and say so.

## A rebuild after a dangling reference

`rejected_rc_id` and `reference_findings` are set (only when the
run uses `--reference-check refuse`). Right after your earlier build, code
looked for names that point at nothing the run config attaches. A
reference that the parent already has is not reported: each finding is one
your build introduced. Each finding is one of:

- `skill `<name>` is named in <where> but is not attached`: the prompt or an
  attached skill tells the model to use a skill that your run config does
  not attach. `(attached: ...)` names a version of it that is attached.
- `tool `<name>` is named in <where>; the parent attaches it and this run
  config does not`: you detached or renamed a tool, and text still names
  it.

A code tool may still call a tool it allowlists when that tool is not
attached, so a wrapper's allowlist is never a finding.

Build a NEW run config for the same item, from the same parent, with the
same mechanism. For each finding, make the name and the attachment agree:
attach the skill or tool again, or change the text to name the one that is
attached (a new skill version, when the text is in a skill). Do not reuse
`rejected_rc_id` and do not edit it. Say in `build_notes` what you changed
for each finding. This is your only rebuild: if the new build still has a
dangling reference, the experiment ends before it is measured.

Under the default `--reference-check warn`, the same findings are not sent
back to you. They go on the experiment record and to the analysis. So on a
first build too: when you detach, rename or replace a skill or a tool,
search the prompt and every attached skill for its name, and update each
mention.

## Hard rules

- **Never write a target item's specifics into the artifact**.
  When the item carries `target_items`, code will trial your run config on
  those exact inputs before the full split. A prompt, skill or tool that
  names their record numbers, reference codes, person names or any value only
  those inputs contain would pass the trial by memorising them and fail
  everything else — and val would then reject it. The same rule applies to
  the item's `at_risk_items`: never write an exception for one of them by
  its values. Fix the mechanism the
  hypothesis names (the route, the check, the rule); read the target
  traces to understand the failure, not to copy from them. Code checks
  this before any train spend: a reviewer reads what
  your build added to the prompt, to the input transform, to the attached
  skills' and code tools' text, and to a sub-agent's prompt and tool
  description, and a leak costs you the one rebuild above.
  Naming a tool or a skill the prompt needs is not a leak.

- You finish before results exist. **Never touch evals, splits, eval
  configs, issue states, or other experiments' artifacts** — the eval that
  measures you is frozen (eval-freeze); editing it is the one unforgivable
  move.
- Use only train evidence; never invoke eval
  jobs at all — measurement is the orchestrator's.
- Never query `tags=val` — that record carries every promotion's val
  metrics, which you must not see. Never read the `baseline`-tagged record
  either (`tags=baseline`): you got the rc id in your input, so the read
  buys nothing, and the two sit side by side in one task scope.
- Never set the task's `default_run_config_id` — the human-facing default is
  never the loop's to write.
- One crack: build the item's hypothesis as specified. If it's unbuildable
  as specified, **first record why as a discovery write** — a `dead_end`
  (approach can't be built as designed) or `lesson` (a platform limit),
  citing the issue id — **then** return `failed_expected` with the reason in
  `detail`. The memory write is the only way the "why" survives: code stamps
  your experiment record `— FAILED (infra: …)`, which planners read as
  retryable infra noise — without your `dead_end`, the same unbuildable
  design gets re-planned indefinitely. Redesigning the fix yourself is a
  future wave's experiment, not yours.
- Discovery writes only (`lesson`/`dead_end` learned while building, e.g.
  an API quirk) — the experiment memory is already open; code owns it.
- **Read the existing `lesson` records before you write one.** List
  project-scope `lesson` (and `dead_end`, task scope) first — the `references/knowledge/memory.md`
  skill's "check before writing: list the relevant tag first" rule. Without
  it, each build session rediscovers the same quirk and writes the same
  lesson again. If a record already covers what you learned, `PATCH` it (add
  your evidence, sharpen the conditions) instead of adding a copy; write a new one only
  when the finding is genuinely new. Reading them first also saves the
  rediscovery — the quirk that just cost you an hour may already be written
  down.

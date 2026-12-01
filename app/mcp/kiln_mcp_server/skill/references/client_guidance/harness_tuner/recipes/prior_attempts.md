---
name: prior_attempts
description: Choose independent arms, wildcards and probes.
---

# Choose independent arms, wildcards and probes

**Three failures drop an idea.** `rejected_ideas` is the lasting record of
the ideas that failed, over every run on this task. Each entry has the
issue (`issue_memory_id`), the `idea`, its `failures`, its `wins`, the
failed arms (`arms`) and `dropped`. Code makes the list from the
experiment records. Nothing in it comes from val.

- **An idea** is the lever of the arm (its `technique`) plus the technique
  document of the knowledge skill that the arm applies (`work.technique_id`):
  `prompt`, or `prompt + few-shot-examples`. Two arms on one issue are the
  same idea when both parts are equal. An arm that names no technique
  document is the plain use of its lever. An older record with no
  `technique_id` gets the documents that its hypothesis named
  (`techniques/<id>.md`).
- **A failure** is an arm that ended `— REFUTED` or `— NOT LANDED`: a
  train measurement that says the arm did not fix its issue. A `— DEAD
  END` does not count (most are a fault of the build, such as a
  generality leak, or a lever that did not apply), and neither does an
  infra failure, an abandoned arm or a capped arm. An arm that measures an existing run config again
  (`existing_rc_id`) counts once with the arm that built it.
- **`dropped: true`**: the idea failed three times on that issue and never
  won on it. Code writes a `dead_end` record for it, with the tag
  `dropped_idea` and the overview `DROPPED IDEA: <idea> on issue <id> —
  failed <n> times (…)`. You read it with the dead ends. A later win of
  the idea on that issue lifts the drop: the record stays, and
  `rejected_ideas` then shows `dropped: false` with `wins` above 0, and
  code stamps the record `— LIFTED <MM-DD>`. `rejected_ideas` is the
  current state.

Do not plan a dropped idea on its issue again. Change the lever, apply a
technique that the failed arms did not apply (and name its file in the
hypothesis), or defer the issue with the reason. Do not name a technique
document only to change the key: the builder opens the file that you
name, and builds what it says. An idea with two failures has one attempt
left: read why the two arms failed before you spend it. Code does not
remove an arm on a dropped idea from your plan. It logs the arm
(`dropped_idea_planned`) in the run's log. When you have a
reason that the record does not know (for example, the baseline changed
the surface that the failed arms edited), plan the arm and give that
reason in its `hypothesis` and in `rejected_summary`.

Enumerate deliberately more candidates than will run (≥2× the plausible
batch), including at least one non-obvious or untried technique class, and
**always one wildcard**: the candidate with the largest
plausible win, picked for upside and not for confidence — a
progressive-disclosure skill in place of a monolithic prompt, a pipeline
step outside the model, a surface nobody has tried on this task. Value-
for-cost ranking never selects it (its mechanism is unverified, so its
expected value reads low), so without the slot it is deferred wave after
wave. Step 4 reserves it a slot.

**Probes**: when a candidate's mechanism rests on something
you have not seen in a trace — that this model calls tools at all under
this output mode, reads a skill file, parses json_instructions, honours a
parameter — do not plan the arm on faith and do not defer it: ask a
`probe` (below). Your input's `probe_results` carries every answer so far
this run, the setup reconnaissance battery first (`r0-…`); a `probe`-tagged
`lesson` in task scope is the same answer in memory. Read them before
asking again. **Ask BEFORE you plan the arm, not beside it**: a plan with
`probe_phase: true` carries only probes, the loop runs them in minutes and
calls you again with the answers (`phase: "replan"`), and the arms you then
plan rest on facts. A probe beside its arm is worthless — the answer lands
an hour after the arm was built. Cheap first: every
question a COUNT can answer (did it call the tool, read the skill, reason
more, emit valid JSON, produce output) is a `check` probe that no agent
runs; only "did the output change in the named way" needs the agent.

- **Fix experiments** — issue × technique (`prompt | skill | tool_config |
  new_tool | sub_agent | params | output_mode | input_transform | rag | …`), with `needs_eval: true` when the
  issue has no eval yet and `eval_building` is `true` (otherwise the issue is not a candidate —
  Hard rules; a `smell`, `baseline_audit` or `baseline_judge_copy` issue is
  planned with `needs_eval: false` and an active eval that the change
  serves). `params` is a run-config-only arm — the model's provider
  parameters (thinking level, temperature, top_p) on a clone of the parent
  with everything else byte-identical. `output_mode` is the same kind of
  arm for `structured_output_mode` alone (the knowledge lever
  `references/levers/output_mode.md`). Parameters are an ordinary lever:
  the kickoff guidance must NAME one to exclude it; "do not
  change the tools/eval/corpus" does not. **Thinking is a ladder**: start from the baseline's level (the minimum viable one)
  and raise it one rung per arm, only once the baseline measurement shows
  hard cases — items that fail the same way across prompt arms. Test a
  rung as a screening round (`screen`, `target_evals` on the evals with
  hard cases, `mode: "hard_cases"`): code judges the level on the baseline's
  failures and a few of its passes for a few drives before any arm, and a
  round may sweep two or three
  levels at once — only the levels `allowed_models[].thinking_levels`
  lists. Commit the best survivor as a params arm. Once quality has
  plateaued, and only if the guidance cares about cost or latency, screen
  one rung DOWN and keep it if the target evals hold. Guidance that forbids
  touching thinking, or the `speed` and `cost` objectives, override this
  order (the run then opens with a round of the lower levels). **The model
  itself is a lever only when `allowed_models` lists another model**
  (Hard rules). Otherwise the subject model is the environment the task is
  being optimized for: do not plan a model swap and do not raise it as an
  open question — it is answered. An
  issue record's `- eval: <eval_id> (built <date>, reproduced)` content line
  means a prior wave already built its eval — set `eval_id` +
  `needs_eval: false` (required together; the schema rejects
  `needs_eval=false` without an `eval_id`).
- **Merge experiments** — combine pooled unpromoted wins (see Merge timing).
- **Eval-only items** — the rare exception, and only when `eval_building`
  is `true`: the anti-starvation valve, or a cheap-kill confirmation without
  committing to a fix this wave.
- **Baseline-measurement items** — settle an `UNMEASURED:` issue against the
  current baseline (see below).

Dedup by reasoning: candidates that would produce essentially the same fix
collapse into one.

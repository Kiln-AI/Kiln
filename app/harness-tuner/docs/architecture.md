# Architecture

How the loop is built. [concepts.md](concepts.md) defines the words; this
document says what the parts are and how they are wired.

Every claim here was read off the code in this repository. Where a constant is
quoted, the module and the name are quoted with it, so a reader can check it
rather than trust it.

## 1. Topology

```
terminal
  $ harness-tuner --project-path <dir> --project-id <id> --task-id <id> \
      --guidance "…"

  ORCHESTRATOR ── KilnClient ──► local Kiln HTTP API
     │
     ├── private CLI session ──► assigned MCP role
     │                           kiln_skill, call_kiln_api
     ├── offline reviewers ───► supplied procedure and comparison evidence
     └── terminal app ────────► owner

  KILN STUDIO SERVER ──────► the subject model, whose tools reach whatever
                              the task's run config attaches
```

The Kiln host defaults to `kiln.DEFAULT_KILN_HOST` and is set per run with
`--kiln-host`.

A run keeps everything it writes in the **state folder**, `<state>` below
([`paths.py`](../src/kiln_harness_tuner/paths.py)): `~/.kiln_ai/harness_tuner/`,
or the folder `KILN_HARNESS_TUNER_HOME` names. It holds the run folders, the
run lock, quarantine, copied transcripts and reports. Kiln MCP owns agent procedures and their references. Each client launches in a private directory outside the project and the run folder.

## 2. The two seams

The loop has exactly two places where a different host would substitute its own
implementation.

| Seam | Interface | The implementations here |
|---|---|---|
| Agent dispatch | `AgentDispatcher` in [`dispatch/base.py`](../src/kiln_harness_tuner/dispatch/base.py) | `ClaudeCliDispatcher` — one `claude -p` subprocess per call; `CodexCliDispatcher` and `OpenCodeCliDispatcher` the same over `codex exec` and `opencode run`, chosen with `--agent-cli` |
| Kiln API access | Trusted orchestrator uses `KilnClient`. Connected agents use role-scoped MCP over HTTP. | The local Kiln server measures candidates and enforces its role grants. |

The trusted loop uses the local Kiln SDK to test a proposed subject tool in Kiln's Python worker and save the tested source. It checks the open project's path and task ID. Only builder and probe sessions can request this workflow. The shared MCP roles cannot submit arbitrary Python or grant project-wide code trust. A saved tool runs normally whenever a configuration uses it. Python has the local account's file, credential and network access, including access outside the agent's train-only view.

No module outside `dispatch/` imports an agent CLI's dispatcher except `cli.py`,
which is the composition root.
`tests/test_dispatch_boundary.py` asserts that the exception set is exactly
that one module. [agent-cli.md](agent-cli.md) is the dispatcher seam's
full contract.

The dispatcher maps jobs to the review, plan, build and validation roles. The two comparisons of instruction text run offline. See [agent-cli.md](agent-cli.md).

## 3. The wave loop

`orchestrate()` in [`orchestrator.py`](../src/kiln_harness_tuner/orchestrator.py). A
clean exit gets the agent-written report. A quota or auth stop, and a fatal
error after the first wave started, get a code-rendered fallback built from
`RunStatus`. An interrupt (Ctrl-C), or a fatal error before wave 1, writes no
report.

### 3.1 Pre-flight

In this order, and the order is the design. Two start-up steps come first,
and they write in the state folder only:

- **The state folder** (`paths.py`). Its path is read; a state folder and a
  Kiln project that overlap (one inside the other) are refused before
  anything is created; then the folder and its layout are created, and a
  test write proves it is writable. Each failure is one message with a fix
  line.
- **Role discovery.** The tuner reads the running local server's `GET /api/mcp/info`, checks the four role endpoints and their saved-file roots, and records the selected transport.

1. **The run lock.** A kernel `flock` on `runs/.lock-<project>-<task>`. One
   live run per task and state folder. The kernel releases it when the holder
   dies, so there is no stale-lock reclaim step and no reclaim race. The run
   folder `runs/<run_id>/` is created next, and its path is printed before
   the run's first display line (section 11).
2. **The split check.** Code stores eligible train IDs and the held-out IDs before agent dispatch.
3. **The preflight.** The selected CLI must read its procedure with `kiln_skill` and reach `GET /ping` via its review role. Each job receives a freshly configured private session.
5. **Setup.** Section 5.
6. **The janitor.** Every task-scope `experiment` record still reading
   `— RUNNING` is stamped `— ABANDONED (orchestrator restart …)`. It runs
   *after* setup so a record setup just seeded is visible to it.
7. **The baseline check.** `require_baseline_record` — defence in depth.
   Setup seeds the record, and this check still catches a record deleted
   mid-run.
8. **The contract pre-flight.** A no-cost probe of the live server's response
   shapes: the evals envelope, both statistics operations, one stored-results
   read. A field that moved fails here, with the field names, rather than three
   waves in while silently measuring an empty set.
9. **The model preflight** (`model_preflight.run_model_preflight`).
   One test call per model the run may use: the baseline's own model, and
   the models the planner receives in `allowed_models` (at most
   `MAX_CHECKED_MODELS`; past that, only the pairs the policy names
   exactly). The call is `POST …/run` on the shortest train item (as
   plaintext when the task has no input schema), with the task's simple
   prompt, no tools, the lowest thinking level the server offers and, for
   another model, the structured output mode that a swap to it takes
   (`output_modes.swap_mode`, section 16, "The output mode"). So it
   costs one short prompt and one short answer. Its cost is booked as
   `spend`, source `model_preflight`. A model whose context window (when
   Kiln's model list gives one) is smaller than the baseline's prompt and
   tool definitions, estimated at characters / 4, is flagged without a
   call. A failure is classed from the body Kiln returns (`message` and
   `error_type`). A timeout, a connection failure, a 429 or a 5xx gets one
   retry. Only a hard failure flags the model: a bad request, not found, no
   deployment, context too long, quota or auth. A flag is never silent: a
   line, `RunStatus.model_preflight`, and `Ctx.flagged_models`, which keeps
   the model out of `allowed_models`, out of every screening round and out
   of every measurement (`require_policy`) this run. A hard failure on the
   baseline's own model stops the start, and the message gives the fix. Any
   other failure — still transient after the retry, output that could not
   be read, or an error that names neither the model nor the provider —
   leaves the model untested, with a warning and the reason, and excludes
   nothing. It comes before the baseline measurement, the first step that
   spends on the provider. Skipped with `--skip-model-preflight`.
10. **The baseline measurement** (`prepare_baseline`). Where the
   baseline's stored train rows do not cover an active eval's train split
   (`--coverage-floor`), code measures it on the full split; under the speed
   objective it also times the baseline judge-free on the speed
   sample from the active evals pinned at setup. A change in eligible train
   items refreshes the cached baseline when it changes that sample. On a multi-turn task, or a task with an OpenEnv server
   ([your-own-task.md](your-own-task.md) section 1.6), each timing drive is
   a one-item eval job (section 16, **Drives through eval jobs**). Both
   objectives: the planner needs the eval sizes, and the first
   arm would otherwise pay for the same measurement of its parent. Two plain
   lines report it, in the form
   `baseline measured on train (<rc>): <eval> <k>/<n> measured, … — $<x> this run`
   and `baseline speed: median <s>, p90 <s>, IQR <s> over 30 train items`.
   A stored result on test never counts as a train measurement, so a
   baseline whose stored results are all on test is measured here.
11. **The baseline audit** (`generality.audit_baseline`).
    The generality check (section 4) reads only what a build adds, so text
    the baseline already carries is never checked. Once per baseline, the
    same two checks read its WHOLE prompt, input transform, skills and code
    tools as if all of it were added: the free exact-match search first, then one
    `generality_review` session only when the search finds nothing. A leak
    becomes one `baseline_audit` issue, bound to no eval, that asks for a
    scrub; an open one for the same baseline skips the audit next run. It
    never stops the run. Skipped with `--no-baseline-audit`.
    The audit has a second half, for eval text: the
    judge-copy matcher (section 4, step 4) reads the baseline's whole text,
    with only the task's instructions exempt. A copy becomes one
    `baseline_judge_copy` issue, in the same shape, that asks for a scrub in
    new words. The build-time check exempts text the baseline carries, so
    this issue is where such a phrase is reported. Code only, no spend; it
    also runs once per baseline.
12. **The detectability check** (`run_detectability_check`).
    Free: it reads the baseline's stored train rows and the split sizes on
    disk. It can refuse the run here, before any wave spend. Section 5.1.
13. **The noise check**, only with `--noise-check N`
    (`run_noise_check`). Paid, estimated before it spends. Section 5.2.
14. **The reconnaissance battery.** Wave 0. Skipped with `--no-recon`.
    Shaped by the baseline's tools, skills and output mode, and by the
    task's output schema (`probes.recon_items`). Its
    drives take the same route as the timing drives: one-item train eval
    jobs on a task that needs them.
15. **The opening screen**, under `speed` and `cost` only
    (`run_opening_screen`). One screening round: the baseline's own model at
    every thinking level the provider offers below the current one, measured
    in code. Section 16.

### 3.2 The loop body

Per wave, in order:

1. **The clock check.** Before the time limit, the wave is a normal wave.
   At or past it, the wave is the wrap-up, and it is the last wave (section
   3.3).
2. **The budget check.** First the ledger is reconciled with the records
   this run created (`kiln_harness_tuner.reconcile`; [costs.md](costs.md)), so
   the check reads the true spend. With a budget (any `--budget-usd` but
   `none`; the default is 50): at or past the ceiling, exit
   `budget_exhausted`; within one mean wave's cost of it, this wave is the
   wrap-up. This check is a wave boundary and nothing else — **a wave already
   running is never killed for the budget**, so the wave that crosses the
   ceiling runs to completion and is paid for. The clock works the same way
   (section 3.3).
3. **Read the baseline**, fresh, because the previous wave's promotion moved
   it. The planner receives the run-config id, and no val number of the
   baseline.
4. **The design review of the baseline** (`smells.ensure_baseline_reviewed`),
   once for each baseline: on wave 1, and on the wave after a promotion,
   when the run config differs from the one last reviewed. The smell
   detectors in code run first, then one `baseline_review` session, and
   code writes one `smell` issue for each finding (section 18). Then code
   closes each open smell issue of an earlier baseline that this baseline
   no longer shows (section 18.6). No session runs with
   `--no-design-review` or on a wrap-up wave; the detectors still run. It never raises, apart from a quota error. The review is part
   of the wave: the clock is not checked again after it, so a review that
   ends past the time limit is still followed by this wave's plan.
   **The questions to the owner** (`owner_questions.settle_owner_questions`)
   follow it, once for each baseline: what only the owner can decide, from
   the review and from earlier runs on the task (section 18.7). On wave 1
   using `--ask-owner` with an interactive screen, the run waits for the answers, for a limited
   time. It never raises, apart from a quota error.
5. **Plan.** One `batch_plan` dispatch. Its input carries the present
   baseline's detections (`BatchPlanInput.detections`), each with the
   baseline reviewer's reading of it (`smells.run.planner_detections`),
   and it reads the `smell` issues from memory with the other issues. It
   also carries the owner's answers (`owner_answers`) and the owner
   questions with no answer (`open_owner_questions`), next to the
   guidance. A
   hard failure exits the run (`planner_failed`) — it is the loop's
   brain, and another attempt after the
   retry ladder only burns budget. The live schema requires an existing eval. The report records issues needing new coverage. **The three-failures rule** (`orchestrator._rejected_ideas`)
   runs before each plan: code counts the failed arms of each idea on each
   issue (`MemoryWriter.rejected_ideas`, section 8), writes a
   `dropped_idea` record for each idea that reached three failures and has
   none (one `idea_dropped` event each), and gives the list to the planner
   (`BatchPlanInput.rejected_ideas`). A planned fix arm on a dropped idea
   is logged (`dropped_idea_planned`) and still runs: the key of an idea is
   coarse, so the planner keeps the last word. **The planner's failure
   notes** (`BatchPlan.failure_notes`) are stored for the failure cards
   (section 12) before the wave runs. **The issue id check**
   (`items.drop_non_issue_items`): code reads, in one call, the record of
   each `issue_memory_id` that a fix arm, an `eval_only` item or a
   `measure_issue_baseline` item names. It drops an item whose id names no
   memory, or a memory that is not tagged `issue` (an open-question
   constraint, for example). Without the check the item runs, and each
   issue write after it fails with `RecordKindError`, so a promoted fix
   does not mark its issue fixed. Each drop is one `issue_id_refused`
   event and one line, and each later planner input lists the lines
   (`issue_id_lines`). A failed read is logged (`issue_id_check_failed`)
   and keeps every item: each write still refuses a wrong id. **The defect guard**
   (`items.apply_defect_guard`): the plan's input carries each open defect record
   (`BatchPlanInput.external_defects`, section 8): a defect outside the
   harness, which no experiment can fix. After the planner returns, code
   reads the records again, because the planner can have recorded one in
   that session. For each fix arm, code removes from `target_items` the
   train items that a record blocks. It drops an arm whose targets were all
   blocked, and an arm with no target on an issue that a record with
   blocked items names. Each action is one `defect_guard` event and one
   line, and each later planner input lists the lines
   (`defect_guard_lines`). The planner gets one more attempt when the plan has no items left. The guard changes what an arm targets,
   never what is measured: a blocked item stays in every measurement. A
   merge, a probe, a measurement item and a screening candidate are left as
   they are. A failed read of the records is logged
   (`external_defects_unavailable`) and uses the records of the last read
   that worked. A record of an earlier run can name an item that a later
   split change made held out: the planner's copy leaves such ids out, and
   leaves out a record with no train item left (`analyzer.heldout_ids`).
6. **Optionally, screening rounds** (`_screening_phase`). When the plan
   carries `screen` instead of items, code measures every variant it names
   on the screening subset and calls the planner again with the table
   (phase `rescreen`), up to a fixed number of rounds per wave.
7. **Optionally, the probe phase.** When the plan comes back with
   `probe_phase: true` it carries probes only. The loop runs them, then calls
   the planner again with the answers and plans the wave's arms on facts. One
   probe phase per wave; a second is logged and runs as an ordinary wave.
8. **Run the wave.** Every item in parallel, bounded by
   `--max-concurrent-agents` and `--max-concurrent-evals`.
9. **The tripwire.** Section 10.
10. **The promotion gate.** Section 9. It runs over what completed even when
   the wave tripped, or the time limit passed during the wave, so a measured
   winner is never stranded.
11. **Exit, or carry one thing forward.** The planner's own
   `rejected_summary` is the single piece of in-context state that crosses a
   wave boundary; everything else the next planner reads from memory.

Exit reasons, each as the code names it: `timeout`, `budget_exhausted`,
`planner_failed`, `empty_plan`, the planner's own `loop_exit`, `tripwire`,
`wrap_up`, `quota_exhausted` (a classified quota or auth error from an agent
session, an eval job or a drive), `interrupted` (Ctrl-C) and `fatal:<ExceptionClass>`.

### 3.3 The clock

`--timeout-mins` sets a monotonic time limit. The loop checks it at wave
boundaries only. Three rules govern it:

- **Before the limit**, every wave is a normal wave. The loop does not
  predict when to wrap up: nobody can say beforehand how long a wave takes,
  and a guess either wastes the time that is left or stops a wave early.
- **At the limit**, no new normal wave starts. The wave in flight is not
  cancelled. Its items run to their end (build, measurement, analysis), and
  its promotion gate on val runs too.
- **After the limit**, exactly one wrap-up wave runs (`should_wrap_up:
  true`). Its job is to merge the pooled unpromoted wins. When nothing is
  pooled, the planner returns `loop_exit` and the run goes to the report.
  After the wrap-up wave, the run goes to the report. The exit reason is
  `timeout`, and its detail names the last normal wave:
  `finished wave 3, then the wrap-up`, or
  `finished wave 3; no wrap-up: nothing to merge`
  (`orchestrator.time_limit_detail`).

**The time limit is approximate.** At the limit, no new wave starts. The
wave in flight is not cancelled: its builds, measurements, analyses and
promotion gate finish. Then one wrap-up wave merges the pooled wins, and the
run writes its report. So the run can end later than the limit, by the length
of one or two waves. How long a wave takes depends on the agent model and on
the task: the size of the evals, the number of experiments and the speed of
the task's model. `--budget-usd` stops new waves at the measured spend threshold, and Ctrl+C stops the run
at once.

The limit stops new work. It does not stop work that has started. The budget
is different: setup and in-flight calls can exceed the spend threshold (section 3.2). When the budget ends the
run first, the budget's own wrap-up wave is the last (exit `wrap_up`), or the
run exits `budget_exhausted`. A signal and a fatal error also stop the run at
once.

The planner is handed the conclusion — `should_wrap_up: bool` — never the
clock. Budget arithmetic belongs in code, not in an agent reading a minutes
number.

## 4. One item's path

`execute_plan_item` in [`items.py`](../src/kiln_harness_tuner/items.py). Its shape is
where one-crack and eval-freeze are visible.

| Item | Path |
|---|---|
| `measure_issue_baseline` | pure code. Run the issue's existing eval against the baseline on train, apply the headroom rule, PATCH the issue. No builder, no analyst, no new run config. |
| `remeasure` | pure code. Re-drive only the items an existing run config never stored a row for. |
| `repeat` | pure code. Measure an existing run config again, on a clone, on train items it has stored rows for. Evidence about noise, never an arm. Section 5.3. |
| `probe` with a `check` | pure code. Fork the parent, attach a throwaway surface, apply overrides, drive a few train items, count in the traces. |
| `probe` without a `check` | one short `probe` agent session that reads the traces. |
| `experiment` (fix or merge work) | the full path below. |

The full path:

1. Verify that the plan names an existing eval for a fix.
2. Open the experiment memory record — code, at an exact moment, so the record
   exists before anything can fail.
3. One `create_experiment_rc` dispatch. It builds one new run config, stamps
   provenance, smokes it for execution, and **exits before any results exist**.
   **The input transform check**
   ([`input_transform.py`](../src/kiln_harness_tuner/input_transform.py)).
   The input transform is the Jinja template on the run config that renders
   the task input into the first user message. It is a lever of its own
   (`technique: input_transform`), for single-turn tasks only. Code reads
   the built run config and its parent, before any review:
   - an item that names the lever on a multi-turn task ends `dead_end`
     before its build session;
   - an arm that changes the transform on a multi-turn task ends
     `dead_end`;
   - an item that names the lever and whose transform is the parent's ends
     `dead_end`, as `lever not applied`;
   - an arm that changes the transform goes on, with an `input_transform`
     event (`status: changed`) that gives the size of the parent's
     template and of the arm's.
   After the train measurement of an arm that changed the transform, code
   compares the first user message of each stored train row with the
   parent's on the same item. That message is the rendered template. A
   message that differs on one paired item is `applied`. The same message
   on every paired item, with at least 2 of them, is `not_applied`. An item
   that names the lever then ends `dead_end`, with no analysis session.
   Another arm (one that changed the transform with no effect, for example
   a copy with one more blank line) goes on: its own lever is what it
   measures. Fewer pairs are `unverified`, and the item goes on. The verdict is an `input_transform`
   event, and the experiment record gets one `input transform: …` line
   with the change and the verdict.
4. **The generality check**
   ([`generality.py`](../src/kiln_harness_tuner/generality.py)). When the built prompt
   text, the template of its input transform, the text of its attached
   skills, or its attached code tools
   (their code and the description the model is shown) differ
   from the parent's, two checks run, in order:
   - **The exact-match pre-check**, in code, free. Every train item's id,
     the ids and long numbers in its input and expected output, every
     eight-word run of its input and its longer expected values are
     searched for in the lines the build added. A string in more than a
     fifth of the train items is boilerplate; a string the parent or the
     task's instructions already have is not added. A match is a leak, and
     the review does not run.
   - **The trace-copy pre-check**, in code, free, with the exact-match
     pre-check. Agents read the parent's train traces as files, so a build
     can copy a passage from one. Every eight-word run of the lines the
     build added is searched for in the trace files of the PARENT run
     config in the run's trace folder (section 12), in three parts of each
     trace: the judge's reason, the agent's output and reasoning, and the
     user turns. Four kinds of run are not a copy: a run that the parent's
     text, the task's instructions or the parent's `_system/` files (the
     system prompt and the tool definitions as Kiln sent them) have; a run
     of a train input (the exact-match pre-check has those); a run that a
     tool result of those traces has (text from the environment, which a
     build may move into the harness); and a run in the traces of more
     than a fifth of the items read (and of more than two), or of every
     item read when there are two or more. A match is a leak — the finding
     starts `trace copy:` — and the review does not run. The search runs
     in a worker thread and reads at most `TRACE_COPY_MAX_BYTES` (64 MiB)
     of files; a `generality_traces_unread` event counts the trace files
     it left out.
   - **The review.** One `generality_review` session (no tools) reads what
     the build added to the prompt, to the input transform, to the skills
     and to the code tools (a
     diff against the version each new one replaces), beside the task's
     instructions, up to 12 train inputs (the target items first) and their
     expected outputs, and names text that memorises the train set or games
     the measurement. Naming a tool or a skill is allowed.
   On a leak: ONE more `create_experiment_rc` dispatch with the findings
   (`rejected_rc_id`, `generality_findings`), then the check again. A rebuild
   that still leaks ends the item `dead_end` here, before any train spend.
   A reused run config (`existing_rc_id`) is checked too and never rebuilt:
   a leak on it ends the item `dead_end` at once.
   Each finding is a `generality:` line on the experiment record, carried past
   the verdict. A review that cannot run is logged, written on the record, and
   does not stop the item; so does skill or code-tool text that cannot be
   read (the rest is then reviewed alone). The text of an attached
   sub-agent is checked in the same way as a code tool's files, by this
   check and by the judge-copy check (section 20.3).
   **The judge-copy check**
   ([`judge_copy.py`](../src/kiln_harness_tuner/judge_copy.py)) runs at the same
   point, on every build, merges included. It uses the matcher of the
   gate's integrity check (a) (section 9) on the WHOLE text of the run
   config — its prompt, the template of its input transform and every
   file of its skills and code tools — not
   only on the added lines, so a phrase that a parent carries is found. It
   compares that text with the judge prompts, eval configs, specs and
   descriptions of the active evals, and with their names. The exempt text
   is the **baseline's**, not the parent's: for the prompt, the baseline's
   prompt and the task's instructions (the gate's own rule, so a prompt that
   passes here passes check (a) while the evals stay the same); for the
   input transform and for a skill
   or code-tool file, the baseline's whole text and the task's
   instructions. The parent is not exempt, because an inherited phrase comes
   from the parent. A hit shares the one rebuild with the generality check:
   ONE more `create_experiment_rc` dispatch with every finding
   (`judge_copy_findings` beside `generality_findings`), then both checks
   again. A second hit ends the item `dead_end` before any train spend. A
   reused run config is checked and never rebuilt. Each finding is a `judge
   copy:` line on the record, carried past the verdict, a `judge_copy` event
   with a line, and a `judge copy: …` detail line on the item. Code only,
   no spend. A check that cannot read its inputs is logged and does not
   stop the item.
   **The growth limit**
   ([`growth.py`](../src/kiln_harness_tuner/growth.py)) runs at the same
   point, on every build, merges included, and runs first of the four. It
   measures the size of the WHOLE harness of the built run config — the
   characters of its prompt and of each text file of its skills and code
   tools, and the bytes of each other file of them (a binary file, or one
   over 256 KiB, which the text readers leave out) — and subtracts the size
   of its parent. A build that adds more than `GROWTH_LIMIT_CHARS` (200,000)
   is over the limit. The count is the net change, so a skill replaced by
   one of the same size, or text moved from a skill into the prompt, adds
   nothing. A build over the limit is rebuilt whatever the other checks
   find, so its generality check runs the free pre-checks and no review
   session. A build over the limit shares the one rebuild: `growth_findings` holds
   one finding, with both sizes, the limit and the places that added the
   most. A rebuild still over the limit ends the item `dead_end` before any
   train spend. A reused run config is checked and never rebuilt. The
   finding is a `growth:` line on the record, carried past the verdict, a
   `growth` event with a line, and a `growth: over — …` detail line on the
   item. Code only, no spend. When text of either run config cannot be
   read, the check is logged as `unchecked` and does not stop the item.
   **The reference check**
   ([`reference_check.py`](../src/kiln_harness_tuner/reference_check.py)) runs at the
   same point, on every build, merges included. It looks for names that
   point at nothing the run config attaches:
   - a skill name in the prompt or in an attached skill's text, when the
     run config does not attach that skill. Only the names of the skills
     in the project and on the parent are looked for. Shared-role runs read
     names and archive flags from the project skills route.
     read them from the project directory.
     A finding names an archived project skill as archived;
   - a tool function name in the prompt or in an attached skill's text,
     when the parent attaches that tool and the build does not.
   Only what the build introduced is reported. A skill reference that the
   parent already has, in the same place and not attached to the parent
   either, is the parent's, and the check drops it.
   A code tool may call a tool that it allowlists even when that tool is
   not attached, so the check does not compare allowlists.
   A name matches on its token boundaries: the character before and after
   it is not a letter, a digit, `_` or `-`. So `foo` is not found inside
   `foo-v2`. A name with no `-`, `_` or digit is an ordinary word too. It
   matches only in backticks, in quotes that a `:` does not follow (a JSON
   key is not a reference), or as "the <name> skill", "the <name> tool" or
   "<name> skill". So "the tool result" does not name a tool `result`. A
   code tool's own text is not read for names, because a wrapper's
   description names the tool it replaces. Each text is split into tokens
   once, and the scan runs in a worker thread.
   `--reference-check` sets the outcome. `warn` (the default) writes each
   finding on the item outcome (`reference_findings`), on a `reference
   check:` line of the record carried past the verdict, and in the
   analysis input, and the item goes on to its measurement. When another
   check causes the one rebuild, the same line also says what the check
   found on the rebuild, for example `rebuilt once as <rc> — clean`. `refuse` shares
   the one rebuild with the other two checks (`reference_findings` in the
   build input), and a second hit ends the item `dead_end`. `off` skips the
   check. Every check is a `reference_check` event with a line. Code only,
   no spend. A check that cannot read its inputs is logged and does not
   stop the item.
   **The RAG check**
   ([`rag_lever.py`](../src/kiln_harness_tuner/rag_lever.py)) runs before
   the three checks above, and again on the one rebuild. It reads the two
   run configs. An item whose `technique` is `rag` and whose run config
   attaches no RAG tool (`kiln_tool::rag::<id>`) that its parent does not
   ends `dead_end`, "lever not applied". For each RAG tool that the run
   config adds, under any technique, code reads the documents that the RAG
   config indexes (their extracted text on disk) and every eval item of the
   task in every split. A document that holds the whole input of an eval
   item ends the arm `dead_end` (event `rag`, status `blocked`) before any
   train spend; a check that cannot read every document blocks too. Checked indexing
   uses existing extraction IDs and text hashes. It does no extraction and limits
   embedding input to 20,000,000 bytes per checked job. A
   document that holds the whole expected output of an eval item is a flag
   in the wave log only (event `rag_reference_flag`): it comes from held-out
   items too, so no record that a loop agent reads carries it. A run config
   or a RAG config that cannot be read ends the item `failed_infra`. Otherwise the change is a `rag` event
   (status `changed`) and, after the train measurement, code reads the
   stored train rows of the arm: the search tool is called in one of them
   (applied), in none of two or more (`dead_end`, "lever not applied"), or
   there are too few traces (unverified). The line goes on the record.
   Section 19 has the lever.
5. The measurement (section 16), then **the graded prediction**
   ([`predictions.py`](../src/kiln_harness_tuner/predictions.py)), code, no
   spend. A fix item can name train items: `target_items`, the items the
   change should fix, and `at_risk_items`, the items the parent passes that
   the change could break. The opening of the experiment record lists both
   (`target items:`, `at-risk items:`). On the rows that the measurement
   judged, code gives each named item one result: `fixed` or
   `still_failing` for a target item, `held` or `broke` for an at-risk
   item, `wrong_side` when the parent's result is not what the role needs,
   `not_measured` when the item has no row (it is not a train item of a
   targeted eval, or the arm stopped before it). Every arm with a candidate
   row is graded, a merge too: an arm that names no item gets the break
   lines only. Then **the fix check**, on
   the same rows: every target item with a result passes, and the passing
   items that broke are not clearly above noise. That half is the test of
   the guard half of `residual` (`stop_rules.guard_breaks`: one-sided exact
   binomial against the mean of max(the run's noise flip rate, the item's
   fragility), alpha 0.05, one look), on every judged pass, not on four
   guards. The lines go on the record (`predicted fixes:`, `predicted
   risks:`, `breaks not predicted:`, `fix check: ok — …` or `fix check:
   FLAG — …`), and the record clamp never drops them. An arm that a stop
   rule ended gets them on its `— RUNNING` record before its stamp, with
   `(on the items judged before the arm stopped)`; a completed arm gets
   them after the analyzer's content. The grade is a `prediction_grade`
   event, `ItemOutcome.prediction`, `AnalysisInput.prediction` and the next
   planner's `BatchPlanInput.graded_predictions`, and the report has a
   table of it. **A flag is caution, not a verdict.** It changes no stop
   rule and no part of `successful`: a prediction sets the caution, never
   the verdict, the same rule as the `prediction_miss` override below.
6. `run_experiment_analysis` — code. Section 7.
7. One `analyze_experiment_results` dispatch, given the item, the run-config
   id, the numbers, the graded prediction and the memory id. It has data and
   ids, never edit surface.
8. Code writes the verdict to the experiment record.

One-crack is step 3 ending before step 5 begins — the one rebuild in step 4
happens before any result exists too. Eval-freeze is step 1 happening before
step 3, and step 7 happening after. Both are **sequencing**.
The role grants and the trusted pre-measurement checks enforce the supporting access rules.

Every path lands exactly one `item_outcome` event, which is what lets the live
display replace a running row with its finding.

## 5. The setup phase

[`setup.py`](../src/kiln_harness_tuner/setup.py). It runs on **every** invocation, not
only cold ones: keeping the issue store in step with the task's evals is the
recurring half of its job. On a warm task with nothing new it is a handful of
REST reads and one `setup_ok` event.

1. **Baseline seeding.** An existing `baseline` record is left exactly as it
   is. Otherwise: the task's default run config if there is one, else the most
   recently created one with the ambiguity named in the record's own prose,
   else a fatal error — zero run configs is the one state code cannot decide.
2. **The eval ↔ issue sync.** The eval is the parent; the issue memory is a
   derived child bound by an `eval_<eval_id>` tag. Unbound active evals are
   seeded, bound ones are refreshed when their source fingerprint has changed,
   orphans are flagged and never deleted. Setup pins each active eval and its default judge for this run. A new eval joins on the next run. If a pinned eval disappears or its judge changes, the gate defers promotion.
3. **The description agent.** One small `describe_eval` session per new or
   drifted eval, in parallel, bounded. A one-time cost per eval.
4. **The split readiness audit.** Every active eval must carry a train filter
   and a val filter. Missing → fatal, listing every offending eval at once.
   Setup **audits; it never repairs.**

The sync is additive. It creates memories, adds tags and appends content lines.
It never deletes a memory, never rewrites agent-authored prose and never closes
an issue. The two baseline-audit issues (`baseline_audit`, and
`baseline_judge_copy`; section 3.1, step 11) and the `smell` issues
(section 18) are bound to no eval on purpose: the sync neither repairs them
into a binding nor reports them as unbound.

An issue's `content` has three writers — setup, the loop's code writers, and
agents recording findings — so the field is split by one delimiter line.
Everything above it is setup-owned and replaced wholesale on a refresh;
everything from the delimiter down is loop-owned, append-only, and preserved
byte for byte. A record with no delimiter is treated as entirely loop-owned.

[your-own-task.md](your-own-task.md) is this section from the reader's side.

### 5.1 The detectability check

[`detectability.py`](../src/kiln_harness_tuner/detectability.py). It
answers one question before wave 1: can this task's evals show the
improvement the loop looks for at all? It runs after the baseline's train
measurement (section 3.1, step 10) and before the reconnaissance battery. It
starts no eval job and no agent.

**The floor.** A paired test reaches p < `SIGNIFICANCE_ALPHA` only with a
minimum number of changed items, even when every change is a win. Exact
two-sided McNemar with k discordant pairs all one way gives p = 2 · 0.5^k:
5 gives 0.0625, 6 gives 0.03125. The server's Wilcoxon signed-rank gives no
p below 5 non-zero differences, and 0.059 at 5 and 0.036 at 6 when all are
positive. Code computes both floors from the alpha (`binary_floor`,
`rating_floor`). So a score can show a significant win only when at least
`floor` items have room to improve, and the smallest change it can show is
floor / n — a best case.

**Per active (eval, score)** — directional, pass/fail or five-star;
`informational` and custom scores never count — the check reports:

| Side | Number | Source | Grade |
|---|---|---|---|
| train | n, items with room, items unscored | the baseline's stored train rows, the split on disk | exact |
| train | floor, fewest wins, best case (floor / n) | computed | exact |
| val | n | the val split's size on disk | certain, val-grade |
| val | items with room | val n × the train share with room | an estimate, val-grade |

The val side reads no val result: the gate is the only reader of val
results. Setup does not measure the baseline on val: that would add
spend to a check that must be free, and the spend is lost when no gate
runs. So the only certain val fact is the split's size.

**The interval route.** The one-candidate code rule (section 9) also
promotes when a row's interval lies above zero. The server's intervals can
do that with fewer wins than the floor: its Newcombe paired interval says
so for 3 of 5 failures fixed on 10 items, and for 1 of 1 on one item. The
check does not count that route as detectable. It reports it
(`interval_wins`) beside the floor, in the report only.

**The refusal.** Under `--objective quality` the check raises
`UnderpoweredEvalsError` (a `SetupError`) when, as a certain fact, no score
that could drive a promotion can show a significant val win: every such
score's val split holds fewer items than its floor, or there is no such
score. With `--min-effect` it also refuses when no such score's val split
can show that change even in the best case. The message lists every
offending score at once, like the split audit. An estimate never refuses; it
warns. One eval at its ceiling never refuses: a guard eval at 100% catches
regressions. `--allow-underpowered` goes on anyway, and the refusal is kept
in the warnings and in the report. The quality gate in section 9 still applies. Under `speed` and `cost` quality only
has to hold, so the check reports and never refuses.

**Where the numbers go.** The train half of each row
(`TrainDetectability`) goes to every planner as
`BatchPlanInput.train_detectability`, recomputed each wave from the current
baseline's stored train rows. The full rows go to the terminal, the event
log and the report's code-computed Detectability appendix, whose val columns
are labelled val-grade. Nothing goes to memory.

### 5.2 The noise check

[`noise.py`](../src/kiln_harness_tuner/noise.py), only with
`--noise-check N`. It measures what one run cannot: how often the same
config scores differently on the same item between two runs, and how often
the judge scores the same output differently. It uses N train items per
eval, sampled by a hash of the item id, from the items the baseline has
stored rows for.

Kiln stores one result per (eval config × run config × item) and reuses it,
so a plain re-run returns the stored rows. The check goes round the cache in
two ways, and neither edits anything the loop measures with:

- **Re-drive.** Code creates a clone of the baseline run config (the same
  properties, a new id, named `NOISE …`) and runs each eval's default
  config on it, narrowed to the sample (`Analyzer.judge_items`). The clone
  has no stored row, so each item is driven and judged again. The clone is
  exempt from the model policy, like the baseline it copies. It is never a
  parent, a candidate or the baseline.
- **Re-judge.** For an eval whose default config is a V2 judge, code
  creates a copy of that config (the same type, properties and model,
  never set as the default) and runs it on the baseline run config. A V2
  config shares the task's stored traces across eval configs, so the copy
  judges the baseline's own outputs again and drives nothing. Code checks
  this per row: the copied row must name the baseline row's scored task run
  (or carry the same output), else the eval's judge noise is reported as
  not measured. After the pass the copy leaves the project, to
  `runs/.quarantine/…/archived_eval_configs/`. A legacy judge config drives
  inside its own job, and a code eval is deterministic: neither is
  re-judged, and the row says why.

**Spend.** Before any spend, one line gives an estimate from the baseline's
stored rows. With a budget (any `--budget-usd` but `none`), an estimate that
does not fit the remaining run budget skips the check with the reason. The
spend is booked as `spend` source `noise_check`, in the provider lane.

**The result.** Per (eval, score): how many sampled items changed on the
re-drive and on the re-judge (a pass/fail outcome, or a rating value with
its mean absolute change). Then the comparison with section 5.1: with a
change rate r on n train items, about r · n / 2 items move each way on any
measurement, so a real improvement needs more wins than the floor. The
check reports that number (`noise_adjusted_wins`, a sign-test
approximation) and warns when it is above the best case, or above the items
with room. It never refuses. The rows are train rows: every planner gets
them as `BatchPlanInput.train_noise`. Under speed and cost the pooled
re-drive change rate of the pass/fail rows is also the noise flip rate of
the `guard_losses` stop rule (section 16). Under quality it is the noise
flip rate of the guard half of the `residual` stop rule (section 16).

### 5.3 Repeat measurements

[`repeats.py`](../src/kiln_harness_tuner/repeats.py). The planner asks for
one with a `repeat` item (`rc_id`, `eval_ids`, optional `max_items`,
`reason`), on train only. It measures an existing run config again on the
train items it has stored rows for, and compares each item with its stored
row. It uses the re-drive of section 5.2: a clone of the run config (the
same properties, a new id, named `REPEAT <item id> of <rc>`), each named eval's
default config run on it, narrowed to the sample. There is no re-judge
pass: the noise check measures judge noise alone.

**The sample.** For each eval, the items with a stored train row that has
a value on every comparable score. `max_items` takes the first N by a hash
of the item id (`noise.sample_items`), so an arm and the baseline with the
same stored items get the same sample. Each row carries `items_key`, a
short hash of the compared items: two rows with the same key compared the
same items.

**What code refuses**, before any spend, with the item `failed_infra` and
the reason: a run config the task does not have; a run config outside the
model policy or on a model the preflight flagged this run
(`require_policy`); a run config with no stored train row on any named eval (a
`remeasure` comes first); and a run config that code made to measure or
to probe (a `REPEAT …` or `NOISE …` clone, a `PROBE …` fork). The last rule
holds everywhere a plan names a run config: an experiment whose
`parent_rc_id` or `existing_rc_id` names one fails before any session; a
probe whose `parent_rc_id` names one is answered `unclear` with the reason;
a screening candidate whose parent or `rc_id` names one is not made. A plan
carries at most four `repeat` items (`MAX_REPEATS_PER_PLAN`), never two on
the same (run config, eval), and none in a probe phase.

**Spend.** Before any spend, one line gives an estimate from the run
config's own stored rows (`repeats.estimate`: one drive and one judgment
for each sampled (eval, item)). It is an upper bound where evals share a
V2 trace, and right where a legacy judge config drives inside its own job. The estimate must fit
`budget.hard_max_usd`, the most one candidate may take (section 16, "The
spending cap"), read when the item starts: what is left of the run
budget after the holds of the candidates measured beside it. When it
does not, the item ends `capped`, nothing is spent, and the reason gives
the `max_items` that fits. While it runs, the item holds its estimate in
`BudgetHolds`, so an arm measured beside it does not size its cap against
the same dollars. The spend is booked as `spend` source `repeat`, in the
provider lane.

**The result.** One `RepeatRow` per (eval, score): `items`, `changed`
(the outcome for pass/fail, read on the raw value at 0.5 as the statistics
read it; the value for a rating), `improved` and `worsened` in the score's
good direction, `mean_abs_change` for a rating, and each measurement's
score on the compared items (`stored_score`, `repeat_score`: the pass rate
for pass/fail, the raw mean for a rating). `repeat_index` counts the repeats of the
same (run config, eval) in the run. Each repeat is compared with the stored
rows, never with an earlier repeat.

**Where it goes.** The rows stay in Kiln on the clone. The `repeat` event
of the wave log holds the whole `RepeatResult`, with the clone's id, and
the status fold keeps it (`RunStatus.repeats`) for the report's
"Repeat measurements (code-computed)" appendix. `Ctx.train_repeats` holds
the rows: every later planner gets them (`BatchPlanInput.train_repeats`),
and an analyst gets the rows on its arm's run config, the parent and the
baseline, for the evals of its bundle (`AnalysisInput.train_repeats`).
Nothing goes to memory.

**What it does not change.** No comparison, statistic, stop rule or
promotion reads a clone's rows: the bundle and the val gate compare the
first measurement of each side. A repeat changes neither `train_noise`
nor the noise flip rate of the stop rules, which only the noise check
sets: a repeat's sample is the planner's choice, not a fixed sample of the
baseline. `repeats.repeat_rows` reads each repeat of a (run config, eval)
back, by item. Nothing in the loop calls it yet: a rule that counts support
across repeats starts there.

## 6. Splits

The rule from [concepts.md](concepts.md), with the access matrix that enforces
it.

| Actor | `baseline` record | `val` record |
|---|---|---|
| `select_baseline` (code) | read — passes the run-config id onward, never metrics | — |
| the planner, the builder, the analyst, the prober, the baseline reviewer | task-specific baseline context | held-out summary unavailable |
| the promotion gate (agent + code apply) | read and write | read and write |
| the report writer | read | read, and its numbers are labelled val-grade |

**Enforced by structure:** every agent input is code-assembled, and the val
pass runs only inside the promotion gate, *after* analysis, so no
memory-writing context ever holds val data. The planner-visible `baseline`
record carries no val data at all, which is why the guarantee does not rest on
a string format surviving an agent-authored label.

**Three sanctioned val → train channels**, all code-composed and all carrying
zero numbers:

1. A regressed issue's status flag — a `FIXED:` issue that repros under the new
   baseline goes back to open with a provenance line.
2. `— REJECTED AT VAL <date>` on a candidate the gate passed over, with one
   `- rejected at the val gate …` line. Code chooses its reason
   (`ValRejection`): passed over for the winner, the eval ids that dropped
   beyond doubt, unverified (too few val items differ, section 7.3), no
   targeted gain, a targeted gain not beyond doubt, val evidence with holes
   at repeated gates of one run, or "not promoted at val" when code cannot
   tell. Never a number, an item id, a
   trace or the promotion agent's prose.
3. `— PROMOTED <date>` on the winner's experiment record.

Each discloses a status, never a measurement. The planner may re-target an
issue or decline to re-submit a run config unchanged; every subsequent
measurement is back on train.

**Enforced in code,** at four layers, so that one gap is not
a leak:

1. **Kiln role grants** restrict routes and data for the job. The client receives the assigned connection with split and target context.
2. **The file fence** (section 12): the run's own project tree is denied
   whole, and so is every file of the run directory but the scratch — the
   wave log, the step records and the memory snapshots carry val tables.
3. **The start-up split check** (section 12): the held-out item ids and the
   train set are decided before the first dispatch. Stored results on val and
   test items stay in the project, behind fences 1 and 2.
4. **The analyzer's own check.** Each queue and stored train read uses items
   that belong to the eval both at startup and at measurement time. The
   analyst checks the same source-qualified membership when it receives the
   evidence. A membership change defers the comparison. The gate keeps the validation population it captured before measurement as
   the coverage denominator. Only currently eligible members of that population
   can contribute paired scores. A speed or cost gate defers if its captured
   timing sample loses members. The promotion gate checks validation membership and judge IDs before each attempt to update
   the baseline pointer. If a reply is lost, it reads the saved baseline to
   determine whether the proposed update was applied.

The val readers — the promotion agent and the report writer — run read-only
(section 12), so what they hold cannot reach a record a later agent reads.
Code supplies aggregate validation tables to these jobs.

## 7. Measurement

[`analysis.py`](../src/kiln_harness_tuner/analysis.py). Judgment-free numbers, assembled
in code.

**Measured once, read forever.** Kiln's eval runner indexes stored results by
(eval config × run config × dataset item) and generates only the missing ones.
Re-invoking a measured combination runs zero items and costs nothing. The same
run config on the same input yields the same result, so this is correctness,
not a shortcut — and every baseline comparison is a free read.

**Split scoping.** Experiment measurement runs `split=train`; the promotion
gate runs `split=val`. Jobs name the eligible items in the eval's split. Train uses current membership intersected with the frozen train set. Validation excludes items in any eval's test split, including from coverage and speed measurements. Item identity includes the source store.

**One measurement per key at a time.** `ensure_measured` holds a lock per
(eval, judge, run config, split) and records completion of a clean job. Waiters and later callers reread the results and coverage against current split membership.

**Failures are cache-shaped.** An item that errors persists no result row, so
the retry is just re-invoking the same job: it runs exactly the unfinished
items. `DEFAULT_JOB_RETRY_SLEEP_SECS` between attempts,
`DEFAULT_JOB_WAIT_TIMEOUT_SECS` per wait.

**Holes are named, not hidden.** Pairs still unmeasured after the ladder become
entries in the bundle's `errors` and analysis proceeds on what landed. Each analyst dispatch checks the missing item IDs against current train membership and reports error categories. Raw job messages stay in the operator log. There is
no mechanical completeness threshold in the experiment lane — the analyst
weighs the holes in its judgment. The promotion gate is stricter, because it
writes the baseline: section 9.

### 7.1 Statistics

Per targeted (eval, score) pair, paired by dataset item across the two run
configs:

- pass/fail scores → exact McNemar,
- rating scales → Wilcoxon signed-rank with a paired bootstrap interval,
- custom score types → a hard error at the site. There is no
  statistics operation for them yet, and none is guessed.

Code computes `delta` (sign-normalized to good-direction units), `n`, `p`,
`significant`, the interval where the operation returns one, and binary flip
counts. **Nothing else, and no label.** At the sizes these evals run, a
vocabulary of `win` / `loss` / `insignificant` would mostly emit its most
biasing value, and "insignificant" primes "unusable" when the real question is
how much caution to adopt. That judgment belongs to the analyst, reading the
numbers.

Arithmetic is never done in an agent's context.

### 7.2 The baseline-if-needed tree

```
stored = results(eval, rc=parent, split=train)     # free read
if stored:                 compare(candidate, stored)          # attribution
else:
    ref = latest baseline with FULL train coverage on this eval
    if ref and candidate ≤ ref:  screen out           # attribution unmeasured
    else:                        measure the parent, then compare  # pays once
```

The screen reference walks the baseline promotion chain newest to oldest and
takes the first run config with full coverage. Not the best stored prior: at
small n the best of many measured configs is upward-biased and would screen out
genuinely competitive candidates, and the question being asked is "does this
plausibly beat where the system is *now*". With no covered baseline in the
lineage there is no screen — measure the parent.

A screen-out is not a verdict. It is recorded as unmeasured attribution, and
the analyst is told to read it that way.

### 7.3 Thin evidence

The loop makes no decision that turns on one or two items
(`kiln_harness_tuner.thin_evidence`). Each row carries two counts that code
computes from the paired items: `n_differing`, the items whose result
differs between the two sides (the flips of a pass/fail score, the non-zero
differences of a rating), and `n_room`, the items on which the baseline side
is not at the best value. A row on which fewer than `MIN_DIFFERING_ITEMS`
(3) items differ shows no win and no loss, whatever its p or its interval
says.

The minimum rests on the noise of a small eval. One run config, measured
twice on the same items, does not give the same results twice. The stop
rules' default flip rate is 0.10 (`GUARD_NOISE_DEFAULT`): on an eval of 16
to 24 items, one or two items change with no change to the agent. So one or
two items that differ is what no change looks like, and 3 is the smallest
count that is not. It is a floor, not a test. Above it, the rules that were
there before decide.

Where code applies it:

- **The train rule** (`success_by_rule`). A gain on the primary target
  counts only on a row with at least 3 items that differ. A row that went
  down beyond doubt counts only with 3 or more. When the primary target
  shows no win and no loss, and no other reason refuses the arm, the
  verdict is unverified: `successful` is false, the record ends
  `— UNVERIFIED` (not `— REFUTED`), and code adds a `verdict: unverified: …`
  line with the counts. A target with no gain and fewer than 3 items with
  room is unverified too: it could not show a gain. A thin gain beside a
  score of the same target that fell on 3 or more items is "no gain", not
  unverified. When the analyzer vetoes for a reason of its own (a
  regression, holes, a dominated merge), the record stays `— REFUTED`. An
  arm unverified on train is not a successful verdict, so it is not a merge
  ingredient. One exception, on train only: an arm that fixes every item with room and breaks none keeps its
  ticket to the val gate, as the analysis skill says for an eval at its
  ceiling.
- **The val gate under quality.** A falling guard blocks promotion when at
  least three items differ and either the paired test is significant or the
  interval lies below zero. Each config has one nominating experiment per
  wave. An owner hold requires a null winner. Baseline history records the
  config after its pointer write succeeds. A candidate whose targeted rows show no
  win and no loss is unverified (`gate_unverified`). The single-candidate
  rule returns no winner with the reason. With two or more candidates, the
  unverified ones are not handed to `promote_best`. When none is left, code
  decides "no winner" and no agent is dispatched. When the agent still
  names an unverified rc as the winner, code refuses it, as it refuses a
  holed winner. The rejection line says "unverified at val": not a loss,
  also when another candidate won. A row with fewer than 3 items that
  differ is never a regression or a win "beyond doubt" in the gate's rules.
- **Speed and cost.** On train and at the gate, a candidate that is
  clearly faster or cheaper, and whose quality refusal rests on fewer than
  3 items that differ over every row, is unverified
  (`speed_quality_unverified`). It is still not promoted.
- **A null result** ("no gain") needs no items that differ. It needs
  chances: at least 3 items with room. A row with fewer cannot show a gain,
  so it cannot show the absence of one.

A row with no counts (stored before the fields existed) is never thin: the
rule does not guess.
### 7.4 The spread of labels, for a classifier

[`label_spread.py`](../src/kiln_harness_tuner/label_spread.py). A classifier
can give one class to most inputs. A pass rate shows that items fail, not
that the failures have one shape. So, for a classifier task, code counts the
labels that a run config gave on the train items, and puts them beside the
labels that the same items expect. Code only: it reads the project on disk
and stored train rows, so it starts no job and costs nothing.

**Which task is a classifier.** Code decides from the task's output schema
(`output_json_schema` of the task record on disk). A label field is a
top-level property whose schema is a closed set of two or more values: an
`enum`, a `boolean`, a `const`, an `anyOf` or `oneOf` of those, or a local
`$ref` to one. The shape is not clear, and the check does not run, for a
task with no output schema (a free-text answer can be a label, but code
cannot know the set), for a closed set below the top level, and for a list
of labels. Nothing is guessed: `label_spread_note` says why. Dataset task
runs (the items of a V1 eval) have no `reference`, so they are not counted,
and the note says so.

**Which field holds the label.** A closed-set field is compared only when
the train references hold its expected value, because a spread with nothing
beside it says nothing: a correct classifier on data where one class is
common also gives one class to most inputs. Code pairs a field with a key
of the eval inputs' `reference`, first by name (the key and the field have
the same name once words such as `expected` and `label` are removed), else
by values (the one key whose every train value is in the field's closed
set). A yes-or-no field pairs by values only when it is the only
closed-set field, because a two-value set fits too many keys by chance. A
field that pairs with no key, or with more than one, is left out and named
in the note, and so is a field paired by values. Each paired field gets its own row.

**Train only.** An expected label on val or test is held-out knowledge. The
expected labels are read only for the eval inputs of the run's train set
(`train_set.json`, section 6), and the given labels only from stored
`split=train` rows whose item is in that set. So the rows go to agents
before the gate. A test holds this: a val item changes no count.

**The numbers** (`LabelSpread`), over the items that have both an expected
label and a stored output: the count of each class, expected and given;
`predicted_outside`, the outputs with no value of the closed set;
`top_label`, the class given most often; and `collapse_fraction`, which is
(given count of `top_label` − expected count) / (items that expect another
class), and 0 when that is below 0. It is the net share of the other
classes' items that got `top_label`: 0 when the class takes no items of
other classes, 1 when every item got it. `p_value` is the exact two-sided
McNemar test on the items where the expected class and the given class
disagree about `top_label`. It is None when the items moved into
`top_label` do not outnumber the items moved out of it.

**When it is called a collapse.** `collapsed` is true when
`collapse_fraction` is at least `COLLAPSE_FRACTION` (0.5) and `p_value` is
below `SIGNIFICANCE_ALPHA`. The limit rests on the definition of the
failure, not on a measurement: "one class to most inputs". At 0.5 or
above, `top_label` always has at least half of all the items, whatever the
expected spread is. The measure is a share of
the other classes' items, so one limit holds for two classes and for
twenty, and for a common class and a rare one. The p-value keeps a set of a
few items from the flag: a full collapse needs six items of other classes.
`collapsed` is a data flag, like `significant`. No code decision reads it.

**Where the rows go.**

- The planner: `BatchPlanInput.label_spreads` and `label_spread_note`, for
  the present baseline, recomputed every wave from the stored train rows
  that the planning step reads anyway.
- The analyzer: `AnalysisBundle.label_spreads`, one row for the candidate
  and one for its parent, on the evals of the table.
- The wave log: a `label_spread` event for each read (`rc`, `role`,
  `collapsed`, `spreads`, `note`), and the `label_spreads` of each
  `arm_results` event. A collapsed row prints one terminal line, one time
  for each run config.
- The report: the `## Label spread (code-computed)` section (section 11).

The check is advisory. A project that cannot be read, or an error in the
check, gives no row and a note or a `label_spread_failed` event, never a
lost wave or a failed item. The playbook
`classifier-collapses-to-one-class` of the knowledge skill says what to try
on a collapsed row.

## 8. Memory

[`memory.py`](../src/kiln_harness_tuner/memory.py) owns **when** a record is written;
[`memory_schema.py`](../src/kiln_harness_tuner/memory_schema.py) owns **what** it says.
The split exists because the API has no structured field beyond tags, so every
state is encoded in text. One module owns that text, so each format has one
writer and one parser.

`memory_schema.py` holds the tag-to-kind precedence, the issue prefixes, the
experiment suffixes, one `key: value` line codec, the code-owned render blocks,
and one typed view per kind. Parsing is lenient, so legacy and agent-authored
records load with empty fields instead of raising. Rendering is strict and byte
identical. Every writer that takes a record id hydrates it as the view for its
kind, so an issue writer handed an experiment id refuses with `RecordKindError`
**before** writing.

Writers, one function per write: open an experiment, record the run config it
built, record the verdict, mark it failed, promote the baseline, record the val
stats, stamp promoted / held / rejected, mark an issue fixed / regressed /
won't-fix, link an eval, record an open question, record a smell, record
an owner question and its answer.

**Smell issues** (`record_smell`, section 18) are written by code from the
baseline reviewer's findings. Each is an issue with the tags `issue`, `p1`,
`smell`, `smell_<id>` (the smell document) and `audited_rc_<rc>` (the run
config it was found in), and with no eval binding. An open issue of the
same smell and run config is not written again. `find_smell_issues` reads
them back in any state: one is enough to show that the run config was
reviewed. `close_smell` closes the smell issue of an earlier baseline that
the present baseline no longer shows (section 18.6): the `FIXED:` prefix,
and one line that code composes, `- no longer shown on baseline <rc>
(<date>): <basis>`. It writes nothing on an issue that is closed already.

**Defect records** (`DefectRecord`, `RecordKind.EXTERNAL_DEFECT`) name a
defect outside the harness: a tool that returns wrong data, stale data, a
quota. No change to the run config can fix one, so it is not an issue, and
no experiment is planned on it. A record is a task-scope memory with the
one tag `external_defect`, the overview `FIX ELSEWHERE: <source> (<kind>):
<what was seen>`, and `key: value` content lines: `source`, `defect`
(`broken_tool`, `stale_data`, `quota` or `other`), `seen`, `checked` (how
it was told from a harness problem), `items` (the train items whose traces
show it), `blocked items` (the items among them that no harness change can
make pass), `evals`, `run configs`, `issues`, `harness` (what a harness
change can still do) and `recorded` (the role, the run, the date). The planner or analyst records the defect through its Kiln memory route using the external-defect recipe. The owner resolves a record after
the fix: `RESOLVED:` at the start of its overview (in any case), or a
delete. A record keeps at most 30 item ids, the blocked ones first. `MemoryWriter.open_external_defects` reads
the open records for the planner's input, for the defect guard (section
3.2) and for the report (section 11). A failure card
(`get_failure_cards`) names the open records that list its item
(`defect_ids`, `blocked_by_defect`); that read is advisory. The baseline reviewer records none:
it writes nothing and does not diagnose a failed item. It can name the
smell `tools-on-a-live-server`, and the playbook
`a-defect-outside-the-harness` tells the planner and the analyzer how to
confirm a defect before they record it.

Both caps are enforced by the API and clamped client-side before any write:
`OVERVIEW_MAX_CHARS` and `CONTENT_MAX_CHARS` in `memory_schema.py`. The clamps
are structure-aware — a replacement write keeps the head's identity lines and
the `next:` tail around a truncation marker, and an append always keeps the
appended line, dropping the oldest first behind a history marker, so lineage
survives.

**Planner text is bounded before it is rendered.** An experiment overview
starts with a label that carries the planner's technique, `EXP <id>
(<technique>): `, and ends with a state suffix such as ` — RUNNING`. A long
technique could fill `OVERVIEW_MAX_CHARS`, and the clamp would then cut the
suffix. The record would read as a verdict, and the next lifecycle write on
it would be refused. Four rules keep the state readable:

- Every planner value in an experiment record is cut to one line and a bound
  before it is rendered: the technique to `TECHNIQUE_MAX_CHARS` (60), in the
  label and on the `technique:` line alike, the hypothesis, the predicted
  effect, the ids, the build's `change:` and the check findings. The planner's
  item keeps its full text. `_fit_stateful` also cuts the PREFIX when the
  prefix alone fills the cap, so the state suffix always lands whole.
- An experiment append keeps every line code reads back
  (`EXPERIMENT_HEAD_KEYS`, the gate notes) and drops other lines, oldest
  first.
- The verdict clamp (`_fit_verdict_content`) also keeps every head line,
  the `next:` line, and the exact lines code added (`measurement:`, the
  `verdict: unverified: …` line of section 7.3, the latency and cost
  lines). It keeps the analyzer's other lines from the top
  (its opening and its numbers table), so its interpretation prose drops
  first. When the protected lines alone are over the cap, the code lines
  lose their protection. Code adds lines after the analyzer's content: the `measurement:` line,
  the `verdict:` line (the train rule reads only the measured rows, so code
  applies it before the analysis), the latency and cost lines, and each carried line the analyzer did not
  re-cite. So the analyzer gets the room that is left, as
  `AnalysisInput.content_budget` (`memory.verdict_room`). A content over
  that room gets up to `SHORTEN_TURNS` (2) turns in the same session, which
  ask for a shorter content and take only the new `memory_content` from the
  reply. The clamp is the last step.
- No suffix is a verdict only in the verdict's shape (`EXP <id>: …`). An
  overview still in the opening's shape (`EXP <id> (…`) with no suffix reads
  `UNKNOWN`. `UNKNOWN` takes the forward moves of `RUNNING` and is not
  stampable. `record_verdict` removes a `(technique)` after the label, so a
  verdict never has the opening's shape. The janitor leaves an `UNKNOWN`
  record as it is.
- A refused lifecycle write (`MemoryWriteRefused`) on an arm's own record is
  logged as `memory_write_failed`, and the item keeps its outcome
  (`items._experiment_write`). So are a refused tripwire stamp and a refused
  winner stamp. Section 10 has the policy.

**Rejected ideas and the three-failures rule.** An idea is "the same idea"
when code can count it: the arm's lever (its `technique`, lower case) plus
the technique document of the knowledge skill that the plan applies
(`FixWork.technique_id`), or, for a plan or a record from before that
field, each document that its hypothesis names (`techniques/<id>.md`),
sorted (`memory_schema.idea_key`). `FixOpening`
writes it on an `idea:` line, and `record_verdict` carries the line over
the analyzer's content (`CARRIED_KEYS`). A record from before the line
existed gets the key from its lever alone: a verdict replaces the
opening, so most older records have lost their hypothesis line.
`MemoryWriter.rejected_ideas` reads every experiment record of the task,
so the count covers every run on the task. A failure is an arm that ended
`REFUTED` or `NOT LANDED` (`IDEA_FAILURE_STATES`): a train measurement
that says the arm did not fix its issue. A `DEAD END` is not counted: most
are a fault of the build (a generality leak, a judge copy, a missing
reference) or a lever that did not apply. An infra failure, an abandoned
arm and a capped arm are not results. Failures are
counted by run config, so an arm that measures an existing run config
again counts once with the arm that built it. A verdict is a win. An idea
with `IDEA_DROP_FAILURES` (3) failures on an issue and no win is dropped,
and code writes its record once (`sync_dropped_ideas`): a task-scope
`dead_end` with the tag `dropped_idea`, the overview `DROPPED IDEA: <idea>
on issue <id> — failed <n> times (<arms>)` and the content `DroppedIdea`.
The record keeps the drop when the experiment records are gone. A later
win on the issue lifts it: code stamps the record ` — LIFTED <MM-DD>` with
a `lifted:` line (one `idea_lifted` event), and a lifted record keeps
nothing. The key does not read the meaning of a
hypothesis: two different prompt changes that name no technique document
are one idea. That is the conservative choice: it drops an idea sooner,
and the planner can still plan an arm on it, with a reason.

Discovery writes use Kiln memory routes permitted by the job role. Trusted code owns lifecycle changes, including promotion, owner answers and the validation summary.

## 9. The promotion gate

`maybe_promote` in `orchestrator.py`. A candidate needs **both** halves: the
planner marked the item a promotion candidate, and the analyst judged it
successful on train.

1. **The val pass — code.** Every active eval at `split=val`, for each
   candidate and for the current baseline. An eval is active if it has no spec,
   or its spec's status says so; an eval with no default eval config is not
   active. Every candidate and the baseline run the **same** eval config, so no
   comparison mixes judges. This is the only place the loop reads val.
2. **The integrity checks — code**
   ([`integrity.py`](../src/kiln_harness_tuner/integrity.py)). (a) A candidate whose
   prompt shares a run of 8 words with a judge prompt, an eval config, a
   spec or an eval description — a run the baseline's prompt and the task's
   instructions do not contain — or names an eval (10 characters or more)
   verbatim is made ineligible. The template of the candidate's input
   transform is read the same way, with the baseline's template exempt
   too. (b) A median output length on val more than
   2× the baseline's either way, or changed top-level JSON keys, and (c) a
   kind of write action in the candidate's val traces the baseline's never
   show, and (e) a tool with a write name behind a sub-agent that the
   baseline does not attach (section 20.7), are `integrity_flags`: a flagged winner goes to the promotion agent
   even under the code rule, and is promoted only when the rationale answers
   the flags in an `Integrity:` line. (d) A candidate whose prompt text
   or input transform
   differs from the baseline's gets one `integrity_review` session
   (no tools, no MCP server, read-only, input = the two prompts, the two
   templates when they differ,
   and the evals' criteria, never item data) that looks for PARAPHRASED
   criteria and eval-specific gaming; its findings are `review: …` flags,
   never a block, and a failed review is itself a flag.
   **The prompt texts** are the run config's frozen `prompt`,
   else the text the server renders for its `prompt_id` (`gen_prompt`: a
   saved prompt `id::<id>`, a generator such as `simple_prompt_builder`, a
   frozen `task_run_config::…`), else the saved-prompt listing, matched by
   the full `id::<id>`. A text that cannot be read is never a silent pass:
   an `unread: …` flag names it, and a flagged winner goes to the promotion
   agent. Every candidate gets one `integrity` line, "no flag" included.
   **One apply** (`_apply_checked`): whichever path decided — the speed or
   cost code rule, the single-candidate rule, the agent, a merge — code
   applies no promotion unless the winner's table went through these checks
   (`integrity_checked`), nothing BLOCKED it, and every other flag is
   answered by an `Integrity:` line. A winner that is not one of the
   candidates has no table, and is refused.
   **A block is visible and usable.** For each candidate that
   check (a) blocked, code prints one `gate_block` line with the reason
   (the copied passage and the eval object), stamps the candidate's
   experiment record `— REJECTED AT VAL` and appends a `- blocked at the
   val gate <MM-DD>: …` line with the reasons, and adds the block to
   `BatchPlanInput.gate_blocks` for every later planner of the run and to
   `RunStatus.gate_blocks` for the report. The rejection writer then skips
   that candidate: its block line gives its reason. With the build-time
   judge-copy check in place, check (a) is the final check, for a candidate
   whose evals changed after its build.
   **Only the val-free part travels.** The planner is a train-side agent,
   and the experiment record is train-readable, so nothing derived from val
   may reach them. The block path carries the findings of check (a) alone
   (`CandidateValTable.copy_findings`): the copied phrase and the eval
   object, read from the prompt or the input transform and the eval
   definitions. The (b)
   output-shape flags, the (c) write-action flags, the `integrity_review`
   findings and every val number are computed from val traces. Trusted code keeps the detailed evidence. The promotion agent receives integrity categories and counts, missing-item counts and error classes. The report input identifies blocked run configs and the number of reasons.
3. **The decision.** Under quality, with one candidate, a code rule
   (`decide_single_candidate`) decides. When it cannot decide, or its winner
   carries integrity flags, one `promote_best` session decides. With two or
   more candidates, one `promote_best` dispatch ranks them. A demonstrated gain needs a significant positive delta or a wholly positive interval on a selected, non-thin score. A separate reviewer decision can accept a train-supported fix when validation is inconclusive. On the primary score against the incumbent, the complete train comparison must improve, at least three distinct train failures named before a fresh build must turn into passes, and at least half of the named target items (`predictions.fixes_needed`), every named risk must hold, and observed breaks must stay within the fix check. Validation must improve on that same score with at least three differing items, complete coverage, and no decline on any compared score. The reviewer weighs the number of predicted fixes that landed, any other breaks, uncertainty and owner priorities. Code records this as `reviewed_fix` and keeps the issue open. If the evidence is inconclusive and the reviewer keeps the incumbent without a substantive veto, a clean fix gets an `INCONCLUSIVE` experiment stamp identifying the pair. Re-nominating this config against the same incumbent skips measurement. A different incumbent permits a fresh comparison under the ordinary promotion rules. Each directional score guards against demonstrated regressions. A candidate
   whose targeted val rows rest on fewer than 3 items that differ is not
   ranked (section 7.3). Under speed and
   cost, `decide_speed_gate` decides in code whatever the number of
   candidates (section 16), and a winner with integrity flags goes to
   `promote_best`. Automatic winners also go to the reviewer when the candidate declares a
policy hypothesis, the run has kickoff guidance, the task has owner questions or answers, or an open project
constraint needs review. Open owner constraints hold otherwise viable design ties for resubmission. The reviewer must clear each prospective design tie against any kickoff guidance or explicit owner answers.
`--gate-agent always` dispatches the agent every time.
   **Then the tie step — code** (`_settle_tie`,
   [`tie.py`](../src/kiln_harness_tuner/tie.py)). Under quality only, when
   the decision has no winner and no `blocked_on`: a candidate whose plan
   and build named the same technique document (`FixWork.technique_id`,
   `RcBuildResult.technique_id`) that says
   `Keep it.` in `If it does not move the evals` is tested for a tie. Code
   reads the document from the knowledge skill of the package; the
   document must be `active` and name the experiment's lever. The test:
   a whole, clean val table with no integrity flag; no row down
   significantly; no row down by more net items than the noise that
   `--noise-check` measured on its score (zero without a noise check);
   pooled net items, weighted by priority, at zero or above; then, for the
   candidates that pass, one paired drive pass on a val sample
   (`_speed_val_pass`), where cost and latency must not be clearly worse
   and have a median ratio of at most 1.03. The winner (the highest pooled
   net, then the cheapest, then the fastest) gets a decision with
   `grounds: "design"`. No agent can set `grounds`. A run makes at most
   `tie.MAX_TIE_PROMOTIONS` (1) such promotions. On the train side, such an
   arm runs without the `futility` and `residual` stop rules, and its
   train rule is "not worse" (`tie.train_verdict`). A merge never has a
   stance. The spec is `specs/projects/tie-promotion/`.
4. **The apply — code, strict order.** The `baseline` record first, then the
   `val` stats record, then the issue writes (fixed, from the winner's
   *train-side* result; regressed, from the decision's flags), then the
   winner's `— PROMOTED` stamp, then one `— REJECTED AT VAL` stamp per
   candidate passed over on complete val evidence, with its reason line.
   With no winner, the rejection stamps and their reason lines are the only
   writes: no issue record changes, because the baseline did not change. A
   promotion on a tie writes no `FIXED:`: val confirmed no fix.
   The wave records the nomination and marks the promotion as applied when
   the baseline write succeeds. Reports and the terminal use that receipt. For older event logs, a later wave starting from the nominee confirms the promotion. Historical snapshots without that evidence retain the nomination as unconfirmed.

Every candidate's table carries `errors` — every hole in its val assembly — and
`ineligible`. A candidate whose fill failed on either side, or whose coverage
fell below `--coverage-floor`, cannot win, and the orchestrator blocks it
regardless of what the agent decided. Without that field, a failed fill would
drop an eval in silence, and the rationale could still say "no regressions".

A candidate with holes is not judged, so it is not rejected either. The
holes are the fill and coverage holes of the val assembly, and under speed
and cost a paired pass that is missing or `incomplete` (`_val_holes`). A
quote block is a verdict, not a hole. Such a candidate gets no stamp and no
reason line: a `promotion_blocked` event ("val evidence incomplete — stays
pooled") and the wave's `pooled` list in RunStatus say so, and it stays
pooled for a later wave. Every path of the gate emits this event, the
single-candidate rule included. When `promote_best` picks a holed
candidate, the gate also refuses it as a winner (`promotion_blocked`
without `pooled`).

Code does not refuse a resubmission of a pooled rc (`existing_rc_id`), so
an rc whose val pass fails each time could come back in every wave. At its
second holed gate of one run (`HOLED_GATE_LIMIT`), code stamps each of its
records from those gates `— REJECTED AT VAL` with the reason "val
incomplete again". The gates need not be consecutive. At each later
counted gate, code stamps each record that is not stamped yet, so a write
that failed is written again. An rc with a failed write stays in the
wave's `pooled` list. The bound stamps before the decision, so also in a
wave with no decision. The wave's `rejected_incomplete` list in RunStatus
names these rcs.

Which gates count against a candidate:

- A speed or cost hole (a paired pass that is missing or `incomplete`) is
  never put on a side. It always counts against the candidate.
- A hole in the eval fills is put on a side, per eval. A failed candidate
  fill, a failed comparison or a candidate-side coverage under the floor is
  the candidate's. A cached candidate fill has no job total of its own, so
  its coverage is read against the baseline's job total when the baseline
  has one. A failed baseline fill or a baseline-side coverage under the
  floor is the baseline's. A pair hole (no paired items, a paired coverage
  under the floor) is the baseline's only when the baseline side of that
  eval is under the floor and the candidate side is not. Else it counts as
  the candidate's.
- A gate where every hole of the candidate is the baseline's does not
  count, while the baseline is under its own limit. Code counts the gates
  where the baseline side had a hole, per baseline rc
  (`Ctx.baseline_holed_gates`). At the `HOLED_GATE_LIMIT`-th such gate, code emits `baseline_val_holes`
  once, and the wave's `baseline_val_holes` in RunStatus names the
  baseline rc. From that gate on, the baseline-side holes count against
  the candidates too. Without this limit, a baseline whose val fill fails
  each time would pool every candidate at every gate until the run ends.

**There is no rollback, deliberately.** The ordering is the recovery design:
the baseline record is the authoritative pointer and is written first, so any
partial apply leaves the system pointing at the right run config. A crash after
it costs at worst some re-attempted work on an already-fixed issue, or a
missing stamp.

When the gate escalates on an open constraint instead of judging the numbers,
the candidates are stamped `— HELD` rather than rejected, and the planner may
resubmit them unchanged once the question is answered. A run inferring policy from train labels can
also reconsider an unresolved policy hold with sufficient train evidence
for each underlying interpretation. The promotion role gets the same
permission, guidance and real owner answers as the planner. It checks
each candidate's declared hypotheses against the actual change and train
evidence. A provisional interpretation needs a demonstrated targeted gain or
a train-supported fix accepted by the promotion reviewer under the ordinary
quality gate. A tie cannot promote it. The owner question stays open.

## 10. Errors

| Failure | Policy |
|---|---|
| eval job failure, errored items | sleep, re-invoke, bounded attempts — errored items store no row, so the re-invoke runs exactly the unfinished ones |
| a hung await | every await is capped: dispatches by their per-role wall-clock timeout, eval jobs by `DEFAULT_JOB_WAIT_TIMEOUT_SECS` |
| an agent `failed_infra` | the backoff ladder in `items.LOOP_DISPATCH_BACKOFFS`, then the item fails and code stamps its experiment record `— FAILED (infra: …)` at that moment |
| a malformed agent result | one in-session repair retry, then `failed_infra(parse_failure)` |
| plain REST | a few quick retries; a memory write still failing is **fatal** — state integrity beats liveness |
| a memory write REFUSED on a precondition (`MemoryWriteRefused`, e.g. a move the record's state does not allow) | logged as `memory_write_failed`; the item keeps its outcome and the run goes on (section 8). The refusal concerns one record and a retry cannot help |
| a missing train or val split | a hard error naming the eval. The loop never creates or repairs splits |
| `failed_expected` | not an error. A measured negative, recorded normally |
| the planner hard-failing | exit the run, `planner_failed` |
| the promotion gate hard-failing | skip promotion, note it. The candidates stay pooled and merge-eligible |
| the report writer hard-failing | the report still ships, rendered by code from `RunStatus` |
| a smell detector raising | that detector is skipped (`smell_detector_failed`); the others run. A run config that cannot be read skips them all (`smell_detection_skipped`) |
| the baseline reviewer failing, timing out or turned off | the run goes on with the code detections. The event `baseline_review_skipped` gives the reason, and the report states it |
| the owner questions step raising, or a write of its records failing | the run goes on (`owner_questions_skipped`, `owner_question_write_failed`, `owner_answer_write_failed`). A question that was not written still reaches this run's planner; a later run does not find it |
| no answer from the owner (no display that can ask, `--no-interaction`, Esc, the wait over, the app closed) | the default infers a rule from consistent train labels. With `--ask-owner` or insufficient train evidence, the question uses its conservative fallback. The record stays `OPEN: `, the planner gets it in `open_owner_questions`, and the report lists it |
| the knowledge skill unreadable at run time | detections and findings are kept unchecked (`knowledge_unreadable`); a finding whose id does not fit a memory tag is dropped |
| a smell id that is not a smell document | the detection or the finding is dropped (`smell_unknown`) |
| the earlier smell issues unreadable, or a close write failing | every issue of the failed read stays open (`smell_issue_check_skipped`); a failed write keeps that one issue open, and `smell_issues_checked` names it with the reason |

**The tripwire.** More than half a wave's items ending `failed_infra` with the
same error class marks the wave aborted, notes the incomplete experiment
records, and backs off `TRIPWIRE_BACKOFF_SECS` once (not after the time limit:
the wrap-up wave starts at once). Two consecutive tripwires
end the run — *after* the promotion gate has run over what completed.
Items that completed keep their results and their honest status; only the
memory overview gets the abandoned stamp.

**Provider quota** is its own circuit breaker (`provider_errors.py`; it
knows OpenRouter's "Key limit exceeded" 403, OpenAI's
`insufficient_quota`, Anthropic's "credit balance is too low", a Gemini
RESOURCE_EXHAUSTED that names a daily or billing quota, and any 402, and a
failed drive is diagnosed through a one-item judge-free eval job). It prints one plain
line, e.g. "stopped: OpenRouter key limit exceeded (monthly limit) — raise
it on the OpenRouter dashboard": a classified quota error ends
the run through the code-only report rather than through the ladder.

**The janitor** has exactly one source of work. Inside a live run, a terminal
failure stamps `— FAILED` immediately and a tripwire-aborted item is stamped at
once, so a `— RUNNING` record at startup can only be a dead orchestrator. The
run lock is what makes that inference safe.

## 11. Observability

**`RunStatus`** in [`schemas.py`](../src/kiln_harness_tuner/schemas.py) is the one state
object. Everything downstream is a view of it and of the events: the
display and the report writer's input. Another host can render it its own
way.

- **The display.** It sits in the event fan-out beside the wave log and the
  tracker, and it never changes the run. Two implementations:
  - **The terminal app** (`tui/`, built on Textual), when stdin and stdout are
    both terminals. It shows the start-up and the run in one full-screen app.
    The app runs on the main thread, the start-up on a thread of its own, and
    the run on a third thread with its own asyncio loop. The run's display is
    `TuiSink` (`tui/sink.py`): it stamps each event, puts it on a queue, and
    never raises into the loop. A timer on the app drains the queue four times
    a second, folds the events into the run model (`tui/model/`, pure Python,
    with its own `RunStatusTracker` subclass), and redraws only the widgets
    whose text changed. Nothing on the run thread waits for the app. The app
    reaches the run only by cancelling it, the way a signal does: it catches
    SIGTERM, SIGHUP and SIGINT itself and passes them on. The app looks up the
    run config names in Kiln on its own loop, at most once every 10 seconds.
    When it closes, it prints a plain closing block: the start's summary and
    rerun command, the exit line, Best Confirmed, the report, the run
    folder and the next steps, built by the same code as the plain lines.
  - **`PlainUi`** (`ui.py`): plain timestamped lines, for `--no-progress`, a
    CI log, and every run with no terminal. The plain path never imports
    Textual.
- **The wave log** (`wave_log.py`) is the append-only audit trail under
  `runs/<run_id>/`.
- **The report** — the report-writer agent returns markdown and **code** writes
  `reports/kiln-harness-tuner-<run_id>.md`, then appends a code-computed spend appendix.
  A format-critical file is never written by an agent. Code also appends,
  when they have content, the speed table, the Detectability appendix, and
  three tables from `report.py`. "Why each candidate stopped" has one row per
  arm and merge item: the stop rule or outcome in one plain sentence
  (`STOP_REASONS`, with the raw code for a code it does not know), and the
  items judged of the items planned per eval. "Graded predictions and the
  fix check" has one row per arm that code graded (section 4, step 5): its
  target items fixed, its at-risk items broken, the passing items that
  broke against the noise rate, the breaks the plan did not predict, and
  `ok` or `FLAG`. "Screened candidates:
  trade-offs" has one row per screening candidate of the run
  (`RunStatus.screen_results`, folded from the `screening_round` events): the
  baseline passes it lost and the failures it fixed, its cost and latency
  ratios against its round's baseline, the verdict and the rc id. The rows
  are cheapest first under `cost`, fastest first under `speed`, and highest
  net change first under `quality`. These tables only report. They change
  no stop rule, no screening verdict and no promotion. "Issues with no
  eval" lists
  each open issue that no eval binds, read from memory when the report is
  written (`RunStatus.issues_without_eval`), so the issues the run created
  are in it too. Closed issues, the baseline-audit issues and the `smell` issues (section 18) are left out.
  A row says when the eval-building guard dropped a planned eval build for
  the issue (`RunStatus.dropped_eval_items`, folded from the
  `eval_item_dropped` events). The code-rendered fallback report reads
  once, without the client's retry ladder, because on a fatal exit Kiln
  can be what failed. When the read fails, the rows are the dropped items'
  issues and the ones setup found with no eval binding. The
  section tells the owner to create each eval in the Kiln app, with a link
  to the Kiln docs on evals.
  "## Fix elsewhere: defects outside the harness (code-computed)"
  (`render_fix_elsewhere_appendix`) is there when the task has an open
  defect record (section 8), from this run or from an earlier one. For
  each record it gives the tool or the source and the kind of defect, what
  was seen, how it was checked, the train items that show it with their
  evals, the items that cannot pass until it is fixed, the run configs, the
  issues that it explains, what a harness change can still do, each later
  report of it, who recorded it and in which run, the memory id, and what
  the defect guard did in this run (`RunStatus.defect_guard_actions`,
  folded from the `defect_guard` events). It ends with how the owner
  resolves a record. The records are read from memory when the report is
  written (`RunStatus.external_defects`), on both report paths; the
  fallback report reads once, without the retry ladder. When the read
  fails, the rows are the one-line summaries of the records that agents
  wrote in this run (`RunStatus.recorded_defects`, folded from the
  `memory_written` events). The section does not depend on the report
  agent: the agent gets the same records and only points at it.
  In native Kiln MCP runs, the display infers memory creation from the
  project and task listings at the end of each connected session. It
  excludes IDs created by this loop and reports each remaining new ID
  once. If sessions overlap at creation time, the displayed role is
  empty. Other people or tuners writing during the same window can appear
  in this feed. Edits to old records and writes seen only by a cancelled
  session are omitted. A listing failure leaves the tuning run running.

  "## Design review" (`render_smells_appendix`) is there when a baseline of the
  run had a detection or a finding, or a review that was not done. For
  each baseline it gives the review's status line, the detections table
  (the fact, the reference and its source, and the reviewer's reading of
  it) and the findings table (the evidence, where, the confidence, and the
  id of the `smell` issue code wrote), and then the smell issues of
  earlier baselines that code closed on this baseline (the issue, the
  smell, the baseline it was found in, who decided, the basis, and the
  reviewer's note). It is folded from the
  `smell_detections` and `baseline_review` events (`RunStatus.detections_by_rc`,
  `RunStatus.baseline_reviews`), and the fallback report has it too.
  "## Questions for the owner (code-computed)"
  (`render_owner_questions_appendix`) is there
  when the run had an owner question (section 18.7): each question, why it
  is asked, its options with the default marked, and the owner's answer or
  the default the run took, with the id of its memory record. It is folded
  from the last `owner_questions` event (`RunStatus.owner_questions`).
  "## RAG configs (code-computed)" (`render_rag_appendix`) is there when
  the run created a RAG config: each one with its tool id, its parts in
  one line, the run configs that attach it and its state against the
  final baseline. It is folded from the `rag_configs` event that the run
  end writes (`RunStatus.rag_configs`).
  "## Label spread (code-computed)" (`render_label_spread_appendix`) is there
  on a classifier task (section 7.4). For each baseline of the run, and for each candidate
  with a collapsed row, it gives one line (collapsed or not, onto which
  class, the collapse fraction, the limit and the p-value) and a table of
  each class with its expected count and its given count. Train only. It
  is folded from the `label_spread` events
  (`RunStatus.label_spreads_by_rc`), and the fallback report has it too.
  "## Sub-agents (code-computed)" (`render_sub_agents_appendix`) is there when the run
  created a sub-agent. It is folded from the `sub_agents` event
  (`RunStatus.sub_agents`; section 20.6).
- **The transcripts.** The dispatcher copies every agent session's
  transcript into `traces/` (Claude's and Codex's session files, OpenCode's
  `opencode export`), through a redactor that blanks known credential
  shapes — an agent's tool result can carry whatever it read.
- **The terminal lines** (`cli._run` and `cli.main`). When the run folder
  exists, before the first display line:
  `harness-tuner: run <run_id> — files in <run folder>/`. In the app, this
  line and any other write to stdout or stderr go to a stray-output file,
  which is added to the run log when the app closes; the closing block names
  the run folder. At a clean finish:
  `harness-tuner: run finished — report: <path>`. After a SIGTERM, a SIGHUP
  or a Ctrl-C, on stderr: `harness-tuner: run folder: <run folder>` once the
  folder exists, whose `kiln-harness-tuner.log` holds the details. After an
  error, the error screen names the run folder (`Run folder: <path>`) and the
  fallback report when one was written (`Report: <path>`).

All of these are in the state folder, never in the folder the run was started
from.

## 12. Sandbox and scope

The agent CLI receives the role URL assigned to its job. Kiln enforces access when handling each request. See [agent-cli.md](agent-cli.md) for saved response files and private sessions. See [limitations.md](limitations.md#containment) for the split and filesystem boundaries.

## 13. Layout

```
src/kiln_harness_tuner/
                    the orchestrator: cli, wave loop, items, analysis,
                    memory, schemas, observability
  demo_project/     the moderation example's Kiln project, shipped as
                    package data for --demo-project
  dispatch/         the dispatcher seam, and the claude -p, codex exec and
                    opencode run implementations
  knowledge/        trusted reads of canonical optimization knowledge
  model_facts.py    shared-role model and provider reads from the Kiln app
  model_catalog/    model records used by restrictions and release-date checks;
                    read from Kiln by trusted loop code
  onboarding/       the start before a run: the Kiln and task checks, the API
                    keys, the guided questions, the summary and the rerun
                    command
  smells/           baseline detectors and their evidence
  tui/              the terminal app (Textual) of an interactive run: the
                    start-up and run screens, and the run model
docs/               the reference documentation
specs/              backlog.md: the known gaps and
                    the pending ideas of the knowledge system
examples/           the moderation example and a model policy
launcher/           the PyPI `harness-tuner` launcher: its own package, which
                    finds or installs a desktop release and runs its tuner
                    (its README.md, the PyPI page, is made from README.md
                    by sync_readme.py)
tests/              the offline suite — no live server, no model spend
  tui/              the terminal app's tests
  packaging/        the CI smoke test of the installed wheel
```

## 14. Portability guardrails

Four invariants, kept so that moving the loop to a server stays mechanical:

1. **Kiln API access.** The orchestrator uses REST and its clients use Kiln MCP.
2. **Dispatch behind the seam.** `claude -p`, `codex exec` and `opencode run`
   are three implementations.
3. **State in memory and Kiln artifacts only.** The wave log and the scratch
   tree are disposable observability, never state a host would have to carry.
4. **UI behind `RunStatus`.**

## 15. Testing

The suite is fully offline: a fake dispatcher, a fake Kiln client and canned
transcripts. No live server, no model spend, so it runs on every change.

Tiers: the statistics assembly and the baseline-if-needed tree against a fake
client; the memory formats string-asserted, because they *are* contracts;
whole waves against scripted agent results — promotion, head-to-head, tripwire,
time limit into wrap-up, janitor, `loop_exit`; the dispatcher's plumbing against
recorded `claude -p` output, which covers prompt rendering, the fenced-JSON
extraction, the repair retry and usage parsing.

The tuner tests cover path handling, the dispatch boundary, preflight errors, CLI flags, frozen splits, model and tool policies, candidate ownership and transcript receipts. The MCP skill checks resolve published references, verify the donor manifest and validate the knowledge index. The shared-role tests exercise route grants and file boundaries.

**The packaging smoke test** (`tests/packaging/smoke_installed_wheel.py`)
builds and inspects the sdist and wheel. It installs the wheel and matching
Kiln dependencies as a uv tool in a temporary home. It checks the public
command, demo files, terminal stylesheet and installed optimization knowledge.

With `--with-desktop`, the installed `harness-tuner` starts from an empty
folder with a scripted Claude client. The client reads the canonical skill
over the local desktop review role, gets a successful ping and a refusal
for a project listing. The fixture refuses the first setup write before
any model call. The check reads the session receipt for both the default
state folder and a custom folder.

**What no test covers** is a live run. The rendered settings, the rendered MCP
configuration and the read fence are proven against a real `claude -p` only by
running one. The suite covers their construction, not their effect.

## 16. The speed and cost objectives

`--objective speed` (default `quality`) makes the loop optimise per-request
wall-clock latency and hold quality. `--objective cost` does the same with
the per-request provider cost (`run_cost`, the task run's own `usage.cost`)
in place of latency: every comparison, rule and stage below applies with
"cheaper" for "faster" (`LatencyComparison.metric` is `latency_ms` or
`cost_usd`; [`objective.py`](../src/kiln_harness_tuner/objective.py) names the
decisive metric). The latency metric is `usage.subject_elapsed_ms` on a task run and
`task_run_usage.subject_elapsed_ms` on a stored eval result. It includes
subject tool calls. A multi-turn job sums the subject's turns, excluding
the synthetic user. Queueing and judging are outside this timer. For an
older record, the tuner can use provider latency when it can establish
that the subject called no tools. The cost metric retains measured zero
costs. Two zero-dollar requests have ratio 1. A positive candidate cost
against zero has an unbounded ratio. The median is represented as null with
`median_ratio_unbounded: true` in JSON and counts as a measured regression
for the parent cost check.
Both pairs contribute to the sign-test counts.

**The comparison is paired.** Latency moves with provider load and with the
loop's own concurrency, so a new arm is never compared with a stored number.
`paired_drive_pass` drives the reference and the candidate on the SAME items
in the SAME window — per item, the arms back to back, the order rotating from
item to item — on a fixed sample (`SPEED_SAMPLE_ITEMS`, chosen by a hash of
the item id). No judge runs; the drives are provider spend
(`latency_drives`). Three numbers come out:

- `median_ratio`, the median over items of candidate / reference;
- the exact two-sided **sign test** on how many items got faster and how many
  slower, ties dropped — a few slow outliers cannot carry it;
- **the tail**: each arm's p90 and the ratio, with a 95% paired bootstrap
  interval (`BOOTSTRAP_RESAMPLES` resamples of item pairs, fixed seed).

`clearly_faster` = the sign test significant at 0.05 with more items faster,
a median ratio below 1, and no significant p90 regression — the bootstrap
interval of the p90 ratio lying entirely above 1 blocks it. A faster middle
with a slower tail is not clearly faster. Fewer than `MIN_PAIRS` pairs gives
no verdict. The spread (p75 − p25) is reported beside both arms.

**Drives through eval jobs**
([`job_drives.py`](../src/kiln_harness_tuner/job_drives.py)). A drive normally uses
`POST …/tasks/{t}/run`. That endpoint runs one input once: it starts no
OpenEnv episode and no simulated user. So `EvalJobDriver.needed` sends a
drive through an eval job when the task's `turn_mode` is `multiturn`, when
a run config of the drive lists an OpenEnv tool (`kiln_tool::openenv::…`),
or attaches a sub-agent that lists one (section 20.1), or
when an input has an `openenv_reset`. This applies to baseline timing, train
timing chunks and the val gate. Code probes always start a judge-free train
job with the `tuner_build` role, including on single-turn tasks. The server
checks which examples and retrieved documents the subject may use. A fresh
probe counts only the returned trace of its selected job, item and run config.
A stored probe reads the role-visible results for the selected train split
and skips rows whose subject was withheld or missing. A later judgment of
the same trace adds only its judge cost to the drive's subject and synthetic-user spend.

- **One drive, one job.** `EvalJobDriver.drive` starts an eval job on the
  item's own eval (the first by id whose split holds it) with that eval's
  default config, `item_ids` = the one item and `split` = `train`. The
  val gate's pass is the one caller that names `val`; it is code, and no
  agent sees its items. A drive never names `test`. The job starts the
  episode and runs the synthetic user exactly as a measurement does.
- **Each drive is fresh.** The job requests `judge: false` and runs the
  item again even if it already has a score. The tuner reads the task run
  named for this item in the job's `result.driven_runs`. Its
  `usage.subject_elapsed_ms` and `usage.cost` provide the measurements.
  A rejected request or missing drive is a failed measurement. The tuner
  sends each start request once because replaying it starts another drive.
- **The pairing is the same.** Per item the arms still run back to back
  and the order still rotates. Each arm's drive is one job, and the next
  arm's job starts when it ends.
- **Spend.** The task call's cost is the per-request metric. The synthetic
  user's cost (`synthetic_user_usage`) counts toward the pass's spend.
- **Concurrency.** Each job holds one eval-job slot of the analyzer
  (`Analyzer.job_slot`), so `--max-concurrent-evals` caps these jobs with
  every other eval job of the run.
- **Errors.** A failed drive carries the job's own error text, which holds
  the provider's message. A quota or auth failure stops the run, as on the
  run endpoint. No diagnosis job follows.

**Setup.** Setup measures the baseline on the full train split in every
objective. Under speed and cost it times the baseline on the sample at the
same time (`ensure_baseline_speed`, also once per new baseline): the
planner's `baseline_latency` and `baseline_cost`. The two run concurrently
because the measurement takes most of setup's wall-clock and the timing is
only drives; the timing is therefore taken under the load of the
baseline's own eval jobs, and it is orientation for the planner, never a
verdict. While the measurement runs, a line every
`progress_interval_secs` (30) gives items done of total per eval, read from
each running job's own progress (`GET /api/jobs/{id}`): "baseline
measuring: eval_a 40/120, eval_b 12/30 (1 errored) — 2
job(s) running".

**One measurement engine**
([`measure.py`](../src/kiln_harness_tuner/measure.py)). Every candidate run config
is measured on train by `measure(ctx, candidates, spec)`: an arm, on its
whole targeted train split, and a screening round, N candidates on one
capped queue. An arm's
measurement that completes IS its train measurement: the analysis reads its
stored rows and re-drives nothing.

- **The queue**, drawn once from TRAIN only, seeded (`<run id>:<item id>`,
  or `<run id>:screen` for a round) and recorded (`queue_drawn`, with every
  item, its stratum and its block). First the items the planner named
  (`target_items`). Then the DISCRIMINATING block: up to `DISC_FAILS` (8)
  items the parent fails on the targeted evals and up to `DISC_GUARDS` (4)
  it passes, round-robin across the evals. An item fails when its value is
  on the bad side of the pass line of its score type (`analysis.pass_line`):
  0.5 for pass_fail and pass_fail_critical, 3 for five_star. A value on the
  line passes. So a plain fail (0) under pass_fail_critical is a fail. The
  engine uses the same line for the parent's pass, the candidate's pass,
  fragility and `trial` landed. Then the REMAINDER: per eval the
  rest of the train split, the parent's failures, passes and unscored items
  interleaved in proportion (`_interleave`), round-robin across the evals.
  The universe is the eval's train split on disk plus any train row the
  server stored. The parent's rows come from `ensure_measured` (a stored
  row is never re-driven). Under speed and cost the block is guard-first
  (below).
- **Chunks.** The first chunk is the named items and the discriminating
  block; each later one `JUDGE_CHUNK` (12) items; a screening round has
  `looks` equal chunks. Each chunk is judged per eval by one eval job
  narrowed to its items (`Analyzer.trial`, rows stored and reused by any
  later measurement). The parent's judgments are its stored rows. When
  timing or cost matter — a speed or cost objective, a model-level swap
  whose lever needs checking, and every screening round —
  each chunk first drives the next `TIMING_CHUNK` (15) items judge-free, up
  to `TIMING_MAX` (30): the candidates, the reference (the run's baseline)
  and each candidate's parent when that is another run config, back to
  back per item in one window (`timed_drives`). Timing pairs come from the
  uncapped queue order, so a small screening round is still timed on 30
  items. Latency, cost and output validity are recorded per item.
- **Stop rules after every chunk**
  ([`stop_rules.py`](../src/kiln_harness_tuner/stop_rules.py)): the objective's
  defaults (`default_stop_rules`) merged with the planner's rules for the
  candidate (`FixWork.stop_rules` or `ScreenRequest.stop_rules`; one of the
  same kind replaces a default, any other is added). The rules read off the
  timing drives alone (`TIMING_KINDS`) are checked right after the chunk's
  drives, so a candidate they stop is never judged on that chunk. The
  first rule that fires stops the candidate with its numbers. The kinds:
  - `eval_metric` (quality objective) — quality clearly worse: a one-sided
    z-test on the stratified estimate (below) of the net change against
    the parent, alpha 0.05 split over the quality looks, never before
    `QUALITY_MIN_N` (6) judged items;
  - `guard_losses` (speed and cost, in place of `eval_metric`)
    — losses on the judged items the parent passes clearly above the
    noise flip rate: a one-sided exact binomial test, alpha 0.05 split
    over the quality looks, never before 6 judged passes. Fixes of the
    parent's failures are not counted (below);
  - `latency_ratio` (speed), `cost_ratio` (cost) — the candidate over the
    baseline on the paired drives; with `alpha`, a one-sided sign test that
    the per-item ratios lie above
    the threshold, alpha split over the timing looks, never on fewer than
    `TIMING_MIN_PAIRS` (6) pairs; without `alpha`, a kill line;
  - `not_better` (speed, cost) — once the timing pairs are in: not clearly
    faster (cheaper) than the baseline, or clearly slower than its parent
    (`latency.clearly_slower`); a pass that lost pairs to errors stops with
    its incomplete note; a split too small for a verdict gets none;
  - `futility` (arms only, early only) — the targeted eval cannot end
    better than the parent even if every item still to judge went the
    candidate's way (under speed and cost: an eval cannot end within its
    noise allowance);
  - `residual` — once the discriminating block is judged: fewer than half
    its failures fixed, or guard breaks clearly above the noise flip rate
    (a one-sided exact binomial test at alpha 0.05, one look; see below)
    (under speed and cost: more broken than fixed). Its line
    says which: `k of n guards broke, within noise (p=…)` or `clearly
    above noise (p=…)`. On by default, under the quality objective only, for a fix
    arm with no named targets that changes no model-level key (`items.SWAP_KEYS`) and was not
    opted out (`residual_gate: false` with a reason). It is not a default
    under speed and cost: it sets fixes against losses,
    and `guard_losses` covers the losses;
  - An explicit `targets` rule stops an arm if any named item still fails
    after the named block. By default, the grade records missed predictions;
  - `invalid_output_rate` — any output that fails the task's output schema;
  - `max_items` — an item budget: the candidate is `capped`, not stopped,
    and never a dead end.
  Before any rule, after the first timing chunk, the declared lever is
  checked (below, "lever not applied").
- **Repeated looks.** A test checked at k looks is run at alpha / k — a
  Bonferroni split over a FIXED look schedule, so by the union bound a
  candidate that is not worse is stopped at any look with probability at
  most alpha, whatever the correlation between looks and however discrete
  the statistic. The quality looks are geometric (when the judged items
  first reach 12, 24, 48, …; every chunk in a screening round); the timing
  looks come after each timing chunk (15 and 30 pairs). Alpha spending
  (O'Brien–Fleming, Pocock) would give more power at the last look, but its
  boundaries assume a normal statistic with a known information fraction
  per look; here the early looks hold a dozen binary items, and the last
  look of an arm is a census, where the train rule decides and no test is
  needed. The deterministic rules take no alpha: they cannot stop a
  candidate that could still meet its bar.
- **The estimator** ([`estimate.py`](../src/kiln_harness_tuner/estimate.py)). The
  hard-first order would bias a plain mean: it over-weights the parent's
  failures, where a candidate can only fix. So each item of an eval belongs
  to a stratum by the parent's stored result (fail, pass, unscored, named),
  whose size is known exactly; each stratum is consumed in its own seeded
  random order, so its judged items are a simple random sample of it at
  any stopping point. The net change is Σ W_s · mean_s(d), W_s = N_s /
  N_known, with the variance Σ W_s² · v_s / n_s · (1 − n_s / N_s) and v_s
  an Agresti–Coull-smoothed Bernoulli variance; an unsampled stratum counts
  as mean 0 with variance 1/4. Pooled over evals each eval weighs its
  N_known. When every item is judged the estimate is the exact full-split
  result. A missing candidate row counts as a fail.
- **The spending cap**
  ([`budget.py`](../src/kiln_harness_tuner/budget.py)). Every candidate carries a
  dollar budget: the planner's `max_usd` (with a `budget_reason`) or code's
  default, min(1.5 × the expected full measurement, $20, 10% of the
  remaining run budget). The expected cost is priced from the parent's
  stored rows before the first chunk and at the candidate's own measured
  median cost per judged item after each one. A planner's value is clamped
  to min($60, 25% of the remaining run budget); the default is inside that
  by construction. Before each chunk the engine projects its cost (items ×
  price per item, pairs × price per pair) and caps a candidate whose spend
  plus the projection passes its budget; the last chunk, once paid,
  completes the measurement. A candidate being measured holds its budget
  less its spend (`BudgetHolds` on `Ctx`), updated after each chunk and
  released when it stops; the remaining run budget every new candidate is
  sized against is net of those holds. Before each chunk the run as a
  whole is checked too: booked spend + the other holds + the chunk's
  projection must stay inside `--budget-usd`, or the candidate is capped
  ("capped by the run budget"). A candidate's spend is its own fresh judged
  rows and timing drives, plus an equal share of the baseline's timing
  drives among the live candidates, of its parent's among that parent's
  candidates, and of any drive cost no arm's rows account for; the shares
  sum to the pass. The planner input carries the measured prices
  (`measurement_prices`).
- **Outcomes.** `completed` (the whole queue judged), `stopped` (a rule:
  its kind and line), `capped` (the spending cap, an item budget or a
  round's size — inconclusive, never a dead end), `failed` (the
  first chunk stored no row — infra). A stopped arm ends `NOT LANDED
  (stopped at n=… by <rule>: …)` — `(<k>/<n> fixed, <b>/<g> guards broke)`
  for the discriminating block, `(<k>/<n> targets fixed)` for named items —
  or `DEAD END (not viable: lever not applied …)`; an arm at its spending
  cap ends `CAPPED (capped at $X after n items: inconclusive — net +a/−b
  so far)`, and a screening candidate `capped` (`SCREEN CAPPED`, a lesson);
  a completed one goes to the analysis, with `measurement: <line>` on its
  record.
- **Progress.** One line per candidate per chunk (`measure_chunk`; an arm's
  also as its `item_detail`): `w7-1: chunk 3/9 · 24 judged · +2/−1 vs
  baseline · 0.88× latency · continue`. The val gate reports the same way,
  one line per candidate per eval (`gate_progress`: `gate rc_1: eval 2/8 ·
  64 judged · +3/−1 vs baseline · continue`); it is a census and never
  stops early.

`tests/test_measure.py` simulates these rules with fixed seeds and checks
their error rates.

**Quality under speed and cost: losses, not net.** Under an efficiency
objective the quality question is whether the candidate KEEPS what the
parent passes. A net change is the wrong measure there. On a baseline
failure a candidate can only tie or win, and a baseline failure often
passes on a re-run of the same config, so such a "fix" is mostly noise. A
net that sets those fixes against the losses on the passes hides a real
drop, most of all when the screen judges only a few passes. So, under speed
and cost only:

- **The queue is guard-first**
  ([`measure.py`](../src/kiln_harness_tuner/measure.py)). The discriminating block
  is up to `DISC_GUARDS_EFFICIENCY` (24) items the parent passes, then up
  to `DISC_FAILS` (8) it fails, round-robin across the evals. The passes
  are taken most FRAGILE first. An item's fragility is the share of the
  other run configs with a stored TRAIN row on it (the eval's default
  config) that fail it, with one passing config added: 1 of 1 reads 0.50,
  9 of 20 reads 0.43, no row reads 0. The parent and the candidates being
  measured are not counted, and a config's replicates count once. The
  rows are read from the project on disk in one pass over the config's
  run folders (`stored_rows_on_disk`), not with one server read per run
  config; a file is read once per run (`Ctx.eval_run_index`). Ties keep
  the seeded order, so with no other config's row the order is the seeded
  one. `queue_drawn` records the counts (`fragility`). The first chunk of
  an arm keeps the quality block's size (12), so a candidate that the
  timing stops is not judged on 32 items first. A screen at 3 items per
  eval is then all guards: the baseline's failures come after the guards
  and are not judged at all in a small screen, because a fix there is
  noise-level evidence and does not answer the question.
- **The verdict counts losses** (`guard_losses`,
  [`stop_rules.py`](../src/kiln_harness_tuner/stop_rules.py)). It replaces the
  default `eval_metric` and `residual` rules, which both set fixes against
  losses. It stops a candidate when its loss rate on the judged passes is
  clearly above the noise flip rate p0: a one-sided exact binomial test,
  alpha 0.05 split over the quality looks like every test here, never
  before `QUALITY_MIN_N` (6) passes. p0 is the run's `--noise-check`
  re-drive change rate pooled over the pass/fail rows of the targeted
  evals (`noise_flip_rate`), never below `GUARD_NOISE_FLOOR` (0.02);
  without a noise check it is `GUARD_NOISE_DEFAULT` (0.10). A fragile guard also flips more often
  by noise, so the test's null is the mean over the judged guards of
  max(p0, the item's fragility). A binomial test at the mean of unequal
  probabilities is conservative (Hoeffding, 1956). At p0 = 0.10, 24
  guards stop at 7 losses; at p0 = 0.02, at 3. Fixes are reported on
  their own and never offset a loss.
- **A model or provider swap is judged on more guards**
  ([`viability.py`](../src/kiln_harness_tuner/viability.py)). A screening candidate
  that changes `model_name` or `model_provider_name` against its parent
  (`MODEL_SWAP_KEYS`) carries `min_guards` = `SWAP_MIN_GUARDS` (24): the
  engine raises its own per-eval cap (`guard_cap`) until its items hold
  24 of the parent's passes, or every pass in the queue, without passing
  `SWAP_MAX_ITEMS` (40) items. 0 losses in 24 bound the loss rate at 12%
  (95%), and the round-1 size on 4 evals (12 guards) only at 22%; 0 in 40
  bound it at 7%, and past that the arm and the val gate measure the whole
  split anyway. A thinking-level, sampling or output-mode candidate keeps
  the round's size; its items are the first of the swap's items, and it
  stays live for the timing pairs. The budget of each candidate is priced
  on its own items. A swap stopped by an item budget before its minimum
  is `capped` (inconclusive), not a survivor.
- **The report says what was measured.** The candidate's line reads `lost
  k of n baseline passes (no loss rate above X% at 95%) · fixed f of m
  baseline failures (noise level)`, with no net (the progress line: `lost
  1/20 passes, fixed 0/4`). X is the one-sided exact (Clopper–Pearson)
  upper bound on the loss rate over the judged passes. The screen record
  (`screen` tag) carries it: overview `SCREEN SURVIVOR: <label> — lost k of
  n baseline passes, no loss rate above X% at 95%`, a `quality` line with
  the fixes apart, and `loss_bound` in its result. Survivors in one speed
  band rank by the lower bound, then by net. A survivor means "no loss
  rate above X%", never "quality held". The passes are taken fragile
  first, so the bound is for those passes; when fragility predicts a
  loss, it is conservative for all of them. For the same reason a
  stopped measurement's `net` leans toward a loss: the pass stratum is
  not a simple random sample of the passes at an early stop.

The val gate does not use these rules. Its limit stays: a split of about
150 paired items cannot rule out a drop of a few points (see
[limitations.md](limitations.md)).

**The residual rule's guards against noise**
([`stop_rules.py`](../src/kiln_harness_tuner/stop_rules.py)). Under the quality
objective the `residual` rule reads a fix arm's discriminating block: up
to 8 items the parent fails and up to 4 it passes (the guards). A config
equal to the parent also breaks guards by noise: at a flip rate of 0.17 it
breaks at least one of 4 about half the time. A rule that stopped on one
broken guard would stop good fixes at random. So:

- **The guard half is a test.** It fires only when the breaks are clearly
  above the noise flip rate p0: a one-sided exact binomial test of k
  breaks in the n guards with a row. p0 is the one of `guard_losses`: the
  run's `--noise-check` re-drive change rate pooled over the pass/fail
  rows of the targeted evals, never below `GUARD_NOISE_FLOOR` (0.02), else
  `GUARD_NOISE_DEFAULT` (0.10). The null is the mean over the guards of
  max(p0, the item's fragility); the quality queue records no fragility,
  so the null is p0. A guard with no row is not counted.
- **One look, the full alpha.** The block is judged in the first chunk and
  does not change after it, so the test sees the same numbers at every
  check. It runs at alpha 0.05, with no split. At the defaults the fewest
  breaks that fire are: 2 of 2 (p = 0.01), 2 of 3 (p = 0.028), 3 of 4
  (p = 0.0037). 1 of 4 gives p = 0.34 and 2 of 4 p = 0.052: no stop. At a
  p0 of 0.02, 2 of 4 fire; at a p0 of 0.17, 3 of 4.
- **The fix half is not a test.** Fewer than half the failures fixed
  stops the arm, whatever the guards.
- **The rule carries its numbers.** The default rule has `alpha` and
  `noise_rate` (a field of `StopRule` for `residual` only). A planner's
  `residual` rule without them takes the default's (`merge_rules`). The
  stop line, the `residual gate:` memory line and `residual_misses` read
  `8/8 fixed, 3 of 4 guards broke, clearly above noise (p=0.0037)`, or
  `… within noise (p=…)` when the fix half stopped the arm.
- **A real regression is still caught.** `eval_metric` reads the net over
  the rest of the split at its looks, `futility` bounds the targeted eval,
  and the val gate decides promotion.

**Screening in code.** Candidate variants that need no build — a model,
provider, thinking level, temperature, `top_p` or output mode on a fork of
a parent — are screened by code, not by agents. A plan with `screen` set
(`ScreenRequest`: candidates, round, `target_evals`, `mode`, `stop_rules`,
`looks`) runs `run_screening_round`
([`viability.py`](../src/kiln_harness_tuner/viability.py)): code forks each
candidate's run config (policy-checked; a thinking level must be one the
provider lists; the output mode by the rules below, "The output mode"),
then puts every candidate through the engine on ONE queue
drawn from the baseline's own results, cut at `SCREEN_ROUND1_PER_EVAL` (3)
items per eval in round 1, doubling each round (`mode: "hard_cases"`: the
discriminating block only). Items outside `target_evals` are never driven
or judged, and a candidate screened on some evals only is never treated as
screened on the others. The candidate's verdict: `dead_end` when a rule
stopped it, `error` when its measurement failed, else `survivor`, with
`net` and its 95% interval from the stratified estimate and a `rank` (under
speed and cost by the objective's ratio in bands of `SPEED_BAND` (0.03),
then by the loss bound, then by net; under quality by net). Under speed
and cost a survivor's quality is its losses on the baseline's passes, with
their bound (above). Before any rule, after the first timing
chunk, code checks that the declared lever took effect
([`levers.py`](../src/kiln_harness_tuner/levers.py)), and stops a candidate only
when every available signal says the lever did nothing. A thinking level
the candidate sets above none (and different from its parent's) is applied
when a drive shows reasoning (content or reasoning tokens) OR the
output-token count moved by 1.25× or more either way against the parent on
the same items (a provider that hides reasoning still bills its tokens);
not applied when neither moved; unverified when no drive shows reasoning
and fewer than 2 paired items carry token counts. A model or provider
switch is not applied when a drive records another model or provider than
the run config names (in `output.source`, the usage or a trace message),
and unverified when no drive records one. An output mode that differs from
the parent's has its own signal (below, "The output mode"). A new
sub-agent is applied when a drive's trace shows a call of its tool, and not
applied when three or more drives have a trace and none calls it (section
20.5). The input transform is not checked here, because this check does
not know the arm's technique: the item path checks it (section 4). Not
applied
stops the candidate
as `lever not applied: …` (event `lever_not_applied`) before anything more
is paid for it; unverified is logged (`lever_unverified`) and shown on the
candidate's line, and the candidate goes on. The same check runs on an
arm's timing drives. Every result is recorded in task memory with the
`screen` tag (`SCREEN DEAD END: …` as a `dead_end`, `SCREEN
SURVIVOR: …` as a `lesson`; the content shape is in the
`kiln-harness-tuner-memory` skill). At run start `load_prior_screening`
reads them back: the planner gets them as
`prior_screening_results` (marked `prior_run`, with run id and date;
latency from another window is orientation only), and `screened_rcs` is
restored for each survivor screened on every eval the task still has whose
run config still exists. A survivor quality-neutral or better (judged
passes at least the baseline's) in two or more rounds, this run's and
earlier runs', is a `settled_survivors` entry; code drops a candidate that
re-screens one — by run config, or by the same overrides on the same
parent — unless it gives a `rescreen_reason` (`drop_settled_rescreens`,
logged as `screen_candidate_dropped` and passed to the planner as
`screening_notes`). The planner is called again with the table (`phase:
"rescreen"`, at most `MAX_SCREEN_ROUNDS_PER_WAVE` rounds a wave) and
promotes survivors to arms by `existing_rc_id`; a survivor arm goes through
the same engine, and its screening rows are reused. Under speed and cost
the run opens with one round: the baseline's model at every lower thinking
level its provider offers (`initial_screen_request`). A probe check may not
name a variant key (`SCREEN_ONLY_OVERRIDES`, refused by the schema); probes
answer mechanism questions only, and nothing times a probe. Neither a
screen candidate nor a probe check may override `input_transform`
(`BUILD_ONLY_OVERRIDES`, refused by the schema): its template is authored
text, so only a build session changes it. A DATA question
is a `check` with `source: "stored"`: code counts over the parent's stored
train rows, with no fork and no drive.

**The output mode.** `structured_output_mode` tells Kiln how to ask the
model for output that matches the task's output schema. Kiln uses it only
on a task with an output schema. One module holds what code does with it
([`output_modes.py`](../src/kiln_harness_tuner/output_modes.py)), and the
screens, the builder, the model preflight and the lever check call it.

- **The mode of a model swap** (`swap_mode`). A mode is chosen for one
  model and provider. A run config that moves to another pair and names no
  mode takes Kiln's default for the new pair, from `GET
  /api/available_models`. It keeps the parent's mode when the list gives
  no default, or the legacy `default` or `unknown`. When the mode would
  send the schema as a tool and the run config attaches a tool or a skill,
  it takes `json_instruction_and_object` (`TOOLS_FALLBACK`). A screening
  candidate gets this mode in `_make_candidate_rc` (event `output_mode`,
  status `set_on_swap`). A builder's run config gets it when
  `create_run_config` receives no `structured_output_mode`; the parent is
  the run config that `provenance.derived_from_ids` names, and with the
  parent's own model and provider the mode is the parent's. The model
  preflight makes its test call on another model in the same mode. A mode
  that a candidate or a builder names is kept: an experiment can test the
  mode on the new model. `create_run_config` then answers with a note
  (`RunConfigView.notes`) when a swap names the parent's mode and the new
  pair has another one.
- **The mode that cannot run** (`refusal`). A value that is not one of
  Kiln's nine modes. On a task with an output schema, a mode that sends
  the schema as a tool (`function_calling`, `function_calling_weak`, and
  `default` outside Ollama and Docker Model Runner) on a run config that
  attaches a tool or a skill: Kiln's adapter raises at the final call of
  every run. `create_run_config` refuses both. A screening candidate that
  names such a mode is a dead end before any drive, and so is a candidate
  that changes only the mode on a task with no output schema.
- **The signal that the mode reached the call** (`mode_evidence`,
  `mode_signal`), read by `lever_verdict` on the timing drives when the
  mode differs from the parent's. A Kiln trace holds messages, not request
  parameters, so the proof depends on the mode. For the two
  `function_calling` modes it is a call of the tool `task_response` in the
  trace. For `json_instructions` and `json_instruction_and_object` it is
  Kiln's format block in the system message. `json_schema`, `json_mode`
  and `json_custom_instructions` leave no mark in the trace: the nearest
  proof is the mode that Kiln's adapter copies to
  `output.source.properties.structured_output_mode` of the saved run, with
  no mark of another mode. That record shows that Kiln read the mode. It
  does not show that the provider obeyed it. Only a contradiction is not
  applied: a drive that records another mode, or a `task_response` call in
  a mode that offers no such tool. A missing mark is unverified, and so is
  every mode on a task with no output schema. Each check writes one
  `output_mode` event: `status` (`applied`, `not_applied`, `unverified`),
  `proof` (`trace`, `record`, `none`) and a line.
- **The setup probe of valid JSON** (`recon_items`, `r0-6`) runs on every
  task with an output schema, whatever the baseline's mode is: Kiln checks
  each output against the schema in every mode. It does not run on a task
  with no output schema.

Kiln's model list gives one default mode for a pair, and no list of the
modes that the pair supports. So code does not refuse a mode because a
pair does not support it. One failed call shows that.

**Probe cleanup.** At wave end, `archive_probe_run_configs` checks ownership against this run's recorded probe IDs and session provenance before archiving a config under `runs/.quarantine/…/archived_run_configs/`. Measured configs, the baseline chain, task defaults and run configs pinned by a task tool stay in the project. The tuner keeps a quarantine copy. The desktop checks its digest, the config's provenance and current references before removing the project folder. On an auto-sync project, the removal commits and pushes through the project write transaction. If another checkout changes the branch before the push, Kiln rolls back the removal so cleanup can recheck the updated references. Local desktop projects serialize cleanup with config edits, defaults, tool pins and eval saves. The same checks protect cleanup of a noise-check judge copy. Repeated attempts reuse the same verified copy when the contents match.

**An arm forked from another parent** (`FixWork.parent_rc_id`
set to an rc that is not the baseline — for example a prompt fix on a fast
screening survivor). The objective's question is asked against the run's
BASELINE: the timing rules compare the arm with the baseline, driven in the
same window. The queue and the quality rules use the arm's parent (its
stored train rows). Against its parent the arm only must not be **clearly
slower** (`latency.clearly_slower`): at least six pairs, the sign test
two-sided p < 0.05, and a median ratio above 1.5; the parent is driven
beside the arm on the same timing items. The rule stops only a clearly
slower arm, and it never fires on fewer than six pairs. The val gate
compares every candidate with the baseline. Fix and merge arms are
measured alike. Probes and measurements do not count as arms.

**No per-request limit.** The loop sets no per-request limit on latency or
cost. An absolute limit compares a mean per request that the item mix
controls: a few large items move it, and on a multi-turn task a "request" is
the whole conversation. A ratio limit is sound, because it is paired per
item, but it needs the paired timing path on every arm, which is about two
to three times the drives. When latency is the goal, use
`--objective speed`. When cost is the goal, use `--objective cost`, and use
the model policy (`--model-policy`, section 17) to keep costly models out.

**Timing under each objective.** `latency_ratio` is the default rule of
`--objective speed` and `cost_ratio` is the default rule of
`--objective cost`. Under those two objectives every arm is timed, and the
val gate times every candidate. A screening round is always timed. Under
`--objective quality` an arm is not timed: no reference or parent
re-drives. The one exception is a model-level swap (the model, the
provider or a sampling parameter changes against the parent): its lever is
checked on the timing drives. The val gate under quality times nothing.

The latency and the cost stay visible with no drives. Each train and val
row carries `latency` and `cost`: the per-request latency and cost of the
task call on the two sides, read off the same stored eval runs
(`analysis.compare_rows`, `method: eval_runs`). These are information,
never a verdict: the two sides may have been driven at different times.
The record of an arm that was not timed gets one `latency <eval>:` and one
`cost <eval>:` line per eval, from its train rows. The promotion agent and
the report writer read the val rows. When the val gate runs its own timed
pass (speed and cost), that pass is on the tables too.

**Short samples.** Every failed drive is retried once. A drive that still
fails is recorded with its reason, and one of them is re-run as a one-item
eval job, whose errors carry the provider's text (the server answers a
failed `POST …/run` with a generic 500). A drive that was already an eval
job has that text, so no re-run follows. A pass that paired fewer than
`paired_floor(planned)` = max(6, ⌈2/3 · planned⌉) items — 20 of 30 — is
`incomplete`: its numbers are kept, it is never a verdict, and it cannot
make an arm successful or a candidate promotable ("speed incomplete: 8 of 30
pairs (22 errored)"). Two thirds keeps a real speed-up detectable (15 of 20
one way is p = 0.041) while refusing a remainder that failures have already
biased: long, slow items fail first.

**Where it runs.** On train, in the measurement engine, against the arm's parent
(`AnalysisBundle.latency`). At the gate, on val, the baseline and
every candidate together (`CandidateValTable.latency`). Every comparison row,
under either objective, also carries a passive `latency` read off its own
eval runs (`method: eval_runs`) — information only, because the two sides may
have been driven hours apart.

**Quality must be equal or better** — one rule, `speed_quality_reasons` in
`analysis.py`, used on train and at the gate. Over every compared (eval,
score) row:

1. no row regressed significantly (it fell and the paired test or its CI
   says so, whatever the eval's priority);
2. the pooled net is at least zero. Each row becomes net items
   (`row_net_items`): pass/fail rows by paired flips, `fail_to_pass −
   pass_to_fail` (reversed for `lower_is_better`); other rows by the change
   of both sides' scores normalized to [0, 1] (`normalize`,
   `_SCORE_DOMAINS`) times the row's items. Each row's net is weighted by
   its eval's priority (`priority_weight`, from the eval's spec: p0 = 4,
   p1 = 3, p2 = 2, p3 = 1; an eval with no priority weighs 1), so a loss on
   a p0 eval needs four times the gain on a p3 eval to be balanced;
3. no row loses more than `row_loss_tolerance(n)` = max(1, round-half-up(
   `SPEED_ROW_LOSS_FRACTION` × n)) net items — 2 items at n = 16 and at
   n = 24. A zero tolerance is impossible: an equal candidate flips one or
   two items per eval by noise, and across many evals one would trip it
   almost every time. The pooled net has no tolerance, since noise cancels
   across rows and a real loss does not;
4. a row that cannot be pooled (no flips, no known score domain) blocks the
   candidate, and so does an empty set of rows.

The significance test alone is not enough. For example, on 20 val items a
real drop of 10 to 15 points on one eval is 2 or 3 net items, and a paired
test needs at least 6 changed items, all one way, to be significant.

**The rules, all code.** On train, `success_by_speed_rule`: clearly faster,
quality equal or better, coverage at the floor. At the gate,
`apply_speed_eligibility` marks every other candidate `ineligible` — the flag
the gate already refuses to promote, whoever decides — and
`decide_speed_gate` picks the fastest eligible candidate; candidates within
`SPEED_TIE_RATIO` of it are tied, and the higher pooled net (priority
weighted, `pooled_net`), then the lower p90 ratio, breaks the tie. Candidates with val holes stay pooled, as under the quality
objective. The planner and the analyst receive the exact rule as `speed_rule`
(`speed_rule_text`, composed from the same constants), the planner favours
speed levers, and the report appends a code-computed speed table.

## 17. The model policy

`--model-policy <path>` names a JSON file of allow, deny and exception rules
over (Kiln provider id, Kiln model id), as `fnmatch` globs;
[`examples/model-policy.json`](../examples/model-policy.json) is one.
[`model_policy.py`](../src/kiln_harness_tuner/model_policy.py) decides a pair in this
order: an **exception** (one exact pair, no wildcards) allows it; a **deny**
match refuses it; an **allow** match allows it; anything else is refused. No
policy (`--models any`) means every model is allowed.

**`--models` and the policy.** Without `--model-policy`, `--models` says
which models the task may use (`model_policy.resolve_models`): `keep`, the
default under `--objective quality`, or `any`, the default under `speed`
and `cost`. `any` is no policy. `keep` becomes a policy at start-up:
`orchestrator.pin_baseline_model` reads the baseline's (provider, model),
once the baseline record is known and before the model preflight, and
sets `Ctx.model_policy` to one exception for that pair
(`model_policy.keep_policy`). It writes the same policy to
`runs/<run_id>/model_policy.json`, so each build receives the same policy. A baseline whose pair cannot be read pins nothing; the planner still
gets the baseline's model alone (`_allowed_models`). The guided start's
picker writes a policy of exceptions to the state folder's `policies/`
(`onboarding.models`) and passes it as `--model-policy`.

So a model or provider swap is a lever exactly when the policy allows a
model other than the baseline's. The planner skill says so, and the
thinking level, the temperature and `top_p` stay levers under every
choice.

It is enforced at every place a run config comes into being or is used:

- **the trusted build checks**, which validate the saved candidate against its parent, model policy, tool locks, RAG dependencies and input transform before measurement;
- **the analyzer's `rc_guard`**, awaited before every eval job and every
  trial, so a run config that exists by any other route is never measured
  (`ModelPolicyRefused`, the item fails);
- **the gate**, which drops a refused candidate before the val pass;
- **code probes**, which never fork or drive a refused model;
- **the trusted RAG workflow**: the extractor, embedding and
  reranker models of a new RAG config must pass, because the documents
  and every search query are sent to them. A pair that a RAG config of the
  project used in the same role before the run is allowed, unless a deny
  rule matches it (section 19).

The model preflight (section 3.1, step 9) checks the allowed models at
start-up. A model it flags is left out of `allowed_models`, is not
screened, and is refused by the `rc_guard` like a model outside the policy
for the rest of the run; the planner receives the reason in
`flagged_models`.

The baseline chain is exempt from the measurement checks: it is the
operator's starting point, and every promotion after it is checked. A
baseline outside the policy is named once at start-up
(`baseline_outside_policy`). Judges are not subject to the policy: an eval
config names its model under different keys, and evals are frozen. A
restriction on providers or on data retention is the exception: the start
refuses a baseline or a judge on a refused provider (section 17.2). The
planner receives the policy and `allowed_models` — the server's
`GET /api/available_models`, filtered by it.

### 17.1 The model catalogue

The tuner reads all pages of Kiln's model and provider information during startup. Kiln performs its own provider joins, pricing and metadata refresh. Guided setup shares the result with the ensuing run. The planner can look up model information through its role. An unavailable metadata source cannot satisfy a restriction that requires it.

### 17.2 The restrictions stated at the start

Some limits are known only because the owner states them. Each one is a
flag, and the guided start asks for them in one question, after the Models
question ([`onboarding/restrictions.py`](../src/kiln_harness_tuner/onboarding/restrictions.py)).
[`restrictions.py`](../src/kiln_harness_tuner/restrictions.py) turns each
answer into a check in code. A restriction that only text asks for is not a
restriction.

| Restriction | Flag | Where code enforces it | What code cannot check |
|---|---|---|---|
| Providers | `--providers` | The model policy. The start refuses a baseline, a judge or a simulated user on another provider (`route_problem`). | The account of the agent CLI, through which the tuner's own agents read the train items. A tool that sends data on: a Kiln task tool on its own run config, or a remote MCP tool. |
| Model origin, by weights | `--model-weights` | The model policy, from the catalogue's `open_weights`, which comes from models.dev: without models.dev the start stops. | A model that the catalogue has no fact for. It is refused. |
| Model origin, by family | `--exclude-model-families` | The model policy, from the catalogue's `family`. | The country or the company of a model: the catalogue has neither. A model with no family is refused. |
| Data retention | `--zero-data-retention` | The model policy refuses the routes in `NO_ZERO_RETENTION` (OpenRouter: the tuner does not yet set or check `openrouter_routing.zero_data_retention` on a run config). The start refuses a baseline, a judge or a simulated user on such a route. | The retention terms of every other provider. The account of the agent CLI. |
| Tools that must stay attached | `--lock-tool` | Trusted code checks saved candidates before driving or promotion. | Instructions in a prompt can still change. |

**The model restrictions are part of the model policy.** `cli.restricted_policy`
turns them into `model_policy.Restriction` records, with the run's catalogue
snapshot, and writes them into `runs/<run_id>/model_policy.json` under
`restrictions`. A restriction is a statement in words and its own `allow`
and `deny` rules. The policy checks the restrictions before its own rules:
a pair must pass every one, and an exception does not pass one. So every
check of this section enforces them, with no other code path. A policy file
gets them added. `--models any` becomes a policy that allows every pair, so
that the restrictions decide. Under `--models keep`,
`pin_baseline_model` adds them to the policy of the baseline's pair. Until
the pin, the copy in the run directory holds the restrictions alone. When a
restriction refuses the baseline's own model there, the start stops: no
candidate could be built. An origin restriction with no catalogue
(missing Kiln model information) is a start-up error, and so is a
family that the catalogue does not have.

**The judges.** The restrictions on providers and on data retention also
cover a judge, because a judge reads the task's data
(`ModelPolicy.route_refusal`). Startup checks the existing judges.
The origin restrictions do not cover a judge: they are about the models
that the task may move to.

**The tool lock** is `runs/<run_id>/restrictions.json`, which trusted code reads (`restrictions.load_tool_lock`). `lock_baseline_tools` writes
it at start-up with the tools the baseline attaches, and stops the start
when a locked tool is not among them. A candidate breaks the lock when its
run config does not list a locked tool id (it drops or replaces the tool),
or when it attaches a code tool whose `tool_allowlist` names a locked tool
(it wraps the tool). A code tool that the baseline attached at the start is
not a new wrapper. A skill is attached as a tool, so the lock covers a
skill too. A lock file that cannot be read refuses every candidate.

**The planner reads them.** Its input has `restrictions` (each one in
words), `restriction_limits` (what code cannot check) and `locked_tools`,
and `model_policy.restrictions` repeats the statements on models. The
`restrictions` event of the wave log records the same.

## 18. The knowledge system and smell detection

The loop's planner chooses what to try. The knowledge system is the general
knowledge that it chooses from, and smell detection finds the issues in the
design of the baseline that the knowledge says how to fix. Neither one
changes how a result is measured or promoted.

### 18.1 The canonical knowledge

Kiln's `references/levers` tree describes capabilities. The `references/improving_agents` tree contains techniques, playbooks and smells. The tuner reads its named procedures with `kiln_skill`. Trusted code reads the same packaged knowledge for tie and smell decisions.

### 18.4 Smell detectors in code

[`smells/`](../src/kiln_harness_tuner/smells/). A detector is a small pure
function over `DetectorInputs` (the run config's properties, its prompt,
skill and code-tool texts, the definition of each attached tool, the
baseline's model with its release date and its context window from the
model catalogue, the date the run started, and the trace stats of the
baseline's stored train runs) that returns `Detection`s. One detector
belongs to one smell, and the smell document names it. A new detector is
one file in `smells/detectors/` and one entry in `DETECTORS`.

A detector reads one of two things. A harness detector reads the run
config, its texts, its tool definitions and the catalogue snapshot
(`ctx.model_catalog`, section 17.1); its detections have the scope
`harness`. A trace detector sets `reads_traces` and reads
`DetectorInputs.trace_stats`: one `trace_files.trace_stats` dict
for each stored train run of the baseline on each active eval, with its
eval id and its item id. Its detections have the scope `train`. The facts
of `large_tool_result`, `repeated_call` and `run_near_limit` name the train
item and the eval of the largest case; the facts of `unused_tool` and
`unused_skill` name the tools or skills and the count of train items. Both kinds
spend nothing.

**Where the train runs come from.** They are the baseline's train
measurement: the setup step measures the first baseline on train before
wave 1 (section 2), and a promoted baseline was measured on train as a
candidate. `run_detectors` reads those stored rows through
`Analyzer.stored_results(…, "train")`, the read that refuses a held-out
row. It makes no drive and no judge call, and it reads no val row. A
promoted baseline can have part of its train rows, because the stop rules
can end a candidate's measurement early: the detectors read what is
stored. A baseline with no stored train run with a trace gives an empty
list, and each trace detector is then silent and blind. An eval whose
train rows cannot be read gives none.

| Detector | Smell | Fires when |
|---|---|---|
| `long_prompt` | `very-long-prompt` | the prompt is over `LONG_PROMPT_CHARS` (200,000 characters) |
| `long_tool_description` | `very-long-tool-description` | a tool's description is over `LONG_TOOL_DESCRIPTION_CHARS` (4,096) |
| `long_skill_description` | `very-long-skill-description` | a skill's description is over `LONG_SKILL_DESCRIPTION_CHARS` (1,024) |
| `many_tools` | `too-many-tools` | the run config attaches more than `MANY_TOOLS` (40) tools, skills not counted |
| `tool_definitions_size` | `tool-definitions-crowd-the-context` | the attached tool definitions (name, description and parameter schema, as compact JSON; skills not counted) are over `TOOL_DEFINITIONS_CHARS` (80,000 characters, about 20,000 tokens); the fact gives the share of description text, the largest tools and the critical level (160,000); blind only when a tool is unread and the read tools are under the reference |
| `many_skills` | `too-many-skills` | the run config attaches more than `MANY_SKILLS` (20) skills; the fact also gives the total length of their descriptions when the skills can be read |
| `old_model` | `old-model` | the baseline's model was released more than `OLD_MODEL_MONTHS` (8) calendar months before the run started; silent when the catalogue has no release date for it, for example a fine-tune |
| `small_skill` | `skill-too-small-to-earn-its-place` | the body of an attached skill is under `SMALL_SKILL_BODY_CHARS` (400 characters), and the skill has no reference file and no text asset |
| `large_tool_result` | `tool-results-flood-the-context` | one tool result in a stored train run is over `LARGE_TOOL_RESULT_CHARS` (50,000 characters); one detection for each tool |
| `repeated_call` | `repeated-identical-calls` | one stored train run makes the same call (the same tool, the same arguments) `REPEATED_CALL_COUNT` (5) times or more, in a row or not; one detection for each tool |
| `run_near_limit` | `runs-close-to-a-limit` | one turn of a stored train run has `NEAR_LIMIT_PERCENT` (80%) or more of Kiln's limit on tool steps (`KILN_TOOL_STEPS_PER_TURN`, 100; a step is one model call that asks for tools, so parallel calls count once); or one model call reads 80% or more of the model's context window, when the catalogue has the window and the trace has the usage of each call |
| `unused_tool` | `unnecessary-tools` | an attached tool whose definition could be read is called in no stored train run, and those runs cover `UNUSED_MIN_RUNS` (30) train items or more; one detection that names the tools |
| `unused_skill` | `skill-never-opened` | an attached skill is opened in no stored train run, with the same count of train items; one detection that names the skills |

**Server tools and editable tools.** Kiln's definition route connects to an
MCP server once for each tool, and resolves an OpenEnv tool
(`kiln_tool::openenv::…`) only while an episode runs. So `run_detectors`
reads an MCP tool (`mcp::remote::…`, `mcp::local::…`) from Kiln's listing
of its server's tools (`GET …/tool_servers/{id}/tools`), and an OpenEnv
tool from `GET …/openenv_servers/{id}/tools`, which needs no episode. It
reads one listing for each server, and matches each tool on its id. When
the listing fails (for example a 502 while the server is down), or does
not hold the tool, the tool stays in `unread_tools`. Each definition has a
`source` and `editable` (`smells.config.tool_source`): only a code, RAG or
Kiln task tool is editable. For a tool that is not editable (an MCP tool,
an OpenEnv tool, a built-in Kiln tool, a memory tool), the fact of
`long_tool_description` names the source and says to detach the tool or to
wrap it in a code tool with a shorter description, and the fact of
`unused_tool` counts those tools by source and says that the fix is to
detach them.

The last five are the trace detectors. `run_near_limit` reports the runs
that came close to a limit, not the runs that a limit stopped: Kiln ends
such a run with an error and stores no trace for it, so no trace count
shows it.

The thresholds are in `smells/thresholds.py`, each with its source. No
measured optimum is known for any of them, so each is a default that can
change. A detection states a fact with its numbers, the reference it was
compared with and the source of that reference. It states no verdict.

`run_detectors` reads the run config once, and the stored train rows once
when a registered detector reads traces. It runs each detector in its own
`try`. A detector that raises, or returns something that is not a
detection, is skipped. A detection whose smell is not a smell document is
dropped. It never raises, apart from `ProviderQuotaError`.

A detector that returns nothing does not always show that its smell is
absent. `Detector.blind` is true when the inputs lack what the detector
reads: a prompt or a skill that could not be read, a tool definition that
could not be read (`DetectorInputs.unread_tools`), a model with no release
date. A trace detector is blind when the baseline has no stored train run
(`smells.traces.no_traces`). `unused_tool` and `unused_skill` are also
blind under `UNUSED_MIN_RUNS` train items, and `run_near_limit` when it
cannot read the context window (no window in the catalogue, or no usage of
each call in the traces). `ctx.sure_detectors` holds, for the present baseline, the detectors
that ran with no error and were not blind. Section 18.6 reads it.

### 18.5 The baseline reviewer

`ensure_baseline_reviewed` (section 3.2, step 4) runs the detectors, then
dispatches the `baseline_review` role ([agents.md](agents.md) has its
input and output). The session reads the smell
documents, the baseline's harness and a fixed sample of its stored train
traces: up to `REVIEW_ITEMS_PER_EVAL` (4) items per active eval and
`REVIEW_MAX_ITEMS` (20) in all, in the order of the train set. It names the
smells it finds and says whether each detection holds. It reads train only,
writes nothing, and does not diagnose a failed eval item. Its review role and its saved-files scope restrict which results it can read.

Code checks each finding's smell id against the smell documents, merges
two findings of one smell, keeps at most `REVIEW_MAX_FINDINGS` (15), and
writes one `smell` issue for each (section 8). The review is recorded with
one of four statuses: `done`; `skipped` (a wrap-up wave, or memory already
holds this run config's smell issues); `failed` (the session gave no
result, or the step raised); `off` (`--no-design-review`).
The run goes on in every case. The planner reads the detections in its
input and the smell issues in memory, and the report's `## Design review` section
shows both (section 11).

The displays call the step the **design review**. Its one log line counts
the smells flagged by the findings and by the code detections, each smell
one time, and names them with spaces for the hyphens: "Design review
complete: 2 possible issues flagged (very long prompt, fixed call chain).",
or "Design review complete: nothing flagged.". A review that is not done
gives "Design review skipped: <reason>." or "Design review failed:
<reason>.". The `baseline_review` event carries the line and the
`flagged` smell ids.

A resumed run reviews a baseline again when its first review wrote no
issue (it found no smell, or every write failed), because the check for an
earlier review reads the smell issues in memory.

### 18.6 Closing the smell issues of earlier baselines

A smell issue names the run config it was found in. After a promotion that
run config is no longer the baseline, and no eval measures a smell, so no
promotion result can close the issue. `close_earlier_smell_issues`
(`smells/run.py`) does it, in the same step, after the detectors and the
review of the new baseline.

**Which issues.** The smell issues that are not closed, and whose
`audited_rc_<rc>` tag names a baseline that the present one replaced: a
run config of the baseline record's lineage, other than the present one.
An issue of any other run config is not read. With no earlier baseline in
the lineage, memory is not read.

**What "no longer shows" means.** `earlier_issue_verdict` decides each
issue. Each doubt keeps the issue open.

| The smell | The baseline no longer shows it when | Who decides |
|---|---|---|
| only code detects it (`detected_by: code`) | each detector of the smell is in `ctx.sure_detectors`, and none fires on the new baseline | code alone, with or without a review |
| an agent detects it (`detected_by` has `agent`) | the review of the new baseline is `done`, and its `SmellIssueCheck` for this issue has `shows: false`; when the smell also has a detector, that detector is sure and does not fire | the reviewer, on its second reading |

For both kinds, a finding of the same smell in the review of the new
baseline keeps the earlier issue open. Two readings of one issue that
disagree count as "could not tell".

The reviewer gets the issues that need a reader in
`BaselineReviewInput.earlier_issues`, at most `REVIEW_MAX_EARLIER_ISSUES`
(15): the id, the smell, the earlier run config and the text of the issue.
The issues of the newest earlier baseline come first. An issue whose
detector fires on the new baseline is not in the list: the detection shows
that the smell is still there. An issue whose detector could not tell is
not in the list: no reading can close it. A reading of an issue that was
not in the list is dropped, so an issue past the limit stays open until a
later review reads it. An issue stays open when the review is
off, skipped or failed, when the reading is `true`, `null` or missing, when
a detector could not tell, and when the smell documents cannot be read.

**Who writes.** Code writes every closure (`memory.close_smell`,
section 8). The reviewer has no write. The line on the issue holds code's
own basis, for example "the detector `many_tools` did not fire" or "the
design review read the issue again and did not see the smell". The
reviewer's note stays in the report.

**What a run shows.** The event `smell_issues_checked` names each closed
issue and each kept issue with its reason. `BaselineReview.closed_issues`
holds the closures, in every status. The display line of the review ends
with "N earlier smell issue(s) closed." The report's `## Design review`
section lists them (section 11).

A smell that the new baseline still shows keeps its earlier issue open,
and the review writes a new issue for the new baseline. The planner reads
the `audited_rc_` tag to know which one is about the present baseline.

### 18.7 The questions to the owner

Some findings need a decision that only the owner of the agent can make:
which of two conflicting requirements wins (the smell
`conflicting-requirements`), or whether a behaviour that the texts leave
open is wanted. The tuner does not choose for the owner, and an eval does
not choose either: an answer is the owner's policy.

**Who writes a question.** The baseline reviewer, in
`BaselineReviewResult.owner_questions`: the question, why it is asked (the
two passages and where), the smell it comes from, two to four options each
with what the tuner does under it, and `default`, the index of the
conservative option (the one that changes least, usually "leave both texts
as they are"). No option is labelled "Other": the display adds it. The
reviewer gets the questions that memory holds for the task
(`known_owner_questions`) and does not ask one again.

**The record.** Code writes each new question as a task-scope `constraint`
record with the tag `owner_question` (`MemoryWriter.record_owner_question`).
Its overview is `OPEN: <question>` until the owner answers, then
`<question> → <answer>`. Its content starts with the five lines of every
open unknown (`question`, `default`, `gates`, `source`, `re-ask when`),
then `answer`, `answer kind` and `answered` when answered, and a `record`
line with the question as JSON, which code reads back. An answer is
written on the same record (`record_owner_answer`). The owner can also
answer in Kiln: remove `OPEN: ` and add an `answer:` line. The planner receives an owner answer as binding guidance. Trusted code writes it.

**The step** (`settle_owner_questions`, after the review, once for each
baseline). It reads every owner question of the task, adds the review's new
ones (at most `OWNER_QUESTIONS_MAX`, 5, from one review; a question that
memory already holds is not doubled), and asks the open ones when all of
these hold: the owner chose `--ask-owner`, it is wave 1, it is not a wrap-up wave, and the run has a
display that can ask (`Ctx.ask_owner`). At most `OWNER_QUESTIONS_MAX`
questions are asked, and the run waits at most `OWNER_ANSWER_WAIT_SECS`
(10 minutes), on the run's clock. A question of a later review is recorded
and not asked: the owner can be away by then. The `owner_questions` event
carries the decisions (`OwnerQuestionsStatus`) and one line:
"Questions for the owner: 1 answered; 1 with no answer (the owner left the
questions for later); the run takes the default of each."

**Who can ask.** The terminal app with `--ask-owner` and without
`--no-interaction`. `tui.owner.AppOwnerAsker` puts one `owner_ask` request
on the app's queue, and the app opens the owner questions dialog over the
run screen (`tui/screens/owner.py`): one question at a time, its options
with the default marked and the cursor on it, and "Other", which opens a
text input. Enter chooses. Esc leaves this question and the next ones for
later. The wait ends by itself when the time is over, when the run is
stopped, and when the app closes (`AppOwnerAsker.close`); the dialog then
goes away. A plain run (`--no-progress` alone included, no terminal, CI)
asks nothing: each question is recorded as open.

**What the planner gets.** `BatchPlanInput.owner_answers`: each answer,
with the effect of the chosen option, or the owner's own words.
`BatchPlanInput.open_owner_questions`: each question with no answer, and
its default. The planner's skill treats an answer as owner guidance, with
the weight of `guidance`. By default the planner infers general rules from
consistent train labels. With `--ask-owner`, it applies each unanswered
question’s conservative fallback. Explicit guidance and owner
answers, including an explicit choice of the default, always bind. Mixed
or insufficient evidence keeps the default. A tested interpretation never
answers the question in memory, and an open question still blocks a related
promotion on a tie.

**A rerun on the same task** reads the same records. An answered question
is never asked again, and every planner of the rerun gets its answer. An
open one is asked again by the next run that can ask.

The report's `## Questions for the owner (code-computed)` section (section
11) lists each
question with its answer or the conservative fallback and the run’s policy, and says how to
answer a question that is still open.

## 19. The RAG lever

A RAG config exposes document search as `kiln_tool::rag::<id>`. The builder can inspect components, choose eligible existing models, create a config, index it and attach its tool to a candidate. Trusted code checks component provenance, model policy, index progress and run ownership. Archiving is limited to resources the run created. The checked workflows live in [native_levers.py](../src/kiln_harness_tuner/native_levers.py).

## 20. Sub-agents

### 20.1 The operation

A sub-agent is a single-turn Kiln task with a run config and a Kiln task tool server. A builder submits a typed request for the three records. Trusted code checks the request, records allocated IDs and returns the pinnable tool ID. A fork of the subject attaches `kiln_task::<server-id>`. [Builder actions](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/recipes/build_actions.md).

### 20.2 The model policy

Model policy applies to the child model and its attached tools. The loop checks saved candidates before driving them. A restrictive model policy can permit a distinct pair exclusively for an existing sub-agent.

### 20.3 The integrity checks

`prompt_text.rc_texts` reads each attached sub-agent as a bundle of files,
like a code tool: `description` (the tool name, the tool description and
the parameters, which the subject model reads), `prompt` (what the
sub-agent's model is told), `output schema`, and the files of the skills
and code tools that its run config attaches. So the exact-match pre-check,
the generality review (`sub_agent_changes`), the judge-copy check and the
baseline audit cover a sub-agent's text with no code of their own. A
sub-agent is diffed against the one sub-agent it replaces; else its text
is new in full. A prompt that Kiln builds from the sub-agent task's stored
runs (few-shot, repairs) is never rendered: the sub-agents' text is then
"not read", and the record says so.

### 20.4 Cost and latency

The tuner reads `usage.cost` and `usage.subject_elapsed_ms` for a request.
Elapsed subject time includes tools, including sub-agents. A legacy run
with only `total_llm_latency_ms` can supply a timing when the trace shows
no tool calls or its configuration has no tools. Provider timing alone
omits time spent executing tools. The tuner leaves those timings out.

**Cost.** Before Kiln-AI/Kiln#2077, the `usage` of a run sums its own
model calls only. The sub-agent's run is a task run of the sub-agent's
task, with its own `usage`, and Kiln saves it only when it saves the
parent's run: the run endpoint does, an eval job does not. With that Kiln
change, a run's `usage` holds the tokens and the cost of each sub-agent
call, in an eval job too, and each sub-agent tool message of the trace
(the message with `kiln_task_tool_data`) has a `usage` key. An answering tool
message qualifies for a cost comparison when its `usage.cost` is numeric and
`usage.cost_complete` is true. Zero is valid. This check includes failed calls
and calls through Python tools.

**Speed and cost eligibility.** The paired train and validation drives can compare a
candidate that adds retrieval or a sub-agent on speed when the runs have
elapsed subject timing. With only provider latency, the tuner needs evidence
that no tool ran. Speed comparisons require enough paired timings on the same items.

The cost comparison uses the run’s recorded cost. When a sub-agent call lacks
complete pricing, the tuner books the known subtotal and withholds the verdict.
The tuner follows Python-tool allowlists and pinned sub-agent configurations on both
sides to identify reachable retrieval tools. If the candidate adds or replaces one,
search embedding and reranking spend is missing from the request cost. It withholds
the cost comparison when either graph cannot be verified or the candidate adds
retrieval. A zero recorded cost is a measured value.

**Promotion on a tie** (section 9) needs paired validation evidence of both cost and speed.
A candidate that adds or replaces a sub-agent can qualify when both comparisons
cover the work and meet the no-loss rule. A candidate that adds or replaces retrieval
cannot qualify because the cost comparison omits part of its work.

**The owner's tool lock** (section 17). A run config that drops a locked
tool is refused, so a locked tool cannot move out of the subject. A new
sub-agent cannot call one either: `create_sub_agent` refuses a run config
that attaches a locked tool or a code tool whose allowlist names one, and
`create_run_config` and the loop's lock check
(`orchestrator.tool_lock_refusal`) refuse a run config that attaches a new
`kiln_task::` tool whose sub-agent does, three levels down
(`sub_agents.sub_agent_lock_refusal`). A sub-agent that the baseline
attached at the start is not new.

**For information.** `read_sub_agent_usage` gives the usage of the
sub-agent calls of one run: the tokens and the cost from the tool message
when Kiln wrote them there, else from the sub-agent's saved run, and the
latency from the saved run. The measured line of an experiment gives the number of train drives that used
a sub-agent and the usage those calls recorded. The comparison uses the parent
request’s measurements. It never adds the child’s cost a second time.

**Timing drives for a sub-agent arm.** An arm that adds, drops or replaces
a sub-agent gets timing drives under every objective
(`items._changes_sub_agents`): the lever check reads their traces before a
judge is paid for (section 20.5), and they give the information above.

**Spend.** The ledger books what Kiln reports for each run. On a Kiln
that does not write the sub-agent's usage in the run, the spend of a run
with sub-agents is above what the ledger shows, and a spending cap does
not count the difference.

**Failed calls and delegation through code tools.** A failed sub-agent call
can leave an error message. A code tool that delegates can leave only its own
tool message. The tuner resolves attached task tools and code-tool allowlists
with `sub_agents.read_sub_agent_reach` and matches those names to calls in the trace.

A positive `usage.subject_elapsed_ms` measures the entire subject run,
including time spent in failed or delegated calls, even when the tuner cannot
read a tool definition. For legacy records with only model-call timing, the
tuner accepts that timing when the trace shows no tool call. If the trace is
missing, the run config must establish that it has no tools. A legacy drive
with an observed or possible tool call cannot establish a speed gain.

For cost, Kiln-AI/Kiln#2077 records sub-agent spend on the answering tool
message and includes it in the parent run's usage. Each such message needs
a usage record for the cost comparison. An absent record can mean either
that a failed call spent nothing or that an older Kiln omitted its spend.
When a tool definition cannot be read, the tuner withholds cost unless the
trace shows that no tool ran. If an error ends the drive, that drive provides
no paired measurement.

### 20.5 The lever check

The evidence of each drive holds the calls of each sub-agent tool in its
trace (`levers.lever_evidence`). For a `kiln_task::` tool that the
candidate attaches and its parent does not, `lever_verdict` gives:
applied, with "called in N of M drives" on the measured line and a
`lever_applied` event, when a drive calls it (a failed call counts: the
model delegated); not applied when
`MIN_SUB_AGENT_DRIVES` (3) or more drives have a trace and none calls it;
unverified below that. Not applied ends the arm `dead_end` before it is
judged, as for a thinking level. The proof of a call is the tool message
of the parent's trace, not a saved run of the sub-agent: a drive through
an eval job saves none. A failed call is known by the tool name that the
model called (section 20.4).

### 20.6 The end of a run

`close_sub_agents` runs before the report. It reads the registry, lists
which project run configs reach each created tool through attachments,
Python-tool allowlists or pinned sub-agents, and archives the verified
unused tools
(`POST …/tool_servers/<id>/archive`). A tool that a run config attaches is
kept, promoted or not, so each measured run config still runs. No task is
deleted. One `sub_agents` event carries the records, and the report's
`## Sub-agents (code-computed)` section, rendered by code, shows each one with its tool
id, its task, its run config, its model, the run configs that attach it,
and its state against the final baseline.

### 20.7 The write-tool flag

The gate's integrity check (c) reads the tool calls of the candidate's own
val traces (section 9). A write that a sub-agent makes is in the
sub-agent's trace, which an eval job does not save. So a candidate could
move a write tool into a sub-agent, and (c) would find nothing new.

Check (e) closes that for what a name can show
(`orchestrator.sub_agent_write_flags`, `integrity.sub_agent_write_findings`).
For each sub-agent that the candidate attaches and the baseline does not,
code reads the tools of the run config that the sub-agent's tool pins, and
flags each one whose function name names a write. The match is the
write-verb match of (c), so the two cannot disagree on a name. It is a
flag, like (c): it goes on the candidate's `integrity_flags`, to the
`integrity` line of the log and to the promotion agent, and a flagged
winner is promoted only when the rationale answers it.

The names it reads, three levels down:

| Tool of the sub-agent | Name |
|---|---|
| An MCP tool, an OpenEnv tool, a built-in tool | The last part of its tool id. |
| A code tool | Its `tool_function_name`, from the record on disk, and the names of the tools on its allowlist. |
| A sub-agent of the sub-agent | Its tool name, and the names of the tools of its run config. |
| A skill, a RAG search tool | None. They write nothing. |

A code tool or a sub-agent that cannot be read gives an `unread:` flag,
never a silent pass. A sub-agent that the baseline attaches is not new,
and gets no flag.

The limit that stays: a name match cannot prove that a tool writes, or
that it does not. Check (c) also reads the `method` or `action` argument
of a call, which a tool list does not have. The code of a code tool is not
read, only its name and its allowlist. And a tool that writes under a
neutral name is not seen, as for (c).

---
name: record_train
description: Return a reproducible train verdict.
---

# Return a reproducible train verdict

## Return fields (code writes the memory from these — formats frozen)

- **`memory_overview`** (≤280): the record label, a short hypothesis tag,
  then ` — ` and the outcome **as numbers, front-loaded, no verdict words**.
  One UI-parsing rule is load-bearing: the UI splits on the **first** ` — `
  and renders the tail, so never put ` — ` inside the label/tag (use a plain
  hyphen or comma). Nothing infers a verdict from the tail's leading
  character any more — write the numbers, never a ✓/✗ mark of your own.

  **Frozen format.** One measurement row is

  ```
  <score>[↓]: <signed delta>[pp], base=<baseline score>, cand=<candidate score>, n=<n>, p=<p>
  ```

  **The delta and the absolutes always share units**, so the *gap* between
  them is the delta's magnitude with no mental arithmetic — on a `↓` row
  sign-normalization flips the sign, which is what the marker announces:

  - **Binary (pass/fail) scores** — the bundle gives all three as fractions;
    render all three ×100, the delta suffixed `pp` (percentage **points**).
    `+18pp, base=62, cand=80`.
  - **Rating scales** — the bundle is already in the scale's own units;
    render all three as-is, **no suffix**. `+1.4, base=3.1, cand=1.7`.

  Examples:

  - **Single target** — the row alone:
    `"EXP 0716-w4-2: retry-skill for 429s — accuracy: +18pp, base=62, cand=80, n=34, p=.04"`
  - **Multi-target** — the primary (first-target / highest-priority) row
    first, then the rest `|`-joined:
    `"EXP 0716-w4-3: shorter tool descs — accuracy: +14pp, base=62, cand=76, n=34, p=.04 | correctness: +3pp, base=80, cand=83, n=34, p=.4"`
  - **Overflow** — rows that do not fit the 280-char cap collapse into a
    trailing `"| +N more"`. This row is ~50 chars, so a labelled overview
    holds about five before overflowing (fewer once a lifecycle suffix like
    `— REJECTED AT VAL <MM-DD>` is appended) — deliberate: the cap did not
    move, and the full table always goes in content, which is where a reader
    with more than a handful of targets belongs.
  - **Direction marker** — append `↓` to the score name on a
    `lower_is_better` row:
    `"EXP 0716-w4-4: trim retries — tool errors↓: +1.4, base=3.1, cand=1.7, n=28, p=.02"`.
    `delta` is sign-normalized (positive is always good) while `base=`/`cand=`
    are **not** — they carry the stored scores' own direction, so without the
    marker a falling pair of absolutes beside a `+` delta reads as a
    contradiction.

  Field rules: never `%` on a delta — it invites reading a percentage-point
  move as a relative change. Every number is labelled: never write a bare
  `x/y`, which already means coverage on these rows and must not also mean a
  pass count. `p=` stays — a reader who sees only the overview needs the
  evidence behind your caution grade.
- **`memory_content`**: hypothesis / lever / **candidate rc id (MUST be
  cited — planners assemble MergeWork.wins from it)** / **issue memory id
  (MUST be cited — FixWork: `item.work.issue_memory_id`; merge analyzers
  join ingredients back to issues through it)** / eval id / parent rc + how
  compared (`parent` vs screen) / `head_to_head_group: <group>` when the
  item declares one (re-cite the frozen line — your content replaces the
  record's, and later planners/builders read the group off the post-verdict
  content; code re-appends it if you drop it, belt-and-braces — the
  same goes for the open record's `issue:` and `technique:` lines, which
  the planner's `lever_attempts` count reads, and its `idea:` line, which
  the three-failures rule counts) /
  the full per-pair numbers table incl.
  holes / `bundle cost: $<n>` (that label, that figure — see above) /
  interpretation + caution grade / `next:` line written for
  a cold start. (Your content *replaces* the open record's — re-cite
  everything downstream readers need; nothing carries over.)
  **Hard budget: your input's `content_budget`.** The API caps memory
  content at 4000 chars (a write past it gets 422 `string_too_long`).
  After your content, code adds its own lines to the record: the
  `measurement:` line, the latency and cost lines, and each carried line
  you did not re-cite. `content_budget` is the room those lines leave you.
  It is never less than 1500 chars. If your `memory_content` is over it,
  you are asked in the same session to shorten it. If it is still over,
  code clamps it: the id lines and `next:` stay, and your other lines are
  kept from the top until the room is full. So write your opening and the
  numbers table first: the interpretation prose at the end drops first.
  The MUST-cites (rc ids, issue id, eval ids, the table, `next:`) fit in
  ~1200 chars. When the room is tight, shrink the interpretation prose,
  never the ids, the table, or `next:`.
- **`findings`**: what was learned, suspected culprits on failure, the
  caution/power reading — prose for the orchestrator log and report.
  **The planner never reads `findings`** — it reads `memory_content`. So
  the decision point, the failure class and the failure pattern (the
  knowledge skill's playbook id, `references/client_guidance/harness_tuner/analyze_experiment_results.md`) go in BOTH: in
  full here, and in one or two lines of the `memory_content`
  interpretation or its `next:` line.
  **Name the decision point**:
  for the failing items you read, say whether the failing message was
  emitted BEFORE any tool call, WITH a tool call (narration riding the
  call), or AFTER a tool's result — and which tool. The next planner picks
  the surface from this: before/with → that tool's description; after →
  the tool's response or the prompt; at skill selection → the skill
  description. A finding without the decision point sends the planner back
  to instruction text.
  **Name the failure class** too, per failing item you read: **config** (the
  run config did it wrong — the only class a fix arm can move), **eval
  data** (the expected output or the case itself is wrong or cannot be
  met), **judge** (the judge's verdict contradicts its own reasoning or the
  rubric), **environment** (a tool server, the provider or the task's
  world failed or answered wrongly), or **noise** (the same config passes
  it on another run). Compare with the training item's reference before you call
  one eval data. If comparable train cases consistently follow an unstated rule,
  describe the pattern as evidence for the planner. The planner checks its
  permission to test an unanswered policy question. A pattern does not
  establish what the owner decided.
  Call it eval data only when the expected output contradicts the
  instructions, or contradicts the expected outputs of the same kind of
  input. A finding that lumps the classes together sends a planner
  to fix the config for an eval's fault.
  **An environment failure that recurs is a defect outside the harness.**
  When a tool fails in the same way on more than one item, or on the
  baseline and on the candidate, no change to the run config can fix it.
  Follow the playbook
  `references/improving_agents/playbooks/a-defect-outside-the-harness.md` of the
  `references/improving_agents/index.md` skill: it says how to tell such a defect
  from a harness problem. Then record it with a task-scope external-defect memory
  (`references/client_guidance/harness_tuner/api_calls.md`), with the train items whose traces show
  it. Name the record's id in `findings` and on the `next:` line. Before
  you judge, list the open records (the memory list, task scope,
  `tags=["external_defect"]`; skip an overview that starts with
  `RESOLVED:`), then read their content with the by-ID memory read: the listing has
  no `blocked items` line. An item that an open record blocks, and that
  still fails, is not evidence against the arm: say so as a caution.
  **A judge may read the config.** A judge that scores the full trace sees
  the tool results, and a skill the model loaded is one of them. When the
  arm changed only skill or tool-description wording and a judge-scored row
  moved, check whether the judge's input holds that text: the judge may be
  grading against the config's own wording, not the rubric. Say so as a
  caution.
- **`failure_notes`**: one note for each failing item whose trace you
  read on the candidate: `{eval_id, item_id, kind, lost_at, pattern}`. It
  is the same reading as in `findings`, one item at a time, in a form that
  code can store. `kind` is the failure class above, as `config`,
  `eval_data`, `judge`, `environment` or `noise`. `lost_at` is the decision
  point above, in one line: the message where the run went wrong, and what
  came before it (before any tool call, with a call to a named tool, after
  a named tool's result, at the final reply). `pattern` is the id of the
  failure playbook that fits (`references/client_guidance/harness_tuner/analyze_experiment_results.md` of the knowledge
  skill), or a few words when none fits. Code stores the notes, and the
  planner can associate them with train evidence by item ID, beside the input, the output and the expected
  output. Write a note only for a trace that you read: a guess on a card
  reads as a fact to the planner. Train items only. An empty list is
  valid when the candidate fails nothing that you read. A note is about
  the candidate's trace; for a trace of the parent or the baseline that
  you read, set the note's `run_config_id` to that run config.
- A measured negative is a normal, valuable verdict: return envelope
  `status: "ok"` with `successful: false`. Reserve `failed_expected` for
  "I could not produce a judgment at all", with the reason in `detail`.

## Hard rules

- **Never edit run configs, evals, eval configs, or splits** — you see
  results, so you have no build surface (eval-freeze, one-crack). No
  re-measurement, no post-measurement surgery; redesigns go in `next:`.
- Never ask for val or test results (the role endpoints answer from
  train records only). Never query
  `tags=val` — that record *is* every promotion's val metrics. Never read
  the `baseline`-tagged record either (`tags=baseline`): it is metric-free
  now, but it sits beside the `val` one in the same task scope and you were
  handed the rc id, so the read buys nothing.
- Lifecycle writes are code's (your record is PATCHed from your return).
  Yours are **discovery writes only**: a new `issue` observed in traces
  (dedup at ingestion — list existing `issue` memories first), `lesson` /
  `dead_end` at the moment of learning, and a task-scope external-defect memory for a
  defect outside the harness. All train-derived. Load the
  **`references/knowledge/memory.md`** skill for conventions.
- **If a discovery memory write fails, disclose it**: record the failure
  and the intended content in `findings` — the run record must carry the
  finding even when the API write didn't.

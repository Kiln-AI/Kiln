# How the loop works

This page explains the Kiln Harness Tuner for a reader who sees it for the first time.
It gives the whole path of a run, then one section for each objective. The
details, the constants and the reasons for each decision are in
[docs/architecture.md](architecture.md). The vocabulary is in
[docs/concepts.md](concepts.md).


## What the loop is

The loop automatically improves an AI agent by tuning its harness: the
prompt, model, tools, skills and settings around it. In Kiln, the agent is a
task, and its harness is the task's run config. You give the loop:

- a **baseline**: the task's current run config (a model, a prompt, tools,
  skills and model settings such as the thinking level);
- an **objective**: what "better" means;
- **limits**: money and time.

The loop then proposes changes, measures them and replaces the baseline only
when held-out data confirms that a change is better.

Agent sessions (`claude -p` by default) do the thinking and the building. Code
does all the measurement and makes every decision about a result. An agent
never reads a number that it could change, and it never decides a promotion
alone.

## The inputs

| Input | Flag | What it is |
|---|---|---|
| The task | `--project-id`, `--task-id`, `--project-path` | The Kiln task. Its default run config is the first baseline. |
| The objective | `--objective quality\|speed\|cost` | What the loop improves. One objective per run. The default is `quality`. |
| The models | `--models keep\|any` or `--model-policy PATH` | Which models the task may use. `keep` (the default under `quality`): the baseline's model only. `any` (the default under `speed` and `cost`): every model Kiln offers. A policy **file**: the (provider, model) pairs it allows, with `*` wildcards. Code applies the choice to every run config that an agent makes or drives. [objectives.md](objectives.md#which-models-a-run-may-use) |
| The guidance | `--guidance TEXT` | Free text for the planner: what to try first, what not to try. |
| The limits | `--budget-usd`, `--timeout-mins` | The money and the time for the run. Code checks them at each wave boundary. |
| Parallelism | `--max-concurrent-evals`, `--max-concurrent-agents` | How many eval jobs and agent sessions run at the same time. |

A model or provider swap is a lever only when the models choice allows a
model other than the baseline's. `--models any` may move the task to a more
expensive model; pick the models, or use a policy file, to keep expensive
models out. Every experiment reports its
latency and cost per request against its parent, read from the stored runs, at
no extra cost. Use `--objective speed` or `--objective cost` when latency or
cost is the goal.

## The data rule: train, val and test

The eval inputs of the task have three split tags.

| Split | Who reads it | What it is for |
|---|---|---|
| `train` | Agents, through the loop gateway, and the measurement code | All design, screening and experiment measurement. |
| `val` | The promotion gate (code and the promotion agent), and the report writer at the end | The confirmation of a winner before it becomes the baseline. |
| `test` | Nothing in the loop | Your own final check, after the run. |

The gateway refuses every agent request for an item that is not in train. So an
agent cannot design against the data that decides a promotion.

Agents read train traces as files. When an agent asks the gateway for train
results, the gateway writes each train trace to the run's scratch folder
(`~/.kiln_ai/harness_tuner/runs/<run id>/scratch/traces/` by default) and
answers with the file paths, a short summary per item, and a per-run-config
stats file (tool calls, tokens per turn, tool errors). The agent then uses
`Grep` and `Read` on the files. Only rows the gateway accepts as train are
written. No gateway answer is larger than a fixed cap; a longer answer comes in
parts.

## The path of a run

```mermaid
flowchart TD
    A[Preflight: agent lane works] --> B[Setup: one issue per eval]
    B --> C[Baseline: train scores, stored or measured; timing on 30 items under speed or cost]
    C --> D[Detectability check, optional noise check]
    D --> E[Recon probes]
    E --> F{"Objective is speed or cost?"}
    F -- yes --> G[Opening screen: lower thinking levels]
    F -- no --> S
    G --> S["Design review, once for each baseline: code detectors, then a review session"]
    S --> Q["Questions to the owner: asked before wave 1 when the app can ask"]
    Q --> H[Wave: the planner reads memory and plans]
    H --> I{"Plan asks for a screen?"}
    I -- yes --> J["Screening round: timing pairs, judged items, stop rules"]
    J --> H
    I -- no --> K["Wave items in parallel: build, generality and judge-copy checks, measure on train, analyse"]
    K --> L{"Successful promotion candidate?"}
    L -- yes --> M["Promotion gate: full val, integrity checks, timing under speed or cost"]
    M -- confirmed --> N[New baseline]
    M -- not confirmed --> O[Rejected at val]
    L -- no --> P[Memory: dead end or lesson]
    N --> Q{"Time, budget or ideas left?"}
    O --> Q
    P --> Q
    Q -- yes --> S
    Q -- no --> R[Report]
```

### 1. The start of a run

1. **Preflight.** Code makes sure that the agents can reach Kiln through the
   gateway.
2. **Setup.** Code makes one *issue* memory record for each eval. An issue is
   one thing that the task gets wrong. It is the target of quality work.
3. **The baseline.** Code reuses the baseline's stored train scores, and
   measures the train items that have none. Under
   `speed` and `cost` it also drives the baseline on 30 train items to get its
   latency and cost.
4. **The baseline audit.** Code searches the baseline's own prompt, skills and
   code tools for text copied from train items and for text copied from the
   judges, specs and eval descriptions. A finding becomes a scrub issue for the
   planner; it does not block builds.
5. **The detectability check.** Code calculates, from the stored scores, if the
   evals can show a significant win at all. A significant win needs at least 6
   items fixed in one direction. When the baseline fails only 2 items of an
   eval, that eval cannot show a quality win. Under `quality`, the check stops
   the run when no eval's val split is large enough to show a significant win
   (or, with `--min-effect`, that change). Few baseline failures give a
   warning, not a stop.
6. **The noise check** (`--noise-check N`, optional and paid). Code drives the
   baseline again on N train items for each eval and counts how often the same
   config gets a different result.
7. **Recon probes** (wave 0 in the wave log). Short yes/no questions about the baseline. For example:
   "Does the model call an attached tool under this output mode?" A probe drives
   about 3 items and reads the traces. It writes no experiment record.
8. **The opening screen** (`speed` and `cost` only). One screening round of the
   baseline's own model at every lower thinking level that the provider offers.

### 2. A wave

1. **Design review**, once for each baseline: at the first wave, and at
   the wave after a promotion. It looks for smells. A smell is a possible
   issue in the design of the agent, such as a very long prompt or a tool
   that returns very large results. It is true whether an eval passes or
   fails.
   1. The **smell detectors** in code read the baseline's prompt, skills and
      tool definitions, and the counts of its stored train runs. They state
      facts: for example, "The system prompt has 240,000 characters. The
      reference is 200,000." They cost nothing: the train runs are the
      ones that the baseline's measurement already made.
   2. One **design review** session reads the smell documents, the
      baseline's harness and a fixed sample of its train traces. It names
      the smells that it finds, with evidence, and says whether each code
      detection holds. It reads train only, and writes nothing. Code writes
      one `smell` issue for each finding.
   3. After a promotion, code closes each smell issue of an earlier
      baseline that the new baseline no longer shows. A detector decides
      for a smell that only code detects. The design review decides for a
      smell that needs a reader: it reads the earlier issue again.

   A review that fails, or that `--no-design-review` turns off, does not
   stop the run: the planner still gets the code detections. No review runs
   on the wrap-up wave. The run's log gives the result, for example
   "Design review complete: 2 possible issues flagged (very long prompt,
   fixed call chain)." The report's `## Design review` section gives the
   details.

   Then the **questions to the owner**: what only the owner can decide,
   such as which of two conflicting requirements wins. The design review
   writes them, each with two to four options and a default, the option
   that changes least. Before wave 1, the app shows the open ones, one at a
   time, with "Other" for an answer in your own words, and waits up to 10
   minutes. A run with no app, or with `--no-interaction`, does not wait:
   each question stays open. By default the planner uses its conservative
   option. With `--use-train-labels-for-open-questions`, consistent train
   labels can support testing a general rule within your guidance and
   answers. Only your reply answers the question. The questions stay in
   memory, so the next run on the task asks only what is still open. The
   report's `## Questions for the owner (code-computed)` section lists them.
2. **Plan.** The planner agent reads memory: the issues (the smell issues
   too), the earlier results, the dead ends, the lessons and the open
   questions. It also gets the code detections, and the owner's answers
   next to the guidance. It reads the **knowledge
   system**, a skill of general knowledge about what to try: each smell
   document links its remedies, and a playbook gives, for one class of
   failure or one goal, an ordered list of techniques, each with its
   condition. It returns a batch of work. It can ask for a screen or for
   probes first.
3. **Screen** (optional, at most 4 rounds in a wave). A screen is a cheap test
   of variants that need no build: a model, a provider, a thinking level,
   sampling settings or an output mode. Code puts all the candidates of the
   round through the same small train sample, in 3 chunks by default, and checks
   the stop rules after each chunk. The planner then gets a table of the
   survivors and plans again.
4. **The wave items**, in parallel. The main kind of item is the
   **experiment**:
   1. A build agent makes one new run config, for example a prompt edit, a
      tool or skill change, an input transform, a thinking level, or a
      model swap where one is allowed. It reads the technique that the planner named, in the
      knowledge system. It stamps the provenance and
      smoke-tests the config. It stops before any result exists.
   2. Three checks of the text run before any money is spent on measurement:
      - The **generality check** looks for text that copies train items, first
        in code (an exact-text search of the train items, and of the parent's
        train traces) and then in a review session.
      - The **judge-copy check** looks for a run of 8 or more words that the
        candidate's whole prompt, input transform, skills or code tools
        share with a judge
        prompt, an eval spec or an eval description. It reads the whole text,
        so a phrase inherited from a parent is caught too. Text that the
        baseline or the task instructions already have is allowed.
      - The **growth limit** compares the size of the candidate's whole text
        with its parent's. A build that adds more than 200,000 characters in
        one change is over the limit.

      A hit in any check gets one rebuild, with the findings. A second hit
      ends the item.
   3. **Measurement on train.** Code judges the config in chunks of 12 items,
      up to the whole train split, and checks the stop rules after each chunk.
   4. An analysis agent reads the numbers and says if the experiment met its
      goal. Code writes the verdict to memory.

   Other items are smaller: a probe, a measurement of an issue on the
   baseline, or a re-run of items with no stored result. An eval build for
   an issue that has no eval is experimental and off by default; only
   `--experimental-eval-building` turns it on. While it is off, code drops a
   planned eval build before its wave runs, and the report names the issue
   so that you can create its eval in the Kiln app.
5. **The promotion gate.** For each successful experiment that the planner
   marked as a promotion candidate:
   1. Code runs the candidate and the baseline on **every val item** of every
      active eval, with the same judge. Under `speed` and `cost` it also times
      them.
   2. Code applies the integrity checks. A prompt that copies judge text is
      refused (the build-time check should already have caught it). A large
      change in output length, changed output keys or a new kind of write
      action is flagged for the promotion agent. A refusal is printed in the
      log and written to the experiment's record, and its text-copy reason
      reaches the planner. The flags come from val traces, so they never reach
      the planner.
   3. The objective's rule decides (see the sections below). The winner becomes
      the new baseline. The other candidates are stamped `— REJECTED AT VAL`.
      Code adds one line with the reason and no numbers: passed over (another
      candidate won), an eval dropped beyond doubt (named), unverified (too
      few val items differ), no gain on the target, a gain on the target
      that is not beyond doubt, or "not promoted
      at val" when code cannot tell. A candidate blocked in step 2 keeps its
      block line instead. A candidate whose val evidence has holes (a failed
      fill, coverage under the floor, an incomplete speed or cost pass) is
      not judged: it gets no stamp and stays pooled. At its second holed
      gate of one run, code rejects it. A gate where every hole is on the
      baseline side does not count, until the baseline itself has holes at
      two gates of the run. From then on, these holes count too.
   4. Under `quality`, when step 3 chose no winner: code tests each candidate
      whose technique document says `Keep it.` for a tie. It must be not
      worse on every eval (no eval down significantly, no eval down by more
      than the noise that the run measured, net items at zero or above), and
      not worse on cost and latency (a paired drive pass on a val sample).
      One that passes becomes the baseline "on design grounds". A run makes
      at most one such promotion, and it closes no issue.
6. **The next wave** starts from the baseline, which can now be new. A new
   baseline gets its own smell step.

### 3. How a measurement works

Every candidate goes through one measurement engine, in chunks.

- **Timing pairs.** Under `speed` and `cost`, in every screening round, and to
  check the lever of a model swap or of a new sub-agent, each chunk first
  drives 15 train items without a judge, up to 30 in total. The candidate
  and the baseline run the same item one after the other, in the same time
  window. So provider load affects both sides of a pair in the same way.
  Under `quality` any other experiment is not timed: its latency and cost
  per request are read from its stored runs and shown on its record. A run
  config that calls a sub-agent has no latency number, and a cost number
  only on a Kiln that records the sub-agent's cost
  ([limitations.md](limitations.md)).
- **Judged items.** Then one eval job for each eval judges the chunk's items.
  The baseline's judgments are its stored rows. Code compares the two on the
  same items.
- **Stop rules.** After each chunk, the first rule that fires stops the
  candidate. The rules depend on the objective. Each statistical rule uses a
  one-sided test. Its 5% error rate is split over the planned number of looks,
  so many looks do not make a false stop more probable. No rule fires before 6
  pairs or 6 judged items.

### 4. Memory

The loop keeps its state in Kiln memory records in the project: issues,
experiments, screen results, dead ends, lessons, blockers, open questions,
defects outside the harness and the baseline lineage. A new run's planner reads them, so it does not try a
known dead end again. A run does not resume in the middle. A restart repeats
the setup steps and the opening screen.

### 5. The end of a run

The run stops when:

- the time or the budget is used. After the time limit, the wave in flight
  finishes, then one wrap-up wave merges the pooled wins. Near the budget,
  the last wave is a wrap-up wave;
- the planner says that nothing is left to try (`loop_exit`), or returns an
  empty plan;
- two waves in a row fail (the tripwire);
- an agent provider reports a quota or authentication error.

Then a report agent writes the round report from the run's records. After a
quota or auth error, or a crash after the first wave, code writes a shorter
fallback report with no agent; an interrupt writes none. Code adds tables to
each report, among them the smells of each baseline: the code detections and
the review's findings. When the run created a sub-agent (a second agent
that yours calls as a tool), code also lists each one: its tool, its task,
its model, and whether the final baseline uses it. When an agent found a
defect that no change to the
harness can fix (a tool that returns wrong data, stale data, a quota), code
adds a "Fix elsewhere" section: the tool or the source, the train items
that show the defect, and what was seen. Fix it outside the tuner, then
mark its memory record as resolved, as the section says. Code saves the report to
`~/.kiln_ai/harness_tuner/reports/kiln-harness-tuner-<run id>.md` by default.
The run prints the path when it ends. The state folder holds all
of a run's files
([install.md](install.md#where-the-tuner-keeps-its-files)).

## The objectives

### `--objective quality`

The goal is higher eval scores.

- **What the planner works on.** Issues: one failure class of one eval. A fix
  experiment targets one issue's eval. When an issue has no eval that can
  measure it, the planner leaves it, and the report names it so that you can
  create its eval in the Kiln app. With `--experimental-eval-building`
  (experimental, off by default), an eval-build item makes the eval first.
  The eval is frozen before the fix is built, so the fix cannot shape its
  own test.
- **What the planner may change.** Everything in the run config. The
  provider parameters (thinking level, temperature, `top_p`) are levers.
  The model and the provider (`model_name`, `model_provider_name`) stay as
  they are under the default, `--models keep`. With `--models any`, or a
  model policy that allows another model, a model or provider swap is a
  lever too.
- **Which train items are judged first.** The items that the baseline fails
  on the target evals (up to 8), then a few that it passes (up to 4) as
  guards, then the rest of the split. A fix must show on the failures first.
- **Stop rules on train:**
  - `eval_metric`: quality is clearly worse than the parent;
  - `futility`: the target eval cannot end better than the parent, even if
    every remaining item goes the candidate's way;
  - `residual`: after the first chunk, fewer than half of the parent's
    failures in it are fixed, or the guards (parent passes in the chunk) broke
    clearly more often than noise explains (a one-sided binomial test against
    the noise check's flip rate, or 10% when no check ran). One broken guard
    out of 4 does not stop a candidate;
  - `targets`: an item that the planner named still fails after the first
    chunk.
- **Graded predictions.** A plan can name the train items that a change
  should fix and the train items that it could break. After the train
  measurement, code grades them and applies the fix check: every target
  item passes, and the items that passed and now fail are not clearly more
  than noise explains. The result goes on the experiment record, to the
  analysis, to the next plan and into the report. It is a flag, not a stop
  rule: it never decides a verdict.
- **Promotion.** With one candidate, a code rule decides. No eval may go down
  beyond doubt (its interval wholly below zero). At least one target eval must
  go up beyond doubt (significant, or its interval wholly above zero). A small
  rise with an interval that crosses zero does not promote alone. With two or
  more candidates, a `promote_best` agent ranks them on the code's table.
  When nothing wins, a candidate whose technique says `Keep it.` can win on
  a tie (step 4 of the gate above). Such an arm is not held to a gain on
  train either: its stop rules have no `futility` and no `residual`, and
  its train rule is "not worse".
- **Thin evidence.** On train and at the gate, a result on fewer than 3
  items that differ between the two sides is neither a win nor a loss. The
  arm ends `— UNVERIFIED`, or the gate gives "unverified at val". The idea
  is untested at that size, not disproven. A candidate whose technique
  says `Keep it.` is the exception ("tie wins"): the tie test judges it,
  so it is never unverified while the tie step can run for it.
- **The limit to know.** When the baseline already passes almost every train
  item, there is nothing to fix, and the detectability check says so before
  the run spends money.

### `--objective speed`

The goal is lower latency per request with quality held.

- **The metric.** The sum of the LLM call latencies of one task run. For a
  multi-turn item it is the sum over the conversation. The simulated user's
  calls are not in it.
- **The opening screen** tries every lower thinking level of the baseline's
  model before wave 1.
- **Which train items are judged first.** Items that the baseline passes,
  ordered by fragility: how often other run configs failed them in their
  stored train rows. Up to 24 of them come first. The baseline's failures come
  last, so a small screen does not judge them. The question under `speed` is
  "does the candidate keep what the baseline gets right?", and a candidate
  can only win or tie on an item that the baseline fails.
- **Stop rules on train:**
  - `latency_ratio`: clearly slower than the baseline (a one-sided sign test
    on the pairs);
  - `not_better`: at 30 pairs, not clearly faster than the baseline;
  - `guard_losses`: the loss rate on judged baseline passes is clearly above
    the noise rate. The noise rate is the measured flip rate of the noise
    check, or 10% when no check ran. Fixes of baseline failures are shown
    apart and do not offset losses.
- **A model or provider swap** must be judged on at least 24 baseline passes
  (at most 40) before it can survive a screen. With no loss, 24 passes rule
  out a loss rate above about 12%.
- **Promotion.** On val, both of these must hold:
  1. Clearly faster: more items faster than not (exact sign test, p < 0.05), a
     median ratio below 1, and no significant p90 regression.
  2. Quality equal or better: no eval score down significantly, pooled net
     items at 0 or more (weighted by eval priority), and no single eval down
     more than a small number of items.

  The fastest candidate that meets both wins.

### `--objective cost`

The goal is lower provider cost per request with quality held. It works the
same way as `speed`, with cost in place of latency.

- **The metric.** The task run's own `usage.cost`. A model that has no price
  in Kiln reports no cost, and the loop then counts its cost as $0. Before the
  run, make sure that every model the planner can try has a price.
- **Stop rules on train:** `cost_ratio` (clearly costlier than the baseline),
  `not_better` (not clearly cheaper at 30 pairs) and `guard_losses`, as under
  `speed`.
- **Promotion.** The same two conditions as `speed`, with "clearly cheaper"
  in place of "clearly faster". The cheapest candidate that meets both wins.
- **What to expect.** A cheaper model usually loses some quality. The levers
  that keep quality are fewer tokens: fewer turns, a smaller prompt and fewer
  attached tools and skills.

## What the loop does not do

- It does not read test.
- It does not change the evals of a run. With
  `--experimental-eval-building` (experimental, off by default), an
  eval-build item can make a new eval before any fix is built.
- It does not resume a stopped run.
- It cannot show a change smaller than the evals can measure. A split of a
  few hundred items or fewer cannot rule out a drop of a few points.

[docs/limitations.md](limitations.md) has the full list.

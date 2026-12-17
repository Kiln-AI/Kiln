# Limitations

What the loop does not do, what it has been seen to get wrong, and what its
guards cannot see. Read this before planning a long run.

Nothing here is a roadmap. Each entry names the mechanism and, where one
exists, the constant or the module that holds the behaviour, so a reader can
check it rather than take it on trust.

## Stored examples in default MCP chat

The regular `/mcp` chat connection can see a held-out example indirectly when a prompt generator selects it from stored runs. The tuner’s four profiles apply additional checks to generated prompts and historical subject evidence. [MCP connection policies](../../mcp/README.md#default-connection-in-the-role-aware-release)

## Operational

**A crashed wave re-pays its agent sessions.** The only recovery from a
mid-wave fatal is a fresh run, whose janitor stamps the debris `— ABANDONED`.
Every in-flight item's plan, build and analysis sessions are paid again from
scratch. There is **session**-level resume — a build or probe
session that hits its wall-clock cap is resumed once with a finish-up
instruction rather than re-run, which is what stops it duplicating every
artifact it had created — but there is no warm resume of a *run*.

**The one-run-per-task lock is local.** It is a kernel `flock` on a file under
the state folder's `runs/`
([install.md](install.md#where-the-tuner-keeps-its-files)), so it holds on one
machine and for one state folder. Two machines pointed at the same Kiln server
and the same task are not covered, and neither are two runs on one machine with
different `KILN_HARNESS_TUNER_HOME` values. The janitor's inference — that a
`— RUNNING` record at startup means a dead orchestrator — is only safe because
of that lock.

**`uvx` runs the tuner from `uv`'s cache.** With `uvx harness-tuner`, the
interpreter and the package are in `uv`'s cache, and every agent session
starts its MCP servers with that interpreter. A cache clean (`uv cache clean`)
during the run removes them, and the run's later sessions then fail. A
`uv tool install` has no such window.

**Finish the current run before upgrading.** Connected jobs read procedures from the running Kiln instance. Upgrade the tuner and Kiln together before starting another run.

**The time limit is not a hard stop.** The clock is checked at wave
boundaries only, and a wave already running is never killed for it. The
budget stops the run at a wave boundary too; inside a wave, the engine caps
an arm or a screening candidate whose next chunk would pass the budget. At the time limit no new normal wave starts, but the wave in flight
finishes (build, measurement, analysis and its promotion gate), and then one
wrap-up wave runs. A run therefore ends later than `--timeout-mins`, by the
wave in flight plus the wrap-up. A long wave makes this stretch long. The
budget stops new waves once measured task-model spend reaches the threshold. Setup and in-flight calls can exceed it.

**You start each OpenEnv server.** Kiln saves only the server's URL and
never starts it. The start asks Kiln for the tools of each OpenEnv server
that the baseline run config or a train eval input uses. It stops when one
does not answer ([your-own-task.md](your-own-task.md) section 1.6).
That check is made once, at the start. A server that stops during the run
is not found until its items fail as measurement errors. A server that
only a val or test item uses is not checked, because the start does not
read those items.

**Per-eval progress inside one eval job is not live.** The status model and
the tracker have an `eval_progress` count, and nothing emits one: an eval job
is driven by a single long poll that returns only at a terminal state. What is
live is coarser: a measured candidate shows its judged items chunk by chunk
(`measure_chunk`). The run screen shows one cell per judged item, and the plain
lines show the chunk, for example `chunk 3/9 · 24 judged`. The baseline
measurement prints items done of total every 30 seconds.

**Gaps in eval coverage.** The planner uses existing evals. If an issue has no suitable eval, the report names the missing coverage so the owner can add an eval in Kiln.

**The loop does not fix a defect outside the harness, and does not check
that one is gone.** When a tool returns wrong data, its data is stale, or a
quota stops it, the planner or the analyzer records it, and the report's
"Fix elsewhere" section names it. Code keeps the train items that cannot
pass out of the targets of later experiments, in this run and in later
runs, until you mark the record as resolved (`RESOLVED: ` at the start of
its overview) or delete it. The tuner does not test that the tool works
again. Those items stay in every measurement, so an eval with many of them
shows less of an arm's effect, and an arm can stop early because of them.
The record is one agent's reading of the traces, not a measurement: read
the traces that it names before you act on it.

**You measure test scores after tuning.** During setup the tuner reads split
membership to detect overlaps between training and held-out items. It uses
train and validation measurements to select changes. Run the test evals
yourself to get an independent score for the configuration you plan to ship.

## Measurement

**A code eval cannot judge prose, and a judge is sometimes wrong.** A code eval
reads the record of what the agent did: free, identical every time, and blind
to everything that lives in what the agent *said*. An LLM judge reads the
conversation, costs money on every item it has not already judged, and
produces some false failures. Read a judge's failures before quoting its rate.

**Small evals are underpowered, and the loop says so rather than hiding it.**
Code computes delta, n, p, an interval where the operation returns one, and
flip counts — and **no label**. At these sizes a vocabulary of win / loss /
insignificant would mostly emit its most biasing value. The analyst is asked
for a caution judgment instead, and the honest answer to a well-powered null is
often "enlarge the eval", not "the lever failed".

**The detectability check is a best case** (`detectability.py`). Its floor assumes that every change is a win and that
every other item stays the same. A real arm also breaks items, and the same
config scores some items differently from run to run, so a real win needs
more than the floor. A score that passes the check can still be too small
for the effect you expect.

**Its val side is a size and an estimate.** Setup reads no val result: the
gate is the only reader. So the
check knows the val split's size for certain, and estimates the val items
with room from the train share. Only the size can stop the run, so a val
split of 40 items that the baseline passes in full, with a train split it
fails often, passes the check and cannot show a win at the gate.

**The gate's interval route is not counted.** The one-candidate code rule
promotes on a significant val row, and also on a row whose interval lies
above zero. The server's Newcombe paired interval lies above zero with fewer
wins than the significance floor: 3 of 5 failures fixed on 10 items, 1 of 1
on a single item. Its lower end is built from the baseline's lower margin
and the candidate's upper margin, which are the narrow ones when the
candidate only gains; the textbook interval on the same tables still needs
3 to 5 wins. The check treats that route as no evidence, so it can stop a
run that the code rule could in fact promote on an interval. The report
lists the interval's own count (`interval`) beside the floor.

**The noise check is a sample.** `--noise-check N` compares N train items
per eval once. A change rate read on 10 items is a coarse number: 1 change
in 10 and 3 in 10 are not far apart at that size. The adjusted bar
(`noise_adjusted_wins`) is a sign-test approximation that spreads the noise
evenly both ways. Judge noise alone is measured only for a V2 judge config,
and only when every copied row names the baseline's own scored task run;
a legacy judge config and a code eval report no judge noise. The sample and
the clone are taken on the run's first baseline and are not measured again
after a promotion.

**A repeat is one more sample, not a verdict.** A `repeat` item measures a
run config a second time and counts the items that changed. Two runs show
that the noise exists, not its exact size. No rule of the loop reads a
repeat: a planner or an analyst reads it, and the comparisons and the val
gate still use the first measurement. A repeat does not re-judge stored
outputs alone, so it does not separate the judge's noise from the agent's.

**Custom score types have no statistics operation, no normalization
domain and no pass line.** The three sites raise in `analysis.py`
(`_stats_row`, `normalize` and `pass_line`). The engine reads the pass line
before it starts a trial job, so a trial on a custom score spends nothing.
The statistics operation and the normalization domain are
different questions — a custom score with no declared range cannot be
normalized at all, while it might still be comparable — and neither is guessed.
The promotion gate is the one place that degrades gracefully: an uncomparable
score is listed as skipped on every candidate's table rather than failing the
gate.

**An eval with no spec is treated as active.** Status lives on the spec. The
resolution site is in `orchestrator.py`.

**"Active" has two definitions.** The measurement lane also requires a default
eval config, because an eval always runs its default and never one the loop
picked; setup's rule does not read that field at all. So an eval with no
default config is described by a paid agent session, seeded as an issue,
audited for splits and planned against — and contributes to no measurement.
Nothing reports the discrepancy.

**A data-shape failure is reported as a provider failure.** The `ErrorClass`
union has no literal for "this eval's shape is wrong" — a missing direction
flag, an unmappable score type, a missing default eval config — so those are
classified `provider_error`. Since the tripwire groups by class, a wave that is
mostly failing on eval *shape* aborts as though the provider broke, and two
such waves exit the run labelled `tripwire`. It is a mislabel, not lost
information: the detail rides the event and the report either way.

**A screening round is small, so its verdicts are about what is clearly
bad.** Round 1 judges 3 items per eval, taken hard-first from the
baseline's own results. A screen kills only a candidate a stop rule stops:
invalid output, clearly worse quality on those few items, clearly slower or
costlier on up to 30 timing pairs, or not clearly better once they are in.
It never proves a survivor good: a survivor's net change carries a wide
interval at 3 items per eval, so it still pays the full train measurement,
and the gate still reads val. The net is a stratified estimate, so the
hard-first order does not bias it; the interval says how little 3 items per
eval know.

**Under speed and cost a screen bounds a loss, and it cannot show there is
none.** There the screen judges the baseline's passes, most
fragile first, and a survivor reads "lost k of n baseline passes (no loss
rate above X% at 95%)". With 0 losses, 12 passes (round 1 on 4 evals) rule
out only a loss rate above 22%, and 24 passes (the minimum for a model or
provider swap) only above 12%. The loss test is against the noise flip
rate; without `--noise-check` that rate is a default (0.10), which can be
too high for a quiet task, so a real loss there is stopped less often. The
fragility order makes the bound conservative only when an item that other
configs fail is also one a worse candidate loses. A fix of a baseline
failure is reported apart and counts for nothing: on a noisy task, a
baseline failure often passes when the same config runs it again.

**A split of about 150 paired items cannot rule out a drop of a few
points.** That holds for a full train measurement and for the val gate. For
example, on 150 paired items, a candidate that fixes 7 items and breaks 14
is about 4.7 points worse. But the exact two-sided McNemar test on those 21
changed items gives p of about 0.19: not significantly worse. Under
`quality`, the train rule and the val gate refuse only a drop beyond doubt.
So such a candidate can be promoted when an eval it targets goes up beyond
doubt. Read a quality promotion as "no clear loss", never as "no loss".
Under `speed` and `cost`, quality must be equal or better: the net items
over all evals, weighted by eval priority, must be zero or more. So this
drop of 7 items is refused, unless other evals gain at least as much.

**A promotion on a tie is "no clear loss" too.** Under `quality`, a
candidate whose technique says `Keep it.` can be promoted with no gain
(`specs/projects/tie-promotion/`). The owner's choice is "tie wins": such a
candidate is judged by the tie test ("not worse"), not by the gain test.
So the thin-evidence rule below does not stop it: with fewer than 3 val
items that differ, it is not "unverified at val", and no agent ranks it.
It is promoted only when all of these hold: the plan and the build name the
same `Keep it.` technique; the evidence step chose no other winner; no
owner question is open on the smell of its issue (or with no smell, which
code cannot link); and the run has not made a promotion on a tie yet. A
run makes at most one. Code needs net items at zero or above,
no eval down significantly, and no eval down by more than the noise that
`--noise-check` measured on it. Without a noise check, no eval may lose
an item. Cost and latency must not be clearly worse on a paired val sample
of up to 30 items, with a median ratio of at most 1.03. On about 150 items
this cannot rule out a loss of a few points on one eval that a gain on
another eval pays for. So a run makes at most one such promotion, and the
report marks it "on design grounds". A task with no drivable val input
has no paired pass, so it is never promoted on a tie. The planner names the
technique before the build, and the build must name the same one; that
does not prove that the change follows the technique. Only a
fix arm can be: a merge, an idea in no technique document, and a technique
that says `It depends.` need a gain. A `Keep it.` candidate that an open
owner question blocks, or that comes after the limit, is judged as any
other candidate, and can be "unverified".

**A real gain on one or two items is never promoted.** The loop makes no
decision on fewer than 3 items that differ between the two sides
(`thin_evidence.MIN_DIFFERING_ITEMS`). On an eval with few failing items,
a real fix of two of them ends `— UNVERIFIED` on train, and "unverified at
val" at the gate. The minimum is a fixed count, not a test that reads the
eval's noise: on an eval with no noise at all, two items would be real
evidence, and the loop still does not act on them. The arm that fixes every
failing item of a train row is the one exception, on train only.

**A small speed gain cannot be shown on 30 pairs.** The sign test needs 21
or more of 30 pairs faster (exact two-sided sign test, p < 0.05). When the per-pair latency
noise is large next to the gain, a real small speed-up often does not get
there. Then the `not_better` rule stops it, and the val gate, on 30 val
pairs, refuses it too. For example, if the log of each pair's latency ratio
has a standard deviation of 0.3 (an invented figure), a true 10% speed-up
makes about 64% of the pairs faster and reaches 21 of 30 only about 31% of
the time; a true 20% speed-up reaches it about 87% of the time. The engine
gives no verdict of any kind on fewer than 6 pairs.

**The quality test stops a clearly worse candidate, not a slightly worse
one.** At alpha 0.05 split over the geometric looks, a candidate with a
large true loss is usually stopped part way through the split. A candidate
with a small true loss is usually not stopped, and it completes. Under
`speed` and `cost`, the train rule and the val gate then refuse it when
quality is not equal or better. Under `quality`, they refuse only a loss
beyond doubt, so a small loss on a guard eval can pass both.

**"Lever not applied" reads the evidence a run records.** Thinking is judged
on two signals — reasoning shown, and output tokens against the parent on
the same items — and a candidate is stopped only when both are available
and neither moved. A provider that shows neither leaves the lever
UNVERIFIED (logged, not stopped), so an ignored thinking parameter on such
a provider is paid for. Output tokens also move for other reasons (a new
level changes the answer's length), so a real no-op whose answers happen to
lengthen by a quarter passes. A model switch no drive records is
unverified the same way. A new sub-agent is judged on one signal: a call of
its tool in a drive's trace. A sub-agent that the agent calls on few
requests can have no call in the first drives, and the arm then ends as
"lever not applied".

**Tool timing and cost need different evidence.** Elapsed subject time includes
tool execution, including retrieval and sub-agents. Older records with only
provider timing can supply a speed comparison when the tuner verifies a tool-free call.
For a cost comparison, each sub-agent response must record a price and confirm
that it includes every nested call. This includes failed calls and calls through
a Python tool. Older responses without that confirmation can supply only a subtotal.
A candidate that adds or replaces retrieval cannot win on cost or on a design tie:
the reported cost omits embedding and reranking. A sub-agent candidate can qualify
for a design tie when the paired validation measurements cover both cost and elapsed time.

**The input transform lever is for single-turn tasks, and its check reads
one message.** The lever changes the Jinja template that renders the task
input into the first user message. On a multi-turn task the build workflow
refuses a new template and the loop ends an arm that changes one: the
tuner has no evidence for a template that also renders each later user
message. A screen and a code probe cannot change the template: only a
build session can. The build workflow renders a new template on every train
input, with the engine of the installed `kiln-ai` library, and refuses one
that fails. It reads train inputs only, so a field that only a val or test
input lacks still fails that item, with no output. A library older than
the template engine, or one that does not compile a template that the
server compiled, renders nothing, and the answer says so. "Applied" means that the first user message differs
from the parent's on at least one paired train item. It does not say that
the template does what the hypothesis intends.

**The integrity checks are heuristics.** Quoting is blocked only as a run
of 8 identical words, or an eval's full name. The gate checks the run
config's prompt and its input transform; the build-time judge-copy check
also reads
the text of its skills and code tools, so a verbatim quote there ends the
arm before measurement. A run of 7 words, or a quote with one word changed,
passes both. Text the baseline already carries is exempt from both checks;
the baseline audit reports it once as a scrub issue, and it stays until an
arm scrubs it. A paraphrase is left to one read-only reviewer session per
changed prompt, whose findings are flags, not blocks, and which
reads only the prompt: a paraphrase placed in a skill or a tool description
is not reviewed. The shape checks read length and top-level JSON keys
only. A "write action" is a tool call whose method is POST, PUT, PATCH or
DELETE or whose action or name contains a write verb; a tool that writes
under another name is not seen. A write that a sub-agent makes is in no
trace the gate reads, so for a new sub-agent the check reads the names of
its tools instead: a name cannot prove that a tool writes, or that it does
not, and the code of a code tool is not read. The flags go to the promotion agent, whose
answer is judged only for having an `Integrity:` line.

## Containment

Loop agents access Kiln through role-scoped MCP on the local Kiln instance. Train-side jobs receive training rows, and the promotion and report jobs use aggregate validation evidence. Trusted loop code handles measurement and decides which data to pass into each job. The test split stays outside tuning.

Python task tools that the builder and probe write are outside this containment. Kiln's Python worker runs them as the owner's account, with file and network access. Such a tool can read a held-out item from the project folder, or call Kiln without a role. A tool that reads the document library through `kiln.documents` does not see the documents that hold a held-out input; a tool that reads the project folder directly is not checked. The trusted loop returns the tool's sample output to the agent. So the split isolation depends on the agent following its procedure when it writes a tool. The same holds for a run config that uses `call_kiln_api` or a memory tool: those tools also call Kiln without the connection's role, and Kiln does not refuse them.

The client runs in a private working directory with access to the role's saved response files. The builder and probe also have scratch space. The two offline reviews run without an MCP connection. Kiln and its tuner run under the owner's account. Consult the [agent CLI guide](agent-cli.md) for session setup and the [role procedures](../../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/) for each job.

## Not built

- **Other agent CLIs.** Three dispatchers ship: `claude -p`, `codex exec`
  and `opencode run` (`--agent-cli`). Another agent CLI needs its own
  dispatcher with a way to restrict its sessions. See
  [client permissions](agent-cli.md#client-permissions).
- **Client credentials.** Each CLI uses its own sign-in. The tuner accepts
  specific model credentials and settings for those sessions. See
  [client credentials](agent-cli.md#client-credentials).
- **No tuning of a sub-agent on its own evals.** The loop can create a
  sub-agent and attach it. It measures the sub-agent on the evals of your
  task only. It creates no eval for a sub-agent, it does not change a
  sub-agent in place, and a sub-agent that it creates cannot have a
  sub-agent of its own. A sub-agent that is not promoted stays in your
  project as a task: the loop deletes no task. It archives a sub-agent
  tool only after checking every project task, including calls through Python tools and pinned sub-agents.
- **No outer loop.** Pulling production traces in, mining them for issues and
  triggering a run is a practice, not code here.
- **No curator pass over the issue store.** Duplicates are handled at
  ingestion and by the planner's repeat-deferral counts, not by a periodic
  clean-up.
- **No pre-start survey.** Code decides the baseline mechanically. Two
  questions a person should be asked are not asked: which run config is the
  baseline when a task has several and no default, and whether a newer default
  should replace an existing baseline. The loop never changes the baseline on
  its own, so the second one has no other path.
- **No flake re-runs.** The same run config on the same input yields the same
  result, so a measured item is never re-measured to second-guess its score.
  Sampling noise is handled by the paired statistics *across* items. Errored
  items are different: they store no row, so the retry re-runs exactly them.
  Two exceptions measure noise only, and no comparison ever reads their
  rows: `--noise-check N` re-drives and re-judges N train items per eval
  before wave 1, on a clone and a copy; and a `repeat` item, which the
  planner plans, drives and judges a run config's train items again on a
  clone.

## Costs

This repository quotes no measured cost figure. [costs.md](costs.md) is the
method for estimating a run before starting it.
[`kiln-harness-tuner-experiment-costing`](../../mcp/kiln_mcp_server/skill/references/knowledge/experiment_costing.md)
is the skill behind it. It covers the six spend lanes and the formulas, and
its first rule is the one that matters most here — never scale a cost across
models by a list-price ratio.

Two shapes of the bill are worth knowing in advance anyway, without numbers.
The agent side and the provider side are reported in different units: the
agents in tokens, outside the budget, and the provider calls in dollars,
which is the budget. And a reasoning
model bills its reasoning as output, which is why a model that looks cheap per
list price can be the most expensive lane in a comparison.

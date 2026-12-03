# The agent CLI seam

The loop dispatches every judgment to an agent. **Which agent CLI runs that
agent is a seam**, and this document is its contract.

Three implementations ship, chosen with `--agent-cli` (section 9):

- `ClaudeCliDispatcher` (`claude -p`, the default): one `claude -p`
  subprocess per call.
- `CodexCliDispatcher` (`codex exec`): one `codex exec`
  subprocess per call.
- `OpenCodeCliDispatcher` (`opencode run`): one `opencode run`
  subprocess per call.

The adapters share role selection, prompt assembly, envelope parsing, repair, step recording and usage reporting. Each adapter supplies its own command, environment and transcript handling.

## 1. The protocol

[`dispatch/base.py`](../src/kiln_harness_tuner/dispatch/base.py) holds
`AgentDispatcher`: **one typed method per agent role**, plus `preflight`. There
is no `agent: str` parameter, no `payload: dict` and no switch statement
re-deriving what the type system already knew.

```python
class AgentDispatcher(Protocol):
    async def preflight(self) -> Usage: ...
    async def batch_plan(self, req: BatchPlanInput) -> AgentResult[TuningPlan]: ...
    async def describe_eval(
        self, req: DescribeEvalInput
    ) -> AgentResult[EvalDescription]: ...
    async def create_experiment_rc(
        self, req: RcBuildInput
    ) -> AgentResult[RcBuildResult]: ...
    async def analyze_experiment_results(
        self, req: AnalysisInput
    ) -> AgentResult[ExperimentResult]: ...
    async def promote_best(
        self, req: PromotionInput
    ) -> AgentResult[PromotionDecision]: ...
    async def probe(self, req: ProbeInput) -> AgentResult[ProbeResult]: ...
    async def report_writer(self, req: ReportInput) -> AgentResult[ReportMarkdown]: ...
    async def integrity_review(
        self, req: IntegrityReviewInput
    ) -> AgentResult[IntegrityReviewResult]: ...
    async def generality_review(
        self, req: GeneralityReviewInput
    ) -> AgentResult[GeneralityReviewResult]: ...
    async def baseline_review(
        self, req: BaselineReviewInput
    ) -> AgentResult[BaselineReviewResult]: ...
```

`preflight` runs once per run, before any paid work, and proves the agents'
Kiln lane end to end. It raises on failure. A broken lane must never start a
run.

**The import boundary.** `orchestrator.py` and `items.py` know
`AgentDispatcher` and nothing else. No module outside `dispatch/` imports
`ClaudeCliDispatcher` except `cli.py`, which constructs it — the composition
root. `tests/test_dispatch_boundary.py` asserts that the exception set is
exactly that one module, so the seam cannot erode by accident.

## 2. What a dispatcher receives

Three things, and they are the whole of an agent's context.

1. **The input model.** Code-assembled, per method, defined in
   [`schemas.py`](../src/kiln_harness_tuner/schemas.py). This is a deliberate design:
   the agent's whole passed context is its input model, so what a role can see
   is decided in code and reviewed like code.
2. **The target block.** `project_id` and `task_id`. (`project_path` stays
   on `TargetBlock` for the orchestrator's code, and is not in the prompt:
   the project tree is read-denied to every agent.) The working
   directory identifies nothing — it is a folder of the tuner's (section 7),
   not the project, and a project can hold many tasks — so the dispatcher
   injects the ids and no agent ever guesses them.

3. **Procedure and output schema.** Connected jobs discover their assigned local Kiln MCP role, read their procedure with `kiln_skill`, and use `call_kiln_api` for routes available to that role. The tuner supplies the job identity, project, task and split constraints. Integrity and generality reviewers receive their instructions and evidence in the prompt and run offline. The role enforces the permitted API operations and each adapter limits access to saved responses.

## 3. What a dispatcher must return

`AgentResult[T]`:

| Field | Meaning |
|---|---|
| `status` | `ok`, `failed_expected`, or `failed_infra` |
| `data` | the typed output, validated against the method's model |
| `error` | an `ErrorInfo` — infrastructure failures only, set by the dispatcher |
| `detail` | the agent's own prose, notably the *why* on a `failed_expected` |
| `usage` | tokens and cost across **every** attempt |
| `attempts` | how many dispatches the retry ladder spent on this result |

**`failed_expected` is a verdict, not a failure.** An agent that could
not reproduce an issue, an analyst judging an arm unsuccessful, a probe
answering `unclear` — each is a measured negative and is recorded normally. The
agent's own status passes through untouched. Only transport, parse and crash
failures become `failed_infra`.

`usage` and `attempts` sit together because they answer the same question: what
did this result cost. Callers must never re-derive `attempts` from `status` —
the ladder has two terminal cases that skip the retry.

### The envelope

`ClaudeCliDispatcher` imposes a text contract because a subprocess returns
text: the agent's **final message is exactly one fenced `json` block** of
`{"status": …, "data": …, "detail": …}`. The extractor requires the `json`
tag on the opening fence, so the closing fence of some other fenced block can
never open a candidate, and it refuses to fall back to an earlier complete
block when the final opener has no complete block after it — a result truncated
mid-JSON is a failure, not a reason to return a stale one.

**A different dispatcher does not have to use this mechanism.** The contract
is the typed return, not the fence. A dispatcher whose agent CLI has
structured output at the tool layer should use it, which removes the
`parse_failure` class entirely.

## 4. Error classes

`ErrorClass` in `schemas.py`. This union is the contract a second dispatcher
must satisfy: the loop routes on it, so a new literal is a change to the loop,
not to one dispatcher.

| Class | Produced by | What the loop does |
|---|---|---|
| `rate_limit` | a throttled provider | the backoff ladder |
| `timeout` | the per-call wall-clock cap | the ladder, with a resume for three roles (section 5) |
| `provider_error` | a provider failure, and — see below — a data-shape condition | the ladder |
| `agent_crash` | a non-zero exit, or a session that produced no envelope | the ladder |
| `parse_failure` | an unparseable or invalid final block | one in-session repair retry, then terminal |
| `quota_exhausted` | out of credits | **terminal.** Circuit-breaks the run to the code-rendered report |
| `auth` | a bad or missing credential | **terminal**, same path |

The last two are terminal by design. They are operator-actionable conditions
that no amount of retrying resolves, and riding them down the generic ladder
means a long silence and no report.

`provider_error` carries one honest mislabel: the union has no literal for a
**data-shape** condition — an eval with no direction flag, an unmappable score
type, a missing default eval config — so those are reported as
`provider_error`. It is a mislabel, not lost information, and
[limitations.md](limitations.md) names it.

## 5. The four hard cases

**A timeout.** The subprocess is killed and the result is
`failed_infra(timeout)`. Every dispatch runs under a per-role cap, and the cap
is what bounds a hang *inside* a wave. The run's time limit does not do that
job: it is checked at wave boundaries only, and a wave in flight at the limit
runs to its end. A per-role cap turns a
wedged session into one failed item the ladder can retry, minutes after it
wedged rather than hours.

For two roles — `create_experiment_rc` and `probe` — the
session is **resumed once** with a short cap and a finish-up instruction,
rather than re-run. Those are the roles that create Kiln artifacts as they go,
and a fresh retry duplicates every artifact the timed-out session had already
created. The instruction is explicit that the artifacts exist and are to be
reused.

*An agent CLI without resume*: re-run from scratch and accept the duplicates.
The loop still works; the cost is spend and litter.

**A non-zero exit.** Always `agent_crash`, and it rides the ladder. The message
is not read: a process that died returned no envelope, and taking a terminal
verdict from unvalidated stderr text is how a run ends on a phrase that happened
to match. The tail of stderr reaches the run log, bounded, so one wedged session
cannot bury the file — the diagnosis lives there, not in the class.

Message classification belongs to the **other** failure path: a session that
exits **zero** and returns a result marked `is_error`. There the agent CLI has
handed back a structured result, so `_classify_cli_error` reads it — a
recognisable quota or authentication wording becomes one of the two terminal
classes, a throttling wording becomes `rate_limit`, and everything else is
`provider_error` and rides the ladder. The distinction is a contract for a
second dispatcher: report a crash as a crash, and reserve the terminal classes
for what the provider actually said.

**A malformed result.** One repair retry **in the same session**, with the
validation errors handed back — cheaper and more likely to work than a fresh
session, which has to redo the work as well as the formatting. Then
`failed_infra(parse_failure)`, which is terminal: the ladder does not re-run a
session that produced a bad shape twice.

**A long verdict.** The analyzer's `memory_content` over its room
(`AnalysisInput.content_budget`) gets up to two turns **in the same
session** that ask for a shorter content. Only the new `memory_content` is
taken from a reply. A turn that fails ends the turns, and code clamps the
content on the write.

**A resumable session.** See the timeout case. Nothing else in the loop
resumes: a crashed *wave* is not resumed, and [limitations.md](limitations.md) says what
that costs.

## 6. Agent sessions

Connected jobs discover their assigned local Kiln MCP role, read their procedure with `kiln_skill`, and use `call_kiln_api` for routes available to that role. The tuner supplies the job identity, project, task and split constraints. Integrity and generality reviewers receive their instructions and evidence in the prompt and run offline. Each client runs with private settings and a working directory outside the project.

## 9. `--agent-cli`: choosing the CLI

The operator names the CLI the way they type it:

```
--agent-cli 'claude -p'
--agent-cli 'codex exec -m gpt-6.1-sol'
--agent-cli 'opencode run -m zai-coding-plan/glm-5.3-flash --variant high'
```

[`dispatch/agent_cli.py`](../src/kiln_harness_tuner/dispatch/agent_cli.py) splits the
text. The executable's name (`claude`, `codex` or `opencode`, a full path is
also accepted) selects the dispatcher. The one-shot token (`-p`, `exec`,
`run`) may be left out; the dispatcher adds it. Two options are taken out of
the text:

| Option | Becomes |
|---|---|
| the model: `--model`, or `-m` for Codex and OpenCode | the run-wide model. `--agent-model ROLE=MODEL` still overrides it per role. |
| the effort: `--effort` for Claude, `-c model_reasoning_effort=…` for Codex, `--variant` for OpenCode | the run-wide effort. `--agent-effort ROLE=EFFORT` still overrides it per role. |

The effort is `high` for every role unless the text or `--agent-effort` sets
another. The CLI's own setting is not used: Codex runs with
`--ignore-user-config`, so its `config.toml` is not read. For example:

```
--agent-cli 'claude -p --effort xhigh'
--agent-cli 'codex exec -m gpt-6.1-sol -c model_reasoning_effort=xhigh'
--agent-cli 'opencode run -m zai-coding-plan/glm-5.3-flash --variant max'
```

For Codex, `-c model_reasoning_effort=VALUE`, `--config model_reasoning_effort=VALUE`
and the `=` form of each are taken out of the text; a TOML-quoted value works
too. Other `-c` options go into every session's command.

A level the CLI does not have is handled like this:

| CLI | Levels | Another value |
|---|---|---|
| Claude | `low`, `medium`, `high`, `xhigh`, `max` | Refused at start-up, before any session, in `--agent-cli` and in `--agent-effort`. Claude Code itself would only print a warning and use its own default. |
| Codex | `low`, `medium`, `high`, `xhigh`, `max`, also `none` and `minimal`; some models take `ultra` | A name Codex does not know fails the start-up check with Codex's own message (HTTP 400, with the names it takes). Nothing else is spent. |
| OpenCode | the model's own variants | Ignored by OpenCode: the model runs at its own default. |

Every other option goes, unchanged, into every session's command. Do not
repeat an option the dispatcher sets itself (the output format, the MCP
config, the permissions): the CLI then sees it twice.

For Claude, the start refuses `--settings` in the text. Claude Code reads
only the last `--settings` of a command, and every session gets the run's
own settings file last, so your file would have no effect. Put the keys that
reach your model (`env`, `apiKeyHelper` and the others of section 7) in your
Claude Code `settings.json`: the run copies them.

With no model in the text, Claude keeps its pinned defaults (`opus`, and
`sonnet` for `generality_review`). Codex and OpenCode then pass no model
option, so the CLI's own default model is used. A model in the text replaces
Claude's per-role defaults too.

**Credentials are the CLI's.** The loop does not take an API key and does not
manage a sign-in. Secret-looking environment variables are still withheld
from every session (section 7), so a CLI that reads its key from one needs
that name in `KILN_HARNESS_TUNER_CHILD_ENV_KEEP`. The exception is the `env`
of your Claude Code `settings.json`: a Claude run copies it as it is, a
secret in it too (section 7).

## Client permissions

The Claude Code adapter supplies the selected Kiln role over HTTP with strict MCP configuration. It grants reads of the session scratch and the role's saved response files. The builder and probe can write in their scratch. The Codex and OpenCode adapters use the same endpoint, separate client settings and a private working directory. Local skills and user MCP servers are outside these sessions.

The preflight reads the procedures and asks the selected client to read its own instructions and call `GET /ping`. A missing role, unreadable procedure or failed connection stops startup. The tuner records tool use under the run's `job_evidence/` folder.

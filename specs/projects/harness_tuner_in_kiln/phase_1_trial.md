# Phase 1 workspace trial

The import brings standalone tuner `c90b1ae4ed905ee3bd9aad09980b01fc68dd36db` into Kiln at `bb66014ae1ac67b4b6b6f8c623e0ea2141325eb4`. The imported gateway baseline ships its own skill files. The opt-in candidate now reads the canonical Kiln skill, as recorded below.

## Import baseline through tuner PR #76

Kiln `350342a8838703c3b707db068c58661531a3986e` and standalone tuner `d410c12b99aabf77db0294cab74c6ca76fce58f7` are the comparison pair. The nine-file patch matches the standalone change. It updates experiment analysis, the handling and display of a veto without a reason, and the associated tests.

On macOS with Python 3.13.7, the tuner suite passed 5,221 tests with 3 skips. All 1,070 wheel resources matched the corresponding upstream Git blobs. The installed CLI and gateway smoke test passed with default and overridden state locations. The knowledge, lint, formatting and change-specific conventions checks passed. The direct tuner type check reported 122 diagnostics. The human-run demo remains open.

## Workspace type checking

Phase 1b removed the package-wide exclusion in commit `21bf0db0e`. Kiln’s type checker includes the tuner CLI, dispatchers, gateway, TUI and test support. The local tuner check passed with warnings treated as errors. Only the packaged agent resources retain a tuner-specific exclusion, for templates whose imports exist inside Kiln’s code-tool sandbox. The workspace still reports three warnings in the existing core eval code.

The full tuner suite passed 5,221 tests with 3 skips. Its installed wheel passed the packaging and gateway smoke test. The installer’s notice for renamed skills now uses the same output helper as its other messages.

## Baseline through tuner PR #75

The comparison through tuner PR #75 used Kiln `350342a8838703c3b707db068c58661531a3986e` and standalone tuner `b74027eae70e9b13135d2558b5fc0b6709f71a7e`. It includes the eight tuner PRs through #75 and Kiln's sub-agent usage rollup in #2077.

- The tuner suite passed 5,219 tests with 3 skips on macOS and Python 3.13.7. Kiln's 30 sub-agent usage tests passed. In a separate offline check, the tuner read the serialized result of a real Kiln adapter with a scripted model, in streaming and non-streaming mode. It recognized the rolled-up cost, withheld latency and withheld cost when the tool message’s usage field was removed to simulate a legacy result.
- All 62 gateway operations match in name, description and request schema. All ten ordered role allowlists match. All 428 agent files, 11 role templates, 631 demo resources and five example files have the standalone revision’s content.
- The built wheel and sdist passed the installed-package smoke test. All five commands installed. The real gateway completed preflight through a simulated Claude and Kiln in both state-directory configurations.
- A direct type check of the tuner source and supporting Python files, excluding test modules and packaged agent resources, reported 122 diagnostics. The human-run baseline remains open.
- The conventions gate on the refresh also reports inherited `env-access` in `dispatch/claude_cli.py:291,355`, `dispatch/codex_cli.py:230` and `dispatch/opencode_cli.py:183` under `src/kiln_harness_tuner/`. These lines discover user configuration and skills. Moving environment reads to the dispatch configuration boundary is separate from copying the upstream behavior.

## Initial import on macOS with Python 3.13.7

| Check | Result |
|---|---|
| Workspace install | A fresh locked workspace resolved Textual 8.2.8 and Rich 14.3.4. The tuner uses Kiln's workspace core. |
| Imported resources | Git blob IDs match the standalone revision for all 423 agent files, 11 role templates, 631 demo files and 5 example files. |
| Gateway contract | The two source trees return identical summaries and request schemas for all 61 operations and identical ordered tool lists for all 10 roles. |
| Tuner suite | Serial run of the imported suite passed 4,968 tests with 2 skips in 314 seconds. The final parallel run, including the 3 new workspace version and CLI output tests, passed 4,971 with 2 skips in 54 seconds. |
| Kiln test discovery | The root suite collected 26,904 tests and zero paths under the tuner. This check measured collection only. |
| Distribution | Built the source distribution and wheel. A clean tool install exposed all five commands. The smoke test checked 1,065 packaged resources and exercised the real stdio gateway against a fake Kiln with a fake Claude CLI, using both the default and overridden state directories. |
| Formatting and spelling | Workspace Ruff lint and format checks pass. The spelling check passes with the moderation posts and their copies in eval inputs excluded to preserve the original examples. |
| Type checking | Explicitly checking the moved package and non-test-module helpers with workspace dependencies produced 128 diagnostics. Phase 1b owns these and removes the temporary package exclusion. |

The first parallel run caught a backlog link into a standalone project excluded from the import. The backlog now names the original project path as text. The link check passes with the same assertion.

Running Kiln's Ruff rules on the selected standalone Python tree produced 34 RUF012, 20 RUF005, 19 RUF059, 10 RUF043, 9 RUF100, 3 RUF015, 2 TID251 and 2 RUF007 findings. The counts reflect this import revision.

## Integrated candidate on macOS

Tested the integrated candidate at `8e7698720` with Python 3.13.7, Claude Code 2.1.333, Codex 0.162.1 and OpenCode 1.19.3. The client trials used local scripted model responses.

| Entry point | Observed result |
|---|---|
| Tuner 1.2.1 sdist and wheel, installed outside the checkout | The package smoke verified 1,070 tracked resources, all five commands, local `uvx`, and paired comparison, technique stances and the detector registry from the installed Kiln wheels. The installed gateway recorded a successful preflight ping and the scripted CLI’s explicit zero token count with both default and overridden tuner state directories. |
| Installed Kiln skill tool | An MCP client in a fresh environment with locally built core, server, MCP and tuner wheels read ten job procedures, two offline review procedures, their 59 distinct direct references and all 101 optimization documents. It also read all 411 Markdown targets in the transfer manifest. All 34 recipe chapters were reachable from the skill entry point. The eight Python templates matched the donor bytes. |
| Installed tuner and three installed agent CLIs, using fixture MCP and model servers | All nine client/job cases passed. Each client read and used the assigned tools for baseline review and configuration building. Each ran integrity review with zero MCP calls. |
| Three installed CLIs using the real desktop and scripted models | Each client completed preflight, read its assigned procedure and task, received a refusal for a project-wide call, and lost access when the lease closed. All three passed in a combined 114-test run covering the desktop, operation mapping and comparison evidence. |
| Gateway and job-bound operation comparison | Commit `b9846d76e` added 58 paired fixture cases. All 96 tests in the paired comparison and desktop grant files passed together on the integrated checkout. The 96 passed again after the deterministic scorer fixture landed in `be23c87bc`. The server worktree’s wider targeted run passed 133 tests. After the historical retrieval changes in `2ab566c45`, the combined paired comparisons, job grant tests and real-desktop three-client fixture passed all 102 tests. Coverage spans 18 native operations, 42 private actions, two unconditional Python-tool refusals, and the separate install/export grants. Some operations are conditional on the job, assignment, data and owner grants. |

The full workspace gate passed at `8e7698720`. Its main Python suite recorded 13,323 passed and 13,908 skipped. The separate tuner suite recorded 5,255 passed, 6 skipped and 8 deselected. The 114-test run above explicitly enabled the installed-client desktop fixtures.

The two-mode observer records failed calls and token usage per dispatch. The candidate counts authenticated MCP requests at the tool protocol handler, including schema and tool-name errors. The gateway also counts typed operation and installer refusals. The installed CLI parsed and validated all six demo command lines below.

The candidate refuses creation and testing of model-authored Python tools and Python judges without confined execution. Its trust operation can confirm an existing owner grant. The candidate renders dataset examples from the job’s eligible training runs, verifies older frozen prompts, and withholds prompts without verifiable example provenance. Fresh subject retrieval checks held-out overlap. When a historical run's retrieval cannot be verified, the candidate withholds affected rows and traces. The shared chat MCP still permits an authorized generated-prompt read that may include repaired or highly rated held-out examples. Before shipping, check that path on the release build and carry the limitation into release notes if it persists. See the [operation mapping](components/job_operation_mapping.md), [client-specific setup](../../../app/harness-tuner/docs/agent-cli.md) and [MCP release guidance](../../../app/mcp/README.md).

## Six human-run demo comparisons

The integration branch includes Kiln main through `67166ab29` and standalone tuner main through `d410c12b`. The owner accepted deferring newly authored Python tools and judges for these comparisons. Use the existing owner-trusted moderation scorer. If a role proposes new Python, record how each run handles the proposal and whether this affects its final report. The cutover decision follows review of all three pairs.

The historical Claude Code pair finished on December 2–3, 2026 JST. Its candidate used a private connection. Re-run the candidate for all three clients after the shared-role migration. The Codex and OpenCode gateway comparisons remain pending. For each pair use the same integrated revision, fresh copies of the packaged Forum Moderation project, the same task, provider/model, guidance, budget, CLI settings and initial state. Start the local Kiln desktop with `make dev` from the Kiln repository. Substitute a model available through each client's sign-in. Run the commands from the Kiln workspace.

| Client | Gateway baseline | Kiln MCP candidate |
|---|---|---|
| Claude Code | `uv run harness-tuner --demo-project --agent-cli "claude -p --model MODEL" --agent-connection gateway` | `uv run harness-tuner --demo-project --agent-cli "claude -p --model MODEL" --agent-connection kiln-mcp` |
| Codex | `uv run harness-tuner --demo-project --agent-cli "codex exec -m MODEL" --agent-connection gateway` | `uv run harness-tuner --demo-project --agent-cli "codex exec -m MODEL" --agent-connection kiln-mcp` |
| OpenCode | `uv run harness-tuner --demo-project --agent-cli "opencode run -m PROVIDER/MODEL" --agent-connection gateway` | `uv run harness-tuner --demo-project --agent-cli "opencode run -m PROVIDER/MODEL" --agent-connection kiln-mcp` |

Keep both run folders for each client. Record the revision, CLI versions, commands, starting project/task IDs, configuration and model. Under the tuner state directory, retain `runs/<run_id>/agent_connection.json`, `runs/<run_id>/steps/`, `runs/<run_id>/wave_log.jsonl` and `runs/<run_id>/job_evidence/`. Collect copied CLI transcripts from `traces/<project_id>/<task_id>/<run_id>/` when available and the final report from `reports/kiln-harness-tuner-<run_id>.md`. The state directory is `KILN_HARNESS_TUNER_HOME` or, by default, `~/.kiln_ai/harness_tuner/`.

From the matching checkout, run `uv run python -m kiln_harness_tuner.comparison_evidence /absolute/path/to/run` for each run folder. Gateway and installer receipts are attributed to their individual dispatches. For an older gateway run missing the observer, repeat its baseline on the moved gateway using the same initial state and settings. For each role in each run, record failed calls and token usage, including observed zero counts. Mark an undispatched role separately. A missing failure or token count requires transcript evidence or a repeat. Older candidate receipts cannot confirm protocol-level failures.

Record the candidate's skill path, permitted call and result, refusals and artifact changes. Compare the two runs' decisions and reports, including empty or incomplete outcomes. The owner reviews all three pairs before switching the default. The launcher trial follows acceptance of the runtime. Publication and retirement of the old repository remain owner decisions.

### Claude Code results on the private job connection

These historical runs predate the shared-role dispatch. Their call counts and scores measure that revision. Verification of the standard four-role candidate uses fresh runs.

Both runs used revision `bd95580e2`, Claude Code 2.1.333 with Sonnet, and DeepSeek V4.1 Flash 1017 on OpenRouter. They started from run config `424242655065` with the same frozen train items, Quality objective, one-hour limit and $50 task-call ceiling. The validation scores below cover 217 items. Claude Code usage is separate from task spend.

| Measurement | Gateway | Kiln MCP |
|---|---:|---:|
| Run ID | `261202-2134` | `261203-0038` |
| Decision accuracy, start → promoted config | 77.4% → 93.5% | 80.2% → 92.6% |
| No wrongful removal, start → promoted config | 97.2% → 100% | 98.2% → 99.5% |
| Experiment waves / promotions | 3 / 2 | 6 / 4 |
| Elapsed | 26m 35s | 56m 05s |
| Task-model spend | $0.559 | $0.914 |
| Agent sessions / reported tokens | 46 / 15,414,240 | 81 / 22,153,656 |
| Failed tool calls | 5 | 68 |

The candidate read its role page through `kiln_skill` and called `GET /ping` through its job connection. Its transcripts show 39 refusals of server-side `jq_filter`, 16 HTTP 422 responses, 12 HTTP 403 responses and one other tool error. The candidate ledger records four promotions. The generated report's opening count of five includes one extra.

The two runs asked different moderation questions. On the gateway, the owner chose to leave overlapping violations unordered. On Kiln MCP, the owner chose to leave the personal-information wording unchanged when asked about naming someone in an accusation. The candidate never asked about overlap. Its final prompt (`735708853360`, config `231507575169`) stops at the first matching rule in a fixed order. That conflicts with the owner's earlier overlap decision. The different starting scores and policy inputs limit what this pair establishes about the effect of changing the connection. Carry the owner's policy into further matched trials and review the candidate's failed calls before cutover.

Both run folders contain the settings and per-job receipts. The Kiln MCP run folder also contains `claude_pair_evidence.json` with per-role failures and tokens, owner answers, report paths, and winning config IDs. Both reports are available under the tuner's `reports/` directory.

## Inherited conventions findings

The conventions gate flags 32 lines from the pinned import. The move decision preserves these until work on their owning modules. The paths below are relative to `app/harness-tuner/`.

| Rule | Locations | Follow-up when the module changes |
|---|---|---|
| bool-env | `src/kiln_harness_tuner/tui/opener.py:20,26` | Preserve the display and SSH presence checks when moving environment reads into configuration. |
| env-access | `src/kiln_harness_tuner/dispatch/claude_cli.py:315`, `src/kiln_harness_tuner/dispatch/codex_cli.py:375`, `src/kiln_harness_tuner/dispatch/opencode_cli.py:135`, `src/kiln_harness_tuner/logbook.py:53`, `src/kiln_harness_tuner/paths.py:78`, `src/kiln_harness_tuner/tui/closing.py:48`, `src/kiln_harness_tuner/tui/opener.py:20,26`, `src/kiln_harness_tuner/tui/theme.py:166`, `tests/packaging/fake_claude.py:66,110`, `tests/packaging/smoke_installed_wheel.py:258`, `tests/tui/ptyharness.py:68` | Route process-environment access through the configuration boundary, including subprocess test setup. |
| global-stmt | `src/kiln_harness_tuner/cli.py:1923`, `tests/tui/pty_app.py:104` | Pass the progress or test state through the caller. |
| history-comment | `src/kiln_harness_tuner/contract.py:109`, `src/kiln_harness_tuner/dispatch/codex_cli.py:85`, `src/kiln_harness_tuner/memory_schema.py:1777`, `src/kiln_harness_tuner/onboarding/questions.py:597,598`, `src/kiln_harness_tuner/orchestrator.py:870`, `src/kiln_harness_tuner/tie.py:58`, `src/kiln_harness_tuner/tui/app.py:200,308`, `src/kiln_harness_tuner/tui/model/state.py:453`, `src/kiln_harness_tuner/tui/model/words.py:234,316,413,741,808` | Describe the current behavior directly. |

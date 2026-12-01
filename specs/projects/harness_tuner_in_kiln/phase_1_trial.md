# Phase 1 workspace trial

The import brings standalone tuner `c90b1ae4ed905ee3bd9aad09980b01fc68dd36db` into Kiln at `bb66014ae1ac67b4b6b6f8c623e0ea2141325eb4`. The skill corpus still ships from the tuner package at this stage. Phase 4 will reconcile it with Kiln's canonical skill tree.

## Current baseline through tuner PR #76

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

## Open acceptance check

A person runs `uv run harness-tuner --demo-project` with a real Kiln instance and agent CLI, compares the stages and report sections with the standalone run, and retains the run folder for phase 6. The automated smoke test stops at the first simulated write to Kiln. The Python and OS matrix runs in CI.

## Inherited conventions findings

The conventions gate flags 32 lines from the pinned import. The move decision preserves these until work on their owning modules. The paths below are relative to `app/harness-tuner/`.

| Rule | Locations | Follow-up when the module changes |
|---|---|---|
| bool-env | `src/kiln_harness_tuner/tui/opener.py:20,26` | Preserve the display and SSH presence checks when moving environment reads into configuration. |
| env-access | `src/kiln_harness_tuner/dispatch/claude_cli.py:315`, `src/kiln_harness_tuner/dispatch/codex_cli.py:375`, `src/kiln_harness_tuner/dispatch/opencode_cli.py:135`, `src/kiln_harness_tuner/logbook.py:53`, `src/kiln_harness_tuner/paths.py:78`, `src/kiln_harness_tuner/tui/closing.py:48`, `src/kiln_harness_tuner/tui/opener.py:20,26`, `src/kiln_harness_tuner/tui/theme.py:166`, `tests/packaging/fake_claude.py:66,110`, `tests/packaging/smoke_installed_wheel.py:258`, `tests/tui/ptyharness.py:68` | Route process-environment access through the configuration boundary, including subprocess test setup. |
| global-stmt | `src/kiln_harness_tuner/cli.py:1923`, `tests/tui/pty_app.py:104` | Pass the progress or test state through the caller. |
| history-comment | `src/kiln_harness_tuner/contract.py:109`, `src/kiln_harness_tuner/dispatch/codex_cli.py:85`, `src/kiln_harness_tuner/memory_schema.py:1777`, `src/kiln_harness_tuner/onboarding/questions.py:597,598`, `src/kiln_harness_tuner/orchestrator.py:870`, `src/kiln_harness_tuner/tie.py:58`, `src/kiln_harness_tuner/tui/app.py:200,308`, `src/kiln_harness_tuner/tui/model/state.py:453`, `src/kiln_harness_tuner/tui/model/words.py:234,316,413,741,808` | Describe the current behavior directly. |

# Phase 1 workspace trial

The import brings standalone tuner `c90b1ae4ed905ee3bd9aad09980b01fc68dd36db` into Kiln at `bb66014ae1ac67b4b6b6f8c623e0ea2141325eb4`. The imported gateway baseline ships its own skill files. The opt-in candidate now reads the canonical Kiln skill, as recorded below.

## Import baseline through tuner PR #76

Kiln `350342a8838703c3b707db068c58661531a3986e` and standalone tuner `d410c12b99aabf77db0294cab74c6ca76fce58f7` are the comparison pair. The nine-file patch matches the standalone change. It updates experiment analysis, the handling and display of a veto without a reason, and the associated tests.

On macOS with Python 3.13.7, the tuner suite passed 5,221 tests with 3 skips. All 1,070 wheel resources matched the corresponding upstream Git blobs. The installed CLI and gateway smoke test passed with default and overridden state locations. The knowledge, lint, formatting and change-specific conventions checks passed. The direct tuner type check reported 122 diagnostics. This import check preceded the live comparisons below.

## Workspace type checking

Phase 1b removed the package-wide exclusion in commit `21bf0db0e`. Kiln’s type checker includes the tuner CLI, dispatchers, gateway, TUI and test support. The local tuner check passed with warnings treated as errors. Only the packaged agent resources retain a tuner-specific exclusion, for templates whose imports exist inside Kiln’s code-tool sandbox. The workspace still reports three warnings in the existing core eval code.

The full tuner suite passed 5,221 tests with 3 skips. Its installed wheel passed the packaging and gateway smoke test. The installer’s notice for renamed skills now uses the same output helper as its other messages.

## Baseline through tuner PR #75

The comparison through tuner PR #75 used Kiln `350342a8838703c3b707db068c58661531a3986e` and standalone tuner `b74027eae70e9b13135d2558b5fc0b6709f71a7e`. It includes the eight tuner PRs through #75 and Kiln's sub-agent usage rollup in #2077.

- The tuner suite passed 5,219 tests with 3 skips on macOS and Python 3.13.7. Kiln's 30 sub-agent usage tests passed. In a separate offline check, the tuner read the serialized result of a real Kiln adapter with a scripted model, in streaming and non-streaming mode. It recognized the rolled-up cost, withheld latency and withheld cost when the tool message’s usage field was removed to simulate a legacy result.
- All 62 gateway operations match in name, description and request schema. All ten ordered role allowlists match. All 428 agent files, 11 role templates, 631 demo resources and five example files have the standalone revision’s content.
- The built wheel and sdist passed the installed-package smoke test. All five commands installed. The real gateway completed preflight through a simulated Claude and Kiln in both state-directory configurations.
- A direct type check of the tuner source and supporting Python files, excluding test modules and packaged agent resources, reported 122 diagnostics. The live gateway baselines appear below.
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

## Moderation demo comparison protocol

The gateway baseline includes standalone tuner main through `d410c12b`. Each client runs against fresh copies of the packaged Forum Moderation project on the local Kiln desktop. Set the same task, subject model, policy guidance, budget, client settings and initial configuration within a pair. The owner accepted deferring newly authored Python tools and judges on the shared-role connection. Both modes can use the existing owner-trusted moderation scorer.

Start Kiln locally with `make dev`. The commands below show how to select a connection. The December trials used the client models and settings recorded with their results.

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

### December 3 Claude Code comparison on the four shared roles

The Sonnet pair and the separate Opus gateway run used Claude Code 2.1.333 with the existing subscription. The commands were `claude -p --model sonnet` (Sonnet 5.5 in both transcripts) and `claude -p --model claude-opus-5-5`. Each trial started from a fresh copy of task `424242783061`, run config `424242655065`, the same 252 frozen training items and the same 217 validation items. DeepSeek V4.1 Flash 1017 on OpenRouter was the subject model in all three runs.

The tuner used `--models keep --objective quality --budget-usd 5 --timeout-mins 60 --max-concurrent-evals 4 --max-concurrent-agents 4 --no-interaction`. New questions took their recorded defaults. All three runs received the same guidance.

> Improve the moderation decisions. Keep the output format. When several rules apply, the moderator may name any applicable rule. Leave the personal_info rule as written.

The final sentence generalized an earlier owner answer about an accusation that names a private person without contact information. The scorer requires a single stored rule for a removal. A valid choice under the supplied policy can therefore score as incorrect.

Each mode ran once. The measured starting scores varied despite identical starting configurations. The two gateways used `6b3539e85`. The shared-role run used `1b12b09a0`, which fixes native reads of saved training traces. These paid trials predate the native parent-config checks, model facts and skill bundle reads, memory events and training trace statistics in `16719d596`.

| Measurement | Sonnet gateway | Sonnet shared roles | Opus gateway |
|---|---:|---:|---:|
| Run ID | `261203-0940` | `261203-1022` | `261203-1044` |
| Fresh project ID | `241645361676` | `975590256437` | `245398931968` |
| Final run config ID | `247831433567` | `539701958526` | `239420478609` |
| Correct decisions, out of 217 | 166 → 192 | 168 → 181 | 172 → 187 |
| Decision accuracy | 76.5% → 88.5% | 77.4% → 83.4% | 79.3% → 86.2% |
| No wrongful removal, out of 217 | 212 → 215 | 212 → 212 | 212 → 212 |
| Waves / promotions | 5 / 2 | 3 / 1 | 2 / 1 |
| Time until report writing began | 40m 05s | 21m 00s | 27m 58s |
| Total elapsed | 42m 10s | 22m 17s | 29m 26s |
| Sessions / failed calls | 42 / 0 | 23 / 4 | 28 / 1 |
| Agent tokens | 18,329,390 | 9,023,662 | 15,119,922 |
| Reconciled task spend | $0.810932 | $0.279953 | $0.364204 |

The three runs stopped voluntarily and wrote reports. Their reconciled task-model spend totaled $1.455089. The two earlier runs on the historical revision cost approximately $1.473 combined. Claude Code’s reported agent tokens are separate from these task-model charges. Each isolated state directory contains the report at `reports/kiln-harness-tuner-<run>.md` and the per-job receipts at `runs/<run>/job_evidence/`.

The Sonnet gateway kept the saved system prompt and promoted changes that appended a scope note to the input. Sonnet on the shared roles promoted a saved-prompt edit clarifying forum scope. It kept the personal-information wording and left overlapping violations unordered. Across its 157 `call_kiln_api` calls, it hit two role refusals for the chat-only smell check and twice tried to run jq over a plain-text trace. Its 202 `kiln_skill` reads succeeded. The Opus gateway recorded one failed `memory_list` call. All three ran the trusted moderation scorer.

<details>
<summary>Claude dispatch receipts by job</summary>

Each cell shows sessions / failed tool calls / client-reported tokens. A dash means the job did not run.

| Job | Sonnet gateway | Sonnet shared roles | Opus gateway |
| --- | --- | --- | --- |
| analyze_experiment_results | 4 / 0 / 2,155,915 | 1 / 0 / 282,450 | 4 / 0 / 2,753,191 |
| baseline_review | 3 / 0 / 764,916 | 2 / 2 / 580,635 | 2 / 0 / 519,908 |
| batch_plan | 9 / 0 / 7,310,929 | 5 / 2 / 5,224,204 | 4 / 0 / 6,168,495 |
| create_experiment_rc | 11 / 0 / 6,749,506 | 5 / 0 / 2,601,108 | 6 / 0 / 4,364,706 |
| describe_eval | 1 / 0 / 177,226 | 1 / 0 / 62,152 | 1 / 0 / 132,083 |
| generality_review | 10 / 0 / 219,220 | 6 / 0 / 45,518 | 6 / 0 / 131,383 |
| integrity_review | 2 / 0 / 38,799 | 1 / 0 / 5,378 | 2 / 0 / 39,154 |
| preflight | 1 / 0 / 85,848 | 1 / 0 / 39,332 | 1 / 0 / 86,565 |
| promote_best | — | — | 1 / 0 / 276,897 |
| report_writer | 1 / 0 / 827,031 | 1 / 0 / 182,885 | 1 / 1 / 647,540 |

</details>

### Historical Opus results and changes in the original tuner

Three November one-hour runs of the standalone gateway with Opus 5.5 finished at 216, 213 and 214 correct decisions out of 217 (median 98.6%). Each promoted a broad rewrite that inferred definitions and rule precedence from training labels. The December Opus gateway run finished at 187/217 (86.2%). It started from the same moderation prompt, task model, scorer, frozen training set and validation set. It improved the definition of which garden topics fit the forum, then stopped below $0.37. It had used 28 minutes when report writing began.

Two changes merged in the original tuner after the November 19 run help explain the different experiments.

- In the December trials, the planner was told to target one failure pattern on one surface per fix. The successful November rewrites combined several changes. The December spam experiments each fixed all the training cases the planner named, but broke more other decisions than they fixed. Prediction grading records those outcomes. It does not veto a candidate. [Original tuner PR #62](https://github.com/Kiln-AI/kiln-harness-tuner/pull/62)
- The planner now carries unresolved owner questions forward and avoids experiments that would override the default answer. In December it explicitly set aside 11 overlapping-rule cases and five personal-information cases. The November owner input had only asked it to improve decisions and keep the output format. The December guidance allowed any applicable rule and carried the broader personal-information wording described above. The scorer still requires the single stored rule on removed posts. [Original tuner PR #68](https://github.com/Kiln-AI/kiln-harness-tuner/pull/68)

The November 19 planner used skill blob `31670009`, found at standalone revision `1855ace5`. It reserved a wildcard for the candidate with the largest plausible gain. Commit `7145cbd7` in #62 added the one-cause instruction alongside prediction grading. After the scored December trials, Kiln revised the planner guidance to permit a joint change with a shared mechanism and to keep unrelated fixes separate. [November 19 planner text](https://github.com/Kiln-AI/kiln-harness-tuner/blob/1855ace5ead9d9fee731ee62a4cdfbec26612844/src/kiln_harness_tuner/agent_files/skills/kiln-harness-tuner-batch-selection/SKILL.md#L494-L502) · [Change in #62](https://github.com/Kiln-AI/kiln-harness-tuner/commit/7145cbd74b85b885af687dce95b938991c32ab3b)

Six standalone Opus planner calls tested two synthetic cases once each against the December wording and two revisions. The December wording already produced a joint prompt-and-tool change in the linked case. Both the December and final wording kept two independent fixes separate in the other case. With the final wording the planner also proposed a wildcard that bundled an unrelated edit into the linked change. These calls used no tools or task model. The full run below measured the moderation score separately.

Two inherited instructions point in different directions when labels favor one interpretation of an unsettled rule. An earlier donor change told the planner to infer policy from expected outputs. #68 added that a higher training score cannot settle an open owner question. The shared-role Sonnet run fetched both pages and did try a broad ordered decision procedure. It fixed five training decisions and broke 15. Broad candidates remain possible with the newer planner. [Original tuner PR #16](https://github.com/Kiln-AI/kiln-harness-tuner/pull/16) · [Select evidence](../../../app/mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/recipes/select_evidence.md) · [Owner answers](../../../app/mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/recipes/issues.md#owner-answers)

The thin-evidence change also affected one decision. An off-topic candidate fixed five decisions and broke five, while improving the guard on two items. The old gate would have admitted it to analyzer review. The new gate left it unverified. Its validation outcome is unknown. Three other candidates stopped under a futility calculation that already existed by November 19. Their best possible net gains in training decisions were −3, 0 and 0. [Original tuner PR #61](https://github.com/Kiln-AI/kiln-harness-tuner/pull/61)

Of the December Opus winner’s 30 validation misses, seven removed the right post but named another rule. The other 23 chose the wrong action, including 11 missed spam cases, six missed personal-information cases, one missed harassment case and five wrongful removals. Even crediting all seven alternate rules would give 194/217 (89.4%). These held-out totals were checked after the run.

Another November gateway run (`261111-0007`) used the same starting prompt, scorer, data and original guidance, with a 30-minute allowance. It finished at 188/217 (86.6%) and passed over a validation result of 93.5% because the owner had not settled scope. That decision preceded both #62 and #68. The archive contains no standalone Opus run after #68 with the old guidance and matching settings to isolate those changes.

The planner and builders in the December Opus run invoked their installed tuner skills. There were 18 successful native skill invocations across the run, compared with 26 in the November 11 05:50 run (`261111-0550`) and 20 on November 19. The lower Opus score occurred on the gateway, which does not call `kiln_skill`. The shared-role Sonnet run separately recorded 202 successful `kiln_skill` calls, including the planning and building pages. Reading a role page did not guarantee that the builder read its assigned technique. Four Sonnet shared-role builds reported a technique ID. Only two builders fetched the matching page in their own session. The builder for the ordered decision procedure read 15 other pages and skipped `policy-as-step-by-step-procedures`. The experiment went on to lose ten net correct decisions after 168 training items. On November 19, the winning gateway planner and builder explicitly opened that technique file. The installed role skill did not automatically load it. The December gateway also skipped some technique pages, and one shared-role arm that skipped its page won. The transcripts establish an instruction-use gap, but cannot show what a particular candidate would have scored had it read the page. [Assigned technique](../../../app/mcp/kiln_mcp_server/skill/references/improving_agents/techniques/policy-as-step-by-step-procedures.md)

The runs establish which advice the agents could read and which experiments they tried. They do not isolate the effect of one PR, policy guidance or model sampling.

### Full Opus gateway run with the revised planner

Run `261203-1319` at Kiln `7aff71541` finished at **200/217 correct decisions (92.2%)**, with zero wrongful removals. The previous December Opus gateway run finished at 187/217, and the three one-hour November runs finished at 213–216/217. The new run started at 165/217, seven below the previous December start. These runs use fresh model outputs on the same examples.

The run used Claude Code with `claude-opus-5-5`, the gateway, DeepSeek V4.1 Flash 1017 on OpenRouter and a fresh project (`195790828721`). Its starting configuration, frozen training set, validation set, policy guidance, one-hour setting and $5 task budget matched run `261203-1044`. The archived gateway installs each contained 425 skill files. Only the batch-selection skill differed. The planner loaded its revised skill four times. The tuner runtime revision also changed, so this pair cannot isolate the effect of the wording.

| Configuration | Change | Correct decisions, out of 217 | No wrongful removal, out of 217 |
|---|---|---:|---:|
| `424242655065` | Original configuration | 165 | 209 |
| `237910421571` | Combined prompt changes for forum scope, spam and harassment | 188 | 217 |
| `268347543536` | Same prompt and model, thinking level changed from unset to explicitly `none` | 200 | 217 |

The first promotion fixed 39 validation decisions and broke 16 (+23 net). The second fixed 16 and broke four (+12 net). After two waves and two promotions, the planner stopped because it judged the remaining training failures too small to pursue or dependent on unresolved policy. The agent began its report at 23m 43s and finished at 25m 16s. The receipts recorded 28 agent sessions, 14,295,041 tokens, one failed gateway `memory_list` call and $0.444034 in reconciled task spend.

A separate installed-wheel check used a scripted Claude client with the real desktop MCP server. It read the canonical skill, completed an allowed ping and received a refusal for a project-list request with the gateway launcher unavailable. That check exercises the native connection. The scores above come from live gateway tuning. [Installed-wheel check](../../../app/harness-tuner/tests/packaging/smoke_installed_wheel.py)

### Replay of the November winners under the December rules

The archived training drives for all three November baselines and December run `261203-1319` contain the same recorded system and user messages, input-token counts and model settings on all 252 matched items. Baseline decision scores still differed on 9, 10 and 14 items respectively when each November run was paired with the December run. In the gateway import from standalone `d410c12b` to Kiln `7aff71541`, all 11 role templates match byte for byte. Of 428 tracked files under `agent_files/`, the intentional planner-skill edit is the only difference. The runtime also changed.

Two changes from the standalone tuner affect the six historical winners when replayed offline with the code at `7aff71541`.

| Change | Input replayed | Result |
|---|---|---|
| [Minimum evidence for promotion, PR #61](https://github.com/Kiln-AI/harness-tuner/pull/61) | The two saved validation comparison tables for the winners of each November run, with 217 paired items per score. | All three first-wave winners clear the minimum. The last promotion in each Nov 11 run gains two correct decisions and breaks none. The current gain rule marks both unverified. The Nov 19 final gain of 12 fixes and one break clears the minimum. |
| [Trace-copy and growth checks, PR #56](https://github.com/Kiln-AI/harness-tuner/pull/56) | The six saved parent/candidate prompt pairs, task instructions and each parent's 252 archived train traces. | One eight-word passage in the Nov 19 final prompt matches the subject model's output in a train trace that existed before build review. The present check would request a rebuild. The other five prompts have no trace-copy finding. All six are below the growth limit. |

These replays test individual rules on recorded evidence. The score of any alternative candidate or rebuild is unknown. The three first-wave configurations already reached 93.5%, 97.2% and 98.6% in November. Neither rule explains why those configurations were proposed.

In the December 92.2% run, the initial planner received all 40 baseline failures across two pages of failure cards, with expected outputs, a matching success for each and no clipped fields. It excluded 11 overlapping-rule and three personal-information cases under the guidance and owner-question defaults. After the first promotion, the reviewer also raised a question about an ambiguity in the tuner's own scope edit. The second wave tested model settings. The final validation result had seven correct removals with a different rule from the label and ten missed removals, seven of them labelled personal information. These are aggregate retrospective counts. Even crediting all seven different rules would raise the score only to 207/217. [Failure cards](https://github.com/Kiln-AI/harness-tuner/pull/60) · [Owner questions](https://github.com/Kiln-AI/harness-tuner/pull/68)

The wave-two inputs also differed in how attempts were counted. The Nov 19 planner saw three first-wave prompt attempts under three labels, with one attempt each. The December planner saw four under `prompt`. Its rejection history grouped two failed arms and one win under `prompt + add-the-missing-requirement`, with `dropped: false`. In its plan it cited the two failed prompt edits as a reason to screen model settings. The rule to try a different surface after two failed text edits already existed in November. The December run shows how the labels and failure history can influence that choice even after a prompt win. This was a planner decision.

### Fixed Opus gateway with the historical guidance

Run `261203-1356` used the November kickoff verbatim: “Improve the moderation decisions. Keep the output format.” Against the 200/217 December run, the tuner and server revision (`7aff71541`), Claude Code (2.1.333), Opus 5.5, DeepSeek V4.1 Flash 1017 via OpenRouter, demo seed, frozen train set, all 425 installed skill files and CLI options matched. The two runs used separate projects, state directories and ports, and sampled fresh outputs. November used Claude Code 2.1.286 and a $50 run cap. Both December runs used a $5 cap and a 60-minute allowance.

| Gateway run | Baseline | After wave 1 | Final correct decisions | Final no wrongful removal |
|---|---:|---:|---:|---:|
| Fixed planner, December guidance | 165/217 | 188/217 | 200/217 | 217/217 |
| Fixed planner, November guidance | 172/217 | 197/217 | 197/217 | 217/217 |

The numbered policy rewrite in the control fixed 36 validation decisions and broke 11. Without the December tie-rule instruction, the planner tested a precedence rule for harassment and spam. The initial review independently raised questions about personal information. After the first promotion it added a third question about the scope of the tuner's own garden-buildings rule. All three took the conservative default in this noninteractive run. The planner classified ten of its eleven remaining training failures as dependent on the questions. The Nov 19 planner, with ten training failures left after its first promotion, tried three further prompt changes.

The control instead screened model settings. Its higher-thinking candidate fixed four training decisions and broke three. The baseline repeat also gained one net correct decision. The candidate passed the code's minimum-evidence rule, but the analyzer cited the repeat, offsetting guard outcomes and slower tail latency in its veto. [Repeat-measurement change](https://github.com/Kiln-AI/harness-tuner/pull/64)

The control stopped voluntarily after two waves and wrote its report in 21m 39s total. There were 26 agent sessions, 10,651,176 recorded agent tokens, one failed tool call and $0.385650 in reconciled task spend. Of its 20 validation errors, 12 were missed removals and eight were removed under a different rule from the label. This run did not reproduce November's 213–216 correct. It shows that unanswered reviewer questions constrain the current planner even without the December policy sentences. A single run does not measure how many additional validation cases a different policy for those questions would recover.

### Interactive Opus gateway run with train-label hypotheses

Run `261203-1440` at `9d10c8264` promoted a configuration with **182/217 correct decisions (83.9%)**. Its best two measured alternatives scored 215 and 214 but neither was promoted. The preceding noninteractive control (`261203-1356`) promoted a configuration with 197/217 correct. Both used the November kickoff, the same starting configuration (`424242655065`), frozen training set, validation set, agent and subject models, one-hour allowance and $5 task budget. The new run used a fresh project (`275061179461`), `--use-train-labels-for-open-questions` and interactive answers.

| Configuration or run | Correct decisions, out of 217 | No wrongful removal, out of 217 |
|---|---:|---:|
| Noninteractive control, baseline → final | 172 → 197 | 214 → 217 |
| Interactive run, baseline → final (`241831047775`) | 173 → 182 | 213 → 216 |
| Held in wave 6 (`594384428640`) | 215 | 217 |
| Held in wave 6 (`157818103723`) | 214 | 217 |

The operator answered two first-wave questions in the terminal. For this demo, the operator treated someone sharing their own private contact information as a violation, based on six contact invitations and four first-person address cases in the frozen training data. For an accusation naming a private individual without contact details, the operator relayed the owner’s earlier instruction to keep the rule as written. Other name-only situations stayed open. The November kickoff omitted the owner’s earlier decision allowing any applicable rule when violations overlap. Overlap became a formal question in wave 5, after the terminal’s reply window.

All seven planning requests carried the opt-in and both first-wave answers. All seven planners received that context and opened the batch-selection skill. The tuner tested alternatives on topic scope and rule precedence. The promoted wave-4 prompt changed spam, harassment and personal-information instructions and retained the original off-topic rule. Both held wave-6 prompts imposed first-match ordering and excluded turf or shed repair and cannabis. The final promotion review explicitly cited unresolved forum scope. On the trial revision the promotion reviewer received the startup guidance but lacked the opt-in flag and the live answers as explicit inputs.

The trial generated a report after six experiment waves and one promotion. The last admitted wave completed after the soft limit. The report was written 66m 59s after the run-start event. The CLI wrapper finished in 69m 30s. There were 87 agent sessions, 42,969,276 reported tokens, eight failed tool reads and $0.95236308 in reconciled task spend.

The two held scores fall within the November range of 213–216. They were selected from candidates tested repeatedly on the same validation set. They do not establish a promoted policy or independent test accuracy. The interactive run changed the flag, policy inputs and runtime revision, and sampled fresh model outputs. Follow-up `af030d112` passes the opt-in, owner answers and the candidate’s declared hypotheses to promotion review. Automated tests verify that handoff. This paid run used the earlier revision. [Promotion follow-up](https://github.com/Kiln-AI/Kiln/commit/af030d112ebc686314d6ac0ffe5775fc50299366)

## Native tool creation smoke trials

On December 3, two independent `harness-tuner` CLI runs each created a tool, attached it to a candidate, and used it on a stored training example. Both builders read the workflow instructions through `kiln_skill` on the `tuner_build` MCP role. They returned typed workflow requests and used `call_kiln_api` for run configurations and train drives. Operators supplied the seed projects and acceptance criteria. The tuner built all candidate configurations and tools.

Both disposable projects started with an empty tool list and 14 training, eight validation and two test examples. Each run used subscription `claude -p` (Claude Code 2.1.333, observed `claude-opus-5-5`), a DeepSeek V4.1 Flash 1017 subject on OpenRouter, a $1 task-call cap and a ten-minute soft limit. Both local run IDs were `261203-1848`. The projects and state directories were separate. The frozen cutover source used base `6ef503ddf` with source-manifest SHA-256 `2684b0a40854424d455e4eb7097c7eae715e94025e4f36cfe583d12d53f88185`. These trials establish whether the requested tools work. The two synthetic tasks have different scoring problems.

| Trial | Evidence from the native build and stored training trace | Outcome |
|---|---|---|
| Handbook retrieval, project `210273963497` | `build_retrieval` created `search_guild_badge_handbook` (RAG `318833358132`). It indexed all three chunks of three independently authored, pre-extracted handbooks using OpenRouter Text Embedding 3 Small and LanceDB hybrid search. The index reported zero errors. Candidate `169598574887` attached the tool. On training item `282041984464`, run `872175977507` retrieved the relevant Reed Guild handbook and returned its prescribed disposition. | The measured candidate called the tool on 14/14 training rows. It was promoted and stopped after the requested experiment. The report took 10m 35s from run start. |
| Published-revision delegation, project `237816778747` | `build_sub_agent` created `resolve_published_revision` (tool `142754470594`, child task `286109314240`, pinned DeepSeek configuration `168426864022`). Candidate `299707550296` attached it. On training item `173038361414`, parent run `190197959964` called saved child run `411059301277` and moderated the returned published text. A later probe independently read another complete parent trace through Kiln MCP. | The candidate called the child on 14/14 measured drives. The baseline already answered all 14 correctly, and the improvement gate stopped the candidate after four judged rows. The admitted wave finished at the soft timeout. The report took 12m 56s from run start. |

Both runs initially tried strict JSON Schema output. The first child was attached but went unused on all 14 drives. Some retrieval drives also returned invalid structured output. In the same CLI invocations, the tuners tried `json_instructions`, which produced the verified tool calls. Both CLIs wrote ordinary reports and exited successfully.

Kiln reconciled **$0.075385434** in retrieval task-model calls and **$0.013855266** in delegation task-model calls. The combined **$0.089240700** excludes embedding charges, which Kiln did not report. The RAG receipt recorded 1,091 bytes submitted for index embedding. Subscription-agent usage was 3,883,254 and 6,067,023 reported tokens, respectively. Those are usage counts, with no per-run subscription charge measured.

### Opt-in Python checksum tool

Run `261203-1933` created a Python task tool and called it on **all four judged training examples**. Project `315284353495` started with an empty tool registry, 14 training, eight validation and two test examples, and Kiln’s existing trusted pass/fail scorer. The task was to validate a 19-digit parcel reference using a weighted checksum. The dataset and scorer hashes matched before and after the run.

The CLI recorded `--allow-new-python-tools` and displayed the disclosure that authored code executes as the local account, can access files, credentials and the network, and remains executable once saved. The builder read the Python-tool recipe with `kiln_skill` and requested `build_python_tool`. It wrote `verify_parcel_reference` and supplied its own sample with an incorrect final digit. Kiln’s normal local Python worker computed 7, compared it with the supplied 0, matched the expected result and saved `kiln_tool::code::244739270170` in the project registry. The tool used only the Python standard library. Its nested-tool allowlist was empty. The authored source and saved `tool.py` matched byte for byte (SHA-256 `b1d9fa3da8d742d828fe5d57b9d5c064dc3deb6c2fab2251169d744791557ea8`). Docker was outside this execution path.

Candidate `223104319761` attached the saved tool and retained the baseline’s DeepSeek V4.1 Flash 1017, OpenRouter provider and `json_instructions` mode. On training item `451010481246`, scored task run `229816215253` called the tool, received matching digits of 3 and kept the reference. On item `106609359913`, run `174762354465` received expected digit 8 and supplied digit 7, and rejected the reference. The baseline already scored 14/14 on training. The candidate scored 4/4 before the improvement gate stopped measurement. The tuner stopped after the requested experiment and retained the baseline.

The trial used subscription Claude Code 2.1.333 (`claude-opus-5-5`), a $1 task-call cap and a ten-minute soft limit. It wrote its normal report in **5m 08s** and exited successfully. Kiln reconciled **$0.007076616** in task-model calls. The seven agent sessions reported 2,072,244 tokens. The frozen source snapshot used base `6ef503ddf` and manifest SHA-256 `4e723cbb5b9ab2adf142e16a21deaa1382937e6a9ba3e62703f2fc4e38fb4e16`.

## December 4 native Opus moderation comparison

Both native runs used Claude Code 2.1.286, Opus 5.5 for tuning and Sonnet 5.5 for generality review. The task model was DeepSeek V4.1 Flash 1017 on OpenRouter. Each run started from configuration `424242655065` with the same 252 training and 217 validation items, a 60-minute limit and the instruction “Improve the moderation decisions. Keep the output format.”

| Revision and run | Starting correct | Saved winner correct | Wrongful removals by winner | Highest measured correct |
| --- | ---: | ---: | ---: | ---: |
| November standalone, `261111-0550` | 171 | 216 | 0 | 216 |
| November standalone, `261111-2353` | 170 | 213 | 0 | 213 |
| November standalone, `261119-2308` | 167 | 214 | 0 | 214 |
| [Earlier native default](https://github.com/Kiln-AI/Kiln/commit/898eaabd2d6e236a3396571b5a107e329ca64008), `261204-0204` | 166 | 192 | 0 | 198 |
| [Train-label inference by default](https://github.com/Kiln-AI/Kiln/commit/fe96c47acea104149ca03ffebd518b8fda1a8bef), `261204-0954` | 169 | 215 | 1 | 216 |

In the earlier native run, the planner set aside 13 of its remaining 17 training failures as unanswered policy questions. An alternative fixed ten validation decisions and broke four relative to the saved winner. The gate retained the incumbent. In the revised run, the first wave tested four policy hypotheses derived from training labels in a single candidate. It fixed 48 validation decisions and broke two. The saved winner was `221573271156`. Wave 2 measured 216 correct and zero wrongful removals for `262571898575`. Only one paired case changed on each score, so the tuner retained the first-wave winner.

The revised run completed three waves in 32m 57s. Kiln recorded $0.35424 in task and evaluation calls. This excludes Claude subscription usage. The saved winner reached the historical accuracy range with one additional wrongful removal. The runs sampled fresh outputs and changed both the policy default and the tuning logic. They cannot identify the effect of either change alone.

## Inherited conventions findings

The conventions gate flags 32 lines from the pinned import. The move decision preserves these until work on their owning modules. The paths below are relative to `app/harness-tuner/`.

| Rule | Locations | Follow-up when the module changes |
|---|---|---|
| bool-env | `src/kiln_harness_tuner/tui/opener.py:20,26` | Preserve the display and SSH presence checks when moving environment reads into configuration. |
| env-access | `src/kiln_harness_tuner/dispatch/claude_cli.py:315`, `src/kiln_harness_tuner/dispatch/codex_cli.py:375`, `src/kiln_harness_tuner/dispatch/opencode_cli.py:135`, `src/kiln_harness_tuner/logbook.py:53`, `src/kiln_harness_tuner/paths.py:78`, `src/kiln_harness_tuner/tui/closing.py:48`, `src/kiln_harness_tuner/tui/opener.py:20,26`, `src/kiln_harness_tuner/tui/theme.py:166`, `tests/packaging/fake_claude.py:66,110`, `tests/packaging/smoke_installed_wheel.py:258`, `tests/tui/ptyharness.py:68` | Route process-environment access through the configuration boundary, including subprocess test setup. |
| global-stmt | `src/kiln_harness_tuner/cli.py:1923`, `tests/tui/pty_app.py:104` | Pass the progress or test state through the caller. |
| history-comment | `src/kiln_harness_tuner/contract.py:109`, `src/kiln_harness_tuner/dispatch/codex_cli.py:85`, `src/kiln_harness_tuner/memory_schema.py:1777`, `src/kiln_harness_tuner/onboarding/questions.py:597,598`, `src/kiln_harness_tuner/orchestrator.py:870`, `src/kiln_harness_tuner/tie.py:58`, `src/kiln_harness_tuner/tui/app.py:200,308`, `src/kiln_harness_tuner/tui/model/state.py:453`, `src/kiln_harness_tuner/tui/model/words.py:234,316,413,741,808` | Describe the current behavior directly. |

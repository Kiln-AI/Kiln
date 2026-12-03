---
status: draft
---

# Implementation plan

The stages below record the migration sequence. The gateway served the historical comparison and has been retired. See the [cutover record](phase_5_coherence_record.md) for current evidence and release acceptance.

| Phase | Deliverable | Acceptance |
|---|---|---|
| 1. Move | Import the recorded tuner tree, tests, gateway, CLI and package assets into the Kiln workspace. | Compare with the standalone checkout at the same SHA. Run the full tuner suite, install its wheel and capture the human-run gateway baselines. |
| 1b. Type check | Resolve the workspace type diagnostics in a separate commit. | The suite passes with the same assertions and the whole-package exemption is gone. |
| 2. Kiln APIs | Implement the measurement and skill APIs, split-aware summaries, configuration detectors, train-item runs and trace text. | Compare shared arithmetic and static detections with current tuner fixtures. Cover rating and binary evidence counts, unknown inputs, and legacy results. |
| 3. Kiln MCP roles | Add the API guard, route declarations, split-aware handlers, memory tags and role-specific saved files. | Exercise REST and MCP. Test the default chat workflow, RAG withholding, and aggregate validation scores. Check stored-example prompt generation and record any remaining exposure in the release notes before shipping. |
| 4. Skills and role-bound dispatch | Merge the pinned knowledge and procedures into Kiln. Configure each tuner job to read its procedure with `kiln_skill` and use its permitted operations through Kiln MCP. Retain the gateway for comparison. | Every source file has a destination. Preserve existing Kiln guidance. On Claude Code, Codex and OpenCode verify skill reads, allowed calls, refusals and sandbox confinement. |
| 5. Coherence | Exercise installed skills and native role examples, trusted loaders, and behavior across the 62 baseline operations. | Run the skill checks and four-role allow/deny tests. Document unavailable experimental capabilities. |
| 6. Proof and cutover | A person runs the gateway baseline and Kiln MCP candidate demos on Claude Code, Codex and OpenCode. Record failed calls and token usage per role in each run, decisions, reports and differences for owner review. | Missing real CLI evidence holds cutover. Once automated parity and human acceptance pass, switch the default, retire the gateway and local loop skill delivery, and repeat the installed smoke with the old path absent. |
| 7. Launcher | Trial the launcher options from a clean install of the accepted runtime. | Read a procedure over Kiln MCP, exercise the hooks and finish a demo. The owner handles publication and retirement of the old repository separately. |

The Phase 2 API implementation is complete. Kiln’s `mcnemar_paired` API handles large sets of discordant pairs. All four score-summary routes accept `split=train|val|test` and default to test. Scores and coverage use the selected split. A missing split omits the eval from a task-wide summary, while the single-judge route reports the missing split. The statistics API now reports the fewest wins needed to detect an improvement on paired pass/fail or rating scores. Its thresholds matched the moved tuner across 2,310 combinations of sample size, room to improve, confidence and score type. The shared measurement package folds replicate scores per item and feeds two read-only routes. Detectability uses stored train scores and validation split size. Paired comparison returns aggregate evidence for a candidate and baseline on one split. The configuration smell check reports seven measured conditions with their reference limits and identifies unread tools and skills. The five trace-dependent checks stay in the tuner. The skill bundle routes create a skill from a validated folder, list its files and read one file as text. Run trace text is available through the API. Eval jobs can run items without a judge, and both run lists accept `exclude_eval_sets` to omit runs from selected eval splits.

The canonical Kiln skill includes all 101 optimization knowledge IDs from the pinned tuner (10 levers, 41 techniques, 28 playbooks and 22 smells). It serves nine connected procedures through four profiles and two offline reviews. The CLI selects the profile before launching the agent. Representative calls from the role pages exercise the documented native REST contract.

The [operation mapping](components/job_operation_mapping.md) covers the 62 former gateway operations and both installer operations. The tuner uses fixed evals and existing scorers. Tuner builders and probes can author new Python task tools on local Kiln. The [trial log](phase_1_trial.md) records the historical controls and two real native tool smokes. The [launcher record](phase_7_launcher.md) tracks clean-install and release checks. Publication remains an owner action.

Implementation detail lives in [move and packaging](components/move_and_packaging.md), [Kiln APIs](components/kiln_apis.md), [roles](components/roles.md), and [gateway and shared skills](components/gateway_and_shared_skills.md).

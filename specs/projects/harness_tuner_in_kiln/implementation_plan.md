---
status: draft
---

# Implementation plan

The spec uses phases 1, 1b and 2–7 throughout. The phase 1 workspace import has passed its local automated checks. Phase 1b is complete. The human-run phase 1 demo comparison is still open. See the [phase 1 trial](phase_1_trial.md) for the baseline. The two release points both run the tuner through its existing gateway.

| Phase | Deliverable | Acceptance |
|---|---|---|
| 1. Move | Import the recorded tuner tree, tests, gateway, CLI and package assets into the Kiln workspace. | Compare with the standalone checkout at the same SHA. Run the full tuner suite, install its wheel and capture one human-run gateway demo as the baseline. |
| 1b. Type check | Resolve the workspace type diagnostics in a separate commit. | The suite passes with the same assertions and the whole-package exemption is gone. |
| 2. Kiln APIs | Implement the measurement and skill APIs, split-aware summaries, configuration detectors, train-item runs and trace text. | Compare shared arithmetic and static detections with current tuner fixtures. Cover rating and binary evidence counts, unknown inputs, and legacy results. |
| 3. Kiln MCP roles | Add the API guard, route declarations, split-aware handlers, memory tags and role-specific saved files. | Exercise REST and MCP. Test the default chat workflow, RAG withholding, and aggregate validation scores. Check stored-example prompt generation and record any remaining exposure in the release notes before shipping. |
| 4. Canonical skills | Merge the pinned knowledge trees and procedures into Kiln's skill layout. Derive the local tuner install from those resources. | Every source file has a destination. Existing Kiln-only content survives. All three CLI layouts find their role files, and the gateway still presents the same per-job tools. |
| 5. Coherence | Validate the installed corpus, cross-references, CLI resources and public docs from a clean build. | Run Kiln skill checks, tuner knowledge checks, the operation/role comparison and the behavior fixtures in the component spec. |
| 6. Proof | Exercise the integrated tuner with its gateway and Kiln chat through its own MCP server. | Compare with phase 1 by workflow and recorded decisions. Present the evidence and any differences for owner review before merging phases 4–6. |
| 7. Launcher | Trial the supported packaging options and publish the selected launcher after acceptance. | From the installed release, start the gateway, hooks and installer and finish a real demo. The owner handles publication and retirement of the old repository. |

Phase 2 now covers the statistics and aggregate measurement routes. Kiln’s `mcnemar_paired` API handles large sets of discordant pairs. All four score-summary routes accept `split=train|val|test` and default to test. Scores and coverage use the selected split. A missing split omits the eval from a task-wide summary, while the single-judge route reports the missing split. The statistics API now reports the fewest wins needed to detect an improvement on paired pass/fail or rating scores. Its thresholds matched the moved tuner across 2,310 combinations of sample size, room to improve, confidence and score type. The shared measurement package folds replicate scores per item and feeds two read-only routes. Detectability uses stored train scores and validation split size. Paired comparison returns aggregate evidence for a candidate and baseline on one split. The configuration smell check reports seven measured conditions with their reference limits and identifies unread tools and skills. The five trace-dependent checks stay in the tuner. Skill bundle routes, trace text, unjudged runs and run-list split filters are still open.

**Release A** follows phases 1–3. The moved tuner runs with its original skills. The API and role work can proceed alongside the move, with phase 2's aggregate routes available when phase 3 ships.

**Release B** adds the centralized skills after phases 4–6 pass together. A failed comparison holds the skill integration for correction. The gateway remains part of both releases and of the launcher trial.

Implementation detail lives in [move and packaging](components/move_and_packaging.md), [Kiln APIs](components/kiln_apis.md), [roles](components/roles.md), and [gateway and shared skills](components/gateway_and_shared_skills.md).

---
status: draft
---

# Harness Tuner in Kiln

Bring Harness Tuner, its tests and its optimization knowledge into Kiln. The shipped tuner will run its agents against Kiln’s role-scoped MCP server. Each agent reads its role procedure and references through `kiln_skill` and uses `call_kiln_api` for permitted actions. Trusted Python orchestration continues to read Kiln over REST and to apply the tuning method.

The initial comparison used Kiln `350342a88` and Harness Tuner `d410c12b`. The gateway, local skill installer and experimental eval builder have since been retired. All three client adapters launch on their assigned Kiln MCP profile. The [cutover record](phase_5_coherence_record.md) describes the current behavior and [release status](phase_7_launcher.md). [Original design](https://github.com/Kiln-AI/Kiln/blob/ce20046f833f53ec3d067a0418acbdc7a52a8e4e/specs/projects/harness_tuner_in_kiln/functional_spec.md#L311-L316)

## What moves

Kiln already publishes four kinds of knowledge through its skill. A **lever** describes a part of a harness and how to change it. A **technique** describes an optimization, when to try it and how to check the result. A **playbook** orders possible interventions for a problem or goal. A **smell** describes evidence of a possible design problem and links to ways to confirm and address it. For example, a large tool list can point to the technique of consolidating tools, which uses the tool configuration and may require a new tool. A smell document can have a detector. Many smells require judgment. Both indexes are already available to agents via Kiln’s skill. [Kiln skill entry point](../../../app/mcp/kiln_mcp_server/skill/SKILL.md) · [Lever index](../../../app/mcp/kiln_mcp_server/skill/references/levers/index.md) · [Optimization index](../../../app/mcp/kiln_mcp_server/skill/references/improving_agents/index.md)

Merge the two collections by kind and ID. Import missing knowledge, reconcile different text under the same ID, retain existing Kiln guidance, and regenerate the indexes. Shared Kiln feature instructions, chat procedures and tuner job procedures each have their own place. An agent’s prompt gives the path of its Kiln role file. Both chat and tuning agents can use the shared feature guides. The launcher assigns a shared Kiln profile in the CLI configuration and supplies the job-specific procedure and inputs. The [knowledge and gateway component](components/gateway_and_shared_skills.md) specifies the split, the inventory at the pinned commits and the comparison used to prove the move.

## Stages and release points

References below to a runnable gateway describe the historical comparison revisions.

1. Import the tuner into `app/harness-tuner/` in one commit. Run its suite, packaging smoke and demo through the existing gateway. Address the workspace type check in a separate behavior-preserving commit (phase 1b).
2. Provide Kiln REST APIs for measurement, configuration checks, skill bundles and readable traces. Share pure calculations where both callers give equivalent results.
3. Introduce API-enforced roles for connections to Kiln's MCP server. A default chat can inspect training examples and aggregate validation results. It cannot read held-out examples or test scores. Direct REST without a role retains its existing behavior. Ship these roles and their documentation independently of the tuner's skills.
4. Merge the complete skill inventory. Add Kiln MCP dispatch for the supported CLIs, with shared role permissions and a CLI sandbox. Keep the gateway path available for the comparison.
5. Verify the knowledge, the role files read through real MCP calls, the packaged trusted Python loader, and equivalent outcomes and refusals for every job.
6. A person runs the gateway baseline and the Kiln MCP candidate on the same demo on all three supported CLIs, recording failed calls and tokens per role. After automated tests and the human review pass, switch the default and remove the superseded gateway and copied loop skills. A failed comparison leaves release A usable.
7. Trial the launcher from a clean install. The owner handles PyPI publication and retirement of the standalone repository separately.

The tuning method, including split isolation, owner input and promotion rules, is part of what the move must preserve. Native Windows support and a tuner GUI remain in the [backlog](backlog.md). See the [functional spec](functional_spec.md), [architecture](architecture.md) and [implementation plan](implementation_plan.md).

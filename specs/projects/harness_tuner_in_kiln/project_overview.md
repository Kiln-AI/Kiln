---
status: draft
---

# Harness Tuner in Kiln

Bring Harness Tuner, its tests and its optimization knowledge into the Kiln repository. Ship the tuner with Kiln. Its agents continue to use the tuner's typed MCP gateway. A chat client continues to use Kiln's MCP server. Both should learn from one maintained collection of skills, even though their tools and jobs differ.

The implementation baseline is Kiln `bb66014ae` and Harness Tuner `c90b1ae4`. Record the exact revisions used for the move. If upstream advances, reconcile the intervening changes before importing. This project supersedes the proposed gateway switch in the earlier switchover design.

## What moves

Kiln already publishes four kinds of knowledge through its skill. A **lever** describes a part of a harness and how to change it. A **technique** describes an optimization, when to try it and how to check the result. A **playbook** orders possible interventions for a problem or goal. A **smell** describes evidence of a possible design problem and links to ways to confirm and address it. For example, a large tool list can point to the technique of consolidating tools, which uses the tool configuration and may require a new tool. A smell document can have a detector. Many smells require judgment. Both indexes are already available to agents via Kiln’s skill. [Kiln skill entry point](../../../app/mcp/kiln_mcp_server/skill/SKILL.md) · [Lever index](../../../app/mcp/kiln_mcp_server/skill/references/levers/index.md) · [Optimization index](../../../app/mcp/kiln_mcp_server/skill/references/improving_agents/index.md)

Merge the two collections by kind and ID. Import missing knowledge, reconcile different text under the same ID, retain existing Kiln guidance, and regenerate the indexes. Shared Kiln feature instructions, chat procedures and tuner job procedures each have their own place. Loop agents get a local, versioned installation derived from the canonical skill. Gateway operation names, allowed calls, prompts, and CLI configuration stay specific to the tuner. The [knowledge and gateway component](components/gateway_and_shared_skills.md) specifies the split, the inventory at the pinned commits and the comparison used to prove the move.

## Stages and release points

1. Import the tuner into `app/harness-tuner/` in one commit. Run its suite, packaging smoke and demo through the existing gateway. Address the workspace type check in a separate behavior-preserving commit (phase 1b).
2. Provide Kiln REST APIs for measurement, configuration checks, skill bundles and readable traces. Share pure calculations where both callers give equivalent results.
3. Introduce API-enforced roles for connections to Kiln's MCP server. A default chat can inspect training examples and aggregate validation results. It cannot read held-out examples or test scores. Direct REST without a role retains its existing behavior. Ship these roles and their documentation independently of the tuner's skills.
4. Centralize the skills and knowledge. Keep the tuner's gateway, job-specific permissions, skill installer, local trace files and trusted Python loop operational throughout.
5. Check the complete content inventory, links, generated indexes, tool schemas, calculations and packaged resources.
6. Compare the integrated tuner with the pinned standalone tuner, using the gateway in both. Merge the skill integration after automated parity checks and human demo runs pass. The earlier release point remains usable if this stage needs more work.
7. Trial the release mechanism. The PyPI package `harness-tuner` becomes a launcher for the Kiln release. The release must support the gateway subprocesses and their assets on the tuner's supported platforms.

Replacing the gateway, a Kiln GUI for the tuner and native Windows support are outside this project. The tuning method, including evaluation splits, owner input and promotion rules, is part of what the move must preserve. See the [functional spec](functional_spec.md), [architecture](architecture.md) and [implementation plan](implementation_plan.md).

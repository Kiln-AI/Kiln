---
status: draft
---

# Gateway and shared skills

The historical phases include the gateway baseline. The [cutover record](../phase_5_coherence_record.md) covers the current runtime, parity decisions and release evidence.

The starting point is a tuner agent using its job's stdio gateway and copied CLI skills. The destination is a tuner agent reading canonical guidance through `kiln_skill` and acting through `call_kiln_api` on Kiln’s role-specific MCP connection. Trusted orchestration continues to fetch data over REST, import shared calculations and make promotion decisions. Keep the starting path runnable during the comparison. Retire it after phase 6.

In shared-role mode the trusted loop reads every page of `GET /api/model_info/models`
and the provider list from the configured Kiln server. Guided restrictions reuse those
facts at startup. An unavailable source, failed page or incomplete list prevents applying
a restriction that needs the missing information. `--no-model-catalog` disables the
loop's model facts. The historical gateway comparison used public downloads and saved a per-run snapshot.

For generality, integrity and reference checks, the shared-role loop reads the project
skill list, skill metadata, bundle manifest and text files through Kiln REST. This
includes the skills attached to a nested agent. A failed read marks the affected text
unreadable. Both connections omit binary assets and assets over 256 KiB.

## 1. Inventory and destinations

Use Kiln `350342a88` and HT `d410c12b` as the comparison pair. Kiln's canonical skill root is `app/mcp/kiln_mcp_server/skill/`. In the tuner, start with the entire `src/kiln_harness_tuner/agent_files/` tree, the role templates in `agents/`, the knowledge loader and schema, and the runtime consumers of each. The following counts are Markdown component IDs under the respective references folders, excluding generated indexes.

| Kind | Kiln | Tuner | IDs to add to Kiln | Destination below the skill root |
|---|---:|---:|---:|---|
| Levers | 7 | 10 | 3, `input_transform`, `rag` and `sub_agent` | `references/levers/` |
| Techniques | 27 | 41 | 14, including `add-a-reranker` and `keep-only-the-fields-the-task-needs` | `references/improving_agents/techniques/` |
| Playbooks | 22 | 28 | 6, including `classifier-collapses-to-one-class` | `references/improving_agents/playbooks/` |
| Smells | 15 | 22 | 7, including `repeated-identical-calls` | `references/improving_agents/smells/` |

At these revisions all four Kiln ID sets are subsets of their tuner counterparts. There are 30 missing IDs across the four trees. An equal ID does not imply equal content. For example, Kiln already connects the [too-many-tools smell](../../../../app/mcp/kiln_mcp_server/skill/references/improving_agents/smells/too-many-tools.md) to the [consolidate-tools technique](../../../../app/mcp/kiln_mcp_server/skill/references/improving_agents/techniques/consolidate-tools.md). The technique declares the levers `tool_config` and `new_tool`. Preserve that relationship when merging the tuner’s instructions.

For every source, record its kind, ID, old path, target, and whether it already matches, adds content, or needs a reconciliation. Include references, wrappers, assets, generated sections and test fixtures in the inventory. For a shared ID, compare sections and front matter from *both* repos. Preserve scope, status, evidence, priors, technique-to-lever links, examples, thresholds and audience-specific instructions. Keep existing Kiln-only material. Use the Kiln knowledge-maintenance rules for wording, evidence and conflicts. Refer a genuine change of method or conflicting recommendation to the owner. Regenerate navigation from the merged documents and compare user-facing sentences after excluding generated blocks and accounting for path and audience changes.

| Content | Canonical owner and delivery |
|---|---|
| Shared optimization knowledge | The four trees above. A smell or playbook links to techniques. A technique names levers. A lever explains the mechanism, supported changes and limits in terms any Kiln client can use. Link to the maintained feature guide and exact API operations for the full setup, parameters and return shapes. |
| Kiln feature instructions | `references/knowledge/` for memory formats, costing, code-tool authoring, task setup and the train/val/test rule. Use Kiln's generated API reference for clients with the general API tool. Reconcile wrapper examples and keep executable templates byte-correct. |
| Chat guidance | `references/client_guidance/chat/` for interactive Kiln workflows. Keep chat-specific links and instructions gated for a client working with a user. |
| Tuner procedures | `references/client_guidance/harness_tuner/` for baseline review, batch planning, experiment construction, analysis, probes, promotion and reporting. Keep experimental eval building on the gateway baseline. Translate each typed recipe to the permitted API operations or trusted orchestration that preserves the workflow. Keep baseline gateway instructions with the baseline adapter. Shared optimization prose links to the relevant capability. |
| Executable tuner configuration | Keep dispatch templates, structured input/output schemas, job restrictions, scratch handling and CLI-specific startup configuration with the tuner. Move each existing hook or installer check to its enforcing component before retiring it. Prompts may point to canonical procedures. They retain every required field, role restriction and fallback. Keep contributor-only maintenance instructions outside the shipped agent skill. |

The additional technique IDs are `add-a-reranker`, `add-computed-input-features`, `cut-long-input-text`, `keep-only-the-fields-the-task-needs`, `make-conflicting-texts-agree`, `rag-or-a-skill-for-a-knowledge-source`, `remove-a-misleading-input-field`, `size-the-retrieved-context-in-tokens`, `test-that-rag-helps-first`, `tune-the-search-type-and-the-chunker`, `cheap-reader-for-a-large-source`, `deep-work-in-a-stronger-sub-agent`, `fixed-return-form-for-a-sub-agent` and `specialist-sub-agent-with-its-own-tools`.

The additional playbook IDs are `a-defect-outside-the-harness`, `a-few-items-carry-the-signal`, `an-eval-too-small-for-the-effect`, `classifier-collapses-to-one-class`, `fix-breaks-passing-items` and `the-task-input-misleads-the-model`.

The additional smell IDs are `conflicting-requirements`, `input-with-fields-the-task-does-not-need`, `repeated-identical-calls`, `runs-close-to-a-limit`, `skill-never-opened`, `too-many-skills` and `very-long-input-field`.

For example, the shared RAG lever should explain how extractors, chunking, embeddings, search and reranking fit together, how to attach an existing config, how a config changes and what indexing costs. Keep the API and product references for the complete feature. A tuner's index budget, corpus-overlap check and job-specific create/index sequence go in the tuner procedure. Apply the same split to input transforms, sub-agents and the seven overlapping lever IDs. The scope of the tuner role is documented alongside its workflow.

## 2. Delivering the skill to both clients

1. Kiln packages one canonical skill tree. In `SKILL.md`, link the tuning-agent entry point under `references/client_guidance/harness_tuner/` and the existing chat entry point separately. Each role file is reachable by a stable path. Split large procedures at their natural sections under Kiln's file-size limits. Keep executable template contents, audience rules, and role-specific fallbacks.
2. Dispatch supplies the agent's role-file path in its prompt, alongside the structured job input. The agent uses the actual advertised `kiln_skill` tool with the `path` argument to read the file and follow its references. A workflow names its API references before asking the agent to call an endpoint. Preserve isolation of user skills and plugins on Claude Code, Codex and OpenCode; no job needs the project or repository root to read its procedure.
3. Run the installed client without any copied tuner skill directories and check the file reached, referenced paths and content. Exercise a missing file, a mismatched release and an unavailable server at preflight. Keep the gateway baseline's original skill install intact until the owner accepts the comparison. The manual installer for interactive projects and the builder and probe skill-bundle tools are distinct from the agent's own guidance: replace their workflows and document the transition individually.

The Python knowledge reader also consumes these resources. For each technique, compare the old and new loader results for the ID, active status, linked levers and the first phrase of **If it does not move the evals**. The three recognized phrases in `knowledge/schema.py` are `Keep it.`, `It must move an eval.` and `It depends.`. At `d410c12b`, `tie.resolve_stance` uses those exact inputs. Under the quality objective, a qualifying technique with `Keep it.` can settle a tie only after the existing quality, cost and latency checks pass, at most once per run. Preserve no-stance behavior for a missing, invalid, inactive or mismatched technique. Judge a gain on a technique marked `Keep it.` under the ordinary gain rule. For quality experiments where the code rule passes, preserve the analyzer’s findings and surface the warning if it vetoes the result without a reason. The candidate still goes to validation. Test this alongside a veto with a valid reason. Run the tie-promotion suite against the installed merged resources as well as its fixtures. Preserve each client's existing guidance when adapting section names or paths.

## 3. Migrating workflows

The [operation mapping](job_operation_mapping.md) records the standard endpoint, sequence, trusted loop input or capability limit for the gateway's operations. The candidate uses four shared profiles. Its instructions are specific to the job; its API permissions are shared with every job using that profile. A failure to preserve a workflow is recorded as a comparison difference.

## 4. Connecting the agents

1. Select a profile in trusted launcher code. Preflight the advertised role endpoints and response folders, and configure only the assigned connection for the child CLI. Offline reviewers receive a procedure and input without network tools.
2. The agent reads the supplied role procedure using `kiln_skill`. Role documents link to the generated REST pages. Code owns budget accounting, execution records, model policy, validation decision inputs and promotion. The baseline retains its installed procedures.
3. Dispatch supplies the assigned project, task, allowed models and item IDs. Keep the scratch directory and the configured response-file access within the CLI sandbox. Preserve the direct trusted calculation and train evidence used by integrity and generality checks.
4. Record which procedure and role were used, call refusals, usage and any unavailable evidence. A missing tool or route fails the affected task. Never silently switch to the gateway or open profile.

## 5. Acceptance and retirement

1. **Content.** Account for every input in section 1. Validate packaged front matter, links, generated indexes, audience gates and byte-sensitive templates. Read every tuner role and its references through the actual MCP tool. Compare the Python reader's technique stances and the detector-to-smell IDs with the pinned baseline.
2. **Behavior.** Exercise the standard workflows in the mapping and the allow/deny policy of all four roles. Compare supported behavior and record deferred actions. Include RAG, transforms, sub-agents, skill bundles, failure cards, external defects, owner questions, generality, blind detector inputs, repeat clones, thin evidence and tie promotion. Preserve all twelve detectors. Test held-out retrieval, saved files and protected memory with multiple jobs. Run the entire tuner suite.
3. **Cross-client proof.** A person runs the same moderation demo twice on each required CLI (Claude Code, Codex and OpenCode), once through the pinned gateway baseline and once through role-bound MCP against the real Kiln server. Match the task, starting state and CLI/model settings. Record the CLI version, each role’s failed calls and token usage for both runs, including zero counts. Save the skill path read, a permitted operation and its result, refusal evidence, output artifacts, final report and differences in decisions for owner review. Record unavailable token counts as missing evidence. Repeat or instrument the run to obtain them. Separately, use a local fixture MCP server with the real CLI and sandbox to exercise deterministic skill reads, denials and file visibility. A fixture trial may record a skip and its reason. Missing human-run baseline or candidate evidence for any required CLI holds cutover. Exercise optional behavior with deterministic fixtures and verify default chat and opt-out clients independently. Keep the gateway operational until automated parity and owner review of the real comparisons pass.
4. **Cutover.** After acceptance, switch the default and remove the stdio gateway entry point, per-run copied skill installation, superseded installer subprocess and their unused config/hooks. Migrate any still-used safety checks first. Migrate existing interactive installer users to documented Kiln MCP setup; never delete files from user projects. Preserve equivalent behavioral tests against the new entry points. From a clean release candidate, run with no local tuner skills or gateway executable, read the role procedure via `kiln_skill`, exercise the chosen action and verify the final suite. PyPI publication and retiring the old repository are separate owner actions.

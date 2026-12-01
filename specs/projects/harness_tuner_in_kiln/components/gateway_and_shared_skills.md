---
status: draft
---

# Gateway and shared skills

Phases 4–6 change the source and installation of guidance. The execution path for a loop agent remains its configured CLI, its role's typed stdio gateway operations, and the gateway's calls to Kiln. Trusted loop code continues to read and measure through its existing clients. Kiln chat uses its own MCP tools and REST roles. Installing shared text must never grant a tool, change an allowlist or require a loop agent to connect to Kiln's general HTTP MCP server.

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
| Shared optimization knowledge | The four trees above. A smell or playbook links to techniques. A technique names levers. A lever explains the mechanism. |
| Kiln feature instructions | `references/knowledge/` for memory formats, costing, code-tool authoring, task setup and the train/val/test rule. Use Kiln's generated API reference for clients with the general API tool. Reconcile wrapper examples and keep executable templates byte-correct. |
| Chat guidance | `references/client_guidance/chat/` for interactive Kiln workflows. Keep chat-specific links and instructions gated for a client working with a user. |
| Tuner procedures | `references/client_guidance/harness_tuner/` for baseline review, batch planning, experiment construction, analysis, probes, promotion, reporting and conditional eval building. Retain the existing eval-building gate and option. Put typed gateway recipes here or in the tuner adapter and identify the role/tool required. Shared optimization prose links to the relevant capability. |
| Executable tuner configuration | Keep dispatch templates, structured input/output schemas, hooks, tool allowlists, scratch handling, skill installer and CLI-specific startup files with the tuner. Prompts may point to canonical procedures. They retain every required field, role restriction and fallback. Keep contributor-only maintenance instructions outside the shipped agent skill. |

The additional technique IDs are `add-a-reranker`, `add-computed-input-features`, `cut-long-input-text`, `keep-only-the-fields-the-task-needs`, `make-conflicting-texts-agree`, `rag-or-a-skill-for-a-knowledge-source`, `remove-a-misleading-input-field`, `size-the-retrieved-context-in-tokens`, `test-that-rag-helps-first` `tune-the-search-type-and-the-chunker`, `cheap-reader-for-a-large-source`, `deep-work-in-a-stronger-sub-agent`, `fixed-return-form-for-a-sub-agent` and `specialist-sub-agent-with-its-own-tools`.

The additional playbook IDs are `a-defect-outside-the-harness`, `a-few-items-carry-the-signal`, `an-eval-too-small-for-the-effect`, `classifier-collapses-to-one-class`, `fix-breaks-passing-items` and `the-task-input-misleads-the-model`.

The additional smell IDs are `conflicting-requirements`, `input-with-fields-the-task-does-not-need`, `repeated-identical-calls`, `runs-close-to-a-limit`, `skill-never-opened`, `too-many-skills` and `very-long-input-field`.

Preserve the prefixed local skill names and each dispatcher’s isolation of user skills and plugins. Test discovery and name collisions on Claude, Codex and OpenCode after installing the canonical resources.

Keep gateway operation names in tuner-specific instructions where the current skill checks permit them. When a shared file or a tree-wide check excludes a tool name, put the invocation in the packaged tuner adapter and have the local role entry point load it. Test that shared files read sensibly from chat and that each tuner procedure names operations its job can actually call.

## 2. Delivering the skill to both clients

Kiln serves the canonical tree with `kiln_skill`. The tuner's existing `install_for_run` and interactive `install_into` remain the entry points for local installation. Use a deterministic mapping from packaged canonical resources to the names and layout the tuner expects. Ship the source resources with the matching Kiln release and make them accessible to HT through package resources. A wheel install must provide those resources as a matching dependency or include generated assets built from that same revision. A checkout-relative path cannot be the release mechanism. A generated entry file can provide the role name, tool vocabulary and local paths. It must resolve to content on disk under the existing read permissions. Do not give an agent the repository root or a second MCP server to make links work. Generated or installed copies have one editable source.

Preserve `.claude/skills` and `CLAUDE.md` for Claude Code, and `.agents/skills` and `AGENTS.md` for Codex and OpenCode. Preserve per-run version selection, verification/repair of stale installs, concurrent installs, and the manual installer's existing config-merge behavior. Test fresh and stale installs from a built wheel with no source checkout and verify that a second install produces identical content. Exercise the role's skill reads and typed gateway calls with each CLI; retain the current role-specific file and tool denials.

The Python knowledge reader also consumes these resources. For each technique, compare the old and new loader results for the ID, active status, linked levers and the first phrase of **If it does not move the evals**. The three recognized phrases in `knowledge/schema.py` are `Keep it.`, `It must move an eval.` and `It depends.`. At `d410c12b`, `tie.resolve_stance` uses those exact inputs. Under the quality objective, a qualifying technique with `Keep it.` can settle a tie only after the existing quality, cost and latency checks pass, at most once per run. Preserve no-stance behavior for a missing, invalid, inactive or mismatched technique. Judge a gain on a technique marked `Keep it.` under the ordinary gain rule. For quality experiments where the code rule passes, preserve the analyzer’s findings and surface the warning if it vetoes the result without a reason. The candidate still goes to validation. Test this alongside a veto with a valid reason. Run the tie-promotion suite against the installed merged resources as well as its fixtures. Preserve each client's existing guidance when adapting section names or paths.

## 3. What stays on the gateway

At the pinned tuner commit, `gateway/ops.py` registers 62 operations. Compare the entire `OPS` registry, request models and `ROLE_OPS` lists with the imported tree. Keep the gateway server, hooks, skill installer, documented commands, session isolation, preflight, and tests. Keep the loop's model catalogue and shape checks wherever current callers depend on them. Shared pure functions may sit beneath the gateway once their callers and fixtures agree. A public Kiln endpoint does not by itself replace a typed workflow.

| Added since the earlier 54-operation inventory | Contract to preserve |
|---|---|
| `list_rag_parts`, `create_rag_config`, `index_rag_config`, `archive_rag_config` | Component discovery, model policy, document overlap checks, index budget/completion, ownership and archive behavior. Preserve checks on existing search, run and attach paths as well as on creation. A fixture with an eval input in a source document must reproduce the gateway refusal. |
| `create_sub_agent` | Preserve builder permissions, model and tool restrictions, and the train-only checks. Exercise nested tool usage, unmeasured latency and tie refusal when Kiln omits a newly attached tool’s usage. |
| `validate_input_transform` | Kiln compiles the template. The tuner also checks whether the lever applies and renders the transform on the train inputs. A valid template that fails for a training item must still be reported. |
| `get_failure_cards` | Preserve train-only evidence, expected output, comparison success and reader notes for the roles that can request them. |
| `record_external_defect` | Preserve role and evidence checks, memory writes and inclusion in the report for issues that cannot be fixed in the harness. |

Keep `gateway/trace_files.py` and its writer/reader contract. The generality checker reads the parent's per-item train traces and shared system/tool material under the run's trace directory. Kiln's single-run plain-text API has a different shape. Test the complete writer-to-checker path with copied judge or agent text and a legitimate shared passage, plus missing-file behavior. A run that never wrote its expected fixture traces cannot establish parity.

Only trusted code writes `val`, `baseline` and `owner_question` memory records via the tuner's workflow. Keep checks on both the existing and requested tags during updates. In an interactive run the orchestrator can ask the owner bounded questions, record decisions and give the planner the answers. Unattended runs must progress with open questions and no fabricated answer. Preserve repeats and their clone exclusions, thin-evidence verdicts and the quality tie rule when adopting shared measurement code. Preserve all twelve registered detectors, including their blind/insufficient-input behavior and issue-closing rules.

## 4. Acceptance and release evidence

1. **Content.** Account for every input in section 1. Validate front matter, links, generated indexes, audience gates, templates and packaged files. Run Kiln's skill checks and the tuner's knowledge checks against the content each will actually read. Compare the parsed technique stances, detector-to-smell IDs and per-role installed entry points with the pinned baseline.
2. **Behavior.** Run the full tuner suite with the retained gateway and all existing behavior assertions. Include the focused suites for RAG, input transforms, failure cards, external defects, owner questions, trace detectors, smell issue closing, generality, repeats, thin evidence and tie promotion. Compare per-job tool names and request models. Assert the known fixture verdicts, trace files and memory protections through the installed package.
3. **Kiln clients.** Run the separate role/API tests for default chat, opt-out and scoped clients, including held-out retrieval and the generated-prompt release check. A successful tuner demo exercises a different transport.
4. **Human proof.** Run the same moderation demo and CLI settings used for the standalone baseline. Exercise skill lookup and a real gateway operation on Claude Code, Codex and OpenCode. Record the source revisions, CLI versions, role/tool failures, unexpected refusals, completed report and any differences. Check optional or data-dependent behavior with the deterministic fixtures above. The owner reviews differences before the skill integration merges. If it needs correction, release A continues with its baseline skills and gateway.

# Optimization knowledge transfer

The Kiln source is `350342a88`. The tuner source is `d410c12b`. The previous component port is `b49f159`. The source root in the table is `app/harness-tuner/src/kiln_harness_tuner/agent_files/skills/kiln-harness-tuner-knowledge/references/`. The destination root is `app/mcp/kiln_mcp_server/skill/references/`. An ID and its `.md` suffix give the file name in both directories.

| Kind | Old directory | Canonical directory | Components |
|---|---|---|---:|
| Levers | `levers/` | `levers/` | 10 |
| Techniques | `techniques/` | `improving_agents/techniques/` | 41 |
| Playbooks | `playbooks/` | `improving_agents/playbooks/` | 28 |
| Smells | `smells/` | `improving_agents/smells/` | 22 |

**Add** means the ID was absent from Kiln. **Reconcile** means there is new source content or detector metadata. **Retain** means the shared knowledge was already ported, allowing for audience, API and path differences. Kiln-specific instructions remain in the canonical document.

| Kind | Disposition | IDs |
|---|---|---|
| Levers | Add | `input_transform`, `rag`, `sub_agent` |
| Levers | Reconcile | `model`, `output_mode`, `params`, `prompt`, `tool_config` |
| Levers | Retain | `new_tool`, `skill` |
| Techniques | Add | `add-a-reranker`, `add-computed-input-features`, `cheap-reader-for-a-large-source`, `cut-long-input-text`, `deep-work-in-a-stronger-sub-agent`, `fixed-return-form-for-a-sub-agent`, `keep-only-the-fields-the-task-needs`, `make-conflicting-texts-agree`, `rag-or-a-skill-for-a-knowledge-source`, `remove-a-misleading-input-field`, `size-the-retrieved-context-in-tokens`, `specialist-sub-agent-with-its-own-tools`, `test-that-rag-helps-first`, `tune-the-search-type-and-the-chunker` |
| Techniques | Reconcile | `attach-the-knowledge-source`, `decision-model-for-a-classifier`, `errors-the-agent-can-act-on`, `model-swap-inside-a-class` |
| Techniques | Retain | `add-the-missing-requirement`, `answer-only-from-the-source`, `cap-and-preview-wrapper`, `consolidate-tools`, `decline-rules-paragraph`, `directive-in-the-tool-response`, `document-into-a-skill`, `faster-provider-for-the-same-model`, `guard-tool-calls-at-the-boundary`, `guide-skill-for-a-tool-set`, `long-prompt-into-a-skill`, `new-tool-description`, `normalize-inputs-wrapper`, `one-general-rule-per-edit`, `policy-as-step-by-step-procedures`, `prune-one-group-at-a-time`, `remove-or-scope-tools`, `rewrite-an-inherited-skill`, `roll-up-tool`, `skill-into-the-prompt`, `state-the-output-contract`, `structure-a-long-prompt`, `thinking-level-ladder` |
| Playbooks | Add | `a-defect-outside-the-harness`, `a-few-items-carry-the-signal`, `an-eval-too-small-for-the-effect`, `classifier-collapses-to-one-class`, `fix-breaks-passing-items`, `the-task-input-misleads-the-model` |
| Playbooks | Reconcile | `answers-not-grounded`, `change-the-surface-not-the-words`, `cheaper-or-faster`, `dealing-with-a-noisy-eval`, `dealing-with-a-wrong-eval`, `dealing-with-train-wins-rejected-at-val`, `fit-the-tool-layer-to-the-agent`, `know-the-agent-before-you-plan`, `missing-context-the-agent-could-be-given`, `spending-the-budget`, `working-inside-restrictions` |
| Playbooks | Retain | `dealing-with-a-saturated-eval`, `dealing-with-an-eval-near-zero`, `failure-at-a-tool-call`, `lost-in-long-instructions`, `malformed-tool-calls`, `ordering-work`, `output-contract-not-met`, `requirement-missing-from-the-prompt`, `skill-is-not-read`, `wrong-scope-or-refusal`, `wrong-tool-chosen` |
| Smells | Add | `conflicting-requirements`, `input-with-fields-the-task-does-not-need`, `repeated-identical-calls`, `runs-close-to-a-limit`, `skill-never-opened`, `too-many-skills`, `very-long-input-field` |
| Smells | Reconcile | `document-behind-a-lookup-tool`, `faulty-inherited-skill`, `fixed-call-chain`, `general-query-tool-without-a-guide`, `old-model`, `one-file-skill-with-many-topics`, `skill-too-small-to-earn-its-place`, `too-many-tools`, `tool-results-flood-the-context`, `tool-search`, `tools-on-a-live-server`, `unnecessary-tools`, `very-long-prompt`, `very-long-skill-description`, `very-long-tool-description` |

## Supporting files and generated navigation

| Source below the tuner knowledge skill | Destination or retained consumer | Disposition |
|---|---|---|
| `references/techniques/guide-skill-for-a-tool-set/sample-queries.md`, `schema-as-leaf-files.md`, `timestamps.md` in the same directory | Same subpaths below `references/improving_agents/techniques/guide-skill-for-a-tool-set/` in Kiln, with the same three file names | Retain the previously ported examples. |
| `SKILL.md` | Kiln’s `references/improving_agents/index.md` and the installed tuner entry point | Reconcile the reader guidance and quality tie rule. The installed entry point still selects the role. |
| `references/technique-index.md` | `references/improving_agents/technique_index.md` | Regenerate the active and dormant listings from canonical metadata. |
| `references/planner.md`, `builder.md`, `smells.md`, `analyzer.md`, `report.md` in the same directory | Canonical role pages under `references/client_guidance/harness_tuner/` and the component indexes | The role pages select the relevant playbooks and recipe chapters. The canonical indexes derive from component metadata. |
| Kiln’s existing lever, smell and playbook index blocks | `references/levers/index.md` and `references/improving_agents/index.md` | Regenerate in place. The improving-agents index also links to the technique index. |
| Kiln knowledge and chat “See also” navigation | Existing feature files and chat references | Regenerate the affected overlap-group links for the new levers, techniques, playbooks and smells. |
| `tests/test_knowledge.py`, `tests/test_knowledge_checks.py` and `tests/test_tie_promotion.py` in the tuner | Existing tuner fixtures and installed knowledge, plus the canonical comparison in `skill_checks/test_shipped_skill.py` | Retain the runtime fixtures. Compare IDs, status, levers, stance phrases, task shapes and detector IDs against the transferred files. |

## Source differences for review

- The tuner now supports deliberate repeats and measures whether a changed output mode reached the call. Its model swaps can set the mode automatically. The canonical guidance names the checks that belong to Kiln Harness Tuner and the fields that a direct Kiln API request supplies.
- Existing ordered playbooks gained conditional branches for RAG, sub-agents, input transforms, deliberate repeats, thin evidence and repeated incomplete validation. The existing and six new playbooks follow the order in the pinned tuner release. Their transfer preserves the source recommendations. Release acceptance and the human baseline comparison are tracked separately.
- The input-transform compile API returns syntax results. The tuner also renders train inputs and checks applicability. The RAG endpoints separate part creation, indexing and search. The tuner adds model, document and budget checks. Kiln task tools pin a saved child run config. The tuner also checks model/tool restrictions and excludes missing nested usage from decisions.
- The six public prior entries across three new RAG techniques cite the papers and benchmark reports already named by the tuner. The Beconis benchmark reports a median reranking range of 540–670 ms on its hardware, compared with approximately 4 ms for dense search. Existing Kiln priors and the three stance phrases were preserved.

## Agent-facing files and templates

The [source manifest](agent_content_manifest.tsv) records the path and Git blob at donor revision `d410c12b99aabf77db0294cab74c6ca76fce58f7` for all 428 files below `agent_files/`, all 11 dispatch templates in `agents/`, the five contributor maintenance files, and the six knowledge-loader modules. Each row names a disposition and one or more destinations. Paths starting with `references/` resolve in the installed Kiln skill. Other targets resolve at the Kiln repository root. Component IDs are file stems and skill IDs are bundle directory names.

For an agent file or dispatch template that Kiln changes in gateway mode, the optional final field `gateway_git_blob` pins the packaged bytes. Rows that omit this field use the donor blob.

| Donor material | What the reader or runtime uses |
|---|---|
| Role entry points and working procedures | Dispatch selects one page under `references/client_guidance/harness_tuner/`. The seven operational roles link to the sections they need from 34 recipe pages. The planner can open its measurement, backlog, budget or proposal rules independently. The offline reviewers receive their procedure with the supplied material. Job input and output types still come from the dispatcher. |
| Builder and probe scratch bundles | The skill-authoring recipe covers each tier of the skill, resource paths, packaging limits, smoke evidence and versioning. The merge recipe covers the parent's properties, tool-set merging and provenance. The shared build role lists and reads text files and submits a complete UTF-8 bundle by value. The gateway baseline retains binary export. |
| Eight wrapper modules | Interactive Kiln users read the Python in `references/knowledge/code_tool_wrappers/`. Every fenced module matches the donor bytes and includes its executable entry point. The candidate job can inspect eligible existing tools. Creating or testing Python tools requires an unavailable operation. |
| Measurement, memory, setup, tool and model references | The same canonical feature pages serve interactive chat and tuner jobs. Tuner recipes add the role's restrictions, returned fields, trusted memory writes, train-trace access, limits and decisions. The chat workflow uses the public API and interactive approvals. |
| 290 generated API documents | 240 donor names occur in the current generated public catalogue, including two byte-identical pages. The other 50 names occur only in the historical snapshot. The manifest lists each of these separately so the gateway can reproduce its original context. The candidate uses the current catalogue and `api_calls.md` for native operations allowed to the role. A public document alone gives a job no access. |
| Loader, contributor skill and templates | Canonical contributor guidance and all four component templates live in Kiln’s `.agents/skills/knowledge-maintenance/`. Canonical indexes, checks and trusted Python consumers load the installed skill. Reference maintenance files and checks are retained under `app/harness-tuner/`. |

### Grouped runtime and fixture inventory

These groups account for the other files in the donor's `src/`, `examples/` and `tests/` trees. All paths have the corresponding copy under `app/harness-tuner/`. Counts identify the donor revision. New integration tests and modules have their own names in Kiln.

| Source group | Count | Destination or purpose |
|---|---:|---|
| `src/kiln_harness_tuner/demo_project/**` | 631 | Packaged moderation project, including dataset items, eval definitions, prompts and run configs. Trusted demo startup and acceptance fixtures load it. Agents receive their assigned projections through the runtime. |
| `src/kiln_harness_tuner/{gateway,skill_installer,dispatch}/**` | 10 + 3 + 7 | Retain gateway server, trust checks, trace writer, hooks, scratch bundle handlers and three CLI transports for the reference comparisons. Shared-role dispatch uses Kiln MCP. |
| `src/kiln_api_mcp/**` | 3 | Reference MCP server and tool implementation. Historical agent configuration can still launch it. The candidate dispatch uses role-scoped Kiln MCP. |
| `src/kiln_harness_tuner/*.py`, `smells/**`, `model_catalog/**` | 60 + 18 + 6 | Trusted orchestration, typed job contracts, catalog and detector modules. The registry retains twelve detector labels, including trace-based checks. Candidate and reference continue to use the trusted loop. |
| `src/kiln_harness_tuner/{onboarding,tui}/**` | 18 + 34 | Runner interaction and presentation, including the packaged `tui/tuner.tcss` stylesheet. |
| `examples/**` | 5 | Model-policy example and moderation setup assets, kept with the operator workflow. |
| `tests/**` | 144 | Original regression suite, fake dispatch/Kiln services, two model catalog fixtures and three packaging scripts. Skill wrappers, scratch bundle bytes, measurement, evidence boundaries and copied assets have distinct fixtures. |
| `docs/**`, `README.md`, historical `specs/**` | Operator and contributor material | Imported tuner documentation describes running the reference and candidate. The component and trial documents specify the candidate contract and record comparison evidence. |

The content checks cover file mappings, role-to-recipe navigation, shared component contracts and source bytes for all eight executable templates. The gateway remains the reference for the paired human-run trials on Claude Code, Codex and OpenCode. Acceptance requires those comparisons and the owner's decision.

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
| `references/planner.md`, `builder.md`, `smells.md`, `analyzer.md`, `report.md` in the same directory | Their existing installed role entry files | Retain role-specific selection, instructions and links until delivery changes. The role listings derive from component metadata. |
| Kiln’s existing lever, smell and playbook index blocks | `references/levers/index.md` and `references/improving_agents/index.md` | Regenerate in place. The improving-agents index also links to the technique index. |
| Kiln knowledge and chat “See also” navigation | Existing feature files and chat references | Regenerate the affected overlap-group links for the new levers, techniques, playbooks and smells. |
| `tests/test_knowledge.py`, `tests/test_knowledge_checks.py` and `tests/test_tie_promotion.py` in the tuner | Existing tuner fixtures and installed knowledge, plus the canonical comparison in `skill_checks/test_shipped_skill.py` | Retain the runtime fixtures. Compare IDs, status, levers, stance phrases, task shapes and detector IDs against the transferred files. |

## Source differences for review

- The tuner now supports deliberate repeats and measures whether a changed output mode reached the call. Its model swaps can set the mode automatically. The canonical guidance names the checks that belong to Kiln Harness Tuner and the fields that a direct Kiln API request supplies.
- Existing ordered playbooks gained conditional branches for RAG, sub-agents, input transforms, deliberate repeats, thin evidence and repeated incomplete validation. The existing and six new playbooks follow the order in the pinned tuner release. Their transfer preserves the source recommendations. Release acceptance and the human baseline comparison are tracked separately.
- The input-transform compile API returns syntax results. The tuner also renders train inputs and checks applicability. The RAG endpoints separate part creation, indexing and search. The tuner adds model, document and budget checks. Kiln task tools pin a saved child run config. The tuner also checks model/tool restrictions and excludes missing nested usage from decisions.
- The six public prior entries across three new RAG techniques cite the papers and benchmark reports already named by the tuner. The Beconis benchmark reports a median reranking range of 540–670 ms on its hardware, compared with approximately 4 ms for dense search. Existing Kiln priors and the three stance phrases were preserved.

## Tuner procedures, shared references and runtime files

The source root below is `app/harness-tuner/src/kiln_harness_tuner`. Role pages are under `app/mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/`. The shipped examples use sample IDs. A dispatcher must supply the actual job, IDs, limits and granted operations. Reading a page exercises content delivery only.

| Source under the tuner root | Kiln destination or continuing owner | Status |
|---|---|---|
| `agents/{describe_eval,baseline_review,batch_plan,create_experiment_rc,probe,analyze_experiment_results,promote_best,report_writer,eval_build}.md` | Same-named role pages and the executable templates that supply typed inputs and outputs | Candidate entry pages added. The baseline still uses its original templates. |
| `agents/{generality_review,integrity_review}.md` | Same-named role pages, delivered by trusted code before offline review | Reviewer restrictions and contract retained. No API grants. |
| Preflight in the dispatch code | `preflight.md` | Job checks the connection. Startup owns compatibility and tool isolation checks. |
| `agent_files/skills/kiln-harness-tuner-{baseline-review,batch-selection,experiment-build,experiment-analysis,probe,promote,report}/SKILL.md` | Corresponding role pages, including `report_template.md` for the report structure | Core procedures and required outputs reconciled. Detailed behavior still requires comparison in a real candidate run. |
| `kiln-harness-tuner-experiment-build/references/{merging,skill-authoring}.md` under the same skills directory | `merging.md`, `create_experiment_rc.md`, shared adding-skills guidance and the skill lever | Job-scoped installer and export grants govern scratch use. Binary-asset round trips require a dedicated parity fixture. |
| `kiln-harness-tuner-{memory,experiment-costing,task-setup}/SKILL.md` | Shared `references/knowledge/{memory,experiment_costing,create_task,model_create_configs}.md` and `memory_formats/` | Feature guidance retained. Role pages identify protected outputs and model and spending checks. |
| `kiln-harness-tuner-code-tool-authoring/{SKILL.md,references/wrappers/}` | `references/knowledge/code_tool_authoring.md` and `code_tool_wrappers/` | Eight source templates correspond by basename. Five Python code blocks match the source bytes. Three have existing Kiln wording changes in their documentation strings. Source wrapper fixtures remain with the tuner. |
| `kiln-harness-tuner-knowledge/{SKILL.md,references/}`, including the planner, builder, analyzer, report, smells and technique navigation | Four canonical trees above and `references/improving_agents/index.md`, linked by role | ID transfer recorded above. The installed Python loader reads canonical metadata and the wheel smoke checks technique stances. The tuner suite exercises the tie rules. |
| `kiln-harness-tuner-api/{SKILL.md,references/api_docs/}` | Kiln's generated public endpoint references plus `api_calls.md` for private candidate actions | Generated app contracts and projected job responses serve different callers. The baseline keeps its historical snapshot. |
| `kiln-harness-tuner-gateway/SKILL.md` and `gateway/{ops,models}.py` | Candidate connection, `api_calls.md`, schema-checked job examples and the component's operation inventory | The job-bound registry maps 18 native operations and 42 private actions and explicitly refuses two Python-tool operations. The desktop grant and paired operation fixtures exercise permitted calls, refusals and side effects. |
| `agent_files/{AGENTS.md,claude/settings.json,claude/.mcp.json}`, sandbox hooks, schemas, CLI launch and skill installer | Runtime configuration with the corresponding client, dispatcher or access boundary | Preserve baseline delivery. The three supported CLIs have local candidate fixtures covering tool visibility, scoped calls and lease revocation. The six human-run comparisons remain open. |

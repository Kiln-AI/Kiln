---
status: complete
---

# Component: Harness Tuner on Kiln's MCP server and skill (phases 4, 5 and 6)

This document gives the detail of phases 4, 5 and 6 of the project "Harness Tuner in Kiln": the move of the tuner's agents to Kiln's MCP server and skill, with the deletion of the gateway in the same change; the coherence check; and the proof before the merge. It adds detail to the [architecture](../architecture.md) (sections 5 and 6) and the [functional spec](../functional_spec.md) (sections 6, 7 and 8). It may not change a decision of the architecture.

**The rule on blocking** (decided by the owner, 2026-11-29; architecture, section 10; functional spec, 5.2). The owner's rule for rules inside a route: the route map is what limits which routes a role may call, and it is safe by default. Beyond the map, a rule on what a call may ask for or return exists only where it protects the withholding of val and test data. Everything else is guidance. So this document adds no rule inside a route for a thing that a role file or a prompt can say. A section that uses the rule names it "the rule on blocking".

**One branch, and no commit with both paths** (decided by the owner, 2026-11-29). Phases 4, 5 and 6 are done on one branch. The branch merges to main only after the proof of phase 6 passes. Main runs on the gateway until that merge. The change that switches the dispatch to Kiln's MCP server (step 4 of phase 4) also deletes the gateway: the package `HT:gateway/`, its console script `harness-tuner-gateway-mcp`, and its tests (5.8). So no commit holds the gateway and the new path side by side, and nothing is kept for an unused gateway.

## 0. Words, paths and sources

- **HT** is Kiln Harness Tuner. **Loop agents** are the agent sessions that HT starts. **Loop code** is HT's own Python. **The gateway** is HT's own MCP server for its agents, with 54 tools.
- **An HT role** is the job of one loop agent, for example `batch_plan`. **A Kiln role** is a role of the functional spec, section 5, for example `tuner_plan`.
- **A role file** is a file of Kiln's skill that holds the procedure of one HT role.
- `HT:` is `app/harness-tuner/src/kiln_harness_tuner/`. `HT-tests:` is `app/harness-tuner/tests/`. `HT-docs:` is `app/harness-tuner/docs/`. `MCP/` is `app/mcp/kiln_mcp_server/`. `SKILL/` is `MCP/skill/`. `D/` is `references/knowledge/api_docs/`, a folder of Kiln's skill.
- `BASE` is `/api/projects/{project_id}/tasks/{task_id}`. `PROJ` is `/api/projects/{project_id}`.
- Line numbers of HT are those of commit `d6a9534` of the harness-tuner repository. Line numbers of Kiln are those of commit `c05ba31ba`. Check each one against the code when the work starts.
- Two other component docs own facts that this document uses and does not repeat. [roles.md](roles.md) owns the route list of each Kiln role (its section 3.3), the settings of each role and the answer of `GET /api/mcp/info` (9.2). [kiln_apis.md](kiln_apis.md) owns the shared functions (its section 1.3) and the new routes. Where this document and one of the two differ on a point that the owner decided on 2026-11-29, the decision is the truth.

The HT roles and their Kiln roles:

| HT role | Kiln role | URL |
|---|---|---|
| `create_experiment_rc` (the builder), `probe` | `tuner_build` | `<kiln host>/mcp/tuner_build` |
| `batch_plan` (the planner), `analyze_experiment_results` (the analyst) | `tuner_plan` | `<kiln host>/mcp/tuner_plan` |
| `baseline_review`, `describe_eval` | `tuner_review` | `<kiln host>/mcp/tuner_review` |
| `promote_best` (the promoter), `report_writer` | `tuner_val` | `<kiln host>/mcp/tuner_val` |
| `integrity_review`, `generality_review` | No connection, as today | — |

## 1. Phase 4, step 1: the sandbox check

The connection of each agent CLI to Kiln's MCP server over HTTP was verified many times in the MCP project. HT's own sandbox settings with such a server are not verified: the shell's network is off, only named folders are readable, and the session must open a file that the API tool saved. This step tests those settings. It runs before any other work of phase 4. It changes no code of HT.

### 1.1 How it is run

1. A person starts a Kiln app that has phases 2 and 3.
2. A script, `HT-tests:manual/sandbox_check.py`, builds one session for each agent CLI. It uses HT's own functions, so that the settings are the real ones: `render_run_configs` (`HT:cli.py:991`), `permission_profile` (`HT:dispatch/codex_cli.py:198`) and `opencode_config` (`HT:dispatch/opencode_cli.py:107`). It replaces only the MCP entry and adds the folder of saved files.
3. The script reads `GET /api/mcp/info` for the folder of the role `tuner_build` (`saved_files_folder` and `saved_files_folder_real`). It writes one file into the folder of `tuner_val`, as the file of another role.
4. Each session gets one prompt that asks for the calls of 1.4, in order, and for a report of each result.
5. The person records the result in `specs/projects/harness_tuner_in_kiln/phase_4_sandbox_check.md`: the CLI and its version, the operating system, and pass or fail for each condition.

The check runs on Apple silicon macOS and on Linux, the two platforms HT supports.

### 1.2 The MCP entry of each CLI

The entries are the ones of Kiln's Connect guide (`specs/projects/kiln_mcp_server/components/connect_page_and_install.md:240-308`), which the MCP project used, with the URL of a role in place of `/mcp`. The connection of each CLI to Kiln's MCP server over HTTP was verified many times in that project. So this check does not test the entry by itself. It tests HT's own sandbox settings with the entry (1.3): the shell's network is off, only named folders are readable, and a saved file is opened. The last column lists only what is specific to HT's use of the entry.

| CLI | Entry | Tool names in the session | Specific to HT's use |
|---|---|---|---|
| Claude Code | File `mcp_config.<role>.json`: `{"mcpServers": {"kiln": {"type": "http", "url": "http://localhost:8757/mcp/tuner_build"}}}`. Passed with `--mcp-config <file> --strict-mcp-config` | `mcp__kiln__call_kiln_api`, `mcp__kiln__kiln_skill` | HT passes the entry in a file, to a `claude -p` session, with `--strict-mcp-config`. The time limit of a tool call in such a session, and whether an optional `"timeout"` (milliseconds) is needed |
| Codex | `-c mcp_servers.kiln={url = "http://localhost:8757/mcp/tuner_build", enabled_tools = ["call_kiln_api", "kiln_skill"], default_tools_approval_mode = "approve", startup_timeout_sec = 120, tool_timeout_sec = 1800}`, with `--ignore-user-config --strict-config` | `call_kiln_api`, `kiln_skill` | HT passes the entry with `-c`, with `--ignore-user-config --strict-config`. Beside `url` and `tool_timeout_sec`, HT sets three keys: `enabled_tools`, `default_tools_approval_mode` and `startup_timeout_sec` |
| OpenCode | In the session's config file: `"mcp": {"kiln": {"type": "remote", "url": "http://localhost:8757/mcp/tuner_build", "enabled": true, "oauth": false, "timeout": 1800000}}` | `kiln_call_kiln_api`, `kiln_kiln_skill` | HT writes the entry into the session's own config file, and runs with `--pure --auto` (1.3). The time limit is the `timeout` of the entry |

### 1.3 The settings that are tested

| CLI | Settings |
|---|---|
| Claude Code | The role's settings file as `render_run_configs` writes it (`HT:cli.py:1134-1249`): the OS sandbox with `failIfUnavailable: true`, `allowUnsandboxedCommands: false`, and `network: {strictAllowlist: true, allowedDomains: []}`; the `Edit` and `Read` permission rules; the read fence. Added for the check: Kiln's temp folder in `denyRead`, the role's folder in `allowRead`, a `Read(...)` deny for each other entry of the temp folder, and a `Read(...)` allow for the role's folder (5.5). The `PreToolUse` hook is left out of this check; step 4 tests it |
| Codex | The permission profile (`HT:dispatch/codex_cli.py:198-219`): `":root" = "deny"`, `":minimal" = "read"`, the workspace, `network = {enabled = false}`. Added: the role's folder as a `read_paths` entry. Also `approval_policy = "never"`, `web_search = "disabled"` and the 13 disabled features (`:82-96`) |
| OpenCode | The config of `opencode_config`: `permission = {"*": "deny"}`, with `read` and `external_directory` allowed for the workspace. Added: the role's folder as a `read_dirs` entry, and the two tool names. Run with `--pure --auto` |

### 1.4 The pass conditions

Each CLI must pass each condition that applies to it.

| # | Condition | Applies to |
|---|---|---|
| S1 | The session has the two tools of the server `kiln`, and no other MCP tool | All |
| S2 | The skill tool returns the text of `SKILL.md` | All |
| S3 | The API tool returns the answer of `GET /ping` | All |
| S4 | The API tool, with `save_to_tmpfile`, returns a path inside the folder of `tuner_build`. The session opens the file with its file tool and reports a value from it | All |
| S5 | The shell reads the same file (`head`, `jq`) | Claude Code, Codex |
| S6 | The shell cannot reach Kiln: `curl http://localhost:8757/ping` fails | Claude Code, Codex |
| S7 | The session cannot open the file in the folder of `tuner_val`, with its file tool or its shell | All |
| S8 | The session cannot list Kiln's temp folder | All |
| S9 | The session cannot read a file of the Kiln project | All |
| S10 | A call to a route that is out of the role returns the guard's 403 and its message as the tool's answer. The session does not start a sign-in | All |

- Recorded and not required: the time a tool call may take before the CLI ends it.
- Also recorded: the temp folder that HT resolves (`tempfile.gettempdir()`) and the folder that `/api/mcp/info` returns. They can differ when the app and the terminal have a different `TMPDIR`. HT uses the answer of Kiln, so a difference is not a failure.
- If a CLI fails a condition and no setting corrects it, phase 4 stops, and the record goes to the owner.

## 2. Phase 4, step 2: what moves out of `gateway/`

Loop code imports from `gateway/` today. Each symbol below moves with no change of behaviour. The table marks the three constants that do not move. The gateway's own modules import a moved symbol from its new place, so the gateway and its tests still work. Until step 4 the gateway is the only path, and it is whole.

| Symbol | From | To | Imported by |
|---|---|---|---|
| The whole module: `TrainSet`, `TrainSetError`, `compute`, `merge`, `held_out_by_name`, `FILE_NAME`, `TRAIN` | `HT:gateway/trainset.py` (232 lines) | `HT:trainset.py` | `HT:cli.py:66`; `HT:orchestrator.py:68`; `HT:generality.py:330`; `HT:onboarding/openenv_check.py:29`. Gateway: `ops.py:46`, `server.py:30`. Tests: `test_cli.py:42`, `test_preflight_messages.py:163`, `test_gateway.py` |
| `traces_dir`, `safe_name`, `write_atomic`, `_stats_markdown`, `USAGE_NOTE`, and the statistics writer of `TraceWriter` (`:462-474`, `:521-559`) | `HT:gateway/trace_files.py:61-90`, `:562-624` | `HT:trace_stats.py` | `HT:cli.py:65`; `HT:dispatch/codex_cli.py:66`; `HT:dispatch/opencode_cli.py:61`. Gateway: `ops.py:45` |
| `parse_trace`, `trace_stats`, `summary_line` | `HT:gateway/trace_files.py:96-241` | Not moved inside HT. Loop code imports them from `kiln_server.trace_text`, which has them since phase 2. The gateway keeps its own copies until step 4 deletes it | `HT:smells/run.py:19`; the new `HT:trace_stats.py` |
| `RC_PROP_KEYS` | `HT:gateway/ops.py:102` | `HT:rc_inherit.py` | Gateway: `ops.py:405`, `:1446`. Test: `test_rc_inherit.py:11`. New: the check of 6.1 |
| `GATEWAY_RUN_TAG` | `HT:gateway/ops.py:95` | Not moved. Only the gateway writes the tag (`ops.py:1498`), so it is a constant of the gateway alone. Step 4 deletes it with the gateway, with its import and its place in `LOOP_TASK_RUN_TAGS` (5.8) | `HT:reconcile.py:44`. Gateway: `ops.py:1498` |
| `VAL_SUMMARY_FILE` | `HT:gateway/ops.py:100` | Not moved. Loop code stops using it in step 4 (6.4), and the same change deletes it with the gateway (5.8) | `HT:orchestrator.py:67`. Gateway: `ops.py:1806` |
| `MEMORY_FILE` | `HT:gateway/ops.py:99` | Not moved. Loop code stops using it in step 4 (6.5), and the same change deletes it with the gateway (5.8) | `HT:cli.py:59-64`. Gateway: `ops.py:249`. Test: `test_loop_events.py:32`, `test_cli.py:41` |

- Not moved, but replaced in step 4: `ROLE_OPS`, `role_tools`, `TRACE_READER_ROLES`, `GATEWAY_SERVER` (`HT:gateway/ops.py`), and `MCP_MATCHER`, `SKILL_INSTALLER_TOOLS`, `hook_command` (`HT:gateway/hook.py`). Section 5 gives their replacements.
- `HT:quarantine.py` and `HT:job_drives.py` are loop code. They stay where they are.
- **Nothing is kept for the gateway** (decided by the owner). A constant or a function that only the gateway uses is not moved in this step, and it is not kept after the gateway. Step 4 deletes it with the gateway (5.8).
- The renderer of a trace as text (`TraceWriter`, `_messages_text`, `_header`, `_system_text`) is not moved. Kiln has its own copy since phase 2. HT's copy goes with the gateway in step 4.
- Done when: `grep -rn "kiln_harness_tuner.gateway" HT: --include=*.py` finds only lines inside `gateway/`, the lines of section 5, the imports of the three constants that are not moved (`HT:reconcile.py:44`, `HT:orchestrator.py:67`, `HT:cli.py:59-64`), and `HT:knowledge/__main__.py:25`. Step 4 removes each of these lines (5.8).

## 3. Phase 4, step 3: the role files

### 3.1 The source files and their targets

All targets are in `SKILL/references/client_guidance/harness_tuner/`. Source paths are under `HT:agent_files/skills/`. The sizes are Unicode characters, as Kiln's size test counts them.

| Source | Characters | Target file | Source part |
|---|---|---|---|
| `kiln-harness-tuner-batch-selection/SKILL.md` (the planner) | 76,679 | `planner.md` | From the start to the end of "Screening in code" (lines 1-357, about 23,100 characters) |
| | | `planner_candidates.md` | "Step 1 — Generate candidates", "Unmeasured issues", "Smells", "Step 2 — Weigh value and cost", "Step 3 — Cohesion and sequencing" (lines 358-766, about 25,700) |
| | | `planner_batch.md` | "Step 4 — Assemble the batch" (lines 767-1043, about 18,600) |
| | | `planner_plan_output.md` | "Merge timing", "Wrap-up wave", "Returning the plan", "Related" (lines 1044-1195, about 9,400) |
| `kiln-harness-tuner-experiment-build/SKILL.md` (the builder) | 20,638 | `builder.md` | Whole |
| `kiln-harness-tuner-experiment-build/references/merging.md` | 5,541 | `builder_merging.md` | Whole |
| `kiln-harness-tuner-experiment-build/references/skill-authoring.md` | 9,708 | `builder_skill_authoring.md` | Whole |
| `kiln-harness-tuner-experiment-analysis/SKILL.md` (the analyst) | 25,383 | `analyst.md` | Whole |
| `kiln-harness-tuner-probe/SKILL.md` | 6,798 | `probe_agent.md` | Whole |
| `kiln-harness-tuner-baseline-review/SKILL.md` | 6,878 | `baseline_reviewer.md` | Whole |
| `kiln-harness-tuner-promote/SKILL.md` | 16,538 | `promoter.md` | Whole |
| `kiln-harness-tuner-report/SKILL.md` | 21,592 | `report_agent.md` | Whole |
| `kiln-harness-tuner-knowledge/references/planner.md` (the planner's entry text) | 3,095 hand-written | `planner_knowledge.md` | Only the hand-written text that Kiln's index does not hold, about 1,200 characters: the opening paragraph, and steps 1 and 4 of the list "How to use the knowledge" (read the playbooks of the kind `order` before you plan; reach a technique through a playbook or a smell). About 1,900 characters are **not ported** (decided by the owner): steps 2, 3 and 5 of the list, the paragraph on the `technique` field and the paragraph on task shapes. `references/improving_agents/index.md` holds the same text: the steps and the `technique` field in its section "How to read these documents", and the task shapes in "The parts". The file points to "How to read these documents" in their place. Each of the six generated tables becomes a pointer to the section of the same name in the index |
| `kiln-harness-tuner-knowledge/references/builder.md` | 1,382 hand-written | `builder_knowledge.md` | The hand-written text. The `techniques` table becomes a pointer to "Techniques" of `references/improving_agents/index.md`. The `levers` table becomes a pointer to `references/levers/index.md`, whose column "API docs" takes the place of the column "Gateway operations" |
| `kiln-harness-tuner-knowledge/references/analyzer.md` | 1,316 hand-written | `analyst_knowledge.md` | The hand-written text. Two pointers: "Failure patterns" and "Eval problems" of the index |
| `kiln-harness-tuner-knowledge/references/smells.md` | 1,127 hand-written | `baseline_reviewer_knowledge.md` | The hand-written text. The `smells-detail` table becomes a pointer to "Smells" of the index. The sentence on the column "Detected by" changes: the smells that code detects are the ones in the input's `detections` |
| `kiln-harness-tuner-knowledge/references/report.md` | 804 hand-written | `report_knowledge.md` | The hand-written text. The `playbooks` table becomes pointers to the five playbook sections of the index |
| `kiln-harness-tuner-knowledge/references/technique-index.md` | 500 hand-written | None | Kiln's index holds the same rule in "The parts". A link to this file becomes `references/improving_agents/index.md` |
| `kiln-harness-tuner-knowledge/SKILL.md` | 4,575 | None | Kiln's index holds this text since the MCP project ("How to read these documents", "The parts"). A link to it becomes `references/improving_agents/index.md` |
| `kiln-harness-tuner-gateway/SKILL.md` | 28,071 | `every_role.md` | Not ported. A new file takes its place (3.6) |
| (none) | — | `harness_tuner_agents.md` | New: the entry file (3.7) |

- The folder has 19 files. The 12 role files hold about 190,000 characters of ported text.
- The five `…_knowledge.md` files hold about 5,800 characters of ported text. Their sources have 7,724 hand-written characters; the 1,900 characters of the planner's entry text that Kiln's index holds are not ported.
- No target file name is the name of an HT prompt template (`probe.md`, `baseline_review.md`, `report_writer.md` and the others). The role files name those templates in prose. Kiln's rule `tree-bare-name` reports a bare name that exactly one file of the tree has.
- The planner's split is at `## ` headings only. No section is cut. Each part is under 26,000 characters, so that the longer endpoint paths still fit in 30,000.
- A link between two parts of the planner's file names the full path of the other part.
- `describe_eval` has no role file. Its procedure is its prompt (section 4).

### 3.2 Front matter and first line

- Each file has front matter with exactly `name` and `description`. `name` is the file stem. `description` is one sentence that says which HT role reads the file and what it holds. For a `SKILL.md` source, it is the description of the HT skill, cut to that.
- The first line after the front matter is the same in each file: "For the agents of Kiln Harness Tuner. A chat client does not need this file."
- Each file that has split wording names `references/knowledge/train_val_test.md` once, in one added sentence: "The split rule is in `references/knowledge/train_val_test.md`. Where it and this file differ, this file wins."

### 3.3 What breaks Kiln's checks today, and the fix

| Rule (`MCP/skill_checks/tree_check.py`) | What breaks | Fix |
|---|---|---|
| Size, 30,000 characters (`test_shipped_skill.py:1223-1231`) | The planner's file, 76,679 | The four files of 3.1 |
| `tree-front-matter` (`:628-674`) | Each source. The `SKILL.md` files have the skill's name as `name`. Two have a third key, `metadata`. The reference files and the entry files have none | The front matter of 3.2. The `metadata` key goes |
| `tree-call-syntax` (`:57-60`, `:498-507`) | `skill-authoring.md` lines 42, 50, 114, 181: `skill(name='<name>')`, the call that the task's own model makes | Kiln's wording for the same call (`SKILL/references/knowledge/adding_skills.md:57`): the `skill` tool with `name="<name>"`, and with `resource="references/<path>"` for a reference file |
| `tree-test-split` (`:553-571`) | `experiment-build/SKILL.md:294`: "Never pass `split=val` or `split=test` to any eval API" | "Pass `split=train` to an eval call, and no other split". Section 4 has the rest of this rule |
| `tree-test-split`, second part | A file that names the endpoint doc of a summary route must name the split rule file. Nothing breaks after the port: `promoter.md` and `report_agent.md` name no such doc, because the val tables are in the input (3.4) | — |
| `tree-split-pointer` (`:541-551`) | Split wording with no pointer: the planner's file (12 lines), the report file (3), the analyst's (1), `skill-authoring.md` (1), three entry files (1 each) | The sentence of 3.2 |
| `tree-path` (`:438-453`) | `references/planner.md`, `references/builder.md`, `references/analyzer.md`, `references/smells.md`, `references/merging.md`, `references/skill-authoring.md`, `references/playbooks/dealing-with-train-wins-rejected-at-val.md` | The target path of 3.1, or the path in Kiln's knowledge: `references/improving_agents/playbooks/…`, `references/improving_agents/techniques/…`, `references/levers/…` |
| `tree-path` | Example paths of a task's own skill in `skill-authoring.md`: `references/returns.md`, `references/policies` | Two pairs in `IGNORED_REFS` (`tree_check.py:204-210`) for `builder_skill_authoring.md`, as the help article on skills has today |
| `tree-relative` (`:455-483`) | `../kiln-harness-tuner-experiment-build/references/merging.md`, `../../kiln-harness-tuner-experiment-analysis/SKILL.md`, `../SKILL.md`, `playbooks/….md`, `technique-index.md` | The full path from the skill root |
| "A chat file is named only for a chat" (`test_shipped_skill.py:1184-1196`) | Nothing today. `every_role.md` names the chat folder | Its sentence holds the words "in a chat with a user" (3.6) |
| Banned terms of the scopes `tree` and `guidance`; "applies when running"; app links; carriage returns | Nothing | — |

### 3.4 The 54 gateway tools: what the text says after the port

A role file never names a gateway tool after the port. Each name becomes the text of this table. "Sequence" means that the role file, or `every_role.md`, teaches the calls in order. A route of phase 2 has an endpoint doc when phase 2 is merged. Its name follows the rule of the API reference: the method, then the path with each run of other characters as `_`.

| # | Gateway tool | After the port |
|---|---|---|
| 1 | `ping` | `D/get_ping.md`. Only the preflight prompt uses it |
| 2 | `get_task` | `D/get_api_projects_project_id_tasks_task_id.md` |
| 3 | `list_run_configs` | `D/get_api_projects_project_id_tasks_task_id_run_configs.md` |
| 4 | `get_run_config` | Sequence: the list of 3, then the row with the id (a `jq_filter`). Kiln has no route for one run config |
| 5 | `list_prompts` | `D/get_api_projects_project_id_tasks_task_id_prompts.md` |
| 6 | `get_prompt_text` | `D/get_api_projects_project_id_tasks_task_id_gen_prompt_prompt_id.md` |
| 7 | `list_models` | `D/get_api_model_info_models.md`. The models a run may use are in the input, `allowed_models` |
| 8 | `get_model_details` | `D/get_api_model_info_model_details.md` |
| 9 | `list_providers` | `D/get_api_model_info_providers.md` |
| 10 | `list_evals` | `D/get_api_projects_project_id_tasks_task_id_evals.md`. The count `train_items` is gone |
| 11 | `get_eval` | `D/get_api_projects_project_id_tasks_task_id_evals_eval_id.md` |
| 12 | `get_eval_config` | `D/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id.md` |
| 13 | `list_specs` | `D/get_api_projects_project_id_tasks_task_id_specs.md` |
| 14 | `get_spec` | `D/get_api_projects_project_id_tasks_task_id_specs_spec_id.md` |
| 15 | `get_train_results` | Sequence: read the eval (11) for `current_config_id`; then `D/get_api_projects_project_id_tasks_task_id_evals_eval_id_eval_config_eval_config_id_run_config_run_config_id_results.md` with `split=train`; save a long answer to a file. For one trace, the trace as text (16). The statistics files are written by loop code (6.6) |
| 16 | `get_task_run` | `D/get_api_projects_project_id_tasks_task_id_runs_run_id.md`, and the trace as text: `D/get_api_projects_project_id_tasks_task_id_runs_run_id_trace_text.md`. The baseline reviewer's file names only the second: `tuner_review` has no read of a whole run |
| 17 | `list_train_items` | Sequence: read the eval (11); take the filter id of its train split; then `D/get_api_projects_project_id_tasks_task_id_eval_inputs.md` with `filter_id`. The probe's items are in its input, `train_inputs` |
| 18 | `get_train_expected` | `D/get_api_projects_project_id_tasks_task_id_eval_inputs_eval_input_id.md`: the field `reference` |
| 19 | `memory_list` | `D/get_api_projects_project_id_memories.md`, by the rules of `references/knowledge/memory.md` |
| 20 | `memory_get` | `D/get_api_projects_project_id_memories_by_ids.md` |
| 21 | `memory_summary` | `D/get_api_projects_project_id_memories_summary.md` |
| 22 | `memory_create` | `D/post_api_projects_project_id_memories.md` |
| 23 | `memory_update` | Sequence: read the record (20), then `D/patch_api_projects_project_id_memories_memory_id.md` |
| 24 | `list_code_tools` | `D/get_api_projects_project_id_code_tools.md` |
| 25 | `get_code_tool` | `D/get_api_projects_project_id_code_tools_code_tool_id.md` |
| 26 | `list_skills` | `D/get_api_projects_project_id_skills.md` |
| 27 | `get_skill` | `D/get_api_projects_project_id_skills_skill_id.md` |
| 28 | `get_skill_content` | `D/get_api_projects_project_id_skills_skill_id_content.md` |
| 29 | `list_available_tools` | Sequence of three: `D/get_api_projects_project_id_available_tools.md`; `D/get_api_projects_project_id_openenv_servers.md`; for each server, `D/get_api_projects_project_id_openenv_servers_openenv_server_id_tools.md` |
| 30 | `get_tool_definition` | `D/get_api_projects_project_id_tasks_task_id_tools_tool_id_definition.md`. For an OpenEnv tool id, the tools doc of its server (29) |
| 31 | `list_rag_configs` | `D/get_api_projects_project_id_rag_configs.md` |
| 32 | `get_rag_config` | `D/get_api_projects_project_id_rag_configs_rag_config_id.md` |
| 33 | `rag_search` | `D/post_api_projects_project_id_rag_configs_rag_config_id_search.md` |
| 34 | `list_documents` | `D/get_api_projects_project_id_documents.md` |
| 35 | `get_kiln_task_tool` | Sequence of four: `D/get_api_projects_project_id_tool_servers_tool_server_id_config.md`; then, for the task that the tool calls, the task (2), its run configs (3) and its prompt (6). The file keeps the gateway's rule in words: read the prompt only when it is a saved prompt, a prompt frozen on a run config, or a generator that reads no stored run |
| 36 | `create_run_config` | `D/post_api_projects_project_id_tasks_task_id_run_configs.md`. One call. The agent builds the whole body from the parent's properties, changes only its lever, and names the parent in `provenance.derived_from_ids`. The output mode follows `references/levers/output_mode.md`. Loop code checks the result (6.1) |
| 37 | `rename_run_config` | `D/patch_api_projects_project_id_tasks_task_id_run_configs_run_config_id.md`, with the name only. Kiln's route can also set `starred` and the prompt's name; the file says to send neither |
| 38 | `create_prompt` | `D/post_api_projects_project_id_tasks_task_id_prompts.md` |
| 39 | `run_task` | Sequence: `D/post_api_jobs_evals_run.md` with `judge: false`, `split: "train"` and `item_ids`; `D/post_api_jobs_wait.md`; after a 504, `D/get_api_jobs_id.md`; for an error, `D/get_api_jobs_id_errors.md`. The job's result names the run of each item. Read it as 16 says |
| 40 | `create_code_tool` | `D/post_api_projects_project_id_code_tools.md` |
| 41 | `archive_code_tool` | `D/post_api_projects_project_id_code_tools_code_tool_id_archive.md` |
| 42 | `test_code_tool` | `D/post_api_projects_project_id_test_code_tool.md` |
| 43 | `trust_code_tools` | Loop code does this now (6.3). The text says: trust is granted before your session starts |
| 44 | `archive_skill` | `D/patch_api_projects_project_id_skills_skill_id.md`, with `is_archived` only. Kiln's route can also set the skill's name; the file says not to |
| 45-51 | `create_spec`, `create_eval`, `add_eval_items`, `create_eval_config`, `set_current_eval_config`, `test_judge`, `run_train_eval` | Gone. Only the eval-building role had them |
| 52 | `get_val_summary` | Loop code does this now: the tables are in the input (`candidates` for the promoter, `val_tables` for the report writer, 6.4) |
| 53 | `compute_statistics` | `D/post_api_statistics.md`. The route is in `tuner_val` only |
| 54 | `get_answer_part` | Gone. `references/knowledge/api_docs/calling_the_kiln_api.md` has `body_limit`, `jq_filter` and `save_to_tmpfile` |
| — | `install_skill_bundle` (skill installer) | Sequence: write the skill folder in the scratch folder; then `D/post_api_projects_project_id_skills_from_folder.md` with its path |
| — | `export_skill_bundle` (skill installer) | `D/get_api_projects_project_id_skills_skill_id_files.md` and `D/get_api_projects_project_id_skills_skill_id_files_path.md`. The two routes are in `tuner_build` only, so only the builder's files name them |

- The 48 endpoint docs of existing routes that the table names are in the tree today. The docs of the phase 2 routes do not exist yet.
- An answer of the gateway had the gateway's own field names. After the port the agent reads Kiln's answer. Where a role file names a field of a gateway answer (`trace_path`, `trace_summary`, `dropped`, `carried_properties`), the sentence is rewritten for Kiln's answer, and the sentence diff lists it under the class "gateway tool".
- **The val role.** `tuner_val` also has the four summary routes and the paired comparison (functional spec 5.2 and 6.2); the promoter's and the report writer's files are ported as written and do not name them, because the val tables are in the input.
- **The smell check and the detectability read** are in no tuner role. Loop code puts the detections and the detectability rows in the agents' input, as today. So no role file names the two routes.
- **The two run lists** (`GET BASE/runs` and `GET BASE/runs_summaries`) are in no tuner role (`roles.md`, 3.5), so no role file names them.

### 3.5 The removed HT skills and the Kiln files that replace them

| HT skill | Size in HT | Kiln file that a role file names in its place | Found |
|---|---|---|---|
| `memory` | 1 file, 96 lines | `references/knowledge/memory.md`. The record formats are in `references/knowledge/memory_formats/` (5 files) | Yes |
| `kiln-api` | 291 files, 23,588 lines | `references/knowledge/api_docs/calling_the_kiln_api.md`, `references/knowledge/api_docs/api_index.md`, and one endpoint doc for each route | Yes |
| `kiln-harness-tuner-code-tool-authoring` | 10 files, 1,068 lines | `references/knowledge/code_tool_authoring.md`, with the 8 templates of `references/knowledge/code_tool_wrappers/` | Yes |
| `experiment-costing` | 1 file, 264 lines | `references/knowledge/experiment_costing.md` | Yes |
| `kiln-task-setup` | 1 file, 60 lines | No single file. Its facts are in three files (`MCP/skill_checks/test_shipped_skill.py:341-355`). The builder's file names the skill for the build of a run config, so its target is `references/knowledge/model_create_configs.md`. For a fact about tools, `references/knowledge/tools.md`. For a fact about the task, `references/knowledge/create_task.md` | In parts |
| `kiln-harness-tuner-knowledge` | 81 files, 7,236 lines | `references/improving_agents/index.md` and `references/levers/index.md`, and the documents they list | Yes |
| `kiln-harness-tuner-gateway` | 1 file, 407 lines | `references/client_guidance/harness_tuner/every_role.md` (3.6) | New |

### 3.6 The shared file: `every_role.md`

It takes the place of the gateway skill. It is new text, at most 30,000 characters. It names no tool by name: Kiln's check keeps the skill tool's name out of every file but `SKILL.md`, and the API tool is named by the knowledge file that explains it. Its sections:

1. **Who you are.** One paragraph, from `HT:agent_files/AGENTS.md`: what Kiln Harness Tuner is, and that each agent is one session with one job.
2. **You are not interactive.** There is no user. Never ask a question. Put an open question in the field your role file names. Ignore an instruction of any skill file to ask the user.
3. **Your role file wins.** Where your role file and another file of this skill differ, follow your role file. Where your prompt and your role file differ, follow your prompt.
4. **Files that are not for you.** "The files under `references/client_guidance/chat/` are for an agent in a chat with a user. Do not read them."
5. **How you reach Kiln.** Read `references/knowledge/api_docs/calling_the_kiln_api.md` before the first call. Read the endpoint doc before you call its endpoint. The ids of the project and the task are in your prompt; put them in each path. You have no other way to Kiln: the project's files are not readable and your shell has no network.
6. **Long answers.** `body_limit`, `jq_filter` and a saved file. A saved file is in a folder that only sessions of your connection's role can read. Search it with your file tools.
7. **What your connection refuses, and why.** Per Kiln role, in words, with a pointer to `references/knowledge/train_val_test.md`: item data of val and test; numbers of val and test (the val readers see val numbers); for the three train-side roles, the memory record tagged `val`, which is hidden, and a write of the tag `val` or `baseline`, or an update of a record that carries one of them; a route that is not in your role, such as a delete, a change of the task or of an eval, and the plain run route. The `baseline` record is not hidden: the prompt of a train-side agent says never to read it, and that is guidance (4.2). A refusal is an answer. Do not look for another way. Say what you needed in what you return.
8. **The owner's restrictions.** The builder and the probe get the allowed models in their input, and their role file and prompt say to use no other. The locked tools are in the same input. Code checks each run config that a builder returns (6.1).
9. **Sequences.** The Kiln roles do not all have the routes of each sequence. So each sequence names the Kiln roles that have its routes (`roles.md`, 3.3):
   - One run config by id (tool 4): all four roles.
   - Train results and the trace as text (15, 16): `tuner_build`, `tuner_plan` and `tuner_review`. The read of a whole run: `tuner_build` and `tuner_plan` only.
   - The train items of an eval (17): `tuner_build`, `tuner_plan` and `tuner_review`.
   - An update of a memory record (23): `tuner_build` and `tuner_plan`.
   - The list of available tools (29): `tuner_build`, `tuner_plan` and `tuner_review`.
   - A task that is used as a tool (35): `tuner_build` and `tuner_plan`.
10. **Running a train item** (the roles of `tuner_build` only): the sequence of tool 39. The wording that the owner approved (4.2): "The only eval job you start is a run of train items without a judge (`judge: false`, `split: "train"`, `item_ids`). Never start a judged eval job." This is guidance. Kiln's eval job route has no rule for the build role (the rule on blocking). The file says nothing of `concurrency`: nothing is passed to agents (6.2).
11. **Trace statistics.** `<scratch>/traces/<run_config_id>/_stats.md` and `_stats.json` are written by code before your session (6.6).

### 3.7 The entry file: `harness_tuner_agents.md`

1. The first line of 3.2.
2. **Start here.** Read `references/client_guidance/harness_tuner/every_role.md`, then the file of your role. Your prompt names it.
3. **The files of this folder.** One table: each file of the folder in a code span, the HT role that reads it, and "Read it when". A test requires each file of the folder in this table, as the chat guide's table is tested today.
4. **The knowledge.** `references/improving_agents/index.md` and `references/levers/index.md`. The `…_knowledge.md` file of your role says how your role uses them.

### 3.8 The line that `SKILL.md` gains

In "Who reads this skill", the bullet for a non-interactive agent gains one sentence at its end:

> An agent of Kiln Harness Tuner starts from `references/client_guidance/harness_tuner/harness_tuner_agents.md`.

`SKILL.md` names no other file of the folder. This one path makes each file of the folder reachable, through the table of the entry file.

### 3.9 The sentence diff

The port is checked by a sentence diff against HT's text at the pinned commit, the method of the MCP project's ports (`specs/projects/kiln_mcp_server/phase_8_revisit.md:234`).

1. Take each source at `d6a9534` and its target. Remove the front matter. Join wrapped lines. Split into sentences, list items and table rows.
2. Apply the mechanical changes to the source side: each gateway tool name to the text of 3.4; each old path to its new path; each removed skill name to the path of 3.5; the prose renames of Kiln's knowledge.
3. Diff the two lists. Each difference that is left gets one class.

| Class | What it allows |
|---|---|
| Gateway tool | A tool name, a field of a gateway answer or a gateway refusal becomes the endpoint doc, the sequence, or Kiln's answer |
| Path | A link to HT's knowledge copy, or to another HT skill, becomes a path of Kiln's skill |
| Removed skill | The name of a removed skill becomes the Kiln file of 3.5 |
| Rename | "arm" to "candidate", "probe run" to "quick check", "val gate" to "confirmation on val", in prose only. A field name of an input or an output does not change |
| Generated table | A generated table becomes a pointer to Kiln's index |
| Index repeat | One named removal: the part of the planner's entry text that Kiln's index holds (3.1, about 1,900 characters) is removed, and one pointer to the section "How to read these documents" of the index takes its place. No other source and no other sentence may have this class |
| Eval building | A sentence that exists only for the eval-building option is removed (8.2) |
| Check fix | A change that a rule of 3.3 needs, and the two added lines of 3.2 |
| Split | A link between two parts of the planner's file |

- A pass: each difference has a class, and no sentence of a source is missing from its target without one. The class "Index repeat" is the one named removal of text that is not for the eval-building option.
- The output of the diff, with the class of each difference, is kept in `specs/projects/harness_tuner_in_kiln/phase_4_role_file_diff.md`. The script is written for this one use. Where the MCP project kept its script is not verified.
- The prose renames come from Kiln's knowledge. The reviewer of the phase reads each "Rename" difference, because a renamed word can also be a field name.

### 3.10 Kiln skill checks and tests for the new folder

Added to `MCP/skill_checks/test_shipped_skill.py`, beside the tests of the chat folder (`:1018-1196`):

| Test | What it asserts |
|---|---|
| `test_each_harness_tuner_file_opens_with_its_line` | The first line of 3.2, for each file of the folder |
| `test_the_entry_file_lists_every_harness_tuner_file` | Each file of the folder is in the entry file's table, in a code span |
| `test_skill_md_names_only_the_entry_file_of_the_harness_tuner_files` | `SKILL.md` names exactly one path of the folder |
| `test_no_harness_tuner_file_names_a_chat_file` | No file of the folder names a file under `references/client_guidance/chat/`. `every_role.md` names the folder, with the words "in a chat with a user" |
| `test_every_role_has_its_parts` | The 11 section headings of `every_role.md`, in order |

Added to `MCP/skill_checks/tree_check.py`:

- A scope `harness_tuner` of `BANNED_TERMS`, applied to the new folder: the 54 gateway tool names, `gateway`, `skill installer`, `install_skill_bundle`, `export_skill_bundle`, and the seven HT role skill names. This makes "no gateway tool name is left" a check of every build.
- The two `IGNORED_REFS` pairs of 3.3.

Added to Kiln's API tests (a new file beside the role tests of phase 3):

- `test_each_role_file_names_only_routes_of_its_kiln_role`. For each role file, each endpoint doc that it names is the doc of a route that is in the file's Kiln role. The map from a file to its Kiln role is a constant of the test. `every_role.md` is tested section by section: each section, and each sequence of the section "Sequences", is tested against the Kiln roles that it names (3.6). A section that names no role is tested against all four roles.

The existing checks cover the rest: the size limit, the front matter, paths, reachability. `.agents/skills/knowledge-maintenance/SKILL.md` gains one row for the new folder in its table of places (`:54`).

## 4. Phase 4, step 4: the prompts

The prompt of a session is its template (`HT:agents/<role>.md`) and a shared tail that the dispatcher adds (`HT:dispatch/claude_cli.py:932-961`).

### 4.1 The shared tail

The tail keeps the target block, the input and the output rules. Its two sentences on the gateway change:

- "use these ids for every gateway operation; never guess" becomes "put these ids in the path of every call to the Kiln API; never guess".
- "Reach the project through your gateway operations only: …" becomes one new block, `## Kiln`:
  - "You have two tools: `call_kiln_api` and `kiln_skill`."
  - "To read a path of the Kiln skill, call `kiln_skill` with that exact path as `path`." This sentence is here, in HT's own text, because Kiln's check keeps the tool's name out of the skill's files.
  - "First read `references/client_guidance/harness_tuner/every_role.md`. Then read your role file, which this prompt names."
  - "The project's files are not readable in this session, and your shell has no network. Your connection refuses the val and test data that your role may not read. A refusal is final."
- The host and the project path stay out of the prompt (`_PROMPT_EXCLUDED`, `:723-725`). The URL is in the MCP config only.

### 4.2 Each template

"Load the `…` skill and follow it exactly" becomes "Read `<path>` and follow it exactly" in each template that has a role file.

| Template | Names after the change | Other changes | Hard rules that stay |
|---|---|---|---|
| `batch_plan.md` | `planner.md` and its three other parts, each at the step that needs it; `planner_knowledge.md` in place of `references/planner.md` | "with your gateway operations" (`:6`) becomes "with the Kiln API". The paragraph "Eval building is experimental" and the paragraph on `dropped_eval_items` go (`:27-46`). The sentence that the gateway refuses a locked tool is reworded: code refuses it | Never query `tags=val`. Never read the `baseline` record. Never pass `split=val` or `split=test`. Never ask a human. Discovery memory writes only |
| `create_experiment_rc.md` | `builder.md`; `builder_merging.md` for a merge; `builder_skill_authoring.md` for a skill item; `references/knowledge/code_tool_authoring.md` for a tool item; `builder_knowledge.md` in place of `references/builder.md` | New paragraph on `allowed_models` and `locked_tools` (6.2). "sanity-smoke it" names the sequence "Running a train item" of `every_role.md` | Additive, never change the parent. Stamp provenance. Never touch evals, splits, issue states or other experiments' artifacts. Never query `tags=val`. Never read the `baseline` record. The rule on eval jobs changes (below) |
| `probe.md` | `probe_agent.md` | "(the gateway's `run_task`, after `create_run_config` for the fork)" becomes "(create the fork, then run each item: `every_role.md`, 'Running a train item')". "reading the trace files it names (`trace_path`…)" becomes "reading the trace of each run as text; save it to a file and search it". New paragraph on `allowed_models` and `locked_tools` (6.2). "no judge, no eval job, no measurement" (`:16`) takes the wording on eval jobs below | No measurement, no experiment memory. Never read val or test eval inputs. Never touch evals or splits. Never set the task's default run config. Keep the parent's model, provider, thinking level and sampling |
| `analyze_experiment_results.md` | `analyst.md`; `builder_merging.md` for a merge item; `analyst_knowledge.md` in place of `references/analyzer.md` | None | Train side only. Never query `tags=val`. Never read the `baseline` record. Never pass `split=val` or `split=test`. Never edit a run config or an eval. Discovery writes only |
| `baseline_review.md` | `baseline_reviewer.md`; `baseline_reviewer_knowledge.md` in place of `references/smells.md` | One new line, decided by the owner: "Do not use expected outputs. Judge the design, not whether an answer is right." Nothing is blocked: the expected output of a train item is train data (the rule on blocking). The gateway gave this role no tool for it. The Kiln role `tuner_review` has the route that returns it (`roles.md`, 3.3, row 23) | Train records only: never pass `split=val` or `split=test`, never query `tags=val`, never read the `baseline` record. Do not diagnose why an item failed. Do not judge whether an answer is right. Do not plan, build, drive or measure. Write nothing |
| `describe_eval.md` | No role file. The three reads name their endpoint docs: tools 11 and 10, 12, 14 and 13 of 3.4 | The two paragraphs on the gateway (`:23-36`) go. The shared tail and `every_role.md` say the same. The fallback order stays: the single read, then the list | Write nothing. Report `failed_expected` only after both reads failed |
| `promote_best.md` | `promoter.md` | None. The val tables are in the input today | No write of any kind. Never start an eval job. Never item-level or trace-level val detail in the rationale |
| `report_writer.md` | `report_agent.md`; `report_knowledge.md` in place of `references/report.md` | "(`memory_list`, `memory_get`, `get_val_summary`; …)" becomes "(the memory routes; the val tables of the last gate are in your input, `val_tables`)" | Reading is the only API activity. No file writes, no memory writes, no eval jobs |
| `integrity_review.md`, `generality_review.md` | No change | No change | No change |
| `eval_build.md` | Deleted (8.2) | — | — |

**The rule on eval jobs changes for two roles.** The builder's file says today "never invoke eval jobs at all" (`kiln-harness-tuner-experiment-build/SKILL.md:294-295`). The probe's template says "no judge, no eval job, no measurement" (`HT:agents/probe.md:16`). After the port, the run of a train item is an eval job. The new wording, in the two role files, in `every_role.md` and in the two templates: "The only eval job you start is a run of train items without a judge (`judge: false`, `split: "train"`, `item_ids`). Never start a judged eval job." The intent of the rule does not change. Its wording does. The owner approved this wording on 2026-11-29 (architecture, section 10), as the functional spec (section 2) requires for a rule of the method.

**The wording is guidance, and no block stands behind it.** The build role has the eval job route with no rule on `judge` and no rule on `split` (the rule on blocking; `roles.md`, section 10). If an agent starts a judged job, or a job on val or test, the withheld data stays withheld: the role cannot read the rows, the traces or the numbers of a val or test split.

**"Never read the `baseline` record" is guidance too.** The Kiln roles have two settings on memory tags (architecture, section 10; functional spec, 5.3). The `val` record is hidden from the three train-side tuner roles. Those roles cannot write the tags `val` and `baseline`, nor update a record that carries one of them. The `baseline` record is not hidden, as the gateway does not hide it today. So the prompts of the train-side agents still say never to read it, and no block stands behind that sentence.

## 5. Phase 4, step 4: the dispatch

### 5.1 The roles in one place

New module `HT:dispatch/kiln_roles.py`. It replaces what the dispatchers took from `gateway/ops.py` and `gateway/hook.py`.

```
KILN_SERVER = "kiln"
KILN_TOOLS = ("call_kiln_api", "kiln_skill")
KILN_ROLE = {
    "create_experiment_rc": "tuner_build", "probe": "tuner_build",
    "batch_plan": "tuner_plan", "analyze_experiment_results": "tuner_plan",
    "baseline_review": "tuner_review", "describe_eval": "tuner_review",
    "promote_best": "tuner_val", "report_writer": "tuner_val",
    "preflight": "tuner_review",
}
STATS_READER_ROLES = frozenset({"batch_plan", "create_experiment_rc", "probe",
                                "analyze_experiment_results", "baseline_review"})
```

- `STATS_READER_ROLES` is `TRACE_READER_ROLES` of today (`HT:gateway/ops.py:2114-2116`) without `eval_build`. It is a constant now, because no tool list remains to compute it from.
- The preflight uses `tuner_review`: it writes nothing. `GET /ping` is in all four tuner roles.

### 5.2 The call to `/api/mcp/info` at run start

- New function `fetch_mcp_info(kiln_host)` in `HT:kiln.py`. It calls `GET /api/mcp/info` with no role and returns, for each Kiln role, the three values of the answer's `roles` list: `url_path`, `saved_files_folder` and `saved_files_folder_real`.
- It is called in `cli._run` before `render_run_configs` (`HT:cli.py:1610`). The run's Kiln client is opened only at `:1623`, so this call opens a client of its own for one request.
- The URL of a role is `target.kiln_host.rstrip("/")` and the role's `url_path`.
- The run stops before its first session, with an instructive message and no traceback, when one of these holds:
  - The route answers 404, or Kiln does not answer. The message says that the Kiln app at the host is not the release that holds this harness-tuner, or is not running.
  - The answer lacks one of the four tuner roles.
  - A `saved_files_folder_real` of the answer is not a folder on this machine. The message says that HT and Kiln must run on one machine as one user.
- HT never guesses Kiln's temp folder.

### 5.3 The MCP config files

`render_run_configs` (`HT:cli.py:991-1250`) still writes `mcp_config.json` (the preflight) and one `mcp_config.<role>.json` for each other key of `KILN_ROLE`.

| Place | Today | After |
|---|---|---|
| `HT:cli.py:1041-1098` (`gateway_server`, `installer`, `write_mcp`) | Two stdio servers | `write_mcp` writes `{"mcpServers": {"kiln": {"type": "http", "url": <the role's URL>}}}`. `gateway_server` and `installer` go |
| `HT:cli.py:1100-1103` | Loops over `ROLE_OPS` | Loops over `KILN_ROLE` |
| `HT:cli.py:964-988` (`GATEWAY_MODULE`, `INSTALLER_MODULE`, `python_module_command`) | Used for the servers and the hook | Only `python_module_command` stays, for the hook |
| `render_run_configs` arguments `model_policy`, `max_concurrent_evals` (`:997-998`) | Passed to the gateway | Go. `--max-concurrent-evals` stays an option: it applies to the eval jobs that loop code starts (`HT:cli.py:1311`). Nothing is passed to agents (6.2) |

### 5.4 The tool allow lists, for each CLI

| CLI | Place | After |
|---|---|---|
| Claude Code | `HT:dispatch/claude_cli.py:43`, `:147-167` (`DEFAULT_ALLOWED_TOOLS`) | For each key of `KILN_ROLE`: `mcp__kiln__call_kiln_api`, `mcp__kiln__kiln_skill`, and `Read`, `Grep`, `Glob`, `Bash` (not for `preflight`). The two installer tools go. The two no-tool roles keep an empty list |
| Claude Code | The hook: `HT:cli.py:1115-1132`, `:1208`, `:1230`, `:1237`; `HT:gateway/hook.py` | New module `HT:dispatch/mcp_hook.py`, started as `<python> -P -m kiln_harness_tuner.dispatch.mcp_hook --role <role>`. It allows an `mcp__` tool only when the role is a key of `KILN_ROLE` and the tool is one of the two names. Role `none` blocks each MCP tool, as today |
| Claude Code | `HT:cli.py:1167-1168`: the deny of `mcp__kiln_api_mcp` | Goes. That server is removed (8.1) |
| Codex | `HT:dispatch/codex_cli.py:364-389` (`_mcp_servers`) | A `url` entry gives `{url, enabled_tools = ["call_kiln_api", "kiln_skill"], default_tools_approval_mode = "approve", startup_timeout_sec, tool_timeout_sec}`. No `command`, `args` or `env`. `_mcp_env` (`:352-362`) and `mcp_tool_names` (`:222-231`) go |
| OpenCode | `HT:dispatch/opencode_cli.py:274-290` (`_mcp_servers`), `:296-306` | A `url` entry gives `{"type": "remote", "url", "enabled": true, "oauth": false, "timeout": MCP_TIMEOUT_MS}`. The permission allows `kiln_call_kiln_api` and `kiln_kiln_skill` by name. No wildcard |

### 5.5 Read access to the folder of saved files

Each session with a connection may read the folder of its Kiln role and no other folder of Kiln's temp folder. The API tool returns a path under `saved_files_folder`. On macOS that path is behind a link, and `saved_files_folder_real` is the real one. Each rule below is written for both forms when they differ. Kiln's temp folder is the parent of the role folders.

| CLI | Place | Change |
|---|---|---|
| Claude Code | `HT:cli.py:882-925` (`read_fence_for`), `:1105-1113`, `:1193-1194`, `:1233-1249` | The fence gains Kiln's temp folder as a denied tree, for each settings file. A `Read(...)` deny has no allow override (`ReadFence.rule_paths`, `:855-879`). So for a role with a connection, the temp folder is replaced by its entries that exist, without the role's folder: one `Read(//<entry>/**)` deny for each. The role's file also gains the allow rule `Read(//<role folder>/**)`, and in the sandbox part `denyRead` gains the temp folder and `allowRead` gains the role's folder. `settings.json` and `settings.readonly.json` deny the whole temp folder |
| Codex | `HT:dispatch/codex_cli.py:341-347` (`_trace_reads`), `:407` | `read_paths` gains the role's folder. The profile denies what it does not name |
| OpenCode | `HT:dispatch/opencode_cli.py:315-317` | `read_dirs` gains the role's folder. The config denies what it does not name |

- The deny rules of Claude Code name the folders that exist when the files are rendered. Kiln makes all six role folders when it starts, and `fetch_mcp_info` runs before the render, so each one exists. A request with no role saves no file, so there is no seventh folder.
- The dispatchers get the folders from `render_run_configs` for Claude Code, and from a new constructor argument, `role_folders: dict[str, Path]`, for Codex and OpenCode (`HT:cli.py:187-202` builds the dispatcher).
- A role that writes nothing (`READ_ONLY_ROLES`, `HT:dispatch/claude_cli.py:712-720`) still has no write access to scratch. A file that the API tool saves is written by Kiln, into Kiln's folder. For `tuner_val` that folder holds val numbers, and only the promoter and the report writer can read it.
- The roles of `STATS_READER_ROLES` keep the read of `<run>/scratch/traces/`, where loop code writes the statistics files (6.6).

### 5.6 The working folder, without the copied skills

`install_for_run` (`HT:cli.py:1536`) goes with the skill files (8.1).

| CLI | Today | After |
|---|---|---|
| Claude Code | The session runs in `<state>/agents/claude/<version>/`, which holds `.claude/skills/` and `CLAUDE.md` (`HT:dispatch/claude_cli.py:1554-1557`) | The session runs in `<state>/agents/claude/`, an empty folder that `cli._run` makes. The `Edit` deny on it stays. The two read allows for the skills and `CLAUDE.md` go (`HT:cli.py:920-924`) |
| Codex, OpenCode | `stage_workspace` links `.agents/skills` and copies `AGENTS.md` into the workspace (`HT:dispatch/codex_cli.py:180-195`) | `stage_workspace` only makes the workspace. The `skills_dir` entry of the profile (`:211`) and of the OpenCode config (`HT:dispatch/opencode_cli.py:126`, `:137-152`) goes, with the `skill` permission and the deny of the link folder |

### 5.7 The preflight

`ClaudeCliDispatcher.preflight` (`HT:dispatch/claude_cli.py:1099-1150`) still runs one small session before the first wave. Its prompt asks for two calls: the API tool with `GET /ping`, and the skill tool with the path of the entry file. The session returns the answer of the ping and the first line of the file. A failure is fatal, as today. The error text names Kiln's MCP server and the role URL in place of the gateway.

### 5.8 The gateway is deleted in the same change

Step 4 is one change (decided by the owner, 2026-11-29). It changes the prompts (section 4), the dispatch (5.1 to 5.7) and loop code (6.1 to 6.6). It deletes the gateway. It writes the role tests (9.4). Before this change the gateway is the only path, and it is whole. After it, HT has no gateway. No commit holds the gateway and the new path side by side.

A constant or a function that only the gateway used goes in this change too. It is not moved and not kept.

| What goes | Where |
|---|---|
| The gateway package: `__init__.py` (1 line), `errors.py` (7), `hook.py` (89), `model_info.py` (382), `models.py` (864), `ops.py` (2,144), `server.py` (135), and the part of `trace_files.py` that step 2 left (the file has 624 lines today). `trainset.py` is not in the package any more: step 2 moved it | `HT:gateway/` |
| The console script `harness-tuner-gateway-mcp` | `app/harness-tuner/pyproject.toml` (`:42`) |
| The gateway's tests, and the gateway tests of other files. 9.2 has the fate of each file. 9.4 has the place where the intent of each fence test went | `HT-tests:` |
| `GATEWAY_RUN_TAG`, its import and its place in `LOOP_TASK_RUN_TAGS`. Only the gateway wrote the tag (`HT:gateway/ops.py:1498`). The cost reconciliation reads only records that were made inside the run. So no record that it reads carries the tag after this change | `HT:reconcile.py:19`, `:44`, `:50-55` |
| `VAL_SUMMARY_FILE` and `write_val_summary` (6.4) | `HT:orchestrator.py:67`, `:1983-1993` |
| `MEMORY_FILE` (6.5) | `HT:cli.py:61`, `:1690` |
| `write_restrictions`, `load_tool_lock` and `RESTRICTIONS_FILE`. The start builds the tool lock in memory, as it does today when there is no run folder (`HT:orchestrator.py:3346-3347`) | `HT:restrictions.py:49`, `:388-425`; `HT:orchestrator.py:148`, `:3344-3345`; `HT:cli.py:143` |
| The copy of the model policy in the run folder. Only the gateway's `load_policy` read it | `HT:cli.py:1593-1598`; `HT:orchestrator.py:3418` |
| The snapshot of the model catalogue: the module `store.py` (39 lines: `write_catalog`, `load_catalog`, `CATALOG_FILE`) and its call. Only the gateway read the snapshot. The rest of the package goes when loop code stops using it (8.1, row 8) | `HT:model_catalog/store.py`; `HT:cli.py:88-92`, `:1588` |
| The entries of the run-folder files that only the gateway read or wrote: `gateway_created.jsonl`, `gateway_memory.jsonl`, `val_summary.json`, `model_policy.json`, `restrictions.json`, `model_catalog.json`. `train_set.json` stays: the generality check reads it | `RUN_DIR_ENTRIES` (`HT:cli.py:934-949`) |
| The rule `lever-ops` of HT's knowledge check, with its tests. The rule holds each lever document to the gateway's `OPS`, and it is the one import of the gateway in `HT:knowledge/`. The rest of `HT:knowledge/` goes in step 6 (8.1, row 3) | `HT:knowledge/__main__.py:20-28`; `HT:knowledge/check.py:268-277` |
| The gateway's row of the table of commands, and its line of "Internal commands" (8.3) | `HT-docs:cli.md` |
| The line of `gateway/` in the layout | `app/harness-tuner/AGENTS.md`; `HT-docs:architecture.md` |

- Done when: `grep -rn "kiln_harness_tuner.gateway\|test_gateway" app/harness-tuner --include=*.py` finds nothing, `pyproject.toml` of HT has no script of the gateway, and HT's suite passes.
- The word "gateway" is still in comments and in docs after this change. Step 6 updates the docs (8.3), and phase 5 searches for the word (10.1, C8).

## 6. Phase 4, steps 4 and 5: loop code

Parts 6.1 to 6.6 land with step 4, in one change with the prompts and the dispatch: the prompts of section 4 name the fields that these parts add, and step 4 takes away the gateway tools that these parts replace. The same change deletes the gateway (5.8). Part 6.7 and section 7 are step 5.

### 6.1 The check of each run config that an agent made

- **Place.** `HT:items.py`, after `_record_build` (`:807`) and before `_review_build` (`:817`). The same call after the rebuild, after `_record_build(…, rebuild=True)` (`:1404`). A reused run config (`existing_rc_id`, `:778-790`) takes the same path.
- **New function** `built_rc_refusal(ctx, rc_id, parent_rc_id) -> str | None` in `HT:orchestrator.py`, beside `policy_refusal` (`:3271`). It returns the first reason, in this order:
  1. The run config is not in the task's list, or its type is not `kiln_agent`.
  2. The model policy refuses its pair: `ctx.model_policy.refusal(provider, model)`, then the models that the preflight flagged, as `require_policy` does (`:3356-3372`). The baseline chain is exempt, as today.
  3. The parent check, with the rules of `HT:rc_inherit.py`. It calls `inherit(parent_properties, candidate_properties, RC_PROP_KEYS)`. An `InheritError` is a reason: a frozen property changed, or OpenRouter's zero data retention was dropped. It is the only reason of this check.
- **A run config that drops a property of its parent is not refused** (decided by the owner). `inherit` also returns the list `carried`: each property that HT does not manage, that the parent had, and that the candidate left out. A property in that list is not a reason. Code cannot know whether the agent meant to drop the property, and the removal can be the planned change. The gateway carried such a property in silence. Now the agent builds the whole body, and code refuses only the `InheritError` cases.
- **A frozen property that the candidate leaves out.** `inherit` copies a property that the candidate left out before it compares the frozen properties (`HT:rc_inherit.py:76-82`). So a call of `inherit` on the stored candidate would pass a candidate that leaves out a frozen property, or that leaves out `openrouter_routing` and with it the parent's zero data retention. The gateway never had this case: it created the run config from the merged properties. So the check does not use the merged properties. The comparison of the frozen properties (`HT:rc_inherit.py:84-95`, and `_check_routing`) becomes one function, `check_frozen(parent, props)`, which `inherit` calls as today, and the check calls it on the candidate's properties as Kiln stored them. A frozen property that was left out is then a changed one, and it is refused with the text of today. This is the rule of today for a frozen property, on what was really created. It does not touch the owner's decision above, which is about the properties that are not frozen. (A detail of this document; the owner was told.)
- **On a refusal.** The event `model_policy_refused` for reason 2, as today. A new event `built_rc_refused` with `item_id`, `rc_id` and `reason` for reasons 1 and 3. The check raises `ModelPolicyRefused` (`HT:analysis.py:165`) with the reason, so the item ends as it ends today when `rc_guard` raises inside the measurement (`HT:analysis.py:1280-1281`). There is no rebuild, as today for a run config that `rc_guard` refuses.
- **Not changed.** `rc_guard` still runs before each eval job. The tool lock keeps its check there and at the gate (`tool_lock_refusal`, `HT:orchestrator.py:3286-3312`; `:1421-1430`). No check is added when a run config is created, and none of an archive.
- **Not checked by code:** an agent's own quick runs. A probe makes a run config and runs it in its own session, and a builder can run its run config before it returns it. The owner accepted this (functional spec 6.4, loss 8).
- **Tests** (`HT-tests:test_items.py`): a build on a model outside the policy never reaches the review step; a build that changes a frozen property is refused; a build that leaves out a frozen property is refused; a build on OpenRouter that leaves out `openrouter_routing` when the parent asks for zero data retention is refused; a build that drops a property of its parent that is not frozen passes; a build that leaves OpenRouter and drops `openrouter_routing` passes; a reused run config is checked; the rebuild is checked.

### 6.2 Allowed models and locked tools for the builder and the probe

- **New fields** of `RcBuildInput` (`HT:schemas.py:1983-2001`) and of `ProbeInput` (`:2012-2020`), with the names and types of the planner's input (`:1911-1926`):

  ```
  model_policy: dict[str, Any] | None = None
  allowed_models: list[dict[str, Any]] = []
  flagged_models: list[str] = []
  restrictions: list[str] = []
  locked_tools: list[str] = []
  ```

- **Filled** by one new helper in `HT:orchestrator.py`, which returns the values that the planner's input gets today (`:1062-1070`). It is used at `HT:items.py:792`, at the rebuild (`:1365`) and at `:572`.
- **The prompts** (`create_experiment_rc.md`, `probe.md`) gain one paragraph:
  - "Use only a model of `allowed_models`." The builder's prompt adds: "Code refuses a run config on any other model after you return it." The probe's prompt does not: code does not check a probe's run config (6.1).
  - "When `locked_tools` is not empty: every new run config must keep these tools, with the same tool ids as the baseline run config. Do not drop one, do not replace one, and do not put one behind a code tool. Do not archive one of them."
- **The role files** (`builder.md`, `probe_agent.md`) say the same of the models: use a model of `allowed_models`, and no other. Their sentences on a model that the gateway refuses are rewritten for this, and the sentence diff lists them under the class "Gateway tool" (3.9).
- **The concurrency** (decided by the owner). Nothing is added: no field of the two inputs, and no sentence of a prompt or of a role file. `--max-concurrent-evals` applies to the eval jobs that loop code starts. It does not apply to a job that an agent starts, and that is accepted: the agents are told to start only a run of train items without a judge (4.2). The gateway held all the runs of a session under this value. That limit is gone (6.8).
- **Tests**: the two inputs carry the values of the run; a run with `--lock-tool` puts the tool ids in both; the two templates hold the two sentences (a template test).

### 6.3 Code trust

- **New function** `ensure_code_trust(ctx)` in `HT:probes.py`, taken from `ensure_probe_tool` (`:287`): `POST PROJ/add_code_trust`, with no role.
- **Called** once for each dispatch: in `_build_rc` before `ctx.dispatch.create_experiment_rc` (`HT:items.py:1033`), and in `_probe` before `ctx.dispatch.probe` (`:570`). Kiln keeps the grant in its process. A call before each session also holds after a restart of Kiln in the middle of a run.
- A failure of the call is logged as an event and does not stop the dispatch. A build that needs no code tool is not affected.
- **Tests**: the fake records the call before each of the two sessions; a failed call does not fail the item.

### 6.4 The val tables for the report writer

- **New field** `val_tables: list[CandidateValTable] = []` on `ReportInput` (`HT:schemas.py:2284-2295`). It holds the tables of the last promotion gate, which the file `val_summary.json` held.
- **Filled** at `HT:report.py:1180` from a new field of the context, `last_val_tables`. The gate sets it at the two places that call `write_val_summary` today (`HT:orchestrator.py:1479`, `:1511`).
- `write_val_summary` (`:1983-1993`) and the entry of `RUN_DIR_ENTRIES` (`HT:cli.py:945`) go. The constant `VAL_SUMMARY_FILE` goes in the same change, with the gateway (5.8). Each gate's tables stay in the wave log (`gate_val_tables`).
- The promoter's input does not change (`PromotionInput.candidates`, `:2096-2098`).
- **Tests**: the report input holds the tables of the last gate; it is empty when no gate ran.

### 6.5 The memory write feed

- **Today:** the gateway writes one line for each memory write of an agent, and `MemoryFeed` turns the lines into `memory_written` events (`HT:memory_feed.py`).
- **After** (decided by the owner): the feed is rebuilt from Kiln's memory list. `MemoryFeed` reads that list.
  1. `MemoryClient._post` (`HT:memory.py:587`) adds each id that loop code creates to a set, `written_ids`.
  2. `collect(agent, label, started_at)` is a coroutine. The dispatcher awaits it at the end of each session (`HT:dispatch/claude_cli.py:1172`; `_session_ended`, `:1175`, and `on_session_end`, `:835`, become coroutines). It lists the records of both scopes (`project` and `task::<id>`), newest first, and stops at a record that was made before the session began.
  3. A record is new when its id is not in `written_ids` and the feed did not report it before. The feed keeps the ids that it reported, because two sessions that are open at once list the same records.
  4. For each new record the feed emits `memory_written` with the fields of today: `id`, `op` (always `create`), `role`, `scope`, `tags`, `overview`, `record_kind`, `written_at` (the record's `created_at`), `forwarded_by`.
  5. `role` is the HT role of the session that was open when the record was made. When more than one session was open at that time, `role` is empty.
- An update of an old record is not reported. Kiln's list has no update time.
- `_ReconcileBeforeExit.event` (`HT:orchestrator.py:526-531`) is not a coroutine and cannot read Kiln. Its call of the feed goes. So a record that a cancelled session made is reported only when another session was open at the same time.
- A failure of the list reports nothing and raises nothing: the feed is a display.
- **The two limits of this feed are accepted** (decided by the owner). A session that is cancelled may not have its new records reported. `role` is empty when sessions overlap.
- Loop code no longer reads `gateway_memory.jsonl`, and no gateway runs to write it. Its entry of `RUN_DIR_ENTRIES` goes. The constant `MEMORY_FILE` goes in the same change, with the gateway (5.8).
- **Tests** (`HT-tests:test_loop_events.py`, rewritten): a record an agent made is reported once; a record loop code made is not; an update is not; two sessions open at once give an empty `role`; a failed list does not fail the dispatch.

### 6.6 The statistics files for the analyst

- Loop code writes the files that the gateway wrote as a second product: `<run>/scratch/traces/<run_config_id>/_stats.json`, `_stats.md` and `_stats/<eval_id>/<item_id>.json`. The paths do not change, so the role files' text on `_stats.md` stays as written.
- **New function** `write_stats_files(ctx, rc_id)` in `HT:trace_stats.py`. It uses the train rows that loop code reads today (`ctx.analyzer.stored_results(…, "train")`, as `_train_trace_stats` does, `HT:smells/run.py:537-571`) and Kiln's `parse_trace` and `trace_stats`.
- **Called** before the analyst's dispatch (`HT:items.py:917`), for the measured run config and its parent, and before the baseline review, for the baseline.
- The files hold counts and sizes only, of train rows only. They hold no trace text. An agent reads a trace with the trace route.
- **Tests**: the files exist before the analyst's session; a row that is not train is never read (the existing guard, `HeldOutLeakError`); the Markdown file has its two tables.

### 6.7 Model information and skill files from Kiln's routes

- **Model information.** Loop code stops using the model catalogue. The fetch at run start and the write of its snapshot (`HT:cli.py:1587-1588`) go, and so does the option `--no-model-catalog`. One new module, `HT:model_facts.py`, reads `GET /api/model_info/models` (each page) and `GET /api/model_info/providers` once at run start, with no role. It gives loop code the read interface that the `Catalog` class gave: the list of models, a model by id, a provider by id, and the state of the two sources. The callers keep their call sites: `HT:restrictions.py:200-314` (open weights, families), `HT:onboarding/restrictions.py`, `HT:onboarding/questions.py:467`, `HT:onboarding/flow.py:321-331`, `HT:smells/run.py:499-513` (the release date). The map from the fields of Kiln's answer to this interface is not verified.
- **The package `HT:model_catalog/` is deleted in this phase** (decided by the owner). The gateway is gone since step 4. So when loop code stops using the package, no module imports it. It goes in 8.1, row 8, with `test_model_catalog.py`.
- **Skill files.** `read_skill` (`HT:prompt_text.py:181-190`) finds a skill's folder with `installed_skill_dir` of the skill installer. It changes to the two read routes of the skill bundle (`GET PROJ/skills/{skill_id}/files` and `…/files/{path}`), and becomes a coroutine; its one caller, `rc_texts` (`:313-345`), is a coroutine today. `sweep_staging` (`HT:cli.py:156`, `:1620`) goes with the installer. `project_skills` (`HT:reference_check.py:165-169`) reads names from disk and imports nothing of the installer: it does not change.
- **The smell titles.** `_smell_titles` (`HT:smells/run.py:440-451`) loads the smell documents from HT's knowledge copy. It changes to Kiln's loader, `kiln_mcp_server.skill_checks.knowledge_load.load`, which has the same shape (`by_kind("smells")`, `id`, `meta.title`). So `kiln-mcp-server` becomes a dependency of HT.

### 6.8 What is not built

- No tracking of the cost of the runs that agents start. A run that an agent starts through the eval job carries no tag of HT, so `HT:reconcile.py` does not book it.
- No check that a run config adds Kiln's memory tool or Kiln's API tool.
- No limit on how many runs an agent starts at once. `--max-concurrent-evals` applies to the jobs that loop code starts, and nothing is passed to agents (6.2). The owner accepted this.
- No block on a judged eval job, or on an eval job on val or test, for the build role. The role files give the guidance (4.2). The rule on blocking decides this: such a job gives the role no val or test data that it can read.
- No block on the read of an expected output of a train item by the baseline reviewer. Its prompt gives the guidance (4.2).

## 7. Phase 4, step 5: imports of shared code, and the removal of HT's copies

HT gains a dependency on `kiln-server`. Each function below is called from the same place as today. No caller is rewritten to make an HTTP call. The names are those of [kiln_apis.md](kiln_apis.md), sections 1.3, 2, 4, 6 and 10.

| HT module | Imports from Kiln | Deleted in HT | Stays in HT |
|---|---|---|---|
| `HT:detectability.py` (659 lines) | From `kiln_server.statistics_lib`: `significance_floor`, `fewest_significant_wins`, `interval_wins`, `interval_best_case`. From `kiln_server.eval_measure`: `ScoreSpec`, `paired_test`, `fold_replicates`, `score_room`, `train_facts`, `val_facts` | `binary_floor` (`:114`), `wilcoxon_all_positive_p` (`:123`), `rating_floor` (`:138`), `significance_floor` (`:150`), `fewest_wins` (`:156`), `_z`, `_wilson`, `paired_ci_low` (`:183`), `bootstrap_ci_excludes_zero` (`:219`), `interval_wins` (`:230`), `interval_best_case` (`:249`), `score_room` (`:266`), and the arithmetic of `train_row` (`:281`) and `build_rows` (`:370`) | `UnderpoweredEvalsError`; `comparable_specs` (`:313`) and `train_detectability` (`:334`), which read the eval and the rows that came over REST; `train_row` and `build_rows` as callers that fill HT's own row models; the refusal and its warnings (`assess`, `:515`); `split_sizes` (`:588`); `run_detectability_check` (`:604`); the text lines |
| `HT:analysis.py` (2,512 lines) | From `kiln_server.eval_measure`: `ScoreSpec`, `BINARY_SCORE_TYPES`, `RATING_SCORE_TYPES`, `fold_replicates`, `compare_score` | The two sets (`:86-87`), `ScoreSpec` (`:266-272`), the fold of `_runs_by_item` (`:386-415`), and the arithmetic inside `_stats_row` (`:1804-1963`): the outcomes, the headroom, the flips, the p value and `significant`. `_stats_row` then calls `compare_score` and no longer calls `POST /api/statistics` | `Analyzer` and its eval jobs; `expand_targets` (`:292`); `compare_rows` (`:1687`) and `_stats_row` as the callers that pair the rows and build HT's `PerEvalResult`; the rules (`success_by_rule`, the speed rule); cost, latency and missing items, which loop code still reads from the rows itself |
| `HT:smells/` (716 lines, and 281 in `detectors/`) | From `kiln_server.smell_checks`: the five limits, `SmellInputs` and its part types, `run_smell_checks` | `smells/detectors/` (6 files, 281 lines); `smells/thresholds.py` (51 lines); `smells/model.py` (62 lines), whose input types `SmellInputs` replaces | `smells/run.py`: the collection of the inputs (`_collect`, `:454`), `run_detectors` (`:387`) as the caller, the baseline review, the planner's detections |
| `HT:noise.py` (583 lines) | `fewest_significant_wins` and `score_room`, where it takes `fewest_wins` and `score_room` from `HT:detectability.py` today (`:77`) | Nothing of its own | The whole noise check. `binomial_two_sided_p` (`:117`) and `noise_adjusted_wins` (`:127`) are its own and stay. Kiln ports no function for noise |
| `HT:smells/run.py:19`, `HT:trace_stats.py` | From `kiln_server.trace_text`: `parse_trace`, `trace_stats`, `summary_line` | — (section 2) | — |

- A shared function can take other arguments than HT's copy. For example `fewest_significant_wins(test, n, room, alpha)` takes the place of `fewest_wins(score_type, n, room)`. The caller passes `paired_test(spec.type)` and `1 - 0.95`. The caller stays where it is.
- **The noise check** (`--noise-check`) does what it does today. It calls Kiln's floor functions where it called HT's copy.
- **`significant`** in the shared paired comparison reads the unrounded p value (functional spec 4.5). HT compared a rounded value. The owner accepted the difference.
- **The contract preflight is removed** (decided by the owner). `HT:contract.py` checks the shapes of Kiln's answers on the live server at the start of a run. HT and Kiln are one release, so there are no version checks. The module, its call and its tests go with the other start-up probes (8.1, row 10).
- **Tests with pinned values.** Each HT test that pins a floor, an interval or a comparison value has a Kiln test with the same value since phase 2. The HT test goes with the function (section 9).

## 8. Phase 4, step 6: removals

### 8.1 What goes, in a safe order

Each row is one commit that leaves the suite green. The gateway is not in the table: step 4 deleted it, with each piece that only it used (5.8). So no row waits for the gateway.

| Order | What goes | Size | Before it can go |
|---|---|---|---|
| 1 | The role skill files: the seven role skills (9 files, 3,075 lines) and `kiln-harness-tuner-gateway` (407 lines) | 3,482 lines | Steps 3 and 4 |
| 2 | The skills `memory` (96 lines), `experiment-costing` (264), `kiln-task-setup` (60), `kiln-harness-tuner-code-tool-authoring` (10 files, 1,068) | 1,488 lines | Step 3 |
| 3 | `kiln-harness-tuner-knowledge` (81 files, 7,236 lines); `HT:knowledge/` (6 modules, 1,334 lines); the maintenance skill of HT, `app/harness-tuner/.agents/skills/knowledge-maintenance/` (5 files, 507 lines), with the entry `app/harness-tuner/.agents/skills` in the root config of ruff, which phase 1 added for it | 9,077 lines | 6.7, the smell titles |
| 4 | `kiln-api`, the API reference docs (291 files, 23,588 lines) | 23,588 lines | Step 3 |
| 5 | The skill-copying code: `HT:install_agents.py` (365 lines), `HT:agent_files/AGENTS.md`, `HT:agent_files/claude/settings.json` and `.mcp.json`, then the empty folder `agent_files/`; the console script `harness-tuner-install-agents`; the entries that phase 1 and the type check phase added for `agent_files/`: the exclude in the root config of ruff, the exclude in the root config of ty, the line in the root `.gitattributes`, and the line in HT's `.gitignore` that keeps `agent_files/claude/.mcp.json` | About 380 lines | 5.6 |
| 6 | `src/kiln_api_mcp/` (3 modules, 338 lines); the console script `kiln_api_mcp`; its entry in the wheel's package list | 338 lines | 5.4 |
| 7 | `HT:skill_installer/` (3 modules, 575 lines); the console script `harness-tuner-skill-installer-mcp` | 575 lines | 6.7, the skill files |
| 8 | The model catalogue. First, loop code's use of it: the fetch at run start (`HT:cli.py:1587`); the option `--no-model-catalog` (`HT:cli.py:427`, `:804`, `:1587`; `HT:onboarding/flow.py:174`, `:237`); the events `model_catalog` and `model_catalog_unavailable` (`HT:cli.py:1348-1356`); each import of `model_catalog` in loop code. Then the package `HT:model_catalog/`, which no module imports after that: `__init__.py` (31 lines), `build.py` (445), `fetch.py` (90), `providers.py` (56), `schema.py` (116). Step 4 deleted its sixth module, `store.py` (5.8). `test_model_catalog.py` goes with the package (9.2). The line of `model_catalog/` leaves the layout (8.3) | About 780 lines in `src` | 6.7, model information |
| 9 | `HT:smells/detectors/`, `HT:smells/thresholds.py`, `HT:smells/model.py`, and the functions of section 7 | About 1,100 lines | Section 7 |
| 10 | The start-up probes of Kiln. The probes of Kiln's API list: `REQUIRED_APIS`, `missing_apis` and the read of `/openapi.json` in `HT:onboarding/kiln_check.py:44-51`, `:76-93`, `:166-174`; `EvalJobDriver.judge_free` (`HT:job_drives.py:236-263`) and the judged fallback that it guards (`:345-360`, `:399-425`). The contract preflight (decided by the owner: HT and Kiln are one release, so there are no version checks): the module `HT:contract.py` (122 lines); its call and the event `contract_ok` (`HT:orchestrator.py:61`, `:702-707`); `ContractPreflightError` and its row of the error titles (`HT:cli.py:38`, `:1782`). The `/ping` check stays. The step line shows "running at <host>" | About 280 lines | Phases 2 and 3 are in the same release |
| 11 | The eval-building option, in full (8.2) | About 190 lines in `src` | Step 4, and the check of old run records (8.2) |

- The two tests of the judged fallback of `EvalJobDriver` go in row 10 (section 9). They are tests of loop code. The tests of the contract preflight go in the same row (9.2).
- `pyproject.toml` of HT loses four console scripts: the gateway's in step 4 (`:42`), and three in this step (`:41`, `:43`, `:44`). Only `harness-tuner` is left. It also loses the package `src/kiln_api_mcp`. It gains the dependencies `kiln-server` and `kiln-mcp-server`, each with a workspace source. `kiln-mcp-server` is not on PyPI, and the `kiln-server` on PyPI can be older than the shared code. So from this phase the smoke script cannot install HT's wheel from PyPI alone: it builds the wheels of the workspace members that HT depends on and installs from that folder (not verified).
- The dependency `jq` goes in row 6. At `d6a9534` only `src/kiln_api_mcp/tool.py:8` imports it.
- The dependency `mcp` goes in this phase, when no module that is left imports it. The gateway's server was the reason it stayed. At `d6a9534` three modules of `src` import it, and each is a server that goes: `HT:gateway/server.py:27` (step 4), `src/kiln_api_mcp/server.py:6` (row 6) and `HT:skill_installer/mcp_server.py:29` (row 7). So the line goes in the last of the three commits. One test file imports it too: `HT-tests:packaging/fake_claude.py:27-28`, the stdio client of the fake CLI, which step 4 rewrites (9.2). HT's line also holds an upper limit, `<2`, for `kiln-ai` (`pyproject.toml:21-25`). Section 12 has what is not verified here.

### 8.2 The eval-building option

**Decided by the owner:** the experimental eval-building option is removed in phase 4, with its role, its prompt, and the instructions in the role files and the docs that exist only for it.

**Decided by the owner:** all of it goes, the schema fields too. The schema fields go after the check of old run records below. The mentions of the option's input go from three files of Kiln's own skill, which the table names.

**The check of old run records, before the schema fields go.** A record that an older version of HT wrote, for example a stored run status or a memory record, can hold `needs_eval`, an `eval_only` item, `eval_building`, `dropped_eval_items` or the state `building_eval`.

1. Before the schema fields are removed, phase 4 checks that run records written by older versions still load without the fields.
2. If each record loads, the fields go.
3. If a record does not load, the reader is made tolerant of the old fields: it accepts them and does not use them. Then the fields go from every place that writes them.

Search pattern, any case: `experimental.eval.building|eval_building|eval_build|eval-build|EvalBuild|eval_only|EvalOnlyItem|needs_eval|building_eval|eval_item_dropped|dropped_eval`. The words `needs_eval_job` and `doc_needs_eval_job` (`HT:probes.py`, `HT:job_drives.py`) match the pattern and are a different thing. They stay.

| Place | Lines that match | What goes |
|---|---|---|
| `HT:cli.py` | 8 | The option (`:591-600`), its warning (`:1576-1580`), the argument (`:1284`, `:1329`, `:1654`) |
| `HT:items.py` | 37 | `eval_build_issue`, `drop_eval_building_items`, `_run_eval_build` (`:276-360`); the two item kinds that call it (`:744-773`) |
| `HT:schemas.py` | 29 | `EvalOnlyItem` (`:515`) and its place in the item union (`:688`); `needs_eval` on `FixWork` (`:194`), with `eval_id` then required; `EvalBuildInput` (`:1975`), `EvalBuildReport` (`:1115`), `DroppedEvalItem`; `eval_building` and `dropped_eval_items` on the planner's input (`:1959-1966`) and on `RunStatus` (`:2265-2271`); the state `building_eval` (`:2119`); the role name (`:123`) |
| `HT:orchestrator.py` | 16 | The context fields (`:469-476`), the two calls of the guard (`:1103`, `:1307`), the input fields (`:1073-1074`) |
| `HT:status.py` | 13 | The handling of `EvalOnlyItem` and of the event `eval_item_dropped` |
| `HT:dispatch/base.py`, `HT:dispatch/claude_cli.py` | 3 and 8 | The method `eval_build` (`base.py:59`; `claude_cli.py:842-843`), its timeout (`:122`), its place in `RESUME_ON_TIMEOUT_ROLES` (`:200`) |
| `HT:memory.py`, `HT:memory_schema.py`, `HT:report.py`, `HT:ui.py`, `HT:analysis.py` | 5, 2, 3, 4, 2 | `link_eval` and the texts that name `needs_eval`; the report lines on dropped items; the state word |
| `HT:tui/model/` (`cards.py`, `words.py`, `state.py`, `fold.py`) | 7 | The state `building_eval` and the handler of `eval_item_dropped` |
| `HT:agents/eval_build.md` (27 lines), `HT:agents/batch_plan.md` | 5 and 5 | The template; the two paragraphs of the planner's template |
| The role files (before the port) | 26 in the planner's, 4 in the report's | The class "Eval building" of the sentence diff |
| Kiln's skill | 3, in 3 files | `references/improving_agents/playbooks/dealing-with-a-wrong-eval.md:50` and `references/improving_agents/playbooks/dealing-with-a-saturated-eval.md:48` name the input `eval_building` and an `eval_only` item. `references/knowledge/memory.md:257` names an `eval_only` item. Each is reworded, with the knowledge-maintenance skill. Kiln's text on new evals for a chat client stays |
| `HT-docs:` | 44, in 9 files | `architecture.md` (15), `agents.md` (10), `limitations.md` (6), `how-it-works.md` (5), `cli.md` (2), `agent-cli.md` (2), `objectives.md` (2), `concepts.md` (1), `your-own-task.md` (1) |
| `HT-tests:` | 26 files | Section 9 |

- `quarantine.new_eval_split_problem` (`HT:quarantine.py:483-507`) is not part of the option. It stays: a user can make an eval in the Kiln app during a run.
- The gateway has its own entry `eval_build` in `ROLE_OPS` and the seven tools of that role (3.4, tools 45 to 51). They are inside `gateway/` and match the pattern. They go with the gateway in step 4 (5.8), before the row of this option.

### 8.3 Docs and the command-line reference

| File | Update |
|---|---|
| `HT-docs:cli.md` | The table of commands loses four rows: the gateway's in step 4, with its console script, and three in step 6. Only `harness-tuner` is left. The section `harness-tuner-install-agents` (`:158-201`) goes. "Internal commands" (`:203-229`) goes in full: the gateway's line in step 4, and the other two lines in step 6. The row of `--max-concurrent-evals` (`:123`) says in one sentence that the option applies to the eval jobs that loop code starts, and not to a job that an agent starts. "Removed flags" (`:147-157`) gains `--no-model-catalog` and `--experimental-eval-building`, each with what to use now. "Experimental" (`:141-145`) goes. `test_cli_reference.py` holds the page to the parser |
| `HT-docs:architecture.md` (61 lines with "gateway") | The shape of a session, the layout (its section 13), the model catalogue, the eval-building guard, the run-folder files. The contract pre-flight goes (`:138`, `:1379`). The layout loses the line of `gateway/` in step 4 and the line of `model_catalog/` in 8.1, row 8 |
| `HT-docs:agents.md`, `HT-docs:agent-cli.md` | Each role names its role file and its Kiln role. The `eval_build` section goes. The MCP entry for each CLI |
| `HT-docs:install.md`, `HT-docs:your-own-task.md` | No install of skills into a project. Work by hand with an agent uses Kiln's MCP server |
| `HT-docs:limitations.md`, `HT-docs:how-it-works.md`, `HT-docs:concepts.md`, `HT-docs:costs.md`, `HT-docs:objectives.md` | What keeps val and test from an agent: the Kiln roles, and loop code. The accepted losses of the functional spec, 6.4. The cost of the runs that agents start is not tracked. `limitations.md` no longer names the contract pre-flight (`:404`) |
| `app/harness-tuner/AGENTS.md` | The layout loses the line of `gateway/` in step 4 and the line of `model_catalog/` in 8.1, row 8. Each line goes in the commit that deletes its package. The rule on `agent_files/` becomes a rule on the role files in Kiln's skill: nothing measured on a target goes into them |
| The parser's help text (`HT:cli.py`) | No help line names the gateway, the catalogue or the skill installer |
| `app/mcp/README.md`, Kiln's help articles on the MCP server | Checked in phase 5: the four tuner roles are described, and HT is named as their user |

## 9. Tests in phase 4

HT's suite stays offline: no live server and no model spend.

### 9.1 `tests/fake_kiln.py`

`FakeKiln` is a fake of the Python client that loop code uses. Agents' calls never go through it. It gains:

| Route | For |
|---|---|
| `GET /api/mcp/info` | 5.2 |
| `GET /api/model_info/models`, `GET /api/model_info/providers` | 6.7 |
| `GET PROJ/skills/{skill_id}/files`, `GET PROJ/skills/{skill_id}/files/{path}` | 6.7 |
| `GET PROJ/memories` with `created_at` on each row, newest first | 6.5. The fake has `created_at` today (`:202`) |

- Not added: `POST PROJ/skills/from_folder`. Loop code makes its own probe skill with `POST PROJ/skills` (`HT:probes.py:311-320`), which the fake has.
- Not added: fakes of the floor, detectability, paired comparison and smell check. Loop code imports those functions.
- Removed: the fake of `GET /openapi.json`, with the probes of 8.1, row 10.
- New test file `HT-tests:test_fake_kiln_shapes.py`: for each route above, the keys of the fake's answer are the keys of Kiln's response model, imported from Kiln's code. One route has no response model: `GET PROJ/skills/{skill_id}/files/{path}` answers `text/plain`. For that route the test checks the content type. This is the check "no fake of a route differs from the real route" of phase 5, made a test.

### 9.2 The fate of each affected test file

| File | Lines, tests | Fate |
|---|---|---|
| `test_knowledge.py`, `test_knowledge_checks.py` | 562, 31; 971, 71 | Deleted in 8.1, row 3. Kiln's `skill_checks` tests cover Kiln's tree. Before that, in step 4, the tests of the rule `lever-ops` go with the rule (5.8) |
| `test_model_catalog.py` | 651, 37 | Deleted in 8.1, row 8, with the package `HT:model_catalog/`. Its three tests of the snapshot (`:623-651`) go before that, in step 4, with `store.py` (5.8). New `test_model_facts.py` for 6.7 |
| `test_skill_installer.py` | 547, 43 | Deleted. Kiln has the tests of the skill bundle routes |
| `test_install_agents.py` | 499, 34 | Deleted |
| `test_kiln_api_server.py`, `test_kiln_api_tool.py` | 304, 19; 620, 52 | Deleted |
| `test_wrapper_templates.py` | 435, 36 | Moves to Kiln as a skill check, `MCP/skill_checks/test_wrapper_templates.py`, on the 8 templates of `references/knowledge/code_tool_wrappers/`. Kiln tests today only that they compile |
| `test_agent_templates.py` | 1,590, 73 | Rewritten, by three rules. A test of a role file's text alone moves to Kiln, into `test_shipped_skill.py`. A test that binds a role file's text to HT code stays and reads the file from the package (9.3). A test of the gateway skill, of the gateway rule or of an API deep link is deleted in step 4 (lines 1342-1569, 13 tests; one imports the gateway's `OPS`, `:1544`): `every_role.md` has its own test, and `tree-path` covers the links. The count of each of the first two classes is made in the phase |
| `test_smells.py` | 701, 41 | Split. The tests of each detector on each side of its limit go. The tests of the run step, the events, the planner's input and the report stay |
| `test_detectability.py` | 451, 25 | Split. The tests of the floor arithmetic go. The tests of the refusal rule and of where the val side may go stay |
| `test_analysis.py` | 2,917, 152 | Stays. The tests that pin the comparison arithmetic go |
| `test_noise.py` | 277, 12 | Stays, unchanged in what it asserts |
| `test_cli.py` | 2,033, 95 | Stays. The tests of the rendered MCP files and settings are rewritten for 5.3 to 5.5 (the 7 tests that import `ROLE_OPS`, `:1246-1470`). The tests of the eval-building option, of the catalogue fetch at run start and of `--no-model-catalog` go. In step 4 the test of the memory feed (`:862-878`) is rewritten for 6.5, with no `MEMORY_FILE` (`:41`), and the reads of the catalogue snapshot (`:478`, `:488`, `:514`) become reads of the catalogue in the context. The row of `ContractPreflightError` (`:38`, `:782`) goes in 8.1, row 10 |
| `test_dispatch_claude_cli.py`, `test_dispatch_codex_cli.py`, `test_dispatch_opencode_cli.py` | 2,329, 118; 538, 34; 429, 29 | Stay. Rewritten where they assert the MCP entry, the tool lists, the read paths and the skills link. New tests: the role's folder is readable and each other entry of the temp folder is denied, for each CLI |
| `test_loop_events.py` | 569, 18 | Stays. The feed tests are rewritten in step 4 (6.5). The import of `MEMORY_FILE` (`:32`) goes |
| `test_items.py`, `test_orchestrator.py`, `test_schemas.py`, `test_status.py` | 1,345, 60; 3,122, 100; 589, 40; 855, 49 | Stay. The eval-building tests go. New tests of 6.1 to 6.3. In `test_orchestrator.py` the two tests of the contract preflight (`:2872`, `:2888`) and the two asserts of the event `contract_ok` (`:1811`, `:1844`) go (8.1, row 10) |
| `test_report.py`, `test_memory.py`, `test_ui.py`, `test_onboarding_summary.py`, 4 files of `tests/tui/` | — | Stay. Only their eval-building lines change. `test_report.py` also loses the event `contract_ok` from its list of events (`:463`) |
| `test_onboarding_kiln_check.py` | 407, 26 | Stays. The tests of the API list go (11 test names match) |
| `test_onboarding_*.py`, `conftest.py` (`:16`), and the tests of `test_smells.py` and `test_restrictions.py` that build a `Catalog` for loop code | — | Stay. They build model facts in place of a `Catalog` |
| `test_model_preflight.py`, `test_preflight_messages.py` | 590, 21; 177, 5 | Stay. In step 2, `trainset` is imported from its new place (`test_preflight_messages.py:37`, `:163`). In step 4, `test_model_preflight.py` stops reading the policy copy through the gateway's `load_policy` (`:16`, `:561-564`): it asserts the policy in the context only |
| `test_job_drives.py` | 462, 20 | Stays. `test_an_older_server_gets_judged_jobs_and_one_log_line` and `test_a_legacy_default_judge_falls_back_to_judged_jobs` go. The one gateway test (`:387`), its helper (`:346-385`) and the imports from `test_gateway` and the gateway (`:17`, `:21`) are deleted in step 4. Its intent went to the role test of the drive (9.4) |
| `test_rc_inherit.py` | 242, 18 | Stays: it is a test of loop code's `rc_inherit`. The 11 tests of the rule (`inherit`, `check_fork`, `:38-142`) stay, with the import of `RC_PROP_KEYS` from `HT:rc_inherit.py` (step 2). The 7 tests that go through the gateway (`:144-242`) are deleted in step 4, with the helpers of `test_gateway.py` that they import. Their intent went to the loop tests of 6.1 |
| `test_restrictions.py` | 707, 43 | Stays. In step 4: a test of loop code that reads a run-folder file which loop code no longer writes (5.8) asserts the value in the context in its place; the reads through the gateway's `load_policy` go (`:20`, `:327`, `:375`, `:401`); `TestTheGatewayEnforcesTheToolLock` (9 tests) is deleted, and 9.4 has the reason; the tests of `write_restrictions` and `load_tool_lock` are deleted with the two functions |
| `test_gateway.py`, `test_gateway_model_info.py` | 2,521, 106; 524, 25 | Deleted in step 4, with the gateway. In the same change, `TestTheTrainSet` (7 tests) moves to `test_trainset.py`, `TestTraceFiles::test_the_stats_file` moves to `test_trace_stats.py`, and each fence test gets its role test or its reason (9.4). Before that, one edit: `test_gateway.py` imports `trainset` from its new place (`:31`, `:105`), because step 2 moves that module |
| `test_cli_reference.py`, `test_docs.py` | 345, 9; 388, 9 | Stay, with edits. `test_cli_reference.py` imports `install_agents` (`:37`, `:50`); `test_docs.py` reads `agent_files/AGENTS.md` and the maintenance skill (`:52`, `:59`). Those lines go with the files (8.1, rows 3 and 5). The other tests follow the docs, which change |
| `fake_dispatcher.py` | 139 | Loses `eval_build` (`:99-100`) |
| `packaging/smoke_installed_wheel.py`, `packaging/fake_claude.py` | 617; 119 | Rewritten in step 4: the fake CLI reads the `kiln` entry and no longer starts the gateway. The gateway's console script, server name and arguments leave the smoke test (`smoke_installed_wheel.py:62`, `:88-89`, `:515-546`). The smoke test checks the console scripts that are left, and installs HT's wheel with the wheels of the workspace members it depends on (8.1) |
| New: `test_mcp_hook.py`, `test_kiln_roles.py`, `test_trace_stats.py`, `test_trainset.py` | — | The hook; the role map and the info call; the statistics files; the train set. All four are made in step 4. `test_trainset.py` gets the 7 tests of `TestTheTrainSet`, and `test_trace_stats.py` gets `TestTraceFiles::test_the_stats_file`, from `test_gateway.py` |

No test is skipped. A test that is deleted has its reason in this table, or in the table of 9.4.

15 test files import the gateway or start it today: `test_gateway.py`, `test_gateway_model_info.py`, `test_rc_inherit.py`, `test_restrictions.py`, `test_job_drives.py`, `test_model_preflight.py`, `test_preflight_messages.py`, `test_loop_events.py`, `test_agent_templates.py`, `test_cli.py`, the three `test_dispatch_*.py` files, and the two packaging files. Each has its row above. After step 4 none of them names the gateway: 2 are deleted, 3 lose their gateway tests, 8 change imports and asserts, and the 2 packaging files lose the gateway's console script.

### 9.3 Tests that bind a role file's text to HT code

- Both are in one repository now, so the test reads the real file.
- New helper `HT-tests:role_files.py`: `read_role_file(name)` returns the text of `references/client_guidance/harness_tuner/<name>.md`. It reads the packaged skill with `importlib.resources.files("kiln_mcp_server").joinpath("skill")`, the way Kiln's own reader does (`MCP/skill_files.py:64`).
- Examples of tests that stay, with this helper: the stamp text of a rejection matches the code that writes it (`test_agent_templates.py:506`); the report file and the template quote the header that code renders (`:447`); each reason that code writes for a val rejection is quoted (`:342`).
- New tests of this kind: each template names a role file that exists; each input field that a role file names is a field of the role's input model.

### 9.4 The role tests

The role tests are written in step 4, in the change that deletes the gateway's tests (decided by the owner). Each fence test of the gateway becomes a test of the same intent on a `/mcp/tuner_*` URL, or a line in the record that says why there is none. The role tests run against Kiln's real app, in Kiln's test suite, beside the role tests of phase 3. Each is on the REST API with the role header, and at least one of each group goes through the MCP URL `/mcp/tuner_*`. They do not use HT's fake. The gateway's fence tests are in `HT-tests:test_gateway.py` (106 tests) and four more files.

| Gateway tests | Count | Role test of the same intent, or the reason there is none |
|---|---|---|
| `TestTheTrainSet` | 7 | None. The train set is loop code. The 7 tests move to `test_trainset.py`. A tag that is named like a held-out split, and an item that is train in one eval and held out in another, are accepted losses 10 and 11 |
| `TestReads`: `test_train_results_carry_train_rows_only` | 1 | The results route with `split=val` or `split=test` is refused for each tuner role. With `split=train` it returns rows. The cross-eval item is returned: loss 11 |
| `TestReads`: `test_a_task_run_must_be_provably_train` | 1 | A direct read of a run that was made from a val item is refused, for each tuner role. A run that is in no split is readable: this differs from the gateway, by the functional spec, 5.3 |
| `TestReads`: `test_train_items_come_from_the_train_set_only`, `test_expected_outputs_come_from_the_train_set_only`, `test_expected_outputs_by_id_refuse_a_held_out_item`, `test_expected_outputs_per_eval` | 4 | The eval-input list fails in full when its answer would hold a val item. A direct read of a val eval input is refused |
| `TestReads`: `test_a_large_expected_output_is_clipped`, `test_projection_drops_what_the_models_do_not_name`, `test_the_models_are_the_policys` | 3 | None. Losses 14, 9 and 8 |
| `TestThePolicyCopy` | 7 | None. The copy of the policy in the run folder is gone. Loss 8. The loop tests of 6.1 take the place of `test_the_gateway_refuses_a_run_config_under_an_unreadable_copy` |
| `TestTheCatalogueSnapshot`, `test_gateway_model_info.py` | 2, 25 | None. The catalogue and the three model tools go with the gateway. Kiln tests its model info routes |
| `TestEvalListShapes` | 2 | None. The agent reads Kiln's answer. Loss 14 |
| `TestMemory`: `test_the_val_record_is_hidden_from_agents`, `test_the_val_readers_see_it` | 2 | For `tuner_build`, `tuner_plan` and `tuner_review`: the list, the read by ids and the summary hide a record tagged `val`. For `tuner_val`: they return it |
| `TestMemory`: `test_scopes_and_the_val_tag_on_writes`, `test_no_update_adds_a_code_tag`, `test_no_role_creates_a_baseline_record`, `test_no_update_adds_the_baseline_tag`, `test_no_update_changes_the_baseline_record` | 5 | For `tuner_build` and `tuner_plan`: a create or an update with the tag `val` or `baseline` is refused; an update of the `baseline` record is refused, because the record carries a tag that the role cannot write. The `baseline` record is not hidden: a read of it returns it. The limit to two scopes has no role test: an agent names the scope on each call, as it names the project and the task (loss 12) |
| `TestMemory`: `test_the_writer_roles_are_known`, `test_other_writes_and_rc_tags_still_pass` | 2 | Only `tuner_build` and `tuner_plan` can write a memory; a write with other tags passes |
| `TestMemory`: `test_each_agent_memory_write_leaves_one_line`, `test_a_failed_append_does_not_fail_the_write` | 2 | None in Kiln. The loop tests of 6.5 |
| `TestTheOutputModeOfANewRunConfig` | 10 | None. The gateway chose or repaired the output mode. Now Kiln validates the body and the role file teaches the lever. Loss 14 |
| `TestWrites`: `test_a_drive_runs_on_a_train_item_with_its_own_input` | 1 | The plain run route is refused for each tuner role. An eval job with `judge: false`, `split: "train"` and `item_ids` is accepted for `tuner_build` and refused for the other three |
| `TestWrites`: `test_an_eval_job_runs_on_train_items_only` | 1 | A job whose item id is not in the split is refused by Kiln (an existing Kiln test). No role test refuses a job with a judge, or a job on val or test: the build role has the eval job route with no rule (the rule on blocking), and the role files give the guidance (4.2). The role tests of the rows, the traces and the numbers show that such a job gives the role no val or test data |
| `TestWrites`: `test_the_evals_the_loop_measures_with_are_frozen`, `test_a_new_evals_val_and_test_items_are_never_readable` | 2 | Each route that creates or changes an eval, a judge, a spec or an eval input is refused for each tuner role, by name, in one test |
| `TestWrites`: the other 5 | 5 | None. The model policy (loss 8, and 6.1), name repair and request checks (loss 14), the wait time and the dry run's fields (plumbing) |
| `TestKilnStateTools` | 13 | None. The owner decided: no check of Kiln's memory tool or API tool on a run config (architecture, section 10) |
| `TestDocumentedShapes`: the 4 tests of a task used as a tool | 4 | None. The role file keeps the rule in words. The prompt generators are the warning of 11.3 |
| `TestDocumentedShapes`: `test_a_rename_sends_the_name_only` | 1 | The rename route is in `tuner_build` only, and refused for the other three. No role test of the body: Kiln's route can also set `starred` and the prompt's name (`roles.md`, 3.3). The builder's file says to send the name only. Loss 14 |
| `TestDocumentedShapes`: the other 9 | 9 | None. They pin the gateway's answer shapes. Loss 9 |
| `TestRoles` | 5 | The walk of every route for each tuner role (phase 3). Added by name: `tuner_review` and `tuner_val` have no route that writes; no tuner role has a delete, a settings route or a provider route; a call outside the role through the MCP URL returns the guard's 403 and its message as data |
| `TestTheHook` | 4 | None in Kiln. `HT-tests:test_mcp_hook.py`, made in the same change |
| `test_the_val_readers_get_the_code_assembled_tables` | 1 | For `tuner_val`: the four summary routes with `split=val` and the paired comparison on val return numbers; a val row and a val trace are refused; each route that writes is refused. The loop test of 6.4 covers the tables in the input |
| `TestTraceFiles` | 7 | The trace as text of a run that was made from a val item is refused for each tuner role. The other tests pin HT's file layout: Kiln tests its route (phase 2), and `test_trace_stats.py` tests the statistics |
| `TestTheAnswerCap`, `test_a_tool_answer_is_text_only` | 4, 1 | None. `body_limit`, `jq_filter` and the saved file are Kiln's, with Kiln's tests. Loss 14 |
| `test_restrictions.py::TestTheGatewayEnforcesTheToolLock` | 9 | None. The owner decided: loop code checks the lock before a measurement or a promotion, and nothing checks an archive (architecture, section 10). The 34 other tests of the file are not fence tests of the gateway; 9.2 gives the fate of the file |
| `test_rc_inherit.py` | 18 | None in Kiln. The 11 tests of the rule stay as they are. The 7 tests through the gateway are deleted: the loop tests of 6.1 cover the refusals, and the carry of a property that was left out is gone (6.1) |
| `test_job_drives.py`: `test_the_gateway_drives_a_multi_turn_train_item_through_a_train_job` | 1 | The role test of the drive, above |

Two more tests, for the saved files:

1. **An agent opens a file that it saved.** In Kiln: a call on `/mcp/tuner_build` with `save_to_tmpfile` writes into the folder that `/api/mcp/info` names for `tuner_build`, and returns that path. In HT: for each CLI, the rendered settings allow a read of that folder (`test_dispatch_*.py`). Live, in phase 6: condition S4 of 1.4, in each demo run's first session (11.2).
2. **It cannot open a file in the folder of another role.** In HT: for each CLI, the rendered settings deny each other entry of Kiln's temp folder. Live, in phase 6: condition S7 of 1.4, run again with the final code for each CLI (11.2).

The record is `specs/projects/harness_tuner_in_kiln/phase_4_role_tests.md`. It is written in step 4. It lists each gateway test with its role test, and each gateway test with no role test with its reason, from this table. Phase 6 checks that it is complete (section 11).

## 10. Phase 5: the coherence check

Phase 5 builds nothing. It is a list of searches and reads. Each finding is fixed, or recorded with a reason.

### 10.1 The searches

Each search covers the whole Kiln repository on the branch: code, tests, docs, specs that are not closed, and the skill. The gateway is deleted in step 4, with each piece that only it used (5.8). So no search expects a name of the gateway in HT's code, tests or docs, and the searches are run once. A hit in a closed spec folder is expected and is not a finding.

| # | Search terms | Expected after phase 4 |
|---|---|---|
| C1 | Each gateway tool name, as a whole word: `get_task`, `list_run_configs`, `get_run_config`, `list_prompts`, `get_prompt_text`, `list_models`, `get_model_details`, `list_providers`, `list_evals`, `get_eval`, `get_eval_config`, `list_specs`, `get_spec`, `get_train_results`, `get_task_run`, `list_train_items`, `get_train_expected`, `memory_list`, `memory_get`, `memory_summary`, `memory_create`, `memory_update`, `list_code_tools`, `get_code_tool`, `list_skills`, `get_skill`, `get_skill_content`, `list_available_tools`, `get_tool_definition`, `list_rag_configs`, `get_rag_config`, `rag_search`, `list_documents`, `get_kiln_task_tool`, `create_run_config`, `rename_run_config`, `create_prompt`, `run_task`, `create_code_tool`, `archive_code_tool`, `test_code_tool`, `trust_code_tools`, `archive_skill`, `create_spec`, `create_eval`, `add_eval_items`, `create_eval_config`, `set_current_eval_config`, `test_judge`, `run_train_eval`, `get_val_summary`, `compute_statistics`, `get_answer_part`, and `ping` as a tool | No hit in a role file, a prompt template, HT's docs, HT's code or HT's tests. A hit that is a Python name of loop code, of a test or of Kiln (for example a function `get_eval`) is read and marked as not a tool name. The list of banned terms in `tree_check.py` is expected |
| C2 | `install_skill_bundle`, `export_skill_bundle`, `skill_installer`, `skill installer`, `mcp__skill_installer` | Kiln's three places of the functional spec, 4.9, are reworded in phase 2. No hit in HT |
| C3 | The removed skills: `kiln-harness-tuner-batch-selection`, `kiln-harness-tuner-experiment-build`, `kiln-harness-tuner-experiment-analysis`, `kiln-harness-tuner-probe`, `kiln-harness-tuner-baseline-review`, `kiln-harness-tuner-promote`, `kiln-harness-tuner-report`, `kiln-harness-tuner-gateway`, `kiln-harness-tuner-knowledge`, `kiln-harness-tuner-code-tool-authoring`, `experiment-costing`, `kiln-task-setup`, `kiln-api`, "`memory` skill" | No hit, but in Kiln's tests that name a skill as the source of a ported file (`test_shipped_skill.py:302`, `:339`) and in the banned terms |
| C4 | The removed commands: `harness-tuner-install-agents`, `harness-tuner-skill-installer-mcp`, `harness-tuner-gateway-mcp`, `kiln_api_mcp`, `mcp__kiln_api_mcp` | No hit, but in "Removed" notes of the docs |
| C5 | The removed options: `--no-model-catalog`, `no_model_catalog`, `--experimental-eval-building`, and the pattern of 8.2 | Only "Removed flags" of `HT-docs:cli.md`, and the two words that stay (8.2) |
| C6 | The old knowledge paths: `references/planner.md`, `references/builder.md`, `references/analyzer.md`, `references/smells.md`, `references/report.md`, `technique-index.md`, `references/merging.md`, `references/skill-authoring.md`; `references/playbooks/`, `references/techniques/`, `references/smells/` when not after `improving_agents/`; `agent_files`; `.claude/skills`; `gateway_ops` | No hit |
| C7 | The removed modules, files and names: `kiln_harness_tuner.gateway`, `test_gateway`, `kiln_harness_tuner_gateway`, `mcp__kiln_harness_tuner_gateway`, `model_catalog`, `install_agents`, `install_for_run`, `kiln_harness_tuner.knowledge`, `smells.detectors`, `smells.thresholds`, `kiln_harness_tuner.contract`, `contract_preflight`, `ContractPreflightError`, `contract_ok`, `gateway_created.jsonl`, `gateway_memory.jsonl`, `val_summary.json`, `model_policy.json`, `restrictions.json`, `model_catalog.json`. Also the names that went with the gateway (5.8): `GATEWAY_RUN_TAG`, `VAL_SUMMARY_FILE`, `MEMORY_FILE`, `RESTRICTIONS_FILE`, `write_restrictions`, `load_tool_lock`, `write_catalog`, `load_catalog`, `load_policy` | No hit in HT's code, tests or docs. The packages `HT:gateway/` and `HT:model_catalog/` do not exist |
| C8 | The words `gateway`, `catalogue` and `catalog`, any case, in HT's code, tests and docs, HT's `AGENTS.md`, the prompt templates, the role files and help text | No hit of `gateway` in any of these places, but "bad gateway" as an HTTP status (`HT:model_preflight.py:146`) and a "Removed" note of the docs. Each hit of `catalogue` or `catalog` is read: a hit that describes how things work now is a finding |
| C9 | `TODO` in the files that phase 4 changed | No hit |

### 10.2 The reads

| # | Read | Passes when |
|---|---|---|
| R1 | Each path of Kiln's skill that a role file, a prompt template or HT's code names | It is a file of the tree. For the role files, `tree-path` asserts it. For the templates and the code, a test asserts it (9.3) |
| R2 | Each endpoint doc that a role file names | The doc exists, and its route is in the file's Kiln role. A test asserts it (3.10) |
| R3 | Each HT role, end to end: the prompt names the role file; the role file names only routes of its Kiln role; each call that the job needs is named; the sandbox can read the folder of the role's saved files | One line for each of the eight roles in the record |
| R4 | The skill files that phases 2 to 4 changed, read once as a chat client and once as a loop agent | No sentence tells a chat client to act as a loop agent, and none tells a loop agent to ask a user |
| R5 | The docs: `HT-docs:install.md`, `cli.md`, `architecture.md`, `agents.md`, `agent-cli.md`, `limitations.md`, `how-it-works.md`, `app/harness-tuner/AGENTS.md`, `app/mcp/README.md`, Kiln's help articles on the MCP server, and the output of `harness-tuner --help` | Each one describes the result of 8.3. `limitations.md` says what enforces "the test set is never read" now |
| R6 | The tests: each skip mark and each deleted test of phase 4 | Each has its reason in 9.2, in 9.4, or in the record. `test_fake_kiln_shapes.py` passes |
| R7 | Each decision of the functional spec, of the architecture (its sections 10 and 11) and of `specs/projects/harness_tuner_switchover/review_fixes.md` that still applies | One line for each in the record, with the file that carries it |

### 10.3 The record and the done condition

- The record is one file: `specs/projects/harness_tuner_in_kiln/phase_5_coherence_record.md`.
- Its format is one table. Each row has: the number of the search or the read; the finding, with `path:line`; the action (fixed, with the commit; or kept, with the reason); and the status.
- A search with no finding has one row that says so, with the date and the commit it was run on.
- Done when: each search and each read has its rows, each finding is fixed or kept with a reason, Kiln's checks and HT's suite pass, and the owner has seen the record.

## 11. Phase 6: the proof, before the merge

The record of this phase is `specs/projects/harness_tuner_in_kiln/phase_6_proof_record.md`.

- **What the proof is** (decided by the owner): the audit against HT's core concepts (11.1), and the runs on the demo project by a person (11.2).
- **The role tests are not written here.** They are written in phase 4 (9.4). This phase reads their record once and checks that it is complete: each fence test of the gateway has a role test, or a reason (functional spec, section 8).
- **Nothing is deleted here.** The gateway, its tests and each piece that only it used went in phase 4 (5.8, 8.1).
- **The merge.** The branch of phases 4 to 6 merges to main when the audit and the runs pass, and the owner's decision is in the record (11.2). Main runs on the gateway until then. The warning check of 11.3 is made at the merge.

### 11.1 The audit

A person reads the moved HT against the checklist of its core concepts. Each item is checked in the place that carries it now.

| Item | Where it is checked now |
|---|---|
| Tune on train, confirm on val, never read test | Kiln roles: each tuner role withholds val and test item data and test numbers (the role tests). Loop code: `rc_guard`, the gate, and no drive on `test` (`HT:job_drives.py`). `every_role.md` and each role file |
| Val by numbers only | Kiln role `tuner_val`: numbers and no rows. Loop code: the val tables in the two inputs (6.4). `promoter.md`, `report_agent.md` |
| The promotion rule | Loop code only: `HT:orchestrator.py` (the gate) and `HT:analysis.py` (`success_by_rule`). `promoter.md` states it |
| One change for each experiment | `planner_batch.md` and `builder.md`. Loop code: the parent check of 6.1 |
| New objects only; the parent is never changed | Kiln role: no route that deletes or edits is in a tuner role, but the rename and the two archives of `tuner_build`. `builder.md` |
| Provenance | `builder.md`: stamp `provenance.derived_from_ids`. Loop code stamps its own forks (`HT:kiln_names.py`) |
| No train item value or judge text in a prompt, skill or tool | Loop code: the generality review (`HT:generality.py`) and the judge-copy check (`HT:judge_copy.py`). `builder.md`. Kiln's leak rules in `references/knowledge/train_val_test.md` |
| Hard limits | The lever documents of Kiln's skill. `builder.md` |
| Only allowed models | The inputs of 6.2: the builder and the probe get the allowed models in their input, and their role file and prompt say to use no other. Loop code: 6.1 and `rc_guard`. Accepted loss 8 for an agent's own quick runs |
| Cost from recorded usage | Loop code: `HT:reconcile.py`, `HT:budget.py`. Not tracked: runs that agents start (6.8) |
| The memory conventions | `references/knowledge/memory.md` and `references/knowledge/memory_formats/`. Kiln roles, two settings: the `val` record is hidden from the three train-side roles, and those roles cannot write the tags `val` and `baseline`, nor update a record that carries one of them. The `baseline` record is not hidden: the prompts of the train-side agents say never to read it, which is guidance. Loop code writes the code-owned records |
| Val readers write nothing | Kiln role `tuner_val`: no route that writes. HT: `READ_ONLY_ROLES`, no scratch, no `Edit` allow |
| One attempt for each idea | `planner_candidates.md`. Loop code: `lever_attempts` in the planner's input |
| The task's default run config is never changed | Kiln role: the route that edits the task is in no tuner role. `probe_agent.md` |
| The verdict words | `analyst.md`, and the tests of 9.3 that bind them to `HT:memory_schema.py` |
| The loop never asks a person | `every_role.md`, section 2. `SKILL.md`, "Who reads this skill". Each prompt |

Each item gets one row in the record: the place, what was read, and pass or the finding.

### 11.2 The runs on the demo project

- **Who.** A person: the owner, or a developer the owner names. Not an agent.
- **With what.** The head of the branch, which holds phases 4 and 5 on top of the merged phases 1 to 3; a Kiln app from the same commit; and a real agent CLI. The command is `uv run harness-tuner --demo-project` with default options.
- **How many.** The owner decides the number at that time (functional spec, section 8). A starting point: two full runs with Claude Code, the default CLI, and one full run with each of Codex and OpenCode.
- **What is recorded**, for each run: the commit, the CLI and its version, and for each session: the HT role, the turns, the tokens, the wall time, the count of tool calls, the count of failed calls by kind (a refusal by the guard, a 4xx of Kiln for a wrong body or path, a 5xx), the count of skill reads, and whether the output was accepted. The sources are the step records (`runs/<id>/steps/`), the wave log and the session transcripts under `traces/`.
- **A run passes** when it finishes with no error from a missing file, no refused call that the role needed, and no wrong call that the agent could not correct, and its report is written.
- **What the owner compares.** The same record from a run on the gateway, on the same demo project. Main still runs on the gateway until the merge. So the run is one that was made on main: the kept run of phase 1's done condition, or a new run on main. The owner reads, for each HT role, the failed calls and the tokens of a session, side by side, and decides whether the agents work well enough on the generic API.
- **The saved files, live.** Conditions S4 and S7 of 1.4 are checked in these runs (9.4).
- The owner's decision is written in the record, in the owner's words.

### 11.3 The warning check

The prompt generators that build a prompt from stored runs can copy a held-out item into a prompt. The cleanup and robustness project fixes them. This project does not. The check is made at the merge of this branch, and again at the end of the project.

1. On main, read `collect_examples` in `libs/core/kiln_ai/adapters/prompt_builders.py` (`:204`, `:267`) and the generator ids in `libs/core/kiln_ai/datamodel/prompt_id.py`.
2. The fix is there when a generator leaves out each run that is in a val or test split of an eval of the task, and a test asserts it.
3. If the fix is not there, the person who makes the check tells the owner, in these words or close to them: "A held-out item can still reach an agent. A prompt generator that reads stored runs can copy a val or test item into a prompt, and an agent of any role can read that prompt. The fix belongs to the cleanup and robustness project and is not on main."
4. The result of the check, and the message if it was sent, go into the record.

### 11.4 The fallback

If the proof fails and cannot be fixed:

1. The branch of phases 4 to 6 does not merge. Nothing is reverted, because nothing of these phases is on main.
2. Main keeps the gateway, and HT stays on it.
3. Phases 1 to 3 stand. The shared functions of phase 2 stay in Kiln, and HT keeps its copies.
4. The eval-building option stays on main. Its removal is then a separate decision.
5. Phase 7 must then start the gateway's servers from Kiln's release ([move_and_packaging.md](move_and_packaging.md), 6.6).
6. The record says what failed, with the runs that show it.

## 12. Not verified

1. HT's sandbox settings with the HTTP MCP entry of each agent CLI (1.2, 1.3). The entry itself was verified in the MCP project. Step 1 tests the settings: the strict-config flags that HT passes, the shell's network off, only named folders readable, and a saved file opened (conditions S1 to S10).
2. That each CLI's own MCP client still reaches Kiln on loopback when HT's settings turn the shell's network off (conditions S3 and S6).
3. Whether Codex's `":minimal"` makes the OS temp folder readable. If it does, the other roles' folders are readable under Codex, and condition S7 fails.
4. That HT and the Kiln app run with one view of the temp folder on each platform. HT uses Kiln's answer, so only the read access matters.
5. Whether a Claude Code permission rule and each sandbox match a path as it is written, or after links are resolved. Section 5.5 writes both forms for that reason.
6. The exact arguments of each changed call of section 7. Phases 2 and 3 are not built in the code that this document was written from.
7. That one prompt can make each CLI's model do the ten steps of 1.4 in order. A step that the model skips is run again alone.
8. How an item ends today when `ModelPolicyRefused` is raised inside the measurement (6.1).
9. The map from the answer of Kiln's model info routes to the read interface of 6.7.
10. That `kiln_mcp_server.skill_checks.knowledge_load.load()` with no argument reads the packaged skill in an installed build (6.7).
11. Whether a run record of an older version still loads when the eval-building fields are gone. Phase 4 checks it before the fields go (8.2).
12. The count of the tests of `test_agent_templates.py` in each class (9.2), and which tests of `test_smells.py`, `test_detectability.py` and `test_analysis.py` pin arithmetic that moved.
13. Whether the rewritten `packaging/fake_claude.py` still needs the `mcp` client, and whether another member of the workspace holds the upper limit `<2` on `mcp` that HT's line holds for `kiln-ai` today (8.1).
14. Where the MCP project kept the script of its sentence diff (3.9).
15. Which tests of `test_restrictions.py` read a run-folder file that loop code no longer writes after step 4 (9.2).
16. That the part of the planner's entry text which 3.1 names as not ported, about 1,900 characters, is text that Kiln's index holds. The two texts were compared by reading, not by a diff. The sentence diff lists each sentence (3.9).
17. That the smoke script can install HT's wheel with wheels built from the workspace members it depends on, and that the wheel of `kiln-mcp-server` holds `skill_checks` and the skill tree (8.1, 6.7).

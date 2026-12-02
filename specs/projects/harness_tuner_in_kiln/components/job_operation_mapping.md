# Job-bound MCP operation mapping

The desktop issuer supplies the project, task, job, run state, grant-specific answer store and scratch paths. The API tool accepts the 18 native methods below only when they appear in the job's grant. A private action uses `POST /api/harness_tuner/actions/<operation>` and the corresponding gateway request model. The job server validates arguments and returns the projected operation result. The ten dispatch-specific sets are defined by `ROLE_OPS` and the install/export grants by `SKILL_INSTALLER_TOOLS`. The default desktop connection and pinned stdio path remain independently selectable.

## Finding and calling a granted operation

On a job connection, `GET /api/harness_tuner/actions/<operation>/schema` describes a granted native route, private action or installer action. The response gives the method, path, arguments and shape of the successful response before filtering. For operations that page a large answer, it also describes the continuation response.

Kiln sets `X-Kiln-Role` from the connection. For split-specific evidence, a job calls its granted `get_train_results` or `get_val_summary` operation. The optional `jq_filter` argument uses the same jq language as the public Kiln API tool to filter the data the job may read. It runs after Kiln applies the grant and before the tool returns or saves a successful result. HTTP errors and job refusals remain visible. The [job API guide](../../../../app/mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/api_calls.md) shows how to project training rows, sort model listings and retrieve an oversized result.

## Native operations

In these paths, `P` stands for `/api/projects/{assigned_project}` and `T` for `P/tasks/{assigned_task}`. Callers supply no query parameters. The server adds the assigned task when asking Kiln for available tools.

| Operation | Kiln method and path | Job behavior |
| --- | --- | --- |
| `ping` | GET /ping | Return the native JSON string `pong`. |
| `get_task` | GET T | Project the assigned task, requirements and schemas. |
| `list_run_configs` | GET T/run_configs | Apply the job's candidate or parent ID list before returning rows. |
| `list_prompts`, `get_prompt_text` | GET T/prompts, GET T/gen_prompt/{id} | Render stored-example generators from the job’s eligible training runs. Verify frozen examples and omit unverified text from lists. |
| `create_prompt` | POST T/prompts | Save the typed prompt and provenance to the assigned task. |
| `list_specs`, `get_spec` | GET T/specs, GET T/specs/{id} | Apply the assigned spec list when present. |
| `list_code_tools`, `get_code_tool` | GET P/code_tools, GET P/code_tools/{id} | Return published project tool data through the profile's read grant. |
| `list_skills`, `get_skill`, `get_skill_content` | GET P/skills, GET P/skills/{id}, GET P/skills/{id}/content | Return skill metadata or text through the matching API. |
| `list_available_tools`, `list_documents` | GET P/available_tools, GET P/documents | Bind the tools to the assigned task and project document metadata to names, kinds and tags. |
| `list_rag_configs`, `get_rag_config` | GET P/rag_configs, GET P/rag_configs/{id} | Project the project's retrieval stages. |
| `compute_statistics` | POST /api/statistics | Apply the baseline numeric projection to Kiln's calculation on supplied values. |

## Private actions

| Operations | Reason the job needs an action |
| --- | --- |
| `get_run_config` | Select the assigned row from Kiln's run-config list. |
| `list_models`, `get_model_details`, `list_providers` | Combine Kiln's current availability with the trusted run's catalog and model policy. |
| `list_evals`, `get_eval`, `get_eval_config` | Add frozen train counts, project the judge and bind a description to its assigned eval and current judge. |
| `get_train_results`, `get_task_run`, `list_train_items`, `get_train_expected`, `get_failure_cards` | Establish train membership and assigned items. For an explicit item list, `get_train_results` verifies every selected trace before pagination. An unverifiable selected trace refuses the request. Failure cards also check the comparison rows. Baseline review receives its assigned sample without judgment. |
| `memory_list`, `memory_get`, `memory_summary` | Limit scopes and exclude protected records before counting or fetching them. Builder and probe read the baseline ID from their input. |
| `memory_create`, `memory_update`, `record_external_defect` | Protect stored and requested workflow tags, record writes and merge typed defect reports using run evidence. |
| `get_tool_definition`, `get_kiln_task_tool` | Resolve OpenEnv definitions separately and follow permitted task-tool references to their actual instructions and run config. |
| `list_rag_parts`, `rag_search` | Combine part catalogs with model policy and index budget, or check the retrieval corpus before calling the role-protected search. |
| `create_run_config`, `validate_input_transform`, `rename_run_config` | Validate assigned parents, model and tool locks, inheritance and transform behavior. Track newly created configs and validate typed writes. |
| `create_sub_agent`, `run_task` | Construct the related task, config and tool in order, or drive one assigned train input with the run policy, probe budget and persisted receipt. |
| `create_code_tool`, `test_code_tool`, `trust_code_tools` | The candidate refuses creation and testing of newly authored Python tools. An assigned run can use an existing owner-trusted tool. The trust action confirms an existing owner grant. |
| `archive_code_tool`, `archive_skill` | Check the run's ownership record and owner locks before modifying an artifact. |
| `create_rag_config`, `index_rag_config`, `archive_rag_config` | Check project corpus, models, index budget, ownership and attachment state. Record the stages as they are created. |
| `create_spec`, `create_eval`, `add_eval_items` | Enforce eval-build opt-in, let trusted code assign split tags and restrict updates to the issue's own new eval. |
| `create_eval_config`, `set_current_eval_config`, `test_judge`, `run_train_eval` | Enforce issue-owned eval/judge IDs, model policy and train-only jobs. Model-authored Python judges require a confined executor. |
| `get_val_summary`, `get_answer_part` | Read only the run's code-assembled promotion table or this grant's retained response page. |

For fresh subject runs issued by a bound job, each RAG search applies the project-wide held-out corpus guard. It checks actual index hits before a reranker sees them and checks the returned chunks before the model sees them. Nested calls inherit the guard. The job registry binds background workers to the submitting grant when it queues them, including across pause, resume and deduplication. A stored result that could contain historical subject retrieval has no such guarantee. The job withholds affected historical train rows and task-run evidence when held-out splits are present. The server records direct-run provenance at creation. For a drive-only eval, it matches the worker’s completed job, execution attempt, train item and task-run ID before exposing the trace. Judged jobs can reuse historical scores and receive the historical evidence check. A stored subject or code-tool allowlist can name a task tool or MCP server whose binding the owner can change. Its current target cannot certify a historical trace. Direct MCP configs have the same limitation. A known Kiln-agent trace showing no tool calls and a fresh drive with a verified receipt remain readable. A direct MCP run can record a user/assistant-only transcript even though it invokes a tool.

Bound jobs that can read training answers may render few-shot, multi-shot, repair and chain-of-thought variants. Selection uses dataset runs eligible both at registration and at the time of use, within the assigned evals and item IDs. Kiln keeps its normal repair priority, rating order, example count and formatting. Builds freeze the scoped prompt. When no eligible run qualifies, the normal generator returns instructions without examples. A nested task has no assignment to the parent’s examples. Baseline review cannot read labelled examples. The job rechecks identifiable frozen prompts, including when they are used by a subject. Fine-tune prompts without verifiable source information and unidentifiable older frozen prompts are withheld. A drive receipt records fingerprints of the dataset prompts actually used by its subjects. The receiving job verifies them against its current assignment. Ordinary desktop and chat rendering retain their existing dataset selection.

The installer contributes two additional actions. Builder can install and export, while probe can install. Each operation holds the scratch directory open while copying regular files and checks names, links and byte limits. Export requires a new destination. Installation preserves bundle validation, provenance and the trusted project write.

The owner accepted deferring newly authored Python for the six comparison runs. Existing owner-trusted Python tools and judges can run within the job's assignment. Record any experiment that changes because the candidate cannot author or test new Python. The owner reviews those differences before deciding on cutover. See the [comparison instructions](../phase_1_trial.md#six-human-run-demo-comparisons).

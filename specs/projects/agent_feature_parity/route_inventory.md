# API route inventory

Generated from `make_app()` routes on this branch (`route_inventory.json` holds the raw data). Columns:

- **MCP**: which `/mcp` connection roles can call the route through `call_kiln_api`. `chat` means the default connection a coding agent uses (`chat` and `open`). `✗` means no MCP connection can call it.
- **Assistant**: the in-app Kiln Assistant policy (`x-agent-policy`): allow, deny, or allow with user approval.
- **Split rule**: the `eval_data` check applied to held-out (val/test) data.

| | Routes |
|---|---:|
| chat | 257 |
| ✗ | 39 |
| total | 296 |

## (untagged)

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/docs` | swagger_ui_html | ✗ | — |  |
| GET | `/docs/oauth2-redirect` | swagger_ui_redirect | ✗ | — |  |
| GET | `/openapi.json` | openapi | ✗ | — |  |
| GET | `/redoc` | redoc_html | ✗ | — |  |
| GET | `/scalar` | scalar_html | ✗ | — |  |

## Agent

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/tasks/{task_id}/agent_overview` | Agent Overview | chat | allow |  |

## Code Tools

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/code_tools` | List Code Tools | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/code_tools` | Create Code Tool | chat | approval |  |
| POST | `/api/projects/{project_id}/code_tools/save_tested` | save_locally_tested_tool | ✗ | deny |  |
| DELETE | `/api/projects/{project_id}/code_tools/{code_tool_id}` | Delete Code Tool | chat | deny |  |
| GET | `/api/projects/{project_id}/code_tools/{code_tool_id}` | Get Code Tool | chat +tuner | allow |  |
| PATCH | `/api/projects/{project_id}/code_tools/{code_tool_id}` | Update Code Tool Metadata | chat | allow |  |
| POST | `/api/projects/{project_id}/code_tools/{code_tool_id}/archive` | Archive/Unarchive Code Tool | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/test_code_tool` | Test Code Tool | chat | approval |  |

## Copilot

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/chat` | Stream Chat | ✗ | deny |  |
| POST | `/api/chat/execute-tools` | Execute approved client tools and continue chat stream | ✗ | deny |  |
| GET | `/api/chat/sessions` | List chat sessions | chat | deny |  |
| DELETE | `/api/chat/sessions/{session_id}` | Delete chat session | chat | deny |  |
| GET | `/api/chat/sessions/{session_id}` | Get chat session | chat | deny |  |
| GET | `/api/chat/version_policy` | Client version policy | chat | deny |  |
| POST | `/api/copilot/clarify_spec` | clarify_spec | chat | approval |  |
| POST | `/api/copilot/generate_batch` | generate_batch | chat | approval |  |
| POST | `/api/copilot/question_spec` | question_spec | chat | approval |  |
| POST | `/api/copilot/refine_spec` | refine_spec | chat | approval |  |
| POST | `/api/copilot/refine_spec_with_question_answers` | submit_question_answers | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/copilot/batch_plan` | batch_plan | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/copilot/data_guide_job/start` | start_data_guide_job | chat | approval |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/copilot/data_guide_job/{job_id}/result` | data_guide_job_result | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/copilot/data_guide_job/{job_id}/status` | data_guide_job_status | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/copilot/parse_import_file` | parse_import_file | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/spec_with_copilot` | create_spec_with_copilot | chat | approval |  |

## Documents

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/check_library_state` | check_library_state | chat | allow |  |
| GET | `/api/projects/{project_id}/chunker_configs` | get_chunker_configs | chat | allow |  |
| POST | `/api/projects/{project_id}/create_chunker_config` | create_chunker_config | chat | allow |  |
| POST | `/api/projects/{project_id}/create_embedding_config` | create_embedding_config | chat | allow |  |
| POST | `/api/projects/{project_id}/create_extractor_config` | create_extractor_config | chat | allow |  |
| POST | `/api/projects/{project_id}/create_reranker_config` | create_reranker_config | chat | allow |  |
| POST | `/api/projects/{project_id}/create_vector_store_config` | create_vector_store_config | chat | allow |  |
| GET | `/api/projects/{project_id}/documents` | List Documents | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/documents/bulk` | Bulk Create Documents | chat | allow |  |
| POST | `/api/projects/{project_id}/documents/delete` | delete_documents | chat | deny |  |
| POST | `/api/projects/{project_id}/documents/edit_tags` | edit_tags | chat | allow |  |
| GET | `/api/projects/{project_id}/documents/tag_counts` | Get Document Tag Counts | chat | allow |  |
| GET | `/api/projects/{project_id}/documents/tags` | List Document Tags | chat | allow |  |
| DELETE | `/api/projects/{project_id}/documents/{document_id}` | delete_document | chat | deny |  |
| GET | `/api/projects/{project_id}/documents/{document_id}` | Get Document | chat | allow |  |
| PATCH | `/api/projects/{project_id}/documents/{document_id}` | patch_document | chat | approval |  |
| GET | `/api/projects/{project_id}/documents/{document_id}/download` | download_document_file | ✗ | deny |  |
| GET | `/api/projects/{project_id}/documents/{document_id}/download_extraction/{extraction_id}` | download_extraction | chat | deny |  |
| POST | `/api/projects/{project_id}/documents/{document_id}/extract` | extract_file | chat | approval |  |
| GET | `/api/projects/{project_id}/documents/{document_id}/extractions` | get_extractions | chat | allow |  |
| DELETE | `/api/projects/{project_id}/documents/{document_id}/extractions/{extraction_id}` | delete_extraction | chat | deny |  |
| GET | `/api/projects/{project_id}/documents/{document_id}/extractions/{extraction_id}` | get_extraction | chat | allow |  |
| POST | `/api/projects/{project_id}/documents/{document_id}/open_enclosing_folder` | open_document_enclosing_folder | ✗ | deny |  |
| GET | `/api/projects/{project_id}/embedding_configs` | get_embedding_configs | chat | allow |  |
| GET | `/api/projects/{project_id}/embedding_configs/{embedding_config_id}` | get_embedding_config | chat | allow |  |
| GET | `/api/projects/{project_id}/extractor_configs` | get_extractor_configs | chat | allow |  |
| GET | `/api/projects/{project_id}/extractor_configs/{extractor_config_id}` | get_extractor_config | chat | allow |  |
| PATCH | `/api/projects/{project_id}/extractor_configs/{extractor_config_id}` | patch_extractor_config | chat | approval |  |
| POST | `/api/projects/{project_id}/extractor_configs/{extractor_config_id}/documents/{document_id}/ephemeral_split` | ephemeral_split_document | chat | approval |  |
| GET | `/api/projects/{project_id}/extractor_configs/{extractor_config_id}/extractions` | List Extractions for Extractor Config | chat | allow |  |
| GET | `/api/projects/{project_id}/extractor_configs/{extractor_config_id}/progress` | get_extraction_progress | chat | allow |  |
| GET | `/api/projects/{project_id}/extractor_configs/{extractor_config_id}/run_extractor_config` | run_extractor_config | chat | approval |  |
| GET | `/api/projects/{project_id}/rag_configs` | get_rag_configs | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/rag_configs/create_rag_config` | create_rag_config | chat | allow |  |
| POST | `/api/projects/{project_id}/rag_configs/progress` | get_rag_config_progress | chat | allow |  |
| GET | `/api/projects/{project_id}/rag_configs/{rag_config_id}` | get_rag_config | chat +tuner | allow |  |
| PATCH | `/api/projects/{project_id}/rag_configs/{rag_config_id}` | update_rag_config | chat | approval |  |
| GET | `/api/projects/{project_id}/rag_configs/{rag_config_id}/run` | run_rag_config | chat | approval |  |
| POST | `/api/projects/{project_id}/rag_configs/{rag_config_id}/run_checked` | run_checked_index | ✗ | deny |  |
| POST | `/api/projects/{project_id}/rag_configs/{rag_config_id}/search` | search_rag_config | chat +tuner | allow | rag |
| GET | `/api/projects/{project_id}/reranker_configs` | get_reranker_configs | chat | allow |  |
| GET | `/api/projects/{project_id}/vector_store_configs` | get_vector_store_configs | chat | allow |  |

## Eval Builder

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_builder/author_judge` | author_judge | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_builder/build_claims` | build_claims | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_builder/ground_cases` | Ground Cases in the OpenEnv Server | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_builder/judge_traces` | Judge Saved Eval-Builder Results | chat | approval | bulk |
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_builder/multi_turn_pipeline` | Run Multi-Turn Pipeline | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_builder/preflight_model` | Preflight a Model Lane | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_builder/refine_judge` | refine_judge | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_builder/single_turn_pipeline` | Run Single-Turn Review Pipeline | chat | approval |  |

## Eval Inputs

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/tasks/{task_id}/eval_inputs` | List Eval Inputs | chat +tuner | allow | items |
| POST | `/api/projects/{project_id}/tasks/{task_id}/eval_inputs` | Create Eval Input | chat | allow |  |
| DELETE | `/api/projects/{project_id}/tasks/{task_id}/eval_inputs/{eval_input_id}` | Delete Eval Input | chat | deny |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/eval_inputs/{eval_input_id}` | Get Eval Input | chat +tuner | allow | item |
| PATCH | `/api/projects/{project_id}/tasks/{task_id}/eval_inputs/{eval_input_id}` | Update Eval Input | chat | approval | item |

## Evals

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/add_code_trust` | Check code trust for a project | chat | deny |  |
| POST | `/api/projects/{project_id}/add_code_trust` | Add code trust for a project | ✗ | deny |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/create_evaluator` | Create Evaluator | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/eval_default_judge_types` | Get Default Judge Types | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/eval_results_summary` | Get Eval Results Summary | chat +tuner | allow | numbers |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals` | List Evals | chat +tuner | allow |  |
| DELETE | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}` | Delete Eval | chat | deny |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}` | Get Eval | chat +tuner | allow |  |
| PATCH | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}` | Update Eval | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/create_eval_config` | Create Eval Config | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/create_llm_judge_config` | Create LLM Judge Eval Config | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/default_llm_judge_prompt` | Get Default LLM Judge Prompt | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}` | Get Eval Config | chat +tuner | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/eval_run/{eval_run_id}/judge_trace` | Get Eval Run Judge Trace | chat | allow | item |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_comparison` | Run Run Config Comparison | chat | approval | numbers |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison` | Get Paired Comparison Of Two Run Configs | chat +tuner | allow | numbers |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/results` | Get Eval Run Results | chat +tuner | allow | rows |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/score_summary` | Get Run Config Score Summary | chat +tuner | allow | numbers |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_configs` | List Eval Configs | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_configs_score_summary` | Get Eval Config Comparison Summary | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/progress` | Get Eval Progress | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/run_calibration` | Run Calibration | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/set_current_eval_config/{eval_config_id}` | Set Default Eval Config | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/test_v2_eval` | Test V2 Eval Config | chat | deny |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/test_v2_eval_draft` | Test V2 Eval Config Draft | chat | deny |  |

## Feedback

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback` | List Feedback | chat | allow | item |
| POST | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback` | Create Feedback | chat | allow | item |
| DELETE | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback/{feedback_id}` | Delete Feedback | chat | allow |  |

## Fine-tuning

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/download_dataset_jsonl` | Download Dataset JSONL | chat | deny | bulk |
| GET | `/api/finetune/hyperparameters/{provider_id}` | List Finetune Hyperparameters | chat | allow |  |
| GET | `/api/finetune_providers` | List Finetune Providers | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/dataset_splits` | List Dataset Splits | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/dataset_splits` | Create Dataset Split | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/finetune_dataset_info` | Get Finetune Dataset Info | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/finetunes` | List Finetunes | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/finetunes` | Create Finetune | chat | approval |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/finetunes/{finetune_id}` | Get Finetune | chat | allow |  |
| PATCH | `/api/projects/{project_id}/tasks/{task_id}/finetunes/{finetune_id}` | Update Finetune | chat | approval |  |

## Git Sync

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/git_sync/clone` | Clone Repository | ✗ | deny |  |
| DELETE | `/api/git_sync/config/{project_id}` | Delete Git Sync Config | ✗ | deny |  |
| GET | `/api/git_sync/config/{project_id}` | Get Git Sync Config | ✗ | deny |  |
| PATCH | `/api/git_sync/config/{project_id}` | Update Git Sync Config | ✗ | deny |  |
| POST | `/api/git_sync/list_branches` | List Remote Branches | ✗ | deny |  |
| GET | `/api/git_sync/oauth/authorize` | GitHub App Install Complete | ✗ | deny |  |
| GET | `/api/git_sync/oauth/callback` | OAuth Callback | ✗ | deny |  |
| POST | `/api/git_sync/oauth/start` | Start GitHub OAuth Flow | ✗ | deny |  |
| GET | `/api/git_sync/oauth/status/{state}` | OAuth Flow Status | ✗ | deny |  |
| POST | `/api/git_sync/rename_clone` | Rename Clone to Final Path | ✗ | deny |  |
| POST | `/api/git_sync/save_config` | Save Git Sync Config | ✗ | deny |  |
| POST | `/api/git_sync/scan_projects` | Scan for Kiln Projects | ✗ | deny |  |
| POST | `/api/git_sync/test_access` | Test Git Remote Access | ✗ | deny |  |
| POST | `/api/git_sync/test_write_access` | Test Write Access | ✗ | deny |  |

## Jobs

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/jobs` | List Jobs | chat | allow |  |
| POST | `/api/jobs/evals/run` | Run Eval Job | chat +tuner | approval |  |
| GET | `/api/jobs/events` | Stream Job Events | ✗ | allow |  |
| POST | `/api/jobs/wait` | Wait For Jobs | chat +tuner | allow |  |
| DELETE | `/api/jobs/{id}` | Delete Job | chat | approval |  |
| GET | `/api/jobs/{id}` | Get Job | chat +tuner | allow |  |
| POST | `/api/jobs/{id}/cancel` | Cancel Job | chat | approval |  |
| GET | `/api/jobs/{id}/errors` | Get Job Errors | chat | allow |  |
| POST | `/api/jobs/{id}/pause` | Pause Job | chat | approval |  |
| GET | `/api/jobs/{id}/result` | Get Job Result | chat | allow |  |
| POST | `/api/jobs/{id}/resume` | Resume Job | chat | approval |  |
| GET | `/api/jobs/{id}/wait` | Wait For Job | chat | allow |  |
| POST | `/api/jobs/{type}` | Create Job | chat | allow |  |

## Memory

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/memories` | List Memories | chat +tuner | allow | memory |
| POST | `/api/projects/{project_id}/memories` | Save Memory | chat +tuner | allow | memory |
| GET | `/api/projects/{project_id}/memories/by_ids` | Get Memories | chat +tuner | allow | memory |
| GET | `/api/projects/{project_id}/memories/summary` | Memory Summary | chat +tuner | allow | memory |
| DELETE | `/api/projects/{project_id}/memories/{memory_id}` | Delete Memory | chat | allow | memory |
| PATCH | `/api/projects/{project_id}/memories/{memory_id}` | Update Memory | chat +tuner | allow | memory |

## Multiturn SDG

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/projects/{project_id}/tasks/{task_id}/multiturn_sdg/generate_cases` | Generate Multi-Turn SU Cases | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/multiturn_sdg/run_cases_batch` | Run Multi-Turn SU Cases Batch | chat | approval |  |

## OpenEnv Servers

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/openenv_servers` | List OpenEnv Servers | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/openenv_servers` | Create OpenEnv Server | chat | approval |  |
| DELETE | `/api/projects/{project_id}/openenv_servers/{openenv_server_id}` | Delete OpenEnv Server | chat | approval |  |
| GET | `/api/projects/{project_id}/openenv_servers/{openenv_server_id}` | Get OpenEnv Server | chat | allow |  |
| PATCH | `/api/projects/{project_id}/openenv_servers/{openenv_server_id}` | Update OpenEnv Server | chat | approval |  |
| POST | `/api/projects/{project_id}/openenv_servers/{openenv_server_id}/archive` | Archive OpenEnv Server | chat | approval |  |
| GET | `/api/projects/{project_id}/openenv_servers/{openenv_server_id}/reset_arguments_brief` | Get OpenEnv Server Reset Arguments Brief | chat | allow |  |
| GET | `/api/projects/{project_id}/openenv_servers/{openenv_server_id}/reset_schema` | Get OpenEnv Server Reset Schema | chat | allow |  |
| GET | `/api/projects/{project_id}/openenv_servers/{openenv_server_id}/tools` | List OpenEnv Server Tools | chat +tuner | allow |  |
| GET | `/api/projects/{project_id}/openenv_servers/{openenv_server_id}/version` | Get Environment Version | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/run_openenv_server` | Get Run Environment | chat | allow |  |

## Projects

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| DELETE | `/api/delete_project/{project_id}` | Delete Project | chat | deny |  |
| POST | `/api/import_project` | Import Project | chat | approval |  |
| GET | `/api/projects` | List Projects | chat | allow |  |
| POST | `/api/projects` | Create Project | chat | allow |  |
| GET | `/api/projects/{project_id}` | Get Project | chat | allow |  |
| PATCH | `/api/projects/{project_id}` | Update Project | chat | approval |  |

## Prompts

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/projects/{project_id}/tasks/{task_id}/build_prompt_with_examples` | Build Prompt With Examples | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/gen_prompt/{prompt_id}` | generate_prompt | chat +tuner | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/prompts` | List Prompts | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/prompts` | Create Prompt | chat +tuner | allow |  |
| DELETE | `/api/projects/{project_id}/tasks/{task_id}/prompts/{prompt_id}` | Delete Prompt | chat | deny |  |
| PATCH | `/api/projects/{project_id}/tasks/{task_id}/prompts/{prompt_id}` | Update Prompt | chat | approval |  |

## Providers & Models

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/available_embedding_models` | List Available Embedding Models | chat | allow |  |
| GET | `/api/available_models` | List Available Models | chat | allow |  |
| GET | `/api/available_reranker_models` | List Available Reranker Models | chat | allow |  |
| GET | `/api/model_info/model_details` | Get Model Info Details | chat +tuner | allow |  |
| GET | `/api/model_info/models` | List Model Info | chat +tuner | allow |  |
| GET | `/api/model_info/providers` | List Model Info Providers | chat +tuner | allow |  |
| POST | `/api/provider/connect_api_key` | Connect Provider API Key | ✗ | deny |  |
| POST | `/api/provider/create_kiln_copilot_api_key` | Create Kiln Copilot API Key | ✗ | deny |  |
| POST | `/api/provider/disconnect_api_key` | Disconnect Provider API Key | ✗ | deny |  |
| POST | `/api/provider/docker_model_runner/connect` | Connect Docker Model Runner | chat | deny |  |
| POST | `/api/provider/ollama/connect` | Connect Ollama | chat | deny |  |
| DELETE | `/api/provider/openai_compatible` | Delete OpenAI Compatible Provider | ✗ | deny |  |
| POST | `/api/provider/openai_compatible` | Add OpenAI Compatible Provider | ✗ | deny |  |
| GET | `/api/provider/verify_kiln_copilot_api_key` | Verify Kiln Copilot API Key | chat | allow |  |
| GET | `/api/providers/embedding_models` | List Provider Embedding Models | chat | allow |  |
| GET | `/api/providers/models` | List Provider Models | chat | allow |  |
| GET | `/api/providers/reranker_models` | List Provider Reranker Models | chat | allow |  |
| GET | `/api/settings/available_providers` | List Available Providers | chat | deny |  |
| DELETE | `/api/settings/user_models` | Delete User Model | chat | deny |  |
| GET | `/api/settings/user_models` | List User Models | chat | deny |  |
| POST | `/api/settings/user_models` | Add User Model | chat | deny |  |

## Run Configs

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/projects/{project_id}/tasks/{task_id}/archive_tuner_config` | Archive Tuner Config | ✗ | deny |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/mcp_run_config` | create_mcp_run_config | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/run_configs` | List Run Configs | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/run_configs` | Create Run Config | chat +tuner | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/run_configs/eval_scores` | List Eval Scores For All Run Configs | chat +tuner | allow | numbers |
| PATCH | `/api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}` | Update Run Config | chat +tuner | approval |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_detectability` | Get Run Config Eval Detectability | chat | allow | numbers |
| GET | `/api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_scores` | Get Run Config Eval Scores | chat +tuner | allow | numbers |
| GET | `/api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/smell_check` | Check Run Config For Smells | chat | allow |  |
| POST | `/api/validate_input_transform_template` | validate_input_transform_template | chat | allow |  |

## Runs

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/projects/{project_id}/tasks/{task_id}/run` | Execute Run | chat | approval | item |
| GET | `/api/projects/{project_id}/tasks/{task_id}/runs` | List Runs | chat | allow | exclude |
| POST | `/api/projects/{project_id}/tasks/{task_id}/runs` | Create Run | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/runs/bulk_upload` | Bulk Upload Runs | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/runs/delete` | Delete Runs | chat | deny |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/runs/edit_tags` | Edit Run Tags | chat | allow |  |
| DELETE | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}` | Delete Run | chat | deny |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}` | Get Run | chat +tuner | allow | item |
| PATCH | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}` | Update Run | chat | approval | item |
| GET | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/chain` | Get Run Chain | chat | allow | item |
| POST | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/generate_repair` | Generate Repair | chat | approval | item |
| GET | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/openenv_session` | Get Conversation OpenEnv Session | chat | allow | item |
| POST | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/save_repair` | Save Repair | chat | allow | item |
| GET | `/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/trace_text` | Get Run Trace As Text | chat +tuner | allow | item |
| GET | `/api/projects/{project_id}/tasks/{task_id}/runs_summaries` | List Run Summaries | chat | allow | exclude |
| GET | `/api/projects/{project_id}/tasks/{task_id}/tags` | List Run Tags | chat | allow |  |

## Settings & Utilities

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/check_entitlements` | Check Entitlements | chat | deny |  |
| GET | `/api/mcp/info` | Get MCP Connection Info | ✗ | deny |  |
| POST | `/api/open_logs` | Open Logs Folder | ✗ | approval |  |
| POST | `/api/open_project_folder/{project_id}` | Open Project Folder | ✗ | deny |  |
| GET | `/api/select_kiln_file` | select_kiln_file | ✗ | deny |  |
| GET | `/api/settings` | Get Settings | chat | deny |  |
| POST | `/api/settings` | Update Settings | ✗ | deny |  |
| GET | `/api/settings/{item_id}` | Get Setting Item | chat | deny |  |
| GET | `/ping` | Ping Server | chat +tuner | allow |  |

## Skills

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/skills` | get_skills | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/skills` | create_skill | chat | allow |  |
| POST | `/api/projects/{project_id}/skills/from_bundle` | Create Skill From Bundle | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/skills/from_folder` | Create Skill From Folder | chat | allow |  |
| GET | `/api/projects/{project_id}/skills/{skill_id}` | get_skill | chat +tuner | allow |  |
| PATCH | `/api/projects/{project_id}/skills/{skill_id}` | update_skill | chat +tuner | approval |  |
| GET | `/api/projects/{project_id}/skills/{skill_id}/content` | get_skill_content | chat +tuner | allow |  |
| GET | `/api/projects/{project_id}/skills/{skill_id}/files` | List Skill Files | chat +tuner | allow |  |
| GET | `/api/projects/{project_id}/skills/{skill_id}/files/{path:path}` | Get Skill File | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/skills/{skill_id}/open_enclosing_folder` | open_skill_enclosing_folder | ✗ | deny |  |

## Specs

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/projects/{project_id}/tasks/{task_id}/available_spec_name` | Resolve an Available Spec Name | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/specs` | List Specs | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/specs` | Create Spec | chat | allow |  |
| DELETE | `/api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}` | Delete Spec | chat | deny |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}` | Get Spec | chat +tuner | allow |  |
| PATCH | `/api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}` | Update Spec | chat | approval |  |

## Statistics

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/statistics` | Compute Statistics | chat +tuner | allow |  |

## Synthetic Data

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| DELETE | `/api/projects/{project_id}/tasks/{task_id}/data_gen_guide` | Delete Task Data Guide | chat | approval |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/data_gen_guide` | Get Task Data Guide | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/data_gen_guide` | Save Task Data Guide | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/data_gen_guide_preview` | Preview Task Data Guide | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/data_gen_guide_refine` | Refine Task Data Guide | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/generate_categories` | Generate Categories | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/generate_inputs` | Generate Inputs | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/generate_inputs_batch` | Generate Inputs Batch | chat | approval |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/generate_inputs_batch/{job_id}` | Generate Inputs Batch Status | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/generate_outputs_batch` | Generate Outputs Batch | chat | approval |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/generate_outputs_batch/{job_id}` | Generate Outputs Batch Status | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/generate_qna` | Generate Q&A Pairs | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/generate_sample` | Generate Sample | chat | approval |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/save_qna_pair` | Save Q&A Pair | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks/{task_id}/save_sample` | Save Sample | chat | allow |  |

## Tasks

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| POST | `/api/projects/{project_id}/create_task_from_tool` | create_task_from_tool | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks` | List Tasks | chat | allow |  |
| POST | `/api/projects/{project_id}/tasks` | Create Task | chat | allow |  |
| DELETE | `/api/projects/{project_id}/tasks/{task_id}` | Delete Task | chat | deny |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}` | Get Task | chat +tuner | allow |  |
| PATCH | `/api/projects/{project_id}/tasks/{task_id}` | Update Task | chat | approval |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/rating_options` | Get Rating Options | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks_compatible_with_tool` | tasks_compatible_with_tool | chat | allow |  |
| GET | `/api/task_summaries` | Task Summaries (agent-tuned) | chat | allow |  |

## Tools & MCP

| Method | Path | Summary | MCP | Assistant | Split rule |
|---|---|---|---|---|---|
| GET | `/api/demo_tools` | get_demo_tools | chat | deny |  |
| POST | `/api/demo_tools` | set_demo_tools | chat | deny |  |
| GET | `/api/projects/{project_id}/available_tool_servers` | get_available_tool_servers | chat | allow |  |
| GET | `/api/projects/{project_id}/available_tools` | get_available_tools | chat +tuner | allow |  |
| POST | `/api/projects/{project_id}/connect_local_mcp` | connect_local_mcp | chat | deny |  |
| POST | `/api/projects/{project_id}/connect_remote_mcp` | connect_remote_mcp | chat | deny |  |
| PATCH | `/api/projects/{project_id}/edit_kiln_task_tool/{tool_server_id}` | edit_kiln_task_tool | chat | approval |  |
| PATCH | `/api/projects/{project_id}/edit_local_mcp/{tool_server_id}` | edit_local_mcp | chat | deny |  |
| PATCH | `/api/projects/{project_id}/edit_remote_mcp/{tool_server_id}` | edit_remote_mcp | chat | deny |  |
| POST | `/api/projects/{project_id}/kiln_task_tool` | add_kiln_task_tool | chat | approval |  |
| GET | `/api/projects/{project_id}/kiln_task_tools` | get_kiln_task_tools | chat | allow |  |
| GET | `/api/projects/{project_id}/search_tools` | get_search_tools | chat | allow |  |
| GET | `/api/projects/{project_id}/tasks/{task_id}/tools/{tool_id}/definition` | get_tool_definition | chat +tuner | allow |  |
| DELETE | `/api/projects/{project_id}/tool_servers/{tool_server_id}` | delete_tool_server | chat | deny |  |
| GET | `/api/projects/{project_id}/tool_servers/{tool_server_id}` | get_tool_server | chat | allow |  |
| POST | `/api/projects/{project_id}/tool_servers/{tool_server_id}/archive` | archive_tool_server | chat | deny |  |
| GET | `/api/projects/{project_id}/tool_servers/{tool_server_id}/config` | get_tool_server_config | chat +tuner | allow |  |

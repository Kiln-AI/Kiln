# Ground Cases in the OpenEnv Server

**POST /api/projects/{project_id}/tasks/{task_id}/eval_builder/ground_cases**

**Tags:** Eval Builder

Fit each planned case to the run config's OpenEnv server, or drop it.

For each case, an agent on the grounding model picks reset arguments, finds
what the case needs in a fresh episode, and writes the judge guidance. On a
multi-turn task it fills real specifics into the simulated user kiln_server
drafted; on a single-turn task it writes the input itself, as JSON matching
the task's input schema when there is one. Cases run concurrently.

Emits (all frames `type`-discriminated):
  - grounding_started  { total }
  - case_grounded      { case_index, scenario_index, status: "grounded",
                         openenv_reset, seed_prompt, synthetic_user_info
                         (multi-turn), input (single-turn),
                         judge_guidance }
  - case_dropped       { case_index, scenario_index, drop_reason,
                         drop_detail }
  - grounding_finished { grounded, dropped, usage, usage_complete }
  - grounding_failed   { code, message }  (in place of
                         grounding_finished: an error that is not a
                         case's fault, such as an unreachable server,
                         stopped every case)
Terminated by `data: complete`. case_index is the position in `cases`.
Disconnecting cancels the cases still running and ends their episodes.
A run config whose tools reach no OpenEnv server, or several, is a 400. Cases
whose shape doesn't match the task's turn mode are a 422.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|task_id|string|Yes|The unique identifier of the task.|

### Request Body

**Content Type:** `application/json`

|Field|Type|Required|Description|
|-|-|-|-|
|target_run_config|one of: KilnAgentRunConfigProperties, McpRunConfigProperties or null|No|Inline run config for the target task, used verbatim — the same full properties shape a manual run sends, tools included. For driving a config that isn't worth saving (ad-hoc experiments, scripting). Must be a Kiln agent config. Exactly one of target_run_config / target_run_config_id is required.|
|target_run_config_id|one of: string or null|No|ID of one of the target task's saved run configs. The drive uses the saved config verbatim — model, prompt, sampling, and tools — so the agent under test behaves exactly like a manual run, and driven runs attribute back to the config. Exactly one of target_run_config / target_run_config_id is required.|
|grounding_model.model_name|string|Yes|>=1 chars|
|grounding_model.model_provider|string|Yes|Enumeration of supported AI model providers. One of: openai, groq, amazon_bedrock, ollama, openrouter, fireworks_ai, kiln_fine_tune, kiln_custom_registry, openai_compatible, anthropic, gemini_api, azure_openai, huggingface, vertex, together_ai, siliconflow_cn, cerebras, docker_model_runner, featherless_ai, cloudflare, typesafe|
|grounding_model.thinking_level|one of: string or null|No|The thinking level, one of the levels the model's provider offers. Unset uses the model's default.|
|specification|string|Yes|The eval's specification: what the eval tests. >=1 chars|
|data_guide|one of: string or null|No|The task's Data Guide: who uses the agent under test, what they ask and what its inputs look like. Omit when the task has none.|
|example_input|one of: string or null|No|Single-turn tasks only: a real input from the task's dataset, for the format and voice of the inputs the grounding agent writes.|
|cases|array of GroundCaseApi|Yes|The cases to ground. Frames refer to each by its position here (case_index).|

## Responses

### 200 OK

Successful Response

### 422 Validation Error

Validation Error

|Field|Type|Description|
|-|-|-|
|detail|array of ValidationError||

## Schemas

### ToolsRunConfig

A config describing which tools are available to a task.

|Field|Type|Required|Description|
|-|-|-|-|
|tools|array of string|Yes|The IDs of the tools available to the task.|

### JinjaInputTransform

Render the task input via a Jinja2 template, producing the first user
message sent to the model. See specs/projects/templates/functional_spec.md
for the full contract.

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|No|One of: jinja|
|template|string|Yes|Jinja2 template source. Validated at save time.|

### KilnAgentRunConfigProperties

A configuration for running a task using a Kiln AI agent.

This includes everything needed to run a task, except the input and task ID. Running the same RunConfig with the same input should make identical calls to the model (output may vary as models are non-deterministic).

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|No|One of: kiln_agent|
|model_name|string|Yes|The model to use for this run config.|
|model_provider_name|string|Yes|Enumeration of supported AI model providers. One of: openai, groq, amazon_bedrock, ollama, openrouter, fireworks_ai, kiln_fine_tune, kiln_custom_registry, openai_compatible, anthropic, gemini_api, azure_openai, huggingface, vertex, together_ai, siliconflow_cn, cerebras, docker_model_runner, featherless_ai, cloudflare, typesafe|
|prompt_id|string|Yes|The prompt to use for this run config. Defaults to building a simple prompt from the task if not provided.|
|top_p|number|No|The top-p value to use for this run config. Defaults to 1.0.|
|temperature|number|No|The temperature to use for this run config. Defaults to 1.0.|
|max_output_tokens|one of: integer or null|No|The most tokens the model may generate in one model call, reasoning tokens included. A run can make several model calls. If None, nothing is sent and the provider's default applies. A reply cut off at the limit can fail a structured output task.|
|seed|one of: integer or null|No|A seed for the model's sampling, between 0 and 2147483647. Providers that take one make a best effort to repeat the same output for the same request. If None, nothing is sent. Dropped for models that do not accept it.|
|frequency_penalty|one of: number or null|No|Between -2 and 2. A positive value lowers the chance of a token the more often it already appears in the reply. If None, nothing is sent. Dropped for models that do not accept it.|
|presence_penalty|one of: number or null|No|Between -2 and 2. A positive value lowers the chance of any token that already appears in the reply. If None, nothing is sent. Dropped for models that do not accept it.|
|structured_output_mode|string|Yes|Enumeration of supported structured output modes.

- json_schema: request json using API capabilities for json_schema
- function_calling: request json using API capabilities for function calling
- json_mode: request json using API's JSON mode, which should return valid JSON, but isn't checking/passing the schema
- json_instructions: append instructions to the prompt to request json matching the schema. No API capabilities are used. You should have a custom parser on these models as they will be returning strings.
- json_instruction_and_object: append instructions to the prompt to request json matching the schema. Also request the response as json_mode via API capabilities (returning dictionaries).
- json_custom_instructions: The model should output JSON, but custom instructions are already included in the system prompt. Don't append additional JSON instructions.
- default: let the adapter decide (legacy, do not use for new use cases)
- unknown: used for cases where the structured output mode is not known (on old models where it wasn't saved). Should lookup best option at runtime. One of: default, json_schema, function_calling_weak, function_calling, json_mode, json_instructions, json_instruction_and_object, json_custom_instructions, unknown|
|thinking_level|one of: string or null|No|The thinking level to use for this run config. If None, defaults may apply.|
|tools_config|one of: ToolsRunConfig or null|No|The tools config to use for this run config, defining which tools are available to the model.|
|input_transform|one of: JinjaInputTransform or null|No|Optional transform applied to the task input at run time, producing the first user message sent to the model. Default None preserves the identity path.|

### McpRunConfigProperties

A configuration for running a task via an MCP tool.

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|No|One of: mcp|
|tool_reference.tool_id|string|Yes|The MCP tool ID to call (mcp::local|remote::<server_id>::<tool_name>).|
|tool_reference.tool_server_id|one of: string or null|No|The MCP tool server ID.|
|tool_reference.tool_name|one of: string or null|No|The MCP tool name.|
|tool_reference.input_schema|one of: object or null|No|Snapshot of the MCP tool input schema.|
|tool_reference.output_schema|one of: object or null|No|Snapshot of the MCP tool output schema.|

### GroundCaseApi

One planned case to ground: its plan item and, on a multi-turn task, the
simulated user kiln_server drafted for it. A single-turn task's case is its plan
item alone: the grounding agent writes its input.

|Field|Type|Required|Description|
|-|-|-|-|
|scenario_index|integer|Yes|The plan item's position in the approved plan. >=0.0|
|scenario|string|Yes|The plan item's text. >=1 chars|
|seed_prompt|one of: string or null|No|Multi-turn only: the drafted opening message.|
|synthetic_user_info|one of: string or null|No|Multi-turn only: kiln_server's tagged blob: <persona>, <goal>, optional <behavior_guidance>.|

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||

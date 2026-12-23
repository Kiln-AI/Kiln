# Run Single-Turn Review Pipeline

**POST /api/projects/{project_id}/tasks/{task_id}/eval_builder/single_turn_pipeline**

**Tags:** Eval Builder

Run the task once on each generated input, then judge each run, as one stream.

The single-turn stream: [run → judge] per generated input.

The one-turn sibling of multi_turn_pipeline: the task runs ONCE per
input on the target run config — tools live, the user's keys — and
each persisted, batch-tagged run is judged locally.

Emits (all frames `type`-discriminated; errors carry {code, message}):
  - batch_started   { batch_tag, total_cases }
  - case_driven     { case_index, leaf_run_id }
  - case_judged     { case_index, leaf_run_id, raw_input, raw_output,
                      judge_score, judge_reasoning, total_cost,
                      trace }
  - case_failed     { case_index, stage: "run" | "judge", code,
                      message, error_type }  (batch continues)
  - batch_completed { judged, failed, batch_tag, total_cost }
  - batch_aborted   { error, stage }  (in place of batch_completed:
                      a config-scoped judge failure aborted the whole
                      batch; results already streamed remain valid)
  - batch_failed    { code, message }  (in place of batch_completed:
                      an orchestration-level crash ended the stream;
                      results already streamed remain valid)
Terminated by `data: complete`. No turn frames appear on this stream
(each case is one run). raw_input is the run's own input string,
kept verbatim because the saved eval reads that same string back;
raw_output is the role-labelled transcript rendering, not the closing
message. `trace` is the run's structured trace (tool calls included)
and is what the judge scored, matching what the saved eval will
score. Claims are built afterwards, per opened trace, via
build_claims.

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
|replace_batch_tags|array of string|No|Batch tags of previous drives this one supersedes (aborted re-drives can leave several behind). Their runs are deleted once this drive has produced replacements (delete-on-redrive), so abandoned batches don't accumulate on disk — and a wholesale drive failure never destroys the only batch the user has.|
|target_run_config|one of: KilnAgentRunConfigProperties, McpRunConfigProperties or null|No|Inline run config for the target task, used verbatim — the same full properties shape a manual run sends, tools included. For driving a config that isn't worth saving (ad-hoc experiments, scripting). Must be a Kiln agent config. Exactly one of target_run_config / target_run_config_id is required.|
|target_run_config_id|one of: string or null|No|ID of one of the target task's saved run configs. The drive uses the saved config verbatim — model, prompt, sampling, and tools — so the agent under test behaves exactly like a manual run, and driven runs attribute back to the config. Exactly one of target_run_config / target_run_config_id is required.|
|inputs|array of string|Yes|The generated task inputs, one run each — typically one per approved batch-plan prompt. For tasks with an input schema, each entry is the input as a JSON string (the same encoding the saved eval's inputs-only items store). Capped at the multi-turn batch size: the two arms share one batch budget.|
|input_model_name|string|Yes|The model that generated the inputs (recorded on each run's input source, like the /generate output writer records it). >=1 chars|
|input_provider|string|Yes|Enumeration of supported AI model providers. One of: openai, groq, amazon_bedrock, ollama, openrouter, fireworks_ai, kiln_fine_tune, kiln_custom_registry, openai_compatible, anthropic, gemini_api, azure_openai, huggingface, vertex, together_ai, siliconflow_cn, cerebras, docker_model_runner, featherless_ai, cloudflare, typesafe|
|batch_tag|one of: string or null|No|Optional user-supplied batch label. Constrained to [A-Za-z0-9_-]{1,64} so it can safely be used as a tag on the driven TaskRuns. Auto-generated if not provided.|
|judge.prompt|string|Yes||
|judge.model_name|string|Yes||
|judge.model_provider|string|Yes|Enumeration of supported AI model providers. One of: openai, groq, amazon_bedrock, ollama, openrouter, fireworks_ai, kiln_fine_tune, kiln_custom_registry, openai_compatible, anthropic, gemini_api, azure_openai, huggingface, vertex, together_ai, siliconflow_cn, cerebras, docker_model_runner, featherless_ai, cloudflare, typesafe|
|judge.thinking_level|one of: string or null|No|The judge model's thinking level, one of the levels its provider offers. Unset uses the model's default.|
|groundings|one of: array of SingleTurnGroundingApi or null|No|Each input's OpenEnv episode and judge guidance, in the order of inputs, when the inputs were grounded in the OpenEnv server the target run config's tools reach. Omit for ungrounded inputs.|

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

### SingleTurnGroundingApi

Where a grounded single-turn input runs and what its judge reads: the
case's OpenEnv episode and judge guidance, from its case_grounded frame.

|Field|Type|Required|Description|
|-|-|-|-|
|openenv_reset.openenv_server_id|string|Yes|ID of the OpenEnv server to start the episode on. >=1 chars|
|openenv_reset.reset_kwargs|object|No|Keyword arguments for the environment's reset(), passed verbatim. Which keywords exist depends on the environment.|
|judge_guidance|string|Yes|The case's facts of the environment, which the judge reads beside the rubric. >=1 chars|

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||

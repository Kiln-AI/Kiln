# Save Repair

**POST /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/save_repair**

**Tags:** Runs

Persist a repaired output for a task run. Use after reviewing the result from Generate Repair or creating a manual repair.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|task_id|string|Yes|The unique identifier of the task within the project.|
|run_id|string|Yes|The unique identifier of the task run.|

### Request Body

**Content Type:** `application/json`

|Field|Type|Required|Description|
|-|-|-|-|
|repair_run.v|integer|No|Schema version for migration support.|
|repair_run.id|one of: string or null|No|Unique identifier for this record.|
|repair_run.path|one of: string or null|No|File system path where the record is stored.|
|repair_run.created_at|string|No|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|repair_run.created_by|string|No|User ID of the creator.|
|repair_run.parent|one of: KilnBaseModel-Input or null|No||
|repair_run.input|string|Yes|The inputs to the task. JSON formatted for structured input, plaintext for unstructured input.|
|repair_run.input_source|one of: DataSource or null|No|The source of the input: human or synthetic.|
|repair_run.output.v|integer|No|Schema version for migration support.|
|repair_run.output.id|one of: string or null|No|Unique identifier for this record.|
|repair_run.output.path|one of: string or null|No|File system path where the record is stored.|
|repair_run.output.created_at|string|No|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|repair_run.output.created_by|string|No|User ID of the creator.|
|repair_run.output.output|string|Yes|The output of the task. JSON formatted for structured output, plaintext for unstructured output.|
|repair_run.output.source|one of: DataSource or null|No|The source of the output: human or synthetic.|
|repair_run.output.rating|one of: TaskOutputRating-Input or null|No|The rating of the output|
|repair_run.repair_instructions|one of: string or null|No|Instructions for fixing the output. Should define what is wrong, and how to fix it. Will be used by models for both generating a fixed output, and evaluating future models.|
|repair_run.repaired_output|one of: TaskOutput-Input or null|No|An version of the output with issues fixed. This must be a 'fixed' version of the existing output, and not an entirely new output. If you wish to generate an ideal curatorial output for this task unrelated to this output, generate a new TaskOutput with type 'human' instead of using this field.|
|repair_run.intermediate_outputs|one of: object or null|No|Intermediate outputs from the task run. Keys are the names of the intermediate output steps (cot=chain of thought, etc), values are the output data.|
|repair_run.tags|array of string|No|Tags for the task run. Tags are used to categorize task runs for filtering and reporting.|
|repair_run.usage|one of: Usage or null|No|Usage information for the task run: the tokens and cost of its own model calls plus the usage that its tool calls reported, such as a Kiln task tool (sub-agent) with its own nested sub-agents, including one called from inside a code tool. A sub-agent that fails, or that is stopped when its code tool times out or ends, reports the model calls it completed (a refused reply included) and those of its own sub-agents; a model call still in flight when it is stopped reports nothing. A sub-agent error that ends the run (a retryable error) fails this run too, so its spend is on no record. `total_llm_latency_ms` covers only this run's own model calls. The rule is per tool message: a tool message with `usage` is counted here, one without it is not. Older task run files have Kiln task tool messages without `usage`, whose sub-agent spend is not counted; a call that reported no usage has no `usage` either.|
|repair_run.cumulative_usage|one of: MessageUsage or null|No|Sum of per-message token usage and cost across the entire trace, including any seeded prior trace: model calls (assistant messages) and the usage that tool calls reported (tool messages). None on records created before this field existed. For a fresh (non-seeded) run, the token / cost fields equal those of `usage`.|
|repair_run.synthetic_user_usage|one of: Usage or null|No|The synthetic-user driver model's spend for an eval-driven conversation, recorded beside `usage` so that `usage` stays the spend of the agent under test: its own model calls and its sub-agents, which are part of the agent. The synthetic user is not. None for ordinary runs, and for migrated legacy traces whose driver cost is fused into `usage`.|
|repair_run.trace|one of: array of one of: object, object, object, object, object, object or null|No|The trace of the task run in OpenAI format. This is the list of messages that were sent to/from the model.|
|repair_run.parent_task_run_id|one of: string or null|No|The ID of the parent task run. This is the ID of the task run that contains this task run.|
|repair_run.eval_source|one of: EvalItemSource or null|No|Set when this run was generated by an eval. Names the eval dataset item it was generated for. None for ordinary dataset runs. Runs with this set are excluded from Task.runs() by default, so they do not appear on dataset surfaces.|
|repair_run.openenv_episode|one of: OpenEnvEpisode or null|No|Set when this run used an environment: the episode its environment tools ran in, ending with the environment's final state so graders can inspect what the run did there. Project tools in the run config ran as themselves, outside the environment.|
|repair_run.reference|one of: object or null|No|Optional reference data (ground truth) a judge reads when this run is a golden eval item, keyed by reference name. Same meaning as EvalInput.reference.|
|evaluator_feedback|string|Yes|The feedback that guided the repair.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|v|integer|Schema version for migration support.|
|id|one of: string or null|Unique identifier for this record.|
|path|one of: string or null|File system path where the record is stored.|
|created_at|string|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|created_by|string|User ID of the creator.|
|input|string|The inputs to the task. JSON formatted for structured input, plaintext for unstructured input.|
|input_source|one of: DataSource or null|The source of the input: human or synthetic.|
|output.v|integer|Schema version for migration support.|
|output.id|one of: string or null|Unique identifier for this record.|
|output.path|one of: string or null|File system path where the record is stored.|
|output.created_at|string|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|output.created_by|string|User ID of the creator.|
|output.output|string|The output of the task. JSON formatted for structured output, plaintext for unstructured output.|
|output.source|one of: DataSource or null|The source of the output: human or synthetic.|
|output.rating|one of: TaskOutputRating-Output or null|The rating of the output|
|output.model_type|string||
|repair_instructions|one of: string or null|Instructions for fixing the output. Should define what is wrong, and how to fix it. Will be used by models for both generating a fixed output, and evaluating future models.|
|repaired_output|one of: TaskOutput-Output or null|An version of the output with issues fixed. This must be a 'fixed' version of the existing output, and not an entirely new output. If you wish to generate an ideal curatorial output for this task unrelated to this output, generate a new TaskOutput with type 'human' instead of using this field.|
|intermediate_outputs|one of: object or null|Intermediate outputs from the task run. Keys are the names of the intermediate output steps (cot=chain of thought, etc), values are the output data.|
|tags|array of string|Tags for the task run. Tags are used to categorize task runs for filtering and reporting.|
|usage|one of: Usage or null|Usage information for the task run: the tokens and cost of its own model calls plus the usage that its tool calls reported, such as a Kiln task tool (sub-agent) with its own nested sub-agents, including one called from inside a code tool. A sub-agent that fails, or that is stopped when its code tool times out or ends, reports the model calls it completed (a refused reply included) and those of its own sub-agents; a model call still in flight when it is stopped reports nothing. A sub-agent error that ends the run (a retryable error) fails this run too, so its spend is on no record. `total_llm_latency_ms` covers only this run's own model calls. The rule is per tool message: a tool message with `usage` is counted here, one without it is not. Older task run files have Kiln task tool messages without `usage`, whose sub-agent spend is not counted; a call that reported no usage has no `usage` either.|
|cumulative_usage|one of: MessageUsage or null|Sum of per-message token usage and cost across the entire trace, including any seeded prior trace: model calls (assistant messages) and the usage that tool calls reported (tool messages). None on records created before this field existed. For a fresh (non-seeded) run, the token / cost fields equal those of `usage`.|
|synthetic_user_usage|one of: Usage or null|The synthetic-user driver model's spend for an eval-driven conversation, recorded beside `usage` so that `usage` stays the spend of the agent under test: its own model calls and its sub-agents, which are part of the agent. The synthetic user is not. None for ordinary runs, and for migrated legacy traces whose driver cost is fused into `usage`.|
|trace|one of: array of one of: object, object, object, object, object, object or null|The trace of the task run in OpenAI format. This is the list of messages that were sent to/from the model.|
|parent_task_run_id|one of: string or null|The ID of the parent task run. This is the ID of the task run that contains this task run.|
|eval_source|one of: EvalItemSource or null|Set when this run was generated by an eval. Names the eval dataset item it was generated for. None for ordinary dataset runs. Runs with this set are excluded from Task.runs() by default, so they do not appear on dataset surfaces.|
|openenv_episode|one of: OpenEnvEpisode or null|Set when this run used an environment: the episode its environment tools ran in, ending with the environment's final state so graders can inspect what the run did there. Project tools in the run config ran as themselves, outside the environment.|
|reference|one of: object or null|Optional reference data (ground truth) a judge reads when this run is a golden eval item, keyed by reference name. Same meaning as EvalInput.reference.|
|model_type|string||

### 422 Validation Error

Validation Error

|Field|Type|Description|
|-|-|-|
|detail|array of ValidationError||

## Schemas

### KilnBaseModel-Input

Base model for all Kiln data models with common functionality for persistence and versioning.

Attributes:
    v (int): Schema version number for migration support
    id (str): Unique identifier for the model instance
    path (Path): File system path where the model is stored
    created_at (datetime): Timestamp when the model was created
    created_by (str): User ID of the creator

|Field|Type|Required|Description|
|-|-|-|-|
|v|integer|No|Schema version for migration support.|
|id|one of: string or null|No|Unique identifier for this record.|
|path|one of: string or null|No|File system path where the record is stored.|
|created_at|string|No|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|created_by|string|No|User ID of the creator.|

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

### DataSource

Represents the origin of data, either human, synthetic, file import, or tool call, with associated properties.

Properties vary based on the source type - for synthetic/tool_call sources this includes
model information, for human sources this includes creator information, for file imports
this includes file information.

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|Yes|The source type of a piece of data.

Human: a human created the data
Synthetic: a model created the data. One of: human, synthetic, file_import, tool_call|
|properties|object|No|Properties describing the data source. For synthetic things like model. For human: the human's name. For file_import: file information.|
|run_config_id|one of: string or null|No|The ID of the saved TaskRunConfig used to produce this data, if any. Only present when the run was initiated from a saved TaskRunConfig (e.g. via the saved-config dropdown or a tool call); runs configured ad-hoc from the run page leave this unset. Not validated against the file system: a TaskRunConfig may be deleted without invalidating historical runs that reference it.|
|run_config|one of: KilnAgentRunConfigProperties, McpRunConfigProperties or null|No|The run config used to generate the data, if generated by a running a model in Kiln (only true for type=synthetic).|

### TaskOutputRating-Input

A rating for a task output, including an overall rating and ratings for each requirement.

Supports:
- five_star: 1-5 star ratings
- pass_fail: boolean pass/fail (1.0 = pass, 0.0 = fail)
- pass_fail_critical: tri-state (1.0 = pass, 0.0 = fail, -1.0 = critical fail)

|Field|Type|Required|Description|
|-|-|-|-|
|v|integer|No|Schema version for migration support.|
|id|one of: string or null|No|Unique identifier for this record.|
|path|one of: string or null|No|File system path where the record is stored.|
|created_at|string|No|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|created_by|string|No|User ID of the creator.|
|type|string|No|Defines the types of rating systems available for task outputs. One of: five_star, pass_fail, pass_fail_critical, custom|
|value|one of: number or null|No|The rating value. Interpretation depends on rating type:
- five_star: 1-5 stars
- pass_fail: 1.0 (pass) or 0.0 (fail)
- pass_fail_critical: 1.0 (pass), 0.0 (fail), or -1.0 (critical fail)|
|requirement_ratings|object|No|The ratings of the requirements of the task. The ID can be either a task_requirement_id or a named rating for an eval_output_score name (in format 'named::<name>').|

### TaskOutput-Input

An output for a specific task run.

Contains the actual output content, its source (human or synthetic),
and optional rating information.

|Field|Type|Required|Description|
|-|-|-|-|
|v|integer|No|Schema version for migration support.|
|id|one of: string or null|No|Unique identifier for this record.|
|path|one of: string or null|No|File system path where the record is stored.|
|created_at|string|No|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|created_by|string|No|User ID of the creator.|
|output|string|Yes|The output of the task. JSON formatted for structured output, plaintext for unstructured output.|
|source|one of: DataSource or null|No|The source of the output: human or synthetic.|
|rating|one of: TaskOutputRating-Input or null|No|The rating of the output|

### Usage

Token usage, cost, and aggregate LLM latency for a per-run accumulator.

Extends :class:`MessageUsage` with ``total_llm_latency_ms``, which is
only meaningful while a single run is in flight (its model calls run
sequentially in real time). For per-message records and full-trace
sums use :class:`MessageUsage` — those values would mix latencies
from different points in time, so the field doesn't apply.

|Field|Type|Required|Description|
|-|-|-|-|
|input_tokens|one of: integer or null|No|The number of input tokens used.|
|output_tokens|one of: integer or null|No|The number of output tokens used.|
|total_tokens|one of: integer or null|No|The total number of tokens used.|
|cost|one of: number or null|No|The cost in US dollars, saved at runtime (prices can change over time).|
|cost_complete|one of: boolean or null|No|Whether every model call included in this usage reported a price. Absent on older records. Cost retains the known subtotal when pricing is incomplete.|
|cached_tokens|one of: integer or null|No|Number of tokens served from prompt cache. None if not reported.|
|total_llm_latency_ms|one of: integer or null|No|Total time spent waiting on LLM API calls in milliseconds. Sum of per-call latencies, excludes tool execution time.|
|subject_elapsed_ms|one of: number or null|No|Elapsed subject execution time including tools, excluding judging and time waiting for a job slot.|

### MessageUsage

Token usage and cost for a single LLM call or a multi-message sum.

Carries only the fields that are meaningfully aggregatable across
messages: token counts and cost. Per-call latency lives on the
individual message's ``latency_ms`` field; aggregating it across the
full trace would mix latencies from different points in time, so
``MessageUsage`` does NOT carry ``total_llm_latency_ms``.

The :class:`Usage` subclass adds ``total_llm_latency_ms`` for the
in-flight per-run accumulator that tracks how long this run spent
waiting on LLM calls.

|Field|Type|Required|Description|
|-|-|-|-|
|input_tokens|one of: integer or null|No|The number of input tokens used.|
|output_tokens|one of: integer or null|No|The number of output tokens used.|
|total_tokens|one of: integer or null|No|The total number of tokens used.|
|cost|one of: number or null|No|The cost in US dollars, saved at runtime (prices can change over time).|
|cost_complete|one of: boolean or null|No|Whether every model call included in this usage reported a price. Absent on older records. Cost retains the known subtotal when pricing is incomplete.|
|cached_tokens|one of: integer or null|No|Number of tokens served from prompt cache. None if not reported.|

### EvalItemSource

The eval dataset item a TaskRun was generated for.

Not the run config — that lives on the same TaskRun at
`output.source.run_config_id`.

|Field|Type|Required|Description|
|-|-|-|-|
|drive_job_id|one of: string or null|No|The judge-free job that generated this trace.|
|probe_session|one of: string or null|No|Accounting fingerprint of the tuner session that submitted the drive.|
|source_type|string|Yes|Which store the dataset item came from: an EvalInput (V2) or a TaskRun (V1-backed split). One of: eval_input, task_run|
|source_id|string|Yes|The id of the dataset item this run was generated for. Interpreted within the store named by source_type — ids are only unique within a store. >=1 chars|

### OpenEnvEpisode

One reset-to-close run on an environment, recorded on the trace of the
task run that used it. The environment's tools ran inside the episode; any other tools
in the run config ran as themselves, outside the environment.

Persisted on `TaskRun.openenv_episode` so graders (including judges added later,
which reuse the same trace) can read what the run left behind. The live session is
closed when the episode ends; `final_state` is the durable record.

|Field|Type|Required|Description|
|-|-|-|-|
|reset.openenv_server_id|string|Yes|ID of the OpenEnv server to start the episode on. >=1 chars|
|reset.reset_kwargs|object|No|Keyword arguments for the environment's reset(), passed verbatim. Which keywords exist depends on the environment.|
|episode_id|string|Yes|Kiln's id for this episode, passed to the environment's reset() as `episode_id`. >=1 chars|
|openenv_version|string|Yes|The environment's name@version as its server reported it when the episode started (not the version of the openenv package): what produced this state. Kiln trusts a version to be immutable. >=1 chars|
|reset_metadata|object|No|What the environment reported in the observation metadata when the episode was reset: facts about the starting state that judges may want, such as the scenario it started from or the clock it runs on.|
|final_state|one of: object or null|No|The environment's state() after generation, read when the episode ends. Whatever the environment chooses to report: a diff against its starting state, counters, an episode summary.|

### TaskOutputRating-Output

A rating for a task output, including an overall rating and ratings for each requirement.

Supports:
- five_star: 1-5 star ratings
- pass_fail: boolean pass/fail (1.0 = pass, 0.0 = fail)
- pass_fail_critical: tri-state (1.0 = pass, 0.0 = fail, -1.0 = critical fail)

|Field|Type|Required|Description|
|-|-|-|-|
|v|integer|No|Schema version for migration support.|
|id|one of: string or null|No|Unique identifier for this record.|
|path|one of: string or null|No|File system path where the record is stored.|
|created_at|string|No|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|created_by|string|No|User ID of the creator.|
|type|string|No|Defines the types of rating systems available for task outputs. One of: five_star, pass_fail, pass_fail_critical, custom|
|value|one of: number or null|No|The rating value. Interpretation depends on rating type:
- five_star: 1-5 stars
- pass_fail: 1.0 (pass) or 0.0 (fail)
- pass_fail_critical: 1.0 (pass), 0.0 (fail), or -1.0 (critical fail)|
|requirement_ratings|object|No|The ratings of the requirements of the task. The ID can be either a task_requirement_id or a named rating for an eval_output_score name (in format 'named::<name>').|
|model_type|string|Yes||

### TaskOutput-Output

An output for a specific task run.

Contains the actual output content, its source (human or synthetic),
and optional rating information.

|Field|Type|Required|Description|
|-|-|-|-|
|v|integer|No|Schema version for migration support.|
|id|one of: string or null|No|Unique identifier for this record.|
|path|one of: string or null|No|File system path where the record is stored.|
|created_at|string|No|Timestamp when the model was created. Timezone-aware; stores the writer's local offset. Format: date-time|
|created_by|string|No|User ID of the creator.|
|output|string|Yes|The output of the task. JSON formatted for structured output, plaintext for unstructured output.|
|source|one of: DataSource or null|No|The source of the output: human or synthetic.|
|rating|one of: TaskOutputRating-Output or null|No|The rating of the output|
|model_type|string|Yes||

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||

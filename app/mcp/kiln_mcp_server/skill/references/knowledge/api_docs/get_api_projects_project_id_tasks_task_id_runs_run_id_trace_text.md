# Get Run Trace As Text

**GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/trace_text**

**Tags:** Runs

Get one run's trace as readable plain text, with the system prompt at the top.

The text includes the stored messages. Tool definitions are available from the tool
routes using the tool IDs from the run config.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|task_id|string|Yes|The unique identifier of the task within the project.|
|run_id|string|Yes|The unique identifier of the task run.|

## Responses

### 200 OK

Successful Response

### 422 Validation Error

Validation Error

|Field|Type|Description|
|-|-|-|
|detail|array of ValidationError||

## Schemas

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||

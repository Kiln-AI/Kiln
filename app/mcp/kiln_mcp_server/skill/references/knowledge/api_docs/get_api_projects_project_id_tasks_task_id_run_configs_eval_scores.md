# List Eval Scores For All Run Configs

**GET /api/projects/{project_id}/tasks/{task_id}/run_configs/eval_scores**

**Tags:** Run Configs

Eval scores for every run config of the task, keyed by run config id. Each value matches the per-run-config eval_scores endpoint.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|task_id|string|Yes|The unique identifier of the task within the project.|

### Query Parameters

|Name|Type|Required|Default|Description|
|-|-|-|-|-|
|split|string|No|test|Which dataset split to summarize. Defaults to test. Evals without this split are omitted. One of: train, val, test|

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

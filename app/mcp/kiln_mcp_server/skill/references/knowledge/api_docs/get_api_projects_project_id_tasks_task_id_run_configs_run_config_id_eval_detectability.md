# Get Run Config Eval Detectability

**GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/eval_detectability**

**Tags:** Run Configs

Report what each eval score can show for this run config, from its stored train rows.

Returns measured facts and validation estimates at 95% confidence. Only the size
of the validation split contributes. Validation and test scores are never used.
The caller decides whether to proceed with an evaluation. On train, `room` counts
scored items that could improve. `fewest_wins` counts one-way changes needed to
pass the paired test, or is null if the baseline leaves too little room.
`interval_wins` gives the separate threshold for the interval to exclude zero.
Validation room is an estimate based on the train fraction.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The project ID.|
|task_id|string|Yes|The task ID.|
|run_config_id|string|Yes|The baseline run config ID.|

### Query Parameters

|Name|Type|Required|Default|Description|
|-|-|-|-|-|
|eval_ids|one of: array of string or null|No||Repeat for each eval to include. Defaults to unarchived evals.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|rows|array of EvalDetectabilityRow|Train evidence and validation estimates for each comparable score.|

### 422 Validation Error

Unprocessable Content

|Field|Type|Description|
|-|-|-|
|message|string||
|error_messages|one of: array of string or null||
|source_errors|one of: array of ValidationIssue or null||

## Schemas

### EvalDetectabilityRow

|Field|Type|Required|Description|
|-|-|-|-|
|n|integer|Yes||
|room|integer|Yes||
|unscored|integer|Yes||
|floor|integer|Yes||
|fewest_wins|one of: integer or null|Yes||
|best_case_change|one of: number or null|Yes||
|interval_wins|one of: integer or null|Yes||
|eval_id|string|Yes||
|eval_name|string|Yes||
|eval_config_id|string|Yes||
|score_key|string|Yes||
|score_type|string|Yes||
|direction|string|Yes||
|val.n|one of: integer or null|Yes||
|val.room_estimate|one of: integer or null|Yes||
|val.best_case_change|one of: number or null|Yes||
|val.interval_best_case|one of: integer or null|Yes||

### ValidationIssue

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|Yes||
|loc|array of string|Yes||
|msg|string|Yes||
|input|string|Yes||
|ctx|object|Yes||

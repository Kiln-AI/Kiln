# Get Paired Comparison Of Two Run Configs

**GET /api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison**

**Tags:** Evals

Compare a candidate run config with a baseline on one split of an eval, from stored results.

Returns aggregate scores and counts without item IDs or individual results.
Each item counts once, with repeated scores averaged before pairing. Positive
deltas favor the candidate. A score with no matched items has null evidence
counts. This read runs no jobs. Use the eval job endpoint first to score an
unmeasured split.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The project ID.|
|task_id|string|Yes|The task ID.|
|eval_id|string|Yes|The eval ID.|
|eval_config_id|string|Yes|The judge config ID.|
|run_config_id|string|Yes|The candidate run config ID.|

### Query Parameters

|Name|Type|Required|Default|Description|
|-|-|-|-|-|
|baseline_run_config_id|string|Yes||The run config against which to compare the candidate.|
|split|string|Yes||The eval split containing the paired items. One of: train, val, test|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|rows|array of ScoreComparison|Aggregate measurements for each comparable score, in eval definition order.|
|n_baseline_items|integer|Distinct baseline items with stored, unskipped results on the requested split.|
|n_candidate_items|integer|Distinct candidate items with stored, unskipped results on the requested split.|

### 422 Validation Error

Unprocessable Content

|Field|Type|Description|
|-|-|-|
|message|string||
|error_messages|one of: array of string or null||
|source_errors|one of: array of ValidationIssue or null||

## Schemas

### ScoreComparison

|Field|Type|Required|Description|
|-|-|-|-|
|score_key|string|Yes||
|score_type|string|Yes||
|direction|string|Yes||
|n_items|integer|Yes||
|significant|boolean|No||
|baseline_score|one of: number or null|No||
|candidate_score|one of: number or null|No||
|delta|one of: number or null|No||
|ci_low|one of: number or null|No||
|ci_high|one of: number or null|No||
|p_value|one of: number or null|No||
|n_differing|one of: integer or null|No||
|n_room|one of: integer or null|No||
|headroom|one of: number or null|No||
|fail_to_pass|one of: integer or null|No||
|pass_to_fail|one of: integer or null|No||

### ValidationIssue

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|Yes||
|loc|array of string|Yes||
|msg|string|Yes||
|input|string|Yes||
|ctx|object|Yes||

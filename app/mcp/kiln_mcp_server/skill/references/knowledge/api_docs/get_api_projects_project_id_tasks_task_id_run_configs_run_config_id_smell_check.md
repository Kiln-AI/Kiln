# Check Run Config For Smells

**GET /api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/smell_check**

**Tags:** Run Configs

Check a run configuration for seven configuration-based smells.

Reports measured facts with the threshold and its source. Missing inputs
can leave a check silent. Reads configuration, tool definitions, skill text
and model release metadata. MCP tools are read by connecting to their server
and listing its tools; OpenEnv tools are read from the environment's cached tool
list. Tools that cannot be read are listed under `unread_tools`. The check starts
no OpenEnv episode and requires no eval runs or traces.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|task_id|string|Yes|The unique identifier of the task within the project.|
|run_config_id|string|Yes|The run configuration to inspect.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|detections|array of SmellDetection|Configuration measurements outside the reference limits, in check and attachment order.|
|checked|array of SmellCheckLimit|All supported checks and their limits, including checks with unavailable inputs.|
|unread_tools|array of string|Attached tool IDs whose definitions could not be read.|
|unread_skills|array of string|Attached skill tool IDs whose text could not be read.|
|model|one of: SmellCheckModel or null|Selected model and its catalogue release date, when available.|

### 422 Validation Error

Unprocessable Content

|Field|Type|Description|
|-|-|-|
|message|string||
|error_messages|one of: array of string or null||
|source_errors|one of: array of ValidationIssue or null||

## Schemas

### SmellDetection

|Field|Type|Required|Description|
|-|-|-|-|
|smell|string|Yes||
|detector|string|Yes||
|scope|string|Yes|One of: harness|
|fact|string|Yes|<=300 chars|
|value|integer|Yes||
|reference|integer|Yes||
|reference_source|string|Yes||

### SmellCheckLimit

|Field|Type|Required|Description|
|-|-|-|-|
|detector|string|Yes||
|smell|string|Yes||
|reference|integer|Yes||
|unit|string|Yes|One of: characters, tools, skills, months|
|reference_source|string|Yes||

### SmellCheckModel

|Field|Type|Required|Description|
|-|-|-|-|
|model_name|string|Yes||
|model_provider_name|string|Yes||
|display_name|string|Yes||
|release_date|one of: string or null|Yes||
|release_date_estimated|boolean|Yes||

### ValidationIssue

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|Yes||
|loc|array of string|Yes||
|msg|string|Yes||
|input|string|Yes||
|ctx|object|Yes||

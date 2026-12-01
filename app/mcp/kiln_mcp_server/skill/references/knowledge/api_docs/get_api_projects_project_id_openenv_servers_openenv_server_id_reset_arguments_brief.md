# Get OpenEnv Server Reset Arguments Brief

**GET /api/projects/{project_id}/openenv_servers/{openenv_server_id}/reset_arguments_brief**

**Tags:** OpenEnv Servers

The OpenEnv server's reset arguments as guidance for planning eval cases. Lists each argument with its description and allowed values, read fresh from the running server's reset schema; null when it publishes none.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|openenv_server_id|string|Yes|The unique identifier of the OpenEnv server.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|brief|one of: string or null|Planner guidance listing each reset argument with its description and allowed values, or null when the server publishes no reset schema or it has no arguments.|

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

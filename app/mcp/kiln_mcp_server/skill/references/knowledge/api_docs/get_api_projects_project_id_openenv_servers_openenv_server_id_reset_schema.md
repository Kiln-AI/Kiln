# Get OpenEnv Server Reset Schema

**GET /api/projects/{project_id}/openenv_servers/{openenv_server_id}/reset_schema**

**Tags:** OpenEnv Servers

The JSON schema the OpenEnv server publishes for its reset arguments. Read fresh from the running server at url; null when it publishes none.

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
|reset_schema|one of: object or null|The JSON schema of the server's reset arguments, or null when it publishes none.|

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

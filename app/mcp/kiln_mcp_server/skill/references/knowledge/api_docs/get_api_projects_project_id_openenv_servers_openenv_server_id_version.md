# Get Environment Version

**GET /api/projects/{project_id}/openenv_servers/{openenv_server_id}/version**

**Tags:** OpenEnv Servers

The name@version the environment's OpenEnv server reports. Read fresh from the running server at url.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|openenv_server_id|string|Yes|The unique identifier of the environment.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|openenv_version|string|The name@version the server reports, or its name alone when it reports no version.|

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

# Update OpenEnv Server

**PATCH /api/projects/{project_id}/openenv_servers/{openenv_server_id}**

**Tags:** OpenEnv Servers

Change an OpenEnv server. A new url is saved only if an OpenEnv server
answers at it; other changes are saved without contacting the server.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|openenv_server_id|string|Yes|The unique identifier of the OpenEnv server.|

### Request Body

**Content Type:** `application/json`

|Field|Type|Required|Description|
|-|-|-|-|
|name|one of: string or null|No|User-facing display name.|
|description|one of: string or null|No|User-facing notes about the OpenEnv server.|
|url|one of: string or null|No|Base URL of an OpenEnv server that is already running (e.g. http://127.0.0.1:8000). Kiln connects to it; it never starts one. Evals run in this OpenEnv server send their tool calls to it.|
|named_reset_kwargs|one of: array of NamedResetKwargsRequest or null|No|Named reset kwargs a run can start the environment with, in order. The first is the default. Names must be unique.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|id|one of: string or null|The OpenEnv server's id.|
|name|string|User-facing display name.|
|description|one of: string or null|User-facing notes about the OpenEnv server.|
|url|one of: string or null|Base URL of an OpenEnv server that is already running (e.g. http://127.0.0.1:8000). Kiln connects to it; it never starts one. Evals run in this OpenEnv server send their tool calls to it.|
|named_reset_kwargs|array of NamedResetKwargs|Named reset kwargs a run can start the environment with, in order. The first is the default. Names must be unique.|
|created_at|one of: string or null|When the OpenEnv server was created.|
|created_by|one of: string or null|Who created the OpenEnv server.|
|is_archived|boolean|Whether the OpenEnv server is archived.|

### 422 Validation Error

Validation Error

|Field|Type|Description|
|-|-|-|
|detail|array of ValidationError||

## Schemas

### NamedResetKwargsRequest

Reset kwargs saved under a name, shown in the UI as an Environment Preset.

|Field|Type|Required|Description|
|-|-|-|-|
|name|string|Yes|User-facing name, unique within the environment.|
|description|one of: string or null|No|User-facing notes on what this preset starts the environment with.|
|reset_kwargs|any|No||

### NamedResetKwargs

Reset keyword arguments saved under a name, so a run can pick them by name.

Shown in the UI as an Environment Preset. A run records the kwargs it used, not
the name, because a preset can be renamed or removed later.

|Field|Type|Required|Description|
|-|-|-|-|
|name|string|Yes|User-facing name, unique within its environment. 1-120 chars|
|description|one of: string or null|No|User-facing notes on what this preset starts the environment with.|
|reset_kwargs|object|No|Keyword arguments for the environment's reset(), passed verbatim.|

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||

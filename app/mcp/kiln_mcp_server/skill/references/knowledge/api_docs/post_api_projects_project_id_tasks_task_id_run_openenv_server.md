# Get Run Environment

**POST /api/projects/{project_id}/tasks/{task_id}/run_openenv_server**

**Tags:** OpenEnv Servers

The environment a run with these tools would use, found from tool ids alone. Contacts no server, and returns an error when the tools reach more than one environment.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|task_id|string|Yes|The unique identifier of the task.|

### Request Body

**Content Type:** `application/json`

|Field|Type|Required|Description|
|-|-|-|-|
|tool_ids|array of string|Yes|The run config's tool ids, saved or not yet saved.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|openenv_server|one of: OpenEnvServerResponse or null|The one environment the tools reach, directly or through code tools and Kiln task tools.|
|error|one of: string or null|Why the tools can't be run: they reach more than one environment, or the one they reach no longer exists.|

### 422 Validation Error

Validation Error

|Field|Type|Description|
|-|-|-|
|detail|array of ValidationError||

## Schemas

### NamedResetKwargs

Reset keyword arguments saved under a name, so a run can pick them by name.

Shown in the UI as an Environment Preset. A run records the kwargs it used, not
the name, because a preset can be renamed or removed later.

|Field|Type|Required|Description|
|-|-|-|-|
|name|string|Yes|User-facing name, unique within its environment. 1-120 chars|
|description|one of: string or null|No|User-facing notes on what this preset starts the environment with.|
|reset_kwargs|object|No|Keyword arguments for the environment's reset(), passed verbatim.|

### OpenEnvServerResponse

An OpenEnv server: Kiln's saved pointer to a running OpenEnv environment.

|Field|Type|Required|Description|
|-|-|-|-|
|id|one of: string or null|No|The OpenEnv server's id.|
|name|string|Yes|User-facing display name.|
|description|one of: string or null|No|User-facing notes about the OpenEnv server.|
|url|one of: string or null|No|Base URL of an OpenEnv server that is already running (e.g. http://127.0.0.1:8000). Kiln connects to it; it never starts one. Evals run in this OpenEnv server send their tool calls to it.|
|named_reset_kwargs|array of NamedResetKwargs|No|Named reset kwargs a run can start the environment with, in order. The first is the default. Names must be unique.|
|created_at|one of: string or null|No|When the OpenEnv server was created.|
|created_by|one of: string or null|No|Who created the OpenEnv server.|
|is_archived|boolean|No|Whether the OpenEnv server is archived.|

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||

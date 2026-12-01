# Get Conversation OpenEnv Session

**GET /api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/openenv_session**

**Tags:** Runs

Whether a message sent after this turn can use the conversation's OpenEnv
session. Sessions live in this process, so after a restart every
conversation that used one reports "ended".

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|task_id|string|Yes|The unique identifier of the task within the project.|
|run_id|string|Yes|The latest turn of the multi-turn conversation.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|state|string|"none" when the conversation uses no OpenEnv server, "open" when it can take another message, "ended" when its session is gone. One of: none, open, ended|
|message|one of: string or null|Why the conversation can't continue. Set when "ended".|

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

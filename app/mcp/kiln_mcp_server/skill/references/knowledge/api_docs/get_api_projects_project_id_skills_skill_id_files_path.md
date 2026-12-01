# Get Skill File

**GET /api/projects/{project_id}/skills/{skill_id}/files/{path}**

**Tags:** Skills

Get one file of a skill as plain text.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|skill_id|string|Yes|The unique identifier of the skill.|
|path|string|Yes|SKILL.md or a relative file path under references/ or assets/.|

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

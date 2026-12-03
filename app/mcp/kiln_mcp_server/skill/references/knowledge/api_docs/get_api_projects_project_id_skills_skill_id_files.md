# List Skill Files

**GET /api/projects/{project_id}/skills/{skill_id}/files**

**Tags:** Skills

List the files of a skill, with the size of each.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|skill_id|string|Yes|The unique identifier of the skill.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|files|array of SkillFileEntry|Files with their relative paths and sizes in bytes.|

### 422 Validation Error

Unprocessable Content

|Field|Type|Description|
|-|-|-|
|message|string||
|error_messages|one of: array of string or null||
|source_errors|one of: array of ValidationIssue or null||

## Schemas

### SkillFileEntry

|Field|Type|Required|Description|
|-|-|-|-|
|path|string|Yes||
|size_bytes|integer|Yes||

### ValidationIssue

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|Yes||
|loc|array of string|Yes||
|msg|string|Yes||
|input|string|Yes||
|ctx|object|Yes||

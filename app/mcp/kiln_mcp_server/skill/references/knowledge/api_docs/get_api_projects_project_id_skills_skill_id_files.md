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

Validation Error

|Field|Type|Description|
|-|-|-|
|detail|array of ValidationError||

## Schemas

### SkillFileEntry

|Field|Type|Required|Description|
|-|-|-|-|
|path|string|Yes||
|size_bytes|integer|Yes||

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||

# Edit Eval Tags

**POST /api/projects/{project_id}/tasks/{task_id}/evals/edit_tags**

**Tags:** Evals

Add tags to, or remove tags from, several evals at once. These tags group
evals; they are not the dataset tags that select an eval's items. If some evals
aren't found or can't be read, the others are still edited.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|task_id|string|Yes|The unique identifier of the task within the project.|

### Request Body

**Content Type:** `application/json`

|Field|Type|Required|Description|
|-|-|-|-|
|eval_ids|array of string|Yes|The list of eval IDs to edit.|
|add_tags|one of: array of string or null|No|Tags to add to the evals. A tag can't be empty or contain spaces.|
|remove_tags|one of: array of string or null|No|Tags to remove from the evals.|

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

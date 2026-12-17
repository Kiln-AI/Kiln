# List MCP Server Tools

**GET /api/projects/{project_id}/tool_servers/{tool_server_id}/tools**

**Tags:** Tools & MCP

The tools the MCP server serves, read live by connecting to it.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|
|tool_server_id|string|Yes|The unique identifier of the MCP tool server.|

## Responses

### 200 OK

Successful Response

**Body:** array of MCPToolResponse

### 422 Validation Error

Validation Error

|Field|Type|Description|
|-|-|-|
|detail|array of ValidationError||

## Schemas

### MCPToolResponse

One tool an MCP server serves.

|Field|Type|Required|Description|
|-|-|-|-|
|tool_id|string|Yes|The id a run config uses to list this tool: mcp::remote::<tool_server_id>::<tool_name> or mcp::local::<tool_server_id>::<tool_name>.|
|name|string|Yes|The tool's function name, as the model sees it.|
|description|one of: string or null|No|The tool's description, as the model sees it.|
|input_schema|object|No|JSON schema of the tool's arguments.|

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||

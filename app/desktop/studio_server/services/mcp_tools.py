"""List the tools an MCP tool server serves, by connecting to it."""

import asyncio
from typing import Any

from kiln_ai.datamodel.external_tool_server import ExternalToolServer, ToolServerType
from kiln_ai.datamodel.tool_id import (
    MCP_LOCAL_TOOL_ID_PREFIX,
    MCP_REMOTE_TOOL_ID_PREFIX,
)
from kiln_ai.tools.mcp_session_manager import (
    KilnMCPError,
    MCPSessionManager,
    list_all_mcp_tools,
)
from kiln_ai.utils.exhaustive_error import raise_exhaustive_enum_error
from pydantic import BaseModel, Field

# The errors a listing raises when the server cannot be reached or listed.
MCP_LISTING_ERRORS = (KilnMCPError, ValueError, TimeoutError)


class MCPToolResponse(BaseModel):
    """One tool an MCP server serves."""

    tool_id: str = Field(
        description="The id a run config uses to list this tool: mcp::remote::<tool_server_id>::<tool_name> or mcp::local::<tool_server_id>::<tool_name>."
    )
    name: str = Field(description="The tool's function name, as the model sees it.")
    description: str | None = Field(
        default=None, description="The tool's description, as the model sees it."
    )
    input_schema: dict[str, Any] = Field(
        default_factory=dict, description="JSON schema of the tool's arguments."
    )


def mcp_tool_id_prefix(server: ExternalToolServer) -> str:
    """The tool id prefix of an MCP server's tools. Raises ValueError for a server
    that is not an MCP server."""
    match server.type:
        case ToolServerType.remote_mcp:
            return MCP_REMOTE_TOOL_ID_PREFIX
        case ToolServerType.local_mcp:
            return MCP_LOCAL_TOOL_ID_PREFIX
        case ToolServerType.kiln_task:
            raise ValueError("Kiln task tools are not available from an MCP server")
        case _:
            raise_exhaustive_enum_error(server.type)


async def list_mcp_tools(server: ExternalToolServer) -> list[MCPToolResponse]:
    """Connect to the MCP server and list its tools. Raises ValueError for a server
    that is not an MCP server or is misconfigured, and KilnMCPError when the
    connection or the listing fails."""
    prefix = mcp_tool_id_prefix(server)
    async with MCPSessionManager.shared().mcp_client(server) as session:
        tools = await list_all_mcp_tools(session)
    return [
        MCPToolResponse(
            tool_id=f"{prefix}{server.id}::{tool.name}",
            name=tool.name,
            description=tool.description,
            input_schema=dict(tool.inputSchema or {}),
        )
        for tool in tools
    ]


async def read_mcp_tools(
    server: ExternalToolServer, timeout_s: float
) -> list[MCPToolResponse]:
    """`list_mcp_tools` for a caller that only reads: a server with missing secrets
    is not connected to (ValueError), and a listing longer than `timeout_s` raises
    TimeoutError. Every failure is one of `MCP_LISTING_ERRORS`."""
    _, missing_secrets = server.retrieve_secrets()
    if missing_secrets:
        raise ValueError(
            f"Tool server '{server.name}' is missing secrets: {', '.join(missing_secrets)}"
        )
    return await asyncio.wait_for(list_mcp_tools(server), timeout_s)

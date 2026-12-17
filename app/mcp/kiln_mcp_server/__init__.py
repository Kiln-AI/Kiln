"""The Kiln MCP server, which connects a user's own agent, such as Claude Code
or Codex, to the running Kiln app."""

from kiln_mcp_server.api_tool.tmp_files import default_tmp_root
from kiln_mcp_server.server import (
    MCP_PATH,
    MCP_ROLE_PATH,
    KilnMcpServer,
    build_kiln_mcp_server,
    mcp_routes,
)

__all__ = [
    "MCP_PATH",
    "MCP_ROLE_PATH",
    "KilnMcpServer",
    "build_kiln_mcp_server",
    "default_tmp_root",
    "mcp_routes",
]

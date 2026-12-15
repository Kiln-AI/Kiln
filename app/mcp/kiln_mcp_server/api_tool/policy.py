from dataclasses import dataclass

from kiln_server.access.roles import DEFAULT_MCP_ROLE
from starlette.requests import Request


@dataclass(frozen=True)
class ConnectionScope:
    role: str


def scope_for_request(request: Request | None) -> ConnectionScope:
    if request is None:
        return ConnectionScope(DEFAULT_MCP_ROLE.name)
    return ConnectionScope(request.path_params.get("role", DEFAULT_MCP_ROLE.name))

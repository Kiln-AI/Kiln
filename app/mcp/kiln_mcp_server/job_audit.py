"""Record one outcome for each authenticated job's MCP tools/call request."""

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Protocol

from mcp import types
from mcp.server.fastmcp import FastMCP


class JobAudit(Protocol):
    def skill_result(self, path: str, success: bool) -> None: ...

    def api_result(self, method: str, path: str, success: bool) -> None: ...

    def tool_failure(self) -> None: ...


def operation_refused(body: Any) -> bool:
    """Recognize the gateway refusal and skill-installer failure envelopes."""
    return isinstance(body, dict) and (
        body.get("ok") is False
        or (set(body) == {"error"} and isinstance(body["error"], str))
    )


@dataclass
class JobCall:
    """A successful operation as observed inside the handler before response shaping."""

    skill_path: str | None = None
    api_route: tuple[str, str] | None = None


current_job_call: ContextVar[JobCall | None] = ContextVar("kiln_job_call", default=None)


def observe_job_calls(mcp: FastMCP) -> None:
    """Include SDK validation, unknown tools, result conversion and interruptions."""
    server = mcp._mcp_server
    original = server.request_handlers[types.CallToolRequest]

    async def observed(request: types.CallToolRequest) -> types.ServerResult:
        http_request = server.request_context.request
        bound = (
            getattr(http_request.state, "kiln_job_api", None)
            if http_request is not None
            else None
        )
        audit: JobAudit | None = bound.audit if bound else None
        if audit is None:
            return await original(request)

        call = JobCall()
        token = current_job_call.set(call)
        success = False
        try:
            result = await original(request)
            success = (
                isinstance(result.root, types.CallToolResult)
                and not result.root.isError
            )
            return result
        finally:
            current_job_call.reset(token)
            if success and call.skill_path is not None:
                audit.skill_result(call.skill_path, True)
            elif success and call.api_route is not None:
                audit.api_result(*call.api_route, True)
            else:
                audit.tool_failure()

    server.request_handlers[types.CallToolRequest] = observed

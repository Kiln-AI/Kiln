"""The desktop host can supply short-lived, authenticated job API transports."""

from contextlib import AbstractAsyncContextManager
from typing import Protocol

from kiln_mcp_server.api_tool.tool import ApiToolDeps


class JobBindings(Protocol):
    def run(self) -> AbstractAsyncContextManager[None]: ...

    def connection(
        self, profile: str, authorization: str
    ) -> AbstractAsyncContextManager[ApiToolDeps | None]: ...

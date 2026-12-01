"""Builds the Kiln MCP server: a stateless Streamable HTTP endpoint that the
desktop app mounts at `MCP_PATH`."""

import asyncio
import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager, nullcontext, suppress
from pathlib import Path

import httpx
from fastapi import FastAPI
from kiln_ai.utils.config import local_api_base_url
from kiln_server.access.roles import ROLES
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import StreamableHTTPASGIApp
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from kiln_mcp_server import skill_files
from kiln_mcp_server.addresses import transport_security_for
from kiln_mcp_server.api_tool.route_index import RouteIndex
from kiln_mcp_server.api_tool.tmp_files import TmpFileError, TmpFileStore
from kiln_mcp_server.api_tool.tool import ApiToolDeps, register_call_kiln_api
from kiln_mcp_server.job_audit import observe_job_calls
from kiln_mcp_server.job_bindings import JobBindings
from kiln_mcp_server.skill_tool import register_skill_tool
from kiln_mcp_server.texts import SERVER_INSTRUCTIONS

MCP_PATH = "/mcp"
MCP_ROLE_PATH = MCP_PATH + "/{role}"
SERVER_NAME = "kiln"
TMP_SWEEP_INTERVAL_SECONDS = 3600.0


class McpEndpoint:
    """The ASGI endpoint of the `/mcp` route.

    Only POST is served. A stateless server has no server-to-client stream, and
    the SDK would otherwise hold a `GET` open as an empty event stream forever.
    """

    # Read by GitSyncMiddleware: the MCP request itself is not wrapped in a
    # write lock. The REST calls a tool makes pass through the middleware.
    _git_sync_no_write_lock = True

    def __init__(self, inner: ASGIApp, bindings: JobBindings | None = None) -> None:
        self._bindings = bindings
        self._inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        role = scope.get("path_params", {}).get("role")
        if role is not None and role not in ROLES:
            await JSONResponse({"message": "Unknown MCP role."}, status_code=404)(
                scope, receive, send
            )
            return
        if scope["type"] == "http" and scope["method"] != "POST":
            response = Response(status_code=405, headers={"Allow": "POST"})
            await response(scope, receive, send)
            return
        if role and scope["path"].endswith("/job"):
            authorization = Headers(scope=scope).get("authorization", "")
            lease = (
                self._bindings.connection(role, authorization)
                if self._bindings
                else nullcontext(None)
            )
            async with lease as bound:
                if bound is None:
                    await JSONResponse(
                        {"message": "An active job grant is required."}, status_code=403
                    )(scope, receive, send)
                    return
                scope.setdefault("state", {})["kiln_job_api"] = bound
                await self._inner(scope, receive, send)
            return
        elif Headers(scope=scope).get("authorization", "").startswith("Bearer kj_"):
            await JSONResponse(
                {"message": "Use the bound job endpoint."}, status_code=403
            )(scope, receive, send)
            return
        await self._inner(scope, receive, send)


class KilnMcpServer:
    def __init__(
        self, mcp: FastMCP, tmp_files: TmpFileStore, bindings: JobBindings | None = None
    ) -> None:
        self._bindings = bindings
        self.has_job_bindings = bindings is not None
        self._mcp = mcp
        self._tmp_files = tmp_files
        self.asgi_app = McpEndpoint(
            StreamableHTTPASGIApp(mcp.session_manager), bindings
        )

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        """Serve requests while the context is open. Enter once per server,
        in the app's lifespan.

        Temp files of earlier runs are removed on entry, and expired ones every
        hour while the server runs.
        """
        await asyncio.to_thread(self._tmp_files.purge_all)
        try:
            await asyncio.to_thread(self._tmp_files.ensure_folders, ROLES)
        except (TmpFileError, OSError) as e:
            logging.getLogger(__name__).warning(
                "Could not prepare MCP save folders: %s", e
            )
        sweep = asyncio.create_task(
            sweep_expired_tmp_files(self._tmp_files, TMP_SWEEP_INTERVAL_SECONDS)
        )
        try:
            async with self._mcp.session_manager.run():
                if self._bindings is None:
                    yield
                else:
                    async with self._bindings.run():
                        yield
        finally:
            sweep.cancel()
            with suppress(asyncio.CancelledError):
                await sweep


def mcp_routes(server: KilnMcpServer) -> list[Route]:
    paths = [MCP_PATH, MCP_ROLE_PATH]
    if server.has_job_bindings:
        paths.append(MCP_ROLE_PATH + "/job")
    return [
        Route(path, endpoint=server.asgi_app, include_in_schema=False) for path in paths
    ]


async def sweep_expired_tmp_files(tmp_files: TmpFileStore, interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        await asyncio.to_thread(tmp_files.purge_expired)


@contextmanager
def _preserve_root_logging() -> Iterator[None]:
    """Undo the `logging.basicConfig` call that FastMCP makes on construction,
    so the host app keeps its own logging setup."""
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    try:
        yield
    finally:
        for handler in list(root.handlers):
            if handler not in handlers:
                root.removeHandler(handler)
        root.setLevel(level)


def build_kiln_mcp_server(
    *,
    api_app: FastAPI,
    app_version: str,
    host: str,
    port: int,
    tmp_root: Path,
    ui_origin: str | None = None,
    api_transport: httpx.AsyncBaseTransport | None = None,
    job_bindings: JobBindings | None = None,
) -> KilnMcpServer:
    """Build a new server for `api_app`, bound to `host` and `port`.

    `call_kiln_api` reaches the routes that `api_app` has at this moment, over
    loopback HTTP, or through `api_transport` when one is given. Files that it
    saves go in `tmp_root`. `ui_origin` is the address of the web UI when
    another server serves it, as Vite does under the dev server.

    Raises RuntimeError when the skill files are missing from the package, so a
    broken bundle fails at start rather than at an agent's first call.
    """
    with _preserve_root_logging():
        mcp = FastMCP(
            name=SERVER_NAME,
            instructions=SERVER_INSTRUCTIONS,
            stateless_http=True,
            json_response=False,
            log_level="WARNING",
            transport_security=transport_security_for(host),
        )
    # FastMCP has no public argument for the version it reports in serverInfo.
    mcp._mcp_server.version = app_version

    tmp_files = TmpFileStore(tmp_root)
    api_deps = ApiToolDeps(
        api_base_url=local_api_base_url(host, port),
        route_index=RouteIndex.from_app(api_app),
        tmp_files=tmp_files,
        transport=api_transport,
    )

    register_skill_tool(mcp, bound_host=host, bound_port=port, ui_origin=ui_origin)
    register_call_kiln_api(mcp, api_deps)
    if job_bindings is not None:
        observe_job_calls(mcp)
    skill_files.get_index()

    # Creates mcp.session_manager; the Starlette app it returns is not used.
    mcp.streamable_http_app()
    return KilnMcpServer(mcp, tmp_files, job_bindings)

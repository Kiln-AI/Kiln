from fastapi import FastAPI
from kiln_mcp_server import build_kiln_mcp_server, default_tmp_root, mcp_routes

from app.desktop.studio_server._version import __version__
from app.desktop.studio_server.mcp_info_api import connect_mcp_info_api


def connect_kiln_mcp_server(
    app: FastAPI, *, host: str, port: int, ui_origin: str | None = None
) -> None:
    """Mount the Kiln MCP server at `MCP_PATH`, for an app bound to `host` and
    `port`, whose web UI is at `ui_origin` when another server serves it. The
    app's lifespan must run `app.state.kiln_mcp_server.run()`.

    Call it after every API route is added: `call_kiln_api` reaches only the
    routes that exist at this point."""
    tmp_root = default_tmp_root()
    connect_mcp_info_api(app, tmp_root=tmp_root)
    server = build_kiln_mcp_server(
        api_app=app,
        app_version=__version__,
        host=host,
        port=port,
        tmp_root=tmp_root,
        ui_origin=ui_origin,
    )
    app.state.kiln_mcp_server = server
    app.router.routes.extend(mcp_routes(server))

import os
import socket

import httpx
from fastapi import FastAPI
from kiln_ai.utils.config import local_api_base_url
from kiln_mcp_server import build_kiln_mcp_server, default_tmp_root, mcp_routes

from app.desktop.studio_server._version import __version__
from app.desktop.studio_server.mcp_info_api import connect_mcp_info_api


def connect_kiln_mcp_server(
    app: FastAPI,
    *,
    host: str,
    port: int,
    ui_origin: str | None = None,
    enable_tuner_jobs: bool = False,
) -> None:
    """Mount the Kiln MCP server at `MCP_PATH`, for an app bound to `host` and
    `port`, whose web UI is at `ui_origin` when another server serves it. The
    app's lifespan must run `app.state.kiln_mcp_server.run()`.

    Call it after every API route is added: `call_kiln_api` reaches only the
    routes that exist at this point."""
    tmp_root = default_tmp_root()
    jobs = None
    if os.name == "posix" and hasattr(socket, "AF_UNIX") and enable_tuner_jobs:
        from app.desktop.studio_server.services.tuner_job_control import TunerJobControl

        # Nested subject execution inherits the job's retrieval guard through
        # the same ASGI application, including asyncio tasks started by eval jobs.
        jobs = TunerJobControl(
            local_api_base_url(host, port), httpx.ASGITransport(app=app)
        )
    connect_mcp_info_api(app, tmp_root=tmp_root, jobs=jobs)
    server = build_kiln_mcp_server(
        api_app=app,
        app_version=__version__,
        host=host,
        port=port,
        tmp_root=tmp_root,
        ui_origin=ui_origin,
        job_bindings=jobs,
    )
    app.state.kiln_mcp_server = server
    app.router.routes.extend(mcp_routes(server))

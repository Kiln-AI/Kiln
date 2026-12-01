from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI
from kiln_mcp_server import MCP_PATH, MCP_ROLE_PATH
from kiln_mcp_server.api_tool.tmp_files import role_tmp_folder
from kiln_server.access import DEFAULT_MCP_ROLE, ROLES
from kiln_server.utils.agent_checks import DENY_AGENT, NO_MCP, roles
from pydantic import BaseModel

if TYPE_CHECKING:
    from app.desktop.studio_server.services.tuner_job_control import TunerJobControl


class TunerJobInfo(BaseModel):
    version: int = 1
    control_socket: str


class McpRoleInfo(BaseModel):
    role: str
    url_path: str
    saved_files_folder: str
    saved_files_folder_real: str


class McpInfo(BaseModel):
    default_role: str
    default_url_path: str
    roles: list[McpRoleInfo]
    tuner_jobs: TunerJobInfo | None = None


def connect_mcp_info_api(
    app: FastAPI, *, tmp_root: Path, jobs: TunerJobControl | None = None
) -> None:
    @app.get(
        "/api/mcp/info",
        tags=["Settings & Utilities"],
        summary="Get MCP Connection Info",
        openapi_extra=roles(DENY_AGENT, NO_MCP),
    )
    def get_mcp_info() -> McpInfo:
        """List MCP connection paths and the folders where each role saves API responses."""
        connections = []
        for name in ROLES:
            folder = role_tmp_folder(tmp_root, name)
            connections.append(
                McpRoleInfo(
                    role=name,
                    url_path=MCP_ROLE_PATH.format(role=name),
                    saved_files_folder=str(folder),
                    saved_files_folder_real=str(folder.resolve()),
                )
            )
        return McpInfo(
            default_role=DEFAULT_MCP_ROLE.name,
            default_url_path=MCP_PATH,
            roles=connections,
            tuner_jobs=TunerJobInfo(control_socket=str(jobs.socket))
            if jobs and jobs.socket
            else None,
        )

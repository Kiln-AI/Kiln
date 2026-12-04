"""Hand a locally tested tool to the desktop process holding the project write lock."""

import asyncio
import json
import os
import secrets
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from kiln_ai.datamodel import Project
from kiln_ai.datamodel.code_tool import CodeTool
from kiln_ai.utils.config import Config
from pydantic import BaseModel, Field

from kiln_server.project_files import stage_project_record
from kiln_server.utils.agent_checks import DENY_AGENT, NO_MCP, roles


def _staging_directory() -> Path:
    return Path(Config.settings_path(create=False)).parent / "tested_tools"


def _write_receipt(path: Path, project: Project, tool: CodeTool) -> None:
    if project.path is None:
        raise ValueError("The project must have a saved path.")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    payload = {
        "project": str(project.path.resolve()),
        "project_id": project.id,
        "expires": time.time() + 120,
        "tool": tool.model_dump(mode="json", exclude={"path"}),
    }
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(payload, handle)


@asynccontextmanager
async def stage_tested_tool(project: Project, tool: CodeTool) -> AsyncIterator[str]:
    token = secrets.token_hex(32)
    path = _staging_directory() / token
    write = asyncio.create_task(asyncio.to_thread(_write_receipt, path, project, tool))
    try:
        try:
            await asyncio.shield(write)
        except asyncio.CancelledError:
            # The worker can still be creating the file when the caller cancels.
            await write
            raise
        yield token
    finally:
        await asyncio.to_thread(path.unlink, missing_ok=True)


def save_tested_tool(project: Project, token: str) -> str:
    if len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
        raise ValueError("Invalid tool receipt.")
    path = _staging_directory() / token
    claim = path.with_suffix(".saving")
    try:
        path.rename(claim)
    except FileNotFoundError as exc:
        raise ValueError("Missing or consumed tool receipt.") from exc
    try:
        payload = json.loads(claim.read_text())
        if (
            project.path is None
            or payload["project"] != str(project.path.resolve())
            or payload["project_id"] != project.id
            or time.time() > payload["expires"]
        ):
            raise ValueError("Tool receipt is expired or belongs to another project.")
        tool = CodeTool(parent=project, **payload["tool"])
        final_path = tool.build_path()
        if final_path is None or not tool.id:
            raise ValueError("The tested tool needs a new ID and saved project.")
        try:
            with stage_project_record(final_path) as folder:
                if CodeTool.from_id_and_parent_path(tool.id, project.path):
                    raise ValueError("The tested tool ID must be new in this project.")
                tool.path = folder.path / final_path.name
                tool.save_to_file()
        except FileExistsError as exc:
            raise ValueError("The tested tool ID must be new in this project.") from exc
        return tool.id
    finally:
        claim.unlink(missing_ok=True)


class TestedToolReceipt(BaseModel):
    token: str = Field(pattern=r"^[a-f0-9]{64}$")


def connect_tested_tool_api(
    app: FastAPI, project_from_id: Callable[[str], Project]
) -> None:
    @app.post(
        "/api/projects/{project_id}/code_tools/save_tested",
        tags=["Code Tools"],
        include_in_schema=False,
        openapi_extra=roles(DENY_AGENT, NO_MCP),
    )
    async def save_locally_tested_tool(
        project_id: str, request: TestedToolReceipt
    ) -> dict[str, str]:
        project = await asyncio.to_thread(project_from_id, project_id)
        try:
            tool_id = await asyncio.to_thread(save_tested_tool, project, request.token)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"id": tool_id}

"""Test and save an ordinary task tool in the local Kiln project."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kiln_ai.datamodel import Project
    from kiln_ai.utils.usage import MessageUsage

from kiln_harness_tuner.kiln_names import agent_provenance
from kiln_harness_tuner.native_lever_models import PythonToolBuild, PythonToolBuilt
from kiln_harness_tuner.restrictions import ToolLock
from kiln_harness_tuner.sub_agents import Call


async def build_python_tool(
    request: PythonToolBuild,
    *,
    project_path: Path,
    project_id: str,
    task_id: str,
    run_id: str,
    lock: ToolLock,
    call: Call,
    before_sample: Callable[[], None] | None = None,
    book_usage: Callable[[MessageUsage], None] | None = None,
) -> PythonToolBuilt:
    """Validate, run one sample, and save the same source if its result matches."""
    # Lazy imports keep the normal CLI startup out of the model adapter stack.
    from kiln_ai.adapters.errors import take_usage_before_cancel
    from kiln_ai.datamodel import Project, Task
    from kiln_ai.datamodel.code_tool import CodeTool
    from kiln_ai.datamodel.json_schema import validate_schema_with_value_error
    from kiln_ai.datamodel.provenance import KilnArtifactProvenance
    from kiln_ai.tools.base_tool import ToolCallContext
    from kiln_ai.tools.code_tool import PythonCodeTool
    from kiln_ai.tools.mcp_session_manager import mcp_session_scope
    from kiln_ai.tools.openenv_reach import single_openenv_server_id
    from kiln_ai.tools.retrieval_guard import rag_search_guard
    from kiln_ai.tools.tool_registry import validate_unique_allowlist_tool_names
    from kiln_server.access.eval_access import SubjectAccessFactory
    from kiln_server.access.roles import ROLES

    path = (project_path.expanduser() / "project.kiln").resolve()
    row = await call("GET", f"/api/projects/{project_id}")
    if (
        not isinstance(row, dict)
        or not row.get("path")
        or Path(row["path"]).resolve() != path
    ):
        raise ValueError(
            "Kiln must have this same local project open to build a Python tool."
        )

    def load_project_and_task() -> tuple[Project, Task | None]:
        project = Project.load_from_file(path)
        return project, Task.from_id_and_parent_path(task_id, project.path)

    project, task = await asyncio.to_thread(load_project_and_task)
    if project.id != project_id or task is None:
        raise ValueError("The local project or task does not match this run.")
    tool = CodeTool(
        parent=project,
        name=request.name,
        tool_function_name=request.tool_function_name,
        tool_description=request.tool_description,
        parameters_schema=request.parameters_schema,
        code=request.code,
        timeout_seconds=request.timeout_seconds,
        tool_allowlist=request.tool_allowlist,
        provenance=KilnArtifactProvenance.model_validate(
            agent_provenance(
                f"Harness tuner run {run_id}, task {task_id}. {request.reason}", []
            )
        ),
    )
    await asyncio.to_thread(check_allowlist, project, tool.tool_allowlist, lock)
    validate_schema_with_value_error(
        request.params, json.dumps(tool.parameters_schema), "Invalid sample arguments."
    )
    access = SubjectAccessFactory(ROLES["tuner_build"])
    token = rag_search_guard.set(access)
    try:
        async with mcp_session_scope():
            await validate_unique_allowlist_tool_names(
                tool.tool_allowlist, project, task
            )
            await asyncio.to_thread(
                single_openenv_server_id, project, tool.tool_allowlist
            )
            runner = PythonCodeTool(tool, project, task)
            if before_sample:
                before_sample()
            try:
                result = await runner.run(
                    ToolCallContext(allow_saving=False), **request.params
                )
            except asyncio.CancelledError as cancelled:
                if book_usage and (spent := take_usage_before_cancel(cancelled)):
                    book_usage(spent)
                raise
            if book_usage and result.usage:
                book_usage(result.usage)
        if not await asyncio.to_thread(access.sources_still_visible):
            raise ValueError("The sample's evidence sources changed during execution.")
    finally:
        rag_search_guard.reset(token)
    if result.is_error:
        raise ValueError(f"The Python sample failed: {result.output[:2000]}")
    if result.output != request.expected_output:
        raise ValueError(
            f"The Python sample did not match expected_output. It returned {result.output[:2000]!r}."
        )
    from kiln_server.tested_tool_handoff import stage_tested_tool

    async with stage_tested_tool(project, tool) as token:
        saved = await call(
            "POST",
            f"/api/projects/{project_id}/code_tools/save_tested",
            body={"token": token},
        )
    if not isinstance(saved, dict) or saved.get("id") != tool.id:
        raise ValueError("Kiln did not confirm saving the tested Python tool.")
    return PythonToolBuilt(tool_id=await runner.id(), sample_output=result.output)


def check_allowlist(project: Project, tools: list[str], lock: ToolLock) -> None:
    """Check every reachable tool, including wrappers that themselves call other tools."""
    from kiln_ai.datamodel.tool_id import CODE_TOOL_ID_PREFIX, KILN_TASK_TOOL_ID_PREFIX
    from kiln_ai.tools.openenv_reach import ToolReachWalk

    if lock.broken:
        raise ValueError("The run's tool locks cannot be read.")
    walk = ToolReachWalk(project)
    pending = list(tools)
    seen: set[str] = set()
    while pending:
        tool = pending.pop()
        if tool in seen:
            continue
        seen.add(tool)
        if (
            tool.startswith("kiln_tool::memory::")
            or tool.rsplit("::", 1)[-1] == "call_kiln_api"
        ):
            raise ValueError(
                f"Python task tools may not use Kiln state tools ({tool})."
            )
        if tool in lock.locked:
            raise ValueError(
                f"The owner locked {tool}. A new task tool may not wrap it."
            )
        if tool.startswith((CODE_TOOL_ID_PREFIX, KILN_TASK_TOOL_ID_PREFIX)):
            expansion = walk.expand(tool)
            if expansion is None:
                raise ValueError(f"Cannot verify the tools reachable from {tool}.")
            _, children = expansion
            pending.extend(children)

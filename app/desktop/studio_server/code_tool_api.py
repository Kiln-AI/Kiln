"""Code Tool API — CRUD + transient test endpoint for user-authored Python code tools."""

import json
import logging
from datetime import datetime
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Path
from kiln_ai.adapters.eval.v2_eval_code_eval import has_add_code_trust
from kiln_ai.datamodel.code_tool import CodeTool
from kiln_ai.datamodel.json_schema import validate_schema_with_value_error
from kiln_ai.datamodel.provenance import KilnArtifactProvenance
from kiln_ai.datamodel.tool_id import ToolId
from kiln_ai.tools.base_tool import ToolCallContext
from kiln_ai.tools.code_tool import ChildOutcome, PythonCodeTool
from kiln_ai.tools.mcp_session_manager import mcp_session_scope
from kiln_ai.tools.openenv_reach import single_openenv_server_id
from kiln_ai.tools.sandbox_bridge import ToolCallLogEntry
from kiln_ai.tools.tool_registry import validate_unique_allowlist_tool_names
from kiln_server.custom_errors import not_found_error
from kiln_server.project_api import project_from_id
from kiln_server.provenance_api import validate_provenance_or_400
from kiln_server.tested_tool_handoff import connect_tested_tool_api
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    DENY_AGENT,
    TUNER_BUILD,
    TUNER_PLAN,
    TUNER_TRAIN,
    agent_policy_require_approval,
    roles,
)
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
)
from pydantic import (
    ValidationError as PydanticValidationError,
)

from app.desktop.studio_server.services.code_trust import (
    CODE_TRUST_CHECK,
    CODE_TRUST_PAGE_DOC,
)

logger = logging.getLogger(__name__)


class CodeToolCreateRequest(BaseModel):
    name: str = Field(description="User-facing display name.")
    description: str | None = Field(
        default=None, description="User-facing notes shown in the UI."
    )
    tool_function_name: str = Field(
        description="The function name exposed to the model."
    )
    tool_description: str = Field(
        min_length=1, description="Shown to agents as the tool description."
    )
    parameters_schema: dict[str, Any] = Field(
        description="JSON Schema for the tool's parameters."
    )
    code: str = Field(description="Inline Python source.")
    timeout_seconds: int = Field(default=60, ge=1, description="Wall-clock timeout.")
    tool_allowlist: list[ToolId] = Field(
        default_factory=list, description="Tools this code tool may call."
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this code tool exists and what it was derived from.",
    )


class CodeToolResponse(BaseModel):
    id: str | None = None
    name: str
    description: str | None = None
    is_archived: bool = False
    tool_function_name: str
    tool_description: str
    parameters_schema: dict[str, Any]
    code: str
    timeout_seconds: int
    tool_allowlist: list[ToolId] = Field(default_factory=list)
    created_at: datetime | None = None
    created_by: str | None = None
    provenance: KilnArtifactProvenance | None = None


NOT_TRUSTED_DESCRIPTION = (
    "True when the project's code is not trusted, so nothing ran and nothing was "
    f"saved. Only the user can grant code trust, in the Kiln app at {CODE_TRUST_PAGE_DOC}. "
    "Explain what the code will run and that it runs with no sandbox, give the "
    "user that link, and ask them to tell you when they have approved. Then "
    f"confirm with {CODE_TRUST_CHECK} and call again."
)


class CodeToolCreateResponse(BaseModel):
    id: str | None = None
    name: str | None = None
    description: str | None = None
    is_archived: bool = False
    tool_function_name: str | None = None
    tool_description: str | None = None
    parameters_schema: dict[str, Any] | None = None
    code: str | None = None
    timeout_seconds: int | None = None
    tool_allowlist: list[ToolId] = Field(default_factory=list)
    created_at: datetime | None = None
    created_by: str | None = None
    provenance: KilnArtifactProvenance | None = None
    not_trusted: bool = Field(default=False, description=NOT_TRUSTED_DESCRIPTION)


class CodeToolUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, description="User-facing display name.")
    description: str | None = Field(
        default=None, description="User-facing notes shown in the UI."
    )


class CodeToolArchiveRequest(BaseModel):
    archived: bool = Field(description="Whether to archive or unarchive the tool.")


class TestCodeToolRequest(BaseModel):
    tool_function_name: str
    tool_description: str = "test"
    parameters_schema: dict[str, Any]
    code: str
    timeout_seconds: int = 60
    tool_allowlist: list[ToolId] = Field(default_factory=list)
    params: dict[str, Any] = Field(description="Invocation arguments for the test.")


class ToolCallLogEntryResponse(BaseModel):
    """One nested tool call that a code tool or code eval made during a test run,
    as reported to a test pane."""

    tool_name: str
    arguments: dict[str, Any]
    output_preview: str
    is_error: bool
    duration_ms: int

    @classmethod
    def from_log(
        cls, entries: list[ToolCallLogEntry]
    ) -> list["ToolCallLogEntryResponse"]:
        """Map recorder entries for the wire. Shared by the code-tool and eval panes."""
        return [
            cls(
                tool_name=entry.tool_name,
                arguments=entry.arguments,
                output_preview=entry.output_preview,
                is_error=entry.is_error,
                duration_ms=entry.duration_ms,
            )
            for entry in entries
        ]


class TestCodeToolResponse(BaseModel):
    result: str | None = None
    error: str | None = None
    traceback: str | None = None
    not_trusted: bool = Field(default=False, description=NOT_TRUSTED_DESCRIPTION)
    stdout: str = ""
    stderr: str = ""
    tool_call_log: list[ToolCallLogEntryResponse] = Field(default_factory=list)
    duration_ms: int = 0


def _code_tool_from_id(project_id: str, code_tool_id: str) -> CodeTool:
    project = project_from_id(project_id)
    code_tool = CodeTool.from_id_and_parent_path(code_tool_id, project.path)
    if code_tool is None:
        raise not_found_error("Code tool", code_tool_id, "project's code tools")
    return code_tool


def _code_tool_to_response(ct: CodeTool) -> CodeToolResponse:
    return CodeToolResponse(
        id=ct.id,
        name=ct.name,
        description=ct.description,
        is_archived=ct.is_archived,
        tool_function_name=ct.tool_function_name,
        tool_description=ct.tool_description,
        parameters_schema=ct.parameters_schema,
        code=ct.code,
        timeout_seconds=ct.timeout_seconds,
        tool_allowlist=ct.tool_allowlist,
        created_at=ct.created_at,
        created_by=ct.created_by,
        provenance=ct.provenance,
    )


def _outcome_to_test_response(
    outcome: ChildOutcome,
    tool_call_log: list[ToolCallLogEntry],
) -> TestCodeToolResponse:
    log_entries = ToolCallLogEntryResponse.from_log(tool_call_log)

    if outcome.ok is not None:
        return TestCodeToolResponse(
            result=outcome.ok,
            stdout=outcome.stdout,
            stderr=outcome.stderr,
            tool_call_log=log_entries,
            duration_ms=outcome.duration_ms,
        )

    error_msg = outcome.error
    if outcome.timed_out:
        error_msg = "Code tool timed out"
    elif outcome.crashed:
        error_msg = outcome.crash_description("Code tool")

    return TestCodeToolResponse(
        error=error_msg,
        traceback=outcome.traceback_str,
        stdout=outcome.stdout,
        stderr=outcome.stderr,
        tool_call_log=log_entries,
        duration_ms=outcome.duration_ms,
    )


def connect_code_tool_api(app: FastAPI):
    connect_tested_tool_api(app, project_from_id)

    @app.post(
        "/api/projects/{project_id}/code_tools",
        summary="Create Code Tool",
        tags=["Code Tools"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to create and save a code tool (Python that runs on your machine)?"
            ),
            CHAT,
        ),
    )
    async def create_code_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: CodeToolCreateRequest,
    ) -> CodeToolCreateResponse:
        """Create a code tool: Python code the project's agents can call as a tool.
        While the project's code is not trusted, it saves nothing and returns
        `not_trusted: true`. Only the user can grant code trust: explain what the
        code will run and that it runs with no sandbox, give them the link
        http://localhost:8757/settings/trust_code/{project_id}, and ask them to
        tell you when they have approved. Then confirm with
        GET /api/projects/{project_id}/add_code_trust and create the tool."""
        project = project_from_id(project_id)

        if not has_add_code_trust(str(project.path)):
            return CodeToolCreateResponse(not_trusted=True)

        try:
            await validate_unique_allowlist_tool_names(request.tool_allowlist, project)
            single_openenv_server_id(project, request.tool_allowlist)
            code_tool = CodeTool(
                name=request.name,
                description=request.description,
                tool_function_name=request.tool_function_name,
                tool_description=request.tool_description,
                parameters_schema=request.parameters_schema,
                code=request.code,
                timeout_seconds=request.timeout_seconds,
                tool_allowlist=request.tool_allowlist,
                provenance=request.provenance,
                parent=project,
            )
        except (ValueError, PydanticValidationError) as e:
            raise HTTPException(status_code=400, detail=str(e))

        validate_provenance_or_400(
            code_tool.provenance,
            code_tool.id,
            CodeTool,
            project.path,
        )

        code_tool.save_to_file()
        return CodeToolCreateResponse(**_code_tool_to_response(code_tool).model_dump())

    @app.post(
        "/api/projects/{project_id}/test_code_tool",
        summary="Test Code Tool",
        tags=["Code Tools"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to run Python code on your machine? It may call your tools, with side effects."
            ),
            CHAT,
        ),
    )
    async def test_code_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: TestCodeToolRequest,
    ) -> TestCodeToolResponse:
        """Run a code tool's code once on test arguments without saving it, and
        return its output or error. While the project's code is not trusted,
        it runs nothing and returns `not_trusted: true`. Only the user can grant
        code trust: explain what the code will run and that it runs with no
        sandbox, give them the link
        http://localhost:8757/settings/trust_code/{project_id}, and ask them to
        tell you when they have approved. Then confirm with
        GET /api/projects/{project_id}/add_code_trust and run the test."""
        project = project_from_id(project_id)

        try:
            transient_tool = CodeTool(
                name="test_run",
                tool_function_name=request.tool_function_name,
                tool_description=request.tool_description,
                parameters_schema=request.parameters_schema,
                code=request.code,
                timeout_seconds=request.timeout_seconds,
                tool_allowlist=request.tool_allowlist,
                parent=project,
            )
        except (ValueError, PydanticValidationError) as e:
            raise HTTPException(status_code=400, detail=str(e))

        if not has_add_code_trust(str(project.path)):
            return TestCodeToolResponse(not_trusted=True)

        schema_str = json.dumps(request.parameters_schema, ensure_ascii=False)
        try:
            validate_schema_with_value_error(
                request.params,
                schema_str,
                "Test params do not match the parameters_schema.",
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        tool_call_log: list[ToolCallLogEntry] = []
        async with mcp_session_scope():
            tool = PythonCodeTool(
                transient_tool,
                project,
                task=None,
                tool_call_recorder=tool_call_log.append,
            )
            outcome = await tool._invoke(
                ToolCallContext(allow_saving=False), request.params
            )
            return _outcome_to_test_response(outcome, tool_call_log)

    @app.get(
        "/api/projects/{project_id}/code_tools",
        summary="List Code Tools",
        tags=["Code Tools"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN),
    )
    async def list_code_tools(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[CodeToolResponse]:
        """List the project's code tools, archived ones last."""
        project = project_from_id(project_id)
        tools = project.code_tools(readonly=True)
        tools.sort(key=lambda ct: (ct.is_archived, ct.created_at or datetime.min))
        return [_code_tool_to_response(ct) for ct in tools]

    @app.get(
        "/api/projects/{project_id}/code_tools/{code_tool_id}",
        summary="Get Code Tool",
        tags=["Code Tools"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    async def get_code_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        code_tool_id: Annotated[
            str, Path(description="The unique identifier of the code tool.")
        ],
    ) -> CodeToolResponse:
        """Get one code tool, with its code and parameter schema."""
        ct = _code_tool_from_id(project_id, code_tool_id)
        return _code_tool_to_response(ct)

    @app.patch(
        "/api/projects/{project_id}/code_tools/{code_tool_id}",
        summary="Update Code Tool Metadata",
        tags=["Code Tools"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def update_code_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        code_tool_id: Annotated[
            str, Path(description="The unique identifier of the code tool.")
        ],
        updates: CodeToolUpdateRequest,
    ) -> CodeToolResponse:
        """Change a code tool's name or description. Its code and tool interface can't
        be edited: create a new code tool instead."""
        ct = _code_tool_from_id(project_id, code_tool_id)

        update_fields = updates.model_dump(exclude_unset=True)
        if not update_fields:
            return _code_tool_to_response(ct)

        merged = ct.model_dump()
        merged.update(update_fields)
        # loading_from_file context keeps the stored provenance validation lenient:
        # merged carries provenance as a dict, so a plain model_validate would re-run
        # the create-strict provenance validators and 500 on a forward-compat file.
        # provenance stays immutable (it's not in update_fields); this only edits
        # name/description.
        updated = CodeTool.model_validate(merged, context={"loading_from_file": True})
        updated.path = ct.path
        updated.save_to_file()
        return _code_tool_to_response(updated)

    @app.post(
        "/api/projects/{project_id}/code_tools/{code_tool_id}/archive",
        summary="Archive/Unarchive Code Tool",
        tags=["Code Tools"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD),
    )
    async def archive_code_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        code_tool_id: Annotated[
            str, Path(description="The unique identifier of the code tool.")
        ],
        request: CodeToolArchiveRequest,
    ) -> CodeToolResponse:
        """Archive or unarchive a code tool."""
        ct = _code_tool_from_id(project_id, code_tool_id)
        ct.is_archived = request.archived
        ct.save_to_file()
        return _code_tool_to_response(ct)

    @app.delete(
        "/api/projects/{project_id}/code_tools/{code_tool_id}",
        summary="Delete Code Tool",
        tags=["Code Tools"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def delete_code_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        code_tool_id: Annotated[
            str, Path(description="The unique identifier of the code tool.")
        ],
    ) -> dict[str, str]:
        """Delete a code tool from the project."""
        ct = _code_tool_from_id(project_id, code_tool_id)
        ct.delete()
        return {"status": "deleted"}

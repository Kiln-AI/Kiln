import json
from typing import Annotated, Any, Dict

from fastapi import FastAPI, HTTPException, Path, Query, Request
from kiln_ai.datamodel.basemodel import string_to_valid_name
from kiln_ai.datamodel.json_schema import single_string_field_name
from kiln_ai.datamodel.provenance import KilnArtifactProvenance
from kiln_ai.datamodel.run_config import McpRunConfigProperties, MCPToolReference
from kiln_ai.datamodel.task import RunConfigProperties, Task, TaskRunConfig
from kiln_ai.datamodel.tool_id import mcp_server_and_tool_name_from_id
from kiln_ai.tools.mcp_server_tool import MCPServerTool
from kiln_ai.tools.tool_registry import is_mcp_tool_id, tool_from_id
from kiln_ai.utils.jinja_engine import compile_template_or_raise
from kiln_ai.utils.name_generator import generate_memorable_name
from kiln_server.git_sync_decorators import config_reference_write
from kiln_server.project_api import project_from_id
from kiln_server.provenance_api import validate_provenance_or_400
from kiln_server.task_api import task_from_id
from kiln_server.tuner_config_archive import remove_quarantined_config
from kiln_server.utils.agent_checks import ALLOW_AGENT, CHAT, DENY_AGENT, NO_MCP, roles
from pydantic import BaseModel, Field

from app.desktop.studio_server.tool_api import tool_server_from_id


class ValidateInputTransformTemplateRequest(BaseModel):
    template: str = Field(description="The Jinja2 template source to validate.")


class ValidateInputTransformTemplateResponse(BaseModel):
    valid: bool = Field(description="Whether the template is valid Jinja2.")
    error: str | None = Field(
        default=None, description="The compile error message, if invalid."
    )


class CreateTaskFromToolRequest(BaseModel):
    """Request to create a new task from an MCP tool."""

    tool_id: str = Field(description="The tool ID to create the task from.")
    task_name: str = Field(description="The name for the new task.")
    instruction: str = Field(
        min_length=1, description="The instruction for the new task."
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance stamped onto the created run config. The run config belongs to a new task, so derived_from_ids must be empty.",
    )


class CreateMcpRunConfigRequest(BaseModel):
    """Request to create a run config from an MCP tool."""

    name: str | None = Field(default=None, description="The name of the run config.")
    description: str | None = Field(
        default=None, description="The description of the run config."
    )
    tool_id: str = Field(description="The MCP tool ID to use.")
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this run config exists and what it was derived from.",
    )


class TaskToolCompatibility(BaseModel):
    """Whether a task is compatible with a specific tool."""

    task_id: str = Field(description="The unique identifier of the task.")
    task_name: str = Field(description="The human-readable name of the task.")
    compatible: bool = Field(
        description="Whether the task is compatible with the tool."
    )
    incompatibility_reason: str | None = Field(
        default=None, description="Why the task is incompatible, if applicable."
    )


def _resolve_mcp_tool_from_id(project_id: str, tool_id: str) -> MCPServerTool:
    if not is_mcp_tool_id(tool_id):
        raise ValueError("Tool selected is not an MCP tool.")
    server_id, tool_name = mcp_server_and_tool_name_from_id(tool_id)
    tool_server = tool_server_from_id(project_id, server_id)
    return MCPServerTool(tool_server, tool_name)


def _load_mcp_tool(tool_id: str, task: Task) -> MCPServerTool:
    if not is_mcp_tool_id(tool_id):
        raise ValueError("Tool selected is not an MCP tool.")
    tool = tool_from_id(tool_id, task)
    if not isinstance(tool, MCPServerTool):
        raise ValueError("Failed to load MCP tool.")
    return tool


async def _load_mcp_input_schema(tool: MCPServerTool) -> dict:
    try:
        tool_input_schema = await tool.input_schema()
    except ValueError:
        raise ValueError("MCP tool definition is missing a valid input schema.")
    if not isinstance(tool_input_schema, dict):
        raise ValueError("MCP tool definition is missing a valid input schema.")
    return tool_input_schema


async def _load_mcp_output_schema(tool: MCPServerTool) -> dict | None:
    """Load the MCP tool output schema, it's optional"""
    try:
        return await tool.output_schema()
    except ValueError:
        raise ValueError("MCP tool definition has an invalid output schema.")


def _schemas_compatible(task_schema: Dict, tool_schema: Dict) -> bool:
    """
    Check if a task schema is compatible with a tool schema.

    Compatible means: task provides all fields the tool requires, task doesn't
    provide fields the tool doesn't accept, and field types match (ignoring
    additionalProperties differences).
    """
    if task_schema.get("type") != tool_schema.get("type"):
        return False

    # For non-object types, compare after removing additionalProperties
    if task_schema.get("type") != "object":
        return _normalize_schema(task_schema) == _normalize_schema(tool_schema)

    # Get properties from both schemas
    task_props = task_schema.get("properties", {})
    tool_props = tool_schema.get("properties", {})
    if not isinstance(task_props, dict) or not isinstance(tool_props, dict):
        return False

    # Task must provide all fields required by the tool
    tool_required = set(tool_schema.get("required", []) or [])
    if not tool_required.issubset(set(task_props.keys())):
        return False

    # Task can't provide fields the tool doesn't accept
    if not set(task_props.keys()).issubset(set(tool_props.keys())):
        return False

    # Each field's schema must match (ignoring additionalProperties)
    for field_name, task_field_schema in task_props.items():
        tool_field_schema = tool_props.get(field_name)
        if _normalize_schema(task_field_schema) != _normalize_schema(tool_field_schema):
            return False

    return True


def _normalize_schema(schema: Any) -> Any:
    """Remove additionalProperties from schema to allow compatibility check."""
    if not isinstance(schema, dict):
        return schema
    normalized = dict(schema)
    normalized.pop("additionalProperties", None)
    return normalized


def _validate_mcp_input_schema(task: Task, tool_input_schema: dict) -> None:
    """Validate that the task input schema matches the MCP tool input schema"""
    if task.input_json_schema is None:
        field_name = single_string_field_name(tool_input_schema)
        if field_name is None:
            raise ValueError(
                "Plaintext tasks require the MCP tool to have exactly one string input field."
            )
        return

    task_schema = task.input_schema()
    if task_schema is None:
        raise ValueError("Task input schema must be set for structured input tasks.")
    if not _schemas_compatible(task_schema, tool_input_schema):
        raise ValueError("Task input schema must be compatible with the MCP tool.")


def _validate_mcp_output_schema(task: Task, tool_output_schema: dict | None) -> None:
    """Validate that the task output schema matches the MCP tool output schema"""
    if task.output_json_schema is None or tool_output_schema is None:
        return

    task_output_schema = task.output_schema()
    if task_output_schema is None:
        raise ValueError("Task output schema must be set for structured output tasks.")
    if not _schemas_compatible(task_output_schema, tool_output_schema):
        raise ValueError("Task output schema must be compatible with the MCP tool.")


def _create_mcp_run_config_properties(
    tool_id: str,
    tool_name: str,
    tool_input_schema: dict,
    tool_output_schema: dict | None,
) -> RunConfigProperties:
    """
    Create RunConfigProperties for an MCP tool.

    Args:
        tool_id: The ID of the MCP tool
        tool_name: The name of the MCP tool
        tool_input_schema: The input schema of the tool
        tool_output_schema: The output schema of the tool (optional)

    Returns:
        RunConfigProperties configured for the MCP tool
    """
    return McpRunConfigProperties(
        tool_reference=MCPToolReference(
            tool_id=tool_id,
            tool_name=tool_name,
            input_schema=tool_input_schema,
            output_schema=tool_output_schema,
        ),
    )


class ArchiveTunerConfigRequest(BaseModel):
    config_id: str
    quarantine_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    eval_id: str | None = None
    probe_sessions: frozenset[str] = frozenset()


def connect_run_config_api(app: FastAPI):
    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/archive_tuner_config",
        summary="Archive Tuner Config",
        tags=["Run Configs"],
        openapi_extra=roles(DENY_AGENT, NO_MCP),
    )
    @config_reference_write
    def archive_tuner_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        request: ArchiveTunerConfigRequest,
        http_request: Request,
    ) -> bool:
        """Remove a tuner-owned probe or noise judge whose quarantine copy matches its current files."""
        project = project_from_id(project_id)
        task = task_from_id(project_id, task_id)
        if not project.path or not task.path:
            raise HTTPException(409, "The task has no saved project.")
        try:
            http_request.state.requires_original_head = True
            return remove_quarantined_config(
                project.path.parent,
                task.path.parent,
                project_id,
                task_id,
                request.config_id,
                request.quarantine_digest,
                request.eval_id,
                request.probe_sessions,
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise HTTPException(
                409, "Could not verify the tuner's config and its references."
            ) from exc

    @app.post(
        "/api/validate_input_transform_template",
        tags=["Run Configs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def validate_input_transform_template(
        request: ValidateInputTransformTemplateRequest,
    ) -> ValidateInputTransformTemplateResponse:
        """Check that an input transform template is valid Jinja2, and return the error
        when it is not."""
        try:
            compile_template_or_raise(request.template)
            return ValidateInputTransformTemplateResponse(valid=True, error=None)
        except Exception as e:
            return ValidateInputTransformTemplateResponse(valid=False, error=str(e))

    @app.get(
        "/api/projects/{project_id}/tasks_compatible_with_tool",
        tags=["Tasks"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def tasks_compatible_with_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_id: Annotated[
            str, Query(description="The unique identifier of the tool.")
        ],
    ) -> list[TaskToolCompatibility]:
        """List the project's tasks, each marked whether its input and output fit an MCP
        tool's schemas."""
        project = project_from_id(project_id)

        try:
            tool = _resolve_mcp_tool_from_id(project_id, tool_id)
            tool_input_schema = await _load_mcp_input_schema(tool)
            tool_output_schema = await _load_mcp_output_schema(tool)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        results: list[TaskToolCompatibility] = []
        for task in project.tasks():
            if task.id is None:
                continue
            compatible = True
            reason: str | None = None

            try:
                _validate_mcp_input_schema(task, tool_input_schema)
                _validate_mcp_output_schema(task, tool_output_schema)
            except ValueError as e:
                compatible = False
                reason = str(e)

            results.append(
                TaskToolCompatibility(
                    task_id=task.id,
                    task_name=task.name,
                    compatible=compatible,
                    incompatibility_reason=None if compatible else reason,
                )
            )
        return results

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/mcp_run_config",
        tags=["Run Configs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    @config_reference_write
    async def create_mcp_run_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        request: CreateMcpRunConfigRequest,
    ) -> TaskRunConfig:
        """Create a run config that runs the task by calling a tool on an MCP server, in
        place of a model."""
        task = task_from_id(project_id, task_id)

        try:
            tool_id = request.tool_id
            tool = _load_mcp_tool(tool_id, task)
            tool_input_schema = await _load_mcp_input_schema(tool)
            tool_output_schema = await _load_mcp_output_schema(tool)
            _validate_mcp_input_schema(task, tool_input_schema)
            _validate_mcp_output_schema(task, tool_output_schema)
            tool_name = await tool.name()
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        name = request.name or f"MCP {tool_name} - {generate_memorable_name()}"

        run_config_properties = _create_mcp_run_config_properties(
            tool_id=tool_id,
            tool_name=tool_name,
            tool_input_schema=tool_input_schema,
            tool_output_schema=tool_output_schema,
        )

        task_run_config = TaskRunConfig(
            parent=task,
            name=name,
            run_config_properties=run_config_properties,
            description=request.description,
            provenance=request.provenance,
        )
        validate_provenance_or_400(
            task_run_config.provenance,
            task_run_config.id,
            TaskRunConfig,
            task.path,
        )
        task_run_config.save_to_file()
        return task_run_config

    @app.post(
        "/api/projects/{project_id}/create_task_from_tool",
        tags=["Tasks"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    @config_reference_write
    async def create_task_from_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: CreateTaskFromToolRequest,
    ) -> Task:
        """Create a task whose input and output schemas come from an MCP tool, and a run
        config that calls it."""
        if request.provenance is not None and request.provenance.derived_from_ids:
            raise HTTPException(
                status_code=400,
                detail="derived_from_ids must be empty: the run config belongs to a new task, which has no run config to derive from.",
            )
        project = project_from_id(project_id)

        try:
            tool = _resolve_mcp_tool_from_id(project_id, request.tool_id)
            tool_input_schema = await _load_mcp_input_schema(tool)
            tool_output_schema = await _load_mcp_output_schema(tool)
            tool_name = await tool.name()
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        # Single string input MCP tools map to plaintext tasks.
        is_plaintext_input = single_string_field_name(tool_input_schema) is not None

        input_json_schema = (
            None if is_plaintext_input else json.dumps(tool_input_schema)
        )
        output_json_schema = (
            json.dumps(tool_output_schema) if tool_output_schema else None
        )

        task_name = string_to_valid_name(request.task_name, truncate_to_max_length=True)
        if not task_name:
            task_name = generate_memorable_name()

        task = Task(
            name=task_name,
            instruction=request.instruction,
            input_json_schema=input_json_schema,
            output_json_schema=output_json_schema,
            parent=project,
        )

        task_run_config: TaskRunConfig | None = None
        try:
            task.save_to_file()

            # Create and save run config
            run_config_properties = _create_mcp_run_config_properties(
                tool_id=request.tool_id,
                tool_name=tool_name,
                tool_input_schema=tool_input_schema,
                tool_output_schema=tool_output_schema,
            )

            run_config_name = string_to_valid_name(
                f"MCP {tool_name} - {generate_memorable_name()}",
                truncate_to_max_length=True,
            )
            task_run_config = TaskRunConfig(
                parent=task,
                name=run_config_name,
                run_config_properties=run_config_properties,
                # Per functional spec §5.3, this second TaskRunConfig create path
                # also accepts + stamps provenance (typically just origin).
                provenance=request.provenance,
            )
            task_run_config.save_to_file()

            # Second save: now that run config exists, update task with default run config ID
            task.default_run_config_id = task_run_config.id
            task.save_to_file()
        except Exception:
            # Rollback: delete child (run_config) first, then parent (task)
            if (
                task_run_config
                and task_run_config.path
                and task_run_config.path.exists()
            ):
                task_run_config.path.unlink(missing_ok=True)
            if task.path and task.path.exists():
                task.path.unlink(missing_ok=True)
            raise

        return task

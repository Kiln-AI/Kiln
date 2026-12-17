import asyncio
import logging
from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Dict, List

from fastapi import FastAPI, HTTPException, Path, Query
from kiln_ai.datamodel.basemodel import ID_TYPE
from kiln_ai.datamodel.external_tool_server import (
    ExternalToolServer,
    KilnTaskServerProperties,
    LocalServerProperties,
    RemoteServerProperties,
    ToolServerType,
    tool_server_type_to_string,
)
from kiln_ai.datamodel.openenv import OpenEnvServer
from kiln_ai.datamodel.tool_id import (
    KilnBuiltInToolId,
    ToolId,
    build_code_tool_id,
    build_kiln_task_tool_id,
    build_openenv_tool_id,
    build_rag_tool_id,
    build_skill_tool_id,
)
from kiln_ai.openenv.session_manager import (
    OpenEnvSessionManager,
    shared_session_manager,
)
from kiln_ai.tools.kiln_task_tool import KilnTaskTool
from kiln_ai.tools.mcp_session_manager import (
    KilnMCPError,
    MCPSessionManager,
    list_all_mcp_tools,
)
from kiln_ai.tools.tool_registry import tool_from_id
from kiln_ai.utils.config import Config
from kiln_ai.utils.exhaustive_error import raise_exhaustive_enum_error
from kiln_server.custom_errors import not_found_error
from kiln_server.git_sync_decorators import config_reference_write
from kiln_server.project_api import project_from_id
from kiln_server.task_api import task_from_id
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
from mcp.types import Tool as MCPTool
from pydantic import BaseModel, Field

from app.desktop.studio_server.services.mcp_tools import (
    MCP_LISTING_ERRORS,
    MCPToolResponse,
    list_mcp_tools,
    read_mcp_tools,
)

logger = logging.getLogger(__name__)

OPENENV_LIST_TOOLS_TIMEOUT_S = 5.0
# The longest one MCP tool listing may take in the tool-listing route. One MCP
# request may wait 30 s (the session's read timeout) after the connection opens.
MCP_LIST_TOOLS_TIMEOUT_S = 40.0


class KilnToolServerDescription(BaseModel):
    """
    This class is used to describe the external tool server under Settings -> Manage Tools UI.
    """

    name: str
    id: ID_TYPE
    type: ToolServerType
    description: str | None
    missing_secrets: list[str]
    is_archived: bool


class KilnTaskToolDescription(BaseModel):
    """
    This class is used to describe Kiln Task tools with their associated task information.
    """

    tool_server_id: str
    tool_name: str
    tool_description: str | None
    task_id: str
    task_name: str
    task_description: str | None
    is_archived: bool
    created_at: datetime


class ExternalToolServerCreationRequest(BaseModel):
    """Request to create a remote MCP tool server."""

    name: str = Field(description="The name of the tool server.")
    description: str | None = Field(
        default=None, description="A description of the tool server."
    )
    server_url: str = Field(description="The URL of the MCP server.")
    headers: Dict[str, str] = Field(
        default_factory=dict, description="HTTP headers to send with requests."
    )
    secret_header_keys: List[str] = Field(
        default_factory=list,
        description="Header keys whose values are stored as secrets.",
    )
    is_archived: bool = Field(description="Whether the tool server is archived.")


class LocalToolServerCreationRequest(BaseModel):
    """Request to create a local MCP tool server."""

    name: str = Field(description="The name of the tool server.")
    description: str | None = Field(
        default=None, description="A description of the tool server."
    )
    command: str = Field(description="The command to start the local MCP server.")
    args: List[str] = Field(
        default_factory=list, description="Command-line arguments for the server."
    )
    env_vars: Dict[str, str] = Field(
        default_factory=dict, description="Environment variables for the server."
    )
    secret_env_var_keys: List[str] = Field(
        default_factory=list,
        description="Environment variable keys whose values are stored as secrets.",
    )
    is_archived: bool = Field(description="Whether the tool server is archived.")


class KilnTaskToolServerCreationRequest(BaseModel):
    """Request to create a Kiln task tool server."""

    name: str = Field(description="The name of the tool server.")
    description: str = Field(description="A description of the tool server.")
    task_id: str = Field(description="The task ID to expose as a tool.")
    run_config_id: str = Field(
        description="The run config ID to use when running the task."
    )
    is_archived: bool = Field(description="Whether the tool server is archived.")


class ToolServerArchiveRequest(BaseModel):
    is_archived: bool


class ExternalToolApiDescription(BaseModel):
    """
    This class is a wrapper of MCP's Tool / KilnTaskTool objects to be displayed in the UI under tool_server/[tool_server_id].
    """

    name: str
    description: str | None
    inputSchema: dict[str, Any] = Field(default_factory=dict)
    outputSchema: dict[str, Any] | None = None

    @classmethod
    def tool_from_mcp_tool(cls, tool: MCPTool):
        """Create an ExternalToolApiDescription from an MCP Tool object."""

        return cls(
            name=tool.name,
            description=tool.description,
            inputSchema=tool.inputSchema or {},
            outputSchema=tool.outputSchema,
        )

    @classmethod
    async def tool_from_kiln_task_tool(cls, tool: KilnTaskTool):
        """Create an ExternalToolApiDescription from a KilnTaskTool object."""

        return cls(
            name=await tool.name(),
            description=await tool.description(),
            inputSchema=tool.parameters_schema or {},
            outputSchema=None,
        )


class ExternalToolServerApiDescription(BaseModel):
    """
    This class is used to describe the external tool server under tool_servers/[tool_server_id] UI. It is based of ExternalToolServer.
    """

    id: ID_TYPE
    type: ToolServerType
    name: str
    description: str | None
    created_at: datetime | None
    created_by: str | None
    properties: (
        LocalServerProperties | RemoteServerProperties | KilnTaskServerProperties
    )
    available_tools: list[ExternalToolApiDescription]
    missing_secrets: list[str]


class ToolApiDescription(BaseModel):
    """A tool as shown in pickers: name is the user-facing display name,
    function_name the callable name the model sees (they often coincide)."""

    id: ToolId
    name: str
    description: str | None
    function_name: str | None = None


class ToolSetType(Enum):
    SEARCH = "search"
    MCP = "mcp"
    KILN_TASK = "kiln_task"
    DEMO = "demo"
    SKILL = "skill"
    BUILTIN = "builtin"
    CODE = "code"
    OPENENV = "openenv"
    # Tools that only user-authored sandboxed code can call, over the sandbox
    # bridge (`kiln.tools`). They are not agent tools -- an agent cannot select
    # one and one can never appear in an agent's trace -- so a picker offering
    # agent tools must exclude this whole set. Carried on the set rather than
    # inferred from tool ids so API consumers can see it, and so the rule cannot
    # drift if a KilnBuiltInToolId value is ever renamed.
    SANDBOX_CODE = "sandbox_code"


class ToolSetApiDescription(BaseModel):
    type: ToolSetType
    set_name: str
    tools: list[ToolApiDescription]


class SearchToolApiDescription(BaseModel):
    id: ID_TYPE
    tool_name: str
    name: str
    description: str | None


class ToolDefinitionResponse(BaseModel):
    """
    Response model for tool definition endpoint.
    Provides the OpenAI-compatible tool definition along with extracted fields.
    """

    tool_id: str
    function_name: str
    description: str
    parameters: Dict[str, Any]


def tool_server_from_id(project_id: str, tool_server_id: str) -> ExternalToolServer:
    project = project_from_id(project_id)
    tool_server = ExternalToolServer.from_id_and_parent_path(
        tool_server_id, project.path
    )
    if tool_server is not None:
        return tool_server

    raise not_found_error("Tool server", tool_server_id, "project's tool servers")


async def available_mcp_tools(
    server: ExternalToolServer,
) -> list[ToolApiDescription]:
    """
    Get the available tools from an MCP server (remote or local)
    """
    return [
        ToolApiDescription(
            id=tool.tool_id,
            name=tool.name,
            description=tool.description,
            function_name=tool.name,
        )
        for tool in await list_mcp_tools(server)
    ]


async def available_openenv_tool_sets(
    openenv_servers: list[OpenEnvServer],
    session_manager: OpenEnvSessionManager,
    timeout_s: float = OPENENV_LIST_TOOLS_TIMEOUT_S,
) -> list[ToolSetApiDescription]:
    """One tool set per environment that lists its tools within *timeout_s*.

    OpenEnvServers are asked in parallel. One that is archived, has no url, fails or
    times out is left out, like an MCP server that is archived or can't be reached.
    Tools are read fresh so an environment that has gone offline drops out rather than
    being served from cache.
    """
    reachable = [
        e for e in openenv_servers if e.url and e.id is not None and not e.is_archived
    ]
    results = await asyncio.gather(
        *(
            asyncio.wait_for(session_manager.list_tools(e, fresh=True), timeout_s)
            for e in reachable
        ),
        return_exceptions=True,
    )
    tool_sets: list[ToolSetApiDescription] = []
    for openenv_server, result in zip(reachable, results):
        if isinstance(result, BaseException):
            logger.warning(
                "Skipping OpenEnv server '%s' in available tools: %r",
                openenv_server.name,
                result,
            )
            continue
        tool_sets.append(
            ToolSetApiDescription(
                type=ToolSetType.OPENENV,
                set_name="OpenEnv Server: " + openenv_server.name,
                tools=[
                    ToolApiDescription(
                        id=build_openenv_tool_id(openenv_server.id, tool.name),
                        name=tool.name,
                        description=tool.description,
                        function_name=tool.name,
                    )
                    for tool in result
                ],
            )
        )
    return tool_sets


async def validate_tool_server_connectivity(tool_server: ExternalToolServer):
    """
    Validate that the tool server is reachable by attempting to connect.
    Field validation happens in the Pydantic validators on CreationRequest.
    """
    match tool_server.type:
        case ToolServerType.remote_mcp | ToolServerType.local_mcp:
            # Validate the server is reachable
            async with MCPSessionManager.shared().mcp_client(tool_server) as session:
                # Use list tools to validate the server is reachable
                await session.list_tools()
        case ToolServerType.kiln_task:
            pass
        case _:
            raise_exhaustive_enum_error(tool_server.type)


def connect_tool_servers_api(app: FastAPI):
    @app.get(
        "/api/projects/{project_id}/available_tools",
        tags=["Tools & MCP"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    async def get_available_tools(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> List[ToolSetApiDescription]:
        """List every tool the project's tasks can use, grouped by kind.

        The kinds are built-in tools, MCP servers, search tools, Kiln task tools
        and code tools."""
        project = project_from_id(project_id)

        tool_sets = []

        # AI-model tools, for user-authored sandboxed code to call over the sandbox
        # bridge: `llm` calls a model from a code tool or code judge, and `llm_judge`
        # runs an LLM-as-judge call using a code judge's own score schema. The
        # SANDBOX_CODE set type says neither is an agent tool. `llm_judge` is narrower
        # still -- it needs a code judge's score schema and errors without one -- so
        # the code-eval picker is the only one that offers it.
        tool_sets.append(
            ToolSetApiDescription(
                type=ToolSetType.SANDBOX_CODE,
                set_name="AI Models",
                tools=[
                    ToolApiDescription(
                        id=KilnBuiltInToolId.LLM.value,
                        name="LLM",
                        description="Call a language model with a rendered prompt. Optionally pass a JSON schema for structured output.",
                        function_name="llm",
                    ),
                    ToolApiDescription(
                        id=KilnBuiltInToolId.LLM_JUDGE.value,
                        name="LLM Judge",
                        description="Run an LLM-as-judge call using the code judge's own score schema. Only usable inside a code judge.",
                        function_name="llm_judge",
                    ),
                ],
            )
        )

        # Add search tools (RAG)
        rag_configs = project.rag_configs(readonly=True)
        if rag_configs:
            tools = [
                ToolApiDescription(
                    id=build_rag_tool_id(rag_config.id),
                    name=rag_config.name,
                    description=rag_config.tool_description,
                    function_name=rag_config.tool_name,
                )
                for rag_config in rag_configs
                if not rag_config.is_archived
            ]
            if tools and len(tools) > 0:
                tool_sets.append(
                    ToolSetApiDescription(
                        type=ToolSetType.SEARCH,
                        set_name="Search Tools (RAG)",
                        tools=tools,
                    )
                )

        # Get available tools from Kiln task tools and MCP servers
        task_tools = []
        mcp_tool_sets = []
        for server in project.external_tool_servers(readonly=True):
            if server.properties.get("is_archived", False):
                continue

            server_tools = []
            match server.type:
                case ToolServerType.remote_mcp | ToolServerType.local_mcp:
                    try:
                        server_tools = await available_mcp_tools(server)
                    except Exception:
                        # Skip the tool when we can't connect to the server
                        continue
                case ToolServerType.kiln_task:
                    kt_name = server.properties.get("name") or ""
                    task_tools.append(
                        ToolApiDescription(
                            id=build_kiln_task_tool_id(server.id),
                            name=kt_name,
                            description=server.properties.get("description") or "",
                            function_name=kt_name,
                        )
                    )
                case _:
                    raise_exhaustive_enum_error(server.type)

            if server_tools:
                mcp_tool_sets.append(
                    ToolSetApiDescription(
                        type=ToolSetType.MCP,
                        set_name="MCP Server: " + server.name,
                        tools=server_tools,
                    )
                )

        if task_tools:
            tool_sets.append(
                ToolSetApiDescription(
                    type=ToolSetType.KILN_TASK,
                    set_name="Kiln Tasks as Tools",
                    tools=task_tools,
                )
            )

        # Add MCP tool sets
        if len(mcp_tool_sets) > 0:
            tool_sets.extend(mcp_tool_sets)

        openenv_servers = project.openenv_servers(readonly=True)
        openenv_servers.sort(key=lambda e: e.created_at or datetime.min)
        tool_sets.extend(
            await available_openenv_tool_sets(openenv_servers, shared_session_manager())
        )

        skills = project.skills(readonly=True)
        if skills:
            skill_tools = [
                ToolApiDescription(
                    id=build_skill_tool_id(skill.id),
                    name=skill.name,
                    description=skill.description,
                    function_name=skill.name,
                )
                for skill in skills
                if skill.id is not None and not skill.is_archived
            ]
            if skill_tools:
                tool_sets.append(
                    ToolSetApiDescription(
                        type=ToolSetType.SKILL,
                        set_name="Skills",
                        tools=skill_tools,
                    )
                )

        # Add demo tools if enabled
        if Config.shared().enable_demo_tools:
            tool_sets.append(
                ToolSetApiDescription(
                    type=ToolSetType.DEMO,
                    set_name="Kiln Demo Tools",
                    tools=[
                        ToolApiDescription(
                            id=f"{KilnBuiltInToolId.ADD_NUMBERS.value}",
                            name="Addition",
                            description="Add two numbers together",
                            function_name="add",
                        ),
                        ToolApiDescription(
                            id=f"{KilnBuiltInToolId.SUBTRACT_NUMBERS.value}",
                            name="Subtraction",
                            description="Subtract two numbers",
                            function_name="subtract",
                        ),
                        ToolApiDescription(
                            id=f"{KilnBuiltInToolId.MULTIPLY_NUMBERS.value}",
                            name="Multiplication",
                            description="Multiply two numbers",
                            function_name="multiply",
                        ),
                        ToolApiDescription(
                            id=f"{KilnBuiltInToolId.DIVIDE_NUMBERS.value}",
                            name="Division",
                            description="Divide two numbers",
                            function_name="divide",
                        ),
                    ],
                )
            )

        code_tools = project.code_tools(readonly=True)
        if code_tools:
            code_tool_items = [
                ToolApiDescription(
                    id=build_code_tool_id(ct.id),
                    name=ct.name,
                    description=ct.tool_description,
                    function_name=ct.tool_function_name,
                )
                for ct in code_tools
                if not ct.is_archived
            ]
            if code_tool_items:
                tool_sets.append(
                    ToolSetApiDescription(
                        type=ToolSetType.CODE,
                        set_name="Code Tools",
                        tools=code_tool_items,
                    )
                )

        # Note: the Call Kiln API built-in tool (KilnBuiltInToolId.CALL_KILN_API)
        # is intentionally not listed here. It's an internal agent tool — still
        # resolvable via tool_from_id and callable by agents, but hidden from the
        # user-facing tool selection dropdowns.

        return tool_sets

    @app.get(
        "/api/projects/{project_id}/available_tool_servers",
        tags=["Tools & MCP"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_available_tool_servers(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> List[KilnToolServerDescription]:
        """List the project's tool servers, with any secrets they are missing.

        Tool servers are remote and local MCP servers and Kiln task tools."""
        project = project_from_id(project_id)

        results = []
        for tool in project.external_tool_servers():
            _, missing_secrets = tool.retrieve_secrets()
            results.append(
                KilnToolServerDescription(
                    name=tool.name,
                    id=tool.id,
                    type=tool.type,
                    description=tool.description,
                    missing_secrets=missing_secrets,
                    is_archived=tool.properties.get("is_archived", False),
                )
            )

        # Sort the result and put archived tools at the end
        results.sort(key=lambda x: x.is_archived)
        return results

    @app.get(
        "/api/projects/{project_id}/kiln_task_tools",
        tags=["Tools & MCP"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_kiln_task_tools(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> List[KilnTaskToolDescription]:
        """List the Kiln tasks the project offers as tools, with each one's tool name
        and run config."""
        project = project_from_id(project_id)

        results = []
        for tool_server in project.external_tool_servers():
            if tool_server.type == ToolServerType.kiln_task:
                try:
                    task_id = tool_server.properties.get("task_id")
                    if task_id:
                        task = task_from_id(project_id, task_id)
                        results.append(
                            KilnTaskToolDescription(
                                tool_server_id=str(tool_server.id),
                                tool_name=tool_server.properties.get("name", ""),
                                tool_description=tool_server.properties.get(
                                    "description"
                                ),
                                task_id=task_id,
                                task_name=task.name,
                                task_description=task.description,
                                is_archived=tool_server.properties.get(
                                    "is_archived", False
                                ),
                                created_at=tool_server.created_at,
                            )
                        )
                except HTTPException:
                    # Skip tools with invalid task references
                    continue
        return results

    @app.get(
        "/api/projects/{project_id}/tool_servers/{tool_server_id}",
        tags=["Tools & MCP"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_tool_server(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_server_id: Annotated[
            str, Path(description="The unique identifier of the tool server.")
        ],
    ) -> ExternalToolServerApiDescription:
        """Get one tool server and the tools it serves now. Connects to the server to
        list them."""
        tool_server = tool_server_from_id(project_id, tool_server_id)

        # Check if the tool server has missing secrets (e.g. new user syncing existing project)
        # If there are missing secrets, add a requirement to the result and skip getting available tools.
        _, missing_secrets = tool_server.retrieve_secrets()
        if missing_secrets:
            return ExternalToolServerApiDescription(
                id=tool_server.id,
                name=tool_server.name,
                type=tool_server.type,
                description=tool_server.description,
                created_at=tool_server.created_at,
                created_by=tool_server.created_by,
                properties=tool_server.properties,
                available_tools=[],
                missing_secrets=list(missing_secrets),
            )

        # If there are no missing secrets, get available tools
        # Get available tools based on server type
        available_tools = []
        match tool_server.type:
            case ToolServerType.remote_mcp | ToolServerType.local_mcp:
                try:
                    async with MCPSessionManager.shared().mcp_client(
                        tool_server
                    ) as session:
                        tools = await list_all_mcp_tools(session)

                        available_tools = [
                            ExternalToolApiDescription.tool_from_mcp_tool(tool)
                            for tool in tools
                        ]
                except (KilnMCPError, ValueError) as e:
                    context_lines = [
                        "MCP call failed: list_tools",
                        f"Tool server: {tool_server.name} ({tool_server.id})",
                        f"Type: {tool_server_type_to_string(tool_server.type)}",
                    ]
                    props = tool_server.properties or {}
                    if tool_server.type == ToolServerType.local_mcp:
                        command = props.get("command")
                        args = props.get("args")
                        command_text = (
                            command if isinstance(command, str) else "<unknown>"
                        )
                        args_text = (
                            " ".join(args)
                            if isinstance(args, list)
                            and all(isinstance(arg, str) for arg in args)
                            else "<unknown>"
                        )
                        context_lines.append(f"Command: {command_text} {args_text}")
                    elif tool_server.type == ToolServerType.remote_mcp:
                        server_url = props.get("server_url")
                        server_url_text = (
                            server_url if isinstance(server_url, str) else "<unknown>"
                        )
                        context_lines.append(f"Server URL: {server_url_text}")

                    detail = "\n".join(context_lines) + f"\n\nError: {e}"
                    stderr_text = e.stderr if isinstance(e, KilnMCPError) else ""
                    if stderr_text:
                        # Truncate the error to 4kb
                        if len(stderr_text) > 4096:
                            stderr_text = stderr_text[:4096] + "\n... (truncated)"
                        detail += f"\n\nMCP server stderr:\n{stderr_text}"

                    logger.error("MCP list_tools failed:\n%s", e, exc_info=True)
                    raise HTTPException(status_code=503, detail=detail) from e
            case ToolServerType.kiln_task:
                available_tools = [
                    await ExternalToolApiDescription.tool_from_kiln_task_tool(
                        KilnTaskTool(project_id, tool_server_id, tool_server)
                    )
                ]
                pass
            case _:
                raise_exhaustive_enum_error(tool_server.type)

        # return the result with the available tools
        return ExternalToolServerApiDescription(
            id=tool_server.id,
            name=tool_server.name,
            type=tool_server.type,
            description=tool_server.description,
            created_at=tool_server.created_at,
            created_by=tool_server.created_by,
            properties=tool_server.properties,
            available_tools=available_tools,
            missing_secrets=[],
        )

    @app.get(
        "/api/projects/{project_id}/tool_servers/{tool_server_id}/tools",
        summary="List MCP Server Tools",
        description="The tools the MCP server serves, read live by connecting to it.",
        tags=["Tools & MCP"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    async def list_tool_server_tools(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_server_id: Annotated[
            str, Path(description="The unique identifier of the MCP tool server.")
        ],
    ) -> list[MCPToolResponse]:
        tool_server = tool_server_from_id(project_id, tool_server_id)
        if tool_server.properties.get("is_archived", False):
            raise not_found_error(
                "Tool server", tool_server_id, "project's tool servers"
            )
        if tool_server.type == ToolServerType.kiln_task:
            raise HTTPException(
                status_code=400,
                detail=f"Tool server '{tool_server.name}' is a Kiln task tool, not an MCP server.",
            )
        try:
            return await read_mcp_tools(tool_server, MCP_LIST_TOOLS_TIMEOUT_S)
        except MCP_LISTING_ERRORS as e:
            reason = str(e) or type(e).__name__
            raise HTTPException(
                status_code=502,
                detail=f"Could not list the tools of MCP server '{tool_server.name}': {reason}",
            ) from e

    @app.get(
        "/api/projects/{project_id}/tool_servers/{tool_server_id}/config",
        tags=["Tools & MCP"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN),
    )
    async def get_tool_server_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_server_id: Annotated[
            str, Path(description="The unique identifier of the tool server.")
        ],
    ) -> ExternalToolServerApiDescription:
        """Get one tool server's saved settings, without connecting to it."""
        tool_server = tool_server_from_id(project_id, tool_server_id)
        return ExternalToolServerApiDescription(
            id=tool_server.id,
            name=tool_server.name,
            type=tool_server.type,
            description=tool_server.description,
            created_at=tool_server.created_at,
            created_by=tool_server.created_by,
            properties=tool_server.properties,
            available_tools=[],
            missing_secrets=[],
        )

    @app.post(
        "/api/projects/{project_id}/connect_remote_mcp",
        tags=["Tools & MCP"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def connect_remote_mcp(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_data: ExternalToolServerCreationRequest,
    ) -> ExternalToolServer:
        """Add a remote MCP server (an HTTP URL) to the project as a tool server."""
        project = project_from_id(project_id)

        tool_server = ExternalToolServer(
            name=tool_data.name,
            type=ToolServerType.remote_mcp,
            description=tool_data.description,
            properties=_remote_tool_server_properties(tool_data),
            parent=project,
        )

        # Validate the tool server connectivity
        await validate_tool_server_connectivity(tool_server)

        # Save the tool to file
        tool_server.save_to_file()

        return tool_server

    @app.patch(
        "/api/projects/{project_id}/edit_remote_mcp/{tool_server_id}",
        tags=["Tools & MCP"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def edit_remote_mcp(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_server_id: Annotated[
            str, Path(description="The unique identifier of the tool server.")
        ],
        tool_data: ExternalToolServerCreationRequest,
    ) -> ExternalToolServer:
        """Change a remote MCP tool server's name, description, URL, headers or archived
        flag."""
        existing_tool_server = tool_server_from_id(project_id, tool_server_id)
        if existing_tool_server.type != ToolServerType.remote_mcp:
            raise HTTPException(
                status_code=400,
                detail="Existing tool server is not a remote MCP server. You can't edit a non-remote MCP server with this endpoint.",
            )

        existing_tool_server.name = tool_data.name
        existing_tool_server.description = tool_data.description
        existing_tool_server.properties = _remote_tool_server_properties(tool_data)

        # Validate the tool server connectivity
        await validate_tool_server_connectivity(existing_tool_server)

        # Save the tool to file
        existing_tool_server.save_to_file()

        return existing_tool_server

    def _remote_tool_server_properties(
        tool_data: ExternalToolServerCreationRequest,
    ) -> RemoteServerProperties:
        # Create the ExternalToolServer with all data for validation
        return {
            "server_url": tool_data.server_url,
            "headers": tool_data.headers,
            "secret_header_keys": tool_data.secret_header_keys,
            "is_archived": tool_data.is_archived,
        }

    @app.post(
        "/api/projects/{project_id}/connect_local_mcp",
        tags=["Tools & MCP"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def connect_local_mcp(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_data: LocalToolServerCreationRequest,
    ) -> ExternalToolServer:
        """Add a local MCP server (a command Kiln starts) to the project as a tool
        server."""
        project = project_from_id(project_id)

        tool_server = ExternalToolServer(
            name=tool_data.name,
            type=ToolServerType.local_mcp,
            description=tool_data.description,
            properties=_local_tool_server_properties(tool_data),
            parent=project,
        )

        # Validate the tool server connectivity
        MCPSessionManager.shared().clear_shell_path_cache()
        await validate_tool_server_connectivity(tool_server)

        # Save the tool to file
        tool_server.save_to_file()

        return tool_server

    @app.patch(
        "/api/projects/{project_id}/edit_local_mcp/{tool_server_id}",
        tags=["Tools & MCP"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def edit_local_mcp(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_server_id: Annotated[
            str, Path(description="The unique identifier of the tool server.")
        ],
        tool_data: LocalToolServerCreationRequest,
    ) -> ExternalToolServer:
        """Change a local MCP tool server's name, description, command, arguments or
        environment."""
        existing_tool_server = tool_server_from_id(project_id, tool_server_id)
        if existing_tool_server.type != ToolServerType.local_mcp:
            raise HTTPException(
                status_code=400,
                detail="Existing tool server is not a local MCP server. You can't edit a non-local MCP server with this endpoint.",
            )

        # Create a deep copy of the existing tool server so if any validation fails we don't cache the bad data in memory
        tool_server = existing_tool_server.model_copy(deep=True)
        tool_server.name = tool_data.name
        tool_server.description = tool_data.description
        tool_server.properties = _local_tool_server_properties(tool_data)

        # Validate the tool server connectivity
        MCPSessionManager.shared().clear_shell_path_cache()
        await validate_tool_server_connectivity(tool_server)

        # Save the tool to file
        tool_server.save_to_file()

        return tool_server

    @app.post(
        "/api/projects/{project_id}/tool_servers/{tool_server_id}/archive",
        tags=["Tools & MCP"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def archive_tool_server(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_server_id: Annotated[
            str, Path(description="The unique identifier of the tool server.")
        ],
        archive_request: ToolServerArchiveRequest,
    ) -> ExternalToolServer:
        """Archive or unarchive a tool server. An archived server is hidden from tool
        pickers."""
        tool_server = tool_server_from_id(project_id, tool_server_id)

        tool_server.properties["is_archived"] = archive_request.is_archived
        tool_server.save_to_file()

        return tool_server

    def _local_tool_server_properties(
        tool_data: LocalToolServerCreationRequest,
    ) -> LocalServerProperties:
        return {
            "command": tool_data.command,
            "args": tool_data.args,
            "env_vars": tool_data.env_vars,
            "secret_env_var_keys": tool_data.secret_env_var_keys,
            "is_archived": tool_data.is_archived,
        }

    def _validate_kiln_task_tool_task_and_run_config(
        project_id: str, tool_data: KilnTaskToolServerCreationRequest
    ):
        # This will raise an exception if the task is not found
        task = task_from_id(project_id, tool_data.task_id)
        run_config = next(
            (
                rc
                for rc in task.run_configs(readonly=True)
                if rc.id == tool_data.run_config_id
            ),
            None,
        )
        if run_config is None:
            raise HTTPException(
                status_code=400,
                detail="Run config not found for the specified task.",
            )

    @app.post(
        "/api/projects/{project_id}/kiln_task_tool",
        tags=["Tools & MCP"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Register a Kiln task as a tool (also called a sub-agent), making it callable by other agents and run configs."
            ),
            CHAT,
        ),
    )
    @config_reference_write
    async def add_kiln_task_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_data: KilnTaskToolServerCreationRequest,
    ) -> ExternalToolServer:
        """Offer a Kiln task as a tool that other tasks' agents can call, through one of
        its run configs."""
        _validate_kiln_task_tool_task_and_run_config(project_id, tool_data)

        project = project_from_id(project_id)

        tool_server = ExternalToolServer(
            name=tool_data.name,
            type=ToolServerType.kiln_task,
            description=tool_data.description,
            properties=KilnTaskServerProperties(
                name=tool_data.name,
                description=tool_data.description,
                task_id=tool_data.task_id,
                run_config_id=tool_data.run_config_id,
                is_archived=tool_data.is_archived,
            ),
            parent=project,
        )

        # Save the tool server to file
        tool_server.save_to_file()

        return tool_server

    @app.patch(
        "/api/projects/{project_id}/edit_kiln_task_tool/{tool_server_id}",
        tags=["Tools & MCP"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Edit a Kiln task tool (also called a sub-agent), including its name, description, underlying task, or run config."
            ),
            CHAT,
        ),
    )
    @config_reference_write
    async def edit_kiln_task_tool(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_server_id: Annotated[
            str, Path(description="The unique identifier of the tool server.")
        ],
        tool_data: KilnTaskToolServerCreationRequest,
    ) -> ExternalToolServer:
        """Change a Kiln task tool's name, description, task or run config."""
        _validate_kiln_task_tool_task_and_run_config(project_id, tool_data)

        existing_tool_server = tool_server_from_id(project_id, tool_server_id)
        if existing_tool_server.type != ToolServerType.kiln_task:
            raise HTTPException(
                status_code=400,
                detail="Existing tool server is not a kiln task tool. You can't edit a non-kiln task tool with this endpoint.",
            )

        existing_tool_server.name = tool_data.name
        existing_tool_server.description = tool_data.description
        existing_tool_server.properties: KilnTaskServerProperties = {
            "name": tool_data.name,
            "description": tool_data.description,
            "task_id": tool_data.task_id,
            "run_config_id": tool_data.run_config_id,
            "is_archived": tool_data.is_archived,
        }

        # Save the tool to file
        existing_tool_server.save_to_file()

        return existing_tool_server

    @app.delete(
        "/api/projects/{project_id}/tool_servers/{tool_server_id}",
        tags=["Tools & MCP"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    @config_reference_write
    async def delete_tool_server(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tool_server_id: Annotated[
            str, Path(description="The unique identifier of the tool server.")
        ],
    ):
        """Delete a tool server from the project."""
        tool_server = tool_server_from_id(project_id, tool_server_id)
        # Delete the secrets from the settings
        tool_server.delete_secrets()
        # Delete the tool server from the file system
        tool_server.delete()

    @app.get(
        "/api/demo_tools", tags=["Tools & MCP"], openapi_extra=roles(DENY_AGENT, CHAT)
    )
    async def get_demo_tools() -> bool:
        """Check whether Kiln's demo math tools are turned on."""
        return Config.shared().enable_demo_tools

    @app.post(
        "/api/demo_tools", tags=["Tools & MCP"], openapi_extra=roles(DENY_AGENT, CHAT)
    )
    async def set_demo_tools(
        enable_demo_tools: Annotated[
            bool, Query(description="Whether to enable demo tools.")
        ],
    ) -> bool:
        """Turn Kiln's demo math tools on or off."""
        Config.shared().enable_demo_tools = enable_demo_tools
        return Config.shared().enable_demo_tools

    @app.get(
        "/api/projects/{project_id}/search_tools",
        tags=["Tools & MCP"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_search_tools(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[SearchToolApiDescription]:
        """List the project's search tools: one per RAG config, with its tool name and
        description."""
        project = project_from_id(project_id)
        return [
            SearchToolApiDescription(
                id=rag_config.id,
                tool_name=rag_config.tool_name,
                name=rag_config.name,
                description=rag_config.tool_description,
            )
            for rag_config in project.rag_configs(readonly=True)
            if not rag_config.is_archived
        ]

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/tools/{tool_id}/definition",
        tags=["Tools & MCP"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    async def get_tool_definition(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        tool_id: Annotated[str, Path(description="The unique identifier of the tool.")],
    ) -> ToolDefinitionResponse:
        """
        Get the actual OpenAI tool definition for a specific tool ID.

        This returns the real function name and parameters that would be used
        in OpenAI function calls, not the display names from ToolSetApiDescription.

        Args:
            project_id: The project ID
            task_id: The task ID for tools that require task context
            tool_id: The tool ID to get the definition for
        """

        task = task_from_id(project_id, task_id)

        try:
            # Instantiate the tool from its ID
            tool = tool_from_id(tool_id, task)

            # Get the actual toolcall definition
            definition = await tool.toolcall_definition()
            return ToolDefinitionResponse(
                tool_id=tool_id,
                function_name=definition["function"]["name"],
                description=definition["function"]["description"],
                parameters=definition["function"]["parameters"],
            )

        except Exception as e:
            raise HTTPException(
                status_code=404,
                detail=f"Tool not found or could not be instantiated: {tool_id}. Error: {e!s}",
            )

import asyncio
import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from io import TextIOWrapper
from pathlib import Path

from kiln_ai.adapters.prompt_builders import prompt_builder_from_id
from kiln_ai.datamodel.code_tool import CodeTool
from kiln_ai.datamodel.external_tool_server import ExternalToolServer, ToolServerType
from kiln_ai.datamodel.openenv import OpenEnvServer
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.skill import SKILL_MD_FILENAME, Skill
from kiln_ai.datamodel.task import Task, TaskRunConfig
from kiln_ai.datamodel.tool_id import (
    CODE_TOOL_ID_PREFIX,
    KILN_TASK_TOOL_ID_PREFIX,
    MCP_LOCAL_TOOL_ID_PREFIX,
    MCP_REMOTE_TOOL_ID_PREFIX,
    MEMORY_TOOL_ID_PREFIX,
    OPENENV_TOOL_ID_PREFIX,
    RAG_TOOL_ID_PREFIX,
    SKILL_TOOL_ID_PREFIX,
    KilnBuiltInToolId,
    build_openenv_tool_id,
    mcp_server_and_tool_name_from_id,
    openenv_and_tool_name_from_id,
)
from kiln_ai.openenv.session_manager import OpenEnvError, shared_session_manager
from kiln_ai.tools.base_tool import KilnToolInterface
from kiln_ai.tools.tool_registry import tool_from_id
from kiln_server.project_files import (
    Directory,
    is_link,
    is_regular_file,
    open_directory,
    open_regular_file,
)
from kiln_server.smell_checks import (
    SMELL_CHECKS,
    ModelRelease,
    SkillText,
    SmellInputs,
    ToolText,
    run_smell_checks,
)

from app.desktop.studio_server.api_models.smell_check_models import (
    SmellCheckModel,
    SmellCheckResponse,
)
from app.desktop.studio_server.services.mcp_tools import (
    MCP_LISTING_ERRORS,
    read_mcp_tools,
)
from app.desktop.studio_server.services.model_info.service import ModelInfoService
from app.desktop.studio_server.services.project_records import project_records_by_id

TEXT_ASSET_MAX_BYTES = 256 * 1024
# The longest the check waits for one MCP server to list its tools.
MCP_LIST_TOOLS_TIMEOUT_S = 20.0
# On a cache miss the listing opens a session and waits for one step reply,
# which the session manager allows up to its step timeout (minutes). A
# check is a GET, so it gives up sooner and leaves the tools unread.
OPENENV_LIST_TOOLS_TIMEOUT_S = 20.0
_MCP_PREFIXES = {
    MCP_REMOTE_TOOL_ID_PREFIX: ToolServerType.remote_mcp,
    MCP_LOCAL_TOOL_ID_PREFIX: ToolServerType.local_mcp,
}


def _prompt_text(task: Task, config: TaskRunConfig) -> str | None:
    props = config.run_config_properties
    if not isinstance(props, KilnAgentRunConfigProperties):
        return ""
    if config.prompt is not None:
        parts = (config.prompt.prompt, config.prompt.chain_of_thought_instructions)
    else:
        try:
            builder = prompt_builder_from_id(props.prompt_id, task)
            parts = (
                builder.build_prompt(include_json_instructions=False),
                builder.chain_of_thought_prompt(),
            )
        except Exception:
            return None
    return "\n".join(part for part in parts if part)


def _resource_files(root: Directory, group: str) -> Iterator[str]:
    try:
        root.stat(group)
    except FileNotFoundError:
        return
    pending = [[group]]
    while pending:
        parts = pending.pop()
        with open_directory(root, parts) as folder:
            for name in os.listdir(folder.location):
                info = folder.stat(name)
                relative = [*parts, name]
                if stat.S_ISDIR(info.st_mode) and not is_link(info):
                    pending.append(relative)
                    continue
                if not is_regular_file(info):
                    raise ValueError(f"Invalid skill resource: {'/'.join(relative)}")
                if group == "assets" and info.st_size > TEXT_ASSET_MAX_BYTES:
                    continue
                try:
                    with open_regular_file(folder, name, name) as stream:
                        if (
                            group == "assets"
                            and os.fstat(stream.fileno()).st_size > TEXT_ASSET_MAX_BYTES
                        ):
                            continue
                        with TextIOWrapper(stream, encoding="utf-8") as text:
                            while text.read(64 * 1024):
                                pass
                except UnicodeDecodeError:
                    if group == "assets":
                        continue
                    raise
                yield "/".join(relative)


def _skill_text(tool_id: str, skill: Skill, folder: Directory) -> SkillText:
    with open_regular_file(folder, SKILL_MD_FILENAME, SKILL_MD_FILENAME) as stream:
        with TextIOWrapper(stream, encoding="utf-8") as text:
            raw = text.read()
    paths = [
        SKILL_MD_FILENAME,
        *_resource_files(folder, "references"),
        *_resource_files(folder, "assets"),
    ]
    return SkillText(tool_id, skill.name, raw, paths)


@dataclass(frozen=True)
class OpenEnvToolRef:
    """An attached OpenEnv tool whose server record is usable: its text comes from
    the environment's cached tool list when the check runs."""

    server: OpenEnvServer


@dataclass(frozen=True)
class MCPToolRef:
    """An attached MCP tool whose server record is usable: its text comes from a
    live listing of the server's tools when the check runs."""

    server: ExternalToolServer


ServerToolRef = OpenEnvToolRef | MCPToolRef
AttachedTool = ToolText | KilnToolInterface | ServerToolRef | None


def _mcp_refs(ids: list[str], project_path: Path | None) -> dict[str, MCPToolRef]:
    """The attached MCP tools whose server is an unarchived MCP server of this
    project of the type the id names. Another id is left out, so it stays unread
    and no connection is opened for it."""
    server_ids: dict[str, tuple[str, ToolServerType]] = {}
    for tool_id in ids:
        kind = next(
            (t for prefix, t in _MCP_PREFIXES.items() if tool_id.startswith(prefix)),
            None,
        )
        if kind is None:
            continue
        try:
            server_id, _ = mcp_server_and_tool_name_from_id(tool_id)
        except ValueError:
            continue
        server_ids[tool_id] = (server_id, kind)
    # Keyed like a tool id so the shared record reader finds each server by its id.
    servers = {
        server.id: server
        for _, server, _ in project_records_by_id(
            ExternalToolServer,
            "mcp::",
            {f"mcp::{server_id}" for server_id, _ in server_ids.values()},
            project_path,
        )
        if not server.properties.get("is_archived", False)
    }
    return {
        tool_id: MCPToolRef(servers[server_id])
        for tool_id, (server_id, kind) in server_ids.items()
        if server_id in servers and servers[server_id].type == kind
    }


def _openenv_refs(
    ids: list[str], project_path: Path | None
) -> dict[str, OpenEnvToolRef]:
    """The attached OpenEnv tools whose server is a live record of this project
    with a url. A tool of an unknown, archived or url-less server is left out."""
    server_ids: dict[str, str] = {}
    for tool_id in ids:
        if tool_id.startswith(OPENENV_TOOL_ID_PREFIX):
            try:
                server_ids[tool_id], _ = openenv_and_tool_name_from_id(tool_id)
            except ValueError:
                continue
    # Keyed like a tool id so the shared record reader finds each server by its id.
    server_keys = {f"{OPENENV_TOOL_ID_PREFIX}{sid}" for sid in server_ids.values()}
    servers = {
        server.id: server
        for _, server, _ in project_records_by_id(
            OpenEnvServer, OPENENV_TOOL_ID_PREFIX, server_keys, project_path
        )
        if not server.is_archived and server.url
    }
    return {
        tool_id: OpenEnvToolRef(servers[server_id])
        for tool_id, server_id in server_ids.items()
        if server_id in servers
    }


def _read_tools(
    ids: list[str], task: Task, project_path: Path | None
) -> dict[str, AttachedTool]:
    # Initialize in attachment order. MCP and OpenEnv tools are resolved to their
    # server here and read from its tool listing later.
    tools: dict[str, AttachedTool] = dict.fromkeys(ids)
    attached = set(ids)
    for tool_id, code, _ in project_records_by_id(
        CodeTool, CODE_TOOL_ID_PREFIX, attached, project_path
    ):
        tools[tool_id] = ToolText(
            tool_id,
            code.tool_function_name,
            code.tool_description,
            code.parameters_schema,
        )
    for tool_id, rag, _ in project_records_by_id(
        RagConfig, RAG_TOOL_ID_PREFIX, attached, project_path
    ):
        tools[tool_id] = ToolText(tool_id, rag.tool_name, rag.tool_description)
    for tool_id, server, _ in project_records_by_id(
        ExternalToolServer, KILN_TASK_TOOL_ID_PREFIX, attached, project_path
    ):
        if server.type == ToolServerType.kiln_task:
            name = server.properties.get("name")
            description = server.properties.get("description")
            if isinstance(name, str) and isinstance(description, str):
                tools[tool_id] = ToolText(tool_id, name, description)
    tools.update(_openenv_refs(ids, project_path))
    tools.update(_mcp_refs(ids, project_path))
    builtins = {tool.value for tool in KilnBuiltInToolId}
    for tool_id in ids:
        if tool_id in builtins or tool_id.startswith(MEMORY_TOOL_ID_PREFIX):
            try:
                tools[tool_id] = tool_from_id(tool_id, task)
            except (OSError, ValueError):
                continue
    return tools


@dataclass
class ConfigInputs:
    prompt: str | None
    tool_ids: list[str]
    tools: dict[str, AttachedTool]
    skills: list[SkillText]
    unread_skills: list[str]
    model_properties: KilnAgentRunConfigProperties | None


def read_config_inputs(
    task: Task, config: TaskRunConfig, project_path: Path | None
) -> ConfigInputs:
    props = config.run_config_properties
    model_properties = (
        props if isinstance(props, KilnAgentRunConfigProperties) else None
    )
    tool_ids = (
        list(dict.fromkeys(model_properties.tools_config.tools))
        if model_properties and model_properties.tools_config
        else []
    )
    skill_ids = [
        tool_id for tool_id in tool_ids if tool_id.startswith(SKILL_TOOL_ID_PREFIX)
    ]
    by_id = {}
    for tool_id, skill, folder in project_records_by_id(
        Skill, SKILL_TOOL_ID_PREFIX, set(skill_ids), project_path
    ):
        try:
            by_id[tool_id] = _skill_text(tool_id, skill, folder)
        except (OSError, ValueError):
            continue
    skills = [by_id[tool_id] for tool_id in skill_ids if tool_id in by_id]
    unread_skills = [tool_id for tool_id in skill_ids if tool_id not in by_id]
    tools = _read_tools(
        [
            tool_id
            for tool_id in tool_ids
            if not tool_id.startswith(SKILL_TOOL_ID_PREFIX)
        ],
        task,
        project_path,
    )
    return ConfigInputs(
        _prompt_text(task, config),
        tool_ids,
        tools,
        skills,
        unread_skills,
        model_properties,
    )


# A server's listing: each tool's text, by the tool id a run config uses.
Listing = dict[str, ToolText]


def _server_key(ref: ServerToolRef) -> tuple[str, str]:
    return ("openenv" if isinstance(ref, OpenEnvToolRef) else "mcp", str(ref.server.id))


async def _listing(ref: ServerToolRef) -> Listing | None:
    """One server's tools, or None when it cannot list them.

    An OpenEnv tool comes from `list_tools(fresh=False)`: the per-version cache,
    and on a miss only the environment's list_tools step, with no reset and no
    episode. An MCP tool comes from a live connection to its server."""
    if isinstance(ref, OpenEnvToolRef):
        try:
            tools = await asyncio.wait_for(
                shared_session_manager().list_tools(ref.server, fresh=False),
                OPENENV_LIST_TOOLS_TIMEOUT_S,
            )
        except (OpenEnvError, TimeoutError):
            return None
        return {
            build_openenv_tool_id(ref.server.id, t.name): ToolText(
                build_openenv_tool_id(ref.server.id, t.name),
                t.name,
                t.description,
                t.input_schema,
            )
            for t in tools
        }
    try:
        listed = await read_mcp_tools(ref.server, MCP_LIST_TOOLS_TIMEOUT_S)
    except MCP_LISTING_ERRORS:
        return None
    return {
        t.tool_id: ToolText(t.tool_id, t.name, t.description, t.input_schema)
        for t in listed
    }


async def _server_listings(
    tools: dict[str, AttachedTool],
) -> dict[tuple[str, str], Listing | None]:
    """The listing of each server that an attached tool needs, read at once."""
    first: dict[tuple[str, str], ServerToolRef] = {}
    for tool in tools.values():
        if isinstance(tool, OpenEnvToolRef | MCPToolRef):
            first.setdefault(_server_key(tool), tool)
    listings = await asyncio.gather(*(_listing(ref) for ref in first.values()))
    return dict(zip(first, listings, strict=True))


async def check_config(
    inputs: ConfigInputs, model_info: ModelInfoService, today: date
) -> SmellCheckResponse:
    definitions, unread_tools = [], []
    listings = await _server_listings(inputs.tools)
    for tool_id, tool in inputs.tools.items():
        if isinstance(tool, OpenEnvToolRef | MCPToolRef):
            tool = (listings[_server_key(tool)] or {}).get(tool_id)
        if tool is None:
            unread_tools.append(tool_id)
            continue
        if isinstance(tool, ToolText):
            definitions.append(tool)
        else:
            function = (await tool.toolcall_definition())["function"]
            definitions.append(
                ToolText(
                    tool_id,
                    function["name"],
                    function["description"],
                    function["parameters"],
                )
            )

    model = None
    release = None
    if (props := inputs.model_properties) is not None:
        entry = await model_info.catalog_model(props.model_name)
        display_name = entry.display_name if entry else props.model_name
        try:
            release_date = (
                date.fromisoformat(entry.release_date)
                if entry and entry.release_date
                else None
            )
        except ValueError:
            release_date = None
        release = ModelRelease(props.model_name, display_name, release_date)
        model = SmellCheckModel(
            model_name=props.model_name,
            model_provider_name=props.model_provider_name,
            display_name=display_name,
            release_date=release_date,
            release_date_estimated=entry.release_date_estimated if entry else False,
        )
    return SmellCheckResponse(
        detections=run_smell_checks(
            SmellInputs(
                inputs.prompt,
                inputs.tool_ids,
                definitions,
                inputs.skills,
                release,
                today,
            )
        ),
        checked=SMELL_CHECKS,
        unread_tools=unread_tools,
        unread_skills=inputs.unread_skills,
        model=model,
    )

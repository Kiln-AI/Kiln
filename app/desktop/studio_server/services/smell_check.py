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
from kiln_ai.datamodel.openenv import OpenEnvServer, OpenEnvTool
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.skill import SKILL_MD_FILENAME, Skill
from kiln_ai.datamodel.task import Task, TaskRunConfig
from kiln_ai.datamodel.tool_id import (
    CODE_TOOL_ID_PREFIX,
    KILN_TASK_TOOL_ID_PREFIX,
    MEMORY_TOOL_ID_PREFIX,
    OPENENV_TOOL_ID_PREFIX,
    RAG_TOOL_ID_PREFIX,
    SKILL_TOOL_ID_PREFIX,
    KilnBuiltInToolId,
    openenv_and_tool_name_from_id,
)
from kiln_ai.openenv.session_manager import OpenEnvError, shared_session_manager
from kiln_ai.tools.base_tool import KilnToolInterface
from kiln_ai.tools.tool_registry import tool_from_id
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
from app.desktop.studio_server.services.model_info.service import ModelInfoService
from app.desktop.studio_server.services.project_files import (
    Directory,
    is_link,
    is_regular_file,
    open_directory,
    open_regular_file,
)
from app.desktop.studio_server.services.project_records import project_records_by_id

TEXT_ASSET_MAX_BYTES = 256 * 1024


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
    tool_name: str


AttachedTool = ToolText | KilnToolInterface | OpenEnvToolRef | None


def _openenv_refs(
    ids: list[str], project_path: Path | None
) -> dict[str, OpenEnvToolRef]:
    """The attached OpenEnv tools whose server is a live record of this project
    with a url. A tool of an unknown, archived or url-less server is left out."""
    names: dict[str, tuple[str, str]] = {}
    for tool_id in ids:
        if tool_id.startswith(OPENENV_TOOL_ID_PREFIX):
            try:
                names[tool_id] = openenv_and_tool_name_from_id(tool_id)
            except ValueError:
                continue
    # Keyed like a tool id so the shared record reader finds each server by its id.
    server_keys = {
        f"{OPENENV_TOOL_ID_PREFIX}{server_id}" for server_id, _ in names.values()
    }
    servers = {
        server.id: server
        for _, server, _ in project_records_by_id(
            OpenEnvServer, OPENENV_TOOL_ID_PREFIX, server_keys, project_path
        )
        if not server.is_archived and server.url
    }
    return {
        tool_id: OpenEnvToolRef(servers[server_id], tool_name)
        for tool_id, (server_id, tool_name) in names.items()
        if server_id in servers
    }


def _read_tools(
    ids: list[str], task: Task, project_path: Path | None
) -> dict[str, AttachedTool]:
    # Initialize in attachment order. MCP tools need a live connection and stay
    # unread; OpenEnv tools are resolved to their server here and read later.
    tools: dict[str, AttachedTool] = dict.fromkeys(ids)
    attached = set(ids)
    for tool_id, code, _ in project_records_by_id(
        CodeTool, CODE_TOOL_ID_PREFIX, attached, project_path
    ):
        tools[tool_id] = ToolText(
            tool_id, code.tool_function_name, code.tool_description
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


async def _openenv_tool_text(
    tool_id: str,
    ref: OpenEnvToolRef,
    listings: dict[str, list[OpenEnvTool] | None],
) -> ToolText | None:
    """The tool's text from its environment's tool list, read once per server.
    `fresh=False` answers from the per-version cache, and on a miss runs only the
    environment's list_tools step: no reset and no episode. None when the
    environment cannot list its tools or does not serve this one."""
    server_id = str(ref.server.id)
    if server_id not in listings:
        try:
            listings[server_id] = await shared_session_manager().list_tools(
                ref.server, fresh=False
            )
        except OpenEnvError:
            listings[server_id] = None
    listed = listings[server_id] or []
    tool = next((t for t in listed if t.name == ref.tool_name), None)
    return None if tool is None else ToolText(tool_id, tool.name, tool.description)


async def check_config(
    inputs: ConfigInputs, model_info: ModelInfoService, today: date
) -> SmellCheckResponse:
    definitions, unread_tools = [], []
    listings: dict[str, list[OpenEnvTool] | None] = {}
    for tool_id, tool in inputs.tools.items():
        if isinstance(tool, OpenEnvToolRef):
            tool = await _openenv_tool_text(tool_id, tool, listings)
        if tool is None:
            unread_tools.append(tool_id)
            continue
        if isinstance(tool, ToolText):
            definitions.append(tool)
        else:
            definitions.append(
                ToolText(tool_id, await tool.name(), await tool.description())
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

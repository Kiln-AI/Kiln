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
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.skill import SKILL_MD_FILENAME, Skill
from kiln_ai.datamodel.task import Task, TaskRunConfig
from kiln_ai.datamodel.tool_id import (
    CODE_TOOL_ID_PREFIX,
    KILN_TASK_TOOL_ID_PREFIX,
    MEMORY_TOOL_ID_PREFIX,
    RAG_TOOL_ID_PREFIX,
    SKILL_TOOL_ID_PREFIX,
    KilnBuiltInToolId,
)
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
from app.desktop.studio_server.services.model_info.service import ModelInfoService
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


def _read_tools(
    ids: list[str], task: Task, project_path: Path | None
) -> dict[str, ToolText | KilnToolInterface | None]:
    # Initialize in attachment order. IDs requiring live discovery stay unread.
    tools: dict[str, ToolText | KilnToolInterface | None] = dict.fromkeys(ids)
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
    tools: dict[str, ToolText | KilnToolInterface | None]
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


async def check_config(
    inputs: ConfigInputs, model_info: ModelInfoService, today: date
) -> SmellCheckResponse:
    definitions, unread_tools = [], []
    for tool_id, tool in inputs.tools.items():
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

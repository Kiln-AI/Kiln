import stat
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TypeVar

from kiln_ai.adapters.prompt_builders import prompt_builder_from_id
from kiln_ai.datamodel.basemodel import KilnParentedModel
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


def _resource_files(folder: Path) -> Iterator[Path]:
    # An absent resource directory is valid. Once present, every entry must
    # be a real file or directory so an incomplete listing cannot imply a small skill.
    try:
        mode = folder.lstat().st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(mode):
        raise ValueError(f"Invalid resource directory: {folder}")
    pending = [folder]
    while pending:
        for path in pending.pop().iterdir():
            mode = path.lstat().st_mode
            if stat.S_ISDIR(mode):
                pending.append(path)
            elif stat.S_ISREG(mode):
                yield path
            else:
                raise ValueError(f"Invalid skill resource: {path}")


def _skill_text(tool_id: str, skill: Skill) -> SkillText:
    md = skill.skill_md_path()
    if not stat.S_ISREG(md.lstat().st_mode):
        raise ValueError(f"Invalid skill instructions: {md}")
    raw = skill.skill_md_raw()
    paths = [SKILL_MD_FILENAME]
    for folder in (skill.references_dir(), skill.assets_dir()):
        for path in _resource_files(folder):
            if folder.name == "assets" and path.stat().st_size > TEXT_ASSET_MAX_BYTES:
                continue
            try:
                # References have no size limit. Only their names are needed
                # for this check, but invalid UTF-8 makes the bundle unreadable.
                with path.open(encoding="utf-8") as stream:
                    while stream.read(64 * 1024):
                        pass
            except UnicodeDecodeError:
                if folder.name == "assets":
                    continue
                raise
            paths.append(path.relative_to(md.parent).as_posix())
    return SkillText(tool_id, skill.name, raw, paths)


Record = TypeVar("Record", bound=KilnParentedModel)


def _attached_records(
    record_type: type[Record], prefix: str, ids: set[str], project_path: Path | None
) -> Iterator[tuple[str, Record]]:
    if project_path is None or not any(tool_id.startswith(prefix) for tool_id in ids):
        return
    root = project_path.parent / record_type.relationship_name()
    try:
        if not stat.S_ISDIR(root.lstat().st_mode):
            return
        directories = list(root.iterdir())
    except OSError:
        return
    # Stored IDs, not folder names, identify records. Load siblings independently:
    # invalid JSON, a missing model_type or an unreadable file affects only its ID.
    for directory in directories:
        try:
            if not stat.S_ISDIR(directory.lstat().st_mode):
                continue
            record = directory / record_type.base_filename()
            if not stat.S_ISREG(record.lstat().st_mode):
                continue
            model = record_type.load_from_file(record, readonly=True)
        except (KeyError, OSError, ValueError):
            continue
        tool_id = f"{prefix}{model.id}"
        if model.id and tool_id in ids:
            yield tool_id, model


def _read_tools(
    ids: list[str], task: Task, project_path: Path | None
) -> dict[str, ToolText | KilnToolInterface | None]:
    # Initialize in attachment order. IDs requiring live discovery stay unread.
    tools: dict[str, ToolText | KilnToolInterface | None] = dict.fromkeys(ids)
    attached = set(ids)
    for tool_id, code in _attached_records(
        CodeTool, CODE_TOOL_ID_PREFIX, attached, project_path
    ):
        tools[tool_id] = ToolText(
            tool_id, code.tool_function_name, code.tool_description
        )
    for tool_id, rag in _attached_records(
        RagConfig, RAG_TOOL_ID_PREFIX, attached, project_path
    ):
        tools[tool_id] = ToolText(tool_id, rag.tool_name, rag.tool_description)
    for tool_id, server in _attached_records(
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
    for tool_id, skill in _attached_records(
        Skill, SKILL_TOOL_ID_PREFIX, set(skill_ids), project_path
    ):
        try:
            by_id[tool_id] = _skill_text(tool_id, skill)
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

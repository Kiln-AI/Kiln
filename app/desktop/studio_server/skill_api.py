import asyncio
import logging
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from typing import Annotated, List

from fastapi import FastAPI, HTTPException, Path
from fastapi.responses import PlainTextResponse, Response
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.provenance import (
    KilnArtifactProvenance,
    validate_derived_from_ids,
)
from kiln_ai.datamodel.skill import Skill
from kiln_ai.datamodel.tool_id import build_skill_tool_id
from kiln_ai.utils.filesystem import open_folder
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read
from kiln_ai.utils.validation import SkillNameString
from kiln_server.custom_errors import ValidationErrorResponse, not_found_error
from kiln_server.document_api import OpenFileResponse
from kiln_server.project_api import project_from_id
from kiln_server.provenance_api import validate_provenance_or_400
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    DENY_AGENT,
    NO_MCP,
    TUNER_BUILD,
    TUNER_PLAN,
    TUNER_TRAIN,
    agent_policy_require_approval,
    roles,
)
from pydantic import BaseModel, Field

from app.desktop.studio_server.services.project_files import Directory, UnsafeFile
from app.desktop.studio_server.services.project_records import project_records_by_id
from app.desktop.studio_server.services.skill_bundle import (
    SkillBundleInvalid,
    SkillBundleWriteError,
    SkillFileEntry,
    list_skill_files,
    read_skill_bundle,
    read_skill_file,
    skill_bundle_from_files,
    write_skill_bundle,
)

logger = logging.getLogger(__name__)


class SkillCreationRequest(BaseModel):
    """Request to create a new skill."""

    name: SkillNameString = Field(description="The name of the skill.")
    description: str = Field(
        min_length=1,
        max_length=1024,
        description="What the skill does and when to use it.",
    )
    body: str = Field(min_length=1, description="The markdown body of the skill.")
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this skill exists and what it was derived from.",
    )


class SkillUpdateRequest(BaseModel):
    """Request to update a skill."""

    is_archived: bool | None = Field(
        default=None, description="Whether the skill is archived."
    )


class SkillResponse(BaseModel):
    """A skill with its metadata."""

    id: str | None = Field(
        default=None, description="The unique identifier of the skill."
    )
    name: str = Field(description="The human-readable name of the skill.")
    description: str = Field(description="What the skill does.")
    is_archived: bool = Field(
        default=False, description="Whether the skill is archived."
    )
    created_by: str | None = Field(
        default=None, description="The user who created the skill."
    )
    created_at: datetime | None = Field(
        default=None, description="When the skill was created."
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Why this skill exists and what it was derived from, if recorded.",
    )


class SkillFromFolderRequest(BaseModel):
    folder_path: str = Field(
        min_length=1,
        max_length=4096,
        description="Absolute path to the skill folder on the machine that runs Kiln.",
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None, description="Why this skill exists and what it was derived from."
    )


class SkillFromBundleRequest(BaseModel):
    files: dict[str, str] = Field(
        description="UTF-8 file contents by relative path, including SKILL.md."
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None, description="Why this skill exists and what it was derived from."
    )


class SkillFromFolderResponse(SkillResponse):
    tool_id: str = Field(
        description="The skill tool ID to attach to a run configuration."
    )


class SkillFileList(BaseModel):
    files: list[SkillFileEntry] = Field(
        description="Files with their relative paths and sizes in bytes."
    )


class SkillContentResponse(BaseModel):
    """The full content of a skill including its markdown body."""

    skill_md: str = Field(
        description="The full SKILL.md content including frontmatter."
    )
    body: str = Field(description="The markdown body of the skill.")


def skill_to_response(skill: Skill) -> SkillResponse:
    # Validate under the loading_from_file context so a forward/back-compat
    # provenance already on disk (unknown origin, over-length notes) is returned
    # as-is instead of 500-ing on read. Create-time strictness still applies at
    # the create endpoint (request parsing + validate_provenance_or_400).
    return SkillResponse.model_validate(
        skill.model_dump(), context={"loading_from_file": True}
    )


def _get_skill(project_id: str, skill_id: str) -> Skill:
    project = project_from_id(project_id)
    skill = Skill.from_id_and_parent_path(skill_id, project.path)
    if skill is None:
        raise not_found_error("Skill", skill_id, "project's skills")
    return skill


@contextmanager
def _bundle_folder(project_id: str, skill_id: str) -> Iterator[Directory]:
    project = project_from_id(project_id)
    with closing(project_records_by_id(Skill, "", {skill_id}, project.path)) as records:
        for _, _, folder in records:
            yield folder
            return
    raise not_found_error("Skill", skill_id, "project's skills")


def connect_skill_api(app: FastAPI):
    @app.get(
        "/api/projects/{project_id}/skills",
        tags=["Skills"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN),
    )
    async def get_skills(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> List[SkillResponse]:
        """List the project's skills."""
        project = project_from_id(project_id)
        return [skill_to_response(s) for s in project.skills(readonly=True)]

    @app.get(
        "/api/projects/{project_id}/skills/{skill_id}",
        tags=["Skills"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    async def get_skill(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        skill_id: Annotated[
            str, Path(description="The unique identifier of the skill.")
        ],
    ) -> SkillResponse:
        """Get one skill's name, description and archived flag."""
        skill = _get_skill(project_id, skill_id)
        return skill_to_response(skill)

    @app.get(
        "/api/projects/{project_id}/skills/{skill_id}/content",
        tags=["Skills"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    async def get_skill_content(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        skill_id: Annotated[
            str, Path(description="The unique identifier of the skill.")
        ],
    ) -> SkillContentResponse:
        """Get a skill's SKILL.md: the full file and its body."""
        project = project_from_id(project_id)
        skill = Skill.from_id_and_parent_path(skill_id, project.path)
        if skill is None:
            raise not_found_error("Skill", skill_id, "project's skills")
        try:
            skill_md = skill.skill_md_raw()
        except FileNotFoundError:
            skill_md = ""
        try:
            body = skill.body()
        except (FileNotFoundError, ValueError) as e:
            logger.warning("Failed to parse body for skill %s: %s", skill_id, e)
            body = ""
        return SkillContentResponse(skill_md=skill_md, body=body)

    @app.post(
        "/api/projects/{project_id}/skills",
        tags=["Skills"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_skill(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        skill_data: SkillCreationRequest,
    ) -> SkillResponse:
        """Create a skill in the project from a name, description and SKILL.md body."""
        project = project_from_id(project_id)
        skill = Skill(
            name=skill_data.name,
            description=skill_data.description,
            provenance=skill_data.provenance,
            parent=project,
        )
        validate_provenance_or_400(
            skill.provenance,
            skill.id,
            Skill,
            project.path,
        )
        skill.save_to_file()
        skill.save_skill_md(skill_data.body)
        return skill_to_response(skill)

    @app.post(
        "/api/projects/{project_id}/skills/from_folder",
        summary="Create Skill From Folder",
        responses={422: {"model": ValidationErrorResponse}},
        tags=["Skills"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_skill_from_folder(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: SkillFromFolderRequest,
    ) -> SkillFromFolderResponse:
        """Create a skill from a folder on the machine that runs Kiln, with its reference and asset files.

        Supply an absolute folder path. Its root holds a SKILL.md with name and
        description in YAML front matter and a nonblank body. Optional references/
        and assets/ folders can contain nested UTF-8 text files. Each file can
        be up to 4 MiB and the folder up to 25 MiB. Symlinks are refused.
        The tool_id in the response attaches this version to a run configuration.
        """

        return await install_bundle(project_id, request)

    @app.post(
        "/api/projects/{project_id}/skills/from_bundle",
        summary="Create Skill From Bundle",
        responses={422: {"model": ValidationErrorResponse}},
        tags=["Skills"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD),
    )
    async def create_skill_from_bundle(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: SkillFromBundleRequest,
    ) -> SkillFromFolderResponse:
        """Create a project skill from supplied UTF-8 text files. Include SKILL.md
        with a name, description and body. Optional resources go under references/
        and assets/. Each file may contain up to 4 MiB, and all files together up
        to 25 MiB. Attach the returned tool_id to a run configuration."""
        return await install_bundle(project_id, request)

    async def install_bundle(
        project_id: str, request: SkillFromBundleRequest | SkillFromFolderRequest
    ) -> SkillFromFolderResponse:
        def load_project() -> Project:
            project = project_from_id(project_id)
            if request.provenance and request.provenance.derived_from_ids:
                ids = {
                    parent for parent in request.provenance.derived_from_ids if parent
                }
                parents = {
                    key
                    for key, _, _ in project_records_by_id(Skill, "", ids, project.path)
                }
                try:
                    validate_derived_from_ids(
                        request.provenance, None, parents.__contains__
                    )
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from exc
            return project

        project = await to_thread_retrying_torn_read(load_project)
        try:
            bundle = (
                await asyncio.to_thread(read_skill_bundle, request.folder_path)
                if isinstance(request, SkillFromFolderRequest)
                else await asyncio.to_thread(skill_bundle_from_files, request.files)
            )
            skill = await asyncio.to_thread(
                write_skill_bundle, project, bundle, request.provenance
            )
        except SkillBundleInvalid as exc:
            raise HTTPException(422, str(exc)) from exc
        except SkillBundleWriteError as exc:
            raise HTTPException(
                500, f"The skill was not created: {exc}. Nothing was written."
            ) from exc
        if skill.id is None:
            raise RuntimeError("Created skill has no ID")
        return SkillFromFolderResponse(
            **skill_to_response(skill).model_dump(),
            tool_id=build_skill_tool_id(skill.id),
        )

    @app.get(
        "/api/projects/{project_id}/skills/{skill_id}/files",
        summary="List Skill Files",
        responses={422: {"model": ValidationErrorResponse}},
        tags=["Skills"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD),
    )
    async def list_project_skill_files(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        skill_id: Annotated[
            str, Path(description="The unique identifier of the skill.")
        ],
    ) -> SkillFileList:
        """List the files of a skill, with the size of each."""

        def read() -> list[SkillFileEntry]:
            with _bundle_folder(project_id, skill_id) as folder:
                return list_skill_files(folder)

        try:
            files = await to_thread_retrying_torn_read(read)
        except (UnsafeFile, SkillBundleInvalid) as exc:
            raise HTTPException(422, str(exc)) from exc
        return SkillFileList(files=files)

    @app.get(
        "/api/projects/{project_id}/skills/{skill_id}/files/{path:path}",
        summary="Get Skill File",
        responses={
            200: {"content": {"text/plain": {"schema": {"type": "string"}}}},
            422: {"model": ValidationErrorResponse},
        },
        tags=["Skills"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD),
        response_class=Response,
    )
    async def get_skill_file(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        skill_id: Annotated[
            str, Path(description="The unique identifier of the skill.")
        ],
        path: Annotated[
            str,
            Path(
                description="SKILL.md or a relative file path under references/ or assets/."
            ),
        ],
    ) -> PlainTextResponse:
        """Get one file of a skill as plain text."""

        def read() -> str:
            with _bundle_folder(project_id, skill_id) as folder:
                return read_skill_file(folder, path)

        try:
            return PlainTextResponse(await to_thread_retrying_torn_read(read))
        except FileNotFoundError as exc:
            raise not_found_error("Skill file", path, "skill's files") from exc
        except SkillBundleInvalid as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.patch(
        "/api/projects/{project_id}/skills/{skill_id}",
        tags=["Skills"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to edit skill? Ensure you backup your project before allowing agentic edits."
            ),
            CHAT,
            TUNER_BUILD,
        ),
    )
    async def update_skill(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        skill_id: Annotated[
            str, Path(description="The unique identifier of the skill.")
        ],
        updates: SkillUpdateRequest,
    ) -> SkillResponse:
        """Archive or unarchive a skill. A skill can't be edited: create a new skill
        instead."""
        skill = _get_skill(project_id, skill_id)

        update_fields = updates.model_dump(exclude_none=True)
        merged = skill.model_dump()
        merged.update(update_fields)
        # loading_from_file context keeps the stored provenance validation lenient:
        # merged carries provenance as a dict, so a plain model_validate would re-run
        # the create-strict provenance validators and 500 on a forward-compat file.
        # provenance stays immutable (it's not in update_fields); this only edits
        # name/is_archived.
        updated = Skill.model_validate(merged, context={"loading_from_file": True})
        updated.path = skill.path
        updated.save_to_file()

        return skill_to_response(updated)

    @app.post(
        "/api/projects/{project_id}/skills/{skill_id}/open_enclosing_folder",
        tags=["Skills"],
        openapi_extra=roles(DENY_AGENT, NO_MCP),
    )
    async def open_skill_enclosing_folder(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        skill_id: Annotated[
            str, Path(description="The unique identifier of the skill.")
        ],
    ) -> OpenFileResponse:
        skill = _get_skill(project_id, skill_id)
        if not skill.path:
            raise HTTPException(
                status_code=500,
                detail="Skill path not found",
            )
        open_folder(skill.path)
        return OpenFileResponse(path=str(skill.path.parent))

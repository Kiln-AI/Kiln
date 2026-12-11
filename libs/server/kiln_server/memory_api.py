import asyncio
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Path, Query
from kiln_ai.datamodel import Memory
from kiln_ai.datamodel.memory import (
    MAX_CONTENT_LENGTH,
    MAX_OVERVIEW_LENGTH,
    MAX_SCOPE_LENGTH,
)
from kiln_ai.memory import (
    ContentMatchTooExpensiveError,
    InvalidContentMatchError,
    MemoryListResult,
    MemoryNotFoundError,
    MemoryStore,
    MemorySummary,
)
from pydantic import BaseModel, Field

from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.project_api import project_from_id
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    TUNER_ALL,
    TUNER_BUILD,
    TUNER_PLAN,
    EvalData,
    roles,
)

_PROJECT_ID_DESC = "The unique identifier of the project."
_MEMORY_ID_DESC = "The unique identifier of the memory."
_SCOPE_DESC = (
    "Opaque scope string. Conventions: 'project' for project-wide knowledge; "
    "'task::<task_id>' for task-scoped work. Not validated against existing records."
)
_TAGS_DESC = "Snake_case tags (no spaces) for filtering."


def _store(project_id: str) -> MemoryStore:
    return MemoryStore(project_from_id(project_id))


class SaveMemoryRequest(BaseModel):
    """Body for creating a memory. `scope` is required — there is no default."""

    overview: str = Field(
        max_length=MAX_OVERVIEW_LENGTH,
        description="One-line summary written so a future reader can decide whether "
        "to fetch the content. For very short memories this IS the whole memory "
        "(leave content null). No newlines.",
    )
    scope: str = Field(max_length=MAX_SCOPE_LENGTH, description=_SCOPE_DESC)
    content: str | None = Field(
        default=None,
        max_length=MAX_CONTENT_LENGTH,
        description="The memory body: the finding/fact/decision with its conditions "
        "and evidence level. Null when the overview says everything.",
    )
    tags: list[str] = Field(default_factory=list, description=_TAGS_DESC)


class UpdateMemoryRequest(BaseModel):
    """Body for updating a memory. Only provided fields are changed; omitted
    fields are left untouched. An explicit null clears `content` and `tags`, and
    is rejected for `overview` and `scope`."""

    overview: str | None = Field(
        default=None,
        max_length=MAX_OVERVIEW_LENGTH,
        description="New one-line summary. No newlines.",
    )
    content: str | None = Field(
        default=None,
        max_length=MAX_CONTENT_LENGTH,
        description="New memory body. Empty or null clears it.",
    )
    tags: list[str] | None = Field(
        default=None, description=f"{_TAGS_DESC} Null clears them."
    )
    scope: str | None = Field(
        default=None, max_length=MAX_SCOPE_LENGTH, description=_SCOPE_DESC
    )


def connect_memory_api(app: FastAPI):
    # The store does blocking disk scans and regex work, so every handler runs
    # it through asyncio.to_thread: a slow call never blocks the event loop.
    @app.post(
        "/api/projects/{project_id}/memories",
        summary="Save Memory",
        tags=["Memory"],
        openapi_extra=roles(
            ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN, eval_data=EvalData.MEMORY
        ),
    )
    async def save_memory(
        access: EvalAccessDep,
        project_id: Annotated[str, Path(description=_PROJECT_ID_DESC)],
        body: SaveMemoryRequest,
    ) -> Memory:
        """Save a memory: a note for agents working on the project.

        It has an overview, a scope, and optional content and tags."""
        access.require_writable_tags(body.tags)
        return await asyncio.to_thread(
            lambda: _store(project_id).save_memory(
                overview=body.overview,
                scope=body.scope,
                content=body.content,
                tags=body.tags,
            )
        )

    @app.get(
        "/api/projects/{project_id}/memories",
        summary="List Memories",
        tags=["Memory"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_ALL, eval_data=EvalData.MEMORY),
    )
    async def list_memories(
        access: EvalAccessDep,
        project_id: Annotated[str, Path(description=_PROJECT_ID_DESC)],
        scope: Annotated[
            str | None,
            Query(description="Exact-match scope filter. Omit for all scopes."),
        ] = None,
        tags: Annotated[
            list[str] | None,
            Query(
                description="Memory must have ALL of these tags (AND). Repeat the "
                "param for multiple tags; omit for no tag filter."
            ),
        ] = None,
        content_match: Annotated[
            str | None,
            Query(
                description="Case-insensitive regex over overview + content. A "
                "pattern that takes too long to evaluate returns 422."
            ),
        ] = None,
        limit: Annotated[int, Query(ge=1, description="Max rows to return.")] = 50,
        offset: Annotated[int, Query(ge=0, description="Rows to skip.")] = 0,
    ) -> MemoryListResult:
        """List memory summaries newest-first. content_length 0 means the overview
        is the whole memory. Truncation fields nudge how to narrow the results."""
        access.require_visible_tags(tags)
        try:
            return await asyncio.to_thread(
                lambda: _store(project_id).list_memories(
                    scope=scope,
                    tags=tags,
                    content_match=content_match,
                    limit=limit,
                    offset=offset,
                    exclude_tags=access.hidden_memory_tags(),
                )
            )
        except (InvalidContentMatchError, ContentMatchTooExpensiveError) as e:
            raise HTTPException(status_code=422, detail=str(e))

    @app.get(
        "/api/projects/{project_id}/memories/summary",
        summary="Memory Summary",
        tags=["Memory"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_ALL, eval_data=EvalData.MEMORY),
        response_model_exclude_none=True,
    )
    async def memory_summary(
        access: EvalAccessDep,
        project_id: Annotated[str, Path(description=_PROJECT_ID_DESC)],
        scope: Annotated[
            str | None,
            Query(description="Limit to one scope. Omit for all scopes."),
        ] = None,
    ) -> MemorySummary:
        """Cheap per-scope orientation (counts, newest timestamp, tag cardinalities)
        with no record content. Call before targeted list queries."""
        return await asyncio.to_thread(
            lambda: _store(project_id).memory_summary(
                scope=scope, exclude_tags=access.hidden_memory_tags()
            )
        )

    @app.get(
        "/api/projects/{project_id}/memories/by_ids",
        summary="Get Memories",
        tags=["Memory"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_ALL, eval_data=EvalData.MEMORY),
    )
    async def get_memories(
        access: EvalAccessDep,
        project_id: Annotated[str, Path(description=_PROJECT_ID_DESC)],
        ids: Annotated[list[str], Query(description="The memory ids to fetch.")],
    ) -> list[Memory]:
        """Fetch full memory records by id. Unknown ids are omitted from the result."""
        return await asyncio.to_thread(
            lambda: _store(project_id).get_memories(
                ids, exclude_tags=access.hidden_memory_tags()
            )
        )

    @app.patch(
        "/api/projects/{project_id}/memories/{memory_id}",
        summary="Update Memory",
        tags=["Memory"],
        openapi_extra=roles(
            ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN, eval_data=EvalData.MEMORY
        ),
    )
    async def update_memory(
        access: EvalAccessDep,
        project_id: Annotated[str, Path(description=_PROJECT_ID_DESC)],
        memory_id: Annotated[str, Path(description=_MEMORY_ID_DESC)],
        body: UpdateMemoryRequest,
    ) -> Memory:
        """Correct a memory's overview, content, tags or scope."""
        access.require_writable_tags(body.tags)
        # Only forward fields the caller actually provided, so omitted fields are
        # left untouched while an explicit null clears content.
        updates: dict[str, Any] = {
            field: getattr(body, field)
            for field in ("overview", "content", "tags", "scope")
            if field in body.model_fields_set
        }
        try:
            return await asyncio.to_thread(
                lambda: _store(project_id).update_memory(
                    memory_id,
                    exclude_tags=access.hidden_memory_tags(),
                    before_update=lambda record: access.require_writable_tags(
                        record.tags, memory_id
                    ),
                    **updates,
                )
            )
        except MemoryNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))

    @app.delete(
        "/api/projects/{project_id}/memories/{memory_id}",
        summary="Delete Memory",
        tags=["Memory"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, eval_data=EvalData.MEMORY),
    )
    async def delete_memory(
        access: EvalAccessDep,
        project_id: Annotated[str, Path(description=_PROJECT_ID_DESC)],
        memory_id: Annotated[str, Path(description=_MEMORY_ID_DESC)],
    ) -> None:
        """Hard-delete a memory. For junk, wrong, or obsolete memories; use update
        instead if the memory should be corrected rather than removed."""
        try:
            await asyncio.to_thread(
                lambda: _store(project_id).delete_memory(
                    memory_id, exclude_tags=access.hidden_memory_tags()
                )
            )
        except MemoryNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))

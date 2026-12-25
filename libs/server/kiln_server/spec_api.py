import logging
from typing import Annotated, List

from fastapi import FastAPI, HTTPException, Path, Query
from kiln_ai.datamodel.basemodel import FilenameString, FilenameStringShort
from kiln_ai.datamodel.datamodel_enums import EvalStatus, Priority
from kiln_ai.datamodel.eval import Eval
from kiln_ai.datamodel.spec import Spec, SpecStatus, TaskSample
from kiln_ai.datamodel.spec_properties import SpecProperties
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read
from pydantic import BaseModel, Field

from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.custom_errors import not_found_error
from kiln_server.git_sync_decorators import config_reference_write
from kiln_server.task_api import task_from_id
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    DENY_AGENT,
    TUNER_TRAIN,
    agent_policy_require_approval,
    roles,
)
from kiln_server.utils.spec_utils import (
    SpecNameConflictError,
    build_spec_eval,
    ensure_spec_name_available,
    resolve_available_spec_name,
)

logger = logging.getLogger(__name__)


class UpdateSpecRequest(BaseModel):
    """Request to update a spec."""

    name: FilenameString | None = Field(default=None, description="The updated name.")
    definition: str | None = Field(default=None, description="The updated definition.")
    properties: SpecProperties | None = Field(
        default=None,
        description="The updated spec properties.",
        discriminator="spec_type",
    )
    priority: Priority | None = Field(default=None, description="The updated priority.")
    status: SpecStatus | None = Field(default=None, description="The updated status.")
    tags: List[str] | None = Field(default=None, description="The updated tags.")


def spec_from_id(project_id: str, task_id: str, spec_id: str) -> Spec:
    parent_task = task_from_id(project_id, task_id)
    spec = Spec.from_id_and_parent_path(spec_id, parent_task.path)
    if spec:
        return spec

    raise not_found_error("Spec", spec_id, "task's specs")


class SpecCreationRequest(BaseModel):
    """Request to create a new spec."""

    # Short limit: the name becomes the eval's EvalOutputScore.name (max 32)
    # — a longer name would fail deep inside Eval construction, not here.
    name: FilenameStringShort = Field(description="The name of the spec.")
    definition: str = Field(
        description="A detailed definition of the spec.", min_length=1
    )
    properties: SpecProperties = Field(
        description="The properties of the spec.",
        discriminator="spec_type",
    )
    priority: Priority = Field(
        default=Priority.p1, description="The priority of the spec."
    )
    status: SpecStatus = Field(
        default=SpecStatus.active, description="The status of the spec."
    )
    tags: List[str] = Field(default_factory=list, description="The tags of the spec.")
    evaluate_full_trace: bool = Field(
        default=False,
        description="Whether to evaluate the full trace instead of the final answer.",
    )
    task_sample: TaskSample | None = Field(
        default=None, description="An example task input/output pair."
    )


class AvailableSpecNameResponse(BaseModel):
    """An available spec name resolved from a candidate."""

    name: str = Field(
        description="The candidate itself when free, else the nearest "
        "available suffixed variant."
    )
    was_taken: bool = Field(
        description="Whether the candidate collided with an existing spec "
        "(and `name` is therefore a suffixed variant)."
    )


def connect_spec_api(app: FastAPI):
    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/available_spec_name",
        summary="Resolve an Available Spec Name",
        tags=["Specs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def available_spec_name(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        name: Annotated[
            FilenameStringShort,
            Query(description="The candidate spec name to check."),
        ],
    ) -> AvailableSpecNameResponse:
        """Suggest a free spec name: the candidate itself, or the nearest suffixed one.

        The candidate is checked against the task's existing specs.

        The check uses the derived-tag comparison the spec-save guard
        enforces (case/spacing-insensitive), so a name this endpoint returns
        will not 409 at save. Callers prefill suggested names through this
        (the suggester is deterministic over similar inputs, so second evals
        on a task collide otherwise) and validate typed names early, where a
        collision costs nothing instead of surfacing after generation and
        review.
        """
        task = task_from_id(project_id, task_id)
        try:
            available = resolve_available_spec_name(
                name, [spec.name for spec in task.specs(readonly=True)]
            )
        except SpecNameConflictError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        return AvailableSpecNameResponse(
            name=available.name, was_taken=available.was_taken
        )

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/specs",
        summary="Create Spec",
        tags=["Specs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_spec(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        spec_data: SpecCreationRequest,
    ) -> Spec:
        """Create a spec: a requirement for the task's output, with the eval that
        measures it."""
        task = task_from_id(project_id, task_id)

        try:
            ensure_spec_name_available(task, spec_data.name)
        except SpecNameConflictError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e

        spec_type = spec_data.properties["spec_type"]

        # Priority, status and tags live on the eval. They're also written to the
        # spec below so the spec file stays truthful, but the eval is the source
        # of truth for reads and later edits.
        eval, _dataset_tags = build_spec_eval(
            task=task,
            name=spec_data.name,
            spec_type=spec_type,
            evaluate_full_trace=spec_data.evaluate_full_trace,
            priority=spec_data.priority,
            status=spec_data.status,
            eval_tags=spec_data.tags,
        )

        spec = Spec(
            parent=task,
            name=spec_data.name,
            definition=spec_data.definition,
            properties=spec_data.properties,
            priority=spec_data.priority,
            status=spec_data.status,
            tags=spec_data.tags,
            eval_id=eval.id,
            task_sample=spec_data.task_sample,
        )

        eval.save_to_file()
        try:
            spec.save_to_file()
        except Exception:
            eval.delete()
            raise

        return spec

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/specs",
        summary="List Specs",
        tags=["Specs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    async def get_specs(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
    ) -> List[Spec]:
        """List the task's specs."""
        parent_task = task_from_id(project_id, task_id)
        return await to_thread_retrying_torn_read(
            lambda: [
                access.visible_spec(parent_task, spec)
                for spec in parent_task.specs(readonly=True)
            ]
        )

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}",
        summary="Get Spec",
        tags=["Specs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    async def get_spec(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        spec_id: Annotated[str, Path(description="The unique identifier of the spec.")],
    ) -> Spec:
        """Get one spec."""
        task = task_from_id(project_id, task_id)
        spec = spec_from_id(project_id, task_id, spec_id)
        return await to_thread_retrying_torn_read(
            lambda: access.visible_spec(task, spec)
        )

    @app.patch(
        "/api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}",
        summary="Update Spec",
        tags=["Specs"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to edit spec? Ensure you backup your project before allowing agentic edits."
            ),
            CHAT,
        ),
    )
    @config_reference_write
    async def update_spec(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        spec_id: Annotated[str, Path(description="The unique identifier of the spec.")],
        request: UpdateSpecRequest,
    ) -> Spec:
        """Change a spec's name, definition, properties, priority, status or tags."""
        spec = spec_from_id(project_id, task_id, spec_id)

        # Update all provided fields
        if request.name is not None:
            spec.name = request.name
        if request.definition is not None:
            spec.definition = request.definition
        if request.properties is not None:
            spec.properties = request.properties
        if request.priority is not None:
            spec.priority = request.priority
        if request.status is not None:
            spec.status = request.status
        if request.tags is not None:
            spec.tags = request.tags

        # Sync the linked eval when name, priority, status, or tags change: name
        # so the two files stay coherent, the rest because they live on the eval
        # (the spec's copies are only legacy fallbacks).
        eval: Eval | None = None
        # (previous value, so the eval can be rolled back if the spec save fails)
        name_rollback: tuple[str] | None = None
        priority_rollback: tuple[Priority | None] | None = None
        status_rollback: tuple[EvalStatus | None] | None = None
        tags_rollback: tuple[List[str] | None] | None = None
        needs_eval_sync = (
            request.name is not None
            or request.priority is not None
            or request.status is not None
            or request.tags is not None
        )
        if needs_eval_sync and spec.eval_id:
            parent_task = task_from_id(project_id, task_id)
            eval = Eval.from_id_and_parent_path(spec.eval_id, parent_task.path)
            if eval:
                if request.name is not None and eval.name != request.name:
                    name_rollback = (eval.name,)
                    eval.name = request.name
                if request.priority is not None and eval.priority != request.priority:
                    priority_rollback = (eval.priority,)
                    eval.priority = request.priority
                if request.status is not None and eval.status != request.status:
                    status_rollback = (eval.status,)
                    eval.status = request.status
                if request.tags is not None and eval.tags != request.tags:
                    tags_rollback = (eval.tags,)
                    eval.tags = request.tags
                if (
                    name_rollback
                    or priority_rollback
                    or status_rollback
                    or tags_rollback
                ):
                    eval.save_to_file()

        try:
            spec.save_to_file()
        except Exception:
            if eval is not None and (
                name_rollback or priority_rollback or status_rollback or tags_rollback
            ):
                try:
                    if name_rollback is not None:
                        eval.name = name_rollback[0]
                    if priority_rollback is not None:
                        eval.priority = priority_rollback[0]
                    if status_rollback is not None:
                        eval.status = status_rollback[0]
                    if tags_rollback is not None:
                        eval.tags = tags_rollback[0]
                    eval.save_to_file()
                except Exception:
                    logger.exception("Failed to roll back eval after spec save failure")
            raise

        task = task_from_id(project_id, task_id)
        return await to_thread_retrying_torn_read(
            lambda: access.visible_spec(task, spec)
        )

    @app.delete(
        "/api/projects/{project_id}/tasks/{task_id}/specs/{spec_id}",
        summary="Delete Spec",
        tags=["Specs"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def delete_spec(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        spec_id: Annotated[str, Path(description="The unique identifier of the spec.")],
    ) -> None:
        """Delete a spec."""
        spec = spec_from_id(project_id, task_id, spec_id)

        # Delete associated eval if it exists
        if spec.eval_id:
            parent_task = task_from_id(project_id, task_id)
            eval: Eval | None = Eval.from_id_and_parent_path(
                spec.eval_id, parent_task.path
            )
            if eval:
                eval.delete()

        spec.delete()

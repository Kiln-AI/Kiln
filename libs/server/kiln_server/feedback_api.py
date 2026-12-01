from typing import Annotated

from fastapi import FastAPI, Path
from kiln_ai.datamodel import Feedback, Task, TaskRun
from kiln_ai.datamodel.datamodel_enums import FeedbackSource
from pydantic import BaseModel, Field

from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.custom_errors import not_found_error
from kiln_server.task_api import task_from_id
from kiln_server.utils.agent_checks import ALLOW_AGENT, CHAT, EvalData, roles


class CreateFeedbackRequest(BaseModel):
    """Request body for creating feedback on a task run."""

    feedback: str = Field(
        min_length=1,
        description="Free-form text feedback on the task run.",
    )
    source: FeedbackSource = Field(
        description="Where this feedback originated.",
    )


def _run_from_ids(project_id: str, task_id: str, run_id: str) -> tuple[Task, TaskRun]:
    task = task_from_id(project_id, task_id)
    run = TaskRun.from_id_and_parent_path(run_id, task.path)
    if run is None:
        raise not_found_error("Run", run_id, "task's runs")
    return task, run


def connect_feedback_api(app: FastAPI):
    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback",
        summary="List Feedback",
        tags=["Feedback"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, eval_data=EvalData.ITEM),
    )
    async def list_feedback(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_id: Annotated[
            str, Path(description="The unique identifier of the task run.")
        ],
    ) -> list[Feedback]:
        """List the feedback left on a run."""
        task, run = _run_from_ids(project_id, task_id, run_id)
        access.require_item(task, run)
        return run.feedback(readonly=True)

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback",
        summary="Create Feedback",
        tags=["Feedback"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, eval_data=EvalData.ITEM),
    )
    async def create_feedback(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_id: Annotated[
            str, Path(description="The unique identifier of the task run.")
        ],
        body: CreateFeedbackRequest,
    ) -> Feedback:
        """Add written feedback to a run."""
        task, run = _run_from_ids(project_id, task_id, run_id)
        access.require_item(task, run)
        fb = Feedback(
            feedback=body.feedback,
            source=body.source,
            parent=run,
        )
        fb.save_to_file()
        return fb

    @app.delete(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/feedback/{feedback_id}",
        summary="Delete Feedback",
        tags=["Feedback"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def delete_feedback(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_id: Annotated[
            str, Path(description="The unique identifier of the task run.")
        ],
        feedback_id: Annotated[
            str, Path(description="The unique identifier of the feedback.")
        ],
    ) -> None:
        """Delete one piece of feedback from a run."""
        _, run = _run_from_ids(project_id, task_id, run_id)
        fb = Feedback.from_id_and_parent_path(feedback_id, run.path)
        if fb is None:
            raise not_found_error("Feedback", feedback_id, "run's feedback")
        fb.delete()

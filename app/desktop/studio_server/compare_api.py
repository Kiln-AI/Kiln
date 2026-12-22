from typing import Annotated

from fastapi import FastAPI, HTTPException, Path, Query
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read
from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.custom_errors import ValidationErrorResponse
from kiln_server.task_api import resolve_task_run_config, task_from_id
from kiln_server.utils.agent_checks import DENY_AGENT, NO_MCP, EvalData, roles

from app.desktop.studio_server.api_models.compare_models import RunConfigComparison
from app.desktop.studio_server.services.run_config_comparison import (
    compare_run_configs,
)

MAX_RUN_CONFIGS = 10


def connect_compare_api(app: FastAPI) -> None:
    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/run_configs/comparison",
        summary="Compare Run Configs",
        responses={422: {"model": ValidationErrorResponse}},
        tags=["Run Configs"],
        openapi_extra=roles(DENY_AGENT, NO_MCP, eval_data=EvalData.NUMBERS),
    )
    async def get_run_config_comparison(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_config_ids: Annotated[
            list[str],
            Query(
                min_length=1,
                max_length=MAX_RUN_CONFIGS,
                description="The run configs to compare. Repeat for each one.",
            ),
        ],
        baseline_run_config_id: Annotated[
            str | None,
            Query(
                description="The run config that the others are compared with. Must be one of run_config_ids. Without it, the response has scores and no changes."
            ),
        ] = None,
    ) -> RunConfigComparison:
        """Compare run configs on every unarchived eval, from stored test set results.

        Has one row per output score. Each row has every run config's score with its
        likely range, and says whether each candidate changed from the baseline at each
        confidence level. This read runs no evals.
        """
        access.require_numbers("test")
        if (
            baseline_run_config_id is not None
            and baseline_run_config_id not in run_config_ids
        ):
            raise HTTPException(
                status_code=422,
                detail="baseline_run_config_id must be one of run_config_ids.",
            )
        distinct_ids = list(dict.fromkeys(run_config_ids))

        def read() -> RunConfigComparison:
            task = task_from_id(project_id, task_id)
            for run_config_id in distinct_ids:
                # Called for its 404 when the run config doesn't exist.
                resolve_task_run_config(task, project_id, task_id, run_config_id)
            return compare_run_configs(
                task, distinct_ids, baseline_run_config_id, access
            )

        return await to_thread_retrying_torn_read(read)

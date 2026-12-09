from datetime import date
from typing import Annotated

from fastapi import FastAPI, Path
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read
from kiln_server.custom_errors import ValidationErrorResponse
from kiln_server.project_api import project_from_id
from kiln_server.task_api import task_from_id
from kiln_server.utils.agent_checks import ALLOW_AGENT, CHAT, roles

from app.desktop.studio_server.api_models.smell_check_models import SmellCheckResponse
from app.desktop.studio_server.eval_api import task_run_config_from_id
from app.desktop.studio_server.services.model_info.service import ModelInfoService
from app.desktop.studio_server.services.smell_check import (
    ConfigInputs,
    check_config,
    read_config_inputs,
)


def connect_smell_check_api(app: FastAPI, *, model_info: ModelInfoService) -> None:
    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}/smell_check",
        summary="Check Run Config For Smells",
        responses={422: {"model": ValidationErrorResponse}},
        tags=["Run Configs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_smell_check(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_config_id: Annotated[
            str, Path(description="The run configuration to inspect.")
        ],
    ) -> SmellCheckResponse:
        """Check a run configuration for seven configuration-based smells.

        Reports measured facts with the threshold and its source. Missing inputs
        can leave a check silent. Reads configuration, tool definitions, skill text
        and model release metadata. MCP tools are read by connecting to their server
        and listing its tools; OpenEnv tools are read from the environment's cached tool
        list. Tools that cannot be read are listed under `unread_tools`. The check starts
        no OpenEnv episode and requires no eval runs or traces.
        """

        def read() -> ConfigInputs:
            project = project_from_id(project_id)
            task = task_from_id(project_id, task_id)
            config = task_run_config_from_id(project_id, task_id, run_config_id)
            return read_config_inputs(task, config, project.path)

        return await check_config(
            await to_thread_retrying_torn_read(read), model_info, date.today()
        )

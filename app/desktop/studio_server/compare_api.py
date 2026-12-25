from typing import Annotated, get_args

from fastapi import FastAPI, HTTPException, Path, Query
from kiln_ai.datamodel import Task
from kiln_ai.datamodel.eval import Eval, EvalConfig, EvalRun, EvalSplitName
from kiln_ai.datamodel.eval_splits import resolve_split
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read
from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.custom_errors import ValidationErrorResponse, not_found_error
from kiln_server.eval_measure import comparable_scores
from kiln_server.task_api import resolve_task_run_config, task_from_id
from kiln_server.utils.agent_checks import DENY_AGENT, NO_MCP, EvalData, roles

from app.desktop.studio_server.api_models.compare_models import (
    ChangedCase,
    ChangedCaseCounts,
    RunConfigComparison,
)
from app.desktop.studio_server.api_models.eval_run_models import EvalRunWithTrace
from app.desktop.studio_server.services.eval_run_traces import resolve_eval_run_traces
from app.desktop.studio_server.services.run_config_comparison import (
    RunConfigPair,
    changed_case_counts,
    changed_cases,
    compare_run_configs,
)

MAX_RUN_CONFIGS = 10

ProjectId = Annotated[str, Path(description="The unique identifier of the project.")]
TaskId = Annotated[
    str, Path(description="The unique identifier of the task within the project.")
]
EvalId = Annotated[str, Path(description="The unique identifier of the eval.")]
EvalConfigId = Annotated[
    str, Path(description="The unique identifier of the eval configuration.")
]
CandidateId = Annotated[
    str, Path(description="The unique identifier of the candidate run configuration.")
]
BaselineId = Annotated[
    str, Query(description="The run config to compare the candidate with.")
]
ScoreKey = Annotated[
    str,
    Query(
        description="The key of the eval's output score to compare. An informational score can't be compared."
    ),
]


def _eval_and_judge(
    task: Task, eval_id: str, eval_config_id: str
) -> tuple[Eval, EvalConfig]:
    eval = Eval.from_id_and_parent_path(eval_id, task.path, readonly=True)
    if eval is None:
        raise not_found_error("Eval", eval_id, "task's evals")
    judge = EvalConfig.from_id_and_parent_path(eval_config_id, eval.path, readonly=True)
    if judge is None:
        raise not_found_error("Eval config", eval_config_id, "eval's configs")
    return eval, judge


def _run_config_pair(
    project_id: str,
    task_id: str,
    eval_id: str,
    eval_config_id: str,
    candidate_id: str,
    baseline_id: str,
    score_key: str,
) -> RunConfigPair:
    task = task_from_id(project_id, task_id)
    eval, judge = _eval_and_judge(task, eval_id, eval_config_id)
    for run_config_id in (candidate_id, baseline_id):
        # Called for its 404 when the run config doesn't exist.
        resolve_task_run_config(task, project_id, task_id, run_config_id)
    scores = {score.key: score for score in comparable_scores(eval)}
    if score_key not in scores:
        raise HTTPException(
            status_code=422,
            detail=f"score_key must be one of the eval's scores that can improve: {', '.join(scores) or 'it has none'}.",
        )
    return RunConfigPair(
        task=task,
        eval=eval,
        judge=judge,
        score=scores[score_key],
        baseline_id=baseline_id,
        candidate_id=candidate_id,
    )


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
        project_id: ProjectId,
        task_id: TaskId,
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
        likely range, and says whether it is under the score's target, and whether each
        candidate changed from the baseline at each confidence level. This read runs no
        evals.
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

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases/counts",
        summary="Count Changed Eval Cases",
        responses={422: {"model": ValidationErrorResponse}},
        tags=["Evals"],
        openapi_extra=roles(DENY_AGENT, NO_MCP, eval_data=EvalData.NUMBERS),
    )
    async def get_changed_case_counts(
        access: EvalAccessDep,
        project_id: ProjectId,
        task_id: TaskId,
        eval_id: EvalId,
        eval_config_id: EvalConfigId,
        run_config_id: CandidateId,
        baseline_run_config_id: BaselineId,
        score_key: ScoreKey,
    ) -> list[ChangedCaseCounts]:
        """Count the cases that changed between two run configs in each of the eval's sets.

        Always lists train, val and test, in that order. Has no case content.
        """
        for split in get_args(EvalSplitName):
            access.require_numbers(split)

        def read() -> list[ChangedCaseCounts]:
            pair = _run_config_pair(
                project_id,
                task_id,
                eval_id,
                eval_config_id,
                run_config_id,
                baseline_run_config_id,
                score_key,
            )
            return changed_case_counts(pair, access)

        return await to_thread_retrying_torn_read(read)

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases",
        summary="List Changed Eval Cases",
        responses={422: {"model": ValidationErrorResponse}},
        tags=["Evals"],
        openapi_extra=roles(DENY_AGENT, NO_MCP, eval_data=EvalData.ROWS),
    )
    async def get_changed_cases(
        access: EvalAccessDep,
        project_id: ProjectId,
        task_id: TaskId,
        eval_id: EvalId,
        eval_config_id: EvalConfigId,
        run_config_id: CandidateId,
        baseline_run_config_id: BaselineId,
        score_key: ScoreKey,
        split: Annotated[
            EvalSplitName, Query(description="The eval's set to list cases from.")
        ],
    ) -> list[ChangedCase]:
        """List the cases of one set that got better or worse between two run configs.

        Better cases are first, then the biggest difference in score. Only covers cases
        that both run configs have a score for.
        """
        access.require_rows(split)

        def read() -> list[ChangedCase]:
            pair = _run_config_pair(
                project_id,
                task_id,
                eval_id,
                eval_config_id,
                run_config_id,
                baseline_run_config_id,
                score_key,
            )
            resolved = resolve_split(pair.task, pair.eval, split)
            if resolved is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"Eval '{eval_id}' has no '{split}' split.",
                )
            return changed_cases(pair, resolved, access)

        return await to_thread_retrying_torn_read(read)

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/eval_run/{eval_run_id}/result",
        summary="Get One Eval Run With Trace",
        tags=["Evals"],
        openapi_extra=roles(DENY_AGENT, NO_MCP, eval_data=EvalData.ITEM),
    )
    async def get_eval_run_result(
        access: EvalAccessDep,
        project_id: ProjectId,
        task_id: TaskId,
        eval_id: EvalId,
        eval_config_id: EvalConfigId,
        eval_run_id: Annotated[
            str, Path(description="The unique identifier of the eval run.")
        ],
    ) -> EvalRunWithTrace:
        """Get one eval run's scores, with the input, output and trace they were computed over."""

        def read() -> EvalRunWithTrace:
            task = task_from_id(project_id, task_id)
            _, judge = _eval_and_judge(task, eval_id, eval_config_id)
            eval_run = EvalRun.from_id_and_parent_path(
                eval_run_id, judge.path, readonly=True
            )
            if eval_run is None:
                raise not_found_error("Eval run", eval_run_id, "eval config's results")
            access.require_item(task, eval_run)
            (result,) = resolve_eval_run_traces(task, [eval_run], access=access)
            return result

        return await to_thread_retrying_torn_read(read)

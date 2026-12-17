import asyncio
import json
import logging
import os
import tempfile
from asyncio import Lock
from datetime import datetime
from pathlib import Path as PathLibPath
from pathlib import PureWindowsPath
from typing import Annotated, Any, Dict

from fastapi import Body, FastAPI, File, Form, HTTPException, Path, Query, UploadFile
from fastapi.responses import PlainTextResponse, Response
from kiln_ai.adapters.adapter_registry import adapter_for_task, load_skills_for_task
from kiln_ai.adapters.errors import ErrorWithTrace
from kiln_ai.adapters.ml_model_list import ModelProviderName
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig
from kiln_ai.datamodel import Task, TaskOutputRating, TaskOutputRatingType, TaskRun
from kiln_ai.datamodel.basemodel import ID_TYPE
from kiln_ai.datamodel.datamodel_enums import StructuredInputType, TurnMode
from kiln_ai.datamodel.eval import EvalSplitName
from kiln_ai.datamodel.lazy_fields import preview_text
from kiln_ai.datamodel.task import RunConfigProperties
from kiln_ai.datamodel.task_output import DataSource, DataSourceType, TaskOutput
from kiln_ai.openenv.run_session import (
    ConversationSessionState,
    OpenEnvRunError,
    OpenEnvRunErrorKind,
    conversation_session_status,
    openenv_run_error_code,
)
from kiln_ai.openenv.session_manager import shared_conversation_sessions
from kiln_ai.utils.dataset_import import (
    DatasetFileImporter,
    DatasetImportFormat,
    ImportConfig,
    KilnInvalidImportFormat,
)
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.custom_errors import ValidationErrorResponse, not_found_error
from kiln_server.eval_measure.splits import run_in_splits, run_split_filters
from kiln_server.task_api import task_from_id
from kiln_server.trace_text import task_run_trace_text
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    DENY_AGENT,
    TUNER_BUILD,
    TUNER_PLAN,
    TUNER_TRAIN,
    EvalData,
    agent_policy_require_approval,
    roles,
)

logger = logging.getLogger(__name__)

# Lock to prevent overwriting via concurrent updates. We use a load/update/write pattern that is not atomic.
update_run_lock = Lock()

EVAL_TRACE_DELETE_MESSAGE = "This run can't be deleted because it's needed for an eval."

# Defensive cap on parent-chain depth. Real multiturn conversations are tiny
# compared to this; the guard exists to terminate on disk corruption or cycles.
_MAX_ANCESTOR_DEPTH = 1000

_OPENENV_RUN_ERROR_STATUS: dict[OpenEnvRunErrorKind, int] = {
    "reach": 400,
    "kwargs_without_openenv": 400,
    "reset_rejected": 400,
    "not_found": 404,
    "session_ended": 409,
    "fork_refused": 409,
    "not_started_with_openenv": 409,
    "openenv_changed": 409,
    "unreachable": 502,
    "at_capacity": 503,
}


def _walk_run_chain(
    leaf: TaskRun, task_path: PathLibPath | None
) -> tuple[list[TaskRun], bool]:
    """
    Walk parent_task_run_id from `leaf` upward, returning (chain_root_to_leaf, chain_broken).

    chain_broken is True if any parent failed to load, a cycle was detected, or
    the depth guard tripped. On break, the returned list is the intact suffix
    from `leaf` back to (but not including) the missing/cyclic node, reversed
    to root-to-leaf order.
    """
    chain: list[TaskRun] = [leaf]
    visited: set[str] = set()
    if leaf.id is not None:
        visited.add(str(leaf.id))
    current = leaf
    for _ in range(_MAX_ANCESTOR_DEPTH):
        if current.parent_task_run_id is None:
            chain.reverse()
            return chain, False
        if current.parent_task_run_id in visited:
            chain.reverse()
            return chain, True
        parent = TaskRun.from_id_and_parent_path(
            current.parent_task_run_id, task_path, readonly=True
        )
        if parent is None:
            chain.reverse()
            return chain, True
        chain.append(parent)
        if parent.id is not None:
            visited.add(str(parent.id))
        current = parent
    chain.reverse()
    return chain, True


def _collect_cascade_delete_runs(
    task: Task,
    target: TaskRun,
    already_queued: set[str] | None = None,
) -> list[TaskRun]:
    """Compute the full set of TaskRuns to delete when `target` is deleted.

    Walks `parent_task_run_id` upward from `target`. Each ancestor is included
    iff every one of its children has already been marked for deletion in this
    cascade (i.e. there's no sibling branch keeping it alive). Stops at the
    first ancestor with a live sibling child.

    Pass ``already_queued`` (set of run id strings) when running a sequence of
    cascades within a single batch (e.g. bulk delete). Runs in that set are
    treated as already-deleted for the live-children check, so an ancestor
    whose only live children are themselves queued in a prior cascade will be
    swept up here.
    """
    queued: set[str] = set(already_queued or ())
    target_id = str(target.id) if target.id is not None else None

    to_delete: list[TaskRun] = []
    if target_id is None or target_id not in queued:
        to_delete.append(target)
        if target_id is not None:
            queued.add(target_id)

    if target.parent_task_run_id is None:
        return to_delete

    # Pull every run on disk once so we can do child counts without re-hitting
    # the loader for each ancestor. We need the full chain view here, including
    # eval-generated runs: an eval trace hanging off an ancestor must count as a
    # live child, or the cascade deletes the ancestor out from under the eval.
    all_runs = task.runs(
        include_intermediate_runs=True, include_eval_generated=True, readonly=True
    )
    children_by_parent: Dict[str, list[str]] = {}
    runs_by_id: Dict[str, TaskRun] = {}
    for r in all_runs:
        if r.id is not None:
            runs_by_id[str(r.id)] = r
        if r.parent_task_run_id and r.id is not None:
            children_by_parent.setdefault(r.parent_task_run_id, []).append(str(r.id))

    visited: set[str] = set(queued)
    current = target
    for _ in range(_MAX_ANCESTOR_DEPTH):
        parent_id = current.parent_task_run_id
        if parent_id is None:
            break
        if parent_id in visited:
            # Cycle: stop here, but everything queued so far is still valid.
            break
        parent = runs_by_id.get(parent_id)
        if parent is None:
            # Chain broken: stop the cascade, don't 500.
            break
        live_children = [
            cid for cid in children_by_parent.get(parent_id, []) if cid not in queued
        ]
        if live_children:
            # A sibling branch survives — keep this parent.
            break
        if parent.eval_source is not None:
            # An eval still needs this ancestor: keep it, like a live sibling.
            break
        if parent.id is not None and str(parent.id) not in queued:
            to_delete.append(parent)
            queued.add(str(parent.id))
            visited.add(str(parent.id))
        current = parent
    return to_delete


def _count_user_messages(trace: list[Any] | None) -> int:
    if not trace:
        return 0
    return sum(1 for m in trace if isinstance(m, dict) and m.get("role") == "user")


def _position_chain_turns(
    chain_runs: list[TaskRun], chain_broken: bool
) -> tuple[list[TaskRun], list[int | None], bool]:
    """
    Map each run in a root-to-leaf chain to the index in the leaf's trace where
    its turn begins. A run's trace is its parent's trace plus its own turn's
    messages, so trace lengths strictly increase along the chain and each turn
    starts at its parent's trace length (0 for the true root). Message-role
    counting can't do this: chat strategies differ in how many user messages a
    turn emits (e.g. chain-of-thought adds a second one).

    A run whose trace fails to extend its predecessor's invalidates everything
    before it: keep the suffix from that run onward and flag the chain broken.
    Pass chain_broken=True when ancestors are already missing; the first kept
    run's boundary is then unknowable and reported as None.
    """
    kept: list[TaskRun] = []
    starts: list[int | None] = []
    prev_len = 0
    for run in chain_runs:
        trace_len = run.trace_length
        if trace_len <= prev_len:
            kept, starts = [run], [None]
            chain_broken = True
        else:
            starts.append(None if not kept and chain_broken else prev_len)
            kept.append(run)
        prev_len = trace_len
    return kept, starts, chain_broken


def deep_update(
    source: Dict[str, Any] | None, update: Dict[str, Any | None]
) -> Dict[str, Any]:
    if source is None:
        return {k: v for k, v in update.items() if v is not None}
    for key, value in update.items():
        if value is None:
            source.pop(key, None)
        elif isinstance(value, dict):
            if key not in source or not isinstance(source[key], dict):
                source[key] = {}
            source[key] = deep_update(source[key], value)
        else:
            source[key] = value
    return {k: v for k, v in source.items() if v is not None}


class RunTaskRequest(BaseModel):
    """Request to invoke an AI model on a task."""

    run_config_properties: RunConfigProperties = Field(
        description="The run configuration specifying model, prompt, and generation parameters."
    )
    plaintext_input: str | None = Field(
        default=None,
        description="The task input as plaintext. Use for unstructured tasks.",
    )
    structured_input: StructuredInputType | None = Field(
        default=None,
        description="The task input as structured JSON. Use for tasks with an input schema.",
    )
    tags: list[str] | None = Field(
        default=None, description="Tags to apply to the resulting task run."
    )
    parent_task_run_id: str | None = Field(
        default=None,
        description=(
            "Continue the conversation started by this parent run. "
            "Multi-turn tasks only."
        ),
    )
    task_run_config_id: str | None = Field(
        default=None,
        description="The ID of the saved TaskRunConfig the caller used to populate run_config_properties, if any. Stored on the resulting TaskRun so the run can be traced back to its originating saved config. None for ad-hoc runs that were not initiated from a saved TaskRunConfig.",
    )
    openenv_reset_kwargs: dict[str, JsonValue] | None = Field(
        default=None,
        description=(
            "Keyword arguments for resetting the OpenEnv environment the run config's "
            "tools reach. Omit to reset it with none. Refused when the tools reach no "
            "environment."
        ),
    )

    # Allows use of the model_name field (usually pydantic will reserve model_*)
    model_config = ConfigDict(protected_namespaces=())


class RunChainEntry(BaseModel):
    """A single entry in a multi-turn run's conversation chain."""

    run_id: ID_TYPE = Field(
        description="The TaskRun id at this turn position in the chain."
    )
    turn_index: int = Field(
        description=(
            "1-based turn index within the returned chain (turn 1 = first "
            "entry, turn N = leaf). For an unbroken chain this is the absolute "
            "turn number in the conversation; for a broken chain it is relative "
            "to the returned suffix, since absolute positions are unknowable "
            "when ancestors are missing."
        )
    )
    trace_start_index: int | None = Field(
        description=(
            "Index into the leaf run's trace where this turn's messages begin. "
            "A run's trace is its parent's trace plus its own turn, so this is "
            "the parent run's trace length (0 for the conversation root). None "
            "when the boundary is unknowable (first entry of a broken chain)."
        )
    )


class RunChainResponse(BaseModel):
    """Ordered conversation chain for a multi-turn TaskRun.

    The chain is rooted at the conversation start and ends with the requested
    run itself (the requested run is always the final entry, even if it is the
    only entry).
    """

    chain: list[RunChainEntry] = Field(
        description=(
            "Ordered root-to-leaf, includes the requested run itself as the "
            "final entry. If chain_broken is true, the list contains only the "
            "intact suffix from the leaf back to (and excluding) the break "
            "point."
        )
    )
    chain_broken: bool = Field(
        description=(
            "True if while walking parents we encountered a parent_task_run_id "
            "that could not be loaded, a cycle, the depth guard, or a run whose "
            "trace does not extend its parent's (so it can't be positioned in "
            "the leaf's trace)."
        )
    )
    has_children: bool = Field(
        description=(
            "True if at least one other TaskRun in the task references the "
            "requested run via parent_task_run_id (i.e. the requested run is "
            "an intermediate node in the chain, not a leaf). Used by the UI "
            "to warn that sending a new message from this run will create a "
            "new branch rather than extending an existing one."
        )
    )


class RunSummary(BaseModel):
    """A summary of a task run for list views."""

    id: ID_TYPE = Field(description="The unique identifier of the task run.")
    rating: TaskOutputRating | None = Field(
        default=None, description="The rating of the task run output."
    )
    created_at: datetime = Field(description="When the run was created.")
    input_preview: str | None = Field(
        default=None, description="A truncated preview of the task input."
    )
    output_preview: str | None = Field(
        default=None, description="A truncated preview of the task output."
    )
    repair_state: str | None = Field(
        default=None,
        description="The repair state of the run (e.g., 'Repaired', 'No repair needed').",
    )
    model_name: str | None = Field(
        default=None, description="The model used for this run."
    )
    input_source: str | None = Field(
        default=None, description="The source of the input (human, synthetic, etc.)."
    )
    tags: list[str] | None = Field(default=None, description="Tags applied to the run.")

    @classmethod
    def format_preview(cls, text: str | None, max_length: int = 100) -> str | None:
        return preview_text(text, max_length)

    @classmethod
    def repair_status_display_name(cls, run: TaskRun) -> str:
        if run.repair_instructions:
            return "Repaired"
        elif run.output and not run.output.rating:
            # A repair isn't requested until rated < 5 stars
            return "NA"
        elif not run.output or run.output_preview is None:
            return "No output"
        elif (
            run.output.rating
            and run.output.rating.value == 5.0
            and run.output.rating.type == TaskOutputRatingType.five_star
        ):
            return "No repair needed"
        elif (
            run.output.rating
            and run.output.rating.type != TaskOutputRatingType.five_star
        ):
            return "Unknown"
        elif run.output_preview is not None:
            return "Repair needed"
        return "Unknown"

    @classmethod
    def from_run(cls, run: TaskRun) -> "RunSummary":
        model_name = (
            run.output.source.properties.get("model_name")
            if run.output and run.output.source and run.output.source.properties
            else None
        )
        if not isinstance(model_name, str):
            model_name = None

        return RunSummary(
            id=run.id,
            rating=run.output.rating,
            tags=run.tags,
            input_preview=run.input_preview,
            output_preview=run.output_preview,
            created_at=run.created_at,
            repair_state=RunSummary.repair_status_display_name(run),
            model_name=model_name,
            input_source=run.input_source.type if run.input_source else None,
        )


class BulkUploadResponse(BaseModel):
    """Response from a bulk import of task runs."""

    success: bool = Field(description="Whether the import succeeded.")
    filename: str = Field(description="The filename that was imported.")
    imported_count: int = Field(description="The number of task runs imported.")
    imported_conversation_count: int | None = Field(
        default=None,
        description=(
            "The number of conversations imported. None for single-turn uploads; "
            "set for multiturn uploads (where one row = one conversation that "
            "materializes as multiple TaskRuns linked via parent_task_run_id)."
        ),
    )


class CreateTaskRunRequest(BaseModel):
    """Request model for creating a synthetic TaskRun directly (without running a model)."""

    input: str = Field(description="The input for the task run")
    output: str = Field(description="The output for the task run")
    tags: list[str] = Field(default=[], description="Tags to apply to the task run")
    rating: TaskOutputRating | None = Field(
        default=None, description="Optional rating for the output"
    )
    model_name: str = Field(
        description="The name of the model used to generate the data",
    )
    model_provider: str = Field(
        description="The provider of the model used to generate the data",
    )
    adapter_name: str = Field(
        description="The name of the adapter used to generate the data",
    )


class ConversationOpenEnvSession(BaseModel):
    state: ConversationSessionState = Field(
        description='"none" when the conversation uses no OpenEnv server, "open" when '
        'it can take another message, "ended" when its session is gone.'
    )
    message: str | None = Field(
        default=None,
        description='Why the conversation can\'t continue. Set when "ended".',
    )


def upload_display_name(filename: str | None) -> str:
    """Base name of a client-supplied upload filename, safe to show and store.

    Splits on both "/" and "\\" so a Windows-style path is reduced too. Never
    use the result as a path: the upload's bytes go to a server-named file.
    """
    name = PureWindowsPath(filename or "").name.strip()
    if name in ("", ".", ".."):
        return "untitled"
    return name


def run_from_id(project_id: str, task_id: str, run_id: str) -> TaskRun:
    _, run = task_and_run_from_id(project_id, task_id, run_id)
    return run


def task_and_run_from_id(
    project_id: str, task_id: str, run_id: str
) -> tuple[Task, TaskRun]:
    task = task_from_id(project_id, task_id)
    run = TaskRun.from_id_and_parent_path(run_id, task.path)
    if run:
        return task, run

    raise not_found_error("Run", run_id, "task's runs")


def missing_run_input_text(task: Task) -> str:
    if task.input_schema() is not None:
        return (
            "No input provided. This task has an input schema, so its input goes "
            "in structured_input, as a JSON object that matches the schema."
        )
    return (
        "No input provided. This task takes plain text input, so its input goes "
        "in plaintext_input."
    )


ExcludedEvalSets = Annotated[
    list[EvalSplitName] | None,
    Query(
        description="Eval splits whose runs are left out of the list: train, val or test. "
        "Repeat the key to name more than one. A run that is in a named split of any eval "
        "of the task is not returned. When omitted, no run is left out."
    ),
]


def _runs_outside_eval_sets(
    task: Task, exclude_eval_sets: list[EvalSplitName] | None
) -> list[TaskRun]:
    if not exclude_eval_sets:
        return task.runs(readonly=True)
    filters = run_split_filters(task.evals(readonly=True), set(exclude_eval_sets))
    return [run for run in task.runs(readonly=True) if not run_in_splits(run, filters)]


def connect_run_api(app: FastAPI):
    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}",
        summary="Get Run",
        tags=["Runs"],
        openapi_extra=roles(
            ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN, eval_data=EvalData.ITEM
        ),
    )
    async def get_run(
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
    ) -> TaskRun:
        """Get one run (dataset item): input, output, ratings, tags and trace."""

        def read() -> TaskRun:
            task, run = task_and_run_from_id(project_id, task_id, run_id)
            access.require_item(task, run)
            access.require_run_evidence(task, run)
            return run

        return await to_thread_retrying_torn_read(read)

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/trace_text",
        summary="Get Run Trace As Text",
        responses={
            200: {"content": {"text/plain": {"schema": {"type": "string"}}}},
            422: {"model": ValidationErrorResponse},
        },
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN, eval_data=EvalData.ITEM),
        response_class=Response,
    )
    async def get_run_trace_text(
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
    ) -> PlainTextResponse:
        """Get one run's trace as readable plain text, with the system prompt at the top.

        The text includes the stored messages. Tool definitions are available from the tool
        routes using the tool IDs from the run config.
        """

        def read() -> str:
            task, run = task_and_run_from_id(project_id, task_id, run_id)
            access.require_item(task, run)
            access.require_run_evidence(task, run)
            return task_run_trace_text(run)

        return PlainTextResponse(await to_thread_retrying_torn_read(read))

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/openenv_session",
        summary="Get Conversation OpenEnv Session",
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, eval_data=EvalData.ITEM),
    )
    async def get_conversation_openenv_session(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_id: Annotated[
            str,
            Path(description="The latest turn of the multi-turn conversation."),
        ],
    ) -> ConversationOpenEnvSession:
        """Whether a message sent after this turn can use the conversation's OpenEnv
        session. Sessions live in this process, so after a restart every
        conversation that used one reports "ended"."""

        def read() -> tuple[Task, TaskRun]:
            task, run = task_and_run_from_id(project_id, task_id, run_id)
            access.require_item(task, run)
            return task, run

        task, run = await to_thread_retrying_torn_read(read)
        status = conversation_session_status(task, run)
        return ConversationOpenEnvSession(state=status.state, message=status.message)

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/chain",
        summary="Get Run Chain",
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, eval_data=EvalData.ITEM),
    )
    async def get_run_chain(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_id: Annotated[
            str,
            Path(
                description="The unique identifier of the task run whose chain to return."
            ),
        ],
    ) -> RunChainResponse:
        """Get the chain of runs of a multi-turn conversation, from the first turn to
        the given run."""
        task = task_from_id(project_id, task_id)
        leaf = TaskRun.from_id_and_parent_path(run_id, task.path, readonly=True)
        if leaf is None:
            raise not_found_error("Run", run_id, "task's runs")
        access.require_item(task, leaf)
        if task.turn_mode != TurnMode.multiturn:
            raise HTTPException(
                status_code=400,
                detail="Run chain is only available for multi-turn tasks.",
            )
        has_children = any(
            r.parent_task_run_id == run_id
            for r in task.runs(
                include_intermediate_runs=True,
                include_eval_generated=True,
                readonly=True,
            )
        )
        chain_runs, chain_broken = _walk_run_chain(leaf, task.path)
        # Degenerate leaf trace (no user messages at all): not a conversation,
        # so we can't position any run on a turn. Surface as broken-chain with
        # an empty list.
        if _count_user_messages(leaf.trace) == 0:
            return RunChainResponse(
                chain=[], chain_broken=True, has_children=has_children
            )
        # Each run in the chain is one turn; anchor each turn to where it
        # begins in the leaf's trace, dropping any prefix that can't be
        # positioned (see _position_chain_turns).
        chain_runs, turn_starts, chain_broken = _position_chain_turns(
            chain_runs, chain_broken
        )
        chain = [
            RunChainEntry(
                run_id=r.id,
                turn_index=i + 1,
                trace_start_index=turn_starts[i],
            )
            for i, r in enumerate(chain_runs)
        ]
        return RunChainResponse(
            chain=chain,
            chain_broken=chain_broken,
            has_children=has_children,
        )

    @app.delete(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}",
        summary="Delete Run",
        tags=["Runs"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def delete_run(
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
    ):
        """Delete one run from the task's dataset."""
        task, run = task_and_run_from_id(project_id, task_id, run_id)
        # 409 not 400: the request is well formed, the resource state forbids it.
        if run.eval_source is not None:
            raise HTTPException(status_code=409, detail=EVAL_TRACE_DELETE_MESSAGE)
        # For multiturn chains, also delete ancestors whose only remaining child
        # is in our delete-set. Stop at the first ancestor that still has another
        # live child (a sibling branch) — or one an eval still needs.
        runs_to_delete = _collect_cascade_delete_runs(task, run)
        deleted_ids: list[str] = []
        try:
            for r in runs_to_delete:
                r.delete()
                deleted_ids.append(str(r.id))
        finally:
            # A failure partway still ends the sessions of the turns already gone.
            await shared_conversation_sessions().release_runs(deleted_ids)

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/runs",
        summary="List Runs",
        description=(
            "List the task's runs (its dataset items), in full. "
            "For multi-turn tasks, only leaf TaskRuns (those that are not the "
            "parent of another run via parent_task_run_id) are returned. "
            "Intermediate runs in a chain are filtered out. For single-turn "
            "tasks this is equivalent to listing every run. "
            "With exclude_eval_sets, a run that is in a named split (train, val or test) of any eval "
            "of the task is left out. The answer does not say how many runs were left out."
        ),
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, eval_data=EvalData.EXCLUDE),
    )
    async def get_runs(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        limit: Annotated[
            int | None,
            Query(
                description="Maximum number of runs to return. When set, the most recent runs (by created_at) are returned. When omitted, all runs are returned.",
                ge=1,
            ),
        ] = None,
        run_ids: Annotated[
            list[str] | None,
            Query(
                description="Only return the runs with these IDs. Repeat the parameter for each ID. IDs of intermediate runs, or IDs that match no run, are ignored. When omitted, runs are not filtered by ID.",
            ),
        ] = None,
        exclude_eval_sets: ExcludedEvalSets = None,
    ) -> list[TaskRun]:
        access.require_excluded_splits(exclude_eval_sets)

        def read() -> list[TaskRun]:
            task = task_from_id(project_id, task_id)
            runs = _runs_outside_eval_sets(task, exclude_eval_sets)
            if run_ids is not None:
                wanted_ids = set(run_ids)
                runs = [run for run in runs if run.id in wanted_ids]
            runs = sorted(runs, key=lambda r: r.created_at, reverse=True)
            if limit is not None:
                runs = runs[:limit]
            return runs

        return await to_thread_retrying_torn_read(read)

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/runs",
        summary="Create Run",
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_task_run(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        request: CreateTaskRunRequest,
    ) -> TaskRun:
        """Create a TaskRun directly without running a model."""
        task = task_from_id(project_id, task_id)

        data_source = DataSource(
            type=DataSourceType.synthetic,
            properties={
                "model_name": request.model_name,
                "model_provider": request.model_provider,
                "adapter_name": request.adapter_name,
            },
        )

        output = TaskOutput(
            output=request.output,
            source=data_source,
            rating=request.rating,
        )

        run = TaskRun(
            parent=task,
            input=request.input,
            input_source=data_source,
            output=output,
            tags=request.tags,
        )
        run.save_to_file()
        return run

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/runs_summaries",
        summary="List Run Summaries",
        description=(
            "List short summaries of the task's runs, lighter than List Runs. "
            "For multi-turn tasks, only leaf TaskRuns (those that are not the "
            "parent of another run via parent_task_run_id) are summarized. "
            "For single-turn tasks this is equivalent to summarizing every run. "
            "With exclude_eval_sets, a run that is in a named split (train, val or test) of any eval "
            "of the task is left out. The answer does not say how many runs were left out."
        ),
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, eval_data=EvalData.EXCLUDE),
    )
    async def get_runs_summary(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        exclude_eval_sets: ExcludedEvalSets = None,
    ) -> list[RunSummary]:
        access.require_excluded_splits(exclude_eval_sets)
        # A first, uncached read of a large task's runs takes seconds. Off the event
        # loop, it doesn't hold up every other request the page makes meanwhile.
        return await to_thread_retrying_torn_read(
            lambda: summarize_runs(task_from_id(project_id, task_id), exclude_eval_sets)
        )

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/runs/delete",
        summary="Delete Runs",
        tags=["Runs"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def delete_runs(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_ids: Annotated[list[str], Body(description="List of run IDs to delete.")],
    ):
        """Delete several runs from the task's dataset. Reports the ones it could not
        delete."""
        task = task_from_id(project_id, task_id)
        failed_runs: list[str] = []
        failure_reasons: list[str] = []

        def record_failure(run_id: str, reason: str) -> None:
            # Every distinct reason is kept, in first-seen order. A single "last error"
            # would report only whichever failure came last, which since eval traces
            # became undeletable can mean a mixed selection says "Run not found" about
            # runs that are on disk and merely protected.
            failed_runs.append(run_id)
            if reason and reason not in failure_reasons:
                failure_reasons.append(reason)

        # Cascade behavior matches single DELETE: sweep orphan ancestors. The
        # cumulative queued_ids set means an ancestor whose remaining children
        # are all in this batch also gets cascaded.
        queued_ids: set[str] = set()
        runs_to_delete: list[TaskRun] = []

        for run_id in run_ids:
            try:
                run = TaskRun.from_id_and_parent_path(run_id, task.path, readonly=True)
                if run is None:
                    record_failure(run_id, "Run not found")
                    continue
                if run.eval_source is not None:
                    # Reported rather than silently skipped, so a partially deleted
                    # selection says why. Collected like any other per-run failure
                    # instead of raising: the rest of the batch is still deletable.
                    record_failure(run_id, EVAL_TRACE_DELETE_MESSAGE)
                    continue
                cascade = _collect_cascade_delete_runs(task, run, queued_ids)
                for r in cascade:
                    if r.id is not None:
                        queued_ids.add(str(r.id))
                    runs_to_delete.append(r)
            except Exception as e:
                record_failure(run_id, str(e))

        deleted_ids: list[str] = []
        for r in runs_to_delete:
            try:
                r.delete()
                deleted_ids.append(str(r.id))
            except Exception as e:
                if r.id is not None:
                    record_failure(str(r.id), str(e))
        await shared_conversation_sessions().release_runs(deleted_ids)

        if failed_runs:
            raise HTTPException(
                status_code=500,
                detail={
                    "failed_runs": failed_runs,
                    "error": "; ".join(failure_reasons) or "Unknown error",
                },
            )
        return {"success": True}

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/run",
        summary="Execute Run",
        tags=["Runs"],
        openapi_extra=roles(
            agent_policy_require_approval("Run task with LLM?"),
            CHAT,
            eval_data=EvalData.ITEM,
        ),
        responses={
            # Adapter failures (e.g., LLM rate limit, a broken tool definition)
            # return ErrorWithTrace with the partial conversation trace so the UI
            # can show what happened before the error. Other 500s and 4xx
            # errors use the standard error shape.
            500: {"model": ErrorWithTrace},
        },
    )
    async def run_task(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        request: RunTaskRequest,
    ) -> TaskRun:
        """Invoke an AI model on a task and return the result. Unlike 'Create Run', this actually executes the model."""
        task = task_from_id(project_id, task_id)

        input = request.plaintext_input
        if task.input_schema() is not None:
            input = request.structured_input

        if input is None:
            raise HTTPException(status_code=400, detail=missing_run_input_text(task))

        prior_trace = None
        parent_task_run = None
        if request.parent_task_run_id is not None:
            if task.turn_mode != TurnMode.multiturn:
                raise HTTPException(
                    status_code=400,
                    detail="parent_task_run_id is only valid for multi-turn tasks.",
                )
            parent_task_run = TaskRun.from_id_and_parent_path(
                request.parent_task_run_id, task.path
            )
            if parent_task_run is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Parent run not found. ID: {request.parent_task_run_id}",
                )
            access.require_item(task, parent_task_run)
            if not parent_task_run.trace:
                raise HTTPException(
                    status_code=400,
                    detail="Parent run cannot be continued because it has no trace.",
                )
            prior_trace = parent_task_run.trace

        run_config_properties = request.run_config_properties
        skills = load_skills_for_task(task, run_config_properties)

        adapter = adapter_for_task(
            task,
            run_config_properties=run_config_properties,
            base_adapter_config=AdapterConfig(
                default_tags=request.tags,
                skills=skills,
                task_run_config_id=request.task_run_config_id,
                openenv_reset_kwargs=request.openenv_reset_kwargs,
            ),
        )

        try:
            run = await adapter.invoke(
                input,
                prior_trace=prior_trace,
                parent_task_run=parent_task_run,
            )
        except OpenEnvRunError as e:
            raise HTTPException(
                status_code=_OPENENV_RUN_ERROR_STATUS[e.kind],
                detail={"message": e.message, "code": openenv_run_error_code(e)},
            ) from e

        # The conversation may have been cascade-deleted while the model was
        # generating (invoke autosaves the new run before returning). Don't
        # resurrect a deleted conversation as an orphaned leaf: remove the
        # just-saved run and tell the caller what happened.
        if request.parent_task_run_id is not None:
            parent_still_exists = (
                TaskRun.from_id_and_parent_path(
                    request.parent_task_run_id, task.path, readonly=True
                )
                is not None
            )
            if not parent_still_exists:
                if run.path is not None:
                    run.delete()
                await shared_conversation_sessions().release_runs([str(run.id)])
                raise HTTPException(
                    status_code=409,
                    detail="The conversation was deleted while the response was being generated, so the new message was discarded.",
                )

        return run

    @app.patch(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}",
        summary="Update Run",
        tags=["Runs"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to edit run? Ensure you backup your project before allowing agentic edits."
            ),
            CHAT,
            eval_data=EvalData.ITEM,
        ),
    )
    async def update_run(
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
        run_data: Annotated[
            Dict[str, Any], Body(description="Fields to update on the run.")
        ],
    ) -> TaskRun:
        """Change fields of a run, such as its rating, tags or repaired output."""
        # eval_source hides a run from the dataset and blocks its deletion; only the eval
        # runner sets it. Checking the key also refuses `{"eval_source": null}`, which
        # deep_update treats as a clear and would bypass the delete guard. A trace orphaned
        # by deleting its eval stays on disk, invisible to the dataset and removable only
        # from the filesystem.
        if "eval_source" in run_data:
            raise HTTPException(
                status_code=400,
                detail="eval_source cannot be set by client. It marks a run as generated by an eval.",
            )

        async with update_run_lock:
            task = task_from_id(project_id, task_id)

            run = TaskRun.from_id_and_parent_path(run_id, task.path)
            if run is None:
                raise not_found_error("Run", run_id, "task's runs")

            access.require_item(task, run)
            old_run_dumped = run.model_dump()
            merged = deep_update(old_run_dumped, run_data)
            updated_run = TaskRun.model_validate(merged)
            updated_run.path = run.path
            updated_run.save_to_file()
            return updated_run

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/runs/edit_tags",
        summary="Edit Run Tags",
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def edit_tags(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_ids: Annotated[
            list[str], Body(description="The list of task run IDs to edit.")
        ],
        add_tags: Annotated[
            list[str] | None, Body(description="Tags to add to the task runs.")
        ] = None,
        remove_tags: Annotated[
            list[str] | None, Body(description="Tags to remove from the task runs.")
        ] = None,
    ):
        """Add tags to, or remove tags from, several runs at once."""
        task = task_from_id(project_id, task_id)

        # all the runs we need to tag
        run_ids_set: set[str] = set(run_ids)
        runs_found_set: set[str] = set()

        batch_size = 500
        for i in range(0, len(run_ids), batch_size):
            # release the event loop to prevent blocking other operations for too long
            await asyncio.sleep(0)

            batch_run_ids = run_ids[i : i + batch_size]
            batch_runs = TaskRun.from_ids_and_parent_path(set(batch_run_ids), task.path)
            runs_found_set.update(batch_runs.keys())

            for run in batch_runs.values():
                modified = False
                if remove_tags and any(tag in (run.tags or []) for tag in remove_tags):
                    run.tags = list(
                        set(tag for tag in (run.tags or []) if tag not in remove_tags)
                    )
                    modified = True
                if add_tags and any(tag not in (run.tags or []) for tag in add_tags):
                    run.tags = list(set((run.tags or []) + add_tags))
                    modified = True
                if modified:
                    run.save_to_file()

        # all the runs we needed to tag minus the runs we did tag
        failed_runs = list(run_ids_set - runs_found_set)
        if failed_runs:
            raise HTTPException(
                status_code=500,
                detail={
                    "failed_runs": failed_runs,
                    "error": "Runs not found",
                },
            )
        return {"success": True}

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/runs/bulk_upload",
        summary="Bulk Upload Runs",
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def bulk_upload(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        file: Annotated[
            UploadFile, File(description="The CSV file containing run data to import.")
        ],
        splits: Annotated[
            str | None,
            Form(
                description="JSON string mapping split names to numeric proportions (0-1)."
            ),
        ] = None,
    ) -> BulkUploadResponse:
        """Import runs into the task's dataset from a CSV file, as multipart form data."""
        task = task_from_id(project_id, task_id)

        # Parse splits from json form data
        splits_dict = parse_splits(splits)

        # The client-supplied filename is untrusted: it can be absolute or contain
        # "../", so it is never used as a path. We keep only its base name, to
        # report back and record as the dataset name, and write the bytes to a
        # server-named file in a private temporary directory.
        file_name = upload_display_name(file.filename)
        content = await file.read()

        # ignore_cleanup_errors: on Windows another process (an antivirus scanner,
        # say) can briefly hold the file. A failed cleanup must not turn an import
        # that already saved its runs into an error, which would invite a re-upload
        # and duplicate runs.
        with tempfile.TemporaryDirectory(
            prefix="kiln_bulk_upload_", ignore_cleanup_errors=True
        ) as tmp_dir:
            file_path = os.path.join(tmp_dir, "upload.csv")
            with open(file_path, "xb") as f:
                f.write(content)

            try:
                importer = DatasetFileImporter(
                    task,
                    ImportConfig(
                        dataset_type=DatasetImportFormat.CSV,
                        dataset_path=file_path,
                        dataset_name=file_name,
                        tag_splits=splits_dict,
                    ),
                )
                import_result = importer.create_runs_from_file()
            except KilnInvalidImportFormat as e:
                logger.error(
                    f"Invalid import format in {file_name}: {e!s}",
                    exc_info=True,
                )
                raise HTTPException(
                    status_code=422,
                    detail=str(e),
                )

        return BulkUploadResponse(
            success=True,
            filename=file_name,
            imported_count=import_result.imported_run_count,
            imported_conversation_count=import_result.imported_conversation_count,
        )

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/tags",
        summary="List Run Tags",
        description=(
            "Count the task's runs for each tag. "
            "Counts only include tags from leaf TaskRuns. For multi-turn tasks, "
            "tags attached to intermediate runs in a chain are not included."
        ),
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_tags(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
    ) -> dict[str, int]:
        # A first, uncached read of a large task's runs takes seconds. Off the event
        # loop, it doesn't hold up every other request the page makes meanwhile.
        return await to_thread_retrying_torn_read(
            lambda: count_run_tags(task_from_id(project_id, task_id))
        )


def summarize_runs(
    task: Task, exclude_eval_sets: list[EvalSplitName] | None = None
) -> list[RunSummary]:
    """A summary of each of the task's dataset runs. Leaf runs only, as task.runs() returns them."""
    return [
        RunSummary.from_run(run)
        for run in _runs_outside_eval_sets(task, exclude_eval_sets)
    ]


def count_run_tags(task: Task) -> dict[str, int]:
    """How many of the task's dataset runs carry each tag. Leaf runs only, as task.runs() returns them."""
    tags_count: dict[str, int] = {}
    for run in task.runs(readonly=True):
        for tag in run.tags:
            tags_count[tag] = tags_count.get(tag, 0) + 1
    return tags_count


def model_provider_from_string(provider: str) -> ModelProviderName:
    if not provider or provider not in ModelProviderName.__members__:
        raise ValueError(f"Unsupported provider: {provider}")
    return ModelProviderName(provider)


def parse_splits(splits: str | None) -> Dict[str, float] | None:
    # Parse splits from form data
    if not splits:
        return None
    try:
        splits_dict = json.loads(splits)
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=422,
            detail="Invalid splits format. Must be a valid JSON object with string keys and float values.",
        )

    if (
        not isinstance(splits_dict, dict)
        or not all(isinstance(k, str) for k in splits_dict.keys())
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool)
            for v in splits_dict.values()
        )
        or not all(0 <= float(v) <= 1 for v in splits_dict.values())
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid splits format. Must be a valid JSON object with string keys and float values.",
        )

    return splits_dict

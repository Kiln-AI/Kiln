"""Execute the build workflows that need the trusted run's policy or train set."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kiln_ai.utils.usage import MessageUsage

from pydantic import BaseModel

from kiln_harness_tuner import native_lever_models as m
from kiln_harness_tuner.kiln import KilnClient, KilnError
from kiln_harness_tuner.model_policy import load_policy
from kiln_harness_tuner.native_levers import BuildState, BuildWorkflows, LeverError
from kiln_harness_tuner.python_tools import build_python_tool
from kiln_harness_tuner.restrictions import load_tool_lock
from kiln_harness_tuner.schemas import TargetBlock
from kiln_harness_tuner.trainset import FILE_NAME, TrainSet, TrainSetError

BUILD_WORKFLOWS = (
    "retrieval_parts",
    "build_retrieval",
    "retry_index",
    "archive_retrieval",
    "build_sub_agent",
    "build_python_tool",
    "preview_transform",
)


# A model-authored Python tool runs with the local account's file and network
# access. It can read held-out items from the project folder or call Kiln with
# no role, and its sample output returns to the agent. So the owner must opt in
# (`--allow-authored-python-tools`), and the run then has no split isolation.
PYTHON_TOOLS_REFUSED = (
    "This run does not allow model-authored Python tools. The owner can allow them"
    " with --allow-authored-python-tools. Use another lever."
)


def allowed_workflows(job: str, *, python_tools: bool = False) -> tuple[str, ...]:
    if job == "create_experiment_rc":
        found = BUILD_WORKFLOWS
    elif job == "probe":
        found = ("retrieval_parts", "preview_transform", "build_python_tool")
    elif job in {"batch_plan", "analyze_experiment_results"}:
        found = ("retrieval_parts",)
    else:
        found = ()
    if python_tools:
        return found
    return tuple(w for w in found if w != "build_python_tool")


async def apply_workflow(
    job: str,
    tools: BuildWorkflows,
    req: m.WorkflowRequest,
    book_usage: Callable[[MessageUsage], None] | None = None,
    *,
    python_tools: bool = False,
) -> BaseModel:
    if req.workflow not in allowed_workflows(job, python_tools=python_tools):
        raise LeverError(f"{job} cannot request {req.workflow}")
    args = req.arguments
    match req.workflow:
        case "retrieval_parts":
            return await tools.list_rag_parts(m.NoArgs.model_validate(args))
        case "build_retrieval":
            return await tools.create_rag_config(m.RagConfigCreate.model_validate(args))
        case "retry_index":
            return await tools.index_rag_config(m.ById.model_validate(args))
        case "archive_retrieval":
            return await tools.archive_rag_config(m.Archive.model_validate(args))
        case "build_sub_agent":
            return await tools.create_sub_agent(m.SubAgentCreate.model_validate(args))
        case "build_python_tool":
            result = await build_python_tool(
                m.PythonToolBuild.model_validate(args),
                project_path=tools.s.project_path,
                project_id=tools.s.project_id,
                task_id=tools.s.task_id,
                run_id=tools.s.run_dir.name,
                lock=tools.s.tool_lock,
                call=tools.call,
                before_sample=tools.before_write,
                book_usage=book_usage,
            )
            tools.s.record(result.tool_id, "code_tool", "")
            return result
        case "preview_transform":
            return await tools.validate_input_transform(
                m.InputTransformValidate.model_validate(args)
            )


class RunWorkflows:
    """Share one mutation lock across the parallel CLI jobs of this run."""

    def __init__(self, *, allow_python_tools: bool = False) -> None:
        self._lock = asyncio.Lock()
        self.book_sample_usage: Callable[[MessageUsage], None] | None = None
        self.allow_python_tools = allow_python_tools

    def allowed(self, job: str) -> tuple[str, ...]:
        return allowed_workflows(job, python_tools=self.allow_python_tools)

    def refusal(self, job: str, workflow: str) -> str:
        if workflow == "build_python_tool" and workflow in allowed_workflows(
            job, python_tools=True
        ):
            return PYTHON_TOOLS_REFUSED
        return f"{job} cannot request {workflow}."

    async def execute(
        self,
        job: str,
        label: str,
        target: TargetBlock,
        run_dir: Path,
        req: m.WorkflowRequest,
    ) -> str:
        if req.workflow not in self.allowed(job):
            raise LeverError(self.refusal(job, req.workflow))
        try:
            if req.workflow == "build_python_tool" and not target.is_local_origin:
                raise LeverError("New Python tools require local Kiln.")
            lock = load_tool_lock(run_dir)
            if lock.broken:
                raise LeverError("The run's tool locks cannot be read.")
            state = BuildState(
                target.project_id,
                target.task_id,
                TrainSet.load(run_dir / FILE_NAME),
                run_dir,
                Path(target.project_path),
                load_policy(run_dir),
                lock,
            )
            async with KilnClient(target.kiln_host) as client:
                tools = BuildWorkflows(client.call, state)
                if req.workflow in {"preview_transform", "retrieval_parts"}:
                    return (await apply_workflow(job, tools, req)).model_dump_json()
                async with self._lock:
                    if req.workflow in {"archive_retrieval", "retry_index"}:
                        return (await apply_workflow(job, tools, req)).model_dump_json()
                    # A CLI retry may request the same write after Kiln has already
                    # created some or all of its objects.
                    content = json.dumps(
                        [label, req.model_dump(mode="json")], sort_keys=True
                    )
                    digest = hashlib.sha256(content.encode()).hexdigest()
                    folder = run_dir / "build_workflows"
                    folder.mkdir(exist_ok=True)
                    receipt = folder / f"{digest}.json"
                    if receipt.exists():
                        value = receipt.read_text()
                        if not value:
                            raise LeverError(
                                "This creation is incomplete. Check this run's created objects before retrying."
                            )
                        return value
                    started = False

                    def before_write() -> None:
                        nonlocal started
                        if not started:
                            receipt.touch(exist_ok=False)
                            started = True

                    tools = BuildWorkflows(client.call, state, before_write)
                    try:
                        result = await apply_workflow(
                            job,
                            tools,
                            req,
                            self.book_sample_usage,
                            python_tools=self.allow_python_tools,
                        )
                    except (ValueError, KilnError, OSError) as exc:
                        if started:
                            temp = receipt.with_suffix(".tmp")
                            temp.write_text(json.dumps({"error": str(exc)}))
                            temp.replace(receipt)
                        raise
                    result_json = result.model_dump_json()
                    temp = receipt.with_suffix(".tmp")
                    temp.write_text(result_json)
                    temp.replace(receipt)
                    return result_json
        except (ValueError, TrainSetError, KilnError, OSError) as exc:
            return json.dumps({"error": str(exc)[:2000]})

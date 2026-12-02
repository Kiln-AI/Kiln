"""Inherited run policy, retrieval checks and evidence access for a bound job."""

import asyncio
from dataclasses import dataclass
from typing import Any

from kiln_ai.adapters.prompt_builders import BasePromptBuilder
from kiln_ai.datamodel import Project
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.tool_id import (
    MCP_LOCAL_TOOL_ID_PREFIX,
    MCP_REMOTE_TOOL_ID_PREFIX,
)
from kiln_server.access.eval_access import EvalAccess
from kiln_server.access.retrieval import RetrievalSources, checked_retrieval_corpus
from kiln_server.access.roles import ROLES
from kiln_server.access.withheld import WithheldItems

from app.desktop.studio_server.services.tuner_job_prompts import JobPromptExamples
from kiln_harness_tuner.gateway import ops
from kiln_harness_tuner.job_connection import JOB_PROFILES, JobRegistration, JobScope
from kiln_harness_tuner.kiln import KilnError
from kiln_harness_tuner.sub_agents import _trace_of


def _tool_free_turn(row: dict[str, Any]) -> bool:
    trace = _trace_of(row)
    if not trace or not all(
        isinstance(message, dict)
        and message.get("role") in {"user", "assistant", "developer", "system"}
        and not message.get("tool_calls")
        and not message.get("function_call")
        for message in trace
    ):
        return False
    return any(message["role"] == "assistant" for message in trace)


@dataclass
class CorpusSources:
    extractor_config_id: str
    tags: list[str] | None


class JobEvalAccess(EvalAccess):
    def __init__(self, registration: JobRegistration, examples: JobPromptExamples):
        super().__init__(ROLES[JOB_PROFILES[registration.job]])
        self.registration = registration
        self.examples = examples

    def constrain_prompt(
        self, prompt_id: str, builder: BasePromptBuilder, *, for_subject: bool
    ) -> None:
        self.examples.constrain_prompt(prompt_id, builder, for_subject=for_subject)

    async def require_safe_retrieval(
        self, project: Project, rag_config: RagConfig
    ) -> None:
        if (
            project.id != self.registration.project_id
            or project.path is None
            or project.path.resolve().parent != self.registration.project_path
        ):
            raise ValueError(
                "The subject retrieval project is outside the job assignment."
            )
        await super().require_safe_retrieval(project, rag_config)


class JobGateway(ops.Gateway):
    """Apply Kiln's current project-wide corpus guard during compound operations."""

    def __init__(
        self,
        call: ops.Call,
        state: ops.State,
        scope: JobScope,
        examples: JobPromptExamples,
    ):
        super().__init__(call, state)
        self.scope = scope
        self.examples = examples

    async def _baseline_tool_ids(self) -> tuple[str | None, set[str]]:
        if not self.scope.baseline_config_id:
            return await super()._baseline_tool_ids()
        baseline_id = self.scope.baseline_config_id
        for row in await self._run_configs():
            if str(row.get("id")) == baseline_id:
                return baseline_id, set(
                    ops._rc_tool_ids(row.get("run_config_properties") or {})
                )
        raise ops.GatewayError("Cannot find the baseline supplied with this job.")

    async def _inherit(self, body: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        carried, parent = await super()._inherit(body)
        if self.s.role == "probe":
            props = body["run_config_properties"]
            for field in (
                "model_name",
                "model_provider_name",
                "thinking_level",
                "temperature",
                "top_p",
            ):
                default = KilnAgentRunConfigProperties.model_fields[field].default
                if props.get(field, default) != parent.get(field, default):
                    raise ops.GatewayError(
                        f"A probe must keep its assigned parent's {field}."
                    )
        return carried, parent

    async def require_historical_evidence(
        self,
        run_config_id: str | None,
        rows: list[dict[str, Any]],
        *,
        execution_checked: bool = False,
    ) -> None:
        """Old subject traces predate this job's per-hit check, including nested tool calls."""
        if not rows:
            return
        props = None
        if run_config_id:
            row = next(
                (
                    r
                    for r in await self._run_configs()
                    if str(r.get("id")) == run_config_id
                ),
                None,
            )
            props = (row or {}).get("run_config_properties")
        if isinstance(props, dict) and isinstance(
            prompt_id := props.get("prompt_id"), str
        ):
            try:
                await asyncio.to_thread(
                    self.examples.require_historical_prompt, prompt_id
                )
            except Exception:
                raise ops.GatewayError(
                    "The stored subject prompt cannot be verified for this job."
                ) from None
        if execution_checked and isinstance(props, dict):
            return
        # Saved Kiln-agent configs can be renamed, but their tool IDs cannot be
        # edited. A task tool or an external MCP server behind such an ID can be
        # repointed. Its current target cannot identify the historical target.
        if isinstance(props, dict) and props.get("type", "kiln_agent") == "kiln_agent":
            # The direct MCP adapter also records a user/assistant-only trace,
            # despite running a tool. This inference requires a Kiln-agent config.
            if all(_tool_free_turn(row) for row in rows):
                return
            pending = ops._rc_tool_ids(props)
            seen: set[str] = set()
            while pending:
                tool_id = pending.pop()
                if tool_id.startswith(
                    (
                        ops.RAG_TOOL_PREFIX,
                        ops.KILN_TASK_TOOL_PREFIX,
                        MCP_LOCAL_TOOL_ID_PREFIX,
                        MCP_REMOTE_TOOL_ID_PREFIX,
                    )
                ):
                    break
                if tool_id in seen or not tool_id.startswith(ops.CODE_TOOL_PREFIX):
                    continue
                seen.add(tool_id)
                # A code tool's allowlist is immutable; its references can still
                # include a mutable task or MCP server, directly or transitively.
                rid = tool_id.removeprefix(ops.CODE_TOOL_PREFIX)
                try:
                    tool = await self.call("GET", f"{self.s.project}/code_tools/{rid}")
                except KilnError:
                    break
                if not isinstance(tool, dict) or not isinstance(
                    tool.get("tool_allowlist"), list
                ):
                    break
                pending.extend(tool["tool_allowlist"])
            else:
                return

        def has_heldout() -> bool:
            if self.s.project_path is None:
                raise ValueError("Missing project.")
            project = Project.load_from_file(
                self.s.project_path / "project.kiln", readonly=True
            )
            splits = ROLES[JOB_PROFILES[self.s.role]].withheld_item_splits
            for task in project.tasks(readonly=True):
                withheld = WithheldItems.for_task(task, splits)
                if withheld.runs or withheld.inputs:
                    return True
            return False

        if self.examples.frozen.task_runs and (
            self.scope.evals is not None
            or self.scope.items is not None
            or "get_train_expected" not in ops.ROLE_OPS[self.s.role]
        ):
            raise ops.GatewayError(
                "This stored tool result lacks verified prompt examples for the job assignment."
            )

        try:
            heldout = await asyncio.to_thread(has_heldout)
        except Exception:
            raise ops.GatewayError(
                "Cannot verify the source of historical retrieval evidence."
            ) from None
        if heldout:
            raise ops.GatewayError(
                "This stored tool result lacks a job-checked retrieval receipt."
            )

    async def _train_rows(
        self, eval_id: str, run_config_id: str, item_ids: set[str] | None = None
    ) -> tuple[dict[str, Any], str, list[tuple[str, dict[str, Any]]], int]:
        eval_def, config_id, rows, dropped = await super()._train_rows(
            eval_id, run_config_id, item_ids
        )
        await self.require_historical_evidence(run_config_id, [row for _, row in rows])
        return eval_def, config_id, rows, dropped

    async def require_corpus(self, sources: RetrievalSources) -> None:
        def check() -> None:
            if self.s.project_path is None:
                raise ValueError("Missing project.")
            project = Project.load_from_file(
                self.s.project_path / "project.kiln", readonly=True
            )
            if project.id != self.s.project_id:
                raise ValueError("Wrong project.")
            splits = ROLES[JOB_PROFILES[self.s.role]].withheld_item_splits
            checked_retrieval_corpus(project, sources, splits)

        try:
            await asyncio.to_thread(check)
        except Exception:
            raise ops.GatewayError(
                "Cannot verify these documents against held-out inputs."
            ) from None

    async def _rag_documents_block(self, rag_id: str, row: Any) -> str | None:
        if not isinstance(row, dict):
            raise ops.GatewayError("Cannot verify this RAG configuration.")
        extractor = row.get("extractor_config") or {}
        extractor_id = row.get("extractor_config_id") or extractor.get("id")
        if not extractor_id:
            raise ops.GatewayError("Cannot verify this RAG extractor.")
        await self.require_corpus(CorpusSources(str(extractor_id), row.get("tags")))
        return await super()._rag_documents_block(rag_id, row)

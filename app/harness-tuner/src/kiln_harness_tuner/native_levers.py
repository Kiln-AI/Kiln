"""Run-scoped retrieval, sub-agent and input-transform operations for the trusted loop."""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from kiln_ai.adapters.rag.checked_inputs import CheckedExtraction, CheckedIndexInputs

from kiln_harness_tuner import native_lever_models as m
from kiln_harness_tuner import output_modes, rag_lever
from kiln_harness_tuner.input_transform import (
    MULTI_TURN_REFUSAL,
    RENDER_FAILURES_SHOWN,
    TRANSFORM_KEY,
    MultiTurnTransformError,
    RenderReport,
    render_on_inputs,
    transform_of,
    transform_problem,
)
from kiln_harness_tuner.job_drives import (
    MULTI_TURN_MODE,
)
from kiln_harness_tuner.kiln import (
    KilnAPIError,
    KilnError,
    KilnTransportError,
)
from kiln_harness_tuner.kiln_names import kiln_name
from kiln_harness_tuner.model_policy import ModelPolicy
from kiln_harness_tuner.rag_lever import RAG_TOOL_PREFIX
from kiln_harness_tuner.restrictions import (
    ToolLock,
)
from kiln_harness_tuner.sub_agents import (
    CREATED_FILE,
    KILN_TASK_TOOL_PREFIX,
    SUB_AGENT_RUN_CONFIG_KIND,
    SUB_AGENT_TASK_KIND,
    SUB_AGENT_TOOL_KIND,
    Call,
    created_sub_agents,
    prompt_reads_runs,
    reachable_tool_paths,
    read_sub_agent,
    sub_agent_tool_ids,
    tool_ids_of,
    verified_tool_ids,
)
from kiln_harness_tuner.trainset import TrainSet, TrainSetError

if TYPE_CHECKING:
    from kiln_harness_tuner.orchestrator import Ctx

MEMORY_TOOL_PREFIX = "kiln_tool::memory::"


KILN_API_TOOL_NAME = "call_kiln_api"


def _text(value: Any, limit: int = 2000) -> str | None:
    return None if value is None else str(value)[:limit]


def _rows(response: Any, key: str | None = None) -> list[dict[str, Any]]:
    if isinstance(response, dict) and key is not None:
        response = response.get(key)
    return [r for r in response or [] if isinstance(r, dict)]


def _state_tool(tool_id: str) -> bool:
    """True for a tool that reads or writes Kiln's own state."""
    return (
        tool_id.startswith(MEMORY_TOOL_PREFIX)
        or tool_id.rsplit("::", 1)[-1] == KILN_API_TOOL_NAME
    )


def _rag_part(value: Any) -> m.RagPart | None:
    if not isinstance(value, dict):
        return None
    props = value.get("properties")
    props = props if isinstance(props, dict) else {}
    return m.project(m.RagPart, value, properties=props)


def _rag_view(row: dict[str, Any]) -> m.RagConfigView:
    return m.project(
        m.RagConfigView,
        row,
        extractor=_rag_part(row.get("extractor_config")),
        chunker=_rag_part(row.get("chunker_config")),
        embedding=_rag_part(row.get("embedding_config")),
        vector_store=_rag_part(row.get("vector_store_config")),
        reranker=_rag_part(row.get("reranker_config")),
    )


class LeverError(ValueError):
    pass


@dataclass
class BuildState:
    project_id: str
    task_id: str
    train: TrainSet
    run_dir: Path
    project_path: Path
    policy: ModelPolicy | None
    tool_lock: ToolLock
    created: dict[str, tuple[str, str, str]] = field(default_factory=dict)

    @property
    def base(self) -> str:
        return f"/api/projects/{self.project_id}/tasks/{self.task_id}"

    @property
    def project(self) -> str:
        return f"/api/projects/{self.project_id}"

    def load_created(self) -> None:
        path = self.run_dir / CREATED_FILE
        if not path.exists():
            return
        for line in path.read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("id"):
                self.created[str(row["id"])] = (
                    str(row.get("kind")),
                    str(row.get("split")),
                    str(row.get("eval_id") or ""),
                )

    def record(self, record_id: str, kind: str, split: str, eval_id: str = "") -> None:
        self.created[record_id] = (kind, split, eval_id)
        path = self.run_dir / CREATED_FILE
        line = json.dumps(
            {"id": record_id, "kind": kind, "split": split, "eval_id": eval_id}
        )
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (line + "\n").encode())
        finally:
            os.close(fd)


class BuildWorkflows:
    def __init__(
        self,
        call: Call,
        state: BuildState,
        before_write: Callable[[], None] | None = None,
    ):
        self.before_write = before_write
        self.call = call
        self.s = state

    async def get_rag_config(self, req: m.ById) -> m.RagConfigView:
        rag_id = req.id.removeprefix(RAG_TOOL_PREFIX)
        row = await self.call("GET", f"{self.s.project}/rag_configs/{rag_id}")
        return _rag_view(row if isinstance(row, dict) else {})

    def _own_rag_configs(self) -> list[str]:
        """The ids of the RAG configs this run created, from the registry
        that every session of the run shares."""
        self.s.load_created()
        prefix = f"{rag_lever.RAG_CONFIG_KIND}:"
        return [
            key.removeprefix(prefix)
            for key, (kind, _split, _e) in self.s.created.items()
            if kind == rag_lever.RAG_CONFIG_KIND
        ]

    async def _rag_models(
        self, path: str, role: str, in_use: dict[str, set[tuple[str, str]]]
    ) -> list[m.RagModelOption]:
        """The embedding or reranker models Kiln offers, each with the
        model rule's answer for a new RAG config of this run."""
        options: list[m.RagModelOption] = []
        for entry in _rows(await self.call("GET", path)):
            provider = str(entry.get("provider_id") or "")
            for model in _rows(entry.get("models")):
                refusal = rag_lever.model_refusal(
                    self.s.policy, in_use, role, provider, str(model.get("id") or "")
                )
                options.append(
                    m.project(
                        m.RagModelOption,
                        model,
                        model_provider_name=provider,
                        model_name=str(model.get("id") or ""),
                        allowed=refusal is None,
                        note=refusal,
                    )
                )
        return options

    async def list_rag_parts(self, req: m.NoArgs) -> m.RagParts:
        """What a new RAG config can be made from: the project's extractor,
        chunker, embedding, vector store and reranker configs, the embedding
        and reranker models Kiln offers with the model rule's answer for
        each, the library's tags, and the limits of `create_rag_config`."""
        project = self.s.project
        (
            extractors,
            chunkers,
            embeddings,
            stores,
            rerankers,
            rag_rows,
        ) = await asyncio.gather(
            *(
                self.call("GET", f"{project}/{name}")
                for name in (
                    "extractor_configs",
                    "chunker_configs",
                    "embedding_configs",
                    "vector_store_configs",
                    "reranker_configs",
                    "rag_configs",
                )
            )
        )
        own = await asyncio.to_thread(self._own_rag_configs)
        rag_rows = _rows(rag_rows)
        in_use = rag_lever.in_use_pairs(rag_rows, own)
        extractor_ids = {
            str(row["id"])
            for row in _rows(extractors)
            if row.get("id") and not row.get("is_archived")
        }
        tags, extraction_counts = await asyncio.to_thread(
            rag_lever.library_inventory, self.s.project_path, extractor_ids
        )

        def options(rows: Any, part: str, kind: str | None) -> list[m.RagPartOption]:
            out = []
            for row in _rows(rows):
                if row.get("is_archived") is True:
                    continue
                part_id = str(row.get("id") or "")
                props = row.get("properties")
                extracted = allowed = note = None
                if part == "extractor":
                    extracted = extraction_counts.get(part_id, 0)
                    pair = rag_lever._pair(row)
                    note = pair and rag_lever.model_refusal(
                        self.s.policy, in_use, "extractor", *pair
                    )
                    allowed = not note
                out.append(
                    m.project(
                        m.RagPartOption,
                        row,
                        properties=props if isinstance(props, dict) else {},
                        used_by=[
                            str(r.get("id"))
                            for r in rag_rows
                            if str((r.get(f"{part}_config") or {}).get("id")) == part_id
                        ],
                        created_by_this_run=kind is not None
                        and f"{kind}:{part_id}" in self.s.created,
                        extracted_documents=extracted,
                        allowed=allowed,
                        note=note or None,
                    )
                )
            return out

        kinds = rag_lever.PART_KINDS
        return m.RagParts(
            documents=tags.get("", 0),
            document_tags={t: n for t, n in sorted(tags.items()) if t},
            extractors=options(extractors, "extractor", None),
            chunkers=options(chunkers, "chunker", kinds["chunker"]),
            embeddings=options(embeddings, "embedding", kinds["embedding"]),
            vector_stores=options(stores, "vector_store", kinds["search"]),
            rerankers=options(rerankers, "reranker", kinds["reranker"]),
            embedding_models=await self._rag_models(
                "/api/available_embedding_models", "embedding", in_use
            ),
            reranker_models=await self._rag_models(
                "/api/available_reranker_models", "reranker", in_use
            ),
            created_this_run=len(own),
            max_created_per_run=rag_lever.MAX_CREATED_PER_RUN,
            index_max_bytes=rag_lever.INDEX_MAX_BYTES,
            note=(
                "create_rag_config takes an extractor config of this list and"
                " never starts an extraction: it indexes only documents that"
                " the extractor has extracted. A model with allowed=false is"
                " refused."
            ),
        )

    def _policy_check(self, props: dict[str, Any], *, sub_agent: bool = False) -> None:
        if props.get("type", "kiln_agent") != "kiln_agent":
            raise LeverError("only kiln_agent run configs can be created here")
        if self.s.policy is not None:
            refusal = self.s.policy.refusal(
                props.get("model_provider_name"),
                props.get("model_name"),
                sub_agent=sub_agent,
            )
            if refusal is not None:
                raise LeverError(refusal)

    async def _template_check(self, template: str) -> tuple[bool, str | None]:
        """Kiln's compile check of a Jinja template: (valid, the error)."""
        row = await self.call(
            "POST",
            "/api/validate_input_transform_template",
            body={"template": template},
        )
        row = row if isinstance(row, dict) else {}
        return row.get("valid") is True, _text(row.get("error"), 1000)

    def _render_on_train(
        self, template: str, sample_id: str | None = None
    ) -> RenderReport:
        """The template rendered on every train input on disk that one call
        can drive (`input_transform.render_on_inputs`)."""
        from kiln_harness_tuner.probes import input_from_doc
        from kiln_harness_tuner.trainset import eligible_records

        inputs: dict[tuple[str, str], Any] = {}
        for record in eligible_records(
            self.s.project_path, self.s.task_id, self.s.train
        ):
            row = record.doc
            if record.source == "task_run":
                if isinstance(row.get("input"), str):
                    inputs[record.source, record.id] = row["input"]
            elif (inp := input_from_doc(row)) is not None and not inp.multi_turn:
                inputs[record.source, record.id] = (
                    inp.structured if inp.structured is not None else inp.plaintext
                )
        duplicates = {
            item_id
            for source, item_id in inputs
            if source == "eval_input" and ("task_run", item_id) in inputs
        }
        if sample_id in duplicates:
            raise LeverError(
                f"Choose eval_input:{sample_id} or task_run:{sample_id} for this train item."
            )
        named = {
            (f"{source}:{item_id}" if item_id in duplicates else item_id): value
            for (source, item_id), value in inputs.items()
        }
        if sample_id is not None and sample_id not in named:
            raise LeverError(f"{sample_id} is not a train item this run can read")
        return render_on_inputs(template, named, sample_id)

    async def _multi_turn_for_transform(self) -> bool:
        """Is the task multi-turn? Read for the input transform rules, which
        fail closed: a task that cannot be read refuses, so a multi-turn
        task never gets a new template on a read error."""
        try:
            task = await self.call("GET", self.s.base)
        except KilnError as exc:
            raise LeverError(
                f"the task could not be read to check its turn mode ({exc}); try again"
            ) from exc
        if not isinstance(task, dict):
            raise LeverError("Kiln did not return a task to verify its turn mode")
        return task.get("turn_mode") == MULTI_TURN_MODE

    async def validate_input_transform(
        self, req: m.InputTransformValidate
    ) -> m.InputTransformValidation:
        """Does Kiln compile the template, does the lever apply to this
        task, and does the template render on every train input? No run
        config is made, and no model is called."""
        problem = transform_problem({"type": "jinja", "template": req.template})
        if problem is not None:
            raise LeverError(problem)
        try:
            valid, error = await self._template_check(req.template)
        except KilnError as exc:
            raise LeverError(
                f"Kiln could not check the template: {exc}. The Kiln server"
                " needs the route POST /api/validate_input_transform_template."
            ) from exc
        applies = not await self._multi_turn_for_transform()
        notes = [] if applies else [f"{MULTI_TURN_REFUSAL}."]
        report = RenderReport()
        if valid and applies:
            report = await asyncio.to_thread(
                self._render_on_train, req.template, req.item_id
            )
            if report.note:
                notes.append(report.note)
        return m.InputTransformValidation(
            valid=valid,
            error=None if valid else error,
            applies=applies,
            train_items_rendered=report.checked,
            render_failure_count=len(report.failures),
            render_failures=[
                m.RenderFailure(item_id=item_id, error=error)
                for item_id, error in report.failures[:RENDER_FAILURES_SHOWN]
            ],
            sample_item_id=report.sample[0] if report.sample else None,
            sample=report.sample[1] if report.sample else None,
            note=" ".join(notes) or None,
        )

    async def _read(self, path: str) -> Any:
        """A GET whose failure must not stop a write: None then."""
        try:
            return await self.call("GET", path)
        except (KilnError, LeverError):
            return None

    async def create_sub_agent(self, req: m.SubAgentCreate) -> m.SubAgentCreated:
        """A new sub-agent of the subject task: a new single-turn task in
        the same project, ONE run config on it, and the `kiln_task::` tool
        that calls the task with that run config. Nothing existing changes:
        the subject task gets the tool only when a new run config attaches
        its id.

        Every check runs before the first write. The sub-agent's model is
        held to the model policy, as the subject's is. Its run config
        cannot attach another sub-agent, or a tool that reaches Kiln's own
        state at any depth, or set an
        input transform, and it follows the output-mode rules
        (`_sub_agent_mode`). It takes nothing from a parent run config: the
        carry of `create_run_config` (`_inherit`) is not used here.

        The three records go in the run's registry (`gateway_created.jsonl`)
        the moment each exists, so a create that fails half-way still names
        what it left."""
        props = dict(req.run_config_properties)
        props.setdefault("type", "kiln_agent")
        props.setdefault("prompt_id", "simple_prompt_builder")
        self._policy_check(props, sub_agent=True)
        if prompt_reads_runs(props.get("prompt_id")):
            # Few-shot and repair prompts are built from the new task's
            # stored runs. The loop does not split them, and a drive of a
            # held-out item through the run endpoint saves one there.
            raise LeverError(
                f"a sub-agent's prompt cannot be the generator"
                f" {props['prompt_id']!r}: it builds its text from the task's"
                " stored runs. Put the instructions in `instruction`"
            )
        if transform_of(props) is not None:
            # Code checks a template on the subject task's train inputs. A
            # sub-agent's input is the arguments of a tool call, which no
            # train item holds, so a template here would reach Kiln
            # unchecked.
            raise LeverError(
                f"a sub-agent's run config cannot set {TRANSFORM_KEY}: code"
                " checks a template only on the subject task's train inputs."
                " Leave it out, and put the input's form in `input_json_schema`"
            )
        retrieval_ids = await _check_subagent_tools(
            self.call,
            self.s.project_id,
            self.s.task_id,
            self.s.project_path,
            self.s.run_dir,
            props,
            self.s.tool_lock,
        )
        notes = await self._sub_agent_mode(props, req.output_json_schema is not None)
        run = self.s.run_dir.name
        note = (
            f"Sub-agent of task {self.s.task_id}, called through the tool"
            f" {req.tool_name}. Created by Kiln Harness Tuner ({run})."
        )
        task_body: dict[str, Any] = {
            "name": req.name,
            "description": f"{req.description.strip()}\n\n{note}"
            if req.description and req.description.strip()
            else note,
            "instruction": req.instruction,
            "turn_mode": "single_turn",
        }
        if req.thinking_instruction:
            task_body["thinking_instruction"] = req.thinking_instruction
        # Kiln stores a task's schemas as JSON text.
        if req.input_json_schema is not None:
            task_body["input_json_schema"] = json.dumps(req.input_json_schema)
        if req.output_json_schema is not None:
            task_body["output_json_schema"] = json.dumps(req.output_json_schema)
        if self.before_write:
            self.before_write()
        task = await self.call("POST", f"{self.s.project}/tasks", body=task_body)
        task_id = str((task if isinstance(task, dict) else {}).get("id") or "")
        if not task_id:
            raise LeverError("the sub-agent's task was not created (no id returned)")
        self.s.record(f"{SUB_AGENT_TASK_KIND}:{task_id}", SUB_AGENT_TASK_KIND, "meta")
        made = f"the sub-agent's task {task_id} exists"
        rc_body: dict[str, Any] = {
            "name": req.name,
            "description": note,
            "run_config_properties": props,
        }
        if req.provenance is not None:
            rc_body["provenance"] = req.provenance
        try:
            rc = await self.call(
                "POST", f"{self.s.project}/tasks/{task_id}/run_configs", body=rc_body
            )
        except KilnAPIError as exc:
            raise LeverError(
                f"{made}, but its run config was refused: {exc.body!r}"[:1500]
            ) from exc
        rc = rc if isinstance(rc, dict) else {}
        rc_id = str(rc.get("id") or "")
        if not rc_id:
            raise LeverError(f"{made}, but its run config was not created")
        self.s.record(
            f"{SUB_AGENT_RUN_CONFIG_KIND}:{rc_id}",
            SUB_AGENT_RUN_CONFIG_KIND,
            "meta",
            task_id,
        )
        for rag_id in retrieval_ids:
            self.s.record(
                f"sub_agent_rag:{rc_id}:{rag_id}", "sub_agent_rag", "meta", rc_id
            )
        try:
            server = await self.call(
                "POST",
                f"{self.s.project}/kiln_task_tool",
                body={
                    "name": req.tool_name,
                    "description": req.tool_description,
                    "task_id": task_id,
                    "run_config_id": rc_id,
                    "is_archived": False,
                },
            )
        except KilnAPIError as exc:
            raise LeverError(
                f"{made} with the run config {rc_id}, but the tool was refused:"
                f" {exc.body!r}"[:1500]
            ) from exc
        server_id = str((server if isinstance(server, dict) else {}).get("id") or "")
        if not server_id:
            raise LeverError(
                f"{made} with the run config {rc_id}, but the tool was not created"
            )
        self.s.record(
            f"{SUB_AGENT_TOOL_KIND}:{server_id}", SUB_AGENT_TOOL_KIND, "meta", task_id
        )
        stored = rc.get("run_config_properties")
        stored = stored if isinstance(stored, dict) else props
        return m.SubAgentCreated(
            tool_id=f"{KILN_TASK_TOOL_PREFIX}{server_id}",
            tool_name=req.tool_name,
            tool_description=req.tool_description,
            task_id=task_id,
            run_config_id=rc_id,
            model_name=stored.get("model_name"),
            model_provider_name=stored.get("model_provider_name"),
            note=" ".join(
                [
                    *notes,
                    "Attach tool_id in tools_config.tools of a new run config"
                    " of the subject task. The tool pins this run config: a"
                    " change to the sub-agent is a new sub-agent.",
                ]
            ),
        )

    async def _sub_agent_mode(
        self, props: dict[str, Any], structured: bool
    ) -> list[str]:
        """The output-mode rules (`kiln_harness_tuner.output_modes`) for a
        new sub-agent's run config: a mode that is not given is set to
        Kiln's default for the pair, and a mode that cannot run is refused.
        `structured`: the sub-agent's task has an output schema. Returns
        the notes for the answer."""
        provider, model = props.get("model_provider_name"), props.get("model_name")
        default = output_modes.server_default(
            await self._read("/api/available_models"), provider, model
        )
        notes: list[str] = []
        if output_modes.mode_of(props) is None:
            choice = output_modes.swap_mode(
                None,
                default,
                provider=provider,
                tools=bool(output_modes.attached_tools(props)),
            )
            if choice.mode is None:
                raise LeverError(
                    "run_config_properties names no structured_output_mode, and"
                    f" Kiln's model list gives no default for {model} on"
                    f" {provider}. Name one: " + ", ".join(output_modes.MODES) + "."
                )
            props["structured_output_mode"] = choice.mode
            notes.append(
                "structured_output_mode was not given: set to"
                f" {choice.mode} ({choice.why})."
            )
        refused = output_modes.refusal(props, structured=structured, default=default)
        if refused is not None:
            raise LeverError(refused)
        return notes

    async def _rag_index_view(
        self, rag_id: str, stream: dict[str, Any] | None = None, note: str | None = None
    ) -> m.RagIndexView:
        """The index state Kiln computes for one RAG config, with the
        errors of the index run that just ended (`stream`), when one did."""
        response = await self.call(
            "POST",
            f"{self.s.project}/rag_configs/progress",
            body={"rag_config_ids": [rag_id]},
        )
        progress = response.get(rag_id) if isinstance(response, dict) else None
        progress = progress if isinstance(progress, dict) else {}
        count = rag_lever.progress_count
        return m.RagIndexView(
            rag_config_id=rag_id,
            complete=rag_lever.index_complete(progress)
            and not rag_lever.progress_errors(stream or {}),
            documents=count(progress, "total_document_count"),
            documents_done=count(progress, "total_document_completed_count"),
            chunks=count(progress, "total_chunk_count"),
            chunks_indexed=count(progress, "total_chunk_completed_count"),
            errors=list(
                dict.fromkeys(
                    rag_lever.progress_errors(progress)
                    + rag_lever.progress_errors(stream or {})
                )
            ),
            note=note,
        )

    async def _index_rag_config(
        self, rag_id: str, checked: CheckedIndexInputs
    ) -> m.RagIndexView:
        """Run Kiln's index of one RAG config and wait for it, at most
        `INDEX_WAIT_TIMEOUT_SECS`. Kiln skips every step a document already
        went through, so a second run goes on from the first."""
        # Kiln's progress endpoint recomputes counts. It cannot report a failed
        # stream or an interrupted attempt to a resumed tuner.
        key = f"rag_index:{rag_id}"
        await asyncio.to_thread(self.s.record, key, rag_lever.INDEX_PENDING, "meta")
        note = None
        stream: dict[str, Any] = {}
        try:
            # The route streams a line per step, and each line restarts the
            # client's read timeout: the bound on the whole wait is here.
            body = await asyncio.wait_for(
                self.call(
                    "POST",
                    f"{self.s.project}/rag_configs/{rag_id}/run_checked",
                    body=checked.model_dump(mode="json"),
                    timeout_secs=rag_lever.INDEX_WAIT_TIMEOUT_SECS,
                    retries=False,
                ),
                rag_lever.INDEX_WAIT_TIMEOUT_SECS,
            )
            stream = rag_lever.stream_progress(body)
        except (KilnTransportError, TimeoutError):
            note = (
                "the index did not end in"
                f" {rag_lever.INDEX_WAIT_TIMEOUT_SECS:.0f} seconds. Call"
                " retry_index with this id to go on."
            )
        except KilnAPIError as exc:
            # The config exists: the caller still gets its id and state.
            note = f"Kiln refused the index run: {exc.body!r}"[:500]
        view = await self._rag_index_view(rag_id, stream, note)
        view.complete = view.complete and note is None
        if view.complete:
            await asyncio.to_thread(self.s.record, key, rag_lever.INDEX_READY, "meta")
        if not view.complete and view.note is None:
            view.note = (
                "the index is not complete. Read `errors`, then call"
                " retry_index with this id to run it again."
            )
        return view

    def _own_rag_config(self, rag_id: str, what: str) -> str:
        rag_id = rag_lever.rag_config_id(rag_id)
        if rag_id not in self._own_rag_configs():
            raise LeverError(
                f"RAG config {rag_id} was not created by the tuner in"
                f" this run; {what} only a RAG config that create_rag_config made"
            )
        return rag_id

    def _index_inputs(
        self,
        extractor_id: str,
        tags: list[str] | None,
        chunker_id: str | None,
        embedding_id: str | None,
        semantic: bool,
    ) -> tuple[rag_lever.IndexPlan, rag_lever.DocumentFindings, CheckedIndexInputs]:
        root = self.s.project_path
        scope = rag_lever.read_scope(root, extractor_id, tags)
        if not scope.documents:
            raise LeverError(
                "no document of the library carries "
                + (f"one of the tags {tags}" if tags else "any tag or text")
                + ": the RAG config would index nothing"
            )
        missing = scope.not_extracted
        if missing:
            raise LeverError(
                f"{len(missing)} of the {len(scope.documents)} document(s) to"
                f" index have no extraction for extractor config"
                f" {extractor_id} (document"
                f" {', '.join(missing[: rag_lever.FINDING_IDS])}). The tuner"
                " starts no extraction. Take an extractor config that has"
                " extracted them (list_rag_parts), index fewer documents"
                " (`tags`), or ask the owner to run the extraction in Kiln"
            )
        plan = rag_lever.index_plan(
            scope,
            chunker_id=chunker_id,
            embedding_id=embedding_id,
            semantic=semantic,
        )
        if (refusal := plan.refusal()) is not None:
            raise LeverError(refusal)
        # The check reads files: off the event loop, so the server stays live.
        findings = rag_lever.scan_documents(
            scope.documents, rag_lever.eval_item_texts(root, self.s.task_id)
        )
        if findings.block is not None:
            raise LeverError(findings.block)

        approvals = {}
        for doc in scope.documents:
            if not doc.extraction_id or doc.id not in findings.text_sha256:
                raise LeverError(
                    "Could not verify the identity and contents of every extraction."
                )
            approvals[doc.id] = CheckedExtraction(
                extraction_id=doc.extraction_id,
                text_sha256=findings.text_sha256[doc.id],
                allow_chunking=doc.id in plan.needs_chunking,
                allow_embedding=doc.id in plan.needs_embedding,
            )
        return (
            plan,
            findings,
            CheckedIndexInputs(
                documents=approvals, max_embedding_bytes=rag_lever.INDEX_MAX_BYTES
            ),
        )

    async def index_rag_config(self, req: m.ById) -> m.RagIndexView:
        """Run the index of a RAG config this run created again, and give
        its state. For a create whose index did not end or had errors."""
        rag_id = self._own_rag_config(req.id, "this operation indexes")
        config = await self.get_rag_config(m.ById(id=rag_id))
        if (
            not config.extractor
            or not config.extractor.id
            or not config.chunker
            or not config.embedding
        ):
            raise LeverError(
                "Cannot verify the saved retrieval components before indexing."
            )
        # Documents matching a tag can change after the config's first index.
        _, _, checked = await asyncio.to_thread(
            self._index_inputs,
            config.extractor.id,
            config.tags,
            config.chunker.id,
            config.embedding.id,
            config.chunker.chunker_type == "semantic",
        )
        return await self._index_rag_config(rag_id, checked)

    async def archive_rag_config(self, req: m.Archive) -> m.RagConfigView:
        rag_id = self._own_rag_config(req.id, "this operation archives")
        if req.archived:
            tool_id = f"{RAG_TOOL_PREFIX}{rag_id}"
            attachments = await rag_lever.project_rag_attachments(
                self.call, self.s.project_id, self.s.task_id, self.s.run_dir
            )
            attached = attachments.get(tool_id, [])
            if attached:
                raise LeverError(
                    f"{tool_id} is attached by run config(s)"
                    f" {', '.join(attached[:5])}; a measured run config must"
                    " keep its search tool"
                )
        row = await self.call(
            "PATCH",
            f"{self.s.project}/rag_configs/{rag_id}",
            body={"is_archived": req.archived},
        )
        return await self.get_rag_config(
            m.ById(id=str((row or {}).get("id") or rag_id))
        )

    async def _rag_part_row(
        self, listing: str, part_id: str, what: str
    ) -> dict[str, Any]:
        """One config of the project by id, from its list route."""
        for row in _rows(await self.call("GET", f"{self.s.project}/{listing}")):
            if str(row.get("id")) == part_id:
                return row
        raise LeverError(f"no {what} config {part_id} in this project")

    async def _rag_model_offered(
        self, path: str, provider: str, model: str, what: str
    ) -> None:
        offered = [
            f"{entry.get('provider_id')}/{row.get('id')}"
            for entry in _rows(await self.call("GET", path))
            for row in _rows(entry.get("models"))
        ]
        if f"{provider}/{model}" not in offered:
            raise LeverError(
                f"Kiln offers no {what} model {provider}/{model}. It offers:"
                f" {', '.join(sorted(offered)[:40]) or 'none'}"
            )

    async def create_rag_config(self, req: m.RagConfigCreate) -> m.RagConfigCreated:
        """A new RAG config of the project, made from parts and indexed. A
        new run config attaches it as `kiln_tool::rag::<id>`.

        The extractor is a config of the project: the tuner creates none
        and starts no extraction. Each other part is a config of the
        project or a new one.

        Every check runs before the first write (`kiln_harness_tuner.rag_lever`):
        the run's limit on RAG configs, the model rule for the extractor,
        embedding and reranker models, that every document to index has an
        extraction, the index budget, and the document check. The new
        records go in the run's registry the moment each exists, so a
        create that fails half-way still names what it left."""
        project = self.s.project
        own = self._own_rag_configs()
        if len(own) >= rag_lever.MAX_CREATED_PER_RUN:
            raise LeverError(
                f"this run already created {len(own)} RAG configs, the most one"
                " run creates. Attach one of them, or archive none and plan"
                " the next variant in a later run"
            )
        extractor = await self._rag_part_row(
            "extractor_configs", req.extractor_config_id, "extractor"
        )
        if extractor.get("is_archived") is True:
            raise LeverError(f"extractor config {req.extractor_config_id} is archived")
        embedding: dict[str, Any] | None = None
        if req.embedding_config_id is not None:
            embedding = await self._rag_part_row(
                "embedding_configs", req.embedding_config_id, "embedding"
            )
            embedding_pair = rag_lever._pair(embedding)
        else:
            assert req.new_embedding is not None
            embedding_pair = (
                req.new_embedding.model_provider_name,
                req.new_embedding.model_name,
            )
            await self._rag_model_offered(
                "/api/available_embedding_models", *embedding_pair, "embedding"
            )
        chunker: dict[str, Any] | None = None
        semantic = False
        chunker_embedding_pair = None
        if req.chunker_config_id is not None:
            chunker = await self._rag_part_row(
                "chunker_configs", req.chunker_config_id, "chunker"
            )
            semantic = chunker.get("chunker_type") == "semantic"
            inner = (chunker.get("properties") or {}).get("embedding_config_id")
            if semantic and inner:
                chunker_embedding_pair = rag_lever._pair(
                    await self._rag_part_row(
                        "embedding_configs", str(inner), "embedding"
                    )
                )
        else:
            assert req.new_chunker is not None
            semantic = req.new_chunker.chunker_type == "semantic"
        if req.vector_store_config_id is not None:
            await self._rag_part_row(
                "vector_store_configs", req.vector_store_config_id, "vector store"
            )
        reranker_pair = None
        if req.reranker_config_id is not None:
            reranker_pair = rag_lever._pair(
                await self._rag_part_row(
                    "reranker_configs", req.reranker_config_id, "reranker"
                )
            )
        elif req.new_reranker is not None:
            reranker_pair = (
                req.new_reranker.model_provider_name,
                req.new_reranker.model_name,
            )
            await self._rag_model_offered(
                "/api/available_reranker_models", *reranker_pair, "reranker"
            )
        # The model rule: the documents and every query go to these models.
        rag_rows = _rows(await self.call("GET", f"{project}/rag_configs"))
        in_use = rag_lever.in_use_pairs(rag_rows, own)
        for role, pair in (
            ("extractor", rag_lever._pair(extractor)),
            ("embedding", embedding_pair),
            ("embedding", chunker_embedding_pair),
            ("reranker", reranker_pair),
        ):
            if pair is None:
                continue
            refusal = rag_lever.model_refusal(self.s.policy, in_use, role, *pair)
            if refusal is not None:
                raise LeverError(refusal)
        plan, findings, checked = await asyncio.to_thread(
            self._index_inputs,
            req.extractor_config_id,
            req.tags,
            req.chunker_config_id,
            req.embedding_config_id,
            semantic,
        )

        # The writes.
        run = self.s.run_dir.name
        why = (
            f"Part of the RAG config {req.name}. Created by Kiln Harness Tuner ({run})."
        )
        made: dict[str, str] = {}

        async def create(part: str, route: str, body: dict[str, Any]) -> str:
            if self.before_write:
                self.before_write()
            try:
                row = await self.call("POST", f"{project}/{route}", body=body)
            except KilnAPIError as exc:
                left = f" It left: {made}." if made else ""
                raise LeverError(
                    f"the new {part} config was refused: {exc.body!r}.{left}"[:1500]
                ) from exc
            part_id = str((row if isinstance(row, dict) else {}).get("id") or "")
            if not part_id:
                raise LeverError(f"the new {part} config was not created")
            self.s.record(
                f"{rag_lever.PART_KINDS[part]}:{part_id}",
                rag_lever.PART_KINDS[part],
                "meta",
            )
            made[part] = part_id
            return part_id

        def named(part: str) -> dict[str, Any]:
            return {"name": kiln_name(f"{req.name} {part}", 120), "description": why}

        embedding_id = req.embedding_config_id
        if req.new_embedding is not None:
            body = named("embedding") | {
                "model_provider_name": req.new_embedding.model_provider_name,
                "model_name": req.new_embedding.model_name,
                "properties": {"dimensions": req.new_embedding.dimensions}
                if req.new_embedding.dimensions is not None
                else {},
            }
            embedding_id = await create("embedding", "create_embedding_config", body)
        chunker_id = req.chunker_config_id
        if req.new_chunker is not None:
            new = req.new_chunker
            props: dict[str, Any] = {"chunker_type": new.chunker_type}
            if new.chunker_type == "semantic":
                props |= {
                    "embedding_config_id": embedding_id,
                    "buffer_size": new.buffer_size,
                    "breakpoint_percentile_threshold": (
                        new.breakpoint_percentile_threshold
                    ),
                }
            else:
                props |= {
                    "chunk_size": new.chunk_size,
                    "chunk_overlap": new.chunk_overlap,
                }
            body = named("chunker") | {
                "chunker_type": new.chunker_type,
                "properties": props,
            }
            chunker_id = await create("chunker", "create_chunker_config", body)
        store_id = req.vector_store_config_id
        if req.new_search is not None:
            body = named("search") | {
                "store_type": req.new_search.store_type,
                "properties": {"similarity_top_k": req.new_search.similarity_top_k},
            }
            store_id = await create("search", "create_vector_store_config", body)
        reranker_id = req.reranker_config_id
        if req.new_reranker is not None:
            body = named("reranker") | {
                "top_n": req.new_reranker.top_n,
                "model_provider_name": req.new_reranker.model_provider_name,
                "model_name": req.new_reranker.model_name,
                "properties": {"type": "cohere_compatible"},
            }
            reranker_id = await create("reranker", "create_reranker_config", body)
        note = (
            f"Search tool of task {self.s.task_id}. Created by Kiln Harness"
            f" Tuner ({run})."
        )
        rag_body: dict[str, Any] = {
            "name": req.name,
            "description": f"{req.description.strip()}\n\n{note}"
            if req.description and req.description.strip()
            else note,
            "tool_name": req.tool_name,
            "tool_description": req.tool_description,
            "extractor_config_id": req.extractor_config_id,
            "chunker_config_id": chunker_id,
            "embedding_config_id": embedding_id,
            "vector_store_config_id": store_id,
            "reranker_config_id": reranker_id,
            "tags": req.tags,
        }
        if req.provenance is not None:
            rag_body["provenance"] = req.provenance
        if self.before_write:
            self.before_write()
        try:
            row = await self.call(
                "POST", f"{project}/rag_configs/create_rag_config", body=rag_body
            )
        except KilnAPIError as exc:
            left = f" Its new parts exist: {made}." if made else ""
            raise LeverError(
                f"the RAG config was refused: {exc.body!r}.{left}"[:1500]
            ) from exc
        rag_id = str((row if isinstance(row, dict) else {}).get("id") or "")
        if not rag_id:
            raise LeverError("the RAG config was not created (no id returned)")
        self.s.record(
            f"{rag_lever.RAG_CONFIG_KIND}:{rag_id}", rag_lever.RAG_CONFIG_KIND, "meta"
        )
        index = await self._index_rag_config(rag_id, checked)
        return m.RagConfigCreated(
            tool_id=f"{RAG_TOOL_PREFIX}{rag_id}",
            rag_config=await self.get_rag_config(m.ById(id=rag_id)),
            created_parts=made,
            index=index,
            paid_documents=plan.paid_documents,
            paid_bytes=plan.paid_bytes,
            document_check=findings.line,
            note=(
                "Attach tool_id in tools_config.tools of a new run config."
                " Test the search with rag_search first. A RAG config never"
                " changes: another chunker, search type or reranker is a new"
                " RAG config."
                if index.complete
                else "The index is incomplete. Use retry_index before measuring a candidate that attaches this tool."
            ),
        )


async def _check_new_indexes(
    call: Call,
    project_id: str,
    run_dir: Path | None,
    added: set[str],
) -> None:
    if not added:
        return
    indexes = await asyncio.to_thread(rag_lever.created_rag_indexes, run_dir)
    ids = sorted(added.intersection(indexes))
    if not ids:
        return
    progress = await call(
        "POST",
        f"/api/projects/{project_id}/rag_configs/progress",
        body={"rag_config_ids": ids},
    )
    for rag_id in ids:
        info = progress.get(rag_id) if isinstance(progress, dict) else None
        if (
            indexes[rag_id]
            or not isinstance(info, dict)
            or not rag_lever.index_complete(info)
        ):
            raise LeverError(
                f"RAG config {rag_id} has no complete index. Use retry_index before measuring it."
            )


async def _check_subagent_tools(
    call: Call,
    project_id: str,
    task_id: str,
    root: Path,
    run_dir: Path,
    props: dict[str, Any],
    lock: ToolLock,
) -> set[str]:
    """Inspect the pinned tools, including retrieval reached through a code tool's allowlist."""
    retrieval: set[str] = set()
    if lock.broken:
        raise LeverError("The owner's tool lock could not be read.")
    try:
        async for path in reachable_tool_paths(
            call, project_id, verified_tool_ids(props), expand_agents=False
        ):
            tool = path[-1]
            if tool in lock.locked:
                raise LeverError(
                    f"the owner locked {tool}: a sub-agent may not call it via {' -> '.join(path)}"
                )
            if _state_tool(tool) or tool.startswith(KILN_TASK_TOOL_PREFIX):
                raise LeverError(
                    f"a sub-agent cannot attach {' -> '.join(path)}: no nested agents or tools that read or write Kiln state"
                )
            if tool.startswith(RAG_TOOL_PREFIX):
                retrieval.add(rag_lever.rag_config_id(tool))
    except ValueError as exc:
        raise LeverError(str(exc)) from exc
    await _check_new_indexes(call, project_id, run_dir, retrieval)
    for rag_id in sorted(retrieval):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", rag_id):
            raise LeverError("Invalid retrieval config ID.")
        row = await call("GET", f"/api/projects/{project_id}/rag_configs/{rag_id}")
        config = _rag_view(row) if isinstance(row, dict) else None
        if config is None or config.extractor is None or not config.extractor.id:
            raise LeverError(f"Cannot verify the documents of RAG config {rag_id}.")
        findings = await asyncio.to_thread(
            rag_lever.check_documents, root, task_id, config.extractor.id, config.tags
        )
        if findings.block:
            raise LeverError(f"RAG config {rag_id}: {findings.block}")
    return retrieval


async def check_saved_levers(
    ctx: Ctx, parent: dict[str, Any], candidate: dict[str, Any]
) -> None:
    """Verify newly attached indexes and the exact saved template before measurement."""
    new_tools = set(tool_ids_of(candidate)).difference(tool_ids_of(parent))
    if new_tools and await asyncio.to_thread(
        rag_lever.created_rag_indexes, ctx.run_dir
    ):
        try:
            reachable = await rag_lever.reachable_retrieval(
                ctx.kiln.call,
                ctx.target.project_id,
                {"tools_config": {"tools": sorted(new_tools)}},
            )
        except ValueError as exc:
            raise LeverError(str(exc)) from exc
        await _check_new_indexes(
            ctx.kiln.call,
            ctx.target.project_id,
            ctx.run_dir,
            {rag_lever.rag_config_id(tool) for tool in reachable},
        )
    subagents = set(sub_agent_tool_ids(candidate)).difference(
        sub_agent_tool_ids(parent)
    )
    if subagents and ctx.run_dir is not None:
        created = await asyncio.to_thread(created_sub_agents, ctx.run_dir)
        for sub in created:
            if sub.tool_id is None or sub.tool_id not in subagents:
                continue
            saved = await read_sub_agent(
                ctx.kiln.call, ctx.target.project_id, sub.tool_id, with_task=False
            )
            if (
                saved is None
                or saved.run_config is None
                or saved.run_config_id != sub.run_config_id
                or saved.task_id != sub.task_id
            ):
                raise LeverError(
                    f"Could not verify the pinned run config of sub-agent {sub.tool_id}"
                )
            await _check_subagent_tools(
                ctx.kiln.call,
                ctx.target.project_id,
                ctx.target.task_id,
                Path(ctx.target.project_path),
                ctx.run_dir,
                saved.properties,
                ctx.tool_lock,
            )
    transform = transform_of(candidate)
    if transform == transform_of(parent) or transform is None:
        return
    if problem := transform_problem(transform):
        raise LeverError(problem)
    if ctx.run_dir is None or ctx.train_set_path is None:
        raise LeverError("The saved input transform needs the frozen train set.")
    try:
        train = await asyncio.to_thread(TrainSet.load, ctx.train_set_path)
    except TrainSetError as exc:
        raise LeverError(f"The frozen train set could not be read: {exc}") from exc
    tools = BuildWorkflows(
        ctx.kiln.call,
        BuildState(
            ctx.target.project_id,
            ctx.target.task_id,
            train,
            ctx.run_dir,
            Path(ctx.target.project_path),
            ctx.model_policy,
            ctx.tool_lock,
        ),
    )
    report = await tools.validate_input_transform(
        m.InputTransformValidate(template=transform["template"])
    )
    if not report.valid:
        raise LeverError(
            f"The saved input transform did not compile: {report.error or 'Kiln returned no valid result'}"
        )
    if not report.applies:
        raise MultiTurnTransformError(MULTI_TURN_REFUSAL)
    if report.render_failures:
        first = report.render_failures[0]
        raise LeverError(
            f"The saved input transform failed on train item {first.item_id}: {first.error}"
        )
    expected = len(train.eval_inputs) + len(train.task_runs)
    if not expected or report.train_items_rendered != expected:
        raise LeverError(
            f"The saved input transform rendered on {report.train_items_rendered} of {expected} frozen train inputs. "
            + (report.note or "Check the train inputs on disk.")
        )

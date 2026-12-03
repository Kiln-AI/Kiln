"""The gateway's operations.

Loop agents never get a generic Kiln API tool. They get these operations,
each a typed request, a typed answer, and loop code in between that knows
the splits:

- a READ builds its answer only from records whose item is in the run's
  train set (`trainset`), or that this run created on a train item; every
  other record is dropped, and a direct read of one is refused;
- every answer is re-built into the gateway's own models (`models.project`),
  field by field;
- a WRITE is validated before Kiln sees it: run configs against the model
  policy and the input transform rules, drives and eval jobs on train
  items only, memory in the two scopes and never with the `val` or
  `baseline` tag, new evals with splits the gateway assigns;
- no code tool allowlist and no new run config gets a tool that reads or
  writes Kiln's own state (`STATE_TOOL_KINDS`), except a run config that
  keeps one the baseline run config already has.

`ROLE_OPS` names the operations each agent role gets; a role's session is
served those and no others. There is no operation that changes settings or
providers, no delete of evals or baselines, no split edit, and no read of
held-out items.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from kiln_harness_tuner import memory_schema, output_modes, rag_lever
from kiln_harness_tuner.failure_notes import load_notes, note_for
from kiln_harness_tuner.gateway import failure_cards, model_info
from kiln_harness_tuner.gateway import models as m
from kiln_harness_tuner.gateway.errors import GatewayError
from kiln_harness_tuner.gateway.trace_files import TraceWriter, summary_line, traces_dir
from kiln_harness_tuner.gateway.trainset import TrainSet, held_out_by_name
from kiln_harness_tuner.input_transform import (
    MULTI_TURN_REFUSAL,
    RENDER_FAILURES_SHOWN,
    TRANSFORM_KEY,
    RenderReport,
    render_on_inputs,
    transform_of,
    transform_problem,
)
from kiln_harness_tuner.job_drives import (
    MULTI_TURN_MODE,
    EvalJobDriver,
    openenv_tool_parts,
    run_config_tool_ids,
)
from kiln_harness_tuner.kiln import (
    JOB_WAIT_MARGIN_SECS,
    KilnAPIError,
    KilnError,
    KilnTransportError,
)
from kiln_harness_tuner.kiln_names import kiln_name
from kiln_harness_tuner.memory_schema import (
    OWNER_QUESTION_TAG,
    DefectRecord,
    RecordKind,
    defect_is_resolved,
)
from kiln_harness_tuner.model_catalog import Catalog
from kiln_harness_tuner.model_policy import ModelPolicy
from kiln_harness_tuner.paths import VAL_SUMMARY_FILE as VAL_SUMMARY_FILE
from kiln_harness_tuner.rag_lever import RAG_TOOL_PREFIX
from kiln_harness_tuner.rc_inherit import FROZEN_KEYS, InheritError, inherit
from kiln_harness_tuner.restrictions import (
    CODE_TOOL_PREFIX,
    SKILL_TOOL_PREFIX,
    ToolLock,
)
from kiln_harness_tuner.sub_agents import (
    CREATED_FILE,
    KILN_TASK_TOOL_PREFIX,
    NO_REACH,
    SUB_AGENT_RUN_CONFIG_KIND,
    SUB_AGENT_TASK_KIND,
    SUB_AGENT_TOOL_KIND,
    SubAgent,
    SubAgentReach,
    calls_no_tool,
    cost_measured,
    latency_measured,
    prompt_reads_runs,
    rc_reach,
    read_sub_agent,
    read_sub_agent_reach,
    read_sub_agent_tree,
    read_sub_agent_usage,
    sub_agent_lock_refusal,
    sub_agent_props_lock_refusal,
    tool_ids_of,
)

Call = Callable[..., Awaitable[Any]]
# The tools that read or write Kiln's own state, not the subject task's
# world. Kiln's memory tools (`kiln_tool::memory::<operation>`) read and
# write the memory store the loop keeps its `baseline` and `val` records in.
# A Kiln API tool (the built-in `kiln_tool::call_kiln_api`, or an MCP tool
# named `call_kiln_api`) reaches every endpoint. In a code tool's allowlist
# or a candidate's tools, either one goes around the memory operations'
# guard: it could move the baseline pointer with no val gate, or read the
# `val` record.
MEMORY_TOOL_PREFIX = "kiln_tool::memory::"
KILN_API_TOOL_NAME = "call_kiln_api"
STATE_TOOL_KINDS = (
    f"a Kiln memory tool ({MEMORY_TOOL_PREFIX}…), a Kiln API tool"
    f" (…{KILN_API_TOOL_NAME})"
)
# The tools a sub-agent's run config cannot attach besides those of
# Kiln's own state (`_state_tools`): another sub-agent (one level only). An
# OpenEnv tool is allowed: the route of a drive reads the tools of each
# attached sub-agent (`EvalJobDriver.needed`), so a run config whose
# sub-agent has one is driven as an eval job, with an episode.
SUB_AGENT_REFUSED_TOOL_PREFIXES = (KILN_TASK_TOOL_PREFIX,)
PROJECT_SCOPE = "project"
VAL_MEMORY_TAG = RecordKind.VAL.value
# The `baseline` record names the run config each run starts from. Loop code
# writes it (setup seeds it, a promotion moves it). An agent that wrote it
# could make a candidate the baseline with no val gate.
BASELINE_MEMORY_TAG = RecordKind.BASELINE.value
GATEWAY_RUN_TAG = "kiln_harness_tuner_gateway"
# One line per memory write an agent makes, for the loop to forward into
# the wave log (`kiln_harness_tuner.memory_feed`).
MEMORY_FILE = "gateway_memory.jsonl"

VAL_READERS = frozenset({"promote_best", "report_writer"})
RC_PROP_KEYS = (
    "type",
    "model_name",
    "model_provider_name",
    "thinking_level",
    "prompt_id",
    "structured_output_mode",
    "temperature",
    "top_p",
    "tools_config",
    "skills_config",
    "input_transform",
)
# The properties a new run config does NOT take from its parent when the
# request leaves them out (`rc_inherit.inherit`): the tuner sets each one.
# The input transform is carried: on every lever but its own, an arm keeps
# the parent's template, and an agent that forgets to copy it must not drop
# it with no message. An explicit null removes it.
MANAGED_RC_PROPS = tuple(k for k in RC_PROP_KEYS if k != TRANSFORM_KEY)


NOT_TRAIN = (
    "not available: this record is not provably a train record. The gateway"
    " shows only train items and what this run created on them."
)
# Why a train result row has no latency, or no latency and no cost.
ROW_LATENCY_NOT_MEASURED = (
    "latency not measured: the run calls a sub-agent, and the latency of a"
    " run leaves the sub-agent's time out. The cost includes the sub-agent"
)
ROW_NOT_MEASURED = (
    "latency and cost not measured: the run calls a sub-agent, and the run"
    " does not hold the sub-agent's time or usage"
)
# The largest expected output `get_train_expected` returns whole, as JSON
# text. A larger one comes back clipped and says so; the whole of it is also
# written to a file (`reference_path`).
# 12,000 and not 20,000: a clipped reference is a JSON string inside JSON,
# and its escapes can double its length. Two of them then still fit in one
# answer under ANSWER_MAX_CHARS.
EXPECTED_MAX_CHARS = 12_000
# The largest answer any operation gives, as JSON text.
# Claude Code refuses an MCP answer over about 25,000 tokens: it saves it to
# a file under ~/.claude/projects, which the read fence denies, so the agent
# sees nothing. JSON text runs at 3 to 4 characters a token, but dense or
# escaped JSON can fall to about 2. At 40,000 characters an answer stays
# under 20,000 tokens even then. An answer over the cap comes back as its
# first part and a continuation (`AnswerPart`, `get_answer_part`).
ANSWER_MAX_CHARS = 40_000
# How much of a train result's output an answer shows; the trace file has
# all of it.
OUTPUT_PREVIEW_CHARS = 300
# The longest wait for an OpenEnv server's tool list. Kiln gives up on a
# connect to the server after 30s and then answers 502; a server that
# accepts the connect but does not answer would keep Kiln waiting far
# longer, so the gateway stops waiting first.
OPENENV_LIST_TIMEOUT_SECS = 45.0
# The longest `run_train_eval` waits for its eval job: the `timeout` it sends
# to `POST /api/jobs/wait`. Kiln answers 504 after that long, and the job
# keeps running.
TRAIN_EVAL_WAIT_TIMEOUT_SECS = 600.0
# How many over-cap answers a gateway process keeps for `get_answer_part`.
KEPT_ANSWERS = 16
# A defect record has one writer, so that code can read every one back. Its
# owner resolves it; no agent does.
DEFECT_WRITE_REFUSED = (
    "an `external_defect` record is written by record_external_defect only,"
    " and no operation changes one: its owner resolves it"
)
# The page size of the defect-record listing, and of each `/by_ids` read
# (ids go in the query string, so a long list is read in parts).
DEFECT_PAGE_SIZE = 50


@dataclass
class State:
    project_id: str
    task_id: str
    role: str
    train: TrainSet
    run_dir: Path | None = None
    project_path: Path | None = None
    policy: ModelPolicy | None = None
    # The tools the owner locked (`restrictions.json`); empty = no lock.
    tool_lock: ToolLock = field(default_factory=ToolLock)
    # The eval jobs this process runs at once (`--max-concurrent-evals`);
    # None = no cap.
    max_concurrent_evals: int | None = None
    # records this run created: id -> (kind, split, eval id)
    created: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    # Where trace files go (`--traces-dir`); None = the run's
    # `scratch/traces/` (`trace_files.traces_dir`).
    traces_dir: Path | None = None
    # The run's model catalogue snapshot (`model_catalog.json`).
    catalog: Catalog = field(default_factory=lambda: Catalog.unavailable("no snapshot"))

    archive_traces_dir: Path | None = None
    hide_judgment: bool = False
    assigned_items: frozenset[str] | None = None
    assigned_samples: dict[str, list[str]] | None = None

    @property
    def trace_root(self) -> Path | None:
        if self.traces_dir is not None:
            return self.traces_dir
        return traces_dir(self.run_dir) if self.run_dir is not None else None

    @property
    def base(self) -> str:
        return f"/api/projects/{self.project_id}/tasks/{self.task_id}"

    @property
    def project(self) -> str:
        return f"/api/projects/{self.project_id}"

    @property
    def val_reader(self) -> bool:
        return self.role in VAL_READERS

    # ---- the created-record registry (shared by every session of a run)

    def _registry(self) -> Path | None:
        return self.run_dir / CREATED_FILE if self.run_dir is not None else None

    def load_created(self) -> None:
        path = self._registry()
        if path is None or not path.exists():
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
        path = self._registry()
        if path is None:
            return
        line = json.dumps(
            {"id": record_id, "kind": kind, "split": split, "eval_id": eval_id}
        )
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (line + "\n").encode())
        finally:
            os.close(fd)

    def record_memory(self, op: str, view: m.MemoryView) -> None:
        """Append one line for a memory write this session made: the
        record's id, scope, tags and overview, the op and this role. Not the
        content. One `os.write` on an `O_APPEND` file, as `record` does, so
        the lines of concurrent sessions do not mix. The record is written
        by then: a failed append loses only the line, never the write."""
        if self.run_dir is None:
            return
        line = json.dumps(
            {
                "ts": datetime.now().isoformat(),
                "op": op,
                "id": view.id,
                "role": self.role,
                "scope": view.scope,
                "tags": list(view.tags),
                "overview": view.overview,
            },
            ensure_ascii=False,
        )
        try:
            fd = os.open(
                self.run_dir / MEMORY_FILE,
                os.O_WRONLY | os.O_APPEND | os.O_CREAT,
                0o600,
            )
            try:
                os.write(fd, (line + "\n").encode())
            finally:
                os.close(fd)
        except OSError:
            pass

    def created_train(
        self, kind: str | None = None, eval_id: str | None = None
    ) -> set[str]:
        return {
            i
            for i, (k, split, e) in self.created.items()
            if split == "train"
            and (kind is None or k == kind)
            and (eval_id is None or e == eval_id)
        }

    def train_items(self, eval_id: str | None = None) -> set[str]:
        """Train item ids: of one eval (its start-up train items, or the
        train items this run created for a new eval), or of all evals."""
        if eval_id is None:
            items = set(self.train.ids) | self.created_train("eval_item")
        else:
            items = set(
                self.train.per_eval.get(eval_id, frozenset())
            ) | self.created_train("eval_item", eval_id)
            if self.assigned_samples is not None:
                items.intersection_update(self.assigned_samples.get(eval_id, ()))
        return (
            items
            if self.assigned_items is None
            else items.intersection(self.assigned_items)
        )


def _fit(
    page: BaseModel, items: list[Any], offset: int, total: int
) -> tuple[list[Any], int | None]:
    """The first of `items` that fit in one answer with `page` under
    ANSWER_MAX_CHARS, at least one, and the offset of the next page (None
    when this page reaches `total`). A single item over the cap still goes
    alone; the answer cap in `dispatch` then splits it."""
    used = len(json.dumps(page.model_dump(mode="json"))) + 200
    kept: list[Any] = []
    for item in items:
        size = len(json.dumps(item.model_dump(mode="json"))) + 2
        if kept and used + size > ANSWER_MAX_CHARS:
            break
        kept.append(item)
        used += size
    end = offset + len(kept)
    return kept, end if end < total else None


def _item_of(row: dict[str, Any]) -> str | None:
    value = row.get("dataset_id") or row.get("eval_input_id")
    return str(value) if value else None


def _text(value: Any, limit: int = 2000) -> str | None:
    return None if value is None else str(value)[:limit]


def _flatten(row: Any) -> dict[str, Any]:
    if isinstance(row, dict) and isinstance(row.get("eval_run"), dict):
        flat = dict(row["eval_run"])
        flat.update({k: v for k, v in row.items() if k != "eval_run"})
        return flat
    return row if isinstance(row, dict) else {}


def _rows(response: Any, key: str | None = None) -> list[dict[str, Any]]:
    if isinstance(response, dict) and key is not None:
        response = response.get(key)
    return [r for r in response or [] if isinstance(r, dict)]


def _tags_ok(tags: list[str], state: State) -> list[str]:
    for tag in tags:
        if held_out_by_name(tag) or tag in state.train.heldout_tags:
            raise GatewayError(f"tag {tag!r} names a held-out split; use another")
    return tags


def _scope_ok(scope: str, state: State) -> None:
    if scope not in (PROJECT_SCOPE, f"task::{state.task_id}"):
        raise GatewayError(
            f"scope must be {PROJECT_SCOPE!r} or 'task::{state.task_id}', not {scope!r}"
        )


def _code_tags_refused(tags: list[str]) -> None:
    """Refuse a memory write that carries a tag only loop code writes. An
    `owner_question` record holds the owner's answer, which each planner
    reads as owner guidance, so an agent must not write one."""
    for tag in (VAL_MEMORY_TAG, BASELINE_MEMORY_TAG, OWNER_QUESTION_TAG):
        if tag in tags:
            raise GatewayError(f"the `{tag}` tag is written by the loop's code only")


def _state_tool(tool_id: str) -> bool:
    """True for a tool that reads or writes Kiln's own state."""
    return (
        tool_id.startswith(MEMORY_TOOL_PREFIX)
        or tool_id.rsplit("::", 1)[-1] == KILN_API_TOOL_NAME
    )


def _rc_tool_ids(props: dict[str, Any]) -> list[str]:
    tools_config = props.get("tools_config")
    tools = tools_config.get("tools") if isinstance(tools_config, dict) else None
    return [str(t) for t in tools] if isinstance(tools, list) else []


def _memory_hidden(row: dict[str, Any], state: State) -> bool:
    return not state.val_reader and VAL_MEMORY_TAG in (row.get("tags") or [])


def _usage(src: Any) -> m.Usage | None:
    return m.project(m.Usage, src) if isinstance(src, dict) else None


def _output_text(run: dict[str, Any]) -> str | None:
    out = run.get("output")
    out = out.get("output") if isinstance(out, dict) else out
    return out if isinstance(out, str) else None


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


def _rc_view(row: dict[str, Any]) -> m.RunConfigView:
    props = row.get("run_config_properties") or {}
    props = props if isinstance(props, dict) else {}
    tools = (
        (props.get("tools_config") or {}).get("tools")
        if isinstance(props.get("tools_config"), dict)
        else None
    )
    prompt = row.get("prompt")
    return m.project(
        m.RunConfigView,
        {**props, **row},
        tools=[str(t) for t in tools or []],
        run_config_properties={
            k: props[k] for k in (*RC_PROP_KEYS, *FROZEN_KEYS) if k in props
        },
        prompt=m.project(m.RunConfigPrompt, prompt)
        if isinstance(prompt, dict)
        else None,
    )


class Gateway:
    def __init__(self, call: Call, state: State):
        self.call = call
        self.s = state
        self._job_driver: EvalJobDriver | None = None
        # Over-cap answers this process gave, for `get_answer_part`.
        self._answers: OrderedDict[str, str] = OrderedDict()
        # Each OpenEnv server's tool list, read once per process: a list is a
        # new connection to the server and a fresh read of its metadata.
        self._openenv_lists: dict[str, list[dict[str, Any]]] = {}
        # The document check's block for each RAG config, once per process:
        # a RAG config never changes.
        self._rag_blocks: dict[str, str | None] = {}

    def _writer(self) -> TraceWriter | None:
        root = self.s.trace_root
        return (
            TraceWriter(
                root, self.s.archive_traces_dir, hide_judgment=self.s.hide_judgment
            )
            if root is not None
            else None
        )

    # ------------------------------------------------------------ the answer cap

    def capped(self, data: Any) -> Any:
        """`data`, or — when its JSON text is over ANSWER_MAX_CHARS — its
        first part and a continuation. The whole text is kept in this
        process, so a continuation never runs the operation again (a write
        is never repeated to read the rest of its answer)."""
        text = json.dumps(data)
        if len(text) <= ANSWER_MAX_CHARS:
            return data
        token = secrets.token_hex(6)
        self._answers[token] = text
        while len(self._answers) > KEPT_ANSWERS:
            self._answers.popitem(last=False)
        return self._part(token, text, 0).model_dump(mode="json")

    @staticmethod
    def _part(token: str, text: str, offset: int) -> m.AnswerPart:
        size = min(len(text) - offset, ANSWER_MAX_CHARS - 1000)
        while True:
            end = offset + size
            part = m.AnswerPart(
                continuation=token,
                answer_chars=len(text),
                offset=offset,
                next_offset=end if end < len(text) else None,
                part=text[offset:end],
                note=(
                    "The answer was over the gateway's answer cap. `part` is a"
                    " piece of its JSON text. Call get_answer_part with this"
                    " continuation and offset=next_offset for the next piece."
                    " For a large result, prefer a narrower request (a page,"
                    " fewer ids)."
                ),
            )
            length = len(json.dumps(part.model_dump(mode="json")))
            if length <= ANSWER_MAX_CHARS or size <= 1:
                return part
            # Escapes made the piece longer than its text: cut it.
            size = max(1, size * (ANSWER_MAX_CHARS - 1000) // length)

    async def get_answer_part(self, req: m.AnswerPartRequest) -> m.AnswerPart:
        text = self._answers.get(req.continuation)
        if text is None:
            raise GatewayError(
                f"no kept answer {req.continuation}: this session's gateway keeps"
                f" the last {KEPT_ANSWERS} over-cap answers only."
            )
        if req.offset >= len(text):
            raise GatewayError(
                f"offset {req.offset} is past the end of the answer"
                f" ({len(text)} characters)"
            )
        return self._part(req.continuation, text, req.offset)

    def _driver(self) -> EvalJobDriver:
        """The drives through eval jobs (`kiln_harness_tuner.job_drives`), made once
        per process. Its jobs share one cap, `--max-concurrent-evals`."""
        if self._job_driver is None:
            cap = self.s.max_concurrent_evals
            semaphore = asyncio.Semaphore(cap) if cap else None
            self._job_driver = EvalJobDriver(
                self.call,
                self.s.project_id,
                self.s.task_id,
                slot=(lambda: semaphore) if semaphore is not None else None,
            )
        return self._job_driver

    def _train_eval_of(self, item_id: str) -> str | None:
        """The first eval (by id) whose train split holds the item: a
        start-up train item, or an eval item this run created."""
        evals = sorted(e for e, ids in self.s.train.per_eval.items() if item_id in ids)
        if not evals:
            evals = sorted(
                e
                for i, (kind, split, e) in self.s.created.items()
                if i == item_id and kind == "eval_item" and split == "train" and e
            )
        return evals[0] if evals else None

    # ------------------------------------------------------------ reads

    async def ping(self, req: m.NoArgs) -> m.Pong:
        await self.call("GET", "/ping")
        return m.Pong(ok=True)

    async def get_task(self, req: m.NoArgs) -> m.TaskView:
        task = await self.call("GET", self.s.base) or {}
        reqs = [m.project(m.Requirement, r) for r in _rows(task.get("requirements"))]
        return m.project(m.TaskView, task, requirements=reqs)

    async def _run_configs(self) -> list[dict[str, Any]]:
        return _rows(await self.call("GET", f"{self.s.base}/run_configs"))

    async def list_run_configs(self, req: m.NoArgs) -> list[m.RunConfigView]:
        return [_rc_view(r) for r in await self._run_configs()]

    async def get_run_config(self, req: m.ById) -> m.RunConfigView:
        for row in await self._run_configs():
            if str(row.get("id")) == req.id:
                return _rc_view(row)
        raise GatewayError(f"no run config {req.id}")

    async def list_prompts(self, req: m.NoArgs) -> list[m.PromptView]:
        response = await self.call("GET", f"{self.s.base}/prompts")
        return [m.project(m.PromptView, p) for p in _rows(response, "prompts")]

    async def get_prompt_text(self, req: m.ById) -> m.PromptText:
        return m.project(
            m.PromptText, await self.call("GET", f"{self.s.base}/gen_prompt/{req.id}")
        )

    # The model operations: the run's catalogue snapshot, joined with what
    # the server offers now and with the model policy (`model_info`).

    async def _offered(self) -> model_info.Offered:
        return model_info.Offered.from_payload(
            await self.call("GET", "/api/available_models")
        )

    async def list_models(self, req: m.ListModelsArgs) -> m.ModelList:
        return model_info.list_models(
            self.s.catalog, await self._offered(), self.s.policy, req
        )

    async def get_model_details(self, req: m.ModelDetailsArgs) -> m.ModelDetailsView:
        return model_info.model_details(
            self.s.catalog, await self._offered(), self.s.policy, req
        )

    async def list_providers(self, req: m.ListProvidersArgs) -> m.ProviderList:
        return model_info.list_providers(
            self.s.catalog, await self._offered(), self.s.policy, req
        )

    def _eval_view(self, row: dict[str, Any]) -> m.EvalView:
        scores = [m.project(m.ScoreView, s) for s in _rows(row.get("output_scores"))]
        eval_id = str(row.get("id"))
        return m.project(
            m.EvalView,
            row,
            output_scores=scores,
            train_items=len(self.s.train_items(eval_id)),
        )

    async def list_evals(self, req: m.NoArgs) -> list[m.EvalView]:
        return [
            self._eval_view(r)
            # The live route wraps the list: {"evals": [...], "load_error_count": N};
            # older servers return the bare list. `_rows` reads both.
            for r in _rows(await self.call("GET", f"{self.s.base}/evals"), "evals")
        ]

    async def get_eval(self, req: m.ById) -> m.EvalView:
        return self._eval_view(
            await self.call("GET", f"{self.s.base}/evals/{req.id}") or {}
        )

    async def get_eval_config(self, req: m.EvalConfigRef) -> m.EvalConfigView:
        row = await self.call(
            "GET", f"{self.s.base}/evals/{req.eval_id}/eval_config/{req.eval_config_id}"
        )
        row = row if isinstance(row, dict) else {}
        props = row.get("properties")
        props = props if isinstance(props, dict) else {}
        return m.project(m.EvalConfigView, row, properties=dict(props))

    async def list_specs(self, req: m.NoArgs) -> list[m.SpecView]:
        return [
            m.project(m.SpecView, s)
            for s in _rows(await self.call("GET", f"{self.s.base}/specs"))
        ]

    async def get_spec(self, req: m.ById) -> m.SpecView:
        return m.project(
            m.SpecView, await self.call("GET", f"{self.s.base}/specs/{req.id}")
        )

    async def get_train_results(self, req: m.TrainResultsRequest) -> m.TrainResults:
        """A run config's stored TRAIN results on one eval. Each train row's
        trace goes to a file under the run's `scratch/traces/`
        (`trace_files`), and the run config's `_stats` files are rebuilt. The
        answer carries the paths and a one-line summary per row, never a
        trace. A row that is not provably train is dropped before anything
        is written: no val or test record reaches a file. Rows come in pages
        (`offset`, `limit`), and a page also ends at the answer cap."""
        _eval_def, config_id, train_rows, dropped = await self._train_rows(
            req.eval_id, req.run_config_id, set(req.item_ids) if req.item_ids else None
        )
        writer = self._writer()
        reach: SubAgentReach | None = None  # read once, when a row needs it
        rows: list[m.TrainResultRow] = []
        for item, row in train_rows:
            reach = await self._row_reach(req.run_config_id, row, reach)
            rows.append(
                self._result_row(req, config_id, item, row, writer, reach or NO_REACH)
            )
        stats_path = None
        if writer is not None and rows:
            stats_path = str(writer.write_stats(req.run_config_id)[1])
        page = m.TrainResults(
            eval_id=req.eval_id,
            eval_config_id=config_id,
            run_config_id=req.run_config_id,
            dropped=dropped,
            total=len(rows),
            offset=req.offset,
            stats_path=stats_path,
            traces_dir=str(writer.root) if writer is not None else None,
        )
        page.rows, page.next_offset = _fit(
            page, rows[req.offset : req.offset + req.limit], req.offset, len(rows)
        )
        return page

    async def _train_rows(
        self, eval_id: str, run_config_id: str, item_ids: set[str] | None = None
    ) -> tuple[dict[str, Any], str, list[tuple[str, dict[str, Any]]], int]:
        """The eval's definition, its current config id, the run config's
        stored rows on the eval's TRAIN items as `(item id, row)`, and the
        count of rows dropped because they are not provably train. Split
        `train` and the eval's current config, always."""
        eval_def = await self.call("GET", f"{self.s.base}/evals/{eval_id}") or {}
        config_id = eval_def.get("current_config_id")
        if not config_id:
            raise GatewayError(f"eval {eval_id} has no current eval config")
        response = await self.call(
            "GET",
            f"{self.s.base}/evals/{eval_id}/eval_config/{config_id}"
            f"/run_config/{run_config_id}/results",
            query_params={"split": "train"},
        )
        train = self.s.train_items(eval_id)
        rows: list[tuple[str, dict[str, Any]]] = []
        dropped = 0
        for raw in (
            _rows(response, "results")
            if isinstance(response, dict)
            else _rows(response)
        ):
            row = _flatten(raw)
            item = _item_of(row)
            if item is None or item not in train:
                dropped += 1
                continue
            if item_ids is None or item in item_ids:
                rows.append((item, row))
        return eval_def, str(config_id), rows, dropped

    async def get_failure_cards(self, req: m.FailureCardsRequest) -> m.FailureCards:
        """One card for each TRAIN item the run config fails on the eval
        (`failure_cards`): the input, the output, the expected output, the
        judge's reason, a matching success, and the reader's note when a
        reader left one (`failure_notes`). Train rows only, as
        `get_train_results`: the trace file of every train row is written,
        and a card gives the path. An item asked for by id that is not a
        train item of the eval is refused by name."""
        train = self.s.train_items(req.eval_id)
        if req.item_ids:
            refused = [i for i in req.item_ids if i not in train]
            if refused:
                raise GatewayError(f"{NOT_TRAIN} Refused: {', '.join(refused[:10])}.")
        eval_def, config_id, train_rows, dropped = await self._train_rows(
            req.eval_id, req.run_config_id
        )
        specs = failure_cards.score_specs(eval_def)
        docs = self._train_docs_on_disk()
        writer = self._writer()
        results = m.TrainResultsRequest(
            eval_id=req.eval_id, run_config_id=req.run_config_id
        )
        views: dict[str, m.TrainResultRow] = {}
        raw: dict[str, dict[str, Any]] = {}
        scored: dict[str, failure_cards.Scored] = {}
        failed_scores: dict[str, list[str]] = {}
        unscored = 0
        # One record for each item: replicate rows fold into the mean of
        # their scores, as the measurement engine folds them
        # (`analysis._runs_by_item`), and a skipped row is not a score.
        reach: SubAgentReach | None = None  # read once, when a row needs it
        for item, row in failure_cards.fold_rows(train_rows):
            reach = await self._row_reach(req.run_config_id, row, reach)
            view = self._result_row(
                results, config_id, item, row, writer, reach or NO_REACH
            )
            passed, failed = failure_cards.verdict(view.scores, specs)
            if passed is None or view.skipped_reason:
                unscored += 1
                continue
            views[item], raw[item], failed_scores[item] = view, row, failed
            text = row.get("input") if isinstance(row.get("input"), str) else None
            scored[item] = failure_cards.scored_row(item, passed, text, docs.get(item))
        if writer is not None and train_rows:
            writer.write_stats(req.run_config_id)
        passes = [s for s in scored.values() if s.passed]
        failures = sorted(i for i, s in scored.items() if not s.passed)
        ignored = failure_cards.common_tags(scored.values()) | {
            t
            for s in scored.values()
            for t in s.tags
            if held_out_by_name(t) or t in self.s.train.heldout_tags
        }
        notes = load_notes(self.s.run_dir)
        noted = {
            i: note_for(notes, req.eval_id, i, req.run_config_id) for i in failures
        }
        kinds: dict[str, int] = {}
        for i in failures:
            note = noted[i]
            kind = note.kind if note is not None else failure_cards.UNREAD
            kinds[kind] = kinds.get(kind, 0) + 1
        if req.item_ids:
            asked = list(dict.fromkeys(req.item_ids))
            every = [i for i in asked if i in set(failures)]
            not_failed = [i for i in asked if i not in set(failures)]
        else:
            every, not_failed = failures, []
        shown = every[req.offset : req.offset + req.limit]
        defects = await self._defects_by_item() if shown else {}
        cards = [
            self._failure_card(
                views[i],
                raw[i],
                failed_scores[i],
                docs.get(i),
                noted[i],
                failure_cards.matching_success(scored[i], passes, ignored),
                views,
                raw,
            ).model_copy(
                update={
                    "defect_ids": defects.get(i, ([], False))[0],
                    "blocked_by_defect": defects.get(i, ([], False))[1],
                }
            )
            for i in shown
        ]
        page = m.FailureCards(
            eval_id=req.eval_id,
            eval_config_id=config_id,
            run_config_id=req.run_config_id,
            failed=len(failures),
            passed=len(passes),
            unscored=unscored,
            dropped=dropped,
            kinds=dict(sorted(kinds.items())),
            not_failed=not_failed,
            total=len(every),
            offset=req.offset,
            traces_dir=str(writer.root) if writer is not None else None,
        )
        page.cards, page.next_offset = _fit(page, cards, req.offset, len(every))
        return page

    @staticmethod
    def _failure_card(
        view: m.TrainResultRow,
        row: dict[str, Any],
        failed: list[str],
        doc: dict[str, Any] | None,
        note: Any,
        match: tuple[failure_cards.Scored, str] | None,
        views: dict[str, m.TrainResultRow],
        raw: dict[str, dict[str, Any]],
    ) -> m.FailureCard:
        texts = {
            "input": (
                failure_cards.as_text(row.get("input")),
                failure_cards.INPUT_CHARS,
            ),
            "output": (
                failure_cards.as_text(row.get("output")),
                failure_cards.OUTPUT_CHARS,
            ),
            "expected": (
                failure_cards.json_text((doc or {}).get("reference")),
                failure_cards.EXPECTED_CHARS,
            ),
            "judge_reason": (
                failure_cards.as_text(row.get("intermediate_outputs")),
                failure_cards.JUDGE_REASON_CHARS,
            ),
        }
        shown: dict[str, str | None] = {}
        clipped: list[str] = []
        for name, (text, limit) in texts.items():
            shown[name], cut = failure_cards.clip(text, limit)
            if cut:
                clipped.append(name)
        success = None
        if match is not None:
            other, why = match
            limit = failure_cards.MATCH_TEXT_CHARS
            success = m.MatchingSuccess(
                item_id=other.item_id,
                match=why,
                input=failure_cards.clip(other.input, limit)[0],
                output=failure_cards.clip(
                    failure_cards.as_text(raw[other.item_id].get("output")), limit
                )[0],
                trace_path=views[other.item_id].trace_path,
            )
        return m.FailureCard(
            item_id=view.item_id,
            scores=view.scores,
            failed_scores=failed,
            clipped=clipped,
            failure_kind=note.kind if note is not None else None,
            lost_at=note.lost_at if note is not None else None,
            failure_pattern=note.pattern if note is not None else None,
            read_by=(note.by or None) if note is not None else None,
            read_on_run_config_id=(note.run_config_id or None)
            if note is not None
            else None,
            matching_success=success,
            trace_path=view.trace_path,
            trace_summary=view.trace_summary,
            input=shown["input"],
            output=shown["output"],
            expected=shown["expected"],
            judge_reason=shown["judge_reason"],
        )

    async def _row_reach(
        self, rc_id: str, row: dict[str, Any], reach: SubAgentReach | None
    ) -> SubAgentReach | None:
        """The sub-agent reach of the run config, read the first time a row
        may have called a tool (`sub_agents.rc_reach`). A row that called
        no tool needs none."""
        if reach is None and not calls_no_tool(row):
            reach = await rc_reach(self.call, self.s.project_id, self.s.task_id, rc_id)
        return reach

    def _result_row(
        self,
        req: m.TrainResultsRequest,
        config_id: str,
        item: str,
        row: dict[str, Any],
        writer: TraceWriter | None,
        reach: SubAgentReach,
    ) -> m.TrainResultRow:
        usage = row.get("task_run_usage")
        usage = usage if isinstance(usage, dict) else {}
        timed, costed = latency_measured(row, reach), cost_measured(row, reach)
        raw_scores = row.get("scores")
        raw_scores = raw_scores if isinstance(raw_scores, dict) else {}
        scores = {
            str(k): (float(v) if isinstance(v, (int, float)) else None)
            for k, v in raw_scores.items()
        }
        trace_path = summary = None
        if writer is not None:
            path, stats = writer.write_result(
                run_config_id=req.run_config_id,
                eval_id=req.eval_id,
                eval_config_id=config_id,
                item_id=item,
                row=row,
                scores=scores,
            )
            trace_path, summary = str(path), summary_line(stats)
        if self.s.hide_judgment:
            row = {**row, "skipped_reason": None, "skipped_detail": None}
            scores = {}
        output = row.get("output")
        return m.project(
            m.TrainResultRow,
            row,
            item_id=item,
            eval_run_id=str(row["id"]) if row.get("id") else None,
            scores=scores,
            output_preview=output[:OUTPUT_PREVIEW_CHARS]
            if isinstance(output, str)
            else None,
            # A row whose run calls a sub-agent has the latency of its own
            # model calls only, and its cost is the request's only when the
            # run holds the sub-agent's usage. A number that is not the
            # request's is not shown.
            task_cost_usd=usage.get("cost") if costed else None,
            latency_ms=usage.get("total_llm_latency_ms") if timed else None,
            usage_note=None
            if timed
            else ROW_LATENCY_NOT_MEASURED
            if costed
            else ROW_NOT_MEASURED,
            skipped_reason=_text(row.get("skipped_reason")),
            skipped_detail=_text(row.get("skipped_detail")),
            trace_path=trace_path,
            trace_summary=summary,
        )

    def _run_train_item(self, run: dict[str, Any]) -> str | None:
        """The train item a task run ran on, or None when not provable."""
        run_id = str(run.get("id"))
        source = run.get("eval_source")
        if (
            isinstance(source, dict)
            and str(source.get("source_id")) in self.s.train_items()
        ):
            return str(source["source_id"])
        created = self.s.created.get(run_id)
        if created and created[1] == "train":
            return created[2] or run_id
        if run_id in self.s.train.task_runs:
            return run_id
        return None

    async def get_task_run(self, req: m.ById) -> m.TaskRunView:
        self.s.load_created()
        # Decide from what is known BEFORE fetching when possible: an id
        # this run never saw and that is no dataset item still has to prove
        # itself by its link to a train input, read from the record.
        run = await self.call("GET", f"{self.s.base}/runs/{req.id}")
        run = run if isinstance(run, dict) else {}
        item = self._run_train_item({**run, "id": req.id})
        if (
            item is None
            or (self.s.assigned_items is not None and item not in self.s.assigned_items)
            or str(run.get("id", req.id)) != req.id
        ):
            raise GatewayError(NOT_TRAIN)
        return self._run_view(run, item)

    def _run_view(self, run: dict[str, Any], item: str | None) -> m.TaskRunView:
        out = run.get("output")
        out = out if isinstance(out, dict) else {}
        props = (
            (out.get("source") or {}).get("properties")
            if isinstance(out.get("source"), dict)
            else {}
        )
        props = props if isinstance(props, dict) else {}
        # The trace goes to a file; the run is provably train
        # here (`get_task_run` checked it, `run_task` drove a train item).
        trace_path = summary = None
        writer = self._writer()
        if writer is not None and run.get("id"):
            path, stats = writer.write_task_run(run=run, item_id=item)
            trace_path, summary = str(path), summary_line(stats)
        return m.project(
            m.TaskRunView,
            run,
            item_id=item,
            input=run.get("input") if isinstance(run.get("input"), str) else None,
            output=_output_text(run),
            trace_path=trace_path,
            trace_summary=summary,
            usage=_usage(run.get("usage")),
            tags=[str(t) for t in run.get("tags") or []],
            model_name=props.get("model_name"),
            model_provider=props.get("model_provider"),
        )

    def _inputs_on_disk(self) -> dict[str, Any]:
        """Train eval inputs from the project on disk: id -> TrainInput."""
        from kiln_harness_tuner.probes import input_from_doc
        from kiln_harness_tuner.quarantine import _children, task_dirs

        if self.s.project_path is None:
            return {}
        found: dict[str, Any] = {}
        train = self.s.train_items()
        for task_dir in task_dirs(self.s.project_path, self.s.task_id):
            for _p, doc in _children(task_dir / "eval_inputs", "eval_input.kiln"):
                item_id = str(doc.get("id"))
                if item_id in train and (inp := input_from_doc(doc)) is not None:
                    found[item_id] = inp
        return found

    def _train_docs_on_disk(self) -> dict[str, dict[str, Any]]:
        """Train eval-input records from the project on disk: id -> record.
        Every input shape (single-turn and multi-turn), train ids only."""
        from kiln_harness_tuner.quarantine import _children, task_dirs

        if self.s.project_path is None:
            return {}
        train = self.s.train_items()
        found: dict[str, dict[str, Any]] = {}
        for task_dir in task_dirs(self.s.project_path, self.s.task_id):
            for _p, doc in _children(task_dir / "eval_inputs", "eval_input.kiln"):
                item_id = str(doc.get("id"))
                if item_id in train:
                    found[item_id] = doc
        return found

    async def get_train_expected(
        self, req: m.TrainExpectedRequest
    ) -> m.TrainExpectedPage:
        """The expected outputs of TRAIN items. Train labels are train
        data: the val gate and the untouched test split are what
        keep the loop honest, not hiding them. An item that is not provably
        train is refused by name, never skipped in silence.

        One page per call, `offset` and `limit` over the train items (or over
        `item_ids`), and a page also ends at the answer cap.
        A reference over EXPECTED_MAX_CHARS is clipped in the answer and
        written whole to `traces/_expected/<item>.json`."""
        docs = self._train_docs_on_disk()
        train = self.s.train_items(req.eval_id) & set(docs)
        if req.item_ids is not None:
            refused = [i for i in req.item_ids if i not in train]
            if refused:
                raise GatewayError(f"{NOT_TRAIN} Refused: {', '.join(refused[:10])}.")
            every = list(dict.fromkeys(req.item_ids))
        else:
            every = sorted(train)
        writer = self._writer()
        out: list[m.TrainExpected] = []
        for i in every[req.offset : req.offset + req.limit]:
            doc = docs[i]
            reference = doc.get("reference")
            text = json.dumps(reference, ensure_ascii=False, default=str)
            clipped = len(text) > EXPECTED_MAX_CHARS
            path = (
                writer.write_expected(i, reference)
                if clipped and writer is not None
                else None
            )
            out.append(
                m.TrainExpected(
                    id=i,
                    eval_ids=sorted(
                        e for e, v in self.s.train.per_eval.items() if i in v
                    ),
                    reference=text[:EXPECTED_MAX_CHARS] if clipped else reference,
                    tags=[
                        str(t)
                        for t in doc.get("tags") or []
                        if not held_out_by_name(t)
                        and str(t) not in self.s.train.heldout_tags
                    ],
                    clipped=clipped,
                    reference_path=str(path) if path is not None else None,
                )
            )
        page = m.TrainExpectedPage(total=len(every), offset=req.offset)
        page.items, page.next_offset = _fit(page, out, req.offset, len(every))
        return page

    async def list_train_items(self, req: m.TrainItemsRequest) -> list[m.TrainItem]:
        inputs = self._inputs_on_disk()
        ids = sorted(self.s.train_items(req.eval_id) & set(inputs))
        by_eval = {
            i: sorted(e for e, v in self.s.train.per_eval.items() if i in v)
            for i in ids
        }
        return [
            m.TrainItem(
                id=i,
                eval_ids=by_eval[i],
                plaintext_input=inputs[i].plaintext
                if inputs[i].structured is None
                else None,
                structured_input=inputs[i].structured,
                multi_turn=inputs[i].multi_turn,
            )
            for i in ids[req.offset : req.offset + req.limit]
        ]

    # ------------------------------------------------------------ memory

    async def memory_list(self, req: m.MemoryListRequest) -> m.MemoryPage:
        _scope_ok(req.scope, self.s)
        if VAL_MEMORY_TAG in req.tags and not self.s.val_reader:
            raise GatewayError("the `val` memory record is not available to this role")
        query: dict[str, Any] = {
            "scope": req.scope,
            "limit": req.limit,
            "offset": req.offset,
        }
        if req.tags:
            query["tags"] = list(req.tags)
        if req.content_match:
            query["content_match"] = req.content_match
        page = (
            await self.call("GET", f"{self.s.project}/memories", query_params=query)
            or {}
        )
        rows = [r for r in _rows(page, "listings") if not _memory_hidden(r, self.s)]
        return m.MemoryPage(
            listings=[m.project(m.MemoryView, r) for r in rows],
            matched=page.get("matched"),
            remaining=page.get("remaining"),
        )

    async def memory_get(self, req: m.MemoryIdsRequest) -> list[m.MemoryView]:
        rows = await self.call(
            "GET",
            f"{self.s.project}/memories/by_ids",
            query_params={"ids": list(req.ids)},
        )
        scopes = (PROJECT_SCOPE, f"task::{self.s.task_id}")
        return [
            m.project(m.MemoryView, r)
            for r in _rows(rows)
            if r.get("scope") in scopes and not _memory_hidden(r, self.s)
        ]

    async def memory_summary(self, req: m.MemorySummaryRequest) -> m.MemorySummary:
        scope = req.scope or f"task::{self.s.task_id}"
        _scope_ok(scope, self.s)
        return m.project(
            m.MemorySummary,
            await self.call(
                "GET",
                f"{self.s.project}/memories/summary",
                query_params={"scope": scope},
            ),
        )

    async def memory_create(self, req: m.MemoryCreate) -> m.MemoryView:
        _scope_ok(req.scope, self.s)
        _code_tags_refused(req.tags)
        if RecordKind.EXTERNAL_DEFECT.value in req.tags:
            raise GatewayError(DEFECT_WRITE_REFUSED)
        row = await self.call(
            "POST", f"{self.s.project}/memories", body=req.model_dump(exclude_none=True)
        )
        view = m.project(m.MemoryView, row)
        self.s.record_memory("create", view)
        return view

    async def memory_update(self, req: m.MemoryUpdate) -> m.MemoryView:
        (current,) = await self.memory_get(m.MemoryIdsRequest(ids=[req.id])) or [None]
        if current is None:
            raise GatewayError(f"no memory {req.id} in this run's scopes")
        if BASELINE_MEMORY_TAG in current.tags:
            raise GatewayError(
                f"memory {req.id} is the `baseline` record: only the loop's code "
                "writes it"
            )
        _code_tags_refused([*current.tags, *(req.tags or [])])
        if RecordKind.EXTERNAL_DEFECT.value in [*current.tags, *(req.tags or [])]:
            raise GatewayError(DEFECT_WRITE_REFUSED)
        body = req.model_dump(exclude_none=True, exclude={"id"})
        view = m.project(
            m.MemoryView,
            await self.call("PATCH", f"{self.s.project}/memories/{req.id}", body=body),
        )
        self.s.record_memory("update", view)
        return view

    async def _open_defect(self, key: str) -> tuple[str, DefectRecord] | None:
        """The open defect record of this task with this key (source and
        kind), as its id and its content, or None."""
        for memory_id, found in await self._open_defects():
            if found.key == key:
                return memory_id, found
        return None

    async def _open_defects(self) -> list[tuple[str, DefectRecord]]:
        """Every open defect record of this task that code can read, as its
        id and its content."""
        scope = f"task::{self.s.task_id}"
        ids: list[str] = []
        offset = seen = 0
        while True:
            page = (
                await self.call(
                    "GET",
                    f"{self.s.project}/memories",
                    query_params={
                        "scope": scope,
                        "tags": [RecordKind.EXTERNAL_DEFECT.value],
                        "limit": DEFECT_PAGE_SIZE,
                        "offset": offset,
                    },
                )
                or {}
            )
            rows = _rows(page, "listings")
            ids += [
                str(r["id"])
                for r in rows
                if r.get("id") and not defect_is_resolved(str(r.get("overview") or ""))
            ]
            offset += len(rows)
            seen += len(rows)
            # The `matched` bound stops a server that repeats a page.
            if (
                not rows
                or not page.get("remaining")
                or seen >= int(page.get("matched") or 0)
            ):
                break
        rows = []
        for start in range(0, len(ids), DEFECT_PAGE_SIZE):
            rows += _rows(
                await self.call(
                    "GET",
                    f"{self.s.project}/memories/by_ids",
                    query_params={"ids": ids[start : start + DEFECT_PAGE_SIZE]},
                )
            )
        found: list[tuple[str, DefectRecord]] = []
        for row in rows:
            if row.get("scope") != scope:
                continue
            if defect_is_resolved(str(row.get("overview") or "")):
                continue
            record = DefectRecord.parse(row.get("content"))
            if record is not None:
                found.append((str(row["id"]), record))
        return found

    async def _defects_by_item(self) -> dict[str, tuple[list[str], bool]]:
        """For each train item that an open defect record names: the ids of
        those records, and whether one of them blocks the item. Advisory: a
        read that fails gives no entry, and the cards come back without it,
        as a card comes back without a reader's note."""
        try:
            defects = await self._open_defects()
        except Exception:
            return {}
        by_item: dict[str, tuple[list[str], bool]] = {}
        for memory_id, record in defects:
            for item in record.item_ids:
                ids, blocked = by_item.get(item, ([], False))
                by_item[item] = (
                    [*ids, memory_id],
                    blocked or item in record.blocked_item_ids,
                )
        return by_item

    async def record_external_defect(
        self, req: m.ExternalDefectReport
    ) -> m.ExternalDefectRecorded:
        """Write the record of a defect outside the harness, or add this
        report to the open record of the same source and kind. The format is
        code's (`memory_schema.DefectRecord`): the planner's input, the
        planner guard and the report read it back."""
        train = self.s.train_items()
        unknown = sorted(set(req.item_ids) - train)
        if unknown:
            raise GatewayError(
                f"not train items: {', '.join(unknown)}. item_ids names train"
                " items only (list_train_items gives their ids)"
            )
        stray = sorted(set(req.blocked_item_ids) - set(req.item_ids))
        if stray:
            raise GatewayError(
                f"blocked_item_ids names items that item_ids does not:"
                f" {', '.join(stray)}"
            )
        if req.issue_ids:
            issues = await self.memory_get(m.MemoryIdsRequest(ids=req.issue_ids))
            known = {view.id for view in issues if RecordKind.ISSUE.value in view.tags}
            missing = [i for i in req.issue_ids if i not in known]
            if missing:
                raise GatewayError(
                    f"not issue records of this run's scopes: {', '.join(missing)}"
                )
        items = set(req.item_ids)
        # The start-up evals, and the evals that this run created.
        every_eval = set(self.s.train.per_eval) | {
            eval_id
            for kind, _split, eval_id in self.s.created.values()
            if kind == "eval_item" and eval_id
        }
        evals = sorted(e for e in every_eval if items & self.s.train_items(e))
        report = DefectRecord(
            source=req.source,
            kind=req.kind,
            seen=req.seen,
            checked=req.checked,
            item_ids=tuple(req.item_ids),
            blocked_item_ids=tuple(req.blocked_item_ids),
            eval_ids=tuple(evals),
            rc_ids=tuple(req.rc_ids),
            issue_ids=tuple(req.issue_ids),
            harness=req.harness_can_still or "",
            role=self.s.role,
            run_id=self.s.run_dir.name if self.s.run_dir is not None else "",
            date=datetime.now().date().isoformat(),
        ).bounded()
        existing = await self._open_defect(report.key)
        if existing is None:
            record = report
            row = await self.call(
                "POST",
                f"{self.s.project}/memories",
                body={
                    "overview": record.overview(),
                    "scope": f"task::{self.s.task_id}",
                    "content": record.render(),
                    "tags": [RecordKind.EXTERNAL_DEFECT.value],
                },
            )
        else:
            memory_id, first = existing
            record = first.merged(report)
            row = await self.call(
                "PATCH",
                f"{self.s.project}/memories/{memory_id}",
                body={"content": record.render()},
            )
        view = m.project(m.MemoryView, row)
        self.s.record_memory("create" if existing is None else "update", view)
        return m.ExternalDefectRecorded(
            id=view.id,
            overview=view.overview,
            merged=existing is not None,
            item_ids=list(record.item_ids),
            blocked_item_ids=list(record.blocked_item_ids),
            eval_ids=list(record.eval_ids),
            not_kept=sorted(set(req.item_ids) - set(record.item_ids)),
        )

    # ------------------------------------------------------------ artifacts

    async def list_code_tools(self, req: m.NoArgs) -> list[m.CodeToolView]:
        return [
            m.project(m.CodeToolView, r)
            for r in _rows(await self.call("GET", f"{self.s.project}/code_tools"))
        ]

    async def get_code_tool(self, req: m.ById) -> m.CodeToolView:
        return m.project(
            m.CodeToolView,
            await self.call("GET", f"{self.s.project}/code_tools/{req.id}"),
        )

    async def list_skills(self, req: m.NoArgs) -> list[m.SkillView]:
        return [
            m.project(m.SkillView, r)
            for r in _rows(await self.call("GET", f"{self.s.project}/skills"))
        ]

    async def get_skill(self, req: m.ById) -> m.SkillView:
        return m.project(
            m.SkillView, await self.call("GET", f"{self.s.project}/skills/{req.id}")
        )

    async def get_skill_content(self, req: m.ById) -> m.SkillContent:
        return m.project(
            m.SkillContent,
            await self.call("GET", f"{self.s.project}/skills/{req.id}/content"),
        )

    async def list_available_tools(self, req: m.NoArgs) -> list[m.ToolSetView]:
        response = await self.call(
            "GET",
            f"{self.s.project}/available_tools",
            query_params={"task_id": self.s.task_id},
        )
        return [
            m.project(
                m.ToolSetView,
                s,
                tools=[m.project(m.ToolView, t) for t in _rows(s.get("tools"))],
            )
            for s in _rows(response)
        ] + await self._openenv_tool_sets()

    async def _openenv_tool_sets(self) -> list[m.ToolSetView]:
        """One set per OpenEnv server of the project, with the tools its
        environment serves. Kiln's `available_tools` leaves them out: it
        knows them only while an episode runs. So each server is asked, and
        one that does not answer gets a note, not an error."""
        try:
            servers = _rows(await self.call("GET", f"{self.s.project}/openenv_servers"))
        except KilnAPIError as exc:
            if exc.status_code in (404, 405):  # a Kiln with no OpenEnv servers
                return []
            raise
        # The servers are asked at once: a dead one waits for its connect
        # failure, and the others need not wait behind it.
        return list(await asyncio.gather(*(self._openenv_set(s) for s in servers)))

    async def _openenv_set(self, server: dict[str, Any]) -> m.ToolSetView:
        name = str(server.get("name") or server.get("id"))
        try:
            tools = await self._openenv_tools(str(server.get("id")))
        except KilnError as exc:  # an HTTP error, a timeout or a lost connection
            detail = exc.body if isinstance(exc, KilnAPIError) else exc
            note = f"the OpenEnv server did not list its tools: {detail!r}"
            return m.ToolSetView(type="openenv", set_name=name, note=note[:500])
        return m.ToolSetView(
            type="openenv",
            set_name=name,
            tools=[
                m.ToolView(
                    id=t.get("tool_id"),
                    name=t.get("name"),
                    description=t.get("description"),
                    function_name=t.get("name"),
                )
                for t in tools
            ],
        )

    async def _openenv_tools(self, server_id: str) -> list[dict[str, Any]]:
        """The tools the OpenEnv server's environment serves, read from the
        running server (Kiln asks it; no episode starts). Read once per
        process; a failed read is not kept, so the next call asks again.

        The read is not retried, and it waits a little longer than Kiln's
        own connect timeout. A server that is down or does not answer then
        costs one wait, not the retry ladder's four."""
        if server_id not in self._openenv_lists:
            path = f"{self.s.project}/openenv_servers/{server_id}/tools"
            rows = await self.call(
                "GET", path, timeout_secs=OPENENV_LIST_TIMEOUT_SECS, retries=False
            )
            self._openenv_lists[server_id] = _rows(rows)
        return self._openenv_lists[server_id]

    async def get_tool_definition(self, req: m.ById) -> m.ToolDefinition:
        parts = openenv_tool_parts(req.id)
        if parts is not None:
            # Kiln's definition endpoint answers "not found" for an OpenEnv
            # tool outside an episode, so the server itself is asked.
            server_id, tool_name = parts
            tools = await self._openenv_tools(server_id)
            tool = next((t for t in tools if t.get("name") == tool_name), None)
            if tool is None:
                served = ", ".join(sorted(str(t.get("name")) for t in tools))
                raise GatewayError(
                    f"OpenEnv server {server_id} serves no tool named"
                    f" {tool_name!r}; it serves: {served or 'no tools'}"
                )
            return m.ToolDefinition(
                definition={
                    "tool_id": req.id,
                    "function_name": tool_name,
                    "description": tool.get("description") or "",
                    "parameters": tool.get("input_schema") or {},
                }
            )
        row = await self.call("GET", f"{self.s.base}/tools/{req.id}/definition")
        return m.ToolDefinition(definition=row if isinstance(row, dict) else {})

    # ------------------------------------------------------------ RAG, documents

    async def list_rag_configs(self, req: m.NoArgs) -> list[m.RagConfigView]:
        rows = _rows(await self.call("GET", f"{self.s.project}/rag_configs"))
        return [_rag_view(r) for r in rows]

    async def get_rag_config(self, req: m.ById) -> m.RagConfigView:
        rag_id = req.id.removeprefix(RAG_TOOL_PREFIX)
        row = await self.call("GET", f"{self.s.project}/rag_configs/{rag_id}")
        return _rag_view(row if isinstance(row, dict) else {})

    async def rag_search(self, req: m.RagSearchRequest) -> list[m.RagSearchResult]:
        """What the RAG config's search tool returns for a query: the same
        retrieval a model's tool call gets. It embeds the query, so it costs
        one embedding call."""
        rag_id = req.id.removeprefix(RAG_TOOL_PREFIX)
        row = await self.call("GET", f"{self.s.project}/rag_configs/{rag_id}")
        if (block := await self._rag_documents_block(rag_id, row)) is not None:
            raise GatewayError(f"{req.id}: {block}")
        response = await self.call(
            "POST",
            f"{self.s.project}/rag_configs/{rag_id}/search",
            body={"query": req.query},
        )
        return [m.project(m.RagSearchResult, r) for r in _rows(response, "results")]

    async def list_documents(self, req: m.NoArgs) -> list[m.DocumentView]:
        rows = _rows(await self.call("GET", f"{self.s.project}/documents"))
        return [
            m.project(
                m.DocumentView,
                {**r, **(r.get("original_file") or {})},
                name=r.get("name_override") or r.get("friendly_name") or r.get("name"),
                tags=[str(t) for t in r.get("tags") or []],
            )
            for r in rows
        ]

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
        own = self._own_rag_configs()
        rag_rows = _rows(rag_rows)
        in_use = rag_lever.in_use_pairs(rag_rows, own)
        self.s.load_created()
        root = self.s.project_path
        tags = rag_lever.library_tags(root) if root is not None else {"": 0}

        def options(rows: Any, part: str, kind: str | None) -> list[m.RagPartOption]:
            out = []
            for row in _rows(rows):
                if row.get("is_archived") is True:
                    continue
                part_id = str(row.get("id") or "")
                props = row.get("properties")
                extracted = allowed = note = None
                if part == "extractor" and root is not None:
                    scope = rag_lever.read_scope(root, part_id, None)
                    extracted = len(scope.documents) - len(scope.not_extracted)
                if part == "extractor":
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

    # ------------------------------------------------------------ Kiln task tools

    async def get_kiln_task_tool(self, req: m.ById) -> m.KilnTaskToolView:
        """The Kiln task a `kiln_task::` tool calls, and the run config it
        calls it with. Only the task's own fields and that one run config:
        the task's runs and evals can hold items of this task's held-out
        splits, so they are never read."""
        sub = await read_sub_agent(self.call, self.s.project_id, req.id)
        if sub is None:
            raise GatewayError(f"{req.id} is not a Kiln task tool")
        sub_base = f"{self.s.project}/tasks/{sub.task_id}"
        reqs = [
            m.project(m.Requirement, r) for r in _rows(sub.task.get("requirements"))
        ]
        view = m.KilnTaskToolView(
            tool_id=sub.tool_id,
            tool_name=sub.tool_name or None,
            tool_description=sub.tool_description or None,
            task=m.project(m.TaskView, sub.task, requirements=reqs),
        )
        rc_id, row = sub.run_config_id, sub.run_config
        if row is None:
            view.note = f"the tool's run config {rc_id or '(none)'} was not found"
            return view
        view.run_config = _rc_view(row)
        prompt_id = view.run_config.prompt_id
        if view.run_config.prompt is not None or not prompt_id:
            return view
        if prompt_reads_runs(prompt_id):
            # A generator such as few-shot or repairs builds its text from
            # the called task's stored runs, which the loop does not split:
            # one made while a held-out item was driven would show here.
            view.note = (
                f"the prompt is the generator {prompt_id!r}; its text is built"
                " from the task's stored runs, so it is not shown"
            )
            return view
        view.prompt = m.project(
            m.PromptText, await self.call("GET", f"{sub_base}/gen_prompt/{prompt_id}")
        )
        return view

    # ------------------------------------------------------------ writes

    def _policy_check(self, props: dict[str, Any], *, sub_agent: bool = False) -> None:
        if props.get("type", "kiln_agent") != "kiln_agent":
            raise GatewayError("only kiln_agent run configs can be created here")
        if self.s.policy is not None:
            refusal = self.s.policy.refusal(
                props.get("model_provider_name"),
                props.get("model_name"),
                sub_agent=sub_agent,
            )
            if refusal is not None:
                raise GatewayError(refusal)

    async def _sub_agent_check(self, props: dict[str, Any]) -> None:
        """The rules for the sub-agents a run config of the subject task
        attaches, and for the sub-agents of those, three levels down: each
        `kiln_task::` tool is a Kiln task tool of this project, its task is
        not the subject task, and the run config it pins exists and is
        inside the model policy. The model policy is about where the task's
        data is sent, and a sub-agent's input is the task's data."""
        # The checks need the tool server and the pinned run config, not the
        # called task's own record.
        tree = await read_sub_agent_tree(
            self.call, self.s.project_id, props, with_task=False
        )
        for tool_id, sub in tree.items():
            if sub is None:
                raise GatewayError(f"{tool_id} is not a Kiln task tool of this project")
            if sub.task_id == self.s.task_id:
                raise GatewayError(
                    f"{tool_id} calls the subject task itself; a sub-agent is"
                    " another task"
                )
            if sub.run_config is None:
                raise GatewayError(
                    f"{tool_id}: its run config {sub.run_config_id or '(none)'}"
                    " was not found, so every call of the tool would fail"
                )
            self._sub_agent_policy(sub)

    def _sub_agent_policy(self, sub: SubAgent) -> None:
        if self.s.policy is None:
            return
        refusal = self.s.policy.refusal(*sub.pair, sub_agent=True)
        if refusal is not None:
            raise GatewayError(f"sub-agent tool {sub.tool_id}: {refusal}")

    async def _rag_documents_block(self, rag_id: str, row: Any) -> str | None:
        """The document check's block for one RAG config as the API gives it
        (`rag_lever.check_documents`), or None. Read once per process, in a
        worker thread. A search, a drive or a run config that reaches the
        config's documents is refused when one holds an eval item's input:
        its results would carry the item."""
        if rag_id not in self._rag_blocks:
            row = row if isinstance(row, dict) else {}
            extractor = row.get("extractor_config")
            extractor_id = (
                extractor.get("id") if isinstance(extractor, dict) else None
            ) or row.get("extractor_config_id")
            findings = await asyncio.to_thread(
                rag_lever.check_documents,
                self.s.project_path,
                self.s.task_id,
                str(extractor_id or ""),
                row.get("tags"),
            )
            self._rag_blocks[rag_id] = findings.block
        return self._rag_blocks[rag_id]

    async def _rag_check(self, props: dict[str, Any]) -> None:
        """The rules for the RAG tools a run config attaches: each is a RAG
        config of this project, no document it searches holds an eval
        item's input, and one that this run created has a complete index. A
        search of a config with no index returns nothing, so the arm would
        measure the parent. An archived config is allowed: Kiln still runs
        its search tool, and a baseline can attach one."""
        own = set(self._own_rag_configs()) if rag_lever.rag_tool_ids(props) else set()
        for tool_id in rag_lever.rag_tool_ids(props):
            rag_id = rag_lever.rag_config_id(tool_id)
            try:
                row = await self.call("GET", f"{self.s.project}/rag_configs/{rag_id}")
            except KilnAPIError as exc:
                if exc.status_code != 404:
                    raise
                row = None
            if not isinstance(row, dict):
                raise GatewayError(f"{tool_id} is not a RAG config of this project")
            if (block := await self._rag_documents_block(rag_id, row)) is not None:
                raise GatewayError(f"{tool_id}: {block}")
            if rag_id in own and not (await self._rag_index_view(rag_id)).complete:
                raise GatewayError(
                    f"the index of {tool_id} is not complete; call"
                    " index_rag_config with its id, then create the run config"
                )

    async def _template_check(self, template: str) -> tuple[bool, str | None]:
        """Kiln's compile check of a Jinja template: (valid, the error)."""
        row = await self.call(
            "POST",
            "/api/validate_input_transform_template",
            body={"template": template},
        )
        row = row if isinstance(row, dict) else {}
        return bool(row.get("valid")), _text(row.get("error"), 1000)

    def _render_on_train(
        self, template: str, sample_id: str | None = None
    ) -> RenderReport:
        """The template rendered on every train input on disk that one call
        can drive (`input_transform.render_on_inputs`)."""
        inputs = {
            item_id: inp.structured if inp.structured is not None else inp.plaintext
            for item_id, inp in self._inputs_on_disk().items()
            if not inp.multi_turn
        }
        if sample_id is not None and sample_id not in inputs:
            raise GatewayError(f"{sample_id} is not a train item this gateway can read")
        return render_on_inputs(template, inputs, sample_id)

    async def _multi_turn_for_transform(self) -> bool:
        """Is the task multi-turn? Read for the input transform rules, which
        fail closed: a task that cannot be read refuses, so a multi-turn
        task never gets a new template on a read error."""
        try:
            task = await self.call("GET", self.s.base)
        except KilnError as exc:
            raise GatewayError(
                f"the task could not be read to check its turn mode ({exc}); try again"
            ) from exc
        return isinstance(task, dict) and task.get("turn_mode") == MULTI_TURN_MODE

    async def validate_input_transform(
        self, req: m.InputTransformValidate
    ) -> m.InputTransformValidation:
        """Does Kiln compile the template, does the lever apply to this
        task, and does the template render on every train input? No run
        config is made, and no model is called."""
        problem = transform_problem({"type": "jinja", "template": req.template})
        if problem is not None:
            raise GatewayError(problem)
        try:
            valid, error = await self._template_check(req.template)
        except KilnError as exc:
            raise GatewayError(
                f"Kiln could not check the template: {exc}. The Kiln server"
                " needs the route POST /api/validate_input_transform_template."
            ) from exc
        applies = not await self._multi_turn_for_transform()
        notes = [] if applies else [f"{MULTI_TURN_REFUSAL}."]
        report = RenderReport()
        if valid and applies:
            report = self._render_on_train(req.template, req.item_id)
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

    async def _input_transform_check(self, props: dict[str, Any]) -> None:
        """The rules of the input transform lever on a new run config.

        Null needs no check. A value must be a Jinja template in Kiln's
        shape (`input_transform.transform_problem`). A transform that a run
        config of the task already has is copied, and it passes: on every
        lever but this one, the build copies the parent's transform. A NEW
        transform is refused on a multi-turn task. Kiln's compile check
        runs on its template first, so the refusal names the error. Then
        the template is rendered on every train input: one that fails on
        an input is refused, because that item's run would fail."""
        transform = transform_of(props)
        if transform is None:
            return
        problem = transform_problem(transform)
        if problem is not None:
            raise GatewayError(problem)
        if any(
            transform_of(row.get("run_config_properties")) == transform
            for row in await self._run_configs()
        ):
            return
        if await self._multi_turn_for_transform():
            raise GatewayError(
                f"{MULTI_TURN_REFUSAL}. Copy the parent's {TRANSFORM_KEY} as it is."
            )
        try:
            valid, error = await self._template_check(transform["template"])
        except KilnError:
            valid, error = True, None  # Kiln compiles it again when it saves it
        if not valid:
            raise GatewayError(
                f"{TRANSFORM_KEY}.template is not a valid Jinja2 template: {error}"
            )
        report = self._render_on_train(transform["template"])
        if report.failures:
            raise GatewayError(
                f"{TRANSFORM_KEY}: {report.failure_line}. A field that an input"
                " does not have is an error: guard it with `is defined` or"
                " `| default(...)`."
            )

    async def _tool_lock_check(self, props: dict[str, Any]) -> None:
        """Refuse a run config that drops, replaces or wraps a tool the
        owner locked (`restrictions.ToolLock`). A code tool that cannot be
        read is refused with Kiln's error: the lock is never skipped."""
        lock = self.s.tool_lock
        if not lock:
            return
        tools = run_config_tool_ids(props)
        refusal = lock.dropped(tools)
        if refusal is not None:
            raise GatewayError(refusal)
        for tool_id in lock.new_code_tools(tools):
            row = await self.call("GET", f"{self.s.project}/code_tools/{tool_id}")
            allowlist = row.get("tool_allowlist") if isinstance(row, dict) else None
            refusal = lock.wraps(allowlist)
            if refusal is not None:
                raise GatewayError(f"code tool {tool_id}: {refusal}")
        # A new sub-agent may not call a locked tool either: the subject
        # could reach it through the sub-agent, as through a wrapper.
        refusal = await sub_agent_lock_refusal(
            self.call, self.s.project_id, lock, tools
        )
        if refusal is not None:
            raise GatewayError(refusal)

    async def _tools_of(self, tool_id: str, cache: dict[str, list[str]]) -> list[str]:
        """The tools that `tool_id` can call, read once per check: the stored
        allowlist of a `kiln_tool::code::<id>` tool, or the tools of the run
        config that a `kiln_task::<id>` tool calls its task with."""
        if tool_id not in cache:
            if tool_id.startswith(CODE_TOOL_PREFIX):
                code_tool_id = tool_id[len(CODE_TOOL_PREFIX) :]
                row = await self.call(
                    "GET", f"{self.s.project}/code_tools/{code_tool_id}"
                )
                allowlist = row.get("tool_allowlist") if isinstance(row, dict) else None
                cache[tool_id] = (
                    [str(t) for t in allowlist] if isinstance(allowlist, list) else []
                )
            else:
                cache[tool_id] = await self._kiln_task_tool_ids(
                    tool_id[len(KILN_TASK_TOOL_PREFIX) :]
                )
        return cache[tool_id]

    async def _kiln_task_tool_ids(self, server_id: str) -> list[str]:
        """The tools of the run config that the Kiln task tool `server_id`
        calls its task with. Empty when the record is not a Kiln task tool,
        or when its run config is not found: the tool then calls nothing.
        Only the saved record and the called task's run configs are read, as
        in `get_kiln_task_tool` (`sub_agents.read_sub_agent`, the one reader
        of the record)."""
        try:
            sub = await read_sub_agent(
                self.call, self.s.project_id, server_id, with_task=False
            )
        except KilnAPIError as exc:
            if exc.status_code != 404:
                raise
            sub = None  # no such tool server: it calls nothing
        return _rc_tool_ids(sub.properties) if sub is not None else []

    async def _state_reach(
        self, tool_id: str, seen: set[str], cache: dict[str, list[str]]
    ) -> list[str] | None:
        """The path from `tool_id` to a tool that reads or writes Kiln's own
        state (`_state_tool`), or None. A code tool reaches what its stored
        allowlist reaches. A Kiln task tool reaches what the tools of its
        run config reach: the called task's agent can call them. Both at
        any depth. `seen` holds the tools already searched from the same
        start, so a cycle ends."""
        if _state_tool(tool_id):
            return [tool_id]
        if (
            not tool_id.startswith((CODE_TOOL_PREFIX, KILN_TASK_TOOL_PREFIX))
            or tool_id in seen
        ):
            return None
        seen.add(tool_id)
        for inner in await self._tools_of(tool_id, cache):
            path = await self._state_reach(inner, seen, cache)
            if path is not None:
                return [tool_id, *path]
        return None

    async def _state_tools(self, tool_ids: list[str]) -> dict[str, list[str]]:
        """Each tool of `tool_ids` that reaches Kiln's own state, with its
        path."""
        cache: dict[str, list[str]] = {}
        found: dict[str, list[str]] = {}
        for tool_id in dict.fromkeys(tool_ids):
            path = await self._state_reach(tool_id, set(), cache)
            if path is not None:
                found[tool_id] = path
        return found

    async def _allowlist_check(self, allowlist: list[str]) -> None:
        """Refuse a code tool allowlist that reaches Kiln's own state. A
        code tool runs the agent's own code, so no baseline exception
        applies here."""
        found = await self._state_tools(allowlist)
        if found:
            paths = "; ".join(" -> ".join(p) for p in found.values())
            raise GatewayError(
                f"a code tool cannot allowlist {STATE_TOOL_KINDS}, or a code"
                f" tool or a Kiln task tool that reaches one: {paths}. These"
                " tools read and write the loop's own records. Allowlist the"
                " subject task's tools only"
            )

    async def _baseline_tool_ids(self) -> tuple[str | None, set[str]]:
        """The baseline run config's id and tools, read from the task's
        `baseline` memory record (its `rc_<id>` tag). No record, or a record
        that does not name one run config: no id and no tools."""
        page = await self.call(
            "GET",
            f"{self.s.project}/memories",
            query_params={
                "scope": f"task::{self.s.task_id}",
                "tags": [memory_schema.RecordKind.BASELINE.value],
                "limit": 1,
                "offset": 0,
            },
        )
        rows = _rows(page if isinstance(page, dict) else {}, "listings")
        rc_ids = (
            memory_schema.rc_ids_from_tags(rows[0].get("tags") or []) if rows else []
        )
        if len(rc_ids) != 1:
            return None, set()
        rc = next(
            (r for r in await self._run_configs() if str(r.get("id")) == rc_ids[0]),
            None,
        )
        props = (rc or {}).get("run_config_properties")
        return rc_ids[0], set(_rc_tool_ids(props if isinstance(props, dict) else {}))

    async def _rc_tools_check(self, props: dict[str, Any]) -> None:
        """Refuse a new run config that adds a tool which reaches Kiln's own
        state. A tool the baseline run config already has may stay: the
        subject agent can use Kiln memory by design, and a candidate must be
        able to keep what its baseline has."""
        found = await self._state_tools(_rc_tool_ids(props))
        if not found:
            return
        baseline_id, kept = await self._baseline_tool_ids()
        added = {t: p for t, p in found.items() if t not in kept}
        if added:
            paths = "; ".join(" -> ".join(p) for p in added.values())
            baseline = (
                f"the baseline run config {baseline_id} does not have"
                if baseline_id
                else "no baseline run config was found to have"
            )
            raise GatewayError(
                f"a new run config cannot add {STATE_TOOL_KINDS}, or a code"
                f" tool or a Kiln task tool that reaches one, which {baseline}:"
                f" {paths}."
                " These tools read and write the loop's own records. A tool"
                " the baseline run config has may stay"
            )

    async def _read(self, path: str) -> Any:
        """A GET whose failure must not stop a write: None then."""
        try:
            return await self.call("GET", path)
        except (KilnError, GatewayError):
            return None

    async def _output_mode_check(
        self, props: dict[str, Any], parent: dict[str, Any] | None
    ) -> list[str]:
        """The output-mode rules of a new run config
        (`kiln_harness_tuner.output_modes`). Sets `structured_output_mode` on
        `props` when it is not given, refuses a mode that cannot run, and
        returns the notes for the answer. `parent` holds the properties of
        the parent run config that `_inherit` found."""
        provider, model = props.get("model_provider_name"), props.get("model_name")
        default = output_modes.server_default(
            await self._read("/api/available_models"), provider, model
        )
        swapped = parent is not None and any(
            props.get(k) != parent.get(k) for k in output_modes.PAIR_KEYS
        )
        tools = bool(output_modes.attached_tools(props))
        choice = output_modes.swap_mode(
            output_modes.mode_of(parent), default, provider=provider, tools=tools
        )
        notes: list[str] = []
        mode = output_modes.mode_of(props)
        if mode is None:
            if parent is not None and not swapped and output_modes.mode_of(parent):
                choice = output_modes.ModeChoice(
                    output_modes.mode_of(parent),
                    "the parent's mode: the model and the provider are the parent's",
                )
            if choice.mode is None:
                raise GatewayError(
                    "run_config_properties names no structured_output_mode, and"
                    f" Kiln's model list gives no default for {model} on"
                    f" {provider}. Name one: " + ", ".join(output_modes.MODES) + "."
                )
            mode = props["structured_output_mode"] = choice.mode
            notes.append(
                f"structured_output_mode was not given: set to {mode} ({choice.why})."
            )
        task = await self._read(self.s.base)
        refused = output_modes.refusal(
            props,
            structured=bool(task.get("output_json_schema"))
            if isinstance(task, dict)
            else None,
            default=default,
        )
        if refused is not None:
            raise GatewayError(refused)
        kept = swapped and mode == output_modes.mode_of(parent)
        if kept and choice.mode and choice.mode != mode:
            notes.append(
                "This run config changes the model or the provider of its"
                f" parent and keeps the parent's structured_output_mode, {mode}."
                f" The mode of the new pair is {choice.mode} ({choice.why})."
                f" Keep {mode} only when the experiment tests the output mode."
                " Else make the run config again, with structured_output_mode"
                " left out."
            )
        return notes

    async def create_run_config(self, req: m.RunConfigCreate) -> m.RunConfigCreated:
        self._policy_check(req.run_config_properties)
        # The owner's lock first: a dropped tool is refused with no Kiln
        # read. The tools are the request's own (`tools_config` is not
        # carried from the parent).
        await self._tool_lock_check(req.run_config_properties)
        body = req.model_dump(exclude_none=True)
        carried, parent = await self._inherit(body)
        # After the carry: these checks read the properties that are sent.
        props = body["run_config_properties"]
        await self._rc_tools_check(props)
        await self._sub_agent_check(props)
        await self._input_transform_check(props)
        await self._rag_check(props)
        notes = await self._output_mode_check(props, parent)
        row = await self.call("POST", f"{self.s.base}/run_configs", body=body)
        view = _rc_view(row if isinstance(row, dict) else {})
        view.notes = notes
        return m.RunConfigCreated(**view.model_dump(), carried_properties=carried)

    async def _inherit(self, body: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        """Take from the parent run config (the first `derived_from_ids` id
        that is a run config of the task) each property that the request
        leaves out and the tuner does not manage (`rc_inherit`). Returns
        the names carried, and the parent's properties. A request with no
        such parent is refused: the
        carry and the checks of the parent's settings need it."""
        ids = (body.get("provenance") or {}).get("derived_from_ids") or []
        ids = [str(i) for i in ids] if isinstance(ids, list) else []
        rows = {str(r.get("id")): r for r in await self._run_configs()} if ids else {}
        parent = next((rows[i] for i in ids if i in rows), None)
        props = (parent or {}).get("run_config_properties")
        if not isinstance(props, dict):
            raise GatewayError(
                "name the parent run config in provenance.derived_from_ids: the"
                " new run config takes the parent's settings that the view does"
                " not show"
            )
        try:
            body["run_config_properties"], carried = inherit(
                props, body["run_config_properties"], MANAGED_RC_PROPS
            )
        except InheritError as exc:
            raise GatewayError(str(exc)) from exc
        return carried, props

    async def rename_run_config(self, req: m.RunConfigRename) -> m.RunConfigView:
        body = req.model_dump(exclude_none=True, exclude={"id"})
        row = await self.call("PATCH", f"{self.s.base}/run_configs/{req.id}", body=body)
        return _rc_view(row if isinstance(row, dict) else {})

    async def create_prompt(self, req: m.PromptCreate) -> m.PromptView:
        row = await self.call(
            "POST", f"{self.s.base}/prompts", body=req.model_dump(exclude_none=True)
        )
        return m.project(m.PromptView, row)

    async def run_task(self, req: m.RunTaskRequest) -> m.TaskRunView:
        """Drive a saved run config on ONE train item. The input comes from
        the item itself, never from the caller.

        A multi-turn task, a run config with an OpenEnv tool, or an item with
        an `openenv_reset` is driven as a one-item TRAIN eval job
        (`kiln_harness_tuner.job_drives`): the run endpoint starts no OpenEnv episode
        and no simulated user. That task run is the job's trace, so it
        carries no caller tags."""
        _tags_ok(req.tags, self.s)
        self.s.load_created()
        inputs = self._inputs_on_disk()
        if req.item_id not in inputs:
            raise GatewayError(
                f"{req.item_id} is not a train item this gateway can drive"
            )
        rc = next(
            (
                r
                for r in await self._run_configs()
                if str(r.get("id")) == req.run_config_id
            ),
            None,
        )
        if rc is None:
            raise GatewayError(f"no run config {req.run_config_id}")
        props = rc.get("run_config_properties") or {}
        self._policy_check(props)
        await self._sub_agent_check(props)
        await self._rag_check(props)
        inp = inputs[req.item_id]
        driver = self._driver()
        if await driver.needed([props], [inp]):
            return await self._run_task_by_job(req, driver, props)
        body: dict[str, Any] = {
            "run_config_properties": props,
            "task_run_config_id": req.run_config_id,
            "tags": [GATEWAY_RUN_TAG, *req.tags],
        }
        if inp.structured is not None:
            body["structured_input"] = inp.structured
        else:
            body["plaintext_input"] = inp.plaintext or ""
        run = await self.call("POST", f"{self.s.base}/run", body=body)
        run = run if isinstance(run, dict) else {}
        if run.get("id"):
            self.s.record(str(run["id"]), "task_run", "train", req.item_id)
        return await self._driven_view(run, req.item_id, props)

    async def _driven_view(
        self, run: dict[str, Any], item_id: str, props: dict[str, Any]
    ) -> m.TaskRunView:
        """The view of a run this operation drove, with what its trace
        shows of sub-agents: the calls (a failed call included), and the
        usage of the sub-agents' own runs beside the run's `usage`, never
        added to it. Only the `usage` and the trace of a sub-agent's run
        are read."""
        reach = (
            NO_REACH
            if calls_no_tool(run)
            else await read_sub_agent_reach(self.call, self.s.project_id, props)
        )
        info = await read_sub_agent_usage(
            self.call, self.s.project_id, run, reach=reach
        )
        view = self._run_view(run, item_id)
        if isinstance(run.get("trace"), list):
            view.sub_agent_calls = info.calls
        view.sub_agent_usage = _usage(info.usage)
        view.sub_agent_note = info.note or None
        return view

    async def _run_task_by_job(
        self, req: m.RunTaskRequest, driver: EvalJobDriver, props: dict[str, Any]
    ) -> m.TaskRunView:
        eval_id = self._train_eval_of(req.item_id)
        if eval_id is None:
            raise GatewayError(f"{req.item_id} is in no eval's train split")
        outcome = await driver.drive(req.run_config_id, req.item_id, eval_id, "train")
        if outcome.run is None:
            raise GatewayError(f"the drive of {req.item_id} failed: {outcome.error}")
        run = outcome.run
        if run.get("id"):
            self.s.record(str(run["id"]), "task_run", "train", req.item_id)
        return await self._driven_view(run, req.item_id, props)

    async def create_sub_agent(self, req: m.SubAgentCreate) -> m.SubAgentCreated:
        """A new sub-agent of the subject task: a new single-turn task in
        the same project, ONE run config on it, and the `kiln_task::` tool
        that calls the task with that run config. Nothing existing changes:
        the subject task gets the tool only when a new run config attaches
        its id.

        Every check runs before the first write. The sub-agent's model is
        held to the model policy, as the subject's is. Its run config
        cannot attach another sub-agent, or a tool that reaches Kiln's own
        state at any depth (`_state_tools`, as for the subject), or set an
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
            raise GatewayError(
                f"a sub-agent's prompt cannot be the generator"
                f" {props['prompt_id']!r}: it builds its text from the task's"
                " stored runs. Put the instructions in `instruction`"
            )
        if transform_of(props) is not None:
            # Code checks a template on the subject task's train inputs. A
            # sub-agent's input is the arguments of a tool call, which no
            # train item holds, so a template here would reach Kiln
            # unchecked.
            raise GatewayError(
                f"a sub-agent's run config cannot set {TRANSFORM_KEY}: code"
                " checks a template only on the subject task's train inputs."
                " Leave it out, and put the input's form in `input_json_schema`"
            )
        refused = [
            t
            for t in tool_ids_of(props)
            if t.startswith(SUB_AGENT_REFUSED_TOOL_PREFIXES)
        ]
        if refused:
            raise GatewayError(
                f"a sub-agent's run config cannot attach {', '.join(refused)}:"
                " no sub-agent of a sub-agent"
            )
        # No baseline exception: the sub-agent is new, so it has nothing to
        # keep.
        state = await self._state_tools(list(tool_ids_of(props)))
        if state:
            paths = "; ".join(" -> ".join(p) for p in state.values())
            raise GatewayError(
                f"a sub-agent's run config cannot attach {STATE_TOOL_KINDS}, or"
                f" a code tool that reaches one: {paths}. These tools read and"
                " write the loop's own records"
            )
        # The owner's tool lock: the sub-agent may not call a locked tool,
        # directly or through a code tool.
        refusal = await sub_agent_props_lock_refusal(
            self.call, self.s.project_id, self.s.tool_lock, props
        )
        if refusal is not None:
            raise GatewayError(f"a sub-agent's run config: {refusal}")
        notes = await self._sub_agent_mode(props, req.output_json_schema is not None)
        run = self.s.run_dir.name if self.s.run_dir is not None else "a run"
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
        task = await self.call("POST", f"{self.s.project}/tasks", body=task_body)
        task_id = str((task if isinstance(task, dict) else {}).get("id") or "")
        if not task_id:
            raise GatewayError("the sub-agent's task was not created (no id returned)")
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
            raise GatewayError(
                f"{made}, but its run config was refused: {exc.body!r}"[:1500]
            ) from exc
        rc = rc if isinstance(rc, dict) else {}
        rc_id = str(rc.get("id") or "")
        if not rc_id:
            raise GatewayError(f"{made}, but its run config was not created")
        self.s.record(
            f"{SUB_AGENT_RUN_CONFIG_KIND}:{rc_id}",
            SUB_AGENT_RUN_CONFIG_KIND,
            "meta",
            task_id,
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
            raise GatewayError(
                f"{made} with the run config {rc_id}, but the tool was refused:"
                f" {exc.body!r}"[:1500]
            ) from exc
        server_id = str((server if isinstance(server, dict) else {}).get("id") or "")
        if not server_id:
            raise GatewayError(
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
                raise GatewayError(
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
            raise GatewayError(refused)
        return notes

    async def create_code_tool(self, req: m.CodeToolCreate) -> m.CodeToolView:
        # A wrapper of a locked tool is refused here, before it exists, and
        # again when a run config attaches one (`_tool_lock_check`).
        refusal = self.s.tool_lock.wraps(req.tool_allowlist)
        if refusal is not None:
            raise GatewayError(refusal)
        await self._allowlist_check(req.tool_allowlist)
        row = await self.call(
            "POST",
            f"{self.s.project}/code_tools",
            body=req.model_dump(exclude_none=True),
        )
        return m.project(m.CodeToolView, row)

    async def archive_code_tool(self, req: m.Archive) -> m.CodeToolView:
        if req.archived and f"{CODE_TOOL_PREFIX}{req.id}" in self.s.tool_lock.locked:
            raise GatewayError(
                f"the owner locked code tool {req.id}: it may not be archived"
            )
        row = await self.call(
            "POST",
            f"{self.s.project}/code_tools/{req.id}/archive",
            body={"archived": req.archived},
        )
        return m.project(m.CodeToolView, row)

    async def test_code_tool(self, req: m.CodeToolTestRequest) -> m.CodeToolTest:
        await self._allowlist_check(req.tool_allowlist)
        row = await self.call(
            "POST",
            f"{self.s.project}/test_code_tool",
            body=req.model_dump(exclude_none=True),
        )
        row = row if isinstance(row, dict) else {}
        entries: list[m.ToolCallEntry] = []
        for entry in row.get("tool_call_log") or []:
            # Documented as a list of {value: [entry, …]}; seen flat too.
            inner = entry.get("value") if isinstance(entry, dict) else None
            for e in inner if isinstance(inner, list) else [entry]:
                if isinstance(e, dict):
                    entries.append(
                        m.project(
                            m.ToolCallEntry,
                            e,
                            arguments=e.get("arguments")
                            if isinstance(e.get("arguments"), dict)
                            else {},
                        )
                    )
        text = {
            k: None if row.get(k) is None else str(row.get(k))
            for k in ("result", "error", "traceback", "stdout", "stderr")
        }
        return m.CodeToolTest(
            **text,
            not_trusted=row.get("not_trusted") is True,
            tool_call_log=entries,
            duration_ms=row.get("duration_ms")
            if isinstance(row.get("duration_ms"), int)
            else None,
        )

    async def trust_code_tools(self, req: m.NoArgs) -> m.Pong:
        await self.call("POST", f"{self.s.project}/add_code_trust")
        return m.Pong(ok=True)

    async def archive_skill(self, req: m.Archive) -> m.SkillView:
        if req.archived and f"{SKILL_TOOL_PREFIX}{req.id}" in self.s.tool_lock.locked:
            raise GatewayError(
                f"the owner locked skill {req.id}: it may not be archived"
            )
        row = await self.call(
            "PATCH",
            f"{self.s.project}/skills/{req.id}",
            body={"is_archived": req.archived},
        )
        return m.project(m.SkillView, row)

    # ------------------------------------------------------------ RAG configs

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
            complete=rag_lever.index_complete(progress),
            documents=count(progress, "total_document_count"),
            documents_done=count(progress, "total_document_completed_count"),
            chunks=count(progress, "total_chunk_count"),
            chunks_indexed=count(progress, "total_chunk_completed_count"),
            errors=rag_lever.progress_errors(stream or {}),
            note=note,
        )

    async def _index_rag_config(self, rag_id: str) -> m.RagIndexView:
        """Run Kiln's index of one RAG config and wait for it, at most
        `INDEX_WAIT_TIMEOUT_SECS`. Kiln skips every step a document already
        went through, so a second run goes on from the first."""
        note = None
        stream: dict[str, Any] = {}
        try:
            # The route streams a line per step, and each line restarts the
            # client's read timeout: the bound on the whole wait is here.
            body = await asyncio.wait_for(
                self.call(
                    "GET",
                    f"{self.s.project}/rag_configs/{rag_id}/run",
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
                " index_rag_config with this id to go on."
            )
        except KilnAPIError as exc:
            # The config exists: the caller still gets its id and state.
            note = f"Kiln refused the index run: {exc.body!r}"[:500]
        view = await self._rag_index_view(rag_id, stream, note)
        if not view.complete and view.note is None:
            view.note = (
                "the index is not complete. Read `errors`, then call"
                " index_rag_config with this id to run it again."
            )
        return view

    def _own_rag_config(self, rag_id: str, what: str) -> str:
        rag_id = rag_lever.rag_config_id(rag_id)
        if rag_id not in self._own_rag_configs():
            raise GatewayError(
                f"RAG config {rag_id} was not created through this gateway in"
                f" this run; {what} only a RAG config that create_rag_config made"
            )
        return rag_id

    async def index_rag_config(self, req: m.ById) -> m.RagIndexView:
        """Run the index of a RAG config this run created again, and give
        its state. For a create whose index did not end or had errors."""
        return await self._index_rag_config(
            self._own_rag_config(req.id, "this operation indexes")
        )

    async def archive_rag_config(self, req: m.Archive) -> m.RagConfigView:
        rag_id = self._own_rag_config(req.id, "this operation archives")
        if req.archived:
            tool_id = f"{RAG_TOOL_PREFIX}{rag_id}"
            attached = [
                str(r.get("id"))
                for r in await self._run_configs()
                if tool_id in rag_lever.rag_tool_ids(r.get("run_config_properties"))
            ]
            if attached:
                raise GatewayError(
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
        raise GatewayError(f"no {what} config {part_id} in this project")

    async def _rag_model_offered(
        self, path: str, provider: str, model: str, what: str
    ) -> None:
        offered = [
            f"{entry.get('provider_id')}/{row.get('id')}"
            for entry in _rows(await self.call("GET", path))
            for row in _rows(entry.get("models"))
        ]
        if f"{provider}/{model}" not in offered:
            raise GatewayError(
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
        root = self.s.project_path
        if root is None:
            raise GatewayError(
                "this gateway has no project path, so it cannot read the"
                " documents that the RAG config would index"
            )
        own = self._own_rag_configs()
        if len(own) >= rag_lever.MAX_CREATED_PER_RUN:
            raise GatewayError(
                f"this run already created {len(own)} RAG configs, the most one"
                " run creates. Attach one of them, or archive none and plan"
                " the next variant in a later run"
            )
        extractor = await self._rag_part_row(
            "extractor_configs", req.extractor_config_id, "extractor"
        )
        if extractor.get("is_archived") is True:
            raise GatewayError(
                f"extractor config {req.extractor_config_id} is archived"
            )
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
                raise GatewayError(refusal)
        # The documents: extracted, inside the index budget, and with no
        # eval item among them.
        scope = rag_lever.read_scope(root, req.extractor_config_id, req.tags)
        if not scope.documents:
            raise GatewayError(
                "no document of the library carries "
                + (f"one of the tags {req.tags}" if req.tags else "any tag or text")
                + ": the RAG config would index nothing"
            )
        missing = scope.not_extracted
        if missing:
            raise GatewayError(
                f"{len(missing)} of the {len(scope.documents)} document(s) to"
                f" index have no extraction for extractor config"
                f" {req.extractor_config_id} (document"
                f" {', '.join(missing[: rag_lever.FINDING_IDS])}). The tuner"
                " starts no extraction. Take an extractor config that has"
                " extracted them (list_rag_parts), index fewer documents"
                " (`tags`), or ask the owner to run the extraction in Kiln"
            )
        plan = rag_lever.index_plan(
            scope,
            chunker_id=req.chunker_config_id,
            embedding_id=req.embedding_config_id,
            semantic=semantic,
        )
        if (refusal := plan.refusal()) is not None:
            raise GatewayError(refusal)
        # The check reads files: off the event loop, so the server stays live.
        findings = await asyncio.to_thread(
            lambda: rag_lever.scan_documents(
                scope.documents, rag_lever.eval_item_texts(root, self.s.task_id)
            )
        )
        if findings.block is not None:
            raise GatewayError(findings.block)

        # The writes.
        run = self.s.run_dir.name if self.s.run_dir is not None else "a run"
        why = (
            f"Part of the RAG config {req.name}. Created by Kiln Harness Tuner ({run})."
        )
        made: dict[str, str] = {}

        async def create(part: str, route: str, body: dict[str, Any]) -> str:
            try:
                row = await self.call("POST", f"{project}/{route}", body=body)
            except KilnAPIError as exc:
                left = f" It left: {made}." if made else ""
                raise GatewayError(
                    f"the new {part} config was refused: {exc.body!r}.{left}"[:1500]
                ) from exc
            part_id = str((row if isinstance(row, dict) else {}).get("id") or "")
            if not part_id:
                raise GatewayError(f"the new {part} config was not created")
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
        try:
            row = await self.call(
                "POST", f"{project}/rag_configs/create_rag_config", body=rag_body
            )
        except KilnAPIError as exc:
            left = f" Its new parts exist: {made}." if made else ""
            raise GatewayError(
                f"the RAG config was refused: {exc.body!r}.{left}"[:1500]
            ) from exc
        rag_id = str((row if isinstance(row, dict) else {}).get("id") or "")
        if not rag_id:
            raise GatewayError("the RAG config was not created (no id returned)")
        self.s.record(
            f"{rag_lever.RAG_CONFIG_KIND}:{rag_id}", rag_lever.RAG_CONFIG_KIND, "meta"
        )
        index = await self._index_rag_config(rag_id)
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
                else "The index is not complete: create_run_config refuses"
                " tool_id until index_rag_config says complete."
            ),
        )

    # ------------------------------------------------------------ eval build

    async def create_spec(self, req: m.SpecCreate) -> m.SpecView:
        row = await self.call(
            "POST", f"{self.s.base}/specs", body=req.model_dump(exclude_none=True)
        )
        return m.project(m.SpecView, row)

    def _own_eval(self, eval_id: str, what: str) -> str:
        """The split token of an eval THIS run's gateway created. Every other
        eval — the evals the loop measures with — is frozen: no items, no
        judge config, no change of its current config."""
        self.s.load_created()
        token = self.s.created.get(f"eval:{eval_id}")
        if token is None:
            raise GatewayError(
                f"eval {eval_id} was not created through this gateway in this"
                f" run; {what} only on an eval you created with create_eval"
            )
        return token[2]

    def _split_tag(self, eval_id: str, split: str) -> str:
        return f"kl_{self._own_eval(eval_id, 'items can be added')}_{split}"

    async def create_eval(self, req: m.EvalCreate) -> m.EvalView:
        """A new eval whose splits the GATEWAY assigns: `kl_<token>_test` as
        its eval set, `kl_<token>_train` as its train set. Its items are
        added with `add_eval_items`; only the train ones are ever readable."""
        token = secrets.token_hex(4)
        body = req.model_dump(exclude_none=True)
        body["eval_set_filter_id"] = f"tag::kl_{token}_test"
        row = await self.call("POST", f"{self.s.base}/create_evaluator", body=body)
        row = row if isinstance(row, dict) else {}
        eval_id = str(row.get("id") or "")
        if not eval_id:
            raise GatewayError("the eval was not created (no id returned)")
        await self.call(
            "PATCH",
            f"{self.s.base}/evals/{eval_id}",
            body={"train_set_filter_id": f"tag::kl_{token}_train"},
        )
        self.s.record(f"eval:{eval_id}", "eval", "meta", token)
        return self._eval_view(row)

    async def add_eval_items(self, req: m.EvalItemsCreate) -> list[m.Created]:
        self.s.load_created()
        tag = self._split_tag(req.eval_id, req.split)
        made: list[m.Created] = []
        for item in req.items:
            row = await self.call(
                "POST",
                f"{self.s.base}/runs",
                body={
                    "input": item.input,
                    "output": item.output,
                    "tags": [tag],
                    "model_name": req.model_name,
                    "model_provider": req.model_provider,
                    "adapter_name": "kiln_harness_tuner_gateway",
                },
            )
            item_id = str((row or {}).get("id") or "")
            if item_id:
                # val and test items are recorded so they are NEVER readable;
                # train items so they are.
                self.s.record(item_id, "eval_item", req.split, req.eval_id)
                made.append(m.Created(id=item_id, kind=f"{req.split} item"))
        return made

    def _judge_check(self, *providers: Any) -> None:
        """Refuse a judge on a provider that a restriction on providers or
        on data retention refuses: the judge reads the task's data."""
        if self.s.policy is None:
            return
        for provider in providers:
            refusal = self.s.policy.route_refusal(
                provider if isinstance(provider, str) else None
            )
            if refusal is not None:
                raise GatewayError(f"judge provider {provider}: {refusal}")

    async def create_eval_config(self, req: m.EvalConfigCreate) -> m.EvalConfigView:
        self._own_eval(req.eval_id, "a judge config can be created")
        self._judge_check(req.provider, req.properties.get("model_provider"))
        body = req.model_dump(exclude_none=True, exclude={"eval_id"})
        row = await self.call(
            "POST", f"{self.s.base}/evals/{req.eval_id}/create_eval_config", body=body
        )
        props = row.get("properties") if isinstance(row, dict) else None
        return m.project(
            m.EvalConfigView, row, properties=props if isinstance(props, dict) else {}
        )

    async def set_current_eval_config(self, req: m.SetCurrentConfig) -> m.Pong:
        self._own_eval(req.eval_id, "the current config can be set")
        await self.call(
            "POST",
            f"{self.s.base}/evals/{req.eval_id}/set_current_eval_config/{req.eval_config_id}",
        )
        return m.Pong(ok=True)

    async def test_judge(self, req: m.JudgeTestRequest) -> m.JudgeTest:
        self._judge_check(req.properties.get("model_provider"))
        row = await self.call(
            "POST",
            f"{self.s.base}/evals/{req.eval_id}/test_v2_eval",
            body={
                "properties": req.properties,
                "eval_input": {
                    "final_message": req.final_message,
                    "task_input": req.task_input,
                },
            },
        )
        row = row if isinstance(row, dict) else {}
        scores = row.get("scores")
        scores = scores if isinstance(scores, dict) else {}
        return m.JudgeTest(
            scores={
                str(k): (float(v) if isinstance(v, (int, float)) else None)
                for k, v in (scores or {}).items()
            },
            skipped_reason=_text(row.get("skipped_reason")),
            skipped_detail=_text(row.get("skipped_detail")),
            score_range_errors=[str(e) for e in row.get("score_range_errors") or []],
        )

    async def run_train_eval(self, req: m.TrainEvalRequest) -> m.JobView:
        """An eval job on TRAIN items only: split=train, item_ids limited to
        the eval's train items (all of them when none are named)."""
        self.s.load_created()
        train = self.s.train_items(req.eval_id)
        items = list(req.item_ids) if req.item_ids else sorted(train)
        outside = sorted(set(items) - train)
        if outside:
            raise GatewayError(f"not train items of eval {req.eval_id}: {outside[:5]}")
        if not items:
            raise GatewayError(f"eval {req.eval_id} has no train item to run")
        if (self.s.policy is not None and self.s.policy.restrictions) or (
            self.s.tool_lock
        ):
            # The stated restrictions only: a policy file's own rules leave
            # the baseline measurable, whatever its model.
            rc = next(
                (
                    r
                    for r in await self._run_configs()
                    if str(r.get("id")) == req.run_config_id
                ),
                None,
            )
            if rc is None:
                raise GatewayError(f"no run config {req.run_config_id}")
            props = rc.get("run_config_properties") or {}
            if self.s.policy is not None:
                provider = props.get("model_provider_name")
                refusal = self.s.policy.route_refusal(
                    provider if isinstance(provider, str) else None
                )
                if refusal is not None:
                    raise GatewayError(f"run config {req.run_config_id}: {refusal}")
            await self._tool_lock_check(props)
        eval_def = await self.call("GET", f"{self.s.base}/evals/{req.eval_id}") or {}
        config_id = eval_def.get("current_config_id")
        if not config_id:
            raise GatewayError(f"eval {req.eval_id} has no current eval config")
        job = await self.call(
            "POST",
            "/api/jobs/evals/run",
            body={
                "project_id": self.s.project_id,
                "task_id": self.s.task_id,
                "eval_id": req.eval_id,
                "eval_config_id": config_id,
                "run_config_id": req.run_config_id,
                "split": "train",
                "item_ids": items,
            },
        )
        job_id = str((job or {}).get("job_id") or (job or {}).get("id") or "")
        # The read timeout is above the wait `timeout`, so Kiln answers first.
        # The default 60 s read timeout would end the wait before the job does.
        records = await self.call(
            "POST",
            "/api/jobs/wait",
            body={"ids": [job_id], "timeout": TRAIN_EVAL_WAIT_TIMEOUT_SECS},
            timeout_secs=TRAIN_EVAL_WAIT_TIMEOUT_SECS + JOB_WAIT_MARGIN_SECS,
            retries=False,
        )
        record = records[0] if isinstance(records, list) and records else {}
        progress = record.get("progress") or {}
        return m.JobView(
            job_id=job_id,
            status=record.get("status"),
            success=progress.get("success"),
            error=progress.get("error"),
            total=progress.get("total"),
            error_message=_text((record.get("error") or {}).get("error"))
            if isinstance(record.get("error"), dict)
            else None,
        )

    # ------------------------------------------------------------ val readers

    async def get_val_summary(self, req: m.NoArgs) -> m.ValSummary:
        path = self.s.run_dir / VAL_SUMMARY_FILE if self.s.run_dir else None
        # The run folder is prepared with an empty file (the read fence must
        # deny it from the first session on), so empty means no gate yet.
        text = path.read_text() if path is not None and path.exists() else ""
        if not text.strip():
            return m.ValSummary(note="no promotion gate has run yet")
        data = json.loads(text)
        from kiln_harness_tuner.schemas import CandidateValTable

        tables = [
            CandidateValTable.model_validate(t).model_dump(mode="json")
            for t in data.get("candidates", [])
        ]
        return m.ValSummary(candidates=tables, note=str(data.get("note") or ""))

    async def compute_statistics(self, req: m.StatisticsRequest) -> m.Statistics:
        row = await self.call(
            "POST", "/api/statistics", body=req.model_dump(exclude_none=True)
        )
        row = row if isinstance(row, dict) else {}

        def number(v: Any) -> bool:
            return v is None or isinstance(v, (int, float, bool, str))

        return m.Statistics(
            values={
                str(k): v
                for k, v in row.items()
                if number(v) or (isinstance(v, list) and all(number(x) for x in v))
            }
        )


# ---- which operations, for which role -------------------------------------


@dataclass(frozen=True)
class Op:
    name: str
    request: type[BaseModel]
    summary: str


def _ops(*specs: tuple[str, type[BaseModel], str]) -> dict[str, Op]:
    return {n: Op(n, r, s) for n, r, s in specs}


OPS = _ops(
    ("ping", m.NoArgs, "Check the Kiln server answers."),
    ("get_task", m.NoArgs, "The task: instruction, requirements, schemas."),
    ("list_run_configs", m.NoArgs, "Every run config of the task."),
    ("get_run_config", m.ById, "One run config."),
    ("list_prompts", m.NoArgs, "The task's saved prompts."),
    ("get_prompt_text", m.ById, "The prompt text a prompt id renders."),
    (
        "list_models",
        m.ListModelsArgs,
        "Models with price, context, release date and tags, one row per model."
        " Only ready models unless include_not_available. Prices are USD per"
        " million tokens; median_* is the median across providers on models.dev.",
    ),
    (
        "get_model_details",
        m.ModelDetailsArgs,
        "Everything about one model: notes for agents, each provider's prices"
        " (USD per million tokens), capabilities and thinking levels.",
    ),
    (
        "list_providers",
        m.ListProvidersArgs,
        "Providers with their status, ready model count, tags and notes.",
    ),
    ("list_evals", m.NoArgs, "The task's evals, with their train item counts."),
    ("get_eval", m.ById, "One eval."),
    ("get_eval_config", m.EvalConfigRef, "One eval config (the judge)."),
    ("list_specs", m.NoArgs, "The task's specs."),
    ("get_spec", m.ById, "One spec."),
    (
        "get_train_results",
        m.TrainResultsRequest,
        "A run config's stored TRAIN results on one eval: per row the scores,"
        " cost and latency, and the path of the trace file (Grep and Read it).",
    ),
    (
        "get_task_run",
        m.ById,
        "One task run, when it is provably train; its trace is in a file.",
    ),
    ("list_train_items", m.TrainItemsRequest, "Train items, with their inputs."),
    (
        "get_train_expected",
        m.TrainExpectedRequest,
        "Train items' expected outputs (the eval input's reference) and tags,"
        " one page per call.",
    ),
    (
        "get_failure_cards",
        m.FailureCardsRequest,
        "One card per TRAIN item a run config fails on an eval: input, output,"
        " expected output, a matching success, and a reader's note.",
    ),
    ("memory_list", m.MemoryListRequest, "List memory records in the run's scopes."),
    ("memory_get", m.MemoryIdsRequest, "Memory records by id."),
    ("memory_summary", m.MemorySummaryRequest, "Counts per scope."),
    ("memory_create", m.MemoryCreate, "Write a memory record."),
    ("memory_update", m.MemoryUpdate, "Update a memory record."),
    (
        "record_external_defect",
        m.ExternalDefectReport,
        "Record a defect outside the harness (a broken tool, stale data, a"
        " quota), with the train items that show it. The report names it.",
    ),
    ("list_code_tools", m.NoArgs, "The project's code tools."),
    ("get_code_tool", m.ById, "One code tool, with its code."),
    ("list_skills", m.NoArgs, "The project's skills."),
    ("get_skill", m.ById, "One skill."),
    ("get_skill_content", m.ById, "One skill's SKILL.md."),
    ("list_available_tools", m.NoArgs, "The tools a run config can attach."),
    ("get_tool_definition", m.ById, "One tool's definition."),
    ("list_rag_configs", m.NoArgs, "The project's RAG configs and their stages."),
    ("get_rag_config", m.ById, "One RAG config (id, or its kiln_tool::rag:: id)."),
    (
        "rag_search",
        m.RagSearchRequest,
        "What a RAG config's search tool returns for a query (one embedding call).",
    ),
    ("list_documents", m.NoArgs, "The project's documents: names, kinds, tags."),
    (
        "list_rag_parts",
        m.NoArgs,
        "What a new RAG config can be made from: the project's extractor,"
        " chunker, embedding, search and reranker configs, the embedding and"
        " reranker models with the model policy's answer, and the limits.",
    ),
    (
        "get_kiln_task_tool",
        m.ById,
        "The task a kiln_task:: tool calls, and its run config and prompt.",
    ),
    (
        "create_run_config",
        m.RunConfigCreate,
        "A new run config (model policy, tool lock and output mode checked).",
    ),
    (
        "validate_input_transform",
        m.InputTransformValidate,
        "Check an input transform's Jinja template before create_run_config:"
        " does Kiln compile it, does the lever apply to this task, and does it"
        " render on every train input. Shows the rendered text of one item.",
    ),
    ("rename_run_config", m.RunConfigRename, "Rename a run config."),
    ("create_prompt", m.PromptCreate, "A new saved prompt."),
    (
        "create_sub_agent",
        m.SubAgentCreate,
        "A new sub-agent: a new task, its run config (model policy checked)"
        " and the kiln_task:: tool that calls it. Attach the tool id on a new"
        " run config.",
    ),
    ("run_task", m.RunTaskRequest, "Drive a run config on one train item."),
    ("create_code_tool", m.CodeToolCreate, "A new code tool."),
    ("archive_code_tool", m.Archive, "Archive a code tool."),
    ("test_code_tool", m.CodeToolTestRequest, "Dry-run code tool code."),
    ("trust_code_tools", m.NoArgs, "Trust the project's code tools to run."),
    ("archive_skill", m.Archive, "Archive a skill."),
    (
        "create_rag_config",
        m.RagConfigCreate,
        "A new RAG config from parts, indexed (model policy, index budget and"
        " documents checked). Attach its kiln_tool::rag:: id on a new run"
        " config.",
    ),
    (
        "index_rag_config",
        m.ById,
        "Run the index of a RAG config this run created again; its state.",
    ),
    ("archive_rag_config", m.Archive, "Archive a RAG config this run created."),
    ("create_spec", m.SpecCreate, "A new spec."),
    ("create_eval", m.EvalCreate, "A new eval, splits assigned by the gateway."),
    (
        "add_eval_items",
        m.EvalItemsCreate,
        "Items for a new eval's train, val or test split.",
    ),
    ("create_eval_config", m.EvalConfigCreate, "A judge config for an eval."),
    ("set_current_eval_config", m.SetCurrentConfig, "Make a config the eval's judge."),
    ("test_judge", m.JudgeTestRequest, "Score one given output with a judge config."),
    ("run_train_eval", m.TrainEvalRequest, "An eval job on train items only."),
    ("get_val_summary", m.NoArgs, "The gate's code-assembled val tables."),
    (
        "compute_statistics",
        m.StatisticsRequest,
        "Run a statistics operation on numbers.",
    ),
    (
        "get_answer_part",
        m.AnswerPartRequest,
        "The next piece of an answer that was over the gateway's answer cap.",
    ),
)

_TASK = (
    "get_task",
    "list_run_configs",
    "get_run_config",
    "list_prompts",
    "get_prompt_text",
)
_MODELS = ("list_models", "get_model_details", "list_providers")
_EVALS = ("list_evals", "get_eval", "get_eval_config", "list_specs", "get_spec")
_MEM_READ = ("memory_list", "memory_get", "memory_summary")
_MEM_WRITE = ("memory_create", "memory_update")
# What every tool kind a run config attaches is and does: definitions
# (OpenEnv ones from their servers), RAG configs and what they retrieve, the
# document library, and the task behind a Kiln task tool. No held-out item
# is in any of them.
_TOOL_READS = (
    "list_available_tools",
    "get_tool_definition",
    "list_rag_configs",
    "get_rag_config",
    "rag_search",
    "list_documents",
    "list_rag_parts",
    "get_kiln_task_tool",
)
_ARTIFACTS = (
    "list_code_tools",
    "get_code_tool",
    "list_skills",
    "get_skill",
    "get_skill_content",
    *_TOOL_READS,
)
_CODE_TOOLS = ("create_code_tool", "test_code_tool", "trust_code_tools")

ROLE_OPS: dict[str, tuple[str, ...]] = {
    "preflight": ("ping",),
    "describe_eval": ("get_task", *_EVALS),
    "batch_plan": (
        *_TASK,
        *_MODELS,
        *_EVALS,
        "get_train_results",
        "get_train_expected",
        "get_failure_cards",
        *_ARTIFACTS,
        *_MEM_READ,
        *_MEM_WRITE,
        "record_external_defect",
    ),
    "create_experiment_rc": (
        *_TASK,
        *_MODELS,
        *_EVALS,
        "get_train_results",
        "get_task_run",
        "list_train_items",
        "get_train_expected",
        "get_failure_cards",
        *_ARTIFACTS,
        *_MEM_READ,
        *_MEM_WRITE,
        "create_run_config",
        "validate_input_transform",
        "rename_run_config",
        "create_prompt",
        "create_sub_agent",
        "run_task",
        *_CODE_TOOLS,
        "archive_code_tool",
        "archive_skill",
        "create_rag_config",
        "index_rag_config",
        "archive_rag_config",
    ),
    "probe": (
        *_TASK,
        *_MODELS,
        "get_task_run",
        "list_train_items",
        "get_train_expected",
        *_ARTIFACTS,
        *_MEM_READ,
        "memory_create",
        "create_run_config",
        "validate_input_transform",
        "run_task",
        *_CODE_TOOLS,
    ),
    "analyze_experiment_results": (
        *_TASK,
        *_EVALS,
        "get_train_results",
        "get_train_expected",
        "get_failure_cards",
        "get_task_run",
        *_ARTIFACTS,
        *_MEM_READ,
        *_MEM_WRITE,
        "record_external_defect",
    ),
    "promote_best": (
        "get_task",
        "list_run_configs",
        "list_evals",
        "get_eval",
        *_MEM_READ,
        "get_val_summary",
        "compute_statistics",
    ),
    "report_writer": (
        "get_task",
        "list_run_configs",
        "list_evals",
        *_MEM_READ,
        "get_val_summary",
    ),
    # The baseline reviewer reads the harness and train traces only: no
    # write of any kind, and it is not a val reader. Code writes the issues
    # of its findings. No `get_train_expected` and no `get_task_run` (whose
    # answer for a dataset item is its labelled output): an expected output
    # serves only to judge whether an answer is right, which the reviewer
    # must not.
    "baseline_review": (
        *_TASK,
        *_EVALS,
        "get_train_results",
        "list_train_items",
        "get_skill",
        "get_skill_content",
        "get_code_tool",
        "list_available_tools",
        "get_tool_definition",
        *_MEM_READ,
    ),
    "eval_build": (
        "get_task",
        "list_run_configs",
        *_EVALS,
        "get_train_results",
        *_MEM_READ,
        *_MEM_WRITE,
        "create_spec",
        "create_eval",
        "add_eval_items",
        "create_eval_config",
        "set_current_eval_config",
        "test_judge",
        "run_train_eval",
        *_CODE_TOOLS,
    ),
}
# Every role with operations can read the rest of an over-cap answer.
# The preflight's one `ping` answer is tiny.
for _role, _role_ops in ROLE_OPS.items():
    if _role != "preflight":
        ROLE_OPS[_role] = (*_role_ops, "get_answer_part")

# The operations that write trace files, and the roles that call them: the
# dispatcher opens the trace folder to these roles only.
TRACE_OPS = frozenset(
    {
        "get_train_results",
        "get_task_run",
        "run_task",
        "get_train_expected",
        "get_failure_cards",
    }
)
TRACE_READER_ROLES = frozenset(
    role for role, ops in ROLE_OPS.items() if TRACE_OPS & set(ops)
)
# The trace readers that must not read an expected output. The dispatcher
# denies them the folder of the expected-output files inside the trace
# folder, for each agent CLI (`dispatch.run_fence.denied_trace_reads`).
NO_EXPECTED_ROLES = frozenset({"baseline_review"})

GATEWAY_SERVER = "kiln_harness_tuner_gateway"


def tool_name(op: str) -> str:
    """The name a Claude Code session sees for a gateway operation."""
    return f"mcp__{GATEWAY_SERVER}__{op}"


def role_tools(role: str) -> list[str]:
    return [tool_name(op) for op in ROLE_OPS.get(role, ())]


async def dispatch(
    gateway: Gateway, role: str, op: str, arguments: dict[str, Any]
) -> Any:
    """Run one operation for a role: unknown to the role = refused."""
    if op not in ROLE_OPS.get(role, ()):
        raise GatewayError(f"operation {op!r} is not available to the {role} role")
    request = OPS[op].request.model_validate(arguments)
    result = await getattr(gateway, op)(request)
    if isinstance(result, list):
        data: Any = [r.model_dump(mode="json") for r in result]
    else:
        data = result.model_dump(mode="json")
    # No answer is over the cap: Claude Code would put it in a
    # file the agent cannot read.
    return gateway.capped(data)

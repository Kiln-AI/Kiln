"""Drives through eval jobs.

The plain run endpoint (`POST …/tasks/{t}/run`) runs one input once. It
starts no OpenEnv episode and no simulated user. So it cannot drive:

- a multi-turn task (the task's `turn_mode` is `multiturn`);
- a run config that lists an OpenEnv tool (`kiln_tool::openenv::…`), or
  that attaches a sub-agent (`kiln_task::…`) whose run config lists one;
- an item whose input carries an `openenv_reset`.

There, the OpenEnv tools fail and the conversation does not start. An eval
job drives such an item correctly: it starts an episode for the item, runs
the synthetic user, and saves the trace as a task run with its `usage`.

`EvalJobDriver.drive` drives one (run config, item) as a one-item eval job
on the item's own eval and split with `judge: false`. Each job drives the
item again and reports the task run it just saved in `result.driven_runs`.
The run's usage supplies the task cost and latency. The synthetic user's
spend is returned separately as `overhead_cost`.

A one-item job keeps the paired design of the timing drives: per item the
arms still run back to back, in the order the caller rotates.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from kiln_harness_tuner.kiln import JOB_WAIT_MARGIN_SECS, KilnAPIError, KilnError
from kiln_harness_tuner.sub_agents import read_sub_agent, sub_agent_tool_ids

# A tool an OpenEnv server serves: `kiln_tool::openenv::<server id>::<tool>`.
# Kiln resolves it only while an episode of that server is running.
OPENENV_TOOL_PREFIX = "kiln_tool::openenv::"
# The longest wait for Kiln's `GET …/openenv_servers/{id}/tools`. Kiln asks
# the OpenEnv server, and it waits up to 30 s to connect
# (`CONNECT_TIMEOUT_S`), so the wait here is a little longer.
OPENENV_LIST_TIMEOUT_SECS = 45.0
MULTI_TURN_MODE = "multiturn"
# How many levels of sub-agents the route follows to find an OpenEnv tool.
SUB_AGENT_DEPTH = 3
# The longest one drive may take, end to end: a multi-turn conversation in a
# OpenEnv episode runs several model calls and several tool calls. The server's
# `POST /api/jobs/wait` caps one wait at an hour.
JOB_DRIVE_TIMEOUT_SECS = 1800.0
JOB_DRIVE_WAIT_MARGIN_SECS = JOB_WAIT_MARGIN_SECS
# The splits a drive may name. Never test.
DRIVE_SPLITS = ("train", "val")

Call = Callable[..., Awaitable[Any]]
Slot = Callable[[], contextlib.AbstractAsyncContextManager[None]]


def openenv_tool_parts(tool_id: str) -> tuple[str, str] | None:
    """(server id, tool name) of an OpenEnv tool id, or None for any other
    tool id. Exactly four `::` parts, as Kiln requires
    (`openenv_and_tool_name_from_id`)."""
    parts = tool_id.split("::")
    if not tool_id.startswith(OPENENV_TOOL_PREFIX) or len(parts) != 4:
        return None
    server_id, name = parts[2], parts[3]
    return (server_id, name) if server_id and name else None


def run_config_tool_ids(props: Mapping[str, Any] | None) -> list[str]:
    """The tool ids a run config's properties list (`tools_config.tools`)."""
    tools_config = props.get("tools_config") if isinstance(props, Mapping) else None
    tools = tools_config.get("tools") if isinstance(tools_config, Mapping) else None
    return [t for t in tools or [] if isinstance(t, str)]


def lists_openenv_tool(props: Mapping[str, Any] | None) -> bool:
    """Does this run config's tool list name an OpenEnv tool?"""
    return any(t.startswith(OPENENV_TOOL_PREFIX) for t in run_config_tool_ids(props))


def doc_needs_eval_job(doc: Mapping[str, Any]) -> bool:
    """Does this eval input record need an eval job to drive it: a
    multi-turn input, or one with an `openenv_reset`?"""
    if doc.get("openenv_reset"):
        return True
    data = doc.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return False
    return isinstance(data, Mapping) and data.get("type") == "multi_turn_synthetic"


def eval_of_item(
    project_root: Path, task_id: str, item_id: str, split: str
) -> str | None:
    """The id of an eval whose `split` holds this eval input, or None. The
    first such eval by id, so the same item always goes to the same eval."""
    from kiln_harness_tuner.quarantine import membership, task_dirs

    found: list[str] = []
    for task_dir in task_dirs(project_root, task_id):
        member, _loaded = membership(task_dir)
        for eval_id, splits in member.by_eval.items():
            if ("eval_input", item_id) in splits.get(split, set()):
                found.append(eval_id)
    return min(found) if found else None


def _cost_in(usage: Any) -> float:
    value = usage.get("cost") if isinstance(usage, Mapping) else None
    return float(value) if isinstance(value, (int, float)) else 0.0


def error_text(exc: Exception) -> str:
    """One line for a failed Kiln call: the status and the server's
    message."""
    body = getattr(exc, "body", None)
    status = getattr(exc, "status_code", None)
    if isinstance(body, Mapping):
        text = str(body.get("message") or body.get("detail") or body)
    else:
        text = str(body if body is not None else exc)
    return f"HTTP {status}: {text}" if status else text


@dataclass
class EvalJobDrive:
    """What one eval-job drive returned.

    `run`: the task run, in the shape `POST …/run` returns, or None when
    the drive failed. `error`: why it failed — the job's own error text,
    which carries the provider's message. `overhead_cost`: the synthetic user's spend."""

    run: dict[str, Any] | None
    error: str | None = None
    overhead_cost: float = 0.0
    job_id: str | None = None

    def book_spend(self, analyzer: Any) -> float:
        """The new provider spend for this trace, including its synthetic user."""
        if self.run is None:
            return self.overhead_cost
        return analyzer.book_task_usage(
            self.run["id"], _cost_in(self.run.get("usage")), self.overhead_cost
        )


class EvalJobDriver:
    """Drives (run config, item) pairs as one-item eval jobs.

    Every job holds the caller's eval-job concurrency slot while it runs."""

    def __init__(
        self,
        call: Call,
        project_id: str,
        task_id: str,
        *,
        slot: Slot | None = None,
        wait_timeout_secs: float = JOB_DRIVE_TIMEOUT_SECS,
        cancel_call: Call | None = None,
    ):
        self._call = call
        self._cancel_call = cancel_call or call
        self.project_id = project_id
        self.task_id = task_id
        self._slot = slot
        self.wait_timeout_secs = wait_timeout_secs
        self.accepted_jobs: set[str] = set()
        self._multi_turn: bool | None = None
        self._config_ids: dict[str, str] = {}
        # `kiln_task::` tool id -> does the sub-agent behind it reach an
        # OpenEnv tool. Kept for good: a tool pins its run config.
        self._sub_agent_openenv: dict[str, bool] = {}

    @property
    def _base(self) -> str:
        return f"/api/projects/{self.project_id}/tasks/{self.task_id}"

    async def multi_turn(self) -> bool:
        """Is the task multi-turn? Read once from the task record."""
        if self._multi_turn is None:
            try:
                task = await self._call("GET", self._base)
            except KilnError:
                return False
            mode = task.get("turn_mode") if isinstance(task, Mapping) else None
            self._multi_turn = mode == MULTI_TURN_MODE
        return self._multi_turn

    async def needed(
        self, props: Iterable[Mapping[str, Any] | None], inputs: Iterable[Any]
    ) -> bool:
        """Must these drives go through eval jobs? Yes when the task is
        multi-turn, when one run config lists an OpenEnv tool, when one
        input needs an eval job (`TrainInput.needs_eval_job`), or when a
        sub-agent that one run config attaches lists an OpenEnv tool."""
        props = list(props)
        if any(lists_openenv_tool(p) for p in props):
            return True
        if any(getattr(i, "needs_eval_job", False) for i in inputs):
            return True
        if await self.multi_turn():
            return True
        for one in props:
            if await self.sub_agent_lists_openenv_tool(one):
                return True
        return False

    async def sub_agent_lists_openenv_tool(
        self, props: Mapping[str, Any] | None, depth: int = SUB_AGENT_DEPTH
    ) -> bool:
        """Does a sub-agent that this run config attaches list an OpenEnv
        tool on the run config that its tool pins? A sub-agent's world
        calls run in the episode of the drive that calls it, so such a run
        config is driven like one that lists the tool itself. A sub-agent
        of the sub-agent is followed `depth` levels down.

        A tool id that names no Kiln task tool has no sub-agent to drive.
        A read that fails for another reason answers yes, and is not kept:
        an eval job can drive every item, the run endpoint cannot."""
        for tool_id in dict.fromkeys(sub_agent_tool_ids(props)):
            known = self._sub_agent_openenv.get(tool_id)
            if known is None:
                try:
                    sub = await read_sub_agent(self._call, self.project_id, tool_id)
                except KilnAPIError as exc:
                    if exc.status_code != 404:
                        return True
                    sub = None
                except KilnError:
                    return True
                known = sub is not None and (
                    lists_openenv_tool(sub.properties)
                    or (
                        depth > 1
                        and await self.sub_agent_lists_openenv_tool(
                            sub.properties, depth - 1
                        )
                    )
                )
                self._sub_agent_openenv[tool_id] = known
            if known:
                return True
        return False

    async def _config_id(self, eval_id: str) -> str:
        if eval_id not in self._config_ids:
            eval_def = await self._call("GET", f"{self._base}/evals/{eval_id}")
            config_id = (
                eval_def.get("current_config_id")
                if isinstance(eval_def, Mapping)
                else None
            )
            if not config_id:
                raise KilnError(f"eval {eval_id} has no default eval config")
            self._config_ids[eval_id] = str(config_id)
        return self._config_ids[eval_id]

    @contextlib.asynccontextmanager
    async def _held_slot(self):
        if self._slot is None:
            yield
            return
        async with self._slot():
            yield

    async def drive(
        self, rc_id: str, item_id: str, eval_id: str, split: str = "train"
    ) -> EvalJobDrive:
        """Drive `item_id` of `eval_id`'s `split` once with `rc_id`. Never
        raises for a failed drive: the result says why."""
        if split not in DRIVE_SPLITS:
            raise ValueError(f"a drive never names the {split!r} split")
        try:
            config_id = await self._config_id(eval_id)
            async with self._held_slot():
                job_id = await self._start(eval_id, config_id, rc_id, item_id, split)
                self.accepted_jobs.add(job_id)
                try:
                    record = await self._wait(job_id)
                    if record.get("status") not in {"succeeded", "failed", "cancelled"}:
                        raise KilnError(
                            f"Judge-free drive {job_id} returned no terminal status"
                        )
                except BaseException:
                    await asyncio.shield(self._cancel(job_id))
                    raise
        except KilnError as exc:
            return EvalJobDrive(
                run=None, error=f"Judge-free drive failed: {error_text(exc)}"
            )
        outcome = await self._driven_run(record, item_id)
        outcome.job_id = job_id
        if outcome.run is None and outcome.error is None:
            outcome.error = await self._job_error(job_id, record, item_id)
        return outcome

    async def _cancel(self, job_id: str) -> None:
        try:
            await self._cancel_call("POST", f"/api/jobs/{job_id}/cancel", retries=False)
        except Exception:
            logging.getLogger(__name__).warning(
                "Could not cancel judge-free job %s", job_id, exc_info=True
            )

    async def _start(
        self,
        eval_id: str,
        config_id: str,
        rc_id: str,
        item_id: str,
        split: str,
    ) -> str:
        body: dict[str, Any] = {
            "project_id": self.project_id,
            "task_id": self.task_id,
            "eval_id": eval_id,
            "eval_config_id": config_id,
            "run_config_id": rc_id,
            "split": split,
            "item_ids": [item_id],
            "judge": False,
        }
        # Drive-only jobs are never deduplicated. A retry could run and charge twice.
        created = await self._call(
            "POST", "/api/jobs/evals/run", body=body, retries=False
        )
        job_id = created.get("job_id") if isinstance(created, Mapping) else None
        if not isinstance(job_id, str) or not job_id:
            raise KilnError("Kiln returned no job ID")
        return job_id

    async def _wait(self, job_id: str) -> dict[str, Any]:
        records = await self._call(
            "POST",
            "/api/jobs/wait",
            body={"ids": [job_id], "timeout": self.wait_timeout_secs},
            timeout_secs=self.wait_timeout_secs + JOB_DRIVE_WAIT_MARGIN_SECS,
            retries=False,
        )
        record = records[0] if isinstance(records, list) and records else {}
        return record if isinstance(record, dict) and record.get("id") == job_id else {}

    async def _driven_run(
        self, record: Mapping[str, Any], item_id: str
    ) -> EvalJobDrive:
        result = record.get("result")
        driven = result.get("driven_runs") if isinstance(result, Mapping) else None
        run_id = next(
            (
                str(d.get("task_run_id"))
                for d in driven or []
                if isinstance(d, Mapping)
                and d.get("item_source") == "eval_input"
                and d.get("item_id") == item_id
                and d.get("task_run_id")
            ),
            None,
        )
        if run_id is None:
            return EvalJobDrive(run=None)
        try:
            run = await self._call("GET", f"{self._base}/runs/{run_id}")
        except KilnError as exc:
            return EvalJobDrive(run=None, error=error_text(exc))
        if not isinstance(run, dict) or run.get("id") != run_id:
            return EvalJobDrive(
                run=None, error=f"Kiln did not return driven task run {run_id}"
            )
        return EvalJobDrive(
            run=run, overhead_cost=_cost_in(run.get("synthetic_user_usage"))
        )

    async def _job_error(
        self, job_id: str, record: Mapping[str, Any], item_id: str
    ) -> str:
        """The job's own error text for the item: it carries the provider's
        message, where `POST …/run` answers a generic 500."""
        messages: list[str] = []
        try:
            rows = await self._call("GET", f"/api/jobs/{job_id}/errors")
        except KilnError:
            rows = []
        for row in rows or []:
            if isinstance(row, Mapping) and row.get("error_message"):
                messages.append(str(row["error_message"]))
        job_error = record.get("error") if isinstance(record, Mapping) else None
        if isinstance(job_error, Mapping) and job_error.get("error"):
            messages.append(str(job_error["error"]))
        if messages:
            return "; ".join(messages)[:1000]
        status = record.get("status") if isinstance(record, Mapping) else None
        return f"eval job {job_id} ({status}) returned no fresh judge-free drive for {item_id}"


def driver_for(ctx: Any) -> EvalJobDriver:
    """The loop's driver, made once per run and kept on the context. Its
    jobs take the analyzer's eval-job slot, so `--max-concurrent-evals`
    caps them with every other eval job of the run."""
    driver = getattr(ctx, "eval_job_driver", None)
    if driver is None:
        driver = EvalJobDriver(
            ctx.kiln.call,
            ctx.target.project_id,
            ctx.target.task_id,
            slot=ctx.analyzer.job_slot,
        )
        ctx.eval_job_driver = driver
    return driver


def probe_driver(ctx: Any) -> EvalJobDriver:
    """Read and execute with the builder's subject guard. The loop owns cancellation."""
    driver = EvalJobDriver(
        partial(ctx.kiln.call, role="tuner_build"),
        ctx.target.project_id,
        ctx.target.task_id,
        slot=ctx.analyzer.job_slot,
        cancel_call=ctx.kiln.call,
    )
    driver.accepted_jobs = driver_for(ctx).accepted_jobs
    return driver


async def eval_of_input(ctx: Any, inp: Any, split: str) -> str | None:
    """The eval to drive `inp` through: the one its loader named, else the
    first eval whose `split` holds it on disk."""
    if getattr(inp, "eval_id", None):
        return str(inp.eval_id)
    return await asyncio.to_thread(
        eval_of_item, Path(ctx.target.project_path), ctx.target.task_id, inp.id, split
    )

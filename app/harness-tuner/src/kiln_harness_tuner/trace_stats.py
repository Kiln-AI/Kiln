"""Prepare count-only, train-side evidence before a native analyst CLI starts."""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Any

import httpx
from kiln_server.trace_text import parse_trace, trace_stats
from pydantic import BaseModel

from kiln_harness_tuner.analysis import Analyzer
from kiln_harness_tuner.gateway.trace_files import TraceWriter, traces_dir
from kiln_harness_tuner.kiln import KilnClient
from kiln_harness_tuner.schemas import AnalysisInput, BaselineReviewInput

if TYPE_CHECKING:
    from kiln_harness_tuner.dispatch.candidate_run import CandidateSession
    from kiln_harness_tuner.orchestrator import Ctx

logger = logging.getLogger(__name__)


def _eval_counts(eval_id: str, runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts = {}
    for run in runs:
        item_id = run.get("dataset_id") or run.get("eval_input_id")
        messages, _ = parse_trace(run.get("task_run_trace"))
        if item_id and messages:
            counts[str(item_id)] = {
                "eval_id": eval_id,
                "item_id": str(item_id),
                **trace_stats(messages, run.get("task_run_usage")),
            }
    return [counts[key] for key in sorted(counts)]


def _write_snapshots(
    run_dir: Path,
    scratch: Path,
    by_config: dict[str, list[dict[str, Any]]],
    sample: set[tuple[str, str]] | None,
    archive_locks: dict[str, Lock],
) -> dict[str, str]:
    archive = TraceWriter(traces_dir(run_dir))
    private = TraceWriter(scratch / "traces")
    paths = {}
    for rc, rows in by_config.items():
        with archive_locks[rc]:
            archive.write_count_snapshot(rc, rows)
        if sample is not None:
            rows = [r for r in rows if (r["eval_id"], r["item_id"]) in sample]
        paths[rc] = str(private.write_count_snapshot(rc, rows))
    return paths


class TraceStatsPreparer:
    def __init__(self, ctx: Ctx):
        self.ctx = ctx
        # One run owns one archive. The same parent can be measured by many arms.
        self._archive_locks: dict[str, Lock] = {}

    async def prepare(self, session: CandidateSession, req: BaseModel) -> None:
        from kiln_harness_tuner.orchestrator import _active_evals

        ctx = self.ctx
        if session.connection is None or ctx.run_dir is None:
            return
        if isinstance(req, AnalysisInput):
            configs = [req.rc_id]
            if req.parent_rc_id and req.parent_rc_id != req.rc_id:
                configs.append(req.parent_rc_id)
            sample = None
        elif isinstance(req, BaselineReviewInput):
            configs = [req.baseline.rc_id]
            sample = {(s.eval_id, item) for s in req.samples for item in s.item_ids}
        else:
            return

        # Use the same server-side role guard as this CLI. A train score can
        # exist even when the historical subject trace must be withheld.
        try:
            active = await _active_evals(ctx)
            async with KilnClient(
                session.host,
                client=httpx.AsyncClient(
                    headers={"X-Kiln-Role": session.connection.profile},
                    timeout=60,
                    trust_env=False,
                ),
            ) as client:
                analyzer = Analyzer(
                    client, project_id=ctx.target.project_id, task_id=ctx.target.task_id
                )
                analyzer.heldout_ids = ctx.analyzer.heldout_ids
                by_config = {}
                for rc in configs:
                    counts = []
                    for definition, judge in active:
                        eval_id = str(definition["id"])
                        runs = await analyzer.stored_results(
                            eval_id, judge, rc, "train"
                        )
                        counts.extend(
                            await asyncio.to_thread(_eval_counts, eval_id, runs)
                        )
                    by_config[rc] = counts

            # Finish every guarded read before publishing anything. Only the
            # job's private scratch is visible to its CLI. Keep the scratch
            # alive until a worker that is already writing it has finished.
            for rc in configs:
                if rc not in self._archive_locks:
                    self._archive_locks[rc] = Lock()
            worker = asyncio.create_task(
                asyncio.to_thread(
                    _write_snapshots,
                    ctx.run_dir,
                    session.scratch,
                    by_config,
                    sample,
                    {rc: self._archive_locks[rc] for rc in configs},
                )
            )
            try:
                paths = await asyncio.shield(worker)
            except asyncio.CancelledError:
                # Even a second cancellation must not release the session
                # directory while the writer can still create files in it.
                while not worker.done():
                    with suppress(asyncio.CancelledError, Exception):
                        await asyncio.shield(worker)
                with suppress(Exception):
                    worker.result()
                raise
            session.run_context["train_trace_stats"] = paths
        except Exception:
            # Never substitute the trusted, unredacted result cache. The analyst
            # can still obtain current evidence through its role-bound MCP.
            logger.warning(
                "Could not prepare train trace counts for %s",
                session.job,
                exc_info=True,
            )

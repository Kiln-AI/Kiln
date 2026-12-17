"""Prepare role-visible train evidence for native jobs and deterministic checks."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Any

import httpx
from kiln_server.trace_text import parse_trace, trace_stats
from pydantic import BaseModel

from kiln_harness_tuner.analysis import Analyzer
from kiln_harness_tuner.failure_notes import FILE_NAME, load_notes
from kiln_harness_tuner.kiln import KilnClient
from kiln_harness_tuner.schemas import (
    AnalysisInput,
    BaselineReviewInput,
    BatchPlanInput,
)
from kiln_harness_tuner.trace_files import TraceWriter, traces_dir
from kiln_harness_tuner.trainset import TrainSet, TrainSetError

if TYPE_CHECKING:
    from kiln_harness_tuner.dispatch.candidate_run import CandidateSession
    from kiln_harness_tuner.orchestrator import Ctx

logger = logging.getLogger(__name__)


@asynccontextmanager
async def role_analyzer(ctx: Ctx, host: str, profile: str) -> AsyncIterator[Analyzer]:
    """Read stored results with the same role and source redaction as the agent."""
    async with KilnClient(
        host,
        client=httpx.AsyncClient(
            headers={"X-Kiln-Role": profile}, timeout=60, trust_env=False
        ),
    ) as client:
        analyzer = Analyzer(
            client, project_id=ctx.target.project_id, task_id=ctx.target.task_id
        )
        analyzer.heldout_ids = ctx.analyzer.heldout_ids
        analyzer.split_visibility = ctx.analyzer.split_visibility
        analyzer.pinned_judges = ctx.analyzer.pinned_judges
        with analyzer.limit_measurement(
            "train", ctx.analyzer.measurement_limit("train")
        ):
            yield analyzer


def visible_train_item(row: dict[str, Any], allowed: frozenset[str]) -> str | None:
    item = row.get("dataset_id") or row.get("eval_input_id")
    # A train grade may refer to a held-out historical subject. Kiln
    # clears the subject output and trace. The API can still supply the
    # original train example input, so input alone cannot authenticate it.
    if item in allowed and (row.get("output") is not None or row.get("task_run_trace")):
        return item
    return None


async def _prior_notes(
    ctx: Ctx, session: CandidateSession, analyzer: Analyzer, judges: dict[str, str]
) -> None:
    if (
        ctx.train_set_path is None
        or session.connection is None
        or session.connection.profile != "tuner_plan"
    ):
        return
    notes = await asyncio.to_thread(load_notes, ctx.run_dir, tail_bytes=128 * 1024)
    if not notes:
        return
    try:
        train = await asyncio.to_thread(TrainSet.load, ctx.train_set_path)
    except TrainSetError:
        logger.warning(
            "Prior train notes omitted because the frozen train set was unavailable"
        )
        return
    visible: dict[tuple[str, str], set[str]] = {}
    selected = []
    bytes_left = 16 * 1024 - 2  # JSON array delimiters
    seen = set()
    for note in reversed(notes):
        item = (note.eval_id, note.item_id)
        if item in seen or len(note.item_id) > 128 or note.eval_id not in judges:
            continue
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", note.run_config_id):
            continue
        allowed = train.per_eval.get(note.eval_id, frozenset()) & train.ids
        if note.item_id not in allowed:
            continue
        key = (note.eval_id, note.run_config_id)
        if key not in visible:
            if len(visible) >= 8:
                continue
            visible[key] = set()
            try:
                rows = await analyzer.stored_results(
                    note.eval_id, judges[note.eval_id], note.run_config_id, "train"
                )
            except Exception:
                logger.warning("Prior train note source could not be verified")
                continue
            # Notes identify the configuration and item, not a replicate.
            # If one source is masked we cannot establish which it described.
            available, masked = set(), set()
            for row in rows:
                row_id = row.get("dataset_id") or row.get("eval_input_id")
                if row_id in allowed:
                    if visible_train_item(row, allowed) is None:
                        masked.add(row_id)
                    else:
                        available.add(row_id)
            visible[key] = available - masked
        if note.item_id in visible[key]:
            entry = dict(
                eval_id=note.eval_id,
                item_id=note.item_id,
                run_config_id=note.run_config_id,
                kind=note.kind,
                lost_at=note.lost_at,
                pattern=note.pattern,
            )
            size = len(json.dumps(entry, ensure_ascii=False).encode()) + 2
            if size > bytes_left:
                continue
            bytes_left -= size
            selected.append(entry)
            seen.add(item)
            if len(selected) == 24:
                break
    if selected:
        session.run_context["prior_failure_notes"] = selected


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
        elif isinstance(req, BatchPlanInput):
            if not (ctx.run_dir / FILE_NAME).is_file():
                return
            configs = []
            sample = None
        else:
            return

        # Use the same server-side role guard as this CLI. A train score can
        # exist even when the historical subject trace must be withheld.
        try:
            active = await _active_evals(ctx)
            async with role_analyzer(
                ctx, session.host, session.connection.profile
            ) as analyzer:
                if isinstance(req, (BatchPlanInput, AnalysisInput)):
                    await _prior_notes(
                        ctx,
                        session,
                        analyzer,
                        {str(definition["id"]): judge for definition, judge in active},
                    )
                if not configs:
                    return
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

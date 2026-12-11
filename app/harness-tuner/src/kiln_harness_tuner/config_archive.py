"""Keep a recoverable local copy before asking Kiln to remove a transient config."""

from __future__ import annotations

import asyncio
import errno
import logging
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from kiln_server.tuner_config_archive import config_digest

from kiln_harness_tuner.kiln import KilnError

if TYPE_CHECKING:
    from kiln_harness_tuner.orchestrator import Ctx

logger = logging.getLogger(__name__)


async def archive_tuner_config(
    ctx: Ctx,
    config_id: str,
    folder: Path,
    *,
    eval_id: str | None = None,
    probe_sessions: frozenset[str] = frozenset(),
) -> bool:
    quarantine = ctx.quarantine_root
    if quarantine is None:
        return False

    def backup() -> str:
        directory = quarantine / (
            "archived_eval_configs" if eval_id else "archived_run_configs"
        )
        relative = folder.relative_to(
            Path(ctx.target.project_path).expanduser().resolve()
        )
        digest = config_digest(folder)
        dest = directory / digest / relative
        if dest.exists():
            if config_digest(dest) != digest:
                raise ValueError("The existing quarantine copy has changed.")
            return digest
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            copy = Path(staging) / "config"
            shutil.copytree(folder, copy, symlinks=True)
            if config_digest(copy) != digest:
                raise ValueError("The project config changed during backup.")
            try:
                copy.rename(dest)
            except OSError as exc:
                # Another process may have completed the same verified backup.
                if (
                    exc.errno not in (errno.EEXIST, errno.ENOTEMPTY)
                    or config_digest(dest) != digest
                ):
                    raise
        return digest

    try:
        digest = await asyncio.to_thread(backup)
        result = await ctx.kiln.call(
            "POST",
            f"/api/projects/{ctx.target.project_id}/tasks/{ctx.target.task_id}/archive_tuner_config",
            body={
                "config_id": config_id,
                "quarantine_digest": digest,
                "eval_id": eval_id,
                "probe_sessions": sorted(probe_sessions),
            },
            retries=False,
        )
        return result is True
    except (ValueError, OSError, KilnError) as exc:
        logger.warning("Could not archive tuner config %s: %s", config_id, exc)
        return False

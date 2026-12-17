from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path
from typing import Any

ERROR_LOG_DIR_NAME = "kiln_jobs"


def error_log_dir() -> Path:
    return Path(tempfile.gettempdir()) / ERROR_LOG_DIR_NAME


def error_log_path(run_id: str) -> Path:
    return error_log_dir() / f"{run_id}.json"


def append_error(
    run_id: str,
    entry: dict[str, Any],
    *,
    job_id: str | None = None,
    job_type: str | None = None,
) -> None:
    """Append a single error entry to this run's log (JSON Lines). Best-effort.

    Creates the directory lazily. Any IO/serialization failure is swallowed —
    the error log is a diagnostic convenience, never a guarantee.
    """
    try:
        directory = error_log_dir()
        directory.mkdir(parents=True, exist_ok=True)
        row = (
            {"job_id": job_id, "job_type": job_type, "entry": entry}
            if job_id is not None
            else entry
        )
        line = json.dumps(row, ensure_ascii=False)
        path = error_log_path(run_id)
        if job_id is not None:
            path = path.with_suffix(".job.jsonl")
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def read_errors(
    run_id: str,
    *,
    job_id: str | None = None,
    hide_eval: bool = False,
) -> list[dict[str, Any]]:
    """Read the error log for a run as a list of objects. Best-effort.

    A missing or unreadable file returns []. Individual unparsable lines are
    skipped rather than failing the whole read. Never raises.
    """
    entries: list[dict[str, Any]] = []
    try:
        if str(uuid.UUID(run_id)) != run_id:
            return []
        path = error_log_path(run_id)
        owned_path = path.with_suffix(".job.jsonl")
        owned = owned_path.is_file()
        if owned:
            path = owned_path
        elif hide_eval:
            return []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if not isinstance(parsed, dict):
                    continue
                if owned:
                    if job_id is not None and parsed.get("job_id") != job_id:
                        continue
                    if hide_eval and parsed.get("job_type") in (None, "eval"):
                        continue
                    parsed = parsed.get("entry")
                if isinstance(parsed, dict):
                    entries.append(parsed)
    except Exception:
        return entries
    return entries


def delete_errors(run_id: str) -> None:
    """Best-effort remove the error log file for a run. Swallows all errors."""
    try:
        path = error_log_path(run_id)
        path.with_suffix(".job.jsonl").unlink(missing_ok=True)
        path.unlink(missing_ok=True)
    except Exception:
        pass

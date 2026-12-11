"""Accounting for judge-free jobs submitted through a tuner probe session."""

import hashlib
import re
from pathlib import Path

PROBE_SESSION_HEADER = "X-Kiln-Probe-Session"


def probe_session_fingerprint(token: str | None) -> str | None:
    if token is None or re.fullmatch(r"[a-f0-9]{32}", token) is None:
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()


PROBE_OWNER_FILE = ".kiln_probe_owner"


def stamp_probe_owner(
    path: Path, project_id: str, task_id: str, rc_id: str, fingerprint: str
) -> None:
    (path.parent / PROBE_OWNER_FILE).write_text(
        f"{project_id}/{task_id}/{rc_id}/{fingerprint}"
    )


def is_session_probe(
    path: Path, project_id: str, task_id: str, rc_id: str, fingerprints: frozenset[str]
) -> bool:
    if not fingerprints:
        return False
    try:
        marker = (path / PROBE_OWNER_FILE).read_text()
    except FileNotFoundError:
        return False
    prefix = f"{project_id}/{task_id}/{rc_id}/"
    return marker.startswith(prefix) and marker[len(prefix) :] in fingerprints

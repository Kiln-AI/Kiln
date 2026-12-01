"""The run directory is denied by default.

The read fence denies the run's own directory except its scratch. A
permission rule has no allow-over-deny, so the rendered `Read(...)` deny
rules name the run directory's entries one by one, and an entry that did
not exist at render time was not denied: a new writer that forgot
`cli.RUN_DIR_ENTRIES` left its file readable to the `Read` tool (Bash's
sandbox denies the whole tree either way).

`refresh_run_dir_denials` closes that: before EVERY session the dispatcher
re-reads the run directory and adds a deny rule for each top-level entry
that has none, in every settings file it passes. Only `scratch/` is ever
left open. So an entry is denied from the first session that starts after
it exists, whoever created it and whether or not it is listed. A session
already running when the entry appears keeps the rules it started with.

The trace folder is inside `scratch/`, so the rules above leave it open.
`denied_trace_reads` names the part of it that one role must not read: the
expected-output files, for the roles in `gateway.ops.NO_EXPECTED_ROLES`.
Each dispatcher turns that folder into a deny in its own agent CLI's terms.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from kiln_harness_tuner.gateway.ops import NO_EXPECTED_ROLES
from kiln_harness_tuner.gateway.trace_files import EXPECTED, traces_dir

logger = logging.getLogger(__name__)

SCRATCH = "scratch"


def read_rule(path: Path) -> str:
    """The `Read(...)` deny rule for one path (a tree for a directory)."""
    body = str(path).lstrip("/")
    return f"Read(//{body}/**)" if path.is_dir() else f"Read(//{body})"


# A run's Claude Code settings files can hold the user's model-access keys
# (`claude_cli.with_user_model_access`), so only their owner can read them.
SETTINGS_FILE_MODE = 0o600


def write_settings(path: Path, settings: dict[str, Any]) -> None:
    """Write a settings file with mode `SETTINGS_FILE_MODE`. The mode is set
    before the content goes in, and also on a file that exists already."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, SETTINGS_FILE_MODE)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        os.fchmod(handle.fileno(), SETTINGS_FILE_MODE)
        handle.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")


def denied_trace_reads(run_dir: Path, role: str) -> list[Path]:
    """The folders inside the run's trace folder that `role` must not read:
    the expected-output files (`_expected/`), for a role in
    `NO_EXPECTED_ROLES`. Empty for every other role. The folder is created,
    so that a deny rule names a path that exists when the session starts."""
    if role not in NO_EXPECTED_ROLES:
        return []
    folder = traces_dir(run_dir.resolve()) / EXPECTED
    folder.mkdir(parents=True, exist_ok=True)
    return [folder]


def refresh_run_dir_denials(run_dir: Path, settings_paths: Sequence[Path]) -> list[str]:
    """Add a deny rule for every top-level entry of `run_dir` except
    `scratch/` that a settings file does not deny yet. Returns the rules it
    added (empty when nothing was new). Each file is replaced atomically, so
    a session starting at the same moment reads the old file or the new
    one, never half of either."""
    if not run_dir.is_dir():
        return []
    root = run_dir.resolve()
    wanted = [
        read_rule(child) for child in sorted(root.iterdir()) if child.name != SCRATCH
    ]
    added: set[str] = set()
    for settings_path in settings_paths:
        try:
            settings = json.loads(settings_path.read_text())
        except (OSError, ValueError):
            continue  # a missing file is a session without a fence file
        deny = settings.setdefault("permissions", {}).setdefault("deny", [])
        new = [rule for rule in wanted if rule not in deny]
        if not new:
            continue
        deny.extend(new)
        added.update(new)
        tmp = settings_path.with_name(settings_path.name + ".tmp")
        write_settings(tmp, settings)
        os.replace(tmp, settings_path)
    if added:
        logger.warning(
            "run directory: %d entr(ies) had no read deny rule and now have one: %s",
            len(added),
            ", ".join(sorted(added)),
        )
    return sorted(added)

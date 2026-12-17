"""Process-shared locks for writes to a local Kiln project."""

import asyncio
import hashlib
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from filelock import AsyncFileLock, FileLock

from kiln_ai.utils.config import Config


def _project_lock_path(project_file: Path, record: str) -> Path:
    project = os.path.normcase(str(project_file.resolve()))
    key = hashlib.sha256(os.fsencode(project) + b"\0" + record.encode()).hexdigest()
    directory = Path(Config.settings_path(create=False)).parent / "project_write_locks"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # A fixed set of lock files bounds disk use. A collision only serializes unrelated writers.
    return directory / key[:2]


def project_file_lock(project_file: Path, record: str) -> FileLock:
    """Serialize edits by this user's processes without adding lock files to the project."""
    return FileLock(_project_lock_path(project_file, record))


@asynccontextmanager
async def project_config_transaction(project_file: Path) -> AsyncIterator[None]:
    """Serialize local desktop config and reference writes with tuner archival."""
    path = await asyncio.to_thread(
        _project_lock_path, project_file, "config references"
    )
    # A config transaction can also acquire an individual record lock.
    async with AsyncFileLock(path.with_suffix(".config-refs")):
        yield

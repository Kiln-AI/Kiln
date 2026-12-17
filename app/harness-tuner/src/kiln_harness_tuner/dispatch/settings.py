import json
import os
from pathlib import Path
from typing import Any

SETTINGS_FILE_MODE = 0o600


def write_settings(path: Path, settings: dict[str, Any]) -> None:
    """Write a settings file with mode `SETTINGS_FILE_MODE`. The mode is set
    before the content goes in, and also on a file that exists already."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, SETTINGS_FILE_MODE)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        os.fchmod(handle.fileno(), SETTINGS_FILE_MODE)
        handle.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")

"""Look up independently readable project artifacts by their stored IDs."""

import json
import os
from collections.abc import Generator
from pathlib import Path
from typing import TypeVar

from kiln_ai.datamodel.basemodel import KilnParentedModel
from kiln_ai.utils.torn_read import retry_on_torn_read

from app.desktop.studio_server.services.project_files import (
    Directory,
    open_directory,
    open_regular_file,
)

Record = TypeVar("Record", bound=KilnParentedModel)


def _load_record(record_type: type[Record], folder: Directory) -> Record:
    name = record_type.base_filename()

    def read() -> Record:
        with open_regular_file(folder, name, name) as stream:
            data = json.load(stream)
        model = record_type.from_file_data(data, folder.path / name)
        model.mark_as_readonly()
        return model

    return retry_on_torn_read(read)


def project_records_by_id(
    record_type: type[Record], prefix: str, ids: set[str], project_path: Path | None
) -> Generator[tuple[str, Record, Directory]]:
    """Yield each requested record with its open folder for the duration of the iteration."""
    if project_path is None or not any(tool_id.startswith(prefix) for tool_id in ids):
        return
    # Stored IDs identify records independently of names or damage to siblings.
    try:
        with open_directory(
            project_path.parent, [record_type.relationship_name()]
        ) as collection:
            names = os.listdir(collection.location)
            for name in names:
                try:
                    with open_directory(collection, [name]) as folder:
                        model = _load_record(record_type, folder)
                        tool_id = f"{prefix}{model.id}"
                        if model.id and tool_id in ids:
                            yield tool_id, model, folder
                except (KeyError, OSError, ValueError):
                    continue
    except (OSError, ValueError):
        return

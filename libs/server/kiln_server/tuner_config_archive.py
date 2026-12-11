"""Validate a quarantined copy before removing its tuner-owned project config."""

import hashlib
import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any

from kiln_ai.datamodel.provenance import NOTES_MAX_LENGTH

from kiln_server.access.drive_attribution import is_session_probe
from kiln_server.project_files import (
    Directory,
    is_link,
    open_directory,
    open_regular_file,
)


def config_digest(folder: Path) -> str:
    """Hash relative entry names, types and regular-file contents, including empty folders."""
    digest = hashlib.sha256()

    def scan(directory: Directory) -> None:
        for name in sorted(os.listdir(directory.location)):
            info = directory.stat(name)
            if is_link(info):
                raise ValueError("Linked artifact entries cannot be archived.")
            encoded = os.fsencode(name)
            digest.update(len(encoded).to_bytes(8))
            digest.update(encoded)
            if stat.S_ISDIR(info.st_mode):
                digest.update(b"D")
                with open_directory(directory, [name]) as child:
                    scan(child)
                digest.update(b"E")
            else:
                with open_regular_file(directory, name, label=name) as stream:
                    contents = hashlib.sha256()
                    while block := stream.read(1024 * 1024):
                        contents.update(block)
                    digest.update(b"F" + contents.digest())

    with open_directory(folder, []) as root:
        scan(root)
    return digest.hexdigest()


def probe_references(project_root: Path, task_dir: Path) -> set[str]:
    def read(path: Path) -> dict[str, Any]:
        row = json.loads(path.read_text())
        if not isinstance(row, dict):
            raise ValueError(f"Invalid record at {path}")
        return row

    def folders(path: Path) -> list[Path]:
        try:
            return [child for child in path.iterdir() if child.is_dir()]
        except FileNotFoundError:
            return []

    keep: set[str] = set()

    def keep_prompt_source(generator: object, own_config: str | None = None) -> None:
        if generator is None:
            return
        if not isinstance(generator, str):
            raise ValueError("Cannot verify a prompt generator.")
        if generator.startswith("task_run_config::"):
            parts = generator.split("::")
            if len(parts) != 4 or not all(parts):
                raise ValueError("Cannot verify a frozen prompt source.")
            if parts[3] != own_config:
                keep.add(parts[3])

    default = read(task_dir / "task.kiln").get("default_run_config_id")
    if default:
        keep.add(default)
    for folder in folders(task_dir / "prompts"):
        saved = read(folder / "prompt.kiln")
        if not saved.get("id") or not isinstance(saved.get("prompt"), str):
            raise ValueError("Cannot verify a saved prompt.")
        keep_prompt_source(saved.get("generator_id"))
    for config in folders(task_dir / "run_configs"):
        row = read(config / "task_run_config.kiln")
        keep.update((row.get("provenance") or {}).get("derived_from_ids") or [])
        keep_prompt_source(
            (row.get("run_config_properties") or {}).get("prompt_id"), row["id"]
        )
        if (embedded := row.get("prompt")) is not None:
            if not isinstance(embedded, dict) or not isinstance(
                embedded.get("prompt"), str
            ):
                raise ValueError("Cannot verify a frozen prompt.")
            keep_prompt_source(embedded.get("generator_id"), row["id"])
    for eval_dir in folders(task_dir / "evals"):
        for judge in folders(eval_dir / "configs"):
            for run in folders(judge / "runs"):
                rc_id = read(run / "eval_run.kiln").get("task_run_config_id")
                if rc_id:
                    keep.add(rc_id)
    for folder in folders(project_root / "external_tool_servers"):
        server = read(folder / "external_tool_server.kiln")
        if server.get("type") not in {"kiln_task", "local_mcp", "remote_mcp"}:
            raise ValueError("Cannot verify a tool server's type.")
        if server["type"] == "kiln_task":
            pinned = server["properties"]["run_config_id"]
            if not isinstance(pinned, str) or not pinned:
                raise ValueError("Cannot verify a tool server's pinned run config.")
            keep.add(pinned)
    return keep


def remove_quarantined_config(
    project_root: Path,
    task_dir: Path,
    project_id: str,
    task_id: str,
    config_id: str,
    digest: str,
    eval_id: str | None,
    probe_sessions: frozenset[str],
) -> bool:
    """Remove a matching unreferenced probe or noise judge inside the desktop write transaction."""
    if eval_id is None:
        if config_id in probe_references(project_root, task_dir):
            return False
        paths = (task_dir / "run_configs").glob("*/task_run_config.kiln")
    else:
        paths = task_dir.glob("evals/*/configs/*/eval_config.kiln")
    for path in paths:
        if any(
            parent.is_symlink()
            for parent in (path, *path.parents)
            if parent.is_relative_to(project_root)
        ):
            raise ValueError("Linked config folders cannot be archived.")
        record = json.loads(path.read_text())
        if record.get("id") != config_id:
            continue
        provenance = record.get("provenance") or {}
        notes = provenance.get("notes") or ""
        if eval_id is None:
            description = record.get("description") or ""
            if len(description) > NOTES_MAX_LENGTH:
                description = description[: NOTES_MAX_LENGTH - 1] + "…"
            owned = is_session_probe(
                path.parent, project_id, task_id, config_id, probe_sessions
            ) or (
                provenance.get("origin") == "agent"
                and notes.startswith("Kiln Harness Tuner probe ")
                and notes == description.strip()
                and str(record.get("name", "")).startswith("PROBE ")
            )
        else:
            parent = json.loads((path.parents[2] / "eval.kiln").read_text())
            if parent.get("id") != eval_id:
                continue
            if (
                parent.get("current_config_id") is None
                and parent.get("evaluation_data_type") == "reference_answer"
            ):
                # Loading this legacy eval selects its oldest remaining judge.
                return False
            owned = (
                parent.get("current_config_id") != config_id
                and provenance.get("origin") == "agent"
                and notes.startswith(
                    "Kiln Harness Tuner noise check: a copy of the default config"
                )
                and str(record.get("name", "")).startswith("NOISE ")
            )
            for judge in path.parents[1].glob("*/eval_config.kiln"):
                derived = (json.loads(judge.read_text()).get("provenance") or {}).get(
                    "derived_from_ids"
                ) or []
                if config_id in derived:
                    return False
        if not owned or config_digest(path.parent) != digest:
            return False
        shutil.rmtree(path.parent)
        return True
    return False

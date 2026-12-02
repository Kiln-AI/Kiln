"""Copy skill bundles across the boundary of one job's writable scratch folder."""

import os
import shutil
import stat
import tempfile
from contextlib import ExitStack
from pathlib import Path
from typing import Any

from pydantic import Field

from app.desktop.studio_server.services.project_files import (
    Directory,
    is_link,
    open_directory,
    open_regular_file,
)
from kiln_harness_tuner.gateway.models import In
from kiln_harness_tuner.job_connection import JobRegistration
from kiln_harness_tuner.skill_installer.bundle import (
    EXPORT_MAX_BYTES,
    MAX_BUNDLE_BYTES,
    MAX_FILE_BYTES,
    BundleError,
    ExportedBundle,
    InstalledBundle,
    install_bundle,
    installed_skill_dir,
)


class InstallBundle(In):
    bundle_path: Path
    provenance_notes: str
    derived_from_ids: list[str]


class ExportBundle(In):
    skill_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$", max_length=200)
    dest_path: Path


def _inside(path: Path, scratch: Path) -> list[str]:
    if not path.is_absolute() or not path.is_relative_to(scratch) or path == scratch:
        raise ValueError(
            "Choose an absolute path strictly inside this job's scratch folder."
        )
    parts = list(path.relative_to(scratch).parts)
    if ".." in parts:
        raise ValueError("Use a path inside the job's scratch folder.")
    return parts


def _snapshot(root: Directory, *, export: bool) -> dict[tuple[str, ...], bytes | None]:
    entries: dict[tuple[str, ...], bytes | None] = {}
    remaining = EXPORT_MAX_BYTES if export else MAX_BUNDLE_BYTES
    pending: list[tuple[str, ...]] = [()]
    while pending:
        parent = pending.pop()
        with (
            open_directory(root, list(parent)) as directory,
            os.scandir(directory.location) as listing,
        ):
            for entry in listing:
                if not parent and export and entry.name == "skill.kiln":
                    continue
                path = (*parent, entry.name)
                if len(entries) >= 4096 or len(path) > 64:
                    raise ValueError(
                        "Skill bundle has too many entries or directory levels."
                    )
                info = directory.stat(entry.name)
                is_dir = stat.S_ISDIR(info.st_mode)
                if is_link(info):
                    raise ValueError("A skill bundle cannot contain a symlink.")
                if not parent and not (
                    (entry.name == "SKILL.md" and not is_dir)
                    or (entry.name in {"references", "assets"} and is_dir)
                ):
                    raise ValueError("Expected SKILL.md, references/ and assets/ only.")
                if is_dir:
                    entries[path] = None
                    pending.append(path)
                else:
                    with open_regular_file(directory, entry.name, entry.name) as handle:
                        cap = remaining if export else min(remaining, MAX_FILE_BYTES)
                        data = handle.read(cap + 1)
                    if len(data) > cap:
                        raise ValueError("Skill bundle exceeds its size limit.")
                    entries[path] = data
                    remaining -= len(data)
    if ("SKILL.md",) not in entries:
        raise ValueError("Skill bundle requires SKILL.md.")
    return entries


def _write(root: Directory, contents: dict[tuple[str, ...], bytes | None]) -> list[str]:
    files = []
    for path, data in sorted(contents.items()):
        with open_directory(root, list(path[:-1])) as parent:
            if data is None:
                os.mkdir(parent.entry(path[-1]), mode=0o700, dir_fd=parent.fd)
            else:
                fd = os.open(
                    parent.entry(path[-1]),
                    os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY,
                    0o600,
                    dir_fd=parent.fd,
                )
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                files.append("/".join(path))
    return files


def run_bundle_action(
    op: str, args: dict[str, Any], grant: JobRegistration
) -> InstalledBundle | ExportedBundle | BundleError:
    try:
        if op == "install_skill_bundle":
            req = InstallBundle.model_validate(args)
            with open_directory(
                grant.scratch_dir, _inside(req.bundle_path, grant.scratch_dir)
            ) as source:
                contents = _snapshot(source, export=False)
            with tempfile.TemporaryDirectory() as tmp:
                bundle = Path(tmp) / "bundle"
                bundle.mkdir()
                with open_directory(bundle, []) as destination:
                    _write(destination, contents)
                return install_bundle(
                    bundle,
                    Path(tmp),
                    grant.project_path,
                    req.provenance_notes,
                    req.derived_from_ids,
                )
        req = ExportBundle.model_validate(args)
        parts = _inside(req.dest_path, grant.scratch_dir)
        source_path = installed_skill_dir(grant.project_path / "skills", req.skill_id)
        if source_path is None:
            raise ValueError("Unknown project skill.")
        with open_directory(grant.project_path, ["skills", source_path.name]) as source:
            contents = _snapshot(source, export=True)
        with ExitStack() as stack:
            parent = stack.enter_context(open_directory(grant.scratch_dir, []))
            for part in parts[:-1]:
                try:
                    os.mkdir(parent.entry(part), mode=0o700, dir_fd=parent.fd)
                except FileExistsError:
                    pass
                parent = stack.enter_context(open_directory(parent, [part]))
            os.mkdir(parent.entry(parts[-1]), mode=0o700, dir_fd=parent.fd)
            with open_directory(parent, [parts[-1]]) as dest:
                identity = (
                    os.fstat(dest.fd) if dest.fd is not None else dest.path.lstat()
                )
                try:
                    files = _write(dest, contents)
                except Exception:
                    if os.path.samestat(identity, parent.stat(parts[-1])):
                        shutil.rmtree(parent.entry(parts[-1]), dir_fd=parent.fd)
                    raise
        return ExportedBundle(ok=True, path=str(req.dest_path), files=files)
    except (ValueError, OSError) as exc:
        return BundleError(ok=False, errors=[str(exc)])

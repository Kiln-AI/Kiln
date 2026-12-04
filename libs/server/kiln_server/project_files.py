"""Descriptor-relative access to project artifact directories and regular files."""

import os
import shutil
import stat
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from kiln_ai.utils.project_file_lock import project_file_lock


class UnsafeFile(ValueError):
    pass


def is_link(info: os.stat_result) -> bool:
    # Windows junctions can point outside the tree even when S_ISLNK is false.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def is_regular_file(info: os.stat_result) -> bool:
    # A hard link could give access to bytes outside the selected folder.
    return stat.S_ISREG(info.st_mode) and not is_link(info) and info.st_nlink == 1


@dataclass(frozen=True)
class Directory:
    path: Path
    fd: int | None
    ancestors: tuple[tuple[Path, os.stat_result], ...] = ()

    def verify(self) -> None:
        # Without directory descriptors, verify all saved path identities before
        # each operation and again before returning data from a read.
        for path, expected in self.ancestors:
            current = path.lstat()
            if is_link(current) or not os.path.samestat(expected, current):
                raise UnsafeFile(f"{path.name} changed during the read")

    @property
    def location(self) -> int | Path:
        self.verify()
        return self.fd if self.fd is not None else self.path

    def entry(self, name: str) -> Path | str:
        self.verify()
        return self.path / name if self.fd is None else name

    def stat(self, name: str) -> os.stat_result:
        return os.lstat(self.entry(name), dir_fd=self.fd)


@contextmanager
def open_directory(root: Path | Directory, parts: list[str]) -> Iterator[Directory]:
    """Hold the directory open while inspecting its entries, where dir_fd is available."""
    if isinstance(root, Directory):
        directory = root
        segments = parts
    else:
        directory = Directory(root.parent, None)
        segments = [root.name, *parts]
    owned_fd = None
    try:
        for segment in segments:
            target = directory.entry(segment) if segment else directory.path
            info = os.lstat(target, dir_fd=directory.fd)
            if is_link(info):
                raise UnsafeFile(f"{segment} is a symlink: not read")
            if not stat.S_ISDIR(info.st_mode):
                raise NotADirectoryError(str(target))
            fd = None
            if os.open in os.supports_dir_fd and os.scandir in os.supports_fd:
                fd = os.open(
                    target,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=directory.fd,
                )
                if not os.path.samestat(info, os.fstat(fd)):
                    os.close(fd)
                    raise UnsafeFile(f"{segment} changed during the read")
            if owned_fd is not None:
                os.close(owned_fd)
            owned_fd = fd
            path = directory.path / segment
            ancestors = (*directory.ancestors, (path, info)) if fd is None else ()
            directory = Directory(path, fd, ancestors)
        yield directory
        directory.verify()
    finally:
        if owned_fd is not None:
            os.close(owned_fd)


@contextmanager
def open_regular_file(
    directory: Directory, name: str, label: str
) -> Iterator[BinaryIO]:
    info = directory.stat(name)
    if is_link(info):
        raise UnsafeFile(f"{label} is a symlink: not read")
    if stat.S_ISDIR(info.st_mode):
        raise UnsafeFile(f"{label} is a folder, not a file")
    if not is_regular_file(info):
        raise UnsafeFile(f"not a regular file: {label}")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    fd = os.open(directory.entry(name), flags, dir_fd=directory.fd)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(fd)
        if not os.path.samestat(info, opened) or not is_regular_file(opened):
            raise UnsafeFile(f"{label} changed during the read")
        directory.verify()
        yield stream
        directory.verify()


@contextmanager
def _create_directory(parent: Directory, name: str) -> Iterator[Directory]:
    with suppress(FileExistsError):
        os.mkdir(parent.entry(name), dir_fd=parent.fd)
    with open_directory(parent, [name]) as directory:
        yield directory


@contextmanager
def stage_project_record(path: Path) -> Iterator[Directory]:
    """Publish a complete record folder and reclaim interrupted staging on the next write."""
    collection_path = path.parent.parent
    staging_name = ".kiln-staging"
    record_name = "pending"
    with (
        project_file_lock(collection_path, staging_name),
        open_directory(collection_path.parent, []) as owner,
        _create_directory(owner, collection_path.name) as collection,
    ):
        try:
            collection.stat(path.parent.name)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(f"Record folder already exists: {path.parent}")
        try:
            with _create_directory(collection, staging_name) as staging:
                with suppress(FileNotFoundError):
                    shutil.rmtree(staging.entry(record_name), dir_fd=staging.fd)
                os.mkdir(staging.entry(record_name), dir_fd=staging.fd)
                identity = staging.stat(record_name)
                try:
                    with open_directory(staging, [record_name]) as folder:
                        yield folder
                    if not os.path.samestat(staging.stat(record_name), identity):
                        raise UnsafeFile("Staged record changed during publication")
                    os.rename(
                        staging.entry(record_name),
                        collection.entry(path.parent.name),
                        src_dir_fd=staging.fd,
                        dst_dir_fd=collection.fd,
                    )
                finally:
                    with suppress(FileNotFoundError):
                        if os.path.samestat(staging.stat(record_name), identity):
                            shutil.rmtree(staging.entry(record_name), dir_fd=staging.fd)
        finally:
            os.rmdir(collection.entry(staging_name), dir_fd=collection.fd)

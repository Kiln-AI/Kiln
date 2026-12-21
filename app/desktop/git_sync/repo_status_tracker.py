import logging
import os
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

import pygit2
from pygit2 import C, ffi
from pygit2.enums import DeltaStatus, DiffOption, FileStatus
from pygit2.errors import check_error
from pygit2.utils import StrArray

from app.desktop.git_sync.folder_watcher import FolderWatcher, WatcherUnhealthyError

logger = logging.getLogger(__name__)

DirtyFiles = dict[str, FileStatus]

COOKIE_DIR_NAME = "kiln_status_cookies"

_HEAD_TO_INDEX_FLAGS = {
    DeltaStatus.ADDED: FileStatus.INDEX_NEW,
    DeltaStatus.DELETED: FileStatus.INDEX_DELETED,
    DeltaStatus.MODIFIED: FileStatus.INDEX_MODIFIED,
    DeltaStatus.TYPECHANGE: FileStatus.INDEX_TYPECHANGE,
}
_INDEX_TO_WORKDIR_FLAGS = {
    DeltaStatus.UNTRACKED: FileStatus.WT_NEW,
    DeltaStatus.DELETED: FileStatus.WT_DELETED,
    DeltaStatus.MODIFIED: FileStatus.WT_MODIFIED,
    DeltaStatus.TYPECHANGE: FileStatus.WT_TYPECHANGE,
    DeltaStatus.UNREADABLE: FileStatus.WT_UNREADABLE,
}
_WORKDIR_FLAGS = (
    FileStatus.WT_NEW
    | FileStatus.WT_MODIFIED
    | FileStatus.WT_DELETED
    | FileStatus.WT_TYPECHANGE
    | FileStatus.WT_RENAMED
    | FileStatus.WT_UNREADABLE
)


class _UnsupportedRepoState(Exception):
    """The diff-based scan can't reproduce repo.status() for this repo state."""


@dataclass(frozen=True)
class _Fingerprint:
    head: str
    index: tuple[int, int, int, bytes] | None


class RepoStatusTracker:
    """Reports a working folder's dirty files without freezing the event loop.

    Results match `repo.status()` minus IGNORED and CURRENT entries. A scan uses
    libgit2 diffs through pygit2's cffi layer, which releases the GIL; the
    `repo.status()` C call holds it for the whole scan (seconds on large repos).

    `dirty_files()` is fast but can miss a change: it re-checks only the paths a
    folder watcher reported plus the paths that were already dirty. Use it only
    where a miss is harmless. `full_scan()` checks every file, and also marks the
    watcher unhealthy when it finds a change the watcher did not report.

    All methods take the repo, so they run on the caller's git thread. A lock
    guards the tracker's state for callers on other threads.
    """

    def __init__(
        self,
        *,
        candidate_limit: int = 500,
        flush_timeout: float = 2.0,
        watcher_start_timeout: float = 5.0,
        watcher_retry_delay: float = 60.0,
        watcher_retry_max_delay: float = 3600.0,
        clock: Callable[[], float] = time.monotonic,
        watcher_enabled: bool = True,
    ):
        self._candidate_limit = candidate_limit
        self._flush_timeout = flush_timeout
        self._watcher_start_timeout = watcher_start_timeout
        self._watcher_retry_delay = watcher_retry_delay
        self._watcher_retry_max_delay = watcher_retry_max_delay
        self._clock = clock
        self._watcher_enabled = watcher_enabled
        self._lock = threading.RLock()
        self._watcher: FolderWatcher | None = None
        self._watcher_failures = 0
        self._next_watcher_start = 0.0
        self._closed = False
        # The dirty paths as of `_baseline`. With the same index, a path outside
        # this set (and outside new watcher events) has not changed status.
        self._candidates: set[str] = set()
        self._baseline: _Fingerprint | None = None

    @property
    def watcher_running(self) -> bool:
        watcher = self._watcher
        return watcher is not None and watcher.healthy

    def dirty_files(self, repo: pygit2.Repository) -> DirtyFiles:
        """Fast dirty check. May miss a change the OS watcher dropped."""
        with self._lock:
            watcher, started = self._ensure_watcher(repo)
            if watcher is None or started:
                return self._scan_and_reseed(repo)
            try:
                events = watcher.changed_paths()
            except WatcherUnhealthyError:
                self._drop_watcher()
                return self.dirty_files(repo)
            return self._check_candidates(repo, events)

    def full_scan(self, repo: pygit2.Repository) -> DirtyFiles:
        """Check every file, and verify the watcher saw every changed file."""
        with self._lock:
            before = self._fingerprint(repo)
            result = self._scan_or_fallback(repo, None)
            after = self._fingerprint(repo)
            events = self._watcher_events()
            baseline = self._baseline
            if (
                events is not None
                and baseline is not None
                and baseline.index == before.index == after.index
            ):
                self._verify_watcher(result, self._candidates | events)
            self._reseed(result, before, after, events or set())
            return result

    def stage(self, repo: pygit2.Repository, dirty: Mapping[str, FileStatus]) -> None:
        """Stage exactly `dirty` (a scan result) in the index, and write the index.

        Gives the same index as `index.add_all()` for that scan. Falls back to
        `add_all()` when a path can't be staged on its own (for example a nested
        repo, reported as a folder).
        """
        with self._lock:
            index_before = self._fingerprint(repo).index
            index = repo.index
            index.read(False)
            baseline_kept = (
                self._baseline is not None and self._baseline.index == index_before
            )
            try:
                self._stage_paths(repo, index, dirty)
            except (pygit2.GitError, OSError, ValueError) as e:
                logger.warning("Staging files one by one failed, staging all: %s", e)
                index.read(True)
                index.add_all()
                baseline_kept = False
            index.write()
            if baseline_kept and self._baseline is not None:
                self._candidates |= set(dirty)
                self._baseline = replace(
                    self._baseline, index=self._index_fingerprint(repo)
                )
            else:
                self._baseline = None

    def close(self) -> None:
        """Stop the watcher. Waits at most about a second for a running flush."""
        self._closed = True
        watcher = self._watcher
        if watcher is not None:
            watcher.stop()

    def _check_candidates(
        self, repo: pygit2.Repository, events: set[str]
    ) -> DirtyFiles:
        before = self._fingerprint(repo)
        baseline = self._baseline
        if baseline is None or baseline.index != before.index:
            return self._scan_and_reseed(repo)
        candidates = self._candidates | events
        # These files change the status of other paths, which have no events.
        if any(
            path.rpartition("/")[2] in (".gitignore", ".gitattributes")
            for path in events
        ):
            return self._scan_and_reseed(repo)
        if baseline.head != before.head:
            moved = self._paths_changed_between(repo, baseline.head, before.head)
            if moved is None:
                return self._scan_and_reseed(repo)
            candidates |= moved
        if len(candidates) > self._candidate_limit:
            return self._scan_and_reseed(repo)
        try:
            result = self._scan(repo, sorted(candidates)) if candidates else {}
        except _UnsupportedRepoState:
            return self._scan_and_reseed(repo)
        if self._fingerprint(repo) != before:
            return self._scan_and_reseed(repo)
        self._reseed(result, before, before, set())
        return result

    def _scan_and_reseed(self, repo: pygit2.Repository) -> DirtyFiles:
        before = self._fingerprint(repo)
        result = self._scan_or_fallback(repo, None)
        self._reseed(result, before, self._fingerprint(repo), set())
        return result

    def _reseed(
        self,
        result: DirtyFiles,
        before: _Fingerprint,
        after: _Fingerprint,
        extra_candidates: set[str],
    ) -> None:
        self._candidates = set(result) | extra_candidates
        self._baseline = before if before == after else None

    def _verify_watcher(self, result: DirtyFiles, reported: set[str]) -> None:
        missed = sorted(
            path
            for path, flags in result.items()
            if flags & _WORKDIR_FLAGS and not _is_covered(path, reported)
        )
        if missed:
            logger.warning(
                "Folder watcher missed %d changed file(s), restarting it. First: %s",
                len(missed),
                missed[:5],
            )
            self._drop_watcher()

    def _watcher_events(self) -> set[str] | None:
        watcher = self._watcher
        if watcher is None:
            return None
        try:
            return watcher.changed_paths()
        except WatcherUnhealthyError:
            self._drop_watcher()
            return None

    def _ensure_watcher(
        self, repo: pygit2.Repository
    ) -> tuple[FolderWatcher | None, bool]:
        if self._watcher is not None and self._watcher.healthy:
            return self._watcher, False
        self._drop_watcher()
        if (
            self._closed
            or not self._watcher_enabled
            or self._clock() < self._next_watcher_start
        ):
            return None, False
        watcher = self._new_watcher(repo)
        if watcher is None:
            return None, False
        try:
            watcher.start()
        except WatcherUnhealthyError:
            watcher.stop()
            self._watcher_failures += 1
            delay = self._watcher_retry_delay * 2 ** (self._watcher_failures - 1)
            self._next_watcher_start = self._clock() + min(
                delay, self._watcher_retry_max_delay
            )
            return None, False
        self._watcher_failures = 0
        self._watcher = watcher
        if self._closed:
            self._drop_watcher()
            return None, False
        return watcher, True

    def _new_watcher(self, repo: pygit2.Repository) -> FolderWatcher | None:
        workdir = repo.workdir
        if workdir is None:
            return None
        root = Path(workdir).resolve()
        git_dir = Path(repo.path).resolve()
        if not git_dir.is_relative_to(root):
            # Cookies must live inside the watched folder to be seen.
            return None
        return FolderWatcher(
            root,
            cookie_dir=git_dir / COOKIE_DIR_NAME,
            ignored_dirs=[git_dir],
            flush_timeout=self._flush_timeout,
            start_timeout=self._watcher_start_timeout,
        )

    def _drop_watcher(self) -> None:
        watcher, self._watcher = self._watcher, None
        if watcher is not None:
            watcher.stop()

    def _scan_or_fallback(
        self, repo: pygit2.Repository, paths: list[str] | None
    ) -> DirtyFiles:
        try:
            return self._scan(repo, paths)
        except _UnsupportedRepoState:
            return {
                path: FileStatus(flags)
                for path, flags in repo.status().items()
                if flags not in (FileStatus.IGNORED, FileStatus.CURRENT)
            }

    @staticmethod
    def _scan(repo: pygit2.Repository, paths: list[str] | None) -> DirtyFiles:
        """Status of `paths` (files or folders), or of every file when None."""
        index = repo.index
        index.read(False)
        if repo.head_is_unborn or index.conflicts is not None:
            raise _UnsupportedRepoState()
        head_tree = repo.head.peel(pygit2.Tree)
        dirty: DirtyFiles = {}
        for delta in _diff_tree_to_index(repo, head_tree, index, paths).deltas:
            _add_flag(dirty, delta, _HEAD_TO_INDEX_FLAGS)
        for delta in _diff_index_to_workdir(repo, index, paths).deltas:
            _add_flag(dirty, delta, _INDEX_TO_WORKDIR_FLAGS)
        return dirty

    @staticmethod
    def _stage_paths(
        repo: pygit2.Repository, index: pygit2.Index, dirty: Mapping[str, FileStatus]
    ) -> None:
        workdir = repo.workdir
        if workdir is None:
            raise ValueError("bare repository")
        for path, flags in dirty.items():
            if path.endswith("/") or flags & FileStatus.CONFLICTED:
                raise ValueError(f"cannot stage {path!r} on its own")
            if os.path.lexists(os.path.join(workdir, path)):
                index.add(path)
            elif path in index:
                index.remove(path)

    @staticmethod
    def _paths_changed_between(
        repo: pygit2.Repository, old_head: str, new_head: str
    ) -> set[str] | None:
        try:
            old_tree = repo[old_head].peel(pygit2.Tree)
            new_tree = repo[new_head].peel(pygit2.Tree)
        except (KeyError, ValueError, pygit2.GitError):
            return None
        return {
            path
            for delta in old_tree.diff_to_tree(new_tree).deltas
            for path in (delta.old_file.path, delta.new_file.path)
        }

    @classmethod
    def _fingerprint(cls, repo: pygit2.Repository) -> _Fingerprint:
        head = "" if repo.head_is_unborn else str(repo.head.target)
        return _Fingerprint(head=head, index=cls._index_fingerprint(repo))

    @staticmethod
    def _index_fingerprint(
        repo: pygit2.Repository,
    ) -> tuple[int, int, int, bytes] | None:
        index_path = os.path.join(repo.path, "index")
        try:
            with open(index_path, "rb") as f:
                stat = os.fstat(f.fileno())
                # The index file ends with a checksum of its content.
                f.seek(max(stat.st_size - 32, 0))
                tail = f.read()
        except FileNotFoundError:
            return None
        return (stat.st_size, stat.st_mtime_ns, stat.st_ino, tail)


def _is_covered(path: str, reported: set[str]) -> bool:
    """True if `path`, or a folder that contains it, is in `reported`."""
    if path in reported:
        return True
    path = path.rstrip("/")
    while path:
        if path in reported:
            return True
        path = path.rpartition("/")[0]
    return False


def _add_flag(
    dirty: DirtyFiles, delta: pygit2.DiffDelta, flags: Mapping[DeltaStatus, FileStatus]
) -> None:
    flag = flags.get(delta.status)
    if flag is None:
        raise _UnsupportedRepoState(f"unexpected diff status {delta.status!r}")
    path = delta.new_file.path
    dirty[path] = dirty.get(path, FileStatus.CURRENT) | flag


def _diff_options(flags: DiffOption, paths: Iterable[str] | None, arr: StrArray):
    options = ffi.new("git_diff_options *")
    check_error(C.git_diff_options_init(options, 1))
    if paths is not None:
        # An exact path list: a folder matches everything under it, and names
        # with glob characters match only themselves.
        flags |= DiffOption.DISABLE_PATHSPEC_MATCH
        arr.assign_to(options.pathspec)
    options.flags = int(flags)
    return options


def _diff_tree_to_index(
    repo: pygit2.Repository,
    tree: pygit2.Tree,
    index: pygit2.Index,
    paths: list[str] | None,
) -> pygit2.Diff:
    with StrArray(paths) as arr:
        options = _diff_options(DiffOption.INCLUDE_TYPECHANGE, paths, arr)
        c_tree = ffi.new("git_tree **")
        ffi.buffer(c_tree)[:] = tree._pointer[:]
        c_diff = ffi.new("git_diff **")
        err = C.git_diff_tree_to_index(
            c_diff,
            repo._repo,
            c_tree[0],
            index._index,
            options,
        )
        check_error(err)
    return pygit2.Diff.from_c(bytes(ffi.buffer(c_diff)[:]), repo)


def _diff_index_to_workdir(
    repo: pygit2.Repository, index: pygit2.Index, paths: list[str] | None
) -> pygit2.Diff:
    flags = (
        DiffOption.INCLUDE_TYPECHANGE
        | DiffOption.INCLUDE_UNTRACKED
        | DiffOption.RECURSE_UNTRACKED_DIRS
    )
    with StrArray(paths) as arr:
        options = _diff_options(flags, paths, arr)
        c_diff = ffi.new("git_diff **")
        err = C.git_diff_index_to_workdir(
            c_diff,
            repo._repo,
            index._index,
            options,
        )
        check_error(err)
    return pygit2.Diff.from_c(bytes(ffi.buffer(c_diff)[:]), repo)

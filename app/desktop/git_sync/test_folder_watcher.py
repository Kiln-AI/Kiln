import os
import shutil
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import watchfiles

from app.desktop.git_sync.folder_watcher import FolderWatcher, WatcherUnhealthyError

pytestmark = pytest.mark.windows_ci

# Generous: CI runners can be slow to deliver the first events.
FLUSH_TIMEOUT = 10.0


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / ".git").mkdir(parents=True)
    (root / "existing").mkdir()
    (root / "existing" / "file.txt").write_text("x")
    return root


def _watcher(root: Path, flush_timeout: float = FLUSH_TIMEOUT) -> FolderWatcher:
    return FolderWatcher(
        root,
        cookie_dir=root / ".git" / "cookies",
        ignored_dirs=[root / ".git"],
        flush_timeout=flush_timeout,
    )


@pytest.fixture
def watcher(root: Path):
    watcher = _watcher(root)
    watcher.start()
    yield watcher
    watcher.stop()


def test_reports_new_and_modified_files(watcher, root):
    (root / "new.txt").write_text("a")
    (root / "existing" / "file.txt").write_text("changed")

    changed = watcher.changed_paths()

    assert {"new.txt", "existing/file.txt"} <= changed
    assert watcher.healthy


def test_each_change_is_reported_once(watcher, root):
    (root / "new.txt").write_text("a")
    assert "new.txt" in watcher.changed_paths()
    assert "new.txt" not in watcher.changed_paths()


def test_ignores_changes_under_ignored_dirs(watcher, root):
    (root / ".git" / "index").write_text("index")
    (root / "visible.txt").write_text("v")

    changed = watcher.changed_paths()

    assert "visible.txt" in changed
    assert not any(path.startswith(".git") for path in changed)


def test_reports_files_in_a_new_nested_folder(watcher, root):
    nested = root / "a" / "b" / "c"
    nested.mkdir(parents=True)
    (nested / "deep.txt").write_text("d")

    changed = watcher.changed_paths()

    # Some backends report only the new top folder; a folder covers its contents.
    assert changed & {"a", "a/b", "a/b/c", "a/b/c/deep.txt"}


def test_reports_deleted_and_renamed_folders(watcher, root):
    (root / "other").mkdir()
    (root / "other" / "f.txt").write_text("f")
    watcher.changed_paths()

    shutil.rmtree(root / "existing")
    (root / "other").rename(root / "renamed")
    changed = watcher.changed_paths()

    assert changed & {"existing", "existing/file.txt"}
    assert "other" in changed or "other/f.txt" in changed
    assert "renamed" in changed or "renamed/f.txt" in changed


def test_stop_makes_watcher_unhealthy(root):
    watcher = _watcher(root)
    watcher.start()
    watcher.stop()

    assert not watcher.healthy
    with pytest.raises(WatcherUnhealthyError):
        watcher.changed_paths()


def test_start_twice_raises(watcher):
    with pytest.raises(RuntimeError):
        watcher.start()


def test_start_fails_when_os_watcher_fails(root):
    def failing_watch(*args, **kwargs):
        raise OSError("inotify watch limit reached")
        yield

    watcher = _watcher(root)
    started = time.monotonic()
    with patch.object(watchfiles, "watch", failing_watch):
        with pytest.raises(WatcherUnhealthyError, match="watch limit"):
            watcher.start()

    # The failure wakes the waiting flush; it does not wait for the timeout.
    assert time.monotonic() - started < FLUSH_TIMEOUT / 2
    assert not watcher.healthy


def test_flush_timeout_marks_unhealthy(root):
    def silent_watch(*args, stop_event: threading.Event, **kwargs):
        stop_event.wait()
        return
        yield

    watcher = _watcher(root, flush_timeout=0.2)
    with patch.object(watchfiles, "watch", silent_watch):
        with pytest.raises(WatcherUnhealthyError, match="no cookie event"):
            watcher.start()
        watcher.stop()

    assert not (root / ".git" / "cookies").exists() or not any(
        (root / ".git" / "cookies").iterdir()
    )


def test_watch_ending_unexpectedly_marks_unhealthy(root):
    def ending_watch(*args, **kwargs):
        return
        yield

    watcher = _watcher(root, flush_timeout=0.5)
    with patch.object(watchfiles, "watch", ending_watch):
        with pytest.raises(WatcherUnhealthyError):
            watcher.start()


def test_cookie_folder_creation_failure(root):
    watcher = _watcher(root)
    with patch.object(Path, "mkdir", side_effect=PermissionError("denied")):
        with pytest.raises(WatcherUnhealthyError, match="cookie folder"):
            watcher.start()


def test_record_maps_paths_relative_to_root(root):
    watcher = _watcher(root)
    resolved = str(root.resolve())

    watcher._record(
        {
            (watchfiles.Change.added, os.path.join(resolved, "a", "b.txt")),
            (watchfiles.Change.modified, resolved),
            (watchfiles.Change.modified, os.path.join(resolved, ".git")),
            (watchfiles.Change.modified, os.path.join(resolved, ".git", "index")),
        }
    )

    assert watcher._changed == {"a/b.txt"}
    assert watcher.healthy


def test_record_event_outside_root_marks_unhealthy(root, tmp_path):
    watcher = _watcher(root)
    watcher._record({(watchfiles.Change.added, str(tmp_path / "elsewhere.txt"))})
    assert not watcher.healthy


def test_record_wakes_cookie_waiter_after_other_paths(root):
    watcher = _watcher(root)
    waiter = threading.Event()
    watcher._pending_cookies["abc"] = waiter
    resolved = str(root.resolve())

    watcher._record(
        {
            (watchfiles.Change.added, os.path.join(resolved, ".git", "cookies", "abc")),
            (watchfiles.Change.added, os.path.join(resolved, "data.txt")),
        }
    )

    assert waiter.is_set()
    assert watcher._changed == {"data.txt"}

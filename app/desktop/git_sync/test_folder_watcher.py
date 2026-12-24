import os
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from app.desktop.git_sync import folder_watcher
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


def _watcher(
    root: Path, flush_timeout: float = FLUSH_TIMEOUT, start_timeout: float = 20.0
) -> FolderWatcher:
    return FolderWatcher(
        root,
        cookie_dir=root / ".git" / "cookies",
        ignored_dirs=[root / ".git"],
        flush_timeout=flush_timeout,
        start_timeout=start_timeout,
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
    assert watcher._notify is None
    with pytest.raises(WatcherUnhealthyError):
        watcher.changed_paths()


def test_start_twice_raises(watcher):
    with pytest.raises(RuntimeError):
        watcher.start()


def test_no_python_thread_while_idle(root):
    before = threading.active_count()
    watcher = _watcher(root)
    watcher.start()
    try:
        (root / "new.txt").write_text("a")
        assert threading.active_count() == before
        assert "new.txt" in watcher.changed_paths()
    finally:
        watcher.stop()


def test_events_while_not_draining_are_kept(watcher, root):
    (root / "while_idle.txt").write_text("a")
    time.sleep(0.5)

    assert "while_idle.txt" in watcher.changed_paths()


class FakeNotify:
    """Stands in for RustNotify; `on_watch` decides what each watch() call returns."""

    def __init__(self, on_watch: Callable[..., object]):
        self.on_watch = on_watch
        self.closed = False

    def watch(self, debounce_ms, step_ms, timeout_ms, stop_event):
        return self.on_watch(timeout_ms, stop_event)

    def close(self) -> None:
        self.closed = True


def _with_fake_notify(on_watch: Callable[..., object]):
    fake = FakeNotify(on_watch)
    return fake, patch.object(folder_watcher, "RustNotify", return_value=fake)


def _cookie_events(root: Path, names: set[str]) -> set[tuple[int, str]]:
    cookie_dir = str((root / ".git" / "cookies").resolve())
    return {(1, os.path.join(cookie_dir, name)) for name in names}


def test_start_keeps_writing_cookies_until_the_watch_is_ready(root):
    cookie_dir = root / ".git" / "cookies"
    ready_at = time.monotonic() + 0.3
    lost: set[str] = set()

    def deliver_only_cookies_written_once_ready(timeout_ms, stop_event):
        time.sleep(min(timeout_ms, 20) / 1000)
        if time.monotonic() < ready_at:
            return "timeout"
        present = {path.name for path in cookie_dir.iterdir()}
        if not lost:
            lost.update(present)
        new = present - lost
        return _cookie_events(root, new) if new else "timeout"

    fake, patched = _with_fake_notify(deliver_only_cookies_written_once_ready)
    watcher = _watcher(root, start_timeout=5.0)
    with patched:
        watcher.start()

    assert watcher.healthy
    assert lost
    assert not any(cookie_dir.iterdir())
    watcher.stop()
    assert fake.closed


def test_start_fails_when_os_watcher_fails(root):
    watcher = _watcher(root)
    with patch.object(
        folder_watcher, "RustNotify", side_effect=OSError("inotify watch limit")
    ):
        with pytest.raises(WatcherUnhealthyError, match="watch limit"):
            watcher.start()

    assert not watcher.healthy


def test_start_timeout_marks_unhealthy(root):
    def never_delivers(timeout_ms, stop_event):
        time.sleep(timeout_ms / 1000)
        return "timeout"

    _, patched = _with_fake_notify(never_delivers)
    watcher = _watcher(root, start_timeout=0.3)
    started = time.monotonic()
    with patched:
        with pytest.raises(WatcherUnhealthyError, match="no cookie event"):
            watcher.start()

    assert time.monotonic() - started < 2.0
    assert not any((root / ".git" / "cookies").iterdir())


def test_watch_error_marks_unhealthy(root):
    calls: list[int] = []

    def fails_after_start(timeout_ms, stop_event):
        calls.append(timeout_ms)
        if len(calls) == 1:
            cookies = {p.name for p in (root / ".git" / "cookies").iterdir()}
            return _cookie_events(root, cookies)
        raise RuntimeError("error in underlying watcher: overflow")

    _, patched = _with_fake_notify(fails_after_start)
    watcher = _watcher(root)
    with patched:
        watcher.start()
        with pytest.raises(WatcherUnhealthyError, match="overflow"):
            watcher.changed_paths()

    assert not watcher.healthy


def test_stop_ends_a_running_flush_promptly(root):
    first_call = threading.Event()

    def blocks_until_stopped(timeout_ms, stop_event):
        if not first_call.is_set():
            first_call.set()
            cookies = {p.name for p in (root / ".git" / "cookies").iterdir()}
            return _cookie_events(root, cookies)
        while not stop_event.is_set():
            time.sleep(0.01)
        return "stop"

    fake, patched = _with_fake_notify(blocks_until_stopped)
    watcher = _watcher(root)
    errors: list[Exception] = []

    def flush() -> None:
        try:
            watcher.changed_paths()
        except WatcherUnhealthyError as e:
            errors.append(e)

    with patched:
        watcher.start()
        flusher = threading.Thread(target=flush)
        flusher.start()
        time.sleep(0.1)
        stop_started = time.monotonic()
        watcher.stop()
        flusher.join(timeout=5)

    assert time.monotonic() - stop_started < 2.0
    assert not flusher.is_alive()
    assert errors
    assert fake.closed


def test_cookie_folder_creation_failure(root):
    watcher = _watcher(root)
    with patch.object(Path, "mkdir", side_effect=PermissionError("denied")):
        with pytest.raises(WatcherUnhealthyError, match="denied"):
            watcher.start()


def test_record_maps_paths_relative_to_root(root):
    watcher = _watcher(root)
    resolved = str(root.resolve())

    cookies = watcher._record(
        {
            (1, os.path.join(resolved, "a", "b.txt")),
            (2, resolved),
            (2, os.path.join(resolved, ".git")),
            (2, os.path.join(resolved, ".git", "index")),
            (1, os.path.join(resolved, ".git", "cookies", "abc")),
        }
    )

    assert watcher._changed == {"a/b.txt"}
    assert cookies == {"abc"}
    assert watcher.healthy


def test_record_event_outside_root_marks_unhealthy(root, tmp_path):
    watcher = _watcher(root)
    watcher._record({(1, str(tmp_path / "elsewhere.txt"))})
    assert not watcher.healthy

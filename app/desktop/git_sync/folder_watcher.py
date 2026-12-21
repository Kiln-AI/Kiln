import logging
import os
import threading
import uuid
from collections.abc import Iterable
from pathlib import Path

import watchfiles

logger = logging.getLogger(__name__)

# watchfiles waits STEP_MS after the last event before it hands over a batch, and
# never groups events for longer than DEBOUNCE_MS. Small values keep flush() fast.
_STEP_MS = 10
_DEBOUNCE_MS = 100
_STOP_JOIN_TIMEOUT = 5.0


class WatcherUnhealthyError(Exception):
    """The watcher stopped or may have missed events, so its paths can't be used."""


class FolderWatcher:
    """Collects the paths that change under a folder, from OS file events.

    `changed_paths()` returns the paths changed since its previous call, relative
    to the root and `/`-separated. Before it returns, it writes a cookie file into
    `cookie_dir` and waits for that file's own event, so every change made before
    the call has been delivered.

    The OS event APIs can drop events, and watchfiles does not report it (FSEvents
    rescans, inotify queue overflow and Windows buffer overflow are all discarded).
    A result is a hint, not proof that nothing else changed.
    """

    def __init__(
        self,
        root: Path,
        cookie_dir: Path,
        ignored_dirs: Iterable[Path] = (),
        flush_timeout: float = 2.0,
    ):
        self._root = root.resolve()
        self._root_prefixes = self._prefixes_for(root)
        self._cookie_dir = cookie_dir
        self._cookie_prefix = self._relative_dir(cookie_dir)
        self._ignored_prefixes = tuple(self._relative_dir(d) for d in ignored_dirs)
        self._flush_timeout = flush_timeout
        self._lock = threading.Lock()
        self._changed: set[str] = set()
        self._pending_cookies: dict[str, threading.Event] = {}
        self._unhealthy_reason: str | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def healthy(self) -> bool:
        return self._unhealthy_reason is None

    def start(self) -> None:
        """Start watching and wait until events arrive.

        Raises WatcherUnhealthyError if the OS watcher can't start or no events arrive.
        """
        if self._thread is not None:
            raise RuntimeError("FolderWatcher can only be started once")
        try:
            self._cookie_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self._mark_unhealthy(f"cannot create cookie folder: {e}")
            raise WatcherUnhealthyError(self._unhealthy_reason) from e
        self._thread = threading.Thread(
            target=self._run, name="kiln-folder-watcher", daemon=True
        )
        self._thread.start()
        self.changed_paths()

    def stop(self, wait: bool = True) -> None:
        """Stop watching. With `wait`, block until the OS watch is released."""
        self._stop_event.set()
        with self._lock:
            self._set_unhealthy_locked("watcher stopped", log=False)
        thread = self._thread
        if wait and thread is not None and thread is not threading.current_thread():
            thread.join(timeout=_STOP_JOIN_TIMEOUT)

    def changed_paths(self) -> set[str]:
        """Return the paths changed since the previous call.

        Raises WatcherUnhealthyError if the watcher failed, or if the cookie event
        did not arrive within the flush timeout.
        """
        self._wait_for_cookie()
        with self._lock:
            self._raise_if_unhealthy()
            changed, self._changed = self._changed, set()
        return changed

    def _wait_for_cookie(self) -> None:
        name = uuid.uuid4().hex
        delivered = threading.Event()
        with self._lock:
            self._raise_if_unhealthy()
            self._pending_cookies[name] = delivered
        cookie = self._cookie_dir / name
        try:
            cookie.write_bytes(b"")
            if not delivered.wait(self._flush_timeout):
                self._mark_unhealthy(
                    f"no cookie event within {self._flush_timeout:.1f}s"
                )
        except OSError as e:
            self._mark_unhealthy(f"cannot write cookie file: {e}")
        finally:
            with self._lock:
                self._pending_cookies.pop(name, None)
            cookie.unlink(missing_ok=True)

    def _run(self) -> None:
        try:
            for changes in watchfiles.watch(
                str(self._root),
                watch_filter=None,
                debounce=_DEBOUNCE_MS,
                step=_STEP_MS,
                stop_event=self._stop_event,
                debug=False,
                raise_interrupt=False,
                # Polling compares mtimes on a timer; it can miss quick edits.
                force_polling=False,
                ignore_permission_denied=False,
            ):
                self._record(changes)
        except Exception as e:
            self._mark_unhealthy(f"watcher failed: {e}")
            return
        if not self._stop_event.is_set():
            self._mark_unhealthy("watcher ended unexpectedly")

    def _record(self, changes: set[tuple[watchfiles.Change, str]]) -> None:
        cookies: list[str] = []
        with self._lock:
            for _change, raw_path in changes:
                relative = self._relative(raw_path)
                if relative is None:
                    self._set_unhealthy_locked(f"event outside the root: {raw_path}")
                    continue
                if relative == "":
                    continue
                if relative.startswith(self._cookie_prefix):
                    cookies.append(relative[len(self._cookie_prefix) :])
                elif not f"{relative}/".startswith(self._ignored_prefixes):
                    self._changed.add(relative)
            # Cookies are handled after the batch's other paths, so a waiter that
            # wakes up sees every change delivered with its cookie.
            for name in cookies:
                waiter = self._pending_cookies.get(name)
                if waiter is not None:
                    waiter.set()

    def _relative(self, raw_path: str) -> str | None:
        for prefix in self._root_prefixes:
            if raw_path == prefix:
                return ""
            if raw_path.startswith(prefix) and raw_path[len(prefix)] == os.sep:
                return raw_path[len(prefix) + 1 :].replace(os.sep, "/")
        return None

    def _relative_dir(self, path: Path) -> str:
        relative = path.resolve().relative_to(self._root).as_posix()
        return f"{relative}/"

    @staticmethod
    def _prefixes_for(root: Path) -> tuple[str, ...]:
        # FSEvents reports real paths (/private/var/... for /var/...); other
        # backends join event names onto the path that was watched.
        resolved = str(root.resolve())
        given = str(root.absolute())
        return (resolved,) if resolved == given else (resolved, given)

    def _mark_unhealthy(self, reason: str) -> None:
        with self._lock:
            self._set_unhealthy_locked(reason)

    def _set_unhealthy_locked(self, reason: str, log: bool = True) -> None:
        if self._unhealthy_reason is None:
            self._unhealthy_reason = reason
            if log:
                logger.warning(
                    "Folder watcher for %s is unhealthy: %s", self._root, reason
                )
        for waiter in self._pending_cookies.values():
            waiter.set()

    def _raise_if_unhealthy(self) -> None:
        if self._unhealthy_reason is not None:
            raise WatcherUnhealthyError(self._unhealthy_reason)

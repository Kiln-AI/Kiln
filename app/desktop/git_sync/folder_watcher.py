import logging
import os
import threading
import time
import uuid
from collections.abc import Iterable
from pathlib import Path

from watchfiles._rust_notify import RustNotify

logger = logging.getLogger(__name__)

# RustNotify.watch() polls every STEP_MS and returns once a step brings no new
# events, or after DEBOUNCE_MS. It only runs while a flush waits for its cookie.
_STEP_MS = 10
_DEBOUNCE_MS = 100
_START_COOKIE_INTERVAL = 0.1
_STOP_LOCK_WAIT = 1.0


class WatcherUnhealthyError(Exception):
    """The watcher stopped or may have missed events, so its paths can't be used."""


class FolderWatcher:
    """Collects the paths that change under a folder, from OS file events.

    The native watcher thread collects events with no Python wakeups. Python polls
    it only inside `changed_paths()`, which returns the paths changed since its
    previous call, relative to the root and `/`-separated. It first writes a cookie
    file into `cookie_dir` and waits for that file's own event, so every change
    made before the call has been delivered.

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
        start_timeout: float = 5.0,
    ):
        self._root = root.resolve()
        self._root_prefixes = self._prefixes_for(root)
        self._cookie_dir = cookie_dir
        self._cookie_prefix = self._relative_dir(cookie_dir)
        self._ignored_prefixes = tuple(self._relative_dir(d) for d in ignored_dirs)
        self._flush_timeout = flush_timeout
        self._start_timeout = start_timeout
        # Held for the whole of a start or a drain.
        self._lock = threading.Lock()
        self._changed: set[str] = set()
        self._unhealthy_reason: str | None = None
        self._stop_event = threading.Event()
        self._notify: RustNotify | None = None

    @property
    def healthy(self) -> bool:
        return self._unhealthy_reason is None

    def start(self) -> None:
        """Start watching and wait until events arrive.

        Raises WatcherUnhealthyError if the OS watcher can't start, or if no
        cookie event arrives within the start timeout.
        """
        with self._lock:
            if self._notify is not None or self._stop_event.is_set():
                raise RuntimeError("FolderWatcher can only be started once")
            try:
                self._cookie_dir.mkdir(parents=True, exist_ok=True)
                self._notify = RustNotify(
                    [str(self._root)],
                    False,  # debug
                    False,  # force_polling: polling compares mtimes and can miss edits
                    300,  # poll_delay_ms, unused without polling
                    True,  # recursive
                    False,  # ignore_permission_denied
                )
            except Exception as e:
                self._set_unhealthy(f"cannot start watcher: {e}")
                raise WatcherUnhealthyError(self._unhealthy_reason) from e
            try:
                # A new watch can take a while to deliver events (inotify adds one
                # watch per folder), so keep writing cookies until one arrives.
                self._drain_until_cookie(self._start_timeout, _START_COOKIE_INTERVAL)
                self._raise_if_unhealthy()
            finally:
                self._close_if_stopped()

    def stop(self) -> None:
        """Stop watching and release the OS watch.

        A running drain sees the stop within one poll step. If a start or drain
        still holds the lock after a short wait, it releases the watch itself.
        """
        self._set_unhealthy("watcher stopped", log=False)
        self._stop_event.set()
        if self._lock.acquire(timeout=_STOP_LOCK_WAIT):
            try:
                self._close_if_stopped()
            finally:
                self._lock.release()

    def changed_paths(self) -> set[str]:
        """Return the paths changed since the previous call.

        Raises WatcherUnhealthyError if the watcher failed, or if the cookie event
        did not arrive within the flush timeout.
        """
        with self._lock:
            try:
                self._raise_if_unhealthy()
                self._drain_until_cookie(self._flush_timeout, None)
                self._raise_if_unhealthy()
                changed, self._changed = self._changed, set()
            finally:
                self._close_if_stopped()
        return changed

    def _close_if_stopped(self) -> None:
        if self._stop_event.is_set() and self._notify is not None:
            notify, self._notify = self._notify, None
            notify.close()

    def _drain_until_cookie(
        self, timeout: float, cookie_interval: float | None
    ) -> None:
        """Collect events until a cookie written here is seen, or mark unhealthy.

        With `cookie_interval`, writes a new cookie at that interval; cookies from
        earlier attempts that arrive late also count.
        """
        notify = self._notify
        if notify is None:
            self._set_unhealthy("watcher not started")
            return
        deadline = time.monotonic() + timeout
        written: list[Path] = []
        next_cookie_at = time.monotonic()
        try:
            while True:
                now = time.monotonic()
                if now >= deadline:
                    self._set_unhealthy(f"no cookie event within {timeout:.1f}s")
                    return
                if now >= next_cookie_at:
                    cookie = self._cookie_dir / uuid.uuid4().hex
                    cookie.write_bytes(b"")
                    written.append(cookie)
                    next_cookie_at = (
                        now + cookie_interval if cookie_interval else deadline
                    )
                wait = min(deadline, next_cookie_at) - now
                raw = notify.watch(
                    _DEBOUNCE_MS, _STEP_MS, max(1, int(wait * 1000)), self._stop_event
                )
                if raw == "stop":
                    return
                if isinstance(raw, str):
                    continue
                seen = self._record(raw)
                if any(cookie.name in seen for cookie in written):
                    return
        except Exception as e:
            self._set_unhealthy(f"watcher failed: {e}")
        finally:
            for cookie in written:
                cookie.unlink(missing_ok=True)

    def _record(self, changes: Iterable[tuple[int, str]]) -> set[str]:
        """Add changed paths and return the names of the cookies seen."""
        cookies: set[str] = set()
        for _change, raw_path in changes:
            relative = self._relative(raw_path)
            if relative is None:
                self._set_unhealthy(f"event outside the root: {raw_path}")
                continue
            if relative == "":
                continue
            if relative.startswith(self._cookie_prefix):
                cookies.add(relative[len(self._cookie_prefix) :])
            elif not f"{relative}/".startswith(self._ignored_prefixes):
                self._changed.add(relative)
        return cookies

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

    def _set_unhealthy(self, reason: str, log: bool = True) -> None:
        if self._unhealthy_reason is None:
            self._unhealthy_reason = reason
            if log:
                logger.warning(
                    "Folder watcher for %s is unhealthy: %s", self._root, reason
                )

    def _raise_if_unhealthy(self) -> None:
        if self._unhealthy_reason is not None:
            raise WatcherUnhealthyError(self._unhealthy_reason)

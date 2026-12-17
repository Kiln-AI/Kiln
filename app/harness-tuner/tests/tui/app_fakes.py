"""Fakes for the app's tests: the threads' targets, a session, a headless
takeover, and a pilot helper that waits for a condition."""

from __future__ import annotations

import argparse
import asyncio
import threading
import time
from collections.abc import Callable, Coroutine, Sequence
from pathlib import Path
from queue import SimpleQueue
from typing import Any

from textual.app import App
from textual.pilot import Pilot

from kiln_harness_tuner.onboarding import OnboardingStopped
from kiln_harness_tuner.onboarding.error_screen import RunProgress
from kiln_harness_tuner.tui.app import AppMode, NamesLookup, Session, TunerApp
from kiln_harness_tuner.tui.bridge import AppTerminal, CancellableRunner
from kiln_harness_tuner.tui.handles import RunHandle, StartHandle
from kiln_harness_tuner.tui.model.events import Stamped
from kiln_harness_tuner.tui.model.fold import RunModel
from kiln_harness_tuner.tui.model.state import RunInfo
from kiln_harness_tuner.tui.screens.prompts import PromptPart
from kiln_harness_tuner.tui.theme import DARK

SIZE = (210, 62)
INFO = RunInfo(
    project_id="424242975950",
    task_id="424242783061",
    kiln_host="http://localhost:8757",
    task_name="Moderate posts",
)


async def until(pilot: Pilot[Any], condition: Callable[[], bool], timeout=5.0) -> None:
    """Let the app run until `condition` holds."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("the app did not get there in time")
        await pilot.pause(0.02)


def prompt_part(app: App[Any]) -> Any:
    """The prompt that has the focus now, or None: keys reach a prompt only
    once it has the focus."""
    node = app.focused
    while node is not None and not isinstance(node, PromptPart):
        node = node.parent
    return node


async def prompted(pilot: Pilot[Any], kind: type | None = None) -> Any:
    """Wait for a prompt (of `kind`, when given) to have the focus."""

    def ready() -> bool:
        part = prompt_part(pilot.app)
        return part is not None and (kind is None or isinstance(part, kind))

    await until(pilot, ready)
    return prompt_part(pilot.app)


class FakeStart:
    """A start target. It waits until `release` is set (at once with
    `wait=False`), then returns its namespace or raises `error`. `stop` is
    its handle's `on_stop`: it ends the wait with the stop, as the app's
    terminal makes the real start raise it."""

    def __init__(self, *, wait: bool = False, error: BaseException | None = None):
        self.release = threading.Event()
        if not wait:
            self.release.set()
        self.error = error
        self.args = argparse.Namespace()

    def __call__(self) -> argparse.Namespace:
        self.release.wait(10)
        if self.error is not None:
            raise self.error
        return self.args

    def stop(self, stop: OnboardingStopped) -> None:
        self.error = stop
        self.release.set()


class FakeRun:
    """A run target: an asyncio run that hands its loop and task to the
    handle, puts `events` on the queue as the loop's display would, then
    waits for `release` (at once with `wait=False`) or its cancel."""

    def __init__(
        self,
        events: Sequence[tuple[str, dict[str, Any]]] = (),
        *,
        wait: bool = True,
        error: BaseException | None = None,
    ):
        self.events = list(events)
        self.release = threading.Event()
        if not wait:
            self.release.set()
        self.error = error
        self.cancelled = False
        self.handle: RunHandle | None = None
        self.queue: SimpleQueue[Stamped] | None = None

    def __call__(self) -> str:
        return asyncio.run(self._main())

    async def _main(self) -> str:
        assert self.handle is not None and self.queue is not None
        task = asyncio.current_task()
        assert task is not None
        self.handle.started(asyncio.get_running_loop(), task)
        for kind, fields in self.events:
            self.queue.put(Stamped.now(kind, fields))
        # Bounded: a test that fails before it stops the run must not leave
        # this non-daemon thread to hold the process open. The bound is wide
        # because a run that reaches it ends as finished, not as cancelled, and
        # a test under coverage tracing can take over 10 s to stop the run.
        deadline = time.monotonic() + 60
        try:
            while not self.release.is_set() and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        if self.error is not None:
            raise self.error
        return "/reports/report.md"


def make_session(
    *,
    mode: AppMode = "app",
    start: FakeStart | None = None,
    run: FakeRun | None = None,
    stopped_by: list[int] | None = None,
    progress: RunProgress | None = None,
    model: Callable[[], RunModel] | None = None,
    lookup_names: NamesLookup | None = None,
) -> Session:
    queue: SimpleQueue[Stamped] = SimpleQueue()
    run = run if run is not None else FakeRun()
    run_handle = RunHandle(run, queue, stopped_by if stopped_by is not None else [])
    run.handle, run.queue = run_handle, queue
    run_progress = progress if progress is not None else RunProgress()
    start = start if start is not None else FakeStart()
    return Session(
        mode=mode,
        queue=queue,
        start=StartHandle(start, queue, on_stop=start.stop),
        run=run_handle,
        make_model=model or (lambda: RunModel(INFO, started=time.monotonic())),
        progress=lambda: run_progress,
        lookup_names=lookup_names,
    )


def make_app(session: Session, **kwargs: Any) -> TunerApp:
    kwargs.setdefault("signals", None)
    kwargs.setdefault("drain_interval", 0.02)
    return TunerApp(session, **kwargs)


class HeadlessTakeover:
    """`run_app`'s terminal, for tests: the app runs headless at 210×62,
    driven by `script` (a pilot coroutine), with no signal handlers. The
    prints the app captures are kept in `prints`."""

    signals = None

    def __init__(
        self,
        script: Callable[[Pilot[Any]], Coroutine[Any, Any, None]] | None = None,
        *,
        stray: Path | None = None,
    ):
        self.script = script
        self.prints: list[str] = []
        self.stray = stray
        self.settled: list[Path | None] = []
        self.app: TunerApp | None = None

    def theme(self) -> str:
        return DARK

    def print_sink(self, text: str) -> None:
        self.prints.append(text)

    def run(self, app: TunerApp) -> None:
        self.app = app
        # Bounded: an app that never closes fails the test instead of hanging it.
        fired = threading.Event()

        def stop() -> None:
            fired.set()
            app.call_from_thread(app.exit)

        watchdog = threading.Timer(20, stop)
        watchdog.daemon = True
        watchdog.start()
        try:
            app.run(headless=True, size=SIZE, auto_pilot=self.script)
        finally:
            watchdog.cancel()
        assert not fired.is_set(), "the app did not close by itself"

    def settle(self, run_log: Path | None) -> Path | None:
        self.settled.append(run_log)
        return self.stray


class Asking:
    """The app over a start that runs `ask(terminal)` on the start-up thread,
    behind a real `AppTerminal` (and `runner`, which a stop cancels): what a
    start-up prompt does with the keys the person presses. The app is in
    `app_startup` mode, so it closes when the start ends."""

    def __init__(
        self,
        ask: Callable[[AppTerminal], Any],
        *,
        interactive: bool = True,
        opener: Callable[[str], bool] = lambda _url: False,
        runner: CancellableRunner | None = None,
        **app_kwargs: Any,
    ):
        queue: SimpleQueue[Stamped] = SimpleQueue()
        self.terminal = AppTerminal(queue, interactive=interactive, opener=opener)
        self.runner = runner

        def unwind(stop: OnboardingStopped) -> None:
            self.terminal.abandon(stop)
            if runner is not None:
                runner.cancel()

        self.start = StartHandle(lambda: ask(self.terminal), queue, on_stop=unwind)
        session = Session(
            mode="app_startup",
            queue=queue,
            start=self.start,
            run=RunHandle(lambda: "", queue, []),
            make_model=lambda: RunModel(INFO, started=time.monotonic()),
            progress=RunProgress,
            # As `run_app` has it.
            uninterruptible=lambda: self.terminal.copying_demo,
        )
        self.app = make_app(session, **app_kwargs)

    @property
    def ended(self) -> bool:
        return self.start.outcome is not None


async def answered(ask: Callable[[AppTerminal], Any], *keys: str, **kwargs: Any) -> Any:
    """What `ask` returned once `keys` were pressed at its first prompt; or
    the error it raised."""
    asking = Asking(ask, **kwargs)
    async with asking.app.run_test(size=SIZE) as pilot:
        await prompted(pilot)
        await pilot.press(*keys)
        await until(pilot, lambda: asking.ended)
    outcome = asking.start.outcome
    assert outcome is not None
    return outcome.error if outcome.error is not None else outcome.value

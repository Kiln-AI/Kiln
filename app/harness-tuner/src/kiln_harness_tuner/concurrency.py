"""Fan-out helpers for the loop's three concurrent stretches — a wave's items,
the promotion gate's val fills, and one item's per-target measurements.

`asyncio.gather(return_exceptions=True)` or a plain `asyncio.wait` would
collect exceptions and re-raise the first only AFTER every sibling had
finished. A fatal — the circuit breaker on a 402, a 422 missing split, a
statistics contract mismatch — is a run-ending answer, so the siblings'
remaining work (an Opus session up to 30 min, more eval jobs that will hit
the same wall) would be money spent on a run that has already decided to
stop. `first_error_or_done` stops them at the first raise.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from typing import TypeVar

_Item = TypeVar("_Item")
_Result = TypeVar("_Result")


async def map_concurrently(
    call: Callable[[_Item], Awaitable[_Result]], items: Iterable[_Item]
) -> list[_Result]:
    """Run calls together, preserving result order and draining siblings on failure."""
    tasks: list[asyncio.Task[_Result]] = []

    async def run(item: _Item) -> _Result:
        try:
            return await call(item)
        except Exception:
            # A released semaphore can wake a queued drive before the parent
            # sees this error. Cancel it before yielding the event loop.
            current = asyncio.current_task()
            for sibling in tasks:
                if (
                    sibling is not current
                    and not sibling.done()
                    and not sibling.cancelling()
                ):
                    sibling.cancel()
            raise

    tasks.extend(asyncio.create_task(run(item)) for item in items)
    error = await first_error_or_done(tasks)
    if error is not None:
        raise error
    return [task.result() for task in tasks]


async def first_error_or_done(tasks: Iterable[asyncio.Task]) -> BaseException | None:
    """Wait for the tasks until one RAISES or all finish.

    Returns the error:
    - a task raised → every pending sibling is cancelled and awaited (their
      cancel paths kill subprocesses and cancel server jobs) and the first
      exception is returned;
    - all finished → None.
    A cancelled task never counts as an error."""
    remaining = set(tasks)
    try:
        while remaining:
            done, pending = await asyncio.wait(
                remaining, return_when=asyncio.FIRST_EXCEPTION
            )
            raised = [
                t for t in done if not t.cancelled() and t.exception() is not None
            ]
            if raised:
                await _cancel_all(pending)
                return raised[0].exception()
            remaining = pending
    except asyncio.CancelledError:
        # The CALLER was cancelled (sibling fatal, Ctrl+C, SIGTERM).
        # `asyncio.gather` cancelled its children in this case; `asyncio.wait`
        # does not — so without this the per-target measurements and the val
        # fills keep running, and their cancel paths (which kill subprocesses
        # and cancel server jobs) never run.
        await _cancel_all(remaining)
        raise
    return None


async def _cancel_all(tasks: Iterable[asyncio.Task]) -> None:
    pending = [t for t in tasks if not t.done()]
    for task in pending:
        if not task.cancelling():
            task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)

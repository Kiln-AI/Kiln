"""Forward new Kiln memory records into the run event log."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from kiln_harness_tuner.memory_schema import record_kind

if TYPE_CHECKING:
    from kiln_harness_tuner.memory import MemoryWriter
    from kiln_harness_tuner.orchestrator import EventLog

logger = logging.getLogger(__name__)


@dataclass(eq=False)
class _SessionWindow:
    role: str
    start: datetime
    end: datetime | None = None

    def includes(self, at: datetime) -> bool:
        return self.start <= at and (self.end is None or at <= self.end)


class NativeMemoryFeed:
    """Forward new Kiln memory summaries once, across overlapping CLI sessions."""

    def __init__(self, memory: MemoryWriter, log: Callable[[], EventLog]):
        self.memory = memory
        self.log = log
        self._seen: set[str] = set()
        self._open: dict[_SessionWindow, list[_SessionWindow]] = {}

    @asynccontextmanager
    async def session(self, agent: str, label: str) -> AsyncIterator[None]:
        window = _SessionWindow(agent, datetime.now(UTC))
        overlaps = list(self._open)
        for others in self._open.values():
            others.append(window)
        self._open[window] = overlaps
        cancelled = False
        try:
            yield
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            window.end = datetime.now(UTC)
            del self._open[window]
            if not cancelled:
                await self._collect(window, overlaps, label)

    async def _collect(
        self, window: _SessionWindow, overlaps: list[_SessionWindow], label: str
    ) -> None:
        try:
            rows = await self.memory.agent_creations_since(window.start)
            for row in rows:
                at = row.created_at
                if at is None or not window.includes(at) or row.id in self._seen:
                    continue
                role = (
                    "" if any(other.includes(at) for other in overlaps) else window.role
                )
                self.log().event(
                    "memory_written",
                    id=row.id,
                    op="create",
                    role=role,
                    scope=row.scope,
                    tags=row.tags,
                    overview=row.overview,
                    record_kind=record_kind(row.tags, row.overview).value,
                    written_at=at.isoformat(),
                    forwarded_by=label,
                )
                self._seen.add(row.id)
        except Exception:
            logger.warning("Could not collect Kiln memory for %s", label, exc_info=True)

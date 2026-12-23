"""Optional per-query retrieval checks shared by subject tools and queued execution."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextvars import ContextVar
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from kiln_ai.adapters.vector_store.base_vector_store_adapter import SearchResult
    from kiln_ai.datamodel.project import Project
    from kiln_ai.datamodel.rag import RagConfig


class RagSearchGuard(Protocol):
    async def require_safe_retrieval(
        self, project: Project, rag_config: RagConfig
    ) -> None: ...
    async def require_retrieved_chunks(
        self, results: Sequence[SearchResult]
    ) -> None: ...
    async def document_filter(self, project: Project) -> Callable[[str], bool] | None:
        """For ``kiln.documents``: a test that is True for a document text that must
        stay hidden, or None when every document can be read."""
        ...


# Optional request context, inherited by nested task tools and background eval jobs.
# One guard instance per query keeps concurrent searches' checked corpora separate.
RagSearchGuardFactory = Callable[[], RagSearchGuard]
rag_search_guard: ContextVar[RagSearchGuardFactory | None] = ContextVar(
    "rag_search_guard", default=None
)

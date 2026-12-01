import asyncio
from collections.abc import Callable, Collection, Iterable, Sequence
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, HTTPException, Request
from kiln_ai.datamodel import Project, Task
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read

from kiln_server.access import messages
from kiln_server.access.retrieval import CheckedCorpus, checked_retrieval_corpus
from kiln_server.access.roles import NO_ROLE, Role
from kiln_server.access.withheld import ItemRef, WithheldItems

if TYPE_CHECKING:
    from kiln_ai.adapters.vector_store.base_vector_store_adapter import SearchResult


class EvalAccess:
    """The caller's split filters, shared by the reads within one request."""

    def __init__(self, role: Role):
        self._role = role
        self._corpus: CheckedCorpus | None = None
        self._filters: dict[str | None, WithheldItems] = {}

    @property
    def withholds_item_data(self) -> bool:
        return bool(self._role.withheld_item_splits)

    def _withheld(self, task: Task) -> WithheldItems:
        if task.id not in self._filters:
            self._filters[task.id] = WithheldItems.for_task(
                task, self._role.withheld_item_splits
            )
        return self._filters[task.id]

    async def require_safe_retrieval(
        self, project: Project, rag_config: RagConfig
    ) -> None:
        splits = self._role.withheld_item_splits
        if not splits:
            return
        try:
            self._corpus = await to_thread_retrying_torn_read(
                lambda: checked_retrieval_corpus(project, rag_config, splits)
            )
        except Exception:
            # A validation or read error can quote protected text from the project.
            raise HTTPException(403, messages.retrieval()) from None

    async def require_retrieved_chunks(self, results: Sequence["SearchResult"]) -> None:
        corpus = self._corpus
        if corpus is None:
            return
        contains_chunk = corpus.contains_chunk
        if not await asyncio.to_thread(
            lambda: all(
                contains_chunk(hit.document_id, hit.chunk_text) for hit in results
            )
        ):
            raise HTTPException(403, messages.retrieval())

    def search_failure_detail(self, error: Exception) -> str:
        if self._role.withheld_item_splits:
            return "Search failed while reading the checked corpus."
        return f"Search failed: {error!s}"

    def require_rows(self, split: str) -> None:
        if split in self._role.withheld_item_splits:
            raise HTTPException(403, messages.rows(self._role, split))

    def require_numbers(self, split: str) -> None:
        if split in self._role.withheld_number_splits:
            raise HTTPException(403, messages.numbers(self._role, split))

    def require_item(self, task: Task | Callable[[], Task], item: ItemRef) -> None:
        if not self._role.withheld_item_splits:
            return
        task = task() if callable(task) else task
        if self._withheld(task).contains(task, item):
            kind, item_id = (
                item if isinstance(item, tuple) else (type(item).__name__, item.id)
            )
            raise HTTPException(403, messages.item(kind, str(item_id)))

    def require_items(self, task: Task, items: Sequence[ItemRef]) -> None:
        if not self._role.withheld_item_splits or not items:
            return
        filters = self._withheld(task)
        count = sum(filters.contains(task, item) for item in items)
        if count:
            raise HTTPException(403, messages.items(count, len(items)))

    def require_excluded_splits(self, excluded: Collection[str] | None) -> None:
        if missing := self._role.withheld_item_splits.difference(excluded or ()):
            raise HTTPException(403, messages.excluded(missing))

    def require_no_withheld_items(self, what: str) -> None:
        if self._role.withheld_item_splits:
            raise HTTPException(403, messages.bulk(what))

    def hidden_memory_tags(self) -> frozenset[str]:
        return self._role.hidden_memory_tags

    def require_visible_tags(self, tags: Iterable[str] | None) -> None:
        if self._role.hidden_memory_tags and (
            hidden := self._role.hidden_memory_tags.intersection(tags or ())
        ):
            raise HTTPException(403, messages.hidden_tag(min(hidden)))

    def require_writable_tags(
        self, tags: Iterable[str] | None, memory_id: str | None = None
    ) -> None:
        if self._role.unwritable_memory_tags and (
            protected := self._role.unwritable_memory_tags.intersection(tags or ())
        ):
            raise HTTPException(403, messages.unwritable_tag(min(protected), memory_id))


async def eval_access(request: Request) -> EvalAccess:
    return EvalAccess(getattr(request.state, "role", NO_ROLE))


EvalAccessDep = Annotated[EvalAccess, Depends(eval_access)]

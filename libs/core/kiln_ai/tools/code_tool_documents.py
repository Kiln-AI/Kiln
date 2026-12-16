"""The project's document library as code tools and code evals see it (``kiln.documents``).

Parent-side: :class:`~kiln_ai.tools.sandbox_bridge.NestedToolServer` serves the child's
requests from one :class:`ProjectDocuments`. Its methods block on disk reads; call
them in a thread.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from kiln_ai.datamodel.extraction import Document, Extraction
from kiln_ai.datamodel.project import Project

__all__ = [
    "DocumentAccessError",
    "ProjectDocuments",
]

# Original files of these types are returned as they are; other kinds are read from
# an extraction.
_TEXT_MIME_TYPES = frozenset({"text/plain", "text/markdown", "text/md", "text/html"})
_MAX_PROBLEMS_SHOWN = 5


class DocumentAccessError(Exception):
    """A document can't be listed or read; the message is shown to the code's author."""


class ProjectDocuments:
    """One code run's read-only view of its project's documents.

    Keeps the project's documents by id after the first request, so later reads
    don't scan the project again. A read that misses an id scans once more, since
    documents can be added while the code runs. Owned by one
    :class:`~kiln_ai.tools.sandbox_bridge.NestedToolServer`, so it lives for one run.

    With *withheld* (a run that protects held-out eval data, see
    :mod:`kiln_ai.tools.retrieval_guard`), a document whose name, description, tags
    or text it flags is hidden: it is not listed, and a read of it fails as if the
    id did not exist, so the code can't tell it from a missing document.
    """

    def __init__(
        self, project: Project, withheld: Callable[[str], bool] | None = None
    ) -> None:
        self._project = project
        self._withheld = withheld
        self._documents: dict[str, Document] | None = None
        self._hidden: dict[str, bool] = {}

    def list_documents(self, tags: list[str] | None) -> list[dict[str, Any]]:
        """Describe the project's documents, oldest first.

        With *tags*, keep the documents that have at least one of them, as the
        document library's own filter does.
        """
        documents = list(self._scan().values())
        if tags:
            documents = [d for d in documents if any(t in d.tags for t in tags)]
        if self._withheld is not None:
            archived = self._archived_extractor_config_ids()
            documents = [d for d in documents if not self._is_hidden(d, archived)]
        documents.sort(key=lambda d: (d.created_at, d.id or ""))
        return [
            {
                "id": d.id,
                "name": d.friendly_name,
                "description": d.description,
                "tags": list(d.tags),
                "kind": d.kind.value,
                "mime_type": d.original_file.mime_type,
                "created_at": d.created_at.isoformat(),
            }
            for d in documents
        ]

    def read(self, document_id: str) -> str:
        """Return a document's text.

        A text file is returned as uploaded. Any other file (a PDF, an image) is read
        from an extraction (see :func:`_pick_extraction`), so it must have been
        extracted first.

        Raises:
            DocumentAccessError: no such document in the project, or no text to return.
        """
        return self.read_many([document_id])[document_id]

    def read_many(self, document_ids: list[str]) -> dict[str, str]:
        """Return the text of each document, keyed by id, read as :meth:`read` reads one.

        Raises:
            DocumentAccessError: any document is missing or has no text. Nothing is
                returned then; the message names each failing document.
        """
        wanted = list(dict.fromkeys(document_ids))
        documents = self._documents
        if documents is None or any(i not in documents for i in wanted):
            documents = self._scan()
        archived = self._archived_extractor_config_ids() if wanted else set()

        texts: dict[str, str] = {}
        problems: list[str] = []
        for document_id in wanted:
            document = documents.get(document_id)
            if document is not None and self._is_hidden(document, archived):
                document = None
            try:
                texts[document_id] = _document_text(document, document_id, archived)
            except DocumentAccessError as exc:
                problems.append(str(exc))
        if len(problems) == 1:
            raise DocumentAccessError(problems[0])
        if problems:
            shown = " ".join(problems[:_MAX_PROBLEMS_SHOWN])
            more = len(problems) - _MAX_PROBLEMS_SHOWN
            raise DocumentAccessError(
                f"{len(problems)} of {len(wanted)} documents could not be read. {shown}"
                + (f" (and {more} more)" if more > 0 else "")
            )
        return texts

    def _scan(self) -> dict[str, Document]:
        if self._project.path is None:
            raise DocumentAccessError(
                "The project has not been saved, so it has no documents."
            )
        documents = {
            d.id: d for d in self._project.documents(readonly=True) if d.id is not None
        }
        self._documents = documents
        self._hidden.clear()
        return documents

    def _is_hidden(self, document: Document, archived: set[str]) -> bool:
        if self._withheld is None:
            return False
        key = str(document.id)
        if key not in self._hidden:
            # One text, so an input split across fields is still found.
            fields = [
                document.name,
                document.friendly_name,
                document.description or "",
                *document.tags,
            ]
            try:
                fields.append(_document_text(document, key, archived))
            except DocumentAccessError:
                pass  # No text to show, so only the metadata can leak.
            self._hidden[key] = self._withheld("\n".join(fields))
        return self._hidden[key]

    def _archived_extractor_config_ids(self) -> set[str]:
        return {
            str(c.id)
            for c in self._project.extractor_configs(readonly=True)
            if c.is_archived
        }


def _document_text(
    document: Document | None, document_id: str, archived_configs: set[str]
) -> str:
    if document is None or document.path is None:
        raise DocumentAccessError(
            f"No document with id '{document_id}' in this project. "
            "Use kiln.documents.list() to see the ids."
        )

    if document.original_file.mime_type in _TEXT_MIME_TYPES:
        path = document.original_file.attachment.resolve_path(document.path.parent)
        return _read_text(path, document_id)

    extraction = _pick_extraction(document.extractions(readonly=True), archived_configs)
    if extraction is None or extraction.path is None:
        raise DocumentAccessError(
            f"Document '{document_id}' is a {document.original_file.mime_type} file "
            "with no extraction yet. Extract it in the document library first."
        )
    return _read_text(
        extraction.output.resolve_path(extraction.path.parent), document_id
    )


def _pick_extraction(
    extractions: list[Extraction], archived_configs: set[str]
) -> Extraction | None:
    """The newest extraction made by an extractor config that is not archived, or
    the newest of all when every config is archived. RAG uses active configs, so this
    keeps code reading the same text that search sees."""
    saved = [e for e in extractions if e.path]
    active = [e for e in saved if str(e.extractor_config_id) not in archived_configs]
    candidates = active or saved
    return max(candidates, key=lambda e: e.created_at) if candidates else None


def _read_text(path: Path, document_id: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise DocumentAccessError(
            f"Could not read document '{document_id}': {exc}"
        ) from exc

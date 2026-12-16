"""The project's document library as code tools and code evals see it (``kiln.documents``).

Parent-side: :class:`~kiln_ai.tools.sandbox_bridge.NestedToolServer` calls these on
behalf of the child process. Both functions block on disk reads; call them in a thread.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from kiln_ai.datamodel.extraction import Document
from kiln_ai.datamodel.project import Project

__all__ = [
    "DocumentAccessError",
    "list_project_documents",
    "read_project_document",
    "read_project_documents",
]

# Original files of these types are returned as they are; other kinds are read from
# their newest extraction.
_TEXT_MIME_TYPES = frozenset({"text/plain", "text/markdown", "text/md", "text/html"})
_MAX_PROBLEMS_SHOWN = 5


class DocumentAccessError(Exception):
    """A document can't be listed or read; the message is shown to the code's author."""


def list_project_documents(
    project: Project, tags: list[str] | None
) -> list[dict[str, Any]]:
    """Describe the project's documents, oldest first.

    With *tags*, keep the documents that have at least one of them, as the
    document library's own filter does.
    """
    documents = project.documents(readonly=True)
    if tags:
        documents = [d for d in documents if any(t in d.tags for t in tags)]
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


def read_project_document(project: Project, document_id: str) -> str:
    """Return a document's text.

    A text file is returned as uploaded. Any other file (a PDF, an image) is read
    from its newest extraction, so it must have been extracted first.

    Raises:
        DocumentAccessError: no such document in the project, or no text to return.
    """
    return read_project_documents(project, [document_id])[document_id]


def read_project_documents(project: Project, document_ids: list[str]) -> dict[str, str]:
    """Return the text of each document, keyed by id, read as :func:`read_project_document`
    reads one. Finds all of them in one pass over the project's documents.

    Raises:
        DocumentAccessError: any document is missing or has no text. Nothing is
            returned then; the message names each failing document.
    """
    if project.path is None:
        raise DocumentAccessError(
            "The project has not been saved, so it has no documents."
        )
    wanted = list(dict.fromkeys(document_ids))
    found = Document.from_ids_and_parent_path(set(wanted), project.path, readonly=True)
    texts: dict[str, str] = {}
    problems: list[str] = []
    for document_id in wanted:
        try:
            texts[document_id] = _document_text(found.get(document_id), document_id)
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


def _document_text(document: Document | None, document_id: str) -> str:
    if document is None or document.path is None:
        raise DocumentAccessError(
            f"No document with id '{document_id}' in this project. "
            "Use kiln.documents.list() to see the ids."
        )

    if document.original_file.mime_type in _TEXT_MIME_TYPES:
        path = document.original_file.attachment.resolve_path(document.path.parent)
        return _read_text(path, document_id)

    extractions = [e for e in document.extractions(readonly=True) if e.path]
    if not extractions:
        raise DocumentAccessError(
            f"Document '{document_id}' is a {document.original_file.mime_type} file "
            "with no extraction yet. Extract it in the document library first."
        )
    newest = max(extractions, key=lambda e: e.created_at)
    assert newest.path is not None
    return _read_text(newest.output.resolve_path(newest.path.parent), document_id)


def _read_text(path: Path, document_id: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise DocumentAccessError(
            f"Could not read document '{document_id}': {exc}"
        ) from exc

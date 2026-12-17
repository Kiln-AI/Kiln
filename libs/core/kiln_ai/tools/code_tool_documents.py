"""The project's document library as code tools and code evals see it (``kiln.documents``).

Parent-side: :class:`~kiln_ai.tools.sandbox_bridge.NestedToolServer` serves the child's
requests from one :class:`ProjectDocuments`. Its methods block on disk reads; call
them in a thread.
"""

from __future__ import annotations

import html
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from kiln_ai.datamodel.extraction import Document, Extraction
from kiln_ai.datamodel.project import Project
from kiln_ai.sandbox.tools_surface import read_failure_message

__all__ = [
    "DocumentAccessError",
    "ProjectDocuments",
]

# Original files of these types are returned as they are; other kinds are read from
# an extraction.
_TEXT_MIME_TYPES = frozenset({"text/plain", "text/markdown", "text/md", "text/html"})
_HTML_TAG = re.compile(r"<[^>]*>")


class DocumentAccessError(Exception):
    """A document can't be listed or read; the message is shown to the code's author."""


class _Source(NamedTuple):
    """The file a document's text comes from."""

    path: Path
    # True for the uploaded file, False for an extraction of it.
    original: bool


# What a guard verdict for one listed document was made from: its id, its metadata,
# and the path, modification time and size of its text's file (None: no text).
_VerdictKey = tuple[str, tuple[str, ...], tuple[str, int, int] | None]


class ProjectDocuments:
    """One code run's read-only view of its project's documents.

    Keeps the project's documents by id after the first request, so later reads
    don't scan the project again. A read that misses an id scans once more, since
    documents can be added while the code runs. Owned by one
    :class:`~kiln_ai.tools.sandbox_bridge.NestedToolServer`, so it lives for one run.

    With *withheld* (a run that protects held-out eval data, see
    :mod:`kiln_ai.tools.retrieval_guard`), a document whose name, description, tags
    or text it flags is hidden: it is not listed, and a read of it fails with the
    same message as a read of a missing id. Each read checks the text it returns,
    so a text that changes during the run is checked again. The document library
    API still lists every document, so this hides the text of a document, not the
    fact that it exists.
    """

    def __init__(
        self, project: Project, withheld: Callable[[str], bool] | None = None
    ) -> None:
        self._project = project
        self._withheld = withheld
        self._lock = threading.Lock()
        self._documents: dict[str, Document] | None = None
        self._verdicts: dict[_VerdictKey, bool] = {}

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
            documents = [d for d in documents if not self._listed_hidden(d, archived)]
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

        A text file is returned as uploaded, decoded as UTF-8 (a byte order mark is
        removed, line endings are kept). Any other file (a PDF, an image), or a text
        file that is not UTF-8, is read from an extraction (see
        :func:`_pick_extraction`), so it must have been extracted first.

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
        with self._lock:
            documents = self._documents
        if documents is None or any(i not in documents for i in wanted):
            documents = self._scan()
        archived = self._archived_extractor_config_ids() if wanted else set()

        texts: dict[str, str] = {}
        problems: list[str] = []
        for document_id in wanted:
            try:
                texts[document_id] = self._read_checked(
                    documents.get(document_id), document_id, archived
                )
            except DocumentAccessError as exc:
                problems.append(str(exc))
        if problems:
            raise DocumentAccessError(read_failure_message(problems, len(wanted)))
        return texts

    def _scan(self) -> dict[str, Document]:
        if self._project.path is None:
            raise DocumentAccessError(
                "The project has not been saved, so it has no documents."
            )
        with self._lock:
            documents = {
                d.id: d
                for d in self._project.documents(readonly=True)
                if d.id is not None
            }
            self._documents = documents
        return documents

    def _read_checked(
        self, document: Document | None, document_id: str, archived: set[str]
    ) -> str:
        """Read the text once, and under a guard check that same text before it is
        returned."""
        if document is None or document.path is None:
            raise _missing(document_id)
        try:
            text = _document_text(document, document_id, archived)
        except DocumentAccessError:
            if self._withheld is not None and self._overlaps(document, None):
                raise _missing(document_id) from None
            raise
        if self._withheld is not None and self._overlaps(document, text):
            raise _missing(document_id)
        return text

    def _listed_hidden(self, document: Document, archived: set[str]) -> bool:
        """The guard's verdict for a listed document.

        A verdict is kept for its metadata and the stamp of its text's file, so a
        later list checks a document again when either changes. Reads don't use
        these verdicts: each read checks the text it returns.
        """
        document_id = str(document.id)
        try:
            source = _text_source(document, document_id, archived)
            stamp = _stamp(source.path)
        except (DocumentAccessError, OSError):
            source, stamp = None, None
        key: _VerdictKey = (document_id, _metadata(document), stamp)
        with self._lock:
            verdict = self._verdicts.get(key)
        if verdict is None:
            text = None
            if source is not None:
                try:
                    text = _read_source(document, document_id, source, archived)
                except (DocumentAccessError, OSError):
                    pass  # No text to show, so only the metadata can leak.
            verdict = self._overlaps(document, text)
            with self._lock:
                self._verdicts[key] = verdict
        return verdict

    def _overlaps(self, document: Document, text: str | None) -> bool:
        assert self._withheld is not None
        # One text, so an input split across fields is still found.
        fields = list(_metadata(document))
        if text is not None:
            fields.extend(_text_forms(text, document.original_file.mime_type))
        return self._withheld("\n".join(fields))

    def _archived_extractor_config_ids(self) -> set[str]:
        return {
            str(c.id)
            for c in self._project.extractor_configs(readonly=True)
            if c.is_archived
        }


def _missing(document_id: str) -> DocumentAccessError:
    return DocumentAccessError(
        f"No document with id '{document_id}' in this project. "
        "Use kiln.documents.list() to see the ids."
    )


def _metadata(document: Document) -> tuple[str, ...]:
    return (
        document.name,
        document.friendly_name,
        document.description or "",
        *document.tags,
    )


def _text_forms(text: str, mime_type: str) -> list[str]:
    """The text, and the forms a reader sees in it: HTML entities decoded and, for
    an HTML file, the markup removed. A held-out input in any form hides the
    document."""
    forms = [text]
    if mime_type == "text/html":
        # Joined and spaced, since a tag can sit inside a word or between two.
        candidates = [_HTML_TAG.sub("", text), _HTML_TAG.sub(" ", text)]
    else:
        candidates = [text]
    for candidate in candidates:
        decoded = html.unescape(candidate)
        if decoded not in forms:
            forms.append(decoded)
    return forms


def _document_text(document: Document, document_id: str, archived: set[str]) -> str:
    try:
        source = _text_source(document, document_id, archived)
        return _read_source(document, document_id, source, archived)
    except OSError as exc:
        if document.path is not None and not document.path.exists():
            # Deleted after the scan.
            raise _missing(document_id) from exc
        raise DocumentAccessError(
            f"Could not read document '{document_id}': {exc.strerror or exc}"
        ) from exc


def _text_source(document: Document, document_id: str, archived: set[str]) -> _Source:
    """Where the text comes from: the uploaded file of a text type, else the
    extraction that :func:`_pick_extraction` picks."""
    assert document.path is not None
    if document.original_file.mime_type in _TEXT_MIME_TYPES:
        return _Source(
            document.original_file.attachment.resolve_path(document.path.parent),
            original=True,
        )
    return _extraction_source(document, document_id, archived)


def _extraction_source(
    document: Document, document_id: str, archived: set[str]
) -> _Source:
    extraction = _pick_extraction(document.extractions(readonly=True), archived)
    if extraction is None or extraction.path is None:
        raise DocumentAccessError(
            f"Document '{document_id}' is a {document.original_file.mime_type} file "
            "with no extraction yet. Extract it in the document library first."
        )
    return _Source(
        extraction.output.resolve_path(extraction.path.parent), original=False
    )


def _read_source(
    document: Document, document_id: str, source: _Source, archived: set[str]
) -> str:
    try:
        return _read_text(source.path)
    except UnicodeDecodeError:
        if not source.original:
            raise DocumentAccessError(
                f"Could not read document '{document_id}': its extraction is not "
                "UTF-8 text."
            ) from None
    # A text file in another encoding: its extraction has the text.
    try:
        extraction = _extraction_source(document, document_id, archived)
    except DocumentAccessError:
        raise DocumentAccessError(
            f"Document '{document_id}' is not UTF-8 text and has no extraction yet. "
            "Extract it in the document library first."
        ) from None
    return _read_source(document, document_id, extraction, archived)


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


def _read_text(path: Path) -> str:
    """The file's text as written: UTF-8 with no byte order mark, line endings kept."""
    return path.read_bytes().decode("utf-8-sig")


def _stamp(path: Path) -> tuple[str, int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path), stat.st_mtime_ns, stat.st_size)

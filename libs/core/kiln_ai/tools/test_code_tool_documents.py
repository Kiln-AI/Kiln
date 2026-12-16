from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from kiln_ai.datamodel.basemodel import KilnAttachmentModel
from kiln_ai.datamodel.extraction import (
    Document,
    Extraction,
    ExtractionSource,
    FileInfo,
    Kind,
)
from kiln_ai.datamodel.project import Project
from kiln_ai.tools.code_tool_documents import (
    DocumentAccessError,
    list_project_documents,
    read_project_document,
    read_project_documents,
)


@pytest.fixture
def project(tmp_path) -> Project:
    p = Project(name="docs_project", path=tmp_path / "project" / "project.kiln")
    p.save_to_file()
    return p


def _add_document(
    project: Project,
    tmp_path,
    name: str,
    content: bytes,
    mime_type: str = "text/plain",
    tags: list[str] | None = None,
) -> Document:
    source = tmp_path / f"{name}.upload"
    source.write_bytes(content)
    document = Document(
        name=name,
        description=f"{name} description",
        parent=project,
        original_file=FileInfo(
            filename=f"{name}.bin",
            size=len(content),
            mime_type=mime_type,
            attachment=KilnAttachmentModel.from_file(source),
        ),
        kind=Kind.DOCUMENT,
        tags=tags or [],
    )
    document.save_to_file()
    return document


def _add_extraction(
    document: Document, tmp_path, text: str, created_at: datetime
) -> Extraction:
    source = tmp_path / f"{document.id}-{created_at.timestamp()}.md"
    source.write_text(text, encoding="utf-8")
    extraction = Extraction(
        source=ExtractionSource.PROCESSED,
        extractor_config_id="extractor-1",
        output=KilnAttachmentModel.from_file(source),
        parent=document,
        created_at=created_at,
    )
    extraction.save_to_file()
    return extraction


class TestListProjectDocuments:
    def test_lists_every_document_oldest_first(self, project, tmp_path):
        first = _add_document(project, tmp_path, "first", b"a", tags=["day_1"])
        second = _add_document(project, tmp_path, "second", b"b", tags=["day_2"])

        listed = list_project_documents(project, None)

        assert [d["id"] for d in listed] == [first.id, second.id]
        assert listed[0] == {
            "id": first.id,
            "name": "first",
            "description": "first description",
            "tags": ["day_1"],
            "kind": "document",
            "mime_type": "text/plain",
            "created_at": first.created_at.isoformat(),
        }

    @pytest.mark.parametrize(
        "tags,expected",
        [
            (["day_1"], ["first"]),
            (["day_2", "missing"], ["second"]),
            (["day_1", "day_2"], ["first", "second"]),
            (["missing"], []),
            ([], ["first", "second"]),
        ],
    )
    def test_tags_keep_documents_with_any_of_them(
        self, project, tmp_path, tags, expected
    ):
        _add_document(project, tmp_path, "first", b"a", tags=["day_1"])
        _add_document(project, tmp_path, "second", b"b", tags=["day_2"])

        assert [d["name"] for d in list_project_documents(project, tags)] == expected


class TestReadProjectDocument:
    @pytest.mark.windows_ci
    def test_text_file_is_returned_as_uploaded(self, project, tmp_path):
        content = "# Título\n\nlinha com acentuação\n"
        document = _add_document(
            project, tmp_path, "notes", content.encode("utf-8"), "text/markdown"
        )

        assert read_project_document(project, str(document.id)) == content

    def test_other_files_are_read_from_the_newest_extraction(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        now = datetime.now()
        _add_extraction(document, tmp_path, "old text", now - timedelta(hours=1))
        _add_extraction(document, tmp_path, "new text", now)

        assert read_project_document(project, str(document.id)) == "new text"

    def test_file_without_extraction_is_an_error(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )

        with pytest.raises(DocumentAccessError, match="no extraction yet"):
            read_project_document(project, str(document.id))

    def test_unknown_id_is_an_error(self, project):
        with pytest.raises(DocumentAccessError, match="No document with id 'nope'"):
            read_project_document(project, "nope")

    def test_unsaved_project_is_an_error(self):
        with pytest.raises(DocumentAccessError, match="has not been saved"):
            read_project_document(Project(name="unsaved"), "any")

    def test_unreadable_file_is_an_error(self, project, tmp_path):
        document = _add_document(project, tmp_path, "binary", b"\xff\xfe\xfa")

        with pytest.raises(DocumentAccessError, match="Could not read document"):
            read_project_document(project, str(document.id))


class TestReadProjectDocuments:
    def test_returns_each_text_by_id_from_one_scan(self, project, tmp_path):
        first = _add_document(project, tmp_path, "first", b"one")
        second = _add_document(project, tmp_path, "second", b"two")
        ids = [str(second.id), str(first.id), str(second.id)]

        with patch.object(
            Document,
            "from_ids_and_parent_path",
            wraps=Document.from_ids_and_parent_path,
        ) as scan:
            texts = read_project_documents(project, ids)

        assert texts == {str(second.id): "two", str(first.id): "one"}
        assert scan.call_count == 1

    def test_empty_list_returns_empty_dict(self, project):
        assert read_project_documents(project, []) == {}

    def test_one_failure_keeps_its_own_message(self, project, tmp_path):
        good = _add_document(project, tmp_path, "good", b"ok")

        with pytest.raises(DocumentAccessError, match=r"^No document with id 'nope'"):
            read_project_documents(project, [str(good.id), "nope"])

    def test_many_failures_are_summarised(self, project, tmp_path):
        good = _add_document(project, tmp_path, "good", b"ok")
        missing = [f"missing-{i}" for i in range(7)]

        with pytest.raises(DocumentAccessError) as raised:
            read_project_documents(project, [str(good.id), *missing])

        message = str(raised.value)
        assert message.startswith("7 of 8 documents could not be read.")
        assert "missing-4" in message and "missing-5" not in message
        assert message.endswith("(and 2 more)")

    def test_unsaved_project_is_an_error(self):
        with pytest.raises(DocumentAccessError, match="has not been saved"):
            read_project_documents(Project(name="unsaved"), ["any"])

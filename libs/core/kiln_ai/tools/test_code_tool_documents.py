import shutil
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from kiln_ai.datamodel.basemodel import KilnAttachmentModel
from kiln_ai.datamodel.extraction import (
    Document,
    Extraction,
    ExtractionSource,
    ExtractorConfig,
    ExtractorType,
    FileInfo,
    Kind,
)
from kiln_ai.datamodel.project import Project
from kiln_ai.tools.code_tool_documents import DocumentAccessError, ProjectDocuments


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
    created_at: datetime | None = None,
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
    if created_at is not None:
        document.created_at = created_at
    document.save_to_file()
    return document


def _add_extractor_config(project: Project, name: str, archived: bool) -> str:
    config = ExtractorConfig(
        name=name,
        extractor_type=ExtractorType.LITELLM,
        model_provider_name="gemini_api",
        model_name="gemini-2.0-flash",
        properties={
            "extractor_type": ExtractorType.LITELLM,
            "prompt_document": "Transcribe the document.",
            "prompt_audio": "Transcribe the audio.",
            "prompt_video": "Transcribe the video.",
            "prompt_image": "Describe the image.",
        },
        is_archived=archived,
        parent=project,
    )
    config.save_to_file()
    return str(config.id)


def _add_extraction(
    document: Document,
    tmp_path,
    text: str,
    created_at: datetime,
    extractor_config_id: str = "extractor-1",
) -> Extraction:
    source = tmp_path / f"{document.id}-{created_at.timestamp()}.md"
    source.write_text(text, encoding="utf-8")
    extraction = Extraction(
        source=ExtractionSource.PROCESSED,
        extractor_config_id=extractor_config_id,
        output=KilnAttachmentModel.from_file(source),
        parent=document,
        created_at=created_at,
    )
    extraction.save_to_file()
    return extraction


class TestListDocuments:
    def test_lists_every_document_oldest_first(self, project, tmp_path):
        now = datetime.now()
        first = _add_document(
            project, tmp_path, "first", b"a", tags=["day_1"], created_at=now
        )
        second = _add_document(
            project,
            tmp_path,
            "second",
            b"b",
            tags=["day_2"],
            created_at=now + timedelta(seconds=1),
        )

        listed = ProjectDocuments(project).list_documents(None)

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

    def test_order_follows_created_at_not_save_order(self, project, tmp_path):
        later = _add_document(project, tmp_path, "later", b"a")
        earlier = _add_document(project, tmp_path, "earlier", b"b")
        earlier.created_at = later.created_at - timedelta(days=1)
        earlier.save_to_file()

        listed = ProjectDocuments(project).list_documents(None)

        assert [d["name"] for d in listed] == ["earlier", "later"]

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
        now = datetime.now()
        _add_document(project, tmp_path, "first", b"a", tags=["day_1"], created_at=now)
        _add_document(
            project,
            tmp_path,
            "second",
            b"b",
            tags=["day_2"],
            created_at=now + timedelta(seconds=1),
        )

        listed = ProjectDocuments(project).list_documents(tags)

        assert [d["name"] for d in listed] == expected

    def test_unsaved_project_is_an_error(self):
        with pytest.raises(DocumentAccessError, match="has not been saved"):
            ProjectDocuments(Project(name="unsaved")).list_documents(None)


class TestRead:
    @pytest.mark.windows_ci
    def test_text_file_is_returned_as_uploaded(self, project, tmp_path):
        content = "# Título\n\nlinha com acentuação\n"
        document = _add_document(
            project, tmp_path, "notes", content.encode("utf-8"), "text/markdown"
        )

        assert ProjectDocuments(project).read(str(document.id)) == content

    @pytest.mark.windows_ci
    def test_line_endings_are_kept_and_a_byte_order_mark_removed(
        self, project, tmp_path
    ):
        document = _add_document(
            project, tmp_path, "crlf", b"\xef\xbb\xbfline 1\r\nline 2\r\n"
        )

        assert (
            ProjectDocuments(project).read(str(document.id)) == "line 1\r\nline 2\r\n"
        )

    def test_other_files_are_read_from_the_newest_extraction(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        now = datetime.now()
        # Saved in neither date order, so "first saved" and "last saved" both fail.
        _add_extraction(document, tmp_path, "middle text", now - timedelta(hours=1))
        _add_extraction(document, tmp_path, "new text", now)
        _add_extraction(document, tmp_path, "old text", now - timedelta(hours=2))

        assert ProjectDocuments(project).read(str(document.id)) == "new text"

    def test_extractions_of_archived_configs_lose_to_active_ones(
        self, project, tmp_path
    ):
        active = _add_extractor_config(project, "active", archived=False)
        archived = _add_extractor_config(project, "archived", archived=True)
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        now = datetime.now()
        _add_extraction(document, tmp_path, "archived text", now, archived)
        _add_extraction(
            document, tmp_path, "active text", now - timedelta(hours=1), active
        )
        _add_extraction(
            document, tmp_path, "old active text", now - timedelta(hours=2), active
        )

        assert ProjectDocuments(project).read(str(document.id)) == "active text"

    def test_only_archived_extractions_still_give_text(self, project, tmp_path):
        archived = _add_extractor_config(project, "archived", archived=True)
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        _add_extraction(document, tmp_path, "archived text", datetime.now(), archived)

        assert ProjectDocuments(project).read(str(document.id)) == "archived text"

    def test_file_without_extraction_is_an_error(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )

        with pytest.raises(DocumentAccessError, match="no extraction yet"):
            ProjectDocuments(project).read(str(document.id))

    def test_unknown_id_is_an_error(self, project):
        with pytest.raises(DocumentAccessError, match="No document with id 'nope'"):
            ProjectDocuments(project).read("nope")

    def test_unsaved_project_is_an_error(self):
        with pytest.raises(DocumentAccessError, match="has not been saved"):
            ProjectDocuments(Project(name="unsaved")).read("any")

    def test_text_that_is_not_utf8_and_not_extracted_is_an_error(
        self, project, tmp_path
    ):
        document = _add_document(project, tmp_path, "binary", b"\xff\xfe\xfa")

        with pytest.raises(DocumentAccessError, match="is not UTF-8 text"):
            ProjectDocuments(project).read(str(document.id))

    def test_text_that_is_not_utf8_is_read_from_its_extraction(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "utf16", "Olá".encode("utf-16"), "text/plain"
        )
        _add_extraction(document, tmp_path, "Olá", datetime.now())

        assert ProjectDocuments(project).read(str(document.id)) == "Olá"

    def test_extraction_that_is_not_utf8_is_an_error(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        extraction = _add_extraction(document, tmp_path, "x", datetime.now())
        assert extraction.path is not None
        extraction.output.resolve_path(extraction.path.parent).write_bytes(b"\xff\xfe")

        with pytest.raises(DocumentAccessError, match="extraction is not UTF-8"):
            ProjectDocuments(project).read(str(document.id))

    @pytest.mark.parametrize("mime_type", ["text/plain", "application/pdf"])
    def test_a_document_deleted_during_the_run_reads_as_missing(
        self, project, tmp_path, mime_type
    ):
        document = _add_document(project, tmp_path, "gone", b"text", mime_type)
        _add_extraction(document, tmp_path, "text", datetime.now())
        documents = ProjectDocuments(project)
        assert [d["id"] for d in documents.list_documents(None)] == [document.id]

        assert document.path is not None
        shutil.rmtree(document.path.parent)

        with pytest.raises(DocumentAccessError, match=r"^No document with id"):
            documents.read(str(document.id))


class TestReadMany:
    def test_returns_each_text_by_id(self, project, tmp_path):
        first = _add_document(project, tmp_path, "first", b"one")
        second = _add_document(project, tmp_path, "second", b"two")
        ids = [str(second.id), str(first.id), str(second.id)]

        texts = ProjectDocuments(project).read_many(ids)

        assert texts == {str(second.id): "two", str(first.id): "one"}

    def test_scans_the_project_once_per_run(self, project, tmp_path):
        docs = [_add_document(project, tmp_path, f"d{i}", b"x") for i in range(3)]
        documents = ProjectDocuments(project)

        with patch.object(
            Project, "documents", autospec=True, side_effect=Project.documents
        ) as scan:
            documents.read_many([str(d.id) for d in docs])
            for d in docs:
                documents.read(str(d.id))

        assert scan.call_count == 1

    def test_a_document_added_during_the_run_is_found(self, project, tmp_path):
        documents = ProjectDocuments(project)
        assert documents.list_documents(None) == []

        added = _add_document(project, tmp_path, "late", b"late text")

        assert documents.read(str(added.id)) == "late text"

    def test_empty_list_returns_empty_dict(self, project):
        assert ProjectDocuments(project).read_many([]) == {}

    def test_one_failure_keeps_its_own_message(self, project, tmp_path):
        good = _add_document(project, tmp_path, "good", b"ok")

        with pytest.raises(DocumentAccessError, match=r"^No document with id 'nope'"):
            ProjectDocuments(project).read_many([str(good.id), "nope"])

    def test_many_failures_are_summarised(self, project, tmp_path):
        good = _add_document(project, tmp_path, "good", b"ok")
        missing = [f"missing-{i}" for i in range(7)]

        with pytest.raises(DocumentAccessError) as raised:
            ProjectDocuments(project).read_many([str(good.id), *missing])

        message = str(raised.value)
        assert message.startswith("7 of 8 documents could not be read.")
        assert "missing-4" in message and "missing-5" not in message
        assert message.endswith("(and 2 more)")


class TestWithheld:
    @staticmethod
    def _secret(text: str) -> bool:
        return "secret" in text

    def test_flagged_text_hides_the_document(self, project, tmp_path):
        kept = _add_document(project, tmp_path, "kept", b"public notes")
        hidden = _add_document(project, tmp_path, "hidden", b"the secret plan")
        documents = ProjectDocuments(project, self._secret)

        assert [d["id"] for d in documents.list_documents(None)] == [kept.id]
        assert documents.read(str(kept.id)) == "public notes"
        with pytest.raises(DocumentAccessError, match=r"^No document with id"):
            documents.read(str(hidden.id))

    def test_hidden_reads_like_a_missing_id(self, project, tmp_path):
        hidden = _add_document(project, tmp_path, "hidden", b"secret")
        documents = ProjectDocuments(project, self._secret)

        with pytest.raises(DocumentAccessError) as hidden_error:
            documents.read(str(hidden.id))
        with pytest.raises(DocumentAccessError) as missing_error:
            documents.read("nope")

        assert str(hidden_error.value) == str(missing_error.value).replace(
            "'nope'", f"'{hidden.id}'"
        )

    def test_read_many_with_a_hidden_document_fails(self, project, tmp_path):
        kept = _add_document(project, tmp_path, "kept", b"public")
        hidden = _add_document(project, tmp_path, "hidden", b"secret")

        with pytest.raises(DocumentAccessError, match=r"^No document with id") as e:
            ProjectDocuments(project, self._secret).read_many(
                [str(kept.id), str(hidden.id)]
            )
        assert "secret" not in str(e.value)

    @pytest.mark.parametrize("field", ["name", "description", "tag"])
    def test_flagged_metadata_hides_the_document(self, project, tmp_path, field):
        document = _add_document(project, tmp_path, "doc", b"public")
        if field == "name":
            document.name = "secret_doc"
        elif field == "description":
            document.description = "about the secret"
        else:
            document.tags = ["secret"]
        document.save_to_file()

        assert ProjectDocuments(project, self._secret).list_documents(None) == []

    def test_a_file_without_text_and_clean_metadata_is_listed(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        documents = ProjectDocuments(project, self._secret)

        assert [d["id"] for d in documents.list_documents(None)] == [document.id]
        with pytest.raises(DocumentAccessError, match="no extraction yet"):
            documents.read(str(document.id))

    @pytest.mark.parametrize("field", ["name", "description", "tag"])
    def test_a_file_without_text_is_hidden_by_its_metadata(
        self, project, tmp_path, field
    ):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        if field == "name":
            document.name = "secret_report"
        elif field == "description":
            document.description = "about the secret"
        else:
            document.tags = ["secret"]
        document.save_to_file()
        documents = ProjectDocuments(project, self._secret)

        assert documents.list_documents(None) == []
        with pytest.raises(DocumentAccessError, match=r"^No document with id"):
            documents.read(str(document.id))

    def test_flagged_extraction_text_hides_the_document(self, project, tmp_path):
        active = _add_extractor_config(project, "active", archived=False)
        archived = _add_extractor_config(project, "archived", archived=True)
        hidden = _add_document(
            project, tmp_path, "hidden", b"%PDF-1.4", "application/pdf"
        )
        kept = _add_document(project, tmp_path, "kept", b"%PDF-1.4", "application/pdf")
        now = datetime.now()
        _add_extraction(hidden, tmp_path, "the secret plan", now, active)
        # Only the extraction that read() returns is checked.
        _add_extraction(kept, tmp_path, "public plan", now - timedelta(hours=1), active)
        _add_extraction(kept, tmp_path, "an old secret", now, archived)
        documents = ProjectDocuments(project, self._secret)

        assert [d["id"] for d in documents.list_documents(None)] == [kept.id]
        assert documents.read(str(kept.id)) == "public plan"
        with pytest.raises(DocumentAccessError, match=r"^No document with id"):
            documents.read(str(hidden.id))

    def test_an_extraction_added_during_the_run_is_checked(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        documents = ProjectDocuments(project, self._secret)
        assert [d["id"] for d in documents.list_documents(None)] == [document.id]
        with pytest.raises(DocumentAccessError, match="no extraction yet"):
            documents.read(str(document.id))

        _add_extraction(document, tmp_path, "the secret plan", datetime.now())

        with pytest.raises(DocumentAccessError, match=r"^No document with id"):
            documents.read(str(document.id))
        assert documents.list_documents(None) == []

    def test_a_newer_extraction_during_the_run_is_checked(self, project, tmp_path):
        document = _add_document(
            project, tmp_path, "report", b"%PDF-1.4", "application/pdf"
        )
        now = datetime.now()
        _add_extraction(document, tmp_path, "public plan", now - timedelta(hours=1))
        documents = ProjectDocuments(project, self._secret)
        assert [d["id"] for d in documents.list_documents(None)] == [document.id]
        assert documents.read(str(document.id)) == "public plan"

        _add_extraction(document, tmp_path, "the secret plan", now)

        with pytest.raises(DocumentAccessError, match=r"^No document with id"):
            documents.read_many([str(document.id)])
        assert documents.list_documents(None) == []

    @pytest.mark.parametrize(
        "markup",
        [
            "<li>Tom &amp; Jerry episode list</li>",
            "<p><b>Tom</b> &amp; Jerry episode list</p>",
            "<p>Tom &#38; Jerry episode list</p>",
        ],
    )
    def test_html_is_checked_as_a_reader_sees_it(self, project, tmp_path, markup):
        document = _add_document(
            project, tmp_path, "page", markup.encode("utf-8"), "text/html"
        )
        documents = ProjectDocuments(project, lambda t: "Tom & Jerry episode" in t)

        assert documents.list_documents(None) == []
        with pytest.raises(DocumentAccessError, match=r"^No document with id"):
            documents.read(str(document.id))

    def test_markup_inside_a_word_is_removed_for_the_check(self, project, tmp_path):
        _add_document(
            project, tmp_path, "page", "<p>Caf<i>é</i> menu</p>".encode(), "text/html"
        )

        documents = ProjectDocuments(project, lambda t: "Café menu" in t)

        assert documents.list_documents(None) == []

    def test_a_list_checks_each_unchanged_document_once(self, project, tmp_path):
        _add_document(project, tmp_path, "doc", b"public notes")
        checked: list[str] = []

        def withheld(text: str) -> bool:
            checked.append(text)
            return False

        documents = ProjectDocuments(project, withheld)
        documents.list_documents(None)
        documents.list_documents(None)

        assert len(checked) == 1

    def test_without_a_filter_nothing_is_hidden(self, project, tmp_path):
        document = _add_document(project, tmp_path, "doc", b"secret")

        assert ProjectDocuments(project).read(str(document.id)) == "secret"

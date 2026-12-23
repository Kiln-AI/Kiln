"""The retrieval guard's check for ``kiln.documents`` (code tools and code evals)."""

import pytest
from fastapi import HTTPException
from kiln_ai.datamodel import Project, Task, TaskOutput, TaskRun
from kiln_ai.datamodel.basemodel import KilnAttachmentModel
from kiln_ai.datamodel.eval import Eval, EvalOutputScore, TaskRunSplit
from kiln_ai.datamodel.extraction import Document, FileInfo, Kind
from kiln_ai.tools.retrieval_guard import rag_search_guard
from kiln_ai.tools.sandbox_bridge import _DOCUMENTS_UNCHECKED, NestedToolServer

from kiln_server.access import messages
from kiln_server.access.eval_access import SubjectAccessFactory
from kiln_server.access.roles import ROLES

HELD_OUT_INPUT = "Is lawn seed cheap in spring?"


@pytest.fixture
def project(tmp_path) -> Project:
    project = Project(name="docs", path=tmp_path / "project" / "project.kiln")
    project.save_to_file()
    task = Task(name="Task", instruction="Answer", parent=project)
    task.save_to_file()
    Eval(
        name="Evaluation",
        output_scores=[EvalOutputScore(name="Accuracy", type="pass_fail")],
        splits={"test": TaskRunSplit(filter_id="tag::hold")},
        parent=task,
    ).save_to_file()
    TaskRun(
        input=HELD_OUT_INPUT,
        output=TaskOutput(output="answer"),
        tags=["hold"],
        parent=task,
    ).save_to_file()
    return project


def _add_document(project: Project, tmp_path, name: str, text: str) -> Document:
    source = tmp_path / f"{name}.txt"
    source.write_text(text, encoding="utf-8")
    document = Document(
        name=name,
        description="",
        parent=project,
        original_file=FileInfo(
            filename=f"{name}.txt",
            size=len(text),
            mime_type="text/plain",
            attachment=KilnAttachmentModel.from_file(source),
        ),
        kind=Kind.DOCUMENT,
    )
    document.save_to_file()
    return document


@pytest.mark.asyncio
async def test_filter_flags_text_with_a_held_out_input(project):
    factory = SubjectAccessFactory(ROLES["tuner_build"])

    overlaps = await factory().document_filter(project)

    assert overlaps is not None
    assert overlaps(f"Q: {HELD_OUT_INPUT.upper()} A: yes")
    assert not overlaps("Lawn seed is sold here.")


@pytest.mark.asyncio
async def test_no_filter_for_a_role_that_withholds_nothing(project):
    assert await SubjectAccessFactory(ROLES["open"])().document_filter(project) is None


@pytest.mark.asyncio
async def test_no_filter_when_nothing_is_held_out(tmp_path):
    project = Project(name="empty", path=tmp_path / "empty" / "project.kiln")
    project.save_to_file()
    factory = SubjectAccessFactory(ROLES["tuner_build"])

    assert await factory().document_filter(project) is None
    assert factory.document_reads and factory.sources_still_visible()


@pytest.mark.asyncio
async def test_sources_change_when_another_input_is_held_out(project):
    factory = SubjectAccessFactory(ROLES["tuner_build"])
    await factory().document_filter(project)
    assert factory.sources_still_visible()

    task = project.tasks()[0]
    TaskRun(
        input="A new question",
        output=TaskOutput(output="answer"),
        tags=["hold"],
        parent=task,
    ).save_to_file()

    assert not factory.sources_still_visible()


@pytest.mark.asyncio
async def test_code_sees_only_documents_without_held_out_inputs(project, tmp_path):
    kept = _add_document(project, tmp_path, "kept", "Lawn seed is sold here.")
    held = _add_document(project, tmp_path, "held", f"Asked: {HELD_OUT_INPUT}")
    server = NestedToolServer(allowlist=[], project=project, task=None, context=None)
    replies: list[dict] = []

    class _Responses:
        def put(self, reply: dict) -> None:
            replies.append(reply)

    token = rag_search_guard.set(SubjectAccessFactory(ROLES["tuner_build"]))
    try:
        for msg in (
            {"type": "list_documents", "tags": None},
            {"type": "read_document", "document_id": held.id},
        ):
            await server.serve({"call_id": 1, **msg}, _Responses())  # type: ignore[arg-type]
    finally:
        rag_search_guard.reset(token)

    listed, read_held = replies
    assert [d["id"] for d in listed["ok_list"]] == [kept.id]
    assert read_held["error"]["message"].startswith(f"No document with id '{held.id}'")
    assert "lawn seed cheap" not in str(replies).lower()


@pytest.mark.asyncio
async def test_filter_refuses_when_held_out_inputs_cannot_be_read(project):
    assert project.path is not None
    project.path.unlink()
    factory = SubjectAccessFactory(ROLES["tuner_build"])

    with pytest.raises(HTTPException) as raised:
        await factory().document_filter(project)

    assert raised.value.status_code == 403
    assert raised.value.detail == messages.documents()
    assert not factory.document_reads


@pytest.mark.asyncio
async def test_code_is_refused_when_held_out_inputs_cannot_be_read(project, tmp_path):
    _add_document(project, tmp_path, "doc", "Lawn seed is sold here.")
    assert project.path is not None
    project.path.unlink()
    server = NestedToolServer(allowlist=[], project=project, task=None, context=None)
    replies: list[dict] = []

    class _Responses:
        def put(self, reply: dict) -> None:
            replies.append(reply)

    token = rag_search_guard.set(SubjectAccessFactory(ROLES["tuner_build"]))
    try:
        await server.serve(
            {"call_id": 1, "type": "list_documents", "tags": None},
            _Responses(),  # type: ignore[arg-type]
        )
    finally:
        rag_search_guard.reset(token)

    assert replies[0]["error"] == {
        "kind": "call_error",
        "message": _DOCUMENTS_UNCHECKED,
    }

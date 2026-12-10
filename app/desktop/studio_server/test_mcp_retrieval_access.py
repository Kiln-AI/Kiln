import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from kiln_ai.adapters.vector_store.base_vector_store_adapter import SearchResult
from kiln_ai.datamodel import Project, Task, TaskOutput, TaskRun
from kiln_ai.datamodel.basemodel import KilnAttachmentModel
from kiln_ai.datamodel.eval import (
    Eval,
    EvalInput,
    EvalInputSplit,
    EvalOutputScore,
    MultiTurnSyntheticEvalInputData,
    SingleTurnEvalInputData,
    SyntheticUserInfo,
    TaskRunSplit,
    UserMessage,
)
from kiln_ai.datamodel.extraction import (
    Document,
    Extraction,
    ExtractionSource,
    FileInfo,
    Kind,
)
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.tools.rag_tools import RagTool
from kiln_mcp_server import build_kiln_mcp_server, mcp_routes

from app.desktop.desktop_server import make_app


@pytest.mark.parametrize("profile", ["/mcp", "/mcp/open"])
@pytest.mark.parametrize(
    "held_out_phrase",
    ["文本分块说明", "文本分块2", "文本分块ID", "IDカバーX", "カバー"],
)
async def test_mcp_search_checks_extracted_documents(
    profile, held_out_phrase, tmp_path, monkeypatch
):
    project = Project(name="Example", path=tmp_path / "project.kiln")
    project.save_to_file()
    task = Task(name="T", instruction="Answer", parent=project)
    task.save_to_file()
    TaskRun(
        input="withheld input",
        output=TaskOutput(output="o"),
        tags=["hold"],
        parent=task,
    ).save_to_file()
    Eval(
        name="Eval",
        splits={"test": TaskRunSplit(filter_id="tag::hold")},
        output_scores=[EvalOutputScore(name="Accuracy", type="pass_fail")],
        parent=task,
    ).save_to_file()
    Eval(
        name="Input eval",
        splits={"test": EvalInputSplit(filter_id="tag::hold")},
        output_scores=[EvalOutputScore(name="Accuracy", type="pass_fail")],
        parent=task,
    ).save_to_file()
    EvalInput(
        data=MultiTurnSyntheticEvalInputData(
            first_message=None,
            synthetic_user_info=SyntheticUserInfo(persona="Shopper", goal="Buy a book"),
        ),
        tags=["hold"],
        parent=task,
    ).save_to_file()
    EvalInput(
        data=SingleTurnEvalInputData(user_message=UserMessage(text=held_out_phrase)),
        tags=["hold"],
        parent=task,
    ).save_to_file()
    config = RagConfig(
        name="RAG",
        tool_name="search",
        tool_description="Search",
        extractor_config_id="ex",
        chunker_config_id="ch",
        embedding_config_id="em",
        vector_store_config_id="vs",
        parent=project,
    )
    config.save_to_file()
    document = Document(
        name="document",
        description="sample",
        kind=Kind.DOCUMENT,
        original_file=FileInfo(
            filename="a.txt",
            size=4,
            mime_type="text/plain",
            attachment=KilnAttachmentModel.from_data(b"text", "text/plain"),
        ),
        parent=project,
    )
    document.save_to_file()
    extraction = Extraction(
        parent=document,
        source=ExtractionSource.PASSTHROUGH,
        extractor_config_id="ex",
        output=KilnAttachmentModel.from_data(
            "clean data 文本分块测试 awithheld inputb abcdef0123456789\r\nnext line".encode(),
            "text/plain",
        ),
    )
    extraction.save_to_file()
    attachment = extraction.output.resolve_path(extraction.path.parent)
    rag = AsyncMock(spec=RagTool)
    hit = SearchResult(
        document_id=document.id, chunk_idx=0, chunk_text="clean data", similarity=None
    )
    rag.search.return_value = [hit]
    monkeypatch.setattr("kiln_server.document_api.project_from_id", lambda _: project)
    monkeypatch.setattr("kiln_server.document_api.tool_from_id", lambda *a, **kw: rag)
    app = make_app()
    server = build_kiln_mcp_server(
        api_app=app,
        api_transport=httpx.ASGITransport(app=app),
        app_version="test",
        host="127.0.0.1",
        port=8757,
        tmp_root=tmp_path / "mcp",
    )
    gateway = FastAPI(routes=mcp_routes(server))
    path = f"/api/projects/{project.id}/rag_configs/{config.id}/search"
    async with (
        server.run(),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=gateway), base_url="http://127.0.0.1:8757"
        ) as client,
    ):
        for state in (
            "clean",
            "cjk_chunk",
            "identifier_chunk",
            "normalized_newline",
            "stale_punctuation",
            "cut_ascii_phrase",
            "stale_text",
            "stale_id",
            "backend_error",
            "overlap",
            "cjk_overlap",
            "incomplete",
            "symbol_input",
        ):
            rag.search.side_effect = None
            rag.search.return_value = [hit]
            if state in (
                "cjk_chunk",
                "identifier_chunk",
                "normalized_newline",
                "stale_punctuation",
            ):
                chunk = {
                    "cjk_chunk": "本分块",
                    "identifier_chunk": "ef0123",
                    "normalized_newline": "6789\nnext",
                    "stale_punctuation": "clean!data",
                }[state]
                rag.search.return_value = [hit.model_copy(update={"chunk_text": chunk})]
            elif state in ("cut_ascii_phrase", "stale_text"):
                chunk = (
                    "withheld input"
                    if state == "cut_ascii_phrase"
                    else "old extraction"
                )
                rag.search.return_value = [hit.model_copy(update={"chunk_text": chunk})]
            elif state == "stale_id":
                rag.search.return_value = [
                    hit.model_copy(update={"document_id": "removed"})
                ]
            elif state == "backend_error":
                rag.search.side_effect = RuntimeError("withheld input")
            elif state == "overlap":
                attachment.write_text("A withheld input in the corpus")
            elif state == "cjk_overlap":
                attachment.write_text(f"这里有{held_out_phrase}示例")
                rag.search.return_value = [
                    hit.model_copy(update={"chunk_text": held_out_phrase})
                ]
            elif state == "incomplete":
                attachment.unlink()
            elif state == "symbol_input":
                # A held-out input with no word characters is matched as its
                # raw text: the corpus holds it, so the search is refused.
                attachment.write_text("clean data !?")
                EvalInput(
                    data=SingleTurnEvalInputData(user_message=UserMessage(text="!?")),
                    tags=["hold"],
                    parent=task,
                ).save_to_file()
            response = await client.post(
                profile,
                headers={"Accept": "application/json, text/event-stream"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "call_kiln_api",
                        "arguments": {
                            "method": "POST",
                            "url_path": path,
                            "body": {"query": "find"},
                        },
                    },
                },
            )
            data = next(
                line.removeprefix("data:")
                for line in response.text.splitlines()
                if line.startswith("data:")
            )
            result = json.loads(data)["result"]
            assert not result["isError"]
            answer = json.loads(result["content"][0]["text"])
            expected = (
                500
                if state == "backend_error"
                else (
                    200
                    if profile == "/mcp/open"
                    or state
                    in {"clean", "cjk_chunk", "identifier_chunk", "normalized_newline"}
                    else 403
                )
            )
            assert answer["status_code"] == expected, answer
            if state == "cjk_overlap" and profile == "/mcp/open":
                assert answer["body"]["results"][0]["chunk_text"] == held_out_phrase
            if profile == "/mcp":
                assert held_out_phrase not in result["content"][0]["text"]
                assert "withheld input" not in result["content"][0]["text"]
    assert rag.search.await_count == (9 if profile == "/mcp" else 13)

import io
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from kiln_ai.adapters.ml_embedding_model_list import (
    EmbeddingModelName,
    KilnEmbeddingModelProvider,
)
from kiln_ai.adapters.rag.progress import LogMessage, RagProgress
from kiln_ai.adapters.vector_store.base_vector_store_adapter import SearchResult
from kiln_ai.datamodel.basemodel import KilnAttachmentModel
from kiln_ai.datamodel.chunk import ChunkerConfig, ChunkerType
from kiln_ai.datamodel.datamodel_enums import ModelProviderName
from kiln_ai.datamodel.embedding import EmbeddingConfig
from kiln_ai.datamodel.extraction import (
    Document,
    Extraction,
    ExtractionSource,
    ExtractorConfig,
    ExtractorType,
    FileInfo,
    Kind,
    OutputFormat,
)
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.provenance import KilnArtifactProvenance
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.datamodel.reranker import RerankerConfig, RerankerType
from kiln_ai.datamodel.vector_store import VectorStoreConfig, VectorStoreType
from kiln_ai.pytest_mock_files import MockFileFactoryMimeType
from kiln_ai.tools.rag_tools import RagTool

from kiln_server.custom_errors import connect_custom_errors
from kiln_server.document_api import (
    CreateExtractorConfigRequest,
    build_rag_workflow_runner,
    connect_document_api,
    get_documents_filtered,
    run_rag_workflow_runner_with_status,
)


@pytest.fixture
def app():
    app = FastAPI()
    connect_document_api(app)
    connect_custom_errors(app)
    return app


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def mock_project(tmp_path):
    project_path = tmp_path / "test_project" / "project.kiln"
    project_path.parent.mkdir()

    project = Project(name="Test Project", path=project_path)
    project.save_to_file()

    return project


@pytest.fixture
def mock_extractor_config(mock_project):
    extractor_config = ExtractorConfig(
        parent=mock_project,
        name="Test Extractor",
        description="Test extractor description",
        output_format=OutputFormat.TEXT,
        passthrough_mimetypes=[OutputFormat.TEXT],
        extractor_type=ExtractorType.LITELLM,
        model_provider_name="gemini_api",
        model_name="gemini-2.0-flash",
        properties={
            "extractor_type": ExtractorType.LITELLM,
            "prompt_document": "test-prompt",
            "prompt_video": "test-video-prompt",
            "prompt_audio": "test-audio-prompt",
            "prompt_image": "test-image-prompt",
        },
    )
    extractor_config.save_to_file()
    return extractor_config


@pytest.fixture
def mock_chunker_config(mock_project):
    chunker_config = ChunkerConfig(
        parent=mock_project,
        name="Test Chunker",
        description="Test chunker description",
        chunker_type=ChunkerType.FIXED_WINDOW,
        properties={
            "chunker_type": ChunkerType.FIXED_WINDOW,
            "chunk_size": 100,
            "chunk_overlap": 10,
        },
    )
    chunker_config.save_to_file()
    return chunker_config


@pytest.fixture
def mock_embedding_config(mock_project):
    embedding_config = EmbeddingConfig(
        parent=mock_project,
        name="Test Embedding",
        description="Test embedding description",
        model_provider_name=ModelProviderName.openai,
        model_name=EmbeddingModelName.openai_text_embedding_3_small,
        properties={},
    )
    embedding_config.save_to_file()
    return embedding_config


@pytest.fixture
def mock_vector_store_config_fts(mock_project, tmp_path):
    vector_store_config = VectorStoreConfig(
        id="kiln_vector_store_lancedb",
        parent=mock_project,
        name="Test Vector Store FTS",
        store_type=VectorStoreType.LANCE_DB_FTS,
        properties={
            "similarity_top_k": 10,
            "overfetch_factor": 20,
            "vector_column_name": "vector",
            "text_key": "text",
            "doc_id_key": "doc_id",
            "store_type": VectorStoreType.LANCE_DB_FTS,
        },
    )
    vector_store_config.save_to_file()
    return vector_store_config


@pytest.fixture
def mock_vector_store_config_vector(mock_project, tmp_path):
    vector_store_config = VectorStoreConfig(
        id="kiln_vector_store_lancedb",
        parent=mock_project,
        name="Test Vector Store Vector",
        store_type=VectorStoreType.LANCE_DB_VECTOR,
        properties={
            "similarity_top_k": 10,
            "overfetch_factor": 20,
            "vector_column_name": "vector",
            "text_key": "text",
            "doc_id_key": "doc_id",
            "nprobes": 20,
            "store_type": VectorStoreType.LANCE_DB_VECTOR,
        },
    )
    vector_store_config.save_to_file()
    return vector_store_config


@pytest.fixture
def mock_vector_store_config_hybrid(mock_project, tmp_path):
    vector_store_config = VectorStoreConfig(
        id="kiln_vector_store_lancedb",
        parent=mock_project,
        name="Test Vector Store Hybrid",
        store_type=VectorStoreType.LANCE_DB_HYBRID,
        properties={
            "similarity_top_k": 10,
            "overfetch_factor": 20,
            "vector_column_name": "vector",
            "text_key": "text",
            "doc_id_key": "doc_id",
            "nprobes": 20,
            "store_type": VectorStoreType.LANCE_DB_HYBRID,
        },
    )
    vector_store_config.save_to_file()
    return vector_store_config


@pytest.fixture
def mock_reranker_config(mock_project):
    reranker_config = RerankerConfig(
        parent=mock_project,
        name="Test Reranker",
        description="Test reranker description",
        top_n=5,
        model_provider_name=ModelProviderName.together_ai,
        model_name="llama_rank",
        properties={"type": RerankerType.COHERE_COMPATIBLE},
    )
    reranker_config.save_to_file()
    return reranker_config


@pytest.fixture
def mock_document(mock_project):
    project = mock_project

    # Create a test document
    test_file_data = b"test file content"
    document = Document(
        parent=project,
        name="test_document",
        description="Test document description",
        kind=Kind.DOCUMENT,
        original_file=FileInfo(
            filename="test.txt",
            mime_type="text/plain",
            attachment=KilnAttachmentModel.from_data(test_file_data, "text/plain"),
            size=len(test_file_data),
        ),
    )
    document.save_to_file()

    return {"project": project, "document": document}


@pytest.fixture
def extractor_config_setup(mock_project):
    project = mock_project

    extractor_config = ExtractorConfig(
        parent=project,
        name="Test Extractor",
        description="Test extractor description",
        output_format=OutputFormat.TEXT,
        passthrough_mimetypes=[OutputFormat.TEXT],
        extractor_type=ExtractorType.LITELLM,
        model_provider_name="gemini_api",
        model_name="gemini-2.0-flash",
        properties={
            "extractor_type": ExtractorType.LITELLM,
            "prompt_document": "test-prompt",
            "prompt_video": "test-video-prompt",
            "prompt_audio": "test-audio-prompt",
            "prompt_image": "test-image-prompt",
        },
    )
    extractor_config.save_to_file()

    return {"project": project, "extractor_config": extractor_config}


def check_attachment_saved(document: Document, test_content: bytes):
    if document.path is None:
        raise ValueError("Document path is not set")
    attachment_path = document.original_file.attachment.resolve_path(
        document.path.parent
    )
    assert attachment_path.exists()
    with open(attachment_path, "rb") as f:
        assert f.read() == test_content


async def test_get_documents_success(client, mock_document):
    project = mock_document["project"]
    document = mock_document["document"]

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project = MagicMock()
        mock_project.documents.return_value = [
            document,
        ]
        mock_project_from_id.return_value = mock_project

        response = client.get(f"/api/projects/{project.id}/documents")

    assert response.status_code == 200
    result = response.json()
    assert len(result) == 1
    assert result[0]["id"] == document.id


async def test_get_document_success(client, mock_document):
    project = mock_document["project"]
    document = mock_document["document"]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_document_from_id,
    ):
        mock_document_from_id.return_value = document

        mock_project = MagicMock()
        mock_project.documents.return_value = [document]
        mock_project_from_id.return_value = mock_project

        response = client.get(f"/api/projects/{project.id}/documents/{document.id}")

    assert response.status_code == 200
    result = response.json()
    assert result["id"] == document.id
    assert result["name"] == document.name


async def test_get_document_not_found(client, mock_project):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_document_from_id,
    ):
        mock_project_from_id.return_value = project
        mock_document_from_id.return_value = None

        response = client.get(f"/api/projects/{project.id}/documents/fake_id")

    assert response.status_code == 404
    assert "Document not found" in response.json()["message"]


async def test_edit_tags_add_success(client, mock_document):
    project = mock_document["project"]
    document = mock_document["document"]
    document.tags = ["existing_tag"]
    document.save_to_file()

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = project

        response = client.post(
            f"/api/projects/{project.id}/documents/edit_tags",
            json={
                "document_ids": [document.id],
                "add_tags": ["new_tag"],
            },
        )

    assert response.status_code == 200
    assert response.json()["success"] is True

    # Verify tags were added by reloading from disk
    updated_document = Document.from_id_and_parent_path(document.id, project.path)
    assert updated_document is not None
    assert "new_tag" in updated_document.tags
    assert "existing_tag" in updated_document.tags


async def test_edit_tags_remove_success(client, mock_document):
    project = mock_document["project"]
    document = mock_document["document"]
    document.tags = ["tag1", "tag2", "tag_to_remove"]
    document.save_to_file()

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = project

        response = client.post(
            f"/api/projects/{project.id}/documents/edit_tags",
            json={
                "document_ids": [document.id],
                "remove_tags": ["tag_to_remove"],
            },
        )

    assert response.status_code == 200
    assert response.json()["success"] is True

    # Verify tags were removed by reloading from disk
    updated_document = Document.from_id_and_parent_path(document.id, project.path)
    assert updated_document is not None
    assert "tag_to_remove" not in updated_document.tags
    assert "tag1" in updated_document.tags
    assert "tag2" in updated_document.tags


async def test_edit_tags_document_not_found(client, mock_project):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_ids_and_parent_path"
        ) as mock_documents_from_ids,
    ):
        mock_project_from_id.return_value = project
        mock_documents_from_ids.return_value = {}  # Empty dict means no documents found

        response = client.post(
            f"/api/projects/{project.id}/documents/edit_tags",
            json={
                "document_ids": ["fake_id"],
                "add_tags": ["new_tag"],
            },
        )

    assert response.status_code == 500
    result = response.json()
    assert "fake_id" in result["message"]["failed_documents"]


async def test_create_extractor_config_success(client, mock_project):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_ai.datamodel.extraction.ExtractorConfig.save_to_file") as mock_save,
        patch(
            "kiln_server.document_api.built_in_models_from_provider"
        ) as mock_built_in_models_from_provider,
    ):
        mock_project_from_id.return_value = project
        mock_save.return_value = None

        mock_built_in_models_from_provider.return_value = MagicMock(
            supports_doc_extraction=True
        )

        request_data = {
            "name": "Test Extractor",
            "description": "Test description",
            "output_format": "text/plain",
            "passthrough_mimetypes": ["text/plain"],
            "model_provider_name": "gemini_api",
            "model_name": "gemini-2.0-flash",
            "properties": {
                "extractor_type": "litellm",
                "prompt_document": "test-prompt",
                "prompt_video": "test-video-prompt",
                "prompt_audio": "test-audio-prompt",
                "prompt_image": "test-image-prompt",
            },
        }

        response = client.post(
            f"/api/projects/{project.id}/create_extractor_config", json=request_data
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["name"] == "Test Extractor"
    assert result["description"] == "Test description"
    assert result["output_format"] == "text/plain"
    assert result["extractor_type"] == "litellm"
    assert result["passthrough_mimetypes"] == ["text/plain"]
    assert result["model_provider_name"] == "gemini_api"
    assert result["model_name"] == "gemini-2.0-flash"
    assert result["properties"]["extractor_type"] == "litellm"
    assert result["properties"]["prompt_document"] == "test-prompt"
    assert result["properties"]["prompt_video"] == "test-video-prompt"
    assert result["properties"]["prompt_audio"] == "test-audio-prompt"
    assert result["properties"]["prompt_image"] == "test-image-prompt"


async def test_get_extractor_configs_success(client, extractor_config_setup):
    project = extractor_config_setup["project"]
    extractor_config = extractor_config_setup["extractor_config"]

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project = MagicMock()
        mock_project.extractor_configs = MagicMock(return_value=[extractor_config])
        mock_project_from_id.return_value = mock_project

        response = client.get(f"/api/projects/{project.id}/extractor_configs")

    assert response.status_code == 200
    result = response.json()
    assert len(result) == 1
    assert result[0]["id"] == extractor_config.id


async def test_get_extractor_config_success(client, extractor_config_setup):
    project = extractor_config_setup["project"]
    extractor_config = extractor_config_setup["extractor_config"]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.ExtractorConfig.from_id_and_parent_path"
        ) as mock_from_id,
    ):
        mock_project_from_id.return_value = project
        mock_from_id.return_value = extractor_config

        response = client.get(
            f"/api/projects/{project.id}/extractor_configs/{extractor_config.id}"
        )

    assert response.status_code == 200
    result = response.json()
    assert result["id"] == extractor_config.id


async def test_get_extractor_config_not_found(client, mock_project):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.ExtractorConfig.from_id_and_parent_path"
        ) as mock_from_id,
    ):
        mock_project_from_id.return_value = project
        mock_from_id.return_value = None

        response = client.get(f"/api/projects/{project.id}/extractor_configs/fake_id")

    assert response.status_code == 404
    assert "Extractor config not found" in response.json()["message"]


async def test_patch_extractor_config_success(client, extractor_config_setup):
    project = extractor_config_setup["project"]
    extractor_config = extractor_config_setup["extractor_config"]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.ExtractorConfig.from_id_and_parent_path"
        ) as mock_from_id,
        patch("kiln_ai.datamodel.extraction.ExtractorConfig.save_to_file") as mock_save,
    ):
        mock_project_from_id.return_value = project
        mock_from_id.return_value = extractor_config
        mock_save.return_value = None

        patch_data = {
            "name": "Updated Extractor Name",
            "description": "Updated description",
            "is_archived": True,
        }

        response = client.patch(
            f"/api/projects/{project.id}/extractor_configs/{extractor_config.id}",
            json=patch_data,
        )

    assert response.status_code == 200
    assert extractor_config.name == "Updated Extractor Name"
    assert extractor_config.description == "Updated description"
    assert extractor_config.is_archived is True


async def test_delete_document_success(client, mock_document):
    project = mock_document["project"]
    document = mock_document["document"]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_from_id,
        patch("kiln_ai.datamodel.extraction.Document.delete") as mock_delete,
    ):
        mock_project_from_id.return_value = project
        mock_from_id.return_value = document
        mock_delete.return_value = None

        response = client.delete(f"/api/projects/{project.id}/documents/{document.id}")

    assert response.status_code == 200
    result = response.json()
    assert document.id in result["message"]


async def test_delete_documents_success(client, mock_document):
    project = mock_document["project"]
    document = mock_document["document"]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_from_id,
        patch("kiln_ai.datamodel.extraction.Document.delete") as mock_delete,
    ):
        mock_project_from_id.return_value = project
        mock_from_id.return_value = document
        mock_delete.return_value = None

        response = client.post(
            f"/api/projects/{project.id}/documents/delete", json=[document.id]
        )

    assert response.status_code == 200
    result = response.json()
    assert document.id in result["message"]


# test for create chunker config


async def test_create_chunker_config_success(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "name": "Test Chunker Config",
                "description": "Test Chunker Config description",
                "chunker_type": "fixed_window",
                "properties": {
                    "chunker_type": "fixed_window",
                    "chunk_size": 100,
                    "chunk_overlap": 10,
                },
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["name"] == "Test Chunker Config"
    assert result["description"] == "Test Chunker Config description"
    assert result["chunker_type"] == "fixed_window"
    assert result["properties"]["chunk_size"] == 100
    assert result["properties"]["chunk_overlap"] == 10


async def test_create_chunker_config_invalid_chunker_type(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "name": "Test Chunker Config",
                "description": "Test Chunker Config description",
                "chunker_type": "invalid_chunker_type",
                "properties": {
                    "chunker_type": "fixed_window",
                    "chunk_size": 100,
                    "chunk_overlap": 10,
                },
            },
        )

    assert response.status_code == 422, response.text


@pytest.mark.parametrize("chunk_size,chunk_overlap", [(10, 10), (10, 20)])
async def test_create_chunker_config_invalid_chunk_size(
    client, mock_project, chunk_size, chunk_overlap
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "name": "Test Chunker Config",
                "description": "Test Chunker Config description",
                "chunker_type": "fixed_window",
                "properties": {
                    "chunker_type": "fixed_window",
                    "chunk_size": chunk_size,
                    "chunk_overlap": chunk_overlap,
                },
            },
        )

    assert response.status_code == 422, response.text
    assert "Chunk overlap must be less than chunk size" in response.json()["message"]


# test for create semantic chunker config using unified endpoint


async def test_create_semantic_chunker_config_success(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        embedding = EmbeddingConfig(
            parent=mock_project,
            name="emb-for-chunker",
            description=None,
            model_provider_name=ModelProviderName.openai,
            model_name=EmbeddingModelName.openai_text_embedding_3_small,
            properties={},
        )
        embedding.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "name": "Test Semantic Chunker Config",
                "description": "Test Semantic Chunker Config description",
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "embedding_config_id": str(embedding.id),
                    "buffer_size": 2,
                    "breakpoint_percentile_threshold": 90,
                    "include_metadata": False,
                    "include_prev_next_rel": False,
                },
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["name"] == "Test Semantic Chunker Config"
    assert result["description"] == "Test Semantic Chunker Config description"
    assert result["chunker_type"] == "semantic"
    assert result["properties"]["embedding_config_id"] == str(embedding.id)
    assert result["properties"]["buffer_size"] == 2
    assert result["properties"]["breakpoint_percentile_threshold"] == 90.0
    assert result["properties"]["include_metadata"] is False
    assert result["properties"]["include_prev_next_rel"] is False


async def test_create_semantic_chunker_config_override_include_metadata_and_include_prev_next_rel(
    client, mock_project
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        embedding = EmbeddingConfig(
            parent=mock_project,
            name="emb-for-chunker",
            description=None,
            model_provider_name=ModelProviderName.openai,
            model_name=EmbeddingModelName.openai_text_embedding_3_small,
            properties={},
        )
        embedding.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "name": "Test Semantic Chunker Config",
                "description": "Test Semantic Chunker Config description",
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "embedding_config_id": str(embedding.id),
                    "buffer_size": 2,
                    "breakpoint_percentile_threshold": 90,
                    "include_metadata": True,
                    "include_prev_next_rel": True,
                },
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()

    # we currently override these in the API layer - they are too granular to be exposed to the user in the UI
    # we could expose those in the future, if we want to allow users to override them
    assert result["properties"]["include_metadata"] is False
    assert result["properties"]["include_prev_next_rel"] is False


async def test_create_semantic_chunker_config_minimal(client, mock_project):
    """Test creating semantic chunker config with only required fields."""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        embedding = EmbeddingConfig(
            parent=mock_project,
            name="emb-for-chunker-min",
            description=None,
            model_provider_name=ModelProviderName.openai,
            model_name=EmbeddingModelName.openai_text_embedding_3_small,
            properties={},
        )
        embedding.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "embedding_config_id": str(embedding.id),
                    "buffer_size": 1,
                    "breakpoint_percentile_threshold": 95,
                    "include_metadata": False,
                    "include_prev_next_rel": False,
                },
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["chunker_type"] == "semantic"
    assert result["properties"]["embedding_config_id"] == str(embedding.id)
    assert result["properties"]["buffer_size"] == 1
    assert result["properties"]["breakpoint_percentile_threshold"] == 95
    # These are set by the endpoint
    assert result["properties"]["include_metadata"] is False
    assert result["properties"]["include_prev_next_rel"] is False


async def test_create_semantic_chunker_config_missing_embedding_config_id(
    client, mock_project
):
    """Test creating semantic chunker config with missing embedding_config_id."""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "breakpoint_percentile_threshold": 95,
                    "buffer_size": 1,
                    "include_metadata": False,
                    "include_prev_next_rel": False,
                },
            },
        )

    assert response.status_code == 422, response.text


async def test_create_semantic_chunker_config_missing_buffer_size(
    client, mock_project, mock_embedding_config
):
    """Test creating semantic chunker config with missing buffer_size."""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        mock_from_id.return_value = mock_embedding_config

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "breakpoint_percentile_threshold": 95,
                    "embedding_config_id": "emb-1",
                    "include_metadata": False,
                    "include_prev_next_rel": False,
                },
            },
        )

    assert response.status_code == 422, response.text


async def test_create_semantic_chunker_config_missing_breakpoint_threshold(
    client, mock_project, mock_embedding_config
):
    """Test creating semantic chunker config with missing breakpoint_percentile_threshold."""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        mock_from_id.return_value = mock_embedding_config

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "buffer_size": 1,
                    "embedding_config_id": "emb-1",
                    "include_metadata": False,
                    "include_prev_next_rel": False,
                },
            },
        )

    assert response.status_code == 422, response.text


async def test_create_semantic_chunker_config_invalid_buffer_size(
    client, mock_project, mock_embedding_config
):
    """Test creating semantic chunker config with invalid buffer size."""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        mock_from_id.return_value = mock_embedding_config

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "buffer_size": 0,  # Invalid buffer size
                    "breakpoint_percentile_threshold": 95,
                    "embedding_config_id": "emb-1",
                    "include_metadata": False,
                    "include_prev_next_rel": False,
                },
            },
        )

    assert response.status_code == 422, response.text


async def test_create_semantic_chunker_config_invalid_breakpoint_threshold(
    client, mock_project, mock_embedding_config
):
    """Test creating semantic chunker config with invalid breakpoint threshold."""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        mock_from_id.return_value = mock_embedding_config

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "buffer_size": 1,
                    "breakpoint_percentile_threshold": 150.0,  # Invalid threshold
                    "embedding_config_id": "emb-1",
                    "include_metadata": False,
                    "include_prev_next_rel": False,
                },
            },
        )

    assert response.status_code == 422, response.text
    assert "breakpoint_percentile_threshold" in response.json()["message"]


async def test_create_semantic_chunker_config_embedding_config_not_found(
    client, mock_project
):
    """Should return 404 if embedding_config_id does not exist."""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "name": "Bad Semantic Chunker Config",
                "chunker_type": "semantic",
                "properties": {
                    "chunker_type": "semantic",
                    "embedding_config_id": "does-not-exist",
                    "buffer_size": 2,
                    "breakpoint_percentile_threshold": 90,
                    "include_metadata": False,
                    "include_prev_next_rel": False,
                },
            },
        )

    assert response.status_code == 404, response.text
    assert "Embedding config not found. ID: does-not-exist." in response.text


async def test_create_extractor_config_model_not_found(client, mock_project):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.built_in_models_from_provider"
        ) as mock_built_in_models_from_provider,
    ):
        mock_project_from_id.return_value = project
        mock_built_in_models_from_provider.return_value = None

        response = client.post(
            f"/api/projects/{project.id}/create_extractor_config",
            json={
                "name": "Test Extractor",
                "description": "Test description",
                "output_format": "text/plain",
                "passthrough_mimetypes": ["text/plain"],
                "model_provider_name": "openai",
                "model_name": "fake_model",
                "properties": {
                    "extractor_type": ExtractorType.LITELLM,
                    "prompt_document": "Extract the text from the document",
                    "prompt_audio": "Extract the text from the audio",
                    "prompt_video": "Extract the text from the video",
                    "prompt_image": "Extract the text from the image",
                },
            },
        )

    assert response.status_code == 404, response.text
    assert "Model fake_model not found" in response.json()["message"]


async def test_create_extractor_config_model_invalid_provider_name(
    client, mock_project
):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        response = client.post(
            f"/api/projects/{project.id}/create_extractor_config",
            json={
                "name": "Test Extractor",
                "description": "Test description",
                "output_format": "text/plain",
                "passthrough_mimetypes": ["text/plain"],
                "model_provider_name": "fake_provider",
                "model_name": "fake_model",
            },
        )

    # the error occurs during validation of request payload
    assert response.status_code == 422, response.text


async def test_get_chunker_configs_success(client, mock_project, mock_chunker_config):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/chunker_configs")

    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result) == 1
    assert result[0]["id"] == mock_chunker_config.id


async def test_get_chunker_configs_no_chunker_configs(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/chunker_configs")

    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result) == 0


@pytest.mark.parametrize(
    "model_provider_name,model_name",
    [
        ("openai", "openai_text_embedding_3_small"),
        ("openai", "openai_text_embedding_3_large"),
        ("gemini_api", "gemini_text_embedding_004"),
    ],
)
async def test_create_embedding_config_success(
    client, mock_project, model_provider_name, model_name
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_embedding_config",
            json={
                "name": "Test Embedding Config",
                "description": "Test Embedding Config description",
                "model_provider_name": model_provider_name,
                "model_name": model_name,
                "properties": {},
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["name"] == "Test Embedding Config"
    assert result["description"] == "Test Embedding Config description"
    assert result["model_provider_name"] == model_provider_name
    assert result["model_name"] == model_name
    assert result["properties"] == {}


async def test_create_embedding_config_success_new_model_from_remote_config(
    client,
    mock_project,
):
    """
    Some of the models available to users in the UI are not present in the ModelProviderName enum.
    However, these models are included in the dynamically updated in-memory model list that comes from
    the remote_config (over the internet) update.

    If we use an enum type in the API request models, Pydantic will reject any request that uses a model
    name not present in the enum, even if that model is present in the dynamically fetched model list.
    So we must avoid using an enum for these model fields.
    """
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.built_in_embedding_models_from_provider"
        ) as mock_built_in_embedding_models_from_provider,
    ):
        mock_project_from_id.return_value = mock_project
        mock_built_in_embedding_models_from_provider.return_value = KilnEmbeddingModelProvider(
            name=ModelProviderName.openai,
            model_id="model_not_in_enum_but_now_in_model_list_because_of_remote_config_update_ota",
            n_dimensions=1536,
        )
        response = client.post(
            f"/api/projects/{mock_project.id}/create_embedding_config",
            json={
                "name": "Test Embedding Config",
                "description": "Test Embedding Config description",
                "model_provider_name": ModelProviderName.openai,
                "model_name": "model_not_in_enum_but_now_in_model_list_because_of_remote_config_update_ota",
                "properties": {},
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["name"] == "Test Embedding Config"
    assert result["description"] == "Test Embedding Config description"
    assert result["model_provider_name"] == "openai"
    assert (
        result["model_name"]
        == "model_not_in_enum_but_now_in_model_list_because_of_remote_config_update_ota"
    )
    assert result["properties"] == {}


async def test_create_embedding_config_invalid_model_provider_name(
    client, mock_project
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_embedding_config",
            json={
                "name": "Test Embedding Config",
                "description": "Test Embedding Config description",
                "model_provider_name": "invalid_model_provider_name",
                "model_name": "openai_text_embedding_3_small",
                "properties": {},
            },
        )

    assert response.status_code == 422, response.text


@pytest.mark.parametrize("model_dimensions,custom_dimensions", [(100, -1), (100, 101)])
async def test_create_embedding_config_invalid_dimensions(
    client, mock_project, model_dimensions, custom_dimensions
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.built_in_embedding_models_from_provider"
        ) as mock_built_in_embedding_models_from_provider,
    ):
        mock_project_from_id.return_value = mock_project
        mock_built_in_embedding_models_from_provider.return_value = MagicMock()
        mock_built_in_embedding_models_from_provider.return_value.n_dimensions = (
            model_dimensions
        )
        response = client.post(
            f"/api/projects/{mock_project.id}/create_embedding_config",
            json={
                "name": "Test Embedding Config",
                "description": "Test Embedding Config description",
                "model_provider_name": "openai",
                "model_name": "openai_text_embedding_3_small",
                "properties": {
                    "dimensions": custom_dimensions,
                },
            },
        )

    assert response.status_code == 422, response.text
    error_message = response.json()["message"]
    assert error_message
    assert (
        "Properties.Dimensions: Input should be greater than 0" in error_message
        or "Dimensions must be less than the model's dimensions" in error_message
    )


async def test_get_embedding_configs_success(
    client, mock_project, mock_embedding_config
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/embedding_configs")

    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result) == 1
    assert result[0]["id"] == mock_embedding_config.id


async def test_get_embedding_configs_no_embedding_configs(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/embedding_configs")

    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result) == 0


async def test_create_vector_store_config_success(client, mock_project):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_vector_store_config",
            json={
                "name": "Test Vector Store",
                "description": "Test vector store description",
                "store_type": "lancedb_fts",
                "properties": {
                    "similarity_top_k": 10,
                },
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["name"] == "Test Vector Store"
    assert result["description"] == "Test vector store description"
    assert result["store_type"] == "lancedb_fts"
    assert result["properties"]["similarity_top_k"] == 10
    assert result["properties"]["overfetch_factor"] == 1
    assert result["properties"]["vector_column_name"] == "vector"
    assert result["properties"]["text_key"] == "text"
    assert result["properties"]["doc_id_key"] == "doc_id"


async def test_create_reranker_config_success(client, mock_project):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_ai.datamodel.reranker.RerankerConfig.save_to_file") as mock_save,
        patch(
            "kiln_server.document_api.built_in_reranker_models_from_provider"
        ) as mock_built_in_reranker_models_from_provider,
    ):
        mock_built_in_reranker_models_from_provider.return_value = MagicMock()
        mock_built_in_reranker_models_from_provider.return_value.model_name = (
            "rerank-xyz"
        )
        mock_project_from_id.return_value = project
        mock_save.return_value = None

        request_data = {
            "name": "Test Reranker",
            "description": "Test reranker description",
            "top_n": 5,
            "model_provider_name": ModelProviderName.together_ai,
            "model_name": "rerank-xyz",
            "properties": {"type": "cohere_compatible"},
        }

        response = client.post(
            f"/api/projects/{project.id}/create_reranker_config", json=request_data
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["name"] == "Test Reranker"
    assert result["description"] == "Test reranker description"
    assert result["top_n"] == 5
    assert result["model_provider_name"] == ModelProviderName.together_ai
    assert result["model_name"] == "rerank-xyz"
    assert result["properties"]["type"] == "cohere_compatible"


async def test_create_reranker_config_model_not_found(client, mock_project):
    project = mock_project

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = project

        request_data = {
            "name": "Bad Reranker",
            "description": "Should fail",
            "top_n": 5,
            "model_provider_name": ModelProviderName.together_ai,
            "model_name": "does-not-exist",
            "properties": {"type": "cohere_compatible"},
        }

        response = client.post(
            f"/api/projects/{project.id}/create_reranker_config", json=request_data
        )

    assert response.status_code == 404, response.text
    assert "Model does-not-exist not found" in response.json()["message"]


async def test_get_reranker_configs_success(client, mock_project):
    reranker_config = RerankerConfig(
        name="my-reranker",
        description="desc",
        top_n=3,
        model_provider_name=ModelProviderName.together_ai,
        model_name="rerank-xyz",
        properties={"type": RerankerType.COHERE_COMPATIBLE},
    )

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_instance = MagicMock()
        mock_project_instance.reranker_configs = MagicMock(
            return_value=[reranker_config]
        )
        mock_project_from_id.return_value = mock_project_instance

        response = client.get(f"/api/projects/{mock_project.id}/reranker_configs")

    assert response.status_code == 200
    result = response.json()
    assert len(result) == 1
    assert result[0]["name"] == "my-reranker"
    assert result[0]["properties"]["type"] == "cohere_compatible"
    assert result[0]["description"] == "desc"
    assert result[0]["top_n"] == 3
    assert result[0]["model_provider_name"] == ModelProviderName.together_ai
    assert result[0]["model_name"] == "rerank-xyz"


async def test_create_vector_store_config_with_hybrid_type(client, mock_project):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_vector_store_config",
            json={
                "name": "Test Hybrid Vector Store",
                "store_type": "lancedb_hybrid",
                "properties": {
                    "similarity_top_k": 5,
                    "nprobes": 20,
                },
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["store_type"] == "lancedb_hybrid"
    assert result["properties"]["nprobes"] == 20

    # these are set by default
    assert result["properties"]["overfetch_factor"] == 1
    assert result["properties"]["vector_column_name"] == "vector"
    assert result["properties"]["text_key"] == "text"
    assert result["properties"]["doc_id_key"] == "doc_id"


@pytest.mark.windows_ci
async def test_get_vector_store_configs(
    client, mock_project, mock_vector_store_config_fts
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/vector_store_configs")

    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result) == 1
    assert result[0]["name"] == "Test Vector Store FTS"


@pytest.mark.windows_ci
async def test_create_rag_config_success(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Test RAG Config",
                "description": "Test RAG Config description",
                "tool_name": "test_search_tool",
                "tool_description": "A test search tool for document retrieval",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "reranker_config_id": None,
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["name"] == "Test RAG Config"
    assert result["description"] == "Test RAG Config description"
    assert result["tool_name"] == "test_search_tool"
    assert result["tool_description"] == "A test search tool for document retrieval"
    assert result["extractor_config_id"] is not None
    assert result["chunker_config_id"] is not None
    assert result["embedding_config_id"] is not None
    assert result["vector_store_config_id"] is not None


@pytest.mark.windows_ci
@pytest.mark.parametrize(
    "missing_config_type",
    [
        "extractor_config_id",
        "chunker_config_id",
        "embedding_config_id",
        "vector_store_config_id",
    ],
)
async def test_create_rag_config_missing_config(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
    missing_config_type,
):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        payload = {
            "name": "Test RAG Config",
            "description": "Test RAG Config description",
            "tool_name": "Test Search Tool",
            "tool_description": "A test search tool for missing config testing",
            "extractor_config_id": mock_extractor_config.id,
            "chunker_config_id": mock_chunker_config.id,
            "embedding_config_id": mock_embedding_config.id,
            "vector_store_config_id": mock_vector_store_config_fts.id,
        }

        # set one of the configs to a fake id - where we expect the error to be thrown
        payload[missing_config_type] = "fake_id"

        response = client.post(
            f"/api/projects/{project.id}/rag_configs/create_rag_config",
            json=payload,
        )

    assert response.status_code == 404
    assert "not found. ID: fake_id." in response.json()["message"]


@pytest.mark.windows_ci
async def test_create_rag_config_with_tags(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Test creating a RAG config with tag filtering"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Test RAG Config with Tags",
                "description": "Test RAG Config with tags description",
                "tool_name": "tagged_search_tool",
                "tool_description": "A search tool for testing with tags",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "tags": ["python", "ml", "backend"],
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["name"] == "Test RAG Config with Tags"
    assert result["description"] == "Test RAG Config with tags description"
    assert result["tags"] == ["python", "ml", "backend"]


@pytest.mark.windows_ci
async def test_create_rag_config_with_empty_tags(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Test creating a RAG config with empty tags list fails validation"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Test RAG Config empty tags",
                "description": "Test RAG Config description",
                "tool_name": "empty_tags_tool",
                "tool_description": "A search tool for testing empty tags validation",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "tags": [],  # Empty tags list should fail validation
            },
        )

    assert response.status_code == 422
    response_json = response.json()
    # The validation error format may vary, so check both possible structures
    if "detail" in response_json:
        error_detail = response_json["detail"]
        assert any(
            "Tags cannot be an empty list" in str(error) for error in error_detail
        )
    else:
        # Alternative error format
        assert "Tags cannot be an empty list" in str(response_json)


@pytest.mark.windows_ci
async def test_create_rag_config_with_invalid_tags(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Test creating a RAG config with invalid tags (empty strings) fails validation"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Test RAG Config invalid tags",
                "description": "Test RAG Config description",
                "tool_name": "invalid_tags_tool",
                "tool_description": "A search tool for testing invalid tags validation",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "tags": ["python", "", "ml"],  # Empty string in tags should fail
            },
        )

    assert response.status_code == 422
    response_json = response.json()
    assert "Tags cannot be empty" in response_json["message"]


@pytest.mark.windows_ci
async def test_create_rag_config_with_null_tags(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Test creating a RAG config with null tags (no filtering)"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Test RAG Config null tags",
                "description": "Test RAG Config description",
                "tool_name": "null_tags_tool",
                "tool_description": "A search tool for testing null tags",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "tags": None,
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["tags"] is None


@pytest.mark.windows_ci
async def test_create_rag_config_tags_omitted(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Test creating a RAG config without specifying tags field defaults to None"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Test RAG Config no tags field",
                "description": "Test RAG Config description",
                "tool_name": "no_tags_tool",
                "tool_description": "A search tool for testing omitted tags field",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                # tags field omitted - should default to None
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["tags"] is None


async def test_get_document_tags_success(client):
    """Test getting document tags from a project"""
    # Create mock documents with various tags
    doc1 = MagicMock()
    doc1.tags = ["python", "ml", "backend"]

    doc2 = MagicMock()
    doc2.tags = ["javascript", "frontend", "web"]

    doc3 = MagicMock()
    doc3.tags = ["python", "web"]  # Overlapping tags

    doc4 = MagicMock()
    doc4.tags = None  # No tags

    doc5 = MagicMock()
    doc5.tags = []  # Empty tags

    # Create mock project
    mock_project = MagicMock()
    mock_project.id = "test-project-123"
    mock_project.documents.return_value = [doc1, doc2, doc3, doc4, doc5]

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/documents/tags")

    assert response.status_code == 200
    result = response.json()

    # Should return sorted unique tags
    expected_tags = ["backend", "frontend", "javascript", "ml", "python", "web"]
    assert result == expected_tags


async def test_get_document_tags_empty_project(client):
    """Test getting document tags from a project with no documents"""
    # Create mock project with no documents
    mock_project = MagicMock()
    mock_project.id = "empty-project-123"
    mock_project.documents.return_value = []

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/documents/tags")

    assert response.status_code == 200
    result = response.json()
    assert result == []


async def test_get_document_tags_no_tags(client):
    """Test getting document tags from a project where no documents have tags"""
    doc1 = MagicMock()
    doc1.tags = None

    doc2 = MagicMock()
    doc2.tags = []

    # Create mock project
    mock_project = MagicMock()
    mock_project.id = "no-tags-project-123"
    mock_project.documents.return_value = [doc1, doc2]

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/documents/tags")

    assert response.status_code == 200
    result = response.json()
    assert result == []


async def test_get_document_tag_counts_success(client):
    """Test getting document tag counts from a project"""
    # Create mock documents with various tags
    doc1 = MagicMock()
    doc1.tags = ["python", "ml", "backend"]
    doc2 = MagicMock()
    doc2.tags = ["javascript", "python", "frontend", "web"]
    doc3 = MagicMock()
    doc3.tags = ["web"]  # Overlapping tags
    doc4 = MagicMock()
    doc4.tags = None  # No tags
    doc5 = MagicMock()
    doc5.tags = []  # Empty tags

    mock_project = MagicMock()
    mock_project.id = "tag-counts-project-123"
    mock_project.documents.return_value = [doc1, doc2, doc3, doc4, doc5]

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/documents/tag_counts")

    assert response.status_code == 200
    result = response.json()
    # Should return tag counts: python(2), ml(1), backend(1), javascript(1), frontend(1), web(2)
    expected_counts = {
        "python": 2,
        "ml": 1,
        "backend": 1,
        "javascript": 1,
        "frontend": 1,
        "web": 2,
    }
    assert result == expected_counts


async def test_get_document_tag_counts_empty_project(client):
    """Test getting document tag counts from a project with no documents"""
    mock_project = MagicMock()
    mock_project.id = "empty-project-123"
    mock_project.documents.return_value = []

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/documents/tag_counts")

    assert response.status_code == 200
    result = response.json()
    assert result == {}


async def test_get_document_tag_counts_no_tags(client):
    """Test getting document tag counts from a project where no documents have tags"""
    doc1 = MagicMock()
    doc1.tags = None
    doc2 = MagicMock()
    doc2.tags = []

    mock_project = MagicMock()
    mock_project.id = "no-tags-project-123"
    mock_project.documents.return_value = [doc1, doc2]

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/documents/tag_counts")

    assert response.status_code == 200
    result = response.json()
    assert result == {}


@pytest.mark.windows_ci
async def test_get_rag_configs_success(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    # create a rag config
    rag_configs = [
        RagConfig(
            parent=mock_project,
            name="Test RAG Config 1",
            description="Test RAG Config 1 description",
            tool_name="test_search_tool_1",
            tool_description="First test search tool",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
        ),
        RagConfig(
            parent=mock_project,
            name="Test RAG Config 2",
            description="Test RAG Config 2 description",
            tool_name="test_search_tool_2",
            tool_description="Second test search tool",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
        ),
        RagConfig(
            parent=mock_project,
            name="Test RAG Config 3",
            description="Test RAG Config 3 description",
            tool_name="test_search_tool_3",
            tool_description="Third test search tool",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
        ),
    ]

    for rag_config in rag_configs:
        rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/rag_configs")

    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result) == len(rag_configs)

    for response_rag_config, rag_config in zip(
        sorted(result, key=lambda x: x["id"]),
        sorted(rag_configs, key=lambda x: str(x.id)),
    ):
        assert response_rag_config["id"] == rag_config.id
        assert response_rag_config["name"] == rag_config.name
        assert "is_archived" in response_rag_config
        assert response_rag_config["is_archived"] is False
        assert response_rag_config["description"] == rag_config.description
        assert (
            response_rag_config["extractor_config"]["id"]
            == rag_config.extractor_config_id
        )
        assert (
            response_rag_config["chunker_config"]["id"] == rag_config.chunker_config_id
        )
        assert (
            response_rag_config["embedding_config"]["id"]
            == rag_config.embedding_config_id
        )
        assert response_rag_config["tags"] == rag_config.tags


@pytest.mark.windows_ci
async def test_get_rag_config_success(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for getting config",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.get(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}"
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] == rag_config.id
    assert result["name"] == rag_config.name
    assert result["description"] == rag_config.description
    assert result["extractor_config"]["id"] == rag_config.extractor_config_id
    assert result["chunker_config"]["id"] == rag_config.chunker_config_id
    assert result["embedding_config"]["id"] == rag_config.embedding_config_id
    assert result["tags"] == rag_config.tags


async def test_get_rag_config_not_found(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/rag_configs/fake_id")

    assert response.status_code == 404, response.text
    assert "RAG config not found" in response.json()["message"]


STORED_PROVENANCES = [
    {"origin": "tool", "notes": "x" * 2500},
    {"notes": "written before origin existed"},
    {"origin": "agent", "derived_from_ids": ["dup", "dup", ""]},
]


@pytest.mark.windows_ci
@pytest.mark.parametrize("stored", STORED_PROVENANCES)
async def test_read_endpoints_return_stored_provenance_valid_only_on_load(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
    mock_reranker_config,
    stored,
):
    sub_configs = [
        mock_extractor_config,
        mock_chunker_config,
        mock_embedding_config,
        mock_vector_store_config_fts,
        mock_reranker_config,
    ]
    rag_config = RagConfig(
        parent=mock_project,
        name="Lenient RAG Config",
        tool_name="lenient_search_tool",
        tool_description="A search tool with a stored provenance",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
        reranker_config_id=mock_reranker_config.id,
    )
    for model in [rag_config, *sub_configs]:
        model.provenance = KilnArtifactProvenance.model_validate(
            stored, context={"loading_from_file": True}
        )
        model.save_to_file()

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        base = f"/api/projects/{mock_project.id}"
        rag_list = client.get(f"{base}/rag_configs")
        rag_get = client.get(f"{base}/rag_configs/{rag_config.id}")
        extractor_get = client.get(
            f"{base}/extractor_configs/{mock_extractor_config.id}"
        )
        sub_config_lists = [
            client.get(f"{base}/{route}")
            for route in [
                "extractor_configs",
                "chunker_configs",
                "embedding_configs",
                "vector_store_configs",
                "reranker_configs",
            ]
        ]

    for response in [rag_list, rag_get, extractor_get, *sub_config_lists]:
        assert response.status_code == 200, response.text

    listed_rag = next(r for r in rag_list.json() if r["id"] == rag_config.id)
    returned = [listed_rag, rag_get.json(), extractor_get.json()]
    for rag in (listed_rag, rag_get.json()):
        returned += [
            rag[key]
            for key in [
                "extractor_config",
                "chunker_config",
                "embedding_config",
                "vector_store_config",
                "reranker_config",
            ]
        ]
    returned += [response.json()[0] for response in sub_config_lists]
    for item in returned:
        assert item["provenance"]["origin"] == stored.get("origin")
        assert item["provenance"]["notes"] == stored.get("notes")
        assert item["provenance"]["derived_from_ids"] == stored.get(
            "derived_from_ids", []
        )


@pytest.mark.windows_ci
async def test_create_rag_config_with_reranker(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
    mock_reranker_config,
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Test RAG Config with Reranker",
                "description": "Test RAG Config with reranker description",
                "tool_name": "test_rerank_tool",
                "tool_description": "A test search tool with reranking",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "reranker_config_id": mock_reranker_config.id,
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] is not None
    assert result["name"] == "Test RAG Config with Reranker"
    assert result["description"] == "Test RAG Config with reranker description"
    assert result["tool_name"] == "test_rerank_tool"
    assert result["tool_description"] == "A test search tool with reranking"
    assert result["extractor_config_id"] is not None
    assert result["chunker_config_id"] is not None
    assert result["embedding_config_id"] is not None
    assert result["vector_store_config_id"] is not None
    assert result["reranker_config_id"] == mock_reranker_config.id


@pytest.mark.windows_ci
async def test_create_rag_config_with_invalid_reranker(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Test RAG Config with Invalid Reranker",
                "description": "Test RAG Config description",
                "tool_name": "test_search_tool",
                "tool_description": "A test search tool for invalid reranker testing",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "reranker_config_id": "fake_reranker_id",
            },
        )

    assert response.status_code == 404
    assert (
        "Reranker config not found. ID: fake_reranker_id." in response.json()["message"]
    )


@pytest.mark.windows_ci
async def test_get_rag_config_with_reranker(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
    mock_reranker_config,
):
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config with Reranker",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for getting config with reranker",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
        reranker_config_id=mock_reranker_config.id,
    )
    rag_config.save_to_file()

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}"
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["id"] == rag_config.id
    assert result["name"] == rag_config.name
    assert result["description"] == rag_config.description
    assert result["extractor_config"]["id"] == rag_config.extractor_config_id
    assert result["chunker_config"]["id"] == rag_config.chunker_config_id
    assert result["embedding_config"]["id"] == rag_config.embedding_config_id
    assert result["vector_store_config"]["id"] == rag_config.vector_store_config_id
    assert result["reranker_config"] is not None
    assert result["reranker_config"]["id"] == mock_reranker_config.id
    assert result["reranker_config"]["name"] == mock_reranker_config.name
    assert result["reranker_config"]["top_n"] == mock_reranker_config.top_n


@pytest.mark.windows_ci
async def test_get_rag_configs_with_and_without_reranker(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
    mock_reranker_config,
):
    rag_configs = [
        RagConfig(
            parent=mock_project,
            name="Test RAG Config with Reranker",
            description="Has reranker",
            tool_name="test_search_tool_1",
            tool_description="First test search tool",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
            reranker_config_id=mock_reranker_config.id,
        ),
        RagConfig(
            parent=mock_project,
            name="Test RAG Config without Reranker",
            description="No reranker",
            tool_name="test_search_tool_2",
            tool_description="Second test search tool",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
            reranker_config_id=None,
        ),
    ]

    for rag_config in rag_configs:
        rag_config.save_to_file()

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/rag_configs")

    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result) == 2

    result_by_name = {r["name"]: r for r in result}

    with_reranker = result_by_name["Test RAG Config with Reranker"]
    assert with_reranker["reranker_config"] is not None
    assert with_reranker["reranker_config"]["id"] == mock_reranker_config.id

    without_reranker = result_by_name["Test RAG Config without Reranker"]
    assert without_reranker["reranker_config"] is None


@pytest.mark.windows_ci
async def test_get_rag_configs_with_mixed_tags_success(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Test getting multiple RAG configs with mixed tags (some with tags, some without)"""
    # Create RAG configs with different tag scenarios
    rag_configs = [
        RagConfig(
            parent=mock_project,
            name="RAG Config with Tags",
            description="Has tags",
            tool_name="test_search_tool",
            tool_description="A test search tool for document retrieval",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
            tags=["python", "ml"],
        ),
        RagConfig(
            parent=mock_project,
            name="RAG Config without Tags",
            description="No tags (None)",
            tool_name="test_search_tool",
            tool_description="A test search tool for document retrieval",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
            tags=None,
        ),
        RagConfig(
            parent=mock_project,
            name="RAG Config with Different Tags",
            description="Has different tags",
            tool_name="test_search_tool",
            tool_description="A test search tool for document retrieval",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
            tags=["frontend", "api"],
        ),
    ]

    for rag_config in rag_configs:
        rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/rag_configs")

    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result) == len(rag_configs)

    # Sort both lists by id for consistent comparison
    sorted_result = sorted(result, key=lambda x: x["id"])
    sorted_rag_configs = sorted(rag_configs, key=lambda x: str(x.id))

    for response_rag_config, rag_config in zip(sorted_result, sorted_rag_configs):
        assert response_rag_config["id"] == rag_config.id
        assert response_rag_config["name"] == rag_config.name
        assert response_rag_config["description"] == rag_config.description
        assert response_rag_config["tags"] == rag_config.tags


@pytest.mark.windows_ci
async def test_patch_rag_config_only_updates_is_archived(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    rag_config = RagConfig(
        parent=mock_project,
        name="Patch Name",
        description="Patch Desc",
        tool_name="tool",
        tool_description="tdesc",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
        tags=["a"],
    )
    rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        # Only toggle archived
        response = client.patch(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}",
            json={"is_archived": True},
        )

    assert response.status_code == 200
    updated = response.json()
    # is_archived updated, other fields unchanged
    assert updated["is_archived"] is True
    assert updated["name"] == "Patch Name"
    assert updated["description"] == "Patch Desc"

    # Unarchive again
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        response = client.patch(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}",
            json={"is_archived": False},
        )
    assert response.status_code == 200
    assert response.json()["is_archived"] is False
    assert updated["name"] == "Patch Name"
    assert updated["description"] == "Patch Desc"


@pytest.mark.windows_ci
async def test_run_rag_config_returns_error_when_archived(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    rag_config = RagConfig(
        parent=mock_project,
        name="Run RAG",
        description="",
        tool_name="tool",
        tool_description="tdesc",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
        tags=None,
        is_archived=True,
    )
    rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_ai.utils.shared_async_lock_manager") as mock_lock_manager,
    ):
        mock_project_from_id.return_value = mock_project
        mock_lock_manager.acquire.return_value.__aenter__ = AsyncMock()
        mock_lock_manager.acquire.return_value.__aexit__ = AsyncMock()
        response = client.get(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}/run"
        )

    assert response.status_code == 422
    assert "archived" in response.json()["message"].lower()


@pytest.mark.windows_ci
async def test_update_rag_config_success(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Test successful update of RAG config"""
    # Create a rag config
    rag_config = RagConfig(
        parent=mock_project,
        name="Original RAG Config",
        description="Original description",
        tool_name="original_search_tool",
        tool_description="Original search tool",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.rag.RagConfig.from_id_and_parent_path"
        ) as mock_rag_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        mock_rag_from_id.return_value = rag_config

        response = client.patch(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}",
            json={
                "name": "Updated RAG Config",
                "description": "Updated description",
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["name"] == "Updated RAG Config"
    assert result["description"] == "Updated description"
    assert result["id"] == rag_config.id

    # Verify the config was updated
    assert rag_config.name == "Updated RAG Config"
    assert rag_config.description == "Updated description"

    # Load from disk and verify the change
    assert rag_config.path is not None
    rag_config_from_disk = RagConfig.load_from_file(rag_config.path)
    assert rag_config_from_disk.name == "Updated RAG Config"
    assert rag_config_from_disk.description == "Updated description"


async def test_create_extractor_config_model_not_supported_for_extraction(
    client, mock_project
):
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.built_in_models_from_provider"
        ) as mock_built_in_models_from_provider,
    ):
        mock_project_from_id.return_value = project
        mock_built_in_models_from_provider.return_value = MagicMock()
        mock_built_in_models_from_provider.return_value.supports_doc_extraction = False

        response = client.post(
            f"/api/projects/{project.id}/create_extractor_config",
            json={
                "name": "Test Extractor",
                "description": "Test description",
                "output_format": "text/plain",
                "passthrough_mimetypes": ["text/plain"],
                "model_provider_name": "openai",
                "model_name": "fake_model",
                "properties": {
                    "extractor_type": ExtractorType.LITELLM,
                    "prompt_document": "Extract the text from the document",
                    "prompt_audio": "Extract the text from the audio",
                    "prompt_video": "Extract the text from the video",
                    "prompt_image": "Extract the text from the image",
                },
            },
        )

    assert response.status_code == 422, response.text
    assert (
        "Model fake_model does not support document extraction"
        in response.json()["message"]
    )


@pytest.mark.windows_ci
async def test_run_rag_config_success(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    # Create a rag config
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    mock_runner = MagicMock()
    mock_streaming_response = MagicMock()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.build_rag_workflow_runner"
        ) as mock_build_runner,
        patch(
            "kiln_server.document_api.run_rag_workflow_runner_with_status"
        ) as mock_run_runner,
        patch("kiln_ai.utils.lock.shared_async_lock_manager") as mock_lock_manager,
    ):
        mock_project_from_id.return_value = mock_project
        mock_build_runner.return_value = mock_runner
        mock_run_runner.return_value = mock_streaming_response
        mock_lock_manager.acquire.return_value.__aenter__ = AsyncMock()
        mock_lock_manager.acquire.return_value.__aexit__ = AsyncMock()

        response = client.get(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}/run"
        )

    assert response.status_code == 200
    # build_rag_workflow_runner is now called inside the factory, so we don't check it directly
    # Instead check that run_rag_workflow_runner_with_status was called with a factory
    mock_run_runner.assert_called_once()
    # Verify the factory was called by checking the call args
    call_args = mock_run_runner.call_args[0]
    assert callable(call_args[0])  # First argument should be the factory function


async def test_run_rag_config_not_found(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.get_rag_config_from_id"
        ) as mock_get_rag_config_from_id,
        patch(
            "kiln_server.document_api.build_rag_workflow_runner"
        ) as mock_build_runner,
        patch("kiln_ai.utils.lock.shared_async_lock_manager") as mock_lock_manager,
    ):
        mock_project_from_id.return_value = mock_project
        mock_build_runner.side_effect = HTTPException(
            status_code=404, detail="RAG config not found"
        )
        mock_lock_manager.acquire.return_value.__aenter__ = AsyncMock()
        mock_lock_manager.acquire.return_value.__aexit__ = AsyncMock()
        mock_get_rag_config_from_id.return_value = MagicMock(spec=RagConfig)
        mock_get_rag_config_from_id.return_value.is_archived = False

        response = client.get(
            f"/api/projects/{mock_project.id}/rag_configs/fake_id/run"
        )

    # Now returns 200 with streaming response containing error message
    assert response.status_code == 200
    content = response.content.decode()
    # Should contain error message in the streaming response
    assert "RAG config not found" in content or "Unexpected server error" in content


@pytest.mark.windows_ci
async def test_run_rag_config_missing_configs(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    # Create a rag config with missing configs
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.build_rag_workflow_runner"
        ) as mock_build_runner,
        patch("kiln_ai.utils.lock.shared_async_lock_manager") as mock_lock_manager,
    ):
        mock_project_from_id.return_value = mock_project
        mock_build_runner.side_effect = HTTPException(
            status_code=400, detail="RAG config is missing required configs"
        )
        mock_lock_manager.acquire.return_value.__aenter__ = AsyncMock()
        mock_lock_manager.acquire.return_value.__aexit__ = AsyncMock()

        response = client.get(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}/run"
        )

    # Now returns 200 with streaming response containing error message
    assert response.status_code == 200
    content = response.content.decode()
    # Should contain error message in the streaming response
    assert "missing required configs" in content or "Unexpected server error" in content


@pytest.mark.windows_ci
async def test_get_rag_config_progress_specific_configs(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    # Create rag configs
    rag_configs = [
        RagConfig(
            parent=mock_project,
            name="Test RAG Config 1",
            description="Test RAG Config 1 description",
            tool_name="test_search_tool",
            tool_description="A test search tool for document retrieval",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
            is_archived=False,
        ),
        RagConfig(
            parent=mock_project,
            name="Test RAG Config 2",
            description="Test RAG Config 2 description",
            tool_name="test_search_tool",
            tool_description="A test search tool for document retrieval",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
            is_archived=True,  # we should keep archived configs in the progress
        ),
    ]

    for rag_config in rag_configs:
        rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.compute_current_progress_for_rag_configs"
        ) as mock_compute_progress,
    ):
        mock_project_from_id.return_value = mock_project

        # Mock the progress computation
        expected_progress = {
            str(rag_configs[0].id): RagProgress(
                total_document_count=5,
                total_document_completed_count=3,
                total_document_extracted_count=3,
                total_document_chunked_count=2,
                total_document_embedded_count=1,
            ),
            str(rag_configs[1].id): RagProgress(
                total_document_count=5,
                total_document_completed_count=2,
                total_document_extracted_count=2,
                total_document_chunked_count=1,
                total_document_embedded_count=0,
            ),
        }
        mock_compute_progress.return_value = expected_progress

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/progress",
            json={"rag_config_ids": [str(rag_configs[0].id), str(rag_configs[1].id)]},
        )

    assert response.status_code == 200
    result = response.json()
    assert len(result) == 2
    assert str(rag_configs[0].id) in result
    assert str(rag_configs[1].id) in result
    assert result[str(rag_configs[0].id)]["total_document_count"] == 5
    assert result[str(rag_configs[0].id)]["total_document_completed_count"] == 3
    assert result[str(rag_configs[1].id)]["total_document_count"] == 5
    assert result[str(rag_configs[1].id)]["total_document_completed_count"] == 2

    mock_compute_progress.assert_called_once()
    call_args = mock_compute_progress.call_args
    assert call_args[0][0] == mock_project
    assert len(call_args[0][1]) == 2
    assert call_args[0][1][0].id == rag_configs[0].id
    assert call_args[0][1][1].id == rag_configs[1].id


@pytest.mark.windows_ci
async def test_get_rag_config_progress_all_configs(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    # Create rag configs
    rag_configs = [
        RagConfig(
            parent=mock_project,
            name="Test RAG Config 1",
            description="Test RAG Config 1 description",
            tool_name="test_search_tool",
            tool_description="A test search tool for document retrieval",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
        ),
        RagConfig(
            parent=mock_project,
            name="Test RAG Config 2",
            description="Test RAG Config 2 description",
            tool_name="test_search_tool",
            tool_description="A test search tool for document retrieval",
            extractor_config_id=mock_extractor_config.id,
            chunker_config_id=mock_chunker_config.id,
            embedding_config_id=mock_embedding_config.id,
            vector_store_config_id=mock_vector_store_config_fts.id,
        ),
    ]

    for rag_config in rag_configs:
        rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.compute_current_progress_for_rag_configs"
        ) as mock_compute_progress,
        patch(
            "kiln_ai.datamodel.project.Project.rag_configs", return_value=rag_configs
        ),
    ):
        mock_project_from_id.return_value = mock_project

        # Mock the progress computation
        expected_progress = {
            str(rag_configs[0].id): RagProgress(
                total_document_count=5,
                total_document_completed_count=3,
                total_document_extracted_count=3,
                total_document_chunked_count=2,
                total_document_embedded_count=1,
            ),
            str(rag_configs[1].id): RagProgress(
                total_document_count=5,
                total_document_completed_count=2,
                total_document_extracted_count=2,
                total_document_chunked_count=1,
                total_document_embedded_count=0,
            ),
        }
        mock_compute_progress.return_value = expected_progress

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/progress",
            json={"rag_config_ids": None},
        )

    assert response.status_code == 200
    result = response.json()
    assert len(result) == 2
    assert str(rag_configs[0].id) in result
    assert str(rag_configs[1].id) in result

    mock_compute_progress.assert_called_once()
    call_args = mock_compute_progress.call_args
    assert call_args[0][0] == mock_project
    assert len(call_args[0][1]) == 2
    assert call_args[0][1][0].id == rag_configs[0].id
    assert call_args[0][1][1].id == rag_configs[1].id


async def test_get_rag_config_progress_empty_list(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.compute_current_progress_for_rag_configs"
        ) as mock_compute_progress,
    ):
        mock_project_from_id.return_value = mock_project
        mock_compute_progress.return_value = {}

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/progress",
            json={"rag_config_ids": []},
        )

    assert response.status_code == 200
    result = response.json()
    assert result == {}


@pytest.mark.windows_ci
async def test_get_rag_config_progress_invalid_config_id(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    # Create a valid rag config
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.compute_current_progress_for_rag_configs"
        ) as mock_compute_progress,
    ):
        mock_project_from_id.return_value = mock_project

        # Mock the progress computation - should only return progress for valid config
        expected_progress = {
            str(rag_config.id): RagProgress(
                total_document_count=5,
                total_document_completed_count=3,
                total_document_extracted_count=3,
                total_document_chunked_count=2,
                total_document_embedded_count=1,
            ),
        }
        mock_compute_progress.return_value = expected_progress

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/progress",
            json={"rag_config_ids": [str(rag_config.id), "fake_id"]},
        )

    assert response.status_code == 200
    result = response.json()
    assert len(result) == 1
    assert str(rag_config.id) in result
    assert "fake_id" not in result


async def test_run_rag_workflow_runner_with_status_success():
    """Test successful execution of run_rag_workflow_runner_with_status"""

    # Create mock progress objects
    log_message = LogMessage(level="info", message="Processing documents...")

    progress_updates = [
        RagProgress(
            total_document_count=5,
            total_document_completed_count=0,
            total_document_extracted_count=2,
            total_document_chunked_count=1,
            total_document_embedded_count=0,
            logs=[log_message],
        ),
        RagProgress(
            total_document_count=5,
            total_document_completed_count=0,
            total_document_extracted_count=4,
            total_document_chunked_count=3,
            total_document_embedded_count=1,
            logs=[log_message],
        ),
        RagProgress(
            total_document_count=5,
            total_document_completed_count=5,
            total_document_extracted_count=5,
            total_document_chunked_count=5,
            total_document_embedded_count=5,
            logs=[log_message],
        ),
    ]

    # Create a simple async generator for the mock runner
    async def mock_run():
        for progress in progress_updates:
            yield progress

    # Create mock runner
    mock_runner = MagicMock()
    mock_runner.run.return_value = mock_run()

    # Create an async factory that returns the mock runner
    async def mock_factory():
        return mock_runner

    # Call the function
    response = await run_rag_workflow_runner_with_status(mock_factory)

    # Verify response type
    assert isinstance(response, StreamingResponse)
    assert response.media_type == "text/event-stream"

    # Read the streaming content
    content = ""
    async for chunk in response.body_iterator:
        content += str(chunk)

    # Parse the SSE content
    lines = content.strip().split("\n")

    # Should have 4 data events (3 progress updates + 1 complete)
    data_lines = [line for line in lines if line.startswith("data: ")]
    assert len(data_lines) == 4

    # Check the progress data
    for i, data_line in enumerate(data_lines[:-1]):  # Exclude the last "complete" line
        json_str = data_line[6:]  # Remove "data: " prefix
        data = json.loads(json_str)

        expected_progress = progress_updates[i]
        assert data["total_document_count"] == expected_progress.total_document_count
        assert (
            data["total_document_completed_count"]
            == expected_progress.total_document_completed_count
        )
        assert (
            data["total_document_extracted_count"]
            == expected_progress.total_document_extracted_count
        )
        assert (
            data["total_document_chunked_count"]
            == expected_progress.total_document_chunked_count
        )
        assert (
            data["total_document_embedded_count"]
            == expected_progress.total_document_embedded_count
        )
        assert len(data["logs"]) == 1
        assert data["logs"][0]["message"] == "Processing documents..."
        assert data["logs"][0]["level"] == "info"

    # Check the final complete message
    assert data_lines[-1] == "data: complete"


@pytest.mark.parametrize("logs", [None, []])
async def test_run_rag_workflow_runner_with_status_no_logs(logs):
    """Test run_rag_workflow_runner_with_status with progress that has no logs"""

    # Create mock progress object with no logs
    progress_update = RagProgress(
        total_document_count=3,
        total_document_completed_count=2,
        total_document_extracted_count=3,
        total_document_chunked_count=2,
        total_document_embedded_count=2,
        logs=logs,  # No logs
    )

    # Create a simple async generator for the mock runner
    async def mock_run():
        yield progress_update

    # Create mock runner
    mock_runner = MagicMock()
    mock_runner.run.return_value = mock_run()

    # Create an async factory that returns the mock runner
    async def mock_factory():
        return mock_runner

    # Call the function
    response = await run_rag_workflow_runner_with_status(mock_factory)

    # Read the streaming content
    content = ""
    async for chunk in response.body_iterator:
        content += str(chunk)

    # Parse the SSE content
    lines = content.strip().split("\n")
    data_lines = [line for line in lines if line.startswith("data: ")]

    # Should have 2 data events (1 progress update + 1 complete)
    assert len(data_lines) == 2

    # Check the progress data
    json_str = data_lines[0][6:]  # Remove "data: " prefix
    data = json.loads(json_str)

    assert data["total_document_count"] == 3
    assert data["total_document_completed_count"] == 2
    assert data["total_document_extracted_count"] == 3
    assert data["total_document_chunked_count"] == 2
    assert data["total_document_embedded_count"] == 2
    assert data["logs"] == []  # Should be empty list when logs is None

    # Check the final complete message
    assert data_lines[-1] == "data: complete"


async def test_run_rag_workflow_runner_with_status_multiple_logs():
    """Test run_rag_workflow_runner_with_status with multiple log messages"""

    # Create mock progress object with multiple logs
    log_messages = [
        LogMessage(level="info", message="Starting extraction..."),
        LogMessage(level="warning", message="Some documents failed"),
        LogMessage(level="error", message="Critical error occurred"),
    ]

    progress_update = RagProgress(
        total_document_count=10,
        total_document_completed_count=8,
        total_document_extracted_count=9,
        total_document_chunked_count=8,
        total_document_embedded_count=8,
        logs=log_messages,
    )

    # Create a simple async generator for the mock runner
    async def mock_run():
        yield progress_update

    # Create mock runner
    mock_runner = MagicMock()
    mock_runner.run.return_value = mock_run()

    # Create an async factory that returns the mock runner
    async def mock_factory():
        return mock_runner

    # Call the function
    response = await run_rag_workflow_runner_with_status(mock_factory)

    # Read the streaming content
    content = ""
    async for chunk in response.body_iterator:
        content += str(chunk)

    # Parse the SSE content
    lines = content.strip().split("\n")
    data_lines = [line for line in lines if line.startswith("data: ")]

    # Should have 2 data events (1 progress update + 1 complete)
    assert len(data_lines) == 2

    # Check the progress data
    json_str = data_lines[0][6:]  # Remove "data: " prefix
    data = json.loads(json_str)

    assert data["total_document_count"] == 10
    assert data["total_document_completed_count"] == 8
    assert len(data["logs"]) == 3

    # Check log messages
    assert data["logs"][0]["level"] == "info"
    assert data["logs"][0]["message"] == "Starting extraction..."
    assert data["logs"][1]["level"] == "warning"
    assert data["logs"][1]["message"] == "Some documents failed"
    assert data["logs"][2]["level"] == "error"
    assert data["logs"][2]["message"] == "Critical error occurred"

    # Check the final complete message
    assert data_lines[-1] == "data: complete"


async def test_run_rag_workflow_runner_with_status_no_progress():
    """Test run_rag_workflow_runner_with_status when runner yields no progress updates"""

    # Create a simple async generator for the mock runner that yields nothing
    async def mock_run():
        if False:  # This ensures it's an async generator
            yield None

    # Create mock runner
    mock_runner = MagicMock()
    mock_runner.run.return_value = mock_run()

    # Create an async factory that returns the mock runner
    async def mock_factory():
        return mock_runner

    # Call the function
    response = await run_rag_workflow_runner_with_status(mock_factory)

    # Read the streaming content
    content = ""
    async for chunk in response.body_iterator:
        content += str(chunk)

    # Parse the SSE content
    lines = content.strip().split("\n")
    data_lines = [line for line in lines if line.startswith("data: ")]

    # Should have only 1 data event (complete message)
    assert len(data_lines) == 1
    assert data_lines[0] == "data: complete"


# Tests for RAG search endpoint


@pytest.fixture
def mock_rag_config_fts(
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()
    return rag_config


@pytest.fixture
def mock_rag_config_vector(
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_vector,
):
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_vector.id,
    )
    rag_config.save_to_file()
    return rag_config


@pytest.fixture
def mock_rag_config_hybrid(
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_hybrid,
):
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_hybrid.id,
    )
    rag_config.save_to_file()
    return rag_config


@pytest.mark.windows_ci
async def test_search_rag_config_success_fts(client, mock_project, mock_rag_config_fts):
    """Test successful tool call to RAG config search"""
    search_query = "test search query"
    mock_search_results = [
        {
            "document_id": "doc_001",
            "chunk_text": "This is a test document chunk containing the search query",
            "similarity": None,
        },
        {
            "document_id": "doc_002",
            "chunk_text": "Another test chunk with relevant content",
            "similarity": None,
        },
    ]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_server.document_api.tool_from_id") as mock_tool_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        # Mock vector store adapter
        mock_rag_tool = AsyncMock(spec=RagTool)
        mock_rag_tool.search.return_value = [
            SearchResult(
                chunk_idx=0,
                document_id=result["document_id"],
                chunk_text=result["chunk_text"],
                similarity=result["similarity"],
            )
            for result in mock_search_results
        ]
        mock_tool_from_id.return_value = mock_rag_tool

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_fts.id}/search",
            json={"query": search_query},
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "results" in result
    assert len(result["results"]) == 2
    assert result["results"][0]["document_id"] == "doc_001"
    assert (
        result["results"][0]["chunk_text"]
        == "This is a test document chunk containing the search query"
    )
    assert result["results"][0]["similarity"] is None
    assert result["results"][1]["document_id"] == "doc_002"

    # Verify search was called with correct parameters
    mock_rag_tool.search.assert_called_once_with(query=search_query)


@pytest.mark.windows_ci
async def test_search_rag_config_search_raises_error(
    client, mock_project, mock_rag_config_fts
):
    """When RagTool.search raises, the endpoint should surface a 500 with the error."""
    search_query = "failing query"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_server.document_api.tool_from_id") as mock_tool_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        mock_rag_tool = AsyncMock(spec=RagTool)
        mock_rag_tool.search.side_effect = Exception("boom")
        mock_tool_from_id.return_value = mock_rag_tool

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_fts.id}/search",
            json={"query": search_query},
        )

    assert response.status_code == 500, response.text
    payload = response.json()
    # Our API error schema uses 'message' for HTTPException details
    assert payload.get("message") == "Search failed: boom"
    mock_rag_tool.search.assert_called_once_with(query=search_query)


@pytest.mark.windows_ci
async def test_search_rag_config_success_hybrid(
    client, mock_project, mock_rag_config_hybrid
):
    """Test successful tool call to RAG config search"""
    search_query = "test search query"
    mock_search_results = [
        {
            "document_id": "doc_001",
            "chunk_text": "This is a test document chunk containing the search query",
            "similarity": None,
        },
        {
            "document_id": "doc_002",
            "chunk_text": "Another test chunk with relevant content",
            "similarity": None,
        },
    ]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_server.document_api.tool_from_id") as mock_tool_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        # Mock vector store adapter
        mock_rag_tool = AsyncMock(spec=RagTool)
        mock_rag_tool.search.return_value = [
            SearchResult(
                chunk_idx=0,
                document_id=result["document_id"],
                chunk_text=result["chunk_text"],
                similarity=result["similarity"],
            )
            for result in mock_search_results
        ]
        mock_tool_from_id.return_value = mock_rag_tool

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_hybrid.id}/search",
            json={"query": search_query},
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "results" in result
    assert len(result["results"]) == 2
    assert result["results"][0]["document_id"] == "doc_001"
    assert (
        result["results"][0]["chunk_text"]
        == "This is a test document chunk containing the search query"
    )
    assert result["results"][0]["similarity"] is None
    assert result["results"][1]["document_id"] == "doc_002"

    # Verify search was called with correct parameters
    mock_rag_tool.search.assert_called_once_with(query=search_query)


@pytest.mark.windows_ci
async def test_search_rag_config_success_vector(
    client, mock_project, mock_rag_config_vector
):
    """Test successful tool call to RAG config search"""
    search_query = "test search query"
    mock_search_results = [
        {
            "document_id": "doc_001",
            "chunk_text": "This is a test document chunk containing the search query",
            "similarity": None,
        },
        {
            "document_id": "doc_002",
            "chunk_text": "Another test chunk with relevant content",
            "similarity": None,
        },
    ]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_server.document_api.tool_from_id") as mock_tool_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        # Mock vector store adapter
        mock_rag_tool = AsyncMock(spec=RagTool)
        mock_rag_tool.search.return_value = [
            SearchResult(
                chunk_idx=0,
                document_id=result["document_id"],
                chunk_text=result["chunk_text"],
                similarity=result["similarity"],
            )
            for result in mock_search_results
        ]
        mock_tool_from_id.return_value = mock_rag_tool

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_vector.id}/search",
            json={"query": search_query},
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "results" in result
    assert len(result["results"]) == 2
    assert result["results"][0]["document_id"] == "doc_001"
    assert (
        result["results"][0]["chunk_text"]
        == "This is a test document chunk containing the search query"
    )
    assert result["results"][0]["similarity"] is None
    assert result["results"][1]["document_id"] == "doc_002"

    # Verify search was called with correct parameters
    mock_rag_tool.search.assert_called_once_with(query=search_query)


async def test_search_rag_config_not_found(client, mock_project):
    """Test search with non-existent RAG config"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/fake_id/search",
            json={"query": "test query"},
        )

    assert response.status_code == 404, response.text
    assert "RAG config not found" in response.json()["message"]


@pytest.mark.windows_ci
async def test_search_rag_config_archived(client, mock_project, mock_rag_config_fts):
    """Test search with archived RAG config"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        mock_rag_config_fts.is_archived = True
        mock_rag_config_fts.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_fts.id}/search",
            json={"query": "test query"},
        )

    assert response.status_code == 422, response.text
    assert "archived" in response.json()["message"]


@pytest.mark.windows_ci
async def test_search_rag_config_empty_query(client, mock_project, mock_rag_config_fts):
    """Test search with empty query"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_fts.id}/search",
            json={"query": ""},
        )

    # Should still work but return empty results
    assert response.status_code == 200, response.text
    result = response.json()
    assert "results" in result
    assert len(result["results"]) == 0


@pytest.mark.windows_ci
async def test_search_rag_config_no_results(client, mock_project, mock_rag_config_fts):
    """Test search that returns no results (should return empty list, not error)"""
    search_query = "nonexistent query that should return no results"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_server.document_api.tool_from_id") as mock_tool_from_id,
    ):
        mock_project_from_id.return_value = mock_project

        mock_rag_tool = AsyncMock(spec=RagTool)
        mock_rag_tool.search.return_value = []
        mock_tool_from_id.return_value = mock_rag_tool

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_fts.id}/search",
            json={"query": search_query},
        )

    # Should return 200 with empty results, not a 500 error
    assert response.status_code == 200, response.text
    result = response.json()
    assert "results" in result
    assert len(result["results"]) == 0
    assert result["results"] == []


@pytest.mark.windows_ci
async def test_search_rag_config_invalid_request_body(
    client, mock_project, mock_rag_config_fts
):
    """Test search with invalid request body"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_fts.id}/search",
            json={"invalid_field": "test"},
        )

    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    "filename,expected_content_type,expected_kind",
    [
        ("document.pdf", "application/pdf", "document"),
        ("document.txt", "text/plain", "document"),
        ("document.md", "text/markdown", "document"),
        ("document.html", "text/html", "document"),
        ("image.png", "image/png", "image"),
        ("image.jpeg", "image/jpeg", "image"),
        ("video.mp4", "video/mp4", "video"),
        ("video.mov", "video/quicktime", "video"),
        ("audio.mp3", "audio/mpeg", "audio"),
        ("audio.wav", "audio/wav", "audio"),
        ("audio.ogg", "audio/ogg", "audio"),
    ],
)
async def test_create_document_content_type_detection(
    client, mock_project, filename, expected_content_type, expected_kind
):
    project = mock_project
    test_content = b"test content"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch("kiln_ai.datamodel.extraction.Document.save_to_file") as mock_save,
    ):
        mock_project_from_id.return_value = project
        mock_save.return_value = None

        files = [("files", (filename, io.BytesIO(test_content), expected_content_type))]
        data = {"names": ["Test File"]}

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files, data=data
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result
    assert len(result["created_documents"]) == 1
    assert len(result["failed_files"]) == 0
    doc = result["created_documents"][0]
    assert doc["name"] == "Test File"
    assert doc["kind"] == expected_kind
    assert doc["original_file"]["filename"] == filename
    assert doc["original_file"]["mime_type"] == expected_content_type
    assert doc["original_file"]["size"] == len(test_content)


async def test_create_documents_bulk_success(client, mock_project):
    """Test successful bulk upload of multiple documents"""
    project = mock_project
    test_content_1 = b"test file content 1"
    test_content_2 = b"test file content 2"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", ("test1.txt", io.BytesIO(test_content_1), "text/plain")),
            ("files", ("test2.txt", io.BytesIO(test_content_2), "text/plain")),
        ]
        data = {"names": ["Custom Name 1", "Custom Name 2"]}

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files, data=data
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result
    assert len(result["created_documents"]) == 2
    assert len(result["failed_files"]) == 0

    # Check first document
    assert result["created_documents"][0]["name"] == "Custom Name 1"
    assert result["created_documents"][0]["kind"] == "document"
    assert result["created_documents"][0]["original_file"]["filename"] == "test1.txt"
    assert result["created_documents"][0]["original_file"]["mime_type"] == "text/plain"
    assert result["created_documents"][0]["original_file"]["size"] == len(
        test_content_1
    )

    # Check second document
    assert result["created_documents"][1]["name"] == "Custom Name 2"
    assert result["created_documents"][1]["kind"] == "document"
    assert result["created_documents"][1]["original_file"]["filename"] == "test2.txt"
    assert result["created_documents"][1]["original_file"]["mime_type"] == "text/plain"
    assert result["created_documents"][1]["original_file"]["size"] == len(
        test_content_2
    )


async def test_create_documents_bulk_without_names(client, mock_project):
    """Test bulk upload without providing custom names (should use filenames)"""
    project = mock_project
    test_content_1 = b"test file content 1"
    test_content_2 = b"test file content 2"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", ("test1.txt", io.BytesIO(test_content_1), "text/plain")),
            ("files", ("test2.txt", io.BytesIO(test_content_2), "text/plain")),
        ]

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result
    assert len(result["created_documents"]) == 2
    assert len(result["failed_files"]) == 0

    # Should use filenames as names (with dots converted to underscores)
    assert result["created_documents"][0]["name"] == "test1 txt"
    assert result["created_documents"][1]["name"] == "test2 txt"

    # Should have dots converted to spaces
    assert result["created_documents"][0]["friendly_name"] == "test1.txt"
    assert result["created_documents"][1]["friendly_name"] == "test2.txt"


async def test_create_documents_bulk_mixed_file_types(
    client, mock_project, mock_file_factory
):
    """Test bulk upload with mixed valid file types"""
    project = mock_project
    test_text_content = b"test text content"
    test_image_file = mock_file_factory(MockFileFactoryMimeType.JPEG)
    test_image_content = Path(test_image_file).read_bytes()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", ("document.txt", io.BytesIO(test_text_content), "text/plain")),
            ("files", ("image.jpg", io.BytesIO(test_image_content), "image/jpeg")),
        ]

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result
    assert len(result["created_documents"]) == 2
    assert len(result["failed_files"]) == 0

    # Check document types
    assert result["created_documents"][0]["kind"] == "document"
    assert result["created_documents"][1]["kind"] == "image"


async def test_create_documents_bulk_some_invalid_files(client, mock_project):
    """Test bulk upload where some files are invalid (should skip invalid, process valid)"""
    project = mock_project
    test_content_valid = b"valid test content"
    test_content_invalid = b"invalid test content"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", ("valid.txt", io.BytesIO(test_content_valid), "text/plain")),
            (
                "files",
                (
                    "invalid.xyz",
                    io.BytesIO(test_content_invalid),
                    "application/octet-stream",
                ),
            ),
            (
                "files",
                ("unsupported.csv", io.BytesIO(test_content_invalid), "text/csv"),
            ),
        ]

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result

    # Should only have the valid file
    assert len(result["created_documents"]) == 1
    assert len(result["failed_files"]) == 2  # Two invalid files
    assert result["created_documents"][0]["name"] == "valid txt"
    assert result["created_documents"][0]["friendly_name"] == "valid.txt"
    assert result["created_documents"][0]["kind"] == "document"


async def test_create_documents_bulk_no_files(client, mock_project):
    """Test bulk upload with no files provided"""
    project = mock_project

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = project

        response = client.post(f"/api/projects/{project.id}/documents/bulk")

    assert response.status_code == 422, response.text
    assert "At least one file must be provided" in response.json()["message"]


async def test_create_documents_bulk_all_invalid_files(client, mock_project):
    """Test bulk upload where all files are invalid"""
    project = mock_project
    test_content = b"test content"

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = project

        files = [
            (
                "files",
                ("invalid1.xyz", io.BytesIO(test_content), "application/octet-stream"),
            ),
            (
                "files",
                ("invalid2.abc", io.BytesIO(test_content), "application/octet-stream"),
            ),
        ]

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files
        )

    assert response.status_code == 422, response.text
    result = response.json()
    assert "No files could be processed successfully" in result["message"]["error"]
    assert "failed_files" in result["message"]
    assert len(result["message"]["failed_files"]) == 2


async def test_create_documents_bulk_mismatched_names_count(client, mock_project):
    """Test bulk upload with mismatched number of names and files"""
    project = mock_project
    test_content = b"test content"

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = project

        files = [
            ("files", ("test1.txt", io.BytesIO(test_content), "text/plain")),
            ("files", ("test2.txt", io.BytesIO(test_content), "text/plain")),
        ]
        data = {
            "names": ["Only One Name"]  # Only one name for two files
        }

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files, data=data
        )

    assert response.status_code == 422, response.text
    assert "Number of names must match number of files" in response.json()["message"]


async def test_create_documents_bulk_duplicate_filenames(client, mock_project):
    """Test bulk upload with files that have the same filename"""
    project = mock_project
    test_content_1 = b"test content 1"
    test_content_2 = b"test content 2"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", ("duplicate.txt", io.BytesIO(test_content_1), "text/plain")),
            ("files", ("duplicate.txt", io.BytesIO(test_content_2), "text/plain")),
        ]

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result

    # Both files should be processed (they have different content)
    assert len(result["created_documents"]) == 2
    assert len(result["failed_files"]) == 0
    assert result["created_documents"][0]["name"] == "duplicate txt"
    assert result["created_documents"][1]["name"] == "duplicate txt"
    assert result["created_documents"][0]["friendly_name"] == "duplicate.txt"
    assert result["created_documents"][1]["friendly_name"] == "duplicate.txt"


@pytest.mark.windows_ci
@pytest.mark.parametrize(
    "missing_sub_config_type,error_message",
    [
        ("extractor_config", "The RAG config refers to extractor config "),
        ("chunker_config", "The RAG config refers to chunker config "),
        ("embedding_config", "The RAG config refers to embedding config "),
        ("vector_store_config", "The RAG config refers to vector store config "),
    ],
)
async def test_build_rag_workflow_runner_sub_configs_not_found(
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
    missing_sub_config_type,
    error_message,
):
    """Test build_rag_workflow_runner when sub configs are not found"""
    # Create a rag config
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    with (
        patch(
            "kiln_ai.datamodel.rag.RagConfig.from_id_and_parent_path"
        ) as mock_rag_from_id,
        patch(
            "kiln_ai.datamodel.extraction.ExtractorConfig.from_id_and_parent_path"
        ) as mock_extractor_from_id,
        patch(
            "kiln_ai.datamodel.chunk.ChunkerConfig.from_id_and_parent_path"
        ) as mock_chunker_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_embedding_from_id,
        patch(
            "kiln_ai.datamodel.vector_store.VectorStoreConfig.from_id_and_parent_path"
        ) as mock_vector_store_from_id,
    ):
        mock_rag_from_id.return_value = rag_config

        mock_extractor_from_id.return_value = (
            None
            if missing_sub_config_type == "extractor_config"
            else mock_extractor_config
        )
        mock_chunker_from_id.return_value = (
            None if missing_sub_config_type == "chunker_config" else mock_chunker_config
        )
        mock_embedding_from_id.return_value = (
            None
            if missing_sub_config_type == "embedding_config"
            else mock_embedding_config
        )
        mock_vector_store_from_id.return_value = (
            None
            if missing_sub_config_type == "vector_store_config"
            else mock_vector_store_config_fts
        )

        with pytest.raises(HTTPException) as exc_info:
            await build_rag_workflow_runner(mock_project, str(rag_config.id))

        assert exc_info.value.status_code == 404
        assert error_message in exc_info.value.detail


@pytest.mark.windows_ci
async def test_build_rag_workflow_runner_success_with_progress(
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Test build_rag_workflow_runner success path including progress computation"""
    # Create a rag config
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    mock_progress = RagProgress(
        total_document_count=5,
        total_document_completed_count=2,
        total_document_extracted_count=3,
        total_document_chunked_count=2,
        total_document_embedded_count=1,
    )

    with (
        patch(
            "kiln_ai.datamodel.rag.RagConfig.from_id_and_parent_path"
        ) as mock_rag_from_id,
        patch(
            "kiln_ai.datamodel.extraction.ExtractorConfig.from_id_and_parent_path"
        ) as mock_extractor_from_id,
        patch(
            "kiln_ai.datamodel.chunk.ChunkerConfig.from_id_and_parent_path"
        ) as mock_chunker_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_embedding_from_id,
        patch(
            "kiln_ai.datamodel.vector_store.VectorStoreConfig.from_id_and_parent_path"
        ) as mock_vector_store_from_id,
        patch(
            "kiln_server.document_api.compute_current_progress_for_rag_config"
        ) as mock_compute_progress,
        patch("kiln_server.document_api.RagWorkflowRunner") as mock_runner_class,
    ):
        mock_rag_from_id.return_value = rag_config
        mock_extractor_from_id.return_value = mock_extractor_config
        mock_chunker_from_id.return_value = mock_chunker_config
        mock_embedding_from_id.return_value = mock_embedding_config
        mock_vector_store_from_id.return_value = mock_vector_store_config_fts
        mock_compute_progress.return_value = mock_progress

        mock_runner = MagicMock()
        mock_runner_class.return_value = mock_runner

        result = await build_rag_workflow_runner(mock_project, str(rag_config.id))

        assert result == mock_runner
        mock_compute_progress.assert_called_once_with(mock_project, rag_config)
        mock_runner_class.assert_called_once()


@pytest.mark.windows_ci
async def test_build_rag_workflow_runner_ollama_extractor_concurrency_is_one(
    mock_project,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Ensure extractor concurrency is 1 when provider is ollama."""
    # Create an extractor config that uses the ollama provider
    extractor_config_ollama = ExtractorConfig(
        parent=mock_project,
        name="Ollama Extractor",
        description="Extractor using ollama",
        output_format=OutputFormat.TEXT,
        passthrough_mimetypes=[OutputFormat.TEXT],
        extractor_type=ExtractorType.LITELLM,
        model_provider_name=ModelProviderName.ollama,
        model_name="llama3",
        properties={
            "extractor_type": ExtractorType.LITELLM,
            "prompt_document": "prompt",
            "prompt_video": "prompt",
            "prompt_audio": "prompt",
            "prompt_image": "prompt",
        },
    )
    extractor_config_ollama.save_to_file()

    # Create a rag config referencing the ollama extractor
    rag_config = RagConfig(
        parent=mock_project,
        name="RAG with Ollama",
        description="Test RAG with ollama extractor",
        tool_name="test_search_tool",
        tool_description="A test search tool",
        extractor_config_id=extractor_config_ollama.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    with (
        patch(
            "kiln_ai.datamodel.rag.RagConfig.from_id_and_parent_path"
        ) as mock_rag_from_id,
        patch(
            "kiln_ai.datamodel.extraction.ExtractorConfig.from_id_and_parent_path"
        ) as mock_extractor_from_id,
        patch(
            "kiln_ai.datamodel.chunk.ChunkerConfig.from_id_and_parent_path"
        ) as mock_chunker_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_embedding_from_id,
        patch(
            "kiln_ai.datamodel.vector_store.VectorStoreConfig.from_id_and_parent_path"
        ) as mock_vector_store_from_id,
        patch(
            "kiln_server.document_api.RagExtractionStepRunner.__init__",
            autospec=True,
        ) as mock_extract_runner_init,
        patch("kiln_server.document_api.RagWorkflowRunner") as mock_runner_class,
        patch(
            "kiln_server.document_api.compute_current_progress_for_rag_config",
            return_value=RagProgress(
                total_document_count=0,
                total_document_completed_count=0,
                total_document_extracted_count=0,
                total_document_chunked_count=0,
                total_document_embedded_count=0,
            ),
        ),
    ):
        mock_rag_from_id.return_value = rag_config
        mock_extractor_from_id.return_value = extractor_config_ollama
        mock_chunker_from_id.return_value = mock_chunker_config
        mock_embedding_from_id.return_value = mock_embedding_config
        mock_vector_store_from_id.return_value = mock_vector_store_config_fts

        # Ensure __init__ behaves like a normal constructor
        mock_extract_runner_init.return_value = None

        mock_runner = MagicMock()
        mock_runner_class.return_value = mock_runner

        result = await build_rag_workflow_runner(mock_project, str(rag_config.id))

        assert result == mock_runner
        # Validate that the extraction step is constructed with concurrency=1
        assert mock_extract_runner_init.call_count == 1
        # __init__ is autospecced; args: (self, project, extractor_config, ...)
        _, _args, kwargs = mock_extract_runner_init.mock_calls[0]
        assert kwargs.get("concurrency") == 1


@pytest.mark.windows_ci
async def test_build_rag_workflow_runner_threads_save_context(
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    """Verify save_context is passed to the three file-writing step runners
    but NOT to the indexing step runner."""
    rag_config = RagConfig(
        parent=mock_project,
        name="Test RAG Config",
        description="Test RAG Config description",
        tool_name="test_search_tool",
        tool_description="A test search tool for document retrieval",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
    )
    rag_config.save_to_file()

    @asynccontextmanager
    async def fake_ctx():
        yield

    def factory():
        return fake_ctx()

    with (
        patch(
            "kiln_ai.datamodel.rag.RagConfig.from_id_and_parent_path"
        ) as mock_rag_from_id,
        patch(
            "kiln_ai.datamodel.extraction.ExtractorConfig.from_id_and_parent_path"
        ) as mock_extractor_from_id,
        patch(
            "kiln_ai.datamodel.chunk.ChunkerConfig.from_id_and_parent_path"
        ) as mock_chunker_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_embedding_from_id,
        patch(
            "kiln_ai.datamodel.vector_store.VectorStoreConfig.from_id_and_parent_path"
        ) as mock_vector_store_from_id,
        patch(
            "kiln_server.document_api.compute_current_progress_for_rag_config"
        ) as mock_compute_progress,
        patch("kiln_server.document_api.RagWorkflowRunner") as mock_runner_class,
    ):
        mock_rag_from_id.return_value = rag_config
        mock_extractor_from_id.return_value = mock_extractor_config
        mock_chunker_from_id.return_value = mock_chunker_config
        mock_embedding_from_id.return_value = mock_embedding_config
        mock_vector_store_from_id.return_value = mock_vector_store_config_fts
        mock_compute_progress.return_value = RagProgress(
            total_document_count=0,
            total_document_completed_count=0,
            total_document_extracted_count=0,
            total_document_chunked_count=0,
            total_document_embedded_count=0,
        )
        mock_runner_class.return_value = MagicMock()

        await build_rag_workflow_runner(
            mock_project, str(rag_config.id), save_context=factory
        )

        # Inspect the step_runners passed into RagWorkflowRunnerConfiguration
        assert mock_runner_class.call_count == 1
        _args, _kwargs = mock_runner_class.call_args
        config = _args[1]
        step_runners = config.step_runners

        # First three (extraction, chunking, embedding) get the save_context.
        assert step_runners[0]._save_context is factory
        assert step_runners[1]._save_context is factory
        assert step_runners[2]._save_context is factory
        # Indexing step runner does not use save_context at all.
        assert not hasattr(step_runners[3], "_save_context")


def test_patch_document_success_name_only(client, mock_project, mock_document):
    """Test PATCH document endpoint with name only"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"name_override": "Updated Document Name"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["friendly_name"] == "Updated Document Name"
        assert (
            data["description"] == mock_document["document"].description
        )  # Should remain unchanged
        assert data["tags"] == mock_document["document"].tags  # Should remain unchanged


def test_patch_document_success_description_only(client, mock_project, mock_document):
    """Test PATCH document endpoint with description only"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"description": "Updated description"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == mock_document["document"].name  # Should remain unchanged
        assert data["description"] == "Updated description"
        assert data["tags"] == mock_document["document"].tags  # Should remain unchanged


def test_patch_document_success_tags_only(client, mock_project, mock_document):
    """Test PATCH document endpoint with tags only"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        new_tags = ["tag1", "tag2", "tag3"]
        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"tags": new_tags},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == mock_document["document"].name  # Should remain unchanged
        assert (
            data["description"] == mock_document["document"].description
        )  # Should remain unchanged
        assert data["tags"] == new_tags


def test_patch_document_success_all_fields(client, mock_project, mock_document):
    """Test PATCH document endpoint with all fields"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        new_name = "Completely New Name"
        new_description = "Completely new description"
        new_tags = ["new_tag1", "new_tag2"]

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={
                "name_override": new_name,
                "description": new_description,
                "tags": new_tags,
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["friendly_name"] == new_name
        assert data["description"] == new_description
        assert data["tags"] == new_tags


def test_patch_document_not_found(client, mock_project):
    """Test PATCH document endpoint with non-existent document"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/nonexistent_id",
            json={"name_override": "Updated Name"},
        )

        assert response.status_code == 404
        data = response.json()
        assert "Document not found" in data["message"]


def test_patch_document_no_fields_provided(client, mock_project, mock_document):
    """Test PATCH document endpoint with no fields provided"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={},
        )

        assert response.status_code == 422
        data = response.json()
        assert "At least one field must be provided" in data["message"]


def test_patch_document_invalid_tags_empty_string(client, mock_project, mock_document):
    """Test PATCH document endpoint with empty string tag"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"tags": ["valid_tag", ""]},
        )

        assert response.status_code == 422
        data = response.json()
        assert "Tags cannot be empty strings" in data["message"]


def test_patch_document_name_revert_to_original_name(
    client, mock_project, mock_document
):
    """Test PATCH document endpoint with name revert to original name"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        original_name = mock_document["document"].original_file.filename

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"name_override": "modified name"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["friendly_name"] == "modified name"

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"name_override": ""},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["friendly_name"] == original_name


def test_patch_document_invalid_tags_with_spaces(client, mock_project, mock_document):
    """Test PATCH document endpoint with tag containing spaces"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"tags": ["valid_tag", "invalid tag"]},
        )

        assert response.status_code == 422
        data = response.json()
        assert "Tags cannot contain spaces" in data["message"]


def test_patch_document_invalid_name_too_long(client, mock_project, mock_document):
    """Test PATCH document endpoint with name too long"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        long_name = "x" * 121  # Exceeds 120 character limit
        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"name": long_name},
        )

        assert response.status_code == 422


def test_patch_document_invalid_name_empty(client, mock_project, mock_document):
    """Test PATCH document endpoint with empty name"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"name": ""},
        )

        assert response.status_code == 422


def test_patch_document_invalid_name_forbidden_chars(
    client, mock_project, mock_document
):
    """Test PATCH document endpoint with forbidden characters in name"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"name": "invalid/name"},
        )

        assert response.status_code == 422


def test_patch_document_partial_update_preserves_other_fields(
    client, mock_project, mock_document
):
    """Test that partial updates don't affect other fields"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        # First update just the name
        response1 = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"name_override": "Updated Name Only"},
        )
        assert response1.status_code == 200

        # Then update just the description
        response2 = client.patch(
            f"/api/projects/{mock_project.id}/documents/{mock_document['document'].id}",
            json={"description": "Updated Description Only"},
        )
        assert response2.status_code == 200

        data = response2.json()
        assert (
            data["friendly_name"] == "Updated Name Only"
        )  # Should be preserved from first update
        assert data["description"] == "Updated Description Only"  # Should be updated
        assert data["tags"] == mock_document["document"].tags  # Should remain original


@pytest.mark.parametrize(
    "invalid_data",
    [
        # Missing tool_name
        (
            {
                "name": "Missing Tool Name",
                "tool_description": "Has description but no name",
                "extractor_config_id": "test_extractor",
                "chunker_config_id": "test_chunker",
                "embedding_config_id": "test_embedding",
                "vector_store_config_id": "test_vector_store",
            },
        ),
        # Missing tool_description
        (
            {
                "name": "Missing Tool Description",
                "tool_name": "Has name but no description",
                "extractor_config_id": "test_extractor",
                "chunker_config_id": "test_chunker",
                "embedding_config_id": "test_embedding",
                "vector_store_config_id": "test_vector_store",
            },
        ),
        # Both missing
        (
            {
                "name": "Missing Both Tool Fields",
                "extractor_config_id": "test_extractor",
                "chunker_config_id": "test_chunker",
                "embedding_config_id": "test_embedding",
                "vector_store_config_id": "test_vector_store",
            },
        ),
        # Empty tool_name
        (
            {
                "name": "Empty Tool Name",
                "tool_name": "",
                "tool_description": "Has description but no name",
            },
        ),
        # Empty tool_description
        (
            {
                "name": "Empty Tool Description",
                "tool_name": "Has name but no description",
                "tool_description": "",
            },
        ),
    ],
)
async def test_create_rag_config_invalid_tool_fields(
    client,
    mock_project,
    invalid_data,
):
    """Test that creating RAG config with invalid tool fields returns appropriate errors."""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json=invalid_data,
        )

    assert response.status_code == 422
    error_detail = response.json()
    assert "error_messages" in error_detail


@pytest.mark.parametrize(
    "tags",
    [
        [],
        ["tag1"],
        ["tag1", "tag2"],
        ["tag1", "tag2", "tag3"],
    ],
)
async def test_create_documents_bulk_with_tags_success(client, mock_project, tags):
    """Test successful bulk upload with various tag combinations"""
    project = mock_project
    test_content_1 = b"test file content 1"
    test_content_2 = b"test file content 2"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", ("test1.txt", io.BytesIO(test_content_1), "text/plain")),
            ("files", ("test2.txt", io.BytesIO(test_content_2), "text/plain")),
        ]
        data = {"names": ["Custom Name 1", "Custom Name 2"]}

        # Add tags to the data
        for tag in tags:
            data.setdefault("tags", []).append(tag)

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files, data=data
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result
    assert len(result["created_documents"]) == 2
    assert len(result["failed_files"]) == 0

    # Check that both documents have all the tags
    for doc in result["created_documents"]:
        assert "tags" in doc
        assert doc["tags"] == tags
        assert len(doc["tags"]) == len(tags)
        assert sorted(tags) == sorted(doc["tags"])


@pytest.mark.parametrize(
    "invalid_tags",
    [
        ["tag with spaces"],
        ["tag with spaces", "valid_tag"],
        ["", "valid_tag"],
        ["   ", "valid_tag"],
    ],
)
async def test_create_documents_bulk_with_invalid_tags_failure(
    client, mock_project, invalid_tags
):
    """Test bulk upload failure due to invalid tags (spaces, empty strings)"""
    project = mock_project
    test_content = b"test file content"

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", ("test.txt", io.BytesIO(test_content), "text/plain")),
        ]
        data = {"names": ["Custom Name"]}

        # Add invalid tags to the data
        for tag in invalid_tags:
            data.setdefault("tags", []).append(tag)

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files, data=data
        )

    # Should return 422 for invalid tags
    assert response.status_code == 422, response.text
    result = response.json()
    assert "message" in result
    assert "failed_files" in result["message"]
    assert len(result["message"]["failed_files"]) == 1
    assert (
        "Tags cannot contain spaces" in result["message"]["failed_files"][0]
        or "Tags cannot be empty strings" in result["message"]["failed_files"][0]
    )


async def test_create_documents_bulk_long_filename_truncation(client, mock_project):
    """Test bulk upload with long filenames that should be truncated to MAX_FILENAME_LENGTH"""
    project = mock_project
    test_content = b"test file content"

    # Create a filename longer than MAX_FILENAME_LENGTH (120 chars)
    long_filename = "a" * 130 + ".txt"  # 134 characters total
    expected_truncated_name = "a" * 120  # Should be truncated to exactly 120 chars

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", (long_filename, io.BytesIO(test_content), "text/plain")),
        ]
        # Don't provide custom names, so it should use the filename and truncate it
        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result
    assert len(result["created_documents"]) == 1
    assert len(result["failed_files"]) == 0

    # Check that the document name was truncated
    created_doc = result["created_documents"][0]
    assert created_doc["name"] == expected_truncated_name
    assert len(created_doc["name"]) == 120  # MAX_FILENAME_LENGTH
    assert created_doc["kind"] == "document"
    assert (
        created_doc["original_file"]["filename"] == long_filename
    )  # Original filename preserved in metadata


async def test_create_documents_bulk_custom_name_truncation(client, mock_project):
    """Test bulk upload with custom long names that should be truncated"""
    project = mock_project
    test_content = b"test file content"

    # Create a custom name longer than MAX_FILENAME_LENGTH
    long_custom_name = "a" * 130  # 130 characters
    expected_truncated_name = "a" * 120  # Should be truncated to exactly 120 chars

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
    ):
        mock_project_from_id.return_value = project

        files = [
            ("files", ("test.txt", io.BytesIO(test_content), "text/plain")),
        ]
        data = {"names": [long_custom_name]}

        response = client.post(
            f"/api/projects/{project.id}/documents/bulk", files=files, data=data
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert "created_documents" in result
    assert "failed_files" in result
    assert len(result["created_documents"]) == 1
    assert len(result["failed_files"]) == 0

    # Check that the custom name was truncated
    created_doc = result["created_documents"][0]
    assert created_doc["name"] == expected_truncated_name
    assert len(created_doc["name"]) == 120  # MAX_FILENAME_LENGTH
    assert created_doc["kind"] == "document"


async def test_delete_extraction_extractor_config_not_found(
    client, mock_project, mock_document
):
    """Deletion of extraction should succeed if its extractor config is gone"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.extractor_adapter_from_type"
        ) as mock_extractor_factory,
        patch("kiln_server.document_api.logger") as mock_logger,
    ):
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]
        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id="nonexistent-id",
            output=KilnAttachmentModel.from_data("hello", "text/plain"),
        )
        extraction.save_to_file()

        url = f"/api/projects/{mock_project.id}/documents/{document.id}/extractions/{extraction.id}"
        response = client.delete(url)

        assert response.status_code == 200, response.text
        assert response.json() == {
            "message": f"Extraction removed. ID: {extraction.id}"
        }
        assert Extraction.from_id_and_parent_path(extraction.id, document.path) is None
        mock_extractor_factory.assert_not_called()
        mock_logger.warning.assert_called_once()

        assert client.delete(url).status_code == 404


@pytest.mark.parametrize(
    "failing_step",
    [
        "kiln_server.document_api.ExtractorConfig.from_id_and_parent_path",
        "kiln_server.document_api.extractor_adapter_from_type",
    ],
)
async def test_delete_extraction_cache_clear_setup_fails(
    client, mock_project, mock_document, mock_extractor_config, failing_step
):
    """Deletion of extraction should not fail if the extractor config cannot be loaded or the adapter cannot be built"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(failing_step, side_effect=ValueError("Cache clear setup failed")),
        patch("kiln_server.document_api.logger") as mock_logger,
    ):
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]
        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data("hello", "text/plain"),
        )
        extraction.save_to_file()

        response = client.delete(
            f"/api/projects/{mock_project.id}/documents/{document.id}/extractions/{extraction.id}",
        )

        assert response.status_code == 200, response.text
        assert Extraction.from_id_and_parent_path(extraction.id, document.path) is None
        mock_logger.warning.assert_called_once()


async def test_delete_extraction_success(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test DELETE extraction endpoint success"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.extractor_adapter_from_type"
        ) as mock_extractor_factory,
    ):
        mock_project_from_id.return_value = mock_project

        mock_extractor = MagicMock()
        mock_extractor.clear_cache_for_file_path = AsyncMock()
        mock_extractor_factory.return_value = mock_extractor

        # Create an extraction on disk so the DELETE endpoint can find it
        document = mock_document["document"]
        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data("hello", "text/plain"),
        )
        extraction.save_to_file()

        response = client.delete(
            f"/api/projects/{mock_project.id}/documents/{document.id}/extractions/{extraction.id}",
        )

        assert response.status_code == 200

        # Assert cache clear called with resolved attachment path
        document = mock_document["document"]
        expected_path = document.original_file.attachment.resolve_path(
            document.path.parent
        )
        mock_extractor.clear_cache_for_file_path.assert_awaited_once_with(expected_path)


async def test_delete_extraction_failed_to_clear_cache(
    client, mock_project, mock_document, mock_extractor_config
):
    """Deletion of extraction should not fail if failed to clear cache"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.extractor_adapter_from_type"
        ) as mock_extractor_factory,
        patch("kiln_server.document_api.logger") as mock_logger,
    ):
        mock_project_from_id.return_value = mock_project

        mock_extractor = MagicMock()
        mock_extractor.clear_cache_for_file_path = AsyncMock(
            side_effect=Exception("Deleting cache for file path failed"),
        )
        mock_extractor_factory.return_value = mock_extractor

        # Create an extraction on disk so the DELETE endpoint can find it
        document = mock_document["document"]
        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data("hello", "text/plain"),
        )
        extraction.save_to_file()

        response = client.delete(
            f"/api/projects/{mock_project.id}/documents/{document.id}/extractions/{extraction.id}",
        )

        assert response.status_code == 200

        mock_logger.warning.assert_called_once()
        warning_args, _ = mock_logger.warning.call_args
        assert (
            warning_args[0]
            == "Failed to clear extractor cache for document %s (extraction %s): %s"
        )


async def test_get_extractions_for_extractor_config_success(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test GET extractions for extractor config endpoint"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]

        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data(
                "test extraction output", "text/plain"
            ),
        )
        extraction.save_to_file()

        response = client.get(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/extractions"
        )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, dict)
        assert str(document.id) in data
        assert len(data[str(document.id)]) == 1
        assert data[str(document.id)][0]["output_content"] == "test extraction output"


async def test_get_extractions_for_extractor_config_not_found(client, mock_project):
    """Test GET extractions for extractor config endpoint when config not found"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.get(
            f"/api/projects/{mock_project.id}/extractor_configs/non-existent-id/extractions"
        )

        assert response.status_code == 404
        assert "Extractor config not found" in response.json()["message"]


@pytest.mark.asyncio
async def test_run_extractor_config_no_documents_to_extract(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test run_extractor_config when all documents already have extractions"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.run_extractor_runner_with_status"
        ) as mock_run_extractor,
        patch(
            "kiln_server.document_api.shared_async_lock_manager.acquire"
        ) as mock_lock,
    ):
        mock_project_from_id.return_value = mock_project
        mock_run_extractor.return_value = StreamingResponse(
            content=iter([b"data: complete\n\n"]), media_type="text/event-stream"
        )
        mock_lock.return_value.__aenter__ = AsyncMock()
        mock_lock.return_value.__aexit__ = AsyncMock()

        document = mock_document["document"]

        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data(
                "test extraction output", "text/plain"
            ),
        )
        extraction.save_to_file()

        response = client.get(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/run_extractor_config"
        )

        assert response.status_code == 200
        mock_run_extractor.assert_called_once()
        call_args = mock_run_extractor.call_args[0]
        extractor_runner = call_args[0]
        assert len(extractor_runner.documents) == 0


async def test_run_extractor_config_no_tags(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test run_extractor_config with no tags parameter"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.run_extractor_runner_with_status"
        ) as mock_run_extractor,
        patch(
            "kiln_server.document_api.shared_async_lock_manager.acquire"
        ) as mock_lock,
        patch(
            "kiln_server.document_api.get_documents_filtered"
        ) as mock_get_documents_filtered,
    ):
        mock_project_from_id.return_value = mock_project
        mock_run_extractor.return_value = StreamingResponse(
            content=iter([b"data: complete\n\n"]), media_type="text/event-stream"
        )
        mock_lock.return_value.__aenter__ = AsyncMock()
        mock_lock.return_value.__aexit__ = AsyncMock()

        document = mock_document["document"]
        mock_get_documents_filtered.return_value = [document]

        response = client.get(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/run_extractor_config"
        )

        assert response.status_code == 200
        mock_get_documents_filtered.assert_called_once_with(
            mock_project,
            exclude_extracted_by_extractor_config_id=mock_extractor_config.id,
            target_tags=None,
            target_document_ids=None,
        )
        mock_run_extractor.assert_called_once()
        call_args = mock_run_extractor.call_args[0]
        extractor_runner = call_args[0]
        assert len(extractor_runner.documents) == 1
        assert extractor_runner.documents[0].id == document.id


async def test_run_extractor_config_with_tags(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test run_extractor_config with tags filtering"""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.run_extractor_runner_with_status"
        ) as mock_run_extractor,
        patch(
            "kiln_server.document_api.shared_async_lock_manager.acquire"
        ) as mock_lock,
        patch(
            "kiln_server.document_api.get_documents_filtered"
        ) as mock_get_documents_filtered,
    ):
        mock_project_from_id.return_value = mock_project
        mock_run_extractor.return_value = StreamingResponse(
            content=iter([b"data: complete\n\n"]), media_type="text/event-stream"
        )
        mock_lock.return_value.__aenter__ = AsyncMock()
        mock_lock.return_value.__aexit__ = AsyncMock()

        document = mock_document["document"]
        mock_get_documents_filtered.return_value = [document]

        response = client.get(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/run_extractor_config",
            params={"tags": "python,ml,backend"},
        )

        assert response.status_code == 200
        mock_get_documents_filtered.assert_called_once_with(
            mock_project,
            exclude_extracted_by_extractor_config_id=mock_extractor_config.id,
            target_tags=["python", "ml", "backend"],
            target_document_ids=None,
        )
        mock_run_extractor.assert_called_once()
        call_args = mock_run_extractor.call_args[0]
        extractor_runner = call_args[0]
        assert len(extractor_runner.documents) == 1
        assert extractor_runner.documents[0].id == document.id


async def test_run_extractor_config_with_document_ids(
    client, mock_project, mock_document, mock_extractor_config
):
    """run_extractor_config forwards a document_ids allow-list (used to scope a
    run to specific docs without tagging them)."""
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.run_extractor_runner_with_status"
        ) as mock_run_extractor,
        patch(
            "kiln_server.document_api.shared_async_lock_manager.acquire"
        ) as mock_lock,
        patch(
            "kiln_server.document_api.get_documents_filtered"
        ) as mock_get_documents_filtered,
    ):
        mock_project_from_id.return_value = mock_project
        mock_run_extractor.return_value = StreamingResponse(
            content=iter([b"data: complete\n\n"]), media_type="text/event-stream"
        )
        mock_lock.return_value.__aenter__ = AsyncMock()
        mock_lock.return_value.__aexit__ = AsyncMock()

        document = mock_document["document"]
        mock_get_documents_filtered.return_value = [document]

        response = client.get(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/run_extractor_config",
            params={"document_ids": "doc-a, doc-b ,doc-c"},
        )

        assert response.status_code == 200
        mock_get_documents_filtered.assert_called_once_with(
            mock_project,
            exclude_extracted_by_extractor_config_id=mock_extractor_config.id,
            target_tags=None,
            target_document_ids=["doc-a", "doc-b", "doc-c"],
        )


async def test_ephemeral_split_document_success_with_chunks(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test ephemeral_split_document with valid chunk_size"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]

        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data(
                "This is a test extraction output that will be split into chunks. "
                * 50,
                "text/plain",
            ),
        )
        extraction.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/documents/{document.id}/ephemeral_split",
            json={
                "chunk_size": 20,
                "chunk_overlap": 5,
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert "chunks" in data
        assert len(data["chunks"]) > 1


@pytest.mark.asyncio
async def test_ephemeral_split_document_no_chunk_size(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test ephemeral_split_document with null chunk_size returns single chunk"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]
        test_output = "This is the full extraction output."

        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data(test_output, "text/plain"),
        )
        extraction.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/documents/{document.id}/ephemeral_split",
            json={"chunk_size": None},
        )

        assert response.status_code == 200
        data = response.json()
        assert "chunks" in data
        assert len(data["chunks"]) == 1
        assert data["chunks"][0]["text"] == test_output
        assert data["chunks"][0]["id"] == str(extraction.id)


@pytest.mark.asyncio
async def test_ephemeral_split_document_extractor_config_not_found(
    client, mock_project, mock_document
):
    """Test ephemeral_split_document with non-existent extractor config"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]

        response = client.post(
            f"/api/projects/{mock_project.id}/extractor_configs/non-existent-id/documents/{document.id}/ephemeral_split",
            json={"chunk_size": 100},
        )

        assert response.status_code == 404
        assert "Extractor config not found" in response.json()["message"]


@pytest.mark.asyncio
async def test_ephemeral_split_document_document_not_found(
    client, mock_project, mock_extractor_config
):
    """Test ephemeral_split_document with non-existent document"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        response = client.post(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/documents/non-existent-id/ephemeral_split",
            json={"chunk_size": 100},
        )

        assert response.status_code == 404
        assert "Document not found" in response.json()["message"]


@pytest.mark.asyncio
async def test_ephemeral_split_document_no_extraction_found(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test ephemeral_split_document when no extraction exists for the document and extractor"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]

        response = client.post(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/documents/{document.id}/ephemeral_split",
            json={"chunk_size": 100},
        )

        assert response.status_code == 404
        assert "No extraction found" in response.json()["message"]


@pytest.mark.asyncio
async def test_ephemeral_split_document_invalid_chunk_size(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test ephemeral_split_document with invalid chunk_size"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]

        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data("test output", "text/plain"),
        )
        extraction.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/documents/{document.id}/ephemeral_split",
            json={"chunk_size": 0},
        )

        assert response.status_code == 422
        assert (
            "Chunk_size: Input should be greater than 0" in response.json()["message"]
        )


@pytest.mark.asyncio
async def test_ephemeral_split_document_negative_chunk_overlap(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test ephemeral_split_document with negative chunk_overlap"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]

        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data("test output", "text/plain"),
        )
        extraction.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/documents/{document.id}/ephemeral_split",
            json={"chunk_size": 100, "chunk_overlap": -1},
        )

        assert response.status_code == 422
        assert (
            "Chunk_overlap: Input should be greater than or equal to 0"
            in response.json()["message"]
        )


@pytest.mark.asyncio
async def test_ephemeral_split_document_overlap_exceeds_chunk_size(
    client, mock_project, mock_document, mock_extractor_config
):
    """Test ephemeral_split_document when chunk_overlap >= chunk_size"""
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project

        document = mock_document["document"]

        extraction = Extraction(
            parent=document,
            source=ExtractionSource.PROCESSED,
            extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
            output=KilnAttachmentModel.from_data("test output", "text/plain"),
        )
        extraction.save_to_file()

        response = client.post(
            f"/api/projects/{mock_project.id}/extractor_configs/{mock_extractor_config.id}/documents/{document.id}/ephemeral_split",
            json={"chunk_size": 100, "chunk_overlap": 100},
        )

        assert response.status_code == 422
        assert (
            "Chunk overlap must be less than chunk size" in response.json()["message"]
        )


async def test_get_embedding_config_not_found(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        mock_from_id.return_value = None

        response = client.get(
            f"/api/projects/{mock_project.id}/embedding_configs/not-found",
        )

    assert response.status_code == 404
    error_detail = response.json()
    assert "message" in error_detail
    assert "Embedding config not found. ID: not-found." in error_detail["message"]


async def test_get_embedding_config_success(
    client, mock_project, mock_embedding_config
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.embedding.EmbeddingConfig.from_id_and_parent_path"
        ) as mock_from_id,
    ):
        mock_project_from_id.return_value = mock_project
        mock_from_id.return_value = mock_embedding_config
        response = client.get(
            f"/api/projects/{mock_project.id}/embedding_configs/{mock_embedding_config.id}",
        )
    assert response.status_code == 200
    result = response.json()
    assert result["id"] == mock_embedding_config.id
    assert result["name"] == mock_embedding_config.name
    assert result["description"] == mock_embedding_config.description
    assert result["model_provider_name"] == mock_embedding_config.model_provider_name
    assert result["model_name"] == mock_embedding_config.model_name
    assert result["properties"] == mock_embedding_config.properties


def test_get_properties_unsupported_extractor_type_raises() -> None:
    req = CreateExtractorConfigRequest(
        name="n",
        description=None,
        model_provider_name=ModelProviderName.openai,
        model_name="gpt_5_mini",
        output_format=OutputFormat.MARKDOWN,
        passthrough_mimetypes=[],
        properties={
            "extractor_type": ExtractorType.LITELLM,
            "prompt_document": "x",
            "prompt_image": "x",
            "prompt_video": "x",
            "prompt_audio": "x",
        },
    )

    # Corrupt to an unknown extractor_type to hit the default branch
    req.__dict__["properties"] = {"extractor_type": "bogus"}

    with pytest.raises(Exception):
        req.get_properties()


@pytest.mark.asyncio
async def test_get_documents_filtered_no_filters(mock_project, mock_document):
    """Test get_documents_filtered with no filters (should return all documents)"""
    project = mock_project
    document = mock_document["document"]

    # Verify document is found by project.documents()
    all_documents = list(project.documents(readonly=True))
    assert len(all_documents) == 1, f"Expected 1 document, found {len(all_documents)}"

    result = get_documents_filtered(project)

    assert len(result) == 1
    assert result[0].id == document.id


@pytest.mark.asyncio
async def test_get_documents_filtered_with_tag_filtering(mock_project, mock_document):
    """Test get_documents_filtered with tag filtering"""
    project = mock_project
    document = mock_document["document"]
    document.tags = ["python", "ml"]
    document.save_to_file()

    # Verify document is found by project.documents()
    all_documents = list(project.documents(readonly=True))
    assert len(all_documents) == 1, f"Expected 1 document, found {len(all_documents)}"

    # Test with matching tags
    result = get_documents_filtered(project, target_tags=["python"])
    assert len(result) == 1
    assert result[0].id == document.id

    # Test with non-matching tags
    result = get_documents_filtered(project, target_tags=["javascript"])
    assert len(result) == 0

    # Test with multiple tags where one matches
    result = get_documents_filtered(project, target_tags=["python", "javascript"])
    assert len(result) == 1
    assert result[0].id == document.id


@pytest.mark.asyncio
async def test_get_documents_filtered_with_document_ids(mock_project, mock_document):
    """get_documents_filtered scopes to an explicit document-id allow-list, and
    ANDs it with tag filtering when both are set."""
    project = mock_project
    document = mock_document["document"]
    document.tags = ["python"]
    document.save_to_file()

    # Matching id is returned.
    result = get_documents_filtered(project, target_document_ids=[document.id])
    assert [d.id for d in result] == [document.id]

    # Non-matching id excludes it.
    result = get_documents_filtered(project, target_document_ids=["not-a-real-id"])
    assert result == []

    # Empty list behaves like "no id filter" (falsy → ignored).
    result = get_documents_filtered(project, target_document_ids=[])
    assert [d.id for d in result] == [document.id]

    # ANDed with tags: id matches but tag doesn't → excluded.
    result = get_documents_filtered(
        project, target_tags=["javascript"], target_document_ids=[document.id]
    )
    assert result == []


@pytest.mark.asyncio
async def test_get_documents_filtered_with_exclude_extracted(
    mock_project, mock_document, mock_extractor_config
):
    """Test get_documents_filtered with exclude_extracted_by_extractor_config_id"""
    project = mock_project
    document = mock_document["document"]

    # Document has no extraction, so should be included
    result = get_documents_filtered(
        project, exclude_extracted_by_extractor_config_id=mock_extractor_config.id
    )
    assert len(result) == 1
    assert result[0].id == document.id

    # Add extraction to document
    extraction = Extraction(
        parent=document,
        source=ExtractionSource.PROCESSED,
        extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
        output=KilnAttachmentModel.from_data("test output", "text/plain"),
    )
    extraction.save_to_file()

    # Document now has extraction, so should be excluded
    result = get_documents_filtered(
        project, exclude_extracted_by_extractor_config_id=mock_extractor_config.id
    )
    assert len(result) == 0


@pytest.mark.asyncio
async def test_get_documents_filtered_with_both_filters(
    mock_project, mock_document, mock_extractor_config
):
    """Test get_documents_filtered with both tag filtering and exclude_extracted"""
    project = mock_project
    document = mock_document["document"]
    document.tags = ["python", "ml"]
    document.save_to_file()

    # Test with matching tags and no extraction (should be included)
    result = get_documents_filtered(
        project,
        exclude_extracted_by_extractor_config_id=mock_extractor_config.id,
        target_tags=["python"],
    )
    assert len(result) == 1
    assert result[0].id == document.id

    # Add extraction to document
    extraction = Extraction(
        parent=document,
        source=ExtractionSource.PROCESSED,
        extractor_config_id=mock_extractor_config.id,  # type: ignore[arg-type]
        output=KilnAttachmentModel.from_data("test output", "text/plain"),
    )
    extraction.save_to_file()

    # Test with matching tags but has extraction (should be excluded)
    result = get_documents_filtered(
        project,
        exclude_extracted_by_extractor_config_id=mock_extractor_config.id,
        target_tags=["python"],
    )
    assert len(result) == 0

    # Test with non-matching tags and no extraction (should be excluded)
    result = get_documents_filtered(
        project,
        exclude_extracted_by_extractor_config_id=mock_extractor_config.id,
        target_tags=["javascript"],
    )
    assert len(result) == 0


@pytest.mark.asyncio
async def test_get_documents_filtered_with_document_no_tags(
    mock_project, mock_document
):
    """Test get_documents_filtered with document that has no tags"""
    project = mock_project
    document = mock_document["document"]
    document.tags = []
    document.save_to_file()

    # Verify document is found by project.documents()
    all_documents = list(project.documents(readonly=True))
    assert len(all_documents) == 1, f"Expected 1 document, found {len(all_documents)}"

    # Document has no tags, so should not match any tag filter
    result = get_documents_filtered(project, target_tags=["python"])
    assert len(result) == 0

    # But should be included when no tag filter is applied
    result = get_documents_filtered(project)
    assert len(result) == 1
    assert result[0].id == document.id
    assert result[0].id == document.id


@pytest.mark.windows_ci
async def test_download_document_blocks_path_traversal(client, mock_document, tmp_path):
    """A malicious document.kiln whose attachment path escapes the project dir
    (e.g. delivered via project import / git sync) must not be served.

    This drives the real attack path with minimal mocks: a tampered document.kiln
    is written to disk, the real download endpoint loads it from disk via
    Document.from_id_and_parent_path and resolves the attachment. Only
    project_from_id is mocked (to avoid touching the global projects config)."""
    project = mock_document["project"]
    document = mock_document["document"]
    assert document.path is not None

    # a secret file living outside the project tree
    secret_path = tmp_path / "secret.txt"
    secret_content = b"TOP SECRET root:*:0:0:System Administrator"
    secret_path.write_bytes(secret_content)

    # relative ../ path from the document folder to the secret file
    doc_dir = document.path.parent
    traversal = os.path.relpath(secret_path, doc_dir)
    # sanity: the path really escapes and really points at the secret, so the
    # test is not vacuous (pre-fix, this is exactly what got served)
    assert ".." in Path(traversal).parts
    assert (doc_dir / traversal).resolve() == secret_path.resolve()

    # tamper the persisted document.kiln to point the attachment at the secret
    with open(document.path) as f:
        data = json.load(f)
    data["original_file"]["attachment"]["path"] = traversal
    with open(document.path, "w") as f:
        json.dump(data, f)

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = project
        response = client.get(
            f"/api/projects/{project.id}/documents/{document.id}/download"
        )

    assert response.status_code != 200
    assert secret_content not in response.content


async def test_download_extraction_success(
    client, mock_document, mock_extractor_config
):
    """Test successfully downloading an extraction file"""
    project = mock_document["project"]
    document = mock_document["document"]
    extractor_config = mock_extractor_config

    extraction_output_data = b"extracted content"
    extraction = Extraction(
        parent=document,
        source=ExtractionSource.PROCESSED,
        extractor_config_id=extractor_config.id,
        output=KilnAttachmentModel.from_data(extraction_output_data, "text/plain"),
    )
    extraction.save_to_file()

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_document_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Extraction.from_id_and_parent_path"
        ) as mock_extraction_from_id,
    ):
        mock_project_from_id.return_value = project
        mock_document_from_id.return_value = document
        mock_extraction_from_id.return_value = extraction

        response = client.get(
            f"/api/projects/{project.id}/documents/{document.id}/download_extraction/{extraction.id}"
        )

    assert response.status_code == 200
    assert response.content == extraction_output_data
    assert extraction.output.path is not None
    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="{extraction.output.path.name}"'
    )


async def test_download_extraction_document_not_found(client, mock_project):
    """Test downloading extraction when document is not found"""
    project = mock_project

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_document_from_id,
    ):
        mock_project_from_id.return_value = project
        mock_document_from_id.return_value = None

        response = client.get(
            f"/api/projects/{project.id}/documents/fake_document_id/download_extraction/fake_extraction_id"
        )

    assert response.status_code == 404
    assert "Document" in response.json()["message"]
    assert "not found" in response.json()["message"]


async def test_download_extraction_extraction_not_found(client, mock_document):
    """Test downloading extraction when extraction is not found"""
    project = mock_document["project"]
    document = mock_document["document"]

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_document_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Extraction.from_id_and_parent_path"
        ) as mock_extraction_from_id,
    ):
        mock_project_from_id.return_value = project
        mock_document_from_id.return_value = document
        mock_extraction_from_id.return_value = None

        response = client.get(
            f"/api/projects/{project.id}/documents/{document.id}/download_extraction/fake_extraction_id"
        )

    assert response.status_code == 404
    assert "Extraction" in response.json()["message"]
    assert "not found" in response.json()["message"]


async def test_download_extraction_output_path_not_found(
    client, mock_document, mock_extractor_config
):
    """Test downloading extraction when extraction output path is not found"""
    project = mock_document["project"]
    document = mock_document["document"]
    extractor_config = mock_extractor_config

    extraction = Extraction(
        parent=document,
        source=ExtractionSource.PROCESSED,
        extractor_config_id=extractor_config.id,
        output=KilnAttachmentModel.from_data(b"test output", "text/plain"),
    )
    extraction.save_to_file()

    extraction_without_output_path = Extraction(
        parent=document,
        source=ExtractionSource.PROCESSED,
        extractor_config_id=extractor_config.id,
        output=KilnAttachmentModel.from_data(b"test output", "text/plain"),
    )
    extraction_without_output_path.path = extraction.path
    extraction_without_output_path.output.path = None

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_document_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Extraction.from_id_and_parent_path"
        ) as mock_extraction_from_id,
    ):
        mock_project_from_id.return_value = project
        mock_document_from_id.return_value = document
        mock_extraction_from_id.return_value = extraction_without_output_path

        response = client.get(
            f"/api/projects/{project.id}/documents/{document.id}/download_extraction/{extraction.id}"
        )

    assert response.status_code == 500
    assert "Extraction output path not found" in response.json()["message"]


async def test_download_extraction_path_not_found(
    client, mock_document, mock_extractor_config
):
    """Test downloading extraction when extraction path is not found"""
    project = mock_document["project"]
    document = mock_document["document"]
    extractor_config = mock_extractor_config

    extraction = Extraction(
        parent=document,
        source=ExtractionSource.PROCESSED,
        extractor_config_id=extractor_config.id,
        output=KilnAttachmentModel.from_data(b"test output", "text/plain"),
    )
    extraction.save_to_file()

    extraction_without_path = Extraction(
        parent=document,
        source=ExtractionSource.PROCESSED,
        extractor_config_id=extractor_config.id,
        output=KilnAttachmentModel.from_data(b"test output", "text/plain"),
    )
    extraction_without_path.save_to_file()
    extraction_without_path.path = None

    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Document.from_id_and_parent_path"
        ) as mock_document_from_id,
        patch(
            "kiln_ai.datamodel.extraction.Extraction.from_id_and_parent_path"
        ) as mock_extraction_from_id,
    ):
        mock_project_from_id.return_value = project
        mock_document_from_id.return_value = document
        mock_extraction_from_id.return_value = extraction_without_path

        response = client.get(
            f"/api/projects/{project.id}/documents/{document.id}/download_extraction/{extraction.id}"
        )

    assert response.status_code == 500
    assert "Extraction path not found" in response.json()["message"]


# --- SSE endpoints must carry @no_write_lock ---


def _find_endpoint_by_path(app, path_suffix: str):
    """Locate the endpoint function for a route ending with path_suffix."""
    for route in app.routes:
        if getattr(route, "path", "").endswith(path_suffix):
            return route.endpoint  # type: ignore[attr-defined]
    raise AssertionError(f"Route ending in {path_suffix} not found")


def test_run_extractor_config_has_no_write_lock(app):
    endpoint = _find_endpoint_by_path(
        app, "/extractor_configs/{extractor_config_id}/run_extractor_config"
    )
    assert getattr(endpoint, "_git_sync_no_write_lock", False) is True


def test_extract_file_has_no_write_lock(app):
    endpoint = _find_endpoint_by_path(app, "/documents/{document_id}/extract")
    assert getattr(endpoint, "_git_sync_no_write_lock", False) is True


def test_run_rag_config_has_no_write_lock(app):
    endpoint = _find_endpoint_by_path(app, "/rag_configs/{rag_config_id}/run")
    assert getattr(endpoint, "_git_sync_no_write_lock", False) is True


# --- Read-only POST endpoints must carry @no_write_lock ---


def test_open_document_enclosing_folder_has_no_write_lock(app):
    endpoint = _find_endpoint_by_path(
        app, "/documents/{document_id}/open_enclosing_folder"
    )
    assert getattr(endpoint, "_git_sync_no_write_lock", False) is True


def test_get_rag_config_progress_has_no_write_lock(app):
    endpoint = _find_endpoint_by_path(app, "/rag_configs/progress")
    assert getattr(endpoint, "_git_sync_no_write_lock", False) is True


def test_search_rag_config_has_no_write_lock(app):
    endpoint = _find_endpoint_by_path(app, "/rag_configs/{rag_config_id}/search")
    assert getattr(endpoint, "_git_sync_no_write_lock", False) is True


# ---- Tier-2 provenance wiring (Phase 4) ----


async def test_create_embedding_config_with_valid_provenance(
    client, mock_project, mock_embedding_config
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_embedding_config",
            json={
                "name": "Derived Embedding",
                "model_provider_name": ModelProviderName.openai,
                "model_name": EmbeddingModelName.openai_text_embedding_3_small,
                "properties": {},
                "provenance": {
                    "origin": "human",
                    "derived_from_ids": [mock_embedding_config.id],
                    "notes": "Cloned from the seed embedding config.",
                },
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["provenance"]["origin"] == "human"
    assert result["provenance"]["derived_from_ids"] == [mock_embedding_config.id]

    # Persisted on disk and returned on read.
    loaded = EmbeddingConfig.from_id_and_parent_path(result["id"], mock_project.path)
    assert loaded is not None
    assert loaded.provenance is not None
    assert loaded.provenance.derived_from_ids == [mock_embedding_config.id]

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        read = client.get(f"/api/projects/{mock_project.id}/embedding_configs")
    derived = next(c for c in read.json() if c["id"] == result["id"])
    assert derived["provenance"]["origin"] == "human"


async def test_create_embedding_config_unknown_sibling_400(client, mock_project):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_embedding_config",
            json={
                "name": "Bad Lineage Embedding",
                "model_provider_name": ModelProviderName.openai,
                "model_name": EmbeddingModelName.openai_text_embedding_3_small,
                "properties": {},
                "provenance": {"origin": "human", "derived_from_ids": ["missing"]},
            },
        )

    assert response.status_code == 400
    assert "unknown sibling" in response.json()["message"]
    assert EmbeddingConfig.all_children_of_parent_path(mock_project.path) == []


@pytest.mark.parametrize(
    "provenance",
    [
        {"origin": "banana"},
        {"origin": None},
        {"derived_from_ids": ["a"]},  # origin missing
        {"origin": "human", "derived_from_ids": ["a", "a"]},  # duplicate
        {"origin": "human", "notes": "x" * 2001},  # over-length
    ],
)
async def test_create_embedding_config_invalid_provenance_422(
    client, mock_project, provenance
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_embedding_config",
            json={
                "name": "Bad Provenance Embedding",
                "model_provider_name": ModelProviderName.openai,
                "model_name": EmbeddingModelName.openai_text_embedding_3_small,
                "properties": {},
                "provenance": provenance,
            },
        )

    assert response.status_code == 422


async def test_read_embedding_config_forward_compat_provenance_does_not_500(
    client, mock_project
):
    # An embedding config written by a newer client (unknown origin, over-length
    # notes, dirty ids) must list via the API, returned as-is, never 500.
    fc_config = EmbeddingConfig.model_validate(
        {
            "name": "future-embedding",
            "model_provider_name": ModelProviderName.openai,
            "model_name": EmbeddingModelName.openai_text_embedding_3_small,
            "properties": {},
            "provenance": {
                "origin": "future_origin",
                "derived_from_ids": ["dup", "dup"],
                "notes": "y" * 3000,
            },
        },
        context={"loading_from_file": True},
    )
    fc_config.parent = mock_project
    fc_config.save_to_file()

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.get(f"/api/projects/{mock_project.id}/embedding_configs")

    assert response.status_code == 200
    saved = next(c for c in response.json() if c["name"] == "future-embedding")
    assert saved["provenance"]["origin"] == "future_origin"


@pytest.mark.windows_ci
async def test_create_vector_store_config_with_valid_provenance(
    client, mock_project, mock_vector_store_config_fts
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_vector_store_config",
            json={
                "name": "Derived Vector Store",
                "store_type": "lancedb_fts",
                "properties": {"similarity_top_k": 10},
                "provenance": {
                    "origin": "agent",
                    "derived_from_ids": [mock_vector_store_config_fts.id],
                },
            },
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["provenance"]["origin"] == "agent"

    loaded = VectorStoreConfig.from_id_and_parent_path(result["id"], mock_project.path)
    assert loaded is not None
    assert loaded.provenance is not None
    assert loaded.provenance.derived_from_ids == [mock_vector_store_config_fts.id]


async def test_create_vector_store_config_unknown_sibling_400(client, mock_project):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_vector_store_config",
            json={
                "name": "Bad Vector Store",
                "store_type": "lancedb_fts",
                "properties": {"similarity_top_k": 10},
                "provenance": {"origin": "agent", "derived_from_ids": ["missing"]},
            },
        )

    assert response.status_code == 400
    assert "unknown sibling" in response.json()["message"]
    assert VectorStoreConfig.all_children_of_parent_path(mock_project.path) == []


async def test_create_chunker_config_with_valid_provenance(
    client, mock_project, mock_chunker_config
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "name": "Derived Chunker",
                "chunker_type": "fixed_window",
                "properties": {
                    "chunker_type": "fixed_window",
                    "chunk_size": 100,
                    "chunk_overlap": 10,
                },
                "provenance": {
                    "origin": "human",
                    "derived_from_ids": [mock_chunker_config.id],
                },
            },
        )

    assert response.status_code == 200, response.text
    assert response.json()["provenance"]["origin"] == "human"

    loaded = ChunkerConfig.from_id_and_parent_path(
        response.json()["id"], mock_project.path
    )
    assert loaded is not None
    assert loaded.provenance is not None
    assert loaded.provenance.derived_from_ids == [mock_chunker_config.id]


async def test_create_chunker_config_unknown_sibling_400(client, mock_project):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_chunker_config",
            json={
                "name": "Bad Chunker",
                "chunker_type": "fixed_window",
                "properties": {
                    "chunker_type": "fixed_window",
                    "chunk_size": 100,
                    "chunk_overlap": 10,
                },
                "provenance": {"origin": "human", "derived_from_ids": ["missing"]},
            },
        )

    assert response.status_code == 400
    assert "unknown sibling" in response.json()["message"]
    assert ChunkerConfig.all_children_of_parent_path(mock_project.path) == []


async def test_create_reranker_config_with_valid_provenance(
    client, mock_project, mock_reranker_config
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.built_in_reranker_models_from_provider"
        ) as mock_reranker_models,
    ):
        mock_reranker_models.return_value = MagicMock()
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_reranker_config",
            json={
                "name": "Derived Reranker",
                "top_n": 5,
                "model_provider_name": ModelProviderName.together_ai,
                "model_name": "rerank-xyz",
                "properties": {"type": "cohere_compatible"},
                "provenance": {
                    "origin": "human",
                    "derived_from_ids": [mock_reranker_config.id],
                },
            },
        )

    assert response.status_code == 200, response.text
    assert response.json()["provenance"]["origin"] == "human"

    loaded = RerankerConfig.from_id_and_parent_path(
        response.json()["id"], mock_project.path
    )
    assert loaded is not None
    assert loaded.provenance is not None
    assert loaded.provenance.derived_from_ids == [mock_reranker_config.id]


async def test_create_reranker_config_unknown_sibling_400(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.built_in_reranker_models_from_provider"
        ) as mock_reranker_models,
    ):
        mock_reranker_models.return_value = MagicMock()
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/create_reranker_config",
            json={
                "name": "Bad Reranker",
                "top_n": 5,
                "model_provider_name": ModelProviderName.together_ai,
                "model_name": "rerank-xyz",
                "properties": {"type": "cohere_compatible"},
                "provenance": {"origin": "human", "derived_from_ids": ["missing"]},
            },
        )

    assert response.status_code == 400
    assert "unknown sibling" in response.json()["message"]
    assert RerankerConfig.all_children_of_parent_path(mock_project.path) == []


async def test_create_extractor_config_with_valid_provenance(
    client, mock_project, mock_extractor_config
):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.built_in_models_from_provider"
        ) as mock_built_in_models_from_provider,
    ):
        mock_project_from_id.return_value = mock_project
        mock_built_in_models_from_provider.return_value = MagicMock(
            supports_doc_extraction=True
        )
        response = client.post(
            f"/api/projects/{mock_project.id}/create_extractor_config",
            json={
                "name": "Derived Extractor",
                "output_format": "text/plain",
                "passthrough_mimetypes": ["text/plain"],
                "model_provider_name": "gemini_api",
                "model_name": "gemini-2.0-flash",
                "properties": {
                    "extractor_type": "litellm",
                    "prompt_document": "test-prompt",
                    "prompt_video": "test-video-prompt",
                    "prompt_audio": "test-audio-prompt",
                    "prompt_image": "test-image-prompt",
                },
                "provenance": {
                    "origin": "agent",
                    "derived_from_ids": [mock_extractor_config.id],
                },
            },
        )

    assert response.status_code == 200, response.text
    assert response.json()["provenance"]["origin"] == "agent"

    loaded = ExtractorConfig.from_id_and_parent_path(
        response.json()["id"], mock_project.path
    )
    assert loaded is not None
    assert loaded.provenance is not None
    assert loaded.provenance.derived_from_ids == [mock_extractor_config.id]


async def test_create_extractor_config_unknown_sibling_400(client, mock_project):
    with (
        patch("kiln_server.document_api.project_from_id") as mock_project_from_id,
        patch(
            "kiln_server.document_api.built_in_models_from_provider"
        ) as mock_built_in_models_from_provider,
    ):
        mock_project_from_id.return_value = mock_project
        mock_built_in_models_from_provider.return_value = MagicMock(
            supports_doc_extraction=True
        )
        response = client.post(
            f"/api/projects/{mock_project.id}/create_extractor_config",
            json={
                "name": "Bad Extractor",
                "output_format": "text/plain",
                "passthrough_mimetypes": ["text/plain"],
                "model_provider_name": "gemini_api",
                "model_name": "gemini-2.0-flash",
                "properties": {
                    "extractor_type": "litellm",
                    "prompt_document": "test-prompt",
                    "prompt_video": "test-video-prompt",
                    "prompt_audio": "test-audio-prompt",
                    "prompt_image": "test-image-prompt",
                },
                "provenance": {"origin": "agent", "derived_from_ids": ["missing"]},
            },
        )

    assert response.status_code == 400
    assert "unknown sibling" in response.json()["message"]
    assert ExtractorConfig.all_children_of_parent_path(mock_project.path) == []


def _rag_sibling(
    project,
    extractor_config,
    chunker_config,
    embedding_config,
    vector_store_config,
):
    sibling = RagConfig(
        parent=project,
        name="Seed RAG Config",
        tool_name="seed_search_tool",
        tool_description="A seed search tool.",
        extractor_config_id=extractor_config.id,
        chunker_config_id=chunker_config.id,
        embedding_config_id=embedding_config.id,
        vector_store_config_id=vector_store_config.id,
    )
    sibling.save_to_file()
    return sibling


@pytest.mark.windows_ci
async def test_create_rag_config_with_valid_provenance(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    sibling = _rag_sibling(
        mock_project,
        mock_extractor_config,
        mock_chunker_config,
        mock_embedding_config,
        mock_vector_store_config_fts,
    )

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Derived RAG Config",
                "tool_name": "derived_search_tool",
                "tool_description": "A derived search tool.",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "reranker_config_id": None,
                "provenance": {
                    "origin": "human",
                    "derived_from_ids": [sibling.id],
                    "notes": "Cloned from the seed RAG config.",
                },
            },
        )

    assert response.status_code == 200, response.text
    assert response.json()["provenance"]["derived_from_ids"] == [sibling.id]

    loaded = RagConfig.from_id_and_parent_path(response.json()["id"], mock_project.path)
    assert loaded is not None
    assert loaded.provenance is not None
    assert loaded.provenance.origin == "human"


@pytest.mark.windows_ci
async def test_get_rag_config_reads_return_provenance(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    # The list/detail reads map to RagConfigWithSubConfigs, so provenance must be
    # carried through (not dropped) the way it is for the direct-datamodel POST response.
    rag_config = RagConfig(
        parent=mock_project,
        name="Provenance RAG Config",
        tool_name="provenance_search_tool",
        tool_description="A search tool with provenance.",
        extractor_config_id=mock_extractor_config.id,
        chunker_config_id=mock_chunker_config.id,
        embedding_config_id=mock_embedding_config.id,
        vector_store_config_id=mock_vector_store_config_fts.id,
        provenance=KilnArtifactProvenance(
            origin="human",
            notes="Persisted provenance to read back.",
        ),
    )
    rag_config.save_to_file()

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        list_response = client.get(f"/api/projects/{mock_project.id}/rag_configs")
        detail_response = client.get(
            f"/api/projects/{mock_project.id}/rag_configs/{rag_config.id}"
        )

    assert list_response.status_code == 200, list_response.text
    listed = next(item for item in list_response.json() if item["id"] == rag_config.id)
    assert listed["provenance"] is not None
    assert listed["provenance"]["origin"] == "human"
    assert listed["provenance"]["notes"] == "Persisted provenance to read back."

    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["provenance"] is not None
    assert detail["provenance"]["origin"] == "human"
    assert detail["provenance"]["notes"] == "Persisted provenance to read back."


@pytest.mark.windows_ci
async def test_create_rag_config_unknown_sibling_400(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Bad RAG Config",
                "tool_name": "bad_search_tool",
                "tool_description": "A bad search tool.",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "reranker_config_id": None,
                "provenance": {"origin": "human", "derived_from_ids": ["missing"]},
            },
        )

    assert response.status_code == 400
    assert "unknown sibling" in response.json()["message"]
    assert RagConfig.all_children_of_parent_path(mock_project.path) == []


@pytest.mark.windows_ci
async def test_create_rag_config_invalid_origin_422(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.post(
            f"/api/projects/{mock_project.id}/rag_configs/create_rag_config",
            json={
                "name": "Bad Origin RAG Config",
                "tool_name": "bad_origin_search_tool",
                "tool_description": "A bad-origin search tool.",
                "extractor_config_id": mock_extractor_config.id,
                "chunker_config_id": mock_chunker_config.id,
                "embedding_config_id": mock_embedding_config.id,
                "vector_store_config_id": mock_vector_store_config_fts.id,
                "reranker_config_id": None,
                "provenance": {"origin": "banana"},
            },
        )

    assert response.status_code == 422


def test_update_rag_config_model_has_no_provenance_field():
    from kiln_server.document_api import UpdateRagConfigRequest

    assert "provenance" not in UpdateRagConfigRequest.model_fields


@pytest.mark.windows_ci
async def test_patch_rag_config_forward_compat_provenance_does_not_500(
    client,
    mock_project,
    mock_extractor_config,
    mock_chunker_config,
    mock_embedding_config,
    mock_vector_store_config_fts,
):
    # A RAG config whose stored provenance was lenient-loaded (unknown origin,
    # over-length notes, dirty ids) must survive a metadata PATCH: the update path
    # mutates in place and never re-validates provenance in create mode.
    fc_config = RagConfig.model_validate(
        {
            "name": "future-rag",
            "tool_name": "future_search_tool",
            "tool_description": "From a newer client.",
            "extractor_config_id": mock_extractor_config.id,
            "chunker_config_id": mock_chunker_config.id,
            "embedding_config_id": mock_embedding_config.id,
            "vector_store_config_id": mock_vector_store_config_fts.id,
            "provenance": {
                "origin": "future_origin",
                "derived_from_ids": ["dup", "dup"],
                "notes": "y" * 3000,
            },
        },
        context={"loading_from_file": True},
    )
    fc_config.parent = mock_project
    fc_config.save_to_file()

    with patch("kiln_server.document_api.project_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = mock_project
        response = client.patch(
            f"/api/projects/{mock_project.id}/rag_configs/{fc_config.id}",
            json={"is_archived": True},
        )

    assert response.status_code == 200, response.text
    assert response.json()["is_archived"] is True
    assert response.json()["provenance"]["origin"] == "future_origin"

    reloaded = RagConfig.from_id_and_parent_path(fc_config.id, mock_project.path)
    assert reloaded is not None
    assert reloaded.provenance is not None
    assert reloaded.provenance.origin == "future_origin"
    assert reloaded.provenance.notes == "y" * 3000


@pytest.mark.parametrize("role", [None, "open", "chat", "tuner_build", "tuner_plan"])
def test_search_checks_held_out_inputs_across_project_tasks(
    mock_project, mock_document, mock_rag_config_fts, role
):
    from kiln_ai.datamodel import Task, TaskOutput, TaskRun
    from kiln_ai.datamodel.eval import Eval, EvalOutputScore, TaskRunSplit

    from kiln_server.server import make_app

    document = mock_document["document"]
    extraction = Extraction(
        parent=document,
        source=ExtractionSource.PASSTHROUGH,
        extractor_config_id=mock_rag_config_fts.extractor_config_id,
        output=KilnAttachmentModel.from_data(b"unrelated corpus", "text/plain"),
    )
    extraction.save_to_file()
    # The search has a project ID only. Its input can belong to any task in that project.
    Task(name="First", instruction="Answer", parent=mock_project).save_to_file()
    task = Task(name="Second", instruction="Answer", parent=mock_project)
    task.save_to_file()
    TaskRun(
        input="protected  two-part phrase",
        output=TaskOutput(output="output"),
        tags=["hold"],
        parent=task,
    ).save_to_file()
    Eval(
        name="Evaluation",
        output_scores=[EvalOutputScore(name="Accuracy", type="pass_fail")],
        splits={"test": TaskRunSplit(filter_id="tag::hold")},
        parent=task,
    ).save_to_file()
    messages = []
    rag = AsyncMock(spec=RagTool)
    rag.search.return_value = []
    client = TestClient(make_app(), headers={"X-Kiln-Role": role} if role else {})
    path = (
        f"/api/projects/{mock_project.id}/rag_configs/{mock_rag_config_fts.id}/search"
    )
    with (
        patch("kiln_server.document_api.project_from_id", return_value=mock_project),
        patch("kiln_server.document_api.tool_from_id", return_value=rag),
    ):
        assert client.post(path, json={"query": "one"}).status_code == 200
        attachment = extraction.output.resolve_path(extraction.path.parent)
        attachment.write_text("A protected two part phrase in the corpus")
        for query in ("overlap", "incomplete"):
            if query == "incomplete":
                attachment.unlink()
            response = client.post(path, json={"query": query})
            if role in (None, "open"):
                assert response.status_code == 200
            else:
                assert response.status_code == 403 and "protected" not in response.text
                messages.append(response.json()["message"])
        assert rag.search.await_count == (3 if role in (None, "open") else 1)
    if messages:
        assert messages[0] == messages[1]


async def test_guarded_trace_rechecks_retrieval_after_dataset_retag(
    mock_project,
    mock_document,
    mock_rag_config_fts,
):
    from kiln_ai.datamodel import Task, TaskOutput, TaskRun
    from kiln_ai.datamodel.eval import Eval, EvalOutputScore, TaskRunSplit

    from kiln_server.access.eval_access import SubjectAccessFactory
    from kiln_server.access.roles import ROLES

    text = "previously permitted source"
    document = mock_document["document"]
    Extraction(
        parent=document,
        source=ExtractionSource.PASSTHROUGH,
        extractor_config_id=mock_rag_config_fts.extractor_config_id,
        output=KilnAttachmentModel.from_data(text.encode(), "text/plain"),
    ).save_to_file()
    task = Task(name="Task", instruction="Answer", parent=mock_project)
    task.save_to_file()
    item = TaskRun(input=text, output=TaskOutput(output="answer"), parent=task)
    item.save_to_file()
    Eval(
        name="Evaluation",
        output_scores=[EvalOutputScore(name="Accuracy", type="pass_fail")],
        splits={"test": TaskRunSplit(filter_id="tag::hold")},
        parent=task,
    ).save_to_file()
    guard = SubjectAccessFactory(ROLES["tuner_build"])
    await guard().require_safe_retrieval(mock_project, mock_rag_config_fts)
    assert guard.retrievals and guard.sources_still_visible()
    item.tags = ["hold"]
    item.save_to_file()
    assert not guard.sources_still_visible()


async def test_checked_index_route_runs_only_approved_documents_and_stages(
    client, mock_project
):
    import hashlib

    from kiln_ai.adapters.rag.rag_runners import RagWorkflowStepNames

    async def progress(**kwargs):
        yield RagProgress()

    runner = MagicMock()
    runner.verify_sources = AsyncMock()
    runner.run.side_effect = progress
    with (
        patch("kiln_server.document_api.project_from_id", return_value=mock_project),
        patch(
            "kiln_server.document_api.get_rag_config_from_id",
            return_value=MagicMock(is_archived=False),
        ),
        patch(
            "kiln_server.document_api.build_rag_workflow_runner",
            new=AsyncMock(return_value=runner),
        ) as factory,
    ):
        response = client.post(
            "/api/projects/p/rag_configs/r/run_checked",
            json={
                "documents": {
                    "approved-doc": {
                        "extraction_id": "saved-extraction",
                        "text_sha256": hashlib.sha256(b"approved").hexdigest(),
                        "allow_chunking": True,
                        "allow_embedding": True,
                    }
                }
            },
        )
    assert response.status_code == 200
    assert "total_document_count" in response.text
    checked = factory.await_args.kwargs["checked"]
    runner.verify_sources.assert_awaited_once_with(checked)
    runner.run.assert_called_once_with(
        stages_to_run=[
            RagWorkflowStepNames.CHUNKING,
            RagWorkflowStepNames.EMBEDDING,
            RagWorkflowStepNames.INDEXING,
        ],
        document_ids=["approved-doc"],
    )


@pytest.mark.parametrize(
    "changed", ["split", "item", "document_tags", "extraction", "config_tags"]
)
async def test_concurrent_searches_share_corpus_until_source_changes(
    mock_project, mock_document, mock_rag_config_fts, changed
):
    import asyncio

    from kiln_ai.datamodel import Task
    from kiln_ai.datamodel.eval import (
        Eval,
        EvalInput,
        EvalInputSplit,
        EvalOutputScore,
        SingleTurnEvalInputData,
        UserMessage,
    )

    from kiln_server.access import retrieval
    from kiln_server.access.eval_access import SubjectAccessFactory
    from kiln_server.access.roles import ROLES

    config = mock_rag_config_fts
    document = mock_document["document"]
    document.tags = ["visible"]
    document.save_to_file()
    config.tags = ["visible"]
    config.save_to_file()
    extraction = Extraction(
        parent=document,
        source=ExtractionSource.PASSTHROUGH,
        extractor_config_id=config.extractor_config_id,
        output=KilnAttachmentModel.from_data(b"permitted source", "text/plain"),
    )
    extraction.save_to_file()
    task = Task(name="Task", instruction="Answer", parent=mock_project)
    task.save_to_file()
    evaluation = Eval(
        name="Eval",
        parent=task,
        output_scores=[EvalOutputScore(name="Accuracy", type="pass_fail")],
        splits={"test": EvalInputSplit(filter_id="tag::held")},
    )
    evaluation.save_to_file()
    held = EvalInput(
        parent=task,
        data=SingleTurnEvalInputData(user_message=UserMessage(text="hidden phrase")),
        tags=["held"],
    )
    held.save_to_file()
    EvalInput(
        parent=task,
        data=SingleTurnEvalInputData(user_message=UserMessage(text="permitted source")),
        tags=["other"],
    ).save_to_file()
    guard = SubjectAccessFactory(ROLES["tuner_build"])
    hit = SearchResult(
        document_id=str(document.id),
        chunk_text="permitted source",
        similarity=1,
        chunk_idx=0,
    )

    async def search():
        request = guard()
        await request.require_safe_retrieval(mock_project, config)
        await request.require_retrieved_chunks([hit])

    with patch.object(
        retrieval, "checked_retrieval_corpus", wraps=retrieval.checked_retrieval_corpus
    ) as build:
        await asyncio.gather(*(search() for _ in range(4)))
        await search()
        assert build.call_count == 1
        if changed == "split":
            evaluation.splits["test"] = EvalInputSplit(filter_id="all")
            evaluation.save_to_file()
        elif changed == "item":
            held.data = SingleTurnEvalInputData(
                user_message=UserMessage(text="permitted source")
            )
            held.save_to_file()
        elif changed == "extraction":
            extraction.output.resolve_path(extraction.path.parent).write_text(
                "hidden phrase"
            )
        elif changed == "document_tags":
            document.tags = ["other"]
            document.save_to_file()
        else:
            config.tags = ["other"]
            config.save_to_file()
        with pytest.raises(HTTPException) as refused:
            await search()
        assert refused.value.status_code == 403
        assert build.call_count == 2

import asyncio
import datetime
import json
import logging
from typing import Annotated, Awaitable, Callable, Dict, List, Literal

from fastapi import (
    Body,
    FastAPI,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse, StreamingResponse
from kiln_ai.adapters.chunkers.chunker_registry import chunker_adapter_from_type
from kiln_ai.adapters.embedding.base_embedding_adapter import EmbeddingByteBudget
from kiln_ai.adapters.extractors.extractor_registry import extractor_adapter_from_type
from kiln_ai.adapters.extractors.extractor_runner import ExtractorRunner
from kiln_ai.adapters.ml_embedding_model_list import (
    built_in_embedding_models_from_provider,
)
from kiln_ai.adapters.ml_model_list import built_in_models_from_provider
from kiln_ai.adapters.rag.checked_inputs import CheckedIndexInputs
from kiln_ai.adapters.rag.progress import (
    LogMessage,
    RagProgress,
    compute_current_progress_for_rag_config,
    compute_current_progress_for_rag_configs,
)
from kiln_ai.adapters.rag.rag_runners import (
    RagChunkingStepRunner,
    RagEmbeddingStepRunner,
    RagExtractionStepRunner,
    RagIndexingStepRunner,
    RagWorkflowRunner,
    RagWorkflowRunnerConfiguration,
    RagWorkflowStepNames,
)
from kiln_ai.adapters.reranker_list import built_in_reranker_models_from_provider
from kiln_ai.adapters.vector_store.base_vector_store_adapter import SearchResult
from kiln_ai.datamodel import Task
from kiln_ai.datamodel.basemodel import (
    ID_TYPE,
    FilenameString,
    KilnAttachmentModel,
    string_to_valid_name,
)
from kiln_ai.datamodel.chunk import (
    ChunkerConfig,
    ChunkerType,
    FixedWindowChunkerProperties,
    SemanticChunkerProperties,
)
from kiln_ai.datamodel.datamodel_enums import ModelProviderName
from kiln_ai.datamodel.embedding import EmbeddingConfig, EmbeddingProperties
from kiln_ai.datamodel.extraction import (
    Document,
    Extraction,
    ExtractorConfig,
    ExtractorType,
    FileInfo,
    LitellmExtractorConfigProperties,
    OutputFormat,
    get_kind_from_mime_type,
)
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.provenance import KilnArtifactProvenance
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.datamodel.reranker import (
    CohereCompatibleProperties,
    RerankerConfig,
    RerankerType,
)
from kiln_ai.datamodel.tool_id import RAG_TOOL_ID_PREFIX
from kiln_ai.datamodel.vector_store import (
    LanceDBConfigFTSProperties,
    LanceDBConfigHybridProperties,
    LanceDBConfigVectorProperties,
    VectorStoreConfig,
    VectorStoreType,
)
from kiln_ai.tools.rag_tools import RagTool
from kiln_ai.tools.tool_registry import tool_from_id
from kiln_ai.utils import shared_async_lock_manager
from kiln_ai.utils.exhaustive_error import raise_exhaustive_enum_error
from kiln_ai.utils.filesystem import open_folder
from kiln_ai.utils.filesystem_cache import TemporaryFilesystemCache
from kiln_ai.utils.git_sync_protocols import SaveContext
from kiln_ai.utils.mime_type import guess_mime_type
from kiln_ai.utils.name_generator import generate_memorable_name
from pydantic import BaseModel, Field, PositiveInt, model_validator

from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.cancellable_streaming_response import CancellableStreamingResponse
from kiln_server.custom_errors import dangling_reference_error, not_found_error
from kiln_server.git_sync_decorators import build_save_context, no_write_lock
from kiln_server.project_api import project_from_id
from kiln_server.provenance_api import validate_provenance_or_400
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    DENY_AGENT,
    NO_MCP,
    TUNER_BUILD,
    TUNER_PLAN,
    EvalData,
    agent_policy_require_approval,
    roles,
)

logger = logging.getLogger(__name__)

background_tasks: set[asyncio.Task] = set()


class BulkCreateDocumentsResponse(BaseModel):
    """Response from bulk document creation."""

    created_documents: List[Document] = Field(
        description="The documents that were created."
    )
    failed_files: List[str] = Field(description="Filenames that failed to upload.")


class EphemeralSplitRequest(BaseModel):
    chunk_size: PositiveInt | None = Field(
        default=None,
        description="The size of each chunk in tokens. If None, return a single chunk with the full extraction output.",
    )
    chunk_overlap: int | None = Field(
        ge=0,
        default=None,
        description="The overlap between chunks in tokens. If None, use the default overlap for the chunker.",
    )


class EphemeralSplitChunk(BaseModel):
    """A single chunk from an ephemeral split."""

    id: str = Field(description="The chunk index as a string.")
    text: str = Field(description="The text content of the chunk.")


class EphemeralSplitResponse(BaseModel):
    """Response from ephemeral document splitting."""

    chunks: list[EphemeralSplitChunk] = Field(description="The resulting chunks.")


def parse_comma_separated_tags(tags: str | None) -> list[str] | None:
    try:
        if tags:
            # split tags by commas
            return [tag.strip() for tag in tags.split(",") if tag.strip()]
        return None
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Invalid tags: {e!s}")


def get_rag_config_from_id(project: Project, rag_config_id: str) -> RagConfig:
    rag_config = RagConfig.from_id_and_parent_path(rag_config_id, project.path)
    if rag_config is None:
        raise not_found_error("RAG config", rag_config_id, "project's RAG configs")
    return rag_config


async def run_extractor_runner_with_status(
    extractor_runner: ExtractorRunner,
) -> StreamingResponse:
    # Yields async messages designed to be used with server sent events (SSE)
    # https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events
    async def event_generator():
        async for progress in extractor_runner.run():
            data = {
                "progress": progress.complete,
                "total": progress.total,
                "errors": progress.errors,
            }
            yield f"data: {json.dumps(data)}\n\n"

        # Send the final complete message the app expects, and uses to stop listening
        yield "data: complete\n\n"

    return CancellableStreamingResponse(
        content=event_generator(),
        media_type="text/event-stream",
    )


async def run_rag_workflow_runner_with_status(
    runner_factory: Callable[[], Awaitable[RagWorkflowRunner]],
    checked: CheckedIndexInputs | None = None,
) -> StreamingResponse:
    async def event_generator():
        latest_progress = RagProgress()

        def serialize_progress(progress: RagProgress):
            logs = []
            for log in progress.logs or []:
                logs.append(
                    {
                        "message": log.message,
                        "level": log.level,
                    }
                )

            data = {
                "total_document_completed_count": progress.total_document_completed_count,
                "total_document_count": progress.total_document_count,
                "total_chunk_count": progress.total_chunk_count,
                "total_chunk_completed_count": progress.total_chunk_completed_count,
                "total_document_extracted_count": progress.total_document_extracted_count,
                "total_document_chunked_count": progress.total_document_chunked_count,
                "total_document_embedded_count": progress.total_document_embedded_count,
                "total_document_extracted_error_count": progress.total_document_extracted_error_count,
                "total_document_chunked_error_count": progress.total_document_chunked_error_count,
                "total_document_embedded_error_count": progress.total_document_embedded_error_count,
                "total_chunks_indexed_count": progress.total_chunks_indexed_count,
                "total_chunks_indexed_error_count": progress.total_chunks_indexed_error_count,
                "logs": logs,
            }
            return data

        try:
            # we initialize the runner inside the wrapper to surface errors to the frontend via logging UI
            # we do it via a factory to allow for easier mocking in tests
            runner = await runner_factory()
            if checked:
                await runner.verify_sources(checked)
            stream = (
                runner.run(
                    stages_to_run=[
                        RagWorkflowStepNames.CHUNKING,
                        RagWorkflowStepNames.EMBEDDING,
                        RagWorkflowStepNames.INDEXING,
                    ],
                    document_ids=list(checked.documents),
                )
                if checked
                else runner.run()
            )
            async for progress in stream:
                latest_progress = progress.model_copy()
                data = serialize_progress(progress)
                yield f"data: {json.dumps(data)}\n\n"
        except asyncio.TimeoutError:
            logger.info("RAG workflow runner cancelled")
            latest_progress.logs = [
                LogMessage(
                    level="error",
                    message="Timed out after waiting for the lock to be acquired. This may be due to a concurrent RAG workflow running. You may retry in a few minutes.",
                )
            ]
            data = serialize_progress(latest_progress)
            yield f"data: {json.dumps(data)}\n\n"
        except Exception as e:
            logger.error(
                f"Unexpected server error running RAG workflow runner: {e}",
                exc_info=True,
            )
            latest_progress.logs = [
                LogMessage(
                    level="error",
                    message=f"Unexpected server error: {e}",
                )
            ]
            data = serialize_progress(latest_progress)
            yield f"data: {json.dumps(data)}\n\n"

        # Send the final complete message the app expects, and uses to stop listening
        yield "data: complete\n\n"

    return CancellableStreamingResponse(
        content=event_generator(),
        media_type="text/event-stream",
    )


class OpenFileResponse(BaseModel):
    """Response containing the filesystem path to a file."""

    path: str = Field(description="The filesystem path to the file.")


class ExtractionProgress(BaseModel):
    """Progress of a document extraction run."""

    document_count_total: int = Field(
        description="The total number of documents to extract."
    )
    document_count_successful: int = Field(
        description="The number of documents successfully extracted."
    )
    extractor_config: ExtractorConfig | None = Field(
        default=None, description="The extractor config used."
    )


class ExtractorSummary(BaseModel):
    """A summary of an extractor config."""

    id: str = Field(description="The extractor config ID.")
    name: str = Field(description="The name of the extractor config.")
    description: str | None = Field(
        default=None, description="The description of the extractor config."
    )
    output_format: OutputFormat = Field(
        description="The output format of the extractor."
    )
    passthrough_mimetypes: list[OutputFormat] = Field(
        description="MIME types that bypass extraction and return the file content as-is."
    )
    extractor_type: ExtractorType = Field(description="The type of extractor.")


class ExtractionSummary(BaseModel):
    """A summary of an extraction result."""

    id: str = Field(description="The extraction ID.")
    created_at: datetime.datetime = Field(
        description="When the extraction was created."
    )
    created_by: str = Field(description="The user who created the extraction.")
    source: str = Field(description="The source type of the extraction.")
    output_content: str = Field(description="The extracted text content.")
    extractor: ExtractorSummary = Field(description="The extractor config used.")
    output_content_truncated: bool = Field(
        description="Whether the output content was truncated."
    )


class RagConfigWithSubConfigs(BaseModel):
    """A RAG config with all its sub-configurations."""

    id: ID_TYPE = Field(description="The RAG config ID.")
    name: str = Field(description="The name of the RAG config.")
    description: str | None = Field(
        default=None, description="The description of the RAG config."
    )
    tool_name: str = Field(description="The tool name for the model.")
    tool_description: str = Field(description="The tool description for the model.")
    created_at: datetime.datetime = Field(description="When the config was created.")
    created_by: str = Field(description="The user who created the config.")
    is_archived: bool = Field(description="Whether the config is archived.")
    extractor_config: ExtractorConfig = Field(description="The extractor config.")
    chunker_config: ChunkerConfig = Field(description="The chunker config.")
    embedding_config: EmbeddingConfig = Field(description="The embedding config.")
    vector_store_config: VectorStoreConfig = Field(
        description="The vector store config."
    )
    reranker_config: RerankerConfig | None = Field(
        default=None, description="The reranker config, if any."
    )
    tags: list[str] | None = Field(
        default=None, description="Tags for document filtering."
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this RAG config exists and what it was derived from.",
    )


class CreateRagConfigRequest(BaseModel):
    name: FilenameString | None = Field(
        description="A name for this entity.",
        default_factory=generate_memorable_name,
    )
    description: str | None = Field(
        description="A description for your own reference.",
        default=None,
    )
    tool_name: str = Field(
        description="A name for the model to identify the Search Tool in conversations.",
    )
    tool_description: str = Field(
        description="A description of the purpose of the tool. The model will use this description to understand the tool's capabilities.",
    )
    extractor_config_id: ID_TYPE = Field(
        description="The extractor config to use for the RAG workflow",
    )
    chunker_config_id: ID_TYPE = Field(
        description="The chunker config to use for the RAG workflow.",
    )
    embedding_config_id: ID_TYPE = Field(
        description="The embedding config to use for the RAG workflow.",
    )
    vector_store_config_id: ID_TYPE = Field(
        description="The vector store config to use for the RAG workflow.",
    )
    reranker_config_id: ID_TYPE | None = Field(
        description="The reranker config to use for the RAG workflow.",
        default=None,
    )
    tags: list[str] | None = Field(
        description="List of document tags to filter by. If None, all documents in the project are used.",
        default=None,
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this RAG config exists and what it was derived from.",
    )


class SemanticChunkerPropertiesPublic(BaseModel):
    chunker_type: Literal[ChunkerType.SEMANTIC] = Field(
        description="The type of the chunker",
    )
    embedding_config_id: str = Field(
        description="The embedding config to use for the RAG workflow.",
    )
    buffer_size: int = Field(
        description="The buffer size to use for the chunker.",
    )
    breakpoint_percentile_threshold: int = Field(
        description="The breakpoint percentile threshold to use for the chunker.",
    )


class FixedWindowChunkerPropertiesPublic(BaseModel):
    chunker_type: Literal[ChunkerType.FIXED_WINDOW] = Field(
        description="The type of the chunker",
    )
    chunk_size: int = Field(
        description="The chunk size to use for the chunker.",
    )
    chunk_overlap: int = Field(
        description="The chunk overlap to use for the chunker.",
    )


class CreateChunkerConfigRequest(BaseModel):
    name: FilenameString | None = Field(
        description="A name for this entity.",
        default_factory=generate_memorable_name,
    )
    description: str | None = Field(
        description="The description of the chunker config",
        default=None,
    )
    chunker_type: ChunkerType = Field(
        description="The type of the chunker",
    )
    properties: SemanticChunkerPropertiesPublic | FixedWindowChunkerPropertiesPublic = (
        Field(
            discriminator="chunker_type",
        )
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this chunker config exists and what it was derived from.",
    )

    def get_properties_for_chunker_type(
        self,
    ) -> SemanticChunkerProperties | FixedWindowChunkerProperties:
        properties = self.properties
        match properties.chunker_type:
            case ChunkerType.SEMANTIC:
                return SemanticChunkerProperties(
                    chunker_type=ChunkerType.SEMANTIC,
                    embedding_config_id=properties.embedding_config_id,  # type: ignore[possibly-missing-attribute]
                    buffer_size=properties.buffer_size,  # type: ignore[possibly-missing-attribute]
                    breakpoint_percentile_threshold=properties.breakpoint_percentile_threshold,  # type: ignore[possibly-missing-attribute]
                    include_metadata=False,
                    include_prev_next_rel=False,
                )
            case ChunkerType.FIXED_WINDOW:
                return FixedWindowChunkerProperties(
                    chunker_type=ChunkerType.FIXED_WINDOW,
                    chunk_size=properties.chunk_size,  # type: ignore[possibly-missing-attribute]
                    chunk_overlap=properties.chunk_overlap,  # type: ignore[possibly-missing-attribute]
                )
        raise_exhaustive_enum_error(properties.chunker_type)


class CreateEmbeddingConfigRequest(BaseModel):
    name: FilenameString | None = Field(
        description="A name for this entity.",
        default_factory=generate_memorable_name,
    )
    description: str | None = Field(
        description="The description of the embedding config",
        default=None,
    )
    model_provider_name: ModelProviderName = Field(
        description="The provider of the embedding model",
    )
    model_name: str = Field(
        description="The name of the embedding model",
    )
    properties: EmbeddingProperties = Field(
        default_factory=lambda: {},
        description="Properties to be used to execute the embedding config.",
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this embedding config exists and what it was derived from.",
    )

    @model_validator(mode="after")
    def validate_properties(self):
        model = built_in_embedding_models_from_provider(
            provider_name=self.model_provider_name,
            model_name=self.model_name,
        )
        if model is None:
            raise HTTPException(
                status_code=404,
                detail=f"Model {self.model_name} not found in {self.model_provider_name}",
            )

        if "dimensions" in self.properties:
            if self.properties["dimensions"] > model.n_dimensions:
                raise HTTPException(
                    status_code=422,
                    detail="Dimensions must be less than the model's dimensions",
                )

        return self


# the publicly exposed properties of each vector store config type happen to be the same right now
# but we keep them separate to make it easier to add new properties in the future as they
# can drift independently
class LanceDBConfigFTSPropertiesPublic(BaseModel):
    similarity_top_k: int = Field(
        description="The number of results to return from the vector store.",
    )


class LanceDBConfigVectorPropertiesPublic(BaseModel):
    similarity_top_k: int = Field(
        description="The number of results to return from the vector store.",
    )


class LanceDBConfigHybridPropertiesPublic(BaseModel):
    similarity_top_k: int = Field(
        description="The number of results to return from the vector store.",
    )


class CreateVectorStoreConfigRequest(BaseModel):
    name: FilenameString | None = Field(
        description="A name for this entity.",
        default_factory=generate_memorable_name,
    )
    description: str | None = Field(
        description="The description of the vector store config",
        default=None,
    )
    store_type: VectorStoreType = Field(
        description="The type of vector store to use",
    )
    properties: (
        LanceDBConfigFTSPropertiesPublic
        | LanceDBConfigVectorPropertiesPublic
        | LanceDBConfigHybridPropertiesPublic
    ) = Field(
        description="The properties of the vector store config, specific to the selected store_type."
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this vector store config exists and what it was derived from.",
    )

    def get_properties_for_store_type(
        self,
    ) -> (
        LanceDBConfigFTSProperties
        | LanceDBConfigVectorProperties
        | LanceDBConfigHybridProperties
    ):
        """
        Returns the properties for the vector store config, with the right type and set
        some default values for the fields we do not expose to the UI
        """
        match self.store_type:
            case VectorStoreType.LANCE_DB_FTS:
                return LanceDBConfigFTSProperties(
                    store_type=VectorStoreType.LANCE_DB_FTS,
                    similarity_top_k=self.properties.similarity_top_k,
                    overfetch_factor=1,
                    vector_column_name="vector",
                    text_key="text",
                    doc_id_key="doc_id",
                )
            case VectorStoreType.LANCE_DB_VECTOR:
                return LanceDBConfigVectorProperties(
                    store_type=VectorStoreType.LANCE_DB_VECTOR,
                    similarity_top_k=self.properties.similarity_top_k,
                    overfetch_factor=1,
                    vector_column_name="vector",
                    text_key="text",
                    doc_id_key="doc_id",
                    nprobes=20,
                )
            case VectorStoreType.LANCE_DB_HYBRID:
                return LanceDBConfigHybridProperties(
                    store_type=VectorStoreType.LANCE_DB_HYBRID,
                    similarity_top_k=self.properties.similarity_top_k,
                    overfetch_factor=1,
                    vector_column_name="vector",
                    text_key="text",
                    doc_id_key="doc_id",
                    nprobes=20,
                )
            case _:
                raise_exhaustive_enum_error(self.store_type)


class CreateRerankerConfigRequest(BaseModel):
    name: FilenameString | None = Field(
        description="A name for this entity.",
        default_factory=generate_memorable_name,
    )
    description: str | None = Field(
        description="The description of the reranker config",
        default=None,
    )
    top_n: PositiveInt = Field(
        description="Number of results to return from the reranker"
    )
    model_provider_name: ModelProviderName = Field(
        description="The name of the model provider to use for the reranker config.",
    )
    model_name: str = Field(
        description="The name of the model to use for the reranker config.",
    )
    properties: CohereCompatibleProperties = Field(
        description="The properties of the reranker config.",
        default=CohereCompatibleProperties(
            type=RerankerType.COHERE_COMPATIBLE,
        ),
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this reranker config exists and what it was derived from.",
    )

    @model_validator(mode="after")
    def validate_properties(self):
        # check the reranker exists
        model = built_in_reranker_models_from_provider(
            provider_name=self.model_provider_name,
            model_name=self.model_name,
        )
        if model is None:
            raise HTTPException(
                status_code=404,
                detail=f"Model {self.model_name} not found in {self.model_provider_name}",
            )

        return self

    def get_reranker_config_properties(self) -> CohereCompatibleProperties:
        # currently only one type is supported, but we may add more in the future
        match self.properties.get("type"):
            case RerankerType.COHERE_COMPATIBLE:
                return CohereCompatibleProperties(
                    type=RerankerType.COHERE_COMPATIBLE,
                )
            case _:
                raise ValueError(
                    f"Invalid reranker type: {self.properties.get('type')}"
                )


class CreateExtractorConfigRequest(BaseModel):
    name: FilenameString | None = Field(
        description="A name for this entity.",
        default_factory=generate_memorable_name,
    )
    description: str | None = Field(
        description="The description of the extractor config",
        default=None,
    )
    model_provider_name: ModelProviderName = Field(
        description="The name of the model provider to use for the extractor config.",
    )
    model_name: str = Field(
        description="The name of the model to use for the extractor config.",
    )
    output_format: OutputFormat = Field(
        description="The output format of the extractor config",
    )
    passthrough_mimetypes: list[OutputFormat] = Field(
        description="MIME types that bypass extraction and return the file content as-is.",
        default_factory=list,
    )
    properties: LitellmExtractorConfigProperties = Field(
        description="The properties of the extractor config, specific to the selected extractor_type.",
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Provenance: why this extractor config exists and what it was derived from.",
    )

    @model_validator(mode="after")
    def validate_properties(self):
        try:
            typed_model_provider_name = ModelProviderName(self.model_provider_name)
        except ValueError:
            raise ValueError(f"Invalid model provider name: {self.model_provider_name}")

        # check the model exists and is suitable as an extractor
        model = built_in_models_from_provider(
            provider_name=typed_model_provider_name,
            model_name=self.model_name,
        )

        if model is None:
            raise HTTPException(
                status_code=404,
                detail=f"Model {self.model_name} not found in {self.model_provider_name}",
            )

        if not model.supports_doc_extraction:
            raise ValueError(
                f"Model {self.model_name} does not support document extraction"
            )

        return self

    def get_properties(self) -> LitellmExtractorConfigProperties:
        match self.properties["extractor_type"]:
            case ExtractorType.LITELLM:
                return LitellmExtractorConfigProperties(
                    extractor_type=ExtractorType.LITELLM,
                    prompt_document=self.properties["prompt_document"],
                    prompt_image=self.properties["prompt_image"],
                    prompt_video=self.properties["prompt_video"],
                    prompt_audio=self.properties["prompt_audio"],
                )
            case _:
                raise_exhaustive_enum_error(self.properties["extractor_type"])


class PatchDocumentRequest(BaseModel):
    name_override: str | None = Field(
        description="A name for this document.",
        default=None,
    )
    description: str | None = Field(
        description="The description of the document",
        default=None,
    )
    tags: list[str] | None = Field(
        description="Tags for the document",
        default=None,
    )

    @model_validator(mode="after")
    def validate_at_least_one_field(self):
        if all(
            field is None for field in [self.name_override, self.description, self.tags]
        ):
            raise ValueError("At least one field must be provided")
        return self

    @model_validator(mode="after")
    def validate_tags(self):
        if self.tags is not None:
            for tag in self.tags:
                if not tag:
                    raise ValueError("Tags cannot be empty strings")
                if " " in tag:
                    raise ValueError("Tags cannot contain spaces. Try underscores.")
        return self


class PatchExtractorConfigRequest(BaseModel):
    name: FilenameString | None = Field(
        description="A name for this entity.",
        default=None,
    )
    description: str | None = Field(
        description="The description of the extractor config",
        default=None,
    )
    is_archived: bool | None = Field(
        description="Whether the extractor config is archived",
        default=None,
    )

    @model_validator(mode="after")
    def validate_at_least_one_field(self):
        if all(
            field is None for field in [self.name, self.description, self.is_archived]
        ):
            raise ValueError("At least one field must be provided")
        return self


class UpdateRagConfigRequest(BaseModel):
    """Request to update a RAG config."""

    name: FilenameString | None = Field(default=None, description="The updated name.")
    description: str | None = Field(
        default=None, description="The updated description."
    )
    is_archived: bool | None = Field(
        default=None, description="Whether the config is archived."
    )


def truncate_output_content(
    output_content: str | None, max_length: int = 100_000
) -> str:
    if output_content is None:
        return ""
    if len(output_content) > max_length:
        return output_content[:max_length]
    return output_content


def build_extraction_summary(
    extraction: Extraction,
    output_content: str | None,
    extractor_config: ExtractorConfig,
    max_length: int = 100_000,
) -> ExtractionSummary:
    # we truncate the output content to avoid crashing the UI with large amounts of text
    truncated_output_content = truncate_output_content(output_content, max_length)

    return ExtractionSummary(
        id=str(extraction.id),
        created_at=extraction.created_at,
        created_by=extraction.created_by,
        source=extraction.source,
        output_content=truncated_output_content,
        extractor=ExtractorSummary(
            id=str(extractor_config.id),
            name=extractor_config.name,
            description=extractor_config.description,
            output_format=extractor_config.output_format,
            passthrough_mimetypes=extractor_config.passthrough_mimetypes,
            extractor_type=extractor_config.extractor_type,
        ),
        output_content_truncated=len(output_content or "") > max_length,
    )


class GetRagConfigProgressRequest(BaseModel):
    rag_config_ids: list[str] | None = Field(
        description="The RAG config ids to get progress for, if left empty, progress for all RAG configs in the project will be returned",
        default=None,
    )


class RagSearchRequest(BaseModel):
    query: str = Field(
        description="The search query text",
    )


class RagSearchResponse(BaseModel):
    results: list[SearchResult] = Field(
        description="The search results",
    )


class DocumentLibraryState(BaseModel):
    is_empty: bool = Field(
        description="Whether the library is empty",
    )


async def build_rag_workflow_runner(
    project: Project,
    rag_config_id: str,
    save_context: SaveContext | None = None,
    checked: CheckedIndexInputs | None = None,
) -> RagWorkflowRunner:
    rag_config = RagConfig.from_id_and_parent_path(rag_config_id, project.path)
    if rag_config is None:
        raise not_found_error("RAG config", rag_config_id, "project's RAG configs")

    # should not happen, but id is optional in the datamodel
    if (
        rag_config.extractor_config_id is None
        or rag_config.chunker_config_id is None
        or rag_config.embedding_config_id is None
        or rag_config.vector_store_config_id is None
    ):
        raise HTTPException(
            status_code=400,
            detail="RAG config is missing required configs",
        )

    extractor_config = ExtractorConfig.from_id_and_parent_path(
        rag_config.extractor_config_id, project.path
    )
    if extractor_config is None:
        raise dangling_reference_error(
            "RAG config", "extractor config", rag_config.extractor_config_id
        )

    chunker_config = ChunkerConfig.from_id_and_parent_path(
        rag_config.chunker_config_id, project.path
    )
    if chunker_config is None:
        raise dangling_reference_error(
            "RAG config", "chunker config", rag_config.chunker_config_id
        )

    embedding_config = EmbeddingConfig.from_id_and_parent_path(
        rag_config.embedding_config_id, project.path
    )
    if embedding_config is None:
        raise dangling_reference_error(
            "RAG config", "embedding config", rag_config.embedding_config_id
        )

    vector_store_config = VectorStoreConfig.from_id_and_parent_path(
        rag_config.vector_store_config_id, project.path
    )
    if vector_store_config is None:
        raise dangling_reference_error(
            "RAG config", "vector store config", rag_config.vector_store_config_id
        )

    initial_progress = await compute_current_progress_for_rag_config(
        project, rag_config
    )

    # refactor this to use better global rate limiting / throttling
    # we currently only throttle within a single job, but here we parallelize jobs
    # which causes too many concurrent subjobs to run (e.g. PDF split up into pages, each page is extracted in parallel)
    # ollama and local providers get easily stuck depending on hardware
    extractor_concurrency = 5
    if extractor_config.model_provider_name == ModelProviderName.ollama:
        extractor_concurrency = 1

    byte_budget = EmbeddingByteBudget(checked.max_embedding_bytes) if checked else None
    runner = RagWorkflowRunner(
        project,
        RagWorkflowRunnerConfiguration(
            rag_config=rag_config,
            extractor_config=extractor_config,
            chunker_config=chunker_config,
            embedding_config=embedding_config,
            step_runners=[
                RagExtractionStepRunner(
                    project,
                    extractor_config,
                    concurrency=extractor_concurrency,
                    rag_config=rag_config,
                    filesystem_cache=TemporaryFilesystemCache.shared(),
                    save_context=save_context,
                ),
                RagChunkingStepRunner(
                    project,
                    extractor_config,
                    chunker_config,
                    concurrency=5,
                    rag_config=rag_config,
                    save_context=save_context,
                    checked=checked,
                    byte_budget=byte_budget,
                ),
                RagEmbeddingStepRunner(
                    project,
                    extractor_config,
                    chunker_config,
                    embedding_config,
                    concurrency=5,
                    rag_config=rag_config,
                    save_context=save_context,
                    checked=checked,
                    byte_budget=byte_budget,
                ),
                RagIndexingStepRunner(
                    project,
                    extractor_config,
                    chunker_config,
                    embedding_config,
                    vector_store_config,
                    rag_config,
                    checked=checked,
                ),
            ],
            initial_progress=initial_progress,
        ),
    )

    return runner


def get_documents_filtered(
    project: Project,
    exclude_extracted_by_extractor_config_id: str | None = None,
    target_tags: list[str] | None = None,
    target_document_ids: list[str] | None = None,
) -> list[Document]:
    # An explicit id allow-list scopes the run to specific documents (used when
    # the caller knows exactly which documents to extract and doesn't want to
    # tag them just to select them).
    document_id_set = set(target_document_ids) if target_document_ids else None
    documents: list[Document] = []
    for document in project.documents(readonly=True):
        # no tags target every document
        is_target_document = not target_tags or any(
            tag in (document.tags or []) for tag in target_tags
        )
        if not is_target_document:
            continue

        if document_id_set is not None and document.id not in document_id_set:
            continue

        if exclude_extracted_by_extractor_config_id:
            is_document_already_extracted = any(
                extraction.extractor_config_id
                == exclude_extracted_by_extractor_config_id
                for extraction in document.extractions(readonly=True)
            )
            if is_document_already_extracted:
                continue

        documents.append(document)
    return documents


def connect_document_api(app: FastAPI):
    @app.post(
        "/api/projects/{project_id}/documents/bulk",
        summary="Bulk Create Documents",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_documents_bulk(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        files: Annotated[
            List[UploadFile] | None, File(description="The files to upload.")
        ] = None,
        names: Annotated[
            List[str] | None, Form(description="Optional names for the files.")
        ] = None,
        tags: Annotated[
            List[str] | None,
            Form(description="Tags to apply to all created documents."),
        ] = None,
    ) -> BulkCreateDocumentsResponse:
        """Upload files to the project's document library, as multipart form data."""
        project = project_from_id(project_id)

        if not files:
            raise HTTPException(
                status_code=422,
                detail="At least one file must be provided",
            )

        # If names are provided, ensure they match the number of files
        if names and len(names) != len(files):
            raise HTTPException(
                status_code=422,
                detail="Number of names must match number of files",
            )

        created_documents: List[Document] = []
        failed_files: List[str] = []

        for i, file in enumerate(files):
            try:
                if not file.filename:
                    failed_files.append(f"File at index {i}: no filename provided")
                    continue

                file_data = await file.read()

                # use provided name if there is one, otherwise use the filename
                document_name = names[i] if names and i < len(names) else file.filename

                # we cannot use content_type from UploadFile because it is not always set correctly
                # depending on the browser and the file type (for example, audio/ogg sent via Safari)
                mime_type = guess_mime_type(file.filename)

                # application/octet-stream is a catch-all for unknown mime types
                if not mime_type or mime_type == "application/octet-stream":
                    failed_files.append(
                        f"File {file.filename}: Unable to determine mime type. Ensure the file name has a valid extension."
                    )
                    continue

                kind = get_kind_from_mime_type(mime_type)
                if not kind:
                    failed_files.append(
                        f"File {file.filename}: Unsupported mime type: {mime_type}"
                    )
                    continue

                document = Document(
                    parent=project,
                    name=string_to_valid_name(
                        document_name, truncate_to_max_length=True
                    ),
                    name_override=document_name,
                    description="",  # No description support in bulk upload
                    kind=kind,
                    tags=tags if tags else [],
                    original_file=FileInfo(
                        filename=file.filename,
                        mime_type=mime_type,
                        attachment=KilnAttachmentModel.from_data(file_data, mime_type),
                        size=len(file_data),
                    ),
                )
                document.save_to_file()
                created_documents.append(document)

            except Exception as e:
                failed_files.append(
                    f"File {file.filename if file.filename else f'at index {i!s}'}: {e!s}"
                )
                continue

        if not created_documents:
            raise HTTPException(
                status_code=422,
                detail={
                    "failed_files": failed_files,
                    "error": "No files could be processed successfully",
                },
            )

        return BulkCreateDocumentsResponse(
            created_documents=created_documents,
            failed_files=failed_files,
        )

    @app.get(
        "/api/projects/{project_id}/documents",
        summary="List Documents",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN),
    )
    async def get_documents(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        tags: Annotated[
            str | None, Query(description="Comma-separated list of tags to filter by.")
        ] = None,
    ) -> list[Document]:
        """List the documents in the project's library, optionally only those with given
        tags."""
        project = project_from_id(project_id)
        target_tags: list[str] | None = None
        if tags:
            target_tags = parse_comma_separated_tags(tags)

        documents = project.documents(readonly=True)
        if target_tags:
            return [
                document
                for document in documents
                if any(tag in document.tags for tag in target_tags)
            ]

        return documents

    @app.get(
        "/api/projects/{project_id}/extractor_configs/{extractor_config_id}/extractions",
        summary="List Extractions for Extractor Config",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_extractions_for_extractor_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        extractor_config_id: Annotated[
            str,
            Path(description="The unique identifier of the extractor configuration."),
        ],
    ) -> dict[str, list[ExtractionSummary]]:
        """Return mapping of document id to list of extractions for the given extractor config id."""
        project = project_from_id(project_id)

        extractor_config = ExtractorConfig.from_id_and_parent_path(
            extractor_config_id, project.path
        )
        if extractor_config is None:
            raise not_found_error(
                "Extractor config", extractor_config_id, "project's extractor configs"
            )

        results: dict[str, list[ExtractionSummary]] = {}

        documents = project.documents(readonly=True)
        for document in documents:
            matched: list[ExtractionSummary] = []
            for extraction in document.extractions(readonly=True):
                if extraction.extractor_config_id == extractor_config_id:
                    output = await extraction.output_content() or ""
                    matched.append(
                        build_extraction_summary(
                            extraction=extraction,
                            output_content=output,
                            extractor_config=extractor_config,
                        )
                    )
            if matched:
                results[str(document.id)] = matched

        return results

    @app.get(
        "/api/projects/{project_id}/documents/tags",
        summary="List Document Tags",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_document_tags(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[str]:
        """List the tags used on the project's documents."""
        project = project_from_id(project_id)
        documents = project.documents(readonly=True)
        all_tags = set()
        for document in documents:
            if document.tags:
                all_tags.update(document.tags)
        return sorted(list(all_tags))

    @app.get(
        "/api/projects/{project_id}/documents/tag_counts",
        summary="Get Document Tag Counts",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_document_tag_counts(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> dict[str, int]:
        """Count the project's documents for each tag."""
        tags_count = {}
        project = project_from_id(project_id)
        # Not particularly efficient, but projects are memory cached after first load so re-compute is fairly cheap
        # We also cache the result client side
        for document in project.documents(readonly=True):
            if document.tags:
                for tag in document.tags:
                    tags_count[tag] = tags_count.get(tag, 0) + 1
        return tags_count

    @app.get(
        "/api/projects/{project_id}/documents/{document_id}",
        summary="Get Document",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_document(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
    ) -> Document:
        """Get one document's record: name, description, tags and file details."""
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")
        return document

    @app.patch(
        "/api/projects/{project_id}/documents/{document_id}",
        tags=["Documents"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to edit document? Ensure you backup your project before allowing agentic edits."
            ),
            CHAT,
        ),
    )
    async def patch_document(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
        request: PatchDocumentRequest,
    ) -> Document:
        """Change a document's display name, description or tags."""
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")

        if request.name_override is not None:
            if request.name_override == "":
                # revert to the original name
                document.name_override = document.original_file.filename
            else:
                document.name_override = request.name_override
        if request.description is not None:
            document.description = request.description
        if request.tags is not None:
            document.tags = request.tags

        document.save_to_file()

        return document

    @app.post(
        "/api/projects/{project_id}/documents/edit_tags",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def edit_tags(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_ids: Annotated[
            list[str], Body(description="List of document IDs to modify tags for.")
        ],
        add_tags: Annotated[
            list[str] | None, Body(description="Tags to add to the documents.")
        ] = None,
        remove_tags: Annotated[
            list[str] | None, Body(description="Tags to remove from the documents.")
        ] = None,
    ) -> dict[str, bool]:
        """Add tags to, or remove tags from, several documents at once."""
        project = project_from_id(project_id)

        # all the runs we need to tag
        doc_ids_set: set[str] = set(document_ids)
        docs_found_set: set[str] = set()

        batch_size = 500
        for i in range(0, len(document_ids), batch_size):
            # release the event loop to prevent blocking other operations for too long
            await asyncio.sleep(0)

            batch_doc_ids = document_ids[i : i + batch_size]
            batch_docs = Document.from_ids_and_parent_path(
                set(batch_doc_ids), project.path
            )
            docs_found_set.update(batch_docs.keys())

            for document in batch_docs.values():
                modified = False
                if remove_tags and any(
                    tag in (document.tags or []) for tag in remove_tags
                ):
                    document.tags = list(
                        set(
                            tag
                            for tag in (document.tags or [])
                            if tag not in remove_tags
                        )
                    )
                    modified = True
                if add_tags and any(
                    tag not in (document.tags or []) for tag in add_tags
                ):
                    document.tags = list(set((document.tags or []) + add_tags))
                    modified = True
                if modified:
                    document.save_to_file()

        # all the runs we needed to tag minus the runs we did tag
        failed_documents = list(doc_ids_set - docs_found_set)
        if failed_documents:
            raise HTTPException(
                status_code=500,
                detail={
                    "failed_documents": failed_documents,
                    "error": "Documents not found",
                },
            )
        return {"success": True}

    @app.post(
        "/api/projects/{project_id}/create_extractor_config",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_extractor_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: CreateExtractorConfigRequest,
    ) -> ExtractorConfig:
        """Create an extractor config: how documents are turned into text (model,
        prompts, output format)."""
        project = project_from_id(project_id)

        properties = request.get_properties()

        extractor_config = ExtractorConfig(
            parent=project,
            name=string_to_valid_name(request.name or generate_memorable_name()),
            description=request.description,
            model_provider_name=request.model_provider_name,
            model_name=request.model_name,
            output_format=request.output_format,
            passthrough_mimetypes=request.passthrough_mimetypes,
            extractor_type=properties["extractor_type"],
            properties=request.get_properties(),
            is_archived=False,
            provenance=request.provenance,
        )
        validate_provenance_or_400(
            extractor_config.provenance,
            extractor_config.id,
            ExtractorConfig,
            project.path,
        )
        extractor_config.save_to_file()

        return extractor_config

    @app.get(
        "/api/projects/{project_id}/extractor_configs",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_extractor_configs(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[ExtractorConfig]:
        """List the project's extractor configs."""
        project = project_from_id(project_id)
        return project.extractor_configs(readonly=True)

    @app.get(
        "/api/projects/{project_id}/extractor_configs/{extractor_config_id}",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_extractor_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        extractor_config_id: Annotated[
            str,
            Path(description="The unique identifier of the extractor configuration."),
        ],
    ) -> ExtractorConfig:
        """Get one extractor config."""
        project = project_from_id(project_id)
        extractor_config = ExtractorConfig.from_id_and_parent_path(
            extractor_config_id, project.path
        )
        if extractor_config is None:
            raise not_found_error(
                "Extractor config", extractor_config_id, "project's extractor configs"
            )
        return extractor_config

    @app.post(
        "/api/projects/{project_id}/rag_configs/{rag_config_id}/run_checked",
        tags=["Documents"],
        include_in_schema=False,
        openapi_extra=roles(DENY_AGENT, NO_MCP),
    )
    @no_write_lock
    async def run_checked_index(
        request: Request,
        project_id: str,
        rag_config_id: str,
        checked: CheckedIndexInputs,
    ) -> StreamingResponse:
        project = project_from_id(project_id)
        if get_rag_config_from_id(project, rag_config_id).is_archived:
            raise HTTPException(status_code=422, detail="The RAG config is archived.")
        save_context = build_save_context(request)

        async def runner_factory():
            return await build_rag_workflow_runner(
                project, rag_config_id, save_context=save_context, checked=checked
            )

        return await run_rag_workflow_runner_with_status(
            runner_factory, checked=checked
        )

    # JS SSE client (EventSource) doesn't work with POST requests, so we use GET, even though post would be better
    @app.get(
        "/api/projects/{project_id}/extractor_configs/{extractor_config_id}/run_extractor_config",
        tags=["Documents"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Run document extractor? This processes all documents and may take significant time."
            ),
            CHAT,
        ),
    )
    @no_write_lock
    async def run_extractor_config(
        request: Request,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        extractor_config_id: Annotated[
            str,
            Path(description="The unique identifier of the extractor configuration."),
        ],
        tags: Annotated[
            str | None,
            Query(description="Comma-separated list of tags to filter documents by."),
        ] = None,
        document_ids: Annotated[
            str | None,
            Query(
                description="Comma-separated list of document ids to filter by. Combined (AND) with tags when both are set."
            ),
        ] = None,
    ) -> StreamingResponse:
        """Extract the text of the project's documents with one extractor config.
        Streams progress as events."""
        save_context = build_save_context(request)
        target_tags: list[str] | None = None
        if tags:
            target_tags = parse_comma_separated_tags(tags)
        target_document_ids: list[str] | None = None
        if document_ids:
            target_document_ids = [
                doc_id.strip() for doc_id in document_ids.split(",") if doc_id.strip()
            ]
        # the extractor may also run as part of a RAG config run, and we cannot have concurrent runs or we risk
        # having duplicate extractions
        async with shared_async_lock_manager.acquire(
            f"docs:extract:{extractor_config_id}"
        ):
            project = project_from_id(project_id)
            extractor_config = ExtractorConfig.from_id_and_parent_path(
                extractor_config_id, project.path
            )
            if extractor_config is None:
                raise not_found_error(
                    "Extractor config",
                    extractor_config_id,
                    "project's extractor configs",
                )

            if extractor_config.is_archived:
                raise HTTPException(
                    status_code=422,
                    detail="Extractor config is archived. You must unarchive it to use it.",
                )

            documents = get_documents_filtered(
                project,
                exclude_extracted_by_extractor_config_id=extractor_config_id,
                target_tags=target_tags,
                target_document_ids=target_document_ids,
            )

            extractor_runner = ExtractorRunner(
                extractor_configs=[extractor_config],
                documents=documents,
                save_context=save_context,
            )

            return await run_extractor_runner_with_status(extractor_runner)

    @app.get(
        "/api/projects/{project_id}/documents/{document_id}/extractions",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_extractions(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
    ) -> list[ExtractionSummary]:
        """List a document's extractions, one per extractor config that ran on it."""
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")

        summaries: list[ExtractionSummary] = []
        for extraction in document.extractions(readonly=True):
            extractor_config = ExtractorConfig.from_id_and_parent_path(
                str(extraction.extractor_config_id), project.path
            )

            if not extractor_config:
                continue

            summaries.append(
                build_extraction_summary(
                    extraction=extraction,
                    output_content=await extraction.output_content() or "",
                    extractor_config=extractor_config,
                )
            )

        return summaries

    @app.get(
        "/api/projects/{project_id}/documents/{document_id}/extractions/{extraction_id}",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_extraction(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
        extraction_id: Annotated[
            str, Path(description="The unique identifier of the extraction.")
        ],
    ) -> ExtractionSummary:
        """Get one extraction of a document, with its text."""
        project = project_from_id(project_id)

        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")

        extraction = Extraction.from_id_and_parent_path(extraction_id, document.path)
        if not extraction:
            raise not_found_error("Extraction", extraction_id, "document's extractions")

        extractor_config = ExtractorConfig.from_id_and_parent_path(
            str(extraction.extractor_config_id), project.path
        )
        if not extractor_config:
            raise dangling_reference_error(
                "extraction", "extractor config", extraction.extractor_config_id
            )

        return build_extraction_summary(
            extraction=extraction,
            output_content=await extraction.output_content() or "",
            extractor_config=extractor_config,
        )

    @app.get(
        "/api/projects/{project_id}/documents/{document_id}/download",
        tags=["Documents"],
        openapi_extra=roles(DENY_AGENT, NO_MCP),
    )
    async def download_document_file(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
    ) -> FileResponse:
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")
        if not document.path:
            raise HTTPException(
                status_code=500,
                detail="Document path not found",
            )

        path = document.original_file.attachment.resolve_path(
            document.path.parent
        ).resolve()

        return FileResponse(path=path, filename=document.original_file.filename)

    @app.get(
        "/api/projects/{project_id}/documents/{document_id}/download_extraction/{extraction_id}",
        tags=["Documents"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def download_extraction(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
        extraction_id: Annotated[
            str, Path(description="The unique identifier of the extraction.")
        ],
    ) -> FileResponse:
        """Download an extraction's text as a file."""
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")
        extraction = Extraction.from_id_and_parent_path(extraction_id, document.path)
        if not extraction:
            raise not_found_error("Extraction", extraction_id, "document's extractions")
        if not extraction.output.path:
            raise HTTPException(
                status_code=500,
                detail="Extraction output path not found",
            )
        if not extraction.path:
            raise HTTPException(
                status_code=500,
                detail="Extraction path not found",
            )
        path = extraction.output.resolve_path(extraction.path.parent).resolve()
        return FileResponse(
            path=path,
            filename=extraction.output.path.name,
        )

    @no_write_lock
    @app.post(
        "/api/projects/{project_id}/documents/{document_id}/open_enclosing_folder",
        tags=["Documents"],
        openapi_extra=roles(DENY_AGENT, NO_MCP),
    )
    async def open_document_enclosing_folder(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
    ) -> OpenFileResponse:
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)

        if not document:
            raise not_found_error("Document", document_id, "project's documents")

        if not document.path:
            raise HTTPException(
                status_code=500,
                detail="Document path not found",
            )

        open_folder(document.path)

        return OpenFileResponse(path=str(document.path.parent))

    @app.post(
        "/api/projects/{project_id}/documents/delete",
        tags=["Documents"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def delete_documents(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_ids: Annotated[
            list[str], Body(description="List of document IDs to delete.")
        ],
    ) -> dict:
        """Delete several documents, with their extractions."""
        project = project_from_id(project_id)
        for document_id in document_ids:
            document = Document.from_id_and_parent_path(document_id, project.path)
            if not document:
                raise not_found_error("Document", document_id, "project's documents")

            document.delete()

        return {"message": f"Documents removed. IDs: {document_ids}"}

    @app.delete(
        "/api/projects/{project_id}/documents/{document_id}",
        tags=["Documents"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def delete_document(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
    ) -> dict:
        """Delete one document, with its extractions."""
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")

        document.delete()

        return {"message": f"Document removed. ID: {document_id}"}

    @app.get(
        "/api/projects/{project_id}/extractor_configs/{extractor_config_id}/progress",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_extraction_progress(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        extractor_config_id: Annotated[
            str,
            Path(description="The unique identifier of the extractor configuration."),
        ],
    ) -> ExtractionProgress:
        """Get how many of the project's documents an extractor config has extracted."""
        project = project_from_id(project_id)
        extractor_config = ExtractorConfig.from_id_and_parent_path(
            extractor_config_id, project.path
        )
        if extractor_config is None:
            raise not_found_error(
                "Extractor config", extractor_config_id, "project's extractor configs"
            )

        documents = project.documents(readonly=True)

        document_count_successful = 0
        for document in documents:
            extractions = document.extractions(readonly=True)
            if any(
                extraction.extractor_config_id == extractor_config_id
                for extraction in extractions
            ):
                document_count_successful += 1

        return ExtractionProgress(
            document_count_total=len(documents),
            document_count_successful=document_count_successful,
            extractor_config=extractor_config,
        )

    @app.post(
        "/api/projects/{project_id}/documents/{document_id}/extract",
        tags=["Documents"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Run document extraction? This processes the document and may take time."
            ),
            CHAT,
        ),
    )
    @no_write_lock
    async def extract_file(
        request: Request,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
        extractor_config_ids: Annotated[
            list[ID_TYPE] | None,
            Body(
                description="List of extractor config IDs to run. If None, all non-archived extractor configs are used."
            ),
        ] = None,
    ) -> StreamingResponse:
        """Extract one document's text with the given extractor configs, or all active
        ones. Streams progress."""
        save_context = build_save_context(request)
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")

        if extractor_config_ids is None:
            extractor_config_ids = [
                extractor_config.id
                for extractor_config in [
                    ec
                    for ec in project.extractor_configs(readonly=True)
                    if not ec.is_archived
                ]
                if not extractor_config.is_archived
            ]

        extractor_configs: list[ExtractorConfig] = []
        for extractor_config_id in extractor_config_ids:
            extractor_config = ExtractorConfig.from_id_and_parent_path(
                str(extractor_config_id), project.path
            )
            if extractor_config is None:
                raise not_found_error(
                    "Extractor config",
                    extractor_config_id,
                    "project's extractor configs",
                )
            extractor_configs.append(extractor_config)

        extractor_runner = ExtractorRunner(
            extractor_configs=extractor_configs,
            documents=[document],
            save_context=save_context,
        )

        return await run_extractor_runner_with_status(extractor_runner)

    @app.delete(
        "/api/projects/{project_id}/documents/{document_id}/extractions/{extraction_id}",
        tags=["Documents"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    async def delete_extraction(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
        extraction_id: Annotated[
            str, Path(description="The unique identifier of the extraction.")
        ],
    ) -> dict:
        """Delete one extraction of a document."""
        project = project_from_id(project_id)
        document = Document.from_id_and_parent_path(document_id, project.path)
        if not document:
            raise not_found_error("Document", document_id, "project's documents")

        # should not happen
        if document.path is None:
            raise HTTPException(
                status_code=500,
                detail="Document path not found",
            )

        extraction = Extraction.from_id_and_parent_path(extraction_id, document.path)
        if not extraction:
            raise not_found_error("Extraction", extraction_id, "document's extractions")
        extraction.delete()

        # there may be some cached partial extraction data in cache, which would be picked
        # up on the next extraction run for this file, so we need to clear it. The extraction
        # is already deleted at this point, so clearing the cache is best effort.
        try:
            extractor_config = (
                ExtractorConfig.from_id_and_parent_path(
                    extraction.extractor_config_id, project.path
                )
                if extraction.extractor_config_id is not None
                else None
            )
            if extractor_config is None:
                logger.warning(
                    "Skipped clearing extractor cache for document %s (extraction %s): extractor config %s not found",
                    document_id,
                    extraction_id,
                    extraction.extractor_config_id,
                )
            else:
                extractor = extractor_adapter_from_type(
                    extractor_config.extractor_type,
                    extractor_config,
                    filesystem_cache=TemporaryFilesystemCache.shared(),
                )
                await extractor.clear_cache_for_file_path(
                    document.original_file.attachment.resolve_path(document.path.parent)
                )
        except Exception as e:
            logger.warning(
                "Failed to clear extractor cache for document %s (extraction %s): %s",
                document_id,
                extraction_id,
                e,
                exc_info=True,
            )

        return {"message": f"Extraction removed. ID: {extraction_id}"}

    @app.patch(
        "/api/projects/{project_id}/extractor_configs/{extractor_config_id}",
        tags=["Documents"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to edit extractor config? Ensure you backup your project before allowing agentic edits."
            ),
            CHAT,
        ),
    )
    async def patch_extractor_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        extractor_config_id: Annotated[
            str,
            Path(description="The unique identifier of the extractor configuration."),
        ],
        request: PatchExtractorConfigRequest,
    ) -> dict:
        """Change an extractor config's name or description, or archive it."""
        project = project_from_id(project_id)
        extractor_config = ExtractorConfig.from_id_and_parent_path(
            extractor_config_id, project.path
        )

        if extractor_config is None:
            raise not_found_error(
                "Extractor config", extractor_config_id, "project's extractor configs"
            )

        if request.name is not None:
            extractor_config.name = request.name
        if request.description is not None:
            extractor_config.description = request.description
        if request.is_archived is not None:
            extractor_config.is_archived = request.is_archived

        extractor_config.save_to_file()

        return {"message": f"Extractor config updated. ID: {extractor_config_id}"}

    @app.post(
        "/api/projects/{project_id}/create_chunker_config",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_chunker_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: CreateChunkerConfigRequest,
    ) -> ChunkerConfig:
        """Create a chunker config: how extracted text is split into chunks for search."""
        project = project_from_id(project_id)

        # if semantic, validate that the referenced embedding config exists
        if request.properties.chunker_type == ChunkerType.SEMANTIC:
            embedding_config = EmbeddingConfig.from_id_and_parent_path(
                request.properties.embedding_config_id,  # type: ignore[possibly-missing-attribute]
                project.path,
            )
            if not embedding_config:
                raise not_found_error(
                    "Embedding config",
                    request.properties.embedding_config_id,  # type: ignore[possibly-missing-attribute]
                    "project's embedding configs",
                )

        chunker_config = ChunkerConfig(
            parent=project,
            name=string_to_valid_name(request.name or generate_memorable_name()),
            description=request.description,
            chunker_type=request.chunker_type,
            properties=request.get_properties_for_chunker_type(),
            provenance=request.provenance,
        )
        validate_provenance_or_400(
            chunker_config.provenance,
            chunker_config.id,
            ChunkerConfig,
            project.path,
        )
        chunker_config.save_to_file()

        return chunker_config

    @app.get(
        "/api/projects/{project_id}/chunker_configs",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_chunker_configs(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[ChunkerConfig]:
        """List the project's chunker configs."""
        project = project_from_id(project_id)
        return project.chunker_configs(readonly=True)

    @app.post(
        "/api/projects/{project_id}/create_embedding_config",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_embedding_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: CreateEmbeddingConfigRequest,
    ) -> EmbeddingConfig:
        """Create an embedding config: the embedding model and settings for search
        chunks."""
        project = project_from_id(project_id)
        if not project:
            raise HTTPException(
                status_code=404,
                detail="Project not found",
            )

        embedding_config = EmbeddingConfig(
            parent=project,
            name=string_to_valid_name(request.name or generate_memorable_name()),
            description=request.description,
            model_provider_name=request.model_provider_name,
            model_name=request.model_name,
            properties=request.properties,
            provenance=request.provenance,
        )
        validate_provenance_or_400(
            embedding_config.provenance,
            embedding_config.id,
            EmbeddingConfig,
            project.path,
        )
        embedding_config.save_to_file()

        return embedding_config

    @app.get(
        "/api/projects/{project_id}/embedding_configs",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_embedding_configs(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[EmbeddingConfig]:
        """List the project's embedding configs."""
        project = project_from_id(project_id)
        return project.embedding_configs(readonly=True)

    @app.post(
        "/api/projects/{project_id}/create_reranker_config",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_reranker_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: CreateRerankerConfigRequest,
    ) -> RerankerConfig:
        """Create a reranker config: the model that reorders search results."""
        project = project_from_id(project_id)

        reranker_config = RerankerConfig(
            parent=project,
            name=string_to_valid_name(request.name or generate_memorable_name()),
            description=request.description,
            top_n=request.top_n,
            model_provider_name=request.model_provider_name,
            model_name=request.model_name,
            properties=request.get_reranker_config_properties(),
            provenance=request.provenance,
        )
        validate_provenance_or_400(
            reranker_config.provenance,
            reranker_config.id,
            RerankerConfig,
            project.path,
        )
        reranker_config.save_to_file()

        return reranker_config

    @app.get(
        "/api/projects/{project_id}/reranker_configs",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_reranker_configs(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[RerankerConfig]:
        """List the project's reranker configs."""
        project = project_from_id(project_id)
        return project.reranker_configs(readonly=True)

    @app.get(
        "/api/projects/{project_id}/embedding_configs/{embedding_config_id}",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_embedding_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        embedding_config_id: Annotated[
            str,
            Path(description="The unique identifier of the embedding configuration."),
        ],
    ) -> EmbeddingConfig:
        """Get one embedding config."""
        project = project_from_id(project_id)
        embedding_config = EmbeddingConfig.from_id_and_parent_path(
            embedding_config_id, project.path
        )
        if embedding_config is None:
            raise not_found_error(
                "Embedding config", embedding_config_id, "project's embedding configs"
            )
        return embedding_config

    @app.post(
        "/api/projects/{project_id}/create_vector_store_config",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_vector_store_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: CreateVectorStoreConfigRequest,
    ) -> VectorStoreConfig:
        """Create a vector store config: the index type and search settings for RAG."""
        project = project_from_id(project_id)
        vector_store_config = VectorStoreConfig(
            parent=project,
            name=string_to_valid_name(request.name or generate_memorable_name()),
            description=request.description,
            store_type=request.store_type,
            properties=request.get_properties_for_store_type(),
            provenance=request.provenance,
        )
        validate_provenance_or_400(
            vector_store_config.provenance,
            vector_store_config.id,
            VectorStoreConfig,
            project.path,
        )
        vector_store_config.save_to_file()

        return vector_store_config

    @app.get(
        "/api/projects/{project_id}/vector_store_configs",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_vector_store_configs(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[VectorStoreConfig]:
        """List the project's vector store configs."""
        project = project_from_id(project_id)
        return project.vector_store_configs(readonly=True)

    @app.patch(
        "/api/projects/{project_id}/rag_configs/{rag_config_id}",
        tags=["Documents"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to edit RAG config? Ensure you backup your project before allowing agentic edits."
            ),
            CHAT,
        ),
    )
    async def update_rag_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        rag_config_id: Annotated[
            str, Path(description="The unique identifier of the RAG configuration.")
        ],
        request: UpdateRagConfigRequest,
    ) -> RagConfig:
        """Change a RAG config's name, description or archived flag."""
        project = project_from_id(project_id)
        rag_config = get_rag_config_from_id(project, rag_config_id)
        if request.name is not None:
            rag_config.name = request.name
        if request.description is not None:
            rag_config.description = request.description
        if request.is_archived is not None:
            rag_config.is_archived = request.is_archived
        rag_config.save_to_file()
        return rag_config

    @app.post(
        "/api/projects/{project_id}/rag_configs/create_rag_config",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def create_rag_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: CreateRagConfigRequest,
    ) -> RagConfig:
        """Create a RAG config from an extractor, chunker, embedding and vector store
        config. It becomes a search tool."""
        project = project_from_id(project_id)

        # check that the extractor, chunker, and embedding configs exist
        extractor_config = ExtractorConfig.from_id_and_parent_path(
            str(request.extractor_config_id), project.path
        )
        if not extractor_config:
            raise not_found_error(
                "Extractor config",
                request.extractor_config_id,
                "project's extractor configs",
            )
        chunker_config = ChunkerConfig.from_id_and_parent_path(
            str(request.chunker_config_id), project.path
        )
        if not chunker_config:
            raise not_found_error(
                "Chunker config", request.chunker_config_id, "project's chunker configs"
            )
        embedding_config = EmbeddingConfig.from_id_and_parent_path(
            str(request.embedding_config_id), project.path
        )
        if not embedding_config:
            raise not_found_error(
                "Embedding config",
                request.embedding_config_id,
                "project's embedding configs",
            )

        vector_store_config = VectorStoreConfig.from_id_and_parent_path(
            str(request.vector_store_config_id), project.path
        )
        if not vector_store_config:
            raise not_found_error(
                "Vector store config",
                request.vector_store_config_id,
                "project's vector store configs",
            )

        reranker_config = None
        has_reranker = request.reranker_config_id is not None
        if has_reranker:
            reranker_config = RerankerConfig.from_id_and_parent_path(
                str(request.reranker_config_id), project.path
            )
            if not reranker_config:
                raise not_found_error(
                    "Reranker config",
                    request.reranker_config_id,
                    "project's reranker configs",
                )

        rag_config = RagConfig(
            parent=project,
            name=string_to_valid_name(request.name or generate_memorable_name()),
            description=request.description,
            tool_name=request.tool_name,
            tool_description=request.tool_description,
            extractor_config_id=extractor_config.id,
            chunker_config_id=chunker_config.id,
            embedding_config_id=embedding_config.id,
            vector_store_config_id=vector_store_config.id,
            reranker_config_id=reranker_config.id if reranker_config else None,
            tags=request.tags,
            provenance=request.provenance,
        )
        validate_provenance_or_400(
            rag_config.provenance,
            rag_config.id,
            RagConfig,
            project.path,
        )
        rag_config.save_to_file()

        return rag_config

    @app.get(
        "/api/projects/{project_id}/rag_configs",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN),
    )
    async def get_rag_configs(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> list[RagConfigWithSubConfigs]:
        """List the project's RAG configs, each with its sub-configs."""
        project = project_from_id(project_id)

        rag_configs: list[RagConfigWithSubConfigs] = []
        for rag_config in project.rag_configs(readonly=True):
            extractor_config = ExtractorConfig.from_id_and_parent_path(
                str(rag_config.extractor_config_id), project.path
            )
            if not extractor_config:
                raise dangling_reference_error(
                    "RAG config", "extractor config", rag_config.extractor_config_id
                )

            chunker_config = ChunkerConfig.from_id_and_parent_path(
                str(rag_config.chunker_config_id), project.path
            )
            if not chunker_config:
                raise dangling_reference_error(
                    "RAG config", "chunker config", rag_config.chunker_config_id
                )

            embedding_config = EmbeddingConfig.from_id_and_parent_path(
                str(rag_config.embedding_config_id), project.path
            )
            if not embedding_config:
                raise dangling_reference_error(
                    "RAG config", "embedding config", rag_config.embedding_config_id
                )

            vector_store_config = VectorStoreConfig.from_id_and_parent_path(
                str(rag_config.vector_store_config_id), project.path
            )
            if not vector_store_config:
                raise dangling_reference_error(
                    "RAG config",
                    "vector store config",
                    rag_config.vector_store_config_id,
                )

            reranker_config = None
            has_reranker = rag_config.reranker_config_id is not None
            if has_reranker:
                reranker_config = RerankerConfig.from_id_and_parent_path(
                    str(rag_config.reranker_config_id), project.path
                )
                if not reranker_config:
                    raise dangling_reference_error(
                        "RAG config", "reranker config", rag_config.reranker_config_id
                    )

            rag_configs.append(
                RagConfigWithSubConfigs(
                    id=rag_config.id,
                    name=rag_config.name,
                    description=rag_config.description,
                    tool_name=rag_config.tool_name,
                    tool_description=rag_config.tool_description,
                    tags=rag_config.tags,
                    created_at=rag_config.created_at,
                    created_by=rag_config.created_by,
                    is_archived=rag_config.is_archived,
                    extractor_config=extractor_config,
                    chunker_config=chunker_config,
                    embedding_config=embedding_config,
                    vector_store_config=vector_store_config,
                    reranker_config=reranker_config,
                    provenance=rag_config.provenance,
                )
            )

        return rag_configs

    @app.get(
        "/api/projects/{project_id}/rag_configs/{rag_config_id}",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN),
    )
    async def get_rag_config(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        rag_config_id: Annotated[
            str, Path(description="The unique identifier of the RAG configuration.")
        ],
    ) -> RagConfigWithSubConfigs:
        """Get one RAG config with its sub-configs."""
        project = project_from_id(project_id)
        rag_config = get_rag_config_from_id(project, rag_config_id)
        extractor_config = ExtractorConfig.from_id_and_parent_path(
            str(rag_config.extractor_config_id), project.path
        )
        if not extractor_config:
            raise dangling_reference_error(
                "RAG config", "extractor config", rag_config.extractor_config_id
            )

        chunker_config = ChunkerConfig.from_id_and_parent_path(
            str(rag_config.chunker_config_id), project.path
        )
        if not chunker_config:
            raise dangling_reference_error(
                "RAG config", "chunker config", rag_config.chunker_config_id
            )

        embedding_config = EmbeddingConfig.from_id_and_parent_path(
            str(rag_config.embedding_config_id), project.path
        )
        if not embedding_config:
            raise dangling_reference_error(
                "RAG config", "embedding config", rag_config.embedding_config_id
            )

        vector_store_config = VectorStoreConfig.from_id_and_parent_path(
            str(rag_config.vector_store_config_id), project.path
        )
        if not vector_store_config:
            raise dangling_reference_error(
                "RAG config", "vector store config", rag_config.vector_store_config_id
            )

        reranker_config = None
        has_reranker = rag_config.reranker_config_id is not None
        if has_reranker:
            reranker_config = RerankerConfig.from_id_and_parent_path(
                str(rag_config.reranker_config_id), project.path
            )
            if not reranker_config:
                raise dangling_reference_error(
                    "RAG config", "reranker config", rag_config.reranker_config_id
                )

        return RagConfigWithSubConfigs(
            id=rag_config.id,
            name=rag_config.name,
            description=rag_config.description,
            tool_name=rag_config.tool_name,
            tool_description=rag_config.tool_description,
            created_at=rag_config.created_at,
            created_by=rag_config.created_by,
            is_archived=rag_config.is_archived,
            extractor_config=extractor_config,
            chunker_config=chunker_config,
            embedding_config=embedding_config,
            vector_store_config=vector_store_config,
            reranker_config=reranker_config,
            tags=rag_config.tags,
            provenance=rag_config.provenance,
        )

    # JS SSE client (EventSource) doesn't work with POST requests, so we use GET, even though post would be better
    @app.get(
        "/api/projects/{project_id}/rag_configs/{rag_config_id}/run",
        tags=["Documents"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Run RAG config indexing? This re-indexes documents and may take time."
            ),
            CHAT,
        ),
    )
    @no_write_lock
    async def run_rag_config(
        request: Request,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        rag_config_id: Annotated[
            str, Path(description="The unique identifier of the RAG configuration.")
        ],
    ) -> StreamingResponse:
        """Build a RAG config's search index: extract, chunk, embed and index the
        documents. Streams progress."""
        project = project_from_id(project_id)

        rag_config = get_rag_config_from_id(project, rag_config_id)
        if rag_config.is_archived:
            raise HTTPException(
                status_code=422,
                detail="This RAG configuration is archived. You must unarchive it to use it.",
            )

        save_context = build_save_context(request)

        async def runner_factory():
            return await build_rag_workflow_runner(
                project, rag_config_id, save_context=save_context
            )

        # the workflow runner handles locking
        return await run_rag_workflow_runner_with_status(runner_factory)

    @no_write_lock
    @app.post(
        "/api/projects/{project_id}/rag_configs/progress",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_rag_config_progress(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        request: GetRagConfigProgressRequest,
    ) -> Dict[str, RagProgress]:
        """Get how far the index of each RAG config is built, for some or all of the
        project's RAG configs."""
        project = project_from_id(project_id)
        rag_configs: list[RagConfig] = []

        if request.rag_config_ids:
            for rag_config_id in request.rag_config_ids:
                rag_config = RagConfig.from_id_and_parent_path(
                    rag_config_id, project.path
                )
                if rag_config is None:
                    continue
                rag_configs.append(rag_config)

            if not rag_configs:
                return {}
        else:
            rag_configs = project.rag_configs(readonly=True)

        progress_map: Dict[
            str, RagProgress
        ] = await compute_current_progress_for_rag_configs(project, rag_configs)
        return progress_map

    @no_write_lock
    @app.post(
        "/api/projects/{project_id}/rag_configs/{rag_config_id}/search",
        tags=["Documents"],
        openapi_extra=roles(
            ALLOW_AGENT, CHAT, TUNER_BUILD, TUNER_PLAN, eval_data=EvalData.RAG
        ),
    )
    async def search_rag_config(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        rag_config_id: Annotated[
            str, Path(description="The unique identifier of the RAG configuration.")
        ],
        request: RagSearchRequest,
    ) -> RagSearchResponse:
        """Search the vector store associated with a RAG config."""
        project = project_from_id(project_id)

        # Get the RAG config and associated configs
        rag_config = RagConfig.from_id_and_parent_path(rag_config_id, project.path)
        if rag_config is None:
            raise not_found_error("RAG config", rag_config_id, "project's RAG configs")

        if rag_config.is_archived:
            raise HTTPException(
                status_code=422,
                detail="This RAG configuration is archived. You must unarchive it to use it.",
            )

        # Empty query - return empty results
        if not request.query.strip():
            return RagSearchResponse(results=[])

        await access.require_safe_retrieval(project, rag_config)

        # we do a tool call to have the exact same behavior as during a live LLM tool call
        rag_tool = tool_from_id(
            f"{RAG_TOOL_ID_PREFIX}{rag_config_id}",
            task=Task(
                name="Fake RAG Search",
                instruction="This is a dummy task to match the params expected by the tool_from_id factory, but is not a real task.",
                parent=project,
            ),
        )
        if not isinstance(rag_tool, RagTool):
            raise HTTPException(
                status_code=400,
                detail="Retrieved RAG tool is not a RagTool",
            )

        try:
            search_results = await rag_tool.search(query=request.query)
        except Exception as e:
            logger.error(f"Search failed: {e}")
            raise HTTPException(
                status_code=500,
                detail=access.search_failure_detail(e),
            )

        await access.require_retrieved_chunks(search_results)
        return RagSearchResponse(results=search_results)

    @app.get(
        "/api/projects/{project_id}/check_library_state",
        tags=["Documents"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def check_library_state(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
    ) -> DocumentLibraryState:
        """Check whether the project's document library is empty."""
        project = project_from_id(project_id)
        documents = project.documents(readonly=True)
        return DocumentLibraryState(is_empty=len(documents) == 0)

    @app.post(
        "/api/projects/{project_id}/extractor_configs/{extractor_config_id}/documents/{document_id}/ephemeral_split",
        tags=["Documents"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Run ephemeral document split? This triggers backend processing."
            ),
            CHAT,
        ),
    )
    async def ephemeral_split_document(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        extractor_config_id: Annotated[
            str,
            Path(description="The unique identifier of the extractor configuration."),
        ],
        document_id: Annotated[
            str, Path(description="The unique identifier of the document.")
        ],
        request: EphemeralSplitRequest,
    ) -> EphemeralSplitResponse:
        """Return chunks for a document extraction using FixedWindowChunker without persisting.

        If chunk_size is None, return a single chunk with the full extraction output.
        chunk_overlap defaults to 0 when not provided.
        """
        project = project_from_id(project_id)

        extractor_config = ExtractorConfig.from_id_and_parent_path(
            extractor_config_id, project.path
        )
        if extractor_config is None:
            raise not_found_error(
                "Extractor config", extractor_config_id, "project's extractor configs"
            )

        document = Document.from_id_and_parent_path(document_id, project.path)
        if document is None:
            raise not_found_error("Document", document_id, "project's documents")

        # Find the latest extraction for this extractor config
        extractions = [
            e
            for e in document.extractions(readonly=True)
            if e.extractor_config_id == extractor_config_id
        ]
        if not extractions:
            raise HTTPException(
                status_code=404, detail="No extraction found for document and extractor"
            )

        extraction = sorted(extractions, key=lambda e: e.created_at, reverse=True)[0]
        output_text = await extraction.output_content() or ""

        # chunk_size is None - return a single chunk with the full extraction output
        if request.chunk_size is None:
            return EphemeralSplitResponse(
                chunks=[EphemeralSplitChunk(id=str(extraction.id), text=output_text)]
            )

        chunker_config = ChunkerConfig(
            name="ephemeral-fixed-window",
            chunker_type=ChunkerType.FIXED_WINDOW,
            properties=FixedWindowChunkerProperties(
                chunker_type=ChunkerType.FIXED_WINDOW,
                chunk_size=request.chunk_size,
                chunk_overlap=request.chunk_overlap or 0,
            ),
        )

        chunker = chunker_adapter_from_type(ChunkerType.FIXED_WINDOW, chunker_config)
        result = await chunker.chunk(output_text)

        chunks = [
            EphemeralSplitChunk(id=str(i), text=chunk.text)
            for i, chunk in enumerate(result.chunks)
        ]
        return EphemeralSplitResponse(chunks=chunks)

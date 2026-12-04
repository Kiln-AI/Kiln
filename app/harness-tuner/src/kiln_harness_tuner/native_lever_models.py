"""Validated inputs and results for trusted tuner build workflows."""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypeVar

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from kiln_harness_tuner.input_transform import TEMPLATE_MAX_CHARS
from kiln_harness_tuner.kiln_names import kiln_name

M = TypeVar("M", bound=BaseModel)


KilnName120 = Annotated[str, BeforeValidator(lambda v: kiln_name(str(v), 120))]


class Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


def project(model: type[M], source: Any, **overrides: Any) -> M:
    """`model` built from the named fields of `source` only — nested models
    must be passed in `overrides`, already projected."""
    src = source if isinstance(source, dict) else {}
    values = {
        name: src.get(name)
        for name in model.model_fields
        if name in src and name not in overrides
    }
    values.update(overrides)
    return model.model_validate(values)


class RagPart(Out):
    """One stage of a RAG config: the extractor, chunker, embedding, vector
    store or reranker. `id` is what `create_rag_config` takes to use the
    part again."""

    id: str | None = None
    name: str | None = None
    description: str | None = None
    extractor_type: str | None = None
    chunker_type: str | None = None
    store_type: str | None = None
    output_format: str | None = None
    model_provider_name: str | None = None
    model_name: str | None = None
    top_n: int | None = None
    properties: dict[str, Any] = {}


class RagConfigView(Out):
    """A RAG config, which a `kiln_tool::rag::<id>` search tool runs."""

    id: str | None = None
    name: str | None = None
    description: str | None = None
    tool_name: str | None = None
    tool_description: str | None = None
    is_archived: bool | None = None
    # The document tags the config indexes; none means every document.
    tags: list[str] | None = None
    extractor: RagPart | None = None
    chunker: RagPart | None = None
    embedding: RagPart | None = None
    vector_store: RagPart | None = None
    reranker: RagPart | None = None


class RagPartOption(RagPart):
    """A part of the project that a new RAG config can use again."""

    # RAG configs of the project that use the part.
    used_by: list[str] = []
    created_by_this_run: bool = False
    # Extractor configs only: how many documents of the library have an
    # extraction for it. A new RAG config indexes only such documents.
    extracted_documents: int | None = None
    # Extractor configs only: whether a new RAG config may use it under
    # the model policy, and why not.
    allowed: bool | None = None
    note: str | None = None


class RagModelOption(Out):
    """An embedding or reranker model that Kiln offers, and whether a new
    RAG config of this run may use it."""

    model_provider_name: str
    model_name: str
    name: str | None = None
    allowed: bool = True
    note: str | None = None  # why it is refused
    n_dimensions: int | None = None
    max_input_tokens: int | None = None
    suggested_for_chunk_embedding: bool | None = None
    deprecated: bool | None = None


class RagParts(Out):
    """What a new RAG config can be made from. The tuner creates chunker,
    embedding, vector store (search type) and reranker configs. It creates
    no extractor config and starts no extraction."""

    documents: int = 0
    # tag -> how many documents carry it.
    document_tags: dict[str, int] = {}
    extractors: list[RagPartOption] = []
    chunkers: list[RagPartOption] = []
    embeddings: list[RagPartOption] = []
    vector_stores: list[RagPartOption] = []
    rerankers: list[RagPartOption] = []
    embedding_models: list[RagModelOption] = []
    reranker_models: list[RagModelOption] = []
    created_this_run: int = 0
    max_created_per_run: int = 0
    index_max_bytes: int = 0
    note: str = ""


class RagIndexView(Out):
    """The state of a RAG config's index. `complete`: every document went
    through every step and every chunk is in the index."""

    rag_config_id: str
    complete: bool = False
    documents: int = 0
    documents_done: int = 0
    chunks: int = 0
    chunks_indexed: int = 0
    errors: list[str] = []
    note: str | None = None


class RagConfigCreated(Out):
    """A RAG config this run created. Attach `tool_id` in
    `tools_config.tools` of a new run config."""

    tool_id: str
    rag_config: RagConfigView
    # part -> the id of the config this call created for it.
    created_parts: dict[str, str] = {}
    index: RagIndexView
    # What the index sent to the embedding model, counted before the call.
    paid_documents: int = 0
    paid_bytes: int = 0
    # The document check: what was read, and a flag when a document holds
    # the expected output of an eval item.
    document_check: str | None = None
    note: str | None = None


class SubAgentCreated(Out):
    """A sub-agent this run created: its task, the run config its tool
    pins, and the tool. `tool_id` is what a run config of the subject task
    attaches in `tools_config.tools`."""

    tool_id: str
    tool_name: str
    tool_description: str
    task_id: str
    run_config_id: str
    model_name: str | None = None
    model_provider_name: str | None = None
    note: str = ""


Id = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:\-]+$")


Tag = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_\-]+$")


OptionalId = Field(
    default=None, min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:\-]+$"
)


class NoArgs(In):
    pass


class ById(In):
    id: str = Id


ModelId = Field(min_length=1, max_length=200)


class NewChunker(In):
    """A new chunker config. `fixed_window`: `chunk_size` and
    `chunk_overlap`. `semantic`: `buffer_size` and
    `breakpoint_percentile_threshold`; it finds the breaks with the RAG
    config's embedding model."""

    chunker_type: Literal["fixed_window", "semantic"]
    chunk_size: int | None = Field(default=None, ge=16, le=8192)
    chunk_overlap: int | None = Field(default=None, ge=0, le=4096)
    buffer_size: int | None = Field(default=None, ge=1, le=10)
    breakpoint_percentile_threshold: int | None = Field(default=None, ge=1, le=99)

    @model_validator(mode="after")
    def _fields_of_the_type(self) -> NewChunker:
        if self.chunker_type == "fixed_window":
            if self.chunk_size is None or self.chunk_overlap is None:
                raise ValueError(
                    "a fixed_window chunker needs chunk_size and chunk_overlap"
                )
            if self.chunk_overlap >= self.chunk_size:
                raise ValueError("chunk_overlap must be less than chunk_size")
        elif self.buffer_size is None or self.breakpoint_percentile_threshold is None:
            raise ValueError(
                "a semantic chunker needs buffer_size and"
                " breakpoint_percentile_threshold"
            )
        return self


class NewEmbedding(In):
    model_provider_name: str = Field(min_length=1, max_length=100)
    model_name: str = ModelId
    dimensions: int | None = Field(default=None, ge=1, le=16_384)


class NewSearch(In):
    """A new vector store config: the search type, and how many chunks one
    search returns."""

    store_type: Literal["lancedb_fts", "lancedb_hybrid", "lancedb_vector"]
    similarity_top_k: int = Field(ge=1, le=50)


class NewReranker(In):
    model_provider_name: str = Field(min_length=1, max_length=100)
    model_name: str = ModelId
    top_n: int = Field(ge=1, le=50)


class RagConfigCreate(In):
    """A new RAG config from parts. The extractor is a config of the
    project. Each other part is a config of the project (its id) or a new
    one: give exactly one of the two. The reranker is optional."""

    name: KilnName120 = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    tool_name: str = Field(max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    tool_description: str = Field(min_length=1, max_length=128)
    extractor_config_id: str = Id
    chunker_config_id: str | None = OptionalId
    new_chunker: NewChunker | None = None
    embedding_config_id: str | None = OptionalId
    new_embedding: NewEmbedding | None = None
    vector_store_config_id: str | None = OptionalId
    new_search: NewSearch | None = None
    reranker_config_id: str | None = OptionalId
    new_reranker: NewReranker | None = None
    # The document tags to index; none means every document.
    tags: list[Annotated[str, Tag]] | None = Field(
        default=None, min_length=1, max_length=20
    )
    provenance: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _one_source_per_part(self) -> RagConfigCreate:
        for part, existing, new in (
            ("chunker", self.chunker_config_id, self.new_chunker),
            ("embedding", self.embedding_config_id, self.new_embedding),
            ("search", self.vector_store_config_id, self.new_search),
        ):
            if (existing is None) == (new is None):
                raise ValueError(
                    f"give exactly one of the existing {part} config's id and"
                    f" a new {part}"
                )
        if self.reranker_config_id is not None and self.new_reranker is not None:
            raise ValueError("give at most one of reranker_config_id and new_reranker")
        return self


class InputTransformValidate(In):
    template: str = Field(
        min_length=1,
        max_length=TEMPLATE_MAX_CHARS,
        description=(
            "The Jinja2 template of an input transform. It reads one "
            "variable, `input`: the task input."
        ),
    )
    item_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="The train item whose rendered text `sample` shows. For a shared ID use eval_input:ID or task_run:ID.",
    )


class RenderFailure(Out):
    item_id: str
    error: str


class InputTransformValidation(Out):
    valid: bool = Field(description="Kiln compiles the template.")
    error: str | None = Field(
        default=None, description="Kiln's compile error, when it is not valid."
    )
    applies: bool = Field(
        default=True,
        description=(
            "False on a multi-turn task: create_run_config refuses a new "
            "template there."
        ),
    )
    train_items_rendered: int = Field(
        default=0, description="How many train inputs the template was rendered on."
    )
    render_failure_count: int = Field(
        default=0,
        description=(
            "How many of them the template fails on. create_run_config "
            "refuses a template that fails on a train input."
        ),
    )
    render_failures: list[RenderFailure] = []
    sample_item_id: str | None = None
    sample: str | None = Field(
        default=None,
        description=(
            "The first user message the model would read for the train item "
            "`sample_item_id`: the rendered template."
        ),
    )
    note: str | None = None


SubAgentToolName = Field(
    min_length=1,
    max_length=64,
    pattern=r"^[a-z][a-z0-9_]*$",
    description=(
        "The function name the subject model calls: snake_case, a letter"
        " first, at most 64 characters."
    ),
)


class SubAgentCreate(In):
    """A sub-agent: a new single-turn task in the subject's project, one
    run config on it, and the `kiln_task::` tool that calls it."""

    name: KilnName120 = Field(
        min_length=1, max_length=120, description="The name of the sub-agent's task."
    )
    description: str | None = Field(default=None, max_length=1500)
    tool_name: str = SubAgentToolName
    tool_description: str = Field(
        min_length=1,
        max_length=128,
        description=(
            "What the subject model reads to decide when to call the"
            " sub-agent. Kiln allows at most 128 characters."
        ),
    )
    instruction: str = Field(
        min_length=1,
        max_length=100_000,
        description="The sub-agent's prompt: the instruction of its task.",
    )
    thinking_instruction: str | None = Field(default=None, max_length=20_000)
    input_json_schema: dict[str, Any] | None = Field(
        default=None,
        description=(
            "An object schema: its properties are the tool's parameters."
            " Absent: the tool has one string parameter, `input`."
        ),
    )
    output_json_schema: dict[str, Any] | None = Field(
        default=None,
        description=(
            "An object schema: the fixed form of what the sub-agent returns."
            " Absent: it returns plain text."
        ),
    )
    run_config_properties: dict[str, Any] = Field(
        description=(
            "The sub-agent's run config, as for create_run_config: at least"
            " model_name, model_provider_name and structured_output_mode."
            " prompt_id defaults to simple_prompt_builder, which sends the"
            " instruction."
        )
    )
    provenance: dict[str, Any] | None = None

    @field_validator("tool_name")
    @classmethod
    def _kiln_tool_name(cls, value: str) -> str:
        if value.endswith("_") or "__" in value:
            raise ValueError("tool_name cannot end with `_` or contain `__`")
        return value

    @field_validator("input_json_schema", "output_json_schema")
    @classmethod
    def _object_schema(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None and (
            value.get("type") != "object"
            or not isinstance(value.get("properties"), dict)
        ):
            raise ValueError('the schema must be an object schema with "properties"')
        return value


class Archive(In):
    id: str = Id
    archived: bool = True


class PythonToolBuild(In):
    """Test a new Kiln task tool on the supplied example before saving it."""

    name: KilnName120 = Field(min_length=1, max_length=120)
    tool_function_name: str = SubAgentToolName
    tool_description: str = Field(min_length=1, max_length=2048)
    parameters_schema: dict[str, Any]
    code: str = Field(min_length=1, max_length=100_000)
    timeout_seconds: int = Field(default=15, ge=1, le=60)
    tool_allowlist: list[str] = Field(default_factory=list, max_length=32)
    params: dict[str, Any]
    expected_output: str = Field(max_length=8192)
    reason: str = Field(min_length=1, max_length=1000)


class PythonToolBuilt(Out):
    tool_id: str
    sample_output: str


class WorkflowRequest(In):
    """An intermediate request in the role's structured response."""

    workflow: Literal[
        "retrieval_parts",
        "build_retrieval",
        "retry_index",
        "archive_retrieval",
        "build_sub_agent",
        "build_python_tool",
        "preview_transform",
    ]
    arguments: dict[str, Any]

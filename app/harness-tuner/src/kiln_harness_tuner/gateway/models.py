"""The gateway's own request and response models.

Every answer an agent gets is one of the response models below, built by
copying NAMED fields out of a Kiln response (`project`). A field Kiln adds
tomorrow, or any field not named here, cannot reach an agent: the models
forbid extra fields, and nothing is ever forwarded whole.

Every request is one of the request models: typed, bounded, and validated
before any Kiln call is made.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypeVar

from kiln_ai.datamodel.provenance import KilnArtifactProvenance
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
from kiln_harness_tuner.schemas import CandidateValTable

M = TypeVar("M", bound=BaseModel)


# Kiln refuses names with `.`, `,`, `:` and the like (HTTP 422). An agent's
# name is made valid here rather than refused, so no create is lost to it.
KilnName120 = Annotated[str, BeforeValidator(lambda v: kiln_name(str(v), 120))]
KilnName32 = Annotated[str, BeforeValidator(lambda v: kiln_name(str(v), 32))]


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


# ------------------------------------------------------------------ outputs

JsonScalar = str | int | float | bool | None


class Pong(Out):
    ok: bool


class Requirement(Out):
    name: str | None = None
    instruction: str | None = None
    priority: int | None = None


class TaskView(Out):
    id: str | None = None
    name: str | None = None
    description: str | None = None
    instruction: str | None = None
    thinking_instruction: str | None = None
    requirements: list[Requirement] = []
    input_json_schema: str | None = None
    output_json_schema: str | None = None
    # "single_turn" or "multiturn". The input transform lever applies to a
    # single-turn task only.
    turn_mode: str | None = None


class RunConfigPrompt(Out):
    name: str | None = None
    prompt: str | None = None
    chain_of_thought_instructions: str | None = None


class RunConfigView(Out):
    id: str | None = None
    name: str | None = None
    description: str | None = None
    created_at: str | None = None
    model_name: str | None = None
    model_provider_name: str | None = None
    thinking_level: str | None = None
    prompt_id: str | None = None
    structured_output_mode: str | None = None
    temperature: float | None = None
    top_p: float | None = None
    tools: list[str] = []
    run_config_properties: dict[str, Any] = {}
    prompt: RunConfigPrompt | None = None  # the frozen prompt it runs with
    notes: list[str] = Field(
        default=[],
        description="From create_run_config only: what code set or found on"
        " the new run config, for example its structured_output_mode.",
    )


class RunConfigCreated(RunConfigView):
    """`create_run_config`'s answer: the new run config, and the parent's
    properties that the request left out and the gateway copied
    (`rc_inherit`)."""

    carried_properties: list[str] = []


class PromptView(Out):
    id: str | None = None
    name: str | None = None
    description: str | None = None
    prompt: str | None = None
    chain_of_thought_instructions: str | None = None
    created_at: str | None = None


class PromptText(Out):
    prompt_id: str | None = None
    prompt: str | None = None
    chain_of_thought_instructions: str | None = None


# ---- the model catalogue (`model_info`)

# ready: the Kiln server offers the pair and the model policy allows it.
# blocked_by_policy: offered, and the policy refuses it. not_offered: the
# provider is connected, but not with this model. not_connected: the server
# offers nothing on the provider.
ModelStatus = Literal["ready", "blocked_by_policy", "not_offered", "not_connected"]


CatalogSourceState = Literal["ok", "unavailable"]
PER_MTOK = "USD per million tokens"
MEDIAN = f"{PER_MTOK}: the median price across the providers on models.dev"
UNTESTED = (
    "Kiln has not tested this model, usually one a user added. The supports_*"
    " fields do not apply."
)
KILN_FEATURED_RANK = "Kiln's ranking, 1 first."
REASONING_MODEL = (
    "The model reasons before it answers, also when that is always on (models.dev)."
)
HAS_THINKING_LEVELS = (
    "At least one provider entry has thinking levels that a run config can set."
)


def _price(what: str) -> Any:
    return Field(default=None, description=f"{what}, {PER_MTOK}. Null: no price.")


class CatalogState(Out):
    """Which sources an answer has: `unavailable` is a source the run could
    not fetch, or that `--no-model-catalog` turned off."""

    kiln: CatalogSourceState
    models_dev: CatalogSourceState
    fetched_at: str | None = None


class ProviderEntryRow(Out):
    provider: str
    status: ModelStatus
    input_price: float | None = _price("Input price")
    output_price: float | None = _price("Output price")
    tags: list[str] = []
    deprecated: bool = False


class ModelRow(Out):
    model: str
    display_name: str
    family: str | None = None
    kiln_featured_rank: int | None = Field(default=None, description=KILN_FEATURED_RANK)
    tags: list[str] = []
    release_date: str | None = None
    context_window: int | None = None
    open_weights: bool | None = None
    reasoning_model: bool | None = Field(
        default=None,
        description=REASONING_MODEL,
    )
    has_thinking_levels: bool = Field(
        default=False,
        description=HAS_THINKING_LEVELS,
    )
    median_input_price: float | None = Field(default=None, description=MEDIAN)
    median_output_price: float | None = Field(default=None, description=MEDIAN)
    providers: list[ProviderEntryRow] = []


class ModelList(Out):
    catalog: CatalogState
    total: int  # the rows after the filters, on every page
    models: list[ModelRow] = []


class ProviderEntryDetails(Out):
    provider: str
    status: ModelStatus
    provider_model_id: str | None = Field(
        default=None, description="The provider's own id for the model."
    )
    deprecated: bool = False
    untested: bool = Field(default=False, description=UNTESTED)
    input_price: float | None = _price("Input price")
    output_price: float | None = _price("Output price")
    cache_read_price: float | None = _price("Cache read price")
    cache_write_price: float | None = _price("Cache write price")
    context_window: int | None = None
    max_output_tokens: int | None = None
    tags: list[str] = []
    supports_tools: bool | None = None
    supports_structured_output: bool | None = None
    supports_vision: bool | None = None
    supports_temperature: bool | None = None
    thinking_levels: list[str] = []
    default_thinking_level: str | None = None
    default_structured_output_mode: str | None = Field(
        default=None,
        description="Kiln's suggested default output mode for the pair. Kiln"
        " lists no other mode that the pair supports.",
    )
    kiln_suggested_for: list[str] = Field(
        default=[],
        description="Uses that Kiln suggests the model for: eval_judge,"
        " synthetic_data, document_extraction, synthetic_user.",
    )


class ModelDetailsView(Out):
    catalog: CatalogState
    model: str
    display_name: str
    family: str | None = None
    kiln_featured_rank: int | None = Field(default=None, description=KILN_FEATURED_RANK)
    editorial_notes: str | None = None
    agent_notes: str | None = None
    tags: list[str] = []
    release_date: str | None = None
    release_date_estimated: bool = Field(
        default=False,
        description="True: the date came from a match on the model's name only.",
    )
    knowledge_cutoff: str | None = None
    open_weights: bool | None = None
    reasoning_model: bool | None = Field(
        default=None,
        description=REASONING_MODEL,
    )
    has_thinking_levels: bool = Field(
        default=False,
        description=HAS_THINKING_LEVELS,
    )
    median_input_price: float | None = Field(default=None, description=MEDIAN)
    median_output_price: float | None = Field(default=None, description=MEDIAN)
    context_window: int | None = None
    max_output_tokens: int | None = None
    providers: list[ProviderEntryDetails] = []


class ProviderRow(Out):
    provider: str
    name: str | None = None
    status: Literal["connected", "not_connected"]
    ready_model_count: int = 0
    tags: list[str] = []
    notes: str | None = None


class ProviderList(Out):
    catalog: CatalogState
    providers: list[ProviderRow] = []


class ScoreView(Out):
    name: str | None = None
    type: str | None = None
    direction: str | None = None
    instruction: str | None = None


class EvalView(Out):
    id: str | None = None
    name: str | None = None
    description: str | None = None
    current_config_id: str | None = None
    output_scores: list[ScoreView] = []
    train_items: int = 0


class EvalConfigView(Out):
    id: str | None = None
    name: str | None = None
    config_type: str | None = None
    model_name: str | None = None
    model_provider: str | None = None
    properties: dict[str, Any] = {}


class SpecView(Out):
    id: str | None = None
    name: str | None = None
    definition: str | None = None
    priority: int | None = None
    status: str | None = None
    tags: list[str] = []
    eval_id: str | None = None


class TrainResultRow(Out):
    """One train result: the small fields, and the path of the
    trace file the gateway wrote. The trace is never in the answer: it is in
    `trace_path`, made for `Grep` and `Read` with a line range."""

    item_id: str
    eval_run_id: str | None = None
    scored_run_id: str | None = None
    scores: dict[str, float | None] = {}
    output_preview: str | None = None  # the first OUTPUT_PREVIEW_CHARS
    created_at: str | None = None
    task_cost_usd: float | None = None
    latency_ms: float | None = None
    # Set when the run calls a sub-agent: `latency_ms` is then null, and
    # `task_cost_usd` too unless the run holds the sub-agent's usage.
    usage_note: str | None = None
    skipped_reason: str | None = None  # set: the run was skipped, not scored
    skipped_detail: str | None = None
    trace_path: str | None = None
    trace_summary: str | None = None  # turns, tool calls, tool errors, reply


class TrainResults(Out):
    eval_id: str
    eval_config_id: str
    run_config_id: str
    rows: list[TrainResultRow] = []
    dropped: int = 0  # rows not provably train, never shown
    total: int = 0  # train rows that match the request, on every page
    offset: int = 0
    next_offset: int | None = None  # set: call again with offset=next_offset
    stats_path: str | None = None  # _stats.md of the run config
    traces_dir: str | None = None


class MatchingSuccess(Out):
    """A train item of the same kind that the same run config PASSES on the
    same eval. `match` says in what way it is of the same kind: the same
    expected output, shared tags, or the closest input."""

    item_id: str
    match: str
    input: str | None = None  # the first part
    output: str | None = None  # the first part
    trace_path: str | None = None


class FailureCard(Out):
    """One train item that a run config fails on an eval. Code makes the
    input, the output, the expected output, the judge's reason and the
    matching success. `failure_kind`, `lost_at` and `failure_pattern` come
    from a reader's note (the analyzer or the planner): they are null while
    no one has read the trace. Each text is its first part only: `clipped`
    names the texts that are cut, and the trace file has all of them."""

    item_id: str
    scores: dict[str, float | None] = {}
    failed_scores: list[str] = []
    input: str | None = None
    output: str | None = None
    expected: str | None = None  # the reference, as JSON text
    judge_reason: str | None = None
    clipped: list[str] = []
    # The reader's parts.
    failure_kind: str | None = None
    lost_at: str | None = None  # the step that lost it
    failure_pattern: str | None = None
    read_by: str | None = None  # the role that read the trace
    # The run config whose trace the reader read. When it is not the run
    # config of this card, the note is about the same item on another one.
    read_on_run_config_id: str | None = None
    matching_success: MatchingSuccess | None = None
    trace_path: str | None = None
    trace_summary: str | None = None
    # The open `external_defect` records that name this item: a defect
    #   outside the harness (a broken tool, stale data, a quota).
    #   `blocked_by_defect`: one of them says that no harness change can
    #   make this item pass, so it is not a target for a fix arm.
    defect_ids: list[str] = []
    blocked_by_defect: bool = False


class FailureCards(Out):
    """One page of failure cards. `kinds` counts every failing train item
    by its `failure_kind`, with `unread` for an item with no note."""

    eval_id: str
    eval_config_id: str
    run_config_id: str
    cards: list[FailureCard] = []
    failed: int = 0  # failing train items, on every page
    passed: int = 0
    unscored: int = 0  # skipped, or no score that code can read as pass/fail
    dropped: int = 0  # rows not provably train, never shown
    kinds: dict[str, int] = {}
    not_failed: list[str] = []  # asked for by id, and not failing
    total: int = 0  # the cards that match the request, on every page
    offset: int = 0
    next_offset: int | None = None
    traces_dir: str | None = None


class Usage(Out):
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None
    total_tokens: int | None = None
    cost: float | None = None
    total_llm_latency_ms: float | None = None


class TaskRunView(Out):
    id: str | None = None
    item_id: str | None = None  # the train item it ran on
    input: str | None = None
    output: str | None = None
    # The trace is written to a file, never put in the answer.
    trace_path: str | None = None
    trace_summary: str | None = None
    usage: Usage | None = None
    tags: list[str] = []
    created_at: str | None = None
    model_name: str | None = None
    model_provider: str | None = None
    # The calls of sub-agent tools (`kiln_task::`) in the run. Null: the run
    # has no trace. `sub_agent_usage`: the usage of the sub-agent calls,
    # for information. The gateway never adds it to `usage`.
    # `sub_agent_note` says whether `usage` already holds its tokens and
    # cost (it does when Kiln wrote them in the run), and when a call has
    # no usage record. The latency in `usage` never holds a sub-agent's.
    sub_agent_calls: int | None = None
    sub_agent_usage: Usage | None = None
    sub_agent_note: str | None = None


class TrainItem(Out):
    id: str
    eval_ids: list[str] = []
    plaintext_input: str | None = None
    structured_input: Any = None
    # A multi-turn item: `plaintext_input` is the opening user message, and a
    # simulated user writes the rest when the item is driven.
    multi_turn: bool = False


class TrainExpected(Out):
    """A TRAIN item's expected output: the eval input's
    `reference` — what a code eval compares against — and its tags.
    `clipped`: the reference was larger than the cap, and `reference` is
    then the first part of its JSON text; the whole of it is in
    `reference_path`."""

    id: str
    eval_ids: list[str] = []
    reference: Any = None
    tags: list[str] = []
    clipped: bool = False
    reference_path: str | None = None


class TrainExpectedPage(Out):
    """One page of expected outputs. `next_offset` set: more
    items follow; call again with `offset=next_offset`."""

    items: list[TrainExpected] = []
    total: int = 0
    offset: int = 0
    next_offset: int | None = None


class AnswerPart(Out):
    """The first part, or a later part, of an answer over the gateway's
    answer cap. `part` is a piece of the answer's JSON text.
    Call `get_answer_part(continuation=…, offset=next_offset)` for the next
    piece; `next_offset` null means this was the last piece."""

    truncated: bool = True
    continuation: str
    answer_chars: int
    offset: int
    next_offset: int | None = None
    part: str
    note: str = ""


class MemoryView(Out):
    id: str | None = None
    overview: str | None = None
    content: str | None = None
    tags: list[str] = []
    scope: str | None = None
    content_length: int | None = None
    created_at: str | None = None
    updated_at: str | None = None


class MemoryPage(Out):
    listings: list[MemoryView] = []
    matched: int | None = None
    remaining: int | None = None


class MemorySummary(Out):
    total: int | None = None
    scopes: list[dict[str, Any]] = []


class ExternalDefectRecorded(Out):
    """The defect record after the write. `merged` is true when an open
    record of the same source and kind was there: the report was added to
    it, and `item_ids` and `blocked_item_ids` are the record's joined
    lists."""

    id: str | None = None
    overview: str | None = None
    merged: bool = False
    item_ids: list[str] = []
    blocked_item_ids: list[str] = []
    eval_ids: list[str] = []
    # Items of this report that the record could not keep: it holds at most
    #   30 item ids, the blocked ones first.
    not_kept: list[str] = []


class CodeToolView(Out):
    id: str | None = None
    name: str | None = None
    description: str | None = None
    is_archived: bool | None = None
    tool_function_name: str | None = None
    tool_description: str | None = None
    parameters_schema: dict[str, Any] | None = None
    code: str | None = None
    timeout_seconds: int | None = None
    tool_allowlist: list[str] = []
    created_at: str | None = None
    not_trusted: bool | None = None  # true: nothing was saved


class ToolCallEntry(Out):
    tool_name: str | None = None
    arguments: dict[str, Any] = {}
    output_preview: str | None = None
    is_error: bool | None = None
    duration_ms: int | None = None


class CodeToolTest(Out):
    result: str | None = None
    error: str | None = None
    traceback: str | None = None
    stdout: str | None = None
    stderr: str | None = None
    not_trusted: bool | None = None  # true: nothing ran
    tool_call_log: list[ToolCallEntry] = []
    duration_ms: int | None = None


class SkillView(Out):
    id: str | None = None
    name: str | None = None
    description: str | None = None
    is_archived: bool | None = None
    created_at: str | None = None


class SkillContent(Out):
    skill_md: str | None = None
    body: str | None = None


class ToolView(Out):
    id: str | None = None
    name: str | None = None
    description: str | None = None
    function_name: str | None = None  # the name the model sees


class ToolSetView(Out):
    type: str | None = None
    set_name: str | None = None
    tools: list[ToolView] = []
    # Why the set has no tools: an OpenEnv server that did not answer.
    note: str | None = None


class ToolDefinition(Out):
    definition: dict[str, Any] = {}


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


class RagSearchResult(Out):
    document_id: str | None = None
    chunk_idx: int | None = None
    chunk_text: str | None = None
    similarity: float | None = None


class DocumentView(Out):
    """A document of the project's library: what it is, not its text. Its
    text reaches an agent as the chunks a RAG search returns."""

    id: str | None = None
    name: str | None = None
    description: str | None = None
    kind: str | None = None
    tags: list[str] = []
    filename: str | None = None
    mime_type: str | None = None
    size: int | None = None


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


class KilnTaskToolView(Out):
    """A Kiln task attached as a tool (`kiln_task::<tool server id>`): the
    task it calls and the run config it calls it with. Never the task's runs
    or evals."""

    tool_id: str | None = None
    tool_name: str | None = None
    tool_description: str | None = None
    task: TaskView | None = None
    run_config: RunConfigView | None = None
    prompt: PromptText | None = None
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


class Created(Out):
    id: str
    kind: str


class JobView(Out):
    job_id: str
    status: str | None = None
    success: int | None = None
    error: int | None = None  # items that failed
    total: int | None = None
    error_message: str | None = None  # why the job failed, when it did


class JudgeTest(Out):
    scores: dict[str, float | None] = {}
    skipped_reason: str | None = None
    skipped_detail: str | None = None
    score_range_errors: list[str] = []


class Statistics(Out):
    values: dict[str, JsonScalar | list[JsonScalar]] = {}


class ValSummary(Out):
    candidates: list[CandidateValTable] = []
    note: str = ""


# ------------------------------------------------------------------ inputs

Id = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:\-]+$")
Tag = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_\-]+$")
# An id that a request can leave out.
OptionalId = Field(
    default=None, min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:\-]+$"
)


class NoArgs(In):
    pass


class ById(In):
    id: str = Id


# A Kiln model id can hold `/` (a custom model), so it has no pattern.
ModelId = Field(min_length=1, max_length=200)


class ListModelsArgs(In):
    family: str | None = Field(default=None, min_length=1, max_length=100)
    provider: str | None = Field(default=None, min_length=1, max_length=200)
    # Kiln's tags are at most 40 characters (`model_catalog.build`).
    tags: list[Annotated[str, Field(min_length=1, max_length=40)]] | None = Field(
        default=None, max_length=12
    )
    supports_tools: bool | None = None
    supports_vision: bool | None = None
    reasoning_model: bool | None = Field(
        default=None,
        description="The model reasons before it answers, also when that is always on.",
    )
    has_thinking_levels: bool | None = Field(
        default=None,
        description="The provider entry has thinking levels that a run config can set.",
    )
    open_weights: bool | None = None
    include_not_available: bool = False
    include_deprecated: bool = False
    sort: Literal["featured", "price", "newest"] = Field(
        default="featured",
        description=f"price: the median input + output price ({PER_MTOK}), else"
        " the cheapest listed entry with a price above 0.",
    )
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class ModelDetailsArgs(In):
    model: str = ModelId
    provider: str | None = Field(default=None, min_length=1, max_length=200)


class ListProvidersArgs(In):
    include_not_available: bool = False


class RagSearchRequest(In):
    id: str = Id  # the RAG config id, or its `kiln_tool::rag::<id>` tool id
    query: str = Field(min_length=1, max_length=2000)


class EvalConfigRef(In):
    eval_id: str = Id
    eval_config_id: str = Id


class TrainResultsRequest(In):
    eval_id: str = Id
    run_config_id: str = Id
    item_ids: list[str] | None = Field(default=None, max_length=500)
    # A page of rows; a page also ends at the answer cap.
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class FailureCardsRequest(In):
    eval_id: str = Id
    run_config_id: str = Id
    item_ids: list[str] | None = Field(default=None, max_length=200)
    # A page of cards; a page also ends at the answer cap.
    limit: int = Field(default=10, ge=1, le=50)
    offset: int = Field(default=0, ge=0)


class TrainItemsRequest(In):
    eval_id: str | None = None
    limit: int = Field(default=20, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class TrainExpectedRequest(In):
    eval_id: str | None = None
    item_ids: list[str] | None = Field(default=None, max_length=200)
    # A page also ends at the answer cap, and `offset` and
    # `limit` page through `item_ids` too.
    limit: int = Field(default=10, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class AnswerPartRequest(In):
    continuation: str = Field(pattern=r"^[0-9a-f]{12}$")
    offset: int = Field(ge=0)


class MemoryListRequest(In):
    scope: str = Field(min_length=1, max_length=255)
    tags: list[str] = Field(default=[], max_length=10)
    content_match: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=50, ge=1, le=50)
    offset: int = Field(default=0, ge=0)


class MemoryIdsRequest(In):
    ids: list[str] = Field(min_length=1, max_length=100)


class MemorySummaryRequest(In):
    scope: str | None = Field(default=None, max_length=255)


class MemoryCreate(In):
    overview: str = Field(min_length=1, max_length=280)
    scope: str = Field(min_length=1, max_length=255)
    content: str | None = Field(default=None, max_length=4000)
    tags: list[str] = Field(default=[], max_length=20)


class MemoryUpdate(In):
    id: str = Id
    overview: str | None = Field(default=None, max_length=280)
    content: str | None = Field(default=None, max_length=4000)
    tags: list[str] | None = Field(default=None, max_length=20)


# A train item id in a defect record. Kiln's ids are short; the bound keeps
# the record's id lines inside the memory content cap.
ItemId = Annotated[
    str, Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.:\-]+$")
]


class ExternalDefectReport(In):
    """A defect outside the harness: no change to the prompt, the model,
    the tools, the skills or the settings can fix it."""

    source: str = Field(
        min_length=1,
        max_length=120,
        description="The tool, by its name in the run config, or the data source.",
    )
    kind: Literal["broken_tool", "stale_data", "quota", "other"]
    seen: str = Field(
        min_length=20,
        max_length=600,
        description=(
            "What the traces show: the call, what came back, and what a"
            " correct answer needs."
        ),
    )
    checked: str = Field(
        min_length=20,
        max_length=400,
        description=(
            "How you told it from a harness problem: the call was valid, and"
            " the same call fails on another run config or another run."
        ),
    )
    item_ids: list[ItemId] = Field(
        min_length=1,
        max_length=20,
        description="The train items whose traces show the defect.",
    )
    # No default: the reporter decides it each time.
    blocked_item_ids: list[ItemId] = Field(
        max_length=20,
        description=(
            "The items of item_ids that no harness change can make pass while"
            " the defect is there. Empty when a harness change can still make"
            " each one pass."
        ),
    )
    rc_ids: list[Annotated[str, Id]] = Field(
        default=[],
        max_length=5,
        description="The run configs whose traces show it.",
    )
    issue_ids: list[Annotated[str, Id]] = Field(
        default=[],
        max_length=10,
        description="The issue memory records whose failing items it explains.",
    )
    harness_can_still: str | None = Field(
        default=None,
        max_length=300,
        description="What a harness change can still do, when there is one.",
    )


class RunConfigCreate(In):
    name: KilnName120 = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    run_config_properties: dict[str, Any]
    provenance: dict[str, Any] | None = None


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
        description="The train item whose rendered text `sample` shows.",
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


class RunConfigRename(In):
    id: str = Id
    name: KilnName120 = Field(min_length=1, max_length=120)


class PromptCreate(In):
    name: KilnName120 = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=100_000)
    chain_of_thought_instructions: str | None = Field(default=None, max_length=20_000)
    description: str | None = Field(default=None, max_length=2000)
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description=(
            "When present, origin is required (agent or human). derived_from_ids names parent "
            "prompts: the parent run config's prompt id without the 'id::' "
            "prefix. Kiln refuses a run-config id here."
        ),
    )


# Kiln's rule for the name of a Kiln task tool: snake_case, a letter first,
# no `_` at an end, no `__`, at most 64 characters.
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


class RunTaskRequest(In):
    run_config_id: str = Id
    item_id: str = Id
    tags: list[str] = Field(default=[], max_length=5)


class CodeToolCreate(In):
    name: KilnName120 = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    tool_function_name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    tool_description: str = Field(min_length=1, max_length=4000)
    parameters_schema: dict[str, Any]
    code: str = Field(min_length=1, max_length=100_000)
    timeout_seconds: int | None = Field(default=None, ge=1, le=600)
    tool_allowlist: list[str] = []
    provenance: dict[str, Any] | None = None


class CodeToolTestRequest(In):
    tool_function_name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    tool_description: str = Field(default="test", max_length=4000)
    parameters_schema: dict[str, Any]
    code: str = Field(min_length=1, max_length=100_000)
    timeout_seconds: int | None = Field(default=None, ge=1, le=600)
    tool_allowlist: list[str] = []
    params: dict[str, Any] = {}


class Archive(In):
    id: str = Id
    archived: bool = True


class SpecCreate(In):
    name: KilnName32 = Field(min_length=1, max_length=32)
    definition: str = Field(min_length=1, max_length=20_000)
    priority: Literal[0, 1, 2, 3] = 1
    status: Literal["active", "future"] = "active"
    tags: list[str] = []
    properties: dict[str, Any]
    evaluate_full_trace: bool | None = None


class EvalCreate(In):
    name: KilnName120 = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    output_scores: list[dict[str, Any]] = Field(min_length=1, max_length=10)
    evaluation_data_type: Literal["final_answer", "full_trace", "reference_answer"]
    template: str | None = None
    template_properties: dict[str, Any] | None = None


class EvalItem(In):
    input: str = Field(min_length=1, max_length=100_000)
    output: str = Field(default="", max_length=100_000)


class EvalItemsCreate(In):
    eval_id: str = Id
    split: Literal["train", "val", "test"]
    items: list[EvalItem] = Field(min_length=1, max_length=200)
    model_name: str = Field(default="kiln_harness_tuner_eval_build", max_length=120)
    model_provider: str = Field(default="kiln_harness_tuner", max_length=120)


class EvalConfigCreate(In):
    eval_id: str = Id
    name: KilnName120 = Field(min_length=1, max_length=120)
    type: str = Field(min_length=1, max_length=60)
    properties: dict[str, Any]
    model_name: str | None = None
    provider: str | None = None


class SetCurrentConfig(In):
    eval_id: str = Id
    eval_config_id: str = Id


class JudgeTestRequest(In):
    eval_id: str = Id
    properties: dict[str, Any]
    final_message: str = Field(min_length=1, max_length=100_000)
    task_input: str | None = Field(default=None, max_length=100_000)


class TrainEvalRequest(In):
    eval_id: str = Id
    run_config_id: str = Id
    item_ids: list[str] | None = Field(default=None, max_length=500)


class StatisticsRequest(In):
    operation: str = Field(min_length=1, max_length=60)
    confidence: float | None = None
    proportion: float | None = None
    n: int | None = None
    proportion_a: float | None = None
    n_a: int | None = None
    proportion_b: float | None = None
    n_b: int | None = None
    outcomes_a: list[float] | None = None
    outcomes_b: list[float] | None = None
    values_a: list[float | None] | None = None  # a null skips that pair
    values_b: list[float | None] | None = None

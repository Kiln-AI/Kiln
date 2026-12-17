import asyncio
import hashlib
import json
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, HTTPException, Request
from kiln_ai.adapters.prompt_builders import (
    BasePromptBuilder,
    FineTunePromptBuilder,
    MultiShotPromptBuilder,
    PreparedPrompt,
    PromptAccessError,
    SavedPromptBuilder,
    TaskRunConfigPromptBuilder,
    prompt_builder_from_id,
)
from kiln_ai.datamodel import Project, PromptGenerators, Task, TaskRun
from kiln_ai.datamodel.eval_splits import ResolvedSplit
from kiln_ai.datamodel.prompt import BasePrompt, Prompt
from kiln_ai.datamodel.rag import RagConfig
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.spec import Spec
from kiln_ai.datamodel.task import TaskRunConfig
from kiln_ai.tools.retrieval_guard import rag_search_guard
from kiln_ai.utils.open_ai_types import serialize_trace
from kiln_ai.utils.torn_read import to_thread_retrying_torn_read

from kiln_server.access import messages
from kiln_server.access.retrieval import (
    CheckedCorpus,
    RetrievalCache,
    withheld_input_parts,
    withheld_inputs_fingerprint,
)
from kiln_server.access.roles import NO_ROLE, Role
from kiln_server.access.withheld import ItemRef, WithheldItems

if TYPE_CHECKING:
    from kiln_ai.adapters.vector_store.base_vector_store_adapter import SearchResult


@dataclass(frozen=True)
class SubjectAccessFactory:
    """Each retrieval keeps its own corpus. Nested tools and queued evals inherit the role."""

    role: Role
    cache: RetrievalCache = field(default_factory=RetrievalCache, compare=False)
    prompts: set[tuple[Path, str, str]] = field(default_factory=set, compare=False)
    retrievals: set[tuple[Path, str, str]] = field(default_factory=set, compare=False)
    # Projects whose documents code read through kiln.documents, with the
    # fingerprint of the held-out inputs the documents were checked against.
    document_reads: set[tuple[Path, str]] = field(default_factory=set, compare=False)

    def __call__(self) -> "EvalAccess":
        return EvalAccess(
            self.role,
            observed=self.prompts,
            retrievals=self.retrievals,
            document_reads=self.document_reads,
            cache=self.cache,
        )

    def sources_still_visible(self) -> bool:
        token = rag_search_guard.set(self)
        try:
            for path, prompt_id, fingerprint in self.prompts:
                task = Task.load_from_file(path, readonly=True)
                if fingerprint != _prompt_fingerprint(
                    prompt_builder_from_id(prompt_id, task)
                ):
                    return False
            for project_path, config_id, expected in self.retrievals:
                project = Project.load_from_file(project_path, readonly=True)
                config = RagConfig.from_id_and_parent_path(
                    config_id, project.path, readonly=True
                )
                if (
                    config is None
                    or self.cache.get(
                        project, config, self.role.name, self.role.withheld_item_splits
                    )[1]
                    != expected
                ):
                    return False
            for project_path, expected in self.document_reads:
                project = Project.load_from_file(project_path, readonly=True)
                if expected != withheld_inputs_fingerprint(
                    withheld_input_parts(project, self.role.withheld_item_splits)
                ):
                    return False
        except Exception:
            return False
        finally:
            rag_search_guard.reset(token)
        return True


def _prompt_fingerprint(builder: BasePromptBuilder) -> str:
    content = json.dumps(
        [builder.build_base_prompt(), builder.chain_of_thought_prompt()],
        ensure_ascii=False,
    )
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


_DATASET_GENERATORS = frozenset(
    {
        PromptGenerators.FEW_SHOT,
        PromptGenerators.MULTI_SHOT,
        PromptGenerators.REPAIRS,
        PromptGenerators.FEW_SHOT_CHAIN_OF_THOUGHT,
        PromptGenerators.MULTI_SHOT_CHAIN_OF_THOUGHT,
    }
)


class EvalAccess:
    """The caller's split filters, shared by the reads within one request."""

    def __init__(
        self,
        role: Role,
        *,
        cache: RetrievalCache | None = None,
        checked_drive: Callable[[Task, TaskRun, Role], bool] | None = None,
        observed: set[tuple[Path, str, str]] | None = None,
        retrievals: set[tuple[Path, str, str]] | None = None,
        document_reads: set[tuple[Path, str]] | None = None,
    ):
        self._cache = cache if cache is not None else RetrievalCache()
        self._checked_drive = checked_drive
        self._observed = observed
        self._retrievals = retrievals
        self._document_reads = document_reads
        self._role = role
        self._corpus: CheckedCorpus | None = None
        self._withheld_numbers: dict[str | None, WithheldItems] = {}
        self._filters: dict[str | None, WithheldItems] = {}

    @property
    def withholds_item_data(self) -> bool:
        return bool(self._role.withheld_item_splits)

    def _withheld(self, task: Task) -> WithheldItems:
        if task.id not in self._filters:
            self._filters[task.id] = WithheldItems.for_task(
                task, self._role.withheld_item_splits
            )
        return self._filters[task.id]

    @property
    def protects_subject_evidence(self) -> bool:
        return self._role.protect_subject_evidence

    def constrain_prompt(
        self, prompt_id: str, builder: BasePromptBuilder, *, for_subject: bool
    ) -> BasePromptBuilder | None:
        task = builder.task
        if isinstance(builder, MultiShotPromptBuilder):
            withheld = self._withheld(task)
            builder.example_runs = [
                run
                for run in task.runs(readonly=True)
                if run.eval_source is None and not withheld.contains(task, run)
            ]
        elif isinstance(builder, FineTunePromptBuilder):
            raise PromptAccessError(
                "The source examples in this fine-tune prompt cannot be verified."
            )
        elif isinstance(builder, (SavedPromptBuilder, TaskRunConfigPromptBuilder)):
            frozen = isinstance(builder, TaskRunConfigPromptBuilder)
            prompt = (
                builder.frozen_prompt
                if isinstance(builder, TaskRunConfigPromptBuilder)
                else builder.prompt_model
            )
            if not self.stored_prompt_visible(task, prompt, frozen=frozen):
                raise PromptAccessError(
                    "This stored prompt can contain held-out examples."
                )

        if for_subject and task.path and self._observed is not None:
            prepared = PreparedPrompt(builder)
            self._observed.add((task.path, prompt_id, _prompt_fingerprint(prepared)))
            return prepared
        return None

    def stored_prompt_visible(
        self, task: Task, prompt: BasePrompt, *, frozen: bool
    ) -> bool:
        if not self.protects_subject_evidence:
            return True
        try:
            self._verify_prompt_lineage(task, prompt, frozen, set())
            return True
        except Exception:
            # Malformed or missing ancestors cannot establish which examples were copied.
            return False

    def _verify_prompt_lineage(
        self, task: Task, prompt: BasePrompt, frozen: bool, path: set[str]
    ) -> bool:
        """Raise on unverifiable text. Return whether descendants must verify their copy."""
        text = (prompt.prompt, prompt.chain_of_thought_instructions)
        references = (
            [f"id::{parent}" for parent in prompt.provenance.derived_from_ids]
            if isinstance(prompt, Prompt) and prompt.provenance
            else []
        )
        generator = prompt.generator_id
        if generator and generator.startswith(("id::", "task_run_config::")):
            references.append(generator)

        copied_examples = False
        for key in references:
            if key in path:
                raise PromptAccessError("Cyclic prompt lineage.")
            source: BasePrompt | None
            is_config = key.startswith("task_run_config::")
            if is_config:
                parts = key.split("::")
                project = task.parent_project()
                if (
                    len(parts) != 4
                    or not project
                    or parts[1:3] != [project.id, task.id]
                ):
                    raise PromptAccessError("Invalid frozen prompt source.")
                config = TaskRunConfig.from_id_and_parent_path(
                    parts[3], task.path, readonly=True
                )
                source = config.prompt if config else None
            else:
                source = Prompt.from_id_and_parent_path(
                    key[4:], task.path, readonly=True
                )
            if source is None:
                raise PromptAccessError("Missing prompt source.")
            if self._verify_prompt_lineage(task, source, is_config, path | {key}):
                copied_examples = True
                if (source.prompt, source.chain_of_thought_instructions) != text:
                    raise PromptAccessError("Cannot verify the derived examples.")

        if generator in references or (not frozen and generator is None):
            return copied_examples
        if generator in (
            PromptGenerators.SIMPLE,
            PromptGenerators.SIMPLE_CHAIN_OF_THOUGHT,
        ):
            return copied_examples
        if generator is None:
            generator = (
                PromptGenerators.SIMPLE
                if prompt.chain_of_thought_instructions is None
                else PromptGenerators.SIMPLE_CHAIN_OF_THOUGHT
            )
        if generator not in _DATASET_GENERATORS and generator not in (
            PromptGenerators.SIMPLE,
            PromptGenerators.SIMPLE_CHAIN_OF_THOUGHT,
        ):
            raise PromptAccessError("Unknown example source.")
        builder = prompt_builder_from_id(generator, task)
        if isinstance(builder, MultiShotPromptBuilder):
            self.constrain_prompt(generator, builder, for_subject=False)
        if (builder.build_base_prompt(), builder.chain_of_thought_prompt()) != text:
            raise PromptAccessError("Cannot verify stored examples.")
        return copied_examples or generator in _DATASET_GENERATORS

    def visible_config(self, task: Task, config: TaskRunConfig) -> TaskRunConfig:
        if config.prompt and not self.stored_prompt_visible(
            task, config.prompt, frozen=True
        ):
            return config.model_copy(update={"prompt": None})
        return config

    def require_historical_config(
        self, task: Task, config: TaskRunConfig | None, traces: Sequence[str | None]
    ) -> None:
        """Stored subjects may predate split-aware prompt and retrieval checks."""
        if not self.protects_subject_evidence:
            return
        props = config.run_config_properties if config else None
        if isinstance(props, KilnAgentRunConfigProperties):
            if props.prompt_id not in _DATASET_GENERATORS:
                try:
                    prompt_builder_from_id(props.prompt_id, task)
                except PromptAccessError:
                    raise HTTPException(
                        403, "Cannot verify the stored subject prompt."
                    ) from None
                if (
                    not props.tools_config
                    or not props.tools_config.tools
                    or all(_tool_free_trace(t) for t in traces)
                ):
                    return
        project = task.parent_project()
        if project and all(
            not (withheld.runs or withheld.inputs)
            for candidate in project.tasks(readonly=True)
            for withheld in [self._withheld(candidate)]
        ):
            return
        raise HTTPException(
            403,
            "The sources used by this stored subject cannot be verified against held-out data.",
        )

    def require_run_evidence(
        self, task: Task, run: TaskRun, config: TaskRunConfig | None = None
    ) -> None:
        if not self.protects_subject_evidence:
            return
        if self._checked_drive and self._checked_drive(task, run, self._role):
            return
        source = run.output.source
        config_id = source.run_config_id if source else None
        if not config_id and run.eval_source is None and not run.trace:
            return
        config = config or (
            TaskRunConfig.from_id_and_parent_path(config_id, task.path, readonly=True)
            if config_id
            else None
        )
        self.require_historical_config(
            task, config, [serialize_trace(run.trace) if run.trace else None]
        )

    async def require_safe_retrieval(
        self, project: Project, rag_config: RagConfig
    ) -> None:
        splits = self._role.withheld_item_splits
        if not splits:
            return
        try:
            self._corpus, fingerprint = await to_thread_retrying_torn_read(
                lambda: self._cache.get(project, rag_config, self._role.name, splits)
            )
            if self._retrievals is not None and project.path and rag_config.id:
                self._retrievals.add((project.path, rag_config.id, fingerprint))
        except Exception:
            # A validation or read error can quote protected text from the project.
            raise HTTPException(403, messages.retrieval()) from None

    async def document_filter(self, project: Project) -> Callable[[str], bool] | None:
        """A test that is True for a document text that overlaps a held-out input,
        or None when the role withholds nothing or the project holds nothing out."""
        splits = self._role.withheld_item_splits
        if not splits:
            return None
        try:
            inputs = await to_thread_retrying_torn_read(
                lambda: withheld_input_parts(project, splits)
            )
        except Exception:
            # A validation or read error can quote protected text from the project.
            raise HTTPException(403, messages.documents()) from None
        if self._document_reads is not None and project.path:
            self._document_reads.add(
                (project.path, withheld_inputs_fingerprint(inputs))
            )
        if not inputs:
            return None
        return CheckedCorpus({}, inputs).overlaps_input

    async def require_retrieved_chunks(self, results: Sequence["SearchResult"]) -> None:
        corpus = self._corpus
        if corpus is None:
            return
        contains_chunk = corpus.contains_chunk
        if not await asyncio.to_thread(
            lambda: all(
                contains_chunk(hit.document_id, hit.chunk_text) for hit in results
            )
        ):
            raise HTTPException(403, messages.retrieval())

    def search_failure_detail(self, error: Exception) -> str:
        if self._role.withheld_item_splits:
            return "Search failed while reading the checked corpus."
        return f"Search failed: {error!s}"

    def visible_spec(self, task: Task, spec: Spec) -> Spec:
        """The spec without its task sample unless the sample's input is the input of a
        readable run and of no withheld item. A sample has no source id, so a typed or
        edited input that matches no run is withheld too."""
        sample = spec.task_sample
        if not self.withholds_item_data or sample is None:
            return spec
        withheld = self._withheld(task)
        found_visible = False
        for run in task.runs(readonly=True):
            if run.input != sample.input:
                continue
            if withheld.contains(task, run):
                return spec.model_copy(update={"task_sample": None})
            found_visible = True
        if not found_visible or any(
            sample.input in _strings(item.data.model_dump())
            for item in task.eval_inputs(readonly=True)
            if withheld.contains(task, item)
        ):
            return spec.model_copy(update={"task_sample": None})
        return spec

    def require_rows(self, split: str) -> None:
        if split in self._role.withheld_item_splits:
            raise HTTPException(403, messages.rows(self._role, split))

    def visible_numbers(self, task: Task, split: ResolvedSplit) -> ResolvedSplit:
        withheld = self._role.withheld_number_splits
        if not withheld:
            return split
        if task.id not in self._withheld_numbers:
            self._withheld_numbers[task.id] = WithheldItems.for_task(task, withheld)
        excluded = self._withheld_numbers[task.id]
        return replace(
            split,
            items=[item for item in split.items if not excluded.matches_member(item)],
        )

    def require_numbers(self, split: str) -> None:
        if split in self._role.withheld_number_splits:
            raise HTTPException(403, messages.numbers(self._role, split))

    def item_visible(self, task: Task, item: ItemRef) -> bool:
        return not self.withholds_item_data or not self._withheld(task).contains(
            task, item
        )

    def require_item(self, task: Task | Callable[[], Task], item: ItemRef) -> None:
        if not self._role.withheld_item_splits:
            return
        task = task() if callable(task) else task
        if not self.item_visible(task, item):
            kind, item_id = (
                item if isinstance(item, tuple) else (type(item).__name__, item.id)
            )
            raise HTTPException(403, messages.item(kind, str(item_id)))

    def require_items(self, task: Task, items: Sequence[ItemRef]) -> None:
        if not self._role.withheld_item_splits or not items:
            return
        filters = self._withheld(task)
        count = sum(filters.contains(task, item) for item in items)
        if count:
            raise HTTPException(403, messages.items(count, len(items)))

    def require_excluded_splits(self, excluded: Collection[str] | None) -> None:
        if missing := self._role.withheld_item_splits.difference(excluded or ()):
            raise HTTPException(403, messages.excluded(missing))

    def require_no_withheld_items(self, what: str) -> None:
        if self._role.withheld_item_splits:
            raise HTTPException(403, messages.bulk(what))

    def hidden_memory_tags(self) -> frozenset[str]:
        return self._role.hidden_memory_tags

    def require_visible_tags(self, tags: Iterable[str] | None) -> None:
        if self._role.hidden_memory_tags and (
            hidden := self._role.hidden_memory_tags.intersection(tags or ())
        ):
            raise HTTPException(403, messages.hidden_tag(min(hidden)))

    def require_writable_tags(
        self, tags: Iterable[str] | None, memory_id: str | None = None
    ) -> None:
        if self._role.unwritable_memory_tags and (
            protected := self._role.unwritable_memory_tags.intersection(tags or ())
        ):
            raise HTTPException(403, messages.unwritable_tag(min(protected), memory_id))


def _strings(value: object) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return set().union(*(_strings(item) for item in value))
    return set()


def _tool_free_trace(trace: str | None) -> bool:
    if not trace:
        return False
    try:
        messages = json.loads(trace)
    except ValueError:
        return False
    return (
        isinstance(messages, list)
        and bool(messages)
        and any(isinstance(m, dict) and m.get("role") == "assistant" for m in messages)
        and all(
            isinstance(m, dict)
            and m.get("role") in {"user", "assistant", "system", "developer"}
            and not m.get("tool_calls")
            and not m.get("function_call")
            for m in messages
        )
    )


async def eval_access(request: Request) -> EvalAccess:
    return EvalAccess(
        getattr(request.state, "role", NO_ROLE),
        cache=getattr(request.app.state, "retrieval_cache", None),
        checked_drive=getattr(request.app.state, "verified_eval_drive", None),
    )


EvalAccessDep = Annotated[EvalAccess, Depends(eval_access)]

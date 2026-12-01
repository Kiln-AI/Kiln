"""Check a search corpus against the held-out inputs of every task in its project."""

import json
import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import regex
from kiln_ai.adapters.chunkers.helpers import clean_up_text
from kiln_ai.datamodel import Project, TaskRun
from kiln_ai.datamodel.eval import EvalInput, SingleTurnEvalInputData

from kiln_server.access.withheld import WithheldItems

_MAX_CORPUS_BYTES = 80_000_000


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"\w+", re.sub(r'\\[nrt"/]', " ", value).casefold()))


def _input_needle(value: str) -> str:
    part = _normalized(value)
    if not part:
        return ""
    # Mixed-script phrases can adjoin other characters without a word boundary at either end.
    if regex.search(
        r"[\p{scx=Han}\p{scx=Hiragana}\p{scx=Katakana}\p{scx=Hangul}\p{scx=Bopomofo}]",
        part,
    ):
        return part
    return f" {part} "


def _values(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for child in value.values():
            yield from _values(child)
    elif isinstance(value, list):
        for child in value:
            yield from _values(child)
    elif value is not None:
        yield str(value)


def _input_parts(item: TaskRun | EvalInput) -> frozenset[str] | None:
    if isinstance(item, TaskRun):
        text = item.input
    elif isinstance(item.data, SingleTurnEvalInputData):
        text = item.data.user_message.text
    else:
        if item.data.first_message is None:
            # The eval runner skips conversations without an opening message.
            return None
        text = item.data.first_message.text
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = text
    return frozenset(part for v in _values(parsed) if (part := _input_needle(v)))


class RetrievalSources(Protocol):
    """Source selection on either a saved or a proposed retrieval configuration."""

    @property
    def extractor_config_id(self) -> str | None: ...

    @property
    def tags(self) -> list[str] | None: ...


def _extractions(
    project: Project, config: RetrievalSources
) -> Iterator[tuple[str, Path]]:
    for document in project.documents(readonly=True):
        if config.tags and not set(config.tags).intersection(document.tags):
            continue
        found = False
        for extraction in document.extractions(readonly=True):
            if extraction.extractor_config_id != config.extractor_config_id:
                continue
            if extraction.path is None:
                raise ValueError("Missing extraction path")
            yield (
                str(document.id),
                extraction.output.resolve_path(extraction.path.parent),
            )
            found = True
        if not found:
            raise ValueError("Missing extraction")


@dataclass
class CheckedCorpus:
    texts_by_document: dict[str, list[str]]
    withheld_inputs: set[frozenset[str]]

    def overlaps_input(self, text: str) -> bool:
        normalized = " " + _normalized(text) + " "
        return any(
            all(part in normalized for part in parts) for parts in self.withheld_inputs
        )

    def contains_chunk(self, document_id: str, text: str) -> bool:
        # A stored index can outlive a document, a tag change or a replacement extraction.
        # Chunking can introduce a word boundary that was absent in the full extract.
        return (
            bool(text)
            and not self.overlaps_input(text)
            and any(
                text in document
                for document in self.texts_by_document.get(document_id, ())
            )
        )


def checked_retrieval_corpus(
    project: Project, config: RetrievalSources, splits: Collection[str]
) -> CheckedCorpus | None:
    """Return the checked extracts, or None if the project has no held-out inputs."""
    if project.path is None or not project.path.is_file():
        raise ValueError("Missing project")
    inputs: set[frozenset[str]] = set()
    for task in project.tasks(readonly=True):
        withheld = WithheldItems.for_task(task, splits)
        if withheld.inputs:
            for item in task.eval_inputs(readonly=True):
                if withheld.contains(task, item):
                    if (parts := _input_parts(item)) is not None:
                        inputs.add(parts)
        if withheld.runs:
            for run in task.runs(readonly=True):
                if withheld.contains(task, run):
                    if (parts := _input_parts(run)) is not None:
                        inputs.add(parts)
    if not inputs:
        return None

    corpus = CheckedCorpus({}, inputs)
    remaining = _MAX_CORPUS_BYTES
    for document_id, path in _extractions(project, config):
        size = path.stat().st_size
        if size > remaining:
            raise ValueError("Corpus exceeds scan limit")
        with path.open("rb") as stream:
            data = stream.read(size + 1)
        if len(data) != size:
            raise ValueError("Extraction changed during scan")
        remaining -= size
        document = data.decode("utf-8")
        if corpus.overlaps_input(document):
            raise ValueError("Corpus overlaps held-out inputs")
        # The indexer reads extracts in text mode, then runs BaseChunker's cleanup.
        chunk_source = clean_up_text(document.replace("\r\n", "\n").replace("\r", "\n"))
        corpus.texts_by_document.setdefault(document_id, []).append(chunk_source)
    return corpus

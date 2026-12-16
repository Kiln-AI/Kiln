"""Check a search corpus against the held-out inputs of every task in its project."""

import hashlib
import json
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple, Protocol

import regex
from kiln_ai.adapters.chunkers.helpers import clean_up_text
from kiln_ai.datamodel import Project, Task, TaskRun
from kiln_ai.datamodel.eval import (
    Eval,
    EvalInput,
    EvalInputSplit,
    SingleTurnEvalInputData,
    TaskRunSplit,
)
from kiln_ai.datamodel.extraction import Document, Extraction
from kiln_ai.datamodel.rag import RagConfig

from kiln_server.access.withheld import WithheldItems


class FileStamp(NamedTuple):
    device: int
    inode: int
    size: int
    modified_ns: int
    changed_ns: int


def _file_stamp(path: Path) -> FileStamp:
    stat = path.stat()
    return FileStamp(
        stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
    )


_MAX_CORPUS_BYTES = 80_000_000


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"\w+", re.sub(r'\\[nrt"/]', " ", value).casefold()))


def _raw(value: str) -> str:
    return " ".join(value.casefold().split())


class Needle(NamedTuple):
    """One part of a held-out input to look for in a corpus text.

    `raw` is False for a part with word characters: it is matched against the
    text's words (`_normalized`). It is True for a part with none, such as
    emoji or punctuation only: the words would drop every character, so it is
    matched against the text itself, with whitespace collapsed (`_raw`)."""

    text: str
    raw: bool = False


def _input_needle(value: str) -> Needle | None:
    part = _normalized(value)
    if not part:
        raw = _raw(value)
        return Needle(raw, raw=True) if raw else None
    # Mixed-script phrases can adjoin other characters without a word boundary at either end.
    if regex.search(
        r"[\p{scx=Han}\p{scx=Hiragana}\p{scx=Katakana}\p{scx=Hangul}\p{scx=Bopomofo}]",
        part,
    ):
        return Needle(part)
    return Needle(f" {part} ")


def _values(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for child in value.values():
            yield from _values(child)
    elif isinstance(value, list):
        for child in value:
            yield from _values(child)
    elif value is not None:
        yield str(value)


def _input_parts(item: TaskRun | EvalInput) -> frozenset[Needle] | None:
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
    parts = frozenset(
        part for v in _values(parsed) if (part := _input_needle(v)) is not None
    )
    # An input of whitespace only gives nothing to match. An empty set would
    # match every document.
    return parts or None


class RetrievalSources(Protocol):
    """Source selection on either a saved or a proposed retrieval configuration."""

    @property
    def extractor_config_id(self) -> str | None: ...

    @property
    def tags(self) -> list[str] | None: ...


def _extractions(
    project: Project, config: RetrievalSources
) -> Iterator[tuple[str, Path, Path]]:
    for document in project.documents(readonly=True):
        if config.tags and not set(config.tags).intersection(document.tags):
            continue
        found = False
        for extraction in document.extractions(readonly=True):
            if extraction.extractor_config_id != config.extractor_config_id:
                continue
            if extraction.path is None:
                raise ValueError("Missing extraction path")
            path = extraction.output.resolve_path(extraction.path.parent)
            source_path = (
                extraction.path.parent / extraction.output.path
                if extraction.output.path
                else path
            )
            yield str(document.id), path, source_path
            found = True
        if not found:
            raise ValueError("Missing extraction")


@dataclass
class CheckedCorpus:
    texts_by_document: dict[str, list[str]]
    withheld_inputs: set[frozenset[Needle]]

    def overlaps_input(self, text: str) -> bool:
        normalized = " " + _normalized(text) + " "
        raw = _raw(text)
        return any(
            parts
            and all(part.text in (raw if part.raw else normalized) for part in parts)
            for parts in self.withheld_inputs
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


def withheld_input_parts(
    project: Project, splits: Collection[str]
) -> set[frozenset[Needle]]:
    """The parts of each held-out input of every task in the project."""
    if project.path is None or not project.path.is_file():
        raise ValueError("Missing project")
    inputs: set[frozenset[Needle]] = set()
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
    return inputs


def withheld_inputs_fingerprint(inputs: set[frozenset[Needle]]) -> str:
    digest = hashlib.sha256()
    for parts in sorted(sorted(parts) for parts in inputs):
        digest.update(json.dumps(parts, ensure_ascii=False).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def checked_retrieval_corpus(
    project: Project,
    config: RetrievalSources,
    splits: Collection[str],
    *,
    attachments: dict[Path, FileStamp] | None = None,
) -> CheckedCorpus | None:
    """Return the checked extracts, or None if the project has no held-out inputs."""
    inputs = withheld_input_parts(project, splits)
    if not inputs:
        return None

    corpus = CheckedCorpus({}, inputs)
    remaining = _MAX_CORPUS_BYTES
    for document_id, path, source_path in _extractions(project, config):
        stamp = _file_stamp(path)
        if attachments is not None:
            attachments[source_path] = stamp
        size = stamp.size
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


def _corpus_fingerprint(corpus: CheckedCorpus | None) -> str:
    if corpus is None:
        return ""
    digest = hashlib.sha256()
    for group in (
        sorted(sorted(parts) for parts in corpus.withheld_inputs),
        sorted(corpus.texts_by_document.items()),
    ):
        for item in group:
            digest.update(json.dumps(item, ensure_ascii=False).encode("utf-8"))
            digest.update(b"\n")
    return digest.hexdigest()


@dataclass
class _SourceIndex:
    evals: dict[Path, tuple[FileStamp, bool, bool]] = field(default_factory=dict)
    runs: dict[Path, tuple[FileStamp, bool]] = field(default_factory=dict)

    def files(
        self, project_path: Path, splits: frozenset[str]
    ) -> dict[Path, FileStamp]:
        files = {project_path: _file_stamp(project_path)}
        current_evals = {}
        current_runs = {}
        for task in Task.iterate_children_paths_in_folder(project_path.parent):
            files[task] = _file_stamp(task)
            track_runs = track_inputs = False
            for path in Eval.iterate_children_paths_in_folder(task.parent):
                stamp = files[path] = _file_stamp(path)
                selection = self.evals.get(path)
                if selection is None or selection[0] != stamp:
                    evaluation = Eval.load_from_file(path, readonly=True)
                    selected = [
                        split
                        for name, split in evaluation.splits.items()
                        if name in splits
                    ]
                    selection = (
                        stamp,
                        any(isinstance(s, TaskRunSplit) for s in selected),
                        any(isinstance(s, EvalInputSplit) for s in selected),
                    )
                current_evals[path] = selection
                track_runs |= selection[1]
                track_inputs |= selection[2]
            if track_inputs:
                for path in EvalInput.iterate_children_paths_in_folder(task.parent):
                    files[path] = _file_stamp(path)
            if track_runs:
                for path in TaskRun.iterate_children_paths_in_folder(task.parent):
                    stamp = _file_stamp(path)
                    dataset = self.runs.get(path)
                    if dataset is None or dataset[0] != stamp:
                        run = TaskRun.load_from_file(path, readonly=True)
                        dataset = stamp, run.eval_source is None
                    current_runs[path] = dataset
                    if dataset[1]:
                        files[path] = stamp
        self.evals = current_evals
        self.runs = current_runs
        for document in Document.iterate_children_paths_in_folder(project_path.parent):
            files[document] = _file_stamp(document)
            for extraction in Extraction.iterate_children_paths_in_folder(
                document.parent
            ):
                files[extraction] = _file_stamp(extraction)
        return files


@dataclass
class _CorpusEntry:
    files: dict[Path, FileStamp]
    attachments: dict[Path, FileStamp]
    index: _SourceIndex
    checked: tuple[CheckedCorpus | None, str]
    expires: float


class RetrievalCache:
    """Share corpus reads for one server. Source stamps are checked on every use."""

    def __init__(self):
        self._entries: OrderedDict[tuple, _CorpusEntry] = OrderedDict()
        self._lock = threading.Lock()
        self._build_locks = [threading.Lock() for _ in range(8)]

    def get(
        self,
        project: Project,
        config: RagConfig,
        role_name: str,
        splits: frozenset[str],
    ) -> tuple[CheckedCorpus | None, str]:
        if project.path is None:
            raise ValueError("Missing project")
        config_path = config.path
        config_stamp = _file_stamp(config_path) if config_path else None
        if config_path:
            config = RagConfig.load_from_file(config_path, readonly=True)
        key = (
            project.path,
            role_name,
            splits,
            config.id,
            config.extractor_config_id,
            tuple(sorted(config.tags or ())),
        )
        with self._build_locks[hash(key) % len(self._build_locks)]:
            with self._lock:
                entry = self._entries.get(key)
                if entry is not None:
                    self._entries.move_to_end(key)
            index = entry.index if entry is not None else _SourceIndex()
            files = index.files(project.path, splits)
            if config_path and _file_stamp(config_path) != config_stamp:
                raise ValueError("Retrieval configuration changed during scan")
            if (
                entry
                and entry.expires > time.monotonic()
                and entry.files == files
                and all(
                    _file_stamp(path) == stamp
                    for path, stamp in entry.attachments.items()
                )
            ):
                return entry.checked
            attachments: dict[Path, FileStamp] = {}
            corpus = checked_retrieval_corpus(
                project, config, splits, attachments=attachments
            )
            if (
                (config_path and _file_stamp(config_path) != config_stamp)
                or files != index.files(project.path, splits)
                or any(
                    _file_stamp(path) != stamp for path, stamp in attachments.items()
                )
            ):
                raise ValueError("Retrieval sources changed during scan")
            checked = corpus, _corpus_fingerprint(corpus)
            with self._lock:
                self._entries[key] = _CorpusEntry(
                    files, attachments, index, checked, time.monotonic() + 60
                )
                while len(self._entries) > 2:
                    self._entries.popitem(last=False)
            return checked

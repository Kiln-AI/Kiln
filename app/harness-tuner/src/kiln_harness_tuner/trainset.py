"""Compute the loop’s frozen train membership for each eval.

At startup the loop computes the train set from the evals' split definitions:

1. Every eval's every split is evaluated. A split filter this module cannot
   evaluate — anything but `tag::<name>` — refuses the start
   (`TrainSetError`), and so does a TRAIN split whose filter is `all`: it
   selects every item, val and test included, so it cannot be the boundary.
2. A candidate train item is one in some eval's train split.
3. It is dropped when ANY of these holds:
   - it is in any eval's non-train split (whatever the split is called), so
     an item that is train for one eval and val for another is out;
   - it carries a held-out tag — the quarantine's shared set
     (`SplitMembership.heldout_tags`): the tag of any non-train split, or a
     tag named `val`, `test`, `val_*`, `test_*`, `holdout*` or `heldout*`
     (any case) whether a current eval uses it or not, minus the tags a
     train split uses;
   - its input text is the input text of an item that a rule above holds
     out (`quarantine.input_key`: case and runs of white space ignored):
     the same example under another id. The quarantine survey counts these
     with the overlaps.

The result is two sets (eval inputs and dataset task runs) and, per eval,
the train items of that eval. Kiln independently enforces current role visibility for
new drives and eval results, including their historical subject data.

It is written to `runs/<run_id>/train_set.json` before the first dispatch;
the loop uses it to constrain train evidence and typed build workflows.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kiln_harness_tuner.quarantine import (
    _children,
    _split_refs,
    input_key,
    looks_held_out,
    membership,
    task_dirs,
)

TRAIN = "train"
FILE_NAME = "train_set.json"


class TrainSetError(RuntimeError):
    """The train set cannot be decided safely. A start-up refusal."""


def held_out_by_name(tag: Any) -> bool:
    """A tag whose NAME says held out — the quarantine's own rule."""
    return looks_held_out(tag)


@dataclass(frozen=True)
class TrainSet:
    eval_inputs: frozenset[str] = frozenset()
    task_runs: frozenset[str] = frozenset()  # dataset items of V1 evals
    per_eval: dict[str, frozenset[str]] = field(default_factory=dict)
    heldout_tags: frozenset[str] = frozenset()

    # Version-one snapshots already partition ids by eval and by source globally.
    # Persist the train source per eval so a split changing its source cannot
    # substitute a different record with the same id.
    train_sources: dict[str, str] = field(default_factory=dict)

    def contains(self, eval_id: str, source: str, item_id: str) -> bool:
        if item_id not in self.per_eval.get(eval_id, ()):
            return False
        if eval_id in self.train_sources:
            return self.train_sources[eval_id] == source
        # Historical files have no per-eval source. Only unambiguous ids
        # can be attributed to a source.
        inputs, runs = item_id in self.eval_inputs, item_id in self.task_runs
        return inputs != runs and (inputs if source == "eval_input" else runs)

    @property
    def ids(self) -> frozenset[str]:
        return self.eval_inputs | self.task_runs

    def to_json(self) -> dict[str, Any]:
        return {
            "version": 1,
            "eval_inputs": sorted(self.eval_inputs),
            "task_runs": sorted(self.task_runs),
            "per_eval": {e: sorted(v) for e, v in sorted(self.per_eval.items())},
            "heldout_tags": sorted(self.heldout_tags),
            "train_sources": self.train_sources,
        }

    @staticmethod
    def from_json(data: Any) -> TrainSet:
        if not isinstance(data, dict) or data.get("version") != 1:
            raise TrainSetError(
                "not a train set file (version 1)."
                "\nfix: start the run again — the loop writes train_set.json at"
                " start-up."
            )

        def strings(value: Any) -> frozenset[str]:
            if not isinstance(value, list):
                raise TrainSetError(
                    "a train set field is not a list."
                    "\nfix: start the run again — the loop writes train_set.json"
                    " at start-up."
                )
            return frozenset(str(v) for v in value)

        per_eval = data.get("per_eval")
        if not isinstance(per_eval, dict):
            raise TrainSetError(
                "per_eval is not an object."
                "\nfix: start the run again — the loop writes train_set.json at"
                " start-up."
            )
        sources = data.get("train_sources", {})
        if not isinstance(sources, dict) or any(
            source not in ("eval_input", "task_run") for source in sources.values()
        ):
            raise TrainSetError(
                "Invalid train source.\nfix: restart the run to rebuild its train set."
            )
        return TrainSet(
            train_sources=sources,
            eval_inputs=strings(data.get("eval_inputs")),
            task_runs=strings(data.get("task_runs")),
            per_eval={str(e): strings(v) for e, v in per_eval.items()},
            heldout_tags=strings(data.get("heldout_tags", [])),
        )

    def write(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_json(), indent=1) + "\n")

    @staticmethod
    def load(path: Path) -> TrainSet:
        try:
            return TrainSet.from_json(json.loads(path.read_text()))
        except (OSError, ValueError) as exc:
            raise TrainSetError(
                f"cannot read {path} ({exc})."
                "\nfix: start the run again — the loop writes train_set.json at"
                " start-up."
            ) from exc


def _tags(record: dict[str, Any]) -> set[str]:
    return {str(t) for t in record.get("tags") or []}


def _select(filter_id: str, pool: dict[str, dict[str, Any]], where: str) -> set[str]:
    if filter_id.startswith("tag::") and len(filter_id) > 5:
        tag = filter_id.removeprefix("tag::")
        return {i for i, d in pool.items() if tag in _tags(d)}
    if filter_id == "all":
        return set(pool)
    raise TrainSetError(
        f"{where} uses the split filter {filter_id!r}, which the train-set"
        " computation does not evaluate (only 'tag::<name>').\n"
        "fix: give that split a 'tag::<name>' filter; the loop does not start"
        " while the train boundary is unclear."
    )


@dataclass(frozen=True)
class TrainRecord:
    source: str
    id: str
    doc: dict[str, Any]
    eval_ids: set[str]


def _task_snapshot(task_dir: Path) -> tuple[TrainSet, list[TrainRecord]]:
    inputs = {
        str(d.get("id")): d
        for _p, d in _children(task_dir / "eval_inputs", "eval_input.kiln")
    }
    runs = {
        str(d.get("id")): d for _p, d in _children(task_dir / "runs", "task_run.kiln")
    }
    split_tags: set[str] = set()
    train_tags: set[str] = set()
    train: dict[str, set[tuple[str, str]]] = {}
    train_sources: dict[str, str] = {}
    held: set[tuple[str, str]] = set()
    for eval_dir, eval_def in _children(task_dir / "evals", "eval.kiln"):
        eval_id = str(eval_def.get("id"))
        for name, (source, filter_id) in _split_refs(eval_def).items():
            where = f"eval {eval_id} ({eval_dir.name}) split {name!r}"
            if name == TRAIN and filter_id == "all":
                raise TrainSetError(
                    f"{where} selects 'all' items: every val and test item would"
                    " be train.\nfix: give the train split a 'tag::<name>' filter."
                )
            pool = inputs if source == "eval_input" else runs
            kind = "eval_input" if source == "eval_input" else "task_run"
            members = {(kind, i) for i in _select(filter_id, pool, where)}
            if filter_id.startswith("tag::"):
                (train_tags if name == TRAIN else split_tags).add(
                    filter_id.removeprefix("tag::")
                )
            if name == TRAIN:
                train_sources[eval_id] = kind
                train.setdefault(eval_id, set()).update(members)
            else:
                held |= members
    named = {
        tag
        for pool in (inputs, runs)
        for row in pool.values()
        for tag in _tags(row)
        if looks_held_out(tag)
    }
    heldout_tags = (split_tags | named) - train_tags

    def record_of(key: tuple[str, str]) -> dict[str, Any]:
        kind, item = key
        return (inputs if kind == "eval_input" else runs).get(item, {})

    def held_out(key: tuple[str, str]) -> bool:
        return key in held or bool(_tags(record_of(key)) & heldout_tags)

    every_key = [("eval_input", i) for i in inputs] + [("task_run", i) for i in runs]
    held_texts = {
        text
        for key in every_key
        if held_out(key) and (text := input_key(record_of(key), key[0]))
    }

    def excluded(key: tuple[str, str]) -> bool:
        return held_out(key) or input_key(record_of(key), key[0]) in held_texts

    per_eval = {
        e: frozenset(i for k, i in members if not excluded((k, i)))
        for e, members in train.items()
    }
    owners: dict[tuple[str, str], set[str]] = {}
    for eval_id, members in train.items():
        for key in members:
            if not excluded(key):
                owners.setdefault(key, set()).add(eval_id)
    records = [
        TrainRecord(
            kind, item_id, (inputs if kind == "eval_input" else runs)[item_id], eval_ids
        )
        for (kind, item_id), eval_ids in sorted(owners.items())
    ]
    return TrainSet(
        eval_inputs=frozenset(i for k, i in owners if k == "eval_input"),
        task_runs=frozenset(i for k, i in owners if k == "task_run"),
        per_eval=per_eval,
        heldout_tags=frozenset(heldout_tags),
        train_sources=train_sources,
    ), records


def eligible_records(
    project_root: Path, task_id: str, frozen: TrainSet | None
) -> Iterable[TrainRecord]:
    """Yield eligible records from the same disk snapshot used to decide membership."""
    for task_dir in task_dirs(project_root, task_id):
        _, records = _task_snapshot(task_dir)
        for record in records:
            if frozen is None or record.id in (
                frozen.eval_inputs
                if record.source == "eval_input"
                else frozen.task_runs
            ):
                yield record


def measurement_items(
    project_root: Path, task_id: str, frozen: TrainSet, split: str
) -> dict[str, set[tuple[str, str]]]:
    """Current, source-qualified membership for train jobs and validation aggregates."""
    by_eval: dict[str, set[tuple[str, str]]] = {}
    if split == "train":
        for record in eligible_records(project_root, task_id, frozen):
            for eval_id in record.eval_ids:
                if frozen.contains(eval_id, record.source, record.id):
                    by_eval.setdefault(eval_id, set()).add((record.source, record.id))
    elif split == "val":
        for task_dir in task_dirs(project_root, task_id):
            member, _ = membership(task_dir)
            for eval_id in member.by_eval:
                by_eval.setdefault(eval_id, set()).update(
                    member.validation_items(eval_id)
                )
    return by_eval


def compute(project_root: Path, task_id: str) -> TrainSet:
    """The train set of the task's project on disk (see the module doc)."""
    dirs = task_dirs(project_root, task_id)
    if not dirs:
        raise TrainSetError(
            f"no task directory for task {task_id} under {project_root}/tasks —"
            " the train set cannot be computed.\nfix: check --project-path and"
            " --task-id."
        )
    parts = [_task_snapshot(d)[0] for d in dirs]
    return merge(parts)


def merge(parts: Iterable[TrainSet]) -> TrainSet:
    inputs: set[str] = set()
    runs: set[str] = set()
    per_eval: dict[str, set[str]] = {}
    tags: set[str] = set()
    sources: dict[str, set[str]] = {}
    for p in parts:
        for e, source in p.train_sources.items():
            sources.setdefault(e, set()).add(source)
        inputs |= p.eval_inputs
        runs |= p.task_runs
        tags |= p.heldout_tags
        for e, v in p.per_eval.items():
            per_eval.setdefault(e, set()).update(v)
    return TrainSet(
        frozenset(inputs),
        frozenset(runs),
        {e: frozenset(v) for e, v in per_eval.items()},
        frozenset(tags),
        {e: next(iter(kinds)) for e, kinds in sources.items() if len(kinds) == 1},
    )

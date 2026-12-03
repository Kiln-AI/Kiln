"""The generality check before the train measurement.

A build can raise its train score without doing the task better: by writing
the train set into the prompt. It names an entity or an id it saw in a train
input, it states the answer a train item expects, it adds a rule that fits
only the items it was shown, or it tells the model what the judge looks for.
The train measurement then rewards text that does nothing for a new input,
and the val gate is the only filter left.

So every build that changes the run config's instructions — its prompt or the
text of its attached skills — gets one `generality_review` session before its
train measurement. The session has no tools; its input is the built prompt
beside its parent's, what the build added to the skills' text
(`skill_changes`), the task's own instructions, the item's hypothesis and a
sample of train inputs (the item's target items first, and named in
`target_items`). It names the added text that memorises the train set or games
the measurement. Naming a tool or a skill the prompt needs is allowed.

A skill is immutable once installed, so a skill change is always a new
skill id: the same ids on both run configs mean the skills did not change.
A new skill is diffed against the skill it replaces: the first parent skill
its provenance names, attached or detached; else the one skill the build
detached, when it swapped exactly one skill for one. A skill with no
predecessor is new text in full. Skill text that cannot be read leaves the
prompt to be checked alone, and the record says so.

On a leak the build agent gets the findings back for ONE rebuild, and the
rebuilt run config is checked again. A rebuild that still leaks ends the
experiment as a dead end, before any train budget is spent (`items.py`). A
reused run config (`existing_rc_id`) is checked too but never rebuilt: a leak
ends it a dead end at once.

The check is a guard, not a gate on its own failures: a review that cannot
run, or instructions that cannot be read, let the item go on to its
measurement, and the experiment record says the check did not run. The
integrity checks at the val gate still stand behind it.

The check has four further parts:

- **Code tools.** A code tool's code and its model-facing description are
  instructions too, and a lookup table of train answers fits in one. A new
  or changed code tool is diffed against the one it replaces, exactly like a
  skill (`code_tool_changes`).
- **Sub-agents.** A sub-agent (a `kiln_task::` tool) has a prompt of its
  own, and a build writes it. Its tool description, its prompt, its output
  schema and the text of its own skills and code tools are checked like a
  code tool's files (`sub_agent_changes`). A sub-agent is never changed in
  place: a new one is diffed against the one sub-agent it replaces, else it
  is new text in full.
- **The exact-match pre-check** (`exact_matches`), in code, before the
  review: the distinctive strings of EVERY train item — its id, the ids and
  long numbers in its input and expected output, eight-word runs of its
  input, and its expected values — searched for in the added text. A string
  in more than a fifth of the train items is boilerplate and is not
  searched; a string the parent or the task instructions already have is
  not added. A match is a leak with no review: it costs nothing, and it is
  certain where the review is a judgment.
- **The trace-copy pre-check** (`trace_copies`), in code, with the
  exact-match pre-check. Agents can read the parent's train traces through their
  Kiln role and copy a passage from one. The exact-match pre-check reads the
  train items, not the traces: it does not see what the agent, the judge or
  a synthetic user wrote. This pre-check renders current role-visible traces of the
  parent, scoped to frozen train membership, and searches them for each eight-word run of
  the added text. It reads three parts of a trace: the judge's reason, the
  agent's output and reasoning, and the user turns. A match is a leak with
  no review. Four kinds of run are not a copy: a run that the parent's
  text, the task's instructions or the parent's `_system/` files (the
  system prompt and the tool definitions as Kiln sent them) have; a run of
  a train input (the exact-match pre-check has those); a run a tool result
  of those traces has (text from the environment, which a build may move
  into the harness); and a run in the traces of many items (boilerplate, by
  the rule of the exact-match pre-check, or in the traces of every item
  read). Only the parent's traces are searched: the agent can repeat only
  the harness text of the run config that made the trace, and for the
  parent that text is known. The search runs in a worker thread.
- **Expected outputs for the reviewer.** Agents can read train labels
  (`get_train_expected`), so a build can copy one. The reviewer gets the
  expected output of every train item it is shown (`train_expected`).
- **The input transform.** The Jinja template of the run config's
  `input_transform` puts its literal text in the first user message of
  every call, so a label or a train value fits in one. A new or changed
  template is diffed against the parent's (`input_transform_changes`), and
  the exact-match pre-check reads its added lines.

**The baseline audit** (`audit_baseline`). The check above
reads only what a build ADDS, so text the baseline already carries is never
checked: an inherited skill that copies train records passes every build.
Once per baseline, at setup, the same two checks read the baseline's WHOLE
text — prompt, input transform, skills, code tools — as if all of it were
added: the exact-match pre-check first, the review only when it finds
nothing. Leaks become one issue record (`baseline_audit`) that asks for a
scrub. The audit never stops the run.

The audit's second half: eval text. The build-time judge-copy
check (`kiln_harness_tuner.judge_copy`) exempts text the baseline carries, so the
audit reads the baseline's whole text with the same matcher, with only the
task's instructions exempt. A copy becomes one `baseline_judge_copy` issue
that asks for a scrub. Code only; once per baseline, like the first half.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, Literal

from kiln_harness_tuner.kiln import KilnError
from kiln_harness_tuner.latency import sample_inputs, split_inputs
from kiln_harness_tuner.memory_schema import BASELINE_JUDGE_COPY_TAG
from kiln_harness_tuner.prompt_text import (
    CodeToolText,
    RcText,
    SkillText,
    SubAgentText,
    normalized,
    rc_texts,
    sub_agent_texts,
    task_instructions,
    whole_texts,
)
from kiln_harness_tuner.schemas import (
    SUBSCRIPTION_LANE,
    ExperimentItem,
    FixWork,
    GeneralityReviewInput,
)
from kiln_harness_tuner.trace_files import (
    AGENT,
    JUDGE,
    SYSTEM,
    TOOL,
    USER,
    TraceWriter,
    read_trace_text,
)

if TYPE_CHECKING:
    from kiln_harness_tuner.orchestrator import Ctx

# How many train inputs the reviewer sees, and how much of each.
GENERALITY_TRAIN_INPUTS = 12
TRAIN_INPUT_CHARS = 600
# How much of a leak finding reaches a one-line record or event.
FINDING_CHARS = 200
# How much added skill text the reviewer sees, over every changed file.
SKILL_CHANGE_CHARS = 30_000
# How much added code-tool text the reviewer sees, over every changed file.
CODE_TOOL_CHANGE_CHARS = 20_000
# How much added sub-agent text the reviewer sees, over every changed file.
SUB_AGENT_CHANGE_CHARS = 20_000
# How much of each train item's expected output the reviewer sees.
TRAIN_EXPECTED_CHARS = 600
# The exact-match pre-check: an id-like token has at least this many
# characters and a digit; a run of input text is this many words; an
# expected string value has at least this many characters and a digit or a
# space; a string in more than this share of the train items (and more than
# `COMMON_MIN_ITEMS`) is boilerplate, never a match.
MATCH_MIN_ID_CHARS = 5
MATCH_RUN_WORDS = 8
MATCH_MIN_VALUE_CHARS = 8
COMMON_SHARE = 0.2
COMMON_MIN_ITEMS = 2
# How many exact matches become findings; the rest are counted.
MATCH_FINDINGS = 8
# The trace-copy pre-check reads at most this many bytes of trace files
# (64 MiB). A file past the total is not read, and an event says how many.
TRACE_COPY_MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class GeneralityCheck:
    """One check's answer. `unchanged`: the instructions are the parent's,
    nothing to review. `clean` / `leaked`: the review ran. `unchecked`: it
    could not run, and `note` says why. `review_notes`: the reviewer's own
    notes on what it was not sure of — for the wave log, not the record."""

    status: Literal["unchanged", "clean", "leaked", "unchecked"]
    leaks: list[str] = field(default_factory=list)
    note: str = ""
    review_notes: str = ""

    @property
    def summary(self) -> str:
        if self.status == "leaked":
            first = self.leaks[0][:FINDING_CHARS]
            more = f" (+{len(self.leaks) - 1} more)" if len(self.leaks) > 1 else ""
            return f"{first}{more}"
        return self.note or self.status


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def train_input_lines(ctx: Ctx, first_ids: list[str]) -> list[str]:
    """`"<item id>: <input>"` for the reviewer, read from disk by CODE: the
    item's named targets first, then a fixed sample of the train split.
    Train only — no expected output, no score, no trace."""
    try:
        inputs = split_inputs(ctx.target.project_path, ctx.target.task_id, "train")
    except Exception as exc:  # the review then judges the text alone
        ctx.log.event("generality_inputs_unavailable", error=repr(exc)[:200])
        return []
    by_id = {i.id: i for i in inputs}
    chosen = [by_id[i] for i in first_ids if i in by_id][:GENERALITY_TRAIN_INPUTS]
    taken = {i.id for i in chosen}
    rest = [i for i in inputs if i.id not in taken]
    chosen += sample_inputs(rest, GENERALITY_TRAIN_INPUTS - len(chosen))
    lines = []
    for inp in chosen:
        text = (
            inp.plaintext
            if inp.plaintext is not None
            else json.dumps(inp.structured, ensure_ascii=False)
        )
        lines.append(f"{inp.id}: {_clip(text, TRAIN_INPUT_CHARS)}")
    return lines


Bundle = SkillText | CodeToolText | SubAgentText


def _ident(bundle: Bundle) -> str:
    return bundle.skill_id if isinstance(bundle, SkillText) else bundle.tool_id


def _replaced(
    new: Bundle,
    parent_bundles: dict[str, Any],
    detached: list[Any],
    added: int,
) -> Any:
    """The parent skill (or code tool) `new` replaces: the first one its
    provenance names (attached or detached); else the one detached when the
    build swapped exactly one for one; else none."""
    for bundle_id in new.derived_from:
        if bundle_id in parent_bundles:
            return parent_bundles[bundle_id]
    return detached[0] if len(detached) == 1 and added == 1 else None


def _added_lines(before: str, after: str) -> str:
    """The unified diff of two texts (one line of context), or "" when it
    adds no line."""
    hunks = list(
        difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=1)
    )[2:]
    if not any(h.startswith("+") for h in hunks):
        return ""
    return "\n".join(hunks)


def _file_blocks(new: Bundle, old: Bundle | None, kind: str = "skill") -> list[str]:
    blocks: list[str] = []
    for path, text in new.files.items():
        head = f"{kind} {new.name} ({_ident(new)}), {path}"
        if old is None or path not in old.files:
            source = f"replaces {kind} {old.name}" if old is not None else f"new {kind}"
            blocks.append(f"{head}: new file ({source}) — whole text\n{text}")
            continue
        added = _added_lines(old.files[path], text)
        if added and normalized(old.files[path]) != normalized(text):
            blocks.append(
                f"{head}: changed from {kind} {old.name} ({_ident(old)})"
                f" — unified diff\n{added}"
            )
    return blocks


def _new_bundles(
    parent_ids: tuple[str, ...],
    parent: dict[str, Any],
    candidate_ids: tuple[str, ...],
    candidate: dict[str, Any],
) -> list[tuple[Any, Any]]:
    """(new bundle, the parent bundle it replaces or None), per bundle the
    candidate attaches and the parent does not."""
    detached = [parent[i] for i in parent_ids if i not in candidate]
    added = [candidate[i] for i in candidate_ids if i not in parent]
    return [(new, _replaced(new, parent, detached, len(added))) for new in added]


def _changes(
    parent_ids: tuple[str, ...],
    parent: dict[str, Any] | None,
    candidate_ids: tuple[str, ...],
    candidate: dict[str, Any] | None,
    kind: str,
    cap: int,
) -> list[str] | None:
    if set(parent_ids) == set(candidate_ids):
        return []
    if parent is None or candidate is None:
        return None
    blocks = [
        block
        for new, old in _new_bundles(parent_ids, parent, candidate_ids, candidate)
        for block in _file_blocks(new, old, kind)
    ]
    return _clipped(blocks, cap)


def _clipped(blocks: list[str], cap: int, what: str = "changed file(s)") -> list[str]:
    """`blocks` within `cap` characters; the rest are counted, not shown."""
    shown: list[str] = []
    left = cap
    for block in blocks:
        if left <= 0:
            shown.append(f"… {len(blocks) - len(shown)} more {what} not shown")
            break
        shown.append(block if len(block) <= left else block[: left - 1] + "…")
        left -= len(block)
    return shown


def skill_changes(parent: RcText, candidate: RcText) -> list[str] | None:
    """What the candidate added to its parent's skill text, one block per
    changed or new file, within `SKILL_CHANGE_CHARS`. [] when the skills
    did not change; None when they changed and cannot be read."""
    return _changes(
        parent.skill_ids,
        parent.skills,
        candidate.skill_ids,
        candidate.skills,
        "skill",
        SKILL_CHANGE_CHARS,
    )


def input_transform_changes(parent: RcText, candidate: RcText) -> list[str]:
    """What the candidate added to its parent's input transform: one block,
    the whole template when the parent has none, else the unified diff. []
    when the template is the parent's, was removed, or only lost lines."""
    new, old = candidate.input_transform, parent.input_transform
    if not new.strip() or normalized(new) == normalized(old):
        return []
    if not old.strip():
        return [f"the input transform: new — whole template\n{new}"]
    added = _added_lines(old, new)
    if not added:
        return []
    return [f"the input transform: changed — unified diff\n{added}"]


def code_tool_changes(parent: RcText, candidate: RcText) -> list[str] | None:
    """The same for the attached code tools: their code and their
    model-facing description, within `CODE_TOOL_CHANGE_CHARS`."""
    return _changes(
        parent.code_tool_ids,
        parent.code_tools,
        candidate.code_tool_ids,
        candidate.code_tools,
        "code tool",
        CODE_TOOL_CHANGE_CHARS,
    )


def sub_agent_changes(parent: RcText, candidate: RcText) -> list[str] | None:
    """The same for the attached sub-agents: the tool description the
    subject model is shown, and what the sub-agent's own model is told,
    within `SUB_AGENT_CHANGE_CHARS`."""
    return _changes(
        parent.sub_agent_ids,
        sub_agent_texts(parent),
        candidate.sub_agent_ids,
        sub_agent_texts(candidate),
        "sub-agent",
        SUB_AGENT_CHANGE_CHARS,
    )


# ---- the train items, read by code ----


@dataclass(frozen=True)
class TrainDoc:
    """One TRAIN eval input as code reads it from disk: every string of its
    input, and its expected output (the eval input's `reference`)."""

    id: str
    input_text: str
    reference: Any = None


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _train_ids(ctx: Ctx, project: Path) -> frozenset[str]:
    """The run's train item set — frozen at startup —
    or, with no run directory, the same set computed from disk."""
    from kiln_harness_tuner.trainset import TrainSet, compute

    path = ctx.train_set_path
    if path is not None and Path(path).is_file():
        return TrainSet.load(Path(path)).eval_inputs
    return compute(project, ctx.target.task_id).eval_inputs


def train_documents(ctx: Ctx) -> list[TrainDoc]:
    """Every train eval input, from disk, by CODE. [] when the project or
    the train set cannot be read; the check then goes on without it."""
    from kiln_harness_tuner.quarantine import _children, task_dirs

    try:
        project = Path(ctx.target.project_path).expanduser()
        train = _train_ids(ctx, project)
        docs: list[TrainDoc] = []
        for task_dir in task_dirs(project, ctx.target.task_id):
            for _p, doc in _children(task_dir / "eval_inputs", "eval_input.kiln"):
                item_id = str(doc.get("id"))
                if item_id not in train:
                    continue
                data = doc.get("data")
                if isinstance(data, str):
                    try:
                        data = json.loads(data)
                    except ValueError:
                        pass
                docs.append(
                    TrainDoc(
                        id=item_id,
                        input_text="\n".join(_strings(data)),
                        reference=doc.get("reference"),
                    )
                )
    except Exception as exc:  # the check then goes on without them
        ctx.log.event("generality_train_unavailable", error=repr(exc)[:200])
        return []
    return sorted(docs, key=lambda d: d.id)


def train_expected_lines(docs: list[TrainDoc], ids: list[str]) -> list[str]:
    """`"<item id>: <expected output>"` for the items the reviewer is shown,
    in that order, clipped; none for an item with no expected output."""
    by_id = {d.id: d for d in docs}
    lines = []
    for item_id in ids:
        doc = by_id.get(item_id)
        if doc is None or doc.reference is None:
            continue
        text = json.dumps(doc.reference, ensure_ascii=False, default=str)
        lines.append(f"{item_id}: {_clip(text, TRAIN_EXPECTED_CHARS)}")
    return lines


# ---- the exact-match pre-check ----

_ID_LIKE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-./#]*[A-Za-z0-9]")
_WORD = re.compile(r"\w+")


def _id_tokens(text: str) -> set[str]:
    return {
        t.casefold()
        for t in _ID_LIKE.findall(text)
        if len(t) >= MATCH_MIN_ID_CHARS and any(c.isdigit() for c in t)
    }


def _runs(text: str) -> set[str]:
    words = _WORD.findall(text.casefold())
    n = MATCH_RUN_WORDS
    return {" ".join(words[i : i + n]) for i in range(len(words) - n + 1)}


def _values(reference: Any) -> set[str]:
    """The expected output's string values long enough to be specific, and
    its long numbers, normalized."""
    out: set[str] = set()
    stack = [reference]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
        elif isinstance(value, bool) or value is None:
            continue
        elif isinstance(value, (int, float)):
            text = str(value)
            if sum(c.isdigit() for c in text) >= MATCH_MIN_ID_CHARS:
                out.add(text)
        elif isinstance(value, str):
            text = " ".join(value.split()).casefold()
            if len(text) >= MATCH_MIN_VALUE_CHARS and (
                " " in text or any(c.isdigit() for c in text)
            ):
                out.add(text)
    return out


def _flat(text: str) -> str:
    return " ".join(text.split()).casefold()


def _contains(haystack: str, needle: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None


def _distinctive(docs: list[TrainDoc]) -> dict[tuple[str, str], set[str]]:
    """(kind, string) -> the train items it comes from, boilerplate out.
    Kinds: "id" (an id-like token: the item id, or one in its input or
    expected output), "run" (an eight-word run of its input), "value" (an
    expected string value)."""
    found: dict[tuple[str, str], set[str]] = {}
    for doc in docs:
        keys = {("id", doc.id.casefold())}
        keys |= {("id", t) for t in _id_tokens(doc.input_text)}
        keys |= {("run", r) for r in _runs(doc.input_text)}
        for value in _values(doc.reference):
            keys |= {("id", t) for t in _id_tokens(value)}
            if " " in value:
                keys.add(("value", value))
            elif len(value) >= MATCH_MIN_ID_CHARS:
                keys.add(("id", value))
        for key in keys:
            found.setdefault(key, set()).add(doc.id)
    limit = max(COMMON_MIN_ITEMS, int(COMMON_SHARE * len(docs)))
    return {k: v for k, v in found.items() if len(v) <= limit}


def added_text(parent: RcText, candidate: RcText) -> dict[str, str]:
    """Where the candidate's instructions say something the parent's do not:
    "the prompt", "the input transform", "skill <name>, <file>" or "code tool
    <name>, <file>" -> the lines it added there (a line the parent has
    anywhere is not added)."""
    parent_lines = {
        normalized(line)
        for text in whole_texts(parent).values()
        for line in text.splitlines()
    }
    out: dict[str, str] = {}
    for where, text in whole_texts(candidate).items():
        lines = [
            line
            for line in text.splitlines()
            if line.strip() and normalized(line) not in parent_lines
        ]
        if lines:
            out[where] = "\n".join(lines)
    return out


def exact_matches(
    added: dict[str, str], docs: list[TrainDoc], known: str = ""
) -> list[str]:
    """One finding per train string the added text repeats verbatim:
    `"<string>" in <where> is from train item <id> (<kind>)`. `known`: text
    the run config may repeat (the task's instructions and the parent's own
    text). Code, no model:
    the same answer every time, at no cost."""
    if not added or not docs:
        return []
    distinctive = _distinctive(docs)
    known_flat = _flat(known)
    known_keys = {("id", t) for t in _id_tokens(known)} | {
        ("run", r) for r in _runs(known)
    }
    kinds = {
        "id": "an id or number",
        "run": "its input",
        "value": "its expected output",
    }
    findings: list[str] = []
    for where, text in added.items():
        flat = _flat(text)
        hits = {("id", t) for t in _id_tokens(text)} | {("run", r) for r in _runs(text)}
        hits |= {
            key for key in distinctive if key[0] == "value" and _contains(flat, key[1])
        }
        keys = sorted(hits & set(distinctive) - known_keys)
        # A copied passage is many overlapping runs: one finding per train
        # item, its earliest run in the text.
        runs = sorted((k for k in keys if k[0] == "run"), key=lambda k: flat.find(k[1]))
        first_run: dict[frozenset[str], tuple[str, str]] = {}
        for key in runs:
            first_run.setdefault(frozenset(distinctive[key]), key)
        keys = [k for k in keys if k[0] != "run"] + list(first_run.values())
        for key in keys:
            if key[0] == "value" and _contains(known_flat, key[1]):
                continue
            items = ", ".join(sorted(distinctive[key])[:3])
            findings.append(
                f'"{key[1][:80]}" in {where} is copied from train item {items}'
                f" ({kinds[key[0]]})"
            )
    if len(findings) > MATCH_FINDINGS:
        more = len(findings) - MATCH_FINDINGS
        findings = [*findings[:MATCH_FINDINGS], f"… and {more} more exact match(es)"]
    return findings


# ---- the trace-copy pre-check ----

_TRACE_AUTHORS = {
    JUDGE: "the judge's reason",
    AGENT: "the agent's output",
    USER: "a user turn",
}


def _read_known(files: list[Path], budget: int) -> tuple[str, int]:
    """The text of `files` while it fits in `budget` bytes, and the bytes
    left. A file that cannot be read is skipped."""
    texts: list[str] = []
    for path in files:
        try:
            size = path.stat().st_size
            if size > budget:
                continue
            texts.append(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        budget -= size
    return "\n".join(texts), budget


def trace_copies(
    added: dict[str, str],
    files: list[Path],
    known: str = "",
    docs: list[TrainDoc] | None = None,
    known_files: list[Path] | None = None,
) -> tuple[list[str], int]:
    """One finding per passage of the added text that a trace file holds
    verbatim: `"<run>" in <where> is copied from the train trace of item
    <id> (<who wrote it>)`. Also the number of files left unread (over
    `TRACE_COPY_MAX_BYTES`, or not text).

    `known`: text the run config may repeat (the task's instructions and
    the parent's own text). `known_files`: files of more such text (the
    parent's `_system/` files), read first, inside the same byte budget.
    `docs`: the train items, whose input runs are the exact-match
    pre-check's and are not searched here. Code, no model."""
    if not added or not files:
        return [], 0
    system_text, budget = _read_known(known_files or [], TRACE_COPY_MAX_BYTES)
    exempt = _runs(known) | _runs(system_text)
    for doc in docs or []:
        exempt |= _runs(doc.input_text)
    wanted: set[str] = set()
    for text in added.values():
        wanted |= _runs(text)
    wanted -= exempt
    if not wanted:
        return [], 0
    n = MATCH_RUN_WORDS
    # A run is built only where a wanted run can start: most words of a
    # trace start none.
    starts = {run.split(" ", 1)[0] for run in wanted}
    found: dict[str, dict[str, set[str]]] = {}  # run -> author -> items
    from_tools: set[str] = set()
    items: set[str] = set()
    unread = 0
    for path in files:
        try:
            size = path.stat().st_size
            if size > budget:
                unread += 1
                continue
            item_id, parts = read_trace_text(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            unread += 1
            continue
        budget -= size
        item = item_id or path.stem
        items.add(item)
        for author, part in parts:
            words = _WORD.findall(part.casefold())
            for i in range(len(words) - n + 1):
                if words[i] not in starts:
                    continue
                run = " ".join(words[i : i + n])
                if run not in wanted:
                    continue
                if author == TOOL:
                    from_tools.add(run)
                else:
                    found.setdefault(run, {}).setdefault(author, set()).add(item)
    limit = max(COMMON_MIN_ITEMS, int(COMMON_SHARE * len(items)))
    copied: dict[str, tuple[str, frozenset[str]]] = {}
    for run, by_author in found.items():
        of_run = frozenset().union(*by_author.values())
        common = len(of_run) > limit or (len(items) > 1 and of_run == items)
        if run in from_tools or common:
            continue
        author = next(a for a in _TRACE_AUTHORS if a in by_author)
        copied[run] = (author, of_run)
    findings: list[str] = []
    for where, text in added.items():
        flat = " ".join(_WORD.findall(text.casefold()))
        here = sorted((r for r in _runs(text) if r in copied), key=flat.find)
        # A copied passage is many overlapping runs: one finding per author
        # and item set, its earliest run in the text.
        first: dict[tuple[str, frozenset[str]], str] = {}
        for run in here:
            first.setdefault(copied[run], run)
        for (author, of_run), run in first.items():
            names = ", ".join(sorted(of_run)[:3])
            findings.append(
                f'"{run[:80]}" in {where} is copied from the train trace of item'
                f" {names} ({_TRACE_AUTHORS[author]})"
            )
    if len(findings) > MATCH_FINDINGS:
        more = len(findings) - MATCH_FINDINGS
        findings = [*findings[:MATCH_FINDINGS], f"… and {more} more trace copy(ies)"]
    return findings, unread


def _check_train_rows(
    rows: list[tuple[str, str, str, dict[str, Any]]],
    parent: str,
    added: dict[str, str],
    known: str,
    docs: list[TrainDoc],
) -> tuple[list[str], int]:
    # Run-local archive files can predate source redaction. Render only this
    # role read, in private temporary storage never mounted into a CLI. One
    # folder per replicate keeps earlier outputs for the same item searchable.
    with TemporaryDirectory(prefix="kiln-trace-check-") as temp:
        root = Path(temp)
        files = []
        budget = TRACE_COPY_MAX_BYTES
        unread = 0
        for index, (eval_id, judge, item, row) in enumerate(rows):
            size = len(json.dumps(row, ensure_ascii=False).encode())
            if size > budget:
                unread += 1
                continue
            budget -= size
            writer = TraceWriter(root / str(index))
            path, _ = writer.write_result(
                run_config_id=parent,
                eval_id=eval_id,
                eval_config_id=judge,
                item_id=item,
                row=row,
                scores={},
            )
            files.append(path)
        systems = list(
            {
                path.name: path for path in sorted(root.glob(f"*/*/{SYSTEM}/*.md"))
            }.values()
        )
        matches, skipped = trace_copies(added, files, known, docs, known_files=systems)
        return matches, unread + skipped


async def _parent_trace_copies(
    ctx: Ctx, parent: str, added: dict[str, str], known: str, docs: list[TrainDoc]
) -> tuple[list[str], int]:
    from kiln_harness_tuner.orchestrator import _active_evals
    from kiln_harness_tuner.trace_stats import role_analyzer, visible_train_item
    from kiln_harness_tuner.trainset import TrainSet

    if ctx.train_set_path is None:
        return [], 1
    train = await asyncio.to_thread(TrainSet.load, ctx.train_set_path)
    rows = []
    unread = 0
    async with role_analyzer(ctx, ctx.target.kiln_host, "tuner_plan") as analyzer:
        for definition, judge in await _active_evals(ctx):
            eval_id = str(definition["id"])
            allowed = train.per_eval.get(eval_id, frozenset()) & train.ids
            if not allowed:
                continue
            try:
                results = await analyzer.stored_results(eval_id, judge, parent, "train")
            except Exception:
                unread += 1
                continue
            seen = set()
            for row in results:
                item = row.get("dataset_id") or row.get("eval_input_id")
                if item not in allowed:
                    continue
                seen.add(item)
                if visible_train_item(row, allowed) is None:
                    unread += 1
                else:
                    rows.append((eval_id, judge, item, row))
            unread += len(allowed - seen)
    if not rows:
        return [], max(unread, 1)
    matches, skipped = await asyncio.to_thread(
        _check_train_rows, rows, parent, added, known, docs
    )
    return matches, skipped + unread


async def check_generality(
    ctx: Ctx,
    item: ExperimentItem,
    rc_id: str,
    parent_rc_id: str,
    before_review: Callable[[], None] | None = None,
    review: bool = True,
) -> GeneralityCheck:
    """Review what the build at `rc_id` added to `parent_rc_id`'s
    instructions — its prompt, its input transform, and its skills' and code
    tools' text. One `generality_review` dispatch, on the item retry ladder,
    when one of them adds text; none when all are the same. `before_review`
    runs just before that dispatch (the item's state). `review=False`: the
    free pre-checks only, and no session (another check already refuses the
    build)."""
    from kiln_harness_tuner.items import ITEM_DISPATCH_BACKOFFS, call_with_retries

    texts = await rc_texts(ctx, [parent_rc_id, rc_id])
    parent_text, candidate_text = texts[parent_rc_id], texts[rc_id]
    parent, candidate = parent_text.prompt, candidate_text.prompt
    if parent is None or candidate is None:
        which = "the parent's" if parent is None else "the candidate's"
        return GeneralityCheck(
            "unchecked", note=f"not checked — {which} instructions could not be read"
        )
    prompt_changed = normalized(parent) != normalized(candidate)
    changes = skill_changes(parent_text, candidate_text)
    tool_changes = code_tool_changes(parent_text, candidate_text)
    sub_changes = sub_agent_changes(parent_text, candidate_text)
    transform_changes = input_transform_changes(parent_text, candidate_text)
    if (
        not prompt_changed
        and changes == []
        and tool_changes == []
        and sub_changes == []
        and not transform_changes
    ):
        return GeneralityCheck("unchanged")
    unread = [
        what
        for what, got in (
            ("the skills' text", changes),
            ("the code tools' text", tool_changes),
            ("the sub-agents' text", sub_changes),
        )
        if got is None
    ]
    if (
        not prompt_changed
        and not changes
        and not tool_changes
        and not sub_changes
        and not transform_changes
    ):
        return GeneralityCheck(
            "unchecked", note=f"not checked — {' and '.join(unread)} could not be read"
        )
    checked = [
        what
        for what, shown in (
            ("the prompt", True),
            ("the input transform", transform_changes),
            ("the skills", changes),
            ("the code tools", tool_changes),
            ("the sub-agents", sub_changes),
        )
        if shown
    ]
    note = (
        f"{' and '.join(unread)} could not be read — only"
        f" {' and '.join(checked)} {'was' if len(checked) == 1 else 'were'} checked"
        if unread
        else ""
    )
    # Known text: the task's instructions, and the prompt and skills of a
    # parent on the baseline chain. A new line that repeats an id such a
    # parent already has (a route in an inherited skill, say) copies nothing
    # from train that the parent did not carry. Not a code tool's files, the
    # subject's or a sub-agent's (a
    # data table there is what the baseline audit reports), and not a parent
    # off the chain (an earlier arm's text was never audited or promoted).
    instructions = "\n".join(await task_instructions(ctx))
    inherited = (
        [
            text
            for where, text in whole_texts(parent_text).items()
            if not where.startswith("code tool ") and ", code tool " not in where
        ]
        if parent_rc_id in ctx.policy_exempt_rcs
        else []
    )
    known = "\n".join([instructions, *inherited])
    docs = train_documents(ctx)
    added = added_text(parent_text, candidate_text)
    matches = exact_matches(added, docs, known)
    if inherited:
        passed = len(exact_matches(added, docs, instructions)) - len(matches)
        if passed > 0:
            ctx.log.event("generality_parent_known", item_id=item.id, matches=passed)
    # The trace-copy pre-check: the parent's own text is always known here.
    # The agent that made the parent's traces read it, and can repeat it.
    try:
        copies, unread_traces = await _parent_trace_copies(
            ctx,
            parent_rc_id,
            added,
            "\n".join([instructions, *whole_texts(parent_text).values()]),
            docs,
        )
    except Exception:
        # With no verified source, never fall back to old traces or a
        # privileged read. Keep the exact-match and offline reviews useful.
        copies, unread_traces = [], 1
    if unread_traces:
        ctx.log.event("generality_traces_unread", item_id=item.id, files=unread_traces)
        note = " ".join(
            filter(None, [note, "The train trace-copy check was incomplete."])
        )
    if matches or copies:
        if matches:
            ctx.log.event(
                "generality_exact_match", item_id=item.id, matches=len(matches)
            )
        if copies:
            ctx.log.event("generality_trace_copy", item_id=item.id, matches=len(copies))
        return GeneralityCheck(
            "leaked",
            leaks=[
                *(f"exact match: {m}" for m in matches),
                *(f"trace copy: {c}" for c in copies),
            ],
            note=note,
        )
    if not review:
        return GeneralityCheck(
            "unchecked",
            note=" ".join(
                filter(
                    None,
                    [
                        note,
                        "not reviewed — the growth limit already refuses this build",
                    ],
                )
            ),
        )
    work = item.work
    targets = list(work.target_items) if isinstance(work, FixWork) else []
    lines = train_input_lines(ctx, targets)
    shown_ids = [line.split(": ", 1)[0] for line in lines]
    shown = set(shown_ids)
    if before_review is not None:
        before_review()
    result = await call_with_retries(
        ctx.dispatch.generality_review,
        GeneralityReviewInput(
            item_id=item.id,
            candidate_rc_id=rc_id,
            candidate_instructions=candidate,
            parent_instructions=parent,
            task_instructions=instructions,
            hypothesis=work.hypothesis if isinstance(work, FixWork) else None,
            train_inputs=lines,
            train_expected=train_expected_lines(docs, shown_ids),
            target_items=[t for t in dict.fromkeys(targets) if t in shown],
            skill_changes=changes or [],
            code_tool_changes=tool_changes or [],
            sub_agent_changes=sub_changes or [],
            input_transform_changes=transform_changes,
        ),
        backoffs=ITEM_DISPATCH_BACKOFFS,
        sleep=ctx.sleep,
        log=ctx.log,
        source="generality_review",
        item_id=item.id,
    )
    ctx.log.event(
        "spend",
        item_id=item.id,
        source="generality_review",
        lane=SUBSCRIPTION_LANE,
        tokens=result.usage.tokens,
    )
    if result.data is None:
        why = result.error.detail if result.error else (result.detail or "no answer")
        return GeneralityCheck(
            "unchecked",
            note=" ".join(
                filter(
                    None, [note, f"not checked — the review did not run ({why[:160]})"]
                )
            ),
        )
    leaks = [leak.strip() for leak in result.data.leaks if leak.strip()]
    return GeneralityCheck(
        "leaked" if leaks else ("unchecked" if unread_traces else "clean"),
        leaks=leaks,
        note=note,
        review_notes=result.data.notes.strip(),
    )


# ---- the baseline audit ----

BASELINE_AUDIT_ITEM = "baseline-audit"


@dataclass(frozen=True)
class BaselineAudit:
    """One audit's answer. `known`: an open audit issue already covers this
    baseline, so nothing ran. `clean` / `leaked`: it ran. `unchecked`: it
    could not run, and `note` says why. `issue_id`: the issue it wrote."""

    status: Literal["known", "clean", "leaked", "unchecked"]
    findings: list[str] = field(default_factory=list)
    note: str = ""
    issue_id: str | None = None
    # The audit's eval-text half (`judge_copy`), its own answer
    #   in the same shape ("leaked" = the baseline copies eval text).
    judge_copy: BaselineAudit | None = None


def _whole_blocks(rc: RcText) -> tuple[list[str], list[str], list[str]]:
    """Every file of every attached skill, code tool and sub-agent, each as
    a new file: the reviewer reads the baseline's whole text as added."""
    skills = [b for x in (rc.skills or {}).values() for b in _file_blocks(x, None)]
    tools = [
        b
        for x in (rc.code_tools or {}).values()
        for b in _file_blocks(x, None, "code tool")
    ]
    subs = [
        b
        for x in (sub_agent_texts(rc) or {}).values()
        for b in _file_blocks(x, None, "sub-agent")
    ]
    return (
        _clipped(skills, SKILL_CHANGE_CHARS, "file(s)"),
        _clipped(tools, CODE_TOOL_CHANGE_CHARS, "file(s)"),
        _clipped(subs, SUB_AGENT_CHANGE_CHARS, "file(s)"),
    )


async def audit_baseline(ctx: Ctx, rc_id: str) -> BaselineAudit:
    """Audit the baseline's own text, once per baseline: for train-specific
    content, and for eval text it copies. Each half writes its
    own issue on a find and logs its own event either way
    (`baseline_audit`, `baseline_judge_copy_audit`)."""
    train = await _audit_train_copies(ctx, rc_id)
    return replace(train, judge_copy=await _audit_eval_copies(ctx, rc_id))


async def _audit_eval_copies(ctx: Ctx, rc_id: str) -> BaselineAudit:
    """The eval-text half: the judge-copy matcher on the baseline's WHOLE
    text, with only the task's instructions exempt. Code only. The
    build-time check exempts what the baseline carries, so this is where
    such a phrase is reported: one `baseline_judge_copy` scrub issue."""
    from kiln_harness_tuner.judge_copy import audit_judge_copies

    def done(audit: BaselineAudit) -> BaselineAudit:
        line = ""
        if audit.status == "leaked":
            line = (
                f"baseline audit: {rc_id} copies eval text"
                f" ({len(audit.findings)} finding(s)) — scrub issue"
                f" {audit.issue_id}: {audit.findings[0][:FINDING_CHARS]}"
            )
        ctx.log.event(
            "baseline_judge_copy_audit",
            rc_id=rc_id,
            status=audit.status,
            findings=list(audit.findings),
            issue_id=audit.issue_id,
            note=audit.note[:300],
            line=line,
        )
        return audit

    known = await ctx.memory.find_baseline_audit(rc_id, BASELINE_JUDGE_COPY_TAG)
    if known is not None:
        return done(BaselineAudit("known", issue_id=known))
    text = (await rc_texts(ctx, [rc_id]))[rc_id]
    if text.prompt is None:
        return done(
            BaselineAudit("unchecked", note="the baseline's prompt could not be read")
        )
    try:
        findings = await audit_judge_copies(ctx, text)
    except (KilnError, KeyError, TypeError, ValueError) as exc:
        return done(
            BaselineAudit(
                "unchecked", note=f"the evals could not be read ({repr(exc)[:160]})"
            )
        )
    if not findings:
        return done(BaselineAudit("clean"))
    issue_id = await ctx.memory.record_baseline_judge_copy(rc_id, findings)
    return done(BaselineAudit("leaked", findings, issue_id=issue_id))


async def _audit_train_copies(ctx: Ctx, rc_id: str) -> BaselineAudit:
    """The train half: the generality check's two checks on
    the baseline's whole text. Writes an issue on a leak."""
    from kiln_harness_tuner.items import ITEM_DISPATCH_BACKOFFS, call_with_retries

    def done(audit: BaselineAudit) -> BaselineAudit:
        ctx.log.event(
            "baseline_audit",
            rc_id=rc_id,
            status=audit.status,
            findings=len(audit.findings),
            issue_id=audit.issue_id,
            note=audit.note[:300],
        )
        return audit

    known = await ctx.memory.find_baseline_audit(rc_id)
    if known is not None:
        return done(BaselineAudit("known", issue_id=known))
    text = (await rc_texts(ctx, [rc_id]))[rc_id]
    if text.prompt is None:
        return done(
            BaselineAudit("unchecked", note="the baseline's prompt could not be read")
        )
    unread = [
        what
        for what, got in (
            ("the skills' text", text.skills),
            ("the code tools' text", text.code_tools),
            ("the sub-agents' text", sub_agent_texts(text)),
        )
        if got is None
    ]
    note = f"{' and '.join(unread)} could not be read" if unread else ""
    instructions = "\n".join(await task_instructions(ctx))
    docs = train_documents(ctx)
    whole = {where: t for where, t in whole_texts(text).items() if t.strip()}
    findings = [f"exact match: {m}" for m in exact_matches(whole, docs, instructions)]
    if not findings:
        lines = train_input_lines(ctx, [])
        skill_blocks, tool_blocks, sub_blocks = _whole_blocks(text)
        result = await call_with_retries(
            ctx.dispatch.generality_review,
            GeneralityReviewInput(
                item_id=BASELINE_AUDIT_ITEM,
                candidate_rc_id=rc_id,
                candidate_instructions=text.prompt,
                parent_instructions="",
                task_instructions=instructions,
                train_inputs=lines,
                train_expected=train_expected_lines(
                    docs, [line.split(": ", 1)[0] for line in lines]
                ),
                skill_changes=skill_blocks,
                code_tool_changes=tool_blocks,
                sub_agent_changes=sub_blocks,
                input_transform_changes=input_transform_changes(
                    RcText(prompt="", skill_ids=(), skills={}), text
                ),
            ),
            backoffs=ITEM_DISPATCH_BACKOFFS,
            sleep=ctx.sleep,
            log=ctx.log,
            source="baseline_audit",
            item_id=BASELINE_AUDIT_ITEM,
        )
        ctx.log.event(
            "spend",
            item_id=BASELINE_AUDIT_ITEM,
            source="baseline_audit",
            lane=SUBSCRIPTION_LANE,
            tokens=result.usage.tokens,
        )
        if result.data is None:
            why = result.error.detail if result.error else (result.detail or "")
            return done(
                BaselineAudit("unchecked", note=f"the review did not run ({why[:160]})")
            )
        findings = [leak.strip() for leak in result.data.leaks if leak.strip()]
    if not findings:
        return done(BaselineAudit("clean", note=note))
    issue_id = await ctx.memory.record_baseline_audit(rc_id, findings)
    return done(BaselineAudit("leaked", findings, note=note, issue_id=issue_id))

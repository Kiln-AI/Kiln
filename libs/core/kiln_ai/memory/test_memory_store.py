import json
import logging
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event

import pytest
from pydantic import ValidationError

from kiln_ai.datamodel import Memory, Project
from kiln_ai.datamodel.memory import MAX_CONTENT_LENGTH, MAX_OVERVIEW_LENGTH
from kiln_ai.datamodel.model_cache import ModelCache
from kiln_ai.memory import (
    ContentMatchTooExpensiveError,
    InvalidContentMatchError,
    MemoryNotFoundError,
    MemoryStore,
)

BASE = datetime(2026, 7, 1, tzinfo=timezone.utc)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    project = Project(name="store_test", path=tmp_path / "project.kiln")
    project.save_to_file()
    return project


@pytest.fixture
def store(project: Project) -> MemoryStore:
    return MemoryStore(project)


def add(project: Project, overview: str, scope: str, minutes: int, **kw) -> Memory:
    """Create a memory with an explicit created_at (for deterministic ordering)."""
    memory = Memory(
        parent=project,
        overview=overview,
        scope=scope,
        created_at=BASE + timedelta(minutes=minutes),
        **kw,
    )
    memory.save_to_file()
    return memory


# --- construction ---


def test_requires_saved_parent(tmp_path: Path):
    unsaved = Project(name="unsaved")  # no path
    with pytest.raises(ValueError):
        MemoryStore(unsaved)


# --- save ---


def test_save_returns_id_and_writes_file(store: MemoryStore):
    memory = store.save_memory(overview="hello", scope="project", tags=["t"])
    assert memory.id is not None
    assert memory.path is not None and memory.path.exists()
    assert store.get_memories([memory.id])[0].overview == "hello"


# --- list ---


def test_list_newest_first(project: Project, store: MemoryStore):
    add(project, "oldest", "project", minutes=0)
    add(project, "middle", "project", minutes=10)
    add(project, "newest", "project", minutes=20)
    result = store.list_memories()
    assert [row.overview for row in result.listings] == ["newest", "middle", "oldest"]


def test_list_scope_exact_filter(project: Project, store: MemoryStore):
    add(project, "a", "project", minutes=0)
    add(project, "b", "task::1", minutes=1)
    add(project, "c", "task::10", minutes=2)
    result = store.list_memories(scope="task::1")
    assert [row.overview for row in result.listings] == ["b"]


def test_list_tags_and_semantics(project: Project, store: MemoryStore):
    add(project, "both", "project", minutes=2, tags=["x", "y"])
    add(project, "only_x", "project", minutes=1, tags=["x"])
    add(project, "none", "project", minutes=0, tags=[])
    result = store.list_memories(tags=["x", "y"])
    assert [row.overview for row in result.listings] == ["both"]


def test_list_content_match_case_insensitive_over_overview_and_content(
    project: Project, store: MemoryStore
):
    add(project, "overview has ERROR", "project", minutes=2)
    add(project, "clean overview", "project", minutes=1, content="body has error text")
    add(project, "no match", "project", minutes=0, content="nothing relevant")
    result = store.list_memories(content_match="error")
    assert {row.overview for row in result.listings} == {
        "overview has ERROR",
        "clean overview",
    }


def test_list_limit_offset(project: Project, store: MemoryStore):
    for i in range(5):
        add(project, f"m{i}", "project", minutes=i)  # m4 newest
    result = store.list_memories(limit=2, offset=1)
    # newest-first: [m4, m3, m2, m1, m0]; offset 1, limit 2 -> [m3, m2]
    assert [row.overview for row in result.listings] == ["m3", "m2"]


@pytest.mark.parametrize("limit,offset", [(-1, 0), (0, -1), (-2, -3)])
def test_list_rejects_negative_pagination(
    project: Project, store: MemoryStore, limit: int, offset: int
):
    # Negative values would slice from the end and report a wrong remaining count.
    add(project, "m0", "project", minutes=0)
    with pytest.raises(ValueError):
        store.list_memories(limit=limit, offset=offset)


def test_list_content_length(project: Project, store: MemoryStore):
    add(project, "null content", "project", minutes=1)
    add(project, "has content", "project", minutes=0, content="12345")
    by_overview = {
        row.overview: row.content_length for row in store.list_memories().listings
    }
    assert by_overview["null content"] == 0
    assert by_overview["has content"] == 5


def test_list_truncation_remaining_and_tag_counts(project: Project, store: MemoryStore):
    add(project, "m0", "project", minutes=0, tags=["a"])
    add(project, "m1", "project", minutes=1, tags=["a", "b"])
    add(project, "m2", "project", minutes=2, tags=["b"])
    add(project, "m3", "project", minutes=3, tags=["c"])
    add(project, "m4", "project", minutes=4, tags=["c"])
    result = store.list_memories(limit=2)
    # page = [m4, m3]; remainder = [m2, m1, m0]
    assert [row.overview for row in result.listings] == ["m4", "m3"]
    assert result.matched == 5
    assert result.remaining == 3
    assert result.remaining_tag_counts == {"a": 2, "b": 2}


def test_list_no_truncation_when_page_covers_matched(
    project: Project, store: MemoryStore
):
    add(project, "m0", "project", minutes=0, tags=["a"])
    add(project, "m1", "project", minutes=1, tags=["b"])
    result = store.list_memories(limit=10)
    assert result.matched == 2
    assert result.remaining == 0
    assert result.remaining_tag_counts == {}


def test_list_invalid_regex_raises(store: MemoryStore):
    with pytest.raises(InvalidContentMatchError):
        store.list_memories(content_match="[unclosed")


# Nested quantifiers backtrack for an exponential time on a long run of word
# characters that does not end the string. The regex engine holds the GIL for
# all of that time, so the store must stop the search early.
CATASTROPHIC_PATTERN = r"(\w+\s?)+$"
CATASTROPHIC_CONTENT = "a" * (MAX_CONTENT_LENGTH - 1) + "!"


def test_list_catastrophic_regex_is_stopped(project: Project, store: MemoryStore):
    add(project, "slow note.", "project", minutes=0, content=CATASTROPHIC_CONTENT)
    # The regex timeout counts CPU time, so this test does too. Wall time on a
    # loaded test machine is not stable.
    start = time.process_time()
    with pytest.raises(ContentMatchTooExpensiveError):
        store.list_memories(content_match=CATASTROPHIC_PATTERN)
    assert time.process_time() - start < 2


def test_list_content_match_budget_covers_the_whole_call(
    project: Project, store: MemoryStore, monkeypatch: pytest.MonkeyPatch
):
    # The budget is for one list call, not for one record. Records that each
    # finish in time still stop the call when their total passes the budget.
    for i in range(5):
        add(project, f"m{i}", "project", minutes=i)
    ticks = iter(range(100))
    monkeypatch.setattr(
        "kiln_ai.memory.memory_store.time.process_time",
        lambda: next(ticks) * 0.1,
    )
    with pytest.raises(ContentMatchTooExpensiveError):
        store.list_memories(content_match="no_such_text")


def test_list_content_match_keeps_regex_and_escaped_text(
    project: Project, store: MemoryStore
):
    add(project, "cost", "project", minutes=1, content="Total: $5.00 (approx) [est]?")
    add(project, "failure", "project", minutes=0, content="The run raised Error 42.")
    escaped = store.list_memories(content_match=re.escape("$5.00 (approx) [est]?"))
    assert [row.overview for row in escaped.listings] == ["cost"]
    pattern = store.list_memories(content_match=r"error \d+\.$")
    assert [row.overview for row in pattern.listings] == ["failure"]


# --- get ---


def test_get_single_and_many(project: Project, store: MemoryStore):
    a = add(project, "a", "project", minutes=0)
    b = add(project, "b", "project", minutes=1)
    assert {m.overview for m in store.get_memories([a.id])} == {"a"}
    assert {m.overview for m in store.get_memories([a.id, b.id])} == {"a", "b"}


def test_get_unknown_ids_omitted(project: Project, store: MemoryStore):
    a = add(project, "a", "project", minutes=0)
    got = store.get_memories([a.id, "999999999999"])
    assert {m.overview for m in got} == {"a"}


# --- update ---


def test_update_partial_replace_only_provided(project: Project, store: MemoryStore):
    memory = add(project, "orig", "project", minutes=0, content="c", tags=["t"])
    store.update_memory(memory.id, overview="changed")
    got = store.get_memories([memory.id])[0]
    assert got.overview == "changed"
    assert got.content == "c"  # untouched
    assert got.tags == ["t"]  # untouched
    assert got.scope == "project"  # untouched


def test_update_revalidates_provided_field(project: Project, store: MemoryStore):
    memory = add(project, "orig", "project", minutes=0)
    with pytest.raises(ValidationError):
        store.update_memory(memory.id, overview="a" * (MAX_OVERVIEW_LENGTH + 1))


def test_update_content_empty_clears_to_none(project: Project, store: MemoryStore):
    memory = add(project, "orig", "project", minutes=0, content="something")
    store.update_memory(memory.id, content="")
    assert store.get_memories([memory.id])[0].content is None


def test_update_unknown_id_raises(store: MemoryStore):
    with pytest.raises(MemoryNotFoundError):
        store.update_memory("999999999999", overview="x")


def test_update_waits_for_owner_and_rechecks_protected_tags(project, store):
    memory = store.save_memory(overview="draft", scope="project")
    owner_holds_record = Event()
    finish_owner_edit = Event()
    second_writer_started = Event()

    def hold_owner_edit(record):
        owner_holds_record.set()
        assert finish_owner_edit.wait(5)

    def edit_visible_record():
        second_writer_started.set()
        MemoryStore(project).update_memory(
            memory.id, overview="revised", exclude_tags={"protected"}
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        owner = pool.submit(
            store.update_memory,
            memory.id,
            tags=["protected"],
            before_update=hold_owner_edit,
        )
        assert owner_holds_record.wait(5)
        other = pool.submit(edit_visible_record)
        try:
            assert second_writer_started.wait(5)
            with pytest.raises(FutureTimeout):
                other.result(timeout=0.1)
        finally:
            finish_owner_edit.set()
        owner.result()
        with pytest.raises(MemoryNotFoundError):
            other.result()
    [saved] = store.get_memories([memory.id])
    assert (saved.overview, saved.tags) == ("draft", ["protected"])


def test_update_last_writer_wins(project: Project, store: MemoryStore):
    memory = add(project, "orig", "project", minutes=0)
    store.update_memory(memory.id, overview="first")
    store.update_memory(memory.id, overview="second")
    assert store.get_memories([memory.id])[0].overview == "second"


# --- delete ---


def test_delete_removes_folder(project: Project, store: MemoryStore):
    memory = add(project, "junk", "project", minutes=0)
    folder = memory.path.parent
    store.delete_memory(memory.id)
    assert not folder.exists()
    assert store.list_memories().matched == 0


def test_delete_unknown_id_raises(store: MemoryStore):
    with pytest.raises(MemoryNotFoundError):
        store.delete_memory("999999999999")


def _delete_after_lookup(store: MemoryStore, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the store's lookup return the record, then remove it from disk, as a
    delete in another process between the lookup and the write would."""
    real_find = store._find

    def find_then_delete(ids: set[str]) -> dict[str, Memory]:
        found = real_find(ids)
        for memory in found.values():
            assert memory.path is not None
            shutil.rmtree(memory.path.parent)
        return found

    monkeypatch.setattr(store, "_find", find_then_delete)


def test_delete_of_a_concurrently_deleted_memory_raises_not_found(
    project: Project, store: MemoryStore, monkeypatch: pytest.MonkeyPatch
):
    memory = add(project, "junk", "project", minutes=0)
    _delete_after_lookup(store, monkeypatch)
    with pytest.raises(MemoryNotFoundError):
        store.delete_memory(memory.id)


def test_update_does_not_bring_back_a_concurrently_deleted_memory(
    project: Project, store: MemoryStore, monkeypatch: pytest.MonkeyPatch
):
    memory = add(project, "junk", "project", minutes=0)
    assert memory.path is not None
    _delete_after_lookup(store, monkeypatch)
    with pytest.raises(MemoryNotFoundError):
        store.update_memory(memory.id, overview="edited")
    assert not memory.path.parent.exists()


def test_update_does_not_bring_back_a_memory_deleted_after_the_check(
    project: Project, store: MemoryStore, monkeypatch: pytest.MonkeyPatch
):
    """The delete lands after the existence check passes, just before the
    write: the write must not re-create the folder."""
    memory = add(project, "junk", "project", minutes=0)
    assert memory.path is not None
    original_save = Memory.save_to_file

    def delete_then_save(self: Memory, *args, **kwargs) -> None:
        assert self.path is not None
        shutil.rmtree(self.path.parent)
        original_save(self, *args, **kwargs)

    monkeypatch.setattr(Memory, "save_to_file", delete_then_save)
    with pytest.raises(MemoryNotFoundError):
        store.update_memory(memory.id, overview="edited")
    assert not memory.path.parent.exists()


# --- summary ---


def test_summary_per_scope_grouping(project: Project, store: MemoryStore):
    add(project, "a", "project", minutes=0)
    add(project, "b", "task::1", minutes=1)
    add(project, "c", "task::1", minutes=2)
    summary = store.memory_summary()
    assert summary.total == 3
    by_scope = {s.scope: s for s in summary.scopes}
    assert by_scope["project"].count == 1
    assert by_scope["task::1"].count == 2


def test_summary_tag_counts_desc(project: Project, store: MemoryStore):
    add(project, "a", "project", minutes=0, tags=["x"])
    add(project, "b", "project", minutes=1, tags=["x"])
    add(project, "c", "project", minutes=2, tags=["x", "y"])
    add(project, "d", "project", minutes=3, tags=["y"])  # x=3, y=2
    tags = store.memory_summary().scopes[0].tags
    assert list(tags.items()) == [("x", 3), ("y", 2)]


def test_summary_untagged_only_when_nonzero(project: Project, store: MemoryStore):
    add(project, "tagged", "tagged_scope", minutes=1, tags=["x"])
    add(project, "untagged", "untagged_scope", minutes=0)
    by_scope = {s.scope: s for s in store.memory_summary().scopes}
    assert by_scope["tagged_scope"].untagged is None
    assert by_scope["untagged_scope"].untagged == 1


def test_summary_scopes_newest_first(project: Project, store: MemoryStore):
    add(project, "old", "old_scope", minutes=0)
    add(project, "new", "new_scope", minutes=10)
    assert [s.scope for s in store.memory_summary().scopes] == [
        "new_scope",
        "old_scope",
    ]


def test_summary_scoped_call_single_block(project: Project, store: MemoryStore):
    add(project, "a", "project", minutes=0)
    add(project, "b", "task::1", minutes=1)
    summary = store.memory_summary(scope="project")
    assert summary.total == 1
    assert [s.scope for s in summary.scopes] == ["project"]


def test_summary_newest_timestamp(project: Project, store: MemoryStore):
    add(project, "old", "project", minutes=0)
    newest = add(project, "new", "project", minutes=30)
    assert store.memory_summary().scopes[0].newest == newest.created_at


def test_summary_untagged_serialization_excluded(project: Project, store: MemoryStore):
    add(project, "tagged", "project", minutes=0, tags=["x"])
    dumped = store.memory_summary().model_dump(mode="json", exclude_none=True)
    assert "untagged" not in dumped["scopes"][0]


# --- unreadable rows ---


def _break_on_disk(memory: Memory, how: str) -> None:
    assert memory.path is not None
    if how == "corrupt_json":
        memory.path.write_text("{ not json", encoding="utf-8")
    else:
        # A row over the overview cap: valid JSON that fails the model's validation.
        data = json.loads(memory.path.read_text(encoding="utf-8"))
        data["overview"] = "a" * (MAX_OVERVIEW_LENGTH + 1)
        memory.path.write_text(json.dumps(data), encoding="utf-8")
    ModelCache.shared().invalidate(memory.path)


@pytest.mark.parametrize("how", ["corrupt_json", "over_cap"])
def test_list_and_summary_skip_an_unreadable_memory(
    project: Project,
    store: MemoryStore,
    how: str,
    caplog: pytest.LogCaptureFixture,
):
    good_a = add(project, "good a", "project", 1, tags=["x"])
    bad = add(project, "bad", "project", 2, tags=["x"])
    good_b = add(project, "good b", "task::1", 3)
    _break_on_disk(bad, how)

    with caplog.at_level(logging.WARNING, logger="kiln_ai.memory.memory_store"):
        result = store.list_memories()
        summary = store.memory_summary()

    assert [listing.id for listing in result.listings] == [good_b.id, good_a.id]
    assert result.matched == 2
    assert summary.total == 2
    assert {s.scope: s.count for s in summary.scopes} == {"project": 1, "task::1": 1}

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2  # one per call
    assert all(str(bad.path) in r.getMessage() for r in warnings)


@pytest.mark.parametrize("how", ["corrupt_json", "over_cap"])
def test_by_id_operations_skip_an_unreadable_memory(
    project: Project, store: MemoryStore, how: str
):
    goods = [add(project, f"good {i}", "project", i) for i in range(5)]
    bad = add(project, "bad", "project", 10)
    _break_on_disk(bad, how)

    got = store.get_memories([g.id for g in goods] + [bad.id])
    assert {m.id for m in got} == {g.id for g in goods}

    for good in goods[:3]:
        assert store.update_memory(good.id, overview="edited").overview == "edited"
    for good in goods[3:]:
        store.delete_memory(good.id)
    assert store.list_memories().matched == 3

    with pytest.raises(MemoryNotFoundError):
        store.update_memory(bad.id, overview="x")
    with pytest.raises(MemoryNotFoundError):
        store.delete_memory(bad.id)


def test_by_id_lookup_skips_a_sibling_deleted_mid_scan(
    project: Project, store: MemoryStore, monkeypatch: pytest.MonkeyPatch
):
    target = add(project, "target", "project", 0)
    others = [add(project, f"other {i}", "project", i + 1) for i in range(3)]
    ModelCache.shared().clear()
    real_load = Memory.load_from_file.__func__

    def load_after_sibling_deleted(cls, path, readonly=False):
        for other in others:
            if other.path == path and path.exists():
                path.unlink()
        return real_load(cls, path, readonly=readonly)

    monkeypatch.setattr(
        Memory, "load_from_file", classmethod(load_after_sibling_deleted)
    )
    assert [m.id for m in store.get_memories([target.id])] == [target.id]


def test_excluded_tag_hides_records_before_paging_and_counts(store, project):
    for index, tags in enumerate(([], ["visible"], ["visible", "also_visible"])):
        add(project, f"Visible {index}", "project", index, tags=tags)
    pages = [store.list_memories(limit=1, offset=i) for i in range(3)]
    summary = store.memory_summary()
    hidden = add(project, "Hidden", "project", 5, tags=["val", "visible"])
    add(project, "Hidden scope", "other", 6, tags=["val"])

    for i, page in enumerate(pages):
        assert store.list_memories(limit=1, offset=i, exclude_tags={"val"}) == page
    assert store.memory_summary(exclude_tags={"val"}) == summary
    assert store.get_memories([hidden.id], exclude_tags={"val"}) == []
    with pytest.raises(MemoryNotFoundError):
        store.update_memory(hidden.id, overview="Changed", exclude_tags={"val"})
    with pytest.raises(MemoryNotFoundError):
        store.delete_memory(hidden.id, exclude_tags={"val"})
    assert store.get_memories([hidden.id])[0].overview == "Hidden"

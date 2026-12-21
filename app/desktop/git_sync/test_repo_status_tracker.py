import os
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

import pygit2
import pytest
from pygit2.enums import FileStatus

from app.desktop.git_sync.folder_watcher import FolderWatcher, WatcherUnhealthyError
from app.desktop.git_sync.repo_status_tracker import RepoStatusTracker

pytestmark = pytest.mark.windows_ci

# Generous: CI runners can be slow to deliver the first events.
FLUSH_TIMEOUT = 10.0
START_TIMEOUT = 20.0

SIG = pygit2.Signature("Test", "test@example.com")


def git_status(repo: pygit2.Repository) -> dict[str, FileStatus]:
    return {
        path: FileStatus(flags)
        for path, flags in repo.status().items()
        if flags not in (FileStatus.IGNORED, FileStatus.CURRENT)
    }


def write(repo: pygit2.Repository, path: str, content: str = "content") -> None:
    full = Path(repo.workdir) / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content)


def commit_all(repo: pygit2.Repository, message: str = "commit") -> None:
    index = repo.index
    index.add_all()
    index.write()
    parents = [] if repo.head_is_unborn else [repo.head.target]
    repo.create_commit("HEAD", SIG, SIG, message, index.write_tree(), parents)


@pytest.fixture
def repo(tmp_path: Path) -> pygit2.Repository:
    repo = pygit2.init_repository(str(tmp_path / "repo"))
    write(repo, "README.md", "readme")
    write(repo, "docs/guide.md", "guide")
    write(repo, "docs/deep/notes.md", "notes")
    write(repo, "data/a.json", "{}")
    write(repo, ".gitignore", "*.log\nignored_dir/\n")
    commit_all(repo, "initial")
    return repo


def _real_tracker(candidate_limit: int = 500) -> RepoStatusTracker:
    return RepoStatusTracker(
        flush_timeout=FLUSH_TIMEOUT,
        watcher_start_timeout=START_TIMEOUT,
        candidate_limit=candidate_limit,
    )


@pytest.fixture
def tracker():
    tracker = _real_tracker()
    yield tracker
    tracker.close()


@pytest.fixture
def scan_only_tracker():
    tracker = RepoStatusTracker(watcher_enabled=False)
    yield tracker
    tracker.close()


def _stage(repo: pygit2.Repository, path: str) -> None:
    index = repo.index
    index.add(path)
    index.write()


def _unstage(repo: pygit2.Repository, path: str) -> None:
    index = repo.index
    index.remove(path)
    index.write()


def _remove(repo: pygit2.Repository, path: str) -> None:
    os.remove(Path(repo.workdir) / path)


def _nested_repo(repo: pygit2.Repository) -> None:
    nested = pygit2.init_repository(str(Path(repo.workdir) / "nested"))
    write(nested, "inner.txt", "inner")


def _typechange(repo: pygit2.Repository) -> None:
    _remove(repo, "README.md")
    os.symlink("docs/guide.md", Path(repo.workdir) / "README.md")


def _staged_then_modified(repo: pygit2.Repository) -> None:
    write(repo, "README.md", "staged")
    _stage(repo, "README.md")
    write(repo, "README.md", "modified again")


def _staged_new_then_deleted(repo: pygit2.Repository) -> None:
    write(repo, "brand_new.txt", "new")
    _stage(repo, "brand_new.txt")
    _remove(repo, "brand_new.txt")


def _removed_from_index_and_disk(repo: pygit2.Repository) -> None:
    _unstage(repo, "data/a.json")
    _remove(repo, "data/a.json")


skip_symlinks_on_windows = pytest.mark.skipif(
    sys.platform == "win32", reason="symlinks need extra privileges on Windows"
)

REPO_STATES: list = [
    pytest.param(lambda repo: None, id="clean"),
    pytest.param(lambda repo: write(repo, "README.md", "changed"), id="modified"),
    pytest.param(lambda repo: write(repo, "new.txt"), id="new_file"),
    pytest.param(lambda repo: write(repo, "a/b/c/new.txt"), id="new_nested_folder"),
    pytest.param(lambda repo: _remove(repo, "docs/guide.md"), id="deleted"),
    pytest.param(
        lambda repo: shutil.rmtree(Path(repo.workdir) / "docs"), id="deleted_folder"
    ),
    pytest.param(
        lambda repo: (Path(repo.workdir) / "docs").rename(
            Path(repo.workdir) / "manual"
        ),
        id="renamed_folder",
    ),
    pytest.param(
        lambda repo: (write(repo, "staged.txt"), _stage(repo, "staged.txt")),
        id="staged_new",
    ),
    pytest.param(_staged_then_modified, id="staged_then_modified"),
    pytest.param(_staged_new_then_deleted, id="staged_new_then_deleted"),
    pytest.param(
        lambda repo: _unstage(repo, "README.md"), id="removed_from_index_on_disk"
    ),
    pytest.param(_removed_from_index_and_disk, id="removed_from_index_and_disk"),
    pytest.param(
        lambda repo: (write(repo, "debug.log"), write(repo, "ignored_dir/x.txt")),
        id="ignored",
    ),
    pytest.param(lambda repo: write(repo, "only_ignored/x.log"), id="ignored_only_dir"),
    pytest.param(
        lambda repo: (Path(repo.workdir) / "empty").mkdir(), id="empty_folder"
    ),
    pytest.param(lambda repo: write(repo, "café ü.txt"), id="unicode_name"),
    pytest.param(lambda repo: write(repo, "[glob] (1).txt"), id="glob_chars"),
    pytest.param(_nested_repo, id="nested_repo"),
    pytest.param(_typechange, id="typechange", marks=skip_symlinks_on_windows),
]


@pytest.mark.parametrize("make_state", REPO_STATES)
def test_full_scan_matches_git_status(repo, scan_only_tracker, make_state):
    make_state(repo)
    assert scan_only_tracker.full_scan(repo) == git_status(repo)


@pytest.mark.parametrize("make_state", REPO_STATES)
def test_scan_of_listed_paths_matches_git_status(repo, make_state):
    make_state(repo)
    expected = git_status(repo)
    listed = sorted({path.rstrip("/").split("/")[0] for path in expected})
    listed += ["not_there.txt", "docs/guide.md"]

    scanned = RepoStatusTracker._scan(repo, listed)

    assert scanned == expected


def test_scan_of_listed_paths_skips_other_paths(repo):
    write(repo, "README.md", "changed")
    write(repo, "data/a.json", "changed")
    write(repo, "docs/deep/notes.md", "changed")

    assert RepoStatusTracker._scan(repo, ["docs", "README.md"]) == {
        "README.md": FileStatus.WT_MODIFIED,
        "docs/deep/notes.md": FileStatus.WT_MODIFIED,
    }


def _make_conflict(repo: pygit2.Repository) -> None:
    base = repo.head.target
    write(repo, "README.md", "ours")
    commit_all(repo, "ours")
    ours = repo.head.target
    repo.reset(base, pygit2.enums.ResetMode.HARD)
    write(repo, "README.md", "theirs")
    commit_all(repo, "theirs")
    theirs = repo.head.target
    repo.reset(ours, pygit2.enums.ResetMode.HARD)
    repo.merge(theirs)
    assert repo.index.conflicts is not None


def test_full_scan_falls_back_to_git_status_on_conflicts(repo, scan_only_tracker):
    _make_conflict(repo)
    result = scan_only_tracker.full_scan(repo)
    assert result == git_status(repo)
    assert result["README.md"] & FileStatus.CONFLICTED


def test_full_scan_falls_back_to_git_status_without_commits(
    tmp_path, scan_only_tracker
):
    repo = pygit2.init_repository(str(tmp_path / "unborn"))
    write(repo, "first.txt")
    _stage(repo, "first.txt")
    write(repo, "second.txt")

    assert scan_only_tracker.full_scan(repo) == git_status(repo)


# --- staging ---


def _add_all_tree(repo: pygit2.Repository, index_bytes: bytes) -> pygit2.Oid:
    index_path = Path(repo.path) / "index"
    index_path.write_bytes(index_bytes)
    index = repo.index
    index.read(True)
    index.add_all()
    return index.write_tree()


STAGING_STATES = [
    *(state for state in REPO_STATES if state.id != "nested_repo"),
    pytest.param(_make_conflict, id="conflict"),
]


@pytest.mark.parametrize("make_state", STAGING_STATES)
def test_stage_matches_add_all(repo, scan_only_tracker, make_state):
    make_state(repo)
    index_bytes = (Path(repo.path) / "index").read_bytes()
    dirty = scan_only_tracker.full_scan(repo)

    scan_only_tracker.stage(repo, dirty)
    staged_tree = repo.index.write_tree()

    assert staged_tree == _add_all_tree(repo, index_bytes)


def test_stage_writes_only_listed_paths(repo, scan_only_tracker):
    write(repo, "README.md", "changed")
    write(repo, "later.txt", "written after the scan")

    scan_only_tracker.stage(repo, {"README.md": FileStatus.WT_MODIFIED})

    on_disk = pygit2.Repository(repo.workdir).index
    assert "later.txt" not in on_disk
    assert git_status(repo) == {
        "README.md": FileStatus.INDEX_MODIFIED,
        "later.txt": FileStatus.WT_NEW,
    }


def test_stage_of_nested_repo_fails_like_add_all(repo, scan_only_tracker):
    _nested_repo(repo)
    dirty = scan_only_tracker.full_scan(repo)

    with pytest.raises(pygit2.GitError, match="nested/"):
        scan_only_tracker.stage(repo, dirty)
    with pytest.raises(pygit2.GitError, match="nested/"):
        repo.index.add_all()


def test_stage_falls_back_to_add_all_for_a_folder_entry(repo, scan_only_tracker):
    _nested_repo(repo)
    write(repo, "README.md", "changed")
    dirty = scan_only_tracker.full_scan(repo)
    assert "nested/" in dirty

    with patch.object(pygit2.Index, "add_all", autospec=True) as add_all:
        scan_only_tracker.stage(repo, dirty)

    add_all.assert_called_once()


# --- fast path with a real watcher ---


def _assert_fast_path_matches(tracker: RepoStatusTracker, repo) -> None:
    assert tracker.dirty_files(repo) == git_status(repo)
    assert tracker.watcher_running


@pytest.fixture
def watched(repo, tracker):
    assert tracker.dirty_files(repo) == {}
    assert tracker.watcher_running
    return repo


def test_fast_path_sees_each_write_immediately(watched, tracker):
    for i in range(20):
        write(watched, f"file_{i}.txt")
        assert f"file_{i}.txt" in tracker.dirty_files(watched)
    assert tracker.watcher_running


@pytest.mark.parametrize("make_state", REPO_STATES)
def test_fast_path_matches_git_status(watched, tracker, make_state):
    make_state(watched)
    _assert_fast_path_matches(tracker, watched)


@pytest.mark.parametrize("candidate_limit", [500, 5000])
def test_fast_path_after_burst_of_writes(repo, candidate_limit):
    tracker = _real_tracker(candidate_limit=candidate_limit)
    try:
        tracker.dirty_files(repo)
        for i in range(1000):
            write(repo, f"burst/{i % 10}/file_{i}.txt", str(i))
        expected = git_status(repo)

        fast = tracker.dirty_files(repo)

        # Windows can overflow its event buffer and drop events silently; the
        # full scan must then catch the miss and restart the watcher.
        if sys.platform != "win32":
            assert fast == expected
        assert tracker.full_scan(repo) == expected
        assert tracker.watcher_running == (fast == expected)
    finally:
        tracker.close()


def test_fast_path_after_gitignore_edit(repo, tracker):
    write(repo, "debug.log", "log")
    assert tracker.dirty_files(repo) == {}

    write(repo, ".gitignore", "ignored_dir/\n")

    _assert_fast_path_matches(tracker, repo)


def test_fast_path_after_revert_to_committed_content(watched, tracker):
    write(watched, "README.md", "changed")
    assert "README.md" in tracker.dirty_files(watched)

    write(watched, "README.md", "readme")

    _assert_fast_path_matches(tracker, watched)


def test_fast_path_after_stage_and_commit_skips_full_scan(watched, tracker):
    write(watched, "README.md", "changed")
    write(watched, "new/file.txt")
    dirty = tracker.full_scan(watched)
    tracker.stage(watched, dirty)
    watched.create_commit(
        "HEAD", SIG, SIG, "save", watched.index.write_tree(), [watched.head.target]
    )

    with patch.object(
        RepoStatusTracker, "_scan", wraps=RepoStatusTracker._scan
    ) as scan:
        assert tracker.dirty_files(watched) == {}

    assert all(call.args[1] is not None for call in scan.call_args_list)


def test_fast_path_after_outside_index_change(watched, tracker):
    write(watched, "README.md", "changed")
    tracker.dirty_files(watched)

    other = pygit2.Repository(watched.workdir)
    _stage(other, "README.md")

    _assert_fast_path_matches(tracker, watched)
    assert watched.status()["README.md"] == FileStatus.INDEX_MODIFIED


def test_fast_path_after_outside_commit(watched, tracker):
    write(watched, "README.md", "changed")
    tracker.dirty_files(watched)

    commit_all(pygit2.Repository(watched.workdir), "outside")

    _assert_fast_path_matches(tracker, watched)


def test_fast_path_with_no_changes_skips_scan(watched, tracker):
    with patch.object(RepoStatusTracker, "_scan") as scan:
        assert tracker.dirty_files(watched) == {}
    scan.assert_not_called()


def test_fast_path_over_candidate_limit_runs_full_scan(repo):
    tracker = _real_tracker(candidate_limit=1)
    try:
        tracker.dirty_files(repo)
        write(repo, "one.txt")
        write(repo, "two.txt")
        with patch.object(
            RepoStatusTracker, "_scan", wraps=RepoStatusTracker._scan
        ) as scan:
            assert tracker.dirty_files(repo) == git_status(repo)
        assert scan.call_args.args[1] is None
    finally:
        tracker.close()


# --- watcher check in full_scan ---


def test_full_scan_keeps_watcher_that_saw_every_change(watched, tracker):
    write(watched, "README.md", "changed")
    write(watched, "new/file.txt")

    assert tracker.full_scan(watched) == git_status(watched)
    assert tracker.watcher_running


def test_full_scan_keeps_watcher_with_a_nested_repo(watched, tracker):
    _nested_repo(watched)
    assert "nested/" in tracker.dirty_files(watched)

    tracker.full_scan(watched)

    assert tracker.watcher_running


def test_full_scan_restarts_watcher_that_missed_a_change(watched, tracker, caplog):
    watcher = tracker._watcher
    assert watcher is not None
    write(watched, "missed.txt")

    with patch.object(watcher, "changed_paths", return_value=set()):
        result = tracker.full_scan(watched)

    assert result == {"missed.txt": FileStatus.WT_NEW}
    assert not tracker.watcher_running
    assert "missed 1 changed file" in caplog.text
    _assert_fast_path_matches(tracker, watched)


def test_full_scan_skips_watcher_check_after_outside_index_change(watched, tracker):
    watcher = tracker._watcher
    assert watcher is not None
    write(watched, "README.md", "changed")
    _stage(pygit2.Repository(watched.workdir), "README.md")
    write(watched, "README.md", "changed again")

    with patch.object(watcher, "changed_paths", return_value=set()):
        tracker.full_scan(watched)

    assert tracker.watcher_running


def test_full_scan_reseeds_candidates_for_the_fast_path(watched, tracker):
    write(watched, "README.md", "changed")
    tracker.full_scan(watched)

    with patch.object(
        RepoStatusTracker, "_scan", wraps=RepoStatusTracker._scan
    ) as scan:
        assert tracker.dirty_files(watched) == git_status(watched)

    assert scan.call_args.args[1] == ["README.md"]


# --- watcher failures ---


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_watcher_start_failure_backs_off(repo):
    clock = FakeClock()
    tracker = RepoStatusTracker(
        clock=clock, watcher_retry_delay=10.0, watcher_retry_max_delay=15.0
    )
    write(repo, "README.md", "changed")
    failing_start = patch.object(
        FolderWatcher, "start", side_effect=WatcherUnhealthyError("no events")
    )
    with failing_start as start:
        for _ in range(3):
            assert tracker.dirty_files(repo) == git_status(repo)
        assert start.call_count == 1

        clock.now += 10.5
        tracker.dirty_files(repo)
        assert start.call_count == 2

        clock.now += 10.5
        tracker.dirty_files(repo)
        assert start.call_count == 2

        clock.now += 5.0
        tracker.dirty_files(repo)
        assert start.call_count == 3

    assert not tracker.watcher_running
    tracker.close()


def test_unhealthy_watcher_is_replaced(watched, tracker):
    first = tracker._watcher
    assert first is not None
    write(watched, "README.md", "changed")

    with patch.object(
        first, "changed_paths", side_effect=WatcherUnhealthyError("overflow")
    ):
        assert tracker.dirty_files(watched) == git_status(watched)

    assert tracker._watcher is not first
    assert tracker.watcher_running


def test_disabled_watcher_runs_full_scans(repo, scan_only_tracker):
    write(repo, "README.md", "changed")
    assert scan_only_tracker.dirty_files(repo) == git_status(repo)
    assert not scan_only_tracker.watcher_running


def test_close_stops_watcher_and_keeps_working(watched, tracker):
    tracker.close()
    assert not tracker.watcher_running

    write(watched, "after_close.txt")

    assert tracker.dirty_files(watched) == git_status(watched)
    assert tracker._watcher is None


def test_no_watcher_when_git_dir_is_outside_workdir(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    repo = pygit2.init_repository(
        str(tmp_path / "separate.git"), workdir_path=str(work)
    )
    write(repo, "a.txt")
    commit_all(repo)
    write(repo, "a.txt", "changed")
    tracker = RepoStatusTracker()

    assert tracker.dirty_files(repo) == git_status(repo)
    assert not tracker.watcher_running
    tracker.close()

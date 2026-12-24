import asyncio
import time
from pathlib import Path

import pygit2
import pygit2.enums
import pytest

from app.desktop.git_sync.conftest import _test_sig, commit_in_repo, push_from
from app.desktop.git_sync.errors import (
    GitAuthError,
    RemoteUnreachableError,
    SyncConflictError,
    WriteLockTimeoutError,
)
from app.desktop.git_sync.git_sync_manager import (
    GitSyncManager,
    _is_auth_error,
    get_committer_email,
    get_committer_name,
    reset_committer_cache,
)


@pytest.fixture
def manager(git_repos):
    local_path, _ = git_repos
    mgr = GitSyncManager(repo_path=local_path, auth_mode="system_keys")
    yield mgr
    mgr._git_executor.shutdown(wait=True)
    if mgr._repo is not None:
        mgr._repo.free()
        mgr._repo = None


@pytest.fixture
def second_clone(git_repos, tmp_path: Path):
    """A second clone of the same remote, for simulating concurrent pushes."""
    _, remote_path = git_repos
    second_path = tmp_path / "second_clone"
    pygit2.clone_repository(str(remote_path), str(second_path))
    return second_path


def _write_file(repo_path: Path, name: str, content: str = "test") -> Path:
    f = repo_path / name
    f.write_text(content)
    return f


# --- has_dirty_files ---


@pytest.mark.asyncio
async def test_has_dirty_files_clean(manager):
    assert await manager.has_dirty_files() is False


@pytest.mark.asyncio
async def test_has_dirty_files_modified(manager, git_repos):
    local_path, _ = git_repos
    _write_file(local_path, "README.md", "modified")
    assert await manager.has_dirty_files() is True


@pytest.mark.asyncio
async def test_has_dirty_files_untracked(manager, git_repos):
    local_path, _ = git_repos
    _write_file(local_path, "new_file.txt")
    assert await manager.has_dirty_files() is True


# --- get_dirty_file_paths ---


@pytest.mark.asyncio
async def test_get_dirty_file_paths_clean_repo(manager):
    assert await manager.get_dirty_file_paths() == []


@pytest.mark.asyncio
async def test_get_dirty_file_paths_modified_file(manager, git_repos):
    local_path, _ = git_repos
    _write_file(local_path, "README.md", "modified content")

    assert await manager.get_dirty_file_paths() == ["README.md"]


@pytest.mark.asyncio
async def test_get_dirty_file_paths_untracked_file(manager, git_repos):
    local_path, _ = git_repos
    _write_file(local_path, "brand_new.txt", "fresh")

    assert await manager.get_dirty_file_paths() == ["brand_new.txt"]


@pytest.mark.asyncio
async def test_get_dirty_file_paths_multiple_files(manager, git_repos):
    local_path, _ = git_repos
    _write_file(local_path, "README.md", "modified")
    _write_file(local_path, "untracked_a.txt", "a")
    _write_file(local_path, "untracked_b.txt", "b")

    paths = await manager.get_dirty_file_paths()
    assert set(paths) == {"README.md", "untracked_a.txt", "untracked_b.txt"}


# --- get_head ---


@pytest.mark.asyncio
async def test_get_head(manager, git_repos):
    local_path, _ = git_repos
    repo = pygit2.Repository(str(local_path))
    expected = str(repo.head.target)
    assert await manager.get_head() == expected


# --- commit_and_push ---


@pytest.mark.asyncio
async def test_commit_and_push_success(manager, git_repos):
    local_path, remote_path = git_repos
    pre_head = await manager.get_head()

    _write_file(local_path, "data.txt", "hello")

    await manager.commit_and_push(
        context="POST /api/projects/123/tasks",
        pre_request_head=pre_head,
    )

    assert await manager.has_dirty_files() is False

    new_head = await manager.get_head()
    assert new_head != pre_head

    remote_repo = pygit2.Repository(str(remote_path))
    remote_commit = remote_repo.revparse_single("refs/heads/main")
    assert str(remote_commit.id) == new_head


@pytest.mark.asyncio
async def test_commit_and_push_conflict_retry_success(manager, git_repos, second_clone):
    local_path, remote_path = git_repos
    pre_head = await manager.get_head()

    commit_in_repo(second_clone, "other.txt", "from second", "second commit")
    push_from(second_clone)

    _write_file(local_path, "data.txt", "from first")

    await manager.commit_and_push(
        context="POST /api/projects/123/tasks",
        pre_request_head=pre_head,
    )

    assert await manager.has_dirty_files() is False

    remote_repo = pygit2.Repository(str(remote_path))
    log = list(
        remote_repo.walk(remote_repo.head.target, pygit2.enums.SortMode.TOPOLOGICAL)
    )
    assert len(log) == 3


@pytest.mark.asyncio
async def test_reference_checked_retry_publishes_original_commit_only(
    manager, git_repos, monkeypatch
):
    local, remote = git_repos
    original_push = manager._push_sync
    attempted = []

    def transient_error():
        attempted.append(str(pygit2.Repository(str(local)).head.target))
        if len(attempted) == 1:
            raise pygit2.GitError("temporary push failure")
        original_push()

    monkeypatch.setattr(manager, "_push_sync", transient_error)
    monkeypatch.setattr(
        manager,
        "_rebase_onto_remote",
        lambda *_: pytest.fail("a checked write cannot be rebased"),
    )
    async with manager.atomic_write(
        "reference checked", requires_original_head=lambda: True
    ):
        _write_file(local, "checked.txt", "ok")
    assert attempted == [str(pygit2.Repository(str(remote)).head.target)] * 2


@pytest.mark.asyncio
async def test_commit_and_push_conflict_same_file(manager, git_repos, second_clone):
    local_path, _ = git_repos
    pre_head = await manager.get_head()

    commit_in_repo(second_clone, "README.md", "conflict from second", "second")
    push_from(second_clone)

    _write_file(local_path, "README.md", "conflict from first")

    with pytest.raises(SyncConflictError):
        await manager.commit_and_push(
            context="POST /api/test",
            pre_request_head=pre_head,
        )

    assert await manager.get_head() == pre_head


# --- rollback ---


@pytest.mark.asyncio
async def test_rollback_dirty_files(manager, git_repos):
    local_path, _ = git_repos
    pre_head = await manager.get_head()

    _write_file(local_path, "dirty.txt", "dirty")

    await manager.rollback(pre_head)

    assert await manager.has_dirty_files() is False
    assert await manager.get_head() == pre_head


@pytest.mark.asyncio
async def test_rollback_committed_not_pushed(manager, git_repos):
    local_path, _ = git_repos
    pre_head = await manager.get_head()

    _write_file(local_path, "committed.txt", "committed")
    repo = pygit2.Repository(str(local_path))
    index = repo.index
    index.add_all()
    index.write()
    tree = index.write_tree()
    repo.create_commit(
        repo.head.name,
        _test_sig(),
        _test_sig(),
        "local commit",
        tree,
        [repo.head.target],
    )

    assert await manager.get_head() != pre_head

    await manager.rollback(pre_head)
    assert await manager.get_head() == pre_head


# --- ensure_clean ---


@pytest.mark.asyncio
async def test_ensure_clean_when_clean(manager):
    await manager.ensure_clean()


@pytest.mark.asyncio
async def test_ensure_clean_dirty_recovery(manager, git_repos):
    local_path, _ = git_repos
    _write_file(local_path, "crash_artifact.txt", "leftover")

    await manager.ensure_clean()

    assert await manager.has_dirty_files() is False


@pytest.mark.asyncio
async def test_ensure_clean_unpushed_commits(manager, git_repos):
    local_path, _ = git_repos
    pre_head = await manager.get_head()

    commit_in_repo(local_path, "unpushed.txt", "data", "unpushed commit")
    assert await manager.get_head() != pre_head

    _write_file(local_path, "crash_leftover.txt", "dirty from crash")

    await manager.ensure_clean()

    assert await manager.get_head() == pre_head
    assert await manager.has_dirty_files() is False


# --- ensure_fresh ---


@pytest.mark.asyncio
async def test_ensure_fresh_fetches_and_forwards(manager, git_repos, second_clone):
    local_path, _ = git_repos

    commit_in_repo(second_clone, "remote_file.txt", "from remote", "remote commit")
    push_from(second_clone)

    old_head = await manager.get_head()

    manager._last_sync = 0.0
    await manager.ensure_fresh()

    new_head = await manager.get_head()
    assert new_head != old_head

    local_file = local_path / "remote_file.txt"
    assert local_file.exists()
    assert local_file.read_text() == "from remote"


@pytest.mark.asyncio
async def test_ensure_fresh_skips_when_recent(manager):
    manager._last_sync = time.monotonic()
    old_head = await manager.get_head()
    await manager.ensure_fresh()
    assert await manager.get_head() == old_head


# --- ensure_fresh_for_read ---


@pytest.mark.asyncio
async def test_ensure_fresh_for_read_when_fresh(manager):
    manager._last_sync = time.monotonic()
    old_head = await manager.get_head()
    await manager.ensure_fresh_for_read()
    assert await manager.get_head() == old_head


@pytest.mark.asyncio
async def test_ensure_fresh_for_read_fetches_when_stale(
    manager, git_repos, second_clone
):
    local_path, _ = git_repos

    commit_in_repo(second_clone, "read_fresh.txt", "from remote", "remote commit")
    push_from(second_clone)

    old_head = await manager.get_head()
    manager._last_sync = 0.0

    await manager.ensure_fresh_for_read()

    new_head = await manager.get_head()
    assert new_head != old_head
    assert (local_path / "read_fresh.txt").exists()


@pytest.mark.asyncio
async def test_ensure_fresh_for_read_raises_when_unreachable(
    manager, git_repos, tmp_path
):
    """When stale and remote is unreachable, raises RemoteUnreachableError."""
    from app.desktop.git_sync.errors import RemoteUnreachableError

    manager._last_sync = 0.0

    def broken_fetch():
        raise pygit2.GitError("simulated network error")

    manager._fetch_sync = broken_fetch  # type: ignore[assignment]

    with pytest.raises(RemoteUnreachableError):
        await manager.ensure_fresh_for_read()


# --- fetch ---


@pytest.mark.asyncio
async def test_fetch(manager, git_repos, second_clone):
    commit_in_repo(second_clone, "fetched.txt", "data", "remote")
    push_from(second_clone)

    old_head = await manager.get_head()
    await manager.fetch()

    assert await manager.get_head() == old_head
    assert await manager.has_new_remote_commits() is True


# --- can_fast_forward / fast_forward ---


@pytest.mark.asyncio
async def test_can_fast_forward_true(manager, git_repos, second_clone):
    commit_in_repo(second_clone, "ff.txt", "data", "ff commit")
    push_from(second_clone)

    await manager.fetch()
    assert await manager.can_fast_forward() is True


@pytest.mark.asyncio
async def test_can_fast_forward_false_when_up_to_date(manager):
    assert await manager.can_fast_forward() is False


@pytest.mark.asyncio
async def test_can_fast_forward_false_when_diverged(manager, git_repos, second_clone):
    local_path, _ = git_repos

    commit_in_repo(second_clone, "remote.txt", "remote", "remote")
    push_from(second_clone)

    commit_in_repo(local_path, "local.txt", "local", "local")

    await manager.fetch()
    assert await manager.can_fast_forward() is False


@pytest.mark.asyncio
async def test_fast_forward(manager, git_repos, second_clone):
    local_path, _ = git_repos

    commit_in_repo(second_clone, "ff_file.txt", "fast forward content", "ff")
    push_from(second_clone)

    await manager.fetch()
    assert await manager.can_fast_forward() is True

    await manager.fast_forward()

    ff_file = local_path / "ff_file.txt"
    assert ff_file.exists()
    assert ff_file.read_text() == "fast forward content"
    assert await manager.can_fast_forward() is False


# --- write_lock ---


@pytest.mark.asyncio
async def test_write_lock_timeout(manager):
    manager._WRITE_LOCK_TIMEOUT = 0.1
    manager._write_lock.acquire()

    try:
        with pytest.raises(WriteLockTimeoutError):
            async with manager.write_lock():
                pass
    finally:
        manager._write_lock.release()


@pytest.mark.asyncio
async def test_write_lock_serialization(manager):
    order = []

    async def task(label: str, delay: float):
        async with manager.write_lock():
            order.append(f"{label}_start")
            await asyncio.sleep(delay)
            order.append(f"{label}_end")

    await asyncio.gather(task("a", 0.1), task("b", 0.05))

    assert order[0] == "a_start"
    assert order[1] == "a_end"
    assert order[2] == "b_start"
    assert order[3] == "b_end"


@pytest.mark.asyncio
async def test_write_lock_released_when_waiter_cancelled(manager, monkeypatch):
    manager._WRITE_LOCK_TIMEOUT = 2
    holding, release = asyncio.Event(), asyncio.Event()
    callback_ran = asyncio.Event()
    cancelled_waiter_acquired = False
    real_release_if_acquired = manager._release_if_acquired

    def release_if_acquired(acquire_task):
        nonlocal cancelled_waiter_acquired
        cancelled_waiter_acquired = acquire_task.result()
        real_release_if_acquired(acquire_task)
        callback_ran.set()

    monkeypatch.setattr(manager, "_release_if_acquired", release_if_acquired)

    async def first_save():
        async with manager.write_lock():
            holding.set()
            await release.wait()

    async def second_save():
        async with manager.write_lock():
            pass

    first = asyncio.create_task(first_save())
    await holding.wait()
    second = asyncio.create_task(second_save())
    await asyncio.sleep(0.2)
    second.cancel()
    with pytest.raises(asyncio.CancelledError):
        await second
    release.set()
    await first
    await asyncio.wait_for(callback_ran.wait(), timeout=2)
    assert cancelled_waiter_acquired
    assert not manager._write_lock.locked()

    async with manager.write_lock():
        pass


@pytest.mark.asyncio
async def test_write_lock_cancelled_waiter_timing_out_leaves_lock_held(
    manager, monkeypatch
):
    manager._WRITE_LOCK_TIMEOUT = 0.3
    callback_ran = asyncio.Event()
    real_release_if_acquired = manager._release_if_acquired

    def release_if_acquired(acquire_task):
        real_release_if_acquired(acquire_task)
        callback_ran.set()

    monkeypatch.setattr(manager, "_release_if_acquired", release_if_acquired)

    async def waiting_save():
        async with manager.write_lock():
            pass

    async with manager.write_lock():
        waiter = asyncio.create_task(waiting_save())
        await asyncio.sleep(0.1)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        await asyncio.wait_for(callback_ran.wait(), timeout=2)
        assert manager._write_lock.locked()


# --- has_new_remote_commits ---


@pytest.mark.asyncio
async def test_has_new_remote_commits_false_when_up_to_date(manager):
    assert await manager.has_new_remote_commits() is False


@pytest.mark.asyncio
async def test_has_new_remote_commits_true(manager, git_repos, second_clone):
    commit_in_repo(second_clone, "new.txt", "data", "new commit")
    push_from(second_clone)

    await manager.fetch()
    assert await manager.has_new_remote_commits() is True


# --- atomic_write ---


@pytest.mark.asyncio
async def test_atomic_write_success(manager, git_repos):
    local_path, remote_path = git_repos
    pre_head = await manager.get_head()

    async with manager.atomic_write("test atomic_write success"):
        _write_file(local_path, "atomic.txt", "hello")

    assert await manager.has_dirty_files() is False
    new_head = await manager.get_head()
    assert new_head != pre_head

    remote_repo = pygit2.Repository(str(remote_path))
    remote_commit = remote_repo.revparse_single("refs/heads/main")
    assert str(remote_commit.id) == new_head


@pytest.mark.asyncio
async def test_atomic_write_rolls_back_on_exception(manager, git_repos):
    local_path, remote_path = git_repos
    pre_head = await manager.get_head()

    with pytest.raises(RuntimeError, match="boom"):
        async with manager.atomic_write("test rollback"):
            _write_file(local_path, "should_rollback.txt", "nope")
            raise RuntimeError("boom")

    assert await manager.has_dirty_files() is False
    assert await manager.get_head() == pre_head

    remote_repo = pygit2.Repository(str(remote_path))
    assert str(remote_repo.head.target) == pre_head


@pytest.mark.asyncio
async def test_atomic_write_no_op(manager):
    pre_head = await manager.get_head()

    async with manager.atomic_write("no-op"):
        pass

    assert await manager.get_head() == pre_head


@pytest.mark.asyncio
async def test_atomic_write_context_in_commit_message(manager, git_repos):
    local_path, _ = git_repos

    async with manager.atomic_write("unique-ctx-string-123"):
        _write_file(local_path, "ctx_file.txt", "content")

    repo = pygit2.Repository(str(local_path))
    head_commit = repo.revparse_single("HEAD")
    assert isinstance(head_commit, pygit2.Commit)
    assert "Context: unique-ctx-string-123" in head_commit.message


# --- close ---


@pytest.mark.asyncio
async def test_close(manager):
    await manager.close()
    assert manager._repo is None
    with pytest.raises(RuntimeError):
        manager._git_executor.submit(lambda: None)


# --- committer attribution ---


def test_committer_name_from_git_config(monkeypatch):
    reset_committer_cache()
    monkeypatch.setattr(
        "app.desktop.git_sync.git_sync_manager._git_config_value",
        lambda key: "Alice Smith" if key == "user.name" else None,
    )
    assert get_committer_name() == "Kiln AI for Alice Smith"
    reset_committer_cache()


def test_committer_name_falls_back_to_user_id(monkeypatch):
    reset_committer_cache()
    monkeypatch.setattr(
        "app.desktop.git_sync.git_sync_manager._git_config_value",
        lambda key: None,
    )
    mock_config = type("C", (), {"user_id": "alice"})()
    monkeypatch.setattr(
        "kiln_ai.utils.config.Config.shared", staticmethod(lambda: mock_config)
    )
    assert get_committer_name() == "Kiln AI for alice"
    reset_committer_cache()


def test_committer_email_from_git_config(monkeypatch):
    reset_committer_cache()
    monkeypatch.setattr(
        "app.desktop.git_sync.git_sync_manager._git_config_value",
        lambda key: "custom@example.com" if key == "user.email" else None,
    )
    assert get_committer_email() == "custom@example.com"
    reset_committer_cache()


def test_committer_email_fallback_when_git_unavailable(monkeypatch):
    reset_committer_cache()
    monkeypatch.setattr(
        "app.desktop.git_sync.git_sync_manager._git_config_value",
        lambda key: None,
    )
    assert get_committer_email() == "kiln@localhost"
    reset_committer_cache()


def test_committer_caching(monkeypatch):
    reset_committer_cache()
    call_count = 0

    def mock_git_config(key):
        nonlocal call_count
        call_count += 1
        if key == "user.name":
            return "Cached User"
        return "cached@example.com"

    monkeypatch.setattr(
        "app.desktop.git_sync.git_sync_manager._git_config_value",
        mock_git_config,
    )
    get_committer_name()
    get_committer_name()
    get_committer_name()
    assert call_count == 1

    get_committer_email()
    get_committer_email()
    assert call_count == 2
    reset_committer_cache()


# --- _is_auth_error classification ---


@pytest.mark.parametrize(
    "message,expected",
    [
        ("HTTP 401 Unauthorized", True),
        ("HTTP 403 Forbidden", True),
        ("authentication required", True),
        ("authorization failed", True),
        ("bad credentials", True),
        ("invalid username or password", True),
        ("password authentication was removed", True),
        ("too many redirects", True),
        ("could not resolve host", False),
        ("connection timed out", False),
        ("network is unreachable", False),
        ("unexpected http status code: 500", False),
    ],
)
def test_is_auth_error_markers(message, expected):
    assert _is_auth_error(pygit2.GitError(message)) is expected


# --- fetch auth classification ---


@pytest.mark.asyncio
async def test_fetch_raises_git_auth_error_for_auth_failure(manager):
    def broken_fetch():
        raise pygit2.GitError("HTTP 401 Unauthorized")

    manager._fetch_sync = broken_fetch  # type: ignore[assignment]

    with pytest.raises(GitAuthError, match="Git authentication failed"):
        await manager.fetch()


@pytest.mark.asyncio
async def test_fetch_raises_remote_unreachable_for_non_auth_failure(manager):
    def broken_fetch():
        raise pygit2.GitError("could not resolve host")

    manager._fetch_sync = broken_fetch  # type: ignore[assignment]

    with pytest.raises(RemoteUnreachableError, match="Cannot sync with remote"):
        await manager.fetch()


# --- ensure_fresh / ensure_fresh_for_read propagation ---


@pytest.mark.asyncio
async def test_ensure_fresh_for_read_propagates_git_auth_error(manager):
    manager._last_sync = 0.0

    def broken_fetch():
        raise pygit2.GitError("authentication required")

    manager._fetch_sync = broken_fetch  # type: ignore[assignment]

    with pytest.raises(GitAuthError):
        await manager.ensure_fresh_for_read()


@pytest.mark.asyncio
async def test_ensure_fresh_propagates_git_auth_error(manager):
    manager._last_sync = 0.0

    def broken_fetch():
        raise pygit2.GitError("HTTP 403 Forbidden")

    manager._fetch_sync = broken_fetch  # type: ignore[assignment]

    with pytest.raises(GitAuthError):
        await manager.ensure_fresh()


# --- shared fetch and remembered read failures ---


@pytest.fixture
def counted_fetch(manager):
    """Replace the network fetch with a slow one that records each call. Set
    `fail` to a message to make calls raise a GitError with it."""
    state = {"calls": 0, "fail": None}

    def fetch():
        state["calls"] += 1
        time.sleep(0.05)
        if state["fail"]:
            raise pygit2.GitError(state["fail"])

    manager._fetch_sync = fetch  # type: ignore[assignment]
    manager._last_sync = 0.0
    return state


@pytest.mark.asyncio
async def test_concurrent_reads_share_one_fetch(manager, counted_fetch):
    await asyncio.gather(*(manager.ensure_fresh_for_read() for _ in range(5)))
    assert counted_fetch["calls"] == 1


@pytest.mark.asyncio
async def test_failed_read_fetch_is_remembered(manager, counted_fetch):
    counted_fetch["fail"] = "HTTP 403"
    for _ in range(3):
        with pytest.raises(GitAuthError):
            await manager.ensure_fresh_for_read()
    assert counted_fetch["calls"] == 1


@pytest.mark.asyncio
async def test_failed_read_fetch_expires(manager, counted_fetch):
    counted_fetch["fail"] = "could not resolve host"
    with pytest.raises(RemoteUnreachableError):
        await manager.ensure_fresh_for_read()
    failed_at, error = manager._failed_read_fetch
    manager._failed_read_fetch = (failed_at - 60, error)
    counted_fetch["fail"] = None

    await manager.ensure_fresh_for_read()

    assert counted_fetch["calls"] == 2
    assert manager._failed_read_fetch is None


@pytest.mark.asyncio
async def test_writes_retry_fetch_after_failed_read(manager, counted_fetch):
    counted_fetch["fail"] = "HTTP 403"
    with pytest.raises(GitAuthError):
        await manager.ensure_fresh_for_read()
    with pytest.raises(GitAuthError):
        await manager.ensure_fresh()
    assert counted_fetch["calls"] == 2


@pytest.mark.parametrize(
    ("new_credentials", "expected_calls"),
    [
        (("system_keys", None, None), 1),
        (("github_oauth", None, "new-token"), 2),
    ],
)
@pytest.mark.asyncio
async def test_new_credentials_drop_failed_read_fetch(
    manager, counted_fetch, new_credentials, expected_calls
):
    counted_fetch["fail"] = "HTTP 403"
    with pytest.raises(GitAuthError):
        await manager.ensure_fresh_for_read()

    manager.update_credentials(*new_credentials)
    with pytest.raises(GitAuthError):
        await manager.ensure_fresh_for_read()

    assert counted_fetch["calls"] == expected_calls


@pytest.mark.asyncio
async def test_cancelled_reader_does_not_cancel_shared_fetch(manager, counted_fetch):
    first = asyncio.create_task(manager.ensure_fresh_for_read())
    await asyncio.sleep(0.01)
    second = asyncio.create_task(manager.ensure_fresh_for_read())
    await asyncio.sleep(0)
    first.cancel()

    await second

    assert counted_fetch["calls"] == 1


# --- get_dirty_file_paths_unless_writing ---


@pytest.mark.asyncio
async def test_dirty_paths_unless_writing(manager, git_repos):
    local_path, _ = git_repos
    _write_file(local_path, "README.md", "modified")
    assert await manager.get_dirty_file_paths_unless_writing() == ["README.md"]

    async with manager.write_lock():
        assert await manager.get_dirty_file_paths_unless_writing() is None


@pytest.mark.asyncio
async def test_dirty_paths_unless_writing_skips_git_thread(manager):
    """The check answers while a slow call holds the manager's git thread."""
    release = asyncio.Event()
    loop = asyncio.get_running_loop()

    def busy():
        asyncio.run_coroutine_threadsafe(release.wait(), loop).result()

    busy_call = asyncio.create_task(manager._run_git(busy))
    try:
        assert (
            await asyncio.wait_for(
                manager.get_dirty_file_paths_unless_writing(), timeout=5
            )
            == []
        )
    finally:
        release.set()
        await busy_call

"""File operation integration tests for git auto-sync.

Scenarios 32-33, 42-43: file deletions, .gitignore behavior,
mixed create+delete, and net-zero write operations.
"""

import os

import pygit2
import pytest

from app.desktop.git_sync.conftest import commit_in_repo, push_from
from app.desktop.git_sync.integration_tests.conftest import (
    assert_clean_working_tree,
    assert_commit_contains_files,
    assert_remote_has_commit,
    get_commit_count,
    get_head_sync,
)


class TestFileDeletion:
    """Scenario 32: File deletions are committed and pushed."""

    @pytest.mark.asyncio
    async def test_file_deletion_committed(self, write_ctx, git_repos):
        local_path, remote_path = git_repos

        commit_in_repo(local_path, "to_delete.kiln", "will be deleted", "add file")
        push_from(local_path)

        assert (local_path / "to_delete.kiln").exists()

        def delete_file(p):
            os.remove(p / "to_delete.kiln")

        result = await write_ctx.do_write(delete_file)

        assert result.committed
        assert result.pushed
        assert not (local_path / "to_delete.kiln").exists()

        post_head = get_head_sync(local_path)
        assert_commit_contains_files(local_path, post_head, ["to_delete.kiln"])
        assert_remote_has_commit(remote_path, post_head)

        remote_repo = pygit2.Repository(str(remote_path))
        remote_head = remote_repo.revparse_single("HEAD")
        assert isinstance(remote_head, pygit2.Commit)
        tree = remote_head.peel(pygit2.Tree)
        assert "to_delete.kiln" not in [e.name for e in tree]


class TestGitignoreFiles:
    """Scenario 33: Files matching .gitignore are NOT committed (known gap)."""

    @pytest.mark.asyncio
    async def test_gitignore_files_not_committed(self, write_ctx, git_repos):
        local_path, _remote_path = git_repos

        commit_in_repo(local_path, ".gitignore", "*.tmp\n", "add gitignore")
        push_from(local_path)

        pre_count = get_commit_count(local_path)

        result = await write_ctx.do_write(
            lambda p: (p / "ignored_file.tmp").write_text("should be ignored")
        )

        assert not result.committed
        assert not result.pushed
        assert get_commit_count(local_path) == pre_count
        assert (local_path / "ignored_file.tmp").exists()


class TestMixedCreateAndDelete:
    """Scenario 42: Creates and deletes in same request produce single commit."""

    @pytest.mark.asyncio
    async def test_create_and_delete_atomic(self, write_ctx, git_repos):
        local_path, remote_path = git_repos

        commit_in_repo(local_path, "old_file.kiln", "old content", "add old file")
        push_from(local_path)

        def mixed_ops(p):
            os.remove(p / "old_file.kiln")
            (p / "new_file.kiln").write_text("new content")

        pre_count = get_commit_count(local_path)
        result = await write_ctx.do_write(mixed_ops)

        assert result.committed
        assert result.pushed
        assert get_commit_count(local_path) == pre_count + 1

        assert not (local_path / "old_file.kiln").exists()
        assert (local_path / "new_file.kiln").exists()

        post_head = get_head_sync(local_path)
        assert_remote_has_commit(remote_path, post_head)
        assert_commit_contains_files(
            local_path, post_head, ["old_file.kiln", "new_file.kiln"]
        )
        assert_clean_working_tree(local_path)


class TestNetZeroWrite:
    """Scenario 43: Create then delete in same request produces no commit."""

    @pytest.mark.asyncio
    async def test_net_zero_no_commit(self, write_ctx, git_repos):
        local_path, _ = git_repos

        def create_and_delete(p):
            temp = p / "temp_artifact.txt"
            temp.write_text("temporary")
            os.remove(temp)

        pre_head = get_head_sync(local_path)
        pre_count = get_commit_count(local_path)

        result = await write_ctx.do_write(create_and_delete)

        assert not result.committed
        assert not result.pushed
        assert get_head_sync(local_path) == pre_head
        assert get_commit_count(local_path) == pre_count


@pytest.mark.parametrize(
    ("kind", "new_remote_default"),
    [("probe", False), ("noise", False), ("probe", True), ("noise", True)],
)
def test_tuner_archives_commit_the_verified_copy(
    git_repos, tmp_path, monkeypatch, kind, new_remote_default
):
    import json
    import shutil
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from kiln_server.tuner_config_archive import config_digest

    from app.desktop.git_sync.integration_tests.conftest import (
        PROJECT_ID,
        auto_config,
        mock_git_sync_config,
    )
    from app.desktop.git_sync.middleware import GitSyncMiddleware
    from app.desktop.studio_server import run_config_api

    checkout, remote = git_repos
    task = checkout / "tasks" / "task"
    task.mkdir(parents=True)
    (task / "task.kiln").write_text(json.dumps({"id": "task"}))
    if kind == "probe":
        relative = "tasks/task/run_configs/temp/task_run_config.kiln"
        notes = "Kiln Harness Tuner probe w1-1"
        record = {"name": "PROBE temporary", "description": notes}
        eval_id = None
    else:
        relative = "tasks/task/evals/e/configs/temp/eval_config.kiln"
        eval_id = "e"
        notes = "Kiln Harness Tuner noise check: a copy of the default config"
        record = {"name": "NOISE copy of default"}
        (task / "evals/e").mkdir(parents=True)
        (task / "evals/e/eval.kiln").write_text(
            json.dumps({"id": eval_id, "current_config_id": "default"})
        )
    saved = checkout / relative
    saved.parent.mkdir(parents=True)
    record.update(id="temp", provenance={"origin": "agent", "notes": notes})
    commit_in_repo(
        checkout,
        "tasks/task/task.kiln",
        (task / "task.kiln").read_text(),
        "Create task",
    )
    if kind == "noise":
        commit_in_repo(
            checkout,
            "tasks/task/evals/e/eval.kiln",
            (task / "evals/e/eval.kiln").read_text(),
            "Create eval",
        )
    commit_in_repo(
        checkout, relative, json.dumps(record), "create transient tuner config"
    )
    push_from(checkout)
    if new_remote_default:
        from app.desktop.git_sync.git_sync_manager import GitSyncManager

        owner_checkout = tmp_path / "owner"
        pygit2.clone_repository(str(remote), str(owner_checkout))
        original_push = GitSyncManager._push_sync
        default_file = (
            "tasks/task/task.kiln"
            if kind == "probe"
            else "tasks/task/evals/e/eval.kiln"
        )
        owner_record = (
            {"id": "task", "default_run_config_id": "temp"}
            if kind == "probe"
            else {"id": "e", "current_config_id": "temp"}
        )

        def owner_updates_default(manager):
            commit_in_repo(
                owner_checkout,
                default_file,
                json.dumps(owner_record),
                "Select new default",
            )
            push_from(owner_checkout)
            original_push(manager)

        monkeypatch.setattr(GitSyncManager, "_push_sync", owner_updates_default)

    backup = tmp_path / "backup"
    shutil.copytree(saved.parent, backup)
    app = FastAPI()
    app.add_middleware(GitSyncMiddleware)
    run_config_api.connect_run_config_api(app)
    monkeypatch.setattr(
        run_config_api,
        "project_from_id",
        lambda _: SimpleNamespace(path=checkout / "project.kiln"),
    )
    monkeypatch.setattr(
        run_config_api,
        "task_from_id",
        lambda *_: SimpleNamespace(path=task / "task.kiln"),
    )
    url = f"/api/projects/{PROJECT_ID}/tasks/task/archive_tuner_config"
    with mock_git_sync_config(auto_config(str(checkout))), TestClient(app) as client:
        response = client.post(
            url,
            json={
                "config_id": "temp",
                "eval_id": eval_id,
                "quarantine_digest": "0" * 64,
            },
        )
        assert response.status_code == 200 and response.json() is False
        assert saved.exists()
        response = client.post(
            url,
            json={
                "config_id": "temp",
                "eval_id": eval_id,
                "quarantine_digest": config_digest(backup),
            },
        )
        if new_remote_default:
            assert response.status_code == 409
            assert saved.is_file() and (backup / saved.name).is_file()
            assert_clean_working_tree(checkout)
            refreshed = tmp_path / "refreshed"
            pygit2.clone_repository(str(remote), str(refreshed))
            assert json.loads((refreshed / default_file).read_text()) == owner_record
            assert (refreshed / relative).is_file()
            return
        assert response.status_code == 200 and response.json() is True
        assert not saved.parent.exists() and (backup / saved.name).is_file()
        head = get_head_sync(checkout)
        assert_commit_contains_files(checkout, head, [relative])
        assert_remote_has_commit(remote, head)
        assert_clean_working_tree(checkout)


def test_local_archive_waits_for_owner_default_write(tmp_path, monkeypatch):
    import json
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import asynccontextmanager
    from threading import Event

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from kiln_ai.datamodel import Project, Task
    from kiln_server import task_api
    from kiln_server.tuner_config_archive import config_digest

    from app.desktop.git_sync import middleware
    from app.desktop.studio_server import run_config_api

    project = Project(name="Local project", path=tmp_path / "project.kiln")
    project.save_to_file()
    task = Task(name="Test task", instruction="Answer", parent=project)
    task.save_to_file()
    assert task.path
    saved = task.path.parent / "run_configs" / "temp" / "task_run_config.kiln"
    saved.parent.mkdir(parents=True)
    notes = "Kiln Harness Tuner probe w1-1"
    saved.write_text(
        json.dumps(
            {
                "id": "temp",
                "model_type": "task_run_config",
                "name": "PROBE local",
                "run_config_properties": {
                    "type": "kiln_agent",
                    "model_name": "gpt-4",
                    "model_provider_name": "openai",
                    "structured_output_mode": "json_schema",
                    "prompt_id": "simple_prompt_builder",
                },
                "description": notes,
                "provenance": {"origin": "agent", "notes": notes},
            }
        )
    )
    body = {"config_id": "temp", "quarantine_digest": config_digest(saved.parent)}
    app = FastAPI()
    app.add_middleware(middleware.GitSyncMiddleware)
    task_api.connect_task_api(app)
    run_config_api.connect_run_config_api(app)
    base = f"/api/projects/{project.id}/tasks/{task.id}"
    monkeypatch.setattr(middleware, "project_path_from_id", lambda _: str(project.path))
    monkeypatch.setattr(middleware, "get_git_sync_config", lambda _: None)
    monkeypatch.setattr(run_config_api, "project_from_id", lambda _: project)
    monkeypatch.setattr(run_config_api, "task_from_id", lambda *_: task)
    writer_inside, archive_arrived, release = Event(), Event(), Event()
    original = middleware.project_config_transaction

    @asynccontextmanager
    async def observed_transaction(path):
        if writer_inside.is_set():
            archive_arrived.set()
        async with original(path):
            yield

    def owner_task(*_):
        writer_inside.set()
        assert release.wait(10)
        return task

    monkeypatch.setattr(middleware, "project_config_transaction", observed_transaction)
    monkeypatch.setattr(task_api, "task_from_id", owner_task)
    with ThreadPoolExecutor(max_workers=2) as pool:
        owner = pool.submit(
            TestClient(app).patch, base, json={"default_run_config_id": "temp"}
        )
        try:
            assert writer_inside.wait(10)
            archive = pool.submit(
                TestClient(app).post, f"{base}/archive_tuner_config", json=body
            )
            assert archive_arrived.wait(10)
        finally:
            release.set()
        assert owner.result().status_code == 200
        result = archive.result()
        assert result.status_code == 200 and result.json() is False
        assert saved.exists()
    client = TestClient(app)
    assert client.patch(base, json={"default_run_config_id": None}).status_code == 200
    archive_inside, owner_queued, finish_archive = Event(), Event(), Event()
    remove_verified = run_config_api.remove_quarantined_config

    def archive_first(*args):
        archive_inside.set()
        assert finish_archive.wait(10)
        return remove_verified(*args)

    @asynccontextmanager
    async def observed_owner_queue(path):
        if archive_inside.is_set():
            owner_queued.set()
        async with original(path):
            yield

    monkeypatch.setattr(run_config_api, "remove_quarantined_config", archive_first)
    monkeypatch.setattr(middleware, "project_config_transaction", observed_owner_queue)
    with ThreadPoolExecutor(max_workers=2) as pool:
        archive = pool.submit(
            TestClient(app).post, f"{base}/archive_tuner_config", json=body
        )
        try:
            assert archive_inside.wait(10)
            stale = pool.submit(
                TestClient(app).patch, base, json={"default_run_config_id": "temp"}
            )
            assert owner_queued.wait(10)
        finally:
            finish_archive.set()
        result = archive.result()
        assert result.status_code == 200 and result.json() is True
        assert stale.result().status_code == 404
    assert not saved.exists()
    assert json.loads(task.path.read_text()).get("default_run_config_id") is None

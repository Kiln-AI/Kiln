import asyncio
import csv
import io
import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePath
from typing import Callable
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from kiln_ai.adapters.ml_model_list import KilnModelProvider, ModelProviderName
from kiln_ai.adapters.model_adapters.litellm_adapter import LiteLlmAdapter
from kiln_ai.datamodel import (
    DataSource,
    DataSourceType,
    Project,
    Task,
    TaskOutput,
    TaskOutputRating,
    TaskOutputRatingType,
    TaskRun,
)
from kiln_ai.datamodel.datamodel_enums import TurnMode
from kiln_ai.datamodel.eval import Eval, EvalInputSplit, EvalOutputScore, TaskRunSplit
from kiln_ai.datamodel.model_cache import ModelCache
from kiln_ai.datamodel.openenv import OpenEnvServer
from kiln_ai.datamodel.task_run import EvalItemSource
from kiln_ai.datamodel.tool_id import KilnBuiltInToolId, build_openenv_tool_id
from kiln_ai.datamodel.usage import MessageUsage, Usage
from kiln_ai.openenv.run_session import OpenEnvRunError
from kiln_ai.openenv.session_manager import OpenEnvSessionManager
from kiln_ai.openenv.testing import serve_in_thread
from kiln_ai.utils.config import Config
from kiln_ai.utils.dataset_import import DatasetFileImporter
from litellm.types.utils import ModelResponse

from kiln_server.custom_errors import connect_custom_errors
from kiln_server.run_api import (
    RunSummary,
    _position_chain_turns,
    connect_run_api,
    deep_update,
    missing_run_input_text,
    model_provider_from_string,
    parse_splits,
    run_from_id,
    upload_display_name,
)


@pytest.fixture(autouse=True)
def _clear_model_cache_between_tests():
    """ModelCache is a process-global singleton. Several tests mutate run
    files on disk after creation; without clearing the cache between tests,
    a stale cached entry from a prior test could mask filesystem changes and
    create order-dependence. Clearing pre-test is cheap and removes the
    risk."""
    ModelCache.shared().clear()
    yield


@pytest.fixture
def app():
    app = FastAPI()
    connect_run_api(app)
    connect_custom_errors(app)
    return app


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def mock_config():
    with patch("kiln_ai.utils.config.Config.shared") as MockConfig:
        # Mock the Config class
        mock_config_instance = MockConfig.return_value
        mock_config_instance.open_ai_api_key = "test_key"
        yield mock_config_instance


@pytest.fixture
def task_run_setup(tmp_path):
    project_path = tmp_path / "test_project" / "project.kiln"
    project_path.parent.mkdir()

    project = Project(name="Test Project", path=str(project_path))
    project.save_to_file()

    task = Task(
        name="Test Task",
        instruction="This is a test instruction",
        description="This is a test task",
        parent=project,
    )
    task.save_to_file()

    run_task_request = {
        "run_config_properties": {
            "model_name": "gpt_4o",
            "model_provider_name": "ollama",
            "prompt_id": "simple_prompt_builder",
            "structured_output_mode": "json_schema",
        },
        "plaintext_input": "Test input",
    }

    task_run = TaskRun(
        parent=task,
        input="Test input",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Test User"}
        ),
        output=TaskOutput(
            output="Test output",
            source=DataSource(
                type=DataSourceType.synthetic,
                properties={
                    "model_name": "gpt_4o",
                    "model_provider": "ollama",
                    "adapter_name": "kiln_langchain_adapter",
                    "prompt_id": "simple_prompt_builder",
                },
            ),
        ),
        trace=[
            {"role": "user", "content": "Test input"},
            {"role": "assistant", "content": "Test output"},
        ],
    )
    task_run.save_to_file()

    return {
        "project": project,
        "task": task,
        "run_task_request": run_task_request,
        "task_run": task_run,
    }


@pytest.fixture
def task_run_setup_multiturn(tmp_path):
    """Same shape as `task_run_setup` but the task is multi-turn so chains
    via parent_task_run_id are valid. Used by the leaf-only filter tests."""
    project_path = tmp_path / "test_project" / "project.kiln"
    project_path.parent.mkdir()

    project = Project(name="Test Project", path=str(project_path))
    project.save_to_file()

    task = Task(
        name="Test Task",
        instruction="This is a test instruction",
        description="This is a test task",
        parent=project,
        turn_mode=TurnMode.multiturn,
    )
    task.save_to_file()

    task_run = TaskRun(
        parent=task,
        input="Test input",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Test User"}
        ),
        output=TaskOutput(
            output="Test output",
            source=DataSource(
                type=DataSourceType.synthetic,
                properties={
                    "model_name": "gpt_4o",
                    "model_provider": "ollama",
                    "adapter_name": "kiln_langchain_adapter",
                    "prompt_id": "simple_prompt_builder",
                },
            ),
        ),
        trace=[
            {"role": "user", "content": "Test input"},
            {"role": "assistant", "content": "Test output"},
        ],
    )
    task_run.save_to_file()

    return {"project": project, "task": task, "task_run": task_run}


@pytest.mark.asyncio
async def test_run_task_success(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    run_task_request = task_run_setup["run_task_request"]

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch.object(LiteLlmAdapter, "invoke", new_callable=AsyncMock) as mock_invoke,
        patch("kiln_ai.utils.config.Config.shared") as MockConfig,
    ):
        mock_task_from_id.return_value = task
        mock_invoke.return_value = task_run_setup["task_run"]

        # Mock the Config class
        mock_config_instance = MockConfig.return_value
        mock_config_instance.ollama_base_url = "http://localhost:11434/v1"

        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run", json=run_task_request
        )

    assert response.status_code == 200
    res = response.json()
    assert res["output"]["output"] == "Test output"
    # Checking that the ID is not None because it's saved to the disk
    assert res["id"] is not None


@pytest.mark.asyncio
async def test_run_task_structured_output(client, task_run_setup):
    task = task_run_setup["task"]
    run_task_request = task_run_setup["run_task_request"]

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch.object(LiteLlmAdapter, "invoke", new_callable=AsyncMock) as mock_invoke,
        patch("kiln_ai.utils.config.Config.shared") as MockConfig,
    ):
        mock_task_from_id.return_value = task
        task_run = task_run_setup["task_run"]
        task_run.output.output = '{"key": "value"}'
        mock_invoke.return_value = task_run

        # Mock the Config class
        mock_config_instance = MockConfig.return_value
        mock_config_instance.ollama_base_url = "http://localhost:11434/v1"

        response = client.post(
            f"/api/projects/project1-id/tasks/{task.id}/run", json=run_task_request
        )

    res = response.json()
    assert response.status_code == 200
    assert res["output"]["output"] == '{"key": "value"}'
    # ID set because it's saved to the disk
    assert res["id"] is not None


@pytest.mark.asyncio
async def test_run_task_no_input(client, task_run_setup, mock_config):
    task = task_run_setup["task"]

    # Missing input
    run_task_request = {
        "run_config_properties": {
            "model_name": "gpt_4o",
            "model_provider_name": "openai",
            "prompt_id": "simple_prompt_builder",
            "structured_output_mode": "json_schema",
        }
    }

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/project1-id/tasks/{task.id}/run", json=run_task_request
        )

    assert response.status_code == 400
    assert "No input provided" in response.json()["message"]


@pytest.mark.asyncio
async def test_run_task_structured_input(client, task_run_setup):
    task = task_run_setup["task"]

    with patch.object(
        Task,
        "input_schema",
        return_value={
            "type": "object",
            "properties": {"key": {"type": "string"}},
        },
    ):
        run_task_request = {
            "run_config_properties": {
                "model_name": "gpt_4o",
                "model_provider_name": "ollama",
                "prompt_id": "simple_prompt_builder",
                "structured_output_mode": "json_schema",
            },
            "structured_input": {"key": "value"},
        }

        with (
            patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
            patch.object(
                LiteLlmAdapter, "invoke", new_callable=AsyncMock
            ) as mock_invoke,
            patch("kiln_ai.utils.config.Config.shared") as MockConfig,
        ):
            mock_task_from_id.return_value = task
            mock_invoke.return_value = task_run_setup["task_run"]

            # Mock the Config class
            mock_config_instance = MockConfig.return_value
            mock_config_instance.ollama_base_url = "http://localhost:11434/v1"

            response = client.post(
                f"/api/projects/project1-id/tasks/{task.id}/run", json=run_task_request
            )

    assert response.status_code == 200
    res = response.json()
    assert res["output"]["output"] == "Test output"
    assert res["id"] is not None


@pytest.mark.asyncio
async def test_run_task_forwards_task_run_config_id(client, task_run_setup):
    task = task_run_setup["task"]
    run_task_request = {
        **task_run_setup["run_task_request"],
        "task_run_config_id": "rc_abc123",
    }

    captured: dict = {}

    def fake_adapter_for_task(task_arg, run_config_properties, base_adapter_config):
        captured["task_run_config_id"] = base_adapter_config.task_run_config_id
        mock_adapter = MagicMock()
        mock_adapter.invoke = AsyncMock(return_value=task_run_setup["task_run"])
        return mock_adapter

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch(
            "kiln_server.run_api.adapter_for_task", side_effect=fake_adapter_for_task
        ),
        patch("kiln_ai.utils.config.Config.shared") as MockConfig,
    ):
        mock_task_from_id.return_value = task
        mock_config_instance = MockConfig.return_value
        mock_config_instance.ollama_base_url = "http://localhost:11434/v1"

        response = client.post(
            f"/api/projects/project-1/tasks/{task.id}/run", json=run_task_request
        )

    assert response.status_code == 200
    assert captured["task_run_config_id"] == "rc_abc123"


@pytest.mark.asyncio
async def test_run_task_does_not_request_prompt_caching(client, task_run_setup):
    """Prompt caching is for eval jobs, which repeat one prompt across many items;
    a single run from the run endpoint would pay the cache write premium for nothing."""
    task = task_run_setup["task"]
    captured: dict = {}

    def fake_adapter_for_task(task_arg, run_config_properties, base_adapter_config):
        captured["adapter_config"] = base_adapter_config
        mock_adapter = MagicMock()
        mock_adapter.invoke = AsyncMock(return_value=task_run_setup["task_run"])
        return mock_adapter

    with (
        patch("kiln_server.run_api.task_from_id", return_value=task),
        patch(
            "kiln_server.run_api.adapter_for_task", side_effect=fake_adapter_for_task
        ),
    ):
        response = client.post(
            f"/api/projects/project-1/tasks/{task.id}/run",
            json=task_run_setup["run_task_request"],
        )

    assert response.status_code == 200
    assert captured["adapter_config"].automatic_prompt_caching is False


@pytest.mark.asyncio
async def test_run_task_task_run_config_id_defaults_to_none(client, task_run_setup):
    task = task_run_setup["task"]
    run_task_request = task_run_setup["run_task_request"]

    captured: dict = {}

    def fake_adapter_for_task(task_arg, run_config_properties, base_adapter_config):
        captured["task_run_config_id"] = base_adapter_config.task_run_config_id
        mock_adapter = MagicMock()
        mock_adapter.invoke = AsyncMock(return_value=task_run_setup["task_run"])
        return mock_adapter

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch(
            "kiln_server.run_api.adapter_for_task", side_effect=fake_adapter_for_task
        ),
        patch("kiln_ai.utils.config.Config.shared") as MockConfig,
    ):
        mock_task_from_id.return_value = task
        mock_config_instance = MockConfig.return_value
        mock_config_instance.ollama_base_url = "http://localhost:11434/v1"

        response = client.post(
            f"/api/projects/project-1/tasks/{task.id}/run", json=run_task_request
        )

    assert response.status_code == 200
    assert captured["task_run_config_id"] is None


def _post_run_with_fake_adapter(client, task_run_setup, request_extra, invoke):
    """Post a run whose adapter is a fake with *invoke*; returns the response and
    the AdapterConfig the endpoint built."""
    task = task_run_setup["task"]
    captured: dict = {}

    def fake_adapter_for_task(task_arg, run_config_properties, base_adapter_config):
        captured["config"] = base_adapter_config
        mock_adapter = MagicMock()
        mock_adapter.invoke = invoke
        return mock_adapter

    with (
        patch("kiln_server.run_api.task_from_id", return_value=task),
        patch(
            "kiln_server.run_api.adapter_for_task", side_effect=fake_adapter_for_task
        ),
    ):
        response = client.post(
            f"/api/projects/project-1/tasks/{task.id}/run",
            json={**task_run_setup["run_task_request"], **request_extra},
        )
    return response, captured["config"]


@pytest.mark.parametrize(
    "request_extra, expected",
    [
        (
            {"openenv_reset_kwargs": {"role": "tech", "seats": [1, 2]}},
            {"role": "tech", "seats": [1, 2]},
        ),
        ({}, None),
    ],
)
def test_run_task_forwards_openenv_reset_kwargs(
    client, task_run_setup, request_extra, expected
):
    response, config = _post_run_with_fake_adapter(
        client,
        task_run_setup,
        request_extra,
        AsyncMock(return_value=task_run_setup["task_run"]),
    )
    assert response.status_code == 200
    assert config.openenv_reset_kwargs == expected


@pytest.mark.parametrize(
    "kind, status",
    [
        ("reach", 400),
        ("kwargs_without_openenv", 400),
        ("reset_rejected", 400),
        ("not_found", 404),
        ("session_ended", 409),
        ("fork_refused", 409),
        ("not_started_with_openenv", 409),
        ("openenv_changed", 409),
        ("unreachable", 502),
        ("at_capacity", 503),
    ],
)
def test_run_task_maps_openenv_errors(client, task_run_setup, kind, status):
    error = OpenEnvRunError(kind, f"OpenEnv Acme: {kind}")
    response, _ = _post_run_with_fake_adapter(
        client, task_run_setup, {}, AsyncMock(side_effect=error)
    )
    assert response.status_code == status
    assert response.json() == {
        "message": {"message": f"OpenEnv Acme: {kind}", "code": f"openenv_{kind}"}
    }


def _model_reply(content=None, note=None):
    tool_calls = (
        [
            {
                "id": "call_1",
                "type": "function",
                "function": {
                    "name": "append_note",
                    "arguments": json.dumps({"note": note}),
                },
            }
        ]
        if note is not None
        else None
    )
    response = ModelResponse(
        model="gpt-4",
        choices=[{"message": {"content": content, "tool_calls": tool_calls}}],
    )
    return response, response.choices[0]


@dataclass
class OpenEnvChat:
    """A multi-turn task whose tools reach the test OpenEnv server, run through the
    real adapter with only the model call stubbed."""

    client: TestClient
    task: Task
    manager: OpenEnvSessionManager
    replies: list
    openenv_server_id: str

    def send(
        self,
        note: str,
        parent_id: str | None = None,
        during_generation: Callable[[], None] | None = None,
        **extra,
    ):
        """Post one turn. `during_generation` runs when the model is first called."""
        self.replies += [
            (during_generation, _model_reply(note=note)),
            (None, _model_reply(content="noted")),
        ]
        return self.client.post(
            f"/api/projects/project-1/tasks/{self.task.id}/run",
            json={
                "run_config_properties": {
                    "model_name": "gpt-4",
                    "model_provider_name": "openai",
                    "prompt_id": "simple_prompt_builder",
                    "structured_output_mode": "json_schema",
                    "tools_config": {"tools": [self.tool_id]},
                },
                "plaintext_input": f"note {note}",
                "parent_task_run_id": parent_id,
                **extra,
            },
        )

    @property
    def tool_id(self) -> str:
        return build_openenv_tool_id(self.openenv_server_id, "append_note")


@pytest.fixture
def openenv_chat(app, task_run_setup_multiturn, request):
    project = task_run_setup_multiturn["project"]
    task = task_run_setup_multiturn["task"]
    # Indirect parametrize with TurnMode.single_turn for a single-turn task.
    if getattr(request, "param", TurnMode.multiturn) == TurnMode.single_turn:
        task = Task(name="Single", instruction="keep notes", parent=project)
        task.save_to_file()
    provider = KilnModelProvider(name=ModelProviderName.openai, model_id="gpt-4")
    manager = OpenEnvSessionManager()
    replies: list = []

    def next_reply(*args, **kwargs):
        during_generation, reply = replies.pop(0)
        if during_generation is not None:
            during_generation()
        return reply

    with serve_in_thread() as url:
        openenv_server = OpenEnvServer(name="Acme", parent=project, url=url)
        openenv_server.save_to_file()
        assert openenv_server.id is not None
        with (
            TestClient(app) as client,
            patch("kiln_server.run_api.task_from_id", return_value=task),
            patch(
                "kiln_ai.adapters.adapter_registry.kiln_model_provider_from",
                return_value=provider,
            ),
            patch(
                "kiln_ai.openenv.run_session.shared_session_manager",
                return_value=manager,
            ),
            patch(
                "kiln_ai.openenv.run_session.shared_conversation_sessions",
                return_value=manager.conversations,
            ),
            patch(
                "kiln_server.run_api.shared_conversation_sessions",
                return_value=manager.conversations,
            ),
            patch.object(LiteLlmAdapter, "model_provider", return_value=provider),
            patch.object(LiteLlmAdapter, "build_completion_kwargs", return_value={}),
            patch.object(
                LiteLlmAdapter,
                "acompletion_checking_response",
                side_effect=next_reply,
            ),
        ):
            # One event loop for every request: the held session's socket lives on it.
            try:
                yield OpenEnvChat(client, task, manager, replies, openenv_server.id)
            finally:
                client.portal.call(manager.shutdown)


class TestRunApiConversation:
    def test_three_turns_share_one_episode(self, openenv_chat):
        first = openenv_chat.send("one", openenv_reset_kwargs={"fixture_id": "acme"})
        assert first.status_code == 200, first.text
        second = openenv_chat.send("two", parent_id=first.json()["id"])
        assert second.status_code == 200, second.text
        third = openenv_chat.send("three", parent_id=second.json()["id"])
        assert third.status_code == 200, third.text

        episodes = [r.json()["openenv_episode"] for r in (first, second, third)]
        assert len({e["episode_id"] for e in episodes}) == 1
        assert [e["final_state"]["notes"] for e in episodes] == [
            ["one"],
            ["one", "two"],
            ["one", "two", "three"],
        ]
        assert all(
            e["reset"]["reset_kwargs"] == {"fixture_id": "acme"} for e in episodes
        )

    @pytest.mark.parametrize("openenv_chat", [TurnMode.single_turn], indirect=True)
    def test_single_turn_runs_open_and_close_their_own_session(self, openenv_chat):
        assert openenv_chat.task.turn_mode == TurnMode.single_turn
        first = openenv_chat.send("one", openenv_reset_kwargs={"fixture_id": "acme"})
        assert first.status_code == 200, first.text
        second = openenv_chat.send("two")
        assert second.status_code == 200, second.text

        first_episode = first.json()["openenv_episode"]
        second_episode = second.json()["openenv_episode"]
        assert first_episode["reset"]["reset_kwargs"] == {"fixture_id": "acme"}
        assert first_episode["final_state"]["notes"] == ["one"]
        # A fresh session each run, reset with no arguments when none are sent.
        assert second_episode["episode_id"] != first_episode["episode_id"]
        assert second_episode["reset"]["reset_kwargs"] == {}
        assert second_episode["final_state"]["notes"] == ["two"]
        assert openenv_chat.manager._sessions == {}
        assert not openenv_chat.manager.conversations.holds_turn(first.json()["id"])

    def test_earlier_turn_is_refused(self, openenv_chat):
        first = openenv_chat.send("one")
        openenv_chat.send("two", parent_id=first.json()["id"])
        fork = openenv_chat.send("fork", parent_id=first.json()["id"])
        assert fork.status_code == 409
        assert fork.json()["message"]["code"] == "openenv_fork_refused"
        assert "only continue from the latest turn" in fork.json()["message"]["message"]

    def test_deleting_the_latest_turn_ends_the_session(self, openenv_chat):
        first = openenv_chat.send("one").json()
        response = openenv_chat.client.delete(
            f"/api/projects/project-1/tasks/{openenv_chat.task.id}/runs/{first['id']}"
        )
        assert response.status_code == 200
        assert openenv_chat.manager._sessions == {}

    def test_delete_failing_on_an_ancestor_still_ends_the_session(self, openenv_chat):
        first = openenv_chat.send("one").json()
        second = openenv_chat.send("two", parent_id=first["id"]).json()
        real_delete = TaskRun.delete

        def delete(run):
            if run.id == first["id"]:
                raise OSError("disk full")
            real_delete(run)

        with (
            patch.object(TaskRun, "delete", delete),
            pytest.raises(OSError, match="disk full"),
        ):
            openenv_chat.client.delete(
                f"/api/projects/project-1/tasks/{openenv_chat.task.id}/runs/{second['id']}"
            )
        assert openenv_chat.manager._sessions == {}

    def test_bulk_delete_ends_the_session(self, openenv_chat):
        first = openenv_chat.send("one").json()
        second = openenv_chat.send("two", parent_id=first["id"]).json()
        response = openenv_chat.client.post(
            f"/api/projects/project-1/tasks/{openenv_chat.task.id}/runs/delete",
            json=[second["id"]],
        )
        assert response.status_code == 200
        assert openenv_chat.manager._sessions == {}

    def test_conversation_deleted_during_generation_ends_the_session(
        self, openenv_chat
    ):
        first = openenv_chat.send("one").json()

        def delete_conversation():
            run = TaskRun.from_id_and_parent_path(first["id"], openenv_chat.task.path)
            assert run is not None
            run.delete()

        response = openenv_chat.send(
            "two", parent_id=first["id"], during_generation=delete_conversation
        )
        assert response.status_code == 409
        assert "conversation was deleted" in response.json()["message"]
        assert openenv_chat.manager._sessions == {}

    def test_session_gone_between_turns_is_a_conflict(self, openenv_chat):
        first = openenv_chat.send("one").json()
        openenv_chat.client.portal.call(
            openenv_chat.manager.conversations.release_runs, [first["id"]]
        )
        response = openenv_chat.send("two", parent_id=first["id"])
        assert response.status_code == 409
        assert response.json()["message"] == {
            "message": "The OpenEnv session for this conversation ended. Start a "
            "new conversation to keep using this OpenEnv server.",
            "code": "openenv_session_ended",
        }

    def _session_status(self, openenv_chat, run_id):
        response = openenv_chat.client.get(
            f"/api/projects/project-1/tasks/{openenv_chat.task.id}/runs/{run_id}"
            "/openenv_session"
        )
        assert response.status_code == 200, response.text
        return response.json()

    def test_session_status_is_open_then_ended_with_the_reason(self, openenv_chat):
        first = openenv_chat.send("one").json()
        assert self._session_status(openenv_chat, first["id"]) == {
            "state": "open",
            "message": None,
        }
        conversations = openenv_chat.manager.conversations
        conversations.record_end(first["id"], "after 30 minutes without a message")
        openenv_chat.client.portal.call(conversations.release_runs, [first["id"]])
        expected = (
            "The OpenEnv session for this conversation ended after 30 minutes without "
            "a message. Start a new conversation to keep using this OpenEnv server."
        )
        assert self._session_status(openenv_chat, first["id"]) == {
            "state": "ended",
            "message": expected,
        }
        refused = openenv_chat.send("two", parent_id=first["id"])
        assert refused.status_code == 409
        assert refused.json()["message"]["message"] == expected

    @pytest.mark.parametrize("openenv_chat", [TurnMode.single_turn], indirect=True)
    def test_session_status_is_none_for_a_single_turn_task(self, openenv_chat):
        run = openenv_chat.send("one").json()
        assert self._session_status(openenv_chat, run["id"]) == {
            "state": "none",
            "message": None,
        }

    def test_session_status_of_a_missing_run_is_not_found(self, openenv_chat):
        response = openenv_chat.client.get(
            f"/api/projects/project-1/tasks/{openenv_chat.task.id}/runs/missing"
            "/openenv_session"
        )
        assert response.status_code == 404


def test_deep_update_with_empty_source():
    source = {}
    update = {"a": 1, "b": {"c": 2}}
    result = deep_update(source, update)
    assert result == {"a": 1, "b": {"c": 2}}


def test_deep_update_with_existing_keys():
    source = {"a": 0, "b": {"c": 1}}
    update = {"a": 1, "b": {"d": 2}}
    result = deep_update(source, update)
    assert result == {"a": 1, "b": {"c": 1, "d": 2}}


def test_deep_update_with_nested_dicts():
    source = {"a": {"b": {"c": 1}}}
    update = {"a": {"b": {"d": 2}, "e": 3}}
    result = deep_update(source, update)
    assert result == {"a": {"b": {"c": 1, "d": 2}, "e": 3}}


def test_deep_update_with_non_dict_values():
    source = {"a": 1, "b": [1, 2, 3]}
    update = {"a": 2, "b": [4, 5, 6], "c": "new"}
    result = deep_update(source, update)
    assert result == {"a": 2, "b": [4, 5, 6], "c": "new"}


def test_deep_update_with_mixed_types():
    source = {"a": 1, "b": {"c": [1, 2, 3]}}
    update = {"a": "new", "b": {"c": 4, "d": {"e": 5}}}
    result = deep_update(source, update)
    assert result == {"a": "new", "b": {"c": 4, "d": {"e": 5}}}


def test_deep_update_with_none_values():
    # Test case 1: Basic removal of keys
    source = {"a": 1, "b": 2, "c": 3}
    update = {"a": None, "b": 4}
    result = deep_update(source, update)
    assert result == {"b": 4, "c": 3}

    # Test case 2: Nested dictionaries
    source = {"x": 1, "y": {"y1": 10, "y2": 20, "y3": {"y3a": 100, "y3b": 200}}, "z": 3}
    update = {"y": {"y2": None, "y3": {"y3b": None, "y3c": 300}}, "z": None}
    result = deep_update(source, update)
    assert result == {"x": 1, "y": {"y1": 10, "y3": {"y3a": 100, "y3c": 300}}}

    # Test case 3: Update with empty dictionary
    source = {"a": 1, "b": 2}
    update = {}
    result = deep_update(source, update)
    assert result == {"a": 1, "b": 2}

    # Test case 4: Update missing with none elements
    source = {"a": 1, "b": {"d": 1}}
    update = {"b": {"e": {"f": {"h": 1, "j": None}, "g": None}}}
    result = deep_update(source, update)
    assert result == {"a": 1, "b": {"d": 1, "e": {"f": {"h": 1}}}}

    # Test case 5: Mixed types
    source = {"a": 1, "b": {"x": 10, "y": 20}, "c": [1, 2, 3]}
    update = {"b": {"y": None, "z": 30}, "c": None, "d": 4}
    result = deep_update(source, update)
    assert result == {"a": 1, "b": {"x": 10, "z": 30}, "d": 4}

    # Test case 6: Update with
    source = {}
    update = {"a": {"b": None, "c": None}}
    result = deep_update(source, update)
    assert result == {"a": {}}

    # Test case 7: Update with
    source = {
        "output": {
            "rating": None,
            "model_type": "task_output",
        },
    }
    update = {
        "output": {
            "rating": {
                "value": 2,
                "type": "five_star",
                "requirement_ratings": {
                    "148753630565": None,
                    "988847661375": 3,
                    "474350686960": None,
                },
            }
        }
    }
    result = deep_update(source, update)
    assert result["output"]["rating"]["value"] == 2
    assert result["output"]["rating"]["type"] == "five_star"
    assert result["output"]["rating"]["requirement_ratings"] == {
        # "148753630565": None,
        "988847661375": 3,
        # "474350686960": None,
    }


def test_update_run_method():
    run = TaskRun(
        input="Test input",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Jane Doe"}
        ),
        output=TaskOutput(
            output="Test output",
            source=DataSource(
                type=DataSourceType.human, properties={"created_by": "Jane Doe"}
            ),
        ),
    )

    dumped = run.model_dump()
    merged = deep_update(dumped, {"input": "Updated input"})
    updated_run = TaskRun.model_validate(merged)
    assert updated_run.input == "Updated input"

    update = {
        "output": {"rating": {"value": 4, "type": TaskOutputRatingType.five_star}}
    }
    dumped = run.model_dump()
    merged = deep_update(dumped, update)
    updated_run = TaskRun.model_validate(merged)
    assert updated_run.output.rating.value == 4
    assert updated_run.output.rating.type == TaskOutputRatingType.five_star


@pytest.mark.asyncio
async def test_update_run(client, tmp_path):
    project_path = tmp_path / "test_project" / "project.kiln"
    project_path.parent.mkdir()

    project = Project(name="Test Project", path=str(project_path))
    project.save_to_file()
    task = Task(
        name="Test Task",
        instruction="This is a test instruction",
        description="This is a test task",
        parent=project,
    )
    task.save_to_file()
    run = TaskRun(
        parent=task,
        input="Test input",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Jane Doe"}
        ),
        output=TaskOutput(
            output="Test output",
            source=DataSource(
                type=DataSourceType.human, properties={"created_by": "Jane Doe"}
            ),
        ),
    )
    run.save_to_file()

    test_cases = [
        {
            "name": "Update output rating",
            "patch": {
                "output": {
                    "rating": {"value": 4, "type": TaskOutputRatingType.five_star},
                }
            },
            "expected": {
                "output": {
                    "rating": {"value": 4, "type": TaskOutputRatingType.five_star},
                }
            },
        },
        {
            "name": "Update input",
            "patch": {
                "input": "Updated input",
            },
            "expected": {
                "input": "Updated input",
            },
        },
    ]

    for case in test_cases:
        with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
            mock_task_from_id.return_value = task

            response = client.patch(
                f"/api/projects/project1-id/tasks/{task.id}/runs/{run.id}",
                json=case["patch"],
            )

            assert response.status_code == 200, f"Failed on case: {case['name']}"

    # Test error cases, including deep validation
    error_cases = [
        {
            "name": "Task not found",
            "task_id": "non_existent_task_id",
            "run_id": run.id,
            "expected_status": 404,
            "expected_detail": "Task not found. ID: non_existent_task_id. Check the ID, or list the tasks to find the right one.",
            "updates": {"input": "Updated input"},
        },
        {
            "name": "Run not found",
            "task_id": task.id,
            "run_id": "non_existent_run_id",
            "expected_status": 404,
            "expected_detail": "Run not found. ID: non_existent_run_id. Check the ID, or list the task's runs to find the right one.",
            "updates": {"input": "Updated input"},
        },
        {
            "name": "Invalid input",
            "task_id": task.id,
            "run_id": run.id,
            "expected_status": 422,
            "expected_detail": "Input: Input should be a valid string",
            "updates": {"input": 123},
        },
        {
            "name": "Invalid rating without value",
            "task_id": task.id,
            "run_id": run.id,
            "expected_status": 422,
            "expected_detail": "Output.Rating.Type: Input should be 'five_star', 'pass_fail', 'pass_fail_critical' or 'custom'",
            "updates": {
                "output": {
                    "rating": {"type": "invalid", "rating": 1},
                }
            },
        },
    ]

    for case in error_cases:
        with patch("kiln_server.task_api.project_from_id") as mock_project_from_id:
            mock_project_from_id.return_value = project

            response = client.patch(
                f"/api/projects/project1-id/tasks/{case['task_id']}/runs/{case['run_id']}",
                json=case["updates"],
            )

            assert response.status_code == case["expected_status"], (
                f"Failed on case: {case['name']}"
            )
            assert response.json()["message"] == case["expected_detail"], (
                f"Failed on case: {case['name']}"
            )


@pytest.fixture
def test_run(tmp_path) -> TaskRun:
    project_path = tmp_path / "test_project" / "project.kiln"
    project_path.parent.mkdir()
    project = Project(name="Test Project", path=str(project_path))
    project.save_to_file()
    task = Task(
        name="Test Task",
        instruction="This is a test instruction",
        description="This is a test task",
        parent=project,
    )
    task.save_to_file()
    run = TaskRun(
        parent=task,
        input="Test input",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Jane Doe"}
        ),
        output=TaskOutput(
            output="Test output",
            source=DataSource(
                type=DataSourceType.human, properties={"created_by": "Jane Doe"}
            ),
        ),
    )
    run.save_to_file()
    return run


def test_run_from_id_success(test_run):
    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = test_run.parent
        result = run_from_id(test_run.parent.parent.id, test_run.parent.id, test_run.id)
        assert result.id == test_run.id
        assert result.input == "Test input"
        assert result.output.output == "Test output"


def test_run_from_id_not_found(test_run):
    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = test_run.parent
        with pytest.raises(HTTPException) as exc_info:
            run_from_id(
                test_run.parent.parent.id, test_run.parent.id, "non_existent_run_id"
            )
        assert exc_info.value.status_code == 404
        assert exc_info.value.detail.startswith(
            "Run not found. ID: non_existent_run_id."
        )


async def test_get_run_success(client, test_run):
    with patch("kiln_server.run_api.task_and_run_from_id") as lookup:
        lookup.return_value = test_run.parent, test_run
        response = client.get(
            f"/api/projects/{test_run.parent.parent.id}/tasks/{test_run.parent.id}/runs/{test_run.id}"
        )

    assert response.status_code == 200
    result = response.json()
    assert result["id"] == test_run.id
    assert result["input"] == "Test input"
    assert result["output"]["output"] == "Test output"


async def test_get_run_not_found(client):
    with patch("kiln_server.run_api.task_and_run_from_id") as lookup:
        lookup.side_effect = HTTPException(status_code=404, detail="Run not found")
        response = client.get(
            "/api/projects/project1-id/tasks/task1-id/runs/non_existent_run_id"
        )

    assert response.status_code == 404
    assert response.json()["message"] == "Run not found"


@pytest.mark.asyncio
async def test_get_runs_success(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task = MagicMock()
        mock_task.runs.return_value = [task_run]
        mock_task_from_id.return_value = mock_task

        response = client.get(f"/api/projects/{project.id}/tasks/{task.id}/runs")

    assert response.status_code == 200
    result = response.json()
    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["id"] == task_run.id
    assert result[0]["input"] == "Test input"
    assert result[0]["output"]["output"] == "Test output"


@pytest.mark.asyncio
async def test_get_runs_empty(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task = MagicMock()
        mock_task.runs.return_value = []
        mock_task_from_id.return_value = mock_task

        response = client.get(f"/api/projects/{project.id}/tasks/{task.id}/runs")

    assert response.status_code == 200
    result = response.json()
    assert isinstance(result, list)
    assert len(result) == 0


@pytest.mark.asyncio
async def test_get_runs_task_not_found(client):
    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.side_effect = HTTPException(
            status_code=404, detail="Task not found"
        )
        response = client.get(
            "/api/projects/project1-id/tasks/non_existent_task_id/runs"
        )

    assert response.status_code == 404
    assert response.json()["message"] == "Task not found"


def _make_run_with_date(task, created_at):
    """Create a TaskRun with a specific created_at timestamp."""
    run = TaskRun(
        parent=task,
        input="test",
        input_source=DataSource(
            type=DataSourceType.human,
            properties={"created_by": "test"},
        ),
        output=TaskOutput(
            output="test",
            source=DataSource(
                type=DataSourceType.synthetic,
                properties={
                    "model_name": "test",
                    "model_provider": "test",
                    "adapter_name": "test",
                },
            ),
        ),
        created_at=created_at,
    )
    run.save_to_file()
    return run


@pytest.mark.asyncio
async def test_get_runs_ordered_newest_first(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    old_run = _make_run_with_date(task, datetime(2024, 1, 1, tzinfo=timezone.utc))
    mid_run = _make_run_with_date(task, datetime(2024, 6, 1, tzinfo=timezone.utc))
    new_run = _make_run_with_date(task, datetime(2024, 12, 1, tzinfo=timezone.utc))

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task = MagicMock()
        mock_task.runs.return_value = [old_run, new_run, mid_run]
        mock_task_from_id.return_value = mock_task

        response = client.get(f"/api/projects/{project.id}/tasks/{task.id}/runs")

    assert response.status_code == 200
    result = response.json()
    ids = [r["id"] for r in result]
    assert ids == [new_run.id, mid_run.id, old_run.id]


@pytest.mark.asyncio
async def test_get_runs_with_limit(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    runs = [
        _make_run_with_date(task, datetime(2024, 1, i + 1, tzinfo=timezone.utc))
        for i in range(10)
    ]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task = MagicMock()
        mock_task.runs.return_value = runs
        mock_task_from_id.return_value = mock_task

        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs",
            params={"limit": 3},
        )

    assert response.status_code == 200
    result = response.json()
    assert len(result) == 3
    returned_ids = [r["id"] for r in result]
    assert returned_ids == [runs[9].id, runs[8].id, runs[7].id]


@pytest.mark.asyncio
@pytest.mark.parametrize(("limit", "expected_positions"), [(None, [3, 1]), (1, [3])])
async def test_get_runs_with_run_ids(client, task_run_setup, limit, expected_positions):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    runs = [
        _make_run_with_date(task, datetime(2024, 1, i + 1, tzinfo=timezone.utc))
        for i in range(5)
    ]
    params: dict[str, object] = {"run_ids": [runs[1].id, runs[3].id, "missing"]}
    if limit is not None:
        params["limit"] = limit

    with patch("kiln_server.run_api.task_from_id", return_value=task):
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs", params=params
        )

    assert response.status_code == 200
    assert [r["id"] for r in response.json()] == [
        runs[i].id for i in expected_positions
    ]


@pytest.mark.asyncio
async def test_get_runs_without_limit_returns_all(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    runs = [
        _make_run_with_date(task, datetime(2024, 1, i + 1, tzinfo=timezone.utc))
        for i in range(5)
    ]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task = MagicMock()
        mock_task.runs.return_value = runs
        mock_task_from_id.return_value = mock_task

        response = client.get(f"/api/projects/{project.id}/tasks/{task.id}/runs")

    assert response.status_code == 200
    result = response.json()
    assert len(result) == 5


@pytest.mark.asyncio
async def test_get_runs_limit_validation(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    response = client.get(
        f"/api/projects/{project.id}/tasks/{task.id}/runs",
        params={"limit": 0},
    )
    assert response.status_code == 422

    response = client.get(
        f"/api/projects/{project.id}/tasks/{task.id}/runs",
        params={"limit": -1},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_task_run_success(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task

        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs",
            json={
                "input": "Test input for direct creation",
                "output": "Test output for direct creation",
                "tags": ["golden_tag", "test_tag"],
                "rating": {
                    "type": "five_star",
                    "requirement_ratings": {
                        "named::desired_behaviour": {
                            "type": "pass_fail",
                            "value": 1.0,
                        }
                    },
                },
                "model_name": "copilot",
                "model_provider": "kiln",
                "adapter_name": "kiln-ai-adapter",
            },
        )

    assert response.status_code == 200
    result = response.json()
    assert result["input"] == "Test input for direct creation"
    assert result["output"]["output"] == "Test output for direct creation"
    assert result["tags"] == ["golden_tag", "test_tag"]
    assert result["output"]["rating"]["type"] == "five_star"
    assert (
        result["output"]["rating"]["requirement_ratings"]["named::desired_behaviour"][
            "value"
        ]
        == 1.0
    )
    assert result["output"]["source"]["properties"]["adapter_name"] == "kiln-ai-adapter"
    assert result["id"] is not None


@pytest.mark.asyncio
async def test_create_task_run_with_fail_rating(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task

        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs",
            json={
                "input": "Failing test input",
                "output": "Failing test output",
                "tags": ["golden_tag"],
                "rating": {
                    "type": "five_star",
                    "requirement_ratings": {
                        "named::desired_behaviour": {
                            "type": "pass_fail",
                            "value": 0.0,
                        }
                    },
                },
                "model_name": "copilot",
                "model_provider": "kiln",
                "adapter_name": "kiln-ai-adapter",
            },
        )

    assert response.status_code == 200
    result = response.json()
    assert (
        result["output"]["rating"]["requirement_ratings"]["named::desired_behaviour"][
            "value"
        ]
        == 0.0
    )


@pytest.mark.asyncio
async def test_create_task_run_minimal(client, task_run_setup):
    """Test creating a TaskRun with only required fields."""
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task

        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs",
            json={
                "input": "Minimal input",
                "output": "Minimal output",
                "model_name": "copilot",
                "model_provider": "kiln",
                "adapter_name": "kiln-ai-adapter",
            },
        )

    assert response.status_code == 200
    result = response.json()
    assert result["input"] == "Minimal input"
    assert result["output"]["output"] == "Minimal output"
    assert result["tags"] == []
    assert result["output"]["source"]["type"] == "synthetic"
    assert result["output"]["source"]["properties"]["model_name"] == "copilot"


@pytest.mark.asyncio
async def test_delete_run(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Verify the run file exists before deletion
    path = task_run.path
    assert path.exists()
    assert path.is_file()
    assert path.parent.exists()

    with patch("kiln_server.run_api.task_and_run_from_id") as mock_resolve:
        mock_resolve.return_value = (task, task_run)
        response = client.delete(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{task_run.id}"
        )

    assert response.status_code == 200
    # Verify the file was actually deleted
    assert not path.exists()
    assert not path.parent.exists()
    # Don't delete the task directory
    assert path.parent.parent.exists()


@pytest.mark.asyncio
async def test_delete_run_not_found(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    with patch("kiln_server.run_api.task_from_id") as mock_project_from_id:
        mock_project_from_id.return_value = task

        response = client.delete(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/non_existent_run_id"
        )

    assert response.status_code == 404
    assert response.json()["message"].startswith(
        "Run not found. ID: non_existent_run_id."
    )


@pytest.mark.asyncio
async def test_update_run_clear_repair_fields(client, task_run_setup):
    task = task_run_setup["task"]

    run = TaskRun(
        parent=task,
        input="Test input",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Jane Doe"}
        ),
        output=TaskOutput(
            output="Test output",
            source=DataSource(
                type=DataSourceType.human, properties={"created_by": "Jane Doe"}
            ),
        ),
        repair_instructions="Fix this output",
        repaired_output=TaskOutput(
            output="Fixed output",
            source=DataSource(
                type=DataSourceType.human, properties={"created_by": "Jane Doe"}
            ),
        ),
    )

    run.save_to_file()
    assert run.repair_instructions is not None
    assert run.repaired_output is not None

    # Patch to clear repair fields
    patch_data = {"output": {"repair_instruction": None, "repaired_output": None}}

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task

        response = client.patch(
            f"/api/projects/project1-id/tasks/{task.id}/runs/{run.id}",
            json=patch_data,
        )

        assert response.status_code == 200
        result = response.json()

        # Verify repair fields are removed but other fields remain
        assert "repair_instruction" not in result["output"]
        assert "repaired_output" not in result["output"]
        assert result["output"]["output"] == "Test output"
        assert result["input"] == "Test input"


def test_run_summary_format_preview():
    assert RunSummary.format_preview(None) is None
    assert RunSummary.format_preview("short text") == "short text"
    assert RunSummary.format_preview("a" * 100) == "a" * 100
    assert RunSummary.format_preview("a" * 101) == "a" * 100 + "…"


def test_run_summary_repair_status_display_name():
    run = MagicMock()
    run.repair_instructions = None
    run.output = MagicMock()
    run.output.rating = None
    run.output_preview = "Some output"
    assert RunSummary.repair_status_display_name(run) == "NA"

    run.output.rating = TaskOutputRating(value=5.0, type=TaskOutputRatingType.five_star)
    assert RunSummary.repair_status_display_name(run) == "No repair needed"

    run.output.rating = TaskOutputRating(value=3.0, type=TaskOutputRatingType.custom)
    assert RunSummary.repair_status_display_name(run) == "Unknown"

    run.output.rating = TaskOutputRating(value=3.0, type=TaskOutputRatingType.five_star)
    assert RunSummary.repair_status_display_name(run) == "Repair needed"

    run.output_preview = None
    assert RunSummary.repair_status_display_name(run) == "No output"

    run.output = None
    assert RunSummary.repair_status_display_name(run) == "No output"


def test_run_summary_reads_no_large_fields(
    task_run_setup, model_cache_enabled, evict_large_values, large_field_restores
):
    task = task_run_setup["task"]
    runs = [
        task_run_setup["task_run"],
        _make_task_run(task, input_text="i" * 150, output_text=""),
    ]
    cached = [TaskRun.load_from_file(run.path, readonly=True) for run in runs]
    evict_large_values()

    assert [RunSummary.from_run(run) for run in cached] == [
        RunSummary.from_run(run) for run in runs
    ]
    assert RunSummary.from_run(cached[1]).input_preview == "i" * 100 + "…"
    assert RunSummary.from_run(cached[1]).repair_state == "NA"
    large_field_restores.assert_not_called()


def test_run_summary_from_run(task_run_setup):
    run = task_run_setup["task_run"]
    summary = RunSummary.from_run(run)
    assert summary.id == run.id
    assert summary.input_preview == RunSummary.format_preview(run.input)
    assert summary.output_preview == RunSummary.format_preview(run.output.output)
    assert summary.repair_state == RunSummary.repair_status_display_name(run)
    assert summary.model_name == run.output.source.properties.get("model_name")
    assert summary.input_source == run.input_source.type


@pytest.mark.asyncio
async def test_get_runs_summaries_success(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task = MagicMock()
        mock_task.runs.return_value = [task_run]
        mock_task_from_id.return_value = mock_task

        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs_summaries"
        )

    assert response.status_code == 200
    result = response.json()
    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["id"] == task_run.id
    assert result[0]["input_preview"] == RunSummary.format_preview(task_run.input)
    assert result[0]["output_preview"] == RunSummary.format_preview(
        task_run.output.output
    )
    assert result[0]["repair_state"] == RunSummary.repair_status_display_name(task_run)
    assert result[0]["model_name"] == task_run.output.source.properties.get(
        "model_name"
    )
    assert result[0]["input_source"] == task_run.input_source.type


@pytest.mark.asyncio
async def test_get_runs_summaries_returns_only_leaf_runs(
    client, task_run_setup_multiturn
):
    """The endpoint must hide intermediate (non-leaf) runs in multiturn chains.

    Setup: starting from the fixture's lone task_run (no parent), build a
    linear chain task_run -> mid -> leaf and a sibling branch task_run -> sib.
    Expected: only `leaf` and `sib` come back; task_run and mid are filtered
    out because they are parents of other runs.
    """
    project = task_run_setup_multiturn["project"]
    task = task_run_setup_multiturn["task"]
    root = task_run_setup_multiturn["task_run"]

    def _make_child(parent_run: TaskRun) -> TaskRun:
        run = TaskRun(
            parent=task,
            parent_task_run_id=parent_run.id,
            input="continuation",
            input_source=DataSource(
                type=DataSourceType.human, properties={"created_by": "Test User"}
            ),
            output=TaskOutput(
                output="continuation output",
                source=DataSource(
                    type=DataSourceType.synthetic,
                    properties={
                        "model_name": "gpt_4o",
                        "model_provider": "ollama",
                        "adapter_name": "kiln_langchain_adapter",
                        "prompt_id": "simple_prompt_builder",
                    },
                ),
            ),
        )
        run.save_to_file()
        return run

    mid = _make_child(root)
    leaf = _make_child(mid)
    sib = _make_child(root)

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs_summaries"
        )

    assert response.status_code == 200
    returned_ids = {entry["id"] for entry in response.json()}
    assert returned_ids == {leaf.id, sib.id}
    assert root.id not in returned_ids, "root must be filtered (has children)"
    assert mid.id not in returned_ids, "mid must be filtered (has children)"


@pytest.mark.asyncio
async def test_get_runs_summaries_task_not_found(client):
    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.side_effect = HTTPException(
            status_code=404, detail="Task not found"
        )
        response = client.get(
            "/api/projects/project1-id/tasks/non_existent_task_id/runs_summaries"
        )

    assert response.status_code == 404
    assert response.json()["message"] == "Task not found"


@pytest.mark.parametrize("endpoint", ["runs_summaries", "tags"])
def test_run_scans_read_off_the_event_loop(client, task_run_setup, endpoint):
    """The task is loaded and scanned in a worker thread, where no event loop is
    running, so a slow first read doesn't stall other requests."""
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    on_loop: list[bool] = []

    def fake_task_from_id(_project_id, _task_id):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return task

    with patch("kiln_server.run_api.task_from_id", side_effect=fake_task_from_id):
        response = client.get(f"/api/projects/{project.id}/tasks/{task.id}/{endpoint}")

    assert response.status_code == 200, response.text
    assert on_loop == [False]


def test_get_runs_summaries_reads_again_after_a_torn_read(
    client, task_run_setup, monkeypatch
):
    monkeypatch.setattr("kiln_ai.utils.torn_read.TORN_READ_RETRY_DELAY_SECONDS", 0)
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]
    torn_reads_left = [1]

    def task_from_id_torn_once(_project_id, _task_id):
        if torn_reads_left[0] > 0:
            torn_reads_left[0] -= 1
            raise json.JSONDecodeError("Expecting value", "", 0)
        return task

    with patch("kiln_server.run_api.task_from_id", side_effect=task_from_id_torn_once):
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs_summaries"
        )

    assert response.status_code == 200, response.text
    assert [summary["id"] for summary in response.json()] == [task_run.id]
    assert torn_reads_left == [0]


def _make_child_run(task, parent_run: TaskRun, **overrides) -> TaskRun:
    run = TaskRun(
        parent=task,
        parent_task_run_id=parent_run.id,
        input=overrides.get("input", "continuation"),
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Test User"}
        ),
        output=TaskOutput(
            output=overrides.get("output", "continuation output"),
            source=DataSource(
                type=DataSourceType.synthetic,
                properties={
                    "model_name": "gpt_4o",
                    "model_provider": "ollama",
                    "adapter_name": "kiln_langchain_adapter",
                    "prompt_id": "simple_prompt_builder",
                },
            ),
        ),
        tags=overrides.get("tags", []),
    )
    run.save_to_file()
    return run


@pytest.mark.asyncio
async def test_get_runs_returns_only_leaf_runs(client, task_run_setup_multiturn):
    """GET /runs must hide intermediate runs for multiturn chains.

    Mirrors test_get_runs_summaries_returns_only_leaf_runs against the
    full-TaskRun endpoint (not the summaries view).
    """
    project = task_run_setup_multiturn["project"]
    task = task_run_setup_multiturn["task"]
    root = task_run_setup_multiturn["task_run"]

    mid = _make_child_run(task, root)
    leaf = _make_child_run(task, mid)
    sib = _make_child_run(task, root)

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(f"/api/projects/{project.id}/tasks/{task.id}/runs")

    assert response.status_code == 200
    returned_ids = {entry["id"] for entry in response.json()}
    assert returned_ids == {leaf.id, sib.id}
    assert root.id not in returned_ids, "root must be filtered (has children)"
    assert mid.id not in returned_ids, "mid must be filtered (has children)"


@pytest.mark.asyncio
async def test_get_tags_counts_only_leaf_runs(client, task_run_setup_multiturn):
    """GET /tags must not count tags attached to intermediate (non-leaf) runs.

    Setup: root has tag "intermediate" (will be hidden); mid has tag
    "intermediate" (also hidden); leaf has tags "shared" + "leaf_only"; sib
    has tag "shared".
    Expected: only "shared" (count 2) and "leaf_only" (count 1) are returned;
    "intermediate" is absent.
    """
    project = task_run_setup_multiturn["project"]
    task = task_run_setup_multiturn["task"]
    root = task_run_setup_multiturn["task_run"]

    # Tag the root in-place and re-save so the on-disk file reflects the tag.
    root.tags = ["intermediate"]
    root.save_to_file()

    mid = _make_child_run(task, root, tags=["intermediate"])
    _leaf = _make_child_run(task, mid, tags=["shared", "leaf_only"])
    _sib = _make_child_run(task, root, tags=["shared"])

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(f"/api/projects/{project.id}/tasks/{task.id}/tags")

    assert response.status_code == 200
    counts = response.json()
    assert counts == {"shared": 2, "leaf_only": 1}
    assert "intermediate" not in counts, (
        "tags on intermediate (filtered) runs must not appear in the counts"
    )


@pytest.mark.asyncio
async def test_delete_multiple_runs_success(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Create a second run
    second_run = TaskRun(
        parent=task,
        input="Test input 2",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Test User"}
        ),
        output=TaskOutput(
            output="Test output 2",
            source=DataSource(
                type=DataSourceType.human,
                properties={"created_by": "Test User"},
            ),
        ),
    )
    second_run.save_to_file()

    run_ids = [task_run.id, second_run.id]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/delete", json=run_ids
        )

    assert response.status_code == 200
    assert response.json() == {"success": True}
    # Verify files were deleted
    assert not task_run.path.exists()
    assert not second_run.path.exists()


@pytest.mark.asyncio
async def test_delete_multiple_runs_partial_failure(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Include one valid and one invalid run ID
    run_ids = [task_run.id, "non_existent_run_id"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/delete", json=run_ids
        )

    assert response.status_code == 500
    result = response.json()
    assert "failed_runs" in result["message"]
    assert "non_existent_run_id" in result["message"]["failed_runs"]
    assert "Run not found" in result["message"]["error"]


@pytest.mark.asyncio
async def test_delete_multiple_runs_task_not_found(client):
    run_ids = ["run1", "run2"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.side_effect = HTTPException(
            status_code=404, detail="Task not found"
        )
        response = client.post(
            "/api/projects/project1-id/tasks/non_existent_task_id/runs/delete",
            json=run_ids,
        )

    assert response.status_code == 404
    assert response.json()["message"] == "Task not found"


@pytest.mark.asyncio
async def test_delete_multiple_runs_with_exception(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    run_ids = [task_run.id]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        # Simulate an unexpected error during deletion
        with patch.object(TaskRun, "delete") as mock_delete:
            mock_delete.side_effect = Exception("Unexpected error")
            response = client.post(
                f"/api/projects/{project.id}/tasks/{task.id}/runs/delete", json=run_ids
            )

    assert response.status_code == 500
    result = response.json()
    assert "failed_runs" in result["message"]
    assert task_run.id in result["message"]["failed_runs"]
    assert "Unexpected error" in result["message"]["error"]


def project_id_of(task: Task) -> str:
    parent = task.parent_project()
    assert parent is not None and parent.id is not None
    return parent.id


class TestEvalTraceProtection:
    """A run generated by an eval is the record an eval's scores were computed over.

    Deleting it would leave the score pointing at nothing, so it is refused - and the
    flag that marks it is refused as a client-settable field, since setting it on an
    ordinary run would make that run undeletable through this same guard.
    """

    def _eval_trace(self, task: Task) -> TaskRun:
        run = TaskRun(
            parent=task,
            input="Eval input",
            input_source=DataSource(
                type=DataSourceType.synthetic,
                properties={
                    "model_name": "gpt_4o",
                    "model_provider": "ollama",
                    "adapter_name": "kiln_langchain_adapter",
                },
            ),
            output=TaskOutput(output="Eval output"),
            eval_source=EvalItemSource(
                source_type="eval_input", source_id="500000000001"
            ),
        )
        run.save_to_file()
        return run

    def test_deleting_an_eval_generated_run_is_refused(self, client, task_run_setup):
        project = task_run_setup["project"]
        task = task_run_setup["task"]
        trace = self._eval_trace(task)

        with patch("kiln_server.run_api.task_and_run_from_id") as mock_resolve:
            mock_resolve.return_value = (task, trace)
            response = client.delete(
                f"/api/projects/{project.id}/tasks/{task.id}/runs/{trace.id}"
            )

        assert response.status_code == 409
        assert "needed for an eval" in response.json()["message"]
        assert trace.path.exists()

    def test_deleting_an_ordinary_run_still_works(self, client, task_run_setup):
        project = task_run_setup["project"]
        task = task_run_setup["task"]
        task_run = task_run_setup["task_run"]
        path = task_run.path

        with patch("kiln_server.run_api.task_and_run_from_id") as mock_resolve:
            mock_resolve.return_value = (task, task_run)
            response = client.delete(
                f"/api/projects/{project.id}/tasks/{task.id}/runs/{task_run.id}"
            )

        assert response.status_code == 200
        assert not path.exists()

    def test_bulk_delete_reports_eval_runs_and_deletes_the_rest(
        self, client, task_run_setup
    ):
        """A partially deleted selection has to say why, or the missing deletes read as
        a bug."""
        project = task_run_setup["project"]
        task = task_run_setup["task"]
        task_run = task_run_setup["task_run"]
        trace = self._eval_trace(task)

        with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
            mock_task_from_id.return_value = task
            response = client.post(
                f"/api/projects/{project.id}/tasks/{task.id}/runs/delete",
                json=[task_run.id, trace.id],
            )

        assert response.status_code == 500
        result = response.json()["message"]
        assert result["failed_runs"] == [trace.id]
        assert "needed for an eval" in result["error"]
        assert not task_run.path.exists()
        assert trace.path.exists()

    def test_bulk_delete_reports_every_distinct_failure_reason(
        self, client, task_run_setup
    ):
        """Two protected runs and a missing one must not collapse to whichever the loop
        saw last - "Run not found" about a run that is on disk is actively misleading."""
        project = task_run_setup["project"]
        task = task_run_setup["task"]
        trace = self._eval_trace(task)

        with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
            mock_task_from_id.return_value = task
            response = client.post(
                f"/api/projects/{project.id}/tasks/{task.id}/runs/delete",
                json=[trace.id, "non_existent_run_id"],
            )

        assert response.status_code == 500
        error = response.json()["message"]["error"]
        assert "needed for an eval" in error
        assert "Run not found" in error

    def test_patching_eval_source_onto_a_run_is_refused(self, client, task_run_setup):
        """No task_from_id patch: the guard has to refuse before the run is even loaded,
        which is also what makes it uniform across every future caller."""
        task = task_run_setup["task"]
        task_run = task_run_setup["task_run"]

        response = client.patch(
            f"/api/projects/{project_id_of(task)}/tasks/{task.id}/runs/{task_run.id}",
            json={
                "eval_source": {
                    "source_type": "eval_input",
                    "source_id": "500000000001",
                }
            },
        )

        assert response.status_code == 400
        assert "eval_source cannot be set by client" in response.json()["message"]
        assert TaskRun.load_from_file(task_run.path).eval_source is None

    def test_patching_eval_source_to_null_is_refused_too(self, client, task_run_setup):
        """Clearing is the half that matters: deep_update treats null as a delete, so
        allowing it would be a way out of the delete guard."""
        task = task_run_setup["task"]
        trace = self._eval_trace(task)

        response = client.patch(
            f"/api/projects/{project_id_of(task)}/tasks/{task.id}/runs/{trace.id}",
            json={"eval_source": None},
        )

        assert response.status_code == 400
        assert TaskRun.load_from_file(trace.path).eval_source is not None

    def test_patching_an_unrelated_field_on_an_eval_trace_still_works(
        self, client, task_run_setup
    ):
        """The rejection is about the field, not about the run."""
        task = task_run_setup["task"]
        trace = self._eval_trace(task)

        with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
            mock_task_from_id.return_value = task
            response = client.patch(
                f"/api/projects/{project_id_of(task)}/tasks/{task.id}/runs/{trace.id}",
                json={"tags": ["reviewed"]},
            )

        assert response.status_code == 200
        assert response.json()["tags"] == ["reviewed"]
        assert TaskRun.load_from_file(trace.path).eval_source is not None


@pytest.mark.asyncio
async def test_edit_tags_add_and_remove(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Initial tags
    task_run.tags = ["tag1", "tag2", "tag3"]
    task_run.save_to_file()

    run_ids = [task_run.id]
    add_tags = ["new_tag1", "new_tag2"]
    remove_tags = ["tag1", "tag3"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": add_tags, "remove_tags": remove_tags},
        )

    assert response.status_code == 200
    assert response.json() == {"success": True}

    # Verify tags were both added and removed correctly
    updated_run = TaskRun.from_id_and_parent_path(task_run.id, task.path)
    assert set(updated_run.tags) == {"tag2", "new_tag1", "new_tag2"}


@pytest.mark.asyncio
async def test_add_tags_success(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Initial tags
    task_run.tags = ["existing_tag"]
    task_run.save_to_file()

    run_ids = [task_run.id]
    new_tags = ["new_tag1", "new_tag2"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": new_tags, "remove_tags": []},
        )

    assert response.status_code == 200
    assert response.json() == {"success": True}

    # Verify tags were added
    updated_run = TaskRun.from_id_and_parent_path(task_run.id, task.path)
    assert set(updated_run.tags) == {"existing_tag", "new_tag1", "new_tag2"}


@pytest.mark.asyncio
async def test_add_tags_duplicate_tags(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Initial tags
    task_run.tags = ["existing_tag"]
    task_run.save_to_file()

    run_ids = [task_run.id]
    new_tags = ["existing_tag", "new_tag"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": new_tags},
        )

    assert response.status_code == 200
    assert response.json() == {"success": True}

    # Verify no duplicate tags were added
    updated_run = TaskRun.from_id_and_parent_path(task_run.id, task.path)
    assert set(updated_run.tags) == {"existing_tag", "new_tag"}


@pytest.mark.asyncio
async def test_add_tags_run_not_found(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    run_ids = ["non_existent_run_id"]
    new_tags = ["new_tag"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": new_tags},
        )

    assert response.status_code == 500
    result = response.json()
    assert "failed_runs" in result["message"]
    assert "non_existent_run_id" in result["message"]["failed_runs"]
    assert result["message"]["error"] == "Runs not found"


@pytest.mark.asyncio
async def test_add_tags_task_not_found(client):
    run_ids = ["run1"]
    new_tags = ["new_tag"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.side_effect = HTTPException(
            status_code=404, detail="Task not found"
        )
        response = client.post(
            "/api/projects/project1-id/tasks/non_existent_task_id/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": new_tags},
        )

    assert response.status_code == 404
    assert response.json()["message"] == "Task not found"


@pytest.mark.asyncio
async def test_add_tags_multiple_runs(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Create a second run
    second_run = TaskRun(
        parent=task,
        input="Test input 2",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Test User"}
        ),
        output=TaskOutput(
            output="Test output 2",
            source=DataSource(
                type=DataSourceType.human,
                properties={"created_by": "Test User"},
            ),
        ),
    )
    second_run.save_to_file()

    run_ids = [task_run.id, second_run.id]
    new_tags = ["new_tag"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": new_tags},
        )

    assert response.status_code == 200
    assert response.json() == {"success": True}

    # Verify tags were added to both runs
    for run_id in run_ids:
        updated_run = TaskRun.from_id_and_parent_path(run_id, task.path)
        assert "new_tag" in updated_run.tags


@pytest.mark.asyncio
async def test_remove_tags_success(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Initial tags
    task_run.tags = ["tag1", "tag2", "tag3"]
    task_run.save_to_file()

    run_ids = [task_run.id]
    tags_to_remove = ["tag1", "tag3"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": [], "remove_tags": tags_to_remove},
        )

    assert response.status_code == 200
    assert response.json() == {"success": True}

    # Verify tags were removed
    updated_run = TaskRun.from_id_and_parent_path(task_run.id, task.path)
    assert set(updated_run.tags) == {"tag2"}


@pytest.mark.asyncio
async def test_remove_tags_nonexistent_tags(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Initial tags
    task_run.tags = ["tag1", "tag2"]
    task_run.save_to_file()

    run_ids = [task_run.id]
    tags_to_remove = ["tag3", "tag4"]  # Tags that don't exist

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": [], "remove_tags": tags_to_remove},
        )

    assert response.status_code == 200
    assert response.json() == {"success": True}

    # Verify original tags remain unchanged
    updated_run = TaskRun.from_id_and_parent_path(task_run.id, task.path)
    assert set(updated_run.tags) == {"tag1", "tag2"}


@pytest.mark.asyncio
async def test_remove_tags_run_not_found(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    run_ids = ["non_existent_run_id"]
    tags_to_remove = ["tag1"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": [], "remove_tags": tags_to_remove},
        )

    assert response.status_code == 500
    result = response.json()
    assert "failed_runs" in result["message"]
    assert "non_existent_run_id" in result["message"]["failed_runs"]
    assert result["message"]["error"] == "Runs not found"


@pytest.mark.asyncio
async def test_remove_tags_task_not_found(client):
    run_ids = ["run1"]
    tags_to_remove = ["tag1"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.side_effect = HTTPException(
            status_code=404, detail="Task not found"
        )
        response = client.post(
            "/api/projects/project1-id/tasks/non_existent_task_id/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": [], "remove_tags": tags_to_remove},
        )

    assert response.status_code == 404
    assert response.json()["message"] == "Task not found"


@pytest.mark.asyncio
async def test_remove_tags_multiple_runs(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Create a second run
    second_run = TaskRun(
        parent=task,
        input="Test input 2",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Test User"}
        ),
        output=TaskOutput(
            output="Test output 2",
            source=DataSource(
                type=DataSourceType.human,
                properties={"created_by": "Test User"},
            ),
        ),
    )
    second_run.save_to_file()

    # Set initial tags for both runs
    task_run.tags = ["tag1", "tag2"]
    second_run.tags = ["tag1", "tag3"]
    task_run.save_to_file()
    second_run.save_to_file()

    run_ids = [task_run.id, second_run.id]
    tags_to_remove = ["tag1"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": [], "remove_tags": tags_to_remove},
        )

    assert response.status_code == 200
    assert response.json() == {"success": True}

    # Verify tags were removed from both runs
    updated_run1 = TaskRun.from_id_and_parent_path(task_run.id, task.path)
    updated_run2 = TaskRun.from_id_and_parent_path(second_run.id, task.path)
    assert set(updated_run1.tags) == {"tag2"}
    assert set(updated_run2.tags) == {"tag3"}


def test_model_provider_from_string():
    assert model_provider_from_string("openai") == ModelProviderName.openai
    assert model_provider_from_string("ollama") == ModelProviderName.ollama

    with pytest.raises(ValueError, match="Unsupported provider: unknown"):
        model_provider_from_string("unknown")


@pytest.mark.asyncio
async def test_run_task_invalid_temperature_values(client, task_run_setup):
    """Test that invalid temperature values return 422 errors."""
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task

        # Test temperature below 0
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run",
            json={
                "run_config_properties": {
                    "model_name": "gpt-4o",
                    "model_provider_name": "openai",
                    "prompt_id": "simple_prompt_builder",
                    "temperature": -0.1,
                    "structured_output_mode": "json_schema",
                },
                "plaintext_input": "Test input",
            },
        )
        assert response.status_code == 422
        error_detail = response.json()["message"]
        assert "temperature must be between 0 and 2" in str(error_detail)

        # Test temperature above 2
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run",
            json={
                "run_config_properties": {
                    "model_name": "gpt-4o",
                    "model_provider_name": "openai",
                    "prompt_id": "simple_prompt_builder",
                    "temperature": 2.1,
                    "structured_output_mode": "json_schema",
                },
                "plaintext_input": "Test input",
            },
        )
        assert response.status_code == 422
        error_detail = response.json()["message"]
        assert "temperature must be between 0 and 2" in str(error_detail)


@pytest.mark.asyncio
async def test_run_task_invalid_top_p_values(client, task_run_setup):
    """Test that invalid top_p values return 422 errors."""
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task

        # Test top_p below 0
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run",
            json={
                "run_config_properties": {
                    "model_name": "gpt-4o",
                    "model_provider_name": "openai",
                    "prompt_id": "simple_prompt_builder",
                    "top_p": -0.1,
                    "structured_output_mode": "json_schema",
                },
                "plaintext_input": "Test input",
            },
        )
        assert response.status_code == 422
        error_detail = response.json()["message"]
        assert "top_p must be between 0 and 1" in str(error_detail)

        # Test top_p above 1
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run",
            json={
                "run_config_properties": {
                    "model_name": "gpt-4o",
                    "model_provider_name": "openai",
                    "prompt_id": "simple_prompt_builder",
                    "top_p": 1.1,
                    "structured_output_mode": "json_schema",
                },
                "plaintext_input": "Test input",
            },
        )
        assert response.status_code == 422
        error_detail = response.json()["message"]
        assert "top_p must be between 0 and 1" in str(error_detail)


@pytest.mark.asyncio
async def test_run_task_valid_boundary_values(client, task_run_setup):
    """Test that valid boundary values for temperature and top_p work correctly."""
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch.object(LiteLlmAdapter, "invoke", new_callable=AsyncMock) as mock_invoke,
        patch("kiln_ai.utils.config.Config.shared") as MockConfig,
    ):
        mock_task_from_id.return_value = task
        mock_invoke.return_value = task_run

        # Mock the Config class
        mock_config_instance = MockConfig.return_value
        mock_config_instance.open_ai_api_key = "test_key"

        # Test valid boundary values - temperature = 0, top_p = 0
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run",
            json={
                "run_config_properties": {
                    "model_name": "gpt-4o",
                    "model_provider_name": "openai",
                    "prompt_id": "simple_prompt_builder",
                    "temperature": 0.0,
                    "top_p": 0.0,
                    "structured_output_mode": "json_schema",
                },
                "plaintext_input": "Test input",
            },
        )
        assert response.status_code == 200

        # Test valid boundary values - temperature = 2, top_p = 1
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run",
            json={
                "run_config_properties": {
                    "model_name": "gpt-4o",
                    "model_provider_name": "openai",
                    "prompt_id": "simple_prompt_builder",
                    "temperature": 2.0,
                    "top_p": 1.0,
                    "structured_output_mode": "json_schema",
                },
                "plaintext_input": "Test input",
            },
        )
        assert response.status_code == 200


@pytest.mark.parametrize(
    "input_str,expected",
    [
        (None, None),  # None input returns None
        ("", None),  # Empty string returns None
        ('{"train": 0.8, "test": 0.2}', {"train": 0.8, "test": 0.2}),  # Valid JSON dict
        ('{"train": 0.8}', {"train": 0.8}),  # Single key-value pair
        ('{"train": 1.0, "test": 0.0}', {"train": 1.0, "test": 0.0}),  # Boundary values
        (
            '{"train": 0.75, "test": 0.25}',
            {"train": 0.75, "test": 0.25},
        ),  # Decimal values
        ('{"train": 1, "test": 0}', {"train": 1, "test": 0}),  # Integer values
    ],
)
def test_parse_splits_valid(input_str, expected):
    assert parse_splits(input_str) == expected


@pytest.mark.parametrize(
    "input_str,expected_error",
    [
        # Invalid JSON
        (
            "{invalid json}",
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # JSON array instead of dict
        (
            "[1, 2, 3]",
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # JSON string instead of dict
        (
            '"not a dict"',
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # Non-string keys
        (
            '{"train": 0.8, 123: 0.2}',
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # Non-numeric values
        (
            '{"train": "0.8", "test": "0.2"}',
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # Values out of range (> 1)
        (
            '{"train": 1.2, "test": 0.2}',
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # Values out of range (< 0)
        (
            '{"train": -0.2, "test": 0.2}',
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # Mixed valid/invalid values
        (
            '{"train": 0.8, "test": 1.5}',
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # Boolean values
        (
            '{"train": true, "test": false}',
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
        # Null values
        (
            '{"train": null, "test": 0.5}',
            "Invalid splits format. Must be a valid JSON object with string keys and float values.",
        ),
    ],
)
def test_parse_splits_invalid(input_str, expected_error):
    with pytest.raises(HTTPException) as exc_info:
        parse_splits(input_str)
    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == expected_error


@pytest.mark.asyncio
async def test_get_tags_success(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    # Set tags on the existing run
    task_run.tags = ["tag1", "tag2", "tag3"]
    task_run.save_to_file()

    # Create a second run with overlapping tags
    second_run = TaskRun(
        parent=task,
        input="Test input 2",
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Test User"}
        ),
        output=TaskOutput(
            output="Test output 2",
            source=DataSource(
                type=DataSourceType.human,
                properties={"created_by": "Test User"},
            ),
        ),
        tags=["tag2", "tag3", "tag4"],
    )
    second_run.save_to_file()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task = MagicMock()
        mock_task.runs.return_value = [task_run, second_run]
        mock_task_from_id.return_value = mock_task

        response = client.get(f"/api/projects/{project.id}/tasks/{task.id}/tags")

    assert response.status_code == 200
    result = response.json()

    # Verify tag counts: tag1(1), tag2(2), tag3(2), tag4(1)
    expected_counts = {"tag1": 1, "tag2": 2, "tag3": 2, "tag4": 1}
    assert result == expected_counts


def create_multiple_task_runs(task: Task, count: int) -> list[TaskRun]:
    """Helper function to create multiple TaskRuns for benchmarking."""
    runs = []
    for i in range(count):
        run = TaskRun(
            parent=task,
            input=f"Test input {i}",
            input_source=DataSource(
                type=DataSourceType.human, properties={"created_by": "Test User"}
            ),
            output=TaskOutput(
                output=f"Test output {i}",
                source=DataSource(
                    type=DataSourceType.synthetic,
                    properties={
                        "model_name": "gpt_4o",
                        "model_provider": "ollama",
                        "adapter_name": "kiln_langchain_adapter",
                        "prompt_id": "simple_prompt_builder",
                    },
                ),
            ),
        )
        run.save_to_file()
        runs.append(run)
    return runs


# Not actually paid, but we want the "must be run manually" feature of the paid marker as this is very slow
@pytest.mark.paid
@pytest.mark.parametrize("run_count", [100, 1000, 10000, 50000])
async def test_benchmark_tag_runs(client, task_run_setup, run_count):
    """Benchmark test for tagging TaskRuns with different counts."""
    project = task_run_setup["project"]
    task = task_run_setup["task"]

    # Create TaskRuns
    runs = create_multiple_task_runs(task, run_count)
    run_ids = [run.id for run in runs]

    # Benchmark the tagging operation
    start_time = time.perf_counter()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/edit_tags",
            json={"run_ids": run_ids, "add_tags": ["benchmark_tag"], "remove_tags": []},
        )

    end_time = time.perf_counter()
    duration = end_time - start_time

    assert response.status_code == 200
    assert response.json() == {"success": True}

    # Calculate performance statistics
    runs_per_second = run_count / duration if duration > 0 else 0
    avg_time_per_run = duration / run_count if run_count > 0 else 0

    logger = logging.getLogger(__name__)
    logger.info(f"Tagging {run_count} runs took: {duration:.3f} seconds")
    logger.info(
        f"Performance: {runs_per_second:.1f} runs/second, {avg_time_per_run * 1000:.2f}ms per run"
    )


def _adapter_sanity_check_output_path() -> Path:
    return Path(__file__).resolve().parent / "adapter_sanity_check.txt"


def _append_to_sanity_check(content: str, output_path: Path) -> None:
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(content)
        f.write("\n")


@pytest.fixture
def adapter_sanity_check_setup(tmp_path):
    """Setup for paid adapter sanity check tests - real project/task, no adapter mocking."""
    # if project at the path does not exist, create it, otherwise reuse
    project_path = (
        Path("/Users/leonardmarcq/Downloads/")
        / "adapter_sanity_project"
        / "project.kiln"
    )
    if not project_path.exists():
        project_path.parent.mkdir()

        project = Project(name="Adapter Sanity Project", path=str(project_path))
        project.save_to_file()

        task = Task(
            name="Adapter Sanity Task",
            instruction="You are a helpful assistant. Respond concisely.",
            description="Task for adapter sanity checking",
            parent=project,
        )
        task.save_to_file()

    else:
        project = Project.load_from_file(project_path)
        task = next(
            (
                t
                for t in project.tasks(readonly=True)
                if t.name == "Adapter Sanity Task"
            ),
            None,
        )
        if task is None:
            raise ValueError("Task not found")

    config = Config.shared()
    original_projects = list(config.projects) if config.projects else []
    config._settings["projects"] = [*original_projects, str(project.path)]

    yield {"project": project, "task": task}

    config._settings["projects"] = original_projects


@pytest.fixture
def adapter_sanity_check_math_tools_setup(tmp_path):
    """Setup for paid math tools test - task with instructions to use add, multiply, etc."""
    project_path = tmp_path / "adapter_sanity_math_project" / "project.kiln"
    project_path.parent.mkdir()

    project = Project(name="Adapter Sanity Math Project", path=str(project_path))
    project.save_to_file()

    task = Task(
        name="Math Tools Task",
        instruction="You are an assistant that performs math using the provided tools. You MUST use the add, subtract, multiply, and divide tools for any arithmetic. For example, for 2+2 you must call the add tool with a=2 and b=2. End your response with the final answer in square brackets, e.g. [4].",
        description="Task for testing Kiln built-in math tools",
        parent=project,
    )
    task.save_to_file()

    config = Config.shared()
    original_projects = list(config.projects) if config.projects else []
    config._settings["projects"] = [*original_projects, str(project.path)]

    yield {"project": project, "task": task}

    config._settings["projects"] = original_projects


def _assert_math_tools_response(res: dict, expected_in_output: str) -> None:
    """Assert response has correct output, trace with tool calls, and output matches latest message."""
    assert res["id"] is not None

    output = res.get("output", {}).get("output", "")
    assert output is not None
    assert expected_in_output in output

    trace = res.get("trace") or []
    assistant_with_tool_calls = [
        m for m in trace if m.get("role") == "assistant" and m.get("tool_calls")
    ]
    assert len(assistant_with_tool_calls) >= 1

    tool_messages = [m for m in trace if m.get("role") == "tool"]
    assert len(tool_messages) >= 1

    last_assistant = next(
        (m for m in reversed(trace) if m.get("role") == "assistant"), None
    )
    assert last_assistant is not None
    last_content = last_assistant.get("content") or ""
    assert expected_in_output in last_content

    intermediate_outputs = res.get("intermediate_outputs") or {}
    if intermediate_outputs:
        for key, value in intermediate_outputs.items():
            assert isinstance(value, str)


@pytest.mark.paid
@pytest.mark.asyncio
async def test_run_task_adapter_sanity_math_tools(
    client, adapter_sanity_check_math_tools_setup
):
    """Multiple runs with built-in Kiln math tools. Test that tools work across independent runs."""
    if not os.environ.get("OPENROUTER_API_KEY"):
        pytest.skip("OPENROUTER_API_KEY required for this test")

    project = adapter_sanity_check_math_tools_setup["project"]
    task = adapter_sanity_check_math_tools_setup["task"]

    run_config = {
        "model_name": "gpt_5_nano",
        "model_provider_name": "openrouter",
        "prompt_id": "simple_prompt_builder",
        "structured_output_mode": "json_schema",
        "tools_config": {
            "tools": [
                KilnBuiltInToolId.ADD_NUMBERS.value,
                KilnBuiltInToolId.SUBTRACT_NUMBERS.value,
                KilnBuiltInToolId.MULTIPLY_NUMBERS.value,
                KilnBuiltInToolId.DIVIDE_NUMBERS.value,
            ]
        },
    }

    response1 = client.post(
        f"/api/projects/{project.id}/tasks/{task.id}/run",
        json={
            "run_config_properties": run_config,
            "plaintext_input": "What is 2 + 2? Use the tools to calculate.",
        },
    )
    assert response1.status_code == 200
    res1 = response1.json()
    _assert_math_tools_response(res1, "4")

    response2 = client.post(
        f"/api/projects/{project.id}/tasks/{task.id}/run",
        json={
            "run_config_properties": run_config,
            "plaintext_input": "What is 3 times 4? Use the tools to calculate.",
        },
    )
    assert response2.status_code == 200
    res2 = response2.json()
    _assert_math_tools_response(res2, "12")

    response3 = client.post(
        f"/api/projects/{project.id}/tasks/{task.id}/run",
        json={
            "run_config_properties": run_config,
            "plaintext_input": "What is 7 times 8 plus 3? Use the tools to calculate.",
        },
    )
    assert response3.status_code == 200
    res3 = response3.json()
    _assert_math_tools_response(res3, "59")

    response4 = client.post(
        f"/api/projects/{project.id}/tasks/{task.id}/run",
        json={
            "run_config_properties": run_config,
            "plaintext_input": "What is 10 minus 3? Use the tools to calculate.",
        },
    )
    assert response4.status_code == 200
    res4 = response4.json()
    _assert_math_tools_response(res4, "7")


def _make_task_run(
    task,
    *,
    input_text,
    output_text,
    parent_task_run_id=None,
    trace=None,
):
    run = TaskRun(
        parent=task,
        parent_task_run_id=parent_task_run_id,
        input=input_text,
        input_source=DataSource(
            type=DataSourceType.human, properties={"created_by": "Test User"}
        ),
        output=TaskOutput(
            output=output_text,
            source=DataSource(
                type=DataSourceType.synthetic,
                properties={
                    "model_name": "gpt_4o",
                    "model_provider": "ollama",
                    "adapter_name": "kiln_langchain_adapter",
                    "prompt_id": "simple_prompt_builder",
                },
            ),
        ),
        trace=trace,
    )
    run.save_to_file()
    return run


@pytest.fixture
def multiturn_task_run_setup(tmp_path):
    """Multiturn task with a single saved parent TaskRun whose trace has one user/assistant exchange."""
    project_path = tmp_path / "test_project" / "project.kiln"
    project_path.parent.mkdir()

    project = Project(name="Multiturn Project", path=str(project_path))
    project.save_to_file()

    task = Task(
        name="Multiturn Task",
        instruction="Have a conversation",
        description="Multiturn test task",
        parent=project,
        turn_mode="multiturn",
    )
    task.save_to_file()

    parent_run = _make_task_run(
        task,
        input_text="hi",
        output_text="hello",
        trace=[
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
        ],
    )

    return {"project": project, "task": task, "parent_run": parent_run}


@pytest.mark.asyncio
async def test_run_task_continuation_multiturn(client, multiturn_task_run_setup):
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    parent_run = multiturn_task_run_setup["parent_run"]

    follow_up_run = _make_task_run(
        task,
        input_text="how are you?",
        output_text="great, thanks!",
        parent_task_run_id=parent_run.id,
        trace=[
            *(parent_run.trace or []),
            {"role": "user", "content": "how are you?"},
            {"role": "assistant", "content": "great, thanks!"},
        ],
    )

    run_request = {
        "run_config_properties": {
            "model_name": "gpt_4o",
            "model_provider_name": "ollama",
            "prompt_id": "simple_prompt_builder",
            "structured_output_mode": "json_schema",
        },
        "plaintext_input": "how are you?",
        "parent_task_run_id": parent_run.id,
    }

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch.object(LiteLlmAdapter, "invoke", new_callable=AsyncMock) as mock_invoke,
        patch("kiln_ai.utils.config.Config.shared") as MockConfig,
    ):
        mock_task_from_id.return_value = task
        mock_invoke.return_value = follow_up_run

        mock_config_instance = MockConfig.return_value
        mock_config_instance.ollama_base_url = "http://localhost:11434/v1"

        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run", json=run_request
        )

    assert response.status_code == 200

    # Plumbing check: API forwarded prior_trace and the parent run to the adapter.
    # (We don't re-assert the response body's trace/parent_task_run_id — those come
    # from the locally fabricated follow_up_run, not from real adapter behavior.)
    mock_invoke.assert_awaited_once()
    invoke_kwargs = mock_invoke.await_args.kwargs
    assert invoke_kwargs["prior_trace"] == parent_run.trace
    assert invoke_kwargs["parent_task_run"].id == parent_run.id


@pytest.mark.asyncio
async def test_run_task_continuation_single_turn_rejected(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    parent_run = task_run_setup["task_run"]

    run_request = {
        "run_config_properties": {
            "model_name": "gpt_4o",
            "model_provider_name": "ollama",
            "prompt_id": "simple_prompt_builder",
            "structured_output_mode": "json_schema",
        },
        "plaintext_input": "follow up",
        "parent_task_run_id": parent_run.id,
    }

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch.object(LiteLlmAdapter, "invoke", new_callable=AsyncMock) as mock_invoke,
    ):
        mock_task_from_id.return_value = task

        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run", json=run_request
        )

    assert response.status_code == 400
    assert "multi-turn" in response.json()["message"].lower()
    assert "parent_task_run_id" in response.json()["message"]
    mock_invoke.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_task_continuation_parent_not_found(client, multiturn_task_run_setup):
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    run_request = {
        "run_config_properties": {
            "model_name": "gpt_4o",
            "model_provider_name": "ollama",
            "prompt_id": "simple_prompt_builder",
            "structured_output_mode": "json_schema",
        },
        "plaintext_input": "follow up",
        "parent_task_run_id": "missing_parent_run_id",
    }

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch.object(LiteLlmAdapter, "invoke", new_callable=AsyncMock) as mock_invoke,
    ):
        mock_task_from_id.return_value = task

        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run", json=run_request
        )

    assert response.status_code == 404
    assert "parent run not found" in response.json()["message"].lower()
    assert "missing_parent_run_id" in response.json()["message"]
    mock_invoke.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_task_continuation_parent_deleted_mid_invoke(
    client, multiturn_task_run_setup
):
    """If the conversation is deleted while the model is generating, the
    continuation must not resurrect it: the just-saved child is removed from
    disk and the request fails with a clear conflict error."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    parent_run = multiturn_task_run_setup["parent_run"]

    run_request = {
        "run_config_properties": {
            "model_name": "gpt_4o",
            "model_provider_name": "ollama",
            "prompt_id": "simple_prompt_builder",
            "structured_output_mode": "json_schema",
        },
        "plaintext_input": "how are you?",
        "parent_task_run_id": parent_run.id,
    }

    saved_child_ids: list[str] = []

    async def delete_parent_then_return(*args, **kwargs):
        # Simulate a cascade delete landing mid-generation: the adapter saves
        # the new child run (as autosave does), but the parent is already gone
        # by the time invoke returns.
        follow_up = _make_task_run(
            task,
            input_text="how are you?",
            output_text="great, thanks!",
            parent_task_run_id=parent_run.id,
            trace=[
                *(parent_run.trace or []),
                {"role": "user", "content": "how are you?"},
                {"role": "assistant", "content": "great, thanks!"},
            ],
        )
        saved_child_ids.append(str(follow_up.id))
        parent_run.delete()
        return follow_up

    with (
        patch("kiln_server.run_api.task_from_id") as mock_task_from_id,
        patch.object(LiteLlmAdapter, "invoke", new_callable=AsyncMock) as mock_invoke,
        patch("kiln_ai.utils.config.Config.shared") as MockConfig,
    ):
        mock_task_from_id.return_value = task
        mock_invoke.side_effect = delete_parent_then_return

        mock_config_instance = MockConfig.return_value
        mock_config_instance.ollama_base_url = "http://localhost:11434/v1"
        # The child run is built while Config is mocked; created_by must be a
        # real string or TaskRun validation rejects it.
        mock_config_instance.user_id = "test_user"

        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/run", json=run_request
        )

    assert response.status_code == 409
    assert "deleted" in response.json()["message"].lower()
    # The orphaned child must not remain on disk.
    assert len(saved_child_ids) == 1
    ModelCache.shared().clear()
    assert TaskRun.from_id_and_parent_path(saved_child_ids[0], task.path) is None


@pytest.mark.asyncio
async def test_get_runs_summaries_multiturn_returns_leaf_only(
    client, multiturn_task_run_setup
):
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    run_a = multiturn_task_run_setup["parent_run"]

    run_b = _make_task_run(
        task,
        input_text="turn 2",
        output_text="reply 2",
        parent_task_run_id=run_a.id,
    )
    run_c = _make_task_run(
        task,
        input_text="turn 3",
        output_text="reply 3",
        parent_task_run_id=run_b.id,
    )

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs_summaries"
        )

    assert response.status_code == 200
    result = response.json()
    assert isinstance(result, list)
    assert [r["id"] for r in result] == [run_c.id]


@pytest.mark.asyncio
async def test_get_runs_summaries_single_turn_returns_all_runs(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    first_run = task_run_setup["task_run"]

    second_run = _make_task_run(
        task, input_text="independent input 2", output_text="independent output 2"
    )
    third_run = _make_task_run(
        task, input_text="independent input 3", output_text="independent output 3"
    )

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs_summaries"
        )

    assert response.status_code == 200
    result = response.json()
    assert {r["id"] for r in result} == {first_run.id, second_run.id, third_run.id}


def _user_turn(text: str) -> dict:
    return {"role": "user", "content": text}


def _assistant_turn(text: str) -> dict:
    return {"role": "assistant", "content": text}


def _build_three_turn_chain(task):
    """Build root -> mid -> leaf with consistent traces (1, 2, 3 user messages)."""
    root = _make_task_run(
        task,
        input_text="turn 1",
        output_text="reply 1",
        trace=[_user_turn("turn 1"), _assistant_turn("reply 1")],
    )
    mid = _make_task_run(
        task,
        input_text="turn 2",
        output_text="reply 2",
        parent_task_run_id=root.id,
        trace=[
            _user_turn("turn 1"),
            _assistant_turn("reply 1"),
            _user_turn("turn 2"),
            _assistant_turn("reply 2"),
        ],
    )
    leaf = _make_task_run(
        task,
        input_text="turn 3",
        output_text="reply 3",
        parent_task_run_id=mid.id,
        trace=[
            _user_turn("turn 1"),
            _assistant_turn("reply 1"),
            _user_turn("turn 2"),
            _assistant_turn("reply 2"),
            _user_turn("turn 3"),
            _assistant_turn("reply 3"),
        ],
    )
    return root, mid, leaf


@pytest.mark.asyncio
async def test_get_chain_single_turn_task_returns_400(client, task_run_setup):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    run = task_run_setup["task_run"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{run.id}/chain"
        )

    assert response.status_code == 400
    assert "multi-turn" in response.json()["message"].lower()


@pytest.mark.asyncio
async def test_get_chain_run_not_found_returns_404(client, multiturn_task_run_setup):
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/missing_run/chain"
        )

    assert response.status_code == 404
    assert "not found" in response.json()["message"].lower()
    assert "missing_run" in response.json()["message"]


@pytest.mark.asyncio
async def test_get_chain_single_turn_chain_returns_self_only(
    client, multiturn_task_run_setup
):
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    parent_run = multiturn_task_run_setup["parent_run"]

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{parent_run.id}/chain"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["chain_broken"] is False
    assert body["chain"] == [
        {"run_id": parent_run.id, "turn_index": 1, "trace_start_index": 0}
    ]


@pytest.mark.asyncio
async def test_get_chain_degenerate_trace_returns_empty_with_chain_broken(
    client, multiturn_task_run_setup
):
    """A leaf whose trace has no user messages is the turn_count == 0 branch:
    we can't position any run on a turn, so the endpoint surfaces empty
    chain + chain_broken=True (rather than 500-ing or returning a misaligned
    list). Without this test the branch is unexercised."""
    task = multiturn_task_run_setup["task"]
    project = multiturn_task_run_setup["project"]
    leaf = _make_task_run(
        task,
        input_text="solo",
        output_text="reply",
        trace=[
            {"role": "system", "content": "sys"},
            {"role": "assistant", "content": "reply"},
        ],
    )

    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}/chain"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["chain"] == []
    assert body["chain_broken"] is True
    assert body["has_children"] is False


@pytest.mark.asyncio
async def test_get_chain_three_turn_chain_returns_full_chain_root_to_leaf(
    client, multiturn_task_run_setup
):
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    # The fixture's parent_run is unrelated to the chain we build here.
    root, mid, leaf = _build_three_turn_chain(task)

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}/chain"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["chain_broken"] is False
    # Each turn starts where its parent's trace ended: root at 0, mid after
    # root's 2 messages, leaf after mid's 4.
    assert body["chain"] == [
        {"run_id": root.id, "turn_index": 1, "trace_start_index": 0},
        {"run_id": mid.id, "turn_index": 2, "trace_start_index": 2},
        {"run_id": leaf.id, "turn_index": 3, "trace_start_index": 4},
    ]


@pytest.mark.asyncio
async def test_get_chain_missing_parent_mid_chain_sets_chain_broken(
    client, multiturn_task_run_setup
):
    """If a parent run file is deleted from disk, the walk stops there.

    The endpoint returns the intact suffix (leaf only) with chain_broken=true.
    """
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    _root, mid, leaf = _build_three_turn_chain(task)

    # Delete the mid run's directory from disk. Also evict the cache so the
    # loader actually re-reads the filesystem.
    assert mid.path is not None
    shutil.rmtree(Path(mid.path).parent)
    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}/chain"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["chain_broken"] is True
    # Only the leaf remains reachable. With its ancestors missing, its absolute
    # turn number and trace boundary are unknowable: turn_index is relative to
    # the returned suffix and trace_start_index is None.
    assert body["chain"] == [
        {"run_id": leaf.id, "turn_index": 1, "trace_start_index": None}
    ]


@pytest.mark.asyncio
async def test_get_chain_cycle_in_chain_is_handled(client, multiturn_task_run_setup):
    """Two runs whose parent_task_run_id point at each other terminate cleanly."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    # Build a normal pair, then mutate the root's parent_task_run_id to point at
    # the leaf to create a cycle.
    root = _make_task_run(
        task,
        input_text="a",
        output_text="A",
        trace=[_user_turn("a"), _assistant_turn("A")],
    )
    leaf = _make_task_run(
        task,
        input_text="b",
        output_text="B",
        parent_task_run_id=root.id,
        trace=[
            _user_turn("a"),
            _assistant_turn("A"),
            _user_turn("b"),
            _assistant_turn("B"),
        ],
    )
    root.parent_task_run_id = leaf.id
    root.save_to_file()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}/chain"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["chain_broken"] is True
    # The walk visits leaf, then root (parent of leaf), then finds root's
    # parent (leaf) already visited → stops, returning both with broken=true.
    assert [a["run_id"] for a in body["chain"]] == [root.id, leaf.id]
    # The suffix root's boundary is unknowable (its recorded parent was not
    # resolved); the leaf still anchors after root's 2 trace messages.
    assert [a["trace_start_index"] for a in body["chain"]] == [None, 2]


@pytest.mark.asyncio
async def test_get_chain_run_trace_not_extending_parents_is_broken(
    client, multiturn_task_run_setup
):
    """Pathological: 3-run chain whose leaf trace (2 messages) is shorter than
    its parent's (4), so the leaf's turn can't be positioned after its
    ancestors'. Endpoint trims to the suffix (leaf only, boundary unknown) and
    reports chain_broken=true.
    """
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    root = _make_task_run(
        task,
        input_text="a",
        output_text="A",
        trace=[_user_turn("a"), _assistant_turn("A")],
    )
    mid = _make_task_run(
        task,
        input_text="b",
        output_text="B",
        parent_task_run_id=root.id,
        trace=[
            _user_turn("a"),
            _assistant_turn("A"),
            _user_turn("b"),
            _assistant_turn("B"),
        ],
    )
    leaf = _make_task_run(
        task,
        input_text="c",
        output_text="C",
        parent_task_run_id=mid.id,
        trace=[_user_turn("c"), _assistant_turn("C")],
    )

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}/chain"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["chain_broken"] is True
    assert body["chain"] == [
        {"run_id": leaf.id, "turn_index": 1, "trace_start_index": None}
    ]


@pytest.mark.asyncio
async def test_get_chain_cot_root_turn_positions_structurally(
    client, multiturn_task_run_setup
):
    """A chain-of-thought root emits TWO user messages for a single turn (the
    real input plus the final-answer prompt). Turn structure must come from the
    chain itself, not user-message counting: a 2-run chain with a CoT root is
    turns 1 and 2, with turn 2 anchored after the root's full 5-message trace.
    """
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    cot_root_trace = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "turn 1 + thinking instructions"},
        {"role": "assistant", "content": "thinking..."},
        {"role": "user", "content": "Considering the above, return a final result."},
        {"role": "assistant", "content": "reply 1"},
    ]
    root = _make_task_run(
        task,
        input_text="turn 1",
        output_text="reply 1",
        trace=cot_root_trace,
    )
    leaf = _make_task_run(
        task,
        input_text="turn 2",
        output_text="reply 2",
        parent_task_run_id=root.id,
        trace=[
            *cot_root_trace,
            _user_turn("turn 2"),
            _assistant_turn("reply 2"),
        ],
    )

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}/chain"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["chain_broken"] is False
    assert body["chain"] == [
        {"run_id": root.id, "turn_index": 1, "trace_start_index": 0},
        {"run_id": leaf.id, "turn_index": 2, "trace_start_index": 5},
    ]


@pytest.mark.asyncio
async def test_get_chain_has_children_true_for_intermediate_run(
    client, multiturn_task_run_setup
):
    """An intermediate node (one with at least one child) reports has_children=true."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    root, mid, _leaf = _build_three_turn_chain(task)

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        root_response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{root.id}/chain"
        )
        mid_response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{mid.id}/chain"
        )

    assert root_response.status_code == 200
    assert root_response.json()["has_children"] is True
    assert mid_response.status_code == 200
    assert mid_response.json()["has_children"] is True


@pytest.mark.asyncio
async def test_get_chain_has_children_false_for_leaf_run(
    client, multiturn_task_run_setup
):
    """A leaf node (no other run points at it) reports has_children=false."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    _root, _mid, leaf = _build_three_turn_chain(task)

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.get(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}/chain"
        )

    assert response.status_code == 200
    assert response.json()["has_children"] is False


@pytest.mark.asyncio
async def test_delete_leaf_cascades_full_three_turn_chain(
    client, multiturn_task_run_setup
):
    """Deleting the leaf of a 3-turn linear chain deletes every run in the chain."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    root, mid, leaf = _build_three_turn_chain(task)

    # Sanity: all three files exist on disk before we delete.
    assert root.path.exists()
    assert mid.path.exists()
    assert leaf.path.exists()

    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.delete(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}"
        )

    assert response.status_code == 200
    assert not root.path.exists()
    assert not mid.path.exists()
    assert not leaf.path.exists()


@pytest.mark.asyncio
async def test_delete_leaf_stops_at_branching_root(client, multiturn_task_run_setup):
    """A root with two child branches must survive when one branch's leaf is deleted."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    root = _make_task_run(
        task,
        input_text="turn 1",
        output_text="reply 1",
        trace=[_user_turn("turn 1"), _assistant_turn("reply 1")],
    )
    branch_a_leaf = _make_task_run(
        task,
        input_text="branch a",
        output_text="reply a",
        parent_task_run_id=root.id,
    )
    branch_b_leaf = _make_task_run(
        task,
        input_text="branch b",
        output_text="reply b",
        parent_task_run_id=root.id,
    )

    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.delete(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{branch_a_leaf.id}"
        )

    assert response.status_code == 200
    # Branch A's leaf is gone; the root and branch B's leaf both survive
    # because the root still has a live child.
    assert not branch_a_leaf.path.exists()
    assert root.path.exists()
    assert branch_b_leaf.path.exists()


@pytest.mark.asyncio
async def test_delete_interior_run_cascades_only_upward(
    client, multiturn_task_run_setup
):
    """Deleting a mid-chain run cascades to its ancestors but NOT its descendants."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    root, mid, leaf = _build_three_turn_chain(task)

    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.delete(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{mid.id}"
        )

    assert response.status_code == 200
    # root had only one child (mid), and that child is now in the delete-set,
    # so root is removed too. The leaf (a descendant) is NOT touched.
    assert not root.path.exists()
    assert not mid.path.exists()
    assert leaf.path.exists()


@pytest.mark.asyncio
async def test_delete_with_cycle_in_parent_chain_stops_cleanly(
    client, multiturn_task_run_setup
):
    """A cycle in parent_task_run_id must not 500 the delete endpoint."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    a = _make_task_run(
        task,
        input_text="a",
        output_text="A",
        trace=[_user_turn("a"), _assistant_turn("A")],
    )
    b = _make_task_run(
        task,
        input_text="b",
        output_text="B",
        parent_task_run_id=a.id,
    )
    # Point a.parent_task_run_id at b to create a 2-node cycle.
    a.parent_task_run_id = b.id
    a.save_to_file()

    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.delete(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{b.id}"
        )

    # Should not raise. b deleted; a's only remaining child (b) is deleted, so
    # a also gets deleted. The cycle check prevents revisiting b.
    assert response.status_code == 200
    assert not a.path.exists()
    assert not b.path.exists()


@pytest.mark.asyncio
async def test_delete_with_missing_parent_stops_cascade_cleanly(
    client, multiturn_task_run_setup
):
    """A broken parent reference stops the cascade without 500ing."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    _root, mid, leaf = _build_three_turn_chain(task)

    # Remove mid from disk while the leaf still references it.
    assert mid.path is not None
    shutil.rmtree(Path(mid.path).parent)
    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.delete(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}"
        )

    assert response.status_code == 200
    # Leaf is gone. Cascade stops at the break — the still-present root is
    # NOT swept up because we couldn't verify mid (its only child) is dead.
    assert not leaf.path.exists()
    assert _root.path.exists()


@pytest.mark.asyncio
async def test_delete_single_turn_run_unchanged(client, task_run_setup):
    """Single-turn runs have no parent chain — behavior is the same as before."""
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    task_run = task_run_setup["task_run"]

    path = task_run.path
    assert path.exists()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.delete(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/{task_run.id}"
        )

    assert response.status_code == 200
    assert not path.exists()


@pytest.mark.asyncio
async def test_bulk_delete_leaf_cascades_full_chain(client, multiturn_task_run_setup):
    """POST /runs/delete with a leaf in a chain must cascade like single DELETE."""
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    root, mid, leaf = _build_three_turn_chain(task)

    assert root.path.exists()
    assert mid.path.exists()
    assert leaf.path.exists()

    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/delete",
            json=[str(leaf.id)],
        )

    assert response.status_code == 200
    assert not root.path.exists()
    assert not mid.path.exists()
    assert not leaf.path.exists()


@pytest.mark.asyncio
async def test_bulk_delete_sibling_leaves_cascades_shared_root(
    client, multiturn_task_run_setup
):
    """Bulk-deleting both branches of a forked root sweeps the root up too.

    Single-delete of one branch would stop at the root (because the other
    branch keeps it alive). Bulk delete with both branches must see them as
    siblings of each other for the live-children check.
    """
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    root = _make_task_run(
        task,
        input_text="turn 1",
        output_text="reply 1",
        trace=[_user_turn("turn 1"), _assistant_turn("reply 1")],
    )
    branch_a = _make_task_run(
        task,
        input_text="branch a",
        output_text="reply a",
        parent_task_run_id=root.id,
    )
    branch_b = _make_task_run(
        task,
        input_text="branch b",
        output_text="reply b",
        parent_task_run_id=root.id,
    )

    ModelCache.shared().clear()

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/delete",
            json=[str(branch_a.id), str(branch_b.id)],
        )

    assert response.status_code == 200
    assert not branch_a.path.exists()
    assert not branch_b.path.exists()
    assert not root.path.exists()


# --------------------------- Bulk upload tests ---------------------------


def _build_csv_bytes(rows: list[dict[str, str]]) -> bytes:
    """Serialize a list of dict rows to CSV bytes with the given header order.

    Used by both single-turn and multiturn upload tests.
    """

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")


@pytest.mark.asyncio
async def test_bulk_upload_multiturn_success(client, multiturn_task_run_setup):
    """Uploading a multiturn CSV materializes one chain per row and reports both counts."""

    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    csv_bytes = _build_csv_bytes(
        [
            {
                "trace": json.dumps(
                    [
                        {"role": "user", "content": "Hi"},
                        {"role": "assistant", "content": "Hello"},
                        {"role": "user", "content": "What's 2+2?"},
                        {"role": "assistant", "content": "4"},
                    ]
                ),
                "tags": "",
            },
            {
                "trace": json.dumps(
                    [
                        {"role": "user", "content": "Hi again"},
                        {"role": "assistant", "content": "Hey!"},
                    ]
                ),
                "tags": "",
            },
        ]
    )

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/bulk_upload",
            files={"file": ("convs.csv", csv_bytes, "text/csv")},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["filename"] == "convs.csv"
    # 2 conversations: 2 turns + 1 turn = 3 runs total
    assert body["imported_count"] == 3
    assert body["imported_conversation_count"] == 2


@pytest.mark.asyncio
async def test_bulk_upload_multiturn_invalid_trace_returns_422(
    client, multiturn_task_run_setup
):
    """A row with invalid JSON in `trace` surfaces as a 422 with a row-tagged detail."""

    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]

    csv_bytes = _build_csv_bytes(
        [
            {"trace": "not json", "tags": ""},
        ]
    )

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/bulk_upload",
            files={"file": ("bad.csv", csv_bytes, "text/csv")},
        )

    assert response.status_code == 422
    detail = response.json()["message"]
    assert "row 2" in detail
    assert "trace is not valid JSON" in detail


@pytest.mark.asyncio
async def test_bulk_upload_single_turn_response_has_null_conversation_count(
    client, task_run_setup
):
    """Existing single-turn upload still works and reports null conversation_count."""

    task = task_run_setup["task"]
    project = task_run_setup["project"]

    csv_bytes = _build_csv_bytes([{"input": "hi", "output": "hello", "tags": ""}])

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/bulk_upload",
            files={"file": ("single.csv", csv_bytes, "text/csv")},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["imported_count"] == 1
    assert body["imported_conversation_count"] is None


def _escaping_upload_names(target: Path) -> list[str]:
    """An absolute filename and a "../" filename that both point at `target`.

    The "../" one starts with "..", climbing out of the system temp dir that the
    old handler joined it to, then comes back down through the temp dir's own
    name to `target`. It always holds a ".." component, even though pytest's
    tmp_path usually sits inside the temp dir.

    Paths are resolved first: on macOS /var is a symlink to /private/var and the
    kernel resolves ".." physically, and on Windows the temp dir can be spelled
    with 8.3 short names (RUNNER~1).
    """
    temp_dir = os.path.realpath(tempfile.gettempdir())
    # The directory the leading ".." names must exist for the path to resolve.
    assert os.path.isdir(os.path.join(temp_dir, os.pardir))
    dot_dot_name = os.path.join(
        os.pardir,
        os.path.basename(temp_dir),
        os.path.relpath(os.path.realpath(target), temp_dir),
    )
    assert PurePath(dot_dot_name).parts[0] == os.pardir
    assert os.path.realpath(os.path.join(temp_dir, dot_dot_name)) == os.path.realpath(
        target
    )
    return [str(target), dot_dot_name]


@pytest.mark.windows_ci
@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["absolute", "dot_dot"])
async def test_bulk_upload_filename_cannot_escape_upload_dir(
    client, task_run_setup, tmp_path, kind
):
    """GHSA-3592-ggm4-jcfq: the multipart filename must never pick the write path."""

    task = task_run_setup["task"]
    project = task_run_setup["project"]
    victim_dir = tmp_path / "victim"
    victim_dir.mkdir()
    target = victim_dir / "PWNED.csv"
    absolute_name, dot_dot_name = _escaping_upload_names(target)
    upload_name = absolute_name if kind == "absolute" else dot_dot_name

    csv_bytes = _build_csv_bytes([{"input": "hi", "output": "hello", "tags": ""}])

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/bulk_upload",
            files={"file": (upload_name, csv_bytes, "text/csv")},
        )

    assert response.status_code == 200
    assert not target.exists()
    assert list(victim_dir.iterdir()) == []
    body = response.json()
    assert body["filename"] == "PWNED.csv"
    assert body["imported_count"] == 1


@pytest.mark.windows_ci
@pytest.mark.asyncio
async def test_bulk_upload_rejected_csv_does_not_escape_upload_dir(
    client, task_run_setup, tmp_path
):
    """An upload that fails to import must not have written outside the temp dir."""

    task = task_run_setup["task"]
    project = task_run_setup["project"]
    target = tmp_path / "PWNED.txt"

    with patch("kiln_server.run_api.task_from_id") as mock_task_from_id:
        mock_task_from_id.return_value = task
        for upload_name in _escaping_upload_names(target):
            response = client.post(
                f"/api/projects/{project.id}/tasks/{task.id}/runs/bulk_upload",
                files={"file": (upload_name, b"MARKER\nnot,a,valid,csv\n", "text/csv")},
            )
            assert response.status_code == 422

    assert not target.exists()


@pytest.mark.windows_ci
@pytest.mark.asyncio
@pytest.mark.parametrize("succeeds", [True, False])
async def test_bulk_upload_removes_temp_file(client, task_run_setup, succeeds):
    """The uploaded bytes live in a private temp dir that is gone afterwards."""

    task = task_run_setup["task"]
    project = task_run_setup["project"]
    csv_bytes = (
        _build_csv_bytes([{"input": "hi", "output": "hello", "tags": ""}])
        if succeeds
        else b"not,a,valid,csv\n"
    )

    seen_paths: list[str] = []

    def recording_importer(task, config):
        seen_paths.append(config.dataset_path)
        assert os.path.isfile(config.dataset_path)
        return DatasetFileImporter(task, config)

    with (
        patch("kiln_server.run_api.task_from_id", return_value=task),
        patch(
            "kiln_server.run_api.DatasetFileImporter", side_effect=recording_importer
        ),
    ):
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/bulk_upload",
            files={"file": ("data.csv", csv_bytes, "text/csv")},
        )

    assert response.status_code == (200 if succeeds else 422)
    assert len(seen_paths) == 1
    upload_path = Path(seen_paths[0])
    assert upload_path.name == "upload.csv"
    assert not upload_path.exists()
    assert not upload_path.parent.exists()


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("data.csv", "data.csv"),
        ("../../etc/data.csv", "data.csv"),
        ("/etc/passwd", "passwd"),
        ("..\\..\\Windows\\data.csv", "data.csv"),
        ("C:\\Users\\me\\data.csv", "data.csv"),
        ("dir/../", "untitled"),
        ("..", "untitled"),
        (".", "untitled"),
        ("   ", "untitled"),
        ("", "untitled"),
        (None, "untitled"),
    ],
)
@pytest.mark.windows_ci
def test_upload_display_name(filename, expected):
    assert upload_display_name(filename) == expected


def test_position_chain_turns_reads_no_large_fields(
    multiturn_task_run_setup,
    model_cache_enabled,
    evict_large_values,
    large_field_restores,
):
    chain = list(_build_three_turn_chain(multiturn_task_run_setup["task"]))
    cached = [TaskRun.load_from_file(run.path, readonly=True) for run in chain]
    evict_large_values()

    _, cached_starts, cached_broken = _position_chain_turns(cached, False)

    assert (cached_starts, cached_broken) == ([0, 2, 4], False)
    assert _position_chain_turns(chain, False)[1:] == (cached_starts, cached_broken)
    large_field_restores.assert_not_called()


@pytest.mark.asyncio
async def test_run_endpoints_match_cache_off_after_eviction(
    client,
    task_run_setup,
    model_cache_enabled,
    evict_large_values,
    large_field_restores,
):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    run = task_run_setup["task_run"]
    _make_task_run(
        task,
        input_text="A long input. " * 20,
        output_text="A long output. " * 20,
        trace=[_user_turn("A long input."), _assistant_turn("A long output.")],
    )
    base = f"/api/projects/{project.id}/tasks/{task.id}"

    def fetch(path: str) -> object:
        with patch("kiln_server.run_api.task_from_id", return_value=task):
            response = client.get(f"{base}{path}")
        assert response.status_code == 200
        return response.json()

    endpoints = ["/runs", f"/runs/{run.id}", "/runs_summaries"]
    model_cache_enabled.set_enabled(False)
    cache_off = [fetch(path) for path in endpoints]
    model_cache_enabled.set_enabled(True)
    list(task.runs(readonly=True))
    evict_large_values()

    assert fetch("/runs_summaries") == cache_off[2]
    large_field_restores.assert_not_called()
    assert [fetch(path) for path in endpoints] == cache_off
    assert large_field_restores.call_count == 2


@pytest.mark.asyncio
async def test_get_chain_reads_only_the_leaf_large_fields(
    client,
    multiturn_task_run_setup,
    model_cache_enabled,
    evict_large_values,
    large_field_restores,
):
    project = multiturn_task_run_setup["project"]
    task = multiturn_task_run_setup["task"]
    _, _, leaf = _build_three_turn_chain(task)

    def fetch_chain() -> object:
        with patch("kiln_server.run_api.task_from_id", return_value=task):
            response = client.get(
                f"/api/projects/{project.id}/tasks/{task.id}/runs/{leaf.id}/chain"
            )
        assert response.status_code == 200
        return response.json()

    model_cache_enabled.set_enabled(False)
    cache_off = fetch_chain()
    model_cache_enabled.set_enabled(True)
    list(task.runs(include_intermediate_runs=True, readonly=True))
    evict_large_values()

    assert fetch_chain() == cache_off
    assert large_field_restores.call_count == 1
    assert large_field_restores.call_args.args[0].path == leaf.path


@pytest.mark.asyncio
async def test_bulk_delete_reads_no_large_fields(
    client,
    task_run_setup,
    model_cache_enabled,
    evict_large_values,
    large_field_restores,
):
    project = task_run_setup["project"]
    task = task_run_setup["task"]
    runs = [
        _make_task_run(task, input_text=f"input {i}", output_text=f"output {i}")
        for i in range(3)
    ]
    list(task.runs(readonly=True))
    evict_large_values()

    with patch("kiln_server.run_api.task_from_id", return_value=task):
        response = client.post(
            f"/api/projects/{project.id}/tasks/{task.id}/runs/delete",
            json=[str(run.id) for run in runs],
        )

    assert response.status_code == 200
    assert all(run.path is not None and not run.path.exists() for run in runs)
    large_field_restores.assert_not_called()


def test_missing_run_input_text_names_the_field_the_task_reads():
    plain = Task(name="Plain", instruction="Reply.")
    structured = Task(
        name="Structured",
        instruction="Reply.",
        input_json_schema='{"type": "object", "properties": {"a": {"type": "string"}}}',
    )

    assert missing_run_input_text(plain) == (
        "No input provided. This task takes plain text input, so its input goes "
        "in plaintext_input."
    )
    assert missing_run_input_text(structured) == (
        "No input provided. This task has an input schema, so its input goes "
        "in structured_input, as a JSON object that matches the schema."
    )


@pytest.mark.parametrize("suffix", ["runs", "runs_summaries"])
def test_exclude_eval_sets_across_evals(client, task_run_setup_multiturn, suffix):
    task = task_run_setup_multiturn["task"]
    root = task_run_setup_multiturn["task_run"]
    path = f"/api/projects/{task.parent_project().id}/tasks/{task.id}/{suffix}"
    leaf = _make_child_run(task, root, tags=["held"])
    free = _make_task_run(task, input_text="free", output_text="answer")
    train = _make_task_run(task, input_text="train", output_text="answer")
    train.tags = ["train"]
    train.save_to_file()
    overlap = _make_task_run(task, input_text="overlap", output_text="answer")
    overlap.tags = ["train", "second"]
    overlap.save_to_file()
    test = _make_task_run(task, input_text="test", output_text="answer")
    test.tags = ["test"]
    test.save_to_file()
    generated = _make_task_run(task, input_text="drive", output_text="answer")
    generated.eval_source = EvalItemSource(source_type="task_run", source_id=free.id)
    generated.save_to_file()

    def ids(params=None):
        response = client.get(path, params=params)
        assert response.status_code == 200, response.text
        return [row["id"] for row in response.json()]

    with patch("kiln_server.run_api.task_from_id", return_value=task):
        with patch.object(Task, "evals", side_effect=AssertionError):
            default = ids()
        assert set(default) == {leaf.id, free.id, train.id, overlap.id, test.id}
        assert ids({"exclude_eval_sets": "val"}) == default

        first = Eval(
            parent=task,
            name="first",
            output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
            splits={
                "train": TaskRunSplit(filter_id="tag::train"),
                "val": TaskRunSplit(filter_id="tag::held"),
                "test": TaskRunSplit(filter_id="tag::test"),
            },
            eval_configs_filter_id="all",
        )
        first.save_to_file()
        Eval(
            parent=task,
            name="second",
            output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
            status="archived",
            splits={
                "val": TaskRunSplit(filter_id="tag::second"),
                "test": EvalInputSplit(filter_id="all"),
            },
        ).save_to_file()
        Eval(
            parent=task,
            name="inputs",
            output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
            splits={
                "val": EvalInputSplit(filter_id="all"),
                "test": EvalInputSplit(filter_id="all"),
            },
        ).save_to_file()
        with patch.object(
            Task, "evals", autospec=True, side_effect=Task.evals
        ) as read_evals:
            assert set(ids({"exclude_eval_sets": "val"})) == {
                free.id,
                train.id,
                test.id,
            }
            read_evals.assert_called_once_with(task, readonly=True)
        assert set(ids({"exclude_eval_sets": ["val", "test", "val"]})) == {
            free.id,
            train.id,
        }
        assert set(ids({"exclude_eval_sets": "train"})) == {free.id, leaf.id, test.id}
        if suffix == "runs":
            assert ids({"exclude_eval_sets": ["val", "test"], "limit": 2}) == [
                train.id,
                free.id,
            ]
            assert ids(
                {"exclude_eval_sets": "val", "run_ids": [overlap.id, free.id]}
            ) == [free.id]
        invalid = client.get(path, params={"exclude_eval_sets": "val,test"})
        assert invalid.status_code == 422 and "exclude_eval_sets" in invalid.text


@pytest.mark.parametrize("suffix", ["runs", "runs_summaries"])
def test_legacy_split_fields_filter_dataset_runs(client, task_run_setup, suffix):
    task = task_run_setup["task"]
    ev = Eval(
        parent=task,
        name="legacy",
        output_scores=[EvalOutputScore(name="accuracy", type="pass_fail")],
        eval_set_filter_id="all",
    )
    ev.save_to_file()
    data = json.loads(ev.path.read_text())
    del data["splits"]
    data["eval_set_filter_id"] = "all"
    ev.path.write_text(json.dumps(data, ensure_ascii=False))
    path = f"/api/projects/{task.parent_project().id}/tasks/{task.id}/{suffix}"
    with patch("kiln_server.run_api.task_from_id", return_value=task):
        assert [
            r["id"]
            for r in client.get(path, params={"exclude_eval_sets": "val"}).json()
        ] == [task_run_setup["task_run"].id]
        response = client.get(path, params={"exclude_eval_sets": "test"})
    assert response.status_code == 200 and response.json() == []
    assert json.loads(ev.path.read_text()) == data


def test_get_run_trace_text(client, task_run_setup):
    task = task_run_setup["task"]
    run = task_run_setup["task_run"]
    run.usage = Usage(input_tokens=2700, cost=0.02)
    run.trace = [
        {"role": "developer", "content": "answer politely"},
        {
            "role": "assistant",
            "content": "hello",
            "usage": MessageUsage(input_tokens=900),
            "latency_ms": 0,
        },
    ]
    run.eval_source = EvalItemSource(source_type="eval_input", source_id="item")
    run.save_to_file()
    path = f"/api/projects/{task.parent_project().id}/tasks/{task.id}/runs"
    with patch("kiln_server.run_api.task_from_id", return_value=task):
        response = client.get(f"{path}/{run.id}/trace_text")
        assert (
            response.status_code == 200
            and response.headers["content-type"] == "text/plain; charset=utf-8"
        )
        for line in (
            f"# Task run {run.id}",
            "item_id: item",
            "task_cost_usd: 0.02",
            "input_tokens: 2700",
            "## [1] assistant (turn 1, input_tokens=900, latency_ms=0)",
            "answer politely",
            "# Input",
            "# Output",
        ):
            assert line in response.text.splitlines()
        empty = _make_task_run(task, input_text="input", output_text="output")
        empty_response = client.get(f"{path}/{empty.id}/trace_text")
        assert empty_response.status_code == 200
        assert (
            "messages: 0" in empty_response.text
            and "item_id:" not in empty_response.text
        )
        assert client.get(f"{path}/missing/trace_text").status_code == 404


def test_trace_text_preserves_multimodal_content_and_refusals(client, task_run_setup):
    task = task_run_setup["task"]
    media = [
        {
            "type": "image_url",
            "image_url": {"url": "data:image/png;base64,YWJj", "detail": "high"},
        },
        {"type": "input_audio", "input_audio": {"format": "wav", "data": "ZGVm"}},
        {"type": "file", "file": {"filename": "練習.txt", "file_data": "Z2hp"}},
    ]
    run = _make_task_run(
        task,
        input_text="input",
        output_text="output",
        trace=[
            {
                "role": "user",
                "content": [{"type": "text", "text": "Compare these inputs"}, *media],
            },
            {
                "role": "assistant",
                "content": [{"type": "refusal", "refusal": "No audio summary."}],
            },
            {"role": "assistant", "refusal": "No file summary."},
        ],
    )
    path = f"/api/projects/{task.parent_project().id}/tasks/{task.id}/runs/{run.id}/trace_text"
    with patch("kiln_server.run_api.task_from_id", return_value=task):
        response = client.get(path)
    assert response.status_code == 200
    assert [
        json.loads(line) for line in response.text.splitlines() if line.startswith("{")
    ] == media
    assert "Compare these inputs" in response.text
    assert "No audio summary." in response.text and "No file summary." in response.text
    assert f"final_reply_chars: {len('No file summary.')}" in response.text


def test_trace_text_renders_legacy_function_call_and_named_result(
    client, task_run_setup
):
    task = task_run_setup["task"]
    run = _make_task_run(
        task,
        input_text="input",
        output_text="output",
        trace=[
            {
                "role": "assistant",
                "function_call": {"name": "lookup", "arguments": '{"word":"茶"}'},
            },
            {"role": "function", "name": "lookup", "content": "tea"},
            {"role": "assistant", "content": "Found tea."},
        ],
    )
    path = f"/api/projects/{task.parent_project().id}/tasks/{task.id}/runs/{run.id}/trace_text"
    with patch("kiln_server.run_api.task_from_id", return_value=task):
        response = client.get(path)
    assert response.status_code == 200
    assert "tool_calls: 1" in response.text
    assert '### tool call lookup\n\n{"word":"茶"}' in response.text
    assert "## [1] function result lookup (3 chars)\n\ntea" in response.text
    assert "final_reply_chars: 10" in response.text

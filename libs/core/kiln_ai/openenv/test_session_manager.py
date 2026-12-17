"""Tests for the OpenEnv session manager against the test environment server. Kiln only
connects to a running server named by `url`; it never starts one."""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from websockets.exceptions import ConnectionClosed

from kiln_ai.datamodel.openenv import OpenEnvServer
from kiln_ai.datamodel.project import Project
from kiln_ai.openenv import session_manager as session_manager_module
from kiln_ai.openenv.conversations import HeldSession
from kiln_ai.openenv.session_manager import (
    OpenEnvCapacityError,
    OpenEnvError,
    OpenEnvMetadata,
    OpenEnvRejectedError,
    OpenEnvSessionLostError,
    OpenEnvSessionManager,
    OpenEnvTransientError,
    read_observation_error,
)
from kiln_ai.openenv.testing import (
    ENV_NAME,
    free_port,
    serve_in_thread,
)
from kiln_ai.run_context import EpisodeContext


@pytest.fixture
def project(tmp_path):
    p = Project(name="proj", path=tmp_path / "proj" / "project.kiln")
    p.path.parent.mkdir(parents=True)
    p.save_to_file()
    return p


@pytest.fixture
def server_url():
    with serve_in_thread() as base_url:
        yield base_url


@pytest.fixture
def remote_openenv_server(project, server_url):
    openenv_server = OpenEnvServer(name="remote", parent=project, url=server_url)
    openenv_server.save_to_file()
    return openenv_server


@pytest.fixture
async def session_manager():
    session_manager = OpenEnvSessionManager()
    try:
        yield session_manager
    finally:
        await session_manager.shutdown()


class TestRemoteSessions:
    async def test_list_tools_and_content_version(
        self, session_manager, remote_openenv_server
    ):
        tools = await session_manager.list_tools(remote_openenv_server)
        assert [t.name for t in tools] == [
            "append_note",
            "read_notes",
            "explode",
            "sleep",
        ]
        assert tools[0].input_schema["required"] == ["note"]
        # Cached per server: a second call does not open a session.
        assert await session_manager.list_tools(remote_openenv_server) is tools
        assert (
            await session_manager.openenv_version(remote_openenv_server)
            == f"{ENV_NAME}@1.0.0"
        )

    async def test_start_episode_records_the_reset(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(
            remote_openenv_server, {"fixture_id": "boxr", "frozen_time": "2026-07-14"}
        )
        assert episode.reset.openenv_server_id == remote_openenv_server.id
        assert episode.openenv_version == f"{ENV_NAME}@1.0.0"
        assert episode.reset.reset_kwargs == {
            "fixture_id": "boxr",
            "frozen_time": "2026-07-14",
        }
        # Only what the environment reported: no Kiln-added keys.
        assert episode.reset_metadata == {
            "fixture_id": "boxr",
            "frozen_time": "2026-07-14",
        }
        assert episode.final_state is None

    async def test_call_tool_and_end_episode(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(
            remote_openenv_server, {"fixture_id": "a"}
        )
        ok = await session_manager.call_tool(episode, "append_note", {"note": "hi"})
        assert ok.result == "noted:1" and ok.error is None
        assert ok.reward == 1.0 and ok.done is False
        listed = await session_manager.call_tool(episode, "read_notes", {})
        assert listed.result == ["hi"]
        boom = await session_manager.call_tool(episode, "explode", {})
        assert boom.result is None and boom.error == "boom"
        assert boom.error_code == "execution_error" and boom.error_details is None
        assert boom.reward == -1.0 and boom.done is True
        missing = await session_manager.call_tool(episode, "nope", {})
        assert missing.error == "no tool 'nope'"
        assert missing.error_code == "tool_not_found"

        final = await session_manager.end_episode(episode)
        assert final.final_state is not None
        assert final.final_state["notes"] == ["hi"]
        assert final.final_state["step_count"] == 4
        assert final.final_state["episode_id"] == episode.episode_id
        assert set(final.model_dump()) == {
            "reset",
            "episode_id",
            "openenv_version",
            "reset_metadata",
            "final_state",
        }
        # The session is gone: tools cannot be called after end_episode, and a second
        # end_episode is a no-op.
        with pytest.raises(RuntimeError, match="no live session"):
            await session_manager.call_tool(episode, "append_note", {"note": "late"})
        assert await session_manager.end_episode(final) is final

    async def test_counts_tool_calls_per_session(
        self, session_manager, remote_openenv_server
    ):
        one = await session_manager.start_episode(remote_openenv_server, {})
        two = await session_manager.start_episode(remote_openenv_server, {})
        assert session_manager.tool_calls(one) == 0
        await session_manager.call_tool(one, "append_note", {"note": "hi"})
        # A call the environment reports as an error still counts.
        await session_manager.call_tool(one, "explode", {})
        assert session_manager.tool_calls(one) == 2
        assert session_manager.tool_calls(two) == 0
        await session_manager.release(one)
        assert session_manager.tool_calls(one) == 0
        await session_manager.release(two)

    async def test_sessions_are_isolated(self, session_manager, remote_openenv_server):
        one = await session_manager.start_episode(
            remote_openenv_server, {"fixture_id": "one"}
        )
        two = await session_manager.start_episode(
            remote_openenv_server, {"fixture_id": "two"}
        )
        await session_manager.call_tool(one, "append_note", {"note": "from one"})
        await session_manager.call_tool(two, "append_note", {"note": "from two"})
        await session_manager.call_tool(two, "append_note", {"note": "again"})
        f1 = await session_manager.end_episode(one)
        f2 = await session_manager.end_episode(two)
        assert f1.final_state and f1.final_state["notes"] == ["from one"]
        assert f2.final_state and f2.final_state["notes"] == ["from two", "again"]
        assert f1.episode_id != f2.episode_id

    async def test_release_drops_session(self, session_manager, remote_openenv_server):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        await session_manager.release(episode)
        assert episode.episode_id not in session_manager._sessions
        with pytest.raises(RuntimeError):
            await session_manager.call_tool(episode, "read_notes", {})
        await session_manager.release(episode)

    async def test_error_responses_raise(self, session_manager, remote_openenv_server):
        server = await session_manager._server_for(remote_openenv_server)
        async with session_manager._connect(server) as ws:
            with pytest.raises(OpenEnvRejectedError, match="Unknown message type"):
                await session_manager._request(ws, {"type": "bogus"}, "observation")

    async def test_unreachable_url_is_an_error(
        self, session_manager, project, unreachable_url
    ):
        openenv_server = OpenEnvServer(name="dead", parent=project, url=unreachable_url)
        openenv_server.save_to_file()
        with pytest.raises(OpenEnvError, match="did not answer /metadata"):
            await session_manager.list_tools(openenv_server)

    async def test_check_reachable_reads_metadata_without_caching(
        self, session_manager, project, server_url
    ):
        unsaved = OpenEnvServer(name="new", parent=project, url=server_url + "/")
        await session_manager.check_reachable(unsaved)
        assert session_manager._servers == {}

    async def test_check_reachable_unreachable_url(
        self, session_manager, project, unreachable_url
    ):
        unsaved = OpenEnvServer(name="dead", parent=project, url=unreachable_url)
        with pytest.raises(OpenEnvError, match="did not answer /metadata"):
            await session_manager.check_reachable(unsaved)

    async def test_check_reachable_without_url(self, session_manager, project):
        with pytest.raises(OpenEnvError, match="has no url"):
            await session_manager.check_reachable(
                OpenEnvServer(name="blank", parent=project)
            )

    async def test_shutdown_closes_sessions(
        self, session_manager, remote_openenv_server
    ):
        await session_manager.start_episode(remote_openenv_server, {})
        assert session_manager._sessions
        await session_manager.shutdown()
        assert not session_manager._sessions and not session_manager._servers


class TestFailurePaths:
    """What a flaky, overloaded or misbehaving environment does to a session: every
    failure is an `OpenEnvError`, the ones that may not recur are transient, and no
    failure leaves a session behind."""

    async def test_timed_out_call_drops_the_session(self, project, server_url):
        """A late answer would otherwise be read as the answer to the next call, and
        `end_episode` would record it as the final state."""
        openenv_server = OpenEnvServer(name="slow", parent=project, url=server_url)
        openenv_server.save_to_file()
        session_manager = OpenEnvSessionManager(step_timeout_s=0.3)
        try:
            episode = await session_manager.start_episode(openenv_server, {})
            with pytest.raises(OpenEnvTransientError, match=r"within 0\.3s"):
                await session_manager.call_tool(episode, "sleep", {"seconds": 1})
            assert session_manager._sessions == {}
            cause = session_manager.lost_cause(episode)
            assert cause is not None
            assert cause.startswith("the sleep tool call failed: ")
            assert "within 0.3s" in cause
            with pytest.raises(
                RuntimeError,
                match=r"The OpenEnv session ended when the sleep tool call failed: .*"
                r"OpenEnv tools can't be called again in this run\.",
            ):
                await session_manager.call_tool(episode, "read_notes", {})
            await session_manager.release(episode)
            assert session_manager.lost_cause(episode) is None
            with pytest.raises(RuntimeError, match="no live session"):
                await session_manager.call_tool(episode, "read_notes", {})
        finally:
            await session_manager.shutdown()

    async def test_rejected_call_keeps_the_session(
        self, session_manager, remote_openenv_server
    ):
        """An error answer leaves the session in step, so it stays usable."""
        episode = await session_manager.start_episode(remote_openenv_server, {})
        with pytest.raises(OpenEnvRejectedError):
            await session_manager.call_tool(episode, "sleep", {"seconds": "soon"})
        listed = await session_manager.call_tool(episode, "read_notes", {})
        assert listed.result == []
        await session_manager.release(episode)

    async def test_rejected_reset_leaves_no_session(
        self, session_manager, remote_openenv_server
    ):
        with pytest.raises(OpenEnvRejectedError, match="reset refused") as raised:
            await session_manager.start_episode(
                remote_openenv_server, {"fail_reset": True}
            )
        assert raised.value.server_message == "reset refused"
        assert session_manager._sessions == {}

    async def test_failed_state_still_ends_the_session(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(
            remote_openenv_server, {"fail_state": True}
        )
        with pytest.raises(OpenEnvRejectedError, match="state unavailable"):
            await session_manager.end_episode(episode)
        assert session_manager._sessions == {}
        # The ended session freed its slot: a one-session server takes the next reset.
        again = await session_manager.start_episode(remote_openenv_server, {})
        await session_manager.release(again)

    async def test_full_server_is_transient(self, session_manager, project):
        with serve_in_thread(max_sessions=1) as base_url:
            openenv_server = OpenEnvServer(name="full", parent=project, url=base_url)
            openenv_server.save_to_file()
            first = await session_manager.start_episode(openenv_server, {})
            with pytest.raises(OpenEnvCapacityError, match="max_concurrent_envs"):
                await session_manager.start_episode(openenv_server, {})
            await session_manager.release(first)
            second = await session_manager.start_episode(openenv_server, {})
            await session_manager.release(second)

    async def test_refused_session_is_an_openenv_error(self, session_manager, project):
        """A server that answers /metadata but refuses the websocket (an auth wall, a
        proxy, something that isn't OpenEnv) is reported, not leaked as a library
        exception."""
        with serve_in_thread(refuse_sessions=True) as base_url:
            openenv_server = OpenEnvServer(name="walled", parent=project, url=base_url)
            openenv_server.save_to_file()
            with pytest.raises(OpenEnvError, match="refused a session"):
                await session_manager.list_tools(openenv_server)

    async def test_reply_of_the_wrong_type_is_an_error(
        self, session_manager, remote_openenv_server
    ):
        server = await session_manager._server_for(remote_openenv_server)
        async with session_manager._connect(server) as ws:
            with pytest.raises(
                OpenEnvError, match="'observation' message, not 'state'"
            ):
                await session_manager._request(
                    ws, {"type": "step", "data": {"type": "list_tools"}}, "state"
                )


class TestUnexpectedReplies:
    async def _request(
        self, session_manager, openenv_server, message, expected="observation"
    ):
        server = await session_manager._server_for(openenv_server)
        async with session_manager._connect(server) as ws:
            return await session_manager._request(ws, message, expected)

    @pytest.mark.parametrize(
        "raw,match",
        [
            ("not json", "invalid JSON: not json"),
            ("[1, 2]", r"unexpected message: \[1, 2\]"),
            ("x" * 2000, r"invalid JSON: x+\.\.\. \(2000 chars\)"),
        ],
    )
    async def test_replies_that_are_not_messages(
        self, session_manager, remote_openenv_server, raw, match
    ):
        with pytest.raises(OpenEnvError, match=match):
            await self._request(
                session_manager, remote_openenv_server, {"type": "raw", "data": raw}
            )

    async def test_session_closed_mid_request_is_transient(
        self, session_manager, remote_openenv_server
    ):
        with pytest.raises(OpenEnvTransientError, match="closed the session"):
            await self._request(
                session_manager, remote_openenv_server, {"type": "close"}
            )

    @pytest.mark.parametrize("kind, is_capacity", [("reset", True), ("state", False)])
    async def test_only_a_session_closed_on_reset_is_a_capacity_error(
        self, session_manager, remote_openenv_server, kind, is_capacity
    ):
        with patch.object(
            session_manager, "_send", side_effect=ConnectionClosed(None, None)
        ):
            with pytest.raises(OpenEnvTransientError) as raised:
                await self._request(
                    session_manager, remote_openenv_server, {"type": kind}
                )
        assert isinstance(raised.value, OpenEnvCapacityError) is is_capacity

    async def test_unknown_action_is_rejected(
        self, session_manager, remote_openenv_server
    ):
        with pytest.raises(OpenEnvRejectedError, match="Unknown action type"):
            await self._request(
                session_manager,
                remote_openenv_server,
                {"type": "step", "data": {"type": "bogus"}},
            )

    async def test_reset_metadata_nested_in_the_observation(
        self, session_manager, remote_openenv_server
    ):
        """Older OpenEnv servers report reset metadata only inside the observation."""
        episode = await session_manager.start_episode(
            remote_openenv_server, {"fixture_id": "old", "nested_metadata": True}
        )
        assert episode.reset_metadata["fixture_id"] == "old"
        await session_manager.release(episode)

    async def test_metadata_must_be_an_object(self, session_manager, project):
        with serve_in_thread(metadata=[1, 2]) as base_url:
            openenv_server = OpenEnvServer(name="odd", parent=project, url=base_url)
            openenv_server.save_to_file()
            with pytest.raises(OpenEnvError, match="not a JSON object"):
                await session_manager.openenv_version(openenv_server)
            async with httpx.AsyncClient() as client:
                assert (await client.get(f"{base_url}/nope")).status_code == 404

    async def test_server_gone_after_metadata_is_transient(
        self, session_manager, project
    ):
        with serve_in_thread() as base_url:
            openenv_server = OpenEnvServer(name="gone", parent=project, url=base_url)
            openenv_server.save_to_file()
            await session_manager.openenv_version(openenv_server)
        with pytest.raises(OpenEnvTransientError, match="Could not open a session"):
            await session_manager.start_episode(openenv_server, {})

    async def test_unsaved_openenv_server_is_an_error(
        self, session_manager, remote_openenv_server
    ):
        unsaved = remote_openenv_server.model_copy(update={"id": None})
        with pytest.raises(ValueError, match="must be saved"):
            await session_manager.start_episode(unsaved, {})
        with pytest.raises(ValueError, match="must be saved"):
            await session_manager.list_tools(unsaved)

    async def test_close_quietly_ignores_a_failing_close(self, session_manager):
        ws = AsyncMock()
        ws.close.side_effect = RuntimeError("already gone")
        await session_manager._close_quietly(ws)
        ws.close.assert_awaited_once()


class TestReadState:
    async def test_reads_state_and_keeps_the_session(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        await session_manager.call_tool(episode, "append_note", {"note": "one"})
        state = await session_manager.read_state(episode)
        assert state["notes"] == ["one"]
        await session_manager.call_tool(episode, "append_note", {"note": "two"})
        assert (await session_manager.read_state(episode))["notes"] == ["one", "two"]
        await session_manager.release(episode)

    async def test_rejected_state_keeps_the_session(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(
            remote_openenv_server, {"fail_state": True}
        )
        with pytest.raises(OpenEnvRejectedError, match="state unavailable"):
            await session_manager.read_state(episode)
        assert episode.episode_id in session_manager._sessions
        await session_manager.release(episode)

    async def test_closed_session_is_dropped(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        await session_manager._sessions[episode.episode_id].ws.close()
        with pytest.raises(OpenEnvTransientError, match="closed the session"):
            await session_manager.read_state(episode)
        assert session_manager._sessions == {}

    async def test_no_live_session_is_an_error(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        await session_manager.release(episode)
        with pytest.raises(OpenEnvSessionLostError, match="no live session"):
            await session_manager.read_state(episode)

    async def test_shutdown_closes_held_conversation_sessions(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        session_manager.conversations.put(
            "run-1",
            HeldSession(
                context=EpisodeContext(
                    episode=episode,
                    openenv_server=remote_openenv_server,
                    session_manager=session_manager,
                ),
                loop=asyncio.get_running_loop(),
            ),
        )
        await session_manager.shutdown()
        assert not session_manager.conversations.holds_turn("run-1")
        assert session_manager._sessions == {}


class TestSessionLost:
    """Any failure that drops a session surfaces as an `OpenEnvError`, so callers that
    check for environment errors see the session end; cancellation is never wrapped."""

    @pytest.mark.parametrize("method", ["call_tool", "read_state"])
    async def test_unexpected_error_drops_and_is_wrapped(
        self, session_manager, remote_openenv_server, method
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        args = (episode, "read_notes", {}) if method == "call_tool" else (episode,)
        cause = RuntimeError("attached to a different loop")
        with patch.object(session_manager, "_request", side_effect=cause):
            with pytest.raises(OpenEnvSessionLostError) as raised:
                await getattr(session_manager, method)(*args)
        assert raised.value.__cause__ is cause
        assert session_manager._sessions == {}

    async def test_cancellation_drops_and_is_not_wrapped(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        with patch.object(
            session_manager, "_request", side_effect=asyncio.CancelledError()
        ):
            with pytest.raises(asyncio.CancelledError):
                await session_manager.call_tool(episode, "read_notes", {})
        assert session_manager._sessions == {}

    async def test_forget_drops_the_reference_without_closing(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        session = session_manager._sessions[episode.episode_id]
        session_manager.forget(episode)
        session_manager.forget(episode)
        assert session_manager._sessions == {}
        assert session.ws.state.name == "OPEN"
        await session.ws.close()

    async def test_call_without_a_session_is_a_lost_session(
        self, session_manager, remote_openenv_server
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        await session_manager.release(episode)
        with pytest.raises(OpenEnvSessionLostError, match="no live session"):
            await session_manager.call_tool(episode, "read_notes", {})


def _report_session_limit(manager, max_sessions):
    """Make the test server's capacity error report `max_sessions`, as OpenEnv's does.
    Returns the patch and the list of refusals the server sent."""
    real_request = manager._request
    refusals: list[OpenEnvCapacityError] = []

    async def request(ws, message, expected_type):
        try:
            return await real_request(ws, message, expected_type)
        except OpenEnvCapacityError as e:
            refusals.append(e)
            raise OpenEnvCapacityError(str(e), max_sessions=max_sessions) from e

    return patch.object(manager, "_request", new=request), refusals


@pytest.fixture
def limited_server(project, request):
    """An OpenEnv server holding at most `request.param` sessions, and that limit."""
    with serve_in_thread(max_sessions=request.param) as base_url:
        openenv_server = OpenEnvServer(name="limited", parent=project, url=base_url)
        openenv_server.save_to_file()
        yield openenv_server, request.param


class TestSessionLimit:
    @pytest.mark.parametrize("limited_server", [1, 2], indirect=True)
    async def test_episodes_over_the_limit_wait_their_turn(
        self, session_manager, limited_server
    ):
        openenv_server, limit = limited_server
        open_now = 0
        peak = 0

        async def run_one() -> None:
            nonlocal open_now, peak
            episode = await session_manager.start_episode(openenv_server, {})
            open_now += 1
            peak = max(peak, open_now)
            await asyncio.sleep(0.3)
            open_now -= 1
            await session_manager.release(episode)

        patcher, refusals = _report_session_limit(session_manager, limit)
        with patcher:
            await asyncio.gather(*(run_one() for _ in range(5)))

        slots = session_manager._slots[openenv_server.id]
        assert peak == limit
        assert slots.limit == limit
        # Only the first burst, sent before the limit was known, was refused.
        assert len(refusals) == 5 - limit
        assert slots.held == 0 and slots.waiting == []

    @pytest.mark.parametrize("limited_server", [1], indirect=True)
    async def test_waiting_gives_up_after_its_bound(self, limited_server):
        openenv_server, _ = limited_server
        manager = OpenEnvSessionManager(capacity_wait_s=0.3)
        try:
            first = await manager.start_episode(openenv_server, {})
            patcher, refusals = _report_session_limit(manager, 1)
            with patcher:
                with pytest.raises(
                    OpenEnvCapacityError, match=r"none came free within 0\.3s"
                ) as raised:
                    await manager.start_episode(openenv_server, {})
            assert raised.value.max_sessions == 1
            assert len(refusals) == 1
            slots = manager._slots[openenv_server.id]
            assert slots.held == 1 and slots.waiting == []
            await manager.release(first)
            assert slots.held == 0
        finally:
            await manager.shutdown()

    @pytest.mark.parametrize("limited_server", [1], indirect=True)
    async def test_a_zero_wait_fails_at_once_on_a_full_server(
        self, session_manager, limited_server
    ):
        openenv_server, _ = limited_server
        first = await session_manager.start_episode(openenv_server, {})
        patcher, refusals = _report_session_limit(session_manager, 1)
        with patcher:
            # The refusal that teaches the limit fails at once too.
            with pytest.raises(OpenEnvCapacityError):
                await session_manager.start_episode(
                    openenv_server, {}, capacity_wait_s=0
                )
            assert len(refusals) == 1
            # Once the limit is known, a full server fails before any reset is sent.
            with pytest.raises(OpenEnvCapacityError, match="all of them are in use"):
                await session_manager.start_episode(
                    openenv_server, {}, capacity_wait_s=0
                )
            assert len(refusals) == 1
        slots = session_manager._slots[openenv_server.id]
        assert slots.held == 1 and slots.waiting == []
        await session_manager.release(first)

    @pytest.mark.parametrize("limited_server", [1], indirect=True)
    async def test_refusal_without_a_limit_raises_at_once(
        self, session_manager, limited_server
    ):
        openenv_server, _ = limited_server
        first = await session_manager.start_episode(openenv_server, {})
        with pytest.raises(OpenEnvCapacityError) as raised:
            await session_manager.start_episode(openenv_server, {})
        assert raised.value.max_sessions is None
        slots = session_manager._slots[openenv_server.id]
        assert slots.limit is None and slots.held == 1
        await session_manager.release(first)

    @pytest.mark.parametrize("limited_server", [1], indirect=True)
    async def test_refresh_forgets_the_limit(self, limited_server):
        openenv_server, _ = limited_server
        manager = OpenEnvSessionManager(capacity_wait_s=0.1)
        try:
            first = await manager.start_episode(openenv_server, {})
            patcher, _ = _report_session_limit(manager, 1)
            with patcher, pytest.raises(OpenEnvCapacityError):
                await manager.start_episode(openenv_server, {})
            slots = manager._slots[openenv_server.id]
            assert slots.limit == 1
            await manager.refresh(openenv_server)
            assert slots.limit is None and slots.held == 1
            await manager.release(first)
        finally:
            await manager.shutdown()

    @pytest.mark.parametrize("limited_server", [1], indirect=True)
    async def test_a_replacing_start_keeps_its_slot_ahead_of_waiters(
        self, session_manager, limited_server
    ):
        openenv_server, _ = limited_server
        first = await session_manager.start_episode(openenv_server, {})
        patcher, _ = _report_session_limit(session_manager, 1)
        with patcher:
            waiter = asyncio.create_task(
                session_manager.start_episode(openenv_server, {})
            )
            slots = session_manager._slots[openenv_server.id]
            while slots.limit is None or not slots.waiting:
                await asyncio.sleep(0.01)
            second = await session_manager.start_episode(
                openenv_server, {}, replacing=first
            )
            assert first.episode_id not in session_manager._sessions
            assert second.episode_id in session_manager._sessions
            assert slots.held == 1 and len(slots.waiting) == 1
            assert not waiter.done()
            await session_manager.release(second)
            third = await asyncio.wait_for(waiter, timeout=5)
        assert slots.held == 1
        await session_manager.release(third)
        assert slots.held == 0 and slots.waiting == []

    async def test_replacing_an_episode_already_closed_takes_a_new_slot(
        self, session_manager, remote_openenv_server
    ):
        first = await session_manager.start_episode(remote_openenv_server, {})
        await session_manager.release(first)
        second = await session_manager.start_episode(
            remote_openenv_server, {}, replacing=first
        )
        slots = session_manager._slots[remote_openenv_server.id]
        assert slots.held == 1
        await session_manager.release(second)
        assert slots.held == 0

    async def test_replacing_an_episode_on_another_server_frees_its_slot(
        self, project, session_manager, remote_openenv_server
    ):
        with serve_in_thread() as other_url:
            other = OpenEnvServer(name="other", parent=project, url=other_url)
            other.save_to_file()
            first = await session_manager.start_episode(other, {})
            second = await session_manager.start_episode(
                remote_openenv_server, {}, replacing=first
            )
            assert first.episode_id not in session_manager._sessions
            assert session_manager._slots[other.id].held == 0
            slots = session_manager._slots[remote_openenv_server.id]
            assert slots.held == 1
            await session_manager.release(second)
            assert slots.held == 0

    @pytest.mark.parametrize("fails_in", ["_server_for", "_reset_session"])
    async def test_a_replacing_start_that_fails_frees_the_slot(
        self, session_manager, remote_openenv_server, fails_in
    ):
        first = await session_manager.start_episode(remote_openenv_server, {})
        slots = session_manager._slots[remote_openenv_server.id]
        with patch.object(
            session_manager, fails_in, side_effect=OpenEnvError("server gone")
        ):
            with pytest.raises(OpenEnvError, match="server gone"):
                await session_manager.start_episode(
                    remote_openenv_server, {}, replacing=first
                )
        assert first.episode_id not in session_manager._sessions
        assert slots.held == 0

    async def test_a_replacing_start_refused_for_capacity_queues_again(
        self, session_manager, remote_openenv_server
    ):
        first = await session_manager.start_episode(remote_openenv_server, {})
        slots = session_manager._slots[remote_openenv_server.id]
        real_reset = session_manager._reset_session
        refused = False

        async def reset_once_refused(*args, **kwargs):
            nonlocal refused
            if not refused:
                refused = True
                raise OpenEnvCapacityError("full", max_sessions=1)
            return await real_reset(*args, **kwargs)

        with patch.object(
            session_manager, "_reset_session", side_effect=reset_once_refused
        ):
            second = await session_manager.start_episode(
                remote_openenv_server, {}, replacing=first
            )
        assert refused
        assert slots.held == 1 and slots.limit == 1
        await session_manager.release(second)
        assert slots.held == 0

    async def test_closing_the_replaced_session_failing_frees_its_slot(
        self, session_manager, remote_openenv_server
    ):
        first = await session_manager.start_episode(remote_openenv_server, {})
        session = session_manager._sessions[first.episode_id]
        slots = session_manager._slots[remote_openenv_server.id]
        with patch.object(
            session_manager, "_end_session", side_effect=RuntimeError("close failed")
        ):
            with pytest.raises(RuntimeError, match="close failed"):
                await session_manager.start_episode(
                    remote_openenv_server, {}, replacing=first
                )
        assert slots.held == 0
        await session.ws.close()

    @pytest.mark.parametrize("close", ["end_episode", "release"])
    async def test_a_cancelled_close_frees_the_slot(
        self, session_manager, remote_openenv_server, close
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        session = session_manager._sessions[episode.episode_id]
        slots = session_manager._slots[remote_openenv_server.id]
        assert slots.held == 1
        with patch.object(
            session_manager, "_end_session", side_effect=asyncio.CancelledError()
        ):
            with pytest.raises(asyncio.CancelledError):
                await getattr(session_manager, close)(episode)
        assert slots.held == 0
        await session.ws.close()

    @pytest.mark.parametrize(
        "close", ["end_episode", "release", "forget", "session_failure"]
    )
    async def test_every_way_a_session_ends_frees_its_slot(
        self, session_manager, remote_openenv_server, close
    ):
        episode = await session_manager.start_episode(remote_openenv_server, {})
        session = session_manager._sessions[episode.episode_id]
        slots = session_manager._slots[remote_openenv_server.id]
        assert slots.held == 1
        if close == "end_episode":
            await session_manager.end_episode(episode)
        elif close == "release":
            await session_manager.release(episode)
        elif close == "forget":
            session_manager.forget(episode)
            await session.ws.close()
        else:
            with patch.object(
                session_manager, "_request", side_effect=RuntimeError("boom")
            ):
                with pytest.raises(OpenEnvSessionLostError):
                    await session_manager.call_tool(episode, "read_notes", {})
        assert slots.held == 0
        # A second close of the same episode frees nothing more.
        await session_manager.release(episode)
        assert slots.held == 0


class TestCapacityRefusals:
    @pytest.mark.parametrize(
        "data, expected",
        [
            ({"max_sessions": 3}, 3),
            ({}, None),
            ({"max_sessions": 0}, None),
            ({"max_sessions": True}, None),
            ({"max_sessions": "3"}, None),
        ],
    )
    def test_reads_the_reported_limit(self, data, expected):
        error = session_manager_module._rejection_error(
            "reset",
            {"message": "Server at capacity", "code": "CAPACITY_REACHED", **data},
        )
        assert isinstance(error, OpenEnvCapacityError)
        assert error.max_sessions == expected

    @pytest.mark.parametrize(
        "buffered, expected_limit, match",
        [
            (
                {
                    "type": "error",
                    "data": {
                        "message": "Server at capacity: 2/2 sessions active.",
                        "code": "CAPACITY_REACHED",
                        "max_sessions": 2,
                    },
                },
                2,
                "2/2 sessions active",
            ),
            (
                {"type": "error", "data": {"message": "nope"}},
                None,
                "closed the session",
            ),
            (None, None, "closed the session"),
        ],
    )
    async def test_reads_the_answer_sent_before_the_close(
        self, session_manager, buffered, expected_limit, match
    ):
        """OpenEnv answers a session over capacity and closes the socket, often before
        Kiln sends its reset: the answer is read from what arrived before the close."""
        ws = AsyncMock()
        ws.send.side_effect = ConnectionClosed(None, None)
        if buffered is None:
            ws.recv.side_effect = ConnectionClosed(None, None)
        else:
            ws.recv.return_value = json.dumps(buffered)
        with pytest.raises(OpenEnvCapacityError, match=match) as raised:
            await session_manager._request(ws, {"type": "reset"}, "observation")
        assert raised.value.max_sessions == expected_limit


class TestSharedSessionManager:
    async def test_shared_conversation_sessions_belong_to_the_shared_manager(self):
        manager = session_manager_module.shared_session_manager()
        assert (
            session_manager_module.shared_conversation_sessions()
            is manager.conversations
        )
        await session_manager_module.shutdown_shared_session_manager()

    async def test_one_manager_per_process_until_shutdown(self):
        first = session_manager_module.shared_session_manager()
        assert session_manager_module.shared_session_manager() is first
        await session_manager_module.shutdown_shared_session_manager()
        second = session_manager_module.shared_session_manager()
        assert second is not first
        await session_manager_module.shutdown_shared_session_manager()
        await session_manager_module.shutdown_shared_session_manager()


class TestOpenEnvServersWithoutUrl:
    async def test_no_url_is_an_error(self, session_manager, project):
        openenv_server = OpenEnvServer(name="no url", parent=project)
        openenv_server.save_to_file()
        with pytest.raises(OpenEnvError, match="has no url"):
            await session_manager.list_tools(openenv_server)
        assert openenv_server.id not in session_manager._servers


class TestOpenEnvIdentity:
    async def test_version_keys_content(self, session_manager, remote_openenv_server):
        before = await session_manager.openenv_version(remote_openenv_server)
        with serve_in_thread(version="2.0.0") as upgraded:
            remote_openenv_server.url = upgraded
            after = await session_manager.openenv_version(remote_openenv_server)
            assert after == f"{ENV_NAME}@2.0.0" != before

    async def test_url_change_reconnects(
        self, session_manager, remote_openenv_server, unreachable_url
    ):
        await session_manager.openenv_version(remote_openenv_server)
        first = session_manager._servers[remote_openenv_server.id]
        remote_openenv_server.url = remote_openenv_server.url + "/"
        assert (await session_manager._server_for(remote_openenv_server)) is first
        remote_openenv_server.url = unreachable_url
        with pytest.raises(OpenEnvError, match="did not answer /metadata"):
            await session_manager.openenv_version(remote_openenv_server)

    async def test_refresh_sees_a_new_version_on_the_same_url(
        self, session_manager, project
    ):
        """An environment restarted at a new version on the same URL is seen only
        after a refresh; a refresh that finds the same version keeps the tools, and one
        that finds a new version re-lists them."""
        port = free_port()
        openenv_server = OpenEnvServer(
            name="same url", parent=project, url=f"http://127.0.0.1:{port}"
        )
        openenv_server.save_to_file()
        with serve_in_thread(port=port):
            tools = await session_manager.list_tools(openenv_server)
            await session_manager.refresh(openenv_server)
            assert await session_manager.list_tools(openenv_server) is tools
        with serve_in_thread(port=port, version="2.0.0"):
            assert (
                await session_manager.openenv_version(openenv_server)
                == f"{ENV_NAME}@1.0.0"
            )
            await session_manager.refresh(openenv_server)
            assert (
                await session_manager.openenv_version(openenv_server)
                == f"{ENV_NAME}@2.0.0"
            )
            assert await session_manager.list_tools(openenv_server) is not tools


class TestErrorShapeTolerance:
    """Kiln reads what an environment sends and never rejects a shape.

    OpenEnv declares `{error_type, message}` and forbids extra keys, so a conformant
    environment cannot send a code or details of its own. Kiln still reads both, for
    an environment that reports an error some other way; an unreadable shape degrades
    to its text rather than failing the call."""

    @pytest.mark.parametrize(
        "error,expected_code,expected_message",
        [
            ({"error_type": "timeout", "message": "slow"}, "timeout", "slow"),
            ({"code": "not_found", "message": "gone"}, "not_found", "gone"),
            # `error_type` wins: it is the field the protocol declares.
            (
                {"error_type": "invalid_args", "code": "bad", "message": "no"},
                "invalid_args",
                "no",
            ),
            # No message: the whole dict is the best text there is.
            ({"error_type": "timeout"}, "timeout", "{'error_type': 'timeout'}"),
            # Not a dict at all.
            ("plain", None, "plain"),
            (42, None, "42"),
        ],
    )
    def test_shapes(self, error, expected_code, expected_message):
        message, code, _ = read_observation_error(error)
        assert message == expected_message
        assert code == expected_code

    def test_no_error_is_no_error(self):
        assert read_observation_error(None) == (None, None, None)

    def test_details_ride_along(self):
        _, _, details = read_observation_error(
            {"code": "not_found", "message": "gone", "details": {"id": 7}}
        )
        assert details == {"id": 7}


class TestKeepalive:
    async def test_session_is_opened_with_a_stated_keepalive(
        self, session_manager, remote_openenv_server, monkeypatch
    ):
        """An environment server doing synchronous work cannot answer a ping, and the
        library's 20s default would drop the session long before a long tool call
        finished. Both values are stated so a moving default cannot change a run."""
        seen: dict[str, object] = {}
        real_connect = session_manager_module.connect

        async def spy(url, **kwargs):
            seen.update(kwargs)
            return await real_connect(url, **kwargs)

        monkeypatch.setattr(session_manager_module, "connect", spy)
        episode = await session_manager.start_episode(remote_openenv_server, {})
        assert seen["ping_interval"] == session_manager_module.PING_INTERVAL_S
        assert seen["ping_timeout"] == session_manager_module.PING_TIMEOUT_S
        assert seen["ping_timeout"] > 20, "the library default is what we are avoiding"
        await session_manager.release(episode)


RESET_SCHEMA = {
    "type": "object",
    "properties": {"company": {"type": "string", "enum": ["acme", "beta"]}},
}


class TestResetSchema:
    def _server(self, project, url: str | None) -> OpenEnvServer:
        openenv_server = OpenEnvServer(name="schema", parent=project, url=url)
        openenv_server.save_to_file()
        return openenv_server

    async def test_reads_the_reset_schema(self, session_manager, project):
        routes = {"/schema": {"action": {}, "reset": RESET_SCHEMA}}
        with serve_in_thread(extra_routes=routes) as base_url:
            schema = await session_manager.reset_schema(self._server(project, base_url))
        assert schema == RESET_SCHEMA

    @pytest.mark.parametrize(
        "routes",
        [
            {},
            {"/schema": {"action": {}}},
            {"/schema": ["not", "an", "object"]},
            {"/schema": {"reset": "nope"}},
            {"/schema": {"reset": [1]}},
        ],
        ids=[
            "no_schema_route",
            "no_reset_key",
            "non_object_body",
            "string_reset",
            "list_reset",
        ],
    )
    async def test_no_schema_is_none(self, session_manager, project, routes):
        with serve_in_thread(extra_routes=routes) as base_url:
            assert (
                await session_manager.reset_schema(self._server(project, base_url))
                is None
            )

    async def test_body_that_isnt_json_is_none(self, session_manager, project):
        async def not_json(self, url, **kwargs):
            return httpx.Response(200, text="<html>not json</html>")

        with patch.object(httpx.AsyncClient, "get", not_json):
            schema = await session_manager.reset_schema(
                self._server(project, "http://127.0.0.1:1")
            )
        assert schema is None

    async def test_unreachable_url_is_an_error(
        self, session_manager, project, unreachable_url
    ):
        openenv_server = self._server(project, unreachable_url)
        with pytest.raises(OpenEnvError, match="did not answer /schema"):
            await session_manager.reset_schema(openenv_server)

    async def test_no_url_is_an_error(self, session_manager, project):
        with pytest.raises(OpenEnvError, match="has no url"):
            await session_manager.reset_schema(self._server(project, None))


class TestMetadata:
    def _server(self, project, url: str | None) -> OpenEnvServer:
        return OpenEnvServer(name="described", parent=project, url=url)

    async def test_reads_readme_and_description(self, session_manager, project):
        metadata = {
            "name": "helpdesk",
            "version": "2.1.0",
            "description": "A helpdesk.",
            "readme_content": "# Helpdesk\nStart from a fixture.",
        }
        with serve_in_thread(metadata=metadata) as base_url:
            result = await session_manager.metadata(self._server(project, base_url))
        assert result == OpenEnvMetadata(
            name="helpdesk",
            version="2.1.0",
            description="A helpdesk.",
            readme_content="# Helpdesk\nStart from a fixture.",
        )

    async def test_missing_fields_are_none(self, session_manager, project):
        with serve_in_thread(metadata={}) as base_url:
            result = await session_manager.metadata(self._server(project, base_url))
        assert result == OpenEnvMetadata(
            name="described", version=None, description=None, readme_content=None
        )

    async def test_non_string_text_is_none(self, session_manager, project):
        metadata = {
            "name": "n",
            "version": 3,
            "description": ["not", "text"],
            "readme_content": {"not": "text"},
        }
        with serve_in_thread(metadata=metadata) as base_url:
            result = await session_manager.metadata(self._server(project, base_url))
        assert result.version == "3"
        assert result.description is None
        assert result.readme_content is None

    async def test_read_fresh_and_not_cached(self, session_manager, project):
        with serve_in_thread() as base_url:
            await session_manager.metadata(self._server(project, base_url))
        assert session_manager._servers == {}

    async def test_unreachable_url_is_an_error(
        self, session_manager, project, unreachable_url
    ):
        openenv_server = self._server(project, unreachable_url)
        with pytest.raises(OpenEnvError, match="did not answer /metadata"):
            await session_manager.metadata(openenv_server)

    async def test_non_object_is_an_error(self, session_manager, project):
        with serve_in_thread(metadata=[1]) as base_url:
            with pytest.raises(OpenEnvError, match="not a JSON object"):
                await session_manager.metadata(self._server(project, base_url))

    async def test_no_url_is_an_error(self, session_manager, project):
        with pytest.raises(OpenEnvError, match="has no url"):
            await session_manager.metadata(self._server(project, None))

"""OpenEnv sessions: the sessions Kiln opens, resets, drives and settles on an OpenEnv
server, one per episode.

Upstream OpenEnv (https://github.com/openenv/OpenEnv) splits an environment in two:
its `Environment` class is what an environment does (`reset`, `step`, `state`,
`close`), and a *provider* is how you obtain a running one.
Kiln's datamodel class `OpenEnvServer` is neither: it is a saved pointer to an upstream
environment that is already running at `OpenEnvServer.url`, since Kiln does not start or stop
environments today. The session manager here is the session layer plus the bookkeeping
only Kiln needs: keying the trace by the environment's content, recording what graders
will read, and closing sessions. It is also the place that will own launching local
environments when Kiln does that, the way `MCPSessionManager` spawns local MCP servers
and connects to remote ones behind one interface.

An env author writes OpenEnv code and no Kiln code. Every Kiln-side value derives from
what OpenEnv already exposes:

    openenv_version the environment's reported name and version
    metadata        everything `/metadata` reports, including the readme
    refresh         re-read `/metadata`, so a new version on the same URL is seen
    reset_schema    the `reset` JSON schema from `/schema`
    start_episode   open a `/ws` session and `reset(**reset_kwargs)`
    call_tool       `step(CallToolAction)`
    read_state      `state`, leaving the session open
    end_episode     `state`, then close the session
    release         close the session

One session per episode; sessions are closed by `end_episode`, so the record on the
trace is the durable state. A multi-turn conversation keeps its session open between
turns in the manager's `conversations`.

An OpenEnv server holds at most `max_concurrent_envs` sessions at once and publishes that
number only in the error it answers a reset over the limit with. The manager learns it
from that error and from then on opens at most that many episodes on the server at
once: a caller over the limit waits for a session to close instead of failing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx
from pydantic import JsonValue
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from kiln_ai.datamodel.openenv import (
    OpenEnvEpisode,
    OpenEnvReset,
    OpenEnvServer,
    OpenEnvTool,
)
from kiln_ai.openenv.conversations import ConversationSessions

logger = logging.getLogger(__name__)

STEP_TIMEOUT_S = 600.0
"""How long one reset, step or state call may take. Tool calls block the LLM loop, so
this is deliberately generous; an environment enforces its own per-tool timeouts.
A call that stalls the environment's event loop never reaches this ceiling: the
keepalive below closes the session once a ping goes PING_TIMEOUT_S unanswered, so a
stalled loop surfaces as a closed session after roughly two minutes, not a step timeout
at ten."""

PING_INTERVAL_S = 20.0
"""How often the websockets keepalive pings the environment. Stated rather than left to
the library's default so a default that moves cannot silently change what a run
measured."""

PING_TIMEOUT_S = 120.0
"""How long an unanswered ping may go before the keepalive closes the session. An environment
server doing synchronous work stalls its event loop and cannot answer a ping: the
library's 20s timeout would drop every session on the box at once, so this matches the
120s an environment framework's own client allows for it. Stated for the same reason as the
interval above."""

CONNECT_TIMEOUT_S = 30.0
"""How long reading `/metadata` or opening a session may take before the environment
is treated as unreachable."""

CLOSE_TIMEOUT_S = 5.0
"""How long to wait for the environment to close a session after Kiln asks it to."""

MAX_MESSAGE_BYTES = 64 * 1024 * 1024
"""The largest message Kiln accepts from an environment. Generous, because a `state`
can be large, but finite: a runaway environment closes the session with an error
instead of exhausting memory or writing an enormous trace."""

_ERROR_PREVIEW_CHARS = 500

CAPACITY_WAIT_S = 1800.0
"""How long `start_episode` may wait in all for a session to come free on a server that
reported its session limit. Generous, because an episode can hold its session for a
whole multi-turn conversation; finite, so a server that keeps refusing can't stall a run
forever."""

_SLOT_POLL_S = 0.1

_CAPACITY_BACKOFF_MIN_S = 0.25
_CAPACITY_BACKOFF_MAX_S = 5.0

_CLOSED_REPLY_WAIT_S = 0.5
"""How long to look for an answer the environment sent before it closed the session.
Any such answer has already arrived by the time the close is seen."""

_MAX_LOST_CAUSES = 1000
"""How many failed sessions' causes are kept for episodes not yet released."""

_CAPACITY_HINT = (
    " The environment holds max_concurrent_envs sessions at once (OpenEnv's default "
    "is 1). Start the server with a larger max_concurrent_envs, or wait for its "
    "other sessions to end, then try again."
)


class OpenEnvError(RuntimeError):
    """The environment answered a request with an error, or could not be reached."""


class OpenEnvTransientError(OpenEnvError):
    """A failure that may not recur on a fresh session: the connection dropped or
    timed out, or the environment was at its session capacity. The eval runner
    retries these."""


class OpenEnvCapacityError(OpenEnvTransientError):
    """The environment holds as many sessions as it allows and refused another.
    `max_sessions` is the limit it reported, or None when it reported none."""

    def __init__(self, message: str, max_sessions: int | None = None) -> None:
        super().__init__(message)
        self.max_sessions = max_sessions


class OpenEnvRejectedError(OpenEnvError):
    """The environment answered a message with an error. The session is still in
    step, so it stays usable. `server_message` is the environment's own text."""

    def __init__(self, message: str, server_message: str | None = None) -> None:
        super().__init__(message)
        self.server_message = server_message


class OpenEnvSessionLostError(OpenEnvError):
    """The episode's session is gone: it was never opened, already closed, or a
    request on it failed in a way that left it unusable."""


def tool_call_error_ends_session(error: BaseException) -> bool:
    """True when an error from `call_tool` ends the episode's session. Only a
    rejection keeps it: the environment answered, so the session is still in step."""
    return not isinstance(error, OpenEnvRejectedError)


def read_observation_error(error: Any) -> tuple[str | None, str | None, Any]:
    """An observation's `error` as `(message, code, details)`.

    Kiln never rejects a shape here. OpenEnv declares `{error_type, message}` and
    forbids extra keys, so `error_type` is read first; a `code` is read after it, for
    an environment that reports one instead. `details` is whatever a dict carried,
    which a conformant environment has nowhere to put. An error that is not a dict,
    or one with no message, degrades to its own text rather than failing the call."""
    if error is None:
        return None, None, None
    if not isinstance(error, dict):
        return str(error), None, None
    code = error.get("error_type") or error.get("code")
    return (
        str(error.get("message") or error),
        str(code) if code else None,
        error.get("details"),
    )


@dataclass(frozen=True)
class ToolCallOutcome:
    """What one `step(CallToolAction)` came back with.

    An environment that reports an error as a dict has whatever structure it carries
    read out alongside the human-readable message. `error_code` is OpenEnv's own
    `error_type` -- one of `execution_error`, `invalid_args`, `transport_error`,
    `tool_not_found`, `timeout` -- and falls back to a `code` for an environment that
    predates that shape or does not use it. `error_details` is whatever a `details`
    carried, which a conformant environment does not send: `ToolError` forbids extra
    keys, so an environment with a code and details of its own puts them somewhere this field
    does not reach. Neither is a shape Kiln insists on; an error that is not a dict at
    all leaves both None."""

    result: Any
    error: str | None
    reward: float | None
    done: bool
    error_code: str | None = None
    error_details: Any = None


@dataclass(frozen=True)
class OpenEnvMetadata:
    """What an environment reports about itself at `/metadata`. `version` is None when
    the server reports none."""

    name: str
    version: str | None
    description: str | None
    readme_content: str | None


@dataclass
class _ServerInfo:
    base_url: str
    openenv_version: str
    tools: list[OpenEnvTool] | None = None

    @property
    def ws_url(self) -> str:
        scheme, rest = self.base_url.split("://", 1)
        return f"{'wss' if scheme == 'https' else 'ws'}://{rest}/ws"


@dataclass
class _SessionSlots:
    """The episodes Kiln holds open on one OpenEnv server, and how many the server
    allows. `limit` is None until the server refuses a reset and reports its
    `max_sessions`. `waiting` holds one ticket per caller waiting for a slot, in arrival
    order, so slots are handed out first come, first served."""

    held: int = 0
    limit: int | None = None
    waiting: list[object] = field(default_factory=list)

    def has_room_for(self, ticket: object) -> bool:
        if self.limit is None:
            return True
        return self.held + self.waiting.index(ticket) < self.limit


@dataclass
class _Session:
    episode_id: str
    ws: ClientConnection
    slots: _SessionSlots
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    tool_calls: int = 0


class OpenEnvSessionManager:
    """Drives sessions on running OpenEnv environments, for the eval runner and the
    tool proxies.

    What Kiln knows about each environment (its version, tools and session limit) is
    cached per OpenEnv server and re-read when the OpenEnv server's URL changes or
    `refresh` is called. `capacity_wait_s` bounds how long `start_episode` waits for a
    free session."""

    def __init__(
        self,
        step_timeout_s: float = STEP_TIMEOUT_S,
        capacity_wait_s: float = CAPACITY_WAIT_S,
    ) -> None:
        self._step_timeout_s = step_timeout_s
        self._capacity_wait_s = capacity_wait_s
        self._servers: dict[str, _ServerInfo] = {}
        self._server_locks: dict[str, asyncio.Lock] = {}
        self._slots: dict[str, _SessionSlots] = {}
        self._sessions: dict[str, _Session] = {}
        self._lost_causes: dict[str, str] = {}
        """Why each dropped session failed, by episode id, until the episode is
        released."""
        self.conversations = ConversationSessions()
        """Sessions held between the turns of multi-turn conversations."""

    # ---- public ----

    async def openenv_version(self, openenv_server: OpenEnvServer) -> str:
        """Identity of the environment code an episode would run, without starting one.
        One per environment, whatever an episode is reset with. Folded into the trace
        fingerprint: change it and traces regenerate."""
        server = await self._server_for(openenv_server)
        return server.openenv_version

    async def refresh(self, openenv_server: OpenEnvServer) -> None:
        """Re-read the environment's identity, so an environment restarted at a new
        version on the same URL is seen as new. Its tools are re-listed when the
        version changed."""
        await self._server_for(openenv_server, refresh=True)

    async def check_reachable(self, openenv_server: OpenEnvServer) -> None:
        """Read the server's /metadata now, as `openenv_version` does, without caching
        what it reports, so a record can be checked before it is saved.

        Raises OpenEnvError when the record has no url or the server doesn't answer."""
        if not openenv_server.url:
            raise OpenEnvError(_no_url_message(openenv_server))
        await self._connect_remote(openenv_server, openenv_server.url.rstrip("/"))

    async def metadata(self, openenv_server: OpenEnvServer) -> OpenEnvMetadata:
        """What the environment reports at `/metadata`, read fresh on every call.

        Raises OpenEnvError when the record has no url or the server doesn't answer."""
        if not openenv_server.url:
            raise OpenEnvError(_no_url_message(openenv_server))
        meta = await self._read_metadata(openenv_server, openenv_server.url.rstrip("/"))
        return _parse_metadata(meta, openenv_server)

    async def list_tools(
        self, openenv_server: OpenEnvServer, fresh: bool = False
    ) -> list[OpenEnvTool]:
        """The tools the environment serves. Cached per environment version;
        `fresh` re-reads the environment's metadata and tools."""
        server = await self._server_for(openenv_server, refresh=fresh)
        if server.tools is not None and not fresh:
            return server.tools
        async with self._connect(server) as ws:
            data = await self._request(
                ws, {"type": "step", "data": {"type": "list_tools"}}, "observation"
            )
        observation = data.get("observation") or {}
        raw_tools = observation.get("tools") or []
        tools = [
            OpenEnvTool(
                name=str(t.get("name")),
                description=str(t.get("description") or ""),
                input_schema=dict(t.get("input_schema") or t.get("inputSchema") or {}),
            )
            for t in raw_tools
            if isinstance(t, dict) and t.get("name")
        ]
        server.tools = tools
        return tools

    async def reset_schema(
        self, openenv_server: OpenEnvServer
    ) -> dict[str, JsonValue] | None:
        """The JSON schema the environment publishes for its reset arguments, read
        fresh on every call. None when it publishes none. Raises `OpenEnvError` when
        the server can't be reached."""
        if not openenv_server.url:
            raise OpenEnvError(_no_url_message(openenv_server))
        base_url = openenv_server.url.rstrip("/")
        async with httpx.AsyncClient(timeout=CONNECT_TIMEOUT_S) as client:
            return await _reset_schema_at(client, openenv_server, base_url, "/schema")

    async def start_episode(
        self,
        openenv_server: OpenEnvServer,
        reset_kwargs: dict[str, JsonValue],
        *,
        capacity_wait_s: float | None = None,
        replacing: OpenEnvEpisode | None = None,
    ) -> OpenEnvEpisode:
        """Open a session on the environment and reset it with `reset_kwargs`.
        The session stays live until `end_episode` or `release`.

        Once the server has refused a reset for capacity and reported its limit, at most
        that many episodes are open on it at once, and a caller over the limit waits for
        one to end. Raises `OpenEnvCapacityError` when the server refuses without
        reporting a limit, or when no session comes free within `capacity_wait_s`: this
        call's value when given (0 fails at once, for a person waiting on one run), else
        the manager's.

        `replacing` is an episode of the caller's on the same server to close first. Its
        session's slot passes to the new episode, so starting over doesn't put the
        caller back in line behind everyone waiting."""
        if openenv_server.id is None:
            raise ValueError("OpenEnv server must be saved before starting an episode")
        slots = self._slots.setdefault(openenv_server.id, _SessionSlots())
        holds_slot = replacing is not None and await self._hand_over_slot(
            replacing, slots
        )
        try:
            server = await self._server_for(openenv_server)
        except BaseException:
            if holds_slot:
                slots.held -= 1
            raise
        wait_s = self._capacity_wait_s if capacity_wait_s is None else capacity_wait_s
        deadline = time.monotonic() + wait_s
        backoff_s = _CAPACITY_BACKOFF_MIN_S
        while True:
            if not holds_slot:
                await self._take_slot(slots, server, deadline, wait_s)
            holds_slot = False
            try:
                return await self._reset_session(
                    openenv_server.id, server, slots, reset_kwargs
                )
            except OpenEnvCapacityError as e:
                slots.held -= 1
                if e.max_sessions is None:
                    raise
                slots.limit = e.max_sessions
                remaining_s = deadline - time.monotonic()
                if remaining_s <= 0:
                    raise
                # The server can be full of sessions Kiln doesn't hold (another
                # client, a closing session), so a refusal under the limit waits too.
                await asyncio.sleep(min(backoff_s, remaining_s))
                backoff_s = min(backoff_s * 2, _CAPACITY_BACKOFF_MAX_S)
            except BaseException:
                slots.held -= 1
                raise

    async def call_tool(
        self, episode: OpenEnvEpisode, tool_name: str, arguments: dict[str, Any]
    ) -> ToolCallOutcome:
        """Call one of the environment's tools inside a live episode."""
        session = self._sessions.get(episode.episode_id)
        if session is None:
            cause = self._lost_causes.get(episode.episode_id)
            if cause is not None:
                raise OpenEnvSessionLostError(
                    f"The OpenEnv session ended when {cause}. OpenEnv tools can't be "
                    "called again in this run."
                )
            raise OpenEnvSessionLostError(
                f"Episode {episode.episode_id} has no live session; tools "
                "can only be called during generation"
            )
        try:
            async with session.lock:
                # Counted once sent: the environment may act on a call whose reply
                # never arrives.
                session.tool_calls += 1
                data = await self._request(
                    session.ws,
                    {
                        "type": "step",
                        "data": {
                            "type": "call_tool",
                            "tool_name": tool_name,
                            "arguments": arguments,
                        },
                    },
                    "observation",
                )
        except BaseException as e:
            raise await self._session_failure(
                session, e, f"the {tool_name} tool call failed"
            )
        reward = data.get("reward")
        observation = data.get("observation") or {}
        error, error_code, error_details = read_observation_error(
            observation.get("error")
        )
        return ToolCallOutcome(
            result=observation.get("result"),
            error=error,
            reward=float(reward)
            if isinstance(reward, (int, float)) and not isinstance(reward, bool)
            else None,
            done=bool(data.get("done", False)),
            error_code=error_code,
            error_details=error_details,
        )

    def tool_calls(self, episode: OpenEnvEpisode) -> int:
        """How many tool calls have been sent on the episode's live session, including
        ones that failed after sending. 0 when the episode has no live session."""
        session = self._sessions.get(episode.episode_id)
        return session.tool_calls if session is not None else 0

    async def read_state(self, episode: OpenEnvEpisode) -> dict[str, JsonValue]:
        """Read the environment's state inside a live episode, leaving the session
        open. A failure drops the session as `call_tool` does."""
        session = self._sessions.get(episode.episode_id)
        if session is None:
            raise OpenEnvSessionLostError(
                f"Episode {episode.episode_id} has no live session"
            )
        try:
            async with session.lock:
                data = await self._request(session.ws, {"type": "state"}, "state")
        except BaseException as e:
            raise await self._session_failure(
                session, e, "reading the OpenEnv server's state failed"
            )
        return {str(k): v for k, v in data.items()}

    def lost_cause(self, episode: OpenEnvEpisode) -> str | None:
        """Why the episode's session failed and was dropped, as a clause such as "the
        search tool call failed: [error]". None while the session is live, when it
        ended any other way, or after the episode is released."""
        return self._lost_causes.get(episode.episode_id)

    async def end_episode(self, episode: OpenEnvEpisode) -> OpenEnvEpisode:
        """Read the environment's final state and close the session. Returns the
        episode with `final_state` set: the durable record graders read."""
        self._lost_causes.pop(episode.episode_id, None)
        session = self._sessions.pop(episode.episode_id, None)
        if session is None:
            return episode
        try:
            async with session.lock:
                data = await self._request(session.ws, {"type": "state"}, "state")
        finally:
            try:
                await self._end_session(session.ws)
            finally:
                session.slots.held -= 1
        state: dict[str, JsonValue] = {str(k): v for k, v in data.items()}
        return episode.model_copy(update={"final_state": state})

    async def release(self, episode: OpenEnvEpisode) -> None:
        """Close an episode's session without reading its state, e.g. after a
        failed generation."""
        self._lost_causes.pop(episode.episode_id, None)
        session = self._sessions.pop(episode.episode_id, None)
        if session is not None:
            try:
                await self._end_session(session.ws)
            finally:
                session.slots.held -= 1

    async def _hand_over_slot(
        self, episode: OpenEnvEpisode, slots: _SessionSlots
    ) -> bool:
        """Close `episode`'s session. True when its slot is in `slots` and stays held
        for the caller; otherwise the slot is freed and False is returned."""
        self._lost_causes.pop(episode.episode_id, None)
        session = self._sessions.pop(episode.episode_id, None)
        if session is None:
            return False
        keeps_slot = session.slots is slots
        try:
            await self._end_session(session.ws)
        except BaseException:
            session.slots.held -= 1
            raise
        if not keeps_slot:
            session.slots.held -= 1
        return keeps_slot

    def forget(self, episode: OpenEnvEpisode) -> None:
        """Drop the manager's reference to an episode's session without closing it,
        for a session opened on an event loop that can no longer be awaited on. Its
        slot is freed with it."""
        self._lost_causes.pop(episode.episode_id, None)
        session = self._sessions.pop(episode.episode_id, None)
        if session is not None:
            session.slots.held -= 1

    async def shutdown(self) -> None:
        """Close every live session and forget every environment."""
        await self.conversations.close_all()
        sessions = list(self._sessions.values())
        self._sessions.clear()
        self._lost_causes.clear()
        self._servers.clear()
        self._slots.clear()
        await asyncio.gather(*(self._end_session(s.ws) for s in sessions))

    # ---- servers ----

    async def _server_for(
        self, openenv_server: OpenEnvServer, refresh: bool = False
    ) -> _ServerInfo:
        """What Kiln knows about the environment: its address, reported
        identity and content version. Cached per environment; re-read when the environment's URL
        changes or on `refresh`. A refresh that finds the same version keeps the
        cached tools; a new version re-lists them. A re-read forgets the session limit,
        which a restarted server may have changed; the next refusal reports it again."""
        if openenv_server.id is None:
            raise ValueError("OpenEnv server must be saved before it can be used")
        if not openenv_server.url:
            raise OpenEnvError(_no_url_message(openenv_server))
        base_url = openenv_server.url.rstrip("/")
        lock = self._server_locks.setdefault(openenv_server.id, asyncio.Lock())
        async with lock:
            current = self._servers.get(openenv_server.id)
            if current is not None and current.base_url != base_url:
                current = None
            if current is not None and not refresh:
                return current
            server = await self._connect_remote(openenv_server, base_url)
            if (
                current is not None
                and current.openenv_version == server.openenv_version
            ):
                server.tools = current.tools
            self._servers[openenv_server.id] = server
            slots = self._slots.get(openenv_server.id)
            if slots is not None:
                slots.limit = None
            return server

    async def _connect_remote(
        self, openenv_server: OpenEnvServer, base_url: str
    ) -> _ServerInfo:
        metadata = _parse_metadata(
            await self._read_metadata(openenv_server, base_url), openenv_server
        )
        return _ServerInfo(
            base_url=base_url,
            openenv_version=_compose_openenv_version(metadata.name, metadata.version),
        )

    async def _read_metadata(
        self, openenv_server: OpenEnvServer, base_url: str
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=CONNECT_TIMEOUT_S) as client:
            try:
                response = await client.get(f"{base_url}/metadata")
                response.raise_for_status()
                meta = response.json()
            except Exception as e:
                raise OpenEnvError(
                    f"OpenEnv server '{openenv_server.name}' points at {base_url}, which did "
                    f"not answer /metadata: {e}"
                ) from e
        if not isinstance(meta, dict):
            raise OpenEnvError(
                f"OpenEnv server '{openenv_server.name}' points at {base_url}, whose /metadata is not "
                f"a JSON object: {_preview(meta)}"
            )
        return meta

    # ---- sessions ----

    async def _reset_session(
        self,
        openenv_server_id: str,
        server: _ServerInfo,
        slots: _SessionSlots,
        reset_kwargs: dict[str, JsonValue],
    ) -> OpenEnvEpisode:
        episode_id = f"ep_{uuid.uuid4().hex[:16]}"
        ws = await self._open(server)
        try:
            data = await self._request(
                ws,
                {"type": "reset", "data": {**reset_kwargs, "episode_id": episode_id}},
                "observation",
            )
        except BaseException:
            await self._end_session(ws)
            raise
        self._sessions[episode_id] = _Session(episode_id=episode_id, ws=ws, slots=slots)

        reset_metadata: dict[str, JsonValue] = {}
        reported = data.get("metadata")
        if not isinstance(reported, dict):
            reported = (data.get("observation") or {}).get("metadata")
        if isinstance(reported, dict):
            reset_metadata.update({str(k): v for k, v in reported.items()})
        return OpenEnvEpisode(
            reset=OpenEnvReset(
                openenv_server_id=openenv_server_id, reset_kwargs=reset_kwargs
            ),
            episode_id=episode_id,
            openenv_version=server.openenv_version,
            reset_metadata=reset_metadata,
        )

    async def _take_slot(
        self,
        slots: _SessionSlots,
        server: _ServerInfo,
        deadline: float,
        wait_s: float,
    ) -> None:
        """Wait until the server has room for one more of Kiln's episodes, then count
        it as held. Polls rather than waiting on an asyncio primitive: the shared
        manager outlives event loops, and those primitives bind to the first loop that
        waits on them."""
        ticket = object()
        slots.waiting.append(ticket)
        try:
            while not slots.has_room_for(ticket):
                remaining_s = deadline - time.monotonic()
                if remaining_s <= 0:
                    waited = (
                        f"none came free within {wait_s:g}s."
                        if wait_s > 0
                        else "all of them are in use."
                    )
                    raise OpenEnvCapacityError(
                        f"{server.base_url} holds {slots.limit} sessions at once, and "
                        f"{waited}{_CAPACITY_HINT}",
                        max_sessions=slots.limit,
                    )
                await asyncio.sleep(min(_SLOT_POLL_S, remaining_s))
            slots.held += 1
        finally:
            slots.waiting.remove(ticket)

    async def _open(self, server: _ServerInfo) -> ClientConnection:
        try:
            return await connect(
                server.ws_url,
                max_size=MAX_MESSAGE_BYTES,
                open_timeout=CONNECT_TIMEOUT_S,
                ping_interval=PING_INTERVAL_S,
                ping_timeout=PING_TIMEOUT_S,
            )
        except (OSError, ConnectionClosed, asyncio.TimeoutError) as e:
            raise OpenEnvTransientError(
                f"Could not open a session on {server.base_url}: {e}"
            ) from e
        except WebSocketException as e:
            raise OpenEnvError(
                f"{server.base_url} refused a session; is it an OpenEnv server? {e}"
            ) from e

    @asynccontextmanager
    async def _connect(self, server: _ServerInfo) -> AsyncIterator[ClientConnection]:
        """A short-lived session for one request, ended however the request went."""
        ws = await self._open(server)
        try:
            yield ws
        finally:
            await self._end_session(ws)

    async def _send(self, ws: ClientConnection, message: dict[str, Any]) -> None:
        await ws.send(json.dumps(message, ensure_ascii=False))

    async def _request(
        self, ws: ClientConnection, message: dict[str, Any], expected_type: str
    ) -> dict[str, Any]:
        """Send one message and return the response's `data`. An error response
        raises `OpenEnvRejectedError`; a dropped or silent connection raises
        `OpenEnvTransientError`; any other reply, including one of the wrong type,
        raises `OpenEnvError`."""
        kind = message.get("type")
        try:
            await self._send(ws, message)
            raw = await asyncio.wait_for(ws.recv(), timeout=self._step_timeout_s)
        except ConnectionClosed as e:
            if kind == "reset":
                raise await self._closed_on_reset(ws, e) from e
            raise OpenEnvTransientError(
                f"The environment closed the session: {e}."
            ) from e
        except asyncio.TimeoutError as e:
            raise OpenEnvTransientError(
                f"The environment did not answer a '{kind}' message "
                f"within {self._step_timeout_s:g}s"
            ) from e
        try:
            response = json.loads(raw)
        except json.JSONDecodeError as e:
            raise OpenEnvError(
                f"The environment sent invalid JSON: {_preview(raw)}"
            ) from e
        if not isinstance(response, dict):
            raise OpenEnvError(
                f"The environment sent an unexpected message: {_preview(raw)}"
            )
        data = response.get("data")
        response_type = response.get("type")
        if response_type == "error":
            raise _rejection_error(kind, data)
        if response_type != expected_type:
            raise OpenEnvError(
                f"The environment answered a '{kind}' message with a "
                f"'{response_type}' message, not '{expected_type}'"
            )
        return data if isinstance(data, dict) else {}

    async def _closed_on_reset(
        self, ws: ClientConnection, closed: ConnectionClosed
    ) -> OpenEnvError:
        """The error for a session that closed on a reset. OpenEnv answers a session
        over capacity with an error and then closes the socket, often before the reset
        is sent: the error, and the limit it reports, are read from what arrived before
        the close. A server that closes without answering is treated as full too."""
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=_CLOSED_REPLY_WAIT_S)
            response = json.loads(raw)
        except (ConnectionClosed, asyncio.TimeoutError, json.JSONDecodeError):
            response = None
        if isinstance(response, dict) and response.get("type") == "error":
            error = _rejection_error("reset", response.get("data"))
            if isinstance(error, OpenEnvCapacityError):
                return error
        return OpenEnvCapacityError(
            f"The environment closed the session: {closed}.{_CAPACITY_HINT}"
        )

    async def _end_session(self, ws: ClientConnection) -> None:
        """Tell the environment the session is over and wait for it to close the
        socket. OpenEnv frees the session's slot before it closes the socket, so
        waiting guarantees the slot is free before the next reset; on a server that
        holds one session, a bare close could leave the next reset over capacity.
        Every path that drops a session goes through here, including failures and
        shutdown; the socket is closed regardless."""
        try:
            await self._send(ws, {"type": "close"})
            await asyncio.wait_for(ws.wait_closed(), timeout=CLOSE_TIMEOUT_S)
        except (ConnectionClosed, asyncio.TimeoutError, OSError):
            pass
        finally:
            await self._close_quietly(ws)

    async def _session_failure(
        self, session: _Session, error: BaseException, failure: str
    ) -> BaseException:
        """Drop the session unless the environment rejected the message, and return
        the error to raise. Any other `Exception` becomes `OpenEnvSessionLostError`, so
        callers that check for environment errors see that the session ended;
        cancellation and other `BaseException`s are returned as they are."""
        if tool_call_error_ends_session(error):
            # A late answer to this message would be read as the answer to the next
            # one: OpenEnv responses carry no request id. The session is dropped so
            # nothing reads from it again.
            held = self._sessions.pop(session.episode_id, None) is not None
            if isinstance(error, Exception):
                self._record_lost_cause(
                    session.episode_id, f"{failure}: {_preview(str(error))}"
                )
            try:
                await self._close_quietly(session.ws)
            finally:
                if held:
                    session.slots.held -= 1
        if isinstance(error, Exception) and not isinstance(error, OpenEnvError):
            lost = OpenEnvSessionLostError(
                f"The session for episode {session.episode_id} failed: {error}"
            )
            lost.__cause__ = error
            return lost
        return error

    def _record_lost_cause(self, episode_id: str, cause: str) -> None:
        self._lost_causes[episode_id] = cause
        if len(self._lost_causes) > _MAX_LOST_CAUSES:
            del self._lost_causes[next(iter(self._lost_causes))]

    async def _close_quietly(self, ws: ClientConnection) -> None:
        try:
            await ws.close()
        except Exception:
            pass


_shared: OpenEnvSessionManager | None = None


def shared_session_manager() -> OpenEnvSessionManager:
    """The process-wide session manager, so what Kiln knows about each environment is read
    once and reused across eval runs."""
    global _shared
    if _shared is None:
        _shared = OpenEnvSessionManager()
    return _shared


def shared_conversation_sessions() -> ConversationSessions:
    """The sessions the process-wide session manager holds between conversation turns."""
    return shared_session_manager().conversations


async def shutdown_shared_session_manager() -> None:
    """Close the process-wide session manager's sessions; the next call to
    `shared_session_manager` starts a fresh one."""
    global _shared
    if _shared is not None:
        await _shared.shutdown()
        _shared = None


# ---- helpers ----


def _compose_openenv_version(name: str, version: str | None) -> str:
    """The environment's identity as it reports it, readable on a trace: a run keyed by
    `helpdesk_toy@1.0.0` says what produced its state.

    Kiln trusts a version to be immutable, the way it trusts an input id: an
    environment that changes without bumping its version has old traces reused against
    it. OpenEnv's default `get_metadata()` reports the class name and version `1.0.0`
    for every environment, so an environment used with Kiln should override
    `get_metadata()` and bump its version whenever its behaviour changes. One that
    reports no version is keyed by its name alone and never regenerates."""
    return f"{name}@{version}" if version else name


def _no_url_message(openenv_server: OpenEnvServer) -> str:
    return (
        f"OpenEnv server '{openenv_server.name}' has no url. Kiln does not start "
        "environments: run the OpenEnv server yourself and set its "
        "url to it (e.g. http://127.0.0.1:8000)."
    )


async def _reset_schema_at(
    client: httpx.AsyncClient,
    openenv_server: OpenEnvServer,
    base_url: str,
    path: str,
) -> dict[str, JsonValue] | None:
    """The `reset` object of the JSON object served at `path`, or None when the path
    is missing, isn't JSON, or has no `reset` object."""
    try:
        response = await client.get(f"{base_url}{path}")
    except httpx.TransportError as e:
        raise OpenEnvError(
            f"OpenEnv server '{openenv_server.name}' points at {base_url}, which did "
            f"not answer {path}: {e}"
        ) from e
    if not response.is_success:
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    reset = body.get("reset") if isinstance(body, dict) else None
    return reset if isinstance(reset, dict) else None


def _parse_metadata(
    meta: dict[str, Any], openenv_server: OpenEnvServer
) -> OpenEnvMetadata:
    version = meta.get("version")
    return OpenEnvMetadata(
        name=str(meta.get("name") or openenv_server.name),
        version=str(version) if version is not None else None,
        description=_string_or_none(meta.get("description")),
        readme_content=_string_or_none(meta.get("readme_content")),
    )


def _rejection_error(kind: Any, data: Any) -> OpenEnvError:
    """The error for an environment's `error` answer to a `kind` message."""
    detail = data.get("message") if isinstance(data, dict) else data
    code = data.get("code") if isinstance(data, dict) else None
    rejection = f"The environment rejected a '{kind}' message: {_preview(detail)}"
    if str(code).lower() == "capacity_reached":
        return OpenEnvCapacityError(
            rejection + _CAPACITY_HINT, max_sessions=_reported_session_limit(data)
        )
    return OpenEnvRejectedError(rejection, server_message=_preview(detail))


def _reported_session_limit(data: Any) -> int | None:
    """The `max_sessions` an OpenEnv capacity error reports, or None when it reports
    no usable one."""
    limit = data.get("max_sessions") if isinstance(data, dict) else None
    if isinstance(limit, int) and not isinstance(limit, bool) and limit >= 1:
        return limit
    return None


def _string_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _preview(value: Any) -> str:
    text = value if isinstance(value, str) else repr(value)
    if len(text) <= _ERROR_PREVIEW_CHARS:
        return text
    return f"{text[:_ERROR_PREVIEW_CHARS]}... ({len(text)} chars)"

"""Tests for the shared parent-side sandbox bridge.

Parent-side tests (NestedToolServer, module surface) use fake tool doubles and a
collecting responses stand-in. The ``run_bridged_child`` tests spawn real children
via the stdlib child entry point (``sandbox.worker.child_main``), mirroring the
existing ``test_code_tool_execution.py`` style.
"""

import asyncio
import multiprocessing
import threading
from unittest.mock import patch

import pytest

from kiln_ai.adapters.errors import KilnRunError
from kiln_ai.datamodel.project import Project
from kiln_ai.sandbox.worker import child_main
from kiln_ai.tools import sandbox_bridge
from kiln_ai.tools.base_tool import (
    KilnToolInterface,
    ToolCallDefinition,
    ToolCallResult,
)
from kiln_ai.tools.sandbox_bridge import (
    _BRIDGE_EXECUTOR_MAX_WORKERS,
    CODE_SANDBOX_MAX_CONCURRENCY,
    BridgeResult,
    NestedToolServer,
    ToolCallLogEntry,
    _close_queues,
    _depth,
    _example_kwargs,
    _get_bridge_executor,
    _poll_get,
    _render_params_schema,
    describe_crash,
    run_bridged_child,
)
from kiln_ai.utils.usage import MessageUsage

REGISTRY_PATH = "kiln_ai.tools.tool_registry.tool_from_id_and_project"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeTool(KilnToolInterface):
    """Minimal tool double. ``fn_name`` intentionally differs from the tool_id slug."""

    def __init__(
        self,
        tool_id: str,
        fn_name: str,
        fn_desc: str = "fake",
        params: dict | None = None,
        result: ToolCallResult | None = None,
    ):
        self._id = tool_id
        self._name = fn_name
        self._desc = fn_desc
        self._params = params or {"type": "object", "properties": {}}
        self._result = result or ToolCallResult(output="ok")

    async def id(self):
        return self._id

    async def name(self):
        return self._name

    async def description(self):
        return self._desc

    async def toolcall_definition(self) -> ToolCallDefinition:
        return {
            "type": "function",
            "function": {
                "name": self._name,
                "description": self._desc,
                "parameters": self._params,
            },
        }

    async def run(self, context=None, **kwargs) -> ToolCallResult:
        return self._result


class _FailingRunTool(_FakeTool):
    """A tool that is a model run and fails after it spent."""

    async def run(self, context=None, **kwargs) -> ToolCallResult:
        spent: MessageUsage = MessageUsage(input_tokens=7, cost=0.07)
        raise KilnRunError(
            message="sub-task failed",
            partial_trace=[{"role": "assistant", "content": "x", "usage": spent}],
            original=RuntimeError("sub-task failed"),
            usage=spent,
        )


class _CollectingResponses:
    """Stand-in for the responses queue — records ``put`` payloads."""

    def __init__(self):
        self.messages: list[dict] = []

    def put(self, msg: dict) -> None:
        self.messages.append(msg)


def _make_project(tmp_path) -> Project:
    p = Project(name="test_project", path=tmp_path / "project")
    p.save_to_file()
    return p


def _spawn_queues():
    ctx = multiprocessing.get_context("spawn")
    return ctx.Queue(), ctx.Queue()


# ---------------------------------------------------------------------------
# Module surface
# ---------------------------------------------------------------------------


def test_shared_concurrency_bound_is_16():
    assert CODE_SANDBOX_MAX_CONCURRENCY == 16


@pytest.mark.parametrize(
    "exit_code, expected",
    [
        # A clean or absent exit code is not a crash -- the child simply returned
        # without ever putting a result on the queue.
        (0, "Scorer exited without returning results"),
        (None, "Scorer exited without returning results"),
        (1, "Scorer crashed (exit code 1)"),
        (7, "Scorer crashed (exit code 7)"),
        (-9, "Scorer crashed (exit code -9)"),
    ],
)
def test_describe_crash_wording(exit_code, expected):
    """One wording for four call sites, so it is pinned in one place."""
    assert describe_crash("Scorer", exit_code) == expected


def test_bridge_result_delegates_its_crash_description():
    result = BridgeResult(crashed=True, exit_code=0)
    assert result.crash_description("Code tool 'x'") == (
        "Code tool 'x' exited without returning results"
    )
    assert BridgeResult(crashed=True, exit_code=3).crash_description("Scorer") == (
        "Scorer crashed (exit code 3)"
    )


def test_bridge_result_defaults():
    r = BridgeResult()
    assert r.result_msg is None
    assert r.timed_out is False
    assert r.crashed is False
    assert r.exit_code is None
    assert r.stdout == ""
    assert r.stderr == ""
    assert r.duration_ms == 0


def test_render_params_schema():
    schema = {
        "type": "object",
        "properties": {"a": {"type": "number"}, "b": {"type": "string"}},
        "required": ["a"],
    }
    rendered = _render_params_schema(schema)
    assert "a: number (required)" in rendered
    assert "b: string (optional)" in rendered


def test_render_params_schema_empty():
    assert _render_params_schema({"type": "object", "properties": {}}) == (
        "(no parameters)"
    )


def test_example_kwargs():
    schema = {"type": "object", "properties": {"a": {}, "b": {}}}
    assert _example_kwargs(schema) == "a=..., b=..."


def test_poll_get_empty_returns_none():
    requests, responses = _spawn_queues()
    try:
        assert _poll_get(requests) is None
    finally:
        _close_queues(requests, responses)


def test_close_queues_is_idempotent_and_safe():
    requests, responses = _spawn_queues()
    _close_queues(requests, responses)
    # Second close (already closed) must not raise.
    _close_queues(requests, responses)


# ---------------------------------------------------------------------------
# NestedToolServer
# ---------------------------------------------------------------------------


class TestNestedToolServer:
    @pytest.mark.asyncio
    async def test_name_map_uses_tool_name_not_slug(self, tmp_path):
        project = _make_project(tmp_path)
        fake = _FakeTool("kiln_tool::add_numbers", "fake_add")
        server = NestedToolServer(
            allowlist=["kiln_tool::add_numbers"],
            project=project,
            task=None,
            context=None,
        )
        with patch(REGISTRY_PATH, return_value=fake):
            name_map = await server.name_map()
        assert name_map == {"fake_add": ["kiln_tool::add_numbers"]}

    @pytest.mark.asyncio
    async def test_tools_info(self, tmp_path):
        project = _make_project(tmp_path)
        params = {"type": "object", "properties": {"a": {"type": "number"}}}
        fake = _FakeTool(
            "kiln_tool::add_numbers", "fake_add", fn_desc="adds", params=params
        )
        server = NestedToolServer(
            allowlist=["kiln_tool::add_numbers"],
            project=project,
            task=None,
            context=None,
        )
        with patch(REGISTRY_PATH, return_value=fake):
            info = await server.tools_info()
        assert info == [
            {
                "name": "fake_add",
                "description": "adds",
                "parameters_schema": params,
            }
        ]

    @pytest.mark.asyncio
    async def test_serve_tool_call_success_and_records(self, tmp_path):
        project = _make_project(tmp_path)
        fake = _FakeTool(
            "kiln_tool::add_numbers", "fake_add", result=ToolCallResult(output="42")
        )
        log: list[ToolCallLogEntry] = []
        server = NestedToolServer(
            allowlist=["kiln_tool::add_numbers"],
            project=project,
            task=None,
            context=None,
            recorder=log.append,
        )
        responses = _CollectingResponses()
        msg = {
            "type": "tool_call",
            "call_id": 1,
            "tool_name": "fake_add",
            "arguments": {},
        }
        with patch(REGISTRY_PATH, return_value=fake):
            await server.serve(msg, responses)

        assert responses.messages == [{"type": "tool_result", "call_id": 1, "ok": "42"}]
        assert len(log) == 1
        assert log[0].tool_name == "fake_add"
        assert log[0].is_error is False
        assert log[0].output_preview == "42"

    @pytest.mark.asyncio
    async def test_serve_not_allowed_lists_available(self, tmp_path):
        project = _make_project(tmp_path)
        fake = _FakeTool("kiln_tool::add_numbers", "fake_add")
        log: list[ToolCallLogEntry] = []
        server = NestedToolServer(
            allowlist=["kiln_tool::add_numbers"],
            project=project,
            task=None,
            context=None,
            recorder=log.append,
        )
        responses = _CollectingResponses()
        msg = {
            "type": "tool_call",
            "call_id": 2,
            "tool_name": "missing_tool",
            "arguments": {},
        }
        with patch(REGISTRY_PATH, return_value=fake):
            await server.serve(msg, responses)

        assert len(responses.messages) == 1
        err = responses.messages[0]["error"]
        assert err["kind"] == "not_allowed"
        assert err["available"] == ["fake_add"]
        assert log[0].is_error is True

    @pytest.mark.asyncio
    async def test_serve_says_why_openenv_tool_is_unavailable(self, tmp_path):
        """Outside an episode an environment tool does not resolve; a call to it gets the
        reason, while other unknown names keep the plain not-allowed error."""
        project = _make_project(tmp_path)
        log: list[ToolCallLogEntry] = []
        server = NestedToolServer(
            allowlist=["kiln_tool::openenv::openenv1::sql_query"],
            project=project,
            task=None,
            context=None,
            recorder=log.append,
        )
        responses = _CollectingResponses()
        for call_id, tool_name in [(1, "sql_query"), (2, "other")]:
            msg = {
                "type": "tool_call",
                "call_id": call_id,
                "tool_name": tool_name,
                "arguments": {},
            }
            await server.serve(msg, responses)

        openenv_err, other_err = (m["error"] for m in responses.messages)
        assert openenv_err["kind"] == "not_allowed"
        assert openenv_err["message"].startswith(
            "Tool 'sql_query' is not available: OpenEnv tool "
            "kiln_tool::openenv::openenv1::sql_query can only be used while an episode"
        )
        assert (
            other_err["message"]
            == "Tool 'other' is not available. Available tools: []."
        )
        assert [entry.output_preview for entry in log] == [
            openenv_err["message"],
            "not allowed",
        ]

    @pytest.mark.asyncio
    async def test_serve_list_tools(self, tmp_path):
        project = _make_project(tmp_path)
        fake = _FakeTool("kiln_tool::add_numbers", "fake_add", fn_desc="adds")
        server = NestedToolServer(
            allowlist=["kiln_tool::add_numbers"],
            project=project,
            task=None,
            context=None,
        )
        responses = _CollectingResponses()
        with patch(REGISTRY_PATH, return_value=fake):
            await server.serve({"type": "list_tools", "call_id": 3}, responses)

        assert len(responses.messages) == 1
        reply = responses.messages[0]
        assert reply["call_id"] == 3
        assert reply["ok_list"][0]["name"] == "fake_add"


# ---------------------------------------------------------------------------
# run_bridged_child (real spawns)
# ---------------------------------------------------------------------------


def _empty_server(tmp_path) -> NestedToolServer:
    project = _make_project(tmp_path)
    return NestedToolServer(allowlist=[], project=project, task=None, context=None)


class _RecordingExecutor:
    """Wraps the real bridge pool and records what was submitted through it.

    Anything the pump sends to asyncio's default executor instead bypasses this
    wrapper entirely, so a site that regresses to ``run_in_executor(None, ...)``
    simply goes missing from ``submitted``.
    """

    def __init__(self, inner):
        self._inner = inner
        self.submitted: list[str] = []

    def submit(self, fn, *args, **kwargs):
        self.submitted.append(getattr(fn, "__name__", repr(fn)))
        return self._inner.submit(fn, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._inner, name)


class TestBridgeExecutor:
    def test_bridge_executor_is_a_bounded_singleton(self):
        """One pool for the whole process, so threads cannot accumulate per run."""
        first = _get_bridge_executor()
        second = _get_bridge_executor()
        assert first is second
        assert _BRIDGE_EXECUTOR_MAX_WORKERS >= CODE_SANDBOX_MAX_CONCURRENCY
        assert first._max_workers == _BRIDGE_EXECUTOR_MAX_WORKERS

    async def _run_recording(self, tmp_path, code, timeout_s, cancel=False):
        """Run one bridged child through its own recorder and return what it used."""
        recorder = _RecordingExecutor(_get_bridge_executor())
        with patch.object(
            sandbox_bridge, "_get_bridge_executor", return_value=recorder
        ):
            call = run_bridged_child(
                target=child_main,
                args=(code, {"x": "a"}),
                timeout_s=timeout_s,
                server=_empty_server(tmp_path),
            )
            if not cancel:
                result = await call
            else:
                task = asyncio.ensure_future(call)
                # Let the child spawn and the pump start polling before pulling out.
                await asyncio.sleep(0.5)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                result = None
        return result, recorder.submitted

    # Each scenario gets its own recorder and its own assertions, because each
    # reaches exactly one of the three `p.join` sites. A single suite-wide
    # "join in submitted" is satisfied by any one of them, so two could regress to
    # the default executor unnoticed.
    @pytest.mark.asyncio
    async def test_result_path_uses_the_bridge_pool_for_spawn_poll_and_join(
        self, tmp_path
    ):
        result, submitted = await self._run_recording(
            tmp_path, 'def run(x):\n    return "ok"\n', 10
        )
        assert result is not None and result.result_msg is not None
        assert "start_process_with_light_main" in submitted, sorted(set(submitted))
        assert "_poll_get" in submitted, sorted(set(submitted))
        assert "join" in submitted, sorted(set(submitted))

    @pytest.mark.asyncio
    async def test_timeout_path_joins_through_the_bridge_pool(self, tmp_path):
        result, submitted = await self._run_recording(
            tmp_path, "import time\ndef run(x):\n    time.sleep(30)\n", 0.3
        )
        assert result is not None and result.timed_out is True
        assert "start_process_with_light_main" in submitted, sorted(set(submitted))
        assert "_poll_get" in submitted, sorted(set(submitted))
        assert "join" in submitted, sorted(set(submitted))

    @pytest.mark.asyncio
    async def test_cancellation_joins_through_the_bridge_pool(self, tmp_path):
        """The `finally` join, reached only when the caller walks away mid-run."""
        _, submitted = await self._run_recording(
            tmp_path,
            "import time\ndef run(x):\n    time.sleep(30)\n",
            30,
            cancel=True,
        )
        assert "start_process_with_light_main" in submitted, sorted(set(submitted))
        assert "join" in submitted, sorted(set(submitted))

    @pytest.mark.asyncio
    async def test_pump_never_polls_on_the_default_executor(self, tmp_path):
        """Belt and braces on the polling site, asserted by thread name."""
        polling_threads: list[str] = []
        real_poll_get = sandbox_bridge._poll_get

        def spy(q):
            polling_threads.append(threading.current_thread().name)
            return real_poll_get(q)

        with patch.object(sandbox_bridge, "_poll_get", spy):
            result = await run_bridged_child(
                target=child_main,
                args=('def run(x):\n    return "polled"\n', {"x": "a"}),
                timeout_s=10,
                server=_empty_server(tmp_path),
            )

        assert result.result_msg is not None
        assert polling_threads, "expected the pump to poll at least once"
        assert all(
            name.startswith("kiln-sandbox-bridge") for name in polling_threads
        ), f"polled on non-bridge threads: {sorted(set(polling_threads))}"


class TestRunBridgedChild:
    @pytest.mark.asyncio
    async def test_result_message_returned_raw(self, tmp_path):
        result = await run_bridged_child(
            target=child_main,
            args=('def run(x):\n    return "hi " + x\n', {"x": "there"}),
            timeout_s=10,
            server=_empty_server(tmp_path),
        )
        assert result.timed_out is False
        assert result.crashed is False
        assert result.result_msg is not None
        assert result.result_msg["ok"] == "hi there"

    @pytest.mark.asyncio
    async def test_crash_reports_exit_code(self, tmp_path):
        result = await run_bridged_child(
            target=child_main,
            args=("import os\ndef run(x):\n    os._exit(4)\n", {"x": "a"}),
            timeout_s=10,
            server=_empty_server(tmp_path),
        )
        assert result.crashed is True
        assert result.exit_code == 4
        assert result.result_msg is None

    @pytest.mark.asyncio
    async def test_timeout_kills_child(self, tmp_path):
        result = await run_bridged_child(
            target=child_main,
            args=("import time\ndef run(x):\n    time.sleep(30)\n", {"x": "a"}),
            timeout_s=0.3,
            server=_empty_server(tmp_path),
        )
        assert result.timed_out is True
        assert result.result_msg is None

    @pytest.mark.asyncio
    async def test_depth_cap_returns_error_without_spawn(self, tmp_path):
        token = _depth.set(10)
        try:
            result = await run_bridged_child(
                target=child_main,
                args=('def run(x):\n    return "should not run"\n', {"x": "a"}),
                timeout_s=10,
                server=_empty_server(tmp_path),
            )
        finally:
            _depth.reset(token)
        assert result.result_msg == {
            "error": "maximum nested code execution depth exceeded — check for a cycle"
        }
        assert result.timed_out is False
        assert result.crashed is False


class TestNestedToolServerUsage:
    @pytest.mark.asyncio
    async def test_sums_the_usage_tools_report_and_a_failed_run_spent(self, tmp_path):
        project = _make_project(tmp_path)
        paid = _FakeTool(
            "kiln_tool::add_numbers",
            "paid",
            result=ToolCallResult(
                output="42", usage=MessageUsage(input_tokens=10, cost=0.01)
            ),
        )
        failing = _FailingRunTool("kiln_tool::subtract_numbers", "failing")
        free = _FakeTool("kiln_tool::multiply_numbers", "free")
        tools = {t._id: t for t in (paid, failing, free)}
        server = NestedToolServer(
            allowlist=list(tools),
            project=project,
            task=None,
            context=None,
        )
        assert server.usage is None

        with patch(REGISTRY_PATH, side_effect=lambda tool_id, *a, **k: tools[tool_id]):
            for call_id, name in enumerate(["paid", "paid", "failing", "free"]):
                await server.serve(
                    {
                        "type": "tool_call",
                        "call_id": call_id,
                        "tool_name": name,
                        "arguments": {},
                    },
                    _CollectingResponses(),
                )

        assert server.usage is not None
        assert server.usage.input_tokens == 27
        assert server.usage.cost == pytest.approx(0.09)


class _StubbornServer(NestedToolServer):
    """Serves every request by waiting; on cancellation it keeps the bridge in
    its grace wait until `release` is set."""

    def __init__(self, tmp_path):
        super().__init__(
            allowlist=[], project=_make_project(tmp_path), task=None, context=None
        )
        self.serving = asyncio.Event()
        self.release = asyncio.Event()

    async def serve(self, msg, responses) -> None:
        self.serving.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            await self.release.wait()
            raise


@pytest.mark.asyncio
async def test_a_second_cancellation_during_the_grace_wait_still_kills_the_child(
    tmp_path,
):
    server = _StubbornServer(tmp_path)
    started: list = []
    real_start = sandbox_bridge.start_process_with_light_main

    def start_and_keep(p) -> None:
        started.append(p)
        real_start(p)

    with patch.object(sandbox_bridge, "start_process_with_light_main", start_and_keep):
        bridge = asyncio.create_task(
            run_bridged_child(
                target=child_main,
                args=(
                    "from kiln import tools\ndef run(x):\n    return tools.anything()\n",
                    {"x": "a"},
                ),
                timeout_s=30,
                server=server,
            )
        )
        await asyncio.wait_for(server.serving.wait(), timeout=30)
        bridge.cancel()
        # The bridge is now in its grace wait for the call that ignores the cancel.
        await asyncio.sleep(0.2)
        assert not bridge.done()
        bridge.cancel()
        await asyncio.wait([bridge])

    (child,) = started
    try:
        await asyncio.to_thread(child.join, 5)
        assert child.exitcode is not None, "The sandbox child is still running"
    finally:
        if child.is_alive():
            child.kill()
            await asyncio.to_thread(child.join, 5)
        server.release.set()
        await asyncio.sleep(0)

"""Kiln liveness, through the check and the guided and unattended startup flows."""

import asyncio
import json

import httpx
import pytest
import respx
from onboarding_fakes import (
    ADVANCED_PROMPT,
    ANSWERED,
    FOLDER,
    HOST,
    KEEP_AND_START,
    PROG,
    PROJECT_ID,
    START_PROMPT,
    TASK_ID,
    RouteKiln,
    ScriptedTerminal,
    flags,
    one_project_routes,
    responses,
    runner_for,
)

from kiln_harness_tuner import __version__
from kiln_harness_tuner.cli import build_parser, load_model_policy
from kiln_harness_tuner.kiln import KilnAPIError, KilnClient, KilnTransportError
from kiln_harness_tuner.onboarding.errors import OnboardingError, OnboardingStopped
from kiln_harness_tuner.onboarding.flow import kiln_runner, prepare_start
from kiln_harness_tuner.onboarding.kiln_check import (
    PING_TIMEOUT_SECS,
    check_kiln,
)

NOT_RUNNING = (
    "Kiln isn't running at http://localhost:8757",
    (
        "The tuner works through the Kiln app, so Kiln has to be open on this"
        " computer.",
        "  1. Install Kiln if you don't have it: https://kiln.app/download",
        "  2. Open the Kiln app and wait for its window to appear.",
        "Kiln on another port? Exit and pass --kiln-host http://localhost:<port>.",
    ),
)
KILN_CHECK_PATHS = ("/ping", "/openapi.json")
DOWNLOAD = "https://kiln.app/download"


def make_kiln(ping: object = "pong") -> RouteKiln:
    return RouteKiln(
        {
            **one_project_routes(),
            ("GET", "/ping"): ping,
        }
    )


def check_paths(kiln: RouteKiln) -> list[str]:
    """The Kiln check's own calls, without the later checks' reads."""
    return [path for path in kiln.paths() if path in KILN_CHECK_PATHS]


def start(kiln: RouteKiln, terminal: ScriptedTerminal, host: str = HOST):
    """`prepare_start` with every project flag and core question given, so a
    guided start that gets past the Kiln check asks only the Advanced menu,
    kept, and whether to start, and starts."""
    args = flags(PROJECT_ID, TASK_ID, FOLDER, kiln_host=host)
    if terminal.interactive:
        terminal.answers += KEEP_AND_START
    returned = prepare_start(
        args,
        ANSWERED,
        prog=PROG,
        option_dests=build_parser().option_dests,
        policy_loader=load_model_policy,
        terminal=terminal,
        runner=runner_for(kiln),
    )
    assert returned is args
    return returned


def refused() -> KilnTransportError:
    return KilnTransportError("GET /ping failed after 1 attempts: ConnectError")


def test_a_running_kiln_passes_with_its_step_line():
    kiln = make_kiln()
    terminal = ScriptedTerminal()
    start(kiln, terminal)
    assert terminal.welcomes == [
        (
            "Kiln Harness Tuner",
            __version__,
            "Automatically improves an AI agent by tuning its harness: the"
            " prompt, model, tools, skills and settings around it.",
        )
    ]
    assert terminal.steps[0] == ("ok", "Kiln", f"{__version__} at {HOST}")
    assert terminal.busy_texts[0] == "Checking Kiln at http://localhost:8757…"
    assert terminal.blocks == [] and terminal.err == []
    assert terminal.questions == [ADVANCED_PROMPT, START_PROMPT]
    assert check_paths(kiln) == ["/ping"]


def test_unattended_start_stops_before_project_selection_if_mcp_is_unavailable():
    kiln = make_kiln()
    kiln.version = None
    terminal = ScriptedTerminal(interactive=False)
    with pytest.raises(
        OnboardingError, match="Kiln Desktop release through MCP"
    ) as error:
        start(kiln, terminal)
    assert f"{HOST}/mcp/tuner_review" in str(error.value)
    assert f"Start Kiln Desktop {__version__}" in str(error.value)
    assert kiln.paths() == ["/ping"]
    assert terminal.steps == []


@pytest.mark.parametrize(
    "reported, expected_title",
    [
        (None, "Could not verify the Kiln Desktop release through MCP"),
        ("0.0.1", "The Kiln Desktop release does not match the tuner"),
    ],
)
def test_interactive_start_retries_the_handshake(reported, expected_title):
    kiln = make_kiln()
    kiln.version = reported

    def switch_desktop_and_retry():
        assert kiln.paths() == ["/ping"]
        kiln.version = __version__
        return "r"

    terminal = ScriptedTerminal([switch_desktop_and_retry])
    start(kiln, terminal)
    assert [title for title, _ in terminal.blocks] == [expected_title]
    assert terminal.problem_menus == [("r", "x")]
    assert terminal.steps[0] == ("ok", "Kiln", f"{__version__} at {HOST}")


def test_kiln_not_running_check_again_succeeds():
    kiln = make_kiln(ping=responses(refused(), "pong"))
    terminal = ScriptedTerminal(["r"])
    start(kiln, terminal)
    assert terminal.blocks == [NOT_RUNNING]
    assert terminal.problem_menus == [("r", "d", "x")]
    assert terminal.busy_texts[:2] == ["Checking Kiln at http://localhost:8757…"] * 2
    assert terminal.steps[0][:2] == ("ok", "Kiln")
    assert check_paths(kiln) == ["/ping", "/ping"]


def test_a_check_again_that_still_fails_shows_the_block_again():
    kiln = make_kiln(ping=responses(refused(), refused(), "pong"))
    terminal = ScriptedTerminal(["r", "r"])
    start(kiln, terminal)
    assert terminal.blocks == [NOT_RUNNING] * 2


def test_kiln_not_running_menu_labels():
    problem = asyncio.run(check_kiln(make_kiln(ping=refused()), HOST))
    assert problem is not None
    assert [(a.key, a.label) for a in problem.menu()] == [
        ("r", "Check again (Kiln is open now)"),
        ("d", "Open the download page"),
        ("x", "Exit"),
    ]


def test_kiln_not_running_exit_stops_with_1():
    kiln = make_kiln(ping=refused())
    with pytest.raises(OnboardingStopped) as stopped:
        start(kiln, ScriptedTerminal(["x"]))
    assert stopped.value.exit_code == 1
    assert kiln.paths() == ["/ping"]


def test_kiln_not_running_d_opens_the_download_page():
    kiln = make_kiln(ping=responses(refused(), "pong"))
    terminal = ScriptedTerminal(["d", "r"])
    start(kiln, terminal)
    assert terminal.opened == [DOWNLOAD]
    assert terminal.problem_menus == [("r", "d", "x")] * 2


def test_kiln_not_running_not_guided_fails_with_the_plain_message():
    kiln = make_kiln(ping=refused())
    terminal = ScriptedTerminal(interactive=False)
    with pytest.raises(OnboardingError) as error:
        start(kiln, terminal)
    title, body = NOT_RUNNING
    assert str(error.value) == "\n".join([title, *(f"  {line}" for line in body)])
    assert kiln.paths() == ["/ping"]


async def test_liveness_is_one_ping_with_a_short_timeout():
    kiln = make_kiln()
    await check_kiln(kiln, HOST)
    (ping,) = kiln.calls
    assert (ping.timeout_secs, ping.retries) == (PING_TIMEOUT_SECS, False)
    assert PING_TIMEOUT_SECS == 5.0


@pytest.mark.parametrize(
    "ping,answer",
    [
        (KilnAPIError("GET", "/ping", 404, {"detail": "Not Found"}), "HTTP 404"),
        (KilnAPIError("GET", "/ping", 502, "Bad Gateway"), "HTTP 502"),
        ("<html>hello</html>", "an unexpected answer"),
        ({"status": "ok"}, "an unexpected answer"),
    ],
)
async def test_something_else_on_the_port(ping, answer):
    kiln = make_kiln(ping=ping)
    problem = await check_kiln(kiln, HOST)
    assert problem is not None
    assert problem.title == (
        "Something other than Kiln is answering at http://localhost:8757"
    )
    assert problem.body == (
        f"GET /ping returned {answer}, so this isn't the Kiln app.",
        "  1. If Kiln is running on another port, exit and pass --kiln-host with"
        " its address.",
        "  2. Otherwise close the program using this port, then open the Kiln app.",
    )
    assert [(a.key, a.label, a.url) for a in problem.menu()] == [
        ("r", "Check again", None),
        ("d", "Open the download page", DOWNLOAD),
        ("x", "Exit", None),
    ]
    assert kiln.paths() == ["/ping"]


def test_with_no_terminal_the_start_is_plain(capsys):
    prepare_start(
        flags(PROJECT_ID, TASK_ID, FOLDER),
        [],
        prog=PROG,
        option_dests=build_parser().option_dests,
        policy_loader=load_model_policy,
        runner=runner_for(make_kiln()),
    )
    captured = capsys.readouterr()
    assert captured.out.splitlines()[0] == f"Kiln      {__version__} at {HOST}"
    assert captured.err == ""


def test_a_trailing_slash_on_the_host_is_dropped():
    kiln = make_kiln(ping=refused())
    terminal = ScriptedTerminal(interactive=False)
    with pytest.raises(OnboardingError) as error:
        start(kiln, terminal, host="http://kiln.local:9000/")
    assert error.value.title == "Kiln isn't running at http://kiln.local:9000"


def test_ctrl_c_during_a_kiln_read_stops_with_130():
    def interrupted(_fn):
        raise KeyboardInterrupt

    with pytest.raises(OnboardingStopped) as stopped:
        prepare_start(
            flags(),
            [],
            prog=PROG,
            option_dests=build_parser().option_dests,
            policy_loader=load_model_policy,
            terminal=ScriptedTerminal(),
            runner=interrupted,
        )
    assert stopped.value.exit_code == 130


def test_ctrl_c_at_the_prompt_stops_with_130():
    kiln = make_kiln(ping=refused())
    with pytest.raises(OnboardingStopped) as stopped:
        start(kiln, ScriptedTerminal([KeyboardInterrupt()]))
    assert stopped.value.exit_code == 130


def test_kiln_runner_runs_on_a_fresh_client_for_the_host():
    async def ping(kiln):
        return await kiln.call("GET", "/ping")

    with respx.mock:
        route = respx.get("http://kiln.test:8757/ping").mock(
            return_value=httpx.Response(200, json="pong")
        )
        run = kiln_runner("http://kiln.test:8757")
        assert run(ping) == "pong"
        assert run(ping) == "pong"
    assert route.call_count == 2


def mcp_response(message, name="kiln", version="1.4.0-beta"):
    if message["method"] == "initialize":
        result = {
            "protocolVersion": message["params"]["protocolVersion"],
            "capabilities": {},
            "serverInfo": {"name": name, "version": version},
        }
    else:
        assert message["method"] == "ping"
        result = {}
    response = {"jsonrpc": "2.0", "id": message["id"], "result": result}
    return httpx.Response(
        200,
        headers={"Content-Type": "text/event-stream"},
        text=f"event: message\ndata: {json.dumps(response, ensure_ascii=False)}\n\n",
    )


@pytest.mark.parametrize(
    "name,version,expected",
    [
        ("kiln", "1.4.0", "1.4.0"),
        ("kiln", "1.4.0-beta", "1.4.0-beta"),
        ("kiln", "", None),
        ("kiln", " Unknown ", None),
        ("kiln", "development", None),
        ("kiln", "1.3.1\nextra line", None),
        ("other", "1.4.0", None),
    ],
)
async def test_desktop_version_from_mcp(name, version, expected):
    def handshake(request):
        message = json.loads(request.content)
        if message["method"] == "notifications/initialized":
            return httpx.Response(202)
        return mcp_response(message, name, version)

    async with KilnClient("http://kiln.test:9123") as kiln:
        with respx.mock:
            respx.post("http://kiln.test:9123/mcp/tuner_review").mock(
                side_effect=handshake
            )
            assert await kiln.desktop_version() == expected


@pytest.mark.parametrize(
    "notification_status,ping_status,expected",
    [
        (202, 200, "1.4.0-beta"),
        (403, 200, None),
        (202, 503, None),
    ],
)
async def test_desktop_version_requires_a_working_session(
    notification_status, ping_status, expected
):
    notification_started = asyncio.Event()
    finish_notification = asyncio.Event()
    methods = []

    async def handshake(request):
        message = json.loads(request.content)
        method = message["method"]
        methods.append(method)
        if method == "notifications/initialized":
            notification_started.set()
            await finish_notification.wait()
            return httpx.Response(notification_status)
        if method == "ping" and ping_status != 200:
            return httpx.Response(ping_status)
        return mcp_response(message)

    async with KilnClient(
        HOST, client=httpx.AsyncClient(transport=httpx.MockTransport(handshake))
    ) as kiln:
        async with asyncio.timeout(2):
            probe = asyncio.create_task(kiln.desktop_version())
            await notification_started.wait()
            finish_notification.set()
            assert await probe == expected
    assert methods == (
        ["initialize", "notifications/initialized", "ping"]
        if notification_status == 202
        else ["initialize", "notifications/initialized"]
    )


@pytest.mark.parametrize(
    "cancel", [False, True], ids=["deadline", "caller-cancellation"]
)
async def test_desktop_version_bounds_a_stalled_handshake(monkeypatch, cancel):
    monkeypatch.setattr("kiln_harness_tuner.kiln.MCP_PROBE_TIMEOUT_SECS", 0.1)
    ping_started = asyncio.Event()
    stall = asyncio.Event()
    http_methods = []

    async def handshake(request):
        http_methods.append(request.method)
        if request.method == "GET":
            return httpx.Response(405)
        if request.method == "DELETE":
            await stall.wait()
        message = json.loads(request.content)
        if message["method"] == "notifications/initialized":
            return httpx.Response(202)
        if message["method"] == "ping":
            ping_started.set()
            await stall.wait()
        response = mcp_response(message)
        response.headers["Mcp-Session-Id"] = "unexpected-stateful-peer"
        return response

    async with KilnClient(
        HOST, client=httpx.AsyncClient(transport=httpx.MockTransport(handshake))
    ) as kiln:
        async with asyncio.timeout(2):
            probe = asyncio.create_task(kiln.desktop_version())
            await ping_started.wait()
            if cancel:
                probe.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await probe
            else:
                assert await probe is None
    assert "DELETE" not in http_methods


async def test_desktop_version_without_mcp():
    async with KilnClient(HOST) as kiln:
        with respx.mock:
            respx.post(f"{HOST}/mcp/tuner_review").mock(
                return_value=httpx.Response(404)
            )
            assert await kiln.desktop_version() is None


async def test_desktop_version_with_an_older_sdk(monkeypatch):
    from mcp.client import streamable_http

    monkeypatch.delattr(streamable_http, "streamable_http_client")
    async with KilnClient(HOST) as kiln:
        assert await kiln.desktop_version() is None

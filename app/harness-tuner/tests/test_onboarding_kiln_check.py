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
    kiln.version = "1.3.1"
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
    assert terminal.steps[0] == ("ok", "Kiln", "1.3.1 at http://localhost:8757")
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
    assert kiln.paths() == ["/ping"]
    assert terminal.steps == []


def test_interactive_start_retries_the_handshake(monkeypatch):
    kiln = make_kiln()
    versions = iter([None, "1.3.1"])

    async def desktop_version():
        return next(versions)

    monkeypatch.setattr(kiln, "desktop_version", desktop_version)
    terminal = ScriptedTerminal(["r"])
    start(kiln, terminal)
    assert len(terminal.blocks) == 1
    assert (
        terminal.blocks[0][0] == "Could not verify the Kiln Desktop release through MCP"
    )
    assert terminal.steps[0] == ("ok", "Kiln", f"1.3.1 at {HOST}")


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
    assert captured.out.splitlines()[0] == "Kiln      1.3.1 at http://localhost:8757"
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


@pytest.mark.parametrize(
    "name,version,expected",
    [
        ("kiln", "1.3.1", "1.3.1"),
        ("kiln", " Unknown ", None),
        ("other", "1.3.1", None),
    ],
)
async def test_desktop_version_from_mcp(name, version, expected):
    def handshake(request):
        message = json.loads(request.content)
        if message["method"] == "notifications/initialized":
            return httpx.Response(202)
        assert message["method"] == "initialize"
        response = {
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {
                "protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {},
                "serverInfo": {"name": name, "version": version},
            },
        }
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            text=f"event: message\ndata: {json.dumps(response)}\n\n",
        )

    async with KilnClient("http://kiln.test:9123") as kiln:
        with respx.mock:
            respx.post("http://kiln.test:9123/mcp/tuner_review").mock(
                side_effect=handshake
            )
            assert await kiln.desktop_version() == expected


async def test_desktop_version_without_mcp():
    async with KilnClient(HOST) as kiln:
        with respx.mock:
            respx.post(f"{HOST}/mcp/tuner_review").mock(
                return_value=httpx.Response(404)
            )
            assert await kiln.desktop_version() is None

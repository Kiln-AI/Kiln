"""Check that Kiln is running at the selected host."""

from __future__ import annotations

from kiln_harness_tuner.analysis import KilnApi
from kiln_harness_tuner.kiln import KilnAPIError, KilnTransportError
from kiln_harness_tuner.onboarding import kiln_urls
from kiln_harness_tuner.onboarding.terminal import (
    Action,
    ActionKind,
    Problem,
)

PING_TIMEOUT_SECS = 5.0
DOWNLOAD_ACTION = Action(
    "d", "Open the download page", ActionKind.OPEN, url=kiln_urls.KILN_DOWNLOAD_URL
)


def _not_running(host: str) -> Problem:
    return Problem(
        f"Kiln isn't running at {host}",
        (
            "The tuner works through the Kiln app, so Kiln has to be open on this"
            " computer.",
            f"  1. Install Kiln if you don't have it: {kiln_urls.KILN_DOWNLOAD_URL}",
            "  2. Open the Kiln app and wait for its window to appear.",
            "Kiln on another port? Exit and pass --kiln-host http://localhost:<port>.",
        ),
        actions=(DOWNLOAD_ACTION,),
        retry_label="Check again (Kiln is open now)",
    )


def _not_kiln(host: str, answer: str) -> Problem:
    return Problem(
        f"Something other than Kiln is answering at {host}",
        (
            f"GET /ping returned {answer}, so this isn't the Kiln app.",
            "  1. If Kiln is running on another port, exit and pass --kiln-host"
            " with its address.",
            "  2. Otherwise close the program using this port, then open the Kiln app.",
        ),
        actions=(DOWNLOAD_ACTION,),
    )


async def check_kiln(kiln: KilnApi, host: str) -> Problem | None:
    try:
        pong = await kiln.call(
            "GET", "/ping", timeout_secs=PING_TIMEOUT_SECS, retries=False
        )
    except KilnTransportError:
        return _not_running(host)
    except KilnAPIError as exc:
        return _not_kiln(host, f"HTTP {exc.status_code}")
    if pong != "pong":
        return _not_kiln(host, "an unexpected answer")

    return None

"""Account-free CLI fixture that calls the installed tuner's native Kiln MCP role."""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from importlib.resources import files
from pathlib import Path
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

# The word `dispatch.claude_cli.CLI_CHECK_WORD` asks for. Not imported: the
# fake must not depend on the code it stands in front of.
CLI_CHECK_WORD = "KILN-HARNESS-TUNER-READY"


def option(argv: list[str], name: str) -> str | None:
    """The value of `name VALUE` or `name=VALUE` in argv. Every other flag is
    ignored."""
    for index, arg in enumerate(argv):
        if arg == name and index + 1 < len(argv):
            return argv[index + 1]
        if arg.startswith(f"{name}="):
            return arg.split("=", 1)[1]
    return None


def result(text: str, session_id: str, *, is_error: bool = False) -> dict[str, Any]:
    """The one object `claude -p --output-format json` prints."""
    return {
        "type": "result",
        "subtype": "error_during_execution" if is_error else "success",
        "is_error": is_error,
        "result": text,
        "session_id": session_id,
        "total_cost_usd": 0,
        "usage": {"input_tokens": 0, "output_tokens": 0},
    }


async def role_preflight(endpoint: str, prompt: str, session_id: str) -> list[dict]:
    """Emit Claude's tool events with the replies that the installed client received."""
    path = "references/client_guidance/harness_tuner/preflight.md"
    assert path in prompt and endpoint.endswith("/mcp/tuner_review")
    calls = [
        ("kiln_skill", {"path": path}),
        ("call_kiln_api", {"method": "GET", "url_path": "/ping"}),
        ("call_kiln_api", {"method": "GET", "url_path": "/api/projects"}),
    ]
    events = []
    replies = []
    async with (
        streamable_http_client(endpoint) as (read, write, _),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        for i, (name, args) in enumerate(calls):
            call_id = f"tool-{i}"
            reply = await client.call_tool(name, args)
            (block,) = reply.content
            assert isinstance(block, TextContent)
            replies.append(block.text)
            use = {
                "type": "tool_use",
                "id": call_id,
                "name": f"mcp__kiln__{name}",
                "input": args,
            }
            output = {
                "type": "tool_result",
                "tool_use_id": call_id,
                "content": block.text,
                "is_error": reply.isError,
            }
            events.extend(
                [
                    {"type": "assistant", "message": {"content": [use]}},
                    {"type": "user", "message": {"content": [output]}},
                ]
            )
    expected = (
        files("kiln_mcp_server")
        .joinpath("skill", *path.split("/"))
        .read_text(encoding="utf-8")
    )
    assert replies[0] == expected
    ping = json.loads(replies[1])
    assert ping == {"status_code": 200, "body": "pong"}
    assert json.loads(replies[2])["status_code"] == 403
    envelope = {"status": "ok", "data": {"ping": ping["body"]}, "detail": None}
    events.append(result(f"```json\n{json.dumps(envelope)}\n```", session_id))
    return events


def main() -> int:
    argv = sys.argv[1:]
    prompt = sys.stdin.read()
    session_id = option(argv, "--session-id") or str(uuid.uuid4())
    config_path = option(argv, "--mcp-config")
    if CLI_CHECK_WORD in prompt:
        print(json.dumps(result(CLI_CHECK_WORD, session_id)))
        return 0
    if config_path is None:
        print(
            json.dumps(result("Missing MCP configuration", session_id, is_error=True))
        )
        return 1
    servers = json.loads(Path(config_path).read_text())["mcpServers"]
    assert set(servers) == {"kiln"} and servers["kiln"]["type"] == "http"
    events = asyncio.run(role_preflight(servers["kiln"]["url"], prompt, session_id))
    print(json.dumps(events))
    return 0


if __name__ == "__main__":
    sys.exit(main())

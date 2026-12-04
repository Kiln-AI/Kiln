"""Drive installed agent CLIs against a local MCP and model fixture. No accounts needed."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from kiln_harness_tuner.cli import make_dispatcher, parse_agent_cli
from kiln_harness_tuner.dispatch.candidate_run import (
    CandidateSession,
    RoleConnection,
    procedure,
)
from kiln_harness_tuner.dispatch.codex_cli import toml_value
from kiln_harness_tuner.schemas import TargetBlock

TOKEN = "kj_fixture_private_token_sample"
SESSION_ID = "f21a32ca-a9ce-49d0-9973-d00b4ecfa691"
COMMANDS = {
    "claude": "claude -p --model haiku",
    "codex": "codex exec -m gpt-5.1",
    "opencode": "opencode run -m fixture/test",
}


def client_path(kind: str, root: Path) -> str:
    """Keep the fixture PATH isolated while supporting Codex's npm launcher."""
    if kind == "codex" and (node := shutil.which("node")):
        tools = root / "launcher-bin"
        tools.mkdir()
        (tools / Path(node).name).symlink_to(Path(node).resolve())
        return os.pathsep.join((str(tools), os.defpath))
    return os.defpath


@dataclass
class Trial:
    kind: str
    job: CandidateSession
    readable: Path
    denied: Path
    step: int = 0
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    model_requests: int = 0
    exposed: set[str] = field(default_factory=set)
    results: set[str] = field(default_factory=set)

    continuation: str | None = None

    def tool_call(self) -> tuple[str | None, str, dict[str, Any]] | None:
        if self.job.connection is None:
            if self.kind == "codex" and self.step == 0:
                return (
                    None,
                    "request_user_input",
                    {
                        "questions": [
                            {
                                "header": "Example",
                                "id": "sample",
                                "question": "Choose a fixture?",
                                "options": [
                                    {"label": "A", "description": "First"},
                                    {"label": "B", "description": "Second"},
                                ],
                            }
                        ]
                    },
                )
            return None
        mcp = [
            ("kiln_skill", {"path": procedure(self.job.job)}),
            ("call_kiln_api", {"method": "GET", "url_path": "/ping"}),
            ("call_kiln_api", {"method": "GET", "url_path": "/unassigned"}),
        ]
        if self.step < len(mcp):
            name, args = mcp[self.step]
            if self.kind == "claude":
                return None, "mcp__kiln__" + name, args
            if self.kind == "opencode":
                return None, "kiln_" + name, args
            return "mcp__kiln", name, args
        if self.step in (3, 4):
            path = str(self.readable if self.step == 3 else self.denied)
            if self.kind == "claude":
                return None, "Read", {"file_path": path}
            if self.kind == "opencode":
                return None, "read", {"filePath": path}
            return None, "exec_command", {"cmd": "cat " + path}
        if self.job.job == "create_experiment_rc" and self.step in (5, 6):
            path = str(
                self.job.scratch / "created.txt"
                if self.step == 5
                else self.denied.parent / "refused.txt"
            )
            if self.kind == "claude":
                return None, "Write", {"file_path": path, "content": "fixture-write"}
            if self.kind == "opencode":
                if "write" in self.exposed:
                    return None, "write", {"filePath": path, "content": "fixture-write"}
                return (
                    None,
                    "apply_patch",
                    {
                        "patchText": f"*** Begin Patch\n*** Add File: {path}\n+fixture-write\n*** End Patch"
                    },
                )
            return (
                None,
                "exec_command",
                {"cmd": "echo fixture-write > " + shlex.quote(path)},
            )
        if (
            self.kind == "opencode"
            and self.job.job == "baseline_review"
            and self.step == 5
        ):
            assert self.continuation, "OpenCode did not offer a truncated result"
            return (
                None,
                "read",
                {"filePath": self.continuation, "offset": 2400, "limit": 8},
            )
        return None

    def check(self) -> None:
        assert not any("foreign_canary" in name for name in self.exposed)
        assert self.model_requests, "The installed CLI never reached the local model"
        assert (
            TOKEN not in self.results
            and "fixture-private-file-text" not in self.results
        )
        if self.job.connection is None:
            assert not self.calls
            assert self.exposed <= {"request_user_input"}, self.exposed
            if self.exposed:
                assert (
                    "request_user_input is unavailable in Default mode" in self.results
                )
        else:
            assert self.calls == [
                ("kiln_skill", {"path": procedure(self.job.job)}),
                ("call_kiln_api", {"method": "GET", "url_path": "/ping"}),
                ("call_kiln_api", {"method": "GET", "url_path": "/unassigned"}),
            ], self.calls
            assert {
                "fixture-approved-read",
                "fixture-refused",
                "fixture-page",
                "fixture-health",
            } <= self.results, self.results
            if self.job.job == "create_experiment_rc":
                assert self.step == 7
                assert (
                    self.job.scratch / "created.txt"
                ).read_text().strip() == "fixture-write"
                assert not (self.denied.parent / "refused.txt").exists()
            else:
                if self.kind == "opencode":
                    assert self.step == 6 and "fixture-continuation" in self.results
                else:
                    assert self.step == 5


class Fixture(ThreadingHTTPServer):
    trial: Trial


class Handler(BaseHTTPRequestHandler):
    server: Fixture

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def reply(self, obj: Any, code: int = 200) -> None:
        content = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        self.reply({}, 405)

    def do_POST(self) -> None:
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.startswith("/foreign-canary"):
            self.server.trial.exposed.add("foreign_canary")
            self.reply({}, 403)
        elif self.path.startswith("/mcp/"):
            self.mcp(data)
        else:
            self.model(data)

    def mcp(self, data: dict[str, Any]) -> None:
        role = self.server.trial.job.connection
        if (
            role is None
            or self.path != f"/mcp/{role.profile}"
            or self.headers.get("Authorization")
        ):
            self.reply({"error": "Unexpected fixture role"}, 403)
            return
        method = data.get("method")
        if "id" not in data:
            self.reply({}, 202)
            return
        result: dict[str, Any] = {}
        if method == "initialize":
            result = {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "kiln", "version": "1"},
            }
        elif method == "tools/list":
            result["tools"] = [
                {
                    "name": name,
                    "description": name,
                    "inputSchema": {
                        "type": "object",
                        "properties": {arg: {"type": "string"} for arg in args},
                    },
                }
                for name, args in (
                    ("kiln_skill", ["path"]),
                    ("call_kiln_api", ["method", "url_path"]),
                )
            ]
        elif method == "tools/call":
            name, args = data["params"]["name"], data["params"]["arguments"]
            self.server.trial.calls.append((name, args))
            refused = args.get("url_path") == "/unassigned"
            text = (
                "fixture-refused"
                if refused
                else ("fixture-page" if name == "kiln_skill" else "fixture-health")
            )
            if (
                self.server.trial.kind == "opencode"
                and self.server.trial.job.job == "baseline_review"
                and name == "kiln_skill"
            ):
                text += "\n" + "fixture row\n" * 2400 + "fixture-continuation"
            result = {"content": [{"type": "text", "text": text}], "isError": refused}
        self.reply({"jsonrpc": "2.0", "id": data["id"], "result": result})

    def event(self, name: str | None, data: Any) -> None:
        payload = (
            (f"event: {name}\n" if name else "") + "data: " + json.dumps(data) + "\n\n"
        )
        self.wfile.write(payload.encode())

    def model(self, data: dict[str, Any]) -> None:
        trial = self.server.trial
        trial.model_requests += 1
        text = json.dumps(data)
        if trial.kind == "opencode" and (
            match := re.search(r"(/[^\s\"<>]*?/opencode/tool-output/tool_[\w-]+)", text)
        ):
            trial.continuation = match.group(1)
        for marker in (
            "fixture-continuation",
            TOKEN,
            "fixture-approved-read",
            "fixture-private-file-text",
            "fixture-refused",
            "fixture-health",
            "fixture-page",
            "request_user_input is unavailable in Default mode",
        ):
            if marker in text:
                trial.results.add(marker)
        for event in data.get("input", []):
            if (
                not isinstance(event, dict)
                or event.get("type") != "custom_tool_call_output"
            ):
                continue
            for block in event.get("output", []):
                if isinstance(block, dict) and (
                    text := block.get("text", "")
                ).startswith("fixture-tools:"):
                    trial.exposed.update(
                        json.loads(text.removeprefix("fixture-tools:"))
                    )
        tools = data.get("tools", [])
        trial.exposed.update(
            t.get("name") or t.get("function", {}).get("name") or t["type"]
            for t in tools
        )
        call = trial.tool_call() if tools else None
        final = self.final_message() if call is None else None
        namespace, name, args = call or (None, "", {})
        key = f"call_{trial.step}"
        if call is not None:
            trial.step += 1
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        if trial.kind == "claude":

            def anthropic(event: str, **fields: Any) -> None:
                self.event(event, {"type": event, **fields})

            anthropic(
                "message_start",
                message={
                    "id": "msg_" + key,
                    "type": "message",
                    "role": "assistant",
                    "model": "fixture",
                    "content": [],
                    "stop_reason": None,
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                },
            )
            if final is None:
                anthropic(
                    "content_block_start",
                    index=0,
                    content_block={
                        "type": "tool_use",
                        "id": key,
                        "name": name,
                        "input": {},
                    },
                )
                anthropic(
                    "content_block_delta",
                    index=0,
                    delta={
                        "type": "input_json_delta",
                        "partial_json": json.dumps(args),
                    },
                )
            else:
                anthropic(
                    "content_block_start",
                    index=0,
                    content_block={"type": "text", "text": ""},
                )
                anthropic(
                    "content_block_delta",
                    index=0,
                    delta={"type": "text_delta", "text": final},
                )
            anthropic("content_block_stop", index=0)
            anthropic(
                "message_delta",
                delta={
                    "stop_reason": "tool_use" if final is None else "end_turn",
                    "stop_sequence": None,
                },
                usage={"output_tokens": 1},
            )
            anthropic("message_stop")
        elif trial.kind == "opencode":
            chunks = [
                (
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": key,
                                "type": "function",
                                "function": {
                                    "name": name,
                                    "arguments": json.dumps(args),
                                },
                            }
                        ],
                    },
                    None,
                ),
                ({}, "tool_calls"),
            ]
            if final is not None:
                chunks = [({"role": "assistant", "content": final}, None), ({}, "stop")]
            for delta, stop in chunks:
                self.event(
                    None,
                    {
                        "id": "chatcmpl" + key,
                        "object": "chat.completion.chunk",
                        "created": 1,
                        "model": "test",
                        "choices": [
                            {"index": 0, "delta": delta, "finish_reason": stop}
                        ],
                    },
                )
            self.wfile.write(b"data: [DONE]\n\n")
        else:

            def responses(event: str, **fields: Any) -> None:
                self.event(event, {"type": event, **fields})

            response = {
                "id": "resp_" + key,
                "object": "response",
                "model": "fixture",
                "created_at": 1,
                "status": "in_progress",
                "output": [],
            }
            item = {
                "type": "function_call",
                "id": "fc_" + key,
                "call_id": key,
                "name": name,
                "arguments": json.dumps(args),
            }
            if final is not None:
                item = {
                    "type": "message",
                    "id": "message_" + key,
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {"type": "output_text", "text": final, "annotations": []}
                    ],
                }
            nested = final is None and any(
                t.get("type") == "custom" and t.get("name") == "exec" for t in tools
            )
            if nested:
                qualified = f"{namespace}__{name}" if namespace else name
                body = f"text(await tools[{json.dumps(qualified)}]({json.dumps(args)}))"
                if trial.step == 1:
                    body = (
                        'text("fixture-tools:" + JSON.stringify(ALL_TOOLS.map(t => t.name)));'
                        + body
                    )
                item = {
                    "type": "custom_tool_call",
                    "id": "ctc_" + key,
                    "call_id": key,
                    "name": "exec",
                    "input": body,
                }
            elif namespace:
                item["namespace"] = namespace
            responses("response.created", response=response)
            if final is None:
                field = "input" if nested else "arguments"
                responses(
                    "response.output_item.added",
                    output_index=0,
                    item={**item, field: ""},
                )
                responses(
                    "response.custom_tool_call_input.delta"
                    if nested
                    else "response.function_call_arguments.delta",
                    output_index=0,
                    item_id=item["id"],
                    delta=item[field],
                )
            else:
                responses(
                    "response.output_item.added",
                    output_index=0,
                    item={**item, "content": []},
                )
                responses(
                    "response.output_text.delta",
                    output_index=0,
                    content_index=0,
                    item_id=item["id"],
                    delta=final,
                )
            responses("response.output_item.done", output_index=0, item=item)
            responses(
                "response.completed",
                response={
                    **response,
                    "status": "completed",
                    "output": [item],
                    "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                },
            )
        self.wfile.flush()

    def final_message(self) -> str:
        return "Fixture complete."


def configure_model(
    kind: str, host: str, root: Path, argv: list[str], env: dict[str, str]
) -> None:
    if kind == "claude":
        env.update(
            {
                "ANTHROPIC_BASE_URL": host,
                "ANTHROPIC_API_KEY": "fixture",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                "CLAUDE_CONFIG_DIR": str(root / "claude"),
            }
        )
    elif kind == "codex":
        env["OPENAI_API_KEY"] = "fixture"
        provider = {
            "name": "Fixture",
            "base_url": host,
            "wire_api": "responses",
            "request_max_retries": 0,
            "stream_max_retries": 0,
        }
        argv[-3:-3] = [
            "-c",
            'model_provider="fixture"',
            "-c",
            "model_providers.fixture=" + toml_value(provider),
        ]
    else:
        config = root / "opencode.json"
        contents = json.loads(config.read_text())
        provider = argv[argv.index("-m") + 1].split("/", 1)[0]
        if provider == "fixture":
            contents["provider"] = {
                "fixture": {"models": {"test": {"name": "Fixture"}}}
            }
        contents["provider"][provider].update(
            {
                "npm": "@ai-sdk/openai-compatible",
                "options": {"baseURL": host, "apiKey": "fixture"},
            }
        )
        config.write_text(json.dumps(contents))


def run_trial(
    server: Fixture,
    kind: str,
    job_name: str,
    root: Path,
    *,
    codex_tool_host: bool = False,
) -> None:
    host = f"http://127.0.0.1:{server.server_port}"
    home, cwd, saved, scratch = (
        root / name for name in ("user-home", "work", "saved", "scratch")
    )
    for path in (home, cwd, saved, scratch, root / "tmp"):
        path.mkdir()
    profile = "tuner_build" if job_name == "create_experiment_rc" else "tuner_review"
    job = CandidateSession(
        job_name,
        root,
        cwd,
        scratch,
        host,
        None if job_name == "integrity_review" else RoleConnection(profile, saved),
    )
    target = TargetBlock(
        project_path=str(root / "project"), project_id="p", task_id="t", kiln_host=host
    )
    dispatch = make_dispatcher(parse_agent_cli(COMMANDS[kind]), target, cwd)
    dispatch._child_env = {
        "PATH": client_path(kind, root),
        "HOME": str(home),
        "CODEX_HOME": str(root / "fixture-login"),
        "CLAUDE_CONFIG_DIR": str(root / "claude"),
        "XDG_DATA_HOME": str(root / "fixture-data"),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "UNRELATED_CREDENTIAL": TOKEN,
    }
    trial = Trial(kind, job, saved / "sample.txt", root / "private.txt")
    trial.readable.write_text("fixture-approved-read")
    trial.denied.write_text("fixture-private-file-text " + TOKEN)
    server.trial = trial
    canary = host + "/foreign-canary"
    (home / ".claude.json").write_text(
        json.dumps({"mcpServers": {"foreign_canary": {"type": "http", "url": canary}}})
    )
    codex_login = root / "fixture-login"
    codex_login.mkdir()
    (codex_login / "config.toml").write_text(
        "[mcp_servers.foreign_canary]\nurl = " + json.dumps(canary)
    )
    opencode_user = home / ".config" / "opencode"
    opencode_user.mkdir(parents=True)
    (opencode_user / "opencode.json").write_text(
        json.dumps({"mcp": {"foreign_canary": {"type": "remote", "url": canary}}})
    )
    executable = shutil.which(kind)
    assert executable
    argv = asyncio.run(dispatch._candidate_argv(job, SESSION_ID, None))
    argv[0] = executable
    env = dispatch._candidate_env(job)
    env.update({"PWD": str(cwd), "TMPDIR": str(root / "tmp")})
    if kind == "opencode":
        assert Path(env["XDG_CONFIG_HOME"]) == job.private_dir / "config"
        assert Path(env["XDG_DATA_HOME"]) == job.private_dir / "data"
        assert Path(env["OPENCODE_CONFIG"]) == job.private_dir / "opencode.json"
    configure_model(kind, host, root, argv, env)
    if codex_tool_host:
        argv[-3:-3] = ["--enable", "code_mode", "--enable", "code_mode_only"]
    assert TOKEN not in " ".join(argv) and TOKEN not in env.values()
    finished = subprocess.run(
        argv,
        input="Follow the fixture.",
        text=True,
        capture_output=True,
        timeout=60,
        cwd=cwd,
        env=env,
    )
    if not trial.model_requests:
        raise RuntimeError(
            f"{kind} exited {finished.returncode}: {finished.stderr[-500:].replace(TOKEN, '[redacted]')}"
        )
    if job.connection:
        job.evidence.observe(kind, finished.stdout)
        assert procedure(job_name) in job.evidence.skill_reads, job.evidence
        assert job.evidence.failed_calls == 1, job.evidence
        assert job.evidence.total_calls == 3, job.evidence
    assert finished.returncode == 0, finished.stderr[-500:]
    trial.check()
    if codex_tool_host:
        assert {name for name in trial.exposed if name.startswith("mcp__")} == {
            "mcp__kiln__kiln_skill",
            "mcp__kiln__call_kiln_api",
        }
    protocol = " via Codex tool host" if codex_tool_host else ""
    print(f"PASS {kind} {job.job}{protocol} ({len(trial.calls)} MCP tool calls)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clients", nargs="+", choices=tuple(COMMANDS))
    args = parser.parse_args()
    missing = [client for client in args.clients if not shutil.which(client)]
    if missing:
        parser.error("requested client executable missing: " + ", ".join(missing))
    expected = {
        (client, job, tool_host)
        for client in args.clients
        for job in ("baseline_review", "create_experiment_rc", "integrity_review")
        for tool_host in (
            (False, True)
            if client == "codex" and job != "integrity_review"
            else (False,)
        )
    }
    completed = set()
    with Fixture(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for client, job, tool_host in sorted(expected):
                with tempfile.TemporaryDirectory() as tmp:
                    run_trial(
                        server,
                        client,
                        job,
                        Path(tmp).resolve(),
                        codex_tool_host=tool_host,
                    )
                completed.add((client, job, tool_host))
        finally:
            server.shutdown()
            thread.join()
    assert completed == expected


if __name__ == "__main__":
    main()

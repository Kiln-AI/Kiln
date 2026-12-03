"""Shared role selection and agent CLI evidence across a complete session."""

import json
import os
import tomllib
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from kiln_harness_tuner.cli import make_dispatcher, parse_agent_cli
from kiln_harness_tuner.dispatch import candidate_run
from kiln_harness_tuner.dispatch.candidate_run import (
    CandidateRun,
    CandidateUnavailable,
    RoleConnection,
    procedure,
)
from kiln_harness_tuner.dispatch.claude_cli import PreflightError, SubprocessResult
from kiln_harness_tuner.dispatch.opencode_cli import _catalog_model
from kiln_harness_tuner.schemas import DescribeEvalInput, TargetBlock


@pytest.fixture
def candidate(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    target = TargetBlock(
        kiln_host="http://localhost:8757",
        project_id="424242100000",
        task_id="424242100001",
        project_path=str(project),
    )
    roles = {}
    for profile in set(candidate_run.JOB_PROFILES.values()):
        saved = tmp_path / "roles" / profile
        saved.mkdir(parents=True)
        roles[profile] = RoleConnection(profile, saved.resolve())
    return CandidateRun(target, roles)


@pytest.mark.parametrize(
    "job,profile",
    [
        ("create_experiment_rc", "tuner_build"),
        ("probe", "tuner_build"),
        ("batch_plan", "tuner_plan"),
        ("analyze_experiment_results", "tuner_plan"),
        ("describe_eval", "tuner_review"),
        ("baseline_review", "tuner_review"),
        ("preflight", "tuner_review"),
        ("promote_best", "tuner_val"),
        ("report_writer", "tuner_val"),
        ("integrity_review", None),
        ("generality_review", None),
    ],
)
async def test_job_profile(candidate, tmp_path, job, profile):
    async with candidate.session(tmp_path / "run", job) as session:
        if profile:
            assert session.connection == candidate.roles[profile]
            assert session.endpoint == f"http://localhost:8757/mcp/{profile}"
        else:
            assert session.connection is None
            with pytest.raises(CandidateUnavailable, match="offline"):
                _ = session.endpoint
    assert not session.scratch.exists()


async def test_report_reads_only_validated_aggregate_tables(candidate, tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    summary = run / "val_summary.json"
    summary.touch()
    async with candidate.session(run, "report_writer") as session:
        assert session.run_context == {"candidates": []}
    summary.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "rc_id": "candidate",
                        "experiment_memory_id": "experiment",
                        "per_eval": [],
                        "extra_fixture_field": "private evaluator input",
                    }
                ]
            }
        )
    )
    async with candidate.session(run, "report_writer") as session:
        assert session.run_context["candidates"][0]["rc_id"] == "candidate"
        assert "extra_fixture_field" not in session.run_context["candidates"][0]
    async with candidate.session(run, "batch_plan") as session:
        assert not session.run_context


@pytest.mark.parametrize("use_xdg", [False, True])
def test_opencode_imports_selected_model_capabilities(tmp_path, use_xdg):
    env = {"HOME": str(tmp_path / "home")}
    cache = Path(env["HOME"]) / ".cache"
    if use_xdg:
        cache = tmp_path / "cache"
        env["XDG_CACHE_HOME"] = os.fspath(cache)
    path = cache / "opencode" / "models.json"
    path.parent.mkdir(parents=True)
    metadata = {
        "limit": {"context": 1000000, "output": 8192},
        "cost": {"input": 0, "output": 0},
        "tool_call": True,
        "reasoning": True,
        "interleaved": {"field": "reasoning_content"},
        "reasoning_options": [
            {"type": "effort", "values": ["low", "high", "max"]},
            {"type": "budget_tokens", "min": -1},
        ],
        "modalities": {"input": ["text", "image"], "output": ["text"]},
    }
    excluded = {
        "npm": "foreign-adapter",
        "api": "https://foreign.test",
        "headers": {"Authorization": "private"},
        "options": {"apiKey": "private"},
    }
    path.write_text(
        json.dumps(
            {
                "p": {
                    **excluded,
                    "models": {
                        "m": {
                            **excluded,
                            **metadata,
                            "id": "another-model",
                            "limit": {**metadata["limit"], "extra": "foreign"},
                            "interleaved": {
                                "field": "reasoning_content",
                                "plugin": "foreign",
                            },
                        },
                        "other": {"limit": metadata["limit"]},
                    },
                }
            }
        )
    )
    assert _catalog_model("p/m", env) == {"p": {"models": {"m": metadata}}}
    assert _catalog_model("p/missing", env) == {}
    assert _catalog_model(None, env) == {}


@pytest.mark.parametrize(
    "contents", [None, b"broken", b"[]", b'{"p":{"models":{"m":{"limit":"bad"}}}}']
)
def test_opencode_can_fall_back_to_bundled_catalog(tmp_path, contents):
    if contents is not None:
        path = tmp_path / "opencode" / "models.json"
        path.parent.mkdir()
        path.write_bytes(contents)
    assert _catalog_model("p/m", {"XDG_CACHE_HOME": str(tmp_path)}) == {}


@pytest.mark.parametrize("cli", ["claude -p", "codex exec", "opencode run"])
async def test_role_setup_and_resume(cli, candidate, tmp_path):
    rounds = []
    kind = cli.split()[0]
    path = procedure("describe_eval")

    async def run(argv, *, stdin_text, timeout_secs, cwd, session_env):
        assert not (Path(cwd) / ".agents").exists()
        if kind == "claude":
            server = json.loads(Path(argv[argv.index("--mcp-config") + 1]).read_text())[
                "mcpServers"
            ]["kiln"]
            assert "--strict-mcp-config" in argv
        elif kind == "codex":
            config = Path(session_env["CODEX_HOME"]) / "config.toml"
            server = tomllib.loads(config.read_text())["mcp_servers"]["kiln"]
        else:
            server = json.loads((Path(cwd).parent / "opencode.json").read_text())[
                "mcp"
            ]["kiln"]
        assert server["url"] == "http://localhost:8757/mcp/tuner_review"
        assert "http_headers" not in server and "headers" not in server
        good = len(rounds) % 2 == 1
        if good:
            assert any(x in argv for x in ("--resume", "resume", "--session"))
        else:
            assert (
                path in stdin_text
                and candidate.target.project_id in stdin_text
                and "424242100002" in stdin_text
            )
            assert "/api/harness_tuner/actions" not in stdin_text
        rounds.append(cwd)
        final = (
            '```json\n{"status":"ok","data":{"overview":"short","description":"full"},"detail":null}\n```'
            if good
            else "invalid"
        )
        if kind == "claude":
            output = json.dumps(
                [
                    {
                        "type": "assistant",
                        "message": {
                            "content": [
                                {
                                    "type": "tool_use",
                                    "id": "1",
                                    "name": "mcp__kiln__kiln_skill",
                                    "input": {"path": path},
                                }
                            ]
                        },
                    },
                    {
                        "type": "user",
                        "message": {
                            "content": [
                                {
                                    "type": "tool_result",
                                    "tool_use_id": "1",
                                    "content": "procedure",
                                }
                            ]
                        },
                    },
                    {"type": "result", "session_id": "session", "result": final},
                ]
            )
        elif kind == "codex":
            output = "\n".join(
                map(
                    json.dumps,
                    [
                        {"type": "thread.started", "thread_id": "session"},
                        {
                            "type": "item.completed",
                            "item": {
                                "type": "mcp_tool_call",
                                "server": "kiln",
                                "tool": "kiln_skill",
                                "arguments": {"path": path},
                                "status": "completed",
                                "result": {"content": []},
                            },
                        },
                        {
                            "type": "item.completed",
                            "item": {"type": "agent_message", "text": final},
                        },
                    ],
                )
            )
        else:
            output = "\n".join(
                map(
                    json.dumps,
                    [
                        {
                            "type": "tool_use",
                            "sessionID": "session",
                            "part": {
                                "tool": "kiln_kiln_skill",
                                "state": {
                                    "status": "completed",
                                    "input": {"path": path},
                                    "output": "procedure",
                                },
                            },
                        },
                        {
                            "type": "text",
                            "sessionID": "session",
                            "part": {"text": final},
                        },
                    ],
                )
            )
        return SubprocessResult(returncode=0, stdout=output, stderr="")

    runner = AsyncMock()
    runner.run.side_effect = run
    dispatch = make_dispatcher(
        parse_agent_cli(cli),
        candidate.target,
        tmp_path,
        runner=runner,
        candidate_run=candidate,
        run_dir=tmp_path / "run",
    )
    dispatch._child_env = {
        "HOME": str(tmp_path),
        "CODEX_HOME": str(tmp_path / "login"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
    }
    req = DescribeEvalInput(eval_id="424242100002", eval_name="Example")
    for _ in range(2):
        assert (await dispatch.describe_eval(req)).status == "ok"
    assert rounds[0] == rounds[1] and rounds[2] == rounds[3] and rounds[0] != rounds[2]
    evidence = [
        json.loads(p.read_text())
        for p in (tmp_path / "run" / "job_evidence").glob("*.json")
    ]
    assert len(evidence) == 2 and all(e["skill_reads"] == [path] for e in evidence)


def test_incomplete_codex_tool_request_is_an_unknown_failure_count():
    from kiln_harness_tuner.dispatch.role_evidence import RoleEvidence

    evidence = RoleEvidence()
    evidence.observe(
        "codex",
        json.dumps(
            {
                "type": "item.started",
                "item": {
                    "type": "mcp_tool_call",
                    "server": "kiln",
                    "id": "pending",
                    "tool": "kiln_skill",
                },
            }
        ),
    )
    assert evidence.record()["call_observer_version"] is None


async def test_cli_preflight_requires_observed_tool_calls(
    candidate, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "kiln_harness_tuner.dispatch.claude_cli.verify_candidate",
        AsyncMock(return_value={}),
    )
    runner = AsyncMock()
    runner.run.return_value = SubprocessResult(
        returncode=0,
        stderr="",
        stdout=json.dumps(
            {
                "session_id": "fixture",
                "result": '```json\n{"status":"ok","data":{"ping":"pong"},"detail":null}\n```',
            }
        ),
    )
    dispatch = make_dispatcher(
        parse_agent_cli("claude -p"),
        candidate.target,
        tmp_path,
        runner=runner,
        candidate_run=candidate,
        run_dir=tmp_path / "run",
    )
    with pytest.raises(PreflightError, match="Kiln MCP role preflight"):
        await dispatch.preflight()


@pytest.mark.parametrize(
    "failure", ["ok", "unavailable", "missing_profile", "bad_url", "overlap"]
)
async def test_role_discovery(candidate, monkeypatch, failure):
    rows = [
        {
            "role": p,
            "url_path": f"/mcp/{p}",
            "saved_files_folder_real": str(r.saved_files_dir),
        }
        for p, r in candidate.roles.items()
    ]
    if failure == "missing_profile":
        rows.pop()
    if failure == "bad_url":
        rows[0]["url_path"] = "/mcp/open"
    if failure == "overlap":
        rows[0]["saved_files_folder_real"] = rows[1]["saved_files_folder_real"]
    real_client = httpx.AsyncClient

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        return real_client(
            **kwargs,
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    503 if failure == "unavailable" else 200, json={"roles": rows}
                )
            ),
        )

    monkeypatch.setattr(httpx, "AsyncClient", client)
    if failure == "ok":
        assert (await CandidateRun.discover(candidate.target)).roles == candidate.roles
    else:
        with pytest.raises(CandidateUnavailable):
            await CandidateRun.discover(candidate.target)


async def test_missing_referenced_document_blocks_preflight(
    candidate, tmp_path, monkeypatch
):
    from types import SimpleNamespace

    from mcp.types import CallToolResult, TextContent

    from kiln_harness_tuner.dispatch.candidate_run import CandidateSession

    @asynccontextmanager
    async def transport(*args, **kwargs):
        yield None, None, None

    read = []

    async def call_tool(name, arguments):
        assert name == "kiln_skill"
        path = arguments["path"]
        read.append(path)
        missing = path == "references/missing.md"
        text = (
            "Follow `references/missing.md`."
            if path.endswith("/preflight.md")
            else "A fixture page"
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)], isError=missing
        )

    @asynccontextmanager
    async def client(*args):
        yield SimpleNamespace(
            initialize=AsyncMock(),
            list_tools=AsyncMock(
                return_value=SimpleNamespace(
                    tools=[SimpleNamespace(name=t) for t in candidate_run.JOB_TOOLS]
                )
            ),
            call_tool=call_tool,
        )

    monkeypatch.setattr("mcp.client.streamable_http.streamable_http_client", transport)
    monkeypatch.setattr(candidate_run, "ClientSession", client)
    session = CandidateSession(
        "preflight",
        tmp_path,
        tmp_path,
        tmp_path,
        candidate.target.kiln_host,
        candidate.roles["tuner_review"],
    )
    with pytest.raises(CandidateUnavailable, match=r"references/missing\.md"):
        await candidate_run.verify_candidate(session)
    assert procedure("eval_build") not in read

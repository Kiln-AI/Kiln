"""A grant spans one logical dispatch, including all in-session repair rounds."""

import json
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from kiln_harness_tuner.cli import make_dispatcher, parse_agent_cli
from kiln_harness_tuner.dispatch import candidate_run
from kiln_harness_tuner.dispatch.candidate_run import (
    CandidateRun,
    CandidateUnavailable,
    procedure,
)
from kiln_harness_tuner.dispatch.claude_cli import PreflightError, SubprocessResult
from kiln_harness_tuner.job_connection import JobGrant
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
    return CandidateRun(tmp_path / "control" / "control.sock", target, 3, False)


@pytest.fixture
def grants(monkeypatch, tmp_path):
    issued = []

    @asynccontextmanager
    async def bind(socket, reg):
        folder = tmp_path.parent / f"{tmp_path.name}-saved-{len(issued)}"
        folder.mkdir()
        grant = JobGrant(
            profile="tuner_review",
            endpoint="/mcp/tuner_review/job",
            token="kj_" + "X" * 32 + str(len(issued)),
            saved_files_dir=folder,
            actions=["get_eval", "get_task"],
            native_routes={
                "get_task": ("GET", "/api/projects/424242100000/tasks/424242100001")
            },
            unavailable_actions=["create_code_tool"],
        )
        issued.append((reg, grant))
        yield grant

    monkeypatch.setattr(candidate_run, "bind_job", bind)
    return issued


@pytest.mark.parametrize("cli", ["claude -p", "codex exec", "opencode run"])
async def test_resume_uses_same_bound_job_and_new_attempt_gets_new_scratch(
    cli, candidate, grants, tmp_path
):
    rounds = []
    kind = cli.split()[0]

    async def run(argv, *, stdin_text, timeout_secs, cwd, session_env):
        reg, grant = grants[-1]
        assert reg.scope.evals == ["424242100002"] and reg.max_concurrent_evals == 3
        assert reg.scratch_dir.is_dir() and reg.traces_dir.is_dir()
        assert not reg.traces_dir.is_relative_to(reg.scratch_dir)
        assert not (Path(cwd) / ".agents").exists()
        assert grant.token not in " ".join(argv) and grant.token not in stdin_text
        good = len(rounds) % 2 == 1
        if good:
            assert any(x in argv for x in ("--resume", "resume", "--session"))
            final = '```json\n{"status":"ok","data":{"overview":"short","description":"full"},"detail":null}\n```'
        else:
            assert (
                procedure("describe_eval") in stdin_text
                and "424242100002" in stdin_text
            )
            assert "/api/projects/424242100000/tasks/424242100001" in stdin_text
            assert "Unavailable actions: create_code_tool" in stdin_text
            assert "kiln-harness-tuner-knowledge" not in stdin_text
            grant.evidence.skill_result(procedure("describe_eval"), True)
            final = "invalid"
        rounds.append((grant.token, cwd))
        if kind == "claude":
            output = json.dumps({"session_id": "session", "result": final})
        elif kind == "codex":
            assert grant.token not in session_env.values()
            config = Path(session_env["CODEX_HOME"]) / "config.toml"
            assert (
                grant.token in config.read_text() and config.stat().st_mode & 0o077 == 0
            )
            output = "\n".join(
                map(
                    json.dumps,
                    [
                        {"type": "thread.started", "thread_id": "session"},
                        {
                            "type": "item.completed",
                            "item": {"type": "agent_message", "text": final},
                        },
                    ],
                )
            )
        else:
            output = json.dumps(
                {"type": "text", "sessionID": "session", "part": {"text": final}}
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
        run_dir=tmp_path,
    )
    dispatch._child_env = {
        "HOME": str(tmp_path),
        "CODEX_HOME": str(tmp_path / "login"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
    }
    req = DescribeEvalInput(eval_id="424242100002", eval_name="Example")
    for _ in range(2):
        result = await dispatch.describe_eval(req)
        assert result.status == "ok"
    assert rounds[0] == rounds[1] and rounds[2] == rounds[3] and rounds[0] != rounds[2]
    assert len(grants) == 2 and all(not reg.scratch_dir.exists() for reg, _ in grants)
    evidence = [
        json.loads(p.read_text()) for p in (tmp_path / "job_evidence").glob("*.json")
    ]
    assert len(evidence) == 2 and all(
        e["skill_reads"] == [procedure("describe_eval")] for e in evidence
    )
    assert all(e["tokens"] is None for e in evidence)


async def test_preflight_checks_independent_cli_receipt(
    candidate, grants, tmp_path, monkeypatch
):
    async def sdk(session, **kwargs):
        session.grant.evidence.skill_result(procedure("preflight"), True)
        session.grant.evidence.api_result("GET", "/ping", True)
        return {}

    monkeypatch.setattr("kiln_harness_tuner.dispatch.claude_cli.verify_candidate", sdk)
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
        candidate_run=candidate,
        run_dir=tmp_path,
        runner=runner,
    )
    with pytest.raises(PreflightError, match="bound Kiln MCP preflight"):
        await dispatch.preflight()
    assert len(grants) == 2 and grants[1][1].evidence.total_calls == 0


@pytest.mark.parametrize("job", ["integrity_review", "generality_review"])
async def test_offline_jobs_receive_no_grant(candidate, grants, tmp_path, job):
    async with candidate.session(tmp_path, job, None) as session:
        assert session.grant is None
        with pytest.raises(CandidateUnavailable, match="offline"):
            _ = session.endpoint
    assert not grants


@pytest.mark.parametrize(
    "failure", ["unavailable", "incompatible", "missing_profile", "missing_socket"]
)
async def test_unusable_server_fails_candidate_discovery(
    candidate, monkeypatch, failure
):
    import httpx

    profiles = set(candidate_run.JOB_PROFILES.values())
    if failure == "missing_profile":
        profiles.remove("tuner_val")
    payload = {
        "roles": [{"role": name, "url_path": f"/mcp/{name}"} for name in profiles],
        "tuner_jobs": {
            "version": 2 if failure == "incompatible" else 1,
            "control_socket": str(candidate.control_socket),
        },
    }
    real_client = httpx.AsyncClient

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        return real_client(
            **kwargs,
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    503 if failure == "unavailable" else 200, json=payload
                )
            ),
        )

    monkeypatch.setattr(httpx, "AsyncClient", client)
    with pytest.raises(CandidateUnavailable):
        await CandidateRun.discover(candidate.target, 3, False)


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
    grant = JobGrant(
        endpoint="/mcp/tuner_review/job",
        profile="tuner_review",
        token="fixture",
        saved_files_dir=tmp_path,
        actions=["ping"],
    )
    session = CandidateSession(
        "preflight", tmp_path, tmp_path, tmp_path, candidate.target.kiln_host, grant
    )
    with pytest.raises(CandidateUnavailable, match=r"references/missing\.md"):
        await candidate_run.verify_candidate(session, eval_build_enabled=False)
    assert procedure("eval_build") not in read


@pytest.mark.parametrize("failure", ["bind", "close"])
@pytest.mark.parametrize(
    "problem", [candidate_run.JobConnectionError, ConnectionResetError, TimeoutError]
)
async def test_lease_failure_names_stage_and_cleans_scratch(
    candidate, tmp_path, monkeypatch, failure, problem
):
    scratch = []
    answers = tmp_path.parent / (tmp_path.name + "-answers")
    answers.mkdir()

    @asynccontextmanager
    async def bind(_socket, reg):
        scratch.append(reg.scratch_dir)
        if failure == "bind":
            raise problem("fixture failure")
        yield JobGrant(
            profile="tuner_review",
            endpoint="/mcp/tuner_review/job",
            token="fixture",
            saved_files_dir=answers,
            actions=["ping"],
        )
        raise problem("fixture failure")

    monkeypatch.setattr(candidate_run, "bind_job", bind)
    with pytest.raises(
        CandidateUnavailable,
        match="could not bind" if failure == "bind" else "did not confirm revocation",
    ):
        async with candidate.session(tmp_path, "preflight", None):
            assert failure == "close"
    assert not scratch[0].exists()


async def test_cancellation_survives_failed_revocation(
    candidate, tmp_path, monkeypatch
):
    import asyncio

    answers = tmp_path.parent / (tmp_path.name + "-answers")
    answers.mkdir()

    @asynccontextmanager
    async def bind(_socket, reg):
        yield JobGrant(
            profile="tuner_review",
            endpoint="/mcp/tuner_review/job",
            token="fixture",
            saved_files_dir=answers,
            actions=["ping"],
        )
        raise ConnectionResetError("fixture close")

    monkeypatch.setattr(candidate_run, "bind_job", bind)
    with pytest.raises(asyncio.CancelledError):
        async with candidate.session(tmp_path, "preflight", None) as job:
            raise asyncio.CancelledError()
    assert not job.scratch.exists()

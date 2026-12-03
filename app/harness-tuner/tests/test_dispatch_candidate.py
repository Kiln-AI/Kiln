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


@pytest.mark.parametrize("cli", ["claude -p", "codex exec", "opencode run"])
@pytest.mark.parametrize("job", ["baseline_review", "analyze_experiment_results"])
async def test_native_train_counts_ready_before_agent_cli(
    cli, job, candidate, tmp_path, monkeypatch
):
    from fake_kiln import FakeKiln

    from conftest import fix_item
    from kiln_harness_tuner import orchestrator, trace_stats
    from kiln_harness_tuner.cli import StatePaths, build_ctx
    from kiln_harness_tuner.dispatch.claude_cli import ClaudeCliDispatcher
    from kiln_harness_tuner.schemas import (
        AgentResult,
        AnalysisInput,
        BaselineReviewInput,
    )

    state = StatePaths(tmp_path / "state")
    run_dir = tmp_path / "run"
    ctx = build_ctx(
        candidate.target,
        FakeKiln(),
        state=state,
        agents_dir=tmp_path,
        run_id="r",
        run_dir=run_dir,
        candidate_run=candidate,
        agent_cli=parse_agent_cli(cli),
    )
    role = candidate_run.JOB_PROFILES[job]
    active = AsyncMock(return_value=[({"id": "eval"}, "judge")])
    monkeypatch.setattr(orchestrator, "_active_evals", active)
    configs = ["baseline"] if job == "baseline_review" else ["candidate", "parent"]
    requests = []

    def results(request):
        assert request.headers["X-Kiln-Role"] == role and dict(request.url.params) == {
            "split": "train"
        }
        rc = request.url.path.split("/")[-2]
        assert rc in configs
        requests.append(rc)
        rows = []
        for item in ("sample", "unsampled", "redacted"):
            trace = [{"role": "user", "content": "sensitive subject message"}]
            rows.append(
                {
                    "eval_run": {"eval_input_id": item, "task_run_trace": trace},
                    "task_run_trace": None if item == "redacted" else trace,
                }
            )
        return httpx.Response(200, json={"results": rows})

    client_type = httpx.AsyncClient
    monkeypatch.setattr(
        trace_stats.httpx,
        "AsyncClient",
        lambda **kw: client_type(transport=httpx.MockTransport(results), **kw),
    )
    ctx.dispatch._child_env = {
        "HOME": str(tmp_path),
        "XDG_DATA_HOME": str(tmp_path / "data"),
    }

    async def inspect(self, agent, label, prompt, output_model, **kwargs):
        session = self._job
        assert requests == configs
        assert session is not None and session.job == job
        for rc in configs:
            file = Path(session.run_context["train_trace_stats"][rc])
            assert str(file) in prompt and file.is_relative_to(session.scratch)
            assert "## Items" in file.read_text() and "## Tools" in file.read_text()
            assert (
                run_dir / "scratch" / "traces" / rc / "_stats" / "eval" / "sample.json"
            ).is_file()
            data = json.loads(file.with_suffix(".json").read_text())
            assert all(
                row["chars_by_role"]["user"] == len("sensitive subject message")
                for row in data["items"]
            )
            assert [r["item_id"] for r in data["items"]] == (
                ["sample"] if job == "baseline_review" else ["sample", "unsampled"]
            )
            assert sorted(
                f.stem for f in (file.parent / "_stats" / "eval").glob("*.json")
            ) == [r["item_id"] for r in data["items"]]
            assert all(
                "sensitive subject message" not in f.read_text()
                for f in file.parent.rglob("*")
                if f.is_file()
            )
        argv = await self._candidate_argv(session, "test", None)
        if cli.startswith("claude"):
            permissions = json.loads(
                (session.private_dir / "settings.json").read_text()
            )["permissions"]["allow"]
            assert (
                f"Read(/{session.scratch}/**)" in permissions
                and str(session.scratch) in argv
            )
            assert all("Write(" not in rule for rule in permissions)
        elif cli.startswith("codex"):
            profile = tomllib.loads(
                next(arg for arg in argv if arg.startswith("permissions."))
            )["permissions"]
            assert (
                next(iter(profile.values()))["filesystem"][str(session.scratch)]
                == "read"
            )
        else:
            permission = json.loads(
                (session.private_dir / "opencode.json").read_text()
            )["permission"]
            assert (
                permission["read"][f"{session.scratch}/**"] == "allow"
                and "edit" not in permission
            )
        return AgentResult(status="failed_expected", detail="done")

    monkeypatch.setattr(ClaudeCliDispatcher, "_dispatch", inspect)
    if job == "baseline_review":
        req = BaselineReviewInput(
            baseline={"rc_id": "baseline"},
            detections=[],
            samples=[{"eval_id": "eval", "item_ids": ["sample"]}],
            known_smells=[],
        )
    else:
        req = AnalysisInput(
            rc_id="candidate",
            parent_rc_id="parent",
            item=fix_item(),
            bundle={"per_eval": [], "errors": [], "spend_total_usd": 0},
            experiment_memory_id="memory",
        )
    result = await getattr(ctx.dispatch, job)(req)
    assert result.status == "failed_expected"
    active.assert_awaited_once()


async def test_trace_counts_fail_closed_on_heldout_parent(
    candidate, tmp_path, monkeypatch
):
    from conftest import fix_item, make_ctx
    from kiln_harness_tuner import orchestrator, trace_stats
    from kiln_harness_tuner.schemas import AnalysisInput

    ctx = make_ctx()
    ctx.run_dir = tmp_path / "run"
    ctx.analyzer.heldout_ids = frozenset({"heldout"})
    monkeypatch.setattr(
        orchestrator,
        "_active_evals",
        AsyncMock(return_value=[({"id": "eval"}, "judge")]),
    )
    requests = []

    def results(request):
        rc = request.url.path.split("/")[-2]
        requests.append(rc)
        item = "train" if rc == "candidate" else "heldout"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "eval_input_id": item,
                        "task_run_trace": [{"role": "user", "content": "text"}],
                    }
                ]
            },
        )

    client_type = httpx.AsyncClient
    monkeypatch.setattr(
        trace_stats.httpx,
        "AsyncClient",
        lambda **kw: client_type(transport=httpx.MockTransport(results), **kw),
    )
    req = AnalysisInput(
        rc_id="candidate",
        parent_rc_id="parent",
        item=fix_item(),
        bundle={"per_eval": [], "errors": [], "spend_total_usd": 0},
        experiment_memory_id="memory",
    )
    async with candidate.session(ctx.run_dir, "analyze_experiment_results") as session:
        await trace_stats.TraceStatsPreparer(ctx).prepare(session, req)
        assert requests == ["candidate", "parent"]
        assert not (ctx.run_dir / "scratch").exists()
        assert not list(session.scratch.iterdir()) and not session.run_context


async def test_concurrent_snapshots_serialize_archive_and_drain_cancelled_writer(
    candidate, tmp_path, monkeypatch
):
    import asyncio
    import threading

    from conftest import make_ctx
    from kiln_harness_tuner import orchestrator, trace_stats
    from kiln_harness_tuner.schemas import BaselineReviewInput

    ctx = make_ctx()
    ctx.run_dir = tmp_path / "run"
    prep = trace_stats.TraceStatsPreparer(ctx)
    req = BaselineReviewInput(
        baseline={"rc_id": "baseline"}, samples=[], detections=[], known_smells=[]
    )
    monkeypatch.setattr(
        orchestrator,
        "_active_evals",
        AsyncMock(return_value=[({"id": "eval"}, "judge")]),
    )
    main_thread = threading.get_ident()
    rows = [
        {
            "eval_input_id": "train",
            "task_run_trace": [{"role": "user", "content": "abcd"}],
        }
    ]
    monkeypatch.setattr(
        trace_stats.Analyzer, "stored_results", AsyncMock(return_value=rows)
    )
    count = trace_stats._eval_counts

    def check_count(*args):
        assert threading.get_ident() != main_thread
        return count(*args)

    monkeypatch.setattr(trace_stats, "_eval_counts", check_count)

    entered = threading.Event()
    release = threading.Event()
    active = threading.Lock()
    archive_calls = []
    write = trace_stats.TraceWriter.write_count_snapshot

    def check_write(writer, *args):
        assert threading.get_ident() != main_thread
        if writer.root.is_relative_to(ctx.run_dir):
            assert active.acquire(blocking=False), (
                "overlapping archives wrote concurrently"
            )
            try:
                archive_calls.append(args[0])
                entered.set()
                assert release.wait(5)
                return write(writer, *args)
            finally:
                active.release()
        return write(writer, *args)

    monkeypatch.setattr(trace_stats.TraceWriter, "write_count_snapshot", check_write)
    async with (
        candidate.session(ctx.run_dir, "baseline_review") as one,
        candidate.session(ctx.run_dir, "baseline_review") as two,
    ):
        first = asyncio.create_task(prep.prepare(one, req))
        assert await asyncio.to_thread(entered.wait, 5)
        started = asyncio.Event()
        original_to_thread = asyncio.to_thread

        async def watch_write(func, *args):
            if func is trace_stats._write_snapshots:
                started.set()
            return await original_to_thread(func, *args)

        monkeypatch.setattr(asyncio, "to_thread", watch_write)
        second = asyncio.create_task(prep.prepare(two, req))
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            first.cancel()
            await asyncio.sleep(0)
            first.cancel()
            await asyncio.sleep(0)
            assert not first.done() and not second.done()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await first
        await second
        assert archive_calls == ["baseline", "baseline"]
        assert Path(two.run_context["train_trace_stats"]["baseline"]).is_file()
    assert not one.scratch.exists() and not two.scratch.exists()


async def test_builder_resumes_after_trusted_preview(candidate, tmp_path, monkeypatch):
    from conftest import fix_item
    from kiln_harness_tuner.dispatch import build_workflows
    from kiln_harness_tuner.schemas import BaselineRef, RcBuildInput
    from kiln_harness_tuner.trainset import FILE_NAME, TrainSet

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    TrainSet().write(run_dir / FILE_NAME)
    client = AsyncMock()
    client.call.side_effect = [{"valid": True}, {"turn_mode": "single_turn"}]
    monkeypatch.setattr(build_workflows, "KilnClient", lambda _: client)
    client.__aenter__.return_value = client
    path = procedure("create_experiment_rc")
    prompts = []

    async def cli(argv, *, stdin_text, **_):
        prompts.append(stdin_text)
        if len(prompts) == 1:
            assert "preview_transform" in stdin_text
            data = {
                "workflow": "preview_transform",
                "arguments": {"template": "{{ input }}"},
            }
        else:
            assert "--resume" in argv
            assert '"valid":true' in stdin_text
            data = {"rc_id": "fixture-config", "build_notes": "checked the template"}
        stdout = json.dumps(
            [
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {
                                "type": "tool_use",
                                "id": "read",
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
                                "tool_use_id": "read",
                                "content": "procedure",
                            }
                        ]
                    },
                },
                {
                    "type": "result",
                    "session_id": "session",
                    "result": json.dumps({"status": "ok", "data": data}),
                },
            ]
        )
        return SubprocessResult(returncode=0, stdout=stdout, stderr="")

    runner = AsyncMock()
    runner.run.side_effect = cli
    dispatch = make_dispatcher(
        parse_agent_cli("claude -p"),
        candidate.target,
        tmp_path,
        runner=runner,
        candidate_run=candidate,
        run_dir=run_dir,
    )
    built = await dispatch.create_experiment_rc(
        RcBuildInput(item=fix_item(), baseline=BaselineRef(rc_id="base"))
    )
    assert built.data is not None and built.data.rc_id == "fixture-config"
    assert len(prompts) == 2 and client.call.await_count == 2


async def test_prior_wave_train_notes_reach_connected_planner_and_analyst(
    candidate, tmp_path, monkeypatch
):
    from fake_dispatcher import ok

    from conftest import fix_item, make_ctx, make_plan
    from kiln_harness_tuner import orchestrator, trace_stats
    from kiln_harness_tuner.dispatch.claude_cli import ClaudeCliDispatcher
    from kiln_harness_tuner.schemas import (
        AgentResult,
        AnalysisInput,
        BaselineRef,
        FailureNote,
    )
    from kiln_harness_tuner.trainset import TrainSet

    ctx = make_ctx()
    ctx.run_dir = tmp_path / "run"
    ctx.run_dir.mkdir()
    ctx.train_set_path = ctx.run_dir / "train_set.json"
    allowed = frozenset({*(f"train{i}" for i in range(30)), "redacted", "mixed"})
    TrainSet(eval_inputs=allowed, per_eval={"eval": allowed}).write(ctx.train_set_path)
    dispatch = make_dispatcher(
        parse_agent_cli("claude -p"),
        candidate.target,
        agents_dir=tmp_path,
        run_dir=ctx.run_dir,
        candidate_run=candidate,
    )
    ctx.dispatch = dispatch
    dispatch.prepare_trace_stats = trace_stats.TraceStatsPreparer(ctx).prepare
    monkeypatch.setattr(
        orchestrator,
        "_active_evals",
        AsyncMock(return_value=[({"id": "eval"}, "judge")]),
    )
    reads = []

    def serve(request):
        assert request.headers["X-Kiln-Role"] == "tuner_plan"
        assert dict(request.url.params) == {"split": "train"}
        rc = request.url.path.split("/")[-2]
        reads.append(rc)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "eval_run": {"eval_input_id": item},
                        "input": "permitted dataset input",
                        "output": None if item in {"redacted", "mixed"} else "ok",
                    }
                    for item in sorted(allowed)
                ]
                + [
                    {
                        "eval_run": {"eval_input_id": "mixed"},
                        "output": "authorized replicate",
                    }
                ]
            },
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(
        trace_stats.httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(serve), **kw),
    )
    calls = []

    async def inspect(self, agent, label, prompt, output_model, **kwargs):
        calls.append(agent)
        self._job.evidence.skill_reads.append(procedure(agent))
        if len(calls) == 1:
            assert "prior_failure_notes" not in self._job.run_context
            plan = make_plan()
            plan.failure_notes = [
                FailureNote(
                    eval_id="eval",
                    item_id=item,
                    kind="config",
                    lost_at=f"observation-{item}!",
                )
                for item in [*sorted(allowed), "heldout"]
            ]
            return ok(plan)
        notes = self._job.run_context["prior_failure_notes"]
        assert len(notes) == 24
        assert all(
            n["item_id"] in allowed - {"redacted", "mixed"}
            and n["run_config_id"] == "prior"
            for n in notes
        )
        assert all(n["lost_at"] in prompt for n in notes)
        assert (
            "observation-heldout!" not in prompt
            and "observation-redacted!" not in prompt
        )
        if agent == "batch_plan":
            return ok(make_plan())
        return AgentResult(status="failed_expected", detail="observed")

    monkeypatch.setattr(ClaudeCliDispatcher, "_dispatch", inspect)
    for wave, parent in [(1, "prior"), (2, "promoted")]:
        await orchestrator._dispatch_plan(
            ctx,
            wave=wave,
            wrap_up=False,
            baseline=BaselineRef(rc_id=parent),
            user_guidance="Improve",
            phase="plan",
            prior=None,
        )
    req = AnalysisInput(
        rc_id="candidate",
        parent_rc_id="promoted",
        item=fix_item(),
        bundle={"per_eval": [], "errors": [], "spend_total_usd": 0},
        experiment_memory_id="exp",
    )
    await dispatch.analyze_experiment_results(req)
    assert calls == ["batch_plan", "batch_plan", "analyze_experiment_results"]
    assert reads == ["prior", "prior", "candidate", "promoted"]

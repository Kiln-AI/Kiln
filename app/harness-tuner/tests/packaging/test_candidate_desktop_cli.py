"""Opt-in, account-free integration with the real desktop server and installed CLIs."""

import asyncio
import json
import os
import shutil
import socket
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import smoke_candidate_clients
from fastapi.responses import JSONResponse
from smoke_candidate_clients import (
    COMMANDS,
    Fixture,
    Handler,
    Trial,
    client_path,
    configure_model,
)

from kiln_harness_tuner.cli import make_dispatcher, parse_agent_cli
from kiln_harness_tuner.dispatch.candidate_run import CandidateRun, procedure
from kiln_harness_tuner.dispatch.claude_cli import AsyncioSubprocessRunner
from kiln_harness_tuner.schemas import (
    DescribeEvalInput,
    IntegrityReviewInput,
    TargetBlock,
)


def test_explicit_acceptance_rejects_a_missing_client(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["smoke", "claude", "codex"])
    monkeypatch.setattr(
        shutil, "which", lambda name: "/bin/claude" if name == "claude" else None
    )
    with pytest.raises(SystemExit) as exc:
        smoke_candidate_clients.main()
    assert exc.value.code == 2
    assert "requested client executable missing: codex" in capsys.readouterr().err


def test_npm_codex_can_find_only_its_runtime_outside_the_system_path(
    tmp_path, monkeypatch
):
    install = tmp_path / "node-install"
    install.mkdir()
    node = install / "node"
    node.touch(mode=0o755)
    (install / "unrelated-command").touch(mode=0o755)
    monkeypatch.setenv("PATH", str(install))

    path = client_path("codex", tmp_path)
    exposed = shutil.which("node", path=path)
    assert exposed and Path(exposed).samefile(node)
    assert shutil.which("unrelated-command", path=path) is None
    assert client_path("opencode", tmp_path) == os.defpath


class DesktopTrial(Trial):
    def tool_call(self):
        if self.job.connection is None:
            return None
        task = "/api/projects/424242000001/tasks/424242000002"
        calls = [
            ("kiln_skill", {"path": procedure(self.job.job)}),
            (
                "call_kiln_api",
                {
                    "method": "GET",
                    "url_path": "/ping" if self.job.job == "preflight" else task,
                },
            ),
        ]
        if self.job.job != "preflight":
            calls.append(
                ("call_kiln_api", {"method": "GET", "url_path": "/api/projects"})
            )
        if self.step >= len(calls):
            return None
        name, args = calls[self.step]
        if self.kind == "codex":
            return "mcp__kiln", name, args
        return None, ("mcp__kiln__" if self.kind == "claude" else "kiln_") + name, args


class DesktopModel(Handler):
    def model(self, data):
        text = json.dumps(data)
        if "Fixture task" in text:
            self.server.trial.results.add("scoped-task-response")
        super().model(data)

    def mcp(self, data):
        raise AssertionError("The client sent a Kiln request to the model fixture.")

    def final_message(self):
        if self.server.trial.job.connection is None:
            data = {"flags": [], "notes": "Fixture offline review"}
        elif self.server.trial.job.job == "preflight":
            data = {"ping": "pong"}
        else:
            data = {
                "overview": "Fixture overview",
                "description": "Fixture description",
            }
        return (
            "```json\n"
            + json.dumps({"status": "ok", "data": data, "detail": None})
            + "\n```"
        )


class LocalModelRunner(AsyncioSubprocessRunner):
    def __init__(self, kind, server, codex_tool_host):
        super().__init__()
        self.kind = kind
        self.codex_tool_host = codex_tool_host
        self.origin = f"http://127.0.0.1:{server.server_port}"

    async def run(self, argv, *, stdin_text, timeout_secs, cwd, session_env=None):
        assert session_env is not None
        root = Path(cwd).parent
        if self.kind == "claude":
            session_env["CLAUDE_CONFIG_DIR"] = str(root / "claude")
        configure_model(self.kind, self.origin, root, argv, session_env)
        if self.codex_tool_host:
            argv[-3:-3] = ["--enable", "code_mode", "--enable", "code_mode_only"]
        return await super().run(
            argv,
            stdin_text=stdin_text,
            timeout_secs=min(timeout_secs, 60),
            cwd=cwd,
            session_env=session_env,
        )


def desktop_for_project(project_path, tmp_path, monkeypatch):
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "true")
    monkeypatch.setenv("KILN_SKIP_REMOTE_MODEL_LIST", "true")
    from kiln_ai.utils.config import Config

    from app.desktop.desktop_server import ThreadedServer, server_config

    isolated = Config()
    monkeypatch.setattr(Config, "shared", lambda: isolated)
    isolated.projects = [str(project_path)]
    monkeypatch.setattr(
        "app.desktop.studio_server.kiln_mcp_mount.default_tmp_root",
        lambda: tmp_path / "public",
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return ThreadedServer(server_config(port, "127.0.0.1")), f"http://127.0.0.1:{port}"


@pytest.mark.skipif(
    os.environ.get("KILN_TEST_INSTALLED_JOB_CLIS") != "1",
    reason="requires local sockets and installed agent CLIs",
)
@pytest.mark.parametrize(
    ("kind", "codex_tool_host"),
    [(kind, False) for kind in COMMANDS] + [("codex", True)],
)
async def test_installed_client_on_real_desktop(
    kind, codex_tool_host, tmp_path, monkeypatch
):
    from kiln_ai.datamodel import Project, Task

    if not shutil.which(kind):
        pytest.fail(f"Installed-client acceptance requires {kind}")
    project_path = tmp_path / "project" / "project.kiln"
    project_path.parent.mkdir()
    project = Project(id="424242000001", name="Fixture", path=project_path)
    project.save_to_file()
    assert project.id is not None
    Task(
        id="424242000002",
        parent=project,
        name="Fixture task",
        instruction="Review the form.",
    ).save_to_file()
    run = tmp_path / "run"
    run.mkdir()
    desktop, host = desktop_for_project(project_path, tmp_path, monkeypatch)
    target = TargetBlock(
        kiln_host=host,
        project_id=project.id,
        task_id="424242000002",
        project_path=str(project_path.parent),
    )
    with Fixture(("127.0.0.1", 0), DesktopModel) as model, desktop.run_in_thread():
        thread = threading.Thread(target=model.serve_forever, daemon=True)
        thread.start()
        try:
            candidate = await CandidateRun.discover(target)
            leased = []
            session = CandidateRun.session

            @asynccontextmanager
            async def observe(self, run_dir, job):
                async with session(self, run_dir, job) as bound:
                    if bound.connection:
                        assert bound.connection.saved_files_dir.is_dir()
                    leased.append(bound)
                    model.trial = DesktopTrial(kind, bound, bound.scratch, project_path)
                    yield bound

            monkeypatch.setattr(CandidateRun, "session", observe)
            command = COMMANDS[kind]
            if kind == "opencode":
                # Newer than the CLI's embedded catalog. The model fixture only
                # supplies the transport, so the launcher must register the model.
                command = "opencode run -m zai-coding-plan/fixture-future-model"
                catalog = tmp_path / "model-cache" / "opencode" / "models.json"
                catalog.parent.mkdir(parents=True)
                catalog.write_text(
                    json.dumps(
                        {
                            "zai-coding-plan": {
                                "models": {
                                    "fixture-future-model": {
                                        "limit": {"context": 65536, "output": 4096},
                                        "tool_call": True,
                                    },
                                }
                            }
                        }
                    )
                )
            cli = parse_agent_cli(command)
            dispatcher = make_dispatcher(
                cli,
                target,
                tmp_path,
                candidate_run=candidate,
                run_dir=run,
                runner=LocalModelRunner(kind, model, codex_tool_host),
            )
            dispatcher._child_env = {
                "HOME": str(tmp_path / "login"),
                "PATH": client_path(kind, tmp_path),
                "CODEX_HOME": str(tmp_path / "codex-login"),
                "CLAUDE_CONFIG_DIR": str(tmp_path / "claude-login"),
                "XDG_DATA_HOME": str(tmp_path / "opencode-login"),
                "XDG_CACHE_HOME": str(tmp_path / "model-cache"),
            }
            # Resolve the real executable before the fixture replaces PATH and HOME.
            executable = shutil.which(cli.bin)
            assert executable
            setattr(dispatcher, f"_{kind}_bin", executable)
            await dispatcher.preflight()
            result = await dispatcher.describe_eval(
                DescribeEvalInput(eval_id="424242000003", eval_name="Fixture eval")
            )
            assert result.status == "ok", result
            assert "scoped-task-response" in model.trial.results
            _, preflight, describe = leased
            assert {entry.endpoint for entry in leased} == {host + "/mcp/tuner_review"}
            assert preflight.evidence.skill_reads == [procedure("preflight")]
            assert preflight.evidence.api_calls == [
                {"method": "GET", "url_path": "/ping"}
            ]
            assert describe.evidence.skill_reads == [procedure("describe_eval")]
            assert describe.evidence.api_calls == [
                {
                    "method": "GET",
                    "url_path": f"/api/projects/{target.project_id}/tasks/{target.task_id}",
                }
            ]
            assert describe.evidence.failed_calls == 1
            assert sorted(
                json.loads(path.read_text())["job"]
                for path in (run / "job_evidence").glob("*.json")
            ) == ["describe_eval", "preflight"]
            assert all(
                entry.connection.saved_files_dir.is_dir() and not entry.scratch.exists()
                for entry in leased
            )
            if codex_tool_host:
                offline = await dispatcher.integrity_review(
                    IntegrityReviewInput(
                        candidate_rc_id="424242000004",
                        candidate_instructions="Fixture",
                        baseline_instructions="Fixture",
                        judge_texts={},
                    )
                )
                assert (
                    offline.status == "ok"
                    and offline.data.notes == "Fixture offline review"
                )
                assert not model.trial.calls
                assert leased[-1].connection is None
        finally:
            await asyncio.to_thread(model.shutdown)
            thread.join()


@pytest.mark.skipif(
    not (
        {"KILN_TEST_TUNER_WHEEL_PYTHON", "KILN_TEST_FROZEN_TUNER"} & os.environ.keys()
    ),
    reason="the installed-wheel smoke supplies its isolated interpreter",
)
@pytest.mark.parametrize("override", [False, True])
def test_installed_wheel_on_real_desktop(
    tmp_path, monkeypatch, agent_cli_homes, state_dir, override
):
    import sys

    from smoke_installed_wheel import (
        EXAMPLE_PROJECT,
        PROJECT_ID,
        TASK_ID,
        run,
        write_fake_claude,
    )

    python = Path(os.environ.get("KILN_TEST_TUNER_WHEEL_PYTHON", sys.executable))
    frozen = os.environ.get("KILN_TEST_FROZEN_TUNER")
    command = (
        [frozen, "harness-tuner"] if frozen else [str(python.parent / "harness-tuner")]
    )
    assert not (python.parent / "harness-tuner-gateway-mcp").exists()
    project = tmp_path / "project"
    shutil.copytree(EXAMPLE_PROJECT, project)
    cwd = tmp_path / "empty"
    cwd.mkdir()
    fakebin = tmp_path / "fakebin"
    write_fake_claude(fakebin, python)
    env = {
        "HOME": str(agent_cli_homes),
        "PATH": str(fakebin),
        "PYINSTALLER_SUPPRESS_SPLASH_SCREEN": "1",
        "KILN_SKIP_REMOTE_MODEL_LIST": "true",
        "LITELLM_LOCAL_MODEL_COST_MAP": "true",
    }
    if override:
        env["KILN_HARNESS_TUNER_HOME"] = str(state_dir)
    else:
        state_dir = agent_cli_homes / ".kiln_ai" / "harness_tuner"
    assert shutil.which("harness-tuner-gateway-mcp", path=env["PATH"]) is None
    desktop, host = desktop_for_project(project / "project.kiln", tmp_path, monkeypatch)
    monkeypatch.setattr(
        "app.desktop.studio_server.provider_api.available_models",
        AsyncMock(
            return_value=[
                {
                    "provider_id": "openrouter",
                    "provider_name": "OpenRouter",
                    "models": [],
                }
            ]
        ),
    )
    # Stop the loop at setup, before any task model or eval job can start.
    writes = []

    @desktop.config.app.middleware("http")
    async def stop_at_first_write(request, call_next):
        if request.method != "GET" and request.url.path.startswith("/api/"):
            writes.append(request.url.path)
            return JSONResponse(
                status_code=405, content={"detail": "wheel smoke stops at setup"}
            )
        return await call_next(request)

    with desktop.run_in_thread():
        result = run(
            "shared-role installed-wheel startup",
            [
                *command,
                "--agent-cli",
                "claude -p",
                "--kiln-host",
                host,
                "--project-id",
                PROJECT_ID,
                "--task-id",
                TASK_ID,
                "--project-path",
                str(project),
                "--no-interaction",
                "--no-progress",
            ],
            cwd=cwd,
            env=env,
            expect=1,
        )
    assert writes == [f"/api/projects/{PROJECT_ID}/memories"], result.stderr
    assert "wheel smoke stops at setup" in result.stderr
    (receipt,) = (state_dir / "runs").glob("*/job_evidence/*.json")
    evidence = json.loads(receipt.read_text())
    assert evidence["status"] == "ok"
    assert evidence["profile"] == "tuner_review"
    assert evidence["skill_reads"] == [procedure("preflight")]
    assert evidence["api_calls"] == [{"method": "GET", "url_path": "/ping"}]
    assert evidence["total_calls"] == 3 and evidence["failed_calls"] == 1
    assert not (agent_cli_homes / ".claude" / "skills").exists()
    assert not list((state_dir / "agents").rglob("*"))
    assert not list((state_dir / "runs").glob("*/mcp_config*.json"))
    assert not list(cwd.iterdir())

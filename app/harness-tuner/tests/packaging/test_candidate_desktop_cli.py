"""Opt-in, account-free integration with the real desktop server and installed CLIs."""

import asyncio
import json
import os
import shutil
import socket
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from smoke_candidate_clients import COMMANDS, Fixture, Handler, Trial, configure_model

from kiln_harness_tuner.cli import make_dispatcher, parse_agent_cli
from kiln_harness_tuner.dispatch.candidate_run import CandidateRun, procedure
from kiln_harness_tuner.dispatch.claude_cli import AsyncioSubprocessRunner
from kiln_harness_tuner.gateway.trainset import FILE_NAME, TrainSet
from kiln_harness_tuner.schemas import DescribeEvalInput, TargetBlock

pytestmark = pytest.mark.skipif(
    os.environ.get("KILN_TEST_INSTALLED_JOB_CLIS") != "1",
    reason="requires local sockets and installed agent CLIs",
)


class DesktopTrial(Trial):
    def tool_call(self):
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
        grant = self.server.trial.job.grant
        if grant is not None and grant.token in text:
            self.reply({"error": "The client included its bearer in model input."}, 400)
            return
        if "Fixture task" in text:
            self.server.trial.results.add("scoped-task-response")
        super().model(data)

    def mcp(self, data):
        raise AssertionError("The client sent a Kiln request to the model fixture.")

    def final_message(self):
        data = (
            {"ping": "pong"}
            if self.server.trial.job.job == "preflight"
            else {"overview": "Fixture overview", "description": "Fixture description"}
        )
        return (
            "```json\n"
            + json.dumps({"status": "ok", "data": data, "detail": None})
            + "\n```"
        )


class LocalModelRunner(AsyncioSubprocessRunner):
    def __init__(self, kind, server):
        super().__init__()
        self.kind = kind
        self.origin = f"http://127.0.0.1:{server.server_port}"

    async def run(self, argv, *, stdin_text, timeout_secs, cwd, session_env=None):
        assert session_env is not None
        root = Path(cwd).parent
        if self.kind == "claude":
            session_env["CLAUDE_CONFIG_DIR"] = str(root / "claude")
        configure_model(self.kind, self.origin, root, argv, session_env)
        return await super().run(
            argv,
            stdin_text=stdin_text,
            timeout_secs=min(timeout_secs, 60),
            cwd=cwd,
            session_env=session_env,
        )


@pytest.mark.parametrize("kind", list(COMMANDS))
async def test_installed_client_on_real_desktop(kind, tmp_path, monkeypatch):
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "true")
    monkeypatch.setenv("KILN_SKIP_REMOTE_MODEL_LIST", "true")
    from kiln_ai.datamodel import Project, Task
    from kiln_ai.utils.config import Config

    from app.desktop.desktop_server import ThreadedServer, server_config

    if not shutil.which(kind):
        pytest.skip(f"{kind} unavailable")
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
    # Config setters may persist. All reads and writes use pytest's temporary home.
    isolated = Config()
    monkeypatch.setattr(Config, "shared", lambda: isolated)
    isolated.projects = [str(project_path)]
    isolated.enable_tuner_job_connections = True
    monkeypatch.setattr(
        "app.desktop.studio_server.kiln_mcp_mount.default_tmp_root",
        lambda: tmp_path / "public",
    )
    run = tmp_path / "run"
    run.mkdir()
    TrainSet().write(run / FILE_NAME)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    host = f"http://127.0.0.1:{port}"
    desktop = ThreadedServer(config=server_config(port, "127.0.0.1"))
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
            candidate = await CandidateRun.discover(target, 3, False)
            leased = []
            session = CandidateRun.session

            @asynccontextmanager
            async def observe(self, run_dir, job, request):
                async with session(self, run_dir, job, request) as bound:
                    assert bound.grant is not None
                    assert bound.grant.saved_files_dir.is_dir()
                    leased.append(bound)
                    model.trial = DesktopTrial(kind, bound, bound.scratch, project_path)
                    yield bound

            monkeypatch.setattr(CandidateRun, "session", observe)
            cli = parse_agent_cli(COMMANDS[kind])
            dispatcher = make_dispatcher(
                cli,
                target,
                tmp_path,
                candidate_run=candidate,
                run_dir=run,
                runner=LocalModelRunner(kind, model),
            )
            dispatcher._child_env = {
                "HOME": str(tmp_path / "login"),
                "PATH": os.defpath,
                "CODEX_HOME": str(tmp_path / "codex-login"),
                "CLAUDE_CONFIG_DIR": str(tmp_path / "claude-login"),
                "XDG_DATA_HOME": str(tmp_path / "opencode-login"),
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
            setup, preflight, describe = leased
            distinct_leases = len({entry.grant.token for entry in leased})
            assert distinct_leases == 3
            assert procedure("describe_eval") in setup.grant.evidence.skill_reads
            assert preflight.grant.evidence.skill_reads == [procedure("preflight")]
            assert preflight.grant.evidence.api_calls == [
                {"method": "GET", "url_path": "/ping"}
            ]
            assert describe.grant.evidence.skill_reads == [procedure("describe_eval")]
            assert describe.grant.evidence.api_calls == [
                {
                    "method": "GET",
                    "url_path": f"/api/projects/{target.project_id}/tasks/{target.task_id}",
                }
            ]
            assert describe.grant.evidence.failed_calls == 1
            assert sorted(
                json.loads(path.read_text())["job"]
                for path in (run / "job_evidence").glob("*.json")
            ) == ["describe_eval", "preflight"]
            async with httpx.AsyncClient(timeout=10, trust_env=False) as http:
                for entry in leased:
                    assert (
                        not entry.grant.saved_files_dir.exists()
                        and not entry.scratch.exists()
                    )
                    denied = await http.post(
                        entry.endpoint,
                        headers={"Authorization": "Bearer " + entry.grant.token},
                        json={},
                    )
                    assert denied.status_code == 403
        finally:
            await asyncio.to_thread(model.shutdown)
            thread.join()

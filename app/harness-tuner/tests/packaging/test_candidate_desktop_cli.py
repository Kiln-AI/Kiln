"""Opt-in, account-free integration with the real desktop server and installed CLIs."""

import asyncio
import json
import os
import shutil
import socket
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from smoke_candidate_clients import COMMANDS, Fixture, Handler, Trial, configure_model

from kiln_harness_tuner.cli import make_dispatcher, parse_agent_cli
from kiln_harness_tuner.dispatch.candidate_run import CandidateRun, procedure
from kiln_harness_tuner.dispatch.claude_cli import AsyncioSubprocessRunner
from kiln_harness_tuner.schemas import (
    DescribeEvalInput,
    IntegrityReviewInput,
    TargetBlock,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("KILN_TEST_INSTALLED_JOB_CLIS") != "1",
    reason="requires local sockets and installed agent CLIs",
)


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


@pytest.mark.parametrize(
    ("kind", "codex_tool_host"),
    [(kind, False) for kind in COMMANDS] + [("codex", True)],
)
async def test_installed_client_on_real_desktop(
    kind, codex_tool_host, tmp_path, monkeypatch
):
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
    monkeypatch.setattr(
        "app.desktop.studio_server.kiln_mcp_mount.default_tmp_root",
        lambda: tmp_path / "public",
    )
    run = tmp_path / "run"
    run.mkdir()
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
                "PATH": os.defpath,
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

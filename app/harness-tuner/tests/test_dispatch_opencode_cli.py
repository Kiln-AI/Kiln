"""OpenCodeCliDispatcher against canned `opencode run --format json` event
streams (the shapes a live `opencode 1.19.3` printed): the
command, the per-session config and its permission rules, the output read,
the shared repair and error paths, the transcript export. No live calls."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from test_dispatch_claude_cli import (
    AGENTS_DIR,
    BATCH_PLAN_INPUT,
    PLAN_DATA,
    TARGET,
    FakeRunner,
    ScriptedSessions,
    envelope_text,
    ok_proc,
)

from kiln_harness_tuner.dispatch.base import AgentDispatcher
from kiln_harness_tuner.dispatch.claude_cli import (
    SubprocessResult,
)
from kiln_harness_tuner.dispatch.opencode_cli import (
    OpenCodeCliDispatcher,
    read_opencode_output,
)
from kiln_harness_tuner.provider_errors import ProviderQuotaError

SESSION = "ses_ea21e5e4affe408oVOyU7M1r44"


def step(tokens: int = 11_000, cost: float = 0.0, reason: str = "stop") -> list[dict]:
    return [
        {"type": "step_finish", "sessionID": SESSION,
         "part": {"type": "step-finish", "reason": reason,
                  "tokens": {"total": tokens, "input": tokens - 10, "output": 10},
                  "cost": cost}},
    ]  # fmt: skip


def opencode_events(
    final: str | None, *, cost: float = 0.0, error: str | None = None
) -> str:
    events: list[dict] = [
        {"type": "step_start", "sessionID": SESSION, "part": {"type": "step-start"}},
        {"type": "text", "sessionID": SESSION,
         "part": {"type": "text", "text": "Reading the skill."}},
        {"type": "tool_use", "sessionID": SESSION,
         "part": {"type": "tool", "tool": "read", "state": {"status": "completed"}}},
        *step(5_000, cost, "tool-calls"),
    ]  # fmt: skip
    if error is not None:
        events.append(
            {
                "type": "error",
                "sessionID": SESSION,
                "error": {"name": "APIError", "data": {"message": error}},
            }
        )
    else:
        events.append(
            {"type": "step_start", "sessionID": SESSION, "part": {"type": "step-start"}}
        )
        if final is not None:
            events.append(
                {"type": "text", "sessionID": SESSION,
                 "part": {"type": "text", "text": final}}
            )  # fmt: skip
        events += step(6_000, cost)
    return "\n".join(json.dumps(e) for e in events) + "\n"


def run_dir(tmp_path: Path) -> Path:
    return tmp_path / "state" / "runs" / "r1"


def make(tmp_path: Path, script, **kwargs):
    runner = FakeRunner(script=list(script))
    kwargs.setdefault("run_dir", run_dir(tmp_path))
    dispatcher = OpenCodeCliDispatcher(
        TARGET,
        tmp_path,
        runner=runner,
        candidate_run=ScriptedSessions(tmp_path),
        **kwargs,
    )
    return dispatcher, runner


def test_it_is_an_agent_dispatcher(tmp_path):
    dispatcher, _ = make(tmp_path, [])
    assert isinstance(dispatcher, AgentDispatcher)


class TestReadingTheOutput:
    def test_session_final_message_and_tokens(self):
        cli = read_opencode_output(opencode_events("the answer"))
        assert cli is not None
        assert cli.session_id == SESSION
        # The last step's text, not the first step's.
        assert cli.result_text == "the answer"
        assert cli.error is None
        assert cli.usage.tokens == 11_000
        assert cli.usage.cost_usd == 0

    def test_a_priced_session_books_its_cost(self):
        cli = read_opencode_output(opencode_events("x", cost=0.02))
        assert cli is not None
        assert cli.usage.cost_usd == pytest.approx(0.04)

    def test_an_error_event_is_the_sessions_error(self):
        cli = read_opencode_output(opencode_events(None, error="Insufficient balance"))
        assert cli is not None
        assert cli.error == "Insufficient balance"

    @pytest.mark.parametrize("stdout", ["", "not json\n"])
    def test_no_event_is_no_output(self, stdout):
        assert read_opencode_output(stdout) is None


class TestDispatching:
    async def test_ok(self, tmp_path):
        dispatcher, runner = make(
            tmp_path, [ok_proc(opencode_events(envelope_text(PLAN_DATA)))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok", result
        assert result.usage.tokens == 11_000
        (call,) = runner.calls
        assert Path(call.cwd) == AGENTS_DIR

    async def test_a_bad_envelope_is_repaired_in_the_same_session(self, tmp_path):
        dispatcher, runner = make(
            tmp_path,
            [
                ok_proc(opencode_events("no fence here")),
                ok_proc(opencode_events(envelope_text(PLAN_DATA))),
            ],
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        repair = runner.calls[1].argv
        assert repair[repair.index("--session") + 1] == SESSION

    async def test_a_quota_failure_stops_the_run(self, tmp_path):
        stdout = opencode_events(None, error="You have exceeded your usage limit")
        dispatcher, _ = make(tmp_path, [SubprocessResult(1, stdout, "")])
        with pytest.raises(ProviderQuotaError):
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)

    async def test_an_exit_with_no_event_is_a_crash(self, tmp_path):
        dispatcher, _ = make(
            tmp_path,
            [SubprocessResult(1, "", "boom")] * 4,
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "agent_crash"


class TestTranscripts:
    async def test_the_export_is_copied_redacted(self, tmp_path, monkeypatch):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            body = {
                "info": {"id": SESSION},
                "token": "sk-abcdefghijklmnopqrstuvwxyz0123",
                # Longer than a pipe buffer: a piped export is cut off at 64 KiB.
                "padding": "x" * 100_000,
            }
            # The export writes to a file, never to a pipe.
            assert "capture_output" not in kwargs
            kwargs["stdout"].write(json.dumps(body))
            return subprocess.CompletedProcess(argv, 0, None, "")

        monkeypatch.setattr(
            "kiln_harness_tuner.dispatch.opencode_cli.subprocess.run", fake_run
        )
        dispatcher, _ = make(
            tmp_path,
            [ok_proc(opencode_events(envelope_text(PLAN_DATA)))],
            run_id="r1",
            traces_root=tmp_path / "traces",
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert calls == [["opencode", "export", SESSION, "--pure"]]
        (copied,) = (tmp_path / "traces").rglob(f"*{SESSION}.jsonl")
        assert "sk-abcdefghijklmnopqrstuvwxyz0123" not in copied.read_text()
        (export,) = (tmp_path).rglob(f"export-{SESSION}.json")
        assert len(json.loads(export.read_text())["padding"]) == 100_000
        assert not list(tmp_path.rglob("*.part"))

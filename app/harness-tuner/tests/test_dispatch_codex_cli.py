"""CodexCliDispatcher against canned `codex exec --json` event streams (the
shapes a live `codex-cli 0.155` printed): the command and its
fence, the output read, the shared repair and error paths, the transcript
copy. No live calls."""

from __future__ import annotations

import itertools
import json
import tomllib
from pathlib import Path

import pytest
from test_dispatch_claude_cli import (
    AGENTS_DIR,
    BASELINE,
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
    DispatchTimeoutError,
    SubprocessResult,
)
from kiln_harness_tuner.dispatch.codex_cli import (
    CodexCliDispatcher,
    codex_install_paths,
    permission_profile,
    read_codex_output,
    toml_string,
    toml_value,
)
from kiln_harness_tuner.provider_errors import ProviderQuotaError
from kiln_harness_tuner.schemas import ExperimentItem, RcBuildInput

THREAD = "01a0ec67-0a77-7cd0-b931-bfa7114ba47a"


def codex_events(
    final: str | None,
    *,
    thread: str = THREAD,
    input_tokens: int = 60_000,
    output_tokens: int = 250,
    failed: str | None = None,
) -> str:
    events: list[dict] = [{"type": "thread.started", "thread_id": thread}]
    events.append({"type": "turn.started"})
    events.append(
        {
            "type": "item.completed",
            "item": {"id": "item_0", "type": "agent_message", "text": "Working."},
        }
    )
    events.append(
        {
            "type": "item.completed",
            "item": {
                "id": "item_1",
                "type": "command_execution",
                "command": "/bin/zsh -lc 'cat /elsewhere'",
                "aggregated_output": "cat: /elsewhere: Operation not permitted\n",
                "exit_code": 1,
                "status": "completed",
            },
        }
    )
    if final is not None:
        events.append(
            {
                "type": "item.completed",
                "item": {"id": "item_2", "type": "agent_message", "text": final},
            }
        )
    if failed is not None:
        events.append({"type": "error", "message": failed})
        events.append({"type": "turn.failed", "error": {"message": failed}})
    else:
        events.append(
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": input_tokens,
                    "cached_input_tokens": input_tokens // 2,
                    "output_tokens": output_tokens,
                    "reasoning_output_tokens": 0,
                },
            }
        )
    return "\n".join(json.dumps(e) for e in events) + "\n"


def make(tmp_path: Path, script, **kwargs) -> tuple[CodexCliDispatcher, FakeRunner]:
    runner = FakeRunner(script=list(script))
    dispatcher = CodexCliDispatcher(
        TARGET,
        tmp_path,
        runner=runner,
        candidate_run=ScriptedSessions(tmp_path),
        run_dir=tmp_path / "run",
        codex_sessions_dir=tmp_path / "sessions",
        **kwargs,
    )
    return dispatcher, runner


def config_of(argv: list[str]) -> dict[str, str]:
    """`-c key=value` pairs of an argv, by key."""
    out = {}
    for flag, value in itertools.pairwise(argv):
        if flag == "-c":
            key, _, rest = value.partition("=")
            out[key] = rest
    return out


class TestTheProtocol:
    def test_it_is_an_agent_dispatcher(self, tmp_path):
        dispatcher, _ = make(tmp_path, [])
        assert isinstance(dispatcher, AgentDispatcher)


class TestReadingTheOutput:
    def test_session_final_message_and_tokens(self):
        cli = read_codex_output(codex_events("the answer"))
        assert cli is not None
        assert cli.session_id == THREAD
        # The LAST agent message, not the first progress note.
        assert cli.result_text == "the answer"
        assert cli.error is None
        # Cached input is inside `input_tokens`; no cost is reported.
        assert cli.usage.tokens == 60_250
        assert cli.usage.cost_usd == 0.0

    def test_a_failed_turn_is_the_sessions_error(self):
        cli = read_codex_output(codex_events(None, failed="usage limit reached"))
        assert cli is not None and cli.error == "usage limit reached"

    def test_an_item_level_error_is_only_a_warning(self):
        stream = codex_events("ok") + json.dumps(
            {
                "type": "item.completed",
                "item": {"id": "w", "type": "error", "message": "fallback metadata"},
            }
        )
        cli = read_codex_output(stream)
        assert cli is not None and cli.error is None

    @pytest.mark.parametrize("stdout", ["", "not json\n", "[1, 2]\n"])
    def test_no_event_is_no_output(self, stdout):
        assert read_codex_output(stdout) is None


def skill(folder: Path, name: str | None = None) -> Path:
    """A skill folder holding a SKILL.md; returns the file. The skill's name
    is the folder name unless `name` is given."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "SKILL.md"
    path.write_text(
        f"---\nname: {name or folder.name}\ndescription: d\n---\n",
        encoding="utf-8",
    )
    return path


def parse_toml_value(value: str) -> object:
    """A `codex -c key=<value>` value, read as Codex reads it: TOML."""
    return tomllib.loads(f"x = {value}")["x"]


def disabled_paths(argv: list[str]) -> list[str]:
    """The paths a session's `skills.config` turns off, from its TOML form."""
    value = config_of(argv).get("skills.config")
    if value is None:
        return []
    entries = parse_toml_value(value)
    assert isinstance(entries, list)
    assert all(entry["enabled"] is False for entry in entries)
    return [entry["path"] for entry in entries]


class TestTomlValues:
    def test_forms(self):
        assert toml_value(True) == "true"
        assert toml_value(3) == "3"
        assert toml_value('a "quoted" path\\x') == '"a \\"quoted\\" path\\\\x"'
        assert toml_value(["a", 1]) == '["a", 1]'
        assert toml_value({"k": {"n": False}}) == '{"k" = {"n" = false}}'

    @pytest.mark.parametrize(
        "text",
        [
            'a "quoted" path',
            "C:\\back\\slashes\\",
            "with space",
            "café",
            "rocket-🚀",
            "𝄞 outside the BMP",
            "tab\tnew\nline\rcr\bbs\fff",
            "nul\x00 unit\x1f del\x7f",
            "",
        ],
    )
    def test_any_string_round_trips_through_toml(self, text):
        assert parse_toml_value(toml_string(text)) == text
        value = toml_value([{"path": text, "enabled": False}])
        assert parse_toml_value(value) == [{"path": text, "enabled": False}]
        assert parse_toml_value(toml_value({text: 1})) == {text: 1}

    def test_non_ascii_is_written_as_it_is(self):
        """Not as a `\\u` escape: the escape of an emoji is a surrogate
        pair, which TOML refuses."""
        assert toml_string("rocket-🚀") == '"rocket-🚀"'

    def test_a_lone_surrogate_has_no_toml_form(self):
        with pytest.raises(ValueError, match="surrogate"):
            toml_string("bad-\udcff")

    def test_the_profile_is_an_allow_list(self, tmp_path):
        profile = permission_profile(tmp_path, writable=True)
        assert profile["filesystem"][":root"] == "deny"
        assert profile["network"] == {"enabled": False}


class TestDispatching:
    async def test_ok(self, tmp_path):
        dispatcher, runner = make(
            tmp_path, [ok_proc(codex_events(envelope_text(PLAN_DATA)))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert result.data is not None and result.data.items[0].id == "w1-1"
        assert result.usage.tokens == 60_250
        assert result.usage.cost_usd == 0.0
        (call,) = runner.calls
        assert call.cwd == str(AGENTS_DIR)
        # The envelope contract rides the prompt, as for Claude.
        assert "Output requirements" in call.stdin_text

    async def test_a_bad_envelope_is_repaired_in_the_same_thread(self, tmp_path):
        dispatcher, runner = make(
            tmp_path,
            [
                ok_proc(codex_events("no json here")),
                ok_proc(codex_events(envelope_text(PLAN_DATA))),
            ],
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        repair = runner.calls[1].argv
        assert repair[:3] == ["codex", "exec", "resume"]
        assert THREAD in repair
        assert result.usage.tokens == 2 * 60_250

    async def test_a_quota_failure_stops_the_run(self, tmp_path):
        failed = SubprocessResult(
            returncode=1,
            stdout=codex_events(None, failed="You've hit your usage limit."),
            stderr="",
        )
        dispatcher, _ = make(tmp_path, [failed])
        with pytest.raises(ProviderQuotaError):
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)

    async def test_a_provider_error_rides_the_ladder(self, tmp_path):
        message = '{"status":400,"error":{"message":"model not supported"}}'
        failed = SubprocessResult(
            returncode=1, stdout=codex_events(None, failed=message), stderr=""
        )
        dispatcher, _ = make(tmp_path, [failed])
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error is not None
        assert result.error.error_class == "provider_error"

    async def test_an_exit_with_no_event_is_a_crash(self, tmp_path):
        crashed = SubprocessResult(returncode=2, stdout="", stderr="boom")
        dispatcher, _ = make(tmp_path, [crashed])
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.error is not None
        assert result.error.error_class == "agent_crash"
        assert result.error.detail.startswith("codex exited 2")

    async def test_a_timeout_is_not_resumed(self, tmp_path):
        # The builder is a resume-on-timeout role under Claude; Codex cannot
        # name the killed session, so the ladder re-runs it instead.
        dispatcher, runner = make(
            tmp_path, [DispatchTimeoutError("codex exec exceeded 1800s")]
        )
        item = ExperimentItem.model_validate(PLAN_DATA["items"][0])
        result = await dispatcher.create_experiment_rc(
            RcBuildInput(item=item, baseline=BASELINE)
        )
        assert result.error is not None and result.error.error_class == "timeout"
        assert len(runner.calls) == 1


class TestTranscripts:
    async def test_the_rollout_is_copied_redacted(self, tmp_path):
        day = tmp_path / "batch_plan" / "codex" / "sessions" / "2026" / "09" / "29"
        day.mkdir(parents=True)
        (day / f"rollout-2026-09-29T17-02-50-{THREAD}.jsonl").write_text(
            '{"line": "api_key=sk-abcdefghijklmnopqrstuvwxyz0123"}\n'
        )
        dispatcher, _ = make(
            tmp_path,
            [ok_proc(codex_events(envelope_text(PLAN_DATA)))],
            traces_root=tmp_path / "traces",
            run_id="260929-1700",
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        (copied,) = (tmp_path / "traces").rglob(f"*{THREAD}.jsonl")
        assert "sk-abcdefghijklmnopqrstuvwxyz0123" not in copied.read_text()


class TestTheInstallPaths:
    """codex-cli 0.162 re-runs its own binary under the profile, by the path
    it was started from."""

    def _standalone(self, tmp_path, monkeypatch):
        home = tmp_path / "home"
        release = home / ".codex/packages/standalone/releases/0.162.1"
        (release / "bin").mkdir(parents=True)
        (release / "bin" / "codex").write_text("")
        current = home / ".codex/packages/standalone/current"
        current.symlink_to(release, target_is_directory=True)
        (home / ".local/bin").mkdir(parents=True)
        link = home / ".local/bin/codex"
        link.symlink_to(current / "bin" / "codex")
        monkeypatch.setattr(
            "kiln_harness_tuner.dispatch.codex_cli.Path.home", lambda: home
        )
        monkeypatch.setattr(
            "kiln_harness_tuner.dispatch.codex_cli.shutil.which", lambda _b: str(link)
        )
        return home, release

    def test_every_folder_on_the_link_chain_and_the_release(
        self, tmp_path, monkeypatch
    ):
        home, release = self._standalone(tmp_path, monkeypatch)
        paths = codex_install_paths("codex")
        assert paths == [
            home / ".local/bin",
            home / ".codex/packages/standalone",
            release.resolve(),
        ]
        # Never the home directory, nor `~/.codex` with its auth.json.
        assert home not in paths
        assert home / ".codex" not in paths

    def test_not_on_path(self, monkeypatch):
        monkeypatch.setattr(
            "kiln_harness_tuner.dispatch.codex_cli.shutil.which", lambda _b: None
        )
        assert codex_install_paths("codex") == []

    def test_a_binary_straight_in_home_opens_nothing_above_it(
        self, tmp_path, monkeypatch
    ):
        home = tmp_path / "home"
        home.mkdir()
        (home / "codex").write_text("")
        monkeypatch.setattr(
            "kiln_harness_tuner.dispatch.codex_cli.Path.home", lambda: home
        )
        monkeypatch.setattr(
            "kiln_harness_tuner.dispatch.codex_cli.shutil.which",
            lambda _b: str(home / "codex"),
        )
        assert codex_install_paths("codex") == []

    def test_the_profile_reads_them(self, tmp_path):
        profile = permission_profile(
            tmp_path, writable=True, install_paths=[Path("/opt/codex")]
        )
        assert profile["filesystem"]["/opt/codex"] == "read"

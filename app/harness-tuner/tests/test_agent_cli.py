"""`--agent-cli`: parsing the command, choosing the adapter, and the start-up
check that sends one short prompt through it. No live calls."""

from __future__ import annotations

import shlex
from pathlib import Path

import pytest
from test_dispatch_claude_cli import TARGET

from kiln_harness_tuner.cli import (
    DISPATCHERS,
    ConfigRenderError,
    build_parser,
    check_role_efforts,
    make_dispatcher,
)
from kiln_harness_tuner.dispatch.agent_cli import (
    CLAUDE_SETTINGS_PROBLEM,
    DEFAULT_AGENT_CLI,
    parse_agent_cli,
)
from kiln_harness_tuner.dispatch.claude_cli import (
    ClaudeCliDispatcher,
)
from kiln_harness_tuner.dispatch.codex_cli import CodexCliDispatcher
from kiln_harness_tuner.dispatch.opencode_cli import OpenCodeCliDispatcher

AGENTS_DIR = Path("/nonexistent/state/agents/claude/0.1.0")
REQUIRED = ["--project-path", "p", "--project-id", "1", "--task-id", "2"]


class TestParsing:
    def test_the_default_is_claude(self):
        assert build_parser().parse_args(REQUIRED).agent_cli == DEFAULT_AGENT_CLI
        cli = parse_agent_cli(DEFAULT_AGENT_CLI)
        assert (cli.kind, cli.bin, cli.options, cli.model) == (
            "claude",
            "claude",
            (),
            None,
        )

    def test_codex_with_a_model(self):
        cli = parse_agent_cli("codex exec -m gpt-6.1-sol --oss")
        assert cli.kind == "codex"
        assert cli.model == "gpt-6.1-sol"
        assert cli.options == ("--oss",)

    @pytest.mark.parametrize(
        "effort_option",
        [
            ["-c", "model_reasoning_effort=xhigh"],
            ["--config", 'model_reasoning_effort="xhigh"'],
            ["-c=model_reasoning_effort=xhigh"],
            ["-c", "model_reasoning_effort=low", "-c", "model_reasoning_effort=xhigh"],
        ],
    )
    def test_codex_effort_is_its_reasoning_effort_config(self, effort_option):
        text = shlex.join(
            ["codex", "exec", "-m", "gpt-6.1-sol", *effort_option, "-c", "a.b=1"]
        )
        cli = parse_agent_cli(text)
        assert cli.effort == "xhigh"
        assert cli.options == ("-c", "a.b=1")

    def test_an_unknown_claude_effort_is_refused(self):
        # Claude Code would ignore it with a warning and use its own default.
        with pytest.raises(ValueError, match="not a Claude Code effort level"):
            parse_agent_cli("claude -p --effort extreme")

    @pytest.mark.parametrize(
        "text",
        [
            "claude -p --settings own.json",
            "claude -p --settings=own.json --verbose",
            "claude --settings '{\"env\": {}}' -p",
        ],
    )
    def test_a_claude_settings_option_is_refused(self, text):
        """Claude Code reads only the last `--settings`, and that is always
        the run's own file: the user's file would have no effect."""
        with pytest.raises(ValueError) as caught:
            parse_agent_cli(text)
        message = str(caught.value)
        assert message == CLAUDE_SETTINGS_PROBLEM
        assert "\n" not in message
        assert "settings.json" in message

    def test_codex_and_opencode_keep_their_own_settings_options(self):
        # The refusal is Claude's alone: the other CLIs read no Claude
        # Code settings file.
        assert parse_agent_cli("codex exec -c a.b=1").options == ("-c", "a.b=1")
        assert parse_agent_cli("opencode run --settings x").options == (
            "--settings",
            "x",
        )

    def test_opencode_with_a_model_and_a_variant(self):
        cli = parse_agent_cli(
            "opencode run -m zai-coding-plan/glm-5.3-flash --variant high"
        )
        assert cli.kind == "opencode"
        assert cli.model == "zai-coding-plan/glm-5.3-flash"
        assert cli.effort == "high"
        assert cli.options == ()

    def test_claude_flags_anywhere_and_equals_form(self):
        cli = parse_agent_cli("claude --model=sonnet -p --effort medium --verbose")
        assert (cli.model, cli.effort, cli.options) == (
            "sonnet",
            "medium",
            ("--verbose",),
        )

    def test_the_subcommand_may_be_left_out(self):
        assert parse_agent_cli("codex -m x").model == "x"
        assert parse_agent_cli("opencode").options == ()

    def test_a_path_to_the_executable(self):
        cli = parse_agent_cli("/opt/bin/codex exec")
        assert (cli.kind, cli.bin) == ("codex", "/opt/bin/codex")

    @pytest.mark.parametrize("text", ["", "aider --yes", "codex exec -m"])
    def test_refused(self, text):
        with pytest.raises(ValueError):
            parse_agent_cli(text)

    def test_each_kind_has_an_adapter(self):
        assert {k: v[0] for k, v in DISPATCHERS.items()} == {
            "claude": ClaudeCliDispatcher,
            "codex": CodexCliDispatcher,
            "opencode": OpenCodeCliDispatcher,
        }


class TestTheRunWideModel:
    def test_claude_keeps_its_pinned_defaults(self):
        dispatcher = make_dispatcher(parse_agent_cli("claude -p"), TARGET, AGENTS_DIR)
        assert dispatcher._model_for("generality_review") == "sonnet"
        assert dispatcher._model_for("batch_plan") == "opus"

    def test_a_named_model_replaces_them(self):
        dispatcher = make_dispatcher(
            parse_agent_cli("claude -p --model haiku --effort low"),
            TARGET,
            AGENTS_DIR,
            models={"batch_plan": "opus"},
        )
        assert dispatcher._model_for("generality_review") == "haiku"
        assert dispatcher._effort_for("generality_review") == "low"
        assert dispatcher._model_for("batch_plan") == "opus"


def test_a_role_effort_claude_code_lacks_is_refused():
    claude = parse_agent_cli("claude -p")
    check_role_efforts(claude, {"batch_plan": "max"})
    with pytest.raises(ConfigRenderError, match="--agent-effort batch_plan"):
        check_role_efforts(claude, {"batch_plan": "ultra"})
    # Codex checks its own levels in the start-up prompt.
    check_role_efforts(parse_agent_cli("codex exec"), {"batch_plan": "ultra"})

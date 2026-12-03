"""Codex client adapter for role-scoped Kiln MCP sessions."""

from __future__ import annotations

import json
import logging
import os
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any, ClassVar

from kiln_harness_tuner.dispatch.candidate_run import (
    JOB_TOOLS,
    CandidateSession,
)
from kiln_harness_tuner.dispatch.claude_cli import (
    AsyncioSubprocessRunner,
    ClaudeCliDispatcher,
    CliRound,
)
from kiln_harness_tuner.schemas import TargetBlock, Usage

logger = logging.getLogger(__name__)

CODEX_EFFORT = "high"
PROFILE = "kiln_harness_tuner"
DEFAULT_CODEX_SESSIONS_DIR = Path.home() / ".codex" / "sessions"


# Codex features the permission profile does not govern, each a way around
# the file fence or out of the session: connectors, plugins, the browser,
# Computer Use, sub-agents, installs. Off by name; `--strict-config` fails
# the session if the installed Codex release rejects any name.
DISABLED_FEATURES = (
    "apps",
    "plugins",
    "remote_plugin",
    "browser_use",
    "browser_use_external",
    "browser_use_full_cdp_access",
    "computer_use",
    "in_app_browser",
    "in_app_local_automation",
    "multi_agent",
    "skill_mcp_dependency_install",
    "tool_suggest",
    "image_generation",
)

# An MCP tool call can wait on a Kiln job (`run_train_eval`, `run_task`); the
# role's own wall-clock cap bounds the session, not a per-call timeout. The
# first spawn of a server may sync a uv environment.
MCP_TOOL_TIMEOUT_SECS = 30 * 60
MCP_STARTUP_TIMEOUT_SECS = 120


# The TOML basic-string escapes. Every other control character (U+0000 to
# U+001F, and U+007F) gets a `\uXXXX` escape.
_TOML_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


def toml_string(value: str) -> str:
    """`value` as a TOML basic string. Characters outside ASCII stay as they
    are: TOML takes UTF-8 text, and a `\\u` escape of a UTF-16 surrogate
    pair (what `json.dumps` writes for an emoji) is not valid TOML. Raises
    ValueError for a lone surrogate, which no TOML text can hold."""
    out: list[str] = []
    for char in value:
        code = ord(char)
        if char in _TOML_ESCAPES:
            out.append(_TOML_ESCAPES[char])
        elif code < 0x20 or code == 0x7F:
            out.append(f"\\u{code:04X}")
        elif 0xD800 <= code <= 0xDFFF:
            raise ValueError(f"no TOML form for the lone surrogate U+{code:04X}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def toml_value(value: Any) -> str:
    """`value` as a TOML inline value, for `codex -c key=<value>`."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return toml_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return (
            "{"
            + ", ".join(
                f"{toml_string(str(k))} = {toml_value(v)}" for k, v in value.items()
            )
            + "}"
        )
    raise TypeError(f"no TOML form for {type(value).__name__}")


def _link_folders(path: Path) -> list[Path]:
    """Every folder that holds a link `path` resolves through, in order."""
    out: list[Path] = []
    todo = [Path(os.path.abspath(path))]
    while todo and len(out) < 40:  # a link loop ends here
        current = todo.pop()
        for prefix in [*reversed(current.parents[:-1]), current]:
            if prefix.is_symlink():
                out.append(prefix.parent)
                target = Path(os.readlink(prefix))
                if not target.is_absolute():
                    target = prefix.parent / target
                todo.append(Path(os.path.abspath(target / current.relative_to(prefix))))
                break
    return out


def codex_install_paths(codex_bin: str) -> list[Path]:
    """The folders Codex runs from, which the profile must keep readable.

    With codex-cli 0.162, Codex starts a helper by running its own
    binary again, under the session's profile, by the path it was started
    from. A standalone install links `~/.local/bin/codex` to
    `~/.codex/packages/standalone/current/bin/codex`, `current` is a link to
    `releases/<version>`, and all of it is inside the home directory the
    profile denies — so the helper could not start and every session
    failed. A profile entry is a folder (an entry for the link file alone
    did not let it start). These are each folder that holds a link on the
    way to the binary, and the release folder (the real binary's
    grandparent) — never the home directory or one of its ancestors, and
    never `~/.codex` itself, which holds `auth.json`. Empty when the binary
    is not on PATH."""
    found = shutil.which(codex_bin)
    if found is None:
        return []
    home = Path.home().resolve()
    real = Path(found).resolve()

    def allowed(folder: Path) -> bool:
        return not home.is_relative_to(folder) and folder != home / ".codex"

    paths: list[Path] = []
    for folder in _link_folders(Path(found)):
        if allowed(folder) and folder not in paths:
            paths.append(folder)
    for folder in (real.parent.parent, real.parent):
        if allowed(folder):
            if folder not in paths:
                paths.append(folder)
            break
    return paths


def permission_profile(
    skills_dir: Path,
    *,
    writable: bool,
    install_paths: Sequence[Path] = (),
    read_paths: Sequence[Path] = (),
    deny_paths: Sequence[Path] = (),
) -> dict[str, Any]:
    """`read_paths`: more folders the session may read — the gateway's
    trace folder for a role that reads traces. `deny_paths`: folders inside
    a readable one that the session may not read. Codex applies the entry
    of the deeper path, so a deny inside a readable folder holds."""
    filesystem: dict[str, Any] = {
        ":root": "deny",
        ":minimal": "read",
        ":workspace_roots": {".": "write" if writable else "read"},
        str(skills_dir.resolve()): "read",
    }
    for path in [*install_paths, *read_paths]:
        filesystem[str(path)] = "read"
    for path in deny_paths:
        filesystem[str(path)] = "deny"
    return {
        "description": "Kiln Harness Tuner agent session: its workspace and the skills",
        "filesystem": filesystem,
        "network": {"enabled": False},
    }


def read_codex_output(stdout: str) -> CliRound | None:
    """`codex exec --json` prints one JSON event per line. The session id is
    `thread.started`'s, the final message the last `agent_message`, the usage
    `turn.completed`'s; a `turn.failed` is the session's own error. None when
    no event parses."""
    session_id: str | None = None
    final: str | None = None
    tokens: int | None = None
    incomplete_tokens = False
    error: str | None = None
    seen = False
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        seen = True
        kind = event.get("type")
        if kind == "thread.started" and isinstance(event.get("thread_id"), str):
            session_id = event["thread_id"]
        elif kind == "item.completed":
            item = event.get("item")
            if (
                isinstance(item, dict)
                and item.get("type") == "agent_message"
                and isinstance(item.get("text"), str)
            ):
                final = item["text"]
        elif kind == "turn.completed":
            usage = event.get("usage")
            if not isinstance(usage, dict) or not any(
                isinstance(usage.get(key), (int, float))
                for key in ("input_tokens", "output_tokens")
            ):
                incomplete_tokens = True
            if isinstance(usage, dict):
                # Cached input is counted inside `input_tokens`.
                for key in ("input_tokens", "output_tokens"):
                    value = usage.get(key)
                    if isinstance(value, (int, float)):
                        tokens = (tokens or 0) + int(value)
        elif kind == "turn.failed":
            err = event.get("error")
            message = err.get("message") if isinstance(err, dict) else None
            error = str(message or "turn failed")
    if not seen:
        return None
    round_usage = Usage(tokens=tokens) if tokens is not None else Usage()
    if incomplete_tokens:
        round_usage.mark_incomplete_tokens()
    return CliRound(
        session_id=session_id,
        result_text=final,
        usage=round_usage,
        error=error,
    )


class CodexCliDispatcher(ClaudeCliDispatcher):
    """AgentDispatcher over `codex exec`."""

    CLI_NAME = "codex exec"
    SIGN_IN_HINT = "the Codex sign-in every agent session needs (`codex login`)"
    READS_ERROR_ON_NONZERO_EXIT = True
    # Each round reports its own cost (or none), so nothing is subtracted.
    RESUME_COST_IS_SESSION_TOTAL = False
    # No model option unless one is named: Codex's own default model.
    DEFAULT_MODEL = None
    MODEL_DEFAULTS: ClassVar[dict[str, str]] = {}
    DEFAULT_EFFORT = CODEX_EFFORT
    HAS_MAX_TURNS = False

    def __init__(
        self,
        target: TargetBlock,
        agents_dir: Path,
        *,
        codex_bin: str = "codex",
        codex_sessions_dir: Path = DEFAULT_CODEX_SESSIONS_DIR,
        runner: Any = None,
        **kwargs: Any,
    ):
        super().__init__(
            target,
            agents_dir,
            runner=runner or AsyncioSubprocessRunner(),
            **kwargs,
        )
        self._codex_bin = codex_bin
        self._codex_sessions_dir = codex_sessions_dir
        self._install_paths = codex_install_paths(codex_bin)

    # ---- where it runs ----

    # ---- the command ----

    def _candidate_env(self, job: CandidateSession) -> dict[str, str]:
        env = super()._candidate_env(job)
        return {**env, "CODEX_HOME": str(job.private_dir / "codex")}

    async def _candidate_argv(
        self, job: CandidateSession, session_id: str, resume: str | None
    ) -> list[str]:
        profile = permission_profile(
            job.cwd, writable=False, install_paths=self._install_paths
        )
        home = job.private_dir / "codex"
        home.mkdir(exist_ok=True)
        self._codex_sessions_dir = home / "sessions"
        login = (
            Path(self._child_env.get("CODEX_HOME") or Path.home() / ".codex")
            / "auth.json"
        )
        auth_link = home / "auth.json"
        if login.is_file() and not auth_link.exists():
            auth_link.symlink_to(login)
        fs = profile["filesystem"]
        fs[str(home)] = "deny"
        config = {
            f"permissions.{PROFILE}": profile,
            "default_permissions": PROFILE,
            "approval_policy": "never",
            "web_search": "disabled",
            "model_reasoning_effort": self._effort_for(job.job),
            "shell_environment_policy.inherit": "none",
            "shell_environment_policy.set": {
                "PATH": "/usr/bin:/bin",
                "HOME": str(job.cwd),
            },
            "project_doc_max_bytes": 0,
        }
        if job.connection:
            fs[str(job.connection.saved_files_dir.resolve())] = "read"
            if job.job in {"create_experiment_rc", "probe"}:
                fs[str(job.scratch)] = "write"
            elif "train_trace_stats" in job.run_context:
                fs[str(job.scratch)] = "read"
            server = {
                "url": job.endpoint,
                **({"http_headers": job.probe_headers} if job.probe_headers else {}),
                "enabled_tools": list(JOB_TOOLS),
                "required": True,
                "default_tools_approval_mode": "approve",
                "tool_timeout_sec": MCP_TOOL_TIMEOUT_SECS,
            }
            config_path = home / "config.toml"
            fd = os.open(config_path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as config_file:
                config_file.write("mcp_servers.kiln = " + toml_value(server) + "\n")
        options = [
            "--json",
            "--strict-config",
            "--skip-git-repo-check",
            "--enable",
            "skip_host_skill_discovery",
        ]
        disabled = [
            *DISABLED_FEATURES,
            "shell_snapshot",
            "hooks",
            "skill_search",
            "multi_agent_v2",
            "view_image",
            "goals",
        ]
        if not job.connection:
            disabled += ["code_mode_host", "shell_tool", "unified_exec"]
        for feature in disabled:
            options += ["--disable", feature]
        for key, value in config.items():
            options += ["-c", f"{key}={toml_value(value)}"]
        if model := self._model_for(job.job):
            options += ["-m", model]
        if resume:
            return [self._codex_bin, "exec", "resume", *options, resume, "-"]
        return [self._codex_bin, "exec", *options, "-C", str(job.cwd), "-"]

    # ---- what it printed ----

    def _parse_cli_output(self, stdout: str) -> CliRound | None:
        return read_codex_output(stdout)

    def _transcript_source(self, session_id: str) -> Path | None:
        matches = sorted(
            self._codex_sessions_dir.glob(f"*/*/*/rollout-*-{session_id}.jsonl")
        )
        return matches[-1] if matches else None

    def _recover_timed_out_usage(
        self, label: str, session_id: str, elapsed_secs: float
    ) -> Usage:
        # The id was not chosen before the spawn, so the killed session's
        # transcript cannot be named: nothing to recover, nothing to resume.
        return Usage(wall_secs=elapsed_secs)

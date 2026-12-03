"""CodexCliDispatcher — the dispatcher for the Codex CLI.

One `codex exec` subprocess per call. The prompt, the envelope, the repair
retry, the error routing and the step records are `ClaudeCliDispatcher`'s;
this module replaces the four CLI-specific steps: the command, where it
runs, how its output reads, and where its transcript is.

**The fence.** Codex reads files through its shell, so a loop session keeps
its shell and Codex's own OS sandbox (Seatbelt on macOS, bubblewrap and
Landlock on Linux) is the fence. Every session runs under the permission
profile `kiln_harness_tuner`, passed per call with `-c`:

- the whole disk is denied (`":root" = "deny"`), reads and writes;
- the platform paths common tools need are readable (`":minimal"`);
- the session's own workspace — its scratch directory — is writable, or
  readable only for the val readers;
- the skills folder of the run's agents folder is readable, and nothing
  else of it;
- the gateway's trace folder (`runs/<run_id>/scratch/traces/`) is
  readable to the roles that read traces (`TRACE_READER_ROLES`);
- the expected-output files inside it (`_expected/`) are denied to the
  roles that must not read one (`run_fence.denied_trace_reads`). The entry
  of the deeper path applies;
- the network is off for every command.

This is an allow list, not a deny list: a directory nobody thought to fence is
still fenced. MCP servers run outside the sandbox (Codex's own rule), so the
loop gateway and the skill installer work as they do under Claude Code.

What the profile does not govern — web search, apps and connectors, the
browser, Computer Use, plugins, sub-agents — is switched off by name. The
user's own `~/.codex/config.toml` is not loaded (`--ignore-user-config`), so
none of their MCP servers or settings reach a loop session, and
`--strict-config` makes an unknown key a failure instead of a silent no-op.

**Skills and instructions.** Codex finds skills in `.agents/skills` and
instructions in `AGENTS.md` under its working directory. Each workspace holds
`.agents/skills`, a link to the agents folder's `.agents/skills`
(`install_agents.install_for_run`), which the profile makes readable, and a
copy of the agents folder's `AGENTS.md` (`stage_workspace`).

Codex also lists the user's own skills, from `~/.agents/skills` and
`$CODEX_HOME/skills`, and neither `--ignore-user-config` nor
`--disable plugins` stops that. So each session gets
`-c skills.config=[{path=…, enabled=false}, …]`, one entry for each user skill
file found at spawn time (`disabled_user_skills`). The run's own skills are
never in it. Codex's bundled skills (`$CODEX_HOME/skills/.system`) stay.

**What it does not have.** Codex reports tokens, not cost. The loop shows
the agents in tokens for every agent CLI, so nothing is missing. A session
id cannot be chosen before the spawn, so a session killed at its wall-clock
cap is not resumed; the ladder re-runs it (docs/agent-cli.md section 5).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any, ClassVar

from kiln_harness_tuner.dispatch.candidate_run import (
    JOB_TOOLS,
    CandidateSession,
)
from kiln_harness_tuner.dispatch.claude_cli import (
    CLI_CHECK_ROLE,
    NO_TOOL_ROLES,
    READ_ONLY_ROLES,
    AsyncioSubprocessRunner,
    ClaudeCliDispatcher,
    CliRound,
)
from kiln_harness_tuner.dispatch.run_fence import denied_trace_reads
from kiln_harness_tuner.gateway.hook import SKILL_INSTALLER_TOOLS
from kiln_harness_tuner.gateway.ops import GATEWAY_SERVER, ROLE_OPS, TRACE_READER_ROLES
from kiln_harness_tuner.gateway.trace_files import traces_dir
from kiln_harness_tuner.schemas import TargetBlock, Usage

logger = logging.getLogger(__name__)

CODEX_EFFORT = "high"
PROFILE = "kiln_harness_tuner"
DEFAULT_CODEX_SESSIONS_DIR = Path.home() / ".codex" / "sessions"
SKILLS_LINK = Path(".agents") / "skills"
# The environment variables an MCP server receives from the run.
MCP_ENV_PREFIXES = ("UV_", "PYTHON", "VIRTUAL_ENV")

# Codex finds the user's skills to this depth under each user skill root.
USER_SKILL_SCAN_DEPTH = 6
SKILL_FILE = "SKILL.md"

# Codex features the permission profile does not govern, each a way around
# the file fence or out of the session: connectors, plugins, the browser,
# Computer Use, sub-agents, installs. Off by name; `--strict-config` fails
# the session if a Codex release no longer knows one.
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


def user_skill_roots(environ: dict[str, str] | None = None) -> list[Path]:
    """The folders Codex reads the user's own skills from: `~/.agents/skills`
    and `$CODEX_HOME/skills` (`~/.codex/skills` when `CODEX_HOME` is not
    set)."""
    source = os.environ if environ is None else environ
    home = Path(source["HOME"]) if source.get("HOME") else Path.home()
    codex_home = (
        Path(source["CODEX_HOME"]).expanduser()
        if source.get("CODEX_HOME")
        else home / ".codex"
    )
    return [home / ".agents" / "skills", codex_home / "skills"]


def user_skill_files(roots: Sequence[Path], own_skills: Path) -> list[Path]:
    """Every `SKILL.md` under `roots`, as Codex finds them: in sub-folders to
    `USER_SKILL_SCAN_DEPTH`, through links, not in hidden folders (Codex keeps
    its bundled skills in `.system`). A file that resolves into `own_skills`,
    the run's own skills folder, is left out. A folder the run cannot read is
    skipped: Codex runs as the same user, so it cannot load skills from that
    folder either. A file that does not resolve (a link loop, which raises
    RuntimeError on Python 3.11 and 3.12) is skipped too, and so is a path
    that is not valid UTF-8: no TOML text can name it."""
    own = own_skills.resolve()
    found: list[Path] = []
    for root in roots:
        try:
            if not root.is_dir():
                continue
        except OSError:
            continue
        for folder, subfolders, files in os.walk(root, followlinks=True):
            depth = len(Path(folder).relative_to(root).parts)
            subfolders[:] = (
                sorted(d for d in subfolders if not d.startswith("."))
                if depth < USER_SKILL_SCAN_DEPTH
                else []
            )
            if depth == 0 or SKILL_FILE not in files:
                continue
            path = Path(folder) / SKILL_FILE
            try:
                real = path.resolve()
                str(path).encode("utf-8")
                str(real).encode("utf-8")
            except (OSError, RuntimeError, UnicodeEncodeError):
                continue
            if real.is_relative_to(own):
                continue
            found.append(path)
    return found


def disabled_user_skills(
    own_skills: Path, environ: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """The `skills.config` entries that take the user's own skills out of a
    session: one per user skill file, by the path Codex finds it at and, for
    a file reached through a link, by its real path too."""
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for path in user_skill_files(user_skill_roots(environ), own_skills):
        try:
            real = path.resolve()
        except (OSError, RuntimeError):
            continue  # it changed after the scan
        for form in (str(path), str(real)):
            if form not in seen:
                seen.add(form)
                entries.append({"path": form, "enabled": False})
    return entries


def stage_workspace(workspace: Path, skills_dir: Path, instructions: Path) -> None:
    """Make `workspace` a session folder that finds the run's skills and
    instructions: `.agents/skills`, a link to `skills_dir`, and a copy of
    `instructions` as `AGENTS.md`. A link already there is kept."""
    workspace.mkdir(parents=True, exist_ok=True)
    link = workspace / SKILLS_LINK
    if not link.is_symlink() and not link.exists():
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(skills_dir.resolve(), target_is_directory=True)
    if instructions.is_file():
        copy = workspace / "AGENTS.md"
        # The session writes its workspace: a link planted here would carry
        # this unsandboxed copy to wherever it points.
        if copy.is_symlink():
            copy.unlink()
        shutil.copyfile(instructions, copy)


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


def mcp_tool_names(role: str, server: str) -> list[str]:
    """The tools of `server` the role may call, by bare name."""
    if server == GATEWAY_SERVER:
        return list(ROLE_OPS.get(role, ()))
    prefix = f"mcp__{server}__"
    return [
        t.removeprefix(prefix)
        for t in SKILL_INSTALLER_TOOLS.get(role, ())
        if t.startswith(prefix)
    ]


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
        self._skills_dir = agents_dir / SKILLS_LINK
        self._instructions = agents_dir / "AGENTS.md"
        self._install_paths = codex_install_paths(codex_bin)

    # ---- where it runs ----

    def _workspace(self, label: str | None) -> Path:
        """The session's workspace: its scratch directory, the only path the
        profile opens. Every session gets one — a val reader's is readable
        only — holding the link Codex finds the skills through, and the
        instructions file."""
        name = label or "session"
        root = (
            self._run_dir / "scratch"
            if self._run_dir is not None
            else Path(tempfile.gettempdir()) / "kiln-harness-tuner-codex"
        )
        workspace = root / name
        stage_workspace(workspace, self._skills_dir, self._instructions)
        return workspace

    def _cwd(self, label: str | None) -> Path:
        return self._workspace(label)

    def _trace_reads(self, agent: str) -> list[Path]:
        """The trace folder, for a role that reads traces."""
        if self._run_dir is None or agent not in TRACE_READER_ROLES:
            return []
        folder = traces_dir(self._run_dir.resolve())
        folder.mkdir(parents=True, exist_ok=True)
        return [folder]

    def _trace_denials(self, agent: str) -> list[Path]:
        """The part of the trace folder the role must not read."""
        if self._run_dir is None:
            return []
        return denied_trace_reads(self._run_dir, agent)

    # ---- the command ----

    @staticmethod
    def _mcp_env() -> dict[str, str]:
        """The run's Python (and uv) settings, for each MCP server. Codex
        starts a server with a small default environment, not the session's,
        and the gateway runs on the tuner's own interpreter: without these, a
        `PYTHONPATH` or a `VIRTUAL_ENV` the run was started with does not
        reach it."""
        return {
            name: value
            for name, value in os.environ.items()
            if name.startswith(MCP_ENV_PREFIXES)
        }

    def _mcp_servers(self, agent: str) -> dict[str, dict[str, Any]]:
        if (
            agent in NO_TOOL_ROLES
            or agent == CLI_CHECK_ROLE
            or self._mcp_config_path is None
        ):
            return {}
        path = self._mcp_config_path
        role_path = path.parent / f"mcp_config.{agent}.json"
        if role_path.exists():
            path = role_path
        servers = json.loads(path.read_text()).get("mcpServers", {})
        out: dict[str, dict[str, Any]] = {}
        for name, spec in servers.items():
            out[name] = {
                "command": spec["command"],
                "args": list(spec.get("args", [])),
                "env": self._mcp_env(),
                # Only the role's own tools, and no approval prompt: a
                # `codex exec` session has no one to ask.
                "enabled_tools": mcp_tool_names(agent, name),
                "default_tools_approval_mode": "approve",
                "startup_timeout_sec": MCP_STARTUP_TIMEOUT_SECS,
                "tool_timeout_sec": MCP_TOOL_TIMEOUT_SECS,
            }
        return out

    def _argv(
        self,
        agent: str,
        resume_session_id: str | None = None,
        session_id: str | None = None,
        label: str | None = None,
    ) -> list[str]:
        workspace = self._workspace(label)
        writable = agent not in READ_ONLY_ROLES
        config: list[tuple[str, Any]] = [
            (
                f"permissions.{PROFILE}",
                permission_profile(
                    self._skills_dir,
                    writable=writable,
                    install_paths=self._install_paths,
                    read_paths=self._trace_reads(agent),
                    deny_paths=self._trace_denials(agent),
                ),
            ),
            ("default_permissions", PROFILE),
            ("approval_policy", "never"),
            ("web_search", "disabled"),
            ("model_reasoning_effort", self._effort_for(agent)),
        ]
        # The user's own skills, off by path; read at each spawn.
        disabled = disabled_user_skills(self._skills_dir)
        if disabled:
            config.append(("skills.config", disabled))
        config += [
            (f"mcp_servers.{name}", spec)
            for name, spec in self._mcp_servers(agent).items()
        ]
        options = [
            *self._cli_options,
            "--json",
            "--ignore-user-config",
            "--strict-config",
            "--skip-git-repo-check",
        ]
        for feature in DISABLED_FEATURES:
            options += ["--disable", feature]
        for key, value in config:
            options += ["-c", f"{key}={toml_value(value)}"]
        model = self._model_for(agent)
        if model:
            options += ["-m", model]
        if resume_session_id:
            # `resume` takes no `-C`: the runner's cwd is the workspace.
            return [
                self._codex_bin,
                "exec",
                "resume",
                *options,
                resume_session_id,
                "-",
            ]
        return [self._codex_bin, "exec", *options, "-C", str(workspace), "-"]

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

    def _cli_check_argv(self, folder: Path, label: str) -> list[str]:
        # Codex reads no Claude Code settings file.
        return self._argv(CLI_CHECK_ROLE, label=label)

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

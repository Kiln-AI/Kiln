"""OpenCodeCliDispatcher — the dispatcher for the OpenCode CLI.

One `opencode run` subprocess per call. As for Codex, the prompt, the
envelope, the repair retry, the error routing and the step records are
`ClaudeCliDispatcher`'s; this module replaces the command, where it runs, how
its output reads and where its transcript is.

**The fence.** OpenCode has no OS sandbox. The fence is its permission rules,
which apply to its own tools, and every session runs under a config file the
dispatcher writes for it (`OPENCODE_CONFIG`):

- every tool is denied (`"*": "deny"`), so the shell, web fetch, web search,
  grep, glob, sub-agents and the rest are not in the session at all;
- `read` is allowed in the session's workspace and in the agents folder's
  skills folder, and — for the roles that read traces — in the
  gateway's trace folder, and nowhere else. The expected-output files in
  that folder (`_expected/`) are denied to the roles that must not read
  one (`run_fence.denied_trace_reads`): the deny rule is after the allow
  rule and has the longer pattern, so it applies;
- `edit` is allowed in the workspace except its `.agents/` (the link to the
  shared skills), and denied for the val readers;
- `skill` is allowed for the run's own skills, by name, and denied for every
  other skill (`skill_permission`);
- the role's MCP tools are allowed by name.

This is a tool-level allow list, not an OS one: it is as strong as
OpenCode's own permission checks. OpenCode matches a path rule against the
path relative to its worktree (the git root above the workspace, or `/` when
there is none), so each rule is written in that form and in the absolute form.

**Skills and instructions.** OpenCode finds `.agents/skills` and `AGENTS.md`
in its workspace. As for Codex (`codex_cli.stage_workspace`), each workspace
holds `.agents/skills`, a link to the agents folder's skills, and a copy of
the agents folder's `AGENTS.md`.

OpenCode also finds the user's own skills (`~/.claude/skills`,
`~/.agents/skills`, `~/.config/opencode/skills`), and `--pure` does not stop
that. `OPENCODE_DISABLE_EXTERNAL_SKILLS` is not used: it also hides the
workspace's `.agents/skills`. The `skill` rule denies every skill but the
run's own: OpenCode leaves a denied skill out of the session's skill list
and refuses to load it.

The rule is by name, so it cannot tell two skills of the same name apart.
OpenCode keeps one skill per name, and with opencode 1.19.3 the copy it keeps
changes from start to start. So a user skill with the name of a run skill
(`user_skill_clashes`) stops the run at its start-up check.

**What it does not have.** A session id cannot be chosen before the spawn,
so a session killed at its wall-clock cap is not resumed; the ladder re-runs
it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar, Literal

from pydantic import FiniteFloat, NonNegativeInt, TypeAdapter
from typing_extensions import Required, TypedDict

from kiln_harness_tuner.dispatch.candidate_run import (
    JOB_TOOLS,
    CandidateSession,
    CandidateUnavailable,
)
from kiln_harness_tuner.dispatch.claude_cli import (
    CLI_CHECK_ROLE,
    NO_TOOL_ROLES,
    READ_ONLY_ROLES,
    ClaudeCliDispatcher,
    CliRound,
    PreflightError,
    child_env,
)
from kiln_harness_tuner.dispatch.codex_cli import (
    SKILL_FILE,
    SKILLS_LINK,
    mcp_tool_names,
    stage_workspace,
)
from kiln_harness_tuner.dispatch.run_fence import denied_trace_reads, write_settings
from kiln_harness_tuner.gateway.ops import GATEWAY_SERVER, TRACE_READER_ROLES
from kiln_harness_tuner.gateway.trace_files import traces_dir
from kiln_harness_tuner.schemas import TargetBlock, Usage

logger = logging.getLogger(__name__)

OPENCODE_EFFORT = "high"
# An MCP request can wait on a Kiln job (`run_train_eval`, `run_task`), and
# OpenCode's default is 5 seconds. The role's own wall-clock cap bounds the
# session.
MCP_TIMEOUT_MS = 30 * 60 * 1000
EXPORT_TIMEOUT_SECS = 60


class _TokenLimits(TypedDict, total=False):
    context: Required[NonNegativeInt]
    output: Required[NonNegativeInt]
    input: NonNegativeInt


class _TokenPrices(TypedDict, total=False):
    input: Required[FiniteFloat]
    output: Required[FiniteFloat]
    cache_read: FiniteFloat
    cache_write: FiniteFloat


class _ReasoningOption(TypedDict, total=False):
    type: Required[Literal["toggle", "budget_tokens", "effort"]]
    min: NonNegativeInt | Literal[-1]
    max: NonNegativeInt
    values: list[
        Literal["none", "minimal", "low", "medium", "high", "xhigh", "max", "default"]
    ]


class _ReasoningField(TypedDict):
    field: Literal["reasoning_content", "reasoning_details"]


_Modality = Literal["text", "image", "audio", "video", "pdf"]


class _Modalities(TypedDict):
    input: list[_Modality]
    output: list[_Modality]


class _ModelMetadata(TypedDict, total=False):
    limit: Required[_TokenLimits]
    cost: _TokenPrices
    reasoning: bool
    reasoning_options: list[_ReasoningOption]
    attachment: bool
    tool_call: bool
    temperature: bool
    interleaved: bool | _ReasoningField
    modalities: _Modalities


_MODEL_METADATA = TypeAdapter(_ModelMetadata)


def _catalog_model(model: str | None, environ: Mapping[str, str]) -> dict[str, Any]:
    """Describe the selected model to the isolated CLI using its usual models.dev cache.

    OpenCode's private cache starts empty. Its config accepts additional models for
    built-in providers. Only capability and price fields enter that config: adapter
    packages, endpoints, headers, model aliases and provider options stay with the CLI.
    """
    provider, _, model_id = (model or "").partition("/")
    if not provider or not model_id:
        return {}
    home = Path(environ.get("HOME") or Path.home())
    cache = Path(environ.get("XDG_CACHE_HOME") or home / ".cache")
    try:
        catalog = json.loads((cache / "opencode" / "models.json").read_bytes())
        entry = catalog[provider]["models"][model_id]
        metadata = _MODEL_METADATA.validate_python(entry, strict=True)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return {}  # OpenCode can still resolve models embedded in its release.
    return {provider: {"models": {model_id: metadata}}}


def _worktree(path: Path) -> Path | None:
    """The git root OpenCode treats as the worktree, or None."""
    for parent in (path, *path.parents):
        if (parent / ".git").exists():
            return parent
    return None


def path_patterns(path: Path, worktree: Path | None) -> list[str]:
    """The rule patterns for everything under `path`: relative to the
    worktree (the form OpenCode matches; with no worktree, relative to `/`)
    and absolute."""
    path = path.resolve()
    if worktree is not None and path.is_relative_to(worktree):
        relative = path.relative_to(worktree).as_posix()
    else:
        relative = path.as_posix().lstrip("/")
    return [f"{relative}/**", f"{path.as_posix()}/**"]


def tool_output_patterns(
    worktree: Path | None, environ: Mapping[str, str]
) -> list[str]:
    """The rule patterns for the files OpenCode writes when it truncates a
    tool's output (`<XDG data>/opencode/tool-output/tool_<id>`): the
    truncated answer names one, and the agent reads the rest from it.

    Only `tool_*` files match, not the folder: the agent cannot list it, so
    it opens only a file whose name it was given. OpenCode's own defaults
    allow this folder; the `"*": "deny"` read rule takes that away."""
    data = environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    folder = Path(data) / "opencode" / "tool-output"
    return [p.removesuffix("/**") + "/tool_*" for p in path_patterns(folder, worktree)]


def run_skill_names(skills_dir: Path) -> list[str]:
    """The names of the run's own skills: each folder of `skills_dir` that
    holds a `SKILL.md`, by the `name` in its front matter, else by the
    folder's name."""
    if not skills_dir.is_dir():
        return []
    names: list[str] = []
    for folder in sorted(skills_dir.iterdir()):
        skill_file = folder / SKILL_FILE
        if not skill_file.is_file():
            continue
        name = _front_matter_name(skill_file) or folder.name
        if name not in names:
            names.append(name)
    return names


def _front_matter_name(skill_file: Path) -> str | None:
    """The `name:` of a SKILL.md's front matter, or None."""
    try:
        lines = skill_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, colon, value = line.partition(":")
        if colon and key.strip() == "name":
            return value.strip().strip("\"'") or None
    return None


# The folders OpenCode reads skills from, other than the workspace: each is
# (folder, the sub-folders that hold skills). `~/.claude` and `~/.agents`
# are read in the home folder and in every folder above the workspace, to its
# worktree. OpenCode's config folders are `$XDG_CONFIG_HOME/opencode`,
# `~/.opencode`, each `.opencode` above the workspace and
# `$OPENCODE_CONFIG_DIR`.
_EXTERNAL_SKILL_FOLDERS = ((".claude", ("skills",)), (".agents", ("skills",)))
_CONFIG_SKILL_FOLDERS = ("skill", "skills")
# How deep the clash check looks for a SKILL.md under a skills folder.
_SKILL_SCAN_DEPTH = 6


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true")


def user_skill_folders(
    start: Path, environ: dict[str, str] | None = None
) -> list[Path]:
    """The skills folders OpenCode reads for a session that runs under
    `start`, other than the run's own. `start` is the agents folder: every
    session's workspace is in the same state folder, so the folders above it
    are the same."""
    source = os.environ if environ is None else environ
    home = Path(source["HOME"]) if source.get("HOME") else Path.home()
    start = start.absolute()
    worktree = _worktree(start)
    above = [
        p
        for p in start.parents
        if worktree is None or p == worktree or p.is_relative_to(worktree)
    ]
    folders: list[Path] = []
    if not _truthy(source.get("OPENCODE_DISABLE_EXTERNAL_SKILLS")):
        for name, subs in _EXTERNAL_SKILL_FOLDERS:
            if name == ".claude" and _truthy(
                source.get("OPENCODE_DISABLE_CLAUDE_CODE_SKILLS")
            ):
                continue
            for base in (home, *above):
                folders += [base / name / sub for sub in subs]
    config = source.get("XDG_CONFIG_HOME") or str(home / ".config")
    config_dirs = [Path(config) / "opencode", home / ".opencode"]
    config_dirs += [p / ".opencode" for p in above]
    if source.get("OPENCODE_CONFIG_DIR"):
        config_dirs.append(Path(source["OPENCODE_CONFIG_DIR"]))
    for base in config_dirs:
        folders += [base / sub for sub in _CONFIG_SKILL_FOLDERS]
    return list(dict.fromkeys(folders))


def user_skill_clashes(
    skills_dir: Path, start: Path, environ: dict[str, str] | None = None
) -> list[tuple[str, Path]]:
    """The user skills OpenCode would find that have the name of one of the
    run's skills, as (name, SKILL.md). A file that resolves into the run's
    own skills folder is not a clash."""
    names = set(run_skill_names(skills_dir))
    own = skills_dir.resolve()
    clashes: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for root in user_skill_folders(start, environ):
        try:
            if not root.is_dir():
                continue
        except OSError:
            continue
        for folder, subfolders, files in os.walk(root, followlinks=True):
            depth = len(Path(folder).relative_to(root).parts)
            subfolders[:] = sorted(subfolders) if depth < _SKILL_SCAN_DEPTH else []
            if SKILL_FILE not in files:
                continue
            path = Path(folder) / SKILL_FILE
            try:
                real = path.resolve()
            except (OSError, RuntimeError):
                continue
            if real.is_relative_to(own) or real in seen:
                continue
            seen.add(real)
            name = _front_matter_name(path) or Path(folder).name
            if name in names:
                clashes.append((name, path))
    return clashes


def skill_clash_problem(clashes: list[tuple[str, Path]]) -> str | None:
    """The start-up message for `clashes`, or None when there is none."""
    if not clashes:
        return None
    lines = "\n".join(f"  {name}: {path}" for name, path in clashes)
    return (
        "OpenCode would find a skill of yours with the name of one of the"
        " run's skills, and it keeps only one skill per name, not always the"
        f" run's:\n{lines}\n"
        "A skill listed above is probably a copy that"
        " `harness-tuner-install-agents --dest` wrote. You can remove that"
        " copy.\n"
        "fix: rename or move each skill listed above, then start the run"
        " again."
    )


def skill_permission(skills_dir: Path) -> dict[str, str]:
    """The `skill` rule: every skill denied, the run's own allowed by name.
    OpenCode applies the last rule that matches, so the names come after
    `*`."""
    return {"*": "deny", **dict.fromkeys(run_skill_names(skills_dir), "allow")}


def opencode_config(
    *,
    workspace: Path,
    skills_dir: Path,
    writable: bool,
    tools: bool,
    mcp_servers: dict[str, dict[str, Any]],
    mcp_tools: list[str],
    max_turns: int | None,
    read_dirs: list[Path] | None = None,
    environ: dict[str, str] | None = None,
    deny_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """One session's OpenCode config. `tools=False`: every tool denied.
    `read_dirs`: more folders `read` may open — the gateway's trace folder
    for a role that reads traces. `deny_dirs`: folders inside a readable
    one that `read` may not open."""
    permission: dict[str, Any] = {"*": "deny"}
    if tools:
        worktree = _worktree(workspace.resolve())
        ws = path_patterns(workspace, worktree)
        skills = path_patterns(skills_dir, worktree)
        extra = [p for d in read_dirs or [] for p in path_patterns(d, worktree)]
        extra += tool_output_patterns(
            worktree, os.environ if environ is None else environ
        )
        # `.agents/skills` in the workspace is a link to the agents folder,
        # which every later session and every run on this version reads.
        # If OpenCode checks a rule against the path as written rather than
        # the link's target, the workspace allow lets an edit through it.
        # Built from the workspace patterns, not resolved: resolving would
        # follow the link. Last and longest, so it wins under either rule.
        link_folder = SKILLS_LINK.parent.as_posix()
        links = [f"{p.removesuffix('/**')}/{link_folder}/**" for p in ws]
        # After the allows, and longer than the allow of the folder that
        # holds them, so they apply under either rule (as for `links`).
        denied = [p for d in deny_dirs or [] for p in path_patterns(d, worktree)]
        permission["read"] = {
            "*": "deny",
            **dict.fromkeys(ws + skills + extra, "allow"),
            **dict.fromkeys(denied, "deny"),
        }
        permission["edit"] = (
            {"*": "deny", **dict.fromkeys(ws, "allow"), **dict.fromkeys(links, "deny")}
            if writable
            else "deny"
        )
        permission["external_directory"] = {
            "*": "deny",
            **dict.fromkeys(ws + skills + extra, "allow"),
            **dict.fromkeys(denied, "deny"),
        }
        # The run's own skills only: not the user's (`skill_permission`).
        permission["skill"] = skill_permission(skills_dir)
        permission.update(dict.fromkeys(mcp_tools, "allow"))
    config: dict[str, Any] = {
        "$schema": "https://opencode.ai/config.json",
        "permission": permission,
        "mcp": mcp_servers if tools else {},
        "share": "disabled",
        "autoupdate": False,
    }
    if max_turns is not None:
        config["agent"] = {"build": {"steps": max_turns}}
    return config


def read_opencode_output(stdout: str) -> CliRound | None:
    """`opencode run --format json` prints one JSON event per line. Every
    event carries the session id; the final message is the text of the last
    step that has text; the usage is the sum of `step_finish`; an `error`
    event is the session's own error. None when no event parses."""
    session_id: str | None = None
    final: str | None = None
    step_text: list[str] = []
    tokens: int | None = None
    incomplete_tokens = False
    cost = 0.0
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
        if isinstance(event.get("sessionID"), str):
            session_id = event["sessionID"]
        kind = event.get("type")
        part = event.get("part") if isinstance(event.get("part"), dict) else {}
        if kind == "step_start":
            step_text = []
        elif kind == "text" and isinstance(part.get("text"), str):
            step_text.append(part["text"])
            final = "".join(step_text)
        elif kind == "step_finish":
            counts = part.get("tokens")
            if not isinstance(counts, dict) or not any(
                isinstance(counts.get(key), (int, float))
                for key in ("total", "input", "output", "reasoning")
            ):
                incomplete_tokens = True
            if isinstance(counts, dict):
                total = counts.get("total")
                if isinstance(total, (int, float)):
                    tokens = (tokens or 0) + int(total)
                else:
                    for key in ("input", "output", "reasoning"):
                        value = counts.get(key)
                        if isinstance(value, (int, float)):
                            tokens = (tokens or 0) + int(value)
            if isinstance(part.get("cost"), (int, float)):
                cost += float(part["cost"])
        elif kind == "error":
            err = event.get("error")
            message = None
            if isinstance(err, dict):
                data = err.get("data")
                message = (
                    data.get("message") if isinstance(data, dict) else None
                ) or err.get("name")
            error = str(message or "session failed")
    if not seen:
        return None
    usage = Usage(cost_usd=cost)
    if tokens is not None:
        usage.tokens = tokens
    if incomplete_tokens:
        usage.mark_incomplete_tokens()
    return CliRound(session_id=session_id, result_text=final, usage=usage, error=error)


class OpenCodeCliDispatcher(ClaudeCliDispatcher):
    """AgentDispatcher over `opencode run`."""

    CLI_NAME = "opencode run"
    SIGN_IN_HINT = (
        "the OpenCode sign-in every agent session needs (`opencode auth login`)"
    )
    READS_ERROR_ON_NONZERO_EXIT = True
    # Each round reports its own cost (or none), so nothing is subtracted.
    RESUME_COST_IS_SESSION_TOTAL = False
    # No model option unless one is named: OpenCode's own default model.
    DEFAULT_MODEL = None
    MODEL_DEFAULTS: ClassVar[dict[str, str]] = {}
    DEFAULT_EFFORT = OPENCODE_EFFORT

    def __init__(
        self,
        target: TargetBlock,
        agents_dir: Path,
        *,
        opencode_bin: str = "opencode",
        **kwargs: Any,
    ):
        super().__init__(target, agents_dir, **kwargs)
        self._opencode_bin = opencode_bin
        self._skills_dir = agents_dir / SKILLS_LINK
        self._instructions = agents_dir / "AGENTS.md"

    def _session_root(self) -> Path:
        return (
            self._run_dir
            if self._run_dir is not None
            else Path(tempfile.gettempdir()) / "kiln-harness-tuner-opencode"
        )

    # ---- where it runs ----

    def _workspace(self, label: str | None) -> Path:
        """The session's scratch directory, the only path it may write,
        holding the link OpenCode finds the skills through and the
        instructions file."""
        workspace = self._session_root() / "scratch" / (label or "session")
        stage_workspace(workspace, self._skills_dir, self._instructions)
        return workspace

    def _cwd(self, label: str | None) -> Path:
        return self._workspace(label)

    # ---- the command ----

    def _mcp_servers(self, agent: str) -> dict[str, dict[str, Any]]:
        if self._mcp_config_path is None:
            return {}
        path = self._mcp_config_path
        role_path = path.parent / f"mcp_config.{agent}.json"
        if role_path.exists():
            path = role_path
        servers = json.loads(path.read_text()).get("mcpServers", {})
        return {
            name: {
                "type": "local",
                "command": [spec["command"], *spec.get("args", [])],
                "enabled": True,
                "timeout": MCP_TIMEOUT_MS,
            }
            for name, spec in servers.items()
        }

    def _config_path(self, agent: str, label: str | None) -> Path:
        """Write the session's config outside its workspace — under the run
        directory, which the read rules deny — and return its path."""
        no_tools = agent in NO_TOOL_ROLES or agent == CLI_CHECK_ROLE
        servers = {} if no_tools else self._mcp_servers(agent)
        mcp_tools = [
            # OpenCode names an MCP tool `<server>_<tool>`. The gateway
            # serves only the role's operations, so its tools are allowed by
            # wildcard; the installer's are named one by one.
            f"{name}_{tool}"
            for name in servers
            for tool in (
                ["*"] if name == GATEWAY_SERVER else mcp_tool_names(agent, name)
            )
        ]
        config = opencode_config(
            workspace=self._workspace(label),
            skills_dir=self._skills_dir,
            writable=agent not in READ_ONLY_ROLES,
            tools=not no_tools,
            mcp_servers=servers,
            mcp_tools=mcp_tools,
            max_turns=self._max_turns,
            read_dirs=[traces_dir(self._run_dir.resolve())]
            if self._run_dir is not None and agent in TRACE_READER_ROLES
            else None,
            deny_dirs=denied_trace_reads(self._run_dir, agent)
            if self._run_dir is not None
            else None,
        )
        path = self._session_root() / "opencode" / f"{label or agent}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
        return path

    def _argv(
        self,
        agent: str,
        resume_session_id: str | None = None,
        session_id: str | None = None,
        label: str | None = None,
    ) -> list[str]:
        argv = [
            "env",
            f"OPENCODE_CONFIG={self._config_path(agent, label)}",
            self._opencode_bin,
            "run",
            *self._cli_options,
            "--format",
            "json",
            # No external plugins; approve what the rules do not deny, so a
            # session never waits on a question nobody can answer.
            "--pure",
            "--auto",
            # The workspace, named: OpenCode finds `.agents/skills` and
            # `AGENTS.md` in its project folder, which it otherwise takes
            # from `PWD` (the runner sets that too). As Codex's `-C`.
            "--dir",
            str(self._workspace(label)),
            "--variant",
            self._effort_for(agent),
        ]
        model = self._model_for(agent)
        if model:
            argv += ["-m", model]
        if resume_session_id:
            argv += ["--session", resume_session_id]
        return argv

    def _candidate_env(self, job: CandidateSession) -> dict[str, str]:
        env = super()._candidate_env(job)
        return {
            **env,
            "HOME": str(job.private_dir / "home"),
            "XDG_DATA_HOME": str(job.private_dir / "data"),
            "XDG_CONFIG_HOME": str(job.private_dir / "config"),
            "XDG_CACHE_HOME": str(job.private_dir / "cache"),
            "XDG_STATE_HOME": str(job.private_dir / "state"),
            "OPENCODE_CONFIG": str(job.private_dir / "opencode.json"),
            "OPENCODE_DISABLE_EXTERNAL_SKILLS": "true",
            "OPENCODE_DISABLE_CLAUDE_CODE": "true",
            "OPENCODE_DISABLE_PROJECT_CONFIG": "true",
            "OPENCODE_DISABLE_AUTOUPDATE": "true",
            "OPENCODE_DISABLE_MODELS_FETCH": "true",
            "OPENCODE_DISABLE_DEFAULT_PLUGINS": "true",
        }

    async def _candidate_argv(
        self, job: CandidateSession, session_id: str, resume: str | None
    ) -> list[str]:
        model = self._model_for(job.job)
        store = (
            Path(self._child_env.get("XDG_DATA_HOME") or Path.home() / ".local/share")
            / "opencode"
            / "auth.json"
        )
        login = job.private_dir / "data" / "opencode" / "auth.json"
        if store.is_file() and not login.exists():
            # OpenCode's wellknown records load arbitrary remote configuration.
            # Only the selected provider's local API/OAuth sign-in may enter a job.
            data = json.loads(store.read_text(encoding="utf-8"))
            provider = model.partition("/")[0] if model else None
            usable = {
                name: value
                for name, value in data.items()
                if isinstance(value, dict)
                and value.get("type") in {"api", "oauth"}
                and (provider is None or name == provider)
            }
            login.parent.mkdir(parents=True, exist_ok=True)
            write_settings(login, usable)
        permission: dict[str, Any] = {"*": "deny"}
        servers = {}
        if job.connection:
            dirs = [job.connection.saved_files_dir.resolve(), job.scratch]
            if any(any(ch in str(d) for ch in "*?[]") for d in dirs):
                raise CandidateUnavailable(
                    "OpenCode cannot scope a file permission to this path."
                )
            readable = [p for d in dirs for p in path_patterns(d, None)]
            permission["read"] = {"*": "deny", **dict.fromkeys(readable, "allow")}
            permission["external_directory"] = permission["read"]
            if job.job in {"create_experiment_rc", "probe"}:
                permission["edit"] = {
                    "*": "deny",
                    **dict.fromkeys(path_patterns(job.scratch, None), "allow"),
                }
            permission.update({f"kiln_{tool}": "allow" for tool in JOB_TOOLS})
            servers["kiln"] = {
                "type": "remote",
                "url": job.endpoint,
                "enabled": True,
                "oauth": False,
                "timeout": MCP_TIMEOUT_MS,
            }
        agent: dict[str, Any] = {"mode": "primary", "permission": permission}
        if self._max_turns is not None:
            agent["steps"] = self._max_turns
        config = {
            "mcp": servers,
            "share": "disabled",
            "autoupdate": False,
            "permission": permission,
            "agent": {"kiln_job": agent},
        }
        if provider_config := await asyncio.to_thread(
            _catalog_model, model, self._child_env
        ):
            config["provider"] = provider_config
        write_settings(job.private_dir / "opencode.json", config)
        argv = [
            self._opencode_bin,
            "run",
            "--pure",
            "--format",
            "json",
            "--agent",
            "kiln_job",
            "--dir",
            str(job.cwd),
            "--variant",
            self._effort_for(job.job),
        ]
        if model:
            argv += ["-m", model]
        if resume:
            argv += ["--session", resume]
        return argv

    def _cli_check_argv(self, folder: Path, label: str) -> list[str]:
        # OpenCode reads no Claude Code settings file.
        return self._argv(CLI_CHECK_ROLE, label=label)

    async def check_cli(self, command: str) -> Usage:
        """The start-up check, after one more: no user skill has the name of
        a run skill (`user_skill_clashes`). Raises PreflightError."""
        problem = skill_clash_problem(
            user_skill_clashes(self._skills_dir, self._agents_dir)
        )
        if problem is not None:
            raise PreflightError(f"--agent-cli {command!r}: {problem}")
        return await super().check_cli(command)

    # ---- what it printed ----

    def _parse_cli_output(self, stdout: str) -> CliRound | None:
        return read_opencode_output(stdout)

    def _transcript_source(self, session_id: str) -> Path | None:
        """`opencode export <id>` into the run directory; None on failure.

        Its stdout goes straight to a file. Through a pipe, OpenCode exits
        before the pipe drains, and an export longer than the pipe buffer
        (64 KiB) is cut off there."""
        parent = (
            self._job.private_dir if self._job else self._session_root() / "opencode"
        )
        dest = parent / f"export-{session_id}.json"
        part = dest.with_name(dest.name + ".part")
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with part.open("w") as out:
                argv = [self._opencode_bin, "export", session_id]
                env = child_env()[0]
                cwd = None
                if self._job:
                    argv += ["--pure"]
                    env = self._candidate_env(self._job)
                    cwd = str(self._job.cwd)
                proc = subprocess.run(
                    argv,
                    stdout=out,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=EXPORT_TIMEOUT_SECS,
                    env=env,
                    cwd=cwd,
                    check=False,
                )
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.warning("opencode export %s failed: %s", session_id, exc)
            part.unlink(missing_ok=True)
            return None
        if proc.returncode != 0 or not part.read_text().strip():
            logger.warning("opencode export %s exited %d", session_id, proc.returncode)
            part.unlink(missing_ok=True)
            return None
        part.replace(dest)
        return dest

    def _recover_timed_out_usage(
        self, label: str, session_id: str, elapsed_secs: float
    ) -> Usage:
        # The id was not chosen before the spawn: nothing to recover.
        return Usage(wall_secs=elapsed_secs)

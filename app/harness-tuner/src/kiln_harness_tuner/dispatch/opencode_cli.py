"""OpenCode client adapter for role-scoped Kiln MCP sessions."""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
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
    ClaudeCliDispatcher,
    CliRound,
)
from kiln_harness_tuner.dispatch.settings import write_settings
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

    # ---- where it runs ----

    # ---- the command ----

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
            worktree = _worktree(job.cwd)
            readable = [p for d in dirs for p in path_patterns(d, worktree)]
            readable.extend(tool_output_patterns(worktree, self._candidate_env(job)))
            permission["read"] = {"*": "deny", **dict.fromkeys(readable, "allow")}
            permission["external_directory"] = permission["read"]
            if job.job in {"create_experiment_rc", "probe"}:
                permission["edit"] = {
                    "*": "deny",
                    **dict.fromkeys(path_patterns(job.scratch, worktree), "allow"),
                }
            permission.update({f"kiln_{tool}": "allow" for tool in JOB_TOOLS})
            servers["kiln"] = {
                "type": "remote",
                "url": job.endpoint,
                **({"headers": job.probe_headers} if job.probe_headers else {}),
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

    # ---- what it printed ----

    def _parse_cli_output(self, stdout: str) -> CliRound | None:
        return read_opencode_output(stdout)

    def _transcript_source(self, session_id: str) -> Path | None:
        """`opencode export <id>` into the run directory; None on failure.

        Its stdout goes straight to a file. Through a pipe, OpenCode exits
        before the pipe drains, and an export longer than the pipe buffer
        (64 KiB) is cut off there."""
        if self._job is None:
            return None
        parent = self._job.private_dir
        dest = parent / f"export-{session_id}.json"
        part = dest.with_name(dest.name + ".part")
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with part.open("w") as out:
                argv = [self._opencode_bin, "export", session_id]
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

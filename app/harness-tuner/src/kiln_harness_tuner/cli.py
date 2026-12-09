"""`harness-tuner …` — the documented interface (a CLI,
invoked manually from a terminal).

Wires `Ctx` (dispatcher, KilnClient, Analyzer, MemoryWriter) plus the
observability: run id, wave log (`<state>/runs/<run_id>/`, run scratch),
`RunStatus` tracker + UI (the terminal app, `tui/`, when stdin and stdout are
terminals; else plain lines, also under `--no-progress`), and the report hook
(`<state>/reports/kiln-harness-tuner-<run_id>.md`) — then runs `orchestrate`,
which returns the report path. `<state>` is the state folder (`paths.py`);
connected agents read their procedures from Kiln MCP.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import fcntl
import json
import logging
import math
import os
import shutil
import signal
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Protocol, TextIO

from rich.console import Console

from kiln_harness_tuner.analysis import AnalysisError, Analyzer
from kiln_harness_tuner.cli_output import write_line
from kiln_harness_tuner.detectability import UnderpoweredEvalsError
from kiln_harness_tuner.dispatch.agent_cli import (
    CLAUDE_EFFORTS,
    DEFAULT_AGENT_CLI,
    AgentCli,
    claude_effort_problem,
    parse_agent_cli,
)
from kiln_harness_tuner.dispatch.candidate_run import CandidateRun, CandidateUnavailable
from kiln_harness_tuner.dispatch.claude_cli import (
    AGENT_MODEL,
    AGENT_MODEL_DEFAULTS,
    AGENT_TIMEOUTS_SECS,
    ClaudeCliDispatcher,
    PreflightError,
)
from kiln_harness_tuner.dispatch.codex_cli import CodexCliDispatcher
from kiln_harness_tuner.dispatch.opencode_cli import OpenCodeCliDispatcher
from kiln_harness_tuner.kiln import (
    DEFAULT_KILN_HOST,
    KilnAPIError,
    KilnClient,
    KilnError,
    KilnTransportError,
)
from kiln_harness_tuner.logbook import configure_run_logging
from kiln_harness_tuner.memory import (
    BaselineRecordMissingError,
    MemoryWriter,
    MemoryWriteRefused,
)
from kiln_harness_tuner.memory_feed import NativeMemoryFeed
from kiln_harness_tuner.memory_schema import RecordKindError
from kiln_harness_tuner.model_catalog import (
    Catalog,
    Source,
)
from kiln_harness_tuner.model_facts import read_model_facts
from kiln_harness_tuner.model_policy import (
    MODEL_CHOICES,
    ModelPolicy,
    ModelPolicyError,
    Restriction,
    open_policy,
    resolve_models,
    with_restrictions,
)
from kiln_harness_tuner.model_preflight import ModelPreflightError
from kiln_harness_tuner.onboarding import (
    OnboardingError,
    OnboardingStopped,
    prepare_start,
)
from kiln_harness_tuner.onboarding.error_screen import (
    RunProgress,
    ending_lines,
    error_body,
    show_error,
)
from kiln_harness_tuner.onboarding.questions import (
    MIN_TIME_LIMIT_MINS,
    check_time_limit,
    number_text,
    parse_budget,
    parse_count,
    parse_fraction,
)
from kiln_harness_tuner.onboarding.summary import OptionInfo
from kiln_harness_tuner.orchestrator import (
    DEFAULT_COVERAGE_FLOOR,
    Ctx,
    EventLog,
    SpendMeter,
    orchestrate,
)
from kiln_harness_tuner.owner_questions import OwnerAsker
from kiln_harness_tuner.paths import (
    StateHomeError,
    StatePaths,
    check_no_overlap,
    prepare_state,
    state_home,
)
from kiln_harness_tuner.quarantine import QuarantineError
from kiln_harness_tuner.reference_check import REFERENCE_CHECK_MODES
from kiln_harness_tuner.report import ReportWriter
from kiln_harness_tuner.restrictions import (
    WEIGHTS,
    RestrictionError,
    Restrictions,
    parse_id_list,
)
from kiln_harness_tuner.schemas import TargetBlock, is_local_kiln_origin
from kiln_harness_tuner.setup import (
    EvalSplitAuditError,
    SetupDescribeError,
    SetupError,
    SetupPreconditionError,
)
from kiln_harness_tuner.status import RunStatusTracker, make_run_id
from kiln_harness_tuner.trace_stats import TraceStatsPreparer
from kiln_harness_tuner.trainset import TrainSetError
from kiln_harness_tuner.ui import PlainUi
from kiln_harness_tuner.wave_log import FanoutLog, WaveLog

logger = logging.getLogger(__name__)

# The command's name. The parser and every start-up message use it, so a
# rename of the command is this one line.
PROG = "harness-tuner"

DEFAULT_TIMEOUT_MINS = 720  # 12 hours
# The run's cost cap by default: `--budget-usd none` runs with no cap.
DEFAULT_BUDGET_USD = 50.0
# Concurrency defaults: bounded by default — the
# unbounded gathers were what manufactured provider 429 storms ("Kiln Harness Tuner's
# own parallelism creates the limit that stalls it"). 4 concurrent eval jobs × ~a few
# conversations each sits comfortably under every provider quota the runs have hit;
# raise per run when the provider allows.
DEFAULT_MAX_CONCURRENT_EVALS = 4
DEFAULT_MAX_CONCURRENT_AGENTS = 4

# The adapter for each agent CLI `--agent-cli` can name, and the keyword
# its executable is passed under.
DISPATCHERS: dict[str, tuple[type[ClaudeCliDispatcher], str]] = {
    "claude": (ClaudeCliDispatcher, "claude_bin"),
    "codex": (CodexCliDispatcher, "codex_bin"),
    "opencode": (OpenCodeCliDispatcher, "opencode_bin"),
}


def resolve_executable(agent_cli: AgentCli) -> AgentCli:
    executable = shutil.which(agent_cli.bin)
    if executable is None:
        raise PreflightError(
            f"Agent CLI {agent_cli.bin!r} is unavailable.\nfix: install the CLI or supply its full path."
        )
    return replace(agent_cli, bin=str(Path(executable).absolute()))


def make_dispatcher(
    agent_cli: AgentCli, target: TargetBlock, agents_dir: Path, **kwargs: Any
) -> ClaudeCliDispatcher:
    """The dispatcher `--agent-cli` names, with its options, model and
    effort. `agents_dir` is the initial trace root before binding a private session.
    skills and instructions into."""
    cls, bin_kw = DISPATCHERS[agent_cli.kind]
    executable: dict[str, Any] = {bin_kw: agent_cli.bin}
    return cls(
        target,
        agents_dir,
        **executable,
        cli_options=agent_cli.options,
        default_model=agent_cli.model,
        default_effort=agent_cli.effort,
        **kwargs,
    )


# Removed flags, each with the one line that an old command line
# gets in place of argparse's "unrecognized arguments".
REMOVED_FLAGS = {
    "--max-request-cost": (
        "--max-request-cost was removed: --model-policy keeps"
        " costly models out, and the cost of each arm per request is still"
        " reported"
    ),
    "--max-request-latency": (
        "--max-request-latency was removed: use --objective"
        " speed when latency is the goal; the latency of each arm per request"
        " is still reported"
    ),
    "--no-ui": (
        "--no-ui was renamed --no-progress: plain log lines instead of the run screen"
    ),
}


class _Parser(argparse.ArgumentParser):
    """An ArgumentParser that names a removed flag and gives the reason, and
    records each long option's dest, whether it takes a value, and its
    default in `option_dests`: the start-up reads the command line with
    them (which flags were given, and the rerun command), and the parser's
    own table is private."""

    def __init__(self, *args: Any, **kwargs: Any):
        self.option_dests: dict[str, OptionInfo] = {}
        super().__init__(*args, **kwargs)

    def add_argument(self, *args: Any, **kwargs: Any) -> argparse.Action:
        action = super().add_argument(*args, **kwargs)
        info = OptionInfo(
            action.dest, takes_value=action.nargs != 0, default=action.default
        )
        for option in action.option_strings:
            if option.startswith("--"):
                self.option_dests[option] = info
        return action

    def parse_known_args(
        self, args: Sequence[str] | None = None, namespace: Any = None
    ) -> tuple[argparse.Namespace, list[str]]:
        given = sys.argv[1:] if args is None else list(args)
        for arg in given:
            if arg == "--":
                break
            message = REMOVED_FLAGS.get(arg.split("=", 1)[0])
            if message is not None:
                self.error(message)
        return super().parse_known_args(args, namespace)


def build_parser() -> _Parser:
    parser = _Parser(
        prog=PROG,
        description=(
            "Kiln Harness Tuner\n"
            "\n"
            "Automatically improves an AI agent by tuning its harness: the prompt,\n"
            "model, tools, skills and settings around it. Agents propose and build\n"
            "each change, and your evals measure it. The tuner checks candidates\n"
            "on validation data before promotion. For quality, a reviewer can\n"
            "accept a measured training fix when its validation gain is\n"
            "inconclusive and the validation checks show no decline.\n"
            "Test scores are reserved for your own evaluation."
        ),
        # Keep the title on its own line and the description as wrapped above.
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--project-path",
        help="the on-disk Kiln project folder (default: the folder Kiln has"
        " for the project). When given, it must be that folder. Only the"
        " tuner's own code reads it: the agents' read fence denies it",
    )
    parser.add_argument(
        "--project-id",
        help="Kiln project id (default: the only project in Kiln, or one you"
        " pick; found from --project-path or --task-id when either is given)",
    )
    parser.add_argument(
        "--task-id",
        help="Kiln task id (default: the only task in the project, or one you pick)",
    )
    parser.add_argument(
        "--demo-project",
        action="store_true",
        help="copy the demo project into a new folder under ~/Kiln Projects,"
        " import it into Kiln and run on it (can't be combined with"
        " --project-id, --task-id or --project-path)",
    )
    parser.add_argument(
        "--no-interaction",
        action="store_true",
        help="never ask a question or wait: checks fail fast, a missing project"
        " or task is an error, and every option not given takes its default",
    )
    parser.add_argument(
        "--use-train-labels-for-open-questions",
        action="store_true",
        default=True,
        help="infer unresolved rules from consistent train labels within your guidance"
        " and previous answers (default)",
    )
    parser.add_argument(
        "--ask-owner",
        dest="use_train_labels_for_open_questions",
        action="store_false",
        default=True,
        help="ask about unresolved rules before planning when the run is interactive;"
        " use the conservative fallback for any question left unanswered",
    )
    parser.add_argument(
        "--allow-authored-python-tools",
        action="store_true",
        default=False,
        help="let builders and probes write and run Python task tools. The tools run"
        " with your account's file and network access, so they can read held-out items:"
        " this run then has no split isolation (default off)",
    )
    parser.add_argument(
        "--kiln-host",
        type=_kiln_host,
        default=DEFAULT_KILN_HOST,
        help=f"local Kiln HTTP(S) origin on localhost, 127.0.0.1 or [::1] (default {DEFAULT_KILN_HOST})",
    )
    parser.add_argument(
        "--guidance",
        default="",
        help="kickoff human guidance, passed verbatim to every wave's planner",
    )
    parser.add_argument(
        "--timeout-mins",
        type=_timeout_mins,
        default=DEFAULT_TIMEOUT_MINS,
        help="time limit in minutes, at least"
        f" {MIN_TIME_LIMIT_MINS}: no new wave starts after it; the wave in"
        " flight finishes, then one wrap-up wave, so the run can end later"
        f" (default {DEFAULT_TIMEOUT_MINS}, 12 hours)",
    )
    parser.add_argument(
        "--no-progress",
        action="store_true",
        help="show plain logs and leave owner questions open. Use --ask-owner with the interactive run screen to answer them",
    )
    parser.add_argument(
        "--budget-usd",
        type=_budget,
        default=DEFAULT_BUDGET_USD,
        metavar="USD",
        help="stop starting waves once measured task-model spend reaches this amount."
        " Setup and in-flight calls can exceed it. Agent sessions use your CLI account separately"
        f" (default {number_text(DEFAULT_BUDGET_USD)}, none disables the threshold)",
    )
    parser.add_argument(
        "--coverage-floor",
        type=_coverage_floor,
        default=DEFAULT_COVERAGE_FLOOR,
        help="promotion-gate val coverage floor: a candidate whose fills sit"
        f" below this is ineligible this wave (default {DEFAULT_COVERAGE_FLOOR})",
    )
    parser.add_argument(
        "--max-concurrent-evals",
        type=_count,
        default=DEFAULT_MAX_CONCURRENT_EVALS,
        help="max eval jobs in flight at once, run-wide — the rate-limit"
        f" knob (default {DEFAULT_MAX_CONCURRENT_EVALS}; 0 = unlimited)",
    )
    parser.add_argument(
        "--agent-connection",
        choices=("kiln-mcp",),
        default="kiln-mcp",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--agent-cli",
        default=DEFAULT_AGENT_CLI,
        metavar="COMMAND",
        help="agent CLI with optional model and effort flags only:"
        f" {DEFAULT_AGENT_CLI!r} (the default),"
        " 'codex exec --model MODEL' or 'opencode run --model PROVIDER/MODEL"
        " --variant high'. Its model and effort are the run-wide defaults under"
        " --agent-model/--agent-effort."
        " Sign in before starting. Preflight checks the client can read its"
        " Kiln skill and call GET /ping. See docs/agent-cli.md",
    )
    parser.add_argument(
        "--max-concurrent-agents",
        type=_count,
        default=DEFAULT_MAX_CONCURRENT_AGENTS,
        help="max agent sessions in flight at once"
        f" (default {DEFAULT_MAX_CONCURRENT_AGENTS}; 0 = unlimited)",
    )
    parser.add_argument(
        "--agent-model",
        action="append",
        default=[],
        metavar="ROLE=MODEL",
        help="per-role model override, e.g. --agent-model describe_eval=haiku"
        " (repeatable; default: the model in --agent-cli, else under claude -p"
        f" {AGENT_MODEL}"
        + "".join(f", {r} {m}" for r, m in sorted(AGENT_MODEL_DEFAULTS.items()))
        + ", and the CLI's own default under codex exec and opencode run;"
        " roles: " + ", ".join(sorted(AGENT_TIMEOUTS_SECS)) + ")",
    )
    parser.add_argument(
        "--agent-effort",
        action="append",
        default=[],
        metavar="ROLE=EFFORT",
        help="per-role reasoning-effort override, e.g."
        " --agent-effort report_writer=medium (repeatable; default: the effort"
        " in --agent-cli, else high; the roles are those of --agent-model)",
    )
    parser.add_argument(
        "--no-baseline-audit",
        action="store_true",
        help="skip the audit of the baseline's own prompt, skills and code"
        " tools for train-specific text (an exact-match search, then one"
        " review session; once per baseline, and a leak becomes a scrub"
        " issue)",
    )
    parser.add_argument(
        "--no-design-review",
        action="store_true",
        help="skip the design review: the agent session that checks the"
        " agent's design once per baseline, before the planner (the code"
        " detectors still run)",
    )
    parser.add_argument(
        "--reference-check",
        choices=REFERENCE_CHECK_MODES,
        default="warn",
        help="what to do with a build whose prompt or skills name a skill or a"
        " tool it does not attach: warn ="
        " record the findings and measure (default); refuse = one rebuild,"
        " then a dead end, like a generality leak; off = do not check",
    )
    parser.add_argument(
        "--no-recon",
        action="store_true",
        help="skip the setup reconnaissance battery (the code probes on the"
        " baseline — tool call, skill read, alternate output mode,"
        " json validity, output on the longest inputs — run before"
        " the first plan)",
    )
    parser.add_argument(
        "--gate-agent",
        choices=("auto", "always"),
        default="auto",
        help="who decides a promotion gate: auto = a code rule where one"
        " applies (under quality, one candidate; under speed and cost, any"
        " number), and the promote agent for the rest: two or more quality"
        " candidates, an undecided rule, a winner with integrity flags, or"
        " a potential winner needing review against kickoff guidance, owner decisions or open constraints;"
        " always = dispatch the agent for every gate",
    )
    parser.add_argument(
        "--max-turns",
        type=_positive_int,
        default=None,
        metavar="N",
        help="limit each Claude Code session to N turns or each OpenCode session"
        " to N steps. N must be at least 1 (default: no cap). Codex ignores this"
        " option. Each role also has a time limit",
    )
    parser.add_argument(
        "--objective",
        choices=OBJECTIVES,
        default="quality",
        help="what the loop optimises: quality = the eval scores (default);"
        " speed = per-request wall-clock latency, promoted only when clearly"
        " faster on val (paired, median and p90) with quality equal or better"
        " (no eval down significantly, net items over all evals at zero or"
        " above, no eval down past its loss cap); cost = per-request provider"
        " cost, by the same rule."
        " The objective also sets the default of --models",
    )
    parser.add_argument(
        "--min-effect",
        type=_fraction,
        default=None,
        metavar="FRACTION",
        help="the smallest improvement you would act on, as a share of an"
        " eval's items (0.1 = 10%%). The pre-run check then says per eval"
        " whether the best case can show it, and, under --objective quality,"
        " refuses the run when no eval that can drive a promotion can show"
        " it on val",
    )
    parser.add_argument(
        "--allow-underpowered",
        action="store_true",
        help="run even when the pre-run detectability check refuses (no eval"
        " can show a significant val win); the refusal still prints and lands"
        " in the report",
    )
    parser.add_argument(
        "--noise-check",
        type=_count,
        default=0,
        metavar="N",
        help="before wave 1, re-drive and re-judge the baseline on N train"
        " items per eval and report how often the same config scores"
        " differently (paid, estimated before it spends; default 0, off)",
    )
    parser.add_argument(
        "--models",
        choices=MODEL_CHOICES,
        default=None,
        help="which models the task may use: keep = the baseline's model and"
        " provider only (thinking level, temperature and top_p may still"
        " change); any = every model Kiln offers on the providers that have a"
        " key, which may pick more expensive models and raise the spend."
        " Default: keep under --objective quality, any under speed and cost."
        " Enforced in code. Not with --model-policy",
    )
    parser.add_argument(
        "--model-policy",
        default=None,
        metavar="PATH",
        help="JSON file of allowed/denied (provider, model) pairs for the task's"
        " run configs, enforced on every run config an agent creates and"
        " before any rc is measured or promoted: the task may move to the"
        " models it allows, under every objective. In place of --models."
        " See examples/model-policy.json",
    )
    parser.add_argument(
        "--no-restrictions",
        action="store_true",
        help="state that the run has no restrictions, so the guided start"
        " does not ask. Not with a restriction flag",
    )
    parser.add_argument(
        "--providers",
        type=_id_list,
        default=None,
        metavar="ID[,ID...]",
        help="restriction: the task's data may go only to these Kiln provider"
        " ids (for example openai,anthropic). Code refuses a run config on"
        " another provider, and the start refuses a baseline, a judge or a"
        " simulated user on one. With --models or --model-policy, which it"
        " narrows",
    )
    parser.add_argument(
        "--model-weights",
        choices=WEIGHTS,
        default=None,
        help="restriction on the origin of the models: open = open-weight"
        " models only, closed = closed-weight models only. From the model"
        " catalogue: a model that it has no fact for is refused",
    )
    parser.add_argument(
        "--exclude-model-families",
        type=_id_list,
        default=None,
        metavar="FAMILY[,FAMILY...]",
        help="restriction on the origin of the models: no model of these"
        " families (for example qwen,deepseek), as the model catalogue names"
        " them. The catalogue has no country of origin: state such a"
        " restriction as its families",
    )
    parser.add_argument(
        "--zero-data-retention",
        action="store_true",
        help="restriction: zero data retention only. Code refuses OpenRouter:"
        " the tuner does not yet set or check its zero data retention setting"
        " on a run config. It cannot check another provider's retention terms",
    )
    parser.add_argument(
        "--lock-tool",
        action="append",
        default=None,
        metavar="TOOL_ID",
        help="restriction: a tool of the baseline run config that must not"
        " change, by its tool id (repeat the flag for each tool). Code"
        " refuses a run config that drops, replaces or wraps it",
    )
    parser.add_argument(
        "--skip-model-preflight",
        action="store_true",
        help="skip the model preflight: before the baseline measurement, one"
        " short test call per model the run may use (the baseline's, and the"
        " allowed models the planner can pick), plus a context-window check."
        " A model that fails is flagged and not screened this run; a failing"
        " baseline model stops the start",
    )
    return parser


OBJECTIVES = ("quality", "speed", "cost")


def validate_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """The rules between flags that argparse can't state. Each failure is an
    argparse error: usage, the message, exit 2."""
    if args.models is not None and args.model_policy is not None:
        parser.error(
            "--models and --model-policy both say which models the task may"
            " use: give one of them"
        )
    if args.no_restrictions and Restrictions.from_args(args):
        parser.error(
            "--no-restrictions says the run has none: drop it, or drop each"
            " restriction flag"
        )
    project_flags = (args.project_id, args.task_id, args.project_path)
    if args.demo_project and any(flag is not None for flag in project_flags):
        parser.error(
            "--demo-project makes its own project:"
            " drop --project-id, --task-id and --project-path"
        )
    # Before the start: a bad agent command or role is a typing error, so it
    # stops at once, not after every question and every Kiln check. `_run`
    # checks the same again, on the answers that the start gives.
    try:
        command = parse_agent_cli(args.agent_cli)
        if command.options:
            raise ValueError(
                "Kiln MCP accepts only model and effort options from the agent CLI command."
            )
    except ValueError as exc:
        parser.error(f"--agent-cli: {exc}")
    try:
        parse_role_overrides(args.agent_model, "--agent-model")
        parse_role_overrides(args.agent_effort, "--agent-effort")
    except ConfigRenderError as exc:
        parser.error(str(exc))


def _budget(text: str) -> float | None:
    """`--budget-usd`: USD above 0, or `none` for no cap. The start's budget
    question takes the same values."""
    try:
        return parse_budget(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r}: {exc}") from None


def _timeout_mins(text: str) -> int:
    """`--timeout-mins`: whole minutes, at least `MIN_TIME_LIMIT_MINS`. The
    start's time question uses the same check."""
    try:
        minutes = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r}: enter whole minutes, like 90"
        ) from None
    try:
        return check_time_limit(minutes)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r}: {exc}") from None


def _fraction(text: str) -> float:
    """`--min-effect`: a share of items, above 0 and at most 1. The start's
    question takes the same values."""
    try:
        return parse_fraction(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r}: {exc}") from None


def _id_list(text: str) -> list[str]:
    """`--providers`, `--exclude-model-families`: ids separated by commas."""
    try:
        return parse_id_list(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r}: {exc}") from None


def _kiln_host(text: str) -> str:
    """`--kiln-host`: a whole http or https URL. Without the scheme, the Kiln
    check says that Kiln is not running, and that is not the problem."""
    if not is_local_kiln_origin(text):
        raise argparse.ArgumentTypeError(
            f"{text!r}: give a local Kiln origin, like {DEFAULT_KILN_HOST}"
        )
    return text


def _coverage_floor(text: str) -> float:
    """`--coverage-floor`: a share of the val items, from 0 to 1."""
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not 0.0 <= value <= 1.0:  # false for nan too
        raise argparse.ArgumentTypeError(
            f"{text!r}: enter a share from 0 to 1, like 0.95"
        )
    return value


def _count(text: str) -> int:
    """`--max-concurrent-evals`, `--max-concurrent-agents` and
    `--noise-check`: 0 or more, as the start's questions take them. 0 is no
    limit for the first two, and off for the noise check."""
    try:
        return parse_count(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r}: {exc}") from None


def _positive_int(text: str) -> int:
    """`--max-turns`: at least 1."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is below 1")
    return value


def parse_role_overrides(pairs: Sequence[str], flag: str) -> dict[str, str]:
    """`ROLE=VALUE` pairs → dict, validated against the known agent roles so
    a typo fails at startup instead of silently keeping the default."""
    overrides: dict[str, str] = {}
    for pair in pairs:
        role, sep, value = pair.partition("=")
        if not sep or not value:
            raise ConfigRenderError(
                f"{flag} expects ROLE=VALUE, got {pair!r}.\n"
                f"fix: pass one role and one value joined by '=', e.g."
                f" {flag} {sorted(AGENT_TIMEOUTS_SECS)[0]}=<value>."
            )
        if role not in AGENT_TIMEOUTS_SECS:
            raise ConfigRenderError(
                f"{flag}: unknown role {role!r}.\n"
                f"fix: name one of the agent roles — "
                f"{', '.join(sorted(AGENT_TIMEOUTS_SECS))}."
            )
        overrides[role] = value
    return overrides


def check_role_efforts(agent_cli: AgentCli, efforts: dict[str, str]) -> None:
    """Refuse a `--agent-effort` level that Claude Code does not have: it
    would ignore it and use its own default. Codex refuses an unknown level
    itself, in the start-up check; OpenCode ignores a variant the model does
    not have."""
    if agent_cli.kind != "claude":
        return
    for role, effort in efforts.items():
        problem = claude_effort_problem(effort)
        if problem is not None:
            raise ConfigRenderError(
                f"--agent-effort {role}: {problem}.\n"
                f"fix: pass one of {', '.join(CLAUDE_EFFORTS)}, e.g."
                f" --agent-effort {role}=high."
            )


def load_model_policy(path: str | None) -> ModelPolicy | None:
    """`--model-policy`, loaded and validated at start-up — a bad file is a
    start-up error with the fix, never a policy silently not applied."""
    if path is None:
        return None
    try:
        return ModelPolicy.load(Path(path).expanduser())
    except ModelPolicyError as exc:
        raise ConfigRenderError(
            f"--model-policy: {exc}.\n"
            "fix: correct the file (examples/model-policy.json shows the shape),"
            " or drop --model-policy to run with no policy."
        ) from exc


def restricted_policy(
    restrictions: Restrictions,
    catalog: Catalog,
    policy: ModelPolicy | None,
    policy_path: str | None,
    *,
    keep: bool,
) -> tuple[ModelPolicy | None, str | None, tuple[Restriction, ...]]:
    """The run's model policy with the stated restrictions in it: the
    policy, the text of its copy in the run directory (None = no copy), and
    the restrictions as rules.

    A policy file gets them added. `--models any` becomes a policy that
    allows every pair, so that the restrictions decide. `--models keep` has
    no policy yet: the loop adds the rules when it pins the baseline's model
    (`orchestrator.pin_baseline_model`), and until then the copy holds the
    restrictions alone. An origin restriction that the
    model catalogue cannot answer is a start-up error."""
    try:
        rules = restrictions.model_restrictions(catalog)
    except RestrictionError as exc:
        raise ConfigRenderError(
            f"restrictions: {exc}.\n"
            "fix: correct the restriction or check the model information in Kiln."
        ) from exc
    if policy is not None and policy_path is not None:
        text = Path(policy_path).expanduser().read_text(encoding="utf-8")
        if not rules:
            return policy, text, rules
        data = with_restrictions(json.loads(text), rules)
    elif rules and keep:
        # The loop pins the task's model later. Until then the gateway reads
        # a copy of the restrictions alone, so no run config breaks them.
        data = with_restrictions(
            open_policy("The stated restrictions, until the task's model is pinned."),
            rules,
        )
        return policy, json.dumps(data, indent=1) + "\n", rules
    elif rules:
        data = open_policy(
            "Any model Kiln offers that passes the stated restrictions (--models any)."
        )
        data = with_restrictions(data, rules)
    else:
        return policy, None, rules
    return (
        ModelPolicy.from_json(data, source="the model policy"),
        json.dumps(data, indent=1) + "\n",
        rules,
    )


def target_from_args(args: argparse.Namespace) -> TargetBlock:
    return TargetBlock(
        project_path=args.project_path,
        project_id=args.project_id,
        task_id=args.task_id,
        kiln_host=args.kiln_host,
    )


class ConfigRenderError(RuntimeError):
    """Per-run config rendering failed at startup — instructive, not a
    traceback (same treatment as the other startup errors)."""


def build_ctx(
    target: TargetBlock,
    kiln: KilnClient,
    *,
    state: StatePaths,
    agents_dir: Path,
    run_id: str,
    run_dir: Path,
    candidate_run: CandidateRun,
    models: dict[str, str] | None = None,
    efforts: dict[str, str] | None = None,
    max_concurrent_agents: int | None = DEFAULT_MAX_CONCURRENT_AGENTS,
    max_concurrent_evals: int | None = DEFAULT_MAX_CONCURRENT_EVALS,
    coverage_floor: float = DEFAULT_COVERAGE_FLOOR,
    budget_usd: float | None = None,
    max_turns: int | None = None,
    run_started_at: datetime | None = None,
    gate_agent: str = "auto",
    recon: bool = True,
    baseline_audit: bool = True,
    baseline_review: bool = True,
    reference_check: str = "warn",
    objective: str = "quality",
    model_policy: ModelPolicy | None = None,
    keep_model: bool = False,
    agent_cli: AgentCli | None = None,
    min_effect: float | None = None,
    allow_underpowered: bool = False,
    noise_check_items: int = 0,
    model_preflight: bool = True,
    model_catalog: Catalog | None = None,
    allow_authored_python_tools: bool = False,
) -> Ctx:
    dispatch = make_dispatcher(
        agent_cli or parse_agent_cli(DEFAULT_AGENT_CLI),
        target,
        agents_dir,
        run_id=run_id,
        run_dir=run_dir,
        traces_root=state.traces,
        models=models,
        efforts=efforts,
        max_concurrent=max_concurrent_agents or None,
        max_turns=max_turns,
        candidate_run=candidate_run,
    )
    ctx = Ctx(
        run_dir=run_dir,
        max_concurrent_agents=max_concurrent_agents or None,
        dispatch=dispatch,
        kiln=kiln,
        memory=MemoryWriter(kiln, project_id=target.project_id, task_id=target.task_id),
        analyzer=Analyzer(
            kiln,
            project_id=target.project_id,
            task_id=target.task_id,
            max_concurrent_jobs=max_concurrent_evals or None,
            run_started_at=run_started_at,
        ),
        target=target,
        coverage_floor=coverage_floor,
        budget_usd=budget_usd,
        spend=SpendMeter(),
        gate_agent=gate_agent,
        recon=recon,
        baseline_audit=baseline_audit,
        baseline_review=baseline_review,
        reference_check=reference_check,
        measure_baseline_first=True,
        detectability_check=True,
        min_effect=min_effect,
        allow_underpowered=allow_underpowered,
        noise_check_items=noise_check_items,
        model_preflight=model_preflight,
        opening_screen=True,
        objective=objective,
        model_policy=model_policy,
        keep_model=keep_model,
        model_catalog=model_catalog,
        run_started_at=run_started_at,
        # A tree the read fence denies: `runs/` is denied except this run's
        # scratch, so `runs/.quarantine/` is unreadable to every agent.
        quarantine_root=state.quarantine(target.project_id, target.task_id),
        train_set_path=run_dir / "train_set.json",
    )
    dispatch.workflows.book_sample_usage = ctx.book_sample_usage
    dispatch.workflows.allow_python_tools = allow_authored_python_tools
    dispatch.prepare_trace_stats = TraceStatsPreparer(ctx).prepare
    dispatch.native_memory_feed = NativeMemoryFeed(ctx.memory, lambda: ctx.log)
    return ctx


def _source_text(source: Source) -> str:
    return source.state if source.state == "ok" else f"unavailable ({source.reason})"


def log_catalog(log: EventLog, catalog: Catalog) -> None:
    """The run's catalogue events: one `model_catalog_unavailable` for each
    source that is `unavailable`, and then `model_catalog` with the counts."""
    # `model_catalog` is emitted for every run, also when a source failed:
    # the counts of the source that worked are still worth a line.
    for name, source in (("kiln", catalog.kiln), ("models_dev", catalog.models_dev)):
        if source.state == "unavailable":
            log.event("model_catalog_unavailable", source=name, reason=source.reason)
    log.event(
        "model_catalog",
        kiln=catalog.kiln.state,
        models_dev=catalog.models_dev.state,
        models=len(catalog.models),
        release_dates=sum(m.release_date is not None for m in catalog.models),
    )


class RunLockError(RuntimeError):
    """Another harness-tuner run is live against the same task (two concurrent
    runs race the baseline record and the memory store)."""


def _unique_run_id(runs_root: Path, now: datetime) -> str:
    """The run id, made collision-proof: the id is minute-granular, and
    two runs started in the same minute would APPEND into one
    wave_log.jsonl, with two run_starts and different budgets. A taken id
    gets a `-2`/`-3` suffix instead — and the id is CLAIMED by creating its
    directory here: an exists-check alone lets two runs on different tasks
    (the lock is per task) pick the same id in the same minute and share one
    wave log."""
    base = make_run_id(now)
    run_id = base
    n = 1
    while True:
        try:
            (runs_root / run_id).mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            n += 1
            run_id = f"{base}-{n}"
            continue
        return run_id


def _lock_holder_pid(lock_path: Path) -> int | None:
    """The pid a lock file names: the JSON record this code writes, or the
    bare pid an older lock carried. Garbage reads as no holder."""
    try:
        text = lock_path.read_text().strip()
    except OSError:
        return None
    try:
        record = json.loads(text)
        if isinstance(record, dict) and isinstance(record.get("pid"), int):
            return record["pid"]
    except ValueError:
        pass
    try:
        return int(text)
    except ValueError:
        return None


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by someone else
    return True


@dataclass
class RunLock:
    """The held one-run-per-task lock: the file's path and the descriptor
    that holds the `flock`. `release` drops the flock and closes the fd; the
    file itself is never unlinked (see `_acquire_run_lock`)."""

    path: Path
    fd: int

    def release(self) -> None:
        if self.fd < 0:
            return
        with contextlib.suppress(OSError):
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(self.fd)
        self.fd = -1


def _acquire_run_lock(
    runs_root: Path, task_id: str, project_id: str | None = None
) -> RunLock:
    """One live run per task (enforced). The lock is a kernel
    `flock` on `.lock-<key>`: the kernel releases it when
    the holder dies, so there is no stale-lock reclaim step — and no reclaim
    race. The O_EXCL + unlink scheme before it let two racers each unlink a
    "stale" file and both proceed, and a reader that saw the file EMPTY (the
    holder had created but not yet written it) reclaimed a live lock.

    The file is created once and never unlinked: unlinking a locked file
    lets a third run create a fresh inode under the same name and lock that
    one while the second still holds the old inode. The record (pid, start
    time, ids) is written for humans and for an older kiln-harness-tuner that only reads
    a pid; a live pid in the record is refused even without a flock, so an older holder
    is still honoured."""
    runs_root.mkdir(parents=True, exist_ok=True)
    key = f"{project_id}-{task_id}" if project_id else task_id
    lock_path = runs_root / f".lock-{key}"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        holder = _lock_holder_pid(lock_path)
        os.close(fd)
        raise RunLockError(
            f"another harness-tuner run (pid {holder or '?'}) is live against task"
            f" {task_id} — one run per task.\n"
            "fix: wait for that run to finish, or stop it — the kernel"
            f" releases the lock when its process ends. The lock is"
            f" {lock_path}."
        ) from None
    holder = _lock_holder_pid(lock_path)
    if holder is not None and holder != os.getpid() and _pid_alive(holder):
        os.close(fd)  # closing releases the flock
        raise RunLockError(
            f"another harness-tuner run (pid {holder}) is live against task"
            f" {task_id} — one run per task.\n"
            f"fix: wait for that run to finish. If pid {holder} is not a"
            f" harness-tuner run, delete {lock_path} and retry."
        )
    record = json.dumps(
        {
            "pid": os.getpid(),
            "started": datetime.now().isoformat(timespec="seconds"),
            "project_id": project_id,
            "task_id": task_id,
        }
    )
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, record.encode())
    return RunLock(lock_path, fd)


# How far this invocation got, for the error screen's ending: `_run` fills it
# in as the agent CLI check passes, the run folder is made, and the spend
# meter and the report writer are built. `main` resets it.
_RUN_PROGRESS = RunProgress()


class RunDisplay(EventLog, Protocol):
    """What a run shows its events on: an EventLog, last in the fan-out, and
    a context manager entered for as long as the wave log is open."""

    def __enter__(self) -> object: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...


# Builds the run's display from the run's own tracker and a stdout console.
DisplayFactory = Callable[[RunStatusTracker, Console], RunDisplay]
# Gets the run's event loop and its main task, as the run starts.
RunStarted = Callable[[asyncio.AbstractEventLoop, asyncio.Task[Any]], None]


async def _run(
    args: argparse.Namespace,
    *,
    display: DisplayFactory | None = None,
    ask_owner: OwnerAsker | None = None,
) -> str:
    try:
        agent_cli = parse_agent_cli(args.agent_cli)
    except ValueError as exc:
        raise SystemExit(f"--agent-cli: {exc}") from exc
    # The state folder first: one that cannot be used fails before anything
    # is written (`paths.py`). The overlap check runs before the folder is
    # made, so a refused one is not created inside the Kiln project.
    project_root = Path(args.project_path).expanduser().resolve()
    root = state_home()
    check_no_overlap(StatePaths(root), project_root)
    state = prepare_state(root)
    target = target_from_args(args)
    models = parse_role_overrides(args.agent_model, "--agent-model")
    efforts = parse_role_overrides(args.agent_effort, "--agent-effort")
    check_role_efforts(agent_cli, efforts)
    if agent_cli.options:
        raise PreflightError(
            "Kiln MCP accepts only model and effort options in --agent-cli.\nfix: remove the other client options."
        )
    agent_cli = resolve_executable(agent_cli)
    candidate = await CandidateRun.discover(target)
    policy = load_model_policy(args.model_policy)
    restrictions = Restrictions.from_args(args)
    lock = _acquire_run_lock(state.runs, target.task_id, target.project_id)
    try:
        # The budget's clock zero: EvalRuns created before this
        # are evidence the run reads, not money the run spends.
        run_started_at = datetime.now()
        run_id = _unique_run_id(state.runs, run_started_at)
        run_dir = state.runs / run_id
        _RUN_PROGRESS.run_dir = run_dir
        # Before the display. In the app it lands in the stray-output file,
        # and the closing block names the run folder.
        write_line(f"{PROG}: run {run_id} — files in {run_dir}/", flush=True)
        # Diagnostics to `runs/<run_id>/kiln-harness-tuner.log` from the first moment
        # the run has a directory — before `render_run_configs`, so a startup failure
        # there is in the file too. File only: the display owns the
        # terminal.
        configure_run_logging(run_dir)
        logger.info(
            "run %s starting — project %s task %s kiln %s budget %s min%s",
            run_id,
            target.project_id,
            target.task_id,
            target.kiln_host,
            args.timeout_mins,
            f" / ${args.budget_usd:.2f}" if args.budget_usd is not None else "",
        )
        adapter = DISPATCHERS[agent_cli.kind][0]
        logger.info("agent CLI: %s", agent_cli.text)
        if not adapter.HAS_MAX_TURNS and args.max_turns is not None:
            logger.warning(
                "--max-turns has no %s equivalent and is ignored", adapter.CLI_NAME
            )
        if (guided_facts := getattr(args, "kiln_model_facts", None)) is not None:
            catalog = guided_facts
        else:
            async with KilnClient(target.kiln_host) as kiln:
                catalog = await read_model_facts(kiln)
        keep = resolve_models(args.models, args.objective) == "keep"
        policy, policy_text, model_restrictions = restricted_policy(
            restrictions, catalog, policy, args.model_policy, keep=keep
        )
        policy_copy: Path | None = None
        if policy_text is not None:
            # The hook reads the policy from inside the run directory, which
            # no agent can write; the original may sit anywhere.
            policy_copy = (run_dir / "model_policy.json").resolve()
            policy_copy.write_text(policy_text, encoding="utf-8")
        if restrictions:
            # The tool lock is written once the baseline is known
            # (`orchestrator.lock_baseline_tools`), before any role that can
            # create a run config runs.
            logger.info("restrictions: %s", "; ".join(restrictions.statements()))
        logger.info(
            "model catalogue: kiln %s, models.dev %s, %d models",
            _source_text(catalog.kiln),
            _source_text(catalog.models_dev),
            len(catalog.models),
        )
        (run_dir / "agent_connection.json").write_text(
            json.dumps({"connection": args.agent_connection, "client": agent_cli.kind})
            + "\n",
            encoding="utf-8",
        )
        async with KilnClient(target.kiln_host) as kiln:
            ctx = build_ctx(
                target,
                kiln,
                state=state,
                agents_dir=run_dir,
                run_id=run_id,
                run_dir=run_dir,
                candidate_run=candidate,
                models=models,
                efforts=efforts,
                max_concurrent_agents=args.max_concurrent_agents,
                max_concurrent_evals=args.max_concurrent_evals,
                coverage_floor=args.coverage_floor,
                budget_usd=args.budget_usd,
                max_turns=args.max_turns,
                run_started_at=run_started_at,
                gate_agent=args.gate_agent,
                recon=not args.no_recon,
                baseline_audit=not args.no_baseline_audit,
                baseline_review=not args.no_design_review,
                reference_check=args.reference_check,
                objective=args.objective,
                model_policy=policy,
                keep_model=policy is None and keep,
                agent_cli=agent_cli,
                min_effect=args.min_effect,
                allow_underpowered=args.allow_underpowered,
                noise_check_items=args.noise_check,
                model_preflight=not args.skip_model_preflight,
                model_catalog=catalog,
                allow_authored_python_tools=args.allow_authored_python_tools,
            )
            ctx.use_train_labels_for_open_questions = (
                args.use_train_labels_for_open_questions
            )
            ctx.restrictions = restrictions
            ctx.model_restrictions = model_restrictions
            # The display that can ask the owner a question and wait: the
            # app, in an interactive run. None: the run records each
            # question as open.
            ctx.ask_owner = ask_owner
            _RUN_PROGRESS.spend = ctx.spend
            # The tracker MUST share Ctx.clock's domain — run_start's monotonic
            # `deadline` is compared against the tracker's clock.
            tracker = RunStatusTracker(
                project_id=target.project_id,
                task_id=target.task_id,
                guidance=args.guidance,
                clock=ctx.clock,
                agent_cli=agent_cli.kind,
            )
            console = Console()
            ui: RunDisplay
            if display is not None:
                ui = display(tracker, console)
            else:
                # The app passes its own display; every other run, --no-progress
                # and CI / non-TTY included, prints plain log lines.
                ui = PlainUi(tracker, console=console)
            with WaveLog(run_dir / "wave_log.jsonl") as wave_log, ui:
                # Tracker before UI: renders always see post-update snapshots.
                # The spend meter rides the same fan-out (budget enforcement).
                ctx.log = FanoutLog(wave_log, tracker, ui, ctx.spend)
                # Here, not right after `build_ctx`: until this line the
                # context's log is a `NullLog`.
                log_catalog(ctx.log, catalog)
                # The analyzer logs too (`eval_job_errors`)
                # — re-point it at the fan-out now that it exists.
                ctx.analyzer.log = ctx.log
                report_writer = ReportWriter(tracker, run_id, state.reports)
                _RUN_PROGRESS.report_path = report_writer.report_path
                ctx.write_report = report_writer
                # Agent-free report for fatal/circuit-break exits: a
                # report always ships, whatever the exit.
                ctx.write_fallback = report_writer.write_fallback
                return await orchestrate(ctx, args.guidance, args.timeout_mins)
    finally:
        lock.release()


# The signals that stop a run cleanly: SIGTERM (`kill`, a
# service stop, `timeout(1)`) and SIGHUP (the terminal that started it
# closed). SIGINT is Ctrl-C in the foreground — Python raises
# KeyboardInterrupt, which cancels the main task the same way — but a shell
# starts a BACKGROUND job (`harness-tuner … &`) with SIGINT ignored, so `kill -INT`
# does nothing to it: stop a backgrounded run with `kill <pid>` (SIGTERM).
STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)
_stopped_by: list[int] = []


async def _run_with_signals(
    args: argparse.Namespace,
    *,
    display: DisplayFactory | None = None,
    on_started: RunStarted | None = None,
    ask_owner: OwnerAsker | None = None,
) -> str:
    """`_run`, with SIGTERM and SIGHUP handled like Ctrl-C: cancel the main
    task so every `finally` runs — children killed by group, server jobs
    cancelled, the lock released, the `exit` event and fallback report
    written. Without this a `kill`, `timeout(1)`, service stop or closed
    terminal terminated Python outright and left every `claude -p` child
    running to its own 30-minute cap.

    `display` and `ask_owner` go to `_run`. `on_started` gets the run's loop
    and main task before the run starts, for a caller on another thread that
    must cancel it: off the main thread no signal handler installs, so that caller
    records the signal in `_stopped_by` and cancels the task itself."""
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    installed: list[int] = []
    _stopped_by.clear()
    if on_started is not None and task is not None:
        on_started(loop, task)

    def on_stop(signum: int) -> None:
        # One shot: a second signal during teardown must
        # not re-cancel the main task mid-`finally` (lock release, child
        # reaping). Once we are cancelling, the default disposition returns.
        _stopped_by.append(signum)
        for sig in STOP_SIGNALS:
            with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                loop.remove_signal_handler(sig)
        if task is not None:
            task.cancel()

    if task is not None:
        for sig in STOP_SIGNALS:
            with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                loop.add_signal_handler(sig, on_stop, sig)
                installed.append(sig)
    try:
        return await _run(args, display=display, ask_owner=ask_owner)
    finally:
        for sig in installed:
            with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                loop.remove_signal_handler(sig)


# The error screen's title for each error that stops the start or the run,
# most specific first: the first `isinstance` match wins. Kept here, not in
# the error screen's module, because it names `PreflightError`, and only the
# composition root may import a dispatcher (tests/test_dispatch_boundary.py).
ERROR_TITLES: tuple[tuple[type[BaseException], str], ...] = (
    (KilnTransportError, "Lost the connection to Kiln"),
    (KilnAPIError, "Kiln returned an error"),
    (StateHomeError, "The tuner's state folder can't be used"),
    (RunLockError, "Another run is already using this task"),
    (CandidateUnavailable, "The selected Kiln MCP job connection is unavailable"),
    (PreflightError, "The tuner's agents couldn't start"),
    (ConfigRenderError, "A start-up option needs fixing"),
    (EvalSplitAuditError, "Some evals have no train or val split"),
    (SetupDescribeError, "The tuner couldn't describe an eval"),
    (UnderpoweredEvalsError, "No eval can show a win on val"),
    (ModelPreflightError, "The task's model failed its test call"),
    (SetupPreconditionError, "The task isn't set up the way the tuner needs"),
    (SetupError, "Setup stopped the run"),
    (BaselineRecordMissingError, "The task has no baseline the tuner can use"),
    (AnalysisError, "Measuring a candidate failed"),
    (MemoryWriteRefused, "The tuner refused an unsafe memory write"),
    (RecordKindError, "An agent named the wrong kind of record"),
    (QuarantineError, "The tuner couldn't tell the splits apart"),
    (TrainSetError, "The train split isn't clear"),
)
FALLBACK_TITLE = "The run stopped"

# The errors `main` shows on the error screen instead of a traceback. They
# carry instructive messages; anything else is a genuine bug and may raise raw.
SHOWN_ERRORS: tuple[type[BaseException], ...] = (
    StateHomeError,  # the state folder cannot be used
    BaselineRecordMissingError,
    SetupError,  # setup precondition / split audit / description
    AnalysisError,
    KilnError,
    CandidateUnavailable,
    PreflightError,
    ConfigRenderError,
    RunLockError,
    MemoryWriteRefused,  # a refused lifecycle write that reached the top
    RecordKindError,  # an agent-supplied id of the wrong record kind
    QuarantineError,  # the splits could not be decided
    TrainSetError,  # the train boundary is unclear: no agent may start
)


def title_for(exc: BaseException) -> str:
    """The error screen's title for `exc`."""
    if isinstance(exc, OnboardingError):
        return exc.title
    return next(
        (title for kind, title in ERROR_TITLES if isinstance(exc, kind)),
        FALLBACK_TITLE,
    )


def _print_run_folder() -> None:
    """The run folder, after a run that did not finish: its
    `kiln-harness-tuner.log` holds the details."""
    if _RUN_PROGRESS.run_dir is not None:
        write_line(f"{PROG}: run folder: {_RUN_PROGRESS.run_dir}", file=sys.stderr)


# What shows an invocation: plain lines, the app for the start only, or the
# app for the start and the run.
DisplayMode = Literal["plain", "app_startup", "app"]


def _is_terminal(stream: TextIO | None) -> bool:
    return stream is not None and stream.isatty()


def display_mode(args: argparse.Namespace) -> DisplayMode:
    """What shows this invocation. The app reads its keys from stdin and
    draws on stdout, so it needs a terminal on both. With `--no-interaction`
    and `--no-progress` together it has nothing to show. With
    `--no-progress` alone it shows the start only.

    Call it before the app starts: while the app runs, its capture of
    stdout and stderr says True to `isatty()`."""
    if not (_is_terminal(sys.stdin) and _is_terminal(sys.stdout)):
        return "plain"
    if args.no_interaction and args.no_progress:
        return "plain"
    return "app_startup" if args.no_progress else "app"


def _plain_body(args: argparse.Namespace, raw_argv: list[str], parser: _Parser) -> str:
    """The start and the run on this thread, each with the terminal and the
    display it picks for itself. Returns the report path."""
    args = prepare_start(
        args,
        raw_argv,
        prog=PROG,
        option_dests=parser.option_dests,
        policy_loader=load_model_policy,
    )
    return asyncio.run(_run_with_signals(args))


def _finish(body: Callable[[], str], *, kiln_host: str) -> int:
    """Run `body` (the start and the run, which returns the report path) and
    turn how it ends into the exit code, with its last lines: the stop, the
    error screen, the interrupted line, or the finish line. `kiln_host` is
    `--kiln-host`, which the error screen names for a lost connection."""
    try:
        result = body()
    except OnboardingStopped as stop:
        write_line(f"{PROG}: stopped.", file=sys.stderr)
        return stop.exit_code
    except OnboardingError as exc:
        show_error(exc.title, exc.body, ending_lines(_RUN_PROGRESS), prog=PROG)
        return 1
    except asyncio.CancelledError:
        signum = _stopped_by[0] if _stopped_by else signal.SIGTERM
        write_line(
            f"{PROG}: interrupted ({signal.Signals(signum).name})"
            " — children killed, lock released",
            file=sys.stderr,
        )
        _print_run_folder()
        return 128 + signum  # 143 for SIGTERM, 129 for SIGHUP: the shell's codes
    except KeyboardInterrupt:
        # Ctrl-C cancels the main task like the signals above, but
        # `asyncio.run` then raises KeyboardInterrupt, not CancelledError.
        # It goes on as before; the run folder is named first.
        _print_run_folder()
        raise
    except SHOWN_ERRORS as exc:
        show_error(
            title_for(exc),
            error_body(exc, host=kiln_host),
            ending_lines(_RUN_PROGRESS),
            prog=PROG,
        )
        return 1
    write_line(f"{PROG}: run finished — report: {result}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    global _RUN_PROGRESS
    _RUN_PROGRESS = RunProgress()
    parser = build_parser()
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(raw_argv)
    validate_args(parser, args)

    def finish(body: Callable[[], str]) -> int:
        return _finish(body, kiln_host=args.kiln_host)

    mode = display_mode(args)
    if mode == "plain":
        return finish(lambda: _plain_body(args, raw_argv, parser))
    # Imported here, so a plain run never imports Textual.
    from kiln_harness_tuner.tui.entry import run_app

    return run_app(args, raw_argv, parser, mode, finish=finish)


if __name__ == "__main__":
    sys.exit(main())

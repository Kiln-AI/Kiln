"""`harness-tuner …` — the documented interface (a CLI,
invoked manually from a terminal).

Wires `Ctx` (dispatcher, KilnClient, Analyzer, MemoryWriter) plus the
observability: run id, wave log (`<state>/runs/<run_id>/`, run scratch),
`RunStatus` tracker + UI (the terminal app, `tui/`, when stdin and stdout are
terminals; else plain lines, also under `--no-progress`), and the report hook
(`<state>/reports/kiln-harness-tuner-<run_id>.md`) — then runs `orchestrate`,
which returns the report path. `<state>` is the state folder (`paths.py`);
the agents' skills and instructions come from the package and are installed
into it (`install_agents.py`).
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
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Protocol, TextIO
from urllib.parse import urlsplit

from rich.console import Console

from kiln_harness_tuner.analysis import AnalysisError, Analyzer
from kiln_harness_tuner.cli_output import write_line
from kiln_harness_tuner.contract import ContractPreflightError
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
    READ_ONLY_ROLES,
    ClaudeCliDispatcher,
    PreflightError,
    claude_md_excludes,
    with_user_model_access,
)
from kiln_harness_tuner.dispatch.codex_cli import CodexCliDispatcher
from kiln_harness_tuner.dispatch.opencode_cli import OpenCodeCliDispatcher
from kiln_harness_tuner.dispatch.run_fence import (
    denied_trace_reads,
    read_rule,
    write_settings,
)
from kiln_harness_tuner.gateway.hook import MCP_MATCHER, SKILL_INSTALLER_TOOLS
from kiln_harness_tuner.gateway.hook import hook_command as gateway_hook_command
from kiln_harness_tuner.gateway.ops import (
    GATEWAY_SERVER,
    MEMORY_FILE,
    ROLE_OPS,
    TRACE_READER_ROLES,
)
from kiln_harness_tuner.gateway.trace_files import traces_dir
from kiln_harness_tuner.install_agents import (
    InstallError,
    install_for_run,
    package_version,
)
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
from kiln_harness_tuner.memory_feed import MemoryFeed, NativeMemoryFeed
from kiln_harness_tuner.memory_schema import RecordKindError
from kiln_harness_tuner.model_catalog import (
    CATALOG_FILE,
    Catalog,
    Source,
    fetch_catalog,
    write_catalog,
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
from kiln_harness_tuner.onboarding.demo import demo_fence_root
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
    RESTRICTIONS_FILE,
    WEIGHTS,
    RestrictionError,
    Restrictions,
    parse_id_list,
)
from kiln_harness_tuner.schemas import TargetBlock
from kiln_harness_tuner.setup import (
    EvalSplitAuditError,
    SetupDescribeError,
    SetupError,
    SetupPreconditionError,
)
from kiln_harness_tuner.skill_installer import sweep_staging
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


def make_dispatcher(
    agent_cli: AgentCli, target: TargetBlock, agents_dir: Path, **kwargs: Any
) -> ClaudeCliDispatcher:
    """The dispatcher `--agent-cli` names, with its options, model and
    effort. `agents_dir` is the folder `install_for_run` installed that CLI's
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


async def check_agent_cli(
    agent_cli: AgentCli,
    target: TargetBlock,
    agents_dir: Path,
    models: dict[str, str] | None = None,
    efforts: dict[str, str] | None = None,
) -> None:
    """Refuse the start when the agent CLI does not answer one short
    prompt — a clear message now, not an `agent_crash` on every session
    later. Raises PreflightError."""
    if shutil.which(agent_cli.bin) is None:
        raise PreflightError(
            f"--agent-cli {agent_cli.text!r}: `{agent_cli.bin}` is not on PATH."
            "\nfix: install the CLI, or name it by its full path."
        )
    dispatcher = make_dispatcher(
        agent_cli, target, agents_dir, models=models, efforts=efforts
    )
    await dispatcher.check_cli(agent_cli.text)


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
            "each change, and your evals measure it. A change becomes the new\n"
            "baseline only when held-out data confirms it, and the test set is\n"
            "never read, so your test score stays a true measure."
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
        help="let the planner test a general interpretation of unanswered policy"
        " questions supported by consistent train labels, within your guidance"
        " and answers (default: use each question's conservative default)",
    )
    parser.add_argument(
        "--kiln-host",
        type=_kiln_host,
        default=DEFAULT_KILN_HOST,
        help=f"running Kiln app (default {DEFAULT_KILN_HOST})",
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
        help="plain log lines instead of the run screen during the run",
    )
    parser.add_argument(
        "--budget-usd",
        type=_budget,
        default=DEFAULT_BUDGET_USD,
        metavar="USD",
        help="cost ceiling for the task's model calls (the agent sessions are"
        " not counted); at the ceiling the run"
        " exits, one projected wave short of it the next wave is the wrap-up"
        f" (default {number_text(DEFAULT_BUDGET_USD)}; none = no ceiling)",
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
        choices=("gateway", "kiln-mcp"),
        default="gateway",
        help="use the gateway baseline or a local Kiln server's shared tuner role endpoints",
    )
    parser.add_argument(
        "--agent-cli",
        default=DEFAULT_AGENT_CLI,
        metavar="COMMAND",
        help="the agent CLI every loop session runs, as the whole command you"
        f" would type, not just its name: {DEFAULT_AGENT_CLI!r} (the default),"
        " 'codex exec --model MODEL' or 'opencode run --model PROVIDER/MODEL"
        " --variant high'. Its model and effort are the run-wide defaults under"
        " --agent-model/--agent-effort."
        " It must already be signed in; one short test prompt runs before the"
        " run starts. docs/agent-cli.md says what each one fences",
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
        "--no-model-catalog",
        action="store_true",
        help="skip model metadata for tuner restrictions and release-date checks."
        " On the gateway this also disables its catalogue download and snapshot enrichment."
        " Agents using Kiln MCP can still query Kiln model information.",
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
        " a potential winner in a train-label policy run;"
        " always = dispatch the agent for every gate",
    )
    parser.add_argument(
        "--max-turns",
        type=_positive_int,
        default=None,
        metavar="N",
        help="a hard turn cap for each agent session, at least 1 (default: no"
        " cap; the per-role time limits stop a session that does not end)."
        " No effect under codex exec; under opencode run it is the build"
        " agent's steps cap",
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
    parser.add_argument(
        "--experimental-eval-building",
        action="store_true",
        help="experimental, off by default: let the loop build a new eval for"
        " an issue that no eval measures (an eval_only item, or a fix with"
        " needs_eval). Without it the planner plans no such item, code drops"
        " one before its wave runs, and the report names the issue so you can"
        " create its eval in the Kiln app",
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
    if args.agent_connection == "kiln-mcp" and args.experimental_eval_building:
        parser.error("--experimental-eval-building requires --agent-connection gateway")
    try:
        command = parse_agent_cli(args.agent_cli)
        if args.agent_connection == "kiln-mcp" and command.options:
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
    host = text.strip()
    url = urlsplit(host)
    if url.scheme not in ("http", "https") or not url.netloc:
        raise argparse.ArgumentTypeError(
            f"{text!r}: give the whole URL, like {DEFAULT_KILN_HOST}"
        )
    return host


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
            "fix: correct the flag, or run with the model catalogue (drop"
            " --no-model-catalog, and check the network)."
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


@dataclass(frozen=True)
class ReadFence:
    """What the sandbox and the Read tool may not open (`deny`) and what is
    re-opened inside a denied tree (`allow`)."""

    deny: tuple[Path, ...]
    allow: tuple[Path, ...]

    def rule_paths(self) -> tuple[Path, ...]:
        """The paths for path-scoped `Read(...)` deny rules. Permission
        rules have no allow-over-deny (a `Read(...)` deny beats every
        allow, and Bash's `cat`/`head`/`python … open()` of a file is
        checked against the same rules), so a denied tree that contains an
        allowed path is replaced by its entries minus the allowed ones —
        recursively, down the path to each allowed one, files included
        (with the run's scratch re-opened inside the run directory, the wave
        log BESIDE it is a file, and one level of directories would leave it
        readable)."""
        out: list[Path] = []

        def expand(tree: Path) -> None:
            if tree in self.allow:
                return
            inside = [a for a in self.allow if tree in a.parents]
            if not inside:
                out.append(tree)
                return
            for child in sorted(tree.iterdir()) if tree.is_dir() else []:
                expand(child)

        for tree in self.deny:
            expand(tree)
        return tuple(out)


def read_fence_for(
    *,
    state: StatePaths,
    project_root: Path,
    run_dir: Path,
    agents_dir: Path,
    home: Path,
) -> ReadFence:
    """The read fence for one run.

    Denied: the run's OWN Kiln project, whole — it holds the eval
    inputs of every split, every task run and every eval run, so a file read
    there is a read of val and test; the agents reach the project through their
    gateway operations, which answer from train records only, and through
    code-assembled inputs. Every run's directory in the state folder — this
    run's too, except its scratch: the wave log, the step records and the
    memory snapshots carry val tables. The traces and the reports. The demo
    project that ships in the package (`--demo-project` copies it), which
    holds every split's labels. Every other Claude session's transcripts.

    Readable: this run's scratch, and the skills and `CLAUDE.md` that
    `install_for_run` installs for Claude Code in the agents folder. A project
    skill's files reach a builder through the skill installer's
    `export_skill_bundle`, which copies them into scratch.

    The fence is a deny list, so what nobody names is readable: other Kiln
    projects, and any clone of this repository with its `examples/`
    (docs/limitations.md)."""
    deny = [
        project_root,
        state.runs,
        state.traces,
        state.reports,
        # Resolved like the roots above: an install reached through a
        # symlink would otherwise name a path the sandbox doesn't match.
        demo_fence_root().resolve(),
        home / ".claude" / "projects",
    ]
    allow = [
        run_dir / "scratch",
        agents_dir / ".claude" / "skills",
        agents_dir / "CLAUDE.md",
    ]
    return ReadFence(deny=tuple(deny), allow=tuple(allow))


# Everything the orchestrator writes into a run's directory, created before the
# read fence is computed: a `Read(...)` deny over the run directory
# has to name its entries one by one (the scratch inside it is re-opened, and a
# deny rule has no allow override). An entry not listed here is still denied
# from the next session on: the dispatcher re-reads the directory before every
# session (`dispatch.run_fence`). Directories are listed with a trailing slash.
RUN_DIR_ENTRIES = (
    "steps/",
    "snapshots/",
    "wave_log.jsonl",
    "kiln-harness-tuner.log",
    "mcp_config.json",
    "settings.json",
    "settings.readonly.json",
    "train_set.json",
    "gateway_created.jsonl",
    "gateway_memory.jsonl",
    "failure_notes.jsonl",
    "val_summary.json",
    "model_policy.json",
    RESTRICTIONS_FILE,
    CATALOG_FILE,
)


def prepare_run_dir(run_dir: Path) -> None:
    """Create every `RUN_DIR_ENTRIES` entry that does not exist yet, so the
    read fence denies it from the first dispatch on."""
    (run_dir / "scratch").mkdir(parents=True, exist_ok=True)
    for entry in RUN_DIR_ENTRIES:
        path = run_dir / entry.rstrip("/")
        if entry.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
        elif not path.exists():
            path.write_text("")


GATEWAY_MODULE = "kiln_harness_tuner.gateway.server"
INSTALLER_MODULE = "kiln_harness_tuner.skill_installer.mcp_server"


def python_command() -> str:
    """The interpreter running the tuner, which starts the run's MCP servers:
    the same code as their console scripts, with no `uv` and no checkout
    needed."""
    python = sys.executable
    if not python or not Path(python).is_absolute():
        raise ConfigRenderError(
            "cannot start the run's MCP servers: the Python interpreter running"
            f" harness-tuner is unknown (sys.executable is {python!r}).\n"
            "fix: run harness-tuner from its installed command."
        )
    return python


def python_module_command(module: str) -> list[str]:
    """`<python> -P -m <module>`. `-m` puts the current folder first on
    `sys.path`, and Codex and OpenCode start an MCP server in the session's
    workspace, which the agent writes: a planted `json.py` there would run
    inside the server, outside every fence. `-P` leaves the current folder
    out."""
    return [python_command(), "-P", "-m", module]


def render_run_configs(
    run_dir: Path,
    target: TargetBlock,
    *,
    state: StatePaths,
    agents_dir: Path,
    model_policy: Path | None = None,
    max_concurrent_evals: int | None = None,
    agent_cli_kind: str = "claude",
) -> tuple[Path, Path]:
    """Render the per-run MCP configs and settings the dispatcher passes to
    every `claude -p`. `state` is the state folder the run lives in, and
    `agents_dir` the folder its sessions read skills and instructions from
    (for Claude Code, also their working folder).

    MCP: loop agents never get a generic Kiln API tool. Each role gets
    `mcp_config.<role>.json` holding ONE Kiln server, the loop gateway
    (`kiln_harness_tuner.gateway`), started with `--role <role>` so it serves that
    role's operations only — plus, for the builder and the probe, the skill
    installer. `mcp_config.json` is the preflight's (the gateway's `ping`).
    The installed `.mcp.json` and its `kiln_api_mcp` server are for
    interactive sessions and are never rendered into a loop session.

    Settings: the write sandbox (file tools scoped to the run's scratch tree
    via permission rules; Bash OS-sandboxed the same way), one file per role
    (`settings.<role>.json`) whose hook admits only that role's MCP tools,
    and `settings.readonly.json` for the val readers (no write grant).
    Each names the memory files that are not the run's own in
    `claudeMdExcludes` (`claude_cli.claude_md_excludes`). When
    `agent_cli_kind` is "claude", each also holds the user's Claude Code
    model-access settings (`claude_cli.USER_MODEL_ACCESS_KEYS`), which
    sessions do not otherwise read. Codex and OpenCode read no settings
    file, so for them nothing is copied. Each settings file has mode 0600
    (`run_fence.write_settings`). `model_policy` = the copy of
    `--model-policy` inside the run directory, which the gateway reads.
    `max_concurrent_evals` caps the eval jobs each gateway process runs at
    once (its drives through eval jobs); None or 0 = no cap."""
    run_dir.mkdir(parents=True, exist_ok=True)
    prepare_run_dir(run_dir)

    scratch_root = (run_dir / "scratch").resolve()
    # The gateway writes the train traces here, and the roles that read them
    # get an explicit read allow (`gateway.trace_files`).
    traces_root = traces_dir(run_dir.resolve())
    traces_root.mkdir(parents=True, exist_ok=True)
    project_root = Path(target.project_path).expanduser().resolve()
    # Resolved like the run directory, so the read fence's trees and the
    # scratch it re-opens inside them compare as paths.
    state = StatePaths(state.root.resolve())
    agents_dir = agents_dir.resolve()
    read_fence = read_fence_for(
        state=state,
        project_root=project_root,
        run_dir=run_dir.resolve(),
        agents_dir=agents_dir,
        home=Path.home(),
    )
    gateway_command = python_module_command(GATEWAY_MODULE)

    def gateway_server(role: str) -> dict[str, Any]:
        # Runs OUTSIDE the agent sandbox, like the installer: it is the
        # loop's own code, the one lane to Kiln, and it reads the run's
        # train set and model policy from the run directory.
        return {
            "type": "stdio",
            "command": gateway_command[0],
            "args": [
                *gateway_command[1:],
                "--role",
                role,
                "--run-dir",
                str(run_dir.resolve()),
                "--kiln-host",
                target.kiln_host,
                "--project-id",
                target.project_id,
                "--task-id",
                target.task_id,
                "--project-path",
                str(project_root),
                "--traces-dir",
                str(traces_root),
                *(
                    ["--max-concurrent-evals", str(max_concurrent_evals)]
                    if max_concurrent_evals
                    else []
                ),
            ],
        }

    # The skill-bundle installer is run-scoped: its args (project + scratch
    # roots) only exist per run. It runs OUTSIDE the agent sandbox — agents
    # author a bundle in scratch and this trusted lane installs it
    # atomically (see kiln_harness_tuner.skill_installer). Only the builder and the
    # probe get it.
    installer_command = python_module_command(INSTALLER_MODULE)
    installer = {
        "type": "stdio",
        "command": installer_command[0],
        "args": [
            *installer_command[1:],
            "--project-path",
            str(project_root),
            "--scratch-root",
            str(scratch_root),
        ],
    }

    def write_mcp(path: Path, role: str) -> None:
        servers: dict[str, Any] = {GATEWAY_SERVER: gateway_server(role)}
        if role in SKILL_INSTALLER_TOOLS:
            servers["skill_installer"] = installer
        path.write_text(
            json.dumps({"mcpServers": servers}, indent=2, ensure_ascii=False) + "\n"
        )

    mcp_config_path = run_dir / "mcp_config.json"
    write_mcp(mcp_config_path, "preflight")
    for role in ROLE_OPS:
        write_mcp(run_dir / f"mcp_config.{role}.json", role)

    read_deny = [
        rule
        for p in read_fence.rule_paths()
        for rule in (
            (f"Read(//{str(p).lstrip('/')}/**)",)
            if p.is_dir() or not p.exists()
            else (f"Read(//{str(p).lstrip('/')})",)
        )
    ]

    def hook(role: str) -> dict:
        # Only the role's own MCP tools are callable (`gateway.hook`). The
        # shared settings files carry role "none": a session without its
        # role's file can call no MCP tool at all.
        return {
            "PreToolUse": [
                {
                    "matcher": MCP_MATCHER,
                    "hooks": [
                        {
                            "type": "command",
                            "command": gateway_hook_command(role),
                            "timeout": 10,
                        }
                    ],
                }
            ]
        }

    settings = {
        # File tools use the permission system, not the OS sandbox: one
        # path-scoped Edit allow rule is the ONLY write grant — Edit rules
        # cover ALL file-editing tools including Write/new-file creation,
        # while path-scoped Write(...) rules are never consulted (docs
        # v2.1.210+). Rule syntax: `//` replaces the leading `/` of an
        # absolute path (`Edit(//home/…)` → `/home/…`). In `claude -p` any
        # non-allowed write is denied, no prompt.
        "permissions": {
            "allow": [
                f"Edit(//{str(scratch_root).lstrip('/')}/**)",
            ],
            # Close the Write-tool leak: the scratch allow doesn't DENY
            # elsewhere, and the Write tool was getting through into the Kiln
            # project tree (agents hand-built skill references there, stray
            # undeletable files included). Deny beats the allow above; scratch
            # lives in the state folder, disjoint from the project tree
            # (`paths.check_no_overlap`), so the allow is unaffected. The only
            # remaining lane into skills/ is the skill_installer MCP server
            # (unsandboxed trusted code, atomic installs).
            "deny": [
                f"Edit(//{str(project_root).lstrip('/')}/**)",
                # The trace folder is the gateway's: agents read
                # it, and only the gateway writes it.
                f"Edit(//{str(traces_root).lstrip('/')}/**)",
                # The agents folder is the session's working folder, which
                # Claude Code lets the file tools write by default. Its skills
                # and instructions are read by every later session and run.
                f"Edit(//{str(agents_dir).lstrip('/')}/**)",
                # No internet, and the file tools see the same
                # fence as Bash below.
                "WebFetch",
                "WebSearch",
                # No generic Kiln API tool in a loop session, by name too.
                "mcp__kiln_api_mcp",
                *read_deny,
            ],
        },
        # Bash and its children ride the OS sandbox. The default sandbox
        # writable area is the cwd (= the agents folder, inside the state
        # folder), so the whole state folder is denied and only the scratch
        # tree re-opened. Behavioral assertion (deny outside / allow inside)
        # is checked by a test.
        "sandbox": {
            "enabled": True,
            "autoAllowBashIfSandboxed": True,
            # Loud failure over silent unsandboxed fallback: the hazards
            # (memory-store tampering, uncontrolled writes) must not
            # come back just because a dependency is missing.
            "failIfUnavailable": True,
            "allowUnsandboxedCommands": False,
            "filesystem": {
                "denyWrite": [str(state.root)],
                "allowWrite": [str(scratch_root)],
                # Read fence: an agent reads the skills it loads and its own
                # run scratch — never its Kiln project, other runs' logs and
                # traces, reports, or another Claude session's transcripts.
                # An agent can read a file under ~/.claude/projects, which is
                # why that one is listed.
                "denyRead": [str(p) for p in read_fence.deny],
                "allowRead": [str(p) for p in read_fence.allow],
            },
            # Outbound network: none. Bash inside the sandbox cannot curl the
            # internet, and cannot curl the Kiln API either — the gateway
            # operations are the only lane to Kiln.
            "network": {
                "strictAllowlist": True,
                "allowedDomains": [],
            },
        },
        # The gateway hook with no role: it refuses every MCP
        # tool. Each role's own settings arm it for that role, so a session
        # can call its own gateway operations and nothing else. Exit code 2
        # blocks the call and hands the message to the model.
        "hooks": hook("none"),
        # `claude -p --output-format json` prints one result object only
        # when verbose is off. A `"verbose": true` in the user's or the
        # project's Claude Code settings makes it print a list of events.
        # This file is the `--settings` layer, which overrides both.
        "verbose": False,
        # `--setting-sources project` stops the user memory type only. The
        # `CLAUDE.md` files and rules of the folders above the agents folder,
        # `~/.claude` included, load as project memory unless named here.
        "claudeMdExcludes": claude_md_excludes(agents_dir),
    }
    if agent_cli_kind == "claude":
        # Sessions do not read the user's Claude Code settings
        # (`claude_cli.SETTING_SOURCES`), so the keys that decide how a
        # session reaches its model are copied here from them. A key set
        # above wins. Codex and OpenCode never read this file.
        settings = with_user_model_access(settings)
    settings_path = run_dir / "settings.json"
    write_settings(settings_path, settings)

    # The val readers: the same read fence and sandbox, no write
    # grant at all, and the hook in read-only mode. What they hold is val
    # data; nothing they could write may reach a later agent.
    readonly = json.loads(json.dumps(settings))
    readonly["permissions"]["allow"] = []
    readonly["permissions"]["deny"].insert(
        0, f"Edit(//{str(scratch_root).lstrip('/')}/**)"
    )
    readonly["permissions"]["deny"].insert(
        0, f"Edit(//{str(state.root).lstrip('/')}/**)"
    )
    readonly["sandbox"]["filesystem"]["allowWrite"] = []
    readonly["hooks"] = hook("none")
    readonly_path = run_dir / "settings.readonly.json"
    write_settings(readonly_path, readonly)
    for role in ROLE_OPS:
        per_role = json.loads(
            json.dumps(readonly if role in READ_ONLY_ROLES else settings)
        )
        per_role["hooks"] = hook(role)
        if role in TRACE_READER_ROLES:
            # An explicit allow for the trace folder, so neither the read
            # fence nor auto mode (when the `--agent-cli` options turn it on)
            # refuses a Read of a trace file.
            # A Read rule covers Grep and Glob too: Claude Code applies Read
            # rules to every built-in tool that reads files, and a Grep(…)
            # or Glob(…) path rule never matches.
            per_role["permissions"]["allow"].append(
                f"Read(//{str(traces_root).lstrip('/')}/**)"
            )
        if denied := denied_trace_reads(run_dir, role):
            # The expected-output files. A permission deny beats the allow
            # above, for Read, Grep and Glob. The role gets no Bash: the bare
            # `Bash` deny removes the tool (and `claude_cli` does not allow
            # it). The sandbox `denyRead` is one more layer.
            per_role["permissions"]["deny"] += ["Bash", *map(read_rule, denied)]
            per_role["sandbox"]["filesystem"]["denyRead"] += [
                str(path) for path in denied
            ]
        write_settings(run_dir / f"settings.{role}.json", per_role)
    return mcp_config_path, settings_path


def build_ctx(
    target: TargetBlock,
    kiln: KilnClient,
    *,
    state: StatePaths,
    agents_dir: Path,
    run_id: str,
    run_dir: Path,
    mcp_config_path: Path | None,
    settings_path: Path | None,
    candidate_run: CandidateRun | None = None,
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
    eval_building: bool = False,
    model_catalog: Catalog | None = None,
) -> Ctx:
    dispatch = make_dispatcher(
        agent_cli or parse_agent_cli(DEFAULT_AGENT_CLI),
        target,
        agents_dir,
        run_id=run_id,
        run_dir=run_dir,
        mcp_config_path=mcp_config_path,
        settings_path=settings_path,
        traces_root=state.traces,
        models=models,
        efforts=efforts,
        max_concurrent=max_concurrent_agents or None,
        max_turns=max_turns,
        readonly_settings_path=settings_path.parent / "settings.readonly.json"
        if settings_path
        else None,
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
        eval_building=eval_building,
        shared_tuner_roles=candidate_run is not None,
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
    if candidate_run is not None:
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
    candidate = None
    if args.agent_connection == "kiln-mcp":
        if agent_cli.options:
            raise PreflightError(
                "Kiln MCP accepts only model and effort options in --agent-cli.\nfix: remove other options from --agent-cli."
            )
        if shutil.which(agent_cli.bin) is None:
            raise PreflightError(
                f"Agent CLI {agent_cli.bin!r} is unavailable.\nfix: install this CLI or give its full executable path."
            )
        if args.experimental_eval_building:
            raise PreflightError(
                "--experimental-eval-building requires --agent-connection gateway"
                "\nfix: pass --agent-connection gateway to build evals, or omit --experimental-eval-building to use Kiln MCP."
            )
        candidate = await CandidateRun.discover(target)
        agents_dir = state.agents
    else:
        try:
            agents_dir = install_for_run(
                agent_cli.kind, state.agents, package_version()
            )
        except InstallError as exc:
            raise SystemExit(f"{PROG}: {exc}") from exc
        await check_agent_cli(agent_cli, target, agents_dir, models, efforts)
        _RUN_PROGRESS.cli_checked = True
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
        if args.experimental_eval_building:
            logger.warning(
                "--experimental-eval-building: the loop may build new evals"
                " (experimental; an eval built this way may get no val split)"
            )
        if not adapter.HAS_MAX_TURNS and args.max_turns is not None:
            logger.warning(
                "--max-turns has no %s equivalent and is ignored", adapter.CLI_NAME
            )
        if candidate is None:
            catalog = await fetch_catalog(enabled=not args.no_model_catalog)
            write_catalog(run_dir, catalog)
        elif args.no_model_catalog:
            catalog = Catalog.unavailable("turned off")
        elif (guided_facts := getattr(args, "kiln_model_facts", None)) is not None:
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
        if candidate is None:
            mcp_config_path, settings_path = render_run_configs(
                run_dir,
                target,
                state=state,
                agents_dir=agents_dir,
                model_policy=policy_copy,
                max_concurrent_evals=args.max_concurrent_evals,
                agent_cli_kind=agent_cli.kind,
            )
        else:
            mcp_config_path = settings_path = None
        (run_dir / "agent_connection.json").write_text(
            json.dumps({"connection": args.agent_connection, "client": agent_cli.kind})
            + "\n",
            encoding="utf-8",
        )
        # Crash debris from a dead run's skill install (the janitor reasoning:
        # the run lock guarantees no live install is racing this).
        if candidate is None and (swept := sweep_staging(project_root)):
            logger.info("swept %d stale skill staging dir(s)", swept)
        async with KilnClient(target.kiln_host) as kiln:
            ctx = build_ctx(
                target,
                kiln,
                state=state,
                agents_dir=agents_dir,
                run_id=run_id,
                run_dir=run_dir,
                candidate_run=candidate,
                mcp_config_path=mcp_config_path,
                settings_path=settings_path,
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
                eval_building=args.experimental_eval_building,
                model_catalog=catalog,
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
                # The memory records agents write through the gateway, into
                # the wave log at each session's end. `ctx.log` is read at
                # call time: `orchestrate` wraps it.
                if candidate is None:
                    feed = MemoryFeed(run_dir / MEMORY_FILE)
                    ctx.memory_feed = feed
                    ctx.dispatch.on_session_end = lambda _agent, label: feed.forward(
                        ctx.log, label
                    )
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
    (ContractPreflightError, "Kiln's API isn't what the tuner expects"),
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

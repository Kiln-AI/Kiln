"""`prepare_start`: the start-up checks, then the questions and the summary,
all before the run itself.

The flow is synchronous on purpose: no asyncio loop runs while it waits at a
prompt, and each batch of Kiln reads runs in its own short `asyncio.run`
through a `KilnRunner`, with no prompt inside it. A plain start runs it on
the main thread. A guided start runs it on a thread of its own behind the
terminal app, whose terminal waits for each answer and whose runner the app
can cancel (`kiln_harness_tuner.tui.bridge`).
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol, TypeVar

from kiln_harness_tuner import __version__
from kiln_harness_tuner.analysis import KilnApi
from kiln_harness_tuner.kiln import TUNER_REVIEW_MCP_PATH, KilnClient
from kiln_harness_tuner.model_catalog import Catalog
from kiln_harness_tuner.model_facts import read_model_facts
from kiln_harness_tuner.model_policy import ModelPolicy
from kiln_harness_tuner.onboarding.choose import Selection, select
from kiln_harness_tuner.onboarding.console import PlainTerminal
from kiln_harness_tuner.onboarding.demo import make_demo
from kiln_harness_tuner.onboarding.errors import (
    GoBack,
    OnboardingError,
    OnboardingStopped,
)
from kiln_harness_tuner.onboarding.keys import (
    AVAILABLE_MODELS_PATH,
    Baseline,
    Need,
    key_problem,
    keys_passed_text,
    needed_providers,
)
from kiln_harness_tuner.onboarding.kiln_check import check_kiln
from kiln_harness_tuner.onboarding.openenv_check import (
    OpenEnvCheck,
    ServerUse,
    check_openenv,
    used_servers,
)
from kiln_harness_tuner.onboarding.questions import (
    Answers,
    QuestionContext,
    QuestionWalk,
    ask_one,
    changeable,
    ignores_turn_cap,
)
from kiln_harness_tuner.onboarding.readiness import Readiness, readiness_problem
from kiln_harness_tuner.onboarding.restrictions import route_problem
from kiln_harness_tuner.onboarding.summary import (
    RERUN_HEADING,
    OptionInfo,
    given_dests,
    parser_defaults,
    rerun_command,
    summary_lines,
    summary_text,
)
from kiln_harness_tuner.onboarding.terminal import (
    EXIT_ACTION,
    Action,
    ActionKind,
    Option,
    Problem,
    Terminal,
    resolve_problem,
)
from kiln_harness_tuner.restrictions import Restrictions

T = TypeVar("T")

PICK_ANOTHER_TASK = Action("t", "Pick a different task", ActionKind.PICK_TASK)
START = Action("s", "Start tuning", ActionKind.START)
CHANGE = Action("e", "Change an answer", ActionKind.CHANGE)
START_QUESTION = "Start tuning?"
CHANGE_QUESTION = "Which answer do you want to change?"
WELCOME_TITLE = "Kiln Harness Tuner"
WELCOME_DESCRIPTION = (
    "Automatically improves an AI agent by tuning its harness: the prompt,"
    " model, tools, skills and settings around it."
)


@dataclass(frozen=True)
class StartReport:
    """What a start chose and last said, for a display that keeps it after
    the start's own lines are gone: the names the run is about, its
    baseline run config, and the summary and the rerun command."""

    project_name: str
    task_name: str
    baseline_rc_id: str | None  # None when the key check found no baseline
    baseline_name: str | None
    summary: str
    rerun: str | None  # None when the start isn't guided: it says none


class OnboardingKiln(KilnApi, Protocol):
    async def desktop_version(self) -> str | None: ...


class KilnRunner(Protocol):
    """Runs one batch of Kiln reads to completion and returns its result.

    A Protocol rather than a `Callable` alias, so that `T` binds per call."""

    def __call__(self, fn: Callable[[OnboardingKiln], Awaitable[T]], /) -> T: ...


def kiln_runner(host: str) -> KilnRunner:
    """Runs `fn` with a fresh KilnClient in its own `asyncio.run`, then
    closes the client."""

    def run(fn: Callable[[OnboardingKiln], Awaitable[T]], /) -> T:
        async def with_client() -> T:
            async with KilnClient(host) as kiln:
                return await fn(kiln)

        return asyncio.run(with_client())

    return run


def prepare_start(
    args: argparse.Namespace,
    argv: Sequence[str],
    *,
    prog: str,
    option_dests: Mapping[str, OptionInfo],
    policy_loader: Callable[[str | None], ModelPolicy | None],
    terminal: Terminal | None = None,
    runner: KilnRunner | None = None,
    home: Path | None = None,
    which: Callable[[str], str | None] = shutil.which,
    report: Callable[[StartReport], None] | None = None,
    policy_dir: Path | None = None,
    catalog: Callable[[], Catalog] | None = None,
) -> argparse.Namespace:
    """Check that Kiln answers and matches the tuner release, make and import
    the demo copy when `args.demo_project` asks for one, choose the project and
    the task, check that the task is ready to tune, check that Kiln has a
    key for every provider the run calls, and check that every OpenEnv
    server the task uses answers, asking the user to fix each problem when
    they can. A guided start then asks every question no flag
    answered, and shows the summary and the command that runs the start
    again, until the user starts the run; a start that isn't guided shows
    the summary only. Returns `args` with the project, the task, the folder
    and every answer filled in.

    The start is guided when its `terminal` is interactive: the app passes
    its own. With no `terminal` it is a plain start (`PlainTerminal`).

    `argv` is the command line as typed, and `option_dests` the parser's
    long options: they say which flags were given, whose questions are
    skipped, and rebuild the rerun command. `policy_loader` loads the model
    policy, whose providers the key check covers, each time that check
    runs; it is cli's, so a bad file reads the same here as in the run. The
    demo's copies go in `home`'s `Kiln Projects/` folder; `home` is
    `Path.home()` by default. `which` finds the agent CLIs on PATH.
    `report`, when given, gets the `StartReport` once, just before the
    start returns, and never when it stops or fails. `policy_dir` is where
    the Models question saves a pick: the state folder's `policies/` by
    default. `catalog` reads the model catalogue for the Restrictions
    question only when the user sets restrictions. Shared-role starts read
    from Kiln, and gateway starts fetch the public catalogue. Both honor
    `args.no_model_catalog`.

    Raises `OnboardingError` for a problem that can't be asked about (not
    guided, or an unknown ID); a guided start also shows it as a block.
    Raises `OnboardingStopped` when the user stops, Ctrl-C included."""
    if terminal is None:
        terminal = PlainTerminal(prog)
    host = args.kiln_host.rstrip("/")
    run = runner if runner is not None else kiln_runner(host)
    home = home if home is not None else Path.home()
    given = given_dests(argv, option_dests)
    defaults = parser_defaults(option_dests)
    try:
        terminal.welcome(WELCOME_TITLE, __version__, WELCOME_DESCRIPTION)
        _check_kiln(run, terminal, host)
        if args.demo_project:
            _use_demo(args, terminal=terminal, run=run, home=home)
        selection = _choose_a_ready_task(
            args, terminal=terminal, run=run, host=host, prog=prog, home=home
        )
        answers = Answers.from_args(args)
        keys = _KeyCheck(
            run,
            terminal,
            host,
            selection,
            policy_loader,
            restrictions=lambda: answers.restrictions,
        )
        keys.check(args.model_policy)
        _check_locked_tools(answers.restrictions, keys.baseline)
        _check_openenv(run, terminal, selection, keys.baseline)

        cap_warning_shown = False

        def summary() -> str:
            nonlocal cap_warning_shown
            if (
                args.max_turns is not None
                and not cap_warning_shown
                and ignores_turn_cap(answers.agent_cli)
            ):
                terminal.warn(
                    "--max-turns is unavailable for Codex. Its sessions will run without a turn cap."
                )
                cap_warning_shown = True
            lines = summary_lines(
                selection,
                answers,
                keys.baseline,
                defaults,
                owner_dialog=terminal.interactive
                and not args.no_progress
                and not args.no_interaction,
            )
            return "\n" + summary_text(lines)

        def rerun() -> str:
            command = rerun_command(
                prog,
                argv,
                option_dests=option_dests,
                selection=selection,
                answers=answers,
                indent="  ",
            )
            return f"\n{RERUN_HEADING}\n{command}\n"

        if terminal.interactive:
            baseline = keys.baseline
            context = QuestionContext(
                terminal,
                defaults,
                policy_loader,
                demo=args.demo_project,
                which=which,
                baseline_model=None if baseline is None else baseline.model_text,
                baseline_pair=None if baseline is None else baseline.pair,
                offered=lambda: run(_available_models),
                policy_dir=policy_dir,
                baseline_tools=() if baseline is None else baseline.tools,
                catalog=catalog if catalog is not None else _catalog_reader(args, run),
            )
            _ask_until_started(
                answers, context, given=given, keys=keys, summary=summary, rerun=rerun
            )
        else:
            terminal.say(summary())
        answers.apply(args)
        if report is not None:
            # Nothing they read changes after the last say, so the closures
            # give the texts as the terminal last showed them.
            baseline = keys.baseline
            report(
                StartReport(
                    project_name=selection.project.name,
                    task_name=selection.task.name,
                    baseline_rc_id=None if baseline is None else baseline.rc_id,
                    baseline_name=None if baseline is None else baseline.name,
                    summary=summary(),
                    rerun=rerun() if terminal.interactive else None,
                )
            )
        return args
    except OnboardingError as error:
        if terminal.interactive:
            terminal.block(error.title, error.body)
        raise
    except KeyboardInterrupt:
        # A Ctrl-C during a Kiln read: since Python 3.11, `asyncio.run`
        # cancels the read and re-raises KeyboardInterrupt here.
        raise OnboardingStopped(130) from None


def _ask_until_started(
    answers: Answers,
    context: QuestionContext,
    *,
    given: frozenset[str],
    keys: _KeyCheck,
    summary: Callable[[], str],
    rerun: Callable[[], str],
) -> None:
    """Ask every question no flag answered, then show the summary and the
    rerun command, each as of the answers so far, until the user starts the
    run. Change an answer asks one question again; an answer that sets or
    changes the model policy runs the key check again, so its providers are
    covered.

    Esc at "Start tuning?" asks the last question again, and the walk goes
    on from there (`QuestionWalk`). Esc while an answer is changed leaves it
    as it was and shows the summary again."""
    terminal = context.terminal
    walk = QuestionWalk(answers, context, given=given)
    walk.run()
    keys.check_if_changed(answers.model_policy)
    questions = changeable(given)
    menu = (
        START,
        *((CHANGE,) if questions else ()),
        EXIT_ACTION,
    )
    while True:
        shown = terminal.mark()
        terminal.say(summary())
        terminal.say(rerun())
        try:
            action = terminal.act(START_QUESTION, menu, back=walk.steps > 0)
        except GoBack:
            walk.back_into_last()
            keys.check_if_changed(answers.model_policy)
            continue
        if action.kind is ActionKind.START:
            return
        if action.kind is ActionKind.EXIT:
            raise OnboardingStopped(1)
        try:
            name = terminal.pick(
                CHANGE_QUESTION,
                [Option(q.name, q.title, (q.show(answers),)) for q in questions],
                back=True,
            )
            ask_one(name, answers, replace(context, back=True))
        except GoBack:
            terminal.rewind(shown)
            continue
        keys.check_if_changed(answers.model_policy)


def _catalog_reader(args: argparse.Namespace, run: KilnRunner) -> Callable[[], Catalog]:
    """Reuse the same native facts for guided restrictions and the ensuing run."""
    read: list[Catalog] = []

    def catalog() -> Catalog:
        if not read:
            facts = run(read_model_facts)
            args.kiln_model_facts = facts
            read.append(facts)
        return read[0]

    return catalog


def _check_locked_tools(restrictions: Restrictions, baseline: Baseline | None) -> None:
    """`--lock-tool` names tools of the baseline run config. One that it
    does not attach is an error: the lock would refuse every candidate."""
    tools = baseline.tools if baseline is not None else ()
    missing = [tool for tool in restrictions.locked_tools if tool not in tools]
    if missing:
        raise OnboardingError(
            "A locked tool is not on the task's run config",
            (
                f"--lock-tool names {', '.join(missing)}.",
                f"The run config's tools: {', '.join(tools) or 'none'}.",
                "Give each tool id as the run config lists it, or drop the flag.",
            ),
        )


async def _available_models(kiln: KilnApi) -> Any:
    """Kiln's model list, for the Models question's picker."""
    return await kiln.call("GET", AVAILABLE_MODELS_PATH)


def _use_demo(
    args: argparse.Namespace, *, terminal: Terminal, run: KilnRunner, home: Path
) -> None:
    """Make and import a copy of the demo, and point `args` at it: what
    `--demo-project` does, and what `m` does when Kiln has no projects."""
    demo = make_demo(terminal=terminal, run=run, home=home)
    args.project_id = demo.project_id
    args.task_id = demo.task_id
    args.project_path = str(demo.folder)
    args.demo_project = True


def _choose_a_ready_task(
    args: argparse.Namespace,
    *,
    terminal: Terminal,
    run: KilnRunner,
    host: str,
    prog: str,
    home: Path,
) -> Selection:
    """Choose the project and the task until the task is ready to tune,
    then write them into `args`. Until then `args` holds only what was
    given, so a choice made again asks for the same things. `t` at the
    readiness menu goes back to the task picker in the same project."""
    same_project: Selection | None = None
    while True:
        selection = select(
            args,
            terminal=terminal,
            run=run,
            host=host,
            prog=prog,
            same_project=same_project,
        )
        if selection is ActionKind.USE_DEMO:
            _use_demo(args, terminal=terminal, run=run, home=home)
            same_project = None
            continue
        if _check_ready(run, terminal, host, selection) is None:
            args.project_id = selection.project.id
            args.task_id = selection.task.id
            args.project_path = str(selection.project_path)
            return selection
        same_project = selection  # `t`


def _check_kiln(run: KilnRunner, terminal: Terminal, host: str) -> None:
    async def check(kiln: OnboardingKiln) -> Problem | None:
        if problem := await check_kiln(kiln, host):
            return problem
        version = await kiln.desktop_version()
        if version == __version__:
            return None
        recovery = (
            f"Start Kiln Desktop {__version__} or select its address with --kiln-host."
        )
        if version is None:
            return Problem(
                "Could not verify the Kiln Desktop release through MCP",
                (
                    f"The tuner needs a Kiln MCP handshake at {host}{TUNER_REVIEW_MCP_PATH}.",
                    recovery,
                ),
            )
        return Problem(
            "The Kiln Desktop release does not match the tuner",
            (f"The server at {host} reports {version}.", recovery),
        )

    resolve_problem(lambda: run(check), terminal, busy=f"Checking Kiln at {host}…")
    terminal.step("ok", "Kiln", f"{__version__} at {host}")


def _check_ready(
    run: KilnRunner, terminal: Terminal, host: str, selection: Selection
) -> Action | None:
    """The readiness check, through the action menu. `None` once the task
    is ready, or the `t` action: another task is offered only for a task
    the user picked from a list."""
    readiness: Readiness | None = None

    def check() -> Problem | None:
        nonlocal readiness
        readiness = run(
            lambda kiln: readiness_problem(
                kiln,
                host=host,
                project_id=selection.project.id,
                task_id=selection.task.id,
                task_name=selection.task.name,
            )
        )
        return readiness.problem

    extra = (PICK_ANOTHER_TASK,) if selection.task_picked else ()
    action = resolve_problem(
        check, terminal, busy="Checking the task is ready…", extra=extra
    )
    if action is None:
        assert readiness is not None
        terminal.step("ok", "Ready", readiness.step_text)
        for warning in readiness.warnings:
            terminal.warn(warning)
    return action


def _check_openenv(
    run: KilnRunner,
    terminal: Terminal,
    selection: Selection,
    baseline: Baseline | None,
) -> None:
    """The OpenEnv check, through the action menu. A task that uses no
    OpenEnv server shows nothing and asks Kiln nothing; a Kiln with no
    OpenEnv servers shows no step line. Each run of the check reads the
    train inputs again, so a fix made in Kiln counts on `r`."""
    tool_ids = baseline.tools if baseline is not None else ()

    def uses() -> dict[str, ServerUse]:
        return used_servers(tool_ids, selection.project_path, selection.task.id)

    first = uses()
    if not first:
        return
    pending = [first]  # the first run uses this read; each retry reads again
    result = OpenEnvCheck()

    def check() -> Problem | None:
        nonlocal result
        servers = pending.pop() if pending else uses()
        result = run(
            lambda kiln: check_openenv(
                kiln, project_id=selection.project.id, uses=servers
            )
        )
        return result.problem

    resolve_problem(check, terminal, busy="Checking the OpenEnv servers…")
    if result.servers:
        terminal.step("ok", "OpenEnv", result.step_text)


@dataclass
class _KeyCheck:
    """The API-key check, through the action menu, with the policy it last
    covered and the baseline run config it found, for the summary."""

    run: KilnRunner
    terminal: Terminal
    host: str
    selection: Selection
    policy_loader: Callable[[str | None], ModelPolicy | None]
    policy: str | None = None
    baseline: Baseline | None = None
    # The restrictions as of now, and the ones the check last covered: a
    # restriction on providers or on data retention refuses a provider the
    # run calls whatever the policy says (`route_problem`).
    restrictions: Callable[[], Restrictions] = Restrictions
    covered: Restrictions = field(default_factory=Restrictions)

    def check(self, policy_path: str | None) -> None:
        """Each run of the check, the first and every retry, loads the policy
        and works out again what the run needs, so a fix made in Kiln or in
        the policy file counts on `r`."""
        needs: list[Need] = []
        selection = self.selection

        def check() -> Problem | None:
            policy = self.policy_loader(policy_path)

            async def problem(kiln: KilnApi) -> Problem | None:
                nonlocal needs
                needs, self.baseline = await needed_providers(
                    kiln,
                    project_id=selection.project.id,
                    task_id=selection.task.id,
                    project_path=selection.project_path,
                    policy=policy,
                )
                return await key_problem(kiln, host=self.host, needs=needs)

            return self.run(problem) or route_problem(needs, self.restrictions())

        resolve_problem(check, self.terminal, busy="Checking API keys…")
        self.terminal.step("ok", "API keys", keys_passed_text(needs))
        self.policy = policy_path
        self.covered = self.restrictions()

    def check_if_changed(self, policy_path: str | None) -> None:
        """The check again, when the policy isn't the one it last covered."""
        if policy_path != self.policy or self.restrictions() != self.covered:
            self.check(policy_path)

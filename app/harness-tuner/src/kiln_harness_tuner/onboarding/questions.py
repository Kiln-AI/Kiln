"""The questions a guided start asks once the checks pass: what to improve,
the guidance, the agent CLI and its model, the budget, the time limit, and
the advanced options. A question whose flag is on the command line is never
asked: the flag is the answer.

Each answer is held in `Answers`, under the dest of the flag it stands for,
so the run reads it from the parsed flags as if it had been typed. The value
parsers are shared with `cli.py`, so a typed answer and a flag accept the
same values.
"""

from __future__ import annotations

import argparse
import math
import re
import shlex
import shutil
from collections.abc import Callable, Collection
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any, TypeVar

from kiln_harness_tuner.dispatch.agent_cli import (
    CLAUDE_EFFORTS,
    CODEX_EFFORT_KEY,
    AgentCli,
    parse_agent_cli,
)
from kiln_harness_tuner.model_catalog import Catalog
from kiln_harness_tuner.model_policy import ModelPolicy, resolve_models
from kiln_harness_tuner.onboarding.agent_models import (
    AGENT_MODELS,
    CODEX_MODELS_URL,
    AgentModel,
)
from kiln_harness_tuner.onboarding.demo import DEMO_GUIDANCE
from kiln_harness_tuner.onboarding.errors import GoBack
from kiln_harness_tuner.onboarding.models import (
    ANY,
    ANY_COST_WARNING,
    BASELINE_UNMARKED,
    FILE,
    KEEP,
    PICK,
    PICK_LIMIT,
    Pair,
    offered_models,
    pick_options,
    picked_pairs,
    write_picked_policy,
)
from kiln_harness_tuner.onboarding.restrictions import (
    ask_restrictions,
    restrictions_text,
)
from kiln_harness_tuner.onboarding.terminal import (
    ENTER,
    Action,
    ActionKind,
    Option,
    Problem,
    Terminal,
    plural,
    resolve_problem,
)
from kiln_harness_tuner.paths import StatePaths, state_home
from kiln_harness_tuner.restrictions import Restrictions

T = TypeVar("T")

# ---- the value parsers ----

NO_CAP = "none"
BUDGET_ERROR = "Enter an amount in USD, like 50, or none"
DURATION_ERROR = "Enter a time like 90m or 12h"
# The shortest time limit, for the question and for `--timeout-mins`. Setup
# runs before the first wave and takes a few minutes. A shorter limit passes
# during setup, and the run gets only the wrap-up wave.
MIN_TIME_LIMIT_MINS = 10
TIME_LIMIT_ERROR = (
    f"Enter at least {MIN_TIME_LIMIT_MINS} minutes: setup alone takes a few"
)
FRACTION_ERROR = "Enter a fraction above 0 and at most 1, like 0.1 for 10%"
COUNT_ERROR = "Enter a whole number, 0 or more"
MODEL_ERROR = "Enter one model name, with no spaces"

_DURATION = re.compile(r"(\d+(?:\.\d*)?|\.\d+)\s*([mh]?)")
_COUNT = re.compile(r"[0-9]+")


def _finite(text: str, error: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ValueError(error) from None
    if not math.isfinite(value):
        raise ValueError(error)
    return value


def parse_budget(text: str) -> float | None:
    """An amount of USD above 0, with an optional leading `$`, or `none`
    (any case) for no cap."""
    answer = text.strip()
    if answer.lower() == NO_CAP:
        return None
    value = _finite(answer.removeprefix("$"), BUDGET_ERROR)
    if value <= 0:
        raise ValueError(BUDGET_ERROR)
    return value


def parse_duration(text: str) -> int:
    """Minutes (`90`), or a number with `m` or `h` (`90m`, `12h`, `1.5h`), as
    whole minutes, rounded to the nearest: the flag takes whole minutes. At
    least `MIN_TIME_LIMIT_MINS`."""
    match = _DURATION.fullmatch(text.strip().lower())
    if match is None:
        raise ValueError(DURATION_ERROR)
    number, unit = match.groups()
    minutes = float(number) * (60 if unit == "h" else 1)
    if not math.isfinite(minutes) or minutes < 1:
        raise ValueError(DURATION_ERROR)
    return check_time_limit(math.floor(minutes + 0.5))


def check_time_limit(minutes: int) -> int:
    """`minutes`, if it is at least `MIN_TIME_LIMIT_MINS`. The time question
    and `--timeout-mins` both use this check."""
    if minutes < MIN_TIME_LIMIT_MINS:
        raise ValueError(TIME_LIMIT_ERROR)
    return minutes


def parse_fraction(text: str) -> float:
    """A share above 0 and at most 1 (`0.1` is 10%)."""
    value = _finite(text.strip(), FRACTION_ERROR)
    if not 0.0 < value <= 1.0:
        raise ValueError(FRACTION_ERROR)
    return value


def parse_count(text: str) -> int:
    """A whole number, 0 or more."""
    answer = text.strip()
    if _COUNT.fullmatch(answer) is None:
        raise ValueError(COUNT_ERROR)
    return int(answer)


def _refusal(parse: Callable[[str], object]) -> Callable[[str], str | None]:
    """A text question's validate callback: `parse`'s message, or `None`."""

    def validate(text: str) -> str | None:
        try:
            parse(text)
        except ValueError as exc:
            return str(exc)
        return None

    return validate


def _optional(parse: Callable[[str], T]) -> Callable[[str], T | None]:
    """`parse`, where an empty answer means not set."""
    return lambda text: parse(text) if text.strip() else None


# ---- how answers read ----


def number_text(value: float) -> str:
    """A number as it would be typed: `50` or `12.5`, never `50.0`."""
    return (
        str(int(value)) if isinstance(value, int) or value.is_integer() else repr(value)
    )


def budget_text(budget: float | None) -> str:
    return "no cap" if budget is None else f"${budget:,.2f}"


def budget_default(budget: float | None) -> str:
    """The budget as the question pre-fills it, and as the flag takes it."""
    return NO_CAP if budget is None else number_text(budget)


def duration_text(minutes: int) -> str:
    if minutes % 60 == 0:
        return plural(minutes // 60, "hour")
    return plural(minutes, "minute")


def limits_time_text(minutes: int) -> str:
    """The time limit on the summary's Limits line: `about 12 hours`. The
    limit is approximate (`TIME_HINT`)."""
    return f"about {duration_text(minutes)}"


def duration_default(minutes: int) -> str:
    """The time limit as the question pre-fills it: `12h`, or `90m`."""
    return f"{minutes // 60}h" if minutes % 60 == 0 else f"{minutes}m"


def percent_text(fraction: float) -> str:
    return f"{fraction * 100:g}%"


def guidance_text(guidance: str) -> str:
    return f'"{guidance}"' if guidance else "none"


# ---- the answers ----


@dataclass
class Answers:
    """Every option the start can ask about, each under its flag's dest."""

    objective: str
    guidance: str
    agent_cli: str  # the whole command, e.g. "claude -p --model sonnet"
    budget_usd: float | None
    timeout_mins: int
    model_policy: str | None
    models: str | None  # `--models`; None = the objective's default
    min_effect: float | None
    max_concurrent_evals: int
    max_concurrent_agents: int
    noise_check: int
    # The restrictions (`kiln_harness_tuner.restrictions`). Each has a
    # default, so an `Answers` made without them states none.
    # `no_restrictions`: the owner said there are none (`--no-restrictions`).
    no_restrictions: bool = False
    providers: list[str] | None = None
    model_weights: str | None = None
    exclude_model_families: list[str] | None = None
    zero_data_retention: bool = False
    lock_tool: list[str] | None = None
    use_train_labels_for_open_questions: bool = False
    allow_new_python_tools: bool = False

    @classmethod
    def from_args(cls, args: argparse.Namespace) -> Answers:
        return cls(
            **{
                field.name: getattr(args, field.name)
                for field in fields(cls)
                if hasattr(args, field.name)
            }
        )

    @property
    def restrictions(self) -> Restrictions:
        return Restrictions.from_args(self)

    def apply(self, args: argparse.Namespace) -> None:
        """Write every answer into `args`, where the run reads its flags."""
        for field in fields(self):
            setattr(args, field.name, getattr(self, field.name))


OBJECTIVES = {
    "quality": ("Quality", "higher eval scores"),
    "speed": ("Speed", "lower latency per request, without losing quality"),
    "cost": ("Cost", "lower cost per request, without losing quality"),
}


def objective_text(objective: str) -> str:
    return OBJECTIVES.get(objective, (objective, ""))[0]


def models_text(answers: Answers, baseline_model: str | None = None) -> str:
    """Which models the task may use, as the step line and the summary
    read it. `baseline_model` names the baseline's model for `keep`."""
    path = answers.model_policy
    if path:
        picked = picked_pairs(path)
        if picked is not None:
            return f"{plural(len(picked), 'model')} picked: " + ", ".join(
                model for _provider, model in picked
            )
        return f"policy {path}"
    if resolve_models(answers.models, answers.objective) == ANY:
        return "any model Kiln offers"
    if baseline_model:
        return f"keep the task's model ({baseline_model})"
    return "keep the task's model"


# ---- the agent CLIs ----


@dataclass(frozen=True)
class AgentKind:
    """An agent CLI the tuner can run, as the questions offer it."""

    kind: str  # its executable, and `AgentCli.kind`
    name: str
    mode: str  # what puts it in its one-shot mode
    model_option: str
    default_model: str  # "" = the CLI's own default
    model_hint: str
    # The thinking levels the picker lists. Empty: the level is typed.
    efforts: tuple[str, ...] = ()
    other_effort: bool = False  # Other… types a level the list doesn't have
    default_effort: str = "high"  # the dispatcher's `DEFAULT_EFFORT`

    @property
    def command(self) -> str:
        return f"{self.kind} {self.mode}"


# In the order the picker lists them. Only cli.py may name the dispatchers
# (tests/test_dispatch_boundary.py), so their facts are restated here, and a
# test holds the two equal: Claude Code's default model is the dispatcher's
# `AGENT_MODEL`, and `default_effort` its `DEFAULT_EFFORT`.
# The thinking levels every listed Codex model takes. Codex also takes
# `none`, `minimal` and, on some models, `ultra`, which Other can type.
_CODEX_LEVELS = ("low", "medium", "high", "xhigh", "max")

# The first model question a CLI asks says what the model is for: the
# picker's hint (`_model_hint`), or the typed name's hint for a CLI with no
# list. A hint says what a blank answer does only where it is the CLI's own
# default, and never names the value in the field. A blank Claude Code model
# is the dispatcher's pinned `AGENT_MODEL`, not Claude Code's own default,
# so its hint says nothing about a blank.
_MODEL_QUESTION = (
    "Which model will be used to plan and implement tuning experiments."
    " We suggest frontier quality"
)
_MODEL_INTROS = {
    "claude": f"{_MODEL_QUESTION} (Opus, Fable, etc).",
    "codex": f"{_MODEL_QUESTION} (Astra, Terra, etc).",
}
_CLAUDE_MODEL_HINT = (
    "An alias, such as sonnet, or a full model name, such as claude-opus-5-5."
)
_CODEX_MODEL_HINT = (
    "Blank uses Codex's default model. For example gpt-6.1-sol. The models:"
    f" {CODEX_MODELS_URL}"
)
_OPENCODE_MODEL_HINT = (
    f"{_MODEL_QUESTION} (Fable, Opus, Astra, etc). Models are PROVIDER/MODEL, for"
    " example zai-coding-plan/glm-5.3-flash. `opencode models` lists them."
    " Blank uses OpenCode's default model."
)
AGENT_KINDS = (
    AgentKind(
        "claude",
        "Claude Code",
        "-p",
        "--model",
        "opus",
        _CLAUDE_MODEL_HINT,
        efforts=CLAUDE_EFFORTS,
    ),
    AgentKind(
        "codex",
        "Codex",
        "exec",
        "-m",
        "",
        _CODEX_MODEL_HINT,
        efforts=_CODEX_LEVELS,
        other_effort=True,
    ),
    AgentKind("opencode", "OpenCode", "run", "-m", "", _OPENCODE_MODEL_HINT),
)
_KINDS = {agent.kind: agent for agent in AGENT_KINDS}


def installed_agent_clis(
    which: Callable[[str], str | None] = shutil.which,
) -> tuple[str, ...]:
    """The agent CLIs on PATH, in the picker's order."""
    return tuple(agent.kind for agent in AGENT_KINDS if which(agent.kind) is not None)


def agent_command(kind: str, model: str, effort: str = "") -> str:
    """The `--agent-cli` command for `kind` with `model` and `effort`. Each
    is left out when it is the CLI's default, so the command reads as it
    would be typed. Codex takes its effort as a config key."""
    agent = _KINDS[kind]
    tokens = [agent.kind, agent.mode]
    if model and model != agent.default_model:
        tokens += [agent.model_option, model]
    if effort and effort != agent.default_effort:
        if kind == "codex":
            tokens += ["-c", f"{CODEX_EFFORT_KEY}={effort}"]
        else:
            tokens += [EFFORT_OPTIONS[kind], effort]
    return shlex.join(tokens)


# The `--agent-cli` option that names the effort, for the CLIs that have one.
EFFORT_OPTIONS = {"claude": "--effort", "opencode": "--variant"}


def _parsed(command: str) -> AgentCli | None:
    try:
        return parse_agent_cli(command)
    except ValueError:
        return None  # the run's own start-up refuses it, with its message


def agents_text(command: str) -> str:
    """`Claude Code (claude -p) · opus`: the CLI, the command without its
    model, and the model."""
    parsed = _parsed(command)
    if parsed is None:
        return command
    agent = _KINDS[parsed.kind]
    base = shlex.join([parsed.bin, agent.mode, *parsed.options])
    model = parsed.model or agent.default_model or "default model"
    effort = f" · effort {parsed.effort}" if parsed.effort else ""
    return f"{agent.name} ({base}) · {model}{effort}"


def limits_budget_text(budget: float | None) -> str:
    """The budget on the summary's Limits line: `$50.00 on the task's model
    calls`. The agents are never in the budget."""
    text = budget_text(budget)
    return text if budget is None else f"{text} on the task's model calls"


def _model_refusal(text: str) -> str | None:
    """A model name is one word. `agent_command` quotes it, so a space would
    reach the CLI inside the name rather than split it."""
    return MODEL_ERROR if any(c.isspace() for c in text.strip()) else None


def _no_agent_cli() -> Problem:
    names = [f"{agent.name} ({agent.kind})" for agent in AGENT_KINDS]
    return Problem(
        "No agent CLI is installed",
        (
            "The tuner's agents run through an agent CLI, signed in with its own"
            " account:",
            f"{', '.join(names[:-1])} or {names[-1]}.",
            "docs/install.md section 4 has the install and sign-in steps for each.",
        ),
        retry_label="Check again (I've installed one)",
    )


# ---- the questions ----


@dataclass(frozen=True)
class QuestionContext:
    terminal: Terminal
    defaults: Answers  # the parser's defaults, which Advanced compares with
    # cli's `load_model_policy`. It raises an error whose message says what
    # is wrong with the file (cli's ConfigRenderError, a RuntimeError).
    policy_loader: Callable[[str | None], ModelPolicy | None]
    demo: bool = False
    # The Models question's facts: the baseline's model as the user reads it
    # and as its (provider, model) pair, the `GET /api/available_models`
    # payload (read when the user picks models), and where a pick is saved.
    baseline_model: str | None = None
    baseline_pair: Pair | None = None
    offered: Callable[[], Any] | None = None
    policy_dir: Path | None = None
    # The Restrictions question's facts: the tool ids the baseline's run
    # config lists, and the model catalogue (read when the user sets
    # restrictions). The baseline's provider is `baseline_pair`'s.
    baseline_tools: tuple[str, ...] = ()
    catalog: Callable[[], Catalog] | None = None
    which: Callable[[str], str | None] = shutil.which
    # Esc goes back: there is a question before this one.
    back: bool = False


@dataclass(frozen=True)
class Question:
    name: str
    title: str  # how Change an answer lists it
    dests: frozenset[str]  # the flags that answer it
    advanced: bool
    # Asks, and sets the answer. A core question also prints its step line;
    # the advanced ones share one, the Advanced line.
    ask: Callable[[Answers, QuestionContext], None]
    show: Callable[[Answers], str]  # the answer as it reads


PYTHON_DISCLOSURE = (
    "This run may write, run and save Python task tools. They run as your local account "
    "and can access files, credentials and the network. Saved tools remain executable in Kiln."
)


def ask_new_python(answers: Answers, ctx: QuestionContext) -> None:
    options: list[Option[str]] = [
        Option("off", "Use existing tools only"),
        Option("on", "Allow new Python tools"),
    ]
    choice = ctx.terminal.pick(
        "Allow new Python task tools for this run?",
        options,
        hint=PYTHON_DISCLOSURE,
        default="on" if answers.allow_new_python_tools else "off",
        back=ctx.back,
    )
    answers.allow_new_python_tools = choice == "on"


def _ask_objective(answers: Answers, ctx: QuestionContext) -> None:
    options = [
        Option(objective, f"{name}: {what}")
        for objective, (name, what) in OBJECTIVES.items()
    ]
    answers.objective = ctx.terminal.pick(
        "What should the tuner improve?",
        options,
        hint="One objective per run. Speed and cost only promote a change that"
        " keeps quality equal or better.",
        default=answers.objective,
        back=ctx.back,
    )
    ctx.terminal.step("ok", "Improve", objective_text(answers.objective))


def other_models(answers: Answers, baseline_pair: Pair | None = None) -> bool:
    """Whether the Models answer lets the tuner move the task to another
    model: any model, a policy file, or a pick with a model other than the
    baseline's (`baseline_pair`)."""
    if answers.model_policy:
        picked = picked_pairs(answers.model_policy)
        if picked is not None and baseline_pair is not None:
            return any(pair != baseline_pair for pair in picked)
        return True
    return resolve_models(answers.models, answers.objective) == ANY


def guidance_hint(other_models: bool) -> str:
    """The guidance question's hint. Its model example follows the Models
    answer: how to try other models when they are allowed, else what to do
    with the task's own model. One example on each line (the start-up screen
    keeps the hint's lines)."""
    if other_models:
        models = (
            ' · Models: "Try DeepSeek first. Move on to the more expensive models'
            ' only if it gets stuck."'
        )
    else:
        models = ' · The model: "Raise the thinking level only for the hard cases."'
    return "\n".join(
        (
            "These instructions guide the tuner when it plans new experiments."
            " Some examples:",
            " · Where to focus: \"Start with the Correctness eval. It's our biggest"
            ' quality gap."',
            ' · Trade-offs: "Between options of equal quality, prefer the cheaper'
            ' one."',
            ' · Ideas to try: "Try a skill with worked examples for the edge cases."',
            models,
            ' · What not to touch: "Don\'t change the temperature."',
            ' · Directives: "Keep every answer under 100 words."',
            "Mix any of these, or write your own: the list is not complete."
            " Optional. Blank means no guidance.",
        )
    )


GUIDANCE_HINT = guidance_hint(other_models=False)


def _ask_guidance(answers: Answers, ctx: QuestionContext) -> None:
    answer = ctx.terminal.text(
        "Guidance for the tuner's planner (optional)",
        default=answers.guidance,
        hint=guidance_hint(other_models(answers, ctx.baseline_pair)),
        back=ctx.back,
    )
    answers.guidance = answer.strip()
    ctx.terminal.step("ok", "Guidance", guidance_text(answers.guidance))


def _ask_agents(answers: Answers, ctx: QuestionContext) -> None:
    """The agent CLI, then its model, then its thinking level: together they
    make `--agent-cli`. Esc at the model goes back to the CLI, and Esc at the
    level goes back to the model, each pre-filled with its answer."""
    current = _parsed(answers.agent_cli)
    kind = current.kind if current else None
    model = effort = ""
    # A CLI chosen again after Esc keeps the model and level picked for it.
    # "" can't tell this apart: it is a model, Codex's own default.
    chosen_once = False
    stage = "cli"
    while True:
        if stage == "cli":
            chosen, note, asked = _choose_agent_cli(ctx, kind)
            agent = _KINDS[chosen]
            if chosen != kind or not chosen_once:
                model, effort = agent.default_model, agent.default_effort
                if current is not None and current.kind == chosen:
                    # Asked again: the model and the level it has.
                    model = current.model or model
                    effort = current.effort or effort
            kind, chosen_once = chosen, True
            stage = "model"
        elif stage == "model":
            try:
                model = _ask_model(agent, model, replace(ctx, back=asked or ctx.back))
            except GoBack:
                if not asked:
                    raise  # no CLI question: back to the question before
                stage = "cli"
                continue
            stage = "effort"
        else:
            try:
                effort = _ask_effort(agent, effort, replace(ctx, back=True))
            except GoBack:
                stage = "model"
                continue
            break
    answers.agent_cli = agent_command(agent.kind, model, effort)
    # One Agents line, after the model: the spec's only-one note (FS §8)
    # follows the model, which FS §10.1 adds to the same line.
    text = agents_text(answers.agent_cli)
    ctx.terminal.step("ok", "Agents", f"{text} · {note}" if note else text)


MODEL_QUESTION = "Model for the agents"
MODEL_NAME_QUESTION = "Model name for the agents"
# The value of the picker's last row, which asks for a typed name. A model
# name has no spaces (`_model_refusal`), so no model has this value.
_OTHER_MODEL = " other"


def _model_hint(agent: AgentKind) -> str:
    """The picker's hint: what the model is for, Other, and where to read
    about the models."""
    intro = _MODEL_INTROS[agent.kind]
    if agent.kind == "codex":
        return (
            f"{intro} Other to type a model name. All of Codex's models:"
            f" {CODEX_MODELS_URL}"
        )
    return f"{intro} Other to type a model name: an alias or a full name."


def _model_options(
    agent: AgentKind, models: tuple[AgentModel, ...]
) -> list[Option[str]]:
    """The Default row of a CLI with no default of the tuner's own, each
    listed model, and Other."""
    options: list[Option[str]] = []
    if not agent.default_model:
        own = f"{agent.name}'s own default model. Its config.toml is not read."
        options.append(Option("", "Default", description=own))
    options += [Option(m.name, m.name, description=m.description) for m in models]
    options.append(Option(_OTHER_MODEL, "Other…", description="Type a model name."))
    return options


def _ask_model(agent: AgentKind, model: str, ctx: QuestionContext) -> str:
    """The model for the agents: picked from the CLI's list, or typed when
    the CLI has no list (OpenCode) or Other is picked. Esc at the typed name
    after Other goes back to the list."""
    models = AGENT_MODELS.get(agent.kind, ())
    while True:
        if models:
            options = _model_options(agent, models)
            values = {option.value for option in options}
            picked = ctx.terminal.pick(
                MODEL_QUESTION,
                options,
                hint=_model_hint(agent),
                default=model if model in values else _OTHER_MODEL,
                back=ctx.back,
            )
            if picked != _OTHER_MODEL:
                return picked
        try:
            answer = ctx.terminal.text(
                MODEL_NAME_QUESTION if models else MODEL_QUESTION,
                default=model,
                hint=agent.model_hint,
                validate=_model_refusal,
                back=bool(models) or ctx.back,
            )
        except GoBack:
            if models:
                continue
            raise
        return answer.strip()


EFFORT_QUESTION = "Thinking level for the agents"
EFFORT_NAME_QUESTION = "Thinking level name for the agents"
EFFORT_ERROR = "Enter one level name, with no spaces"
_LEVEL_TEXT = {
    "low": "The least reasoning: the fastest and cheapest.",
    "medium": "Less reasoning than the tuner's default.",
    "high": "The tuner's default.",
    "xhigh": "More reasoning: slower, and more tokens.",
    "max": "The most reasoning: the slowest, and the most tokens.",
}


# A blank level is refused, so the typed level's hint says nothing about a
# blank. Like every hint, it never names the value in the field.
def _effort_refusal(text: str) -> str | None:
    words = text.split()
    return None if len(words) == 1 else EFFORT_ERROR


def _ask_effort(agent: AgentKind, effort: str, ctx: QuestionContext) -> str:
    """How much the agents reason: picked from the CLI's levels, or typed
    for OpenCode, whose variants depend on the model, or after Other. Esc at
    the typed level after Other goes back to the levels."""
    while True:
        if agent.efforts:
            options = [
                Option(level, level, description=_LEVEL_TEXT.get(level))
                for level in agent.efforts
            ]
            hint = "How much each agent reasons before it answers."
            if agent.other_effort:
                options.append(
                    Option(_OTHER_MODEL, "Other…", description="Type a level name.")
                )
                hint += " Some models also take ultra: Other to type it."
            picked = ctx.terminal.pick(
                EFFORT_QUESTION,
                options,
                hint=hint,
                default=effort
                if effort in agent.efforts
                else (_OTHER_MODEL if agent.other_effort else None),
                back=ctx.back,
            )
            if picked != _OTHER_MODEL:
                return picked
        try:
            answer = ctx.terminal.text(
                EFFORT_NAME_QUESTION if agent.efforts else EFFORT_QUESTION,
                default=effort,
                hint=f"{agent.name}'s level is its --variant, whose names depend"
                " on the model, such as high or max. A model ignores a variant it"
                " doesn't have."
                if agent.kind == "opencode"
                else "A level name the model takes.",
                validate=_effort_refusal,
                back=bool(agent.efforts) or ctx.back,
            )
        except GoBack:
            if agent.efforts:
                continue
            raise
        return answer.strip()


def _choose_agent_cli(
    ctx: QuestionContext, current: str | None
) -> tuple[str, str, bool]:
    """The agent CLI, a note for its step line, and whether it was asked.
    One installed CLI is used without a question; none is a problem to fix
    by installing one."""
    installed: tuple[str, ...] = ()

    def check() -> Problem | None:
        nonlocal installed
        installed = installed_agent_clis(ctx.which)
        return None if installed else _no_agent_cli()

    resolve_problem(check, ctx.terminal, busy="Looking for agent CLIs…")
    if len(installed) == 1:
        return installed[0], "the only agent CLI installed", False
    options = [
        Option(
            agent.kind,
            f"{agent.name}: {agent.command}",
            disabled=None if agent.kind in installed else "not installed",
        )
        for agent in AGENT_KINDS
    ]
    kind = ctx.terminal.pick(
        "Which agent CLI should run the tuner's agents?",
        options,
        hint="The tuner's own agents (planner, builders, reviewers) run through"
        " this CLI and are billed to its account, not to your Kiln provider keys.",
        default=current if current in installed else None,
        back=ctx.back,
    )
    return kind, "", True


# The agents run on the agent CLI's own account, so the budget never counts
# them, whichever CLI it is (`orchestrator.SpendMeter`).
BUDGET_HINT = (
    "The most this run may spend on the task's model calls, in USD. The"
    " tuner's agents run on your agent CLI's account and are not counted."
    " No wave starts past it. Type none for no cap."
)


def _ask_budget(answers: Answers, ctx: QuestionContext) -> None:
    answer = ctx.terminal.text(
        "Budget for this run",
        default=budget_default(answers.budget_usd),
        hint=BUDGET_HINT,
        validate=_refusal(parse_budget),
        back=ctx.back,
    )
    answers.budget_usd = parse_budget(answer)
    ctx.terminal.step("ok", "Budget", budget_text(answers.budget_usd))


# The limit is approximate: no new wave starts after it, the wave in flight
# finishes, then a wrap-up wave runs (`orchestrator._run_loop`).
TIME_HINT = (
    f"At least {MIN_TIME_LIMIT_MINS}m. The limit is approximate: no new wave"
    " starts after it, but the wave in flight and one wrap-up wave finish, so"
    " the run can end later."
)


def _ask_time(answers: Answers, ctx: QuestionContext) -> None:
    answer = ctx.terminal.text(
        "Time limit (1h, 24h, 45m)",
        default=duration_default(answers.timeout_mins),
        hint=TIME_HINT,
        validate=_refusal(parse_duration),
        back=ctx.back,
    )
    answers.timeout_mins = parse_duration(answer)
    ctx.terminal.step("ok", "Time", duration_text(answers.timeout_mins))


# The last sentence says what a blank answer does, whatever the field holds.
# With no minimum, the pre-run check never refuses for it
# (`detectability.assess`).
MIN_EFFECT_HINT = (
    "Under Quality, the run stops before the waves when no eval can show this"
    " change on val."
    " Optional. Blank means no minimum, and the run does not stop for it."
)


MODELS_QUESTION = "Which models may the tuner use?"
PICK_QUESTION = "Pick the models the tuner may use"
POLICY_QUESTION = "Model policy file"
# What a model swap is for, by objective: the tuner's goal.
SWAP_GOALS = {"quality": "the eval scores", "speed": "the latency", "cost": "the cost"}


def swap_note(objective: str) -> str:
    """When the tuner moves the task to another model, and where the user
    steers it: the next question, the guidance."""
    goal = SWAP_GOALS.get(objective, "the objective")
    return (
        f"The tuner tries another model when it judges that it can help {goal},"
        " and keeps it only if it wins. The next question, the guidance, can say"
        " how to try them."
    )


def pick_models_hint(objective: str) -> str:
    return "\n".join(
        (
            "↑↓ move · type to filter · Tab next provider · Space mark · Enter done",
            "The task's own model starts marked. Each marked model gets one short"
            " test call at start-up.",
            swap_note(objective),
        )
    )


RECOMMENDED = " (recommended)"


def models_hint(objective: str) -> str:
    """The Models question's hint: the objective's default, which its row
    marks as recommended, and why."""
    name = objective_text(objective)
    if resolve_models(None, objective) == KEEP:
        return (
            f"Recommended for {name}: keep the task's model, and the tuner spends"
            " the run on the harness around it. Which other model it tries is its"
            " own judgment, so to try others, pick a few strong ones and say in"
            " the guidance how to try them."
        )
    return (
        f"Recommended for {name}: any model Kiln offers. Another model is the"
        f" first lever for {name.lower()}, and a change wins only if quality"
        " holds."
    )


def _models_choice(answers: Answers) -> str:
    if answers.model_policy:
        return PICK if picked_pairs(answers.model_policy) is not None else FILE
    return resolve_models(answers.models, answers.objective)


def _models_choices(answers: Answers, ctx: QuestionContext) -> list[Option[str]]:
    """The four answers. The objective's default is marked recommended."""
    default = resolve_models(None, answers.objective)

    def label(value: str, text: str) -> str:
        return text + RECOMMENDED if value == default else text

    return [
        Option(
            KEEP,
            label(KEEP, "Keep the task's model"),
            (ctx.baseline_model or "",),
            description="The tuner may still change its thinking level,"
            " temperature and top_p. Code refuses every other model.",
        ),
        Option(
            ANY,
            label(ANY, "Any model Kiln offers"),
            ("on the providers that have a key",),
            description=f"{ANY_COST_WARNING} {swap_note(answers.objective)}",
        ),
        Option(
            PICK,
            "Pick models…",
            (f"up to {PICK_LIMIT}",),
            description="Mark the models it may use, from the providers that"
            " have a key. Code refuses every other model.",
        ),
        Option(
            FILE,
            "Use a policy file…",
            ("examples/model-policy.json",),
            description="A JSON file of allowed and denied (provider, model) pairs.",
        ),
    ]


def _ask_models(answers: Answers, ctx: QuestionContext) -> None:
    """Keep, any, picked models or a policy file. Esc in the picker or at
    the file asks this question again."""
    while True:
        choice = ctx.terminal.pick(
            MODELS_QUESTION,
            _models_choices(answers, ctx),
            hint=models_hint(answers.objective),
            default=_models_choice(answers),
            back=ctx.back,
        )
        try:
            if choice == PICK:
                _ask_picked(answers, ctx)
            elif choice == FILE:
                _ask_policy_file(answers, ctx)
            else:
                answers.models, answers.model_policy = choice, None
        except GoBack:
            continue
        break
    ctx.terminal.step("ok", "Models", models_text(answers, ctx.baseline_model))


def _ask_restrictions(answers: Answers, ctx: QuestionContext) -> None:
    """The restrictions: none, or the kinds that apply and each one's
    answer (`onboarding.restrictions`)."""
    base = ctx.baseline_pair
    stated = ask_restrictions(
        ctx.terminal,
        answers.restrictions,
        offered=ctx.offered,
        catalog=ctx.catalog,
        baseline_provider=base[0] if base is not None else None,
        baseline_tools=ctx.baseline_tools,
        back=ctx.back,
    )
    stated.apply(answers)
    answers.no_restrictions = not stated
    ctx.terminal.step("ok", "Restrictions", restrictions_text(stated))


def _ask_picked(answers: Answers, ctx: QuestionContext) -> None:
    with ctx.terminal.busy("Reading the models Kiln offers…"):
        offered = offered_models(ctx.offered() if ctx.offered is not None else [])
    if not offered:
        ctx.terminal.warn(
            "Kiln offers no models: add a provider key in Kiln's settings."
        )
        raise GoBack()
    # The task's own model starts marked. Unmarking it is allowed (to make
    # every experiment move to a marked model), with a warning while it is.
    base = ctx.baseline_pair
    default = picked_pairs(answers.model_policy)
    if default is None:
        default = [base] if base is not None else []
    pairs = ctx.terminal.pick_many(
        PICK_QUESTION,
        pick_options(offered, baseline=base),
        hint=pick_models_hint(answers.objective),
        default=default,
        warn_unmarked={base: BASELINE_UNMARKED} if base is not None else None,
        limit=PICK_LIMIT,
        back=True,
    )
    folder = ctx.policy_dir if ctx.policy_dir is not None else policies_folder()
    answers.model_policy = str(write_picked_policy(folder, pairs))
    answers.models = None


def _ask_policy_file(answers: Answers, ctx: QuestionContext) -> None:
    def refusal(text: str) -> str | None:
        path = text.strip()
        if not path:
            return "Give the file's path, or press Esc to choose again."
        try:
            ctx.policy_loader(path)
        except (RuntimeError, ValueError) as exc:
            return str(exc)
        return None

    current = answers.model_policy
    answer = ctx.terminal.text(
        POLICY_QUESTION,
        default=current if current and picked_pairs(current) is None else "",
        hint="A JSON file of allowed and denied (provider, model) pairs. The"
        " task may use the models it allows. examples/model-policy.json shows"
        " the format.",
        validate=refusal,
        back=True,
    )
    answers.model_policy = answer.strip()
    answers.models = None


def policies_folder() -> Path:
    """Where the picker saves its policy files: the state folder's
    `policies/`."""
    return StatePaths(state_home()).policies


def _ask_min_effect(answers: Answers, ctx: QuestionContext) -> None:
    parse = _optional(parse_fraction)
    answer = ctx.terminal.text(
        "Smallest improvement worth acting on",
        default="" if answers.min_effect is None else number_text(answers.min_effect),
        hint=MIN_EFFECT_HINT,
        validate=_refusal(parse),
        back=ctx.back,
    )
    answers.min_effect = parse(answer)


CONCURRENCY_HINT = "Lower these if your provider rate-limits you."


def _ask_count(
    dest: str, question: str, hint: str
) -> Callable[[Answers, QuestionContext], None]:
    def ask(answers: Answers, ctx: QuestionContext) -> None:
        answer = ctx.terminal.text(
            question,
            default=str(getattr(answers, dest)),
            hint=hint,
            validate=_refusal(parse_count),
            back=ctx.back,
        )
        setattr(answers, dest, parse_count(answer))

    return ask


def _limit_text(count: int) -> str:
    return "no limit" if count == 0 else str(count)


def _noise_text(items: int) -> str:
    return "off" if items == 0 else f"{plural(items, 'item')} per eval"


QUESTIONS: tuple[Question, ...] = (
    Question(
        "objective",
        "What to improve",
        frozenset({"objective"}),
        False,
        _ask_objective,
        lambda a: objective_text(a.objective),
    ),
    Question(
        "models",
        "Models",
        frozenset({"models", "model_policy"}),
        False,
        _ask_models,
        models_text,
    ),
    Question(
        "restrictions",
        "Restrictions",
        frozenset(
            {
                "no_restrictions",
                "providers",
                "model_weights",
                "exclude_model_families",
                "zero_data_retention",
                "lock_tool",
            }
        ),
        False,
        _ask_restrictions,
        lambda a: restrictions_text(a.restrictions),
    ),
    Question(
        "guidance",
        "Guidance",
        frozenset({"guidance"}),
        False,
        _ask_guidance,
        lambda a: guidance_text(a.guidance),
    ),
    Question(
        "agents",
        "Agent CLI and model",
        frozenset({"agent_cli"}),
        False,
        _ask_agents,
        lambda a: agents_text(a.agent_cli),
    ),
    Question(
        "budget",
        "Budget",
        frozenset({"budget_usd"}),
        False,
        _ask_budget,
        lambda a: budget_text(a.budget_usd),
    ),
    Question(
        "time",
        "Time limit",
        frozenset({"timeout_mins"}),
        False,
        _ask_time,
        lambda a: duration_text(a.timeout_mins),
    ),
    Question(
        "min_effect",
        "Minimum effect",
        frozenset({"min_effect"}),
        True,
        _ask_min_effect,
        lambda a: "not set" if a.min_effect is None else percent_text(a.min_effect),
    ),
    Question(
        "max_concurrent_evals",
        "Eval jobs at once",
        frozenset({"max_concurrent_evals"}),
        True,
        _ask_count("max_concurrent_evals", "Eval jobs at once", CONCURRENCY_HINT),
        lambda a: _limit_text(a.max_concurrent_evals),
    ),
    Question(
        "max_concurrent_agents",
        "Agent sessions at once",
        frozenset({"max_concurrent_agents"}),
        True,
        _ask_count("max_concurrent_agents", "Agent sessions at once", CONCURRENCY_HINT),
        lambda a: _limit_text(a.max_concurrent_agents),
    ),
    Question(
        "noise_check",
        "Noise check",
        frozenset({"noise_check"}),
        True,
        _ask_count(
            "noise_check",
            "Noise check: items per eval re-run before wave 1",
            "Measures how often the same config scores differently. Costs extra;"
            " it is estimated first.",
        ),
        lambda a: _noise_text(a.noise_check),
    ),
)
_BY_NAME = {question.name: question for question in QUESTIONS}

# `Enter) Keep these` leads: the values on the menu's own line are kept.
ADVANCED_MENU = (
    Action(ENTER, "Keep these", ActionKind.KEEP),
    Action("c", "Customize", ActionKind.CUSTOMIZE),
)


def _at_once(count: int, noun: str) -> str:
    return f"any number of {noun}s" if count == 0 else plural(count, noun)


def _advanced_parts(answers: Answers) -> dict[str, str]:
    """Each advanced answer as the Advanced lines read it, by dest, in their
    order."""
    effect = answers.min_effect
    noise = answers.noise_check
    return {
        "max_concurrent_evals": _at_once(answers.max_concurrent_evals, "eval"),
        "max_concurrent_agents": _at_once(answers.max_concurrent_agents, "agent"),
        "min_effect": (
            "no minimum effect"
            if effect is None
            else f"minimum effect {percent_text(effect)}"
        ),
        "noise_check": f"noise check on {_noise_text(noise)}"
        if noise
        else "no noise check",
    }


def advanced_values(answers: Answers) -> str:
    """Every advanced value, for the Advanced menu's question:
    `4 evals and 4 agents at once · no minimum effect · no noise check`."""
    parts = _advanced_parts(answers)
    concurrency = (
        f"{parts['max_concurrent_evals']} and {parts['max_concurrent_agents']} at once"
    )
    return " · ".join([concurrency, parts["min_effect"], parts["noise_check"]])


def advanced_changes(answers: Answers, defaults: Answers) -> str:
    """The advanced values that differ from the defaults, for the Advanced
    step and summary line: `2 evals at once · minimum effect 10%`,
    or `defaults`."""
    concurrency = {"max_concurrent_evals", "max_concurrent_agents"}
    changes = [
        f"{text} at once" if dest in concurrency else text
        for dest, text in _advanced_parts(answers).items()
        if getattr(answers, dest) != getattr(defaults, dest)
    ]
    return " · ".join(changes) or "defaults"


def _advanced_step(answers: Answers, ctx: QuestionContext) -> None:
    ctx.terminal.step("ok", "Advanced", advanced_changes(answers, ctx.defaults))


def changeable(given: Collection[str]) -> tuple[Question, ...]:
    """The questions no flag answered, in order: those a guided start asks,
    and Change an answer offers."""
    return tuple(q for q in QUESTIONS if not q.dests & set(given))


class QuestionWalk:
    """The questions a guided start asks, as steps that Esc steps back
    through: every core question no flag answered, then the Advanced menu,
    then, when it is Customize, each advanced question. A step that is asked
    again is pre-filled with its answer. Going back takes away what the
    screen showed since that step began (`Terminal.rewind`)."""

    def __init__(
        self, answers: Answers, ctx: QuestionContext, *, given: Collection[str]
    ):
        self.answers = answers
        self.ctx = ctx
        unanswered = changeable(given)
        if ctx.demo and _BY_NAME["guidance"] in unanswered:
            answers.guidance = DEMO_GUIDANCE
        self.core = [q for q in unanswered if not q.advanced]
        self.advanced = [q for q in unanswered if q.advanced]
        self.marks: list[object] = []  # where the screen was before each step
        self.last = -1  # the step that ended the walk

    @property
    def steps(self) -> int:
        """The core questions and, with advanced questions, the menu and
        each of them."""
        return len(self.core) + (1 + len(self.advanced) if self.advanced else 0)

    def run(self, start: int = 0) -> None:
        """Ask from step `start` to the end. Esc at a step asks the step
        before it again. A step 0 has no step before it, so Esc there is
        not offered, and a GoBack from it asks it again."""
        step = start
        while step < self.steps:
            del self.marks[step:]
            self.marks.append(self.ctx.terminal.mark())
            try:
                done = self._ask(step, replace(self.ctx, back=step > 0))
            except GoBack:
                step = max(step - 1, 0)
                self.ctx.terminal.rewind(self.marks[step])
                continue
            if done:
                break
            step += 1
        else:
            step -= 1  # the walk ran to its end: the last step ended it
        self.last = step

    def back_into_last(self) -> None:
        """Esc after the walk ended: ask its last step again, and walk on."""
        self.ctx.terminal.rewind(self.marks[self.last])
        self.run(self.last)

    def _ask(self, step: int, ctx: QuestionContext) -> bool:
        """Ask one step. True when the walk ends there: Keep these at the
        Advanced menu."""
        answers = self.answers
        if step < len(self.core):
            self.core[step].ask(answers, ctx)
            return False
        if step == len(self.core):
            action = ctx.terminal.act(
                f"Advanced options: {advanced_values(answers)}",
                ADVANCED_MENU,
                back=ctx.back,
            )
            if action.kind is ActionKind.CUSTOMIZE:
                return False
            _advanced_step(answers, ctx)
            return True
        index = step - len(self.core) - 1
        self.advanced[index].ask(answers, ctx)
        if index == len(self.advanced) - 1:
            _advanced_step(answers, ctx)
        return False


def ask_all(
    answers: Answers, ctx: QuestionContext, *, given: Collection[str]
) -> Answers:
    """Ask every question whose flag isn't among the `given` dests, in
    order, then the Advanced menu, setting `answers` as they come. The demo
    pre-fills its own guidance. Esc steps back (`QuestionWalk`)."""
    QuestionWalk(answers, ctx, given=given).run()
    return answers


def ask_one(name: str, answers: Answers, ctx: QuestionContext) -> Answers:
    """Ask the question `name` again, pre-filled with its current answer."""
    question = _BY_NAME[name]
    question.ask(answers, ctx)
    if question.advanced:
        _advanced_step(answers, ctx)
    return answers

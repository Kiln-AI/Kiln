"""What a start shows before the run: the `Ready to start` summary, and the
command that runs the same start again with no questions.

Both read the command line as argparse does, through the parser's own
table of long options (`OptionInfo`, recorded by cli's parser), so the
start knows which flags were given and can drop the ones it sets itself.
"""

from __future__ import annotations

import argparse
import itertools
import shlex
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from kiln_harness_tuner.model_policy import resolve_models
from kiln_harness_tuner.onboarding.choose import Selection
from kiln_harness_tuner.onboarding.keys import Baseline
from kiln_harness_tuner.onboarding.questions import (
    Answers,
    advanced_changes,
    agents_text,
    budget_default,
    guidance_text,
    limits_budget_text,
    limits_time_text,
    models_text,
    number_text,
    objective_text,
)
from kiln_harness_tuner.onboarding.restrictions import limits_text, restrictions_text


@dataclass(frozen=True)
class OptionInfo:
    """What the parser knows of one long option."""

    dest: str
    takes_value: bool
    default: Any = None


# The dests the start fills in, which the rerun command passes itself.
SET_BY_START = frozenset(
    {
        "project_id",
        "task_id",
        "project_path",
        "demo_project",
        "objective",
        "guidance",
        "agent_cli",
        "budget_usd",
        "timeout_mins",
        "model_policy",
        "models",
        "no_restrictions",
        "providers",
        "model_weights",
        "exclude_model_families",
        "zero_data_retention",
        "lock_tool",
        "min_effect",
        "max_concurrent_evals",
        "max_concurrent_agents",
        "noise_check",
        "no_interaction",
        "use_train_labels_for_open_questions",
    }
)

SUMMARY_HEADING = "Ready to start"
LOCAL_PYTHON_NOTICE = (
    "New task tools run as your local account and can access files, credentials and the network. "
    "Saved tools remain executable in Kiln."
)
RERUN_HEADING = "To run this again with the same answers and no questions:"
SUMMARY_LABEL_WIDTH = 12

# The advanced flags the rerun command passes when they aren't the
# defaults, each with how its value is written.
ADVANCED_FLAGS: tuple[tuple[str, str, Callable[[Any], str]], ...] = (
    ("min_effect", "--min-effect", number_text),
    ("max_concurrent_evals", "--max-concurrent-evals", str),
    ("max_concurrent_agents", "--max-concurrent-agents", str),
    ("noise_check", "--noise-check", str),
)


def _long_option(token: str, long_options: Collection[str]) -> str | None:
    """The long option a `--x` or `--x=v` token names, the way argparse's
    `allow_abbrev` reads it: the option it equals, else the one option it
    is a prefix of. `None` when it names none, or several."""
    name = token.split("=", 1)[0]
    if name in long_options:
        return name
    matches = {option for option in long_options if option.startswith(name)}
    return matches.pop() if len(matches) == 1 else None


def _read(
    argv: Sequence[str], option_dests: Mapping[str, OptionInfo]
) -> Iterator[tuple[list[str], OptionInfo | None]]:
    """`argv` in groups: each option with its value, and each other token on
    its own, with the option's `OptionInfo` (`None` for a token that names
    none). An option that takes a value takes the next token, unless it is
    written `--x=v`, as argparse reads it. The scan stops at `--`: the
    parser takes no positional arguments, so nothing can follow it."""
    tokens = iter(argv)
    for token in tokens:
        if token == "--":
            return
        option = _long_option(token, option_dests) if token.startswith("--") else None
        info = option_dests.get(option) if option is not None else None
        group = [token]
        if info is not None and info.takes_value and "=" not in token:
            group += itertools.islice(tokens, 1)
        yield group, info


def given_dests(
    argv: Sequence[str], option_dests: Mapping[str, OptionInfo]
) -> frozenset[str]:
    """The dests of the options on the command line, each given even when
    its value is the default."""
    return frozenset(info.dest for _group, info in _read(argv, option_dests) if info)


def parser_defaults(option_dests: Mapping[str, OptionInfo]) -> Answers:
    """The answers the flags' own defaults give."""
    defaults = {info.dest: info.default for info in option_dests.values()}
    return Answers.from_args(argparse.Namespace(**defaults))


def _baseline_text(baseline: Baseline) -> str:
    text = f'run config "{baseline.name}"'
    if baseline.model:
        text += f": {baseline.model}"
    if baseline.provider:
        text += f" on {baseline.provider}"
    return text


def summary_lines(
    selection: Selection,
    answers: Answers,
    baseline: Baseline | None,
    defaults: Answers,
    *,
    owner_dialog: bool = True,
) -> list[tuple[str, str]]:
    """The summary's rows, as `(label, text)`. "Starts from" is left out
    when the key check found no baseline run config, and "Advanced" names
    only what differs from the `defaults`. "Restrictions" is there when one
    is stated, with "Not checked": what code cannot check for them."""
    project, task = selection.project, selection.task
    lines = [
        ("Task", f"{task.name} ({task.id}) in project {project.name} ({project.id})")
    ]
    if baseline is not None:
        lines.append(("Starts from", _baseline_text(baseline)))
    budget = limits_budget_text(answers.budget_usd)
    limits = f"{budget} · {limits_time_text(answers.timeout_mins)}"
    restrictions = answers.restrictions
    stated = (
        [
            ("Restrictions", restrictions_text(restrictions)),
            ("Not checked", limits_text(restrictions)),
        ]
        if restrictions
        else []
    )
    policy = (
        "Infer unresolved rules from consistent train labels"
        if answers.use_train_labels_for_open_questions
        else "Ask the owner and keep conservative defaults for unanswered questions"
    )
    if not owner_dialog and not answers.use_train_labels_for_open_questions:
        policy = "Use conservative defaults for unanswered questions"
    return [
        *lines,
        ("Improve", objective_text(answers.objective)),
        (
            "Models",
            models_text(answers, baseline.model_text if baseline is not None else None),
        ),
        *stated,
        ("Guidance", guidance_text(answers.guidance)),
        ("Open policy", policy),
        ("Agents", agents_text(answers.agent_cli)),
        ("Limits", limits),
        ("Advanced", advanced_changes(answers, defaults)),
        ("Python tools", LOCAL_PYTHON_NOTICE),
    ]


def summary_text(lines: Sequence[tuple[str, str]]) -> str:
    rows = (f"  {label:<{SUMMARY_LABEL_WIDTH}} {text}" for label, text in lines)
    return "\n".join([SUMMARY_HEADING, *rows])


def _option(flag: str, value: str) -> list[str]:
    """`flag` and its `value` as rerun tokens. A value that starts with `-`
    is joined to its flag with `=`: argparse reads `--guidance -terse` as
    two options, and refuses it."""
    return [f"{flag}={value}"] if value.startswith("-") else [flag, value]


def _restriction_flags(answers: Answers) -> list[str]:
    """The stated restrictions as rerun tokens, each under its own flag, or
    `--no-restrictions` when none is stated."""
    restrictions = answers.restrictions
    if not restrictions:
        return ["--no-restrictions"]
    tokens: list[str] = []
    if restrictions.providers:
        tokens += _option("--providers", ",".join(restrictions.providers))
    if restrictions.model_weights:
        tokens += _option("--model-weights", restrictions.model_weights)
    if restrictions.exclude_families:
        families = ",".join(restrictions.exclude_families)
        tokens += _option("--exclude-model-families", families)
    if restrictions.zero_data_retention:
        tokens.append("--zero-data-retention")
    for tool in restrictions.locked_tools:
        tokens += _option("--lock-tool", tool)
    return tokens


def rerun_command(
    prog: str,
    argv: Sequence[str],
    *,
    option_dests: Mapping[str, OptionInfo],
    selection: Selection,
    answers: Answers,
    indent: str = "",
) -> str:
    """The command that runs this start again with the same answers and no
    questions: every answer as its flag, the flags the start never sets
    kept as typed, and `--no-interaction`. One group of flags per line,
    joined with `\\` and quoted for a POSIX shell. Each line starts with
    `indent`; a value that holds a newline is left as it is, so it still
    pastes as typed."""
    defaults = parser_defaults(option_dests)
    advanced: list[str] = []
    for dest, flag, written in ADVANCED_FLAGS:
        value = getattr(answers, dest)
        if value is not None and value != getattr(defaults, dest):
            advanced += _option(flag, written(value))
    kept = [
        token
        for group, info in _read(argv, option_dests)
        if info is None or info.dest not in SET_BY_START
        for token in group
    ]
    lines = [
        [
            *_option("--project-id", selection.project.id),
            *_option("--task-id", selection.task.id),
        ],
        _option("--project-path", str(selection.project_path)),
        _option("--objective", answers.objective),
        (
            _option("--model-policy", answers.model_policy)
            if answers.model_policy
            else _option("--models", resolve_models(answers.models, answers.objective))
        ),
        _restriction_flags(answers),
        [
            "--use-train-labels-for-open-questions"
            if answers.use_train_labels_for_open_questions
            else "--ask-owner"
        ],
        _option("--guidance", answers.guidance),
        _option("--agent-cli", answers.agent_cli),
        [
            *_option("--budget-usd", budget_default(answers.budget_usd)),
            *_option("--timeout-mins", str(answers.timeout_mins)),
        ],
        advanced,
        kept,
        ["--no-interaction"],
    ]
    quoted = [" ".join(shlex.quote(token) for token in line) for line in lines if line]
    return " \\\n".join(
        [f"{indent}{shlex.quote(prog)}", *(f"{indent}  {line}" for line in quoted)]
    )

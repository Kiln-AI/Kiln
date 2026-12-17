# Kiln Harness Tuner

Kiln’s root `AGENTS.md` also applies.

Automatically improves an AI agent by tuning its harness: the prompt, model,
tools, skills and settings around it. Agents propose and build each change,
and your evals measure it. The gate checks the active evals on validation
data before promoting a change. A quality reviewer can accept a measured
training fix with an inconclusive validation gain if the checks show no
decline. A technique marked `Keep it.` can qualify on a validation tie if
it holds quality, cost and latency. Setup checks split membership for
overlap. The owner measures test scores outside the tuning run.

In the code, the agent is a Kiln task and its harness is the task's run
config. Every agent in the loop is an agent-CLI session (`claude -p` by
default), and every quality measurement is a Kiln eval job on the train or val split.

This file is the contributor guide. `CLAUDE.md` loads it for Claude Code.
The agents read their procedures from the canonical Kiln skill.

## Layout

```
src/kiln_harness_tuner/
                    the orchestrator: cli, wave loop, items, analysis,
                    memory, schemas, observability
  demo_project/     the moderation example's Kiln project, shipped as
                    package data for --demo-project
  dispatch/         the dispatcher seam, and the claude -p, codex exec and
                    opencode run implementations
  knowledge/        trusted reads of canonical optimization knowledge
  model_facts.py    shared-role model and provider reads from the Kiln app
  model_catalog/    model records used by restrictions and release-date checks;
                    read from Kiln by trusted loop code
  onboarding/       the start before a run: the Kiln and task checks, the API
                    keys, the guided questions, the summary and the rerun
                    command
  smells/           baseline detectors and their evidence
  tui/              the terminal app (Textual) of an interactive run: the
                    start-up and run screens, and the run model
docs/               the reference documentation
specs/              backlog.md: the known gaps and
                    the pending ideas of the knowledge system
examples/           the moderation example and a model policy
launcher/           the PyPI `harness-tuner` launcher: its own package, which
                    finds or installs a desktop release and runs its tuner
                    (its README.md, the PyPI page, is made from README.md
                    by sync_readme.py)
                    It is outside the uv workspace: build it with
                    `uv build app/harness-tuner/launcher`
tests/              the offline suite — no live server, no model spend
  tui/              the terminal app's tests
  packaging/        the CI smoke test of the installed wheel
```

A run writes nothing here. Its state goes in the state folder,
`~/.kiln_ai/harness_tuner/` (or `$KILN_HARNESS_TUNER_HOME`): `runs/`,
`traces/`, `reports/`, `agents/`, the agent files a run's sessions read, and
`policies/`, the model policies the guided start writes when you pick models.

`docs/architecture.md` section 13 is the same layout in full.

## The moderation example

`examples/moderation/` is the example: a single-turn task that moderates
posts on an invented gardening forum. The Kiln project ships in the package,
at `src/kiln_harness_tuner/demo_project/Forum Moderation/`, and
`--demo-project` runs on a copy of it. `posts.jsonl` holds its 624 labelled
posts. `scorer.py` is a copy of its code eval. The packaged project is
`424242975950`, and each copy gets a new project id. The task is
`424242783061` in every copy.

Every id this repository authors is inside the invented `424242……` band, so
it can never be mistaken for a resource on a real server.

**Keep target-specific results out of the canonical skills.** Record a run's findings in its report. Use the repository-level knowledge-maintenance skill for the Kiln skill and optimization knowledge. Write short sentences in the general knowledge.

**Run the checks before you call anything done.** CI runs these checks on every pull request. The `harness_tuner` job in
`.github/workflows/build_and_test.yml` also builds the package and tests the installed wheel
(`tests/packaging/smoke_installed_wheel.py`). Run that one too when you change
packaging, paths or start-up: `CONTRIBUTING.md` has the commands.

```
uv run pytest
uv run ruff check
uv run ruff format --check
```

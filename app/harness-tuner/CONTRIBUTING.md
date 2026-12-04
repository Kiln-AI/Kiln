# Contributing to Kiln Harness Tuner

Thanks for your interest. Kiln Harness Tuner is early and its behaviour is
still moving, so open an issue before you start anything larger than a bug
fix.

## Setup

You need [uv](https://docs.astral.sh/uv/) and Python 3.11 or later. The installed-wheel smoke uses the synced workspace interpreter to start a local Kiln desktop server.

```
git clone https://github.com/Kiln-AI/Kiln.git
cd Kiln
uv sync --all-extras --dev
cd app/harness-tuner
uv run harness-tuner --help
```

`uv sync` makes the development environment in `.venv`, with the package
installed from `src/` in editable mode. `uv run harness-tuner …` then runs the
loop from your clone. It keeps its state in the same folder as an installed
tuner, `~/.kiln_ai/harness_tuner/` (or `$KILN_HARNESS_TUNER_HOME`), and writes
nothing in the clone. Agent procedures live in Kiln’s MCP skill. The tuner reads them from the connected desktop server.

The root `AGENTS.md` (loaded by `CLAUDE.md`) is the contributor guide for
agent sessions in this repository.

## Running the checks

CI runs these on Python 3.11 through 3.14, and all of them must pass before you
open a pull request:

```
uv run ruff format --check
uv run ruff check
uv run pytest
```

The test suite is offline. It needs no Kiln server and no agent CLI, and it
spends no model money.

On Python 3.13, CI also runs Claude Code, Codex and OpenCode against a local desktop server with scripted model responses. The client versions are pinned in `.github/workflows/build_and_test.yml`. To run the same four cases with those clients on your PATH, use `KILN_TEST_INSTALLED_JOB_CLIS=1 ../../.venv/bin/python -m pytest tests/packaging/test_candidate_desktop_cli.py::test_installed_client_on_real_desktop` from this folder.

CI builds the package and tests the installed wheel from an empty folder,
with a scripted `claude`. The smoke starts a local desktop server, reads the canonical skill over MCP and checks an allowed and a denied request. It runs with the default state folder and a custom state folder. The suite runs from your clone, so
only this test finds a package that works from a clone and nowhere else. To
run it yourself (it installs into a temporary folder and needs `git`):

```
rm -rf dist
uv build
uv run python tests/packaging/smoke_installed_wheel.py --dist dist --with-desktop
```

The tool is installed on the Python that runs the script, which must be 3.11
or later. Both installed entry points use the third-party versions in the workspace lock.

## Where things are

```
src/kiln_harness_tuner/  the orchestrator: CLI, wave loop, measurement, memory
  dispatch/              the agent CLIs: claude -p, codex exec, opencode run
  knowledge/             trusted reads of Kiln optimization knowledge
  smells/                the smell detectors and the design review step
  tui/                   the terminal app (Textual) of an interactive run
docs/                    the reference documentation
examples/                the moderation example and a model policy
tests/                   the offline test suite
  packaging/             the CI smoke test of the installed wheel
```

[docs/architecture.md](docs/architecture.md) section 13 has the layout in
full.

## Guidelines

- Keep a pull request to one change. Unrelated fixes go in their own.
- Write tests with the code. The suite stays offline: use the fakes in
  `tests/`, not a live server or a model.
- Agent procedures live in [Kiln MCP](../mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner/). Results measured on the current task or the moderation demo belong in run evidence.
- Reusable levers, techniques, playbooks and smells live in Kiln's canonical knowledge tree. Use the [maintenance skill](../../.agents/skills/knowledge-maintenance/SKILL.md) for changes.
- **Write documentation in Simplified Technical English** (ASD-STE100): short
  sentences, one idea each, no metaphor. Describe what the code does now. Do
  not add dated change notes.
- **Fence pseudo-code without a language.** `ruff format` rewrites
  Python-tagged code fences in Markdown.
- **Kiln ids in this repository are invented.** Every twelve-digit id is in
  the `424242……` band, so it can never be mistaken for a resource on a real
  server.
- **No real customer data anywhere**, including in the examples.

---
status: draft
---

# Component: The Move, the Type Check and the Launcher

This document covers three parts of the project: phase 1 (the move of harness-tuner into the Kiln repository), the type check phase that follows it directly, and phase 7 (the launcher package). It adds detail to the [architecture](../architecture.md), sections 2, 7 and 8. It may not change a decision made there.

Words used here:

- **HT** is Kiln Harness Tuner. **HT's folder** is `app/harness-tuner/` in the Kiln repository.
- **The workspace** is Kiln's uv workspace: one root `pyproject.toml`, one `uv.lock`, and member folders. **A frozen build** is the desktop app that PyInstaller makes from `app/desktop/desktop.py`.
- **Not verified** marks a statement that nobody has run or read in code. Section 8 lists them.
- **Paths.** A path that starts with `src/`, `tests/`, `docs/` or `examples/` is in HT's tree, and under HT's folder after the move. A short module path such as `cli.py:165` or `dispatch/claude_cli.py:196` is under `src/kiln_harness_tuner/`. `desktop.py`, `desktop_main.py`, `build_desktop_app.sh` and `linux_installer.sh` are in `app/desktop/`. A workflow file is in Kiln's `.github/workflows/`. Every other path is in the Kiln repository, unless the text says it is HT's.
- The original import used Kiln `bb66014ae` and HT `c90b1ae4`. The [phase 1 trial](../phase_1_trial.md) records the refreshed comparison pair and checks. Source line references, file counts and lint totals from the earlier `d6a9534` study are historical. Re-enumerate the pinned tree, including test and package resources, and repeat the checks in 1.1 before moving it.

## 1. Phase 1: the move, step by step

### 1.1 Step 1: run the suite in the workspace, before anything else

This is a trial on a branch that is thrown away. Nothing else of phase 1 is planned until it is green.

1. Copy HT's tree to `app/harness-tuner/` (the table of 1.2).
2. Do the minimum wiring: steps 3 to 7 below.
3. Run `uv lock`, then `uv sync --all-extras --dev`.
4. Run the suite from HT's folder (section 3.1 has the call). Then collect the root run (`python3 -m pytest --collect-only -q` from the repository root) and check that it names no file under `app/harness-tuner/`.
5. Record: each failure and its cause, the time of a serial run, and whether a run with `-n auto` passes and how long it takes.
6. Run `misspell` v0.3.4 over HT's folder, as `format_and_lint.yml:27-28` does for the whole checkout.
7. Run `uv run ty check` on HT's folder, now that `textual` is installed, and record the count for section 5.
8. Run `uv run ruff check` on HT's folder with main's Python target, and record the count of each rule for step 8 of the move.

A failure that comes from the workspace is fixed in the set-up. A test is not changed to assert something else. The known differences from HT's own set-up:

| Difference | Fact | Effect expected (not verified) |
|---|---|---|
| Root `conftest.py` | It has autouse fixtures for every test in the repository | Not loaded: pytest stops at HT's `pyproject.toml`, which has a `[tool.pytest.ini_options]` section |
| `-n auto` | It is in the root `addopts` (`pyproject.toml:78`). HT runs serially today | Not applied: HT's own pytest section is read |
| The `kiln_tools` pytest plugin | `kiln-ai` registers it. It puts a module named `kiln` in `sys.modules` (`libs/core/kiln_ai/tool_testing/plugin.py`) | `tests/test_wrapper_templates.py:52-54` sets its own `kiln` module for each test, so it wins |
| Versions | The workspace locks pytest 9.0.3, `rich` 14 and `kiln-ai` at the workspace version. HT locked `rich` 15.0.0 and `kiln-ai` 1.1.2 | Unknown |

### 1.2 Step 2: copy the tree

The move is one commit in the Kiln repository. It takes the files at one named commit of HT's main, and its message names that commit. HT's git history is not imported. (Decided by the owner.)

| HT path | In the Kiln repository |
|---|---|
| `src/`, `tests/`, `docs/`, `examples/`, `pyproject.toml`, `README.md`, `AGENTS.md`, `.gitignore` | The same relative path under `app/harness-tuner/`. One test file is not brought along (the `LICENSE` row) |
| `.agents/skills/knowledge-maintenance/` (5 files) | `app/harness-tuner/.agents/skills/knowledge-maintenance/`, with one link changed to plain text (1.5). Phase 4 reconciles contributor guidance with Kiln’s maintenance skill and updates its consumers |
| `specs/backlog.md` | `app/harness-tuner/specs/backlog.md`, with its open entries only (section 4) |
| `specs/projects/` (9 projects, 9.1 MB) | Not moved |
| `.github/workflows/ci.yml` | Not moved. Kiln's workflows replace it (section 3) |
| `.github/CONTRIBUTING.md` | `app/harness-tuner/CONTRIBUTING.md` (section 4) |
| `.github/RELEASING.md` | Not moved. No release is made from this repository before phase 7 |
| `LICENSE`, `.github/CLA.md`, `tests/test_license_metadata.py` | Not brought along (the licence paragraph of this section) |
| `uv.lock`, `CLAUDE.md`, `.benchmarks/` | Not moved. The workspace has one lock. Kiln generates `CLAUDE.md` and ignores it in git (`.gitignore:14`) |

- `app/harness-tuner/` gets no `__init__.py`. A folder name with a hyphen cannot be imported, so it cannot shadow a library on the desktop build's `--paths=.` path. `app/mcp/` needs a test for this; HT's folder does not.
- Kiln's root `.gitignore:24` ignores every file named `.mcp.json`. HT ships one as package data: `src/kiln_harness_tuner/agent_files/claude/.mcp.json`, which `install_agents.py:253-269` reads. A plain `git add` leaves it out in silence. HT's `.gitignore` gains one line that keeps it: `!src/kiln_harness_tuner/agent_files/claude/.mcp.json`. No other tracked file of HT is ignored by Kiln's root rules (checked with `git check-ignore` on all 1,342 paths).

**The licence** (decided by the owner, 2026-11-29). HT's code comes into `app/` and is under the licence of that folder. HT's own licence file, the licence fields of its `pyproject.toml` and its licence test (`tests/test_license_metadata.py`) are not brought along. The same holds for every other statement of a licence of HT's own, and for every mention of MIT: `.github/CLA.md`, the "Licence" section of `CONTRIBUTING.md`, and the README's licence badge and licence line. Phase 1 searches HT's tree for `licen` and `MIT`, any case, and takes out each such statement. The code is simply under the `app/` folder. Each other place in this document that touches the subject points here.

### 1.3 Steps 3 to 5: the workspace

**Step 3. Root `pyproject.toml`**, the way commit `ba1b6ed70` added `app/mcp`:

| Section | Change |
|---|---|
| `[project] dependencies` | Add `"kiln-harness-tuner"` |
| `[tool.uv.workspace] members` | Add `"app/harness-tuner"` |
| `[tool.uv.sources]` | Add `kiln-harness-tuner = { workspace = true }` |
| `[tool.ruff]` | Add `src = [".", "src", "app/harness-tuner/src"]`. The first two are ruff's defaults, so Kiln's own import order does not change |
| `[tool.ruff] exclude` | Add `"app/harness-tuner/src/kiln_harness_tuner/agent_files/skills"` and `"app/harness-tuner/.agents/skills"` |
| `[tool.ruff.lint.per-file-ignores]` (new) | `"app/harness-tuner/**" = ["RUF001", "RUF002", "RUF003"]` |
| `[tool.ty.src] exclude` | Add `"app/harness-tuner/**"`, the whole folder (section 5 replaces it with one narrow entry) |

**Step 4. HT's `pyproject.toml`:**

| Part | Change |
|---|---|
| `name` | `kiln-harness-tuner` |
| `version` | Kiln's version (`1.2.1` in this checkout). It joins the files that carry the number by hand. (Functional spec, section 3: approved as proposed) |
| `license`, `license-files`, the licence classifier | Not brought along (1.2) |
| `requires-python` | Stays `>=3.11`. Main requires the same |
| `dependencies` | `kiln-ai` loses its range and gets a workspace source, as in `app/mcp/pyproject.toml`. The other seven keep their ranges |
| `[tool.uv]` (new) | `exclude-newer = "7 days"`, as every member has |
| `[tool.uv.sources]` (new) | `kiln-ai = { workspace = true }` |
| `[project.urls] Repository` | The Kiln repository |
| `[project.scripts]` | No change: the five commands |
| `[dependency-groups] dev` | Removed. The root dev group has all four tools |
| `[build-system]`, `[tool.hatch.*]` | No change |
| `[tool.pytest.ini_options]` | No change. It must stay: it makes HT's folder the pytest root |
| `[tool.pyright]` | Removed. It points at a `.venv` in HT's folder, which does not exist in the workspace |
| `[tool.ruff]`, `[tool.ruff.lint]`, `[tool.ruff.lint.per-file-ignores]` | Removed. Kiln's rules then apply. ruff uses the closest `pyproject.toml` that has a `[tool.ruff]` section (not verified here; from ruff's documentation) |

**Step 5. `uv.lock`.** Run `uv lock`. The lock gains `textual` 8.2.8 and moves `rich` from 13.9.4 to 14.3.4 for the whole app. A resolve of both sets of ranges gave these versions and `mcp` 1.30.0.

**The desktop app's dependency.** `app/desktop/pyproject.toml` does not change in phase 1. Nothing in `app/desktop` imports `kiln_harness_tuner`, and no release holds HT before phase 7. HT is in the developer's environment because the root project depends on it. So `uv run harness-tuner` works from the repository root.

### 1.4 Steps 6 to 11: HT's code and Kiln's checks

**Step 6. The version lookup.** `src/kiln_harness_tuner/__init__.py:14` reads `version("harness-tuner")`. It becomes `version("kiln-harness-tuner")`. The fallback `0+unknown` stays. `tests/test_install_agents.py:118` and `:132` name the distribution and change with it. `tests/packaging/smoke_installed_wheel.py:58-60` and `:228` name the tool and its `dist-info` folder and change with it. The command name `harness-tuner` and `PROG` (`cli.py:165`) do not change.

**Step 7. Keep HT's tests out of the root pytest run.** The root `conftest.py` gains `collect_ignore = ["app/harness-tuner"]`. This covers every root call: `checks.sh:169`, `build_and_test.yml` (the matrix job and the job on three operating systems) and `coverage.yml`. An explicit path on the command line is still collected, so HT's tests are always started from HT's folder. (Not verified by a run.)

- **The `conftest` name clash** needs no change in HT's tree. HT's `tests/conftest.py` and Kiln's root `conftest.py` both have the module name `conftest`, and 37 import lines in HT's tests say `from conftest import ...`. The two are never loaded in one process: the root run ignores HT's folder, and HT's run does not load the root file. HT's `tests/` keeps no `__init__.py`.

**Step 8. ruff.** With the settings of step 3, run `uv run ruff check` and `uv run ruff format --check .`.

- **Import order.** With the `src` setting, the import blocks of HT's tests are clean, except the four of the table below. Without it, 122 findings appear (run for this document).
- **Format.** Clean, when the seven wrapper templates under `agent_files/skills/` stay excluded. Agents copy them exactly as they are, and `tests/test_wrapper_templates.py` runs them.
- **Lint.** The architecture counts 269 findings with Kiln's rules: 165 for the three unicode rules, and 104 others. Of the 165, 158 are in `src/` and `tests/`, and the per-file ignore turns them off. The other 7 are in HT's `specs/`, which is not moved. Of the 104 others, 12 are in HT's `specs/` too. The other 92 are in `src/` and `tests/`, and phase 1 fixes them. `examples/` is clean. The table lists the 92.

| Rule | `src` | `tests` | Approach |
|---|---|---|---|
| RUF012 mutable class default | 12 | 19 | Annotate with `typing.ClassVar[...]`. The value and its sharing do not change. The `src` ones are in `tui/` (10) and `dispatch/` (2) |
| RUF005 collection concatenation | 4 | 16 | Unpacking (`[*a, b]`). The fix is marked unsafe, so each one is read: a list stays a list, a tuple stays a tuple |
| RUF059 unused unpacked variable | 1 | 14 | Prefix the name with `_` |
| RUF100 unused `noqa` | 4 | 3 | `ruff check --fix` removes the directive. They name rules Kiln does not select (`BLE001`, `B023`, `N802`, `N815`) |
| RUF043 pytest `match` pattern | 0 | 8 | A raw string with the metacharacters escaped, or `re.escape`. The test must still match the same message |
| RUF015, RUF007 | 0 | 5 | `next(...)` and `itertools.pairwise` |
| I001 | 0 | 4 | `tomllib` counted as third-party for a 3.10 target, which the measured checkout had. Main targets 3.11, so these four may need no edit, and the total is then 88. Step 1 measures again. Else `ruff check --fix` |
| TID251 `typing.cast` | 2 | 0 | Six call sites in `tui/screens/details.py` (78, 181, 185, 186) and `tui/screens/run.py` (398, 623). Each becomes a narrowing that is true at run time (`isinstance`). No `noqa` |
| **Total** | **23** | **69** | 92 findings, measured with a 3.10 target |

**Step 9. ty.** The exclude of step 3 covers the whole of HT's folder, so it covers HT's 12 test-support files too. It is the whole of phase 1's work for the type check. Section 5 is the phase that fixes the diagnostics and replaces the exclude with one narrow entry.

**Step 10. The output function.** The debug detector fails on `(?<!\.)\bprint\(` in any `*.py` file (`.github/workflows/debug_detector.yml:20`). HT has 35 hits: 21 in 8 files of `src/`, and 14 in 9 files of `tests/`. The rule is minimal rewrites: the 21 go through one function in one file, and the 14 are not rewritten.

- New file `src/kiln_harness_tuner/cli_output.py`, with one function:

  ```
  def write_line(text: str = "", *, file: TextIO | None = None, flush: bool = False) -> None:
      print(text, file=file, flush=flush)
  ```

- The file imports the standard library only. `launch.py:24` writes before `cli.py` is imported, and `gateway/hook.py:78,84` runs under a 10 second limit.
- The 21 calls in `src/` become `write_line(...)` with the same arguments: `cli.py` (5), `knowledge/__main__.py` (5), `install_agents.py` (3), `onboarding/console.py` (3), `gateway/hook.py` (2), `launch.py`, `tui/closing.py`, `skill_installer/mcp_server.py` (1 each). The stream is still looked up at the time of the call, so tests that capture output see the same text.
- `debug_detector.yml:20` gains `--exclude=cli_output.py`, beside `--exclude=conventions_gate.py`. grep matches the file name anywhere, so the name must stay unique in the repository. It is unique today.
- The 14 hits in `tests/` are not rewritten. They are not HT's output: they are fake programs, code passed to `python -c`, and stray lines that a test writes on purpose. The detector's exemption also covers the folder `app/harness-tuner/tests/`.
- The folder is exempt by its path. grep's `--exclude-dir` matches the base name of a folder, not a path (run for this document, GNU grep 3.11), and `libs/core/tests` and `app/web_ui/tests` have the same base name. So the `print(` check drops the result lines whose path starts with `./app/harness-tuner/tests/`.
- The detector's other check, `TODO` or `FIXME` outside `*.md`, finds nothing in HT. It gets no exemption.

**The conventions** (decided by the owner). The moved code is not rewritten to Kiln's conventions in phase 1. Kiln's lint and format checks apply to it from phase 1, and Kiln's type check applies after the type check phase (section 5). New code that a later phase writes in HT's folder follows the conventions. No entry is added to `gate_config.json`. The conventions gate checks added lines only, and it is not in CI.

**Step 11. Line endings.** `.gitattributes` gains `app/harness-tuner/src/kiln_harness_tuner/agent_files/** text eol=lf`. HT compares these files byte for byte at the start of each run (`install_agents.py:128-143`).

### 1.5 Step 12: tests that read paths outside `src/` and `tests/`

Every one of these tests builds its root as `Path(__file__).resolve().parents[1]`, which is HT's folder after the move. So a path inside HT's folder keeps working. The table lists each file that reads more than `src/`, and what changes.

| Test file | What it reads | Change |
|---|---|---|
| `tests/test_docs.py` | `docs/**`, `README.md`, `AGENTS.md`, `CLAUDE.md`, `agent_files/AGENTS.md`, the maintenance skill, `specs/backlog.md`, `.github/CONTRIBUTING.md`, `.github/RELEASING.md`, `examples/moderation/README.md`, `pyproject.toml` (the scripts), and `git check-ignore` run in its root | Drop `CLAUDE.md` from `ROOT_DOCS` (line 51) and `.github/RELEASING.md` from `USER_DOCS` (line 72). Change the two `CONTRIBUTING.md` paths (lines 71 and 262). Take the entry for the bare name `kiln-harness-tuner` out of `RETIRED_FORMS` (lines 82-83; see below) |
| `tests/test_knowledge.py` | `AGENTS.md` (it must name `.agents/skills/knowledge-maintenance/SKILL.md`), the maintenance skill, `.gitignore`, `.github/CONTRIBUTING.md` | Change the `CONTRIBUTING.md` path |
| `tests/test_agent_templates.py` | `.agents/skills/` (line 126), `AGENTS.md` (line 1120) | None |
| `tests/test_backlog.py` | `specs/backlog.md`, and its fixed format | None |
| `tests/test_cli_reference.py` | `docs/cli.md`, `docs/objectives.md`, `examples/model-policy.json` | None |
| `tests/test_launch.py` | `pyproject.toml`: the `harness-tuner` script | None |
| `tests/test_moderation_example.py`, `tests/test_model_policy.py`, `tests/test_cli.py` | `examples/` and HT's root | None |
| `tests/test_license_metadata.py` | The licence fields of `pyproject.toml`, `LICENSE`, `.github/CONTRIBUTING.md`, `.github/CLA.md` | The test file is not brought along (1.2) |
| `tests/packaging/smoke_installed_wheel.py` (a script, not collected by pytest) | The built sdist and wheel, `git ls-files` and `git status` in HT's folder | The names of step 6 |

Two rules of `tests/test_docs.py` bind every document in HT's folder after the move:

- **A link may not leave HT's folder.** `resolve_inside_the_repository` (line 163) refuses a target outside its root. A document of HT names a Kiln file as a path in code format, not as a link.
- **`AGENTS.md` keeps its `## Layout` block** (line 351), with one line for each package folder.

**The distribution name.** The test's list `RETIRED_FORMS` (line 81) has five entries. The first one (lines 82-83) treats the bare name `kiln-harness-tuner` as a retired form. That name is now the real name of the workspace distribution. So the move takes that entry out of the list, and the other four stay. HT's documents can write the name.

Check every current link, including this known example: `.agents/skills/knowledge-maintenance/SKILL.md:39` points into `specs/projects/`, which is not moved. The link becomes plain text.

## 2. What must behave exactly as before

| What | Stays the same |
|---|---|
| The command `harness-tuner` and every option | Yes. No parser changes |
| The five console commands (HT's `pyproject.toml:39-44`) | Yes, all five |
| The gateway, the skill installer, HT's skills and its copy of the knowledge | Yes |
| How HT reaches Kiln | REST to a running Kiln app. No new import from Kiln |
| The state folder `~/.kiln_ai/harness_tuner/` | Yes. One visible difference: the agents folder is named by the version (`cli.py:1536`), so it is now named by Kiln's version |
| Every line HT writes to the terminal | Yes, byte for byte. One visible difference: where HT prints its version (the welcome screen, `onboarding/flow.py:181`), the number is now Kiln's |
| The PyPI package `harness-tuner` 0.6.0 and the old repository | Not touched |

How phase 1 proves it:

1. **The suite.** HT's full suite passes in Kiln's CI, with the slow test file included. The only test edits are the ones this document names.
2. **The five commands, installed from the repository.** After `uv sync`, each of the five names is in the environment's `bin` folder, and `uv run harness-tuner --help` prints the same help. The smoke script goes further: it builds the wheel, installs it into an empty folder, checks that the terminal app imports with its stylesheet, and makes a run with a fake `claude` and a fake Kiln server.
3. **One run on the demo project.** A person runs `uv run harness-tuner --demo-project` from the Kiln repository, against a running Kiln app, with a real agent CLI. It spends money. It passes when the run finishes with no error and writes its report. The run is compared with a run from the old repository by its stages and the parts of its report, not by its numbers. The run folder is kept: the proof of phase 6 compares its runs against it (functional spec, section 8).

## 3. CI and checks

### 3.1 The call

HT's suite is one pytest call, started in `app/harness-tuner/`. It uses the workspace's environment, the one the root `uv sync` made.

- `uv run` started inside a member folder takes that member as its project. What it then installs or removes was not tested. So the CI call names the root project: `uv run --project ../.. python3 -m pytest` (not verified).
- `checks.sh` already runs inside the environment (`uv run ./checks.sh`), so it calls plain `python3 -m pytest`, as it does at `checks.sh:169`.

### 3.2 The new CI job

A new job in `.github/workflows/build_and_test.yml`, beside the `build` job:

| Property | Value |
|---|---|
| Runs on | `ubuntu-latest`, on every push, as the `build` job |
| Python | The matrix of the `build` job on main: 3.11, 3.12, 3.13, 3.14. HT's own CI ran 3.11, 3.13 and 3.14 |
| Steps | Check out, install uv, `uv sync --all-extras --dev`, then HT's suite from HT's folder |
| Then | `uv build` for HT with an explicit output folder, and `tests/packaging/smoke_installed_wheel.py --dist <that folder>`. The script needs `uv`, `uvx` and `git` |
| Slow tests | They run. HT's one slow file (`tests/tui/test_pty.py`) is left out only by `-m "not slow"` |

- `uvx twine check` is not carried over. Nothing publishes HT's wheel from this repository.
- The job `test_all_platforms` (on a release, or by hand) gains one step that runs HT's suite, with `if: runner.os != 'Windows'`. This gives a run on Apple silicon macOS, which HT supports and its own CI never ran.
- One more workflow changes: `debug_detector.yml` (step 10). No other does. `playwright.yml` filters on `app/desktop/**`, `app/mcp/**` and `libs/**`, so a change in HT's folder does not start the UI tests.

### 3.3 `checks.sh`

- One more check, `harness tuner tests`: `cd app/harness-tuner && python3 -m pytest -q -m "not slow"`. Kiln's own run in `checks.sh` leaves slow tests out too.
- It runs when `--staged-only` is off, or when a staged file is under `app/harness-tuner/`. HT's tests read its Markdown and its data, so any file there counts, not only `*.py`.
- The lint, format and type checks need no change: they run from the root and cover HT's folder by the root config.

### 3.4 Time, Windows and the desktop build

**How long it may take** is unknown. No document and no CI file of HT states a time. The suite has 3,328 test functions and 273 lines with `parametrize`, and it runs serially today. Step 1 measures it. No limit is set here. If the serial run is much longer than Kiln's own Python tests in `checks.sh`, step 1's `-n auto` result decides whether HT's pytest section gains `-n auto`. Whether the suite is safe in parallel is unknown: it uses file locks, a pseudo-terminal and one state folder.

**Windows.** HT's suite is skipped on native Windows: in `checks.sh` by a test of `uname`, and in CI by the `if` above. The reason: HT's test modules import `fcntl`, `termios` and `pty`, so collection fails there, and HT itself refuses native Windows (`launch.py:22-28`). The root ignore of step 7 is what keeps Kiln's own Windows run green.

**The desktop build workflow.** `build_desktop.yml` runs on a pull request that changes `uv.lock` or the root `pyproject.toml`. The phase 1 pull request changes both, so the five builds run on it. That is the check that the app still builds with `rich` 14 and with `textual` in the environment. `test_count.yml` starts for the same reason. `app/harness-tuner/**` is not added to the path filter in phase 1: the app does not hold HT yet.

## 4. Docs, AGENTS.md, backlog

| Thing | Where it lives after phase 1 |
|---|---|
| HT's reference docs (12 files, about 7,400 lines) | `app/harness-tuner/docs/`, unchanged. Kiln has no other home for them, and HT's tests read them there |
| `README.md` | `app/harness-tuner/README.md`. Its licence badge (line 19) and its licence line (line 218) are not brought along (1.2). The rest is unchanged in phase 1: its install lines and its 17 links to the old repository stay true until phase 7, because the PyPI package and the old repository are untouched. Phase 7 changes the links (6.4) |
| HT's contributor rules | `app/harness-tuner/AGENTS.md` |
| `CONTRIBUTING.md` | `app/harness-tuner/CONTRIBUTING.md`. Its set-up and check commands are rewritten for the workspace. Its "Licence" section is not brought along (1.2) |
| The backlog | `app/harness-tuner/specs/backlog.md` |
| `examples/` | `app/harness-tuner/examples/`, unchanged |

**The nested `AGENTS.md`** is HT's `AGENTS.md` of today, with these edits:

- It says first that Kiln's root `AGENTS.md` applies as well.
- Its three rules stay as written: Simplified Technical English, nothing measured in `agent_files/`, and fences without a language. The rule on fences names Kiln's root `pyproject.toml` as the place of the excludes.
- Its check commands become the calls of section 3. It still names `.agents/skills/knowledge-maintenance/SKILL.md`, by its path in HT's folder, and says that this skill is for HT's copy of the knowledge. Kiln's root has a skill with the same name for Kiln's own skill tree.
- It keeps the layout block. The lines for `specs/` and `.agents/` are corrected.

Kiln's root `AGENTS.md` gains one line in its list of folders, which names `app/harness-tuner` and its `AGENTS.md`. `.agents/claude/setup.sh` gains one copy, `app/harness-tuner/AGENTS.md` to `app/harness-tuner/CLAUDE.md`, as it copies the root file at line 11. Claude Code reads `CLAUDE.md`.

**The backlog.** `specs/backlog.md` has 730 lines in a fixed format, which `tests/test_backlog.py` checks. The file moves to the same relative path with its open entries, in the same format. An entry that is done is left out. This path keeps both tests, the link in `docs/architecture.md:2378` and the two links of the maintenance skill working with no edit. It is also where Kiln puts the specs of one sub-project (`specs/monorepo.md:15`).

## 5. The type check phase

Directly after the move. One clear commit. It fixes every diagnostic and removes the whole-folder exclude of step 3. One narrow exclude stays, for `agent_files/**` (5.3). No behaviour changes.

### 5.1 The diagnostics

Measured with Kiln's ty (0.0.8) and Kiln's config, at Python 3.11, without `textual` installed: 143 in `src/`.

| Area | Count | Of which |
|---|---|---|
| `tui/` | 52 | 49 are unresolved imports of `textual` |
| Top-level modules | 51 | |
| `gateway/` | 22 | |
| `agent_files/` | 7 | All are imports of a module named `kiln`, in the wrapper templates |
| `dispatch/` | 6 | |
| `onboarding/` | 5 | |

By kind: 56 unresolved imports, 49 `invalid-argument-type`, 24 `possibly-missing-attribute` (warnings), 3 `unresolved-attribute`, 3 `invalid-return-type`, and 8 others.

- **The `textual` imports.** Phase 1 puts `textual` in the lock, so the 49 go away with no edit. Errors that were hidden behind the unknown types can then appear. The count with `textual` installed is not known. Step 1 records it, and this phase starts from that number.
- **The test-support files.** Kiln's ty skips `**/test_*.py` and checks everything else. HT has 12 files in `tests/` that are not named `test_*.py` (`conftest.py`, the fakes, the pseudo-terminal harness, the three packaging scripts; 4,189 lines). They have 26 diagnostics. Phase 1's exclude of the whole folder covers these files too. This phase fixes the 26 as well. `examples/moderation/scorer.py` was not measured.

### 5.2 The rules for a fix

1. **No behaviour change.** A fix is an annotation, a narrowing (`isinstance`, a check for `None`), or a more exact type. Where a narrowing adds a branch, the branch raises what the code would have raised one line later.
2. **No blanket ignore.** No rule is turned off in `[tool.ty.rules]` for HT. No bare `# type: ignore` is added. A single `# ty: ignore[<rule>]` with a reason on the line above is allowed only where the type is right at run time and ty cannot express it. Each of HT's 51 existing `# type: ignore` comments is kept only if ty still needs it.
3. **No `typing.cast`.** Kiln's ruff config bans it.
4. **Warnings count.** The 24 `possibly-missing-attribute` warnings are fixed like errors.
5. Include the retained gateway in the type check. Recount diagnostics at the pinned revision.
6. **The suite does not change**, except for annotations in the test-support files.

### 5.3 The wrapper templates

Seven files under `agent_files/skills/kiln-harness-tuner-code-tool-authoring/references/wrappers/` say `from kiln import tools`. The module `kiln` exists only inside Kiln's code tool sandbox. Kiln's tree has no stub for it. The templates are not HT's source: an agent copies them exactly into a code tool, and a test runs them. So the seven files stay byte-identical, and no ignore comment goes into them.

The commit replaces `"app/harness-tuner/**"` in `[tool.ty.src] exclude` with one narrow entry, `"app/harness-tuner/src/kiln_harness_tuner/agent_files/**"`. ruff excludes the `skills` folder inside it for the same reason. Point the narrow exclusion at the canonical wrapper templates after verifying their installed bytes.

### 5.4 Done when

- `uv run ty check` passes from the root, with only the narrow entry of 5.3 left for HT.
- HT's suite passes with no change to any `test_*.py` file.
- `uv run ruff check` and the debug detector still pass.
- The commit holds nothing but type fixes.

## 6. Phase 7: the launcher

The installed launcher must start HT and its retained gateway and support processes. Trial the mechanism against actual packaged skills and all command paths in section 6.6.

**This document does not choose how Kiln's release runs HT.** The mechanism stays open until this phase (decided by the owner). The parts below give the candidates, the trial that must come first, and what the launcher does once a mechanism exists.

### 6.1 The candidates

| | A. A sub-command or option of Kiln's one executable | B. A second executable in the same bundle | C. HT as a Python package beside the app |
|---|---|---|---|
| What it is | `desktop.py` reads its arguments and starts HT in place of the app | A second entry script, built into the same PyInstaller output | A wheel at Kiln's version, which the launcher installs into an environment of its own |
| Known, for | One executable to build, sign and ship. `desktop.py` already has two jobs: the app, and each multiprocessing child (`desktop.py:3-7`). The Python code is shared with the app | Its own entry script, so `desktop.py` does not change. It can be a console program with no splash screen. On macOS it sits in `Kiln.app/Contents/MacOS/` | No frozen-build question at all. HT's wheel installs and runs today: the smoke script proves it in HT's CI. The code that Kiln and HT share goes into `kiln-server` (architecture 3.1), which is on PyPI at the app's version. No download of 280 to 360 MB |
| Known, against | `desktop.py` runs first in every child process, so the branch must be at its top and use the standard library only. `desktop_main.py` sets certificates and imports `tkinter` when it is imported (lines 1-11), so the branch comes before that import. The Linux and Windows builds have `--splash` (`build_desktop_app.sh:98,102`) | The build is one command line today, with no `.spec` file (`build_desktop_app.sh:117-125`). The Linux build is one file, so there is no shared bundle there: it is a second file of about 350 MB, or a change of the Linux build to a folder. `linux_installer.sh` and `check_release_downloads.yml` expect one file named `Kiln` | The code does not ship in the app, which the owner asked for. `kiln-mcp-server` and the desktop package are not on PyPI, and from phase 4 HT's wheel depends on `kiln-mcp-server`. The repository has no publish workflow |
| Not known | Whether the splash screen shows before Python starts. The start time of the one-file Linux build for each call. Whether macOS shows a Dock icon | Whether a two-program build needs a `.spec` file. What a second executable changes for macOS signing and for the Inno Setup script, which copies `Kiln.exe` by name | Whether a wheel that Kiln publishes counts as "Kiln's release" |

**The Windows point.** Native Windows is a P2 for HT, in the [backlog](../backlog.md). The choice should not close that door. Kiln's Windows build uses `--windowed` (`build_desktop_app.sh:98`). PyInstaller links such an executable as a GUI program. A console program started from a GUI executable has known problems: it has no console of its own, its standard input and output are not connected (`sys.stdout` is `None`), and the shell does not wait for it, so the exit code is lost. This bears on A more than on B, because B can be a console executable. None of this was run for this spec. It needs its own investigation before the choice.

### 6.2 The investigation

Three small trial builds, each on macOS Apple silicon and on Linux (x86_64, arm64, and one run inside WSL 2). Each is a throwaway branch. Nothing is merged from them.

| Trial | The smallest build |
|---|---|
| A | In `desktop.py`, after `freeze_support()` and before the import of the app: if the first argument is one fixed word, import `kiln_harness_tuner.launch` and call `main` with the other arguments. Add the hook of 6.5. Build with `build_desktop_app.sh` as it is |
| B | Take the `.spec` file that PyInstaller writes to `app/desktop/build/`, add a second `Analysis` and `EXE` for a three-line entry script that calls `kiln_harness_tuner.launch.main`, with `console=True` and no splash. On Linux, build it twice: as a second one-file program, and as a folder build |
| C | `uv build` in HT's folder, `uv tool install` of the wheel into an empty folder, and the smoke script. This runs in CI from phase 1. The trial adds one install on a machine with no Kiln checkout |

Each trial of A and B runs `--help`, then `--demo-project` up to the first screen, then one full run on the demo project with `--no-interaction`. The questions:

| Question | How it is answered | Platform |
|---|---|---|
| Are the data files found? | The role templates (`dispatch/claude_cli.py:196`), the stylesheet (`tui/app.py:92`) and the demo project load with no error | Both |
| Does `importlib.resources.files(...)` give a real `pathlib.Path`? | `onboarding/demo.py:54-62` and `install_agents.py:81-93`, which refuses anything else | Both |
| Do `Path(__file__)` paths point into the bundle? | Print the two paths of the first row from inside the build | Both |
| Does Textual draw in a terminal? | The start screen appears, keys work, the terminal is restored at exit. Textual loads widgets lazily, and no PyInstaller hook for it exists in Kiln's environment | Both, and WSL |
| Does the plain path work with no terminal? | Run with output sent to a file. `display_mode()` (`cli.py:1835-1847`) must pick the plain path | Both |
| What is the start time? | Time from the command to the first line of `--help`: first start, and later starts. Kiln's release check allows 300 seconds for a first start (`check_release_downloads.yml:331-334`) | Both. Linux one-file above all |
| Does the splash screen show? | Look, with a display and without one | Linux |
| Does the app's Tk window or tray start? | It must not: the HT branch must not import `desktop_main` | Both |
| Does macOS show a Dock icon for the terminal program? | Look | macOS |
| Does signing still pass? | Sign the bundle with the command in `app/desktop/README.md`, and start it on a second machine | macOS |
| Is the version metadata there? | `kiln_harness_tuner.__version__` is Kiln's version, not `0+unknown` | Both |
| Does the read fence cover the demo project? | 6.5, last row | Linux one-file above all |
| Do signals and the exit code pass? | Ctrl-C in a run, and `echo $?` after a failed start | Both |
| Does the gateway hook start within its timeout? | It is started as `<sys.executable> -P -m …gateway.hook` on every MCP tool call. A frozen executable does not read `-P` or `-m` (6.6), so the mechanism must give the hook an entry of its own. Time one call | Both. Linux one-file above all |
| How does a process outside read the version of the installed app? | 6.3, step 3 | Both |

The owner chooses the mechanism from the written results.

### 6.3 What the launcher does

This part is a proposal, and it is settled together with the mechanism. Steps 2 to 4 are for candidates A and B: with candidate C the launcher installs a wheel, and there is no installed app to find and no asset to download. The functional spec fixes only this: the launcher gets Kiln's release, installs it, starts Kiln's copy of HT with the user's options unchanged, and says which Kiln version it started.

1. **Check the platform.** On native Windows it prints the message that `launch.py` prints today, and stops. On a platform HT does not support, it says so and stops.
2. **Find an installed Kiln:**

   | Platform | Where it looks | Facts |
   |---|---|---|
   | macOS | `/Applications/Kiln.app`, then `~/Applications/Kiln.app`; the executable is `Contents/MacOS/Kiln` | The user drags the app from the DMG, so the folder is the user's choice. A search by the bundle id `com.kiln-ai.kiln.studio` is possible (not verified) |
   | Linux, and WSL | `kiln` on `PATH`, `/usr/local/bin/kiln`, `~/.local/bin/kiln`, then the `Exec=` line of `~/.local/share/applications/kiln.desktop` | These are the places `linux_installer.sh` writes (lines 135-148, 172-202). Inside WSL the launcher needs the Linux build, not the Windows app |

3. **Decide whether it holds HT and is new enough.** The launcher holds one constant: the first Kiln version that holds HT. (The functional spec's "no minimum-version field" is about HT and Kiln in one repository. This constant is a different thing: a launcher outside the app must know whether an installed app holds HT at all.) It must learn the version of the installed app **without starting it**. Kiln's executable reads no arguments today: an older Kiln started with arguments starts the app, or opens the browser and quits (`desktop_main.py:249-252`). Nothing gives the version from outside today: there is no `--version`, no version route, and `/ping` returns only `"pong"`. So the release that first holds HT must carry its version where a file read can find it. The investigation names that place for each platform. The macOS `Info.plist` is a candidate (not verified). For the one-file Linux build no place is known.
4. **Download, if there is no Kiln or it is too old.** It prints the asset, its size and where it will go, before it starts.

   | Platform | Asset | Then |
   |---|---|---|
   | macOS Apple silicon | `Kiln.MacOS.AppleSilicon.M-Processor.dmg` (279 MB) | Attach it with `hdiutil`, copy the one `.app`, detach. These are the steps of `check_release_downloads.yml:270-293` |
   | Linux x86_64 | `Kiln.Linux.x64.zip` (362 MB) | The steps of `app/desktop/linux_installer.sh`: unzip, copy the file to `/usr/local/bin/kiln` if that folder is writable, else to `~/.local/bin/kiln`, and write the desktop entry |
   | Linux arm64 | `Kiln.Linux.ARM.zip` (347 MB) | The same |

   - The source is the release's download URL. The asset names are fixed (`check_release_downloads.yml:23-32`).
   - **The digest.** GitHub's API gives a `sha256` for each asset. The launcher compares it with the file before it installs. On a mismatch it deletes the file and stops.
   - A tag can exist before its assets do, because a person uploads them. The launcher reports "not yet available" for a missing asset and does not fall back to an older release that has no HT.
5. **Start HT** by the chosen mechanism, with the user's arguments unchanged. It replaces its own process with HT's (`os.execv`), so the terminal, the signals and the exit code are HT's.
6. **Say which Kiln version it started**, in one line on standard error, before the start.

The launcher does not start the Kiln app. HT's own start-up check asks for a running Kiln, as today.

### 6.4 The launcher package

| Property | Value |
|---|---|
| Folder | `app/harness-tuner-launcher/`, with the package `harness_tuner_launcher` |
| Distribution | `harness-tuner`. It can be a workspace member: HT's distribution has another name |
| Console script | `harness-tuner` only. HT's workspace distribution has a script of the same name, so the launcher is **not** a dependency of the root project. A developer's `uv run harness-tuner` stays HT itself |
| Dependencies | None. Standard library only (`urllib`, `hashlib`, `zipfile`, `subprocess`), so `uvx harness-tuner` stays quick |
| Version | Kiln's version, as every package in the repository. It is higher than 0.6.0, so an upgrade of the old package gets the launcher |
| Licence fields | None, and no mention of MIT (1.2). The launcher's folder is under `app/` too |
| README | `app/harness-tuner-launcher/README.md`. It is HT's README of today, with the edits below |
| Publishing | Not known. The repository has no workflow and no document that publishes to PyPI, for any package. HT is released by hand today: `uv build`, `uv publish`, a tag (HT's `.github/RELEASING.md`). Phase 7 writes the launcher's steps in its folder |

The README must not depend on a link, a badge or an image that the old repository hosts. That repository becomes private as the last step (6.7), and PyPI would then show dead links and broken images. Edits to the README text:

- Its 17 links to `github.com/Kiln-AI/harness-tuner/blob/main/...`: 16 become links to the same files under `app/harness-tuner/` in the Kiln repository. The other one is the licence link (below).
- The CI badge (line 17) names a Kiln workflow. Its image comes from the old repository today.
- The install lines stay: `uv tool install harness-tuner`, then `harness-tuner`. One sentence says that the command gets the Kiln app when it is not installed.
- The licence badge (line 19) and the licence line with its link (line 218) are not brought along (1.2).
- Its four images are GitHub attachments (lines 4 to 6, 23 and 54). Whether they stay readable after the old repository is private is not verified. The README must not depend on that. So each image gets an address that does not depend on the old repository.

In the same phase, HT's own documents stop naming the old repository: `app/harness-tuner/README.md` gets the same link edits as the launcher's README, and `docs/install.md:152` and the set-up part of `CONTRIBUTING.md` are checked for a `git clone` of it. Also in this phase, HT's messages that say "reinstall with `uv tool install harness-tuner`" (`dispatch/claude_cli.py:1143`, `install_agents.py:91`) are checked against the new install.

### 6.5 What must be true in the frozen build, for A and for B

Include the canonical skill package and the mapping/resources for every CLI, including hidden files and executable wrapper templates. From a clean installation, load a technique through the Python stance reader, install the files for each CLI, and exercise a typed gateway operation, its hook and the builder’s skill installer. Preserve the manual install command separately. For a wheel-based mechanism perform the same checks using the release's resolved dependencies.

| Need | Fact | What to build |
|---|---|---|
| Data files | PyInstaller does not bundle package data by itself (`pyinstaller_hooks/hook-kiln_mcp_server.py:1`). HT reads the role templates in `agents/`, `tui/tuner.tcss` and `demo_project/` (630 `.kiln` files and one `scorer.py`) | A hook `hook-kiln_harness_tuner.py` in `app/desktop/pyinstaller_hooks/`. `collect_data_files` leaves `.py` files out by default (not verified), so the hook must ask for the demo project's `scorer.py` |
| Hidden names | The existing hook excludes `**/.*` | Include the CLI configuration and derived local skill layout. `agent_files/claude/.mcp.json` is a hidden file that HT reads |
| Imports | PyInstaller bundles a module only when something imports it or a hidden import names it. The entry of the mechanism imports `kiln_harness_tuner.launch` | `--collect-submodules` for `textual`, if the trial shows it is needed |
| Version metadata | `__init__.py` reads the distribution's metadata and falls back to `0+unknown` | `--copy-metadata kiln-harness-tuner`, or a read of Kiln's `_version.py` |
| The build | The build environment must hold HT, and a change of HT must start the build | Add `kiln-harness-tuner` to the dependencies and sources of `app/desktop/pyproject.toml`, as `kiln-mcp-server` was added. Add `app/harness-tuner/**` to the path filter of `build_desktop.yml` |
| The retained gateway hook | `gateway/hook.py` is started as `<sys.executable> -P -m kiln_harness_tuner.gateway.hook --role <role>`, on every MCP tool call of a Claude Code session. In a frozen build `sys.executable` is the app (6.6, third row) | One more entry of the kind the mechanism has, and a command line that names it. Its start time must fit Claude Code's limit for a hook |
| The demo project's read fence | `demo_fence_root()` (`onboarding/demo.py:59-62`) is the packaged demo folder, which holds the labels of every split. The fence denies that one path (`cli.py:907-917`). In a one-file build each process unpacks to its own temp folder (not verified) | The fence must also cover the copy that the running Kiln app unpacked. The trial finds where each process unpacks |

### 6.6 Required subprocesses

Every release runs the tuner and its support processes. Exercise each entry from a clean install outside the checkout. Each is one more entry of the kind the chosen mechanism has:

| What HT starts today | Where | Why it breaks frozen |
|---|---|---|
| The gateway server, one for each role | `cli.py:1041-1072` | `python_module_command()` (`cli.py:982-988`) writes `<sys.executable> -P -m <module>`. In a frozen build `sys.executable` is the app, which does not read `-P` or `-m` |
| The skill installer's server | `cli.py:1079-1090` | The same |
| The hook, on every MCP tool call | `gateway/hook.py:54-67` | The same. It has a 10 second limit, so the start time of the frozen executable decides whether it works at all |
| `kiln_api_mcp`, by its bare name | `agent_files/claude/.mcp.json` | A frozen app puts nothing on `PATH` on macOS |

Also: the Codex dispatcher passes only `UV_*`, `PYTHON*` and `VIRTUAL_ENV` to a server (`dispatch/codex_cli.py:351-362`), and the agent files must be real folders on disk (`install_agents.py:81-93`). In this case mechanism C changes none of these.

### 6.7 The last step, by hand

The owner makes the old repository private. Before that, all of these are true:

1. The launcher is on PyPI, and `uvx harness-tuner --help` starts HT from a Kiln release on Apple silicon macOS, on Linux and in WSL.
2. The Kiln release that holds HT has its five assets, and the daily release check passes (for candidates A and B).
3. The page of `harness-tuner` on PyPI has no link, badge or image that the old repository hosts, and its images load in a browser that is not signed in to GitHub.
4. Nothing in the Kiln repository names the old repository as a place to read or install from.

## 7. Tests

| Part | Tests |
|---|---|
| Phase 1 | HT's suite, with the edits that section 1 names and no others. The smoke script, in the CI job |
| Phase 1, new | `cli_output.write_line`: the text, the stream at the time of the call, `flush`. One test that HT's version equals the version in `app/desktop/pyproject.toml`, which is the canonical one (`build_desktop_app.sh:10-12`) |
| Phase 1, Kiln's side | None new. The root run must collect no file under `app/harness-tuner/`: step 1 checks it once (1.1, item 4) |
| Type check phase | None new. `uv run ty check` and HT's suite, both unchanged in what they assert |
| Phase 7, the launcher | Offline unit tests in its folder: the platform table; the search places, on a temp folder; the version compare; a fake release answer with a digest that matches and one that does not; an asset that is missing; the arguments passed on unchanged; the line that names the version. No test downloads a release |
| Phase 7, the frozen build | Tests of the new hook in `app/desktop/test_pyinstaller_hooks.py`: the templates, the stylesheet and the demo project with its `scorer.py` are collected. One step in `check_release_downloads.yml` starts HT with `--help` from each asset HT supports. Both are for candidates A and B |
| Phase 7, end to end | By a person, on each supported platform: `uvx harness-tuner --demo-project` on a machine with no Kiln, and on one with an older Kiln |

## 8. Not verified

Nobody has run or checked these:

- HT's suite under the workspace: whether it passes, how long it takes, and whether it passes with `-n auto`.
- That pytest, started in HT's folder, does not load Kiln's root `conftest.py`; that `collect_ignore` keeps the root run out of HT's folder; and what `uv run` does inside a member folder, with or without `--project ../..`.
- That `uv build` and the smoke script pass for a workspace member whose wheel depends on `kiln-ai` from PyPI.
- That ruff reads only the root config once HT's `[tool.ruff]` section is gone, and that the four `tomllib` findings go away with a 3.11 target. The counts in 1.4 were measured on HT's tree outside the repository.
- That the debug detector passes on the moved tree with the two exemptions of step 10. Only grep's `--exclude-dir` rule was run.
- The ty count with `textual` installed, and the diagnostics of `examples/moderation/scorer.py`.
- `misspell` on HT's tree: 630 `.kiln` files, 624 forum posts and 399 Markdown files. A finding in data that a test pins cannot be fixed by editing the data.
- The conventions gate on HT's code. It reads files through git, so it could not be run on a tree outside the repository.
- That the desktop app builds and runs with `rich` 14.
- Whether macOS on Intel still fails. HT's install document gives a reason from HT's own lock, and the workspace has another lock.
- Whether other agent CLIs read a nested `AGENTS.md`, and whether Claude Code loads a nested `CLAUDE.md` that `setup.sh` writes.
- Everything about HT in a frozen build: the data files, `importlib.resources`, the `__file__` paths, Textual, the splash screen, the start time, the Dock icon, signing, the metadata, and the read fence in a one-file build. Nothing was built.
- The Windows behaviour of a console program started from a windowed PyInstaller executable; that a two-program build needs a `.spec` file; and that `collect_data_files` leaves out `.py` files.
- Where an installed Kiln keeps a version that a file read can find.
- Whether the published macOS DMG is signed and notarized, and what Gatekeeper does with an app that a command-line tool copied.
- How `kiln-ai` and `kiln-server` reach PyPI, how a CI artifact becomes a release asset, and who can publish `harness-tuner`. Whether the README's images stay readable after the old repository is private.
- The retained gateway hook in a frozen build: its entry and its start time.
- That `tests/test_wrapper_templates.py` wins over the `kiln_tools` pytest plugin for the module name `kiln`, and that HT's own pytest section keeps `-n auto` of the root config off.
- A search for an installed macOS app by its bundle id, and the `Info.plist` as the place of the version.

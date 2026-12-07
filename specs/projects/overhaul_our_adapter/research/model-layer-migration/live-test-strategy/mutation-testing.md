# Mutation testing: proving a replacement suite catches what the old one caught

Question: before deleting an old LiteLLM-specific test, can Kiln show mechanically that the new adapter-agnostic tests kill every mutant the old tests killed? This file covers the tools (mutmut, cosmic-ray), how they behave with pytest-xdist and async code, a **measured run on Kiln's `litellm_adapter.py`**, how to scope a run to changed code, and how to compare the kill sets of two suites.

## Bottom line

- **mutmut 3.x is the practical choice for Kiln.** It handles async functions and async generators, as of fixes shipped through 2026. It runs only the tests that reach each mutated line. Its mutant names are deterministic, so two runs over the same source can be compared one mutant at a time.
- **Measured:** 1,265 mutants of `litellm_adapter.py` (1,378 lines) ran against its four unit-test files in **250 s on 4 cores**. 1,016 were killed, 246 survived, 2 timed out and 1 had no test reaching it.
- **cosmic-ray** generated 925 mutants for the same file. It runs the whole test command once per mutant, serially in its local mode. **Estimated:** about 2 to 2.5 hours, since the test command alone takes about 9 s wall.
- **The comparison method works:** run mutmut twice with different `mutants_dir` and test selections, export `mutmut results --all true`, and diff by mutant name. On a demo (old = 4 test files, new = 1 file) it found 197 mutants killed only by the old suite, grouped by function.
- **Limit:** mutation testing has to run against an **offline** suite. Each mutant re-runs the tests, so live paid tests can't be in it. The replacement suite's adapter-agnostic tests need an offline mode, such as a fake provider or fixtures, if they are to be compared this way.

## mutmut

Source read: [boxed/mutmut](https://github.com/boxed/mutmut) at `7b16732` (2026-12-06), `pyproject.toml` version 3.10.0. Docs: [README.rst](https://github.com/boxed/mutmut/blob/main/README.rst) and [HISTORY.rst](https://github.com/boxed/mutmut/blob/main/HISTORY.rst).

### Execution model

- mutmut 3 mutates **only code inside functions**, through a "trampoline" that switches between the original and the mutants at call time. The README says: "If you want to mutate code outside of functions, you can try using mutmut 2". Module-level constants and class bodies, such as a provider → param table, are not mutated.
- A **stats run** records which tests call which function. "On Python 3.12 and later it also records, with `sys.monitoring`, which lines of the function each test runs. A mutant then only gets the tests that ran the statement it changes". `mutmut tests-for-mutant <name>` lists them. This is why runs are fast. (The per-line behaviour is in the "Unreleased" section of HISTORY; 3.10.0 maps tests per function.)
- Each mutant runs in a forked child by default. `process_isolation` can be `fork` (the POSIX default), `forkserver` or `spawn` (the Windows default).
- Results are cached incrementally. "Between runs, mutmut only re-tests mutants in functions whose source changed." Since 3.9.0, editing a test file re-runs the mutants of the functions its tests covered, and a change to `conftest.py` counts as a dependency change (`on_dependency_change = "warn" | "rerun" | "ignore"`).
- Mutant names are deterministic: `<module>.x_<func>__mutmut_<n>` or `<module>.xǁ<Class>ǁ<method>__mutmut_<n>`.

### pytest-xdist

- 3.10.0 added `pytest_add_cli_args_clean_run` and `pytest_add_cli_args_stats_run`, "so the clean run of a large suite can spread over pytest-xdist workers with `["-n", "auto"]`", and "Under pytest-xdist each worker records which of its tests reach which function and returns them to mutmut" (HISTORY).
- Each **per-mutant** run is a forked pytest in a single process. Parallelism comes from mutmut's own `--max-children`, not from xdist.
- **Kiln-specific (inference, not tested):** Kiln's root `pyproject.toml` has `addopts = "-n auto"`. In the measured run that option was removed from the scratch config. Against the real config, pass `pytest_add_cli_args = ["-p", "no:xdist"]` (or `["-n", "0"]`) so that each mutant doesn't start its own xdist pool.

### Async code: the history matters

- [#454](https://github.com/boxed/mutmut/issues/454) (Dec 2025): async functions got *synchronous* trampolines, giving "coroutine was never awaited". Fixed on master on 2026-02-15 by keeping the original signature, so `iscoroutinefunction` stays true.
- [#406](https://github.com/boxed/mutmut/issues/406) and [#525](https://github.com/boxed/mutmut/issues/525): the async-generator trampolines dropped `aclose()` and `athrow()`. Fixed in [#530](https://github.com/boxed/mutmut/commit/8799708c2fede4befff4648ca7693337cb9955db) (2026-06-15).
- [#578](https://github.com/boxed/mutmut/issues/578) (Sep 2026): fork-per-mutant **inherits dead thread pools** from the parent. An async test awaiting `run_in_executor` hangs until the deadline, so verdicts are recorded as timeouts. "On a FastAPI/asyncpg service this made 15 of 15 mutants of one function time out". Closed as fixed by PR #566 (process isolation, fork-safe runners). The documented workaround is `process_isolation = "forkserver"`: the main process never imports pytest or conftest; a fork server imports once and forks a worker per mutant.
- **Use mutmut ≥ 3.10.0.** If timeouts cluster in async functions that touch thread pools or HTTP clients, switch to `forkserver`. The measured run below had 2 timeouts out of 1,265; whether those are #578-type hangs was not investigated.

### Scoping

- `paths_to_mutate` / `source_paths`, plus `only_mutate` and `do_not_mutate` globs, select files. Positional patterns select functions: `mutmut run "kiln_ai.adapters.model_adapters.litellm_adapter*"`.
- `mutate_only_covered_lines = true` skips lines no test runs. It honours `# pragma: no cover`.
- `# pragma: no mutate`, `# pragma: no mutate block` and `start`/`end` exclude code by hand.
- **mutmut has no built-in "only lines changed since `<ref>`" filter.** It does use git, but to detect changed *non-Python* files. Changes to Python files are handled through the incremental cache, which re-tests only functions whose source changed. **Inference:** for "changed files", list the changed files in `only_mutate`, as LiteLLM's CI does by hand for one folder. For "changed lines", cosmic-ray's `cr-filter-git` is the ready-made tool.
- `type_check_command` drops mutants the type checker already catches (mypy or pyrefly; ty is not listed).

### Gotchas met while running it

1. **Editable installs shadow the sandbox.** mutmut copies sources into `mutants/` and needs that copy imported. Kiln's venv has `_editable_impl_kiln_ai.pth`, which puts `/home/user/Kiln/libs/core` on `sys.path`. The first attempt therefore imported the *unmutated* original, and the stats run failed with a confusing assertion error. LiteLLM documents the same trap in [`mutation-test.yml`](https://github.com/BerriAI/litellm/blob/main/.github/workflows/mutation-test.yml): "uv installs the project as editable by default, which puts the original source dir on sys.path via a .pth file and shadows the sandbox copy — so tests would never exercise the mutated code". LiteLLM's fix is `uv pip uninstall` and then a non-editable install, plus `PYTHONPATH=$workspace/mutants`. For this run, a `sitecustomize.py` on `PYTHONPATH` removed the editable source paths from `sys.path`.
2. **Create `mutants/` before Python starts.** If the directory is on `PYTHONPATH` before it exists, the import system caches the missing entry and `kiln_ai` is not found. LiteLLM's workflow also runs `mkdir -p mutants` first.
3. **Copy the root `conftest.py`.** Kiln's root conftest is not in mutmut's default `also_copy` list (`tests/`, `test/`, `setup.cfg`, `pyproject.toml`, lockfiles, `test*.py`), so add `also_copy = ["conftest.py"]`.
4. **Uninstall rerun plugins for the run.** LiteLLM removes `pytest-retry` ("Reruns are wrong for mutation testing anyway — rerunning a 'failed' mutant test would mask which mutants are killed"), and its `pyproject.toml` comment says the same about reruns. Kiln has no rerun plugin today, but a live tier that adds one must keep it out of mutation runs.
5. **coverage `relative_files`.** With `mutate_only_covered_lines`, LiteLLM needed `relative_files = false` (`.github/mutmut-coverage.rc`) or "mutmut generates zero mutants".

### Measured run on Kiln (2026-12-07)

Setup: a scratch copy of `libs/core/kiln_ai` and the root `conftest.py`, outside the repository. Kiln's `.venv` (Python 3.13.14) with mutmut 3.10.0 installed to a separate `--target` dir. 4 CPUs, 15 GB RAM.

```toml
[tool.mutmut]
source_paths = ["kiln_ai/"]
only_mutate = ["kiln_ai/adapters/model_adapters/litellm_adapter.py"]
pytest_add_cli_args_test_selection = [
  "kiln_ai/adapters/model_adapters/test_litellm_adapter.py",
  "kiln_ai/adapters/model_adapters/test_litellm_adapter_errors.py",
  "kiln_ai/adapters/model_adapters/test_litellm_adapter_streaming.py",
  "kiln_ai/adapters/model_adapters/test_litellm_adapter_tools.py",
]
pytest_add_cli_args = ["-p", "no:cacheprovider", "-q"]
also_copy = ["conftest.py"]
```

Run with `mutmut run --max-children 4`.

| | Value |
|---|---|
| Module | `litellm_adapter.py`: 1,378 lines, 38 `def`s (13 `async def`) |
| Baseline test run (serial) | 257 passed, 1,009 skipped (paid) in 6.1 s, 9.2 s wall |
| Mutant generation | 7.6 s |
| Mutants | 1,265 |
| Wall time, whole run | **250 s** (5.9 mutants/s) |
| Killed / survived / timeout / no tests | 1,016 / 246 / 2 / 1 (80.3 % killed) |
| Functions with the most mutants | `build_extra_body` 149, `_run_model_turn` 130, `build_completion_kwargs` 115, `_run_turns` 112, `_run_tool_call` 98, `litellm_message_to_trace_message` 76, `usage_from_response` 65 |

**Inference:** a full run over the whole `model_adapters/` package would plausibly take tens of minutes on CI hardware, not hours. LiteLLM budgets 350 minutes for "~15 files / ~7.5k LOC", but that runs against a much heavier proxy test suite.

## cosmic-ray

Source read: [sixty-north/cosmic-ray](https://github.com/sixty-north/cosmic-ray) at `be11371` (2026-11-26), installed version 8.9.0. Docs: [concepts.rst](https://github.com/sixty-north/cosmic-ray/blob/master/docs/source/concepts.rst).

- **Model:** `cosmic-ray init config.toml session.sqlite` enumerates mutations into a SQLite session. `cosmic-ray exec` runs them, and the run can stop and resume. `cr-report`, `cr-html`, `cr-xml`, `cr-rate` and `cr-badge` read the session. "Sessions also allow for arbitrary post-facto analysis".
- **Each mutant runs the whole `test-command`**, an arbitrary shell command, with a `timeout`. The docs recommend `pytest -x` because "a single failing test case is sufficient to kill a mutant". There is no per-test selection.
- **Distributors:** `local` works "modifying an existing copy of the code in-place, running each test serially with no concurrency". `http` sends work to `cr-http-workers`, and each worker needs "its own copy of the code under test". **Never run the local distributor on the working tree.**
- **xdist and async:** `test-command` is a subprocess, so `-n auto` inside it works. Mutation is done on source text through parso, so async code needs no special handling. **Inference:** both are untested here.
- **Diff scoping:** `cr-filter-git` marks mutants outside the lines of `git diff -U0 <branch>` as skipped ([`tools/filters/git.py`](https://github.com/sixty-north/cosmic-ray/blob/master/src/cosmic_ray/tools/filters/git.py)). `cr-filter-pragma`, `cr-filter-operators` and `cr-filter-lines` filter by other criteria.
- **Measured on Kiln:** `cosmic-ray init` over `litellm_adapter.py` produced **925** mutation specs. At the roughly 9 s wall of one run of the four test files, a serial local run is about 925 × 7–9 s ≈ **1.8–2.3 h**, with `-x` cutting the killed mutants short. **Estimate only; `exec` was not run.**

## Comparing the kill sets of two suites

What "the replacement catches what the old suite caught" means here: for the same source and the same mutants, every mutant killed by the old tests is also killed by the new tests.

### Procedure with mutmut (tested)

1. Fix the source: the same commit, the same mutmut version and the same `disable_mutation_types`. Mutant names are then identical across runs.
2. Run A, the old suite: `mutants_dir = "mutants_old"` and `pytest_add_cli_args_test_selection = [old test files]`.
3. Run B, the new suite: `mutants_dir = "mutants_new"` and `pytest_add_cli_args_test_selection = [new test files]`. Point `PYTHONPATH` at the matching `mutants_*` dir.
4. Run `mutmut results --all true` for each. Note that `--all` takes a value (`@click.option("--all", default=False)` in `__main__.py`), so a bare `--all` does not work. Each line is `<mutant>: <status>`, where status is `killed`, `survived`, `timeout`, `no tests`, `suspicious`, `skipped` and so on. The same data is in `mutants*/…/<file>.meta` as `exit_code_by_key`.
5. Diff:

```python
def load(p):
    return dict(l.strip().rsplit(": ", 1) for l in open(p) if ": " in l)

old, new = load("results_old.txt"), load("results_new.txt")
assert old.keys() == new.keys()
dead = {"killed", "timeout"}
regressions = sorted(k for k in old if old[k] in dead and new[k] not in dead)
```

Demo (2026-12-07): old = all four `test_litellm_adapter*.py` files, new = `test_litellm_adapter.py` only. The new suite ran in 156 s, with 821 killed, 390 survived and 54 no tests. The diff reported **197 mutants killed only by the old suite**, mostly in `_run_tool_call` (56), `_run_model_turn` (33) and `litellm_message_to_trace_message` (32), and **0** killed only by the new suite. That is the expected answer, since the subset can't kill anything the full set doesn't.

### Caveats

- **Count timeouts as kills**, but re-run them with `forkserver` before trusting them (see #578).
- **A pytest internal error counts as a kill.** `src/mutmut/stats.py` maps exit code 3 to `"killed"  # internal error in pytest means a kill`. A mutant that breaks a fixture or conftest import is therefore "killed" by both suites without testing anything. Check a sample of kills unique to the new suite with `mutmut show <name>`.
- **"no tests"** in the new run means no new test reaches that line. This is a coverage gap, and it counts as a regression.
- **Equivalent mutants** survive both suites and don't affect the diff.
- **Mutating the old module only tests behaviour the old module had.** If the new tests are adapter-agnostic, run **both suites against the LiteLLM adapter**, with the new suite's `adapter` axis fixed to `litellm`, while it still exists. Mutants then live in `litellm_adapter.py`, and both suites can see them. A mutation run against the Pydantic AI adapter can't compare with the old suite, because the old tests don't call that code.
- **Hand-written "planned mutants"** fill the gap that random mutants leave. Revert the production half of each historical bug fix (found by the test-coverage-inventory subtopic), run both suites, and require the new suite to fail. This is the targeted-mutant idea behind Meta's ACH ([arXiv 2501.12862](https://arxiv.org/abs/2501.12862): "ACH generates relatively few mutants … Instead, it focuses on generating currently undetected faults that are specific to an issue of concern"). It is also LiteLLM's PR rule: "Prove it: mutate the behaviour, red. Restore, green. Put the mutation in the PR body" ([tests/AGENTS.md](https://github.com/BerriAI/litellm/blob/main/tests/AGENTS.md)).
- **Keep the noise down, as Google does.** Diff-based mutation testing at Google mutates only changed, covered lines, with one mutant per line and "arid" nodes such as logging suppressed. The median was "820 for traditional mutagenesis, 77 for 1-per-line selection, and only 7 for arid-1-per-line selection" per changelist ([Petrović et al., TSE 2021, arXiv 2102.11378](https://arxiv.org/abs/2102.11378v2); [ICSE-SEIP 2018](https://research.google/pubs/state-of-mutation-testing-at-google/)). For Kiln, mark logging and trace-building code `# pragma: no mutate` or use `disable_mutation_types` so that survivors are worth acting on.

## Prior art in CI: LiteLLM

[`.github/workflows/mutation-test.yml`](https://github.com/BerriAI/litellm/blob/main/.github/workflows/mutation-test.yml) (manual `workflow_dispatch`, "Intended cadence is roughly weekly"):

- mutmut 3.5.0 through `uv run --with`. Scope: `paths_to_mutate = ["litellm/proxy/management_endpoints/"]`, `tests_dir = ["tests/unit/proxy/management_endpoints/"]`, `mutate_only_covered_lines = true`.
- Job timeout of 350 min; the mutmut step has 300 min, so the report still uploads ("mutmut saves after every mutant result … so an interrupted run still scores the mutants it finished").
- `litellm/scripts/mutation_report.py` (477 lines) writes a Meta-ACH-style `mutation-report.md`: each survivor's function with `# MUTANT START/END` markers, the existing tests, and an instruction, "so an LLM agent has enough context to write killing tests". Nothing depends on the workflow ("Failures do not block anything").

**Recommendation for Kiln (inference):**

- Add a manually triggered or pre-merge mutation job for the migration PRs only, scoped to `libs/core/kiln_ai/adapters/model_adapters/`.
- Use it to gate each deletion of an old test file: the "killed by old only" set must be empty, or every entry must be justified by hand.
- Don't make it a per-PR check: even at 4 minutes, its value is in the comparison, not in the score.

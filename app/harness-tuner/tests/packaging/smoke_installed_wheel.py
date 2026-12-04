"""Build and install the tuner with its matching Kiln wheels, then verify the distribution.

Use `--dist` to select the folder containing one sdist and wheel. Pass
`--with-desktop` on a synced Kiln workspace interpreter to exercise the
installed CLI against a local desktop MCP role with an account-free client.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import NoReturn

REPO_ROOT = Path(__file__).resolve().parents[2]
FAKE_CLAUDE = Path(__file__).with_name("fake_claude.py")
# The demo project ships in the package, for `--demo-project`.
EXAMPLE_PROJECT = (
    REPO_ROOT / "src" / "kiln_harness_tuner" / "demo_project" / "Forum Moderation"
)
PROJECT_ID = "424242975950"
TASK_ID = "424242783061"
RUN_TIMEOUT_SECS = 600
# An install with a cold uv cache downloads every dependency.
COMMAND_TIMEOUT_SECS = 600

TOOL_NAME = "kiln-harness-tuner"
COMMANDS = ("harness-tuner",)
RETIRED_COMMANDS = (
    "harness-tuner-install-agents",
    "harness-tuner-gateway-mcp",
    "harness-tuner-skill-installer-mcp",
    "kiln_api_mcp",
)
# The sdist is the package source and its metadata. Hatchling adds
# `.gitignore` itself, so that a wheel built from the sdist keeps the same
# exclusions. A licence file joins them when the repository gets one.
SDIST_ENTRIES = frozenset(
    {"src", "pyproject.toml", "README.md", "PKG-INFO", ".gitignore"}
)
TUI_STYLESHEET = "kiln_harness_tuner/tui/tuner.tcss"
PACKAGE_DATA = ("src/kiln_harness_tuner/demo_project",)
RETIRED_PATHS = (
    "kiln_harness_tuner/agent_files/",
    "kiln_harness_tuner/agents/",
    "kiln_harness_tuner/gateway/",
    "kiln_harness_tuner/skill_installer/",
    "kiln_api_mcp/",
)
# Run on the tool's interpreter: the app imports, and names its stylesheet.
TUI_PROBE = (
    "import pathlib, kiln_harness_tuner.tui.entry, kiln_harness_tuner.tui.app as app;"
    " print(pathlib.Path(app.TunerApp.CSS_PATH).resolve())"
)
TAIL_LINES = 40


def fail(check: str, detail: str) -> NoReturn:
    raise SystemExit(f"FAILED: {check}: {detail}")


def ok(check: str) -> None:
    print(f"ok: {check}", flush=True)


def tail(text: str, lines: int = TAIL_LINES) -> str:
    return "\n".join(text.strip().splitlines()[-lines:]) or "(nothing)"


def output_of(proc: subprocess.CompletedProcess[str]) -> str:
    return (
        f"--- stdout (tail)\n{tail(proc.stdout)}\n"
        f"--- stderr (tail)\n{tail(proc.stderr)}"
    )


def run(
    check: str,
    argv: list[str],
    *,
    env: dict[str, str],
    cwd: Path,
    expect: int = 0,
    timeout: int = COMMAND_TIMEOUT_SECS,
) -> subprocess.CompletedProcess[str]:
    """Run argv, and fail `check` when it does not exit `expect`."""
    try:
        proc = subprocess.run(
            argv,
            env=env,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        fail(check, f"`{shlex.join(argv)}` ran for more than {timeout} s")
    if proc.returncode != expect:
        fail(
            check,
            f"`{shlex.join(argv)}` exited {proc.returncode}, not {expect}\n"
            + output_of(proc),
        )
    return proc


def git(*args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(REPO_ROOT), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        fail("git", "git is not on PATH; the script reads the checkout with it")
    if proc.returncode != 0:
        fail("git", f"`git {shlex.join(args)}` exited {proc.returncode}: {proc.stderr}")
    return proc.stdout


def built_files(dist: Path) -> tuple[Path, Path, str]:
    """The sdist, the wheel, and the version in the wheel's file name."""
    sdists = sorted(dist.glob("*.tar.gz"))
    wheels = sorted(dist.glob("*.whl"))
    if len(sdists) != 1 or len(wheels) != 1:
        fail(
            "dist",
            f"{dist} holds {len(sdists)} sdist(s) and {len(wheels)} wheel(s),"
            " not one of each; build into an empty folder",
        )
    # <name>-<version>-<python tag>-<abi tag>-<platform tag>.whl
    version = wheels[0].name.split("-")[1]
    return sdists[0], wheels[0], version


def check_sdist(sdist: Path) -> None:
    with tarfile.open(sdist) as tar:
        names = [PurePosixPath(name) for name in tar.getnames()]
    root = sdist.name.removesuffix(".tar.gz")
    outside = sorted(str(name) for name in names if name.parts[0] != root)
    if outside:
        fail("sdist", f"{sdist.name} has entries outside {root}/: {outside[:5]}")
    entries = {name.parts[1] for name in names if len(name.parts) > 1}
    extra = sorted(
        entry
        for entry in entries
        if entry not in SDIST_ENTRIES and not entry.startswith("LICENSE")
    )
    if extra:
        fail(
            "sdist",
            f"{sdist.name} ships {extra}; only {sorted(SDIST_ENTRIES)} and"
            " LICENSE* belong in it",
        )
    retired = [
        str(n)
        for n in names
        if str(n).removeprefix(root + "/src/").startswith(RETIRED_PATHS)
    ]
    if retired:
        fail("sdist", f"retired source still included: {retired[:5]}")
    ok(f"sdist has only the package source and metadata: {sorted(entries)}")


def check_wheel(wheel: Path, version: str) -> None:
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    retired = sorted(n for n in names if n.startswith(RETIRED_PATHS))
    if retired:
        fail("wheel", f"retired source still included: {retired[:5]}")
    tracked = [
        path.removeprefix("src/")
        for path in git("ls-files", "-z", "--", *PACKAGE_DATA).split("\0")
        if path
    ]
    missing = sorted({TUI_STYLESHEET, *tracked} - names)
    if missing:
        fail("wheel", f"{wheel.name} lacks {len(missing)} file(s): {missing[:10]}")
    tops = {name.split("/")[0] for name in names}
    allowed = {"kiln_harness_tuner", f"kiln_harness_tuner-{version}.dist-info"}
    extra = sorted(tops - allowed)
    if extra:
        fail("wheel", f"{wheel.name} ships {extra} (no tests/, no examples/)")
    ok(
        "wheel holds the demo project and app stylesheet"
        f" ({len(tracked)} tracked files) and only {', '.join(sorted(tops))}"
    )


def which(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        return fail("tools", f"`{name}` is not on PATH")
    return path


def base_env(uv: str) -> dict[str, str]:
    """The environment every command starts from.

    - `UV_CACHE_DIR` stays the outer one, so the dependencies come from the
      runner's cache while `HOME` is a temporary folder.
    - `UV_PYTHON` is this interpreter: the tool runs on the Python version
      under test, and uv downloads none.
    - `KILN_HARNESS_TUNER_HOME` is set per run, and `PYTHONPATH` and
      `PYTHONHOME` are dropped: either could put the checkout's code in
      front of the installed copy."""
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in {"KILN_HARNESS_TUNER_HOME", "PYTHONPATH", "PYTHONHOME"}
    }
    if not env.get("UV_CACHE_DIR"):
        cache = subprocess.run([uv, "cache", "dir"], capture_output=True, text=True)
        if cache.returncode != 0 or not cache.stdout.strip():
            fail("uv", f"`uv cache dir` failed: {cache.stderr}")
        env["UV_CACHE_DIR"] = cache.stdout.strip()
    env["UV_PYTHON"] = sys.executable
    return env


@dataclass(frozen=True)
class Tool:
    bin: Path  # the console scripts
    python: Path  # the tool's own interpreter

    def command(self, name: str) -> str:
        return str(self.bin / name)


def build_kiln_wheels(uv: str, tmp: Path, env: dict[str, str]) -> list[str]:
    folder = tmp / "kiln-wheels"
    for package in ("kiln-ai", "kiln-server", "kiln-mcp-server"):
        run(
            f"build {package}",
            [uv, "build", "--wheel", "--package", package, "--out-dir", str(folder)],
            env=env,
            cwd=REPO_ROOT,
        )
    return [
        arg for wheel in sorted(folder.glob("*.whl")) for arg in ("--with", str(wheel))
    ]


def install_tool(
    uv: str, wheel: Path, tmp: Path, env: dict[str, str], kiln_wheels: list[str]
) -> Tool:
    tool = Tool(bin=tmp / "bin", python=tmp / "tools" / TOOL_NAME / "bin" / "python")
    install_env = {
        **env,
        "HOME": str(tmp / "home"),
        "UV_TOOL_DIR": str(tmp / "tools"),
        "UV_TOOL_BIN_DIR": str(tool.bin),
    }
    run(
        "install",
        [uv, "tool", "install", *kiln_wheels, str(wheel)],
        env=install_env,
        cwd=tmp,
    )
    absent = [
        str(path)
        for path in (tool.python, *(tool.bin / name for name in COMMANDS))
        if not path.exists()
    ]
    if absent:
        fail("install", f"`uv tool install` did not make {absent}")
    ok(f"uv tool install {wheel.name}: {len(COMMANDS)} commands in {tool.bin}")
    return tool


def check_commands(
    tool: Tool,
    uvx: str,
    wheel: Path,
    tmp: Path,
    env: dict[str, str],
    kiln_wheels: list[str],
) -> None:
    cwd = tmp / "cwd"
    env = {**env, "HOME": str(tmp / "home")}
    for argv in (
        [tool.command("harness-tuner"), "--help"],
        [uvx, *kiln_wheels, "--from", str(wheel), "harness-tuner", "--help"],
    ):
        proc = run("--help", argv, env=env, cwd=cwd)
        if "usage:" not in proc.stdout:
            fail("--help", f"`{shlex.join(argv)}` printed no usage\n{output_of(proc)}")
    retired = [
        name
        for name in RETIRED_COMMANDS
        if (tool.bin / name).exists() or (tool.python.parent / name).exists()
    ]
    if retired:
        fail("console scripts", f"retired commands found: {retired}")
    ok("installed harness-tuner and uvx entry points")


def check_measurement_and_knowledge(tool: Tool, tmp: Path, env: dict[str, str]) -> None:
    probe = """
from importlib.metadata import version
from pathlib import Path
import sys
from types import SimpleNamespace
import kiln_ai, kiln_server, kiln_mcp_server, kiln_harness_tuner
from kiln_harness_tuner.analysis import ScoreSpec, compare_score
from kiln_harness_tuner.tie import agreed_stance, knowledge_of
from kiln_harness_tuner.smells.detectors import DETECTORS
from kiln_mcp_server.skill_checks.knowledge_schema import default_root

assert kiln_harness_tuner.__version__ == version("kiln-harness-tuner")
for package in (kiln_ai, kiln_server, kiln_mcp_server, kiln_harness_tuner):
    assert Path(package.__file__).resolve().is_relative_to(sys.prefix), package
knowledge = knowledge_of(SimpleNamespace())
assert knowledge and knowledge.root == default_root()
assert agreed_stance(knowledge, "remove-or-scope-tools", "remove-or-scope-tools", "tool_config").keep
assert not agreed_stance(knowledge, "remove-or-scope-tools", "remove-or-scope-tools", "rag").keep
assert len(DETECTORS) == 12
row = compare_score(ScoreSpec("correct", "pass_fail", "higher_is_better"), [0] * 6, [1] * 6)
assert row.significant and row.p_value == 0.03125
"""
    run(
        "installed measurements and knowledge",
        [str(tool.python), "-I", "-c", probe],
        env=env,
        cwd=tmp / "cwd",
    )
    ok(
        "paired comparison, detector registry, and technique stances from the installed Kiln wheels"
    )


def check_tui(tool: Tool, tmp: Path, env: dict[str, str]) -> None:
    """The terminal app imports from the installed wheel, and its stylesheet
    is a file of the installed package. The runs below are piped, so they
    never start the app."""
    check = "tui"
    proc = run(
        check,
        [str(tool.python), "-P", "-c", TUI_PROBE],
        env={**env, "HOME": str(tmp / "home")},
        cwd=tmp / "cwd",
    )
    stylesheet = Path(proc.stdout.strip())
    installed = (tmp / "tools" / TOOL_NAME).resolve()
    if installed not in stylesheet.parents:
        fail(check, f"the app's stylesheet is {stylesheet}, not under {installed}")
    if not stylesheet.is_file():
        fail(check, f"the app's stylesheet {stylesheet} is not a file")
    ok(
        "import kiln_harness_tuner.tui.entry and .app,"
        f" with its stylesheet {stylesheet.name}"
    )


def write_fake_claude(fakebin: Path, python: Path) -> None:
    fakebin.mkdir(exist_ok=True)
    claude = fakebin / "claude"
    claude.write_text(
        f"#!{python}\n" + FAKE_CLAUDE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    claude.chmod(0o755)


def check_shared_role(tool: Tool, tmp: Path) -> None:
    selected = "app/harness-tuner/tests/packaging/test_candidate_desktop_cli.py::test_installed_wheel_on_real_desktop"
    native = run(
        "installed shared-role preflight",
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-o",
            "addopts=",
            "-p",
            "no:cacheprovider",
            selected,
        ],
        cwd=REPO_ROOT.parents[1],
        env={
            "HOME": str(tmp / "home"),
            "PATH": os.defpath,
            "PYTHON_DOTENV_DISABLED": "1",
            "KILN_SKIP_MODELS_DEV": "true",
            "KILN_SKIP_REMOTE_MODEL_LIST": "true",
            "LITELLM_LOCAL_MODEL_COST_MAP": "true",
            "KILN_TEST_TUNER_WHEEL_PYTHON": str(tool.python),
        },
        timeout=RUN_TIMEOUT_SECS,
    )
    if "2 passed" not in native.stdout:
        fail("installed shared-role preflight", output_of(native))
    ok(
        "installed shared-role preflight: canonical skill, allowed ping and denied project listing without a gateway launcher"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--dist", type=Path, required=True, help="the folder `uv build` wrote"
    )
    parser.add_argument(
        "--with-desktop",
        action="store_true",
        help="also test the wheel with a local desktop server using the synced workspace interpreter",
    )
    args = parser.parse_args(argv)
    print(f"smoke: Python {sys.version.split()[0]} at {sys.executable}", flush=True)
    uv, uvx = which("uv"), which("uvx")
    if not EXAMPLE_PROJECT.is_dir():
        fail("example", f"no Kiln project at {EXAMPLE_PROJECT}")
    sdist, wheel, version = built_files(args.dist.resolve())
    check_sdist(sdist)
    check_wheel(wheel, version)
    with tempfile.TemporaryDirectory(
        prefix="harness-tuner-smoke-", ignore_cleanup_errors=True
    ) as name:
        tmp = Path(name).resolve()
        (tmp / "cwd").mkdir()
        (tmp / "home").mkdir()
        env = base_env(uv)
        constraints = tmp / "release-constraints.txt"
        run(
            "export locked third-party dependencies",
            [
                uv,
                "export",
                "--locked",
                "--package",
                TOOL_NAME,
                "--no-dev",
                "--no-emit-workspace",
                "--no-hashes",
                "--output-file",
                str(constraints),
            ],
            env=env,
            cwd=REPO_ROOT,
        )
        env["UV_CONSTRAINT"] = str(constraints)
        kiln_wheels = build_kiln_wheels(uv, tmp, env)
        tool = install_tool(uv, wheel, tmp, env, kiln_wheels)
        check_commands(tool, uvx, wheel, tmp, env, kiln_wheels)
        check_measurement_and_knowledge(tool, tmp, env)
        check_tui(tool, tmp, env)
        if args.with_desktop:
            check_shared_role(tool, tmp)
    print("smoke: passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

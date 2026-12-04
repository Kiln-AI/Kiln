"""The properties of the documentation a reviewer cannot hold by reading.

The flags have their own guard: `test_cli_reference.py` holds `docs/cli.md`
to the argparse definitions of the public commands.

**Every internal link resolves.** A document that links to a file which does
not exist is broken, and the mistake this repository is most likely to make is
linking forward to a document a later phase writes. The link check covers
`docs/` **and the documents at the repository root**: `README.md` is almost
entirely links into `docs/`, and a misspelling there is invisible to a check
that reads `docs/` alone and broken for every reader.

**The install sample names every console script.** `docs/install.md` shows
the line `uv tool install .` prints. A script added to `[project.scripts]`
and not to that line is a stale document.

**No retired command or install form comes back.** The commands lost their
`kiln-` prefix, a run stopped needing a checkout, and the loop agents'
instructions left `.agents/`. A document that still names an old form tells
the reader to type something that no longer works, and a reader copies
commands. This check reads every document a user or a contributor meets.
"""

from __future__ import annotations

import os
import re
import subprocess
import tomllib
from pathlib import Path, PurePosixPath

import pytest


def resolve_link(base: Path, target: str, inside: Path) -> Path | None:
    """The path `target` names, read from a file in `base`, when it exists
    inside `inside` and is spelled EXACTLY as it is on disk. Else None.

    `Path.exists()` asks the filesystem, and some answer case-insensitively,
    so a link can pass for its author and 404 on a case-sensitive checkout.
    Each part is checked against its parent's real directory listing instead.
    A target that climbs out of `inside` resolves for nobody else, so it is
    refused. `tests/test_docs.py` uses the same rule for the documentation."""
    current = base.resolve()
    for part in PurePosixPath(target).parts:
        if part == ".":
            continue
        if part == "..":
            current = current.parent
            continue
        if part.startswith("/"):
            return None  # an absolute link cannot resolve from a document
        try:
            names = os.listdir(current)
        except OSError:
            return None
        if part not in names:
            return None
        current = current / part
    if not current.is_relative_to(inside.resolve()):
        return None
    return current


REPO_ROOT = Path(__file__).resolve().parents[1]
KILN_ROOT = REPO_ROOT.parents[1]
DOCS_ROOT = REPO_ROOT / "docs"

# Inline markdown links. Reference-style links are not used in this tree; if
# one is ever added, it is invisible here rather than wrongly reported, which
# is why `test_docs_tree_is_not_empty` guards the whole file.
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")

EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "//")

# The documents outside `docs/` that readers and agents meet first. Named, not
# globbed: a glob over the root would silently pick up whatever a future phase
# drops there, and this list is a claim about which files are load-bearing.
ROOT_DOCS = (
    "README.md",
    "AGENTS.md",
)


# The maintenance skill of the knowledge system, and the backlog it adds to.
# Globbed, because a template or a reference file added to the skill is a
# document a coding agent follows.
MAINTENANCE_GLOB = ".agents/skills/knowledge-maintenance/**/*.md"
BACKLOG = "specs/backlog.md"

# A template links documents of a knowledge tree by a placeholder id, such as
# `../levers/{{LEVER_ID}}.md`. Such a link names no file until an author fills
# it, and the template test (`test_knowledge.py`) checks the filled document.
PLACEHOLDER = "{{"


# The user-facing documents outside the link-checked set. The retired-form
# check reads these as well.
USER_DOCS = (
    "CONTRIBUTING.md",
    "examples/moderation/README.md",
)

# Forms the documents must not name any more, each with what replaced it.
RETIRED_FORMS = {
    "an old `kiln-harness-tuner-…` command (now `harness-tuner-…`)": re.compile(
        r"kiln-harness-tuner-(?:install-agents|gateway-mcp|gateway-hook"
        r"|skill-installer-mcp)\b"
    ),
    "`uv run --project` (a run starts its MCP servers as `<python> -P -m`)": (
        re.compile(r"uv run --project")
    ),
    "`uv tool install .` (now `uv tool install harness-tuner`)": re.compile(
        r"uv tool install \.(?![\w/])"
    ),
    "`.agents/AGENTS.md` (now `src/kiln_harness_tuner/agent_files/AGENTS.md`)": (
        re.compile(r"\.agents/AGENTS\.md")
    ),
}


def doc_files() -> list[Path]:
    """The documentation tree."""
    return sorted(DOCS_ROOT.rglob("*.md"))


def maintenance_files() -> list[Path]:
    """The maintenance skill and the backlog."""
    return [REPO_ROOT / BACKLOG]


def linked_files() -> list[Path]:
    """Every document whose links are checked: the tree, plus ROOT_DOCS, the
    maintenance skill and the backlog."""
    return [REPO_ROOT / name for name in ROOT_DOCS] + maintenance_files() + doc_files()


def user_docs() -> list[Path]:
    """Every document the retired-form check reads: the link-checked set,
    plus USER_DOCS."""
    return linked_files() + [REPO_ROOT / name for name in USER_DOCS]


def test_docs_tree_is_not_empty():
    """The guard that stops the other checks passing vacuously.

    A docs test over an empty tree reports success forever: the link check
    finds no broken link in no file."""
    assert DOCS_ROOT.is_dir(), f"{DOCS_ROOT} does not exist"
    assert len(doc_files()) >= 8, (
        "the docs tree has fewer files than the reference set this test was"
        f" written for: {[p.name for p in doc_files()]}"
    )


def test_the_root_documents_are_link_checked():
    """The link check's own coverage, asserted rather than assumed.

    `test_every_internal_link_resolves` is parametrised over `linked_files()`.
    If that helper ever narrows back to the docs tree, every root-document
    parameter disappears and the suite goes green with fewer cases — a
    coverage loss that reads exactly like a passing run."""
    # Resolved paths, never basenames: a future `docs/README.md` would satisfy
    # a basename comparison with the root pair dropped from the set, which is
    # the exact coverage loss this test exists to catch.
    checked = {path.resolve() for path in linked_files()}
    missing = [
        name for name in ROOT_DOCS if (REPO_ROOT / name).resolve() not in checked
    ]
    assert not missing, (
        f"root documents outside the link check: {missing}. README.md is"
        " almost entirely links into docs/, and nothing else reads them."
    )
    for name in ROOT_DOCS:
        assert (REPO_ROOT / name).is_file(), f"{name} does not exist"
    for name in (BACKLOG,):
        assert (REPO_ROOT / name).is_file(), f"{name} does not exist"
        assert (REPO_ROOT / name).resolve() in checked, f"{name} is not link-checked"


def resolve_inside_the_repository(base: Path, target: str) -> Path | None:
    """The path `target` names, read from a file in `base`, when it exists
    inside this repository and is spelled EXACTLY as it is on disk. Else None.

    Two failures, both of which are green for the author and broken for every
    reader.

    `Path.exists()` asks the filesystem, and this one answers
    case-insensitively — so `](ARCHITECTURE.md)` passes on the machine the
    document was written on and 404s on a case-sensitive one. Each component
    is checked against its parent's real directory listing instead, which is
    the only spelling a web renderer or a Linux checkout will accept.

    And a target that climbs OUT of the repository resolves here and exists
    for nobody else. A `../..` link to a file next to the checkout works for
    its author and for no other reader."""
    # The knowledge checks resolve their links with the same rule.
    return resolve_link(base, target, KILN_ROOT)


def git_ignored(paths: list[Path]) -> set[Path]:
    """The members of `paths` that git ignores in this checkout.

    A link into an ignored path resolves on its author's machine and in no
    other checkout: CI clones the repository, and an ignored file is never in
    the clone. A tracked file is never reported, even under an ignored
    pattern, so it stays a valid target. Outside a git checkout no file can
    be ignored, and the answer is empty."""
    names = "".join(f"{path.relative_to(KILN_ROOT).as_posix()}\0" for path in paths)
    try:
        result = subprocess.run(
            ["git", "check-ignore", "-z", "--stdin"],
            cwd=KILN_ROOT,
            input=names,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return set()
    # 0: some path is ignored. 1: none is. Anything else: not a git checkout.
    if result.returncode not in (0, 1):
        return set()
    return {KILN_ROOT / name for name in result.stdout.split("\0") if name}


def test_git_ignored_reports_ignored_paths_and_not_tracked_ones():
    """The guard that stops the ignored-link check passing vacuously: a broken
    `git check-ignore` call would report nothing, and every link would pass."""
    ignored = REPO_ROOT / ".specs_skill_state" / "tasks" / "a-task.md"
    reviews = REPO_ROOT / "reviews" / "a-review.md"
    tracked = REPO_ROOT / "docs" / "agents.md"
    assert git_ignored([ignored, reviews, tracked]) == {ignored, reviews}


@pytest.mark.parametrize(
    "path", linked_files(), ids=lambda p: p.relative_to(REPO_ROOT).as_posix()
)
def test_every_internal_link_resolves(path: Path):
    """Relative links point at files that exist, spelled as they are on disk,
    and that git does not ignore.

    An `#anchor` suffix is stripped before resolution: this checks that the
    file is there, not that the heading is."""
    broken: list[str] = []
    resolved: dict[Path, list[str]] = {}
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for target in LINK_RE.findall(line):
            if target.startswith(EXTERNAL_PREFIXES) or target.startswith("#"):
                continue
            if PLACEHOLDER in target:
                continue
            bare = target.split("#", 1)[0]
            found = resolve_inside_the_repository(path.parent, bare)
            if found is None:
                broken.append(
                    f"line {lineno}: {target} -> "
                    f"{(path.parent / bare).resolve()} (not found, spelled"
                    " differently on disk, or outside this repository)"
                )
            else:
                resolved.setdefault(found, []).append(f"line {lineno}: {target}")
    for found in sorted(git_ignored(list(resolved))):
        broken.extend(
            f"{where} -> {found} (git-ignored: no other checkout has it)"
            for where in resolved[found]
        )
    assert not broken, f"{path.relative_to(REPO_ROOT)} has broken links:\n" + "\n".join(
        broken
    )


def test_the_retired_form_check_reads_every_user_document():
    """The scan's coverage, asserted for the same reason as the link check's:
    a narrowed set passes with fewer cases and reads as green."""
    scanned = {path.resolve() for path in user_docs()}
    for name in (
        *ROOT_DOCS,
        *USER_DOCS,
        "CONTRIBUTING.md",
        "examples/moderation/README.md",
    ):
        assert (REPO_ROOT / name).is_file(), f"{name} does not exist"
        assert (REPO_ROOT / name).resolve() in scanned, f"{name} is not scanned"


@pytest.mark.parametrize(
    "path", user_docs(), ids=lambda p: p.relative_to(REPO_ROOT).as_posix()
)
def test_docs_name_no_retired_command(path: Path):
    hits = [
        f"line {lineno}: {what}: {line.strip()}"
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        for what, pattern in RETIRED_FORMS.items()
        if pattern.search(line)
    ]
    assert not hits, f"{path.relative_to(REPO_ROOT)} names retired forms:\n" + (
        "\n".join(hits)
    )


# The summary line `uv tool install .` prints, as `docs/install.md` shows it.
INSTALLED_LINE_RE = re.compile(r"^Installed (\d+) executables?: (.+)$", re.MULTILINE)


def test_install_doc_lists_every_console_script():
    """`docs/install.md` shows the line `uv tool install .` prints. `uv` names
    every `[project.scripts]` entry on it, sorted, so a script added to
    `pyproject.toml` and not to the sample is a stale document."""
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    scripts = tomllib.loads(pyproject)["project"]["scripts"]
    install = (DOCS_ROOT / "install.md").read_text(encoding="utf-8")
    lines = INSTALLED_LINE_RE.findall(install)
    assert len(lines) == 1, f"expected one `Installed N executables:` line: {lines}"
    count, names = lines[0]
    assert names.split(", ") == sorted(scripts)
    assert int(count) == len(scripts)


# The role table of `docs/agents.md`: a row's first cell is the role in
# backticks. Its first line says how many roles there are, in words.
AGENTS_DOC = DOCS_ROOT / "agents.md"
ROLE_ROW_RE = re.compile(r"^\| `([a-z_]+)`", re.MULTILINE)
ROLE_SECTION_RE = re.compile(r"^## `([a-z_]+)`$", re.MULTILINE)
COUNT_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve"
    " thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split()


def agent_roles() -> set[str]:
    """The roles the dispatcher can run: the keys of its timeout table, less
    the lane check, which is not a role."""
    from kiln_harness_tuner.dispatch.claude_cli import AGENT_TIMEOUTS_SECS

    return set(AGENT_TIMEOUTS_SECS) - {"preflight"}


def test_every_role_has_a_row_and_a_section_in_agents_md():
    """`docs/agents.md` is where a reader whose run went wrong looks for the
    agent to blame. When the code dispatches a role that the page leaves
    out, that reader cannot find the role. Only the role table counts: the
    entry-file table under it cannot satisfy the check."""
    text = AGENTS_DOC.read_text(encoding="utf-8")
    head = text.split("\n## ", 1)[0]
    role_table = head.split("\n| Agent |", 1)[1].split("\n\n", 1)[0]
    rows = set(ROLE_ROW_RE.findall(role_table))
    sections = set(ROLE_SECTION_RE.findall(text))
    roles = agent_roles()
    assert rows == roles, (
        f"role table of docs/agents.md: missing {sorted(roles - rows)},"
        f" unknown {sorted(rows - roles)}"
    )
    assert sections == roles, (
        f"role sections of docs/agents.md: missing {sorted(roles - sections)},"
        f" unknown {sorted(sections - roles)}"
    )
    first_line = text.splitlines()[2]
    word = COUNT_WORDS[len(roles)].capitalize()
    assert first_line.startswith(f"{word} agent roles."), (
        f"docs/agents.md says {first_line.split('.')[0]!r}; the code has"
        f" {len(roles)} roles"
    )


# The two layout blocks: the root `AGENTS.md` (`## Layout`) and
# `docs/architecture.md` section 13. Each names a package directory as an
# indented `<name>/` at the start of a line.
LAYOUT_BLOCKS = {
    "AGENTS.md": "## Layout",
    "docs/architecture.md": "## 13. Layout",
}
PACKAGE_ROOT = REPO_ROOT / "src" / "kiln_harness_tuner"


def layout_block(name: str) -> str:
    """The first fenced block after the layout heading of `name`, up to
    `src/kiln_api_mcp/`, so that a line under `tests/` (such as `tui/`)
    does not count."""
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    after = text.split(f"\n{LAYOUT_BLOCKS[name]}\n", 1)[1]
    return after.split("```", 2)[1].split("\nsrc/kiln_api_mcp/", 1)[0]


def package_directories() -> list[str]:
    return sorted(
        p.name
        for p in PACKAGE_ROOT.iterdir()
        if p.is_dir()
        and not p.name.startswith(("__", "."))
        and any(f.is_file() and "__pycache__" not in f.parts for f in p.rglob("*"))
    )


@pytest.mark.parametrize("name", sorted(LAYOUT_BLOCKS))
def test_each_package_directory_is_in_the_layout_block(name: str):
    """A layout block that leaves out a package makes a contributor look for
    it by hand. A contributor who adds a package then sees no line to
    follow. Each directory of `src/kiln_harness_tuner/` has a line in both
    blocks."""
    assert len(package_directories()) >= 7, package_directories()
    block = layout_block(name)
    missing = [
        d
        for d in package_directories()
        if not re.search(rf"^ +{re.escape(d)}/ ", block, re.MULTILINE)
    ]
    assert not missing, f"{name}: the layout block has no line for {missing}"

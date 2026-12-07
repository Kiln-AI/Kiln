"""Monthly commit / author stats for vercel-labs/ai-python (main), plus all-branch counts.

Usage: python V_py_git_history.py /home/user/hist/vercel-labs_ai-python > data/V_py_raw_git_history.txt
"""

import collections
import subprocess
import sys


def log(repo: str, *args: str) -> list[list[str]]:
    out = subprocess.run(
        [
            "git",
            "-C",
            repo,
            "log",
            "--format=%H%x09%ad%x09%an%x09%ae%x09%s",
            "--date=format:%Y-%m",
            *args,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [line.split("\t", 4) for line in out.splitlines() if line]


def main() -> None:
    repo = sys.argv[1]
    rows = log(repo, "origin/main")
    print(f"main commits total: {len(rows)}")
    by_month: dict[str, list[list[str]]] = collections.defaultdict(list)
    for r in rows:
        by_month[r[1]].append(r)
    print("\nmonth | commits | distinct authors | top authors")
    for m in sorted(by_month):
        c = collections.Counter(r[2] for r in by_month[m])
        print(
            f"{m} | {len(by_month[m])} | {len(c)} | "
            + ", ".join(f"{a} {n}" for a, n in c.most_common(5))
        )
    total = collections.Counter(r[2] for r in rows)
    domains = collections.Counter(r[3].split("@")[-1] for r in rows)
    print("\nauthors on main (all time):")
    for a, n in total.most_common():
        print(f"  {a}: {n} ({100 * n / len(rows):.1f}%)")
    print("\nauthor email domains on main:", dict(domains.most_common()))
    allb = log(repo, "--all")
    print(
        f"\ncommits on all refs: {len(allb)}; authors on all refs: {len({r[2] for r in allb})}"
    )
    first = min(r[1] for r in rows)
    print("first month on main:", first)


main()

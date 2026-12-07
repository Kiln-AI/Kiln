"""Writes GitHub issue/PR search counts, shields.io star counts and repo metadata for the
second group of compared repos.

The sandbox cannot call api.github.com or img.shields.io, so each URL below was fetched through
the Exa web_fetch tool on 2026-12-07 and its value is transcribed here verbatim. Search URLs
come from gh_search_url.py; only `total_count` is kept, and every response had
`incomplete_results: false`.

strands-agents/harness-sdk is the renamed strands-agents/sdk-python: both API paths return repo
id 983715534 with full_name strands-agents/harness-sdk.
"""

import csv
import json
import urllib.parse
from pathlib import Path

D = Path(__file__).resolve().parent.parent / "data"
DATE = "2026-12-07"
SEARCH_PREFIX = "https://api.github.com/search/issues?per_page=1&q=repo:"

COUNTS = {
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20created:2026-06-07..2026-12-07": 1137,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20created:2026-06-07..2026-12-07%20is:closed": 722,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20created:2026-08-01..2026-09-30": 492,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20created:2026-08-01..2026-09-30%20comments:0": 6,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20created:2026-08-01..2026-09-30%20is:closed": 329,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20created:2026-09-07..2026-09-13": 77,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-09-14": 38,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-10-13": 47,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20is:closed": 10099,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20is:open": 655,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20is:open%20created:2026-06-07..2026-11-07%20comments:0": 4,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20is:open%20label:bug%20created:%3C2026-11-07": 380,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20regression%20in:title%2Cbody%20created:2026-06-07..2026-12-07": 217,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20windows%20in:title%20created:2026-06-07..2026-12-07": 15,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:issue%20windows%20in:title%20is:open": 8,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:pr%20created:2026-06-07..2026-12-07": 2883,
    "https://api.github.com/search/issues?per_page=1&q=repo:langchain-ai/langchain%20is:pr%20is:merged%20merged:2026-06-07..2026-12-07": 1241,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20created:2026-06-07..2026-12-07": 482,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20created:2026-06-07..2026-12-07%20is:closed": 82,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20created:2026-08-01..2026-09-30": 134,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20created:2026-08-01..2026-09-30%20comments:0": 41,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20created:2026-08-01..2026-09-30%20is:closed": 27,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20created:2026-09-07..2026-09-13": 10,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-09-14": 2,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-10-13": 2,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20is:closed": 7113,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20is:open": 480,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20is:open%20created:2026-06-07..2026-11-07%20comments:0": 106,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20is:open%20label:bug%20created:%3C2026-11-07": 127,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20regression%20in:title%2Cbody%20created:2026-06-07..2026-12-07": 74,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20windows%20in:title%20created:2026-06-07..2026-12-07": 4,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:issue%20windows%20in:title%20is:open": 4,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:pr%20created:2026-06-07..2026-12-07": 2188,
    "https://api.github.com/search/issues?per_page=1&q=repo:run-llama/llama_index%20is:pr%20is:merged%20merged:2026-06-07..2026-12-07": 213,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20created:2026-06-07..2026-12-07": 1105,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20created:2026-06-07..2026-12-07%20is:closed": 523,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20created:2026-08-01..2026-09-30": 271,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20created:2026-08-01..2026-09-30%20comments:0": 109,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20created:2026-08-01..2026-09-30%20is:closed": 167,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20created:2026-09-07..2026-09-13": 19,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-09-14": 6,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-10-13": 8,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20is:closed": 1377,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20is:open": 819,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20is:open%20created:2026-06-07..2026-11-07%20comments:0": 178,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20is:open%20label:bug%20created:%3C2026-11-07": 173,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20regression%20in:title%2Cbody%20created:2026-06-07..2026-12-07": 75,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20windows%20in:title%20created:2026-06-07..2026-12-07": 5,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:issue%20windows%20in:title%20is:open": 4,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:pr%20created:2026-06-07..2026-12-07": 2932,
    "https://api.github.com/search/issues?per_page=1&q=repo:strands-agents/harness-sdk%20is:pr%20is:merged%20merged:2026-06-07..2026-12-07": 1673,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20created:2026-06-07..2026-12-07": 112,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20created:2026-06-07..2026-12-07%20is:closed": 99,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20created:2026-08-01..2026-09-30": 36,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20created:2026-08-01..2026-09-30%20comments:0": 13,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20created:2026-08-01..2026-09-30%20is:closed": 36,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20created:2026-09-07..2026-09-13": 4,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-09-14": 1,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-10-13": 1,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20is:closed": 748,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20is:open": 13,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20is:open%20created:2026-06-07..2026-11-07%20comments:0": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20is:open%20label:bug%20created:%3C2026-11-07": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20regression%20in:title%2Cbody%20created:2026-06-07..2026-12-07": 20,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20windows%20in:title%20created:2026-06-07..2026-12-07": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:issue%20windows%20in:title%20is:open": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:pr%20created:2026-06-07..2026-12-07": 704,
    "https://api.github.com/search/issues?per_page=1&q=repo:567-labs/instructor%20is:pr%20is:merged%20merged:2026-06-07..2026-12-07": 133,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20created:2026-06-07..2026-12-07": 7,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20created:2026-06-07..2026-12-07%20is:closed": 7,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20created:2026-08-01..2026-09-30": 3,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20created:2026-08-01..2026-09-30%20comments:0": 2,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20created:2026-08-01..2026-09-30%20is:closed": 3,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20created:2026-09-07..2026-09-13": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-09-14": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-10-13": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20is:closed": 15,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20is:open": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20is:open%20created:2026-06-07..2026-11-07%20comments:0": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20is:open%20label:bug%20created:%3C2026-11-07": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20regression%20in:title%2Cbody%20created:2026-06-07..2026-12-07": 1,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20windows%20in:title%20created:2026-06-07..2026-12-07": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:issue%20windows%20in:title%20is:open": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:pr%20created:2026-06-07..2026-12-07": 208,
    "https://api.github.com/search/issues?per_page=1&q=repo:vercel-labs/ai-python%20is:pr%20is:merged%20merged:2026-06-07..2026-12-07": 166,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20created:2026-06-07..2026-12-07": 17,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20created:2026-06-07..2026-12-07%20is:closed": 1,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20created:2026-08-01..2026-09-30": 4,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20created:2026-08-01..2026-09-30%20comments:0": 4,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20created:2026-08-01..2026-09-30%20is:closed": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20created:2026-09-07..2026-09-13": 1,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-09-14": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20created:2026-09-07..2026-09-13%20closed:%3C%3D2026-10-13": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20is:closed": 29,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20is:open": 78,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20is:open%20created:2026-06-07..2026-11-07%20comments:0": 15,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20is:open%20label:bug%20created:%3C2026-11-07": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20regression%20in:title%2Cbody%20created:2026-06-07..2026-12-07": 1,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20windows%20in:title%20created:2026-06-07..2026-12-07": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:issue%20windows%20in:title%20is:open": 0,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:pr%20created:2026-06-07..2026-12-07": 145,
    "https://api.github.com/search/issues?per_page=1&q=repo:andrewyng/aisuite%20is:pr%20is:merged%20merged:2026-06-07..2026-12-07": 71,
}

# shields.io `value` field, keyed by repo.
STARS = {
    "langchain-ai/langchain": "150k",
    "run-llama/llama_index": "53k",
    "strands-agents/harness-sdk": "9.4k",
    "567-labs/instructor": "14k",
    "vercel-labs/ai-python": "212",
    "andrewyng/aisuite": "16k",
}

# Fields from https://api.github.com/repos/OWNER/REPO. open_issues_count includes open PRs.
META = {
    "langchain-ai/langchain": {
        "created_at": "2022-10-17T02:58:36Z",
        "stargazers_count": 150455,
        "forks_count": 25247,
        "open_issues_count": 814,
        "archived": False,
        "pushed_at": "2026-12-07T02:05:31Z",
        "default_branch": "master",
    },
    "run-llama/llama_index": {
        "created_at": "2022-11-02T04:24:54Z",
        "stargazers_count": 53137,
        "forks_count": 8732,
        "open_issues_count": 1688,
        "archived": False,
        "pushed_at": "2026-12-04T20:19:36Z",
        "default_branch": "main",
    },
    "strands-agents/harness-sdk": {
        "created_at": "2025-05-14T19:59:51Z",
        "stargazers_count": 9405,
        "forks_count": 1620,
        "open_issues_count": 1460,
        "archived": False,
        "pushed_at": "2026-12-04T22:49:29Z",
        "default_branch": "main",
        "id": 983715534,
        "renamed_from": "strands-agents/sdk-python",
    },
    "567-labs/instructor": {
        "created_at": "2023-06-14T10:42:23Z",
        "stargazers_count": 14168,
        "forks_count": 1442,
        "open_issues_count": 122,
        "archived": False,
        "pushed_at": "2026-12-03T23:33:30Z",
        "default_branch": "main",
    },
    "vercel-labs/ai-python": {
        "created_at": "2026-01-16T00:02:23Z",
        "stargazers_count": 212,
        "forks_count": 31,
        "open_issues_count": 16,
        "archived": False,
        "pushed_at": "2026-12-04T19:41:54Z",
        "default_branch": "main",
    },
    "andrewyng/aisuite": {
        "created_at": "2024-06-30T20:07:46Z",
        "stargazers_count": 16449,
        "forks_count": 1753,
        "open_issues_count": 190,
        "archived": False,
        "pushed_at": "2026-09-18T23:01:44Z",
        "default_branch": "main",
    },
}


def split_search_url(url: str) -> tuple[str, str]:
    repo_and_query = urllib.parse.unquote(url.removeprefix(SEARCH_PREFIX))
    repo, query = repo_and_query.split(" ", 1)
    return repo, query


def stars_to_int(value: str) -> int:
    multipliers = {"k": 1_000, "m": 1_000_000}
    suffix = value[-1].lower()
    if suffix in multipliers:
        return round(float(value[:-1]) * multipliers[suffix])
    return int(value)


def main() -> None:
    with open(D / "X_gh_search_counts.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["repo", "query", "total_count", "source_url"])
        for url, count in COUNTS.items():
            repo, query = split_search_url(url)
            w.writerow([repo, query, count, url])

    with open(D / "X_github_stars_current.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["repo", "date", "stars", "source"])
        for repo, value in STARS.items():
            url = f"https://img.shields.io/github/stars/{repo}.json"
            w.writerow([repo, DATE, stars_to_int(value), f"{url} (rounded)"])

    meta = {
        repo: {
            **fields,
            "source": f"https://api.github.com/repos/{repo}",
            "fetched": DATE,
        }
        for repo, fields in META.items()
    }
    (D / "X_github_repo_meta.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    main()

"""GitHub issue-search queries for vercel/ai (same set as data/X_gh_search_counts.tsv, plus breaking-change and
provider-specific queries). URLs fetched through Exa web_fetch (api.github.com is blocked from the sandbox);
only total_count is read. Results are transcribed into data/V_ts_raw_gh_search_counts.tsv."""
import urllib.parse

REPO = "vercel/ai"
Q = [
    "is:issue created:2026-06-07..2026-12-07",
    "is:issue created:2026-06-07..2026-12-07 is:closed",
    "is:issue is:open",
    "is:issue is:closed",
    "is:issue is:open label:bug created:<2026-11-07",
    "is:issue is:open created:2026-06-07..2026-11-07 comments:0",
    "is:issue created:2026-09-07..2026-09-13",
    "is:issue created:2026-09-07..2026-09-13 closed:<=2026-09-20",
    "is:issue created:2026-09-07..2026-09-13 closed:<=2026-10-13",
    "is:issue regression in:title,body created:2026-06-07..2026-12-07",
    "is:pr is:merged merged:2026-06-07..2026-12-07",
    "is:pr created:2026-06-07..2026-12-07",
    "is:issue is:open reasoning in:title",
    "is:issue is:open signature in:title,body",
    "is:issue is:open label:provider/anthropic",
    "is:issue is:open label:bug",
    "is:issue breaking in:title created:2025-12-07..2026-12-07",
    "is:issue migration in:title created:2025-12-07..2026-12-07",
    "is:issue gateway in:title created:2026-06-07..2026-12-07",
    "is:issue logprobs in:title",
    "is:issue rerank in:title",
]


def url(q):
    return "https://api.github.com/search/issues?per_page=1&q=" + urllib.parse.quote(f"repo:{REPO} {q}", safe=":/")


if __name__ == "__main__":
    import json
    print(json.dumps([url(q) for q in Q]))

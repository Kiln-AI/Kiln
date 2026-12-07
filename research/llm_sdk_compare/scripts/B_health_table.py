"""Combine GitHub search counts, git history and PyPI release data into one health table.
Output: data/B_health_summary.csv"""
import csv, json
cnt = {}
for r in csv.DictReader(open("data/gh_search_counts.tsv"), delimiter="\t"):
    cnt[(r["repo"], r["query"])] = int(r["total_count"])
git = json.load(open("data/B_git_summary.json"))
rel = json.load(open("data/B_pypi_release_summary.json"))
prov = json.load(open("data/B_provenance_coverage.json"))
M = [("BerriAI/litellm", "litellm", "litellm"), ("mozilla-ai/any-llm", "any-llm", "any-llm-sdk"),
     ("pydantic/pydantic-ai", "pydantic-ai", "pydantic-ai-slim"), ("simonw/llm", "llm", "llm")]
W = "created:2026-06-07..2026-12-07"
rows = []
for repo, g, p in M:
    c = lambda q: cnt.get((repo, q))
    n6, c6 = c(f"is:issue {W}"), c(f"is:issue {W} is:closed")
    coh, cohc, coh0 = c("is:issue created:2026-08-01..2026-09-30"), c("is:issue created:2026-08-01..2026-09-30 is:closed"), c("is:issue created:2026-08-01..2026-09-30 comments:0")
    wk = c("is:issue created:2026-09-07..2026-09-13")
    g6 = git[g]["last_6m"]
    rows.append({
        "repo": repo,
        "issues_opened_6m": n6, "issues_opened_6m_closed_now_pct": round(100 * c6 / n6, 1),
        "open_issues_total": c("is:issue is:open"), "closed_issues_total": c("is:issue is:closed"),
        "open_bug_label_older_than_30d": c("is:issue is:open label:bug created:<2026-11-07"),
        "open_issues_6m_no_comment_after_30d": c("is:issue is:open created:2026-06-07..2026-11-07 comments:0"),
        "augsep_cohort_closed_pct": round(100 * cohc / coh, 1), "augsep_cohort_zero_comments_pct": round(100 * coh0 / coh, 1),
        "sep7wk_closed_within_7d_pct": round(100 * c("is:issue created:2026-09-07..2026-09-13 closed:<=2026-09-14") / wk, 1) if wk else "",
        "sep7wk_closed_within_30d_pct": round(100 * c("is:issue created:2026-09-07..2026-09-13 closed:<=2026-10-13") / wk, 1) if wk else "",
        "issues_mentioning_regression_6m": c(f"is:issue regression in:title,body {W}"),
        "prs_opened_6m": c(f"is:pr {W}"), "prs_merged_6m": c("is:pr is:merged merged:2026-06-07..2026-12-07"),
        "commits_6m_first_parent_human": g6["commits"], "commits_per_week": g6["commits_per_week"],
        "contributors_6m": g6["contributors"], "contributors_ge5_commits_6m": g6["contributors_ge5_commits"],
        "top1_share": g6["top1_share"], "top3_share": g6["top3_share"], "bus_factor_50pct": g6["bus_factor_50pct"],
        "ai_coauthor_trailer_share": g6["ai_trailer_share"],
        "stable_releases_12m": rel[p]["stable_releases_12m"], "median_days_between_releases": rel[p]["median_days_between_releases_12m"],
        "hotfix_within_48h_share": rel[p]["share_releases_followed_by_hotfix_lt48h"],
        "pypi_attestations_2026": f'{prov[p]["with_provenance"]}/{prov[p]["total"]}',
    })
with open("data/B_health_summary.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for k in rows[0]:
    print(f"{k:42s}", " | ".join(str(r[k]) for r in rows))

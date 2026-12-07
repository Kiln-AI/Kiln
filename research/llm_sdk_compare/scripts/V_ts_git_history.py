"""Commit cadence, contributors, bus factor and AI co-author trailers for vercel/ai (TS AI SDK).

Same method as scripts/B_git_history.py: first-parent history of a blobless clone
(git clone --filter=blob:none --no-checkout https://github.com/vercel/ai /home/user/hist/vercel_ai),
bots excluded, co-author trailers recorded. Scopes: whole repo, and the provider-translation core
(packages/ai, provider, provider-utils, openai, anthropic, google, google-vertex, amazon-bedrock, openai-compatible).
For comparison, also runs on the Python port's history if a full clone is present.
Output: data/V_ts_raw_git_monthly.csv, data/V_ts_raw_git_summary.json
"""
import collections, csv, datetime as dt, json, os, re, subprocess

NOW = dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc)
BOT = re.compile(r"\[bot\]|dependabot|github-actions|renovate|pre-commit-ci|vercel-release-bot|vercel-ai-sdk", re.I)
# ai-sdk-factory[bot] opens and lands fix/feature PRs written by an AI agent; it is reported separately, not as a human.
AGENT_BOT = re.compile(r"ai-sdk-factory", re.I)
AI_TRAILER = re.compile(
    r"co-authored-by:\s*(claude|cursor|copilot|devin|codex|gemini|aider|openhands|jules)|generated with \[?claude|cursoragent|codex-?bot|devin-ai",
    re.I,
)
SEP = "\x1e"
CORE = ["packages/ai", "packages/provider", "packages/provider-utils", "packages/openai", "packages/anthropic",
        "packages/google", "packages/google-vertex", "packages/amazon-bedrock", "packages/openai-compatible"]
SCOPES = {
    "vercel_ai_repo": ("/home/user/hist/vercel_ai", []),
    "vercel_ai_core_providers": ("/home/user/hist/vercel_ai", CORE),
}
if os.path.isdir("/home/user/hist/ai-python/.git") or os.path.isdir("/home/user/hist/ai-python"):
    SCOPES["ai_python_repo"] = ("/home/user/hist/ai-python", [])


def log(path, paths):
    fmt = SEP.join(["%H", "%P", "%an", "%ae", "%aI", "%cI", "%B"]) + "\x1d"
    cmd = ["git", "-C", path, "log", "--first-parent", "HEAD", f"--format={fmt}"]
    if paths:
        cmd += ["--"] + paths
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    for rec in out.split("\x1d"):
        rec = rec.strip("\n")
        if not rec:
            continue
        h, parents, an, ae, ad, cd, body = rec.split(SEP, 6)
        coauthors = re.findall(r"^co-authored-by:\s*(.+?)\s*<", body, re.I | re.M)
        yield dict(sha=h, author=an, email=ae.lower(), date=dt.datetime.fromisoformat(cd), body=body,
                   coauthors=coauthors, subject=body.split("\n", 1)[0])


def ident(c):
    e = c["email"]
    if e.endswith("@users.noreply.github.com"):
        # GitHub login is stable across display-name changes (unlike B_git_history.py, which used the name).
        return e.split("+")[-1].split("@")[0]
    return e


monthly_rows, summary = [], {}
for name, (path, paths) in SCOPES.items():
    commits = list(log(path, paths))
    by_month = collections.defaultdict(lambda: {"commits": 0, "authors": set(), "ai": 0, "bot": 0})
    for c in commits:
        bm = by_month[c["date"].strftime("%Y-%m")]
        bm["commits"] += 1
        if BOT.search(c["author"] + c["email"]) or c["subject"].startswith("Version Packages"):
            bm["bot"] += 1
            continue
        bm["authors"].add(ident(c))
        if AI_TRAILER.search(c["body"]):
            bm["ai"] += 1
    for m in sorted(by_month):
        if m >= "2024-01":
            b = by_month[m]
            monthly_rows.append([name, m, b["commits"], len(b["authors"]), b["bot"], b["ai"]])

    def window(days):
        allc = [c for c in commits if (NOW - c["date"]).days <= days and not c["subject"].startswith("Version Packages")]
        agent = [c for c in allc if AGENT_BOT.search(c["author"] + c["email"])]
        cs = [c for c in allc if not BOT.search(c["author"] + c["email"])]
        cnt = collections.Counter(ident(c) for c in cs)
        tot = sum(cnt.values())
        top = cnt.most_common(8)
        acc, bf = 0, 0
        for _, n in cnt.most_common():
            acc += n; bf += 1
            if acc >= tot / 2:
                break
        backport = sum(1 for c in cs if re.search(r"backport", c["subject"], re.I))
        return {
            "commits": tot,
            "contributors": len(cnt),
            "contributors_ge5_commits": sum(1 for v in cnt.values() if v >= 5),
            "top1_share": round(top[0][1] / tot, 3) if tot else None,
            "top3_share": round(sum(n for _, n in top[:3]) / tot, 3) if tot else None,
            "bus_factor_50pct": bf,
            "top8": top,
            "ai_trailer_share": round(sum(1 for c in cs if AI_TRAILER.search(c["body"])) / tot, 3) if tot else None,
            "commits_per_week": round(tot / (days / 7), 1),
            "backport_subject_commits": backport,
            "agent_bot_commits": len(agent),
            "agent_bot_share_of_non_release_commits": round(len(agent) / (len(agent) + tot), 3) if tot else None,
        }

    summary[name] = {"head": subprocess.run(["git", "-C", path, "rev-parse", "HEAD"], capture_output=True,
                                            text=True).stdout.strip(),
                     "total_first_parent_commits": len(commits),
                     "first_commit": min(c["date"] for c in commits).isoformat() if commits else None,
                     "last_6m": window(183), "last_12m": window(365)}

out = os.path.join(os.path.dirname(__file__), "..", "data")
with open(os.path.join(out, "V_ts_raw_git_monthly.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["scope", "month", "first_parent_commits", "distinct_human_authors", "bot_or_release_commits",
                "ai_trailer_commits"])
    w.writerows(monthly_rows)
json.dump(summary, open(os.path.join(out, "V_ts_raw_git_summary.json"), "w"), indent=1, default=str)
for k, v in summary.items():
    for win in ("last_6m", "last_12m"):
        s = v[win]
        print(k, win, {x: s[x] for x in s if x != "top8"}, [t for t in s["top8"]])

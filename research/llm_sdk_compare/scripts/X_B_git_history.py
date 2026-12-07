"""Commit cadence, contributor counts, bus factor and AI-attribution trailers from git history.

Runs on full-history blobless clones (git clone --filter=blob:none), so only commit metadata is used.
Output: data/B_git_monthly.csv, data/B_git_summary.json

X_ variant for the expansion libraries. Monorepos (LangChain, LlamaIndex) are measured twice: whole repo,
and scoped to the paths that make up the provider-translation layer (git log -- <paths>, first-parent).
Output: data/X_B_git_monthly.csv, data/X_B_git_summary.json
"""
import collections, csv, datetime as dt, json, re, subprocess, sys

H = "/home/user/hist/"
# name -> (clone path, path filter or None)
REPOS = {
    "langchain (repo)": (H + "langchain-ai_langchain", None),
    "langchain (core+openai+anthropic)": (H + "langchain-ai_langchain",
        ["libs/core", "libs/partners/openai", "libs/partners/anthropic"]),
    "llama_index (repo)": (H + "run-llama_llama_index", None),
    "llama_index (llms core+4 providers)": (H + "run-llama_llama_index",
        ["llama-index-core/llama_index/core/llms", "llama-index-core/llama_index/core/base/llms",
         "llama-index-integrations/llms/llama-index-llms-openai",
         "llama-index-integrations/llms/llama-index-llms-anthropic",
         "llama-index-integrations/llms/llama-index-llms-google-genai",
         "llama-index-integrations/llms/llama-index-llms-bedrock-converse"]),
    "strands (repo: py+ts+rust)": (H + "strands-agents_harness-sdk", None),
    "strands (strands-py)": (H + "strands-agents_harness-sdk", ["strands-py"]),
    "instructor": (H + "567-labs_instructor", None),
    "ai-python": (H + "vercel-labs_ai-python", None),
    "aisuite": (H + "andrewyng_aisuite", None),
}
NOW = dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc)
BOT = re.compile(r"\[bot\]|dependabot|github-actions|renovate|pre-commit-ci", re.I)
AI_TRAILER = re.compile(
    r"co-authored-by:\s*(claude|cursor|copilot|devin|codex|gemini|aider|openhands|jules)|generated with \[?claude|cursoragent|codex-?bot|devin-ai",
    re.I,
)
SEP = "\x1e"


def log(path, paths=None):
    fmt = SEP.join(["%H", "%P", "%an", "%ae", "%aI", "%cI", "%B"]) + "\x1d"
    out = subprocess.run(["git", "-C", path, "log", "--first-parent", "HEAD", f"--format={fmt}"] + (["--", *paths] if paths else []),
                         capture_output=True, text=True, check=True).stdout
    for rec in out.split("\x1d"):
        rec = rec.strip("\n")
        if not rec:
            continue
        h, parents, an, ae, ad, cd, body = rec.split(SEP, 6)
        # Co-authors count as contributors too (squash merges keep them only as trailers).
        coauthors = re.findall(r"^co-authored-by:\s*(.+?)\s*<", body, re.I | re.M)
        yield dict(sha=h, merge=len(parents.split()) > 1, author=an, email=ae.lower(),
                   date=dt.datetime.fromisoformat(cd), body=body, coauthors=coauthors)


# Same person under two identities (checked by hand from the top-5 lists).
ALIASES = {"jasonliu@openai.com": "jason liu"}


def ident(c):
    e = c["email"]
    if e in ALIASES:
        return ALIASES[e]
    if e.endswith("@users.noreply.github.com"):
        e = e.split("+")[-1]
    return c["author"].lower() if "noreply" in e else e


monthly_rows, summary = [], {}
for name, (path, paths) in REPOS.items():
    commits = list(log(path, paths))
    by_month = collections.defaultdict(lambda: {"commits": 0, "authors": set(), "ai": 0, "bot": 0})
    for c in commits:
        m = c["date"].strftime("%Y-%m")
        bm = by_month[m]
        bm["commits"] += 1
        if BOT.search(c["author"] + c["email"]):
            bm["bot"] += 1
            continue
        bm["authors"].add(ident(c))
        if AI_TRAILER.search(c["body"]):
            bm["ai"] += 1
    for m in sorted(by_month):
        if m >= "2024-12":
            b = by_month[m]
            monthly_rows.append([name, m, b["commits"], len(b["authors"]), b["bot"], b["ai"]])

    def window(days):
        cs = [c for c in commits if (NOW - c["date"]).days <= days and not BOT.search(c["author"] + c["email"])]
        cnt = collections.Counter(ident(c) for c in cs)
        tot = sum(cnt.values())
        top = cnt.most_common(5)
        # bus factor: smallest number of people covering >=50% of commits
        acc, bf = 0, 0
        for _, n in cnt.most_common():
            acc += n; bf += 1
            if acc >= tot / 2:
                break
        return {
            "commits": tot,
            "contributors": len(cnt),
            "contributors_ge5_commits": sum(1 for v in cnt.values() if v >= 5),
            "top1_share": round(top[0][1] / tot, 3) if tot else None,
            "top3_share": round(sum(n for _, n in top[:3]) / tot, 3) if tot else None,
            "bus_factor_50pct": bf,
            "top5": top,
            "ai_trailer_share": round(sum(1 for c in cs if AI_TRAILER.search(c["body"])) / tot, 3) if tot else None,
            "commits_per_week": round(tot / (days / 7), 1),
        }

    summary[name] = {"total_first_parent_commits": len(commits),
                     "last_6m": window(183), "last_12m": window(365)}

with open("data/X_B_git_monthly.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["repo", "month", "first_parent_commits", "distinct_human_authors", "bot_commits", "ai_trailer_commits"])
    w.writerows(monthly_rows)
json.dump(summary, open("data/X_B_git_summary.json", "w"), indent=1, default=str)
for k, v in summary.items():
    s6 = v["last_6m"]
    print(k, {x: s6[x] for x in s6 if x != "top5"}, [t[1] for t in s6["top5"]])

"""Charts for the expansion: 10 libraries are too many for one line chart, so this draws
(1) ranked bars of Nov 2026 downloads, (2) small multiples of downloads as a share of the openai SDK,
each library against LiteLLM in grey, (3) small multiples of GitHub stars.
Palette: dataviz-skill reference slot 1 as the single accent, neutral grey for the reference series."""
import pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter

D, C = "data/", "charts/"
ACC, REF, TXT, TXT2, GRID = "#257de0", "#b8b8b8", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRID,
                     "axes.labelcolor": TXT2, "xtick.color": TXT2, "ytick.color": TXT2})
# (package, label). LangChain and LlamaIndex are measured by their core package; their provider packages
# are in the table (langchain-openai 47M, llama-index-llms-openai 2.3M in Nov 2026).
LIBS = [("litellm", "LiteLLM"), ("langchain-core", "LangChain (core)"), ("strands-agents", "Strands Agents"),
        ("pydantic-ai-slim", "Pydantic AI (slim)"), ("instructor", "Instructor"),
        ("llama-index-core", "LlamaIndex (core)"), ("llm", "simonw/llm"), ("any-llm-sdk", "any-llm"),
        ("ai", "Vercel AI SDK (ai)"), ("aisuite", "aisuite")]


def human(x, _=None):
    for d, s in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if x >= d:
            return f"{x/d:.3g}{s}"
    return f"{x:g}"


old = pd.read_csv(D + "clickpy_monthly_downloads.csv", parse_dates=["month"])
new = pd.read_csv(D + "X_clickpy_monthly_downloads.csv", parse_dates=["month"])
ctrl = pd.read_csv(D + "clickpy_control_packages_monthly.csv", parse_dates=["month"])
dl = pd.concat([old, new, ctrl[ctrl.project.isin(["langchain-core", "instructor"])]])
dl = dl[(dl.month >= "2024-12-01") & (dl.month < "2026-12-01")].drop_duplicates(["project", "month"], keep="last")
# The PyPI name `ai` changed hands: every file on PyPI today was uploaded from 2026-05-14 (Vercel's first
# release); downloads before that month belong to an earlier, unrelated project that used the name.
dl = dl[~((dl.project == "ai") & (dl.month < "2026-05-01"))]
oa = ctrl[ctrl.project == "openai"][["month", "downloads"]].rename(columns={"downloads": "openai"})
sh = dl.merge(oa, on="month")
sh["pct"] = 100 * sh.downloads / sh.openai
sh.to_csv(D + "X_derived_share_of_openai_sdk_downloads.csv", index=False)

# 1. Ranked bars, Nov 2026, with YoY multiple
nov = dl[dl.month == "2026-11-01"].set_index("project").downloads
prev = dl[dl.month == "2025-11-01"].set_index("project").downloads
rows = sorted(((lab, nov[p], nov[p] / prev[p] if p in prev and prev[p] > 0 else None) for p, lab in LIBS), key=lambda r: r[1])
fig, ax = plt.subplots(figsize=(10, 5.4))
ys = range(len(rows))
ax.barh(ys, [r[1] for r in rows], color=[ACC if r[0] == "LiteLLM" else "#9ec5f0" for r in rows], height=0.62)
ax.set_xscale("log"); ax.set_yticks(list(ys), [r[0] for r in rows], color=TXT)
for y, (lab, v, g) in zip(ys, rows):
    ax.text(v * 1.12, y, f"{human(v)}" + (f"   ×{g:.1f} vs Nov 2025" if g else "   (new in 2026)"), va="center", fontsize=9, color=TXT)
ax.xaxis.set_major_formatter(FuncFormatter(human)); ax.set_xlim(1e4, 3e9)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.tick_params(length=0); ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.set_title("PyPI downloads, November 2026 (log scale)", loc="left", color=TXT, fontsize=13, fontweight="bold", pad=22)
ax.text(0, 1.02, "Source: ClickHouse clickpy. LangChain/LlamaIndex = core package (pulled by every use, not only model calls). "
        "openai SDK: 388M.", transform=ax.transAxes, color=TXT2, fontsize=8.5)
fig.tight_layout(); fig.savefig(C + "X_downloads_nov2026_ranked.png", dpi=200); plt.close(fig)

# 2. Small multiples: share of openai SDK downloads, each vs LiteLLM
fig, axes = plt.subplots(2, 5, figsize=(13, 5.6), sharex=True, sharey=True)
ref = sh[sh.project == "litellm"].sort_values("month")
for ax, (p, lab) in zip(axes.flat, LIBS):
    ax.plot(ref.month, ref.pct, color=REF, lw=1.4)
    s = sh[sh.project == p].sort_values("month")
    ax.plot(s.month, s.pct, color=ACC, lw=2.2)
    last = s.iloc[-1]
    ax.set_title(lab, loc="left", fontsize=10, color=TXT, fontweight="bold")
    ax.text(0.02, 0.04, f"Nov 2026: {last.pct:.2g}%", transform=ax.transAxes, fontsize=8.5, color=ACC)
    ax.set_yscale("log"); ax.grid(axis="y", color=GRID, lw=0.7); ax.set_axisbelow(True)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(length=0, labelsize=8)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%y"))
axes.flat[0].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}%"))
fig.suptitle("Downloads as a share of the openai SDK's, Dec 2024 – Nov 2026 (log)", x=0.01, ha="left",
             fontsize=13, fontweight="bold", color=TXT)
fig.text(0.01, 0.905, "Blue: the library. Grey: LiteLLM, for reference. Ratio removes ecosystem-wide swings.", fontsize=9, color=TXT2)
fig.tight_layout(rect=(0, 0, 1, 0.9)); fig.savefig(C + "X_downloads_share_small_multiples.png", dpi=200); plt.close(fig)
print(sh[sh.month.isin(pd.to_datetime(["2025-11-01", "2026-11-01"]))].pivot(index="project", columns="month", values="pct").round(3))

# 3. Stars: cumulative GH Archive WatchEvents to Sep 2025 (mirror coverage is good until then), then today's count.
st = pd.concat([pd.read_csv(D + "gharchive_watch_events_monthly.csv"), pd.read_csv(D + "X_gharchive_watch_events_monthly.csv")])
st["month"] = pd.to_datetime(st.month)
cur = pd.concat([pd.read_csv(D + "github_stars_current.csv"), pd.read_csv(D + "X_github_stars_current.csv")]).set_index("repo").stars
REPOS = [("BerriAI/litellm", "LiteLLM"), ("langchain-ai/langchain", "LangChain"), ("strands-agents/harness-sdk", "Strands Agents"),
         ("pydantic/pydantic-ai", "Pydantic AI"), ("567-labs/instructor", "Instructor"), ("run-llama/llama_index", "LlamaIndex"),
         ("simonw/llm", "simonw/llm"), ("mozilla-ai/any-llm", "any-llm"), ("vercel-labs/ai-python", "Vercel AI SDK"),
         ("andrewyng/aisuite", "aisuite")]
end = pd.Timestamp("2026-12-07")
fig, axes = plt.subplots(2, 5, figsize=(13, 5.6), sharex=True)
for ax, (repo, lab) in zip(axes.flat, REPOS):
    s = st[(st.repo == repo) & (st.month <= "2025-09-01")].sort_values("month")
    s = s.assign(cum=s.watch_events.cumsum())
    now = cur[repo]
    if not s.empty:
        ax.plot(s.month, s.cum, color=ACC, lw=2.2)
        ax.plot([s.month.iloc[-1], end], [s.cum.iloc[-1], now], color=ACC, lw=1.2, ls=(0, (2, 3)))
    ax.plot([end], [now], "o", color=ACC, ms=6, mec="white", mew=1.5)
    ax.set_title(lab, loc="left", fontsize=10, color=TXT, fontweight="bold")
    ax.text(0.02, 0.88, f"today: {human(now)}", transform=ax.transAxes, fontsize=8.5, color=ACC)
    ax.set_ylim(0, now * 1.15)
    ax.yaxis.set_major_formatter(FuncFormatter(human))
    ax.grid(axis="y", color=GRID, lw=0.7); ax.set_axisbelow(True)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(length=0, labelsize=8)
    ax.axvspan(pd.Timestamp("2025-10-01"), end, color="#f3f3f3", zorder=0)
    ax.set_xlim(pd.Timestamp("2022-10-01"), pd.Timestamp("2027-02-01"))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
fig.suptitle("GitHub stars over time (each panel on its own scale)", x=0.01, ha="left", fontsize=13, fontweight="bold", color=TXT)
fig.text(0.01, 0.905, "Solid: cumulative WatchEvents in GH Archive to Sep 2025. Shaded: archive coverage gap; dotted line is a straight "
         "line to today's shields.io count, not data. Vercel AI SDK repo created Jan 2026.", fontsize=8.5, color=TXT2)
fig.tight_layout(rect=(0, 0, 1, 0.9)); fig.savefig(C + "X_github_stars_small_multiples.png", dpi=200); plt.close(fig)

"""Download and star trend charts (PNG, 2x) from the CSVs in data/.
Palette: dataviz-skill reference categorical slots 1-4 (validated; lines are direct-labelled)."""
import pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter

D, C = "data/", "charts/"
LIBS = [("litellm", "LiteLLM", "#257de0"), ("pydantic-ai-slim", "pydantic-ai-slim", "#f47230"),
        ("any-llm-sdk", "any-llm-sdk", "#00b894"), ("llm", "simonw/llm", "#f2a600")]
TXT, TXT2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRID,
                     "axes.labelcolor": TXT2, "xtick.color": TXT2, "ytick.color": TXT2})


def human(x, _=None):
    for d, s in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if x >= d:
            return f"{x/d:.3g}{s}"
    return f"{x:g}"


def style(ax, title, sub):
    ax.set_title(title, loc="left", color=TXT, fontsize=13, fontweight="bold", pad=22)
    ax.text(0, 1.02, sub, transform=ax.transAxes, color=TXT2, fontsize=9)
    ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(length=0)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))


def lines(ax, df, ycol, fmt):
    for key, label, color in LIBS:
        s = df[df.project == key].sort_values("month")
        if s.empty:
            continue
        ax.plot(s.month, s[ycol], color=color, lw=2, label=label, solid_capstyle="round")
        last = s.iloc[-1]
        ax.annotate(f"{label}  {fmt(last[ycol])}", (last.month, last[ycol]), xytext=(6, 0),
                    textcoords="offset points", va="center", color=TXT, fontsize=9)
    ax.legend(loc="upper left", frameon=False, fontsize=9, ncol=4, bbox_to_anchor=(0, 1.0))


dl = pd.read_csv(D + "clickpy_monthly_downloads.csv", parse_dates=["month"])
dl = dl[dl.month < "2026-12-01"]  # December is partial
ctrl = pd.read_csv(D + "clickpy_control_packages_monthly.csv", parse_dates=["month"])
ctrl = ctrl[ctrl.month < "2026-12-01"]

# 1. Raw monthly downloads, log scale
fig, ax = plt.subplots(figsize=(10, 5.2))
lines(ax, dl, "downloads", human)
ax.set_yscale("log"); ax.yaxis.set_major_formatter(FuncFormatter(human))
ax.axvspan(pd.Timestamp("2026-04-01"), pd.Timestamp("2026-08-31"), color="#f3f3f3", zorder=0)
ax.text(pd.Timestamp("2026-04-05"), 2e3, "Apr–Aug 2026: install surge\n(eval/RL harness CI, see report)", color=TXT2, fontsize=8)
style(ax, "Monthly PyPI downloads (log scale)", "Source: ClickHouse clickpy (pypi.pypi_downloads_per_day), Dec 2024 – Nov 2026. Dec 2026 partial, omitted.")
ax.set_xlim(right=pd.Timestamp("2027-04-01"))
fig.tight_layout(); fig.savefig(C + "downloads_monthly_log.png", dpi=200); plt.close(fig)

# 2. Downloads as % of the openai SDK's downloads (normalises ecosystem-wide swings)
oa = ctrl[ctrl.project == "openai"][["month", "downloads"]].rename(columns={"downloads": "openai"})
sh = dl.merge(oa, on="month"); sh["pct"] = 100 * sh.downloads / sh.openai
sh.to_csv(D + "derived_share_of_openai_sdk_downloads.csv", index=False)
fig, ax = plt.subplots(figsize=(10, 5.2))
lines(ax, sh, "pct", lambda v: f"{v:.2g}%")
ax.set_yscale("log"); ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}%"))
style(ax, "Downloads relative to the openai SDK (log scale)", "Library downloads ÷ `openai` package downloads, same month. Removes ecosystem-wide swings (e.g. the Sep 2026 dip that hit `requests` too).")
ax.set_xlim(right=pd.Timestamp("2027-04-01"))
fig.tight_layout(); fig.savefig(C + "downloads_share_of_openai.png", dpi=200); plt.close(fig)

# 3. Stars: cumulative GH Archive WatchEvents through Sep 2025 (coverage good), then current total
st = pd.read_csv(D + "gharchive_watch_events_monthly.csv", parse_dates=["month"])
cur = pd.read_csv(D + "github_stars_current.csv")
repos = [("BerriAI/litellm", "LiteLLM", "#257de0"), ("pydantic/pydantic-ai", "pydantic-ai", "#f47230"),
         ("mozilla-ai/any-llm", "any-llm", "#00b894"), ("simonw/llm", "simonw/llm", "#f2a600")]
fig, ax = plt.subplots(figsize=(10, 5.2))
for repo, label, color in repos:
    s = st[(st.repo == repo) & (st.month <= "2025-09-01")].sort_values("month")
    s = s.assign(cum=s.watch_events.cumsum())
    ax.plot(s.month, s.cum, color=color, lw=2, label=label)
    now = cur[cur.repo == repo].stars.iloc[0]
    end = pd.Timestamp("2026-12-07")
    if not s.empty:
        ax.plot([s.month.iloc[-1], end], [s.cum.iloc[-1], now], color=color, lw=1.5, ls=(0, (2, 3)))
    ax.plot([end], [now], "o", color=color, ms=8, mec="white", mew=2)
    ax.annotate(f"{label}  {human(now)}", (end, now), xytext=(8, 0), textcoords="offset points", va="center", color=TXT, fontsize=9)
ax.axvspan(pd.Timestamp("2025-10-01"), pd.Timestamp("2026-12-07"), color="#f3f3f3", zorder=0)
ax.text(pd.Timestamp("2025-10-15"), 52000, "GH Archive coverage gap\n(dotted = straight line to\ntoday's count, not data)", color=TXT2, fontsize=8)
ax.yaxis.set_major_formatter(FuncFormatter(human))
ax.legend(loc="upper left", frameon=False, fontsize=9, ncol=4)
style(ax, "GitHub stars over time", "Solid: cumulative WatchEvents in GH Archive (ClickHouse github_events) to Sep 2025. Dot: current count (shields.io, Dec 7 2026).")
ax.set_xlim(right=pd.Timestamp("2027-06-01"))
fig.tight_layout(); fig.savefig(C + "github_stars.png", dpi=200); plt.close(fig)
print(sh[sh.month.isin(pd.to_datetime(["2025-11-01", "2026-03-01", "2026-11-01"]))].pivot(index="month", columns="project", values="pct").round(3))

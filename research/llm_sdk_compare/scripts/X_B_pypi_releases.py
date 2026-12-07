"""Release cadence, yanks, quick follow-up patches and PyPI attestations (provenance) from pypi.org.

Output: data/X_B_pypi_releases.json (per-release list) and data/X_B_pypi_release_summary.json
"""
import collections, datetime as dt, json, urllib.request
from packaging.version import Version, InvalidVersion

PKGS = ["langchain-core", "langchain-openai", "langchain-anthropic", "llama-index-core", "llama-index-llms-openai", "llama-index-llms-anthropic", "strands-agents", "instructor", "ai", "aisuite"]
NOW = dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc)


def get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.pypi.integrity.v1+json, application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None


raw, summary = {}, {}
for p in PKGS:
    _, data = get(f"https://pypi.org/pypi/{p}/json")
    rels = []
    for ver, files in data["releases"].items():
        if not files:
            continue
        try:
            v = Version(ver)
        except InvalidVersion:
            continue
        t = min(dt.datetime.fromisoformat(f["upload_time_iso_8601"].replace("Z", "+00:00")) for f in files)
        rels.append({"version": ver, "time": t, "yanked": any(f.get("yanked") for f in files),
                     "yanked_reason": next((f.get("yanked_reason") for f in files if f.get("yanked")), None),
                     "pre": v.is_prerelease or v.is_devrelease, "files": [f["filename"] for f in files], "v": v})
    rels.sort(key=lambda r: r["time"])
    # Provenance (PEP 740 attestations) for the latest 5 stable releases.
    stable = [r for r in rels if not r["pre"]]
    for r in stable[-5:]:
        fn = next((f for f in r["files"] if f.endswith(".whl")), r["files"][0])
        code, prov = get(f"https://pypi.org/integrity/{p}/{r['version']}/{fn}/provenance")
        pub = None
        if prov:
            try:
                pub = prov["attestation_bundles"][0]["publisher"]
            except (KeyError, IndexError):
                pub = "present"
        r["provenance"] = {"http": code, "publisher": pub}

    last12 = [r for r in stable if (NOW - r["time"]).days <= 365]
    last6 = [r for r in stable if (NOW - r["time"]).days <= 183]
    # "quick follow-up": a stable release published <48h after the previous stable release
    # that only bumps the patch/micro component (a hotfix-shaped release).
    quick = 0
    for a, b in zip(last12, last12[1:]):
        if (b["time"] - a["time"]).total_seconds() < 48 * 3600 and b["v"].release[:2] == a["v"].release[:2]:
            quick += 1
    per_month = collections.Counter(r["time"].strftime("%Y-%m") for r in last12)
    gaps = sorted((b["time"] - a["time"]).total_seconds() / 86400 for a, b in zip(last12, last12[1:]))
    summary[p] = {
        "latest": stable[-1]["version"], "latest_time": stable[-1]["time"],
        "stable_releases_12m": len(last12), "stable_releases_6m": len(last6),
        "prereleases_12m": sum(1 for r in rels if r["pre"] and (NOW - r["time"]).days <= 365),
        "median_days_between_releases_12m": round(gaps[len(gaps) // 2], 2) if gaps else None,
        "hotfix_shaped_followups_lt48h_12m": quick,
        "share_releases_followed_by_hotfix_lt48h": round(quick / max(1, len(last12) - 1), 3),
        "yanked_all_time": [(r["version"], r["yanked_reason"]) for r in rels if r["yanked"]],
        "releases_per_month_12m": dict(sorted(per_month.items())),
        "provenance_latest5": {r["version"]: r.get("provenance") for r in stable[-5:]},
    }
    raw[p] = [{k: v for k, v in r.items() if k != "v"} for r in rels]

json.dump(raw, open("data/X_B_pypi_releases.json", "w"), indent=1, default=str)
json.dump(summary, open("data/X_B_pypi_release_summary.json", "w"), indent=1, default=str)
for p, s in summary.items():
    print(p, {k: v for k, v in s.items() if k not in ("releases_per_month_12m",)})

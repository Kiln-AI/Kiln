"""Release history, major-version dates, cadence, provenance (attestations / trusted publishing) for npm `ai`
and key @ai-sdk/* packages, from registry.npmjs.org packuments.

Usage: python3 -I scripts/V_ts_npm_releases.py <dir with packument json files>
Packuments are fetched with: curl -s https://registry.npmjs.org/<pkg> -o <dir>/<pkg with @,/ -> _>.json
Outputs: data/V_ts_raw_npm_releases.json (per-version trimmed table) and data/V_ts_raw_npm_release_summary.json
"""
import collections, datetime as dt, json, os, re, sys

SRC = sys.argv[1]
OUT = os.path.join(os.path.dirname(__file__), "..", "data")
FILES = {"ai": "ai_registry.json", "@ai-sdk/provider": "_ai-sdk_provider.json",
         "@ai-sdk/anthropic": "_ai-sdk_anthropic.json", "@ai-sdk/openai": "_ai-sdk_openai.json",
         "@ai-sdk/google": "_ai-sdk_google.json", "@ai-sdk/amazon-bedrock": "_ai-sdk_amazon-bedrock.json",
         "@ai-sdk/openai-compatible": "_ai-sdk_openai-compatible.json", "@ai-sdk/gateway": "_ai-sdk_gateway.json"}
NOW = dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc)
STABLE = re.compile(r"^\d+\.\d+\.\d+$")


def parse(t):
    return dt.datetime.fromisoformat(t.replace("Z", "+00:00"))


rows, summary = [], {}
for pkg, fn in FILES.items():
    d = json.load(open(os.path.join(SRC, fn)))
    times = d["time"]
    vers = []
    for v, meta in d["versions"].items():
        if v not in times:
            continue
        dist = meta.get("dist", {})
        npm_user = meta.get("_npmUser") or {}
        vers.append(dict(pkg=pkg, version=v, time=times[v], stable=bool(STABLE.match(v)),
                         attestation=bool(dist.get("attestations")),
                         trusted_publisher=bool(npm_user.get("trustedPublisher")),
                         publisher=npm_user.get("name"),
                         deprecated=bool(meta.get("deprecated"))))
    vers.sort(key=lambda r: r["time"])
    rows += vers
    stable = [r for r in vers if r["stable"]]
    first_major = {}
    for r in stable:
        mj = int(r["version"].split(".")[0])
        first_major.setdefault(mj, r["time"][:10])
    last12 = [r for r in vers if (NOW - parse(r["time"])).days <= 365]
    st12 = [r for r in last12 if r["stable"]]
    y2026 = [r for r in vers if r["time"].startswith("2026")]
    # releases per major line in last 12 months (backports to older majors)
    per_line = collections.Counter(r["version"].split(".")[0] for r in st12)
    gaps = sorted((parse(b["time"]) - parse(a["time"])).total_seconds() / 86400 for a, b in zip(st12, st12[1:]))
    first_att = next((r for r in vers if r["attestation"]), None)
    summary[pkg] = {
        "dist_tags": d.get("dist-tags"),
        "total_versions": len(vers),
        "stable_versions": len(stable),
        "first_stable_of_each_major": first_major,
        "releases_last_12m_all": len(last12),
        "stable_releases_last_12m": len(st12),
        "stable_releases_last_12m_by_major_line": dict(sorted(per_line.items())),
        "median_gap_days_stable_12m": round(gaps[len(gaps) // 2], 2) if gaps else None,
        "prereleases_last_12m": len(last12) - len(st12),
        "attested_2026": f"{sum(r['attestation'] for r in y2026)}/{len(y2026)}",
        "trusted_publisher_2026": f"{sum(r['trusted_publisher'] for r in y2026)}/{len(y2026)}",
        "first_attested_version": first_att and (first_att["version"], first_att["time"][:10]),
        "publishers_2026": dict(collections.Counter(r["publisher"] for r in y2026)),
        "deprecated_versions": sum(r["deprecated"] for r in vers),
    }

json.dump(rows, open(os.path.join(OUT, "V_ts_raw_npm_releases.json"), "w"), indent=0)
json.dump(summary, open(os.path.join(OUT, "V_ts_raw_npm_release_summary.json"), "w"), indent=1)
print(json.dumps(summary, indent=1))

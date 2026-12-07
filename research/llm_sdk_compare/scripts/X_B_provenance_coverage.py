"""Share of stable releases since 2026-01-01 that carry PyPI PEP 740 provenance, per package.
Output: data/X_B_provenance_coverage.json"""
import json, urllib.request, concurrent.futures as cf
raw = json.load(open("data/X_B_pypi_releases.json"))
def prov(p, r):
    fn = next((f for f in r["files"] if f.endswith(".whl")), r["files"][0])
    req = urllib.request.Request(f"https://pypi.org/integrity/{p}/{r['version']}/{fn}/provenance",
                                 headers={"Accept": "application/vnd.pypi.integrity.v1+json"})
    try:
        urllib.request.urlopen(req, timeout=30); return r["version"], r["time"][:10], True
    except urllib.error.HTTPError:
        return r["version"], r["time"][:10], False
out = {}
for p, rels in raw.items():
    rs = [r for r in rels if not r["pre"] and r["time"] >= "2026-01-01"]
    with cf.ThreadPoolExecutor(8) as ex:
        res = sorted(ex.map(lambda r: prov(p, r), rs), key=lambda x: x[1])
    by_month = {}
    for v, d, ok in res:
        m = by_month.setdefault(d[:7], [0, 0]); m[0] += ok; m[1] += 1
    out[p] = {"with_provenance": sum(ok for *_, ok in res), "total": len(res), "by_month": by_month,
              "releases": res}
    print(p, out[p]["with_provenance"], "/", out[p]["total"], {k: f"{a}/{b}" for k, (a, b) in by_month.items()})
json.dump(out, open("data/X_B_provenance_coverage.json", "w"), indent=1)

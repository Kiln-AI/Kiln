"""Derived adoption ratios from data/V_ts_raw_npm_monthly_unscoped.csv and data/V_ts_raw_npm_scoped.csv.
Output: data/V_ts_raw_npm_derived.csv (share of `openai` npm downloads, year-over-year multiples)."""
import csv, os

D = os.path.join(os.path.dirname(__file__), "..", "data")
rows = [r for r in csv.reader(open(os.path.join(D, "V_ts_raw_npm_monthly_unscoped.csv"))) if r and not r[0].startswith("#")]
hdr, rows = rows[0], rows[1:]
out = [["metric", "package", "value"]]
for r in rows:
    m, ai, oa, lc = r[0], int(r[1]), int(r[2]), int(r[3])
    out.append([f"share_of_openai_{m}", "ai", round(ai / oa, 3)])
    out.append([f"share_of_openai_{m}", "langchain", round(lc / oa, 3)])
sc = [r for r in csv.reader(open(os.path.join(D, "V_ts_raw_npm_scoped.csv"))) if r and not r[0].startswith("#")]
h, sc = sc[0], sc[1:]
for r in sc:
    d = dict(zip(h, r))
    if d["2025-11"] and d["2026-11"]:
        out.append(["yoy_nov2025_to_nov2026", d["package"], round(int(d["2026-11"]) / int(d["2025-11"]), 1)])
    if d["2025-01"] and d["2026-11"]:
        out.append(["multiple_jan2025_to_nov2026", d["package"], round(int(d["2026-11"]) / int(d["2025-01"]), 1)])
    if d["2026-11"]:
        out.append(["share_of_openai_2026-11", d["package"], round(int(d["2026-11"]) / 251793976, 3)])
csv.writer(open(os.path.join(D, "V_ts_raw_npm_derived.csv"), "w", newline="")).writerows(out)
for o in out:
    if not o[0].startswith("share_of_openai_20") or o[0].endswith(("2025-01", "2025-11", "2026-11")):
        print(o)

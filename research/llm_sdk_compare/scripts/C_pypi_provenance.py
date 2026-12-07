"""Query PyPI for the latest release of each package: uploaded files and whether PyPI holds a PEP 740
provenance attestation (Trusted Publishing produces these; the publisher identity names the CI repo/workflow).
Writes data/C_pypi_provenance.json."""
import json, sys, urllib.request, urllib.error
PKGS = ["litellm", "any-llm-sdk", "pydantic-ai-slim", "llm"]
def get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.pypi.integrity.v1+json, application/json", "User-Agent": "research-script"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)
out = {}
for p in PKGS:
    meta = get(f"https://pypi.org/pypi/{p}/json")
    ver = meta["info"]["version"]
    files = []
    for f in meta["urls"]:
        rec = {"filename": f["filename"], "upload_time": f["upload_time_iso_8601"]}
        try:
            prov = get(f"https://pypi.org/integrity/{p}/{ver}/{f['filename']}/provenance")
            pubs = [b.get("publisher") for b in prov.get("attestation_bundles", [])]
            rec["provenance"] = True
            rec["publisher"] = pubs
        except urllib.error.HTTPError as e:
            rec["provenance"] = False
            rec["http"] = e.code
        files.append(rec)
    # release history size & recent versions (for litellm incident context)
    rels = meta["releases"]
    out[p] = {"latest": ver, "files": files, "n_releases": len(rels),
              "yanked_recent": [v for v, fs in rels.items() if fs and all(x.get("yanked") for x in fs)][-15:]}
    print(p, ver, [(f["filename"][-30:], f["provenance"], f.get("publisher")) for f in files])
json.dump(out, open("data/C_pypi_provenance.json", "w"), indent=1)

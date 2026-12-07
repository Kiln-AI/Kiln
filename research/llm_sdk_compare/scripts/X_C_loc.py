"""LOC of the translation layer per library, per provider, and for the wider package (context).

Same method as C_loc.py: SLOC = radon raw `sloc`, tests excluded. Scopes come from X_C_scopes.py.
`shared` = translation union minus the files of the four provider scopes.
Run: .venvs/tools/bin/python scripts/X_C_loc.py   -> data/X_C_loc.json
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from C_loc import measure  # noqa: E402  (reuse the original measurement code unchanged)
from X_C_scopes import DATA, LIBS, REFERENCE, SRC2, expand, rel, translation_files  # noqa: E402

FOUR = ("anthropic", "openai", "google", "bedrock")


def main() -> None:
    out: dict = {}
    for lib, cfg in LIBS.items():
        tr = translation_files(lib)
        prov_files: dict[str, list[Path]] = {k: expand(SRC2, v) for k, v in cfg["providers"].items()}
        four_union = set().union(*(set(prov_files[k]) for k in FOUR))
        shared = [f for f in tr if f not in four_union]
        biggest = sorted(((rel(f), measure([f])["sloc"]) for f in tr), key=lambda t: -t[1])[:10]
        out[lib] = {
            "translation": measure(tr),
            "providers": {k: measure(prov_files[k]) for k in FOUR},
            "shared_non_provider": measure(shared),
            "extra_scopes": {k: measure(v) for k, v in prov_files.items() if k not in FOUR},
            "package_context": {k: measure(expand(SRC2, v)) for k, v in cfg["package"].items()},
            "largest_files_sloc": biggest,
        }
        o = out[lib]
        print(
            f"{lib:11s} translation sloc={o['translation']['sloc']:6d} files={o['translation']['files']:4d} "
            + " ".join(f"{k}={o['providers'][k]['sloc']}" for k in FOUR)
            + f" shared={o['shared_non_provider']['sloc']}"
        )
        print("            package:", {k: v["sloc"] for k, v in o["package_context"].items()})
    for ref in REFERENCE:
        out[ref] = {"translation": measure(translation_files(ref))}
        print(ref, out[ref]["translation"]["sloc"])
    (DATA / "X_C_loc.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

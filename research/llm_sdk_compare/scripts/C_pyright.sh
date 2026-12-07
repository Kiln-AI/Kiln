#!/usr/bin/env bash
# Uniform pyright run over each library package (NOT the projects' own configs).
# Config written to a temp dir; modes: basic and strict. Third-party imports resolve against the
# deps venvs built by C_deps_footprint.sh (latest PyPI versions; the package itself resolves from the repo
# source via extraPaths since it is listed first). reportMissingImports/ModuleSource are off so optional
# extras that are not installed do not dominate the count (they make types Unknown instead).
# Output: data/C_pyright/<lib>_<mode>.json (pyright --outputjson) ; summarised by C_pyright_summary.py
set -u
ROOT=/home/user/Kiln/research/llm_sdk_compare
PYRIGHT=$ROOT/.venvs/tools/bin/pyright
OUT=$ROOT/data/C_pyright
TMP=$(mktemp -d)
mkdir -p "$OUT"
export NODE_OPTIONS=--max-old-space-size=12000
export PYRIGHT_PYTHON_IGNORE_WARNINGS=1

# lib | include dir | extraPath (import root) | venv | exclude (json list)
RUNS=(
  "litellm|/home/user/src/litellm/litellm|/home/user/src/litellm|deps_litellm|[\"**/proxy/**\",\"**/enterprise/**\",\"**/proxy-extras/**\",\"**/tests/**\"]"
  "any-llm|/home/user/src/any-llm/src/any_llm|/home/user/src/any-llm/src|deps_anyllm_extras|[]"
  "pydantic-ai|/home/user/src/pydantic-ai/pydantic_ai_slim/pydantic_ai|/home/user/src/pydantic-ai/pydantic_ai_slim|deps_pydanticai_extras|[]"
  "llm|/home/user/src/llm/llm|/home/user/src/llm|deps_llm|[]"
)
for mode in basic strict; do
  for r in "${RUNS[@]}"; do
    IFS='|' read -r lib inc extra venv excl <<< "$r"
    d="$TMP/${lib}_$mode"; mkdir -p "$d"
    cat > "$d/pyrightconfig.json" <<EOF
{
  "include": ["$inc"],
  "exclude": $excl,
  "extraPaths": ["$extra"],
  "pythonVersion": "3.13",
  "typeCheckingMode": "$mode",
  "reportMissingImports": false,
  "reportMissingModuleSource": false,
  "reportMissingTypeStubs": false,
  "enableTypeIgnoreComments": true
}
EOF
    echo "== $lib $mode"
    start=$(date +%s)
    "$PYRIGHT" --pythonpath "$ROOT/.venvs/$venv/bin/python" -p "$d/pyrightconfig.json" --outputjson > "$OUT/${lib}_$mode.json" 2> "$OUT/${lib}_$mode.stderr"
    echo "   exit=$? secs=$(( $(date +%s) - start ))"
    cp "$d/pyrightconfig.json" "$OUT/${lib}_$mode.config.json"
  done
done

#!/usr/bin/env bash
# Dependency footprint: fresh venv per install target, then count packages, size site-packages,
# and measure import time (first run = cold incl. bytecode compile, then 5 warm runs).
# Output: data/C_deps_footprint.json (+ per-target pip freeze / importtime logs in data/C_deps/)
set -euo pipefail
ROOT=/home/user/Kiln/research/llm_sdk_compare
VENVS=$ROOT/.venvs
OUT=$ROOT/data/C_deps
mkdir -p "$VENVS" "$OUT"
PY=3.13

# name | install spec | import statement
TARGETS=(
  "litellm|litellm|import litellm"
  "anyllm_base|any-llm-sdk|import any_llm"
  "anyllm_extras|any-llm-sdk[openai,anthropic,gemini,bedrock]|import any_llm; from any_llm import completion"
  "pydanticai_base|pydantic-ai-slim|import pydantic_ai; import pydantic_ai.direct"
  "pydanticai_extras|pydantic-ai-slim[openai,anthropic,google,bedrock]|import pydantic_ai; import pydantic_ai.direct; import pydantic_ai.models.openai, pydantic_ai.models.anthropic, pydantic_ai.models.google, pydantic_ai.models.bedrock"
  "llm|llm|import llm"
)

echo "[" > "$ROOT/data/C_deps_footprint.json.tmp"
first=1
for t in "${TARGETS[@]}"; do
  IFS='|' read -r name spec imp <<< "$t"
  v="$VENVS/deps_$name"
  rm -rf "$v"
  uv venv -q --python "$PY" "$v"
  uv pip install -q --python "$v/bin/python" "$spec" 2>&1 | tail -3
  uv pip freeze --python "$v/bin/python" > "$OUT/${name}_freeze.txt"
  npk=$(wc -l < "$OUT/${name}_freeze.txt")
  sp=$(ls -d "$v"/lib/python*/site-packages)
  mb=$(du -sm "$sp" | cut -f1)
  # cold: first import after install (no .pyc yet)
  t0=$(date +%s%N); "$v/bin/python" -X importtime -c "$imp" 2> "$OUT/${name}_importtime_cold.txt"; t1=$(date +%s%N)
  cold_ms=$(( (t1 - t0) / 1000000 ))
  warm=()
  for i in 1 2 3 4 5; do
    t0=$(date +%s%N); "$v/bin/python" -c "$imp"; t1=$(date +%s%N)
    warm+=( $(( (t1 - t0) / 1000000 )) )
  done
  "$v/bin/python" -X importtime -c "$imp" 2> "$OUT/${name}_importtime_warm.txt"
  nmods=$(grep -c '^import time:' "$OUT/${name}_importtime_warm.txt" || true)
  warm_sorted=$(printf '%s\n' "${warm[@]}" | sort -n | sed -n 3p)
  top=$(sort -t'|' -k1 "$OUT/${name}_freeze.txt" | tr '\n' ' ')
  [ $first -eq 1 ] || echo "," >> "$ROOT/data/C_deps_footprint.json.tmp"
  first=0
  cat >> "$ROOT/data/C_deps_footprint.json.tmp" <<EOF
{"target":"$name","spec":"$spec","import":"$imp","n_packages":$npk,"site_packages_mb":$mb,"cold_import_wall_ms":$cold_ms,"warm_import_wall_ms_median5":$warm_sorted,"modules_imported":$nmods}
EOF
  echo "$name: pkgs=$npk size=${mb}MB cold=${cold_ms}ms warm=${warm_sorted}ms mods=$nmods"
done
echo "]" >> "$ROOT/data/C_deps_footprint.json.tmp"
mv "$ROOT/data/C_deps_footprint.json.tmp" "$ROOT/data/C_deps_footprint.json"

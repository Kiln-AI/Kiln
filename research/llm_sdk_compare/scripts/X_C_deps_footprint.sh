#!/usr/bin/env bash
# Dependency footprint for the six extension libraries (same method as C_deps_footprint.sh):
# fresh `uv venv --python 3.13` per library under .venvs/X_<lib>, `uv pip install <spec>`, count packages,
# size site-packages, then time each import statement (first run = cold incl. bytecode compile, then 5 warm runs,
# median reported). instructor and ai import provider SDKs lazily, so their provider rows import the SDK modules
# explicitly to show the cost of being able to make a call. Unlike the original, one venv can carry several import rows (e.g. core-only vs all 4 providers).
# Output: data/X_C_deps_footprint.json (+ per-row freeze / importtime logs in data/X_C_deps/)
set -euo pipefail
ROOT=/home/user/Kiln/research/llm_sdk_compare
VENVS=$ROOT/.venvs
OUT=$ROOT/data/X_C_deps
mkdir -p "$VENVS" "$OUT"
PY=3.13

# row name | venv | install spec (space separated) | import statement
TARGETS=(
  "langchain_core|X_langchain|langchain-core langchain-openai langchain-anthropic langchain-google-genai langchain-aws langchain|from langchain_core.language_models import BaseChatModel"
  "langchain_4providers|X_langchain|-|from langchain_openai import ChatOpenAI; from langchain_anthropic import ChatAnthropic; from langchain_google_genai import ChatGoogleGenerativeAI; from langchain_aws import ChatBedrockConverse"
  "langchain_init_chat_model|X_langchain|-|from langchain.chat_models import init_chat_model"
  "llamaindex_core|X_llamaindex|llama-index-core llama-index-llms-openai llama-index-llms-anthropic llama-index-llms-google-genai llama-index-llms-bedrock-converse|from llama_index.core.llms import LLM"
  "llamaindex_4providers|X_llamaindex|-|from llama_index.llms.openai import OpenAI, OpenAIResponses; from llama_index.llms.anthropic import Anthropic; from llama_index.llms.google_genai import GoogleGenAI; from llama_index.llms.bedrock_converse import BedrockConverse"
  "strands_bedrock|X_strands|strands-agents[anthropic,openai,gemini]|from strands.models.bedrock import BedrockModel"
  "strands_4providers|X_strands|-|from strands.models.bedrock import BedrockModel; from strands.models.anthropic import AnthropicModel; from strands.models.openai import OpenAIModel; from strands.models.gemini import GeminiModel"
  "instructor_base|X_instructor|instructor[anthropic,google-genai,bedrock]|import instructor"
  "instructor_from_provider_4|X_instructor|-|from instructor import from_provider; import instructor.v2.providers.openai.handlers, instructor.v2.providers.anthropic.handlers, instructor.v2.providers.genai.handlers, instructor.v2.providers.bedrock.handlers; import openai, anthropic, google.genai, boto3"
  "ai_base|X_ai|ai[anthropic,openai]|import ai"
  "ai_2providers|X_ai|-|import ai; import ai.providers.anthropic, ai.providers.openai; import anthropic, openai"
  "aisuite_base|X_aisuite|aisuite[anthropic,openai,gemini,aws]|import aisuite"
  "aisuite_4providers|X_aisuite|-|import aisuite; from aisuite.providers import anthropic_provider, openai_provider, gemini_provider, aws_provider"
)

TMPJ="$ROOT/data/X_C_deps_footprint.json.tmp"
echo "[" > "$TMPJ"
first=1
for t in "${TARGETS[@]}"; do
  IFS='|' read -r name venv spec imp <<< "$t"
  v="$VENVS/$venv"
  if [ "$spec" != "-" ]; then
    rm -rf "$v"
    uv venv -q --python "$PY" "$v"
    # shellcheck disable=SC2086
    uv pip install -q --python "$v/bin/python" $spec 2>&1 | tail -3
    uv pip freeze --python "$v/bin/python" > "$OUT/${venv}_freeze.txt"
    install_spec="$spec"
  fi
  npk=$(wc -l < "$OUT/${venv}_freeze.txt")
  sp=$(ls -d "$v"/lib/python*/site-packages)
  mb=$(du -sm "$sp" | cut -f1)
  # cold = first time this statement is imported in this venv (rows sharing a venv share .pyc for common modules)
  t0=$(date +%s%N); "$v/bin/python" -X importtime -c "$imp" 2> "$OUT/${name}_importtime_cold.txt"; t1=$(date +%s%N)
  cold_ms=$(( (t1 - t0) / 1000000 ))
  warm=()
  for i in 1 2 3 4 5; do
    t0=$(date +%s%N); "$v/bin/python" -c "$imp"; t1=$(date +%s%N)
    warm+=( $(( (t1 - t0) / 1000000 )) )
  done
  "$v/bin/python" -X importtime -c "$imp" 2> "$OUT/${name}_importtime_warm.txt"
  nmods=$(grep -c '^import time:' "$OUT/${name}_importtime_warm.txt" || true)
  warm_med=$(printf '%s\n' "${warm[@]}" | sort -n | sed -n 3p)
  [ $first -eq 1 ] || echo "," >> "$TMPJ"
  first=0
  cat >> "$TMPJ" <<EOF
{"target":"$name","venv":"$venv","spec":"$install_spec","import":"$imp","n_packages":$npk,"site_packages_mb":$mb,"cold_import_wall_ms":$cold_ms,"warm_import_wall_ms_median5":$warm_med,"modules_imported":$nmods}
EOF
  echo "$name: pkgs=$npk size=${mb}MB cold=${cold_ms}ms warm=${warm_med}ms mods=$nmods"
done
echo "]" >> "$TMPJ"
mv "$TMPJ" "$ROOT/data/X_C_deps_footprint.json"

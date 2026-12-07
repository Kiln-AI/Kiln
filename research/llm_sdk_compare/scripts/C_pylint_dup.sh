#!/usr/bin/env bash
# pylint duplicate-code (R0801) per package; min-similarity-lines=6, ignoring signatures/imports/comments/docstrings.
# Parsed by scripts/C_pylint_dup_parse.py -> data/C_pylint_dup.json
set -u
ROOT=/home/user/Kiln/research/llm_sdk_compare
PL=$ROOT/.venvs/tools/bin/pylint
mkdir -p $ROOT/data/C_pylint_dup
ARGS="--disable=all --enable=duplicate-code --min-similarity-lines=6 --ignore-signatures=yes --ignore-imports=yes --ignore-comments=yes --ignore-docstrings=yes -j 4"
$PL $ARGS /home/user/src/any-llm/src/any_llm > $ROOT/data/C_pylint_dup/any-llm.txt 2>&1
$PL $ARGS /home/user/src/pydantic-ai/pydantic_ai_slim/pydantic_ai > $ROOT/data/C_pylint_dup/pydantic-ai.txt 2>&1
$PL $ARGS /home/user/src/llm/llm > $ROOT/data/C_pylint_dup/llm.txt 2>&1
$PL $ARGS /home/user/src/litellm/litellm/llms > $ROOT/data/C_pylint_dup/litellm_llms.txt 2>&1
$PL $ARGS --ignore=proxy,enterprise,tests /home/user/src/litellm/litellm > $ROOT/data/C_pylint_dup/litellm_excl_proxy.txt 2>&1
echo done

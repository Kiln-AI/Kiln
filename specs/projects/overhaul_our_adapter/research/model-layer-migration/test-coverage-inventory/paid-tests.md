# Paid tests: how they are marked, selected, run, and what they cost

Read for: the mechanics of paid and prerelease tests today, the size of the full paid matrix, and cost and runtime estimates. Snapshot of `HEAD` `db575fa0f` (2026-12-07). Collection counts were taken in this session with `pytest --collect-only`.

## Markers and flags

Registered in the root `pyproject.toml` (`[tool.pytest.ini_options].markers`), wired in the root `conftest.py` (`pytest_addoption`, `pytest_collection_modifyitems`):

| Marker | Meaning (verbatim from `pyproject.toml`) | Flag that runs it |
|---|---|---|
| `paid` | "marks tests as requiring paid APIs. Not run by default, run with '--runpaid' option." | `--runpaid` |
| `prerelease` | "marks tests as part of the curated pre-release smoke set (a small subset of paid tests). Run with '--runprerelease' option, which also implicitly enables paid for those tests." | `--runprerelease` |
| `ollama` | "marks tests as requiring ollama server. Not run by default, run with '--ollama' option." | `--ollama` |
| `slow` | slow tests | `--runslow` (CI passes it) |

Behaviour of `pytest_collection_modifyitems` (root `conftest.py`):

- `--runprerelease` skips everything not marked `prerelease` and returns early, so `prerelease` tests run even though they are also `paid`.
- Otherwise, `paid` tests are skipped unless `--runpaid`; `ollama` tests are skipped unless `--ollama`. The two gates are independent.
- `--runsinglewithoutchecks` turns off all gates when the selection is one test (or one test's parametrizations), for running a case from an IDE.

**Gotcha that shapes how the matrix is run:** the 11 all-model fan-out tests carry both `paid` and `ollama`, so `--runpaid` alone silently skips them. The `claude-maintain-models` skill says so: "Many paid tests also carry the `ollama` marker, so `--runpaid` alone silently skips them. Always pass `--runpaid --ollama` together" (`.agents/skills/claude-maintain-models/SKILL.md:546`).

Keys come from the environment, not the app's settings: the autouse `use_temp_settings_dir` fixture points `Config.settings_path` at a temp dir, and `load_env` loads `.env` once per session (root `conftest.py`). The skill documents the "Attempted to use X without an API key set" trap that follows (`SKILL.md:531-544`).

Helpers: `skip_if_missing_provider_keys(provider)` in `model_adapters/test_paid_utils.py` skips when `provider_warnings[provider].required_config_keys` are unset. It is used by the thinking, caching, structured-output-case and OpenAI-tools tests, but not by the all-model fan-outs, which fail rather than skip when a key is missing.

## CI

No CI workflow runs paid or prerelease tests. `.github/workflows/build_and_test.yml` runs `pytest --runslow .` (and `-m windows_ci` on Windows); `coverage.yml` and `test_count.yml` run the default suite. Every `paid` test is therefore skipped in CI (grep of `.github/` for `runpaid|runprerelease` finds nothing).

## Who runs paid tests, and how

| Runner | What it runs | Source |
|---|---|---|
| Developer adding a model (`claude-maintain-models` Phase 4) | Smoke one case, then `uv run pytest --runpaid --ollama -k "MODEL_ENUM"` for the new model across every paid test; extraction tests separately with `-k`. Thinking-level and OpenAI Responses tool tests for affected models. | `.agents/skills/claude-maintain-models/SKILL.md:504-611` |
| Scheduled model sweep (cloud routine, weekdays 11:05 UTC) | Same Phase 4 for every added (model, provider) pair, with "consent granted". Retries a failing test once with `-n 0`. Skips Vertex (unless gcloud login works), Bedrock, Ollama, Docker Model Runner and any provider without a key, and marks them untested. | `.agents/skills/kiln-model-sweep/SKILL.md`, "Paid tests" bullet |
| Release check (`kiln-prerelease-check`) | `uv run python3 -m pytest --runprerelease -v --tb=short -o "addopts="` (serial: "xdist is incompatible with some of the live-API tests (especially anything that touches global litellm state)"), then a mandatory staleness sweep of the whitelist pins. Read-only. | `.agents/skills/kiln-prerelease-check/SKILL.md:104-127` |
| Big adapter changes (for example the LiteLLM 1.102 → 1.105 upgrade) | The plan called for `uv run python3 -m pytest --runpaid --ollama -q -n auto libs/core` before merge; what actually ran on 2026-11-18 was "a partial run of the full paid suite plus targeted OpenAI tests". | `specs/projects/openai_responses_api/phase_plans/phase_1.md:56-62`; `specs/research/openai-responses-api/reasoning-replay-by-provider.md:137-147` |

The project overview states the outcome plainly: "Today we never run the full paid suite because it's too expensive" (`specs/projects/overhaul_our_adapter/project_overview.md`). In practice the full suite is only ever run as a slice: one model (`-k MODEL`), one test function, or the prerelease set.

## The prerelease set: 131 cases

Collected with `-m prerelease` across `libs/core libs/server app/desktop`: **131 cases** in 30 test functions. Model calls dominate: streaming (23 + 23 cases on `STREAMING_MODELS`), embeddings (4 × 8 on `PRERELEASE_EMBEDDING_MODELS`), extraction (9 + 3), OpenRouter basic calls (9), prompt caching (7 pairs × 11 calls), thinking (4), structured output (7 single cases), one-off basic calls on OpenAI, Groq, Cloudflare and Bedrock, tools on GPT-4.1 mini, reranking (3), Jev (3), Fireworks deployment listing, the semantic chunker, and the Vertex connect probe.

Whitelists live in `libs/core/kiln_ai/adapters/pytest_prerelease_whitelist.py`. The module docstring states the selection rule: "Bias toward latest small / mini models per family for speed and cost. Touch every major provider at least once."

Small staleness in the skill text: it describes `PRERELEASE_THINKING_MODELS` as "five (provider, model, thinking_level) triples"; the list has four.

No runtime or spend for a `--runprerelease` run is recorded anywhere I could find in `specs/` or `.agents/`.

## The full paid matrix

### Size

`pytest --collect-only -m paid --runpaid` over `libs/core libs/server app/desktop` collects **14,255 cases**. By function (top entries; the full list is in this session's scratch output and reproducible with the same command):

| Cases | Test | Fan-out |
|---|---|---|
| 3,536 | `extractors/test_litellm_extractor.py::test_extract_document_success` | 272 doc-extraction pairs × 13 mime types |
| 759 × 11 = 8,349 | the 11 all-model tests (plaintext, CoT, structured output/input ×2 each, tools, G-Eval logprobs, LLM-as-judge, data gen ×3) | every (model, provider) with a `model_id` |
| 632 | `test_thinking_level_reasoning_content` | every thinking level on 5 providers |
| 272 | `test_provider_bad_request` | 272 extraction pairs |
| 98 + 49 × 4 | embedding fan-outs | 49 live embedding pairs |
| 56 | `test_openai_tools_every_thinking_level_paid` | 12 OpenAI Responses models × levels |
| 28 + 8 | OpenAI reasoning summary tests | 14 models × {invoke, stream}; 8 with `none` |
| 23 × 5 + 16 × 4 | streaming and return-on-tool-call tests | `STREAMING_MODELS`, `RETURN_ON_TOOL_CALL_MODELS` |
| 12 | narration + tool call | 12 OpenAI models |
| 7 | prompt caching | 7 pairs |
| ~60 | singles, benchmarks (not model calls), desktop chat integration, eval builder e2e | — |

### Model × provider combinations

From `built_in_models` (`libs/core/kiln_ai/adapters/ml_model_list.py`), computed in this session:

- **331 models, 759 (model, provider) pairs** with a `model_id`.
- **256 of those pairs are `deprecated=True`.** No all-model fan-out filters them, so a literal `--runpaid --ollama` run spends calls on ~256 × 11 guaranteed failures.
- **503 live pairs**, of which 93 are local (Ollama 75, Docker Model Runner 18) and 1 is TypeSafe (Jev, own adapter). **410 live cloud pairs**, by provider: OpenRouter 202, Featherless 34, OpenAI 28, SiliconFlow 25, Fireworks 20, Together 20, Gemini API 18, Azure OpenAI 17, Vertex 15, Anthropic 14, Cloudflare 6, Groq 4, Bedrock 4, Cerebras 2.
- **Live thinking-level combinations:** 660 (pair, level) across all providers; 588 on the five providers the thinking test covers.
- **Live doc-extraction pairs (cloud):** 214, declaring 1,407 (pair, mime) combinations; the test skips undeclared mimes and txt/md passthrough.
- **Embedding pairs:** 55 in `ml_embedding_model_list.py`, 49 live.

### What a "live, cloud-only" full run would execute

Applying each test's own capability skip to the 410 live cloud pairs (script in this session):

| Test | Would run |
|---|---|
| plaintext, CoT, structured input, structured input CoT | 410 each |
| structured output, structured output CoT, LLM-as-judge | 404 each |
| tools on every model | 365 |
| data gen ×3 | 384 each |
| G-Eval logprobs | 7 |
| **All-model chat subtotal** | **4,376 tests** |
| Extraction (declared mimes, minus txt/md passthrough) | ~1,200 |
| Thinking levels (5 providers) | 588 |
| Everything else (embeddings, streaming, OpenAI-specific, caching, singles) | ~700 |
| **Total** | **~6,900 executed tests** |

### Model calls per run (estimate)

Calls per test, read from the test bodies: plaintext 1; CoT prompt builder 2 (two-message CoT for non-reasoning models, 1 for `reasoning_capable`); structured input 1 (the two invalid-input invokes fail before any call); structured output 1; tools typically 2-4 rounds; LLM-as-judge 1; data gen 1; extraction 1 per file (the PDF fixture has 2 pages, so 2); thinking 1; prompt caching 11 per pair; streaming 2-4 rounds. That puts a cloud-only full run at roughly **9,000-11,000 model calls**.

### Cost estimate (inference, not measured)

No document records the spend of a paid run. The model-sweep smoke log says twice "Spend not reported by the run" (`specs/projects/model_sweep/smoke_log.md:30,55`). The estimate below is mine:

- **Prices.** LiteLLM's bundled cost map (`litellm.model_cost`, local copy) prices 123 of the 410 live cloud pairs (the rest are OpenRouter/Featherless slugs the map doesn't key the same way). Median $1.10/M input and $4.25/M output; mean $2.24/M input and $11.24/M output; the top is GPT-5.4 Pro at $30/M in, $180/M out.
- **Tokens.** Test prompts are short (a few hundred input tokens; the caching test's system prompt is `"You are a helpful assistant. " * 1000`, about 6k tokens). Output is dominated by reasoning: models with thinking on default levels emit hundreds to thousands of reasoning tokens even for "four plus six times 10"; the thinking test at `high`/`xhigh` on a logic puzzle can emit 5-10k.
- **Arithmetic.** ~10,000 calls × (~600 in, ~1,200 out) at mean prices ≈ 10,000 × ($0.0013 + $0.013) ≈ **$145**, plus the thinking sweep (588 calls, ~4k out average, mean price ≈ $25) and Pro models at high effort (single calls can cost $0.50-$2). **Range: about $150-$400 per full cloud-only run**, with Pro and Opus-class models at high effort as the main variance. Embeddings, reranking and extraction images add little.

### Runtime estimate

- **Measured data point.** The first model-sweep run's paid suite for 8 new OpenRouter models (141 passed, 1 flake retried, 65 skipped) took about 8 minutes of wall time on a 4-vCPU cloud sandbox with `-n auto` (interim notes at 15:54 and 16:02 UTC, `specs/projects/model_sweep/smoke_log.md:15-29`). A later sweep reran its paid tests in 4 minutes (`smoke_log.md:115`). That is roughly 3-4 seconds of wall time per executed test at 4 workers.
- **Extrapolation.** ~6,900 executed tests at ~3.5 s each ≈ **6-7 hours** at `-n auto` on 4 cores. Paid tests are I/O-bound, so `-n 16` would cut wall time to ~2 hours if provider rate limits allow; the skill warns to drop to `-n 8` "if a provider rate-limits you". The prerelease skill runs serially (`-o addopts=`), so its 131 cases are bounded by the slowest calls (prompt caching alone sleeps 10 s × 11 per pair = ~2 minutes per pair, ~14 minutes for its 7 pairs serially).

## Flakiness handling today

- Retries in tests: `REASONING_SUMMARY_TRIES = 3` for OpenAI summaries ("OpenAI's 'auto' summary mode sometimes returns no summary"); prompt caching tries 10 turns and passes on one hit.
- Carve-outs instead of assertions: `ANTHROPIC_ADAPTIVE_THINKING_MODELS`, `CLAUDE_SKIPS_THINKING_ON_OPENROUTER_MODELS` and `GEMINI_ADAPTIVE_THINKING_MODELS` (`test_thinking_level_paid.py:25-63`) only assert the run succeeded.
- Probe synonyms in extraction ("parrot", "bird", "macaw").
- Process retries: the sweep reruns a failing test once with `-n 0`; the maintain-models skill's 4e says to check whether a failure also happens for an existing provider of the same model before blaming the change, and names a known always-failing case: `test_structured_input_cot_prompt_builder` asserts `len(trace) == 5`, which is wrong for any `reasoning_capable` provider (`SKILL.md:590-600`).
- Results classification for PR bodies: ✅ / ⚠️ quality flake / ❌ real error (`SKILL.md:602-611`).

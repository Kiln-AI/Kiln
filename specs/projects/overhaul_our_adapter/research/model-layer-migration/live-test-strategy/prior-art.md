# Prior art: how LLM libraries structure provider tests

What five LLM client libraries and three evaluation harnesses do about tests that touch real model providers. Read on 2026-12-07, from shallow clones of each repository's default branch (commit hashes below) and from their published docs. Everything here is "what the source says" unless marked **Inference**.

| Project | Commit read | Date |
|---|---|---|
| [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) | `5cdc8fa` | 2026-12-07 |
| [BerriAI/litellm](https://github.com/BerriAI/litellm) | `72015ea` | 2026-12-07 |
| [langchain-ai/langchain](https://github.com/langchain-ai/langchain) (`libs/standard-tests` 1.2.0) | `22f34bc` | 2026-12-07 |
| [vercel/ai](https://github.com/vercel/ai) | `8f38181` | 2026-12-07 |
| [mozilla-ai/any-llm](https://github.com/mozilla-ai/any-llm) | `e06e400` | 2026-12-07 |

---

## 1. Pydantic AI: record and replay as the default, with the wire request asserted separately

### Philosophy

From [`tests/AGENTS.md`](https://github.com/pydantic/pydantic-ai/blob/main/tests/AGENTS.md):

> "VCR + public-API tests are the default. We test through the public API the way a user would (`Agent(...)`, `agent.run(...)`) against real provider responses recorded as cassettes — provider APIs are the ultimate judge of whether the code is correct when run as intended"

> "Unit tests still earn their place — for internal behavior … that you can't reach or reliably trigger through the public API … but also behavior a VCR test wouldn't actually protect: our cassette matchers aren't always sensitive to the request body, so a changed internal payload can still match an existing recording and pass green"

> "Recording cassettes needs provider API keys and isn't trivial, so contributors routinely under-test the real behavior — writing the VCR test a contributor couldn't is core maintainer work."

### Tooling and scale

- The VCR layer is **[cassetter](https://github.com/pydantic/pydantic-ai/pull/7175)**, a library by a Pydantic maintainer. It replaced vcrpy plus pytest-recording in PR #7175 (opened 2026-08-05). The PR reports "All 970 recordings replay as they are", with identical failure sets before and after (10,263 and 10,271 tests). `pyproject.toml` pins `cassetter>=0.13.0`.
- **Cassette count at `5cdc8fa`: 2,707 YAML cassettes** (counted with `find tests -path '*cassettes*' -name '*.yaml'`). 1,695 are in `tests/models/cassettes/` (200 MB on disk) and 343 in `tests/cassettes/` (39 MB). The largest per-file directories are `test_multimodal_tool_returns` (427), `test_bedrock` (154), `test_openai_responses` (131), `test_anthropic` (128) and `test_google` (105).
- Cassette path convention: `tests/<dir>/cassettes/<file_stem>/<test>.yaml`. A pre-commit hook, [`scripts/check_cassettes.py`](https://github.com/pydantic/pydantic-ai/blob/main/scripts/check_cassettes.py), fails on orphaned cassettes that no test claims.
- Inline snapshots ([inline-snapshot](https://github.com/15r10nk/inline-snapshot)) hold the expected outputs, so a re-record shows up as a reviewable diff in the test file rather than only in the YAML.

### The record workflow

From [`.claude/skills/testing-skill/SKILL.md`](https://github.com/pydantic/pydantic-ai/blob/main/.claude/skills/testing-skill/SKILL.md):

1. `source .env && uv run pytest path::test -v --tb=line --record-mode=rewrite` records the cassette.
2. Run again **without** `--record-mode` to check playback and fill in the `snapshot()` values.
3. `git diff tests/ -- ':!**/cassettes/**'` to review test changes, and `parse_cassette.py` to read the YAML.

Rules from `tests/AGENTS.md`: "Every cassette must be recorded by its own test … Never copy a cassette from another test, and never edit its requests or responses by hand." API-key fixtures default to `'mock-api-key'`, and real keys are read from the environment only when recording. The Vertex fixture skips locally unless `CI` is set or the run is recording (`tests/conftest.py:1974`).

### How drift is handled

Pydantic AI runs **no scheduled job that re-records cassettes against live providers**. Drift is handled in these ways:

- **Request drift (our code changes).** By default cassettes match on `method` and `uri` only, so a changed request body still replays. The guide lists four ways to catch it, in order of preference:
  1. **`request_capture` fixture**: an httpx `event_hooks={'request': [...]}` client. "event hooks run inside `AsyncClient.send`, above cassetter's transport patches, so the hook fires on replay too and observes the request the live code actually built". Tests snapshot a *projection* of the body (`message_shape`, `content_blocks`, `cache_breakpoints`) rather than the whole body.
  2. **`single_request_body(vcr)` snapshot**: puts the recorded payload in the test body for review. It does *not* catch drift, because the recording is frozen.
  3. **Per-test matcher**: `@pytest.mark.vcr(additional_matchers=['body'])`, with `ignore_json_paths` for fields that legitimately vary.
  4. **Capture the render**, when the SDK is mocked outright.
- **Stale cassettes.** `fail_partially_used_vcr_cassettes` (`tests/conftest.py:1341`) fails a test whose cassette has interactions left unplayed. `--strict-vcr-cassette-usage` also fails a cassette that played nothing.
- **Provider model drift.** `DEPRECATED_MODELS_IN_RECORDINGS` (`tests/conftest.py`, about line 1140) lists recorded models that the providers have since deprecated, each "with its retirement date and the issue tracking the move of its tests to a current model". Replay ignores the deprecation warnings, but "recording a new one must fail, so a test moves to a current model before it's re-recorded."
- **Cache-prefix invariant.** Every replayed conversation is checked: consecutive requests must extend the same serialized prompt-cache prefix. Tests that move the prefix on purpose say so with `@pytest.mark.moves_cache_prefix(reason=...)`. **Inference:** this is a cheap, suite-wide regression net for prompt caching (capability 7) that needs no live calls.
- **Cassette scrubbing.** [`tests/cassette_hooks.py`](https://github.com/pydantic/pydantic-ai/blob/main/tests/cassette_hooks.py) drops noisy headers, scrubs credentials and AWS account IDs, and converts smart quotes to ASCII so snapshots stay stable. A `uri_normalizer` lets a cassette recorded in one AWS account, GCP project or region replay in another.

### Live tiers that exist

- **Weekly gateway smoke test.** [`.github/workflows/gateway-model-health.yml`](https://github.com/pydantic/pydantic-ai/blob/main/.github/workflows/gateway-model-health.yml) runs every Monday at 10:00 UTC: `pytest tests/providers/test_gateway_catalog.py --run-gateway-live`, and posts to Slack on failure. The test is parametrized over every `gateway/*` known model name. For each model it does one `agent.run('Reply with exactly OK.')` and one `run_stream`, using `max_tokens=256`, or 4096 for models whose profile has `thinking_always_enabled`. It asserts only non-empty output and that the streamed chunks match the final output. The fixture fails rather than skips when the key is missing under `CI`.
- Opt-in live flags in the form `--run-<x>-live`, registered in `pytest_addoption`.
- Separate jobs pin a newer and an older dependency set (`latest-versions-canary-nightly.yml` and `test-lowest-versions`). These test dependency drift, not provider drift.
- Several scheduled "agentic" workflows (round-trip sweep, provider mapping sweep, streaming resilience sweep) run LLM agents that look for bugs and file issues. **Inference:** these are exploratory and not a regression gate.

### Shape of one test body over several providers

- `@pytest.mark.parametrize('model', ['openai', 'anthropic', 'google'], indirect=True)` with a `model` fixture that builds a configured `Model`.
- An `EXPECTATIONS: dict[tuple[str, bool], ...]` keyed by `(provider, stream)` for pure cartesian lookups.
- For mixed cases, a frozen `@dataclass Case` carries its own `snapshot()` and `marks` (xfail or skipif per case), and runs through "one minimal comprehensive test". "Each case carries its own snapshot (not the central test body), so a reviewer can read the cases top to bottom".
- `tests/refactor_capture.py` records the requests, streams and results of chosen tests on a base commit and on the working tree, and lists tests whose records differ. It is required for refactors of request building and streaming: "a refactor of how a model builds its request must leave the request it sends unchanged". **Inference:** this "differential replay" pattern applies directly to a LiteLLM-to-Pydantic AI swap.

---

## 2. LiteLLM: a 24-hour record cache, a scripted fake provider for wire contracts, and weekly live recording

LiteLLM has several tiers, each with its own contract. [`tests/AGENTS.md`](https://github.com/BerriAI/litellm/blob/main/tests/AGENTS.md):

> "Nothing on the other side of the call: `tests/unit`. A proxy we start with an upstream we script: `tests/integration`. Someone else's service with real credentials: `tests/e2e`."

> "Red when the claim in the name is broken. Prove it: mutate the behaviour, red. Restore, green. Put the mutation in the PR body"

> "Assert the whole value. Iterating `expected_body.items()` … cannot see an extra key. That is the shape of `stream_options.include_usage` (#19777, #28553)"

The same file warns that the linter "cannot see … blanket `--reruns`".

### a. A Redis-backed VCR with a 24-hour TTL, for the provider tests

[`tests/VCR_TESTING.md`](https://github.com/BerriAI/litellm/blob/main/tests/VCR_TESTING.md):

> "The first time a test runs we hit the live provider and record the HTTP exchange into Redis under `litellm:vcr:cassette:<test_id>`. Every subsequent run within 24h replays from Redis without touching the network. The 24h TTL means each new day's first run records again, so upstream API drift surfaces within a day."

Details from [`tests/_vcr_redis_persister.py`](https://github.com/BerriAI/litellm/blob/main/tests/_vcr_redis_persister.py):

- `CASSETTE_TTL_SECONDS = 24 * 60 * 60`. The TTL is not refreshed on read.
- A cassette is saved **only if the test passed**: "VCR redis save skipped …; test did not pass — leaving any prior cassette intact".
- `filter_non_2xx_response` drops non-2xx responses, so errors are never cached.
- `MAX_EPISODES_PER_CASSETTE` refuses to save a cassette whose request bodies are not deterministic, for example because they contain UUIDs and keep appending.
- Provider keys are needed "only on cache-miss (the daily re-record), not on replay". `LITELLM_VCR_DISABLE=1` forces every call to go live.

**Inference:** this gives "daily live" behaviour at the cost of one live run a day, without committing cassettes to the repository. A shared cache is the trade-off: a branch can replay a cassette that another branch recorded.

### b. Integration translation tests: an exact wire contract against a fake provider

[`tests/integration/translation/README.md`](https://github.com/BerriAI/litellm/blob/main/tests/integration/translation/README.md): each `TranslationTestCase` holds the request sent, the `expected_provider_request` and `expected_provider_headers` the fake provider must receive, the `mock_provider_response`, and the expected response. "The runner compares the provider request body, every provider header other than transport headers, and the LiteLLM response body in full, so an added, removed, renamed or moved field fails." Feature cases are `dataclasses.replace(<MODEL>_TEST_CASE, ...)` over one base case per model. Generated fields such as `id` and `created` use `unittest.mock.ANY`, and only for values LiteLLM itself generates.

[`tests/integration/README.md`](https://github.com/BerriAI/litellm/blob/main/tests/integration/README.md): "Tests are grouped by behavior, with no automatic test retries or fallback to paid provider calls". "Future recorded scenarios must use that replay-only implementation; missing recordings cannot fall back to a real provider." The scripted upstream exposes `GET /__observations` so tests can assert on the requests that actually arrived. Skips of the form `pytest.skip("BUG: <symptom>")` are collected into `execution.json`, "so the skip reasons double as the open bug list".

### c. E2E: record weekly, replay on weekdays

[`.github/workflows/e2e_record_replay.yml`](https://github.com/BerriAI/litellm/blob/main/.github/workflows/e2e_record_replay.yml):

- Saturday cron `0 8 * * 6`: **record** the `-m replayable` lane against real providers (`E2E_FIXTURE_MODE: record`, `--reruns 0`), then pack and upload a fixture bundle with a SHA-256 and 30-day retention.
- Weekday cron `0 8 * * 1-5`: **replay** "from the pinned bundle with zero egress".
- Replay matches calls by a canonical key. Volatile headers, credentials, unique markers, IDs, UUIDs and timestamps are replaced with placeholders, and object keys are sorted (`tests/e2e/AGENTS.md`, about line 133).
- [`tests/e2e/PROVIDER_CACHE.md`](https://github.com/BerriAI/litellm/blob/main/tests/e2e/PROVIDER_CACHE.md) caches only *complete* successful responses, with a completeness rule per endpoint. A Responses stream that never reached `response.completed` is not stored. A Bedrock ConverseStream must end with the `metadata` frame, which carries usage, "a stream cut between the two still names a stop reason but would replay as a free call". The body is checked against declared frame lengths to catch a stream truncated by one byte.
- Markers gate spend: `weekly: real-provider anomaly load test that spends real money; deselected unless E2E_WEEKLY_ANOMALY is set` (`tests/e2e/pytest.ini`).

### d. Reruns: narrow, not blanket

`tests/e2e/pytest.ini`: `--reruns 1 --only-rerun "kind='network'" --only-rerun "status_code=5[0-9][0-9]"`. Only network errors and 5xx responses are rerun, once. The record lane uses `--reruns 0`.

### e. Mutation testing in CI

[`.github/workflows/mutation-test.yml`](https://github.com/BerriAI/litellm/blob/main/.github/workflows/mutation-test.yml) runs mutmut 3.5.0 on manual dispatch, scoped by `[tool.mutmut]` in `pyproject.toml` to `litellm/proxy/management_endpoints/`. Covered in [mutation-testing.md](./mutation-testing.md).

### What happened to the old base-class pattern

LiteLLM used to have `tests/llm_translation/base_llm_unit_tests.py` (`BaseLLMChatTest`), a class each provider test subclassed. No file of that name and no `BaseLLMChatTest` class exist at `72015ea` (grep over `tests/`). **Inference:** LiteLLM moved from inheritance-based provider suites to data-driven cases (`TranslationTestCase`, `CostTrackingTestCase`, and e2e `DEPLOYMENTS` lists).

---

## 3. LangChain `langchain-tests`: one inherited suite per integration, capabilities declared by properties

### Structure

- [`libs/standard-tests`](https://github.com/langchain-ai/langchain/tree/master/libs/standard-tests), published as [`langchain-tests`](https://pypi.org/project/langchain-tests/) 1.2.0. `ChatModelIntegrationTests` (`langchain_tests/integration_tests/chat_models.py`, 3,595 lines, **48 test methods**) and `ChatModelUnitTests` (1,170 lines). Parallel suites exist for embeddings, tools, retrievers, vector stores, caches and sandboxes.
- An integration subclasses the suite and sets `chat_model_class` and `chat_model_params`. From the [docs](https://docs.langchain.com/oss/python/contributing/standard-tests-langchain): "a given test should pass only if the model supports the capability being tested. Otherwise, the test should be skipped … most standard tests provided by LangChain are opt-in by default to prevent false positives".
- Capability flags are boolean properties: `has_tool_calling`, `has_tool_choice`, `has_structured_output`, `structured_output_kwargs` (`function_calling`, `json_mode` or `json_schema`), `supports_json_mode`, `supports_image_inputs`, `supports_image_urls`, `supports_pdf_inputs`, `supports_audio_inputs`, `supports_image_tool_message`, `supports_pdf_tool_message`, `returns_usage_metadata` and `supports_anthropic_inputs`.
- Finer-grained usage checks: `supported_usage_metadata_details` returns `{"invoke": [...], "stream": [...]}` drawn from `audio_input`, `audio_output`, `reasoning_output`, `cache_read_input` and `cache_creation_input`. For each one, the subclass provides a hook (`invoke_with_cache_read_input()`, `invoke_with_reasoning_output()`, …) that builds a request known to produce it. The base test then asserts structure only: `isinstance(...get("cache_read"), int)` and `input_tokens >= sum(details)`. Example: [`libs/partners/anthropic/tests/integration_tests/test_standard.py`](https://github.com/langchain-ai/langchain/blob/master/libs/partners/anthropic/tests/integration_tests/test_standard.py) declares `cache_read_input` and `cache_creation_input` for both invoke and stream, and implements the hooks.
- Test names cover invoke, ainvoke, stream, astream, batch, conversation, usage_metadata (and the streaming variant), stop_sequence, tool_calling, tool_choice, tool_calling_with_no_arguments, tool_message_histories (string and list content), structured_output (sync, async, optional param), json_mode, pdf_inputs, audio_inputs, image_inputs, image_tool_message, pdf_tool_message, anthropic_inputs, message_with_name, agent_loop, stream_time (a benchmark) and unicode_tool_call_integration.
- Versioning advice from the README: "We encourage pinning your version to a specific version in order to avoid breaking your CI when we publish new tests."

### Tiers in the LangChain monorepo

- **Per PR:** `make test_vcr` runs `pytest --record-mode=none -m vcr tests/integration_tests/` "in playback-only mode (no API keys needed). Catches stale cassettes caused by test input changes without re-recording" ([`_test_vcr.yml`](https://github.com/langchain-ai/langchain/blob/master/.github/workflows/_test_vcr.yml), called from `check_diffs.yml`). A suite opts in to VCR with `enable_vcr_tests = True`. `base_vcr_config()` filters auth headers, and a gzip YAML serializer (`.yaml.gz`) keeps cassettes small.
- **Nightly:** [`integration_tests.yml`](https://github.com/langchain-ai/langchain/blob/master/.github/workflows/integration_tests.yml) runs `cron: "0 13 * * *"` ("daily at 1PM UTC") over every partner package on Python 3.11 and 3.14. Concurrency is keyed per (package, Python version) "so manual dispatch doesn't race the scheduled 'all libs' run against the same live API credentials".
- **Pre-release:** [`_release.yml`](https://github.com/langchain-ai/langchain/blob/master/.github/workflows/_release.yml) runs `make integration_tests` against live keys after the Test PyPI publish and before the real publish. A separate job tests the new core against previously *published* partner packages.
- **Retries and timeouts:** `libs/partners/anthropic/Makefile` runs `pytest -n auto --timeout 30 --retries 3 --retry-delay 1` (pytest-retry). It also runs an SDK smoke test (`test_chat_models.py::test_stream`) against two major ranges of the `anthropic` SDK.

---

## 4. Vercel AI SDK: real-response fixtures for unit tests, and a capability-gated live suite run by hand

- [`contributing/testing.md`](https://github.com/vercel/ai/blob/main/contributing/testing.md): "For provider response parsing tests, we aim at storing test fixtures with the true responses from the providers". Fixtures live in `__fixtures__/` folders, for example `packages/openai/src/responses/__fixtures__`. Streaming fixtures are raw chunk files (`*.chunks.txt`) captured with `includeRawChunks: true` and a `saveRawChunks` helper. Embedding vectors are trimmed ("Trim them to a few values per vector (e.g. 5)").
- Live suite: [`examples/ai-functions/src/e2e/feature-test-suite.ts`](https://github.com/vercel/ai/blob/main/examples/ai-functions/src/e2e/feature-test-suite.ts), 1,154 lines. `createFeatureTestSuite({name, models: {invalidModel, languageModels, embeddingModels, imageModels}, timeout, customAssertions})` builds `describe.each` over models. Each model carries a `capabilities` list (`textCompletion`, `objectGeneration`, `toolCalls`, `imageInput`, `pdfInput`, `audioInput`, `searchGrounding`, `embedding`, `imageGeneration`), and `describeIfCapability` gates each block. Each provider file is about 30 lines, for example `anthropic.test.ts` lists four models and an `errorValidator`. An `invalidModel` entry checks error mapping.
- The suite is run only by hand: `"test:e2e:all": "vitest run src/e2e/*.test.ts"` in `examples/ai-functions/package.json`, and no workflow in `.github/workflows/` calls it.
- Drift is caught outside the tests. `ai-provider-api-changes.yml` and `ai-provider-models.yml` open GitHub issues when an external `repository_dispatch` reports a provider API release or a change to a model list.

---

## 5. any-llm: one parametrized test body per capability, with narrow reruns

- [`tests/integration/`](https://github.com/mozilla-ai/any-llm/tree/main/tests/integration) has about 45 files named by capability (`test_completion.py`, `test_reasoning.py`, `test_response_format.py`, `test_parallel_tool_calls.py`, `test_cached_tokens.py`, `test_prompt_cache_key.py`, `test_exceptions.py`, `test_embedding.py`, `test_rerank.py`, …).
- **One test body runs against every provider.** A `provider` fixture is parametrized over all `LLMProvider` values (`tests/conftest.py:293`). Each capability has a map from provider to one cheap model (`provider_model_map`, `provider_reasoning_model_map`, `embedding_provider_model_map`, `rerank_provider_model_map`, …), for example `OPENAI: "gpt-5-nano"` and `ANTHROPIC: "claude-sonnet-4-6"`. Tests skip when a class flag is false (`if not llm.SUPPORTS_COMPLETION: pytest.skip(...)`).
- **Turning skips into failures in CI.** A missing key raises `MissingApiKeyError`, which causes a skip, *unless* the provider is in the `EXPECTED_PROVIDERS` env var. That variable is set in CI to the 25 providers with keys. "Listing the provider in EXPECTED_PROVIDERS forces a run so a misconfigured CI job fails loudly."
- **Retries.** `pytest_collection_modifyitems` adds `pytest.mark.flaky(reruns=5, reruns_delay=10, rerun_except=_NON_RETRYABLE_ERRORS)` to every integration test (`tests/integration/conftest.py`). The exclusions are authentication, insufficient funds, missing key, model not found, unsupported parameter, and the regex `Error code: (40[0-4]|422)`. The reason: "Retrying each of these 5 times with a 10s delay was most of the suite's wall time, so they fail on the first attempt."
- **Known gaps as data.** `_OTARI_SKIPPED_TESTS` maps test name to reason and issue link, for example `"no embedding model on the test account (otari-ai#1036)"`. Some entries carry dates ("Checked 2026-10-09").
- **When it runs** ([`tests-integration.yaml`](https://github.com/mozilla-ai/any-llm/blob/main/.github/workflows/tests-integration.yaml)): on push to `main`, on manual dispatch with a `-k` filter, and on PRs only when a maintainer adds the `run-integration-tests` label. The label is checked against the labeler's write permission and removed straight away, so "each run needs a fresh, deliberate act". Command: `pytest tests/integration -v -n auto … || [ $? -eq 5 ]`. There is no record and replay; every run is live.

---

## 6. Evaluation harnesses (only where they bear on test design)

- **Inspect AI** ([caching docs](https://inspect.aisi.org.uk/caching.html)): the cache key is model name and base URL, constructor args, the message history, epoch, generate config (temperature, top_p, …), tools and tool_choice. Default expiry is one week (`CachePolicy(expiry="1W")`, with `None` meaning forever). Each epoch is cached separately so repeats stay independent. The docs advise using dated model IDs so that a new version behind an alias misses the cache. `GenerateConfig` has `max_retries`, `timeout`, `attempt_timeout` and `stream_idle_timeout` ([reference](https://inspect.aisi.org.uk/reference/inspect_ai.model.html)). Outputs stopped by a content filter are never cached ([`_cache.py`](https://github.com/UKGovernmentBEIS/inspect_ai/blob/3f294e61b823d6bad5fc16706fc5825ea980c8ee/src/inspect_ai/model/_cache.py)).
- **promptfoo** ([caching](https://www.promptfoo.dev/docs/configuration/caching/)): successful responses are cached on disk for 14 days by default. "Error responses are not cached to allow for retry attempts", and empty responses are not cached either. 429 responses get exponential backoff, and 5xx retries are opt-in (`PROMPTFOO_RETRY_5XX`). `--repeat N` gives each repeat its own cache namespace, and the summary flags groups with both passes and failures, with a Wilson 95% interval ([temperature guide](https://www.promptfoo.dev/docs/guides/evaluate-llm-temperature/)).
- **Pydantic AI's user guide** ([Unit testing](https://ai.pydantic.dev/testing/)): use `TestModel` or `FunctionModel` in place of the real model, `Agent.override`, and `ALLOW_MODEL_REQUESTS=False` "to block any requests from being made to non-test models accidentally". It separates these deterministic tests from evals: "They don't tell you whether the model's answers are good; that is what evals are for."

**Inference:** eval harnesses treat a live response as a sample to be cached, keyed by every input that affects it, and invalidated by time or by a version bump. That fits Kiln's "daily" tier better than committed cassettes do.

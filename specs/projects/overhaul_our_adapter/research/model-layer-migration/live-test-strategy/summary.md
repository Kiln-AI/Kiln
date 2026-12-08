# Live test strategy

## Bottom line

- **Split the test tiers.** No mature LLM library relies on one kind of test. Each splits into:
  - (1) a free, offline tier on every PR that checks the **wire request** our code builds;
  - (2) live tiers on a schedule, which are the only place provider drift shows up;
  - (3) a live gate before release.
- **Offline tests run against a fake or a recording.** They use a scripted fake provider (LiteLLM), committed cassettes (Pydantic AI, about 2,700 of them; LangChain partners) or real-response fixtures (Vercel).
- **Live tests run on a schedule:** daily for LangChain, a 24 h re-record cache for LiteLLM, weekly for the Pydantic AI catalog smoke and the LiteLLM e2e recording, and before publish for LangChain.
- **A replayed cassette alone does not catch request drift.** Pydantic AI says its matchers ignore the body by default, and adds an httpx request hook that fires on replay too.
- **For Kiln:**
  - an adapter-agnostic suite parametrized over `adapter × target`, with targets drawn from a capability → models map;
  - offline against a local fake provider that records what it receives;
  - live daily on the cheapest model per provider;
  - live before release on a capability-sampled matrix;
  - reruns limited to transport errors.
- **To prove the replacement suite is at least as strong**, run mutmut 3.10 twice over `litellm_adapter.py`, once per suite, and diff the per-mutant results. This was measured on Kiln: 1,265 mutants in 250 s on 4 cores.

## Key findings

- **Pydantic AI: record and replay by default, with drift guards.** cassetter replaced vcrpy and pytest-recording in [PR #7175](https://github.com/pydantic/pydantic-ai/pull/7175) (Aug 2026). There are 2,707 cassettes at `5cdc8fa`. Workflow: record with `--record-mode=rewrite`, replay to fill `inline-snapshot` values, then review the diffs. Guards:
  - a test fails when its cassette has unplayed interactions;
  - a pre-commit hook rejects orphaned cassettes;
  - a list of deprecated recorded models lets old cassettes replay but forbids re-recording them;
  - a prompt-cache-prefix invariant is checked on every replay.

  The only scheduled live job is a weekly `--run-gateway-live` smoke over every gateway model: answer, stream, match. [tests/AGENTS.md](https://github.com/pydantic/pydantic-ai/blob/main/tests/AGENTS.md)
- **Pydantic AI asserts the request at the HTTP boundary.** "Our cassette matchers aren't always sensitive to the request body, so a changed internal payload can still match an existing recording and pass green". The fix is a `request_capture` fixture, an httpx `event_hooks` client "above cassetter's transport patches, so the hook fires on replay too". Tests snapshot body projections, not whole bodies.
- **LiteLLM has a test tier per contract:**
  - unit tests;
  - integration tests against a scripted upstream with an exact full-body wire contract and "no automatic test retries";
  - a 24 h-TTL VCR in Redis, so "upstream API drift surfaces within a day", saving only passing, 2xx exchanges;
  - e2e recorded live on Saturdays and replayed with zero egress Monday to Friday.

  [VCR_TESTING.md](https://github.com/BerriAI/litellm/blob/main/tests/VCR_TESTING.md), [translation README](https://github.com/BerriAI/litellm/blob/main/tests/integration/translation/README.md), [e2e_record_replay.yml](https://github.com/BerriAI/litellm/blob/main/.github/workflows/e2e_record_replay.yml)
- **LangChain `langchain-tests`: one inherited suite, capabilities opt in.** `ChatModelIntegrationTests` has 48 tests gated by `supports_*` and `has_*` properties. `supported_usage_metadata_details` plus hook methods test cache-read, cache-creation and reasoning tokens structurally. The release workflow runs integration tests on PRs in VCR playback only, live nightly at 13:00 UTC, and live before PyPI publish. [docs](https://docs.langchain.com/oss/python/contributing/standard-tests-langchain), [integration_tests.yml](https://github.com/langchain-ai/langchain/blob/master/.github/workflows/integration_tests.yml)
- **any-llm: one body, every provider, failures loud.** A `provider` fixture is parametrized over every provider, with one cheap model per provider per capability. The `EXPECTED_PROVIDERS` env var turns a missing-key skip into a failure in CI. Retries are `flaky(reruns=5, reruns_delay=10, rerun_except=[auth/402/404/400/422…])`. [conftest](https://github.com/mozilla-ai/any-llm/blob/main/tests/integration/conftest.py)
- **Vercel AI SDK.** Unit tests parse real provider responses stored in `__fixtures__` (raw stream chunks included). A capability-tagged live `createFeatureTestSuite` (about 30 lines per provider) exists but is run only by hand. [contributing/testing.md](https://github.com/vercel/ai/blob/main/contributing/testing.md)
- **Retries are narrow everywhere.** LiteLLM e2e reruns once and only on network errors or 5xx. any-llm excludes auth, funds and 4xx. LiteLLM's guide calls blanket `--reruns` a smell. promptfoo and Inspect never cache errors.
- **No project enforces a dollar budget inside a test run** (not found). Spend is limited by choosing the cheapest model per provider, tiny prompts with `max_tokens` (raised for models that always think), marker or flag gating, timeouts, and caching.
- **mutmut 3.10 works on Kiln's async adapter code.** Async trampoline bugs [#454](https://github.com/boxed/mutmut/issues/454) and [#525](https://github.com/boxed/mutmut/issues/525) are fixed. The fork-inherits-dead-thread-pool hang [#578](https://github.com/boxed/mutmut/issues/578) is fixed, with `process_isolation = "forkserver"` as the documented escape hatch. xdist is supported for the clean and stats runs only. Traps:
  - editable installs shadow the `mutants/` sandbox, as LiteLLM's CI also documents;
  - the root `conftest.py` must go in `also_copy`;
  - `mutants/` must exist before Python starts.

  There is no built-in "changed lines" filter; cosmic-ray's `cr-filter-git` has one.
- **Measured on Kiln, 2026-12-07:**
  - mutmut: 1,265 mutants of `litellm_adapter.py` against the four `test_litellm_adapter*.py` files in **250 s** on 4 cores; 80.3 % killed, 246 survived.
  - cosmic-ray: 925 mutants, about 2 h serial (estimated).
  - The kill-set diff (by mutant name, across two `mutants_dir`s) found 197 old-only kills when the "new" suite was a one-file subset.

## Details

- [prior-art.md](./prior-art.md): how each project structures provider tests, with file paths, config values and quotes. Read it to copy a specific mechanism.
- [patterns.md](./patterns.md): side-by-side comparisons and a recommendation for Kiln on each question: record/replay vs live, tiers, cost and model sampling, flaky handling, wire request vs response, one body over several backends, drift.
- [mutation-testing.md](./mutation-testing.md): mutmut vs cosmic-ray, async and xdist behaviour, the measured run and its config, how to scope, the tested kill-set comparison procedure with code, caveats, and LiteLLM's mutation CI.

## Open questions / gaps

- **Wire capture for both adapters.** Whether LiteLLM and Pydantic AI can both take an injected httpx client for every Kiln provider was not checked; that belongs to litellm-coupling and pydantic-ai-fit. A local fake-provider server avoids the question.
- **Dollar costs.** No project publishes what its live tiers cost per run; not found.
- **mutmut timeouts.** The 2 timeouts in the measured run were not looked into. The run used Kiln's venv with `-n auto` removed. Running against Kiln's real pytest config (with `-p no:xdist` added) was not tested.
- **cosmic-ray runtime** is an estimate; only `init` was run.
- **Per-line test selection.** mutmut's per-line selection is in the "Unreleased" section of its changelog. 3.10.0 maps tests per function, which is what was measured.
- **Pydantic AI live testing.** Beyond the weekly gateway smoke and opt-in flags, no scheduled live provider suite was found. Whether maintainers re-record cassettes in bulk on a cadence is not documented.

## Sources

- [pydantic-ai tests/AGENTS.md](https://github.com/pydantic/pydantic-ai/blob/main/tests/AGENTS.md) (commit 5cdc8fa, 2026-12-07); [testing-skill](https://github.com/pydantic/pydantic-ai/blob/main/.claude/skills/testing-skill/SKILL.md); [PR #7175](https://github.com/pydantic/pydantic-ai/pull/7175); [gateway-model-health.yml](https://github.com/pydantic/pydantic-ai/blob/main/.github/workflows/gateway-model-health.yml); [Pydantic AI unit testing docs](https://ai.pydantic.dev/testing/)
- LiteLLM (commit 72015ea, 2026-12-07): [tests/AGENTS.md](https://github.com/BerriAI/litellm/blob/main/tests/AGENTS.md), [VCR_TESTING.md](https://github.com/BerriAI/litellm/blob/main/tests/VCR_TESTING.md), [_vcr_redis_persister.py](https://github.com/BerriAI/litellm/blob/main/tests/_vcr_redis_persister.py), [integration README](https://github.com/BerriAI/litellm/blob/main/tests/integration/README.md), [translation README](https://github.com/BerriAI/litellm/blob/main/tests/integration/translation/README.md), [e2e_record_replay.yml](https://github.com/BerriAI/litellm/blob/main/.github/workflows/e2e_record_replay.yml), [PROVIDER_CACHE.md](https://github.com/BerriAI/litellm/blob/main/tests/e2e/PROVIDER_CACHE.md), [mutation-test.yml](https://github.com/BerriAI/litellm/blob/main/.github/workflows/mutation-test.yml)
- LangChain (langchain-tests 1.2.0, commit 22f34bc): [standard tests docs](https://docs.langchain.com/oss/python/contributing/standard-tests-langchain), [API reference](https://reference.langchain.com/python/langchain-tests/integration_tests/chat_models/ChatModelIntegrationTests), [integration_tests.yml](https://github.com/langchain-ai/langchain/blob/master/.github/workflows/integration_tests.yml), [_test_vcr.yml](https://github.com/langchain-ai/langchain/blob/master/.github/workflows/_test_vcr.yml), [_release.yml](https://github.com/langchain-ai/langchain/blob/master/.github/workflows/_release.yml)
- Vercel AI (commit 8f38181): [contributing/testing.md](https://github.com/vercel/ai/blob/main/contributing/testing.md), [feature-test-suite.ts](https://github.com/vercel/ai/blob/main/examples/ai-functions/src/e2e/feature-test-suite.ts)
- any-llm (commit e06e400): [integration conftest](https://github.com/mozilla-ai/any-llm/blob/main/tests/integration/conftest.py), [tests-integration.yaml](https://github.com/mozilla-ai/any-llm/blob/main/.github/workflows/tests-integration.yaml)
- [Inspect caching](https://inspect.aisi.org.uk/caching.html), [Inspect model reference](https://inspect.aisi.org.uk/reference/inspect_ai.model.html), [promptfoo caching](https://www.promptfoo.dev/docs/configuration/caching/), [promptfoo repeat guide](https://www.promptfoo.dev/docs/guides/evaluate-llm-temperature/), [pytest-rerunfailures](https://github.com/pytest-dev/pytest-rerunfailures)
- [mutmut README](https://github.com/boxed/mutmut/blob/main/README.rst) and [HISTORY](https://github.com/boxed/mutmut/blob/main/HISTORY.rst) (v3.10.0, commit 7b16732); issues #454, #525, #578; [cosmic-ray concepts](https://github.com/sixty-north/cosmic-ray/blob/master/docs/source/concepts.rst) and [git filter](https://github.com/sixty-north/cosmic-ray/blob/master/src/cosmic_ray/tools/filters/git.py) (v8.9.0)
- [Petrović et al., TSE 2021 (arXiv 2102.11378)](https://arxiv.org/abs/2102.11378v2); [State of Mutation Testing at Google, ICSE-SEIP 2018](https://research.google/pubs/state-of-mutation-testing-at-google/); [Meta ACH, arXiv 2501.12862](https://arxiv.org/abs/2501.12862)

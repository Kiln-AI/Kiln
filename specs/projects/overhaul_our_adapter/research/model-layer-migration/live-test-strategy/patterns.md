# Patterns for tiered, adapter-agnostic live LLM tests

This file sets the evidence from [prior-art.md](./prior-art.md) side by side, one design question at a time, and ends each section with a recommendation for Kiln. Recommendations are **inference** from the cited sources, not facts about them. Kiln's existing `paid` and `prerelease` pytest markers and its `--runpaid` and `--runprerelease` flags (root `pyproject.toml` and `conftest.py`) are taken as the starting point. What the current tests cover belongs to the test-coverage-inventory subtopic.

---

## 1. Record and replay versus live

| Approach | Who | Catches provider drift? | Catches our request drift? | Cost per CI run | Repository weight |
|---|---|---|---|---|---|
| Committed cassettes, re-recorded by hand | Pydantic AI (2,707 cassettes, about 240 MB in the two largest dirs), LangChain partners (`.yaml.gz`) | No; only when someone re-records | Only with a body matcher or a request hook (default matching is method + URI) | $0 | High |
| Cassettes in a 24 h TTL cache, re-recorded on the first run of the day | LiteLLM `tests/llm_translation` and others ([VCR_TESTING.md](https://github.com/BerriAI/litellm/blob/main/tests/VCR_TESTING.md)) | Yes, within a day | Partly; a new request misses the cache and goes live | One live pass a day | None (Redis) |
| Record weekly, replay on weekdays from a pinned bundle | LiteLLM e2e ([workflow](https://github.com/BerriAI/litellm/blob/main/.github/workflows/e2e_record_replay.yml)) | Weekly | Replay matches on a canonical content hash, so yes | One live pass a week | CI artifact |
| Real-response fixtures under unit tests (copied in by hand) | Vercel AI SDK (`__fixtures__`, `*.chunks.txt`) | No | Not by itself; unit tests assert the request separately | $0 | Medium |
| Scripted fake provider with an exact wire contract | LiteLLM `tests/integration/translation` | No | Yes: full body, headers and response | $0 | Low |
| Always live | any-llm integration, LangChain nightly, Pydantic AI weekly gateway smoke | Yes | Yes | Full | None |

Findings:

- **A replayed cassette does not prove the request is still right.** Pydantic AI says so outright: "our cassette matchers aren't always sensitive to the request body, so a changed internal payload can still match an existing recording and pass green" ([tests/AGENTS.md](https://github.com/pydantic/pydantic-ai/blob/main/tests/AGENTS.md)). Its preferred fix is an httpx `event_hooks` request tap that fires on replay too. LiteLLM's fix is a fake upstream plus a full-body compare.
- **Record only good responses.** LiteLLM saves a cassette only if the test passed and the response was 2xx. LiteLLM's e2e cache keeps only complete streams. promptfoo never caches errors or empty responses ([docs](https://www.promptfoo.dev/docs/configuration/caching/)). Inspect never caches content-filtered outputs.
- **Key on every input that changes the answer, and use dated model IDs.** Inspect's cache key includes constructor args, generate config, tools and tool_choice, and it warns that undated aliases resolve to new versions ([caching](https://inspect.aisi.org.uk/caching.html)).

**Recommendation for Kiln:**

- (a) An offline, adapter-agnostic suite that runs on every PR:
  - provider-shaped responses from a fake upstream or from fixtures;
  - assertions on the **wire request**, captured at the HTTP boundary.
- (b) Live tiers that never replay; they are where provider drift shows up.
- (c) Optionally, cassettes for one small set of multi-turn scenarios that are expensive to set up, such as a reasoning round-trip with signatures or a prompt-cache hit. Record them from the live tier, and re-record them by hand like Pydantic AI does.
- Do not commit thousands of cassettes. At Kiln's model × provider matrix, the Pydantic AI model would grow the repository by hundreds of MB, and the cassettes would still need a body matcher to catch request drift.

## 2. Tiers: per PR, daily, pre-release

| Tier | Prior art | What runs |
|---|---|---|
| Per PR (free) | LangChain `make test_vcr`, playback only; Pydantic AI full replay suite; LiteLLM unit + integration against a scripted upstream | Offline only. A stale cassette fails (Pydantic AI `fail_partially_used_vcr_cassettes`; LangChain `--record-mode=none`). |
| Per PR (paid, opt-in) | any-llm `run-integration-tests` label, checked against write permission and removed after each run | Live, gated on a maintainer action. |
| Nightly / daily | LangChain `cron 0 13 * * *` over all partner packages; LiteLLM 24 h TTL re-record; LiteLLM e2e replay Mon–Fri | Live smoke over the whole provider list, cheap model per provider. |
| Weekly | Pydantic AI gateway model health (Mon); LiteLLM e2e record (Sat); LiteLLM `weekly` marker for the load test that spends money | Broad catalog sweep, or re-recording. |
| Pre-release | LangChain `_release.yml` runs `make integration_tests` against live keys after the Test PyPI publish and before the real publish, and tests new core against *published* partners | Live, blocking the release. |

Patterns worth copying:

- **Fail instead of skip when a key is missing, in the tiers that must cover a provider.** any-llm uses `EXPECTED_PROVIDERS`. Pydantic AI's gateway fixture runs `pytest.fail` if the key is missing under `CI`. Otherwise a missing secret makes a green run mean nothing.
- **Concurrency groups per credential.** LangChain keys concurrency per (package, Python version) so a manual run and the scheduled run don't race on the same API keys and rate limits.
- **Report failures to a channel.** Pydantic AI sends a Slack webhook on failure. Pydantic AI's latest-versions canary files one deduplicated issue per failure signature.

**Recommendation for Kiln:**

- **Daily tier:**
  - one cheapest model per provider (any-llm's per-capability `provider_model_map` shape);
  - the full adapter-agnostic capability suite, run against each adapter;
  - fails loudly on a missing key;
  - posts to Slack.
- **Pre-release tier:**
  - Kiln's existing `prerelease` set;
  - plus the capability suite over a sampled model × provider matrix (section 3);
  - runs against both adapters while both exist.
- Keep the full `paid` matrix as a manual or weekly sweep. This matches Pydantic AI's weekly gateway catalog smoke, which checks only that each listed model answers, streams, and returns matching streamed and final text.

## 3. Cost budgeting and model sampling

What the prior art does:

- **Cheapest model per provider, prompts kept tiny.** any-llm maps each provider to a small model (`gpt-5-nano`, `gpt-4.1-nano`, `gemini-2.5-flash-lite` via OpenRouter, `qwen3:0.6b` for Ollama). Pydantic AI's smoke prompt is `'Reply with exactly OK.'` with `max_tokens=256`, or 4096 for models that always think: "a tiny budget can be exhausted before a visible reply is produced".
- **A separate model map for each capability.** any-llm has `provider_reasoning_model_map`, `embedding_provider_model_map`, `rerank_provider_model_map` and `provider_image_model_map`. A capability is tested on one model that has it, not on every model.
- **Marker-gated spend.** LiteLLM's `weekly` marker is "deselected unless E2E_WEEKLY_ANOMALY is set". Pydantic AI uses `--run-gateway-live`.
- **Bounded runtime as a budget proxy.** LangChain uses `--timeout 30`. Pydantic AI's `PYTEST_TEST_BUDGET_SECONDS` fails a test that runs longer than the budget unless it is marked `slow` (`tests/cost_guards.py`).
- None of the projects studied enforces a dollar budget inside the test run. **Gap:** this was not found anywhere. Inspect and promptfoo cut spend through caching rather than through budgets.

**Recommendation for Kiln:**

- Sample the matrix by **capability**, not by model:
  - for each capability on the list, pick one model per provider that supports it, preferring the cheapest;
  - add every model that has a model-specific code path (a reasoning-effort mapping, a temperature or top_p restriction, a thinking-signature family).
- Record token usage and the computed cost per test in a JSON artefact: Kiln already computes cost, and Pydantic AI uses genai-prices. Fail the tier when the total passes a threshold, so a runaway test is caught by the next run.
- Prefer dated model IDs in the daily tier's model map (Inspect's advice). Keep a dated list of known-deprecated models, as Pydantic AI does with `DEPRECATED_MODELS_IN_RECORDINGS`, so retirements show up as planned work rather than red builds.

## 4. Flaky tests and retries

| Project | Policy |
|---|---|
| any-llm | `flaky(reruns=5, reruns_delay=10, rerun_except=[auth, insufficient funds, missing key, model not found, unsupported param, r"Error code: (40[0-4]\|422)"])` on every integration test |
| LiteLLM e2e | `--reruns 1 --only-rerun "kind='network'" --only-rerun "status_code=5[0-9][0-9]"`. Record lane `--reruns 0`. Integration tier: "no automatic test retries". `tests/AGENTS.md` calls blanket `--reruns` a smell. |
| LangChain partners | `--retries 3 --retry-delay 1` (pytest-retry) plus `--timeout 30` |
| Pydantic AI | Replay is deterministic, so no reruns. The weekly smoke gives the agent `retries={'tools': 3, 'output': 3}` (model-level retries, not test reruns). |
| promptfoo / Inspect | Retries inside the client: backoff on 429, opt-in 5xx retries, `max_retries`, `attempt_timeout`, `stream_idle_timeout` |

[pytest-rerunfailures](https://github.com/pytest-dev/pytest-rerunfailures) supports `--only-rerun` (regex, matched across the `__cause__`/`__context__` chain), `--rerun-except`, `--reruns-delay`, `--reruns-delay-backoff-factor`, and ini-file `only_rerun` and `rerun_except` lists.

**Recommendation for Kiln:**

- Rerun only transport failures, and at most once or twice with backoff: 429, 5xx, timeouts and connection errors. Use `--only-rerun` with the typed error classes the new adapter raises, so the list doubles as a test of the error mapping (capability 14).
- Never rerun assertion failures. Model nondeterminism belongs in the test design:
  - structural assertions (types, non-empty, `input_tokens >= sum(details)` as LangChain does);
  - deterministic prompts ("Reply with exactly OK");
  - `temperature=0` where the model allows it.
- For a capability that is known to be broken on one provider, use a data table of skips or strict xfails with issue links: any-llm's `_OTARI_SKIPPED_TESTS`, LiteLLM's `pytest.skip("BUG: …")` list, and LiteLLM's codex "strict xfail … never on a flake".

## 5. Asserting on the wire request versus the response

The projects agree that the **request** is where an adapter's correctness lives, and that it can be checked without spending money:

- **Pydantic AI:** capture at the httpx boundary (`RequestCapture`, an `event_hooks` client), snapshot a *projection* of the body, and avoid field-by-field asserts alongside a snapshot. "Pin recorded facts in the test body, never in the cassette alone." `refactor_capture.py` diffs the requests that chosen tests send on a base commit and on the working tree.
- **LiteLLM:** compare the full provider request body and headers ("an added, removed, renamed or moved field fails"). "Assert the whole value", because iterating `expected.items()` "cannot see an extra key".
- **The response side** is asserted structurally in live tiers (LangChain usage-detail invariants, Vercel `errorValidator`, any-llm `isinstance(result, ChatCompletion)`) and exactly in replay tiers (Pydantic AI `snapshot()` over messages).

**Recommendation for Kiln:**

- An adapter-agnostic test can assert the wire request only if both adapters send through an HTTP client Kiln can tap, or if Kiln captures at a proxy. Two options:
  - (a) inject an httpx client with request hooks into both LiteLLM and Pydantic AI. Pydantic AI providers take `http_client`; whether LiteLLM supports injection per provider belongs to the litellm-coupling and pydantic-ai-fit subtopics;
  - (b) a local fake-provider server, LiteLLM-integration style, that records what it receives at `/__observations` and plays back canned provider responses. Option (b) works for any adapter and any SDK, Bedrock's botocore included.
- Assert **projections** of the request that match Kiln's own claims:
  - the reasoning-effort field and its value;
  - temperature and top_p present or absent;
  - `cache_control` placement;
  - response_format, tool_choice and tools shape;
  - the PDF plugin config for OpenRouter;
  - embedding dimensions.
- Don't snapshot the full body. Full-body snapshots differ between LiteLLM and Pydantic AI for reasons Kiln doesn't care about.

## 6. One test body, several backends

Four shapes were found:

1. **Subclass a base suite and declare capabilities as properties.** LangChain `ChatModelIntegrationTests`: 48 tests, opt-in flags, and hook methods for scenarios only the subclass can build (`invoke_with_cache_read_input`).
2. **Capability-tagged model list, gated `describe` blocks.** Vercel `createFeatureTestSuite`, where each provider file is about 30 lines.
3. **A parametrized fixture plus a model map per capability, with a skip on a class flag.** any-llm `provider` fixture with `SUPPORTS_*`.
4. **An indirect `model` fixture plus per-case dataclasses with their own expectations and marks.** Pydantic AI `Case(id, model, expected_messages=snapshot(...), marks=...)`.

**Recommendation for Kiln:**

- Combine shapes 3 and 4. Parametrize over an **`adapter` axis** (`litellm`, `pydantic_ai`) × a **target axis** (provider, model), with each target drawn from a capability → models map derived from `ml_model_list.py` flags.
- The test body calls Kiln's adapter interface (the same entry point the app uses), not either library.
- Per-case expectations, and per (adapter, provider) xfails with issue links, live in data tables. A reviewer can then see where the two adapters differ without reading test code.
- While both adapters exist, the same body running on both is the parity check. When LiteLLM is removed, its axis value is deleted and nothing else changes.
- Pin the capability list in one place, as LangChain does with its `supports_*` properties. A new capability then fails loudly on every target that hasn't declared support or non-support. Copy LangChain's opt-in default: a test runs only where support is declared, so it can't fail on a capability the target doesn't have.

## 7. Drift: what to do when the provider changes underneath

- **Daily live re-check.** LangChain nightly, any-llm on every push to `main`, LiteLLM's 24 h TTL.
- **Model retirements as tracked data.** Pydantic AI `DEPRECATED_MODELS_IN_RECORDINGS`, with retirement dates and issue links.
- **External watchers that open issues.** Vercel `ai-provider-api-changes.yml` and `ai-provider-models.yml`. Kiln's own `kiln-model-sweep` and `kiln-check-deprecation` skills play this role.
- **Cheap invariant nets over replayed data.** Pydantic AI checks on every replay that the prompt-cache prefix only extends.

**Recommendation for Kiln:**

- Make the daily tier the drift detector, and route its failures to the people who maintain the model list.
- Keep replayed fixtures few and dated. Each fixture records when it was captured and from which model ID, so a stale fixture is easy to find.

# V-py. Vercel AI SDK for Python (PyPI `ai`): trajectory, code at HEAD, live re-test, and "wait for v1?"

Question: is "wait for the Python SDK's v1" a viable plan for Kiln, and would it end up better than Pydantic AI's
`direct` API? This file covers the Python package only. The TypeScript SDK (vercel/ai) is covered separately and is
mentioned here only where the Python design is compared with it.

Checked 2026-12-07. Repo snapshot: vercel-labs/ai-python `main` = `9ba5917` (2026-12-03), which is the `v0.10.3` tag
and the latest PyPI release. Paths are relative to `src/ai/` at that commit unless they start with `tests/`, `docs/` or
`README.md`.

Raw material:
- `data/V_py_raw_web_notes.txt`: quotes and URLs for issues, PRs, releases, docs, blog posts, talks, people.
- `data/V_py_raw_git_history.txt` (`scripts/V_py_git_history.py`): commits and authors by month.
- `data/V_py_raw_provider_resolution.txt` (`scripts/V_py_provider_resolution.py`): offline check of which provider ids
  resolve to a direct adapter.
- `data/V_py_raw_harness_ai_0_10_3.json`: the X_E harness re-run on 0.10.3. `data/V_py_raw_harness_compare.txt`
  (`scripts/V_py_compare_harness.py`) compares it with 0.10.1.
- `data/V_py_raw_probes*.json` (`scripts/V_py_probes.py`): live probes for the stateless Responses default and for the
  Anthropic route without the gateway. Runs 1-4 are explained in §4.
- `scripts/V_py_or_usage.py`: reads the OpenRouter key's spend counter without printing the key.

---

## TL;DR

1. **No v1 plan has been announced.** There is no roadmap file, milestone, roadmap issue, GA date or GA criteria
   anywhere in the repo, the docs, the blog or on X. The package is "Development Status :: 4 - Beta". Vercel's guide
   says "APIs may change before general availability"
   ([KB](https://vercel.com/kb/guide/python-and-ai-sdk)). At EuroPython (July 2026) the maintainers said "none of this is
   quite a stable API yet". "Wait for v1" has no date and no definition attached to it.
2. **The team has said it will not mirror the TypeScript SDK.** A maintainer answered a parity proposal with "I wouldn't
   target parity with the TypeScript AI SDK in the abstract, because this is not a goal for this project"
   ([#224](https://github.com/vercel-labs/ai-python/issues/224)). At EuroPython they said "we were not looking much into
   JavaScript at all ... We optimized for Python and nothing else." The TS SDK's breadth (around 40 native provider
   packages and the LanguageModelV3 spec) is therefore not a preview of the Python v1. The Python SDK reuses only the TS
   ecosystem's *npm package names*: it uses them as dispatch keys taken from models.dev (`providers/base.py:697-713`).
   It also speaks the AI Gateway's v3/v4 wire protocol.
3. **Native providers are still OpenAI-compatible and Anthropic-compatible only.** That covers 2 of Kiln's 21 providers
   natively, plus the OpenAI-compatible ones through `base_url`. Gemini, Vertex and Bedrock have no path except the
   hosted gateway. A community PR for a native Google provider (+2,945 lines) was closed with "This is on our road-map
   but I think we'll drive this ourselves" (msullivan, 2026-08-17, [#225](https://github.com/vercel-labs/ai-python/pull/225)).
   Nothing has landed in the 16 weeks since. An internal Gemini PR (#99, May) was also closed unmerged. No statement
   exists for Bedrock, Vertex, Mistral, Groq or logprobs.
4. **Where the effort goes.** Since 2026-09-01, the direct OpenAI and Anthropic providers changed by 320 lines in
   total. External agent harnesses (Claude Code / Codex / Pi wrappers) changed by 5,958 lines, telemetry by about
   4,700, and ops (TypeSafe "Jev" decisions) by 985. Gateway-only features keep shipping first: embeddings, rerank,
   transcription, image, video, and the Jev launch post requires `AI_GATEWAY_API_KEY`.
5. **The code is unchanged since X_C, and so are the live results.** X_C analysed `9ba5917`, which is still HEAD. The
   0.10.1 to 0.10.3 diff touches neither provider protocol (80 lines in total, mostly pickling, OTel and a gateway SSE
   fix). The X_E harness on 0.10.3 gave **100/100 identical cells** to 0.10.1. Re-verified live:
   - A stateless Responses server still fails silently (`status: "failed"`, empty message, no exception).
   - Anthropic `redacted_thinking` is still dropped. The raw SDK received 3 redacted blocks. `ai` returned only the
     text and replayed only the text.
6. **The Anthropic route works without the gateway.** It ran through OpenRouter's Anthropic-compatible "Skin" at
   `https://openrouter.ai/api` with a plain `api_key` (x-api-key accepted). Signature replay on a thinking + tool turn
   worked, as did structured output, streamed parallel tool calls and typed 401 errors.
7. **Bus factor is 2.** Andrey Buzin (68% of commits) and Michael J. Sullivan (27%) wrote 95%. Both are ex-Gel/EdgeDB,
   now at Vercel. Sullivan has no commits since 2026-11-10, and his four open drafts were closed on 2026-11-30.
8. **Verdict from the Python side.** Waiting is not a plan: there is no announced v1, no promise of the providers
   Kiln needs, and an explicit "not a goal" on TS parity. If the criteria in §5 are met it would be a nicer typed core
   than Pydantic AI's for Kiln's use. Today it fails 6 of the 12 criteria outright and meets 3 of them only partly.
   Recommendation: proceed with Pydantic AI `direct`, and re-check `ai` at specific triggers (§5.3).

---

## 1. What changed since X_C's snapshot (9ba5917)

- `git fetch` on both clones: `origin/main` is still `9ba5917` (2026-12-03 10:05 PT), the commit tagged `v0.10.3`. It
  is the PyPI latest (uploaded 2026-12-03 18:14 UTC). **No commits have landed on main since X_C.**
- New since then, off main:
  - Branch `fix/ai-gateway-finish-provider-metadata` / open PR
    [#399](https://github.com/vercel-labs/ai-python/pull/399) (Ricardo Gonzalez, Vercel, 2026-12-07). It keeps
    `finish.providerMetadata` (`gateway.cost`, `generationId`) from the gateway stream. It is gateway-only.
- The X_E harness tested 0.10.1. The 0.10.1 to 0.10.3 diff (`git diff --stat v0.10.1 v0.10.3 -- src`) is 12 files,
  +80/-23:
  - `get_model` raises `UnsupportedProviderError` instead of `assert` for an unknown prefix (`models/core/model.py:155-156`).
  - Picklable exceptions (`errors.py:289-292`).
  - Base64 `FileEvent` JSON.
  - The gateway SSE parser moved to `httpx.EventSource` (`providers/ai_gateway/client/_client.py:291`, fixing
    [#388](https://github.com/vercel-labs/ai-python/issues/388)).
  - MCP and OTel fixes.
  - **`providers/openai/*` and `providers/anthropic/*` are byte-identical.**

## 2. Trajectory and roadmap

### 2.1 Stated plans (everything found)

| Topic | What exists | Source |
|---|---|---|
| Roadmap / milestones / GA plan / 1.0 | **None.** No ROADMAP file, no GitHub milestones, Discussions holds only the default welcome post, no roadmap issue. `CHANGELOG.md` is 6 lines pointing to Releases: "`ai` is in public beta starting with 0.3.0." | repo; [discussions](https://github.com/vercel-labs/ai-python/discussions) |
| Stability statement | "The AI SDK for Python is in public beta" (`README.md:5-6`). "APIs may change before general availability." EuroPython: "Sort of none of this is quite a stable API yet". Third-party coverage: "found no stable-version commitment or compatibility guarantee". | [KB guide](https://vercel.com/kb/guide/python-and-ai-sdk); [talk transcript 25:38](https://tidytalks.com/talks/europython-2026/import-ai-building-agents-can-be-simple-yury-selivanov-michael-sullivan--CMuvmaJNRyGVTt3gNgpcJQ); [Kaleido Field](https://kaleidofield.com/news/vercel-ai-sdk-python-public-beta-agent-loops) |
| Version relationship to TS | "The Python beta has a separate version cycle from AI SDK 7 for TypeScript." "It doesn't use the TypeScript SDK's functions or version numbers." | [Gateway docs](https://vercel.com/docs/ai-gateway/sdks-and-apis/ai-sdk-python), [SDKs and APIs](https://vercel.com/docs/ai-gateway/sdks-and-apis) |
| Mirroring the TS provider spec / reusing TS providers | **Explicitly not a goal**: "I wouldn't target parity with the TypeScript AI SDK in the abstract, because this is not a goal for this project" (anbuzin, 2026-07-20). "Believe it or not, we were not looking much into JavaScript at all. This is from ground up written for Python" (EuroPython 18:10). Selivanov: "quite different from its [JS] counterpart". | [#224](https://github.com/vercel-labs/ai-python/issues/224); talk; [EuroPython interview](https://www.youtube.com/watch?v=EhfQUtZHgaM) |
| Native Gemini | "This is on our road-map but I think we'll drive this ourselves" (msullivan, 2026-08-17, closing a community Google provider PR). An internal "Implement a Gemini wrapper" PR [#99](https://github.com/vercel-labs/ai-python/pull/99) (May) was closed unmerged; branch `implement-gemini` was last touched 2026-05-11. Nothing on main as of 2026-12-07. | [#225](https://github.com/vercel-labs/ai-python/pull/225) |
| Native Bedrock / Vertex / Azure / Mistral / Groq / OpenRouter | **No statement found** (searched the issues and PRs API, docs and blog). | - |
| Embeddings / rerank outside the gateway | "we intend to support those through the `ai.generate` core API ... this area is under active construction" (2026-07-20). Embeddings then shipped, gateway-only ([#255](https://github.com/vercel-labs/ai-python/pull/255), 2026-08-14). | [#224](https://github.com/vercel-labs/ai-python/issues/224) |
| Logprobs | **No mention anywhere** (code, issues, PRs, docs). | - |
| Errors on failed Responses streams | Maintainer: "We seem to have some inconsistencies in how we handle stream time errors". The fix PR was closed in favour of `finish_reason="error"` plus `status="failed"` metadata. | [#228](https://github.com/vercel-labs/ai-python/pull/228) |
| Launch post | No dedicated vercel.com blog post for the Python SDK was found. It appears as a row in "Python on Vercel is now generally available" (2026-10-15) and as "AI SDK for Python (Beta)" in the GA changelog. The Jev post (2026-10-02) announced a release, and its example needs an AI Gateway key. Earliest third-party report: public beta 2026-07-19. | [blog](https://vercel.com/blog/python-on-vercel-is-now-generally-available), [changelog](https://vercel.com/changelog/python-on-vercel-is-now-generally-available), [Jev post](https://vercel.com/blog/jev-for-python-engineers) |

Note on dates: the first PyPI upload was 0.2.0 on 2026-05-14. The "public beta" label starts at 0.3.0 (2026-07-15),
announced around EuroPython (2026-07-17).

### 2.2 Maintainers and staffing

| Person | Role / background | Commits on main (share) | Last commit on main |
|---|---|---|---|
| Andrey Buzin (anbuzin) | "Member of Technical Staff @ Vercel" since Dec 2025; Gel (EdgeDB) Oct 2024 - Dec 2025 ([LinkedIn](https://linkedin.com/in/buzindotsh)); "the first core developer of Python AI SDK" (talk 1:06); publishes every release; PyPI author | 363 (68.2%) | 2026-12-03 |
| Michael J. Sullivan (msullivan) | mypy core dev (emeritus), ex-EdgeDB, Vercel | 143 (26.9%) | 2026-11-10 |
| Elvis Pranskevichus (elprans) | Gel co-founder, Vercel | 12 (2.3%) | 2026-05-28 |
| Yury Selivanov (1st1) | Director of Engineering at Vercel, leads the Python team | 4 (0.8%) | 2026-10-01 |
| 7 others (Jay Gupta 3, Ricardo Gonzalez 2, five with 1 each) | community, plus Ricardo (Vercel) | 9 (1.7%) | - |

George Fahmy (Vercel) has 44 commits on the `harnesses-experimental` branch and none on main. All commits on all refs:
745 commits by 12 people (`data/V_py_raw_git_history.txt`).

**Labs experiment or product?** It is staffed and marketed as a product of Vercel's Python team. It has its own
docs site (ai-python.dev), a Vercel KB guide, the AI Gateway docs, a row in the Python GA announcement, and a Vercel
X post with 104k views ([x.com](https://x.com/vercel/status/2106139101422567748)). Selivanov said "we started building at
Vercel and we will continue building it at Vercel". But the repo lives in `vercel-labs`, not `vercel`, and the
classifier is still Beta. In practice the core is two engineers, with roughly one of them active in the last four
weeks. Its feature priorities follow Vercel's platform (see 2.4).

### 2.3 Cadence since January 2026 (main branch; releases by PyPI upload date)

| Month | Commits | Authors | Main authors | PyPI releases |
|---|---|---|---|---|
| 2026-01 | 60 | 1 | Buzin 60 | - (repo created 2026-01-16) |
| 2026-02 | 89 | 2 | Buzin 87 | - |
| 2026-03 | 37 | 1 | Buzin 37 | - |
| 2026-04 | 92 | 2 | Buzin 85, Sullivan 7 | - |
| 2026-05 | 88 | 4 | Sullivan 62, Buzin 13, Pranskevichus 12 | 0.2.0 |
| 2026-06 | 18 | 2 | Sullivan 14, Buzin 4 | 0.2.1 |
| 2026-07 | 48 | 3 | Buzin 27, Sullivan 20 | 0.3.0, 0.4.0, 0.4.1 |
| 2026-08 | 22 | 3 | Buzin 14, Sullivan 6 | 0.4.2, 0.5.0 |
| 2026-09 | 27 | 3 | Sullivan 20, Buzin 6 | 0.5.1, 0.5.2, 0.6.0, 0.7.0, 0.8.0 |
| 2026-10 | 14 | 3 | Sullivan 12 | - |
| 2026-11 | 25 | 5 | Buzin 20, Sullivan 2 | 0.9.0, 0.10.0, 0.10.1 |
| 2026-12 (to 7th) | 12 | 4 | Buzin 9 | 0.10.2, 0.10.3 |

- In total: 532 commits on main and 17 releases, none yanked. Breaking releases were labelled at 0.6.0 (httpx2,
  openai>=3), 0.8.0 and 0.10.0.
- Activity is concentrated: after May, monthly commits fell from about 90 to 14-48.
- Issues and PRs (GitHub search API, 2026-12-07): 15 issues ever, 0 open (6 of the 15 were opened by Selivanov). PRs:
  312 merged, 34 closed unmerged, 17 open per the search index. The HTML list shows several PRs bulk-closed on
  2026-11-30 and 2026-12-01, so the index may lag. External community activity is small: about 10 outside
  contributors with 1-3 commits each.

### 2.4 Where the work goes (churn by area since 2026-09-01, lines added + deleted under `src/ai/`)

| Area | Churn | What it is |
|---|---|---|
| `external/` | 5,958 | wrappers that drive Claude Code, Codex, Pi and "fx" as harnesses (`ai.external`, 0.10.0) |
| `experimental_telemetry/` + `telemetry/` | 4,665 | OTel and telemetry |
| `ops/` | 985 | `decide()` for TypeSafe/Jev and Microsoft Decision-1 (gateway models) |
| `agents/` | 903 | agent loop, MCP |
| `providers/typesafe` | 465 | Jev decisions (`decide()` only, `providers/typesafe/protocol.py:30`) |
| `providers/ai_gateway` | 273 | gateway |
| `providers/openai` | 261 | one feature: the OpenAI decisions protocol (#339) |
| `providers/anthropic` | 59 | one fix: dropped system messages (#267) |

Commits touching `providers/openai`, `providers/anthropic` or `providers/base.py` since September: 10 in total (Buzin 7,
Sullivan 2, Selivanov 1). In tests, the gateway has 187 test functions (4,804 lines). Anthropic has 47 and OpenAI 59
(`tests/providers/*`). No test calls a live provider in CI (`.github/workflows/ci.yml`).

## 3. Code read at HEAD (9ba5917 = v0.10.3), for Kiln's needs

### 3.1 Provider architecture: how hard is a native provider?

- There are two layers, both frozen pydantic models:
  - `Provider[ClientT]` (`providers/base.py:290-735`) owns configuration, credentials, the SDK client, `list_models()`
    and `probe()`.
  - `ProviderProtocol[ClientT]` (`providers/base.py:82-287`) owns wire translation. It has one method per operation:
    `stream`, `generate`, `decide`, `generate_image`, `generate_video`, `generate_audio`, `embed`, `transcribe` and
    `rerank`. Each base method raises `NotImplementedError` (e.g. `embed` `:246-258`, `rerank` `:274-287`).
- A provider declares `handles` and registers itself via `__pydantic_init_subclass__`. The documented recipe is to
  subclass `ai.Provider` (`docs/ai-python/content/docs/basics/providers.mdx`, "Add a provider"). Maintainer at
  EuroPython: "More annoying than zero, but not too annoying ... maybe it's not documented super well yet."
- **This is an internal interface, not a spec like TS's `LanguageModelV3`.**
  - The contract is the Python event vocabulary (`types/events.py`): `StreamStart`, `TextDelta`, `ReasoningEnd` with
    `provider_metadata`, `ToolDelta`, `StreamEnd`, and so on.
  - There is no conformance suite. A contributor offered one in #224 and #228; it was not taken up.
  - Each adapter is hand-written. The OpenAI protocol is 2,135 lines (Chat Completions and Responses), with a
    518-line, CC-123 `_stream_responses` per X_C. Anthropic is 950 lines. The only third-party example, the Google PR
    #225, was 2,945 lines across 23 files.
  - For comparison, adding a native provider is roughly the same amount of work as in Pydantic AI, but here nobody has
    done it for anything beyond OpenAI-, Anthropic- and TypeSafe-shaped APIs.
- **Dispatch keys come from the TS ecosystem.**
  - `get_model("x:model")` looks up provider `x` in the bundled models.dev data (`modelsdotdev` wheel, no network).
  - It then picks the registered class whose `handles` matches either the models.dev id or the provider's **npm
    package name** (`providers/base.py:697-713`). Example: `OpenAICompatibleProvider.handles = ("openai",
    "@ai-sdk/openai", "@ai-sdk/openai-compatible")` (`providers/openai/provider.py:44-48`).
  - So a provider that models.dev tags with a dedicated TS package (`@ai-sdk/groq`, `@ai-sdk/togetherai`,
    `@ai-sdk/cerebras`, `@openrouter/ai-sdk-provider`, `@ai-sdk/xai`, `@ai-sdk/mistral`, `@ai-sdk/deepinfra`) is
    **rejected by id**, even though it serves an OpenAI-compatible API.

Offline resolution check on 0.10.3 with modelsdotdev 0.20261203.0 (`data/V_py_raw_provider_resolution.txt`):

| Kiln provider | `ai.get_provider(<models.dev id>)` | Reachable another way |
|---|---|---|
| openai | `OpenAICompatibleProvider` (Responses by default) | - |
| anthropic | `AnthropicCompatibleProvider` | - |
| huggingface, fireworks_ai, cloudflare, siliconflow_cn | `OpenAICompatibleProvider` (models.dev npm = `@ai-sdk/openai-compatible`) | - |
| groq, together_ai, cerebras, openrouter | `UnsupportedProviderError` | `get_provider("openai", base_url=..., api_key=...)`; Chat Completions is not the default for `name="openai"`, so pass `protocol=OpenAIChatCompletionsProtocol()` |
| ollama, featherless_ai, docker_model_runner, openai_compatible, kiln_custom_registry | not in models.dev / no id | the same `base_url` route |
| azure_openai | `UnsupportedProviderError` (`@ai-sdk/azure`) | possibly through `base_url` + headers (untested) |
| **gemini_api, vertex, amazon_bedrock** | `UnsupportedProviderError` | **only the hosted gateway** (`gateway:google/...`) |
| typesafe | `ValueError: unknown provider id` (not in models.dev) | `TypeSafeProvider` exists but implements only `decide()` |

Across all 326 models.dev providers: 292 resolve to OpenAI-compatible, 9 to Anthropic-compatible, 1 to the gateway, and
24 are unsupported.

### 3.2 Gateway coupling

- **Bare model id → gateway.** `get_model` prefixes `gateway:` whenever the id has no `:`
  (`models/core/model.py:151-152`). The docs and README show bare ids first (`README.md:70-77`). Kiln would always build
  `Provider` objects explicitly (or use `provider:` ids). With that discipline the gateway code is imported but never
  called.
- Network check: the only Vercel URL in the source is `https://ai-gateway.vercel.sh/v4/ai`
  (`providers/ai_gateway/provider.py:32`). There is no telemetry call to Vercel and no models.dev download at runtime.
- **What only the gateway implements**: `embed` and `rerank` (`providers/ai_gateway/protocol/v4.py:637`, `:751`,
  methods `:890`, `:914`), `transcribe`, `generate_image`/`video`, Gemini, Bedrock and Vertex. The top-level
  `ai.ops.embed`/`rerank` call `model.provider.embed` / `.rerank` (`ops/embeddings.py:55`, `ops/reranking.py:78`). On
  an OpenAI or Anthropic provider these hit the base `NotImplementedError`. **So Kiln could not embed or rerank with
  user keys at all**, not even OpenAI embeddings.
- The gateway client speaks the gateway's own "v3"/"v4" wire spec (`providers/ai_gateway/protocol/v3.py:1`,
  `v4.py:1-7`). This is the one place where the Python SDK consumes a spec shared with the TS world. (That the gateway
  spec versions track the TS provider spec is an inference from the naming, not verified.)
- Incentives: Vercel markets the gateway as zero markup ("I think it's no-brainer to use it", Selivanov). Every new
  modality ships gateway-first. The KB guide lists "A Vercel account" as a prerequisite.

### 3.3 Reasoning and provider-metadata round trip

- **Anthropic.**
  - Replay emits a `thinking` block only when `provider_metadata["anthropic"]["signature"]` is present
    (`providers/anthropic/protocol.py:259-273`), so foreign reasoning is skipped by construction.
  - Streaming buffers `signature_delta` (`:790-794`) and attaches it at `ReasoningEnd` (`:816-823`).
  - **`redacted_thinking` is dropped.** `content_block_start` handles only `text`, `thinking`, `tool_use` and
    `server_tool_use` (`:747-776`). `content_block_stop` has no branch for it (`:814-890`). "redact" appears nowhere
    under `providers/` or `types/`.
  - Verified live in §4: the raw SDK received 3 `redacted_thinking` blocks. `ai` produced one `TextPart` and replayed
    only `text`.
  - Thinking text is opt-in. Without `OutputParams(reasoning_summary="summarized")`, adaptive thinking runs but the
    `ReasoningPart` has empty text and only a signature (`:530-537`; probe run 3).
  - `reasoning_summary` values pass through unnormalised. `"auto"` (the OpenAI value) is a 400 on Anthropic (probe
    run 1).
- **OpenAI Responses** (default for provider name `openai`, `providers/openai/protocol.py:2131-2135`).
  - `encrypted_content` is kept in part metadata (`:1507-1515`) and replayed (`:1064-1077`).
  - Earlier turns are replayed as `item_reference` ids unless `store` is explicitly `False` (`:1403`, `:919-929`).
  - A `response.failed` event is recorded and the stream continues (`:1469-1477`). It maps to `finish_reason="error"`
    (`:894-895`) with **no exception**.
- **OpenAI Chat Completions.**
  - Incoming reasoning is read from `delta.reasoning`, `reasoning_content` or `model_extra` (`:656-677`).
  - Replay sends only the `reasoning` text on the assistant message (`:203-206`). There is no `reasoning_details` or
    signature, so OpenRouter signature round trips are lost (X_E "r-").
  - Built-in tool parts in history raise `NotImplementedError` with "Route via the AI Gateway provider"
    (`:194-200`).
- `provider_metadata` is `dict[str, Any] | None` on every part (`types/messages.py:80`, `:107`, ...). The parts are
  typed; the metadata is not.
- Gemini thought signatures and Bedrock reasoning: no direct code exists (gateway only).

### 3.4 Everything else Kiln uses

| Need | Status at HEAD | Where |
|---|---|---|
| Async completion | `ai.generate()` drains the stream internally when the protocol has no native non-streaming call. It is async only; there is no sync API. | `models/core/api.py:474-568` |
| Streaming + accumulation | `ai.stream()` → `Stream` with `.message`, `.text`, `.usage`, `.output`. `MessageHydrator` rebuilds parts. Tool deltas are keyed by call id, with no index. | `models/core/api.py:98-290`, `types/events.py:257` |
| Structured output | Strict `json_schema` via `openai.lib._pydantic.to_strict_json_schema` on both OpenAI protocols. Anthropic passes the pydantic type as `output_format`. Worked live on all routes. | `providers/openai/protocol.py:605-609`, `:1423-1426`; `providers/anthropic/protocol.py:731` |
| Multimodal input | Chat Completions: image, audio (base64), PDF (`file`), text; anything else is `ValueError`. Responses: `input_image`/`input_file`. Anthropic: image, PDF, text/plain documents. | `providers/openai/protocol.py:70-120`, `:944-1007`; `providers/anthropic/protocol.py:145-207` |
| Logprobs | **None.** No field in `Message`, events or params; "logprob" appears nowhere in `src/`. | - |
| Embeddings / rerank | **Gateway only** (§3.2) | `providers/base.py:246-287` |
| Error types | Own hierarchy, e.g. `ProviderBadRequestError`, `ProviderAuthenticationError`, `ProviderRateLimitError`, `ProviderOverloadedError`, `ProviderModelNotFoundError`, `ProviderTimeoutError`. It has `is_retryable`, `http_context.status_code`, `request_id`, `code` and `body`. **There is no context-window-exceeded class.** The status is not a top-level `status_code` attribute. | `errors.py:38-282` |
| Usage | `input_tokens`, `output_tokens`, `reasoning_tokens`, `cache_read_tokens`, `cache_write_tokens`, `raw`. **No cost field**: OpenRouter's `cost` survives only in `raw`, and gateway cost metadata is the subject of open PR #399. Anthropic `input_tokens` adds cache reads but not cache writes (`providers/anthropic/protocol.py:892-895`). | `types/usage.py:19-29` |
| Callbacks / logging | Telemetry adapters with OTel and a console viewer (labelled experimental until 0.10.1). | `telemetry/` |
| Type quality | mypy `strict` with the pydantic plugin plus `ty` in CI, and no `type: ignore` (X_C, unchanged) | `pyproject.toml` `[tool.mypy]` |

## 4. Live re-test on 0.10.3

Setup: `uv venv --python 3.13 .venvs/harness_ai_latest`, then `uv pip install --exclude-newer 2026-12-08
"ai[openai,anthropic]==0.10.3" pillow httpx`. This resolved ai 0.10.3, openai 3.65.0, anthropic 1.17.0, httpx2 2.18.1
and modelsdotdev 0.20261203.0. X_E used ai 0.10.1, openai 3.60.0 and modelsdotdev 0.20261117.0. Everything went
through OpenRouter, with the same 3 models and cases as X_E.

**Matrix.** `scripts/X_E_harness.py run --lib ai` (unchanged script) produced 100 rows. Cell by cell, against
`data/X_E_parts/ai.json`: **100 same, 0 different** (`data/V_py_raw_harness_compare.txt`).
- Route `openrouter` is still n.a. (no OpenRouter provider). The n.a. reason text in the unchanged adapter still says
  "0.10.1"; it applies to 0.10.3 as well.
- `oai_compat` (Responses with `store=False`) and `oai_compat_chat` pass everything except the known gpt-5.4-mini case-3
  cell on Responses (only encrypted reasoning comes back unless a summary is requested).

**Probes** (`scripts/V_py_probes.py`; runs 1-4 are four invocations with different `V_PY_SUMMARY` / `V_PY_EFFORT` /
`V_PY_ONLY`, saved as `data/V_py_raw_probes.json`, `_run2`, `_run3`, `_run4`):

| Probe | Result |
|---|---|
| A. Responses, `store` unset, stateless server (gpt-5.4-mini) | **Unchanged silent failure.** Turn 2: HTTP 200, `parts=[]`, empty text, `provider_metadata.openai.status="failed"`, no exception. |
| B0. Anthropic route without the gateway: `ai.get_provider("anthropic", base_url="https://openrouter.ai/api", api_key=KEY)` | **Works.** OpenRouter's Anthropic-compatible endpoint accepted the key in `x-api-key`. A user-built `anthropic.AsyncAnthropic(auth_token=...)` passed as `client=` also works. |
| B1. Reasoning text, effort `low` / `high` | At `low`, Haiku 5.5's adaptive thinking skipped thinking (no `ReasoningPart`). At `high` without a summary there was a `ReasoningPart` with 0 chars of text and a 981-char signature. With `reasoning_summary="summarized"` there were 80 chars of text and the signature. `reasoning_summary="auto"` gave **HTTP 400** (Anthropic accepts `summarized`/`omitted`). |
| B2. Thinking + tool, 2 turns (effort high) | **Signature replayed**: the turn-2 request carried `["thinking", "tool_use"]` with the signature. Turn 2 answered (run 4). In run 3 turn 2 came back with empty text; turn-2 parts were not recorded in that run, so the cause is unknown (n=1). |
| B3. `redacted_thinking` (Anthropic's documented trigger string) | Raw `anthropic` SDK: `["redacted_thinking" ×3, "text"]`. `ai`: turn 1 parts `[TextPart]`, turn 2 replayed `["text"]`. **Dropped, confirmed.** In a thinking + tool-use loop, Anthropic requires the thinking blocks of the last assistant turn, so a fully redacted turn could not be continued (inferred from Anthropic's docs, not run). |
| B4. Structured output (pydantic `output_type`) | Pass |
| B6. Bad key | `ProviderAuthenticationError`, `http_context.status_code=401`, `is_retryable=False` |
| B7. `ai.stream` with 2 parallel tool calls | 2× `ToolStart`, 4× `ToolDelta`, 2× `ToolEnd`; `s.message.tool_calls` = Paris and Tokyo; usage present |

Cost: the OpenRouter key's spend went from $0.7362 to $0.7571, so **$0.021** for the matrix plus all probes.

## 5. Judgment: "wait for Python v1?"

### 5.1 The case for waiting

- The core design suits Kiln well:
  - typed pydantic `Message`/parts that serialize cleanly (Kiln stores traces);
  - a typed stream with a hydrator;
  - structured output through strict schemas;
  - a normalised error hierarchy with `is_retryable`;
  - the strictest typing of any library studied (mypy strict + ty, no ignores);
  - a small install (19 packages / 50 MB with both extras, X_C §8).
- The authors are strong engineers (asyncio and mypy core developers) with a real employer behind them.
- Where an adapter exists, it is careful: signature-gated Anthropic replay and encrypted-reasoning replay on Responses.

### 5.2 The case against

- **The thing Kiln would wait for has not been announced.** There is no v1 date, no v1 definition and no roadmap. The
  only provider roadmap statement covers Google, from August, followed by no code. The Python SDK will not inherit the
  TS SDK's providers: the maintainers rejected parity as a goal.
- **Incentives point at the gateway.**
  - Every non-chat capability (embeddings, rerank, transcription, images, Jev decisions) shipped gateway-only.
  - The bare-id default routes to the gateway.
  - The recent work goes into agent harnesses, telemetry and Vercel platform integrations, not provider breadth.
  - For a local-first desktop app where users bring their own keys, the providers Kiln most needs (Gemini, Vertex,
    Bedrock) and two features it uses (embeddings, rerank) are exactly the ones Vercel has commercial reasons to keep
    behind its gateway.
- **Bus factor and labs status.** In practice 2 people, now arguably 1 active; it lives in `vercel-labs`; issues are
  few and mostly maintainer-filed.
- **Design choices Kiln would have to work around.** Failed Responses streams do not raise (a maintainer decision,
  #228). Reasoning params pass through unnormalised. Dispatch is keyed on TS npm names, so Groq, Together, OpenRouter
  and others are rejected by id.
- **Pydantic AI already has most of what Kiln needs.** It covers all 21 of Kiln's providers (dedicated providers for most, its OpenAI-compatible provider for the
  rest), an embeddings API and partial logprobs (`data/kiln_usage_and_coverage.md`). The gap is rerank, which `ai` also lacks
  outside the gateway.

### 5.3 What would have to be true at v1 for `ai` to beat Pydantic AI for Kiln

Status legend: ✗ not met, ◐ partial, ✓ met. "Distance" is a rough estimate of the code still missing.

| # | Checkable criterion | Status at 0.10.3 | Distance |
|---|---|---|---|
| 1 | Native, non-gateway providers for **Gemini API, Vertex, Bedrock, Azure OpenAI**, each with its reasoning artefacts round-tripped (Gemini thought signatures, Bedrock `reasoningContent` signature and `redactedContent`) | ✗ 0/4. All raise `UnsupportedProviderError`. Google is "on our road-map" (2026-08-17) with nothing merged. | Large: about 2-3 K lines each (the Google PR alone was 2.9 K) |
| 2 | Every Kiln OpenAI-compatible provider (groq, together, cerebras, openrouter, featherless, ollama, ...) resolves by id or has a documented, tested `base_url` recipe that picks Chat Completions; OpenRouter `reasoning_details` round-trips | ◐ reachable via `base_url`; rejected by id; no OpenRouter adapter; Chat Completions replays reasoning text only | Small for registration; medium for OpenRouter reasoning |
| 3 | `embed` on direct OpenAI / OpenAI-compatible providers | ✗ gateway only | Small |
| 4 | A `rerank` with at least one direct backend (Cohere/Voyage/Jina-style) | ✗ gateway only | Small to medium |
| 5 | Typed logprobs (`top_logprobs`) on messages and stream events | ✗ absent, never mentioned | Medium (type design + 2 protocols) |
| 6 | Anthropic `redacted_thinking` received and replayed | ✗ dropped (live-verified) | Small (about 30 lines) |
| 7 | Failed or empty provider responses raise, or are documented as unmissable; stateless Responses servers work by default | ✗ silent empty message (live-verified); maintainers chose `finish_reason="error"` | Small in code, but against a stated design choice |
| 8 | Error hierarchy includes context-window overflow and content-filter, with the status code exposed | ◐ rich hierarchy with `http_context.status_code` and `is_retryable`; no context-overflow class | Small |
| 9 | Usage exposes cost (or a pricing hook) and consistent cache accounting | ◐ token fields plus cache read/write; cost only in `raw`; gateway cost pending in PR #399 | Small |
| 10 | 1.0 with a written compatibility / deprecation policy | ✗ Beta; "none of this is quite a stable API yet"; 3 breaking minors in 2026 | Organisational |
| 11 | At least 3 maintainers with sustained provider-layer commits over 6 months | ✗ 10 provider-layer commits since September, from 3 people (7 by Buzin); 95% of all commits from 2 people | Organisational |
| 12 | Live provider tests in CI (recorded or scheduled) for each direct provider | ✗ none; only mocks; the gateway has 3x the provider test count | Medium |
| (✓) | Typed messages and stream, strict structured output, multimodal input, async, strict typing | ✓ | - |

Summary: 6 criteria are not met (1, 3, 4, 5, 6, 7) and 3 are partly met (2, 8, 9). The two organisational ones (10,
11) and live CI (12) are also not met. Criteria 1, 3 and 4 (non-gateway Gemini/Vertex/Bedrock, embeddings, rerank) are
the ones Vercel's incentives work against. Even if all of the small items landed, `ai` would at best match Pydantic AI
for Kiln, plus nicer types. It would also need its native Google and Bedrock adapters to become as mature as Pydantic
AI's, which have been in use for over a year.

**Re-check triggers** (cheap to watch: the PyPI JSON plus `git log -- src/ai/providers`):
- a `google`/`gemini`, `bedrock` or `vertex` directory under `src/ai/providers/`;
- `embed` implemented outside `ai_gateway/`;
- the word "logprob" anywhere in `src/`;
- a 1.0 release or a ROADMAP file;
- a third sustained committer on the provider layer.

### 5.4 Risk signals (Python side)

- **Labs placement**: `vercel-labs/ai-python`, Beta classifier, no stability policy, three breaking minor releases in
  six months.
- **Bus factor**: Buzin 68%, Sullivan 27%. Sullivan has had no main commits since 2026-11-10, and his four open draft
  PRs (anyio port, `BoundToolCall.wrap`, a serverless demo, HookPart methods) were closed on 2026-11-30. The cause is
  unknown; it is a signal to watch, not a conclusion.
- **Gateway-first incentives**:
  - bare ids default to the gateway;
  - non-chat ops are gateway-only;
  - launch content (Jev) requires a gateway key;
  - Vercel's own docs suggest "call the OpenAI or Anthropic SDK through AI Gateway directly" for provider-specific
    features ([KB](https://vercel.com/kb/guide/python-and-ai-sdk)).
- **Scope creep away from Kiln's needs**: agent harnesses (`ai.external`), durable agents, AI SDK UI bridge and
  workers, versus provider breadth.
- **Positive signals**: active releases (17 in 7 months), responsive merges of community fixes (e.g. #388 → #389 in a
  day), very clean typing, and corporate backing by a team with a long open-source record (asyncio, uvloop, asyncpg,
  mypy, EdgeDB).

## 6. Limits and what was unavailable

- No roadmap, GA criteria or provider plan beyond the Google comment could be found. The absence is the finding. No
  private or Vercel-internal sources were available.
- The GitHub search index reported 17 open PRs while the HTML list showed many of them closed. Counts may be off by a
  few.
- X/Twitter was searched only through search-engine snippets. No posts from Buzin or Sullivan about plans were found.
- The live tests ran through OpenRouter only. The direct OpenAI and Anthropic APIs and the Vercel gateway were not
  called. Azure via `base_url` was not tested.
- All runs are n=1 per cell. The Anthropic probes used `anthropic/claude-haiku-5.5` only.
- Distance estimates in §5.3 are judgment, based on existing adapter sizes (X_C) and the closed Google PR.
- The X_E adapter's n.a. reason string mentions 0.10.1. X_E files were left unchanged, as required.

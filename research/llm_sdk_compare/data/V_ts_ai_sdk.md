# The TypeScript Vercel AI SDK as a preview of the Python port

Data collected 2026-12-07. This file covers the TypeScript AI SDK (npm `ai`, repo vercel/ai, plus the `@ai-sdk/*` provider packages). It asks one question for Kiln: is "wait for the Python v1" (PyPI `ai`, vercel-labs/ai-python) a viable plan, and would the result be better than Pydantic AI `direct`?

Snapshots:
- vercel/ai: shallow clone at `768cd3ac` (2026-12-04, `ai@7.1.1`) in `/home/user/src2/vercel_ai`. Blobless full history (9,956 commits) in `/home/user/hist/vercel_ai`.
- vercel-labs/ai-python: `9ba5917` (2026-12-03, `ai` 0.10.3) in `/home/user/src2/vercel-labs_ai-python`. A `git pull` found no newer commits.
- File:line references below are at these commits. TS paths are relative to `packages/`. Python paths are relative to `src/ai/`.

Raw data is in `data/V_ts_raw_*` and the scripts are in `scripts/V_ts_*`. Both are listed at the end.

## Summary table

| Metric | TS `ai` (vercel/ai) | Python `ai` (vercel-labs/ai-python) | Source |
|---|---|---|---|
| Downloads, Nov 2026 | **193.3M** a month (49.6M in the week Nov 30–Dec 6) | 181k a month | V_ts_raw_npm_monthly_unscoped.csv; X_clickpy_monthly_downloads.csv |
| Growth | 9.7× year on year; 50× since Jan 2025 | first release 2026-05-14 | V_ts_raw_npm_derived.csv |
| Downloads as a share of the `openai` SDK's | 34% (Jan 2025) → 63% (Nov 2025) → 77% (Nov 2026) | 0.05% (PyPI) | same |
| Dependent packages | 6,006 on npm | 2 on PyPI | npmjs.com/package/ai; X_pypi_dependents_counts.csv |
| GitHub stars | 28.4k | 212 | api.github.com/repos |
| Current major and status | 7.x (stable); 5.x and 6.x still patched | 0.10.x, "public beta" | registry.npmjs.org/ai |
| Breaking majors | **v3 2024-02-29, v4 2024-11-18, v5 2025-07-31, v6 2025-12-22, v7 2026-06-25**: 4 in 28 months, one every 5–9 months | 0.x, with labelled breaking releases 0.6.0 and 0.10.0 | V_ts_raw_npm_release_summary.json |
| Provider spec versions | LanguageModelV1 (ai 4), V2 (ai 5), V3 (ai 6), V4 (ai 7). Each major bumped the spec | Gateway wire protocol "3" and "4", both kept in the code | `provider/src/language-model/v2,v3,v4`; `providers/ai_gateway/protocol/v3.py:29`, `v4.py:28` |
| Codemods per major | v4: 24, v5: 51, v6: 8, v7: 32 | none | `codemod/src/codemods/` |
| Migration-guide length (lines) | v4: 1,157, v5: 3,468, v6: 887, v7: 1,913 | – | `content/docs/08-migration-guides/` |
| Stable releases of `ai` in the last 12 months | **699** (v5 line 184, v6 333, v7 182); median gap 0.12 days | 17; median gap 12 days | V_ts_raw_npm_release_summary.json; X_B_pypi_release_summary.json |
| npm provenance (attestations) | `ai`: 541 of 886 versions published in 2026. **100% since 2026-04-28**, 0% before that date | 0 of 17 on PyPI | V_ts_raw_npm_release_summary.json |
| Human commits per week, last 6 months (first-parent, release commits excluded) | 70 for the repo; 25 for core plus the key providers | 6.3 | V_ts_raw_git_summary.json; X_B_git_summary.json |
| Agent-bot commits (`ai-sdk-factory[bot]`), last 6 months | 498, which is 21% of non-release commits (28% in core and providers) | none | same |
| Contributors, last 6 months (with 5 or more commits) | 173 (24) | 9 (2) | same |
| Top-3 share of commits; bus factor | 54%; **3** (4 over 12 months) | 95%; 2 | same |
| Issues opened in the last 6 months; share closed now | 1,575; 78% | 7; 100% | V_ts_raw_gh_search_counts.tsv |
| Issues from Sep 7–13 closed within 7 / 30 days | 86% / 95% (36 and 40 of 42) | no issues that week | same |
| Open issues older than 30 days | 455 (618 open in all) | 0 | same |
| PRs merged in the last 6 months | 4,537 | 166 | same |
| Maintainer security advisories | 1 CVE in core (CVE-2025-48985, low, Nov 2025). 6 GHSAs in 2026, all in the new `@ai-sdk/harness-*` packages, none in core or providers | 0 | GitHub advisories |
| Malicious official releases | 0. Vercel confirmed its npm packages were clean after its April 2026 breach | 0 | vercel.com/kb/bulletin/vercel-april-2026-security-incident |
| First-party providers | about 50 provider docs pages; 24 provider packages implement `LanguageModelV4` directly; 63 community provider pages | OpenAI-compatible, Anthropic-compatible and Typesafe direct; everything else through the hosted Gateway | `content/providers/` |
| Kiln needs: logprobs / embeddings / rerank | OpenAI only, through `providerMetadata` / yes, 12 packages / yes, Cohere, Bedrock, Together, Voyage, Gateway | none / Gateway only / Gateway only | below |
| Kiln needs: Anthropic signatures, Anthropic redacted thinking, Gemini thought signatures, Bedrock signatures | yes, yes, yes, yes | yes, **no**, Gateway only, Gateway only | below |
| Kiln needs: OpenAI Responses encrypted reasoning with `store:false` | yes; the `include` is added automatically | yes, but the caller must request the `include` | below |
| Typed errors | one `APICallError` with `statusCode` and `isRetryable`; no rate-limit or context-length subclasses | **richer**: 20 typed status classes | below |

## Bottom line for "wait for the Python v1"

1. **The TS SDK is a strong library, and the Python port is not a small version of it yet.**
   - TS covers almost everything Kiln needs, natively and without the Gateway:
     - all 21 of Kiln's providers;
     - Anthropic, Gemini, Bedrock and OpenAI Responses reasoning round-trips;
     - embeddings and rerank (except Vertex rerank).
   - Its one weak spot is logprobs: only the OpenAI provider exposes them, through untyped `providerMetadata`.
   - Python today has none of Gemini, Vertex, Bedrock, logprobs, native embeddings or native rerank.
   - For the providers both have, TS's translation code is about 9× larger: OpenAI plus Anthropic is 36.9k non-blank source lines in TS against 3.9k in Python.
2. **Python will probably close part of the gap, slowly.**
   - A community PR adding a Gemini provider was closed on 2026-08-17 with "This is on our road-map but I think we'll drive this ourselves" (vercel-labs/ai-python#225). Nothing had landed by 2026-12-07.
   - Two people wrote 95% of Python commits. Vercel's own Python posts present it as a Gateway on-ramp: "The job of the Python team at Vercel is to make it easy for Python devs to tinker with Jev" (Vercel changelog, 2026-10-02). AI Gateway is also the default route in its README (`README.md:77`).
3. **"v1" does not mean stability in this project family.**
   - TS has shipped a breaking major every 5–9 months: v4 → v5 → v6 → v7 in 19 months. Each one bumped the provider spec.
   - Vercel softens this:
     - it keeps old lines patched (v5 got 184 releases and v6 got 333 in the last 12 months, the latest on 2026-12-04);
     - it ships codemods.
   - But a Python 1.0 that follows TS would most likely be followed by a 2.0 within a year.
   - The Python port already carries two Gateway protocol versions (v3, v4) that track the TS spec.
4. **Even TS's reasoning round-trips were fixed late.**
   - "Anthropic reasoning blocks lost during multi-step tool calls" (vercel/ai#11602) stayed open from 2026-01-07 to Oct 2026.
   - Structured output combined with tools failing on Groq and Gemini (vercel/ai#10023) was open from Nov 2025 until a fix in Sep–Oct 2026.
   - Python would inherit the same design, where signatures live in an untyped `provider_metadata` dict, with a much smaller team.

So waiting is not a plan with a date. Even in the best case, the result looks like TS's design: provider-keyed untyped metadata and frequent breaking majors. Pydantic AI already has typed `ThinkingPart.signature` round-trips today.

## 1. Adoption

npm downloads come from `api.npmjs.org`, fetched through Exa because the sandbox proxy blocks that host. Values are monthly totals; the week is Nov 30–Dec 6, 2026.

| Package | Jan 2025 | Nov 2025 | Jun 2026 | Nov 2026 | Last week | Nov 2025 → Nov 2026 |
|---|---|---|---|---|---|---|
| `ai` | 3.85M | 19.97M | 66.2M | **193.3M** | 49.6M | 9.7× |
| `openai` | 11.2M | 31.7M | 112.0M | 251.8M | 68.7M | 7.9× |
| `@anthropic-ai/sdk` | 3.2M | 11.9M | 101.1M | 300.8M | 81.4M | 25.3× |
| `@google/genai` | – | 7.9M | – | 138.3M | – | 17.5× |
| `@ai-sdk/openai` | 2.84M | 8.52M | 33.3M | 101.0M | 26.3M | 11.9× |
| `@ai-sdk/anthropic` | 0.64M | 5.43M | 31.2M | 95.2M | 25.3M | 17.5× |
| `@ai-sdk/google` | 0.39M | 4.29M | 22.8M | 57.2M | 15.0M | 13.3× |
| `@ai-sdk/openai-compatible` | 0.11M | 2.64M | 16.2M | 55.2M | 14.8M | 20.9× |
| `@ai-sdk/amazon-bedrock` | 0.16M | 1.13M | 8.9M | 26.1M | 6.9M | 23.0× |
| `@openrouter/ai-sdk-provider` (community) | – | 1.35M | – | 20.4M | – | 15.1× |
| `@langchain/core` | 2.87M | 8.10M | 20.6M | 35.8M | 9.3M | 4.4× |
| `langchain` | 2.55M | 5.07M | 10.6M | 16.9M | 4.3M | 3.3× |
| `@langchain/langgraph` | – | – | – | 20.9M | – | – |
| `@mastra/core` (built on the AI SDK's provider layer) | 9k | 1.00M | 4.6M | 14.6M | 3.9M | 14.6× |
| `@openai/agents` | – | – | – | 9.9M | – | – |

How to read this:
- **Relative to the `openai` SDK**, `ai` went from 34% (Jan 2025) to 63% (Nov 2025) to 77% (Nov 2026), and `langchain` fell from 23% to 7% (`V_ts_raw_npm_derived.csv`). In TypeScript, the AI SDK is the default multi-provider layer, and its lead is growing.
- `@ai-sdk/gateway` (188M in Nov 2026) is a hard dependency of `ai` (`ai/package.json:62-66`), so its downloads track `ai`'s and say nothing about Gateway use.
- `@ai-sdk/provider` (439M) is pulled in by third-party frameworks and providers built on the spec, such as Mastra and OpenRouter. The spec is an ecosystem standard.
- npm dependents: **6,006** (npmjs.com/package/ai, fetched 2026-12-07).
- GitHub: 28,413 stars, 5,832 forks, repo created 2023-05-23.
- By comparison, PyPI `ai` had 181k downloads in Nov 2026 and 2 dependents. TS is about 1,000× bigger.
- Caveat: npm counts include CI and bot installs, the same caveat as the PyPI numbers in REPORT.md. The 2026 rise is ecosystem-wide (`openai` grew 7.9×), which is why the share-of-`openai` column is the better trend line.

## 2. Health and stability record

### 2.1 Major versions

Dates are first stable releases from registry.npmjs.org.

| Major | Date | Provider spec | Breaking scope | Codemods | Guide length (lines) |
|---|---|---|---|---|---|
| 2.0 | 2023-06-14 | – (original streaming helpers) | – | – | – |
| 3.0 | 2024-02-29 | `ai/core` with LanguageModelV1 arrived in 3.1 (provider 0.0.x, Apr 2024) | RSC/UI split | – | 3.1–3.4 guides |
| 4.0 | 2024-11-18 | V1 (`@ai-sdk/provider` 1.0) | removals of deprecated APIs | 24 | 1,157 |
| 5.0 | 2025-07-31 | **V2** (provider 2.0) | near rewrite: message parts, SSE stream protocol, tools `args/result` → `input/output`, `maxSteps` → `stopWhen`, zod 4 | 51 | 3,468 |
| 6.0 | 2025-12-22 | **V3** (provider 3.0) | agents, tool approval; `generateObject` deprecated in favour of `generateText({output})`; Azure defaults to Responses; usage shape changes | 8 | 887 |
| 7.0 | 2026-06-25 | **V4** (provider 4.0) | ESM-only, Node ≥22, core API renames, a top-level `reasoning` option, usage fields removed, `response.*` accessors deprecated in favour of `finalStep.*` | 32 | 1,913 |

How breaking each major was:
- **Every major since v4 changed the provider spec**, so every provider package also took a major (e.g. `@ai-sdk/anthropic` 1.0 → 2.0 → 3.0 → 4.0 on the same dates).
- Vercel's versioning page (`content/docs/08-migration-guides/00-versioning.mdx`) says:
  - "Patch: New features and bug fixes";
  - `experimental_` APIs "can change in any releases";
  - it recommends exact pins for anyone who uses them.
- User accounts:
  - The v5 migration is described as "4 到 5 完全是重写" ("4 to 5 is a complete rewrite") (V2EX, 2025-10-26).
  - A v6 migration in claude-task-master (#1686, Apr 2026) lists silent behaviour changes: OpenAI `strictJsonSchema` now defaults to true, `azure()` now uses Responses, finish reason `"unknown"` became `"other"`, and usage field renames.
  - A v7 user reports that the callback `onEnd` (v7) is silently ignored on v6, so nothing was persisted ("Your AI SDK chat table breaks every six months", dev.to, 2026-09-14).
- **Old lines are maintained.** The `release-v5.0` and `release-v6.0` branches got 628 and 1,073 commits in the last 6 months. The v5 line published 184 releases and v6 published 333 in 12 months, all three lines on 2026-12-04. An `ai-sdk-factory[bot]` agent reproduces bugs and opens fixes on each line; vercel/ai#10023 got separate v5, v6 and v7 fix PRs. Staying on an old major for about a year is therefore practical.

### 2.2 Release cadence and provenance

Source: `scripts/V_ts_npm_releases.py` → `V_ts_raw_npm_release_summary.json`.

- **Release volume.** `ai` has 1,696 versions in all; 699 stable releases in the last 12 months (median gap about 3 hours) and 237 prereleases.
- **Provider packages.** The same is true of the providers: in the last 12 months
  - `@ai-sdk/anthropic` had 319 stable releases;
  - `@ai-sdk/openai` 339;
  - `@ai-sdk/google` 348;
  - `@ai-sdk/amazon-bedrock` 446;
  - `@ai-sdk/openai-compatible` 229.
- **Pinning implication.** Any Kiln-style 7-day cooldown would always be skipping hundreds of releases. Pinning exactly is mandatory.
- **npm provenance.**
  - Until 2026-04-27, releases were published by the `vercel-release-bot` npm user with no attestations.
  - From 2026-04-28 (`ai@7.0.0-beta.112`), every release of all 8 packages checked was published by "GitHub Actions" through npm Trusted Publishing, with a SLSA provenance attestation (`dist.attestations`). That covers the backports to the v5 and v6 lines; the count of unattested versions since then is 0 for all 8 packages.
  - 2026 totals: `ai` 541/886, `@ai-sdk/anthropic` 261/395, `@ai-sdk/openai` 304/416, `@ai-sdk/google` 305/439, `@ai-sdk/amazon-bedrock` 373/538.
  - The switch came about a week after Vercel's April 2026 security incident (Apr 19–24). I found no statement linking the two, so causation is not confirmed.
- The Python port publishes with Trusted Publishing but **without** attestations (0/17, see X_D_sentiment_security.md).

### 2.3 Commits, contributors, bus factor

Source: `scripts/V_ts_git_history.py` → `V_ts_raw_git_summary.json`. The method is the same as `B_git_history.py`:
- first-parent history of `main`;
- bots excluded;
- "Version Packages" release commits excluded;
- identities keyed by GitHub login, so display-name changes don't split one person.

| Scope | Window | Human commits | Per week | Contributors (5+ commits) | Top-1 / top-3 | Bus factor | AI co-author trailer | Agent-bot commits |
|---|---|---|---|---|---|---|---|---|
| Whole repo | 6 months | 1,837 | 70.3 | 173 (24) | 22% / 54% | 3 | 7.6% | 498 (21% of non-release) |
| Whole repo | 12 months | 3,084 | 59.1 | 336 (37) | 19% / 49% | 4 | 8.9% | 498 (14%) |
| Core and key providers¹ | 6 months | 645 | 24.7 | 63 (13) | 23% / 63% | 3 | 8.4% | 250 (28%) |

¹ `ai`, `provider`, `provider-utils`, `openai`, `anthropic`, `google`, `google-vertex`, `amazon-bedrock`, `openai-compatible`.

- Top committers over 12 months: gr2m (Gregor Martynus) 580, aayush-kapoor 533, Felix Arntz 397, Lars Grammel 303, n1ckoates 200.
- **Lars Grammel**, the original lead, wrote 50–80 commits a month through Jan 2026. He has written 7 commits since August 2026 (2 in September, none since). Others have taken over, and the bus factor of 3–4 is healthy.
- **`ai-sdk-factory[bot]`** started on 2026-07-22. It is an AI agent that reproduces issues on each release line and opens fix PRs. It explains part of the fast issue closure (labels `factory-automatic`, `task-bug-reproduction-*`). It is also a new kind of risk: 28% of recent commits to core and providers come from an agent.
- Python port for comparison (X_B_git_summary.json): 165 commits in 6 months, 6.3 a week, 2 people wrote 95%, bus factor 2.

### 2.4 Issues

Source: GitHub search `total_count`, fetched through Exa. Queries are in `V_ts_raw_gh_search_counts.tsv`.

- **Volume.** 1,575 issues were opened in the last 6 months and 1,233 of them (78%) are closed. All time: 618 open and 4,771 closed.
- **Closure speed.** Of the Sep 7–13 cohort, 36/42 (86%) closed within 7 days and 40/42 (95%) within 30. That is far faster than LiteLLM (16% / 29%) and Pydantic AI (18% / 55%).
- **Stale issues.** 455 open issues are older than 30 days, but only 6 open-since-June issues have no comment after 30 days.
- **The `bug` label** is barely used on open issues: 6 open, 852 in all. "Open bug issues > 30 days" is therefore not comparable with the other libraries.
- **Issues mentioning "regression"** in 6 months: 199, or 12.6% of new issues. That is a higher share than LiteLLM (9.5%) or Pydantic AI (7.1%), consistent with the release churn.
- **Reasoning-related.** 11 open issues have "reasoning" in the title and 23 mention "signature". Two long-lived examples:
  - #11602 (Anthropic reasoning lost across tool steps): open Jan → Oct 2026.
  - #10023 (structured output + tools broken on Groq and Gemini): Nov 2025 → fixed by the factory bot in Sep 2026.
- **Gateway.** 59 issues with "gateway" in the title in 6 months.

### 2.5 Security and supply chain

- **Core.** CVE-2025-48985 / GHSA-rwvc-j5jr-mgvh (low, CVSS 3.7): a filetype-whitelist bypass, fixed in 5.0.52 (Nov 2025). It is the only advisory against the `ai` package (api.github.com/advisories?affects=ai).
- **Maintainer GHSAs in 2026.** All 6 are in the new agent-harness packages, none in the model/provider layer Kiln would use:
  - GHSA-g3x3-7q3h-gmhj (moderate, Oct 1);
  - GHSA-4mqq-99j3-3hmv (high, Sep 28: host credentials exposed to the sandbox);
  - GHSA-222v-gj5h-ff73 (high, Aug 20: path traversal);
  - GHSA-vmqp-7rwf-cq3w (moderate, Aug 14);
  - GHSA-g48p-5rr5-8rgq (CVE-2026-64651, moderate, Jul 20);
  - GHSA-qw9h-448j-6rph (moderate, Jul 20).
- **Supply chain.**
  - No malicious official `ai` or `@ai-sdk/*` release was found.
  - Vercel's April 2026 breach started from a compromised third-party AI tool, Context.ai. Vercel, "in collaboration with GitHub, Microsoft, npm, and Socket", confirmed "no npm packages published by Vercel have been compromised" (vercel.com/kb/bulletin/vercel-april-2026-security-incident). OX Security nonetheless advised pinning Vercel packages, the AI SDK included.
  - Ecosystem incidents near the SDK hit unofficial packages only:
    - the `ai-sdk-ollama` typosquat or trojan, carrying the Miasma worm (Endor Labs, 2026-06-04; all 55 versions flagged as GHSA malware 2026-06-30);
    - `n8n-nodes-vercel-ai-sdk` (Shai-Hulud 2.0, Nov 2025);
    - a squatted `konsistent-provider` name that appeared in a repo README (vercel/ai#15868, fixed in a day).
  - Lesson for Kiln: the community-provider tier (Ollama, OpenRouter, Cloudflare) is where npm supply-chain risk sits.

## 3. Code read (TS at `768cd3ac`; Python at `9ba5917`)

### 3.1 Provider spec

- **Spec layout.** `provider/src/language-model/` holds `v2/`, `v3/` and `v4/`. `LanguageModelV4` (`v4/language-model-v4.ts:8-61`) has:
  - `specificationVersion: 'v4'`;
  - `provider`, `modelId` and `supportedUrls`;
  - `doGenerate` and `doStream`.

  The spec also has `embedding-model`, `reranking-model`, `image-model`, `speech-model`, `transcription-model`, `video-model`, plus 2026 additions `decision-model` and `extraction-model`.
- **Backward compatibility.** Core accepts V3 models through adapters (`ai/src/model/as-language-model-v3.ts`, `as-language-model-v4.ts`), so a V3 provider keeps working under ai 7.
- **Content parts** (`v4/language-model-v4-content.ts`): text, reasoning, custom, reasoning-file, file, tool-approval-request, source, tool-call, tool-result.
- **Stream parts** (`v4/language-model-v4-stream-part.ts:18-122`):
  - `text-start/delta/end`;
  - `reasoning-start/delta/end`;
  - `tool-input-start/delta/end`;
  - `stream-start`, `response-metadata`, `finish`, `ping`, `raw`, `error`.
- **Usage** (`v4/language-model-v4-usage.ts:6-58`): `inputTokens.{total, noCache, cacheRead, cacheWrite}`, `outputTokens.{total, text, reasoning}`, and `raw`.
- **Provider-agnostic reasoning effort** (new in V4): `reasoning: 'provider-default'|'none'|'minimal'|'low'|'medium'|'high'|'xhigh'|'max'` (`v4/language-model-v4-call-options.ts:123-131`).

### 3.2 Reasoning representation and round-trip

**Shared design.** A reasoning part is `{type: 'reasoning', text, providerMetadata}` (`v4/language-model-v4-reasoning.ts:6-14`), and the prompt-side part carries `providerOptions` (`v4/language-model-v4-prompt.ts:83-97`).
- Core copies output `providerMetadata` into the next turn's `providerOptions` verbatim (`ai/src/generate-text/to-response-messages.ts:66-72`).
- Signatures therefore live in an **untyped, provider-keyed record** (`Record<string, Record<string, JSONValue>>`). Each provider re-validates its own key with a zod schema.
- Reasoning from one provider is ignored by another because the key differs.

This is the design the Python port copied: `ReasoningPart(text, provider_metadata: dict[str, Any] | None)` (`types/messages.py:445-450`). Pydantic AI's `ThinkingPart.signature` is a typed field.

| Kiln requirement | TS AI SDK | Python port |
|---|---|---|
| Anthropic thinking signatures | Parse: `anthropic-language-model.ts:1683-1693`. Streamed `signature_delta` attached as reasoning metadata: `:3195-3209`. Replay as `thinking` with signature: `convert-to-anthropic-prompt.ts:988-1009`. `sendReasoning` defaults to true: `anthropic-language-model.ts:756`. Schema: `anthropic-api.ts:1596-1602` | yes (`providers/anthropic/protocol.py:259-273`) |
| Anthropic redacted thinking | **yes**. Parsed to `providerMetadata.anthropic.redactedData` (`anthropic-language-model.ts:1695-1704`, streaming `:2480-2487`); replayed as `redacted_thinking` (`convert-to-anthropic-prompt.ts:1010-1021`) | **no**: no "redacted" anywhere in `src/ai` |
| Gemini thought signatures | **yes**. Read from parts into metadata (`google/src/google-language-model.ts:592-607`) and replayed (`convert-to-google-messages.ts:480-483`). If a Gemini 3 function call lacks one, it injects Google's documented `skip_thought_signature_validator` sentinel and warns (`:47-54`, `:611-626`, `:815-829`) | Gateway only. No Google provider; community PR #225 closed |
| OpenAI Responses encrypted reasoning, `store:false` | **yes**. `store` defaults to true (`responses/openai-responses-language-model.ts:477`). With `store === false` on a reasoning model it adds `include: ['reasoning.encrypted_content']` automatically (`:641-645`). Replay inlines `encrypted_content` when not stored, or uses `item_reference` when stored (`convert-to-openai-responses-input.ts:1358-1418`), and falls back to encrypted-only items without an id (`:1421-1444`). Since v5, `openai(model)` defaults to the Responses API (`openai-provider.ts:340-347`) | yes, but the caller must pass `include` (`providers/openai/protocol.py:503-505`); replay at `:1064-1077` |
| Bedrock reasoning signatures | **yes**. Schema `{signature, redactedData, redactedContent}` (`amazon-bedrock/src/amazon-bedrock-reasoning-metadata.ts:8-16`). Parse: `amazon-bedrock-chat-language-model.ts:845-870`. Replay keeps text untrimmed when signed (`convert-to-amazon-bedrock-chat-messages.ts:515-536`). SigV4, credential provider or API key (`amazon-bedrock-provider.ts:56-114`) | Gateway only |
| Generic OpenAI-compatible route | Reasoning replayed only as a plain `reasoning_content` string; no signatures (`openai-compatible/src/chat/convert-to-openai-compatible-chat-messages.ts:310`). Confirmed live (§6) | similar |

### 3.3 Streaming accumulation, tool calling, structured output

- **Streaming.** `streamText` exposes `fullStream` (typed parts) and promise accessors (`steps`, `responseMessages`, `usage`, `finalStep`). Accumulation into messages is built in. In v7, `response.messages` and `response` are deprecated in favour of `responseMessages` and `finalStep.*` (the "Deprecated Accessor Footgun in AI SDK v7" post, HN 48830900). Python has `MessageHydrator` (`types/events.py:257-280`), and its event types mirror the TS stream parts one-to-one (`types/events.py:130-210`).
- **Tools.** `tool({inputSchema, execute})` with zod or Standard Schema. The multi-step loop uses `stopWhen`. Tool-input deltas are streamed (`tool-input-start/delta/end`). Tool approval was added in v6.
- **Structured output.**
  - `generateText({output: Output.object|array|choice|json})` (`ai/src/generate-text/output.ts:72-684`);
  - `generateObject` is deprecated (`generate-object/generate-object.ts:121`);
  - combining it with tools was broken on Groq and Gemini until Sep 2026 (vercel/ai#10023).

### 3.4 Logprobs

- **Not part of the spec.** Only a `logprobs` capability flag exists (`provider/src/model-capabilities.ts:44`).
- **OpenAI Chat** accepts `providerOptions.openai.logprobs: true | n` (`openai/src/chat/openai-chat-language-model.ts:239-248`). It returns them as untyped `providerMetadata.openai.logprobs` (`:533-540`), and silently drops them, with a warning, for reasoning models (`:334-338`).
- **Others.** OpenAI Responses supports them through `include: ['message.output_text.logprobs']`. DeepSeek has its own option (`deepseek/src/chat/deepseek-chat-language-model-options.ts:17`).
- **`@ai-sdk/openai-compatible` has no logprobs support at all.** Neither do the Anthropic, Google or Bedrock providers, which is expected because those APIs lack them.
- Kiln would get logprobs only on OpenAI, or on OpenRouter through `createOpenAI({baseURL})` with `.chat()`.
- **Python: none.**

### 3.5 Embeddings and rerank

- **Embeddings.** `embed` (`ai/src/embed/embed.ts:47`) and `embedMany` (`embed-many.ts:62`, with `maxParallelCalls` and per-call batching). Implemented in 12 packages: openai, google, google-vertex, amazon-bedrock, mistral, cohere, voyage, openai-compatible, alibaba, perplexity, gateway, ai.
- **Rerank** (`ai/src/rerank/rerank.ts:45`, added in v6). Implementations: Cohere, Amazon Bedrock, TogetherAI, Voyage, Gateway (`*/src/reranking/*-reranking-model.ts`). **No Vertex rerank**, and Kiln's reranker list uses Together, Vertex and Bedrock (`libs/core/kiln_ai/adapters/reranker_list.py:61-100`), so 2 of Kiln's 3 rerank providers are covered. A plain model string for rerank throws unless the global provider supports it (`ai/src/model/resolve-model.ts:200-207`).
- **Python.** `ai.embed` and `ai.rerank` exist, but the base protocol raises `NotImplementedError` (`providers/base.py:246-287`). Only the Gateway implements them (`providers/ai_gateway/protocol/v4.py:637`, `:751`).

### 3.6 Errors, usage and cost

- **TS errors.** `APICallError` carries `statusCode`, `responseHeaders` and `isRetryable` (408, 409, 429 and ≥500; `provider/src/errors/api-call-error.ts:12-32`). There are about 20 more typed SDK errors (`provider/src/errors/`, `ai/src/error/`): `NoObjectGeneratedError`, `InvalidToolInputError`, `NoSuchToolError`, `TypeValidationError`, and so on. There is **no** `RateLimitError` or `ContextWindowExceededError` subclass; classification works on `statusCode`.
- **Python errors are more granular**: `ProviderRateLimitError`, `ProviderOverloadedError`, `ProviderRequestTooLargeError` and 17 others (`errors.py:26-282`). This is one area where the port is ahead.
- **Usage.** Normalised in both, including cache read/write and reasoning tokens.
- **Cost.** Neither has a price table. Cost comes only from the Gateway (`gateway/src/gateway-generation-info.ts:22-32`) or from OpenRouter's usage accounting.

### 3.7 The AI Gateway's role

- **TS.** A bare string model id resolves to `globalThis.AI_SDK_DEFAULT_PROVIDER ?? gateway` (`ai/src/model/resolve-model.ts:43-45`), and `@ai-sdk/gateway` is a hard dependency of `ai`.
  - Passing a provider model object (`anthropic('claude-…')`, `createOpenAICompatible({...})(id)`) bypasses the Gateway entirely, with your own keys. This is the documented, first-class path, and the 101M monthly `@ai-sdk/openai` downloads show it is the common one.
  - BYOK native use is first-class in TS. The push is in docs and defaults: third-party write-ups now recommend the `'openai/gpt-5.4'` string form, and the GILD review warns that "a plain model string sends traffic through Vercel".
- **Python.** The Gateway is a much bigger part of the product.
  - Ids without a `provider:` prefix go to the Gateway (`README.md:77`).
  - Direct providers exist only where models.dev's `npm` field is `@ai-sdk/openai`, `@ai-sdk/openai-compatible` or `@ai-sdk/anthropic` (`providers/openai/provider.py:44-48`, `providers/anthropic/provider.py:47`). Others raise `UnsupportedProviderError` (`providers/base.py:691-714`).
  - Of 327 models.dev providers, 302 resolve directly (`V_ts_raw_modelsdev_npm.json`).
  - Kiln's Gemini, Vertex, Bedrock, Azure, Groq, Together, Cerebras and OpenRouter ids do not resolve directly. The last five can still be reached by building an OpenAI-compatible provider with an explicit `base_url`. Gemini, Vertex and Bedrock cannot be reached without the Gateway.
  - The Python port uses the **TS npm package names** as its provider dispatch keys, which is direct evidence that it is designed as a follower of the TS ecosystem.

### 3.8 Provider coverage against Kiln's 21

- **TS first-party packages (14):** openai, anthropic, gemini_api (`@ai-sdk/google`), vertex (`@ai-sdk/google-vertex`), amazon_bedrock, azure_openai (`@ai-sdk/azure`), groq, together_ai, cerebras, huggingface, fireworks_ai, typesafe (`@ai-sdk/typesafe-ai`), openai_compatible, and (via openai-compatible) kiln_custom_registry.
- **Community (3):** openrouter (`@openrouter/ai-sdk-provider`, maintained by OpenRouter, 20M a month), ollama (`ollama-ai-provider-v2`), cloudflare (`workers-ai-provider`).
- **OpenAI-compatible:** siliconflow_cn, docker_model_runner, featherless_ai.
- **All 21 are covered without the Gateway.**
- Python covers natively only the OpenAI-compatible and Anthropic endpoints, plus Typesafe.
- Overall counts: about 50 first-party provider docs pages (`content/providers/01-ai-sdk-providers/`), 24 provider packages that implement `LanguageModelV4` directly, not counting mocks in `ai` and `provider` (others such as azure, google-vertex, fireworks, togetherai and deepinfra wrap the openai, openai-compatible or google implementations), 11 OpenAI-compatible guides and 63 community provider pages.

## 4. How big is the Python-vs-TS gap?

Non-blank source lines, excluding tests:

| Area | TS | Python |
|---|---|---|
| Core (`ai`, `provider`, `provider-utils`) | 51.2k + 10.9k + 11.6k | `src/ai` total 25.8k (agents, UI, telemetry included) |
| OpenAI | 22.1k | 2.5k |
| Anthropic | 14.8k | 1.4k |
| Google + Vertex | 18.1k + 5.4k | 0 (Gateway) |
| Bedrock | 7.7k | 0 (Gateway) |
| OpenAI-compatible | 3.3k | shared with OpenAI |
| Gateway | 9.7k | 3.1k |
| Tests | about 342k lines for the packages above | 25.2k |

Concepts present in TS but missing from Python today:
- native Gemini, Vertex and Bedrock;
- logprobs;
- native embeddings and rerank;
- Anthropic redacted thinking;
- automatic `include` for `store:false`;
- the Gemini signature sentinel fallback;
- a top-level reasoning effort with a mapping for each provider;
- the v4 decision/extraction models (Python has `experimental_generate` and Jev `evaluate` only through the Gateway);
- about 45 more first-party providers.

Concepts present in both, with Python mirroring TS:
- typed parts carrying provider-keyed metadata;
- stream event vocabulary (start/delta/end for text, reasoning and tools);
- stream hydrator;
- agent loop and tool approval (hooks);
- the Gateway protocol tracking the TS spec v3/v4 (`providers/ai_gateway/client/_client.py:106` sends `ai-language-model-specification-version`, the same header as TS `gateway/src/gateway-language-model.ts:233`).

Python is ahead on typed error classes, and its CI is strict (mypy strict plus ty).

**Estimate (judgement, not measured).** For Kiln's required surface, the missing pieces are three native providers with their reasoning round-trips, logprobs, embeddings and rerank. On the TS side those took a team of 5–6 core people about 18 months (V1 in 2024 to robust Gemini 3 and Bedrock signature handling in 2026). The Python team has 2 main authors at 6 commits a week and has deferred its Gemini provider since Aug 2026. Reaching parity for Kiln is unlikely before late 2027. Vercel's stated priority for Python is Gateway-centric, so native-provider parity may never be the goal.

## 5. Sentiment

**Praise**
- Provider switching and the unified interface: in GILD's read of 84 public accounts (Feb 2025–Sep 2026), "Provider switching earns the most consistent praise, with 16 of 17 accounts positive".
- On HN: "I've loved using it to make my apps swap between models easily" (HN 43605279, Apr 2025). Mastra's founder said "Have a ton of respect for the AI SDK team" (HN 46699989).
- The message-parts design: "It's very SOLID" (lukasnotes.dk, v5 migration).

**Complaints**
- *Translation bugs.* "Provider translation bugs come up in 15 accounts", in GILD's read of the same 84 accounts:
  - lost Anthropic reasoning blocks (#11602);
  - Anthropic structured outputs rejecting valid zod schemas;
  - a silent 4,096-token default for unknown models;
  - a Bedrock structured-output change that "degraded one team's eval results" (GILD review, 2026-06-25).
- *Bugs in general*: "too many bugs (just browse their github repo to get an idea)", from a user who went native (HN 43111094, Feb 2025).
- *Breaking changes*:
  - V2EX thread "这大版本升级可太快了吧" ("the major-version upgrades are way too fast"; 2025-10-26), noting v6 beta arrived 3 months after v5;
  - "Your AI SDK chat table breaks every six months" (dev.to, 2026-09-14);
  - claude-task-master's v6 migration scope (#1686).
  - Community providers drop old lines quickly: "I'm not planning to put much (any?) effort into maintaining ai sdk v5 compatible providers given v6 is latest and v7 is in beta" (quoted in #1686).
- *Platform pull*:
  - "following their highly successful Next.js playbook: start by creating low level dev tools, gradually expand the scope, make sure that all the docs and setup guides you towards deploying on their infrastructure" (HN 46699989, 2026);
  - "teams may drift into a platform decision before they have made an architecture decision" (Developers Digest, on v7);
  - a 2025 promise from Vercel staff that it "will continue to be an MIT-licensed open-source library" (HN 43109195). The licence is in fact Apache-2.0 (`LICENSE`).

**Python port**
- There is almost no community discussion: zero HN stories (X_D_sentiment_security.md), and on X only Vercel's own Jev announcement (2026-10-02, about 100k views, replies about Jev rather than the SDK).
- A Japanese write-up found Python lacked the `evaluate` that TS had (zenn.dev, 2026-09-18). Python later added an experimental `evaluate()` (released by 2026-10-02, Gateway only).

Gateway-vendor listicles were ignored. GILD is a research aggregator, not a gateway vendor, and its counts are reported as its own.

## 6. Live check (TS `ai@7.1.1` through OpenRouter)

Script: `scripts/V_ts_live_check.mjs`. Output: `data/V_ts_raw_live_check.json`. Packages: `ai@7.1.1`, `@openrouter/ai-sdk-provider@3.1.0` (spec v4) and `@ai-sdk/openai-compatible@3.0.100`, 27 MB of node_modules. Models: `anthropic/claude-haiku-5.5` and `openai/gpt-5.4-mini`. The key was read from the environment only; request bodies were logged without headers.

| Case | Haiku 5.5 | GPT-5.4-mini |
|---|---|---|
| Tool round-trip (`generateText`, 2 steps) | pass ("It's currently 18°C in Paris.") | pass |
| Streaming with tool-call deltas | pass: `tool-input-start` / 3× `tool-input-delta` / `tool-input-end` / `tool-call` / `tool-result` | pass, with 7 deltas |
| Structured output (`Output.object`; `response_format: json_schema` sent) | pass | pass |
| Reasoning replayed on turn 2, OpenRouter provider | pass. `reasoning_details` sent back with `reasoning.text` **plus the Anthropic signature** | pass. `reasoning_details` sent back with `reasoning.summary` + **`reasoning.encrypted`** |
| Reasoning replayed on turn 2, generic `@ai-sdk/openai-compatible` | reasoning sent back only as a `reasoning_content` string, **no signature** | same, **no encrypted blob** |

Notes:
- **Forced tool choice suppressed thinking.** In the first run, turn 1 used `toolChoice: 'required'`, and OpenRouter returned no reasoning for either model (0 reasoning tokens), so nothing was replayed. Anthropic does not allow extended thinking with a forced tool choice. No warning was raised; the case was re-run with `auto`.
- **Two reasoning settings conflict.** The top-level v7 `reasoning: 'low'` together with a provider-option `reasoning.max_tokens` produced an OpenRouter 400 ("Only one of reasoning.effort and reasoning.max_tokens"). The v7 migration guide warns about exactly this overlap.
- **Cost.** OpenRouter-reported cost was $0.0016. The openai-compatible cases report no cost, estimated at under $0.002. The total is well under the $0.10 budget.

## 7. Data that was unavailable or approximate

- **api.npmjs.org** was blocked by the sandbox proxy. Downloads were fetched through Exa as monthly `point` totals. Scoped packages have values for key months only (Jan 2025, Nov 2025, Jun 2026, Nov 2026, last week), not a full monthly series.
- **npm dependents** come from the npmjs.com page (6,006), not an API. deps.dev was not reachable.
- **GitHub REST** (repo metadata, search, advisories) was fetched through Exa. Only `total_count` was used, so medians of time-to-close were not computed.
- **Issue counts cover the whole vercel/ai monorepo**, including UI, RSC and the harness packages, not just the provider layer.
- **The git identity method** differs from `B_git_history.py` in one way: GitHub logins are used instead of display names for noreply emails, because "dancer" appears under 3 display names. The `ai-sdk-factory[bot]` agent is reported separately rather than excluded silently.
- **Not checked:** OpenRouter's community provider and `ollama-ai-provider` (community packages, not cloned); Reddit threads (only through third-party summaries); TS behaviour against native Anthropic, Gemini, Vertex or Bedrock endpoints (no keys); the Python port's live behaviour (covered in X_E_harness.md).
- **`ai` versions 0.x and 1.x on npm date from 2014** and belong to an unrelated earlier owner of the name. The AI SDK line starts at 2.0 (2023-06-14).

## Files

- Raw data:
  - `data/V_ts_raw_npm_monthly_unscoped.csv`, `data/V_ts_raw_npm_scoped.csv`, `data/V_ts_raw_npm_derived.csv`;
  - `data/V_ts_raw_npm_releases.json`, `data/V_ts_raw_npm_release_summary.json`;
  - `data/V_ts_raw_git_summary.json`, `data/V_ts_raw_git_monthly.csv`;
  - `data/V_ts_raw_gh_search_counts.tsv`;
  - `data/V_ts_raw_modelsdev_npm.json`;
  - `data/V_ts_raw_live_check.json`.
- Scripts:
  - `scripts/V_ts_npm_urls.py`, `scripts/V_ts_npm_releases.py`, `scripts/V_ts_npm_derived.py`;
  - `scripts/V_ts_git_history.py`;
  - `scripts/V_ts_gh_queries.py`;
  - `scripts/V_ts_modelsdev.py`;
  - `scripts/V_ts_live_check.mjs`.

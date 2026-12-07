# LiteLLM vs any-llm vs Pydantic AI (direct) vs simonw/llm: an evidence-based comparison

Data collected 2026-12-04 to 2026-12-07. All raw data, scripts and charts are in this folder (`data/`, `scripts/`, `charts/`).
Detailed per-section write-ups: `data/C_architecture.md` (code), `data/D_sentiment_security.md` (sentiment, security),
`data/E_harness.md` (live tests), `data/kiln_usage_and_coverage.md` (what Kiln uses today).

## Verdict

**Switch, but to Pydantic AI (`pydantic-ai-slim` + `pydantic_ai.direct`), not to any-llm, and only after a short native-provider spike passes. Harden LiteLLM now regardless.**

Why move off LiteLLM at all. The two problems with LiteLLM that the data backs up are not "bugs per release". They are:
1. **Supply chain and governance.** Two malicious releases in seven months: 1.82.7/1.82.8 on 2026-03-24, and 1.107.0 on 2026-10-21. The second release came out of LiteLLM's own hardened pipeline, *validly signed with Trusted Publishing provenance*. The attacker used an org-owner token that had leaked publicly in May and was never revoked (BerriAI's post-mortem, `data/D_raw_litellm_blog_security_incidents.txt`, line 2631). Between the two incidents, 0 of 136 releases from May to October carried PyPI attestations (`data/B_provenance_coverage.json`).
2. **Weight and platform risk for a desktop app.**
   - The proxy server ships inside the SDK wheel: 60 packages, 271 MB, 3.8 s warm and 7.6 s cold import.
   - Since 1.94.0 (2026-07-28) it is a compiled Rust/maturin extension with per-platform wheels.
   - The Windows wheel bug (#50748: CRLF tiktoken rank files in `win_amd64`) is **verified in Kiln's pinned 1.105.7 Windows wheel**: every line is CRLF there, while the Linux wheel is LF (`data/B_windows_wheel_crlf_check.txt`). It has been open 28 days. An 80-day-old duplicate (#41855) and two community fix PRs are unmerged.

Why Pydantic AI rather than any-llm.
- It has the best engineering signals of the four:
  - lowest complexity density, nothing with cyclomatic complexity ≥50;
  - 100% coverage gate and pyright strict;
  - 2,706 recorded provider cassettes;
  - every 2026 release attested (172/172);
  - Actions pinned by SHA and a lockfile;
  - lightest base install (17 packages, 27 MB, 0.6 s import).
- It is the only library with a **typed** reasoning model. `ThinkingPart` carries the signature, and Anthropic redacted thinking, Bedrock signatures and Gemini thought signatures all round-trip.
- Adoption is real and rising. Relative to the `openai` SDK, its share of downloads went from 5.5% to 9.6% (Nov 2025 → Nov 2026). LiteLLM's went from 31% to 27%.
- any-llm is cleaner than LiteLLM and closest to Kiln's OpenAI-shaped internals. But:
  - it has 1/400th of LiteLLM's downloads and 24 PyPI dependents;
  - its `completion()` path **drops** Anthropic redacted thinking and Bedrock reasoning signatures (`providers/anthropic/utils.py:500`, `providers/bedrock/bedrock.py:625` docstring);
  - it is `Any`-heavy (56 per KLOC);
  - it has no lockfile and pins only 12.5% of its Actions by SHA;
  - 68% of its commits carry AI co-author trailers;
  - its replay of OpenRouter reasoning works by accident, through an untyped extra (harness finding 4).

**What would make this call wrong**
- **Native translation regresses for Kiln's providers.** The live harness could only reach OpenRouter: Bedrock and Cloudflare credentials were invalid, and there are no OpenAI/Anthropic/Gemini keys. Native translation for Anthropic, Gemini, Vertex and Bedrock is therefore judged from code reading, not observed. If a run with real keys shows pydantic-ai failing cases LiteLLM passes, stay.
- **Breadth matters more than we think.** LiteLLM has 199 providers, Pydantic AI 46 and any-llm 58. All 21 of Kiln's providers are covered by Pydantic AI, natively or through its OpenAI-compatible provider. But Kiln has **no rerank** path in Pydantic AI (any-llm and LiteLLM have one). Kiln would need to own rerank, which only a handful of providers offer.
- **Pydantic AI churn or concentration.**
  - The top 3 committers wrote 79% of commits (bus factor 2).
  - There was a v1 → v2 line in 2026, and HN users complain about API drift. The low-level API (which is what `direct` is) was called "a little painful".
  - `pydantic-ai` (not `-slim`) pulled `mistralai`, and the malicious mistralai 2.4.6 broke installs (fixed in about 4 hours).
- **The migration costs more than the risk it removes.** Kiln uses LiteLLM's `ModelResponse`/`Message`/`Usage` types as its internal model in about 50 places across 43 files. Meanwhile most of the supply-chain risk is mitigable without switching. Kiln's `<1.106` pin already excluded 1.107.0, and both malicious releases were live for under 2 hours, so a 7-day upgrade cooldown would have dodged both. If the team only cares about the supply-chain risk, hardening is the cheaper answer.
- **LiteLLM's maintainers fix things faster for us.** LiteLLM merges about 63 PRs a day. If the issues Kiln actually hits get fixed quickly, the big-user-base argument wins. The data says they mostly don't get fixed quickly: 16% of issues closed within 7 days and 29% within 30, against 18% and 55% for Pydantic AI.

**Recommended next steps**
1. Now, regardless of the decision: exact-pin LiteLLM with hashes (uv.lock already gives hashes), add a ≥7-day cooldown before any upgrade (`uv` `exclude-newer` or a Renovate `minimumReleaseAge`), and never take a LiteLLM release published in the last week. Patch or work around #50748 in the Windows build.
2. Run a 1–2 week spike. Put one Kiln model adapter on `pydantic_ai.direct.model_request` / `model_request_stream`, run the existing paid tests (`test_thinking_level_paid.py`, structured output, tools, streaming) on native Anthropic, Gemini/Vertex, Bedrock and OpenAI with real keys, and re-run `scripts/E_harness.py --routes bedrock,native`.
3. If the spike passes, migrate behind Kiln's adapter boundary. Map Kiln's internal types to Pydantic AI's `ModelMessage` and keep LiteLLM only for rerank, or implement rerank directly.

## Metrics table

Source per row is in the referenced data file. "6m" means 2026-06-07 to 2026-12-07.

| Metric | LiteLLM | any-llm | Pydantic AI | simonw/llm | Source |
|---|---|---|---|---|---|
| **A. Adoption** | | | | | |
| Downloads, Nov 2026 | 106.7M | 246k | 37.1M (slim) / 6.8M (full) | 659k | clickpy_monthly_downloads.csv |
| Year-over-year growth, Nov 2025 → Nov 2026 | 2.6× | 20× | 5.2× (slim) | 3.8× | same (openai SDK: 3.0×) |
| Share of `openai`-SDK downloads, Nov 2025 → Nov 2026 | 31.4% → 27.5% | 0.009% → 0.063% | 5.5% → 9.6% | 0.13% → 0.17% | derived_share_of_openai_sdk_downloads.csv |
| PyPI packages that depend on it (latest release) | 2,248 (1,577 active) | 24 | 514 + 422 (slim) | 131 | pypi_dependents_counts.csv |
| GitHub "Used by" | 16.5k (Dec 2025) → 21.5k (Jun 2026) | n/a | 3.2k (Dec 2025) | n/a | github_used_by_snapshots.csv |
| GitHub stars (Dec 2026) | 65k | 2.3k | 22k | 13k | github_stars_current.csv |
| **B. Health** | | | | | |
| Issues opened, 6m (% closed now) | 3,907 (65%) | 144 (85%) | 3,913 (63%) | 92 (66%) | gh_search_counts.tsv |
| Open issues / closed issues, all time | 1,440 / 13,171 | 30 / 514 | 1,698 / 4,610 | 432 / 597 | same |
| Open `bug` issues older than 30 days | 252 | 0 | 219 | 11 | same |
| Open 6m issues with zero comments after 30+ days | 276 | 7 | 106 | 13 | same |
| Closed within 7d / 30d (week of Sep 7 cohort) | 16% / 29% | n/a (low volume) | 18% / 55% | n/a | same |
| Issues mentioning "regression", 6m | 373 (9.5%) | 10 (6.9%) | 276 (7.1%) | 4 | same |
| PRs merged, 6m | 11,490 | 377 | 4,309 | 90 | same |
| Human commits per week (first-parent) | 184 | 16 | 152 | 8 | B_git_summary.json |
| Contributors, 6m (≥5 commits) | 305 (46) | 81 (14) | 221 (16) | 57 (1) | same |
| Top-1 / top-3 share of commits; bus factor at 50% | 13% / 35%; 6 | 18% / 41%; 4 | 33% / 79%; 2 | 68% / 71%; 1 | same |
| Commits with an AI co-author trailer | 32% | 68% | 6% | 8% | same |
| Stable releases, 12m; median gap | 234; 0.9 d | 80; 2.1 d | 185; 1.05 d | 16; 14 d | B_pypi_release_summary.json |
| Releases followed by a same-minor release within 48h | 13% | 19% | 7% | 7% | same |
| PyPI attestations on 2026 releases | **48/230** (none May–Oct) | 76/76 | 172/172 | 15/15 | B_provenance_coverage.json |
| Malicious releases | **2** (1.82.7/8 Mar; 1.107.0 Oct) | 0 | 0 (a dependency, mistralai, in the full package) | 0 | D_sentiment_security.md |
| Advisories / CVEs | about 60 (almost all proxy) | 0 | 14 CVEs (optional features) | 2 moderate + 1 disputed | same |
| Windows in CI | small smoke test | none | narrow | full matrix | C_ci_scan.json |
| Tests | 96K test functions; Redis-cached responses | 3.8K; live tests on about 25 providers | 34.7K; 2,706 cassettes; 100% coverage gate | 0.9K | C_architecture.md |
| **C. Architecture** | | | | | |
| Provider transport | hand-rolled HTTP (OpenAI via SDK) | official SDKs | official SDKs | official SDK + plugins | C_architecture.md |
| Internal message model | OpenAI-shaped dicts + side fields | OpenAI pydantic types + extras | own typed parts | own typed parts | same |
| Providers | 199 | 58 | 46 | 1 + plugins | same |
| Library lines of code | 938K (558K without proxy) | 24K | 150K | 13K | C_loc.json |
| Lines for Anthropic / OpenAI / Google / Bedrock | 27.9K / 17.3K / 31.6K / 28.3K | 1.2K / 1.4K / 3.4K / 2.0K | 6.6K / 9.0K / 5.0K / 2.9K | – | same |
| Complex functions (D–F) per KLOC; functions with complexity ≥100 | 0.76; **23** | 1.06; 0 | **0.19**; 0 | 1.95; 2 | C_complexity.json |
| Longest function | `completion()` 1,225 lines, complexity 214 | – | – | – | verified: main.py:5991 |
| Provider-name string comparisons; longest if/elif | **1,476; 69 arms** | 0 | 44; 2 | 0 | C_provider_branching.json |
| Duplicated lines (window / cross-file) | 11.8% / 1.7% | 15.8% / 3.4% | 9.4% / 2.6% | 14.7% / 0% | C_duplication.json |
| Type checking in CI | basedpyright strict (ratchet) | mypy strict | pyright strict | mypy default | C_architecture.md |
| `Any` per KLOC | 0.6 | 56 | 20 | 9.3 | C_type_escapes.json |
| Anthropic redacted thinking round-trips | yes | **no** | yes | n/a | C_architecture.md |
| Bedrock reasoning signature round-trips | yes | **no** (Converse) | yes | n/a | same |
| Base install: packages / MB / warm import | 60 / 271 / 3.8 s | 26 / 56 / 1.9 s | 17 / 27 / 0.6 s | 29 / 47 / 0.26 s | C_deps_footprint.json |
| **E. Live harness (OpenRouter only)** | | | | | |
| Tools, parallel tools, round-trip, streamed tool deltas, structured output, image | all pass | all pass | all pass | not tested | E_results.json |
| Reasoning surfaced (typed) | pass; signature only in an untyped field | pass | pass (dedicated route); **silently dropped on the generic OpenAI route** | – | same |
| Reasoning replayed to provider | **no** (nested in `provider_specific_fields`) | yes (through an untyped extra) | yes (typed) | – | same |
| Surprises | silently switches to `/responses` for GPT-5.4 + tools + effort, even on a custom base URL | – | `thinking=` ignored without warning on the generic provider | – | same |

## Charts

- `charts/downloads_monthly_log.png`: monthly downloads, log scale.
- `charts/downloads_share_of_openai.png`: downloads ÷ `openai`-SDK downloads. This removes ecosystem-wide swings.
- `charts/github_stars.png`: cumulative stars from GH Archive to Sep 2025, plus today's count.

## Reading the adoption numbers honestly

- **Raw 2026 downloads are dominated by automation.**
  - LiteLLM's top dependents by downloads are agent and benchmark harnesses that reinstall into every eval container. In November: mini-swe-agent 14.3M, Harbor 9.6M, Opik 2.6M (`clickpy_top_dependents_downloads.csv`).
  - LiteLLM (up to 683M a month) and pydantic-ai-slim (up to 268M) both spiked from April to August 2026, then dropped 80–86% in September.
  - The September dip hit `requests` (-29%) and `openai` (-31%) too. That part is ecosystem-wide, which is why the openai-normalized chart is the better trend line.
- **Stars after Sep 2025 can't be charted month by month.** The public ClickHouse GH Archive mirror is incomplete:
  - total WatchEvents fall from about 300k a month to 8k in June 2026;
  - only about 20% of litellm's Q1 2026 issues appear in it.
  - Star history therefore stops in Sep 2025 and jumps to today's count.
- **LiteLLM's raw issue counts partly reflect its user base.** Look at the ratios instead (closure speed, stale bugs, zero-comment issues), not the totals.
- **Pydantic AI's issue counts cover the whole agent framework, not just `direct`.**

## Data that was unavailable or approximate

- **pypistats, clickpy, HN Algolia, Reddit, OSV and deps.dev** were blocked by the sandbox network policy. I reached them through the Exa and Tavily fetch tools instead. pypistats only holds 180 days, so the 24-month series is clickpy (ClickHouse `pypi` database).
- **BigQuery:** `bq` had no valid credentials. Not used.
- **GitHub REST API:** this session can only attach repositories it has push access to. Issue counts come from the public `search/issues` endpoint fetched through Exa, using `total_count` only. **Median time to first response and to close could not be computed.** I report cohort closure rates (closed within 7 and 30 days) and zero-comment counts instead.
- **GitHub "Used by":** only Wayback snapshots of LiteLLM (Dec 2025, Jun 2026) and Pydantic AI (Dec 2025) rendered the number.
- **Dependent-package downloads** are only for packages whose *latest* PyPI release declares the dependency. Optional extras are counted separately.
- **Live harness:** Bedrock (placeholder AWS keys) and Cloudflare (invalid token) were blocked, and there were no OpenAI, Anthropic or Gemini keys. So native provider translation was not exercised live.
- **Reddit:** search snippets only.
- **GitHub reactions:** not read.
- **Some GHSA severities and fixed versions:** unverified (listed in D_sentiment_security.md).
- **Install-footprint versions** trail HEAD slightly: litellm 1.111.1, any-llm-sdk 1.55.0, pydantic-ai-slim 2.77.0.

## Sources (primary)

- **Downloads and dependents:** ClickHouse public demo, `pypi.*` tables (sql-clickhouse.clickhouse.com, user `demo`). Query URLs are built by `scripts/ch_url.py`.
- **GitHub events:** the same server, `github.github_events` (GH Archive).
- **Issue and PR counts:** api.github.com/search/issues. All query URLs are in `data/gh_search_counts.tsv`.
- **Releases and attestations:** pypi.org JSON API and PyPI Integrity API (`scripts/B_pypi_releases.py`, `scripts/B_provenance_coverage.py`).
- **LiteLLM incident post-mortems:**
  - https://docs.litellm.ai/blog/security-incident-oct-21-2026
  - https://docs.litellm.ai/blog/security-changes-after-oct-21-2026
  - https://futuresearch.ai/blog/litellm-pypi-supply-chain-attack/
  - https://github.com/BerriAI/litellm/issues/24512
  - https://github.com/BerriAI/litellm/issues/47826
- **Windows bug:**
  - https://github.com/BerriAI/litellm/issues/50748
  - https://github.com/BerriAI/litellm/issues/41855
- **Pydantic AI mistralai incident:** https://github.com/pydantic/pydantic-ai/issues/5382
- **HN quotes:** see `data/D_sentiment_security.md` (each with item id and date).

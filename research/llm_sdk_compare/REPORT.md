# LiteLLM vs any-llm vs Pydantic AI (direct) vs simonw/llm, plus six more: an evidence-based comparison

Data collected 2026-12-04 to 2026-12-07. All raw data, scripts and charts are in this folder (`data/`, `scripts/`, `charts/`).
Detailed per-section write-ups: `data/C_architecture.md` (code), `data/D_sentiment_security.md` (sentiment, security),
`data/E_harness.md` (live tests), `data/kiln_usage_and_coverage.md` (what Kiln uses today).
The six-library expansion (LangChain, Strands, Instructor, LlamaIndex, Vercel `ai`, aisuite) is in its own section below, with `data/X_*` write-ups.

## Verdict

**Switch, but to Pydantic AI (`pydantic-ai-slim` + `pydantic_ai.direct`), not to any-llm, and only after a short native-provider spike passes. Harden LiteLLM now regardless.**

*Expansion check:* six more candidates (LangChain chat models, Strands Agents, Instructor, LlamaIndex, Vercel `ai`, aisuite) did not change this. LangChain's partner packages are the fallback if the spike fails; see "Expansion: six more candidates". Waiting for the Vercel AI SDK's Python v1 was also checked and is not a plan; see "Vercel AI SDK".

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

## Expansion: six more candidates (added 2026-12-07)

**Result: the verdict holds. None of the six beats Pydantic AI for Kiln. LangChain's chat models are the fallback if the Pydantic AI spike fails. Strands is the one to watch.**

Detailed write-ups: `data/X_C_architecture.md` (code), `data/X_D_sentiment_security.md` (sentiment, security), `data/X_E_harness.md` (live tests over OpenRouter). Screening data: `data/X_screen_nov2026_downloads.csv`, `data/X_pypi_dependents_counts.csv`, `data/X_clickpy_monthly_downloads.csv`.

### How the six were picked

I screened about 60 Python packages that call several LLM providers, using November 2026 PyPI downloads and the number of PyPI packages that depend on them (ClickHouse `pypi.*`). I kept libraries whose model-calling layer can be used on its own and that have real traction or clear momentum:

| Library | Package(s) measured | Nov 2026 downloads | PyPI dependents |
|---|---|---|---|
| LangChain chat models | langchain-core + langchain-openai/-anthropic/-google-genai/-aws, `init_chat_model` | 158M core; 47.1M langchain-openai | 3,679 |
| Strands Agents, model layer (AWS) | strands-agents, `strands.models.*` | 38.2M | 186 |
| Instructor | instructor, `from_provider` | 10.4M | 324 |
| LlamaIndex LLMs | llama-index-core + llama-index-llms-* | 5.5M core | 1,399 |
| Vercel AI SDK for Python | `ai` (public beta, first release 2026-05-14) | 181k | 2 |
| aisuite | aisuite | 73k | 22 |

Screened out:
- **litelm:** 7k downloads a month; it was named in the brief, so it was checked.
- **Mirascope, esperanto, chatlas, kosong, lm15, magentic, ell:** under 100k a month, or falling.
- **openai-agents, google-adk, dspy, smolagents:** they call LiteLLM themselves for non-native providers.
- **BAML:** needs its own prompt-file language, so it isn't a drop-in.
- **OpenRouter SDK:** a client for a hosted gateway, not a library.
- **Agno, Haystack:** agent frameworks with their own model layer. Strands is the largest of that kind, so it stands in for them.

### Metrics table (six more, with LiteLLM and Pydantic AI for reference)

"6m" means 2026-06-07 to 2026-12-07. Issue and PR counts for LangChain, LlamaIndex and Strands cover each **whole monorepo**; their git metrics are scoped to the model-layer paths (`scripts/X_B_git_history.py`). Code metrics cover only each library's provider-translation layer. LiteLLM's code numbers are for the same four providers (Anthropic, OpenAI, Gemini, Bedrock), so they are comparable.

| Metric | LangChain | Strands | Instructor | LlamaIndex | Vercel `ai` | aisuite | LiteLLM | Pydantic AI |
|---|---|---|---|---|---|---|---|---|
| **A. Adoption** | | | | | | | | |
| Downloads, Nov 2026 | 158M (core) | 38.2M | 10.4M | 5.5M (core) | 181k | 73k | 106.7M | 37.1M (slim) |
| Growth, Nov 2025 → Nov 2026 | 2.1× | 25× | 1.8× | 0.9× | new (May 2026) | 1.1× | 2.6× | 5.2× |
| Share of `openai`-SDK downloads, Nov 2025 → Nov 2026 | 56.5% → 40.7% | 1.2% → 9.8% | 4.5% → 2.7% | 4.6% → 1.4% | – → 0.05% | 0.05% → 0.02% | 31.4% → 27.5% | 5.5% → 9.6% |
| PyPI dependents (latest release) | 3,679 | 186 | 324 | 1,399 | 2 | 22 | 2,248 | 514 + 422 |
| GitHub stars | 150k | 9.4k | 14k | 53k | 212 | 16k | 65k | 22k |
| **B. Health** | | | | | | | | |
| Issues opened (6m), % closed now | 1,137, 64% | 1,105, 47% | 112, 88% | 482, **17%** | 7, 100% | 17, **6%** | 3,907, 65% | 3,913, 63% |
| Open bug-labelled issues > 30 days | **380** | 173 | 0 | 127 | 0 | 0 | 252 | 219 |
| Sep 7–13 issues closed within 7 / 30 days | 49% / 61% | 32% / 42% | 1 of 4 | 2 of 10 | no issues | 0 of 1 | 16% / 29% | 18% / 55% |
| PRs merged (6m) | 1,241 | 1,673 | 133 | **213 of 2,188** | 166 | 71 | 11,490 | 4,309 |
| Model-layer commits per week (6m) | 14 | 24 | 5 | **1.3** | 6.3 | 2.9 | 184 (repo) | 152 (repo) |
| Top-3 share of commits; bus factor | 67%; 2 | 35%; 6 | **98%**; 1 (one person wrote 92%) | 46%; 4 | 95%; 2 | **97%**; 1 (one person wrote 90%) | 35%; 6 | 79%; 2 |
| Stable releases (12m); followed by a fix within 48h | 92; **31%** | 57; 9% | 12; 18% | 15; 0% | 17; 19% | **1**; – | 234; 13% | 185; 7% |
| PyPI attestations, 2026 releases | **0/83** | 56/56 | 0/12 | 0/14 | 0/17 | 0/1 | 48/230 | 172/172 |
| Maintainer security advisories (2025–26) | **9, incl. 1 critical (CVE-2025-68664)** | 3, none in the model layer | 0 | 0 maintainer, about 28 third-party | 0 | 0 | about 60 | 14 |
| **C. Code (translation layer)** | | | | | | | | |
| Translation code, lines | 31.1k | 10.7k | 18.7k | 11.3k | 11.0k | 4.5k | 122.3k | see C |
| Complex functions (CC rank D–F) per 1k lines; functions with CC ≥ 100 | **2.51**; 3 | 1.87; 0 | 0.80; 0 | 1.59; 0 | 1.82; 1 | 0.22; 0 | 0.94; 5 | lowest in C |
| Duplication (window method) | 15.8% | 10.1% | 24.4% | **33.7%** | 17.5% | 13.2% | 14.9% | see C |
| Type checking in CI | mypy | mypy | ty, warnings fail CI | mypy, core only | mypy strict + ty | **none** | basedpyright strict | pyright strict |
| Canonical message model | pydantic, plus v1 standard content blocks | Bedrock-shaped TypedDicts | none (provider's raw objects) | pydantic typed blocks | pydantic typed parts | OpenAI-shaped (raw OpenAI objects passed through) | OpenAI dicts | pydantic typed parts |
| Anthropic signatures / redacted thinking round-trip | yes / yes | yes / **lost on receive** | n.a. | yes / **dropped** | yes / **dropped** | **thinking discarded** | yes / yes | yes / yes |
| Logprobs | OpenAI Chat only | **none** | raw SDK only | OpenAI Chat, non-streaming | **none** | raw OpenAI only | yes | partial, provider-specific |
| Embeddings / rerank | yes / per-package, no common API | **no** / no | **no** / no | yes / yes (separate packages) | hosted Vercel Gateway only | no / no | yes / yes | yes / **no** |
| Install for 4 providers: packages, MB; warm import | 65, 215 MB; 2.3 s | 62, 126 MB; 2.0 s | 62, 131 MB; 1.8 s | **90, 275 MB**; 2.9 s | 19, 50 MB; 1.3 s (2 providers) | 37, 88 MB; 0.8 s | 60, 271 MB; 3.8 s | 17, 27 MB; 0.6 s (base) |
| Windows CI | no | full unit suite | no | build only | no | no | smoke only | see C |
| **E. Live harness (OpenRouter)** | | | | | | | | |
| Tools, streaming, structured output, image | pass | pass | structured output + image only | pass | pass | pass, but **no streaming on its OpenRouter route** | pass | pass |
| Reasoning replayed to the provider | yes (`ChatOpenRouter` only) | **no** | n.a. | yes (needs `extra_body`) | yes (needs `store=False`) | no (untyped string) | no | yes |
| Silent surprises | `ChatOpenAI` on a custom base URL drops reasoning | reasoning tokens and cost missing from usage | every error is `InstructorRetryException` | `reasoning_effort` dropped unless the model is on a built-in list; multi-tool replies cut to one call | default Responses route returns an empty follow-up turn with no error | `NameError` on tool dicts without the `mcp` extra | switches to `/responses` silently | `thinking=` ignored on the generic route |

Bold marks a value that is bad relative to the others.

### One line each

- **LangChain chat models.** The strongest alternative on capability. Of the six it has the most complete reasoning round-trips: Anthropic signatures and redacted thinking, Gemini thought signatures, OpenAI Responses encrypted reasoning, Bedrock redacted content. It is the only one of the six with normalized exceptions and a common embeddings API, and it has the biggest user base. Against it:
  - the most complex code measured, with three converters at cyclomatic complexity ≥100;
  - 31% of releases needed a fix within 48 hours, and 380 bug-labelled issues have been open over 30 days;
  - attestations are explicitly turned off;
  - 9 advisories, including a critical one in message serialization (CVE-2025-68664);
  - `langsmith` is a mandatory dependency;
  - community sentiment is the most negative of any library studied.
  It is the fallback only if Pydantic AI fails the native-provider spike.
- **Strands Agents (AWS).** It has the best reasoning design: blocks are tagged with their provider and replayed only to that provider. It is the only library of all ten studied that runs its full unit suite on Windows, and it attests every release. Downloads grew 25×. But it has no logprobs, embeddings or rerank, all of which Kiln uses. Its internal model is Bedrock-shaped, and on the OpenAI-compatible route reasoning was not replayed and reasoning tokens were missing from usage. Maintainers say they avoid fixes for individual provider quirks. Worth watching; not a fit today.
- **Instructor.** Not a translation layer. Outside structured output it returns each provider's raw response. It is effectively one maintainer (92% of commits). It also pins `anthropic==2.3.0` exactly and requires `openai<4`. Kiln already gets structured output from its current layer.
- **LlamaIndex LLMs.** Declining. Its share of downloads went from 4.6% to 1.4%. The model layer gets about one commit a week, and the repo merged 213 of 2,188 PRs. It drops Anthropic redacted thinking and Bedrock redacted content, and never sends encrypted Responses reasoning back. It also silently ignores `reasoning_effort` for models it doesn't recognise, and it has the heaviest install (90 packages, 275 MB).
- **Vercel AI SDK for Python (`ai`).** The best typing of the six (mypy strict plus ty, no `type: ignore`). But it is a 0.x public beta with breaking releases. Gemini, Bedrock, embeddings and rerank work only through Vercel's hosted AI Gateway, and it has no logprobs. Two people wrote 95% of its commits. Revisit when it reaches 1.0 with native providers.
- **aisuite.** Dormant: one release in 12 months, no commits since 2026-09-18, one person wrote 90% of commits, and 1 of 17 recent issues is closed. It discards Anthropic thinking and has no Gemini signature handling. Errors become a bare `LLMError(str)`, and it pins `openai<2`, which conflicts with Kiln's lock (openai 2.41). Not viable.

### What this changes

- **Nothing in the recommendation.** Pydantic AI is still the only candidate that has all of these at once: complete typed reasoning round-trips, attested releases, a strict type gate, a light install and fast-rising adoption.
- **A named fallback.** If the spike finds Pydantic AI failing cases on native providers, try LangChain's partner packages next (`langchain-anthropic`, `langchain-google-genai`, `langchain-aws`, `langchain-openai`), not any-llm. Before choosing it, Kiln would need to accept `langsmith` as a dependency, its release churn, and its security record.
- **Gaps specific to this expansion.**
  - Live tests ran only through OpenRouter, so native translation was judged by reading code.
  - The harness tested strands-agents 1.68.0 and `ai` 0.10.1, because the installer's date cutoff held back the newest releases.
  - Monorepo issue counts include parts of each repo beyond the model layer.
  - LangChain and LlamaIndex downloads are measured on core packages, which every user of those frameworks installs, not only people calling models.
  - The PyPI name `ai` changed owner in May 2026, so earlier downloads are excluded.
  - Reddit content was search snippets only.

## Vercel AI SDK: is "wait for the Python v1" a plan? (added 2026-12-07)

**No. Don't wait: go ahead with Pydantic AI, and re-check the Python `ai` SDK when the specific triggers below happen.** The TypeScript SDK deserves its reputation. The Python port is a different, much smaller project that has said it isn't trying to match TypeScript, and its gaps are exactly the parts Kiln needs.

Write-ups: `data/V_ts_ai_sdk.md` (TypeScript SDK), `data/V_py_ai_sdk.md` (Python SDK, re-tested on 0.10.3). Raw data: `data/V_ts_raw_*`, `data/V_py_raw_*`.

### The TypeScript SDK is good, and it changes fast

| | TypeScript `ai` (vercel/ai) | Python `ai` (vercel-labs/ai-python) |
|---|---|---|
| Downloads, Nov 2026 | 193.3M (npm); 9.7× a year earlier; 77% of the `openai` npm package | 181k (PyPI); 0.05% of the `openai` PyPI package |
| Dependents; stars | 6,006 npm packages; 28.4k | 2 PyPI packages; 212 |
| Breaking majors | v3 (2024-02), v4 (2024-11), v5 (2025-07), v6 (2025-12), v7 (2026-06): one every 5–9 months, each with a new provider spec | 0.x beta; 0.6.0 and 0.10.0 were breaking |
| Releases | 699 stable releases in 12 months | 17 since May 2026 |
| People | bus factor 3; 70 human commits a week; an AI agent bot wrote 21% of commits in 6 months | two engineers wrote 95% of commits; one has had no commits since 2026-11-10 |
| Issue closing | 86% within 7 days, 95% within 30 | 7 issues in 6 months |
| Signed releases | npm provenance on every release since 2026-04-28 | none (0/17) |
| Security | 1 low CVE in core; 6 advisories in 2026, all in new agent packages; no malicious release | none |

### What Kiln needs, in TypeScript today and in Python today

| Kiln need | TypeScript | Python 0.10.3 |
|---|---|---|
| Kiln's 21 providers with users' own keys | all 21 (14 first-party packages, 3 community) | OpenAI- and Anthropic-compatible APIs only; **Gemini, Vertex and Bedrock fail without Vercel's hosted gateway** |
| Anthropic signatures / redacted thinking round-trip | yes / yes | yes / **no: dropped (confirmed live: raw SDK got 3 redacted blocks, `ai` kept text only)** |
| Gemini thought signatures; Bedrock signatures | yes; yes | gateway only |
| OpenAI Responses encrypted reasoning with `store:false` | automatic | caller must request it; the default route returns **an empty message with no error** on servers that don't store responses (confirmed again on 0.10.3) |
| Logprobs | OpenAI only, untyped | **none, and never mentioned** |
| Embeddings | 12 providers | **gateway only, even for OpenAI** |
| Rerank | Cohere, Bedrock, Together, Voyage | **gateway only** |
| How reasoning state is carried | `providerOptions` / `providerMetadata`, **untyped dicts** | `provider_metadata` dicts on typed parts |
| Error types | one generic class | 20 typed classes (better than TypeScript) |

Live checks through OpenRouter:
- **TypeScript (`ai@7.1.1`):** tools, streamed tool-call deltas and structured output all passed. OpenRouter's own provider sent the reasoning back on turn 2, with Anthropic signatures and OpenAI's encrypted reasoning. The generic OpenAI-compatible provider sent back plain text only.
- **Python 0.10.3:** gave identical results to 0.10.1 in all 100 harness cells. Anthropic also works without the gateway through OpenRouter's Anthropic-compatible endpoint, and the thinking signature was replayed correctly.

### Why "wait for v1" isn't a plan

1. **There is no v1 plan to wait for.** There is no milestone, GA date or GA criteria in the repo, docs, blog or talks. At EuroPython 2026 (2026-07-17) the maintainers said "Sort of none of this is quite a stable API yet" (`data/V_py_raw_web_notes.txt:88`).
2. **The TypeScript SDK is not the Python SDK's future.** A maintainer called matching the TypeScript SDK "not a goal for this project" (issue #224, 2026-07-20). The Python port shares the TypeScript design's parts, stream events and gateway protocol, but none of its provider code. For OpenAI and Anthropic, the TypeScript code is about 9× larger: 36.9k lines against 3.9k.
3. **Native providers are stalled, and the incentives point the other way.**
   - A community Gemini provider PR (#225) was closed on 2026-08-17 with "on our road-map but I think we'll drive this ourselves". Nothing has landed since.
   - There is no public statement at all on Bedrock, Vertex or logprobs.
   - Since September, work went mostly into agent-harness wrappers (about 6,000 lines) and telemetry (about 4,700 lines). The direct OpenAI and Anthropic adapters changed by about 320 lines.
   - Gemini, Vertex, Bedrock, embeddings and rerank are exactly what the hosted gateway sells.
4. **Even a TypeScript-equivalent v1 would not beat Pydantic AI on what Kiln cares about.**
   - Its reasoning state would still be untyped dicts, where Pydantic AI's `ThinkingPart` is typed today.
   - TypeScript's record suggests a breaking major every 5–9 months after v1.
   - The agent's estimate is that Python reaching Kiln-level coverage is unlikely before late 2027.
5. **A failed bet is cheap to undo.** Kiln is moving its model calls behind its own adapter boundary anyway, so it can adopt `ai` later if it becomes the better option. Waiting means more months on LiteLLM with its supply-chain and Windows problems.

### Re-check triggers (any one is enough)

- A `google`, `vertex` or `bedrock` provider directory in vercel-labs/ai-python, with reasoning round-trip.
- `embed` or `rerank` working without the gateway.
- "logprob" appearing in the source.
- A 1.0 release, or a published roadmap with a compatibility policy.
- Two or more active provider maintainers.

The full 12-point checklist for "v1 beats Pydantic AI for Kiln", with today's status of each, is in `data/V_py_ai_sdk.md` §5. Today: 0 of 12 met, 3 partly met.

## Charts

- `charts/downloads_monthly_log.png`: monthly downloads, log scale.
- `charts/downloads_share_of_openai.png`: downloads ÷ `openai`-SDK downloads. This removes ecosystem-wide swings.
- `charts/github_stars.png`: cumulative stars from GH Archive to Sep 2025, plus today's count.
- `charts/X_downloads_nov2026_ranked.png`: November 2026 downloads for all ten libraries, with year-over-year multiples.
- `charts/X_downloads_share_small_multiples.png`: share of `openai`-SDK downloads per library, each against LiteLLM.
- `charts/X_github_stars_small_multiples.png`: star history for all ten repositories.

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
- **Issue and PR counts:** api.github.com/search/issues. All query URLs are in `data/gh_search_counts.tsv` and `data/X_gh_search_counts.tsv`.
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

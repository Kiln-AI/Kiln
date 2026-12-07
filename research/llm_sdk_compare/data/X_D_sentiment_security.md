# X-D: Community sentiment and security record (extended set)

Scope: six more libraries, each judged **as a provider-translation layer** (one call shape, many LLM providers). Agent, RAG and tooling features are covered only where they affect that judgement.
- LangChain chat models: `langchain-core`, the partner packages (`langchain-openai`, `langchain-anthropic`, `langchain-google-genai`, `langchain-aws`), and `init_chat_model`.
- LlamaIndex LLMs: `llama-index-core` and the `llama-index-llms-*` packages.
- Strands Agents model providers: PyPI `strands-agents`, repo `strands-agents/harness-sdk` (formerly `sdk-python`).
- Instructor: `567-labs/instructor`, `from_provider`.
- Vercel AI SDK for Python: PyPI `ai`, repo `vercel-labs/ai-python`.
- aisuite: `andrewyng/aisuite`.

Window: April 2025 to 7 December 2026, weighted to June to December 2026. Research date: 2026-12-07.
Excluded: gateway-vendor "LiteLLM alternatives" content (Bifrost/Maxim, TrueFoundry, Portkey, Helicone, Kong, Choreo).
For the baseline libraries (LiteLLM, any-llm, Pydantic AI, simonw/llm), see `D_sentiment_security.md`.

Raw material:
- `X_D_raw_hn.json`: HN Algolia quarterly counts, key stories and quoted comments, with IDs.
- `X_D_raw_osv_ghsa.txt`: OSV list pages, the GitHub maintainer advisory pages and GitHub Advisory DB searches.
- `X_D_raw_pypi_provenance.json`: PEP 740 provenance checks for the latest releases, plus dependency pins (mistralai, litellm).
- `X_D_raw_release_workflows.txt`: excerpts of each project's PyPI publish workflow.
- `X_D_raw_github_web_notes.txt`: GitHub issue excerpts, changelogs, README notices, funding and backing facts, Reddit search snippets and yanked releases.

HN quotes link to `https://news.ycombinator.com/item?id=<ID>`.

---

## Summary table

| | LangChain chat models | LlamaIndex LLMs | Strands Agents | Instructor | Vercel AI SDK (Python) | aisuite |
|---|---|---|---|---|---|---|
| **HN volume, 25Q2–26Q4 (comments / stories)** | Very high: about 1,300 / 420 for "langchain" | Moderate: about 150 / 60 | Low: 15 / 17 (phrase "strands agents") | Low: about 11 comments ("instructor pydantic") | **None** | Near zero: 1 comment, 0 stories |
| **Tone** | Mostly negative ("bloated", "unnecessary complexity", hiring-filter jokes). Some praise for LangGraph. | Neutral-to-mixed. The OSS framework is no longer the company's focus. | Little discussion. Mildly positive ("fairly modular"), with some "AWS sales pitch" scepticism. | Positive but niche: "structured outputs only" | No data (launched 2026) | No data. Seen as dormant. |
| **Main translation-layer complaints** | Streaming tool calls lost or empty (Responses API, OpenAI-compatible gateways); reasoning and thinking blocks dropped; usage/cache tokens zeroed; v1/v3 content-block churn | `llms-openai` regressions (`parallel_tool_calls: null` 400s; Responses round-trip data loss); Anthropic thinking and tool-call mismatches; dependency-resolution conflicts | Maintainers decline to fix "provider quirks"; LiteLLM path non-streaming gaps; vLLM `reasoning` ignored | Google/GenAI mode and config passthrough bugs; outdated docs; regressions in point releases | Breaking changes within 0.x; routes through Vercel AI Gateway by default | Streaming and async arrived only in 2026; tool-calling regressions |
| **Maintainer advisories (2025–2026)** | 9 GHSAs, 1 Critical (CVE-2025-68664, LangGrinch). Two are low-severity issues in `ChatOpenAI` token counting; LangGrinch's attack path runs through LLM response fields. | No maintainer GHSAs. About 28 third-party (huntr) advisories, none in `llms-*` since 2024. | 3 GHSAs (Oct 2026), all in session storage and A2A, **not** the model layer. 7 more in the separate `strands-agents-tools` package. | None | None | None |
| **Direct PyPI compromise, 2025–2026** | None | None | None | None | None | None |
| **Lookalike or typosquat packages** | `langchain-core-mcp`, `azure-langchain-example` | none found | `strands-agents-anthropic` | `instructor-mcp` | none found | none found |
| **Indirect exposure to malicious mistralai 2.4.6** | No (`langchain-mistralai` uses httpx) | **Yes**: hard dependency in `llama-index-llms-mistralai` | Yes, through the `[mistral]` extra (current pin; pin at the time not verified) | Yes, through the `[mistral]` extra (same caveat) | No | No (pinned `<2.0.0`) |
| **PyPI Trusted Publishing / PEP 740 attestations (latest 5 releases)** | Trusted Publishing, **attestations explicitly disabled**: 0/5 | API token upload: 0/5 | **Trusted Publishing with attestations: 5/5** | Switched to Trusted Publishing 2026-11-05, but 0/5 attested | Trusted Publishing via `uv publish`: 0/5 attested | Manual upload: 0/5 |
| **Maintenance signal** | Very active (langchain-core 1.9.2; 6 core releases between 2026-11-18 and 12-07) | Slowing (core release every 5–8 weeks, still 0.14.x); company focus moved to LlamaParse | Very active (94 releases since 2025-05; 1.69.0 on 2026-12-03) | Active (1.18.0 on 2026-11-26), but mostly one maintainer | Active beta (17 releases since 2026-05) | **Stale**: last commit 2026-09-18; 80 days quiet |
| **Backing** | LangChain Inc. ($125M Series B at about $1.25B, Oct 2025) | LlamaIndex Inc. ($19M Series A, 2025) | AWS | 567 Labs / community; one lead maintainer, no announced corporate backer | Vercel (former Gel/EdgeDB team) | Andrew Ng's group; effectively one maintainer |
| **Deprecations and breaking changes** | 1.0 (2025-10-22) moved legacy code to `langchain-classic`; `langchain-community` sunset (archived 2026-06-19); 4 yanked releases | `llms-langchain` broken by the community sunset; repeated package renames and removals | Repo rename (`sdk-python` to `harness-sdk`, mid-2026); still 1.x, no breaking major | `from_gemini`/Vertex deprecations, with docs and warnings contradicting each other | 0.6.0 and 0.10.0 breaking; "APIs may change before GA" | 0.1 to 0.2 jump; no deprecation policy |

---

## TL;DR

1. **None of the six had its own PyPI package compromised** in 2025–2026. The supply-chain risk they actually carried came through **optional vendor-SDK dependencies**:
   - `llama-index-llms-mistralai` (hard dependency), and the `[mistral]` extras of `strands-agents` and `instructor`, all admit `mistralai>=2.0.0`. That range includes the malicious 2.4.6 (2026-05-12).
   - LiteLLM integration packages exist for LangChain, LlamaIndex, Strands and Instructor. Strands, Instructor and `langchain-litellm` now exclude the compromised litellm 1.107.0. `llama-index-llms-litellm` (`litellm<2`) does not.
2. **Only Strands publishes PEP 740 attestations** (5 of 5 checked releases, from `strands-agents/harness-sdk`).
   - LangChain and Vercel use Trusted Publishing without attestations; LangChain disables them explicitly.
   - Instructor moved to Trusted Publishing on 2026-11-05, but its next release has no attestation.
   - LlamaIndex (token) and aisuite (manual) use neither.
3. **LangChain** has the most discussion and the worst reputation in this set.
   - The translation layer has a steady stream of open streaming, tool-call and reasoning bugs.
   - It has the only Critical advisory here: LangGrinch, CVE-2025-68664, 9.3. This is serialization injection, and its documented attack vector is LLM response fields. So it touches the chat-model path once you serialize messages.
4. **LlamaIndex** is now a document-parsing company that keeps an OSS framework.
   - Its `llms-openai` package had several 2026 regressions and data-loss bugs on the OpenAI Responses API.
   - It has no maintainer advisories, but about 28 third-party CVEs in readers, vector stores and core utilities. None are in the LLM adapters since 2024.
5. **Strands** is little discussed and AWS-backed. Its security record and publishing hygiene are the best of the six. For a translation layer, its weak point is policy: maintainers say they avoid "fixes for individual provider quirks".
6. **Instructor** is liked as a structured-output layer, not as a general translation layer.
   - `from_provider` had a run of Google/GenAI passthrough bugs.
   - It depends on `openai<4` even when you use other providers.
   - It has no advisories.
7. **The Vercel AI SDK for Python** has no community footprint yet (no HN, no Reddit found) and no advisories. It is in 0.x beta with breaking changes, and it routes through Vercel's gateway by default.
8. **aisuite** has had no commits for 80 days. Its maintainer's work went into a desktop app that has since moved to another repo. It has no advisories and no discussion. Treat it as dormant.

---

## Part 1: Community sentiment

### 1.1 HN volume by quarter

Counts are HN Algolia `nbHits` with `typoTolerance=false`, as of 2026-12-07. 26Q4 is quarter-to-date (to 2026-12-08).
Unlike `D_sentiment_security.md`, these counts were **not** filtered locally by regex, so treat them as upper bounds.

| Query | 25Q2 | 25Q3 | 25Q4 | 26Q1 | 26Q2 | 26Q3 | 26Q4 (QTD) | Total |
|---|---|---|---|---|---|---|---|---|
| `langchain` comments | 167 | 163 | 196 | **289** | 154 | 177 | 152 | 1,298 |
| `langchain` stories | 57 | 58 | 75 | **153** | 42 | 30 | 8 | 423 |
| `llamaindex` comments | 21 | 16 | 33 | 17 | 23 | 22 | 20 | 152 |
| `llamaindex` stories | 15 | 4 | 11 | 15 | 9 | 0 | 8 | 62 |
| `"strands agents"` comments | 0 | 0 | 2 | 4 | 3 | 2 | 4 | 15 |
| `"strands agents"` stories | 5 | 0 | 2 | 1 | 2 | 4 | 3 | 17 |

Other counts, April 2025 onward:
- aisuite: 1 comment ([44665322](https://news.ycombinator.com/item?id=44665322)) and 0 stories.
- Instructor: 11 comments for `instructor pydantic`. `instructor` on its own is swamped by unrelated uses, so I have no reliable volume count.
- Vercel AI SDK for Python: 0 stories and 0 comments.
- Comments that mention both langchain and litellm: 17.

Caveats:
- `langchain` hits include LangGraph, LangSmith and resume or job-list noise. The 26Q1 spike matches the LiteLLM March 2026 compromise threads, where LangChain is brought up in passing.
- `llamaindex` hits in 2026 are mostly resume lists and the company's OCR/parsing launches, not the LLM layer.

### 1.2 LangChain chat models

HN discussion is large and mostly negative. The biggest LangChain thread in the window was about a vulnerability, not a release: [46386009](https://news.ycombinator.com/item?id=46386009), "Critical vulnerability in LangChain – CVE-2025-68664", 131 points, 91 comments, 2025-12-25. The LangChain 1.0 release did not trend; the only "LangChain 1.0" story got 1 point ([45868320](https://news.ycombinator.com/item?id=45868320)).

| Date | Quote | Link |
|---|---|---|
| 2025-08-28 | "These abstractions are nice to not get locked in with one llm provider - but like with langchain - once you use some more niche feature the bugs do shine through. I tried it out with structured output for azure openai" | [45057063](https://news.ycombinator.com/item?id=45057063) |
| 2025-10-06 | "its main value prop as a developer friendly abstraction layer has been very well solved for by the actual model providers themselves, while LangChain itself have become more bloated, clunky" | [45495934](https://news.ycombinator.com/item?id=45495934) |
| 2025-12-26 | "Langchain claimed to be an abstraction on top of LLMs, but in fact, added additional unecessary complexity." | [46397571](https://news.ycombinator.com/item?id=46397571) |
| 2025-12-26 | "I found the general premise of the tools (in particular LangGraph) to be solid." | [46388564](https://news.ycombinator.com/item?id=46388564) |
| 2025-12-26 | "I built an internal CI chat bot with it ... It's deployed and doing what everyone needs it to do." | [46388769](https://news.ycombinator.com/item?id=46388769) |
| 2026-03-24 | "LangChain at least has its own layer for upstream LLM provider calls, which means it isn't affected by this supply chain compromise." (on LiteLLM 1.82.7/8) | [47502652](https://news.ycombinator.com/item?id=47502652) |
| 2026-08-11 | "langchain which has had multiple breaking changes after the knowledge cutoff, making it hard for the LLM to work with" | [49254284](https://news.ycombinator.com/item?id=49254284) |
| 2026-09-12 | "LiteLLM and LangChain are AWFUL pieces of software and should be avoided at ALL costs." | [49672696](https://news.ycombinator.com/item?id=49672696) |

On Reddit (search snippets only; the pages could not be fetched), the 1.0 migration dominates:
- r/LangChain, "Has Langchain v1.0 worked for you?" (about 2025-10): "Immediately, all my code stopped working. The very basic imports stopped working."
- On migrating `langchain.memory`: "It feels insulting."
- Defenders: "Before v1 it is pretty common to have breaking changes ... From v1 on we can now expect" stability.

Translation-layer themes in GitHub issues (details in raw notes F):
- **Streaming tool calls lost or empty**, especially on the OpenAI Responses API and OpenAI-compatible gateways.
  - [#34660](https://github.com/langchain-ai/langchain/issues/34660), open since 2026-01-08: the agent "silently ends without executing the tool". Still present in langchain-openai 1.3.5. A fix PR was withdrawn.
  - Also [#32562](https://github.com/langchain-ai/langchain/issues/32562) (open since 2025-08), [#34767](https://github.com/langchain-ai/langchain/issues/34767) (open, Anthropic tool search), and [#35984](https://github.com/langchain-ai/langchain/pull/35984) (tool calls "silently vanish" when content blocks are merged).
- **Reasoning and thinking blocks dropped or corrupted.**
  - [#38639](https://github.com/langchain-ai/langchain/issues/38639): ChatAnthropic dropped empty thinking blocks, so "every tool-calling conversation" broke on the second call. Fixed 2026-07-28.
  - [#37434](https://github.com/langchain-ai/langchain/pull/37434): Gemini reasoning dropped in v3 streaming.
  - [#41121](https://github.com/langchain-ai/langchain/pull/41121): Responses answer ended up inside a reasoning block. Merged 2026-10-14.
  - [#36288](https://github.com/langchain-ai/langchain/issues/36288): adaptive thinking via `init_chat_model`.
- **Usage accounting**: [#37761](https://github.com/langchain-ai/langchain/issues/37761), open; cache token counts are always 0 in the v3 streaming path.
- **Output-format churn**: v0, then `output_version="v1"` content blocks, then a v3 stream protocol (`langchain-protocol` dependency). Several of the bugs above sit at the seams between these versions.

Praise:
- Breadth of integrations.
- LangGraph.
- "it works" for simple deployments.
- Its own HTTP-level provider layer meant it was not hit by the LiteLLM compromise.

Complaints:
- Unneeded abstraction.
- Churn and breaking changes (1.0, then `langchain-classic`, then the community sunset).
- Bugs in less-used features.
- Funding and hype scepticism ([46387912](https://news.ycombinator.com/item?id=46387912): "$125M at $1.3B post on $12M ARR").

### 1.3 LlamaIndex LLMs

LlamaIndex draws little HN discussion about its LLM layer. The most-upvoted item in the window was [44053759](https://news.ycombinator.com/item?id=44053759), "Python Tooling at Scale: LlamaIndex's Monorepo Overhaul" (38 points, 2025-05-21). The only negative headline was a 2026-04-24 comment on "A 13-month-old LlamaIndex bug re-embeds unchanged content" ([47893069](https://news.ycombinator.com/item?id=47893069)). In 2026 the company's HN presence is OCR/parsing models (OCRia-1, [50198352](https://news.ycombinator.com/item?id=50198352)).

**Strategic signal.** The README now says: "our primary focus has shifted towards LlamaParse ... While we still have the OSS framework available as an open toolkit that you're welcome to use". Jerry Liu, about 2025-12-31: "We are no longer 'a RAG framework'".

Translation-layer themes in GitHub issues (raw notes D and H):
- **Regressions in `llama-index-llms-openai`.**
  - [#20814](https://github.com/run-llama/llama_index/issues/20814): 0.6.19 sent `parallel_tool_calls: null`, so every tool-less call got a 400. The workaround was pinning 0.6.18. Fixed in 2 days.
- **Responses API round-trip data loss.**
  - [#21124](https://github.com/run-llama/llama_index/issues/21124): assistant text dropped when tool calls are present; new model snapshots not recognised as reasoning models because of an exact-name lookup; tool arguments not JSON-serialized.
  - [#23552](https://github.com/run-llama/llama_index/issues/23552), open: `achat` drops reasoning items that `chat` keeps.
- **Truncated tool calls executed.** [#24102](https://github.com/run-llama/llama_index/issues/24102), open, 2026-11-09: partial JSON from a `finish_reason: "length"` stream is repaired and executed; `finish_reason` is not passed through the adapter.
- **Anthropic thinking and tool mismatches.**
  - [#19641](https://github.com/run-llama/llama_index/issues/19641): forced `tool_choice` plus thinking.
  - [#20072](https://github.com/run-llama/llama_index/issues/20072): the maintainer said "anthropic updated the types/structure of their streamed results".
  - [#21408](https://github.com/run-llama/llama_index/issues/21408): no `thinking_delta`.
  - [#21378](https://github.com/run-llama/llama_index/issues/21378): Anthropic-to-OpenAI handoff got a 400 because tool arguments were not serialized.
- **Dependency hell across the many separate integration packages.** [#19917](https://github.com/run-llama/llama_index/issues/19917), [#20004](https://github.com/run-llama/llama_index/issues/20004) ("impossible to update ... without dependency conflicts") and [#21165](https://github.com/run-llama/llama_index/issues/21165).

Praise:
- Wide integration catalogue.
- Fixes usually land quickly (days) when reported.

Complaints:
- Moving target and design churn. A 2024 discussion, [#16779](https://github.com/run-llama/llama_index/discussions/16779), says it is "getting shitty & terrible like langchain" (pre-window, context only).
- The company's focus is elsewhere.
- Integration-package version conflicts.

A third-party AI-generated aggregate of Reddit threads (trustmebro.reviews) claims 55% positive / 34% mixed / 11% negative. It carries low weight.

### 1.4 Strands Agents

Strands draws very little discussion relative to its download count (about 36.5M/month by pypistats, October 2026, likely inflated by AWS tooling and CI). Its launch posts on 2025-05-16 got 10 and 6 points. The biggest story is a hobby project: [48896599](https://news.ycombinator.com/item?id=48896599), BillAI Bass (72 points, 28 comments, 2026-07-13).

| Date | Quote | Link |
|---|---|---|
| ~2025-07 | "At first glance, I thought it'd be AWS-only and super vendor-locked. But turns out it's fairly modular and works with local models too." (Reddit snippet, r/LLMDevs, r/aws, r/LangChain cross-post) | search snippet only |
| 2026-11-10 | "Strands Agents is an AWS product. They're dogfooding their own product in typical AWS fashion." | [50440676](https://news.ycombinator.com/item?id=50440676) |
| 2026-11-10 | "felt complelty different when reading it more like a sales pitch from a consulting company" | [50438043](https://news.ycombinator.com/item?id=50438043) |

Translation-layer themes in GitHub issues (raw notes C):
- **Policy against provider quirks.** In [#215](https://github.com/strands-agents/harness-sdk/issues/215), a maintainer wrote: "As a general policy, we avoid implementing fixes for individual provider quirks since it would be difficult to maintain across all providers." That matters for anyone using OpenAI-compatible endpoints from many vendors.
- **The LiteLLM provider lagged.** No non-streaming support ([#477](https://github.com/strands-agents/harness-sdk/issues/477), fixed 2026). Tool calls broken via LiteLLM to Ollama ([#312](https://github.com/strands-agents/harness-sdk/issues/312)). Structured-output failures ([#402](https://github.com/strands-agents/harness-sdk/issues/402), [#1005](https://github.com/strands-agents/harness-sdk/issues/1005)).
- **Reasoning fields on OpenAI-compatible servers.** [#1056](https://github.com/strands-agents/harness-sdk/issues/1056) was fixed. [#2182](https://github.com/strands-agents/harness-sdk/issues/2182), vLLM `delta.reasoning` ignored, has been open since 2026-04-21.
- **Non-streaming third-party providers.** [#1254](https://github.com/strands-agents/harness-sdk/issues/1254), open.
- **Triage pattern.** Many issues were bulk-closed on 2026-06-19 and bulk-updated on 2026-07-10, when the repo was renamed.

Praise: modular provider classes, Bedrock-first but not Bedrock-only, and fast release cadence.
Complaints: perceived AWS marketing, provider-quirk policy, and gaps in less-used providers.

### 1.5 Instructor

Instructor is discussed as a structured-output tool and compared with Pydantic AI, rarely as a general provider layer.

| Date | Quote | Link |
|---|---|---|
| ~2025-05 | "I tried instructor, but turns out that's just for structured outputs not tool calling really" (Reddit snippet, r/LLMDevs) | search snippet only |
| 2025-09-16 | "for structured output pydantic-ai and instructor are about the same, but pydantic-ai supports a ton of other stuff" | [45256775](https://news.ycombinator.com/item?id=45256775) |
| 2026-03-23 | "Option 3: Use instructor + litellm" | [47491490](https://news.ycombinator.com/item?id=47491490) |

Translation-layer themes in GitHub issues (raw notes E):
- **Google/GenAI passthrough bugs in `from_provider`.**
  - `mode` not passed to `from_genai`, which broke streaming: [#1775](https://github.com/567-labs/instructor/issues/1775), [#1864](https://github.com/567-labs/instructor/issues/1864), [#1883](https://github.com/567-labs/instructor/issues/1883).
  - Config not passed through: [#1953](https://github.com/567-labs/instructor/issues/1953).
  - Gemini thinking parts rejected as "multiple function calls": [#1579](https://github.com/567-labs/instructor/issues/1579).
- **Documentation drift.** [#2289](https://github.com/567-labs/instructor/issues/2289), open since 2026-04-27: "Documentation (at least Google-related) is an outdated mess." It also says that the docs and the deprecation warnings recommend opposite things for Vertex, while noting that "otherwise this library seems to be well maintained".
- **Point-release regressions.**
  - v1.15.1 shipped regression fixes ([#2240](https://github.com/567-labs/instructor/pull/2240)), including Bedrock `cachePoint`, a regression since v1.13.0.
  - 1.15.0 fixed an Anthropic reasoning-tools mode that "never routed correctly".
  - 1.16.1 was never published.
- **Internal rewrite.** Many changelog entries are labelled "v2 core", "v2 streaming", and so on.
- **Dependency weight.** `openai>=2,<4` is a hard dependency even for Anthropic or Gemini users.

Praise: Pydantic-first ergonomics and retries/validation. Users say it seems "well maintained".
Complaints: the scope is narrow (structured output); Google integration is confusing; the docs lag the code.

### 1.6 Vercel AI SDK for Python

**No community data.** I found no HN stories or comments about it since its first PyPI upload (2026-05-14), and no Reddit threads.
- The only HN reference to the `ai` name is about the JavaScript package's downloads ([47491023](https://news.ycombinator.com/item?id=47491023)).
- Repo: 212 stars, 31 forks, 16 open issues.
- PyPI shows about 186k downloads/month. The bare name `ai` probably attracts accidental installs, so treat this as an upper bound.
- Public beta from 0.3.0 (2026-07-15 per the changelog; one news article says July 19).
- Built by the former Gel/EdgeDB team (Yury Selivanov, Elvis Pranskevichus) inside Vercel.

Points relevant to a translation layer (raw notes B):
- **Default routing.** Provider IDs without a `provider:` prefix go through **Vercel AI Gateway**. Direct access needs the `ai[openai]` or `ai[anthropic]` extras, which wrap the official SDKs.
- **Breaking changes within 0.x.** 0.6.0 moved to openai>=3 / httpx2. 0.10.0 (2026-11-18) is labelled "Breaking Changes". Vercel's guide says "APIs may change before general availability."
- Requires Python >=3.12.

### 1.7 aisuite

**Essentially no discussion in the window.** The one HN comment ([44665322](https://news.ycombinator.com/item?id=44665322), 2025-07-23) rebuts the any-llm launch post's claim that aisuite "is not actively maintained". The 2026 story about the maintainers' desktop agent, "Open CoWorker" ([48562975](https://news.ycombinator.com/item?id=48562975)), got 5 points.

Maintenance (raw notes A):
- Releases: 0.1.11 (2025-03-26), then 0.1.12–0.1.14 (Oct–Nov 2025), then 0.2.0 (2026-09-18). Nothing since.
- No commits for 80 days.
- Nearly all 2026 commits are by one maintainer, and most of them were for the OpenCoworker desktop app, which then moved to its own repo (2026-07-25).
- Provider-layer work in 2026 included long-missing basics: streaming (#358), async (#296), a tool-calling regression fix (#266), and Ollama/LM Studio tool calling (#295).

---

## Part 2: Security record

Rows show maintainer advisories plus GitHub Advisory DB and OSV entries. **"In translation layer?"** means: does the bug affect "construct a chat model and call a provider" usage?

### 2.1 LangChain

| ID | Published | Severity | Package / component | In translation layer? |
|---|---|---|---|---|
| [GHSA-c67j-w6g6-q2cm](https://github.com/advisories/GHSA-c67j-w6g6-q2cm) / CVE-2025-68664 "LangGrinch" | 2025-12-23 | **Critical 9.3** | `langchain-core` `dumps`/`loads` serialization | **Partly.** Not on the request path, but the documented attack vector is LLM output (`additional_kwargs`, `response_metadata`) controlled by prompt injection and then serialized. Fixed in 0.3.81 / 1.2.5. |
| [GHSA-6qv9-48xg-fc7f](https://github.com/advisories/GHSA-6qv9-48xg-fc7f) | 2025-11-19 | High 8.3 | `langchain-core` prompt templates | No (templates) |
| [GHSA-2g6r-c272-w58r](https://github.com/advisories/GHSA-2g6r-c272-w58r) | 2026-02-10 | Low 3.7 | `ChatOpenAI.get_num_tokens_from_messages` SSRF via `image_url` | **Yes** (chat-model helper; low impact) |
| [GHSA-qh6h-p6c9-ff54](https://github.com/advisories/GHSA-qh6h-p6c9-ff54) | 2026-03-26 | High 7.5 | `langchain-core` legacy `load_prompt` path traversal | No |
| [GHSA-926x-3r5x-gfhw](https://github.com/advisories/GHSA-926x-3r5x-gfhw) | 2026-04-08 | Moderate 5.3 | `langchain-core` f-string validation | No |
| [GHSA-r7w7-9xr2-qq2r](https://github.com/advisories/GHSA-r7w7-9xr2-qq2r) | 2026-04-16 | Low 3.1 | `langchain-openai` DNS-rebinding bypass of the above SSRF fix | **Yes** (low impact) |
| [GHSA-fv5p-p927-qmxr](https://github.com/advisories/GHSA-fv5p-p927-qmxr) | 2026-04-16 | Moderate | `langchain-text-splitters` SSRF | No |
| [GHSA-pjwx-r37v-7724](https://github.com/advisories/GHSA-pjwx-r37v-7724) | 2026-05-05 | High 8.2 | `langchain-core` `load()` allowlists | Partly (same serialization surface as LangGrinch) |
| [GHSA-gr75-jv2w-4656](https://github.com/advisories/GHSA-gr75-jv2w-4656) | 2026-06-12 | Moderate 5.1 | `langchain` / `langchain-anthropic` file-search middleware | No (middleware, not the chat model) |

Other entries:
- `langchain-community` and `langchain-text-splitters` XXE/DoS entries; `langchain-community` is now archived.
- A LangSmith prompt-pull deserialization issue listed against `langchain` / `langchain-classic` (PYSEC-2026-2555, High 7.1).
- `langchain-nvidia-ai-endpoints` local file disclosure (GHSA-g28h-2cmm-rj9x, High).
- No entries for `langchain-google-genai` or `langchain-aws`.

LangGrinch got wide attention: an HN thread with 131 points, and EPSS 44.1% per one tracker. It was the biggest LangChain security event in the window.

**Supply chain.**
- No LangChain package was compromised.
- Malicious lookalike packages: `langchain-core-mcp` (MAL-2026-5318, 2026-06-06) and `azure-langchain-example` (MAL-2026-17213).
- In the mid-2026 "TrapDoor" campaign, attackers opened PRs adding `.cursorrules`/`CLAUDE.md` files with hidden zero-width Unicode to `langchain-ai/langchain` (and `run-llama/llama_index`). I found no evidence that any were merged.
- LangChain's partner packages call providers through official SDKs (`langchain-openai` requires `openai>=2.45`). `langchain-mistralai` uses httpx, so it was not exposed to mistralai 2.4.6.

**Bottom line for chat-model-only use.** Two low-severity advisories are directly in the chat-model code. The serialization advisories matter if you persist or stream-serialize messages. Upgrade `langchain-core` to at least 1.2.5.

### 2.2 LlamaIndex

The repo publishes **no maintainer advisories**. The GitHub Advisory DB lists about 28 entries for `llama-index*`, nearly all filed by third parties through huntr.

| ID | Published | Severity | Component | In translation layer? |
|---|---|---|---|---|
| GHSA-2rhq-96q8-4vjq | 2025-07-07 | High 7.5 | `llama-index-core` `encode_image` path traversal | Marginal (multimodal helper that LLM adapters can call when building image messages) |
| GHSA-3wxx-q3gv-pvvv, GHSA-m84c-4c34-28gf, ObsidianReader, sitemap XXE, ArxivReader | 2025-07-07 | Moderate–High | readers, JSON parsing, serializer docs | No |
| GHSA-7753-xrfw-ch36 / CVE-2025-5302 | 2025-08-26 | High 8.6 | JSONReader DoS | No |
| GHSA-cr7q-2w66-hjcm, CVE-2025-7707 | 2025-09-27, 2025-10-13 | High 7.3 | insecure temporary files | No |
| GHSA-488g-hw5f-x29p / CVE-2025-6208 | 2026-02-02 | Moderate 5.3 | `llama-index-core` resource consumption | No |
| SQL injection (DuckDB vector store, packs), CLI command injection | 2025-03 to 2025-06 | Critical/High | vector stores, packs, CLI | No |

- The only `llama-index-llms-*` advisory ever is RunGptLLM command injection (GHSA-pw38-xv9x-h8ch, 2024).
- The OSV rows dated 2026-06-29 / 07-07 are PYSEC re-publications of older GHSAs, not new bugs. I did not verify each one individually.

**Supply chain.**
- No LlamaIndex package was compromised.
- **Exposure through dependencies:** `llama-index-llms-mistralai` has a **hard** dependency on `mistralai>=2.0.0`, which includes the malicious 2.4.6. `llama-index-llms-litellm` allows `litellm<2`, which does not exclude the compromised 1.82.7/1.82.8/1.107.0.
- Publishing uses **long-lived API tokens** for core and for every integration package: no Trusted Publishing and no PEP 740 attestations. Core does get a GitHub-side build-provenance attestation, which PyPI cannot verify.
- Targeted by the TrapDoor PR campaign; no evidence of a merge.

### 2.3 Strands Agents

| ID | Published | Severity | Component | In translation layer? |
|---|---|---|---|---|
| [GHSA-3w55-933p-8pv5](https://github.com/strands-agents/harness-sdk/security/advisories/GHSA-3w55-933p-8pv5) | 2026-10-05 | High 7.1 | Session file storage symlink LPE | No |
| [GHSA-763v-5pjm-fx36](https://github.com/strands-agents/harness-sdk/security/advisories/GHSA-763v-5pjm-fx36) | 2026-10-05 | Moderate 5.7 | `FileSessionManager` world-readable | No |
| [GHSA-4v6f-7vjh-6x4m](https://github.com/strands-agents/harness-sdk/security/advisories/GHSA-4v6f-7vjh-6x4m) | 2026-10-22 | High 8.6 | A2A server wrong-session exposure (Python and npm) | No |

- The separate **`strands-agents-tools`** package had 7 GHSAs between July and November 2026: shell and `python_repl` consent bypass via prompt injection, `http_request` credential exfiltration, memory-tool IDOR, Elasticsearch credentials, and environment masking. HN: "AWS Strands Agents Tools Received Four CVEs in 23 Days" ([49457144](https://news.ycombinator.com/item?id=49457144), 2 points). None of these are in the model providers.
- Typosquat: `strands-agents-anthropic` (MAL-2026-904, 2026-02-15); not an official package.
- **Supply chain.**
  - No compromise.
  - **PEP 740 attestations on 5 of 5 latest releases** (1.65.0–1.69.0), published via GitHub OIDC from `strands-agents/harness-sdk`, workflow `release-python.yml`, environment `pypi`.
  - The `[litellm]` extra pins `litellm<1.107.0`, which excludes the October compromise.
  - The `[mistral]` extra allows `mistralai>=2.0.0,<4`, which would admit 2.4.6. Whether the pin was the same in May 2026 was not verified.

### 2.4 Instructor

- **No advisories**: no maintainer GHSAs and 0 hits in the GitHub Advisory DB.
- Lookalike malicious package `instructor-mcp` (MAL-2026-5317, 2026-06-06); not an official 567-labs package.
- **Supply chain.**
  - No compromise.
  - Publishing moved from token to Trusted Publishing on 2026-11-05 (commit "fix(release): verify source provenance and use PyPI trusted publishing"). The 1.18.0 upload (2026-11-26) still has **no PEP 740 attestation**. I could not determine why.
  - The `[litellm]` extra pins `litellm<=1.106.6`, which excludes 1.107.0.
  - The `[mistral]` extra allows `mistralai>=1.5.1,<4`, which includes 2.4.6.
  - `openai` is a hard dependency, so any OpenAI SDK incident would reach every Instructor user.

### 2.5 Vercel AI SDK for Python

- **No advisories.** The repo is young (created 2026-01-16).
- Trusted Publishing via `uv publish --trusted-publishing always`, which does **not** create PEP 740 attestations: 0 of 5 attested.
- Light core dependencies: `httpx2`, `modelsdotdev`, `pydantic`, `typing-extensions`. Provider SDKs are optional extras, and there is no mistralai or litellm dependency.
- The structural consideration is the default routing through Vercel AI Gateway, a hosted intermediary. That is a data-flow and trust decision, not a vulnerability.

### 2.6 aisuite

- **No advisories** in OSV or the GitHub Advisory DB.
- **No automated publishing.** There is no publish workflow, so uploads are manual from a maintainer machine. No attestations.
- The `[mistral]` extra pins `mistralai<2.0.0`, so it was not exposed to 2.4.6.
- The main security risk is dormancy: a slow response if a provider SDK or a dependency needs an urgent bump.

### 2.7 Provenance summary (latest 5 releases, checked 2026-12-07)

| Package | Latest | PyPI publishing method | PEP 740 attestations |
|---|---|---|---|
| `langchain-core` / `langchain` | 1.9.2 / 1.5.2 | Trusted Publishing, `attestations: false` | 0/5 each (partner packages 0/2) |
| `llama-index-core` / `llama-index` | 0.14.26 | API token (`uv publish --token`) | 0/5 (`llms-*` 0/2) |
| `strands-agents` | 1.69.0 | Trusted Publishing | **5/5** |
| `instructor` | 1.18.0 | Trusted Publishing since 2026-11-05 (token before) | 0/5 |
| `ai` | 0.10.3 | Trusted Publishing (`uv publish`) | 0/5 |
| `aisuite` | 0.2.0 | Manual | 0/5 |

Yanked releases since 2025:
- `langchain` 1.2.5 (signature change) and 1.3.5 (Deep Agents regression).
- `langchain-core` 0.3.42 (structured-output tracing).
- `langchain-anthropic` 0.3.2 (`tool_choice` with `parallel_tool_calls`).
- None for the other five libraries.

---

## Part 3: Breaking changes, maintenance and backing

| Library | Breaking-change pain | Maintenance | Backing | Deprecations |
|---|---|---|---|---|
| LangChain | **High.**<br>- 1.0 (2025-10-22) moved legacy chains to `langchain-classic` and promised "no breaking changes until 2.0".<br>- Users still report migration pain.<br>- Output format churn (v0, v1 content blocks, v3 stream protocol).<br>- 4 yanked releases. | Very active. langchain-core has 331 releases. | LangChain Inc., $125M Series B (Oct 2025) | `langchain-community` sunset (2026-05-22) and archived (2026-06-19). `ChatLiteLLM` and other community wrappers moved out. |
| LlamaIndex | **Medium-high.** Integration-package conflicts across 0.12 to 0.14; the community sunset broke `llms-langchain`. | Core release every 5–8 weeks, still 0.x. Adapters are patched quickly. Company focus is on LlamaParse. | LlamaIndex Inc. ($19M Series A; Databricks and KPMG investments) | Older Bedrock and Google packages deprecated (2025-03). The OSS framework is officially secondary. |
| Strands | **Low** so far. Still 1.x and additive. | Very active (94 releases in about 19 months). Bulk issue closures. | AWS (VP Marc Brooker quoted) | Repo renamed `sdk-python` to `harness-sdk` (redirect works). Docs now say "Strands Harness SDK". |
| Instructor | **Medium.** Factory signatures standardised; `from_gemini` and Vertex paths deprecated; v2 internal rewrite; point-release regressions. | Active but concentrated in one maintainer. | 567 Labs and community; no announced corporate backer | `from_gemini` deprecated in favour of `from_genai` / `from_provider`. The docs contradict the warnings. |
| Vercel AI SDK (Py) | **Expected.** 0.x beta with labelled breaking releases (0.6.0, 0.10.0). | Active; 17 releases in about 7 months. | Vercel (Python team led by Yury Selivanov) | None yet |
| aisuite | Low volume, but 0.1 to 0.2 with no policy. | **Stale.** Last commit 2026-09-18. | Andrew Ng's group, about one maintainer | None announced; effectively dormant |

---

## What I could not find or verify

- **Reddit**: no page could be fetched. Reddit content above comes from search-engine snippets only, so I have no comment counts, scores or full threads. The LlamaIndex Reddit sentiment split is a third-party AI aggregate.
- **GitHub reaction counts** on issues could not be read, so I could not rank complaints by thumbs-up.
- **HN counts are unfiltered** Algolia hits. LangChain and LlamaIndex volume includes resume and job-list noise. Instructor has no reliable volume measure. The Vercel AI SDK for Python has zero hits.
- **Historical dependency pins.** I checked only the current releases' `requires_dist`. I did not verify whether the Strands or Instructor `[mistral]` extras, or `llama-index-llms-mistralai`, actually resolved to mistralai 2.4.6 during its 2026-05-12 window. I also did not check which litellm versions the LlamaIndex, Strands and Instructor integrations allowed during the March 2026 compromise.
- **Why Instructor 1.18.0 has no attestation** despite the 2026-11-05 Trusted Publishing switch. Its CHANGELOG also dates 1.18.0 to 2026-09-26, but the PyPI upload is 2026-11-26.
- **LlamaIndex OSV rows dated 2026-06/07**: I assumed they are re-publications of 2024–2025 issues based on their titles, without checking each one.
- **Exact dates.** The Strands repo-rename date (mid-2026, inferred from the 2026-07-10 bulk updates) and the Vercel public-beta date (0.3.0 on 2026-07-15 per the changelog; July 19 per one article) are not confirmed.
- **Instructor's backing.** I found no announced corporate sponsor; the current employer of the lead maintainer was not checked.
- **TrapDoor.** I confirmed that the PRs were opened, but not their final disposition on each repo.
- **Vercel `ai` downloads** (about 186k/month) are probably inflated by the generic package name.

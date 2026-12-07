# D: Community sentiment and security record

Scope: the LiteLLM Python SDK (not the proxy), any-llm (`any-llm-sdk`), Pydantic AI (`pydantic_ai.direct` / `pydantic-ai-slim`), and simonw/llm (secondary).
Window: April 2025 to 7 December 2026, weighted to June to December 2026. Research date: 2026-12-07.
Gateway-vendor "LiteLLM alternatives" content (Bifrost/Maxim, TrueFoundry, Portkey, Helicone, Kong) was excluded.

Raw material:
- `D_raw_hn_mentions.json`: filtered HN comments and stories per library.
- `D_raw_litellm_blog_security_incidents.txt`: about 38 LiteLLM blog posts as text.
- `D_raw_osv_pypi_litellm_pydanticai_llm.json`: OSV PyPI entries.
- `D_raw_github_advisories_issues_reddit.txt`: GHSA list, issue excerpts and Reddit snippets.

HN quotes link to `https://news.ycombinator.com/item?id=<ID>`.

---

## TL;DR

1. **LiteLLM has the biggest mindshare and the worst reputation of the four.**
   - HN mentions are about 20x any-llm's and about 4x Pydantic AI's.
   - The tone in 2026 is dominated by its two PyPI compromises (March and October 2026) and by complaints about code quality and churn ("vibecoded", "tangled mess", "bloat").
   - Praise is real but narrower: "just works across providers", cost tracking, breadth.
   - Many of the harshest complaints are about the **proxy**. The SDK draws its own steady stream of provider-translation bugs, especially reasoning content, tool calling with streaming, and Bedrock/Ollama.
2. **Pydantic AI** is well liked by people who use it ("very responsive to bugs", "code is easy to read"). Complaints are API churn (v1 to v2, the capabilities migration) and some provider gaps. It has a steady trickle of CVEs, but nearly all are in optional features (web UI, UI adapters, URL fetching), not in the model-request layer.
3. **any-llm** gets little discussion: about 31 literal HN mentions in 18 months, mostly in July–November 2025. Sentiment is mildly positive ("just use litellm or any-llm"), with scepticism about its launch claims. It has no advisories and no incidents. Its official-SDK design means it inherits upstream SDK breakages and upstream supply-chain risk.
4. **simonw/llm** is a CLI/library with a loyal user base but low and falling HN volume for this use case. It has two Moderate key-leak advisories (fixed in 0.37.2) and no supply-chain incidents.
5. **Security, SDK-only view.** LiteLLM has about 60 advisories or CVEs in total. All but a handful are proxy-only and do not affect `import litellm; litellm.completion(...)`. **The material SDK-user risk is supply chain.** Malicious wheels were live on PyPI twice in 2026, both times with code that ran at interpreter start via `.pth`. That is a more serious risk than any of the CVEs.

---

## Part 1: Community sentiment

### 1.1 HN volume by quarter

Counts come from the HN Algolia API, filtered locally by regex. Results through 2026-12-07; 26Q4 is quarter-to-date.

| Library | 25Q2 | 25Q3 | 25Q4 | 26Q1 | 26Q2 | 26Q3 | 26Q4 (QTD) | Total |
|---|---|---|---|---|---|---|---|---|
| LiteLLM (comments, stories) | 38, 6 | 58, 9 | 33, 15 | **155, 63** | 103, 25 | 75, 26 | 101, 25 | 732 |
| any-llm, literal (comments, stories) | 0, 0 | 6, 7 | 4, 4 | 2, 2 | 1, 3 | 1, 1 | 0, 0 | 31 |
| Pydantic AI comments | 18 | 31 | 36 | 30 | 17 | 16 | 18 | 166 |
| Pydantic AI stories (Algolia nbHits, phrase) | 6 | 7 | 6 | 12 | 4 | 4 | 2 | ~41 |
| simonw/llm (low-confidence regex) | 43 | 26 | 24 | 11 | 8 | 7 | 4 | 123 |

Caveats:
- The LiteLLM spikes in 26Q1 and 26Q4 are mostly security news:
  - 47501426 "Tell HN: Litellm 1.82.7 and 1.82.8 on PyPI are compromised", 938 points, 2026-03-24
  - 47501729, 739 points
  - 47531967, the FutureSearch minute-by-minute post, 441 points
  - 47596739, Mercor, 151 points
  - 50181114 "Compromised LiteLLM 1.107.0…", 596 points, 2026-10-21
  - 50189802 and 50215317, the follow-ups
  - Another notable story: 49662767 "Litelm: LiteLLM Without the Bloat", 177 points, 2026-09-11.
- "llm" is an ambiguous word, so the simonw/llm counts are noisy and should be read as a trend only.
- A query for "any-llm" also matches the generic phrase "any LLM", so the counts above keep only `any[-_]llm`.
- Algolia's `nbHits` is approximate, so the table uses filtered counts.

### 1.2 LiteLLM

**SDK complaints, mostly about translation correctness.**

| Date | Quote | Link |
|---|---|---|
| 2025-07-22 | "huge mess once you peek under the hood… Ollama structured outputs were completely botched" | [44651850](https://news.ycombinator.com/item?id=44651850) |
| 2025-07-22 | "broke implementation… reasoning was missing from sync and streaming responses" (DeepSeek) | [44652157](https://news.ycombinator.com/item?id=44652157) |
| 2025-11-19 | "tools are not working, but only for Ollama provider and only when streaming is enabled" | [45986167](https://news.ycombinator.com/item?id=45986167) |
| 2026-04-09 | Anthropic via LiteLLM "noticably worse than using Anthropic's API directly" | [47705497](https://news.ycombinator.com/item?id=47705497) |
| 2026-04-21 | "still struggling with reliable multi-turn tool calling" | [47853670](https://news.ycombinator.com/item?id=47853670) |
| 2026-07-22 | "Shit performance, buggy… tangled mess" | [49001644](https://news.ycombinator.com/item?id=49001644) |

GitHub issues corroborate this:
- [#26395](https://github.com/BerriAI/litellm/issues/26395): DeepSeek V4 `reasoning_content` stripped in multi-turn. Opened 2026-04-24, closed 2026-07-25. Root cause was SDK Message serialization.
- [#16810](https://github.com/BerriAI/litellm/issues/16810): auto-bridging to the Responses API broke structured outputs in v1.80.0. Opened 2025-11-19.
- [#13711](https://github.com/BerriAI/litellm/issues/13711): import broke with openai 1.100.0. Opened 2025-08-18.
- [#22667](https://github.com/BerriAI/litellm/issues/22667): 1.82.1 broke OpenRouter model IDs.
- [#50781](https://github.com/BerriAI/litellm/issues/50781): `completion()` with tools required the `mcp` package on a base install in 1.106.0–1.108.3. Opened 2026-11-10, fixed in 1.108.4.
- A Reddit r/OpenWebUI thread (2026-06-17) reports: "Bedrock Converse tool use regression (introduced v1.85.x, still present in v1.89.0) All tool calling broke via the bedrock/converse/ path".

**SDK complaints about weight and dependencies.**
- "5K+ line Python file" ([47506280](https://news.ycombinator.com/item?id=47506280), 2026-03-24).
- The author of litelm: "DSPy was about 250 MB… litellm being bloated" ([47508372](https://news.ycombinator.com/item?id=47508372), 2026-03-24).
- Heavy RAM use at import ([#12685](https://github.com/BerriAI/litellm/issues/12685), 61 comments).
- OpenTelemetry required `litellm[proxy]` ([#13081](https://github.com/BerriAI/litellm/issues/13081)).
- LiteLLM's response is a leaner `litellm-core` package ("65.6 MB smaller install") and a Rust migration announced 2026-06-22.

**Complaints about trust and process, which apply to the SDK and proxy alike.**
- "how AI maximalist and janky their dev practices are" ([49664605](https://news.ycombinator.com/item?id=49664605), 2026-09-11)
- "buggy vibecoded messes" ([50147291](https://news.ycombinator.com/item?id=50147291), 2026-10-19)
- "second significant exploit" ([50187074](https://news.ycombinator.com/item?id=50187074), 2026-10-21)
- Plans to migrate away after the second attack ([50183106](https://news.ycombinator.com/item?id=50183106), 2026-10-21)
- Wanting to block litellm as a *transitive* dependency ([50190123](https://news.ycombinator.com/item?id=50190123), 2026-10-22)
- "MCP gateway, Agent-To-Agent thingy… bolted on" ([50183268](https://news.ycombinator.com/item?id=50183268), 2026-10-21)

**Proxy-only complaints.** These should not be held against the SDK.
- "many bugs… poor code quality… budget limits aren't enforced" ([45986731](https://news.ycombinator.com/item?id=45986731), 2025-11-19)
- "dumpster fire of enterprise features and bugs" ([45986259](https://news.ycombinator.com/item?id=45986259), 2025-11-19)
- "looks like a vibecoded application without a product owner" ([47540217](https://news.ycombinator.com/item?id=47540217), 2026-03-27)
- One user drew the distinction explicitly: "litellm is a great library, but… litellm-proxy… many issues" ([45983594](https://news.ycombinator.com/item?id=45983594), 2025-11-19).

**Praise.**
- "I recommend litellm if you're writing Python code" ([44631927](https://news.ycombinator.com/item?id=44631927), 2025-07-21)
- Switched *from* Pydantic AI *to* LiteLLM: "docs were simple and everything worked as expected" ([45056528](https://news.ycombinator.com/item?id=45056528), 2025-08-28)
- "does a very good job… just a python library" ([46993973](https://news.ycombinator.com/item?id=46993973), 2026-02-12)
- Cost tracking, streaming and caching are its core value ([49663121](https://news.ycombinator.com/item?id=49663121), 2026-09-11)
- "pretty solid for me" ([50157700](https://news.ycombinator.com/item?id=50157700), 2026-10-19)
- "LiteLLM is functionally more mature" than Bifrost ([49000176](https://news.ycombinator.com/item?id=49000176), 2026-07-22)

Note: some pro-Bifrost HN and Reddit comments look like astroturf. One Reddit commenter called a Bifrost post "just advertisement".

**Maintainer posture.**
- They engage on HN: "actively working on improving code quality / reducing bugs" ([50155214](https://news.ycombinator.com/item?id=50155214), 2026-10-19), plus 50189921 and 50191180.
- A "Focus: Stabilize core features" issue ([#24825](https://github.com/BerriAI/litellm/issues/24825), 2026-03-31).
- Stability blog posts on 2026-06-15 and 2026-07-11, and an October townhall claiming "426 Bug Fixes".
- Policy changes:
  - Only the 4 most recent minor lines are supported, effective 2026-06-29. At their release pace that is about one month of support per line.
  - An LTS pilot on 1.108 from 2026-11-02, extended through 2026-12-31.
- Releases are very frequent: versions went from 1.82 in March to 1.112 in December 2026.

### 1.3 any-llm (mozilla-ai)

- **Volume is low.** The Show HN post got 125 points ([44650567](https://news.ycombinator.com/item?id=44650567), 2025-07-22). Later posts: v1.0 ([45811281](https://news.ycombinator.com/item?id=45811281), 2025-11-04) and the gateway ([45903485](https://news.ycombinator.com/item?id=45903485), 63 points, 2025-11-12). Since then there is almost no discussion: 1 to 2 mentions per quarter.
- **Scepticism at launch.**
  - "LiteLLM is quite battle tested… Leveraging official SDKs also does not solve compatibility issues" ([44651811](https://news.ycombinator.com/item?id=44651811)).
  - "fact check your AI-generated blog posts" ([44665322](https://news.ycombinator.com/item?id=44665322)).
  - A maintainer conceded: "Issues tend to be around edge cases like streaming…" ([44652518](https://news.ycombinator.com/item?id=44652518)).
- **Positive mentions.**
  - Proposed as the alternative during the March compromise ([47502528](https://news.ycombinator.com/item?id=47502528), 2026-03-24).
  - "Just use litellm or any-llm" ([47949905](https://news.ycombinator.com/item?id=47949905), 2026-04-29).
  - "Mozilla's any-llm doesn't have to make money" ([45986310](https://news.ycombinator.com/item?id=45986310), 2025-11-19).
- **Translation correctness.**
  - [#646](https://github.com/mozilla-ai/any-llm/issues/646): `tool_choice` mistranslated for Anthropic (2025-12-02, fixed the same day).
  - [#622](https://github.com/mozilla-ai/any-llm/issues/622): wrong usage figures with Anthropic caching.
  - [#806](https://github.com/mozilla-ai/any-llm/issues/806): `ParsedChatCompletion` type lost.
  - [#1018](https://github.com/mozilla-ai/any-llm/issues/1018): a Mistral SDK change broke the provider (2026-04-11). This is the cost of wrapping official SDKs.
  - Release notes keep listing fixes for streaming, reasoning and tools (for example 1.56.1).
- **Naming.**
  - The *gateway* was renamed **Otari** on 2026-04-28 (mozilla-ai/otari; blog 2026-05-29).
  - The SDK (`any-llm-sdk`, `from any_llm import …`) is unchanged and actively released: 1.57.0 on 2026-12-04.
  - The README has a "Coming from LiteLLM?" section.

### 1.4 Pydantic AI

**Praise.**
- "very responsive to bugs… I'd pick Pydantic AI again" ([45057499](https://news.ycombinator.com/item?id=45057499), 2025-08-28)
- "code is easy to read" ([45777996](https://news.ycombinator.com/item?id=45777996), 2025-10-31)
- "Highly recommend" ([45798996](https://news.ycombinator.com/item?id=45798996), 2025-11-03)
- "successfully abstracts the tool call loop" ([46398710](https://news.ycombinator.com/item?id=46398710), 2025-12-27)
- "superb addition" ([48132842](https://news.ycombinator.com/item?id=48132842), 2026-05-14)

**Complaints.**
- Churn:
  - "growing pains as it moved towards 1.0… slightly more complexity than I'd like" (45777996).
  - Reddit r/AI_Agents, around September 2025: "with every update the syntax drifts away from the clean api i came for".
  - The capabilities migration in v1.71+ ([47574932](https://news.ycombinator.com/item?id=47574932), 2026-03-30).
  - A v2 line exists: 2.0.0b3 by June 2026 and 2.53 by October 2026. GA date not verified.
- "lower level APIs are a little painful" ([45056306](https://news.ycombinator.com/item?id=45056306)). Relevant because `pydantic_ai.direct` *is* the low-level API.
- Provider bugs that took a long time to fix: "some models wouldn't stream… took months to resolve… switched to LiteLLM" (45056528).
- A lock-in concern ([45057765](https://news.ycombinator.com/item?id=45057765)). A Pydantic employee replied that the open-source library stays free ([45079768](https://news.ycombinator.com/item?id=45079768)).
- Maintainer framing: most bugs come from provider APIs that are "OpenAI-compatible" but not really ([45057853](https://news.ycombinator.com/item?id=45057853)).
- GitHub issues:
  - [#2476](https://github.com/pydantic/pydantic-ai/issues/2476): an openai package update broke tool calls (2025-08-07).
  - [#1890](https://github.com/pydantic/pydantic-ai/issues/1890): Gemini output regression, fixed the next day.
  - [#2796](https://github.com/pydantic/pydantic-ai/issues/2796): Bedrock thinking not exposed.

### 1.5 simonw/llm

- HN volume is low and falling (see the table above). It is discussed mainly as a CLI, rarely as a backend for app code.
- Issues:
  - [#1608](https://github.com/simonw/llm/issues/1608): fresh installs broke with openai 3.0.0 / httpx2 (2026-08-12, fixed by 2026-08-21).
  - [#1563](https://github.com/simonw/llm/issues/1563): Windows path bug.
  - [#1289](https://github.com/simonw/llm/issues/1289): discussion of using LiteLLM underneath.
- I found no recurring quotable complaint pattern specific to library use.

---

## Part 2: Security record

### 2.1 LiteLLM advisories and CVEs

Totals: OSV has 46 unique entries. The repo has 31 maintainer GHSAs, 14 of them recent and not yet in OSV.

"SDK-only?" asks whether an app that only does `import litellm; litellm.completion(...)` with trusted parameters is affected.

| ID | Date | Severity | Component | Fixed in | SDK-only affected? |
|---|---|---|---|---|---|
| **GHSA-5mg7-485q-xm76 / MAL-2026-2144 / PYSEC-2026-2** | 2026-03-24 | Critical | Package (malicious release) | 1.82.6 / 1.83.0 clean | **YES**: 1.82.7, 1.82.8 |
| **MAL-2026-2144 / PYSEC-2026-2 (1.107.0)** | 2026-10-21 | Critical | Package (malicious release) | removed; next clean release (number not verified) | **YES**: 1.107.0 |
| CVE-2024-2952 | 2024 | High | SSTI in `hf_chat_template` | 1.34.42 | Marginal: only if an untrusted template is used |
| CVE-2024-4264 | 2024 | Critical | `eval` in `get_secret`, exploited via `/config/update` | after 1.28.11 | Marginal: SDK function, proxy exploit path |
| CVE-2024-9606 | 2024 | Moderate | API key masking in `litellm_logging` | 1.44.12 | **Partly**: keys could appear in SDK logs |
| CVE-2024-4888, -4890, -5225, -5710, -5751, -6587 (SSRF via api_base), -6825, -8984, -10188; CVE-2025-0330, -0628 | 2024–25 | Mixed, up to Critical | Proxy | 1.35.36–1.61.15 | No |
| CVE-2026-35030 / GHSA-jjhc-v7c2-5hh6 | 2026-04 | Critical | Proxy, OIDC cache | 1.83.0 | No |
| CVE-2026-35029 / GHSA-53mr-6c8q-9789; GHSA-69x8-hrgq-fjj8 | 2026-04 | High | Proxy | 1.83.0 | No |
| **CVE-2026-42208 / GHSA-r75f-5x8p-qvmc** | 2026 | Critical | Proxy, unauthenticated SQLi (introduced 1.81.16). **In CISA KEV (exploited in the wild)** | 1.83.7 | No |
| CVE-2026-42203 / GHSA-xqmj-j6mv-4862; CVE-2026-42271 / GHSA-v4p8-mg3p-g94g (MCP stdio) | 2026 | High | Proxy | 1.83.7 | No |
| CVE-2026-37004 / GHSA-6wvf | 2026 | Critical | Proxy, SSTI | 1.83.7 | No |
| CVE-2026-40217 / GHSA-wxxx-gvqv-xp7p; CVE-2026-47102 / GHSA-wpfp | 2026 | Mixed | Proxy | 1.83.10 | No |
| CVE-2026-59823 / GHSA-hx8v; CVE-2026-47101 / GHSA-qrc4 | 2026 | Mixed | Proxy | 1.83.9; 1.83.14 | No |
| CVE-2026-49468 / GHSA-4xpc-pv4p-pm3w | 2026 | Critical | Proxy, Host header | 1.84.0 | No |
| CVE-2026-59819..59822 (GHSA-4g5m, -5jmr, -72m8, -7488) | 2026 | High | Proxy, MCP OAuth | 1.84.0 | No |
| GHSA-xpf6 | 2026 | Moderate | Proxy | 1.84.0 | No |
| **GHSA-34v7-jqrg-944p** | 2026 | Moderate | Callback injection via request kwargs; "The SDK added each named callback to the worker's global callback lists" | 1.84.4 | Only if the app forwards untrusted kwargs |
| GHSA-mpqq | 2026 | Low | Proxy | 1.84.4 / 1.85.3 / 1.86.3 | No |
| CVE-2026-145674 / GHSA-hhww | 2026 | — | Proxy | 1.85.0 | No |
| CVE-2026-84377 / GHSA-3cv6-jpf6-8222 | 2026 | High | Proxy, SSRF and credential exfiltration via request-body routing params | 1.88.6 (and backports) | Only if the app forwards untrusted `api_base` and similar |
| GHSA-28j3 | 2026 | Moderate | Proxy | 1.89.0 | No |
| CVE-2026-145673 / GHSA-g5ff | 2026 | — | Proxy | 1.95.0 | No |
| CVE-2026-114612 / GHSA-7hp6 | 2026 | Critical/High | Proxy | 1.100.4 (and backports) | No |
| GHSA-m8fp-3f3g-j5p7 | 2026 | High | Proxy, client api_base poisons the deployment | 1.103.0 | No |
| GHSA-p377 | 2026 | Moderate | Proxy | 1.104.0 | No |
| GHSA-w4c7-34wj-hqm8 | 2026-10-27 | Critical | Proxy Enterprise, unauthenticated file read | 1.103.10 / 1.104.8 / 1.105.6 / 1.106.5 | No |
| GHSA-2364, GHSA-fjxr, GHSA-wpm4 | 2026 | Moderate | Proxy | 1.108.0 | No |
| **GHSA-2rwg-2wh4-7c4f** | 2026-11-12 | High | Azure Entra parameters; root cause is SDK secret-reference resolution | 1.106.9 / 1.108.6 / 1.109.1 | Only if the app forwards untrusted kwargs |
| GHSA-4xm2 | 2026-11-20 | Moderate | Proxy | (see advisory) | No |
| GHSA-w5h5 | 2026 | High | Proxy | 1.111.0 | No |
| GHSA-mr5r-2ffj-28wp | 2026-12-05 | High | Proxy, Gemini agents SSRF | 1.108.25 / 1.112.2 | No |
| CVE-2026-12770..12799 (VulDB-style batch) | 2026 | Low/Moderate | Mostly proxy; many say "no fix" | — | Not verified one by one; none looked SDK-path |

Bottom line for SDK-only use:
- **The two malicious releases are the only confirmed direct hits.**
- Three more items need a design that passes untrusted user input into `litellm.completion(**kwargs)`: GHSA-34v7, GHSA-2rwg and CVE-2026-84377. Treat `api_base`, callbacks and `os.environ/` secret references in kwargs as dangerous.
- CVE-2024-9606 could leak keys into logs on old versions.
- The Mistral PyPI compromise (mistralai 2.4.6, 2026-05-12) did **not** affect LiteLLM, because LiteLLM calls providers over raw httpx rather than through vendor SDKs.

### 2.2 March 2026 PyPI compromise (litellm 1.82.7 and 1.82.8)

**How it happened.**
- LiteLLM's CircleCI security-scan job ran an unpinned Trivy, which had been compromised by TeamPCP.
- That job read static PyPI, GHCR and Docker credentials from environment variables.
- The attacker uploaded directly to PyPI. There was no matching GitHub tag or release.
- The owner's GitHub account was also abused: issue [#24512](https://github.com/BerriAI/litellm/issues/24512) was closed "not planned" and flooded by bots.

**What was published.**
- **1.82.7**: published 2026-03-24 at 10:39 UTC. The payload sat in `proxy_server.py`, so it ran when the proxy module was imported.
- **1.82.8**: published about 10:52 UTC. It added `litellm_init.pth`, which runs at **every Python interpreter start** even if `litellm` is never imported. This version hit SDK users.

**Payload.**
- Harvested environment variables, SSH keys, AWS/GCP/Azure credentials including IMDS, Kubernetes and Docker configs, database credentials, shell history and crypto wallets.
- Encrypted the haul with AES-256 plus RSA-4096 and POSTed `tpcp.tar.gz` to `models.litellm.cloud` (also `checkmarx.zone`).
- On Kubernetes it created privileged alpine `node-setup-*` pods in `kube-system`.
- Persistence: `~/.config/sysmon/sysmon.py` plus a systemd unit.

**How long it was live.** PyPI quarantined the project after about 40 minutes. The files were deleted by about 16:00 UTC.

**Detection.**
- Callum McMahon at FutureSearch found it. litellm came in as a transitive dependency of an MCP plugin in Cursor. A bug in the malware made the `.pth` fork-bomb and crash his machine.
- Write-up: <https://futuresearch.ai/blog/litellm-pypi-supply-chain-attack/>
- Issue #24512 was opened by isfinne.
- Users of the proxy Docker image were not affected, because it pins requirements.

**Impact.** Mercor confirmed it was hit (TechCrunch, 2026-03-31, "one of thousands of companies").

**Remediation.**
- Rotated credentials. Mandiant did forensics and Veria Labs did an audit.
- Deleted about 6,000 branches, pinned GitHub Actions and added zizmor.
- Paused releases. A clean **v1.83.0** shipped 2026-03-30 through a new "CI/CD v2" pipeline:
  - isolated stages, with validation and release in separate repos
  - PyPI Trusted Publishing
  - immutable Docker tags
  - cosign signing from v1.83.0-nightly
- Planned: SLSA provenance and OpenSSF Scorecard/Allstar.
- Launched a bug bounty on 2026-04-03.
- Switched compliance vendor from Delve to Vanta.

Sources: docs.litellm.ai/blog/security-update-march-2026, /security-townhall-updates (2026-03-27) and /ci-cd-v2-improvements (2026-03-30).

### 2.3 October 2026 compromise (litellm 1.107.0), the second incident

**What was published and when.**
- All 7 wheels of **1.107.0** were uploaded 2026-10-21 between 11:39:51 and 11:40:13 UTC. They were removed around 13:23 UTC, about **1h43m live** (LiteLLM says "approximately 2 hours").
- Docker tags `v1.107.0`, `latest`, `main-latest` and `main-stable` were compromised between 11:46 and 14:20 UTC.

**Payload.**
- `cook.pth` runs `cook.py`, a credential stealer that also takes browser passwords and the proxy database, and sends them to `www.litellm.dev`.
- `sitecustomize.py` installs an hourly remote-code-loader daemon.
- It was injected through a `data = "cook"` line in the maturin build config.
- **The artifacts were validly signed and carried Trusted Publishing provenance.** The March hardening did not stop this attack, because the attacker went through the real pipeline.

**Root cause.**
1. On 2026-05-27, an admin key for LiteLLM's internal Agent Platform was committed to the public `LiteLLM-Labs/lite-harness` repo and never revoked.
2. On 2026-10-10 the attacker used it to obtain an org owner's GitHub CLI OAuth token, then used throwaway CI workflows to exfiltrate two more maintainers' tokens.
3. On 2026-10-21 the attacker:
   - force-pushed past branch protection to the private release repo
   - pointed the build at a lookalike repo, `Berri-AI/litellm`
   - approved the release gate with a second token (the gate had been relaxed that week)
   - deleted the run logs with a third token.

**Detection.** Lidor Machluf (Upwind) filed [#47826](https://github.com/BerriAI/litellm/issues/47826) at about 12:06 UTC, roughly 20–26 minutes after upload. Socket and Trail of Bits helped.

**Remediation.**
- Published 2026-10-30 at /security-changes-after-oct-21-2026: a 25-item commitments table.
- Items include:
  - dedicated owner accounts and a device-locked release approver
  - Splunk alerting and secret scanning
  - HackerOne
  - a private registry for embargoed fixes
  - Okta phishing-resistant MFA
  - keyless cosign from v1.111.0-dev.3 (2026-11-15)
- A post-publish verifier is planned for 2026-12-31. A Chainguard item is delayed.

Sources:
- /security-incident-oct-21-2026 and /security-incident-oct-21-2026-attack-chain
- <https://safedep.io/litellm-pypi-compromise-credential-stealer-backdoor/>

**Implication for SDK users.** Two credential-stealing releases in 7 months, both run at interpreter start via `.pth`. Pin exact versions with hashes in a lockfile, delay upgrades by some days rather than taking new releases immediately, and verify cosign signatures. Signatures alone would *not* have caught the October release.

### 2.4 Pydantic AI

- OSV has 14 unique CVEs. The repo shows about 37 maintainer advisories, February to November 2026.
- Main CVEs:
  - **CVE-2026-25580**: SSRF in URL download (`FileUrl`/`ImageUrl` fetch), High, fixed 1.56.0. Bypasses were fixed later:
    - CVE-2026-46678, fixed 1.99.0
    - CVE-2026-48782, fixed 1.102.0
    - CVE-2026-107289, fixed 1.107.6 and 2.44.0
  - CVE-2026-25640: XSS in the web UI.
  - An October 2026 batch, CVE-2026-107286..107295.
- **Component split.** Nearly all are in optional features: the web UI / `clai web`, the AG-UI and Vercel UI adapters, `web_fetch`, `PlaywrightBrowser`, the harness, and OTel redaction. Items that matter for the model layer:
  - The `FileUrl` download SSRF, which applies only when message history or URLs come from untrusted users.
  - GHSA-7494 (schema expansion).
  - GHSA-jp94 (`extra_headers` recorded in traces, which can leak secrets into OTel).
  - GHSA-6fqq (concurrency slots).
- **Supply chain.** No compromise of pydantic-ai itself was found. Indirect exposure exists, though:
  - The default `pydantic-ai` package pulled `pydantic-ai-slim[mistral]` → `mistralai>=2.0.0`. When malicious `mistralai==2.4.6` appeared (2026-05-12, about 00:05 UTC; Linux import-time dropper; GHSA-wx9m-wx4f-4cmg) and PyPI then quarantined the project, `pydantic-ai` installs broke.
  - Issue [#5382](https://github.com/pydantic/pydantic-ai/issues/5382) was opened 03:21 UTC. Maintainers shipped 1.94.0 without mistralai by 07:28 UTC, then re-added it with 2.4.6 excluded (PR #5393, 22:14 UTC).
  - Anyone who resolved `pydantic-ai` (not `-slim`) in the roughly 0–5 hour window before quarantine could have pulled 2.4.6. That window is not precisely verified.
  - Using `pydantic-ai-slim[openai,anthropic]` avoids this exposure.

### 2.5 any-llm

- No GHSAs or CVEs. No OSV entries for `any-llm-sdk`. The repo advisories page is empty. No incident found.
- 1.55.1 (2026-11-30) silently fixed "do not send provider api keys to a redirect target", a key-leak class bug, with no advisory. This suggests the clean record partly reflects a lack of advisory process and less scrutiny, not only absence of bugs.
- **Structural risk.** any-llm depends on official provider SDKs through extras, so it inherits their supply-chain incidents. The `[mistral]` extra was exposed to mistralai 2.4.6 in the same way. I did not verify any-llm's version pin for mistralai at that time, and I found no any-llm issue about it.

### 2.6 simonw/llm

- GHSA-v9h7-jj4g-f862 (affects ≥0.6) and GHSA-r639-rr7r-x72w (affects ≥0.32a2): both Moderate, both published 2026-11-11 by simonw, both fixed in **0.37.2**. In each, the OpenAI key was sent to a custom `api_base`.
- CVE-2026-31236 / GHSA-g76p-4vg5-f4qh: rated "Critical", code injection via `--functions`, ≤0.27.1, no fix listed. This is a third-party CVE for what is effectively by-design behaviour (it runs user-supplied Python). There is no maintainer advisory.
- No supply-chain incident found.

### 2.7 LiteLLM Windows build/install bug (open about a month, around November 2026)

**Best match: [BerriAI/litellm#50748](https://github.com/BerriAI/litellm/issues/50748).**
- Title: "Bundled tiktoken rank files have CRLF line endings in the 1.102.0 win_amd64 wheel…"
- Opened 2026-11-09 by tomcroll. **Still open as of 2026-12-07** (28 days).
- No maintainer comment seen; 0 comments in the listing.
- Community fix PR #50779 (matheussilvano, opened 2026-11-10) is also open and unmerged.

**It duplicates an older issue, [#41855](https://github.com/BerriAI/litellm/issues/41855).**
- Opened 2026-09-18 by MHammett. **Still open, about 80 days.**
- Fix PR #41869 has been open since 2026-09-18.
- 2026-10-31: reported as still present in 1.102.2.
- 2026-11-08: a user pinged `yassin-berriai` asking for review. No response seen.

**Effect.** On Windows, tiktoken's hash check rejects the bundled encodings, so it re-downloads them at import or first token count. That fails on offline machines and behind TLS-inspecting proxies.

**Related.**
- [#49827](https://github.com/BerriAI/litellm/issues/49827): `FileNotFoundError` in `default_encoding.py` on Windows. Opened 2026-11-03, open.
- PR #52951, merged 2026-11-19: `main` had failed to build on Windows since PR #52314, which blocked nightly publishing.
- [#31261](https://github.com/BerriAI/litellm/issues/31261): 1.92.0 (July 2026) shipped manylinux-only wheels, which broke Windows/macOS installs until 1.94.1.

**Reaction counts:** I could not verify them. GitHub pages were only readable through text extractors, which do not expose reactions.

---

## What I could not find or verify

- GitHub reaction counts for any issue, including #50748 and #41855. The maintainer response on #50748 was "none seen". A response in a linked PR or Discord cannot be ruled out.
- Reddit: full threads were not fetchable. Quotes come from search snippets only, and Reddit volume was not counted.
- The exact severity, date and fixed version of a few GHSAs, recorded by prefix only (GHSA-4xm2 fixed version; GHSA-hhww and GHSA-g5ff severity). See the GitHub advisories page.
- The CVE-2026-12770..12799 VulDB batch was not checked one by one for SDK relevance.
- Whether any-llm's `[mistral]` extra could resolve to mistralai 2.4.6.
- The exact window during which the default `pydantic-ai` install could have pulled mistralai 2.4.6.
- Pydantic AI v2 GA date.
- The simonw/llm HN counts are low-confidence because "llm" is an ambiguous word.

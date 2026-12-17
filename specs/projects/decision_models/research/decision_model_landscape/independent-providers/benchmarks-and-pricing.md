# Independent providers: benchmarks, latency, price

Two public leaderboards are used to compare decision models. Neither is run by Kiln; numbers here come from
mirrors, so check the originals before quoting them in a spec.

## Artificial Analysis Decision Index v2.1

Run by Artificial Analysis on hosted APIs. v2.1 released 2026-11-11: AA-Paperclip document decisions 30%,
EvalSafe-O*NET-AA, AA-Omniscience-Decision v1.1, HLE-MultiChoice v1.1 and AA-Symmetry v1.1 15% each, When2Call 10%.
Snapshot of 2026-12-14 as mirrored by [BenchLM](https://benchlm.ai/benchmarks/artificial-analysis-decision-index)
(retrieved 2026-12-14). Primary model pages exist, for example
[artificialanalysis.ai/decision-models/solon-1-0](https://artificialanalysis.ai/decision-models/solon-1-0).

| # | Model | Maker | Index | $ / 1M tasks | Time / task |
|---|---|---|---|---|---|
| 1 | GLiDE v1.3 | Fastino | 79.1 | 142 | 351 ms |
| 2 | SubQ Snap 1.3 | Subquadratic | 76.9 | 137 | 138 ms |
| 3 | d1.3-ultra | Liquid AI | 76.4 | 133 | 191 ms |
| 4 | Bison 31B | Base Labs | 75.9 | 345 | 154 ms |
| 5 | Drex Max v1.2 | Nace.AI | 75.1 | 137 | 360 ms |
| 7 | Solon 1.0 | Sciforium | 74.4 | 74 | 254 ms |
| 11 | mammoth-1 | Baseten | 71.4 | 264 | 106 ms |
| 13 | Perplexity Decider v1.3 27B | Perplexity | 70.4 | 68 | 289 ms |
| 17 | Microsoft-Decision-1.1 | Microsoft | 67.8 | 140 | 123 ms |
| 19 | elephant-1 | Baseten | 66.4 | 92 | 79 ms |
| 20 | Jev 1.14 | TypeSafe | 66.2 | 156 | 92 ms |
| 21 | Gemini Decision 1 | Google | 66.0 | 345 | 211 ms |
| 23 | Mercury Decide | Inception | 62.1 | 70 | 245 ms |
| 25 | Celeris-1.1 Decision | Celeris | 62.0 | 14 | 61 ms |
| 28 | Clef | Cloudflare | 60.3 | 863 | 354 ms |
| 29 | GPT-6 Luna (Decisions) | OpenAI | 60.2 | 339 | 206 ms |
| 31 | Clef-Omni | Cloudflare | 57.8 | 529 | 192 ms |

(Subset of 31 rows; full table in the BenchLM mirror.) Not yet on this snapshot: Jev 1.16 (released 2026-12-16),
Clef 2 (2026-12-11), Drex Max v2 (2026-12-11), Sarvam Prism, Upstage Solar Decide.

Reading (inference): the original, Jev, is mid-table; several startups that copied its API now lead on quality. The
big-lab entries (GPT-6 Luna, Gemini Decision 1, Microsoft) are not ahead. Latency per task is 60–360 ms across the
board, far under typical LLM-judge latency.

## Jev Decision Index (community, Hugging Face)

Maintained by multimodalart and contributors; evaluation kit `apolinario/decision-index`. Version 0.4.1: full score
= 0.6 × same-skills (private) + 0.4 × new-domains (private), "equated on 21 stock base models"; 384 entries, mostly
community open-weight fine-tunes ([dataset card](https://huggingface.co/datasets/multimodalart/decision-index-leaderboard)).
Jev 1.14 sits at rank 96 (60.24) there, behind many Gemma-4-31B and Qwen3.8-27B fine-tunes. Earlier version 0.2.1
results appear on Cloudflare's [Clef leaderboard](https://clef-evals.workers-ai-mle.workers.dev) (built 2026-10-01,
self-reported for Clef), which also reports ECE calibration: Jev 0.074.

The community board shows that the System One recipe (a base LLM plus a scoring head or option-logit readout) is easy
to reproduce on open models. Many entries ship a `/v1/systemone` server.

## List prices (per 1M input tokens, output free)

| Price | Models |
|---|---|
| $0.004 | Celeris-1.1 Decision |
| $0.01 | pplx-decider-flash, Baseten joey-1 |
| $0.02 | pplx-decider (27B), Liquid d1.3 / d1.2, Mercury Decide (promo), Jev 1.16 (promo to 2026-12-31) |
| ~$0.021 | Solon 1.0 (per AA) |
| $0.035 | Baseten elephant-1 |
| $0.038 | Clef-flash |
| $0.04 | Fastino GLiDE, SubQ Snap 1.3 text, Drex Max, Mercury Decide (list) |
| $0.042 | Jev (all versions, standard), Liquid d1.3-ultra / d1.2-ultra |
| ₹4 | Sarvam Prism |
| $0.10 | Baseten bison-1, mammoth-1; GPT-6 Luna Decisions (major lab, for reference) |
| $0.15 | Clef-omni |
| $0.24 | Clef, Clef 2 |

Images are billed as input tokens at the text rate everywhere except SubQ (2× text).

## Model lifecycle

The market is weeks old and versions move fast: Liquid deprecated d1, d1.1 and d1-ultra within two months; SubQ
retired 1.1 and 1.2 inside eight weeks and silently routes old IDs to 1.3; Nace routes retired IDs to successors
and reports the successor in `model`. TypeSafe's Jev 1.16 (24-month LTS) is the only long-term-support commitment
found. Every provider warns that probabilities shift between versions and thresholds must be re-tuned.

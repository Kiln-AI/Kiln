# LiteLLM Support for Decision Models

## Summary

- **LiteLLM now supports decision models natively in the Python SDK and the proxy.** This replaces the finding in Kiln's earlier Jev research (`specs/projects/jev_provider/research/jev_api/summary.md`) that "LiteLLM supports Jev only as a proxy pass-through route ... not in the Python SDK". That was true before **v1.104.2 (released 2026-10-08)** ([release notes](https://docs.litellm.ai/release_notes/v1.104.2/v1-104-2)).
- **Two SDK functions, one per wire dialect, on a shared internal format:**
  - `litellm.decisions` / `litellm.adecisions` take OpenAI's Decisions shape (`input` plus a `questions` list).
  - `litellm.systemone` / `litellm.asystemone` take the System One shape (`state` plus a `questions` map).
  - "Both work with every supported provider, so you pick the function by the request shape you write, not by the provider you call" ([docs](https://docs.litellm.ai/docs/decisions)).
- **Proxy routes:** `POST /v1/decisions` (OpenAI format) and `POST /v1/systemone` (System One format), with keys, budgets, spend tracking, load balancing and fallbacks. There is no streaming.
- **Not a chat-completions extension here either.** "AWS Bedrock is not a Decisions provider, so `bedrock/` deployments ... of GPT-6 Luna answer chat requests but return `Unknown Decisions provider` on `/v1/decisions`" ([docs](https://docs.litellm.ai/docs/decisions)).

## Verified in Kiln's own environment

Kiln pins `litellm>=1.105.7,<1.106` (`libs/core/pyproject.toml`, `uv.lock` resolves to 1.105.7). I inspected the installed package on 2026-12-16.

The installed package has `litellm/decisions/`, `litellm/systemone/`, `litellm/types/decisions.py`, `litellm/llms/base_llm/decisions/transformation.py`, and per-provider `decisions/transformation.py` modules.

`litellm.decisions.call.supported_decisions_providers()` returns:

  ```
  ('openai', 'openrouter', 'azure_ai', 'perplexity', 'typesafe', 'strands_decider', 'cloudflare', 'hosted_vllm')
  ```

  - **No `gemini`** in 1.105.7. Gemini Decision 1/2 needs `v1.111.0-rc.1`, or `v1.108.16` on the 1.108.x LTS line ([docs availability table](https://docs.litellm.ai/docs/decisions); [PR #51220](https://github.com/BerriAI/litellm/pull/51220), merged 2026-11-12).
  - **No `azure`** (Azure OpenAI `gpt-6-luna`) in this list. `azure_ai` covers Microsoft Foundry's Microsoft-Decision-1 only. The current docs say GPT-6 Luna "serves decisions on `openai/gpt-6-luna` and on Azure OpenAI as `azure/gpt-6-luna`". *Inference:* `azure/` was added after 1.105.7. I did not pin down the exact version.
  - **No `fireworks_ai`, `databricks`, `nace` or `gemini`**. Fireworks, Databricks and Laya/Bespoke arrive in `v1.107.0-rc.1`, and Nace in `v1.109.0-rc.1` ([docs](https://docs.litellm.ai/docs/decisions)).
- The `openrouter` provider posts to `path = "/alpha/decisions"` (`llms/openrouter/decisions/transformation.py`), the alpha route, not `/api/v1/decisions`.
- `MAX_DECISION_QUESTIONS: Final = 128` in `types/decisions.py`. LiteLLM rejects more than 128 questions before calling upstream, which is lower than OpenAI's 400 and Google's 1,000.
- The SDK signature `decisions(model, input=None, questions=None, safety_identifier=None, api_key=None, api_base=None, timeout=None, custom_llm_provider=None, extra_headers=None, **kwargs) -> OpenAIDecisionResponse | DecisionsResponse` accepts OpenAI-format or System One questions.

## Translation model

PR #45214 describes the architecture ([PR #45214](https://github.com/BerriAI/litellm/pull/45214), merged 2026-10-08):

- "Both routes now convert to one shared decisions format inside the proxy."
- "Each provider translates that shared format to and from its own wire format."
- "System One choice or score questions without `instructions` get a short default one for OpenAI, and single-option questions get a clear 400 before any upstream call."
- "`/v1/systemone` responses only carry answers for the questions the caller asked; extra answer keys a provider returns are dropped."

The current docs add: "OpenAI receives OpenAI-format bodies, Gemini receives its native Decisions format and the other providers receive System One bodies ... Text parts of an OpenAI `input` are joined into the System One `state`, and System One questions are named by their keys when they go to OpenAI" ([docs](https://docs.litellm.ai/docs/decisions)).

In the installed code this shows up as `DecisionsIR*` types and functions such as `openai_request_to_ir`, `ir_to_openai_request`, and `openai_response_to_ir` (`llms/openai/decisions/transformation.py`).

*Inference for Kiln:* LiteLLM has already built the canonical-intermediate-format-with-adapters design that Kiln would otherwise have to write. LiteLLM's IR is internal, though, and its types are LiteLLM's.

## Feature support matrix (current docs, not Kiln's pinned version)

From the [docs](https://docs.litellm.ai/docs/decisions):

- **Image input:** OpenAI, Gemini, Cloudflare Clef, Nace and TypeSafe. TypeSafe needs the `TypeSafe-Danger-Zone-Images: true` header.
- **JSON input:** OpenAI only.
- **Audio/video:** Gemini and Clef-omni only.
- **Box questions:** TypeSafe only. Gemini returns 400.
- **Cost tracking:** yes, via the `x-litellm-response-cost` header. OpenRouter cost comes from `usage.cost`.
- **Other LiteLLM features built on decision models:** a `decision_model` guardrail, Auto Router with a decision-model classifier ([v1.105.0 notes](https://docs.litellm.ai/release_notes/v1.105.0/v1-105-0)), and "Lens judges" benchmarks. These are use-case material for the "Use cases" subtopic. The installed package also contains `router_strategy/complexity_router/jev_classifier.py`.
- **TypeSafe pass-through removed:** "The TypeSafe pass through is stripped in `v1.113.0`. Once you've upgraded to that version or later `/typesafe/...` will return a 404" ([docs](https://docs.litellm.ai/docs/decisions)).

## Provider list (current docs)

OpenAI (`openai/gpt-6-luna`), Gemini (`gemini/gemini-decision-2`), TypeSafe (`typesafe/jev-latest`), OpenRouter (`openrouter/typesafe/jev-1.14`), Fireworks AI (private preview), Perplexity, Cloudflare Clef, Databricks (OpenJev and `ai_decide`), Microsoft Foundry (`azure_ai/` with `base_model: azure_ai/Microsoft-Decision-1`), Nace Drex, and self-hosted Strands Decider, vLLM, Laya, Bespoke Nimble and `litellm_proxy/` ([docs](https://docs.litellm.ai/docs/decisions)).

## Timeline

| Date | Event | Source |
|---|---|---|
| 2026-10-03 | PR #44236 merges a unified decisions endpoint for "Jev-compatible providers" (Perplexity, TypeSafe, OpenRouter, Cloudflare, Strands) on the Jev schema | [PR #44236](https://github.com/BerriAI/litellm/pull/44236) |
| 2026-10-08 | PR #45214 adds OpenAI and the shared internal format; v1.104.2 released | [PR #45214](https://github.com/BerriAI/litellm/pull/45214), [v1.104.2](https://docs.litellm.ai/release_notes/v1.104.2/v1-104-2) |
| 2026-10-11 | v1.105.0 adds `litellm.systemone()`, Azure AI Microsoft-Decision-1, vLLM, guardrail, and Auto Router classifier | [v1.105.0](https://docs.litellm.ai/release_notes/v1.105.0/v1-105-0) |
| 2026-11-12 | Gemini Decision 1 merged (later LTS backport #53696, 2026-11-23) | [PR #51220](https://github.com/BerriAI/litellm/pull/51220), [PR #53696](https://github.com/BerriAI/litellm/pull/53696) |

## Sources

- [LiteLLM /v1/decisions and /v1/systemone docs](https://docs.litellm.ai/docs/decisions): providers, availability by version, translation, Bedrock note. Fetched 2026-12-16.
- [LiteLLM v1.104.2 release notes](https://docs.litellm.ai/release_notes/v1.104.2/v1-104-2): first decisions release, 2026-10-08.
- [LiteLLM v1.105.0 release notes](https://docs.litellm.ai/release_notes/v1.105.0/v1-105-0): 2026-10-11.
- GitHub PRs [#44236](https://github.com/BerriAI/litellm/pull/44236), [#45214](https://github.com/BerriAI/litellm/pull/45214), [#51220](https://github.com/BerriAI/litellm/pull/51220): design and dates.
- Installed `litellm==1.105.7` in Kiln's `.venv`: verified the provider list, 128-question limit, and OpenRouter alpha path (2026-12-16).

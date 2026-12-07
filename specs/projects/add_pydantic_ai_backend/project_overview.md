---
status: draft
---

# Add Pydantic AI Backend

Add Pydantic AI as a model-calling backend for Kiln, alongside LiteLLM.

The goal: build it at ship quality, then run a series of live evaluations across all features to determine if it's good, bad or better, and the details.

Background: the research on branch `claude/festive-mayer-f94o51` (`research/llm_sdk_compare/REPORT.md`) recommends moving off LiteLLM to Pydantic AI (`pydantic-ai-slim` + `pydantic_ai.direct`), but only after a native-provider spike passes. This project is that spike, built to ship quality rather than as a throwaway.

Presumed scope:

- A `pydantic_ai_adapter.py`, parallel to the LiteLLM adapter.
- A test plan for reusing our existing tests, plus any new tests needed.
- A one-off paid sanity-check plan (an agent-run phase).
- A plan for switching over new run configs: a new default version (v1.1 or similar). Old run configs continue to use LiteLLM; new ones use Pydantic AI.
- Get the upsides of dropping LiteLLM while keeping the option:
  - Desktop: import LiteLLM only if a project uses it (lazy load).
  - Library: make LiteLLM an optional extra, `kiln[litellm]` or similar.

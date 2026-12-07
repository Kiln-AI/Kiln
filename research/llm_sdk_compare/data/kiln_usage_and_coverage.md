# Kiln's LiteLLM surface and what an alternative must cover

Measured on this checkout of Kiln (branch claude/festive-mayer-f94o51, Dec 2026).

- Pin: `litellm>=1.105.7,<1.106` (libs/core/pyproject.toml:53).
- 43 non-test Python files and 57 test files reference litellm.
- LiteLLM's types are Kiln's internal response model: `ModelResponse` / `Message` / `Usage` / `Choices` /
  `ChoiceLogprobs` / `ModelResponseStream` imported in ~50 places.
- Features used: `acompletion` (chat, tools, structured output, reasoning), streaming + `stream_chunk_builder`,
  logprobs (`top_logprobs`), `aembedding`, `arerank`, document extraction via multimodal completion,
  `CustomLogger` callbacks, exception classes for retry classification.

## Provider coverage (Kiln's ModelProviderName enum vs dedicated providers in each library)

| Kiln provider | any-llm | pydantic-ai | notes |
|---|---|---|---|
| openai, anthropic, gemini_api, vertex, amazon_bedrock, azure_openai | yes | yes | |
| groq, ollama, openrouter, together_ai, cerebras, huggingface, fireworks_ai | yes | yes (fireworks via OpenAI-compatible provider) | |
| cloudflare | via OpenAI-compatible | yes | |
| typesafe | yes | yes | |
| siliconflow_cn, docker_model_runner, featherless_ai, openai_compatible, kiln_custom_registry | OpenAI-compatible | OpenAI-compatible | |

## Feature coverage for Kiln's non-chat calls

| Feature | any-llm | pydantic-ai (direct) |
|---|---|---|
| embeddings | yes (`aembedding`) | yes (Embedder API) |
| rerank | yes (`arerank`, any_llm/api.py:1508) | no rerank API found in pydantic_ai_slim |
| logprobs | yes (OpenAI-shaped) | partial (13 files mention logprobs; provider-specific) |
| cost tracking | minimal | yes (genai-prices) |

Migration cost is dominated by Kiln using LiteLLM's response types as its own internal model, not by the call sites.

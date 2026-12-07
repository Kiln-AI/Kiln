# Amazon Bedrock (Converse): provider behaviour

All facts were fetched from docs.aws.amazon.com on 2026-12-07. Converse is a single API that covers many model families. Any field the API does not model goes in `additionalModelRequestFields` as model-native JSON, and Bedrock then validates it against that model's own schema.

## Reasoning

### Claude on Bedrock

Source: [Adaptive thinking on Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/claude-messages-adaptive-thinking.html)

- The per-model rules match Anthropic's (see [anthropic.md](anthropic.md)). A 400 appears as `ValidationException`.
- Converse request shape: `additionalModelRequestFields={"thinking":{"type":"adaptive"},"output_config":{"effort":"low"}}`.
- If you put effort inside `thinking`, you get a 400: "thinking.adaptive.effort: Extra inputs are not permitted".
- Older models (Sonnet 4.5, Opus 4.5 and earlier) need `thinking.type: enabled` with `budget_tokens`.
- `display`:
  - `omitted` is the default on Claude 5+.
  - `summarized` is the default on Opus 4.6, Sonnet 4.6 and earlier.
  - `updates` is beta, enabled through `anthropic_beta`.
  - "Setting summarized doesn't guarantee that reasoning text is returned. Some models accept the parameter but return no thinking text."
- When thinking is disabled, effort `xhigh` or `max` returns 400: "output_config.effort 'xhigh' is not supported when thinking is disabled on this model".

### Converse reasoning blocks

Sources: [Conversation inference](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference.html), boto3 Converse docs

- `ContentBlock.reasoningContent` is a tagged union of two shapes:
  - `reasoningText {text, signature}`
  - `redactedContent` (bytes)
- Round-trip rule: "You must include the signature and all previous messages in subsequent Converse requests. If any of the messages are changed, the response throws an error."
- Converse drops native response fields unless you request them through `additionalModelResponseFieldPaths`.

### Amazon Nova 2

- Set `additionalModelRequestFields.reasoningConfig = {type: "enabled", maxReasoningEffort: "low"|"medium"|"high"}`.
- **Secondary source:** this comes from the validator in [langchain-aws bedrock_converse.py](https://github.com/langchain-ai/langchain-aws/blob/main/libs/aws/langchain_aws/chat_models/bedrock_converse.py), not from an AWS page I fetched.

### OpenAI models on Bedrock (GPT-5.6 and GPT-6.x)

- Through Bedrock's OpenAI-compatible API, `reasoning.mode: "pro"` is "accept[ed] ... but silently ignore[d]" (OpenRouter [reasoning tokens](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)).

## Sampling

- Converse `inferenceConfig` has `temperature`, `topP`, `maxTokens` and `stopSequences`. `top_k` goes in `additionalModelRequestFields` (Claude).
- The model's own rules still apply:
  - Claude 4.7+ and 5.x reject non-default sampling values (see [anthropic.md](anthropic.md)).
  - **Inference:** I found no AWS page saying Bedrock relaxes these rules, so expect the same 400s.

## Prompt caching

Source: [Bedrock prompt caching](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html)

### Types

- **Implicit:** best effort, no controls.
- **Explicit:** `cachePoint` in Converse, `cache_control` in InvokeModel.

### Converse cache points

- Shape: `{"cachePoint": {"type": "default", "ttl": "1h"}}`.
- Setting a `ttl` on a model that only supports 5-minute caching returns `ValidationException`.
- Longer-TTL entries must come before shorter ones.
- Cache order is tools, then system, then messages. The minimum is counted cumulatively.

### Below the minimum: silent

- "If you add a cache checkpoint before the total prompt prefix meets the minimum number of tokens, your inference still succeeds, but your prefix isn't cached."
- Caching is not supported with batch inference.

### Claude on Bedrock

- Only explicit caching is available. "requests without cache controls" are not cached.
- AWS documents automatic caching through `additionalModelRequestFields={"cache_control":{"type":"ephemeral"}}` in Converse.
  - Supported on Haiku 4.5, Sonnet 4.6, Opus 4.7, 4.8, 5 and 5.5, Sonnet 5 and 5.5, and Haiku 5.5.
  - Other models return `ValidationException`.
  - **This conflicts with Anthropic's doc.** See [discrepancies.md](discrepancies.md).

### Minimum tokens per checkpoint (AWS table)

| Model | Minimum | Checkpoints | TTL | Notes |
|---|---|---|---|---|
| Claude 5.x family, Haiku 5.5 | 512 | 4 | 5m/1h | |
| Opus 4.8 | 1,024 | | | |
| Opus 4.7 | **4,096** | | | Anthropic says 2,048 |
| Opus 4.6, Opus 4.5, Haiku 4.5 | 4,096 | | | |
| Sonnet 5, Sonnet 4.6 | 1,024 | | | |
| GPT-5.6 / 6.x on Bedrock | 1,024 | 4 writes | 30 min | "Converse doesn't support explicit caching for this model" |
| Nova 2 | 1K | 4 | 5 min | Maximum 20K tokens |
| Amazon Ergo-1.0 | 1,024 | | 30 min | system and tools only |

### Usage fields and reporting gaps

- Converse: `usage.cacheReadInputTokens`, `usage.cacheWriteInputTokens`, `usage.cacheDetails[{inputTokens, ttl}]` ([Converse API reference](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html)).
- OpenAI models report `cached_tokens` and `cache_write_tokens`.
- Nova implicit cache reuse is "not reported in usage fields and not billed as cache reads".

## Unknown parameters

- **Strict.** Bedrock checks `additionalModelRequestFields` against the model's JSON schema. Example messages:
  - Nova and Llama 4: "Malformed input request: #: extraneous key [X] is not permitted".
  - Claude: "X: Extra inputs are not permitted".
- Source: [AWS re:Post, ValidationException errors](https://repost.aws/knowledge-center/bedrock-validation-exception-errors). The exact strings come from GitHub issue reports.
- **Exceptions:**
  - gpt-oss on Bedrock accepted an unknown `client_metadata` field (BerriAI/litellm PR #35967, 2026-08).
  - Bedrock's OpenAI-compatible API silently ignores `reasoning.mode`.

## PDF and documents

Sources: [API restrictions](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-api-restrictions.html), DocumentBlock API reference

- `DocumentBlock {name, source, format, citations, context}`.
  - `name` is required: 1–200 characters, from a restricted character set. AWS notes that it is a prompt-injection surface.
  - `format` is one of: pdf, csv, doc, docx, xls, xlsx, html, txt, md.
- Limits:
  - Up to 5 documents per request, 4.5 MB each.
  - Claude 4+ exempts PDF from the 4.5 MB limit; Nova exempts PDF and DOCX.
  - Claude: 100 PDF pages per request (AWS page).
- Anthropic's doc: Bedrock accepts "Base64 sources only" for PDFs.

## Logprobs

- Not documented for Converse. I did not find it in this pass; this is a gap.

## Embeddings

Titan Text Embeddings V2 ([model parameters](https://docs.aws.amazon.com/bedrock/latest/userguide/model-parameters-titan-embed-text.html)):
- `dimensions`: "The following values are accepted: 1024 (default), 512, 256."
- `normalize` defaults to true.
- `embeddingTypes`: float and/or binary.

Not covered:
- Titan G1 does not support inference parameters.
- Cohere Embed on Bedrock was not researched; this is a gap.

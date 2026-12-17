# Other Large Hosts: Azure, AWS, Anthropic, Cloudflare, Fireworks, Together, DeepInfra, Databricks, Groq, Vercel

This file covers how the large clouds and inference hosts expose decision models, beyond OpenAI and Google, which have their own files. The independent model makers (TypeSafe, Perplexity, Liquid, etc.) belong to the "Independent providers" subtopic and appear here only where a big host serves their models.

## At a glance

| Host | Decision models? | How exposed | Wire dialect | Since |
|---|---|---|---|---|
| **Microsoft Azure / Foundry** | Yes: two products | (a) Azure OpenAI `gpt-6-luna` at `/openai/v1/decisions`; (b) first-party **Microsoft-Decision-1 / 1.1** at `<resource>/providers/microsoft/v1/systemone` | (a) OpenAI; (b) System One | MS-Decision-1 preview 2026-10-09; 1.1 GA 2026-11-18 |
| **AWS (Bedrock)** | **No native Bedrock decision model or endpoint found** | AWS ships open-weight **Strands Decider 2B** (self-host on SageMaker, AgentCore, EC2 or Lambda) | System One (`/v1/systemone`) | Strands Decider 2026-10-01 |
| **Anthropic** | **No** | n/a; Claude Haiku via structured outputs is the suggested substitute | n/a | n/a |
| **Cloudflare Workers AI** | Yes: first-party open-weight Clef family | `POST /client/v4/accounts/{id}/ai/run/@cf/cloudflare/clef` (and `clef-flash`, `clef-omni`, `clef-2`) | System One ("fully Jev-API compatible") | 2026-10-01 (Clef 2: 2026-12-11) |
| **Fireworks AI** | Yes: `accounts/fireworks/models/rune` | `POST /inference/v1/systemone` **and** `POST /inference/v1/decisions` (OpenAI-compatible) | Both | Serverless 2026-10-27 |
| **Together AI** | Yes: experimental open `Tev1` (4B / 0.8B) | Served to OpenRouter; also on Ollama `/v1/systemone` | System One | ~2026-09-30 |
| **DeepInfra** | Yes: hosts NVIDIA Nemotron 3.5 Decision 8B, Nace Drex, Clef | `POST https://api.deepinfra.com/v1/decisions` with a **System One body** | System One | Nemotron day-0 2026-12-15 |
| **Databricks** | Yes: OpenJev (Qwen3.5 4B), Jev 1.14 via Unity Gateway, and SQL `ai_decide` | `https://<workspace>/ai-gateway/typesafe/v1/systemone` | System One | not dated in source |
| **Baseten, PrimeIntellect, SiliconFlow** | Serve open decision models to OpenRouter | provider-specific; OpenRouter adapters exist | — | Oct–Nov 2026 |
| **Groq** | **None found** | — | — | — |
| **Vercel AI Gateway** (aggregator) | Yes, routes many | `POST https://ai-gateway.vercel.sh/v1/decisions`, **OpenAI-compatible**; AI SDK `experimental_decide` | OpenAI over HTTP; SDK uses its own `boolean`/`choice`/`score` | docs dated 2026-11-08 / 2026-12-02 |

## Microsoft Azure / Foundry

**Azure OpenAI Decisions:** same API as OpenAI, path `/openai/v1/decisions`, `gpt-6-luna` deployments only ([Microsoft Learn](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/decisions)). See [openai-decisions-api.md](./openai-decisions-api.md).

**Microsoft-Decision-1 / 1.1 (first-party):**

- **Endpoint:** "`<your-foundry-resource-endpoint>/providers/microsoft/v1/systemone`. The request's `model` value is your deployment name, not the underlying model name ... The response's `model` field identifies the underlying model" ([Learn how-to](https://learn.microsoft.com/en-us/AZURE/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)).
  - Auth is Entra ID bearer or the `api-key` header.
  - **Microsoft chose the System One shape** (`state`, keyed `questions`, `noul`/`choice`/`score`, `criteria`), not OpenAI's shape, even though Azure also hosts OpenAI's Decisions API.
- **Images:** passed as `assets` (`{"type":"image","format":"png","data_base64":...}`) and referenced as `image:<key>` inside `state`, `instructions` or choice `criteria`. Up to 8 images per call ([catalog page](https://ai.azure.com/catalog/models/Microsoft-Decision-1.1)).
- **Base models:**
  - Decision-1 is "built on Alibaba's open-weight Qwen3.5-9B and post-trained by Microsoft", preview, text only, 32K context ([catalog](https://ai.azure.com/catalog/models/Microsoft-Decision-1)).
  - Decision-1.1 is "built on Googles's open-weight Gemma 4 26B-A4B", GA, text plus image, 32,767 context ([catalog](https://ai.azure.com/catalog/models/Microsoft-Decision-1.1)).
  - "We will also rebase on other models, including MAI and OpenAI."
- **Dates:** Decision-1 public preview on 2026-10-09 ([Foundry Labs](https://labs.ai.azure.com/innovations/microsoft-decision-1/), dated 2026-10-10; [secondary](https://www.logeshwaran.org/2026/10/microsoft-decision-1-model-foundry.html)). Decision-1.1 GA on 2026-11-18 ([Tech Community blog](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877)); Microsoft also announced it at Ignite 2026 ([Foundry blog, 2026-11-24](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/)).
- **Pricing (1.1):** Global Standard $0.042/M input, US Data Zone $0.046, EU/APAC $0.050, "output tokens included at no additional charge" ([Tech Community](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877)).
- **Claims:** "average accuracy of 78.8%" across 102 benchmarks and "more than twice as fast as Microsoft-Decision-1" (vendor figures).
- **Relevant to Kiln's evals P1:** Ignite 2026 announced "**Use Microsoft-Decision-1 as a judge (preview)**", where built-in evaluators in `azure-ai-evaluation` ≥ 1.18.12 can point at a Decision deployment. Microsoft reports "median latency was 0.59 seconds and the cost was about $0.12 per 1,000 evaluator calls" ([Foundry blog](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/)). The preview excludes safety, audio, image and task-level rubric evaluators. This is a precedent for a major vendor wiring decision models into its eval product; the "Use cases" subtopic should go deeper.

## AWS

- **No Bedrock decision model or Decisions API found in AWS primary docs.** Bedrock's API list on `bedrock-runtime` is Converse, Invoke, Responses, Chat Completions and Messages ([APIs supported by Amazon Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/apis.html)). The re:Invent 2026 launches (2026-12-01) were Bedrock Gateway and "smart routing" within the Anthropic and OpenAI families, not a decision endpoint ([AWS News Blog](https://aws.amazon.com/blogs/aws/aws-builds-for-more-ambitious-agents/); [About Amazon](https://www.aboutamazon.com/news/aws/aws-re-invent-2026-ai-news-updates)).
  - Two AWS staff posts confirm the gap: "Strands Decider is not currently available on Amazon Bedrock (as of November 2026)" and "OpenAI ... Decisions API for GPT-6 Luna ... is not currently available on Amazon Bedrock" ([AWS Builder Center, 2026-11-10](https://builder.aws.com/content/3GJlg7QPWdrYGQbeZVaowHNSTeo/classifying-images-with-strands-decider-2b-decision-model)).
  - **Conflicting claim:** LiteLLM's docs say "Amazon's Decisions endpoint on Bedrock does not accept GPT-6 Luna yet" ([LiteLLM](https://docs.litellm.ai/docs/decisions)), which implies such an endpoint exists. I could not find it in AWS docs. Treat it as unverified.
- **Strands Decider 2B:** an open-source (Apache-2.0) decision model from Strands Labs at AWS, released 2026-10-01. AWS describes it as "Qwen3.5-2B with its text output layer replaced by a small scoring head (about 1M parameters)". You host it yourself; it serves `POST /v1/systemone` ([AWS Builder Center](https://builder.aws.com/content/3GJlg7QPWdrYGQbeZVaowHNSTeo/classifying-images-with-strands-decider-2b-decision-model); [AWS Weekly Roundup 2026-10-05](https://aws.amazon.com/blogs/aws/aws-weekly-roundup-amazon-bedrock-managed-agents-powered-by-openai-q3-service-availability-updates-kiro-workflows-and-more-october-5-2026)).
- **Evals:** AWS published "Use decision models with Amazon Bedrock AgentCore Evaluations", which wires Jev and Strands Decider into AgentCore code-based evaluators ([AWS ML blog](https://aws.amazon.com/blogs/machine-learning/use-decision-models-with-amazon-bedrock-agentcore-evaluations)). This belongs to the "Use cases" subtopic.

## Anthropic

- **No decision model and no Decisions endpoint.** Anthropic's models overview lists only generative Claude models. It positions Haiku 5.5 "For high-volume, latency-sensitive tasks such as classification, extraction, and routing" ([Models overview](https://platform.claude.com/docs/en/models/overview)). The Messages API feature list has structured outputs and tool use, but no decisions endpoint ([Claude Platform](https://claude.com/platform/api)).
- Secondary sources agree: "Anthropic has no decision product. No Decisions endpoint, no classification API ... as of 26 November 2026" ([whichmodelhq](https://whichmodelhq.com/guides/decision-models-compared)). An independent benchmark reports a single Haiku 5.5 call matching Jev and OpenAI Decisions accuracy on 4 of 5 datasets, with worse calibration when probabilities come from sampling ([Kungie/haiku-decides](https://github.com/Kungie/haiku-decides), 2026-10-08, unaffiliated).
- The Vercel AI SDK has an `anthropic.decisionModel(...)` adapter that "adapts structured language-model output" and whose "Choice and Score answers omit probability distributions" ([AI SDK docs](https://ai-sdk.dev/docs/ai-sdk-core/decisions)). This is emulation on a generative model, not a native decision model.

## Cloudflare Workers AI

- Cloudflare trains its own decision models (Clef, Clef-flash, Clef-omni, Clef 2) and publishes them as open weights under Apache-2.0. It hosts them on Workers AI ([launch blog, 2026-10-01](https://blog.cloudflare.com/clef-decision-models/); [changelog](https://developers.cloudflare.com/changelog/post/2026-10-01-clef-workers-ai/); [Clef 2 changelog, 2026-12-11](https://developers.cloudflare.com/changelog/post/2026-12-11-clef-2-workers-ai/)).
- **Exposed through Workers AI's generic run endpoint, not a dedicated decisions route:** `POST https://api.cloudflare.com/client/v4/accounts/$ID/ai/run/@cf/cloudflare/clef`, or `env.AI.run("@cf/cloudflare/clef", {...})`. The body is System One plus a required `model` selector (`"clef"`/`"clef-flash"`). Cloudflare says: "Clef follows the System One API, so you can switch an existing Jev integration to Clef by changing the endpoint and model." Clef extends the shape with an `images` array (max 4 on Clef; up to 32 on Clef 2) and caps requests at 64 questions ([model page](https://developers.cloudflare.com/workers-ai/models/clef/)).
- The Workers AI model page still labels Clef with the task "Text Generation" ([model page](https://developers.cloudflare.com/workers-ai/models/clef/)). *Inference:* Workers AI has no separate task type for decision models.
- Pricing: Clef $0.24/M input, no output charge. Cloudflare's own docs also route TypeSafe Jev through AI Gateway ([decision models concept page](https://developers.cloudflare.com/workers-ai/concepts/decision-models/)).
- Per-model details for Clef belong to the "Independent providers" subtopic.

## Fireworks AI

- Fireworks serves both dialects for the same model ([System One API](https://docs.fireworks.ai/api-reference/post-systemone); [OpenAI-compatible Decisions](https://docs.fireworks.ai/api-reference/post-decisions)):
  - "Send a state and a set of typed questions to POST /inference/v1/systemone ... The same API is also available in an OpenAI-compatible shape at `POST /inference/v1/decisions`."
  - "The public Serverless model is `accounts/fireworks/models/rune`, which serves this API and the Decisions API only; chat completions and completions against it return a `400`."
- **Limits:** up to 256 questions, 208 options, 2–10 score levels, 256K context, text only.
- **Differences from OpenAI:** text only, 208 options instead of 255, and `safety_identifier` is ignored. Also, Fireworks' OpenAI-shaped `predicate` answer includes `confidence`, which OpenAI's does not.
- **Launch:** "Rune 26B-A4B is now available on Serverless" on 2026-10-27 ([changelog](https://docs.fireworks.ai/updates/changelog)). LiteLLM's docs still call it "private preview" under `accounts/fireworks/routers/rune` ([LiteLLM Fireworks](https://docs.litellm.ai/docs/providers/fireworks_ai.md)), so the two sources disagree on status. The Fireworks changelog is the primary source.
- Fireworks' `confidence` definition: "0 when every option is equally likely, 1 when one option has all the probability", i.e. an entropy-like measure. This is another vendor-specific meaning of `confidence`.

## Together AI

- Tev1 is "a family of experimental decision models from Together AI, fine-tuned from Qwen3.5 in 4B and 0.8B sizes". It is available on Ollama via `/v1/systemone` (2–26 options; trained on 2–24) ([Ollama library](https://ollama.com/library/tev1:4b)).
- On OpenRouter, `togethercomputer/tev1-4b-experimental` is served by Together with open weights `togethercomputer/Tev1-4B-experimental`, listed 2026-09-30 (OpenRouter API). A third-party router gives "Released 30 September 2026" ([Kumo](https://documentation.kumorouter.com/en/models/tev1-4b-experimental)).
- I did not find a Together-native docs page for a decisions endpoint on `api.together.xyz`.

## DeepInfra

- **Endpoint:** `POST https://api.deepinfra.com/v1/decisions`, which takes a **System One body** (`state`, `model`, `questions` map) despite the OpenAI-style path ([DeepInfra API reference "Systemone"](https://docs.deepinfra.com/api-reference/decisions/systemone)).
- **NVIDIA Nemotron 3.5 Decision 8B:** described as "the first decision model from NVIDIA: open, post-trainable". Day-0 on DeepInfra on 2026-12-15 ([DeepInfra blog](https://deepinfra.com/blog/nvidia-nemotron-3-5-decision-release)).
  - Its answers add `confidence` and `probabilities: {"yes","no"}` to `noul`, and it reported `"output_tokens": 3`. Both are small extensions or deviations from Jev.
  - OpenRouter lists it as open weights `nvidia/NVIDIA-Nemotron-3.5-Decision-8B-BF16`, served by DeepInfra (OpenRouter API, 2026-12-16).

## Databricks

- **System One via Unity Gateway:** `https://<workspace_host>/ai-gateway/typesafe/v1/systemone`. It serves Databricks-hosted **OpenJev (Qwen3.5 4B)** or provider-hosted **Jev 1.14.0** (the latter behind an account preview). Databricks also offers a SQL function, `ai_decide`, for row-wise decisions ([Databricks docs](https://docs.databricks.com/gcp/en/machine-learning/model-serving/query-systemone-models.md)).
- Score limit: "Define 1 to 10 levels". Choice limit: "1 to 255 options". These differ slightly from Jev's 2–10.

## Groq

I searched for a Groq decision model or a decisions/systemone endpoint and found nothing (Tavily search, 2026-12-16). I conclude Groq has none as of that date, but I could not confirm the absence from Groq's own docs.

## Vercel AI Gateway (aggregator) and AI SDK

- **Gateway HTTP API:** `POST https://ai-gateway.vercel.sh/v1/decisions`, "the same request and response shapes as the OpenAI Decisions API ... Any decision model on AI Gateway can answer, not just OpenAI's". Model slugs include `openai/gpt-6-luna-decisions` and `typesafe-ai/jev` ([Vercel docs, 2026-11-08](https://vercel.com/docs/ai-gateway/sdks-and-apis/openai-decisions)). A "TypeSafe-compatible API" also exists for existing TypeSafe clients ([AI Gateway Decision, 2026-12-02](https://vercel.com/docs/ai-gateway/modalities/decision)).
- Vercel chose the **OpenAI shape** for its gateway's HTTP API. OpenRouter chose the **System One shape**. *Inference:* the two biggest aggregators disagree on the wire dialect, which is evidence against a single standard. The "Standards" subtopic owns that analysis.
- **AI SDK:** `experimental_decide` (formerly `experimental_evaluate`; "Decision models were previously called evaluation models") with per-provider `decisionModel()` factories for TypeSafe, Perplexity, OpenAI, Anthropic (emulated), Google, Google Vertex, HeyGen, Liquid and SubQ ([AI SDK docs](https://ai-sdk.dev/docs/ai-sdk-core/decisions)). Its own question type is `boolean`, not `noul` or `predicate`.

## Self-hosted runtimes (brief)

- **vLLM** serves `/v1/systemone` "by default on generation models" by reading label probability mass from logprobs (requires `--logprobs-mode raw_logprobs` or `processed_logprobs`) ([vLLM v0.32.0 docs](https://docs.vllm.ai/en/v0.32.0/serving/online_serving/structured_decisions)).
- AWS Korea blogs show SGLang serving `/v1/systemone` on Qwen3-VL-8B "Prefill-only" ([AWS Korea blog](https://aws.amazon.com/ko/blogs/tech/decision-model-with-sglang)).
- *Inference:* the System One endpoint has spread to any open LLM as a logprob readout. This is the "mode on an existing model" path, and it is the same idea as Kiln's G-Eval logprob weighting, exposed through a decision-model API.

## Sources

Each source is cited inline above. The primary ones:

- [Microsoft Learn: Microsoft-Decision-1.1](https://learn.microsoft.com/en-us/AZURE/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision) and [Foundry catalog](https://ai.azure.com/catalog/models/Microsoft-Decision-1.1): endpoint, base model, GA.
- [Tech Community: Introducing Microsoft-Decision-1.1](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877): 2026-11-18, pricing.
- [Foundry blog: Ignite 2026](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/): Decision-1 as a judge, 2026-11-24.
- [AWS: APIs supported by Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/apis.html); [AWS Builder Center Strands Decider article](https://builder.aws.com/content/3GJlg7QPWdrYGQbeZVaowHNSTeo/classifying-images-with-strands-decider-2b-decision-model), 2026-11-10.
- [Anthropic Models overview](https://platform.claude.com/docs/en/models/overview).
- [Cloudflare Clef blog](https://blog.cloudflare.com/clef-decision-models/), [Clef model page](https://developers.cloudflare.com/workers-ai/models/clef/), [Workers AI decision models concept](https://developers.cloudflare.com/workers-ai/concepts/decision-models/).
- [Fireworks System One API](https://docs.fireworks.ai/api-reference/post-systemone), [Fireworks Decisions API](https://docs.fireworks.ai/api-reference/post-decisions), [Fireworks changelog](https://docs.fireworks.ai/updates/changelog).
- [DeepInfra Systemone API ref](https://docs.deepinfra.com/api-reference/decisions/systemone), [DeepInfra Nemotron blog](https://deepinfra.com/blog/nvidia-nemotron-3-5-decision-release), 2026-12-15.
- [Databricks System One docs](https://docs.databricks.com/gcp/en/machine-learning/model-serving/query-systemone-models.md).
- [Vercel AI Gateway OpenAI-compatible Decisions](https://vercel.com/docs/ai-gateway/sdks-and-apis/openai-decisions), [AI SDK Decisions](https://ai-sdk.dev/docs/ai-sdk-core/decisions).
- [vLLM Structured Decisions](https://docs.vllm.ai/en/v0.32.0/serving/online_serving/structured_decisions).

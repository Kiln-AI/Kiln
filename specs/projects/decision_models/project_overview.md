---
status: complete
---

# Decision Models

Add support for "decision models" to Kiln. This is a new type of model, started by Jev ([TypeSafe](https://typesafe.ai/)) and now offered by many: Luna, Gemini, Clef, etc. There's a new emerging API shape for this that's not just "OpenAI compatible".

## Prior Art

We integrated Jev as a one-off, rapidly (see `specs/projects/jev_provider/` and `libs/core/kiln_ai/adapters/jev/`), so there's some prior art. It's TBD whether we follow that design.

## Big Question

How do we fit this new model type into our design?

- "As task", like we did for Jev? Something else?
- Do we need a lower-level primitive? For example, I might want to call a decision model inside a routing decision: if the decision model says the question is hard, set thinking to extra-high.

## Goals

- Support decision models as a first-class model type in Kiln, not a one-off per provider.
- Support the major decision model providers and their API shapes, converging on a standard if one exists.
- **P1:** Decision models for evals (judges). Kiln's eval output schemas (pass/fail, 1-5 stars, pass/fail/critical) fit decision-model question types, and their native probabilities are what G-Eval approximates with logprobs today.

## Next Step: Research

- The major models: Jev, OpenAI, OpenRouter, Clef. What are the big ones, who hosts them, and how are the APIs exposed?
- Is there a standard?

The functional spec will be written after research has ideas.

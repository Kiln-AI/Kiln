# Test coverage inventory for the model layer

## Bottom Line

Kiln's model layer has a large paid matrix: 14,255 collected paid cases over 759 model × provider pairs, plus about 1,100 free chat-adapter cases. No CI job runs any paid test, and nobody has recorded what a full run costs. The estimate for the live cloud subset is $150-$400 and 6-7 hours on 4 workers.

The paid fan-outs go through `adapter_for_task` and assert only on the saved `TaskRun`, so they port to a Pydantic AI adapter unchanged. The free tier is the problem: about 280 free cases assert LiteLLM's input dict or build LiteLLM chunks, and only about 95 respx wire tests check what reaches the provider.

Of 41 fixed bugs re-introduced as mutants, 34 fail a free test today, but 16 of those fail only through LiteLLM-dict asserts. Six fixes have no free guard, and two LiteLLM-bump fixes are guarded only by paid tests.

## Key Findings

- Paid tests are opt-in and manual. The markers paid/prerelease/ollama/slow are gated in the root `conftest.py`, and CI runs only `pytest --runslow .` (`.github/workflows/build_and_test.yml`). Paid runs happen through the claude-maintain-models, kiln-model-sweep and kiln-prerelease-check skills, each on a subset. [paid-tests.md](./paid-tests.md)
- Matrix size: 331 models and 759 pairs. 256 pairs are deprecated but still collected, because `test_prompt_adaptors.py:21-29` has no filter. There are 410 live cloud pairs and 660 live thinking combos. A live cloud run executes about 6,900 tests and 9,000-11,000 model calls. The prerelease set is 131 cases. [paid-tests.md](./paid-tests.md)
- Cost and runtime are not measured anywhere. The model-sweep smoke log says "Spend not reported" twice (`specs/projects/model_sweep/smoke_log.md:30,55`). The estimate uses LiteLLM's cost map, which prices only 123 of the 410 live pairs, and the sweep's measured ~3.5 s per test at 4 workers. [paid-tests.md](./paid-tests.md)
- Binding to LiteLLM, free tier: about 200 LL-REQ, 80 LL-CHUNK, 150 SEAM and 95 WIRE cases; the rest are adapter-agnostic. Paid tests that hard-wire `LiteLlmAdapter`: the 156 streaming cases, the 36 OpenAI summary cases and one `store` spy. [test-inventory.md](./test-inventory.md)
- Regression guards: 34 fixes (plus 2 request-shaping features) fail a free test when re-introduced, 16 of them only through LL-REQ asserts. Mutants for these fixes survive the whole free suite:
  - Gemini `reasoning.enabled` (a3805873e)
  - the call to `strip_numeric_bounds` (4c4cca3b1); the helper itself is tested
  - embedding batch limit of 100 (4e5dc9151); the test reads the constant, so it moves with it
  - unicode in logs (78e04e7c6)
  - empty extraction page (c4be3383d)
  - a defensive guard no provider triggers today (707bc941d)

  [regression-bugs-and-mutants.md](./regression-bugs-and-mutants.md)
- Some fixes live in LiteLLM itself: the narration/tool-call split (fixed by the 1.105.6 bump in 6419e862e), Claude 5.x structured output (df707a20b, bump to 1.102) and the Muse Spark `drop_params` drop (c773ca2e2). The first two are guarded only by paid tests. [regression-bugs-and-mutants.md](./regression-bugs-and-mutants.md)
- Capability gaps:
  - Reasoning round-trip is tested only for OpenAI Responses. Four suspected replay bugs in `specs/research/openai-responses-api/reasoning-replay-by-provider.md` have no test.
  - The live usage/cost paid test was deleted in ebb3af0fa.
  - The datamodel has no raw vs summary flag.
  - No live test sends non-default temperature/top_p.
  - There is no context-window error handling or test.
  - There is no OpenRouter PDF plugin and no chat file input.
  - Vertex, Azure, Bedrock, Groq, Cerebras, Fireworks and Together are absent from the thinking, streaming and caching paid tests.

  [capability-coverage.md](./capability-coverage.md)

## Details

- [test-inventory.md](./test-inventory.md): every test file that exercises model calls, free and paid counts, binding kind, and the six ways paid tests pick models.
- [paid-tests.md](./paid-tests.md): markers and flags, who runs paid tests, the prerelease set, matrix size by provider, cost and runtime estimates, flakiness handling.
- [capability-coverage.md](./capability-coverage.md): the 16 capabilities by tier, strength, and gaps in priority order.
- [regression-bugs-and-mutants.md](./regression-bugs-and-mutants.md): 61 fix commits, revert and manual mutant results, the tests that kill each, unguarded fixes, and a planned mutant set.

## Open Questions / Gaps

- Cost and runtime are estimates. No paid tests were run.
- Mutants were run against free tests only. Whether paid tests catch the survivors is inferred from reading the code.
- 46 of 61 fixes no longer revert cleanly. 27 manual one-line mutants were written instead; about 15 fixes were left unmutated because their added tests still exist.
- The bug list comes from commit messages in history back to 2025-05-16, so fixes without fix/bug wording may be missing.
- Whether `adapter_for_task` can select a second chat adapter per run, so both adapters can be tested, is a design question not answered here.

## Sources

- Root `conftest.py`, `.github/workflows/build_and_test.yml`
- `libs/core/kiln_ai/adapters/**/test_*.py`, `libs/core/kiln_ai/utils/test_litellm.py`, `app/desktop/studio_server/test_provider_api.py`
- `ml_model_list.py`, `litellm_adapter.py` (mutant sites only)
- The claude-maintain-models, kiln-model-sweep and kiln-prerelease-check skills
- `specs/projects/model_sweep/smoke_log.md`, `specs/projects/openai_responses_api/phase_1.md`, `specs/research/openai-responses-api/reasoning-replay-by-provider.md`
- The 61 fix commits listed in regression-bugs-and-mutants.md, and ebb3af0fa

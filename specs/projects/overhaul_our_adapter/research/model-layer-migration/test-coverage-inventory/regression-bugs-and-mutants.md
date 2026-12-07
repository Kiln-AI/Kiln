# Fixed bugs, the tests that guard them, and planned mutants

Read for: the model-layer bugs fixed in the last 18 months, which free test fails if each comes back, which ones only a paid run (or nothing) would catch, and which fixes can be reverted cleanly to make a mutant for the migration. Snapshot `db575fa0f`, 2026-12-07. Test kinds (AG, WIRE, SEAM, LL-REQ, LL-CHUNK) are defined in [test-inventory.md](./test-inventory.md).

## Method

1. Candidate fixes: `git log --since=2025-06-01` on `libs/core/kiln_ai/adapters/`, `libs/core/kiln_ai/utils/litellm.py` and the provider APIs, filtered by `fix`, `bug`, `broke`, `retry`, `drop`, plus fix-shaped commits I found while reading tests (model additions that carried a fix, LiteLLM bumps). 61 commits examined.
2. **Revert mutant**: in a scratch worktree at HEAD, reverse only the commit's non-test Python changes (`git diff c^ c -- <prod files> | git apply -R`, retried with reduced context `-C1`), then run every free test under `libs/core/kiln_ai/adapters/`, `libs/core/kiln_ai/utils/test_litellm.py` and the desktop provider API tests (about 5,000 tests, 35-70 s on 4 workers). "Clean" means the reverse patch applied as-is; "reduced" means it applied with 1 line of context; "conflict" means the code has moved on and the revert is not self-contained.
3. **Manual mutant**: for 27 conflicting fixes I wrote a one-line mutant that removes the fix's effect at HEAD (for example `if provider.gemini_reasoning_enabled:` → `if False:`). Script and logs are in the scratchpad, not the repo.
4. Paid tests were not run (they are skipped without `--runpaid`), so "paid guard" below is from reading the test, not from a run.

## Bugs guarded by a free test: mutant killed

These are the regression set. Each row's mutant fails at least one free test today. "Port risk" says whether that test survives a move off LiteLLM: LL-REQ and LL-CHUNK tests assert LiteLLM's input dict or build LiteLLM chunk objects, so they must be rewritten against the new adapter's request; WIRE tests (respx) and AG tests port as-is.

| # | Fix | Bug | Mutant | Killed by (count, example) | Kind | Port risk |
|---|---|---|---|---|---|---|
| 1 | `56b3d2d2e` 2025-06-28 | OpenRouter cost missing | drop `usage: {include: true}` | 1, `test_build_extra_body_openrouter_usage` | LL-REQ | rewrite |
| 2 | `56b3d2d2e` | Cost not read from `usage.cost` fallback | `cost = None` | 6, `test_usage_from_response[...]`, `TestUsageTracking::*`, `test_tools_mocked` | SEAM | rewrite |
| 3 | `713dca5eb` 2025-09-29 | Anthropic 4.5+ rejects temperature and top_p together | exclusivity off | 5, `test_build_completion_kwargs_temp_top_p_exclusive[...]` | LL-REQ | rewrite |
| 4 | `057e88598` 2025-08-05 | Only the last call's usage was stored for a tool-calling run | `usage = call_usage` | 174 failed + 22 errors (usage roll-up, sub-agents, evals) | SEAM / AG | mostly ports |
| 5 | `0ff20e28e` 2025-06-14 | Models that reject temperature/top_p fail | `drop_params: False` | 83, mostly WIRE (`test_tool_runs_use_responses_unless_thinking_is_off` ×55): real LiteLLM raises on the OpenAI params | WIRE + LL-REQ | the WIRE kills are LiteLLM behaviour; a new adapter needs its own "unsupported param" test |
| 6 | `f0a4e6b0d` 2025-09-03 | Rebuilding assistant messages lost provider fields (later: encrypted reasoning) | append a rebuilt `litellm.Message` | 3, `test_streamed_tool_loop_replays_reasoning_items[invoke-True]`, `test_multi_part_summary_saved_in_full[invoke]` | WIRE | ports |
| 7 | `57fbcd4b4` 2026-06-18 | Anthropic `none` still sent `reasoning_effort` | `and False` | 1, `test_build_extra_body_thinking_level_anthropic_none` | LL-REQ | rewrite |
| 8 | `57fbcd4b4` | Opus 4.7/4.8 returned no thinking text without `display: summarized` | `and False` | 1, `..._anthropic_summarized_thinking` | LL-REQ | rewrite |
| 9 | `14c3f5f9d` 2026-05-13 | `reasoning_effort` sent to a provider entry with no levels | clean revert | 1, `test_build_extra_body_thinking_level_skipped_when_provider_has_no_levels` | LL-REQ | rewrite |
| 10 | `b773ccae2` 2026-04-10 (feature) | Automatic prompt caching injection | `if False:` | 1, `test_build_completion_kwargs_with_automatic_prompt_caching` | LL-REQ (LiteLLM `cache_control_injection_points`) | rewrite; the mechanism itself is LiteLLM's |
| 11 | `7a163743b` 2025-11-03 (feature) | OpenRouter default provider order | `if False:` | 1, `test_build_extra_body_openrouter_default_provider_order` | LL-REQ | rewrite |
| 12 | `51bc073f8` 2026-10-31 | `:floor` / `:nitro` ids got the default order too | clean revert | 2, `..._routing_suffix_skips_default_order[:floor]`, `[:nitro]` | LL-REQ | rewrite |
| 13 | `e285d8840` 2026-10-01 | Cerebras rejects `reasoning` fields in history | skip stripping | 1, `test_build_completion_kwargs_strips_reasoning_fields_for_cerebras` | LL-REQ | rewrite |
| 14 | `c773ca2e2` 2026-10-24 | LiteLLM `drop_params` dropped `reasoning_effort` for Muse Spark | `if False:` | 2, `test_fireworks_muse_spark_open_keeps_reasoning_effort` | LL-REQ | LiteLLM-specific bug; may not exist after migration |
| 15 | `6e4081f31` 2026-04-14 | `tools` / `tool_choice` dropped by `drop_params` | `allowed_openai_params = []` | 3, `test_build_completion_kwargs_includes_tools` | LL-REQ | LiteLLM-specific |
| 16 | `6419e862e` 2026-11-04 | OpenAI stored responses (`store` default) | drop `store: False` | 17, `test_bridged_requests_go_to_responses_with_store_false`, `test_summaries_on_streams_to_responses_with_summary[×14]` | WIRE | ports |
| 17 | `738fd3a47` / `49e3aeaee` 2026-11 | LiteLLM streams OpenAI summary parts as separate choices; text lost | skip move to choice 0 | 6, `TestSummaryPartsOnChoiceZero::*`, `test_streamed_reasoning_deltas_on_one_choice_with_part_breaks` | LL-CHUNK + WIRE | the workaround is LiteLLM-only; the WIRE test is the one to keep |
| 18 | `738fd3a47` | Encrypted reasoning items not re-attached to the built message | `if False:` | 8, `TestReasoningItems::*`, `test_streamed_tool_loop_replays_reasoning_items[...]`, `test_incomplete_stream_keeps_reasoning_items` | LL-CHUNK + WIRE | keep the WIRE ones |
| 19 | `39c30857a` 2026-11-18 | OpenAI stored `null` reasoning-summary setting read as on | reduced revert | 3, `test_lite_llm_core_config_openai_stored_null_summaries_is_off`, `test_connect_openai_success` | AG (config) | ports |
| 20 | `056e33bcc` 2026-07-03 | Content-filter / refusal reported as a generic empty reply | `if False:` | 11 + 2 errors, `TestRaiseForEmptyModelResponse::*`, `TestEmptyResponseErrors::*` | AG + SEAM | mostly ports; finish-reason strings are provider/LiteLLM values |
| 21 | `86a2e7b68` 2026-08-27 | Wrong-shape structured output not retried | classify as not retryable | 5, `test_finalize_stream_structured_output_not_dict_raises[...]`, `test_real_wrong_shape_raise_site_is_retryable` | AG | ports |
| 22 | `2410cc67f` 2026-08-27 | Provider timeouts not retried | drop `litellm.Timeout` | 3, `test_provider_timeout_is_retryable`, `test_is_retryable_error_returns_true[error2]` | AG, keyed to `litellm.Timeout` | rewrite the exception mapping |
| 23 | `943179b85` 2026-09-15 | Empty model reply failed the eval case instead of retrying | not retryable | 1, `test_real_empty_response_raise_site_is_retryable` | AG | ports |
| 24 | `099461cf9` 2026-10-17 | Empty or whitespace tool arguments crashed the run | clean revert | 8, `test_null_or_empty_tool_arguments_become_empty_object_and_run_saves[...]`, `test_response_function_tool_calls_normalizes_null_and_blank_arguments[...]` | SEAM + LL-CHUNK | rewrite fixtures |
| 25 | `f837d2d68` 2026-10-16 | Nameless tool call ran tools before failing | skip check | 3, `test_tool_call_without_name_fails_run_before_any_tool_runs` (invoke and stream) | SEAM + LL-CHUNK | rewrite fixtures |
| 26 | `725b34025` 2026-10-19 | Unparseable tool arguments in history rejected by provider | skip replacement | 1, `test_build_completion_kwargs_replaces_unparseable_tool_arguments` | LL-REQ | rewrite |
| 27 | `7b23d5f3e` 2026-10-19 | User tools sent strict by default; providers rejected loose schemas | skip `strict: False` | 3, `test_user_tools_are_sent_non_strict` | LL-REQ | rewrite |
| 28 | `59fba0d53` 2026-10-19 | `context` tool argument passed the run-signature check | clean revert | 1, `test_failing_tool_call_returns_error_and_run_continues[context_argument_with_var_args_run]` | SEAM | rewrite fixture |
| 29 | `5c8e4d57a` 2026-06-10 | OpenRouter extraction rejected audio/video as `file` blocks | `if False:` | 5, `test_encode_file_litellm_format[openrouter-...]` | LL-REQ (extractor) | rewrite |
| 30 | `f237a5076` 2025-07-29 | Extractor did not pass the API key | clean revert | 3, `test_build_completion_kwargs_with_*_options` | LL-REQ (extractor) | rewrite |
| 31 | `eedba9b9e` 2026-03-13 | OpenRouter embeddings needed `encoding_format="float"` | reduced revert | 1, `test_openrouter_receives_encoding_format_float` | LL-REQ (embedding) | rewrite |
| 32 | `0949046a0` 2026-08-19 | R1 parser dropped trace and logprobs | clean revert | 1, `test_preserves_trace_and_logprobs[parse_path]` | AG | ports |
| 33 | `8b81848c9` 2026-11-29 | Spend of stopped nested calls and refused replies not counted | reduced revert | 4, `test_a_sub_agent_whose_reply_is_refused_adds_that_paid_call[...]` | SEAM / AG | mostly ports |
| 34 | `c35ea11cb` 2026-11-29 | Spend lost under failures and double cancellation | clean revert | 3, `test_a_code_tool_counts_a_sub_agent_ended_by_its_own_sub_agents_error` | SEAM / AG | mostly ports |

Counted by kind of the killing tests: 16 of 34 are killed only by LL-REQ asserts on LiteLLM's input dict, 4 only by SEAM or LL-CHUNK tests (patched `acompletion` or hand-built LiteLLM chunks), and 14 have at least one WIRE or AG killer that would run unchanged against another adapter. Rows 10 and 11 are features (no bug fixed), kept because they are request-shaping behaviour a new adapter must reproduce.

## Fixed bugs with no free guard

| Fix | Bug | What happened | Paid guard? |
|---|---|---|---|
| `a3805873e` 2025-07-18 | Gemini returned no reasoning without `reasoning: {enabled: true}` | Mutant `if provider.gemini_reasoning_enabled:` → `if False:` **survived**. Tests only set the flag to `False` on mocks; no test asserts the field. Set on Gemini entries for Gemini API, Vertex and OpenRouter. | Probably: `test_thinking_level_reasoning_content` on Gemini API and OpenRouter checks reasoning appears. Vertex is not in that test. |
| `4c4cca3b1` 2026-07-03 | Claude via OpenRouter returned 400 on integer `minimum`/`maximum` in `json_schema` | Helper `strip_numeric_bounds` has 3 unit tests in `datamodel/test_json_schema.py`; deleting its **call** in `litellm_adapter.py` **survived**. | Only if a paid structured-output task schema has numeric bounds; the standard test task does not, so probably none. |
| `4e5dc9151` 2025-08-23 | Gemini embedding rejects batches over 100 | `MAX_BATCH_SIZE = 100` → `2048` **survived**: the batching tests read the constant, so they move with it. | `test_paid_generate_embeddings_batch` sends at most 100 texts, which fits either limit, so none. |
| `78e04e7c6` 2025-07-12 | Model logs escaped unicode (`ensure_ascii`) | Clean revert **survived**; `utils/test_logging.py` has no unicode case. | None. |
| `c4be3383d` 2025-10-02 | Extraction failed on a legitimately empty page | Clean revert (re-adds the "No text returned" raise) **survived**. | Unlikely: paid extraction fixtures have text. |
| `707bc941d` 2026-06-18 | Extended thinking flag could overwrite summarized thinking | Reduced revert **survived**: no provider entry sets both flags, so the guard is defensive. | None needed today; a model-list test could pin "never both". |
| `f6391f031` 2026-04-23 | Streaming latency included the consumer's time | Fix commit changed existing latency tests rather than adding one; not mutated. | None (paid tests do not check latency). |
| `f92b7c579` 2025-08-18, `8b5e45d74` 2025-06-14 | Empty `content` on tool-call messages; fallback to `task_response` args | No test added in the fix; later tests (`test_adapter_stream.py`, `test_litellm_adapter.py`) now check the "no content or tool calls" error. Not mutated. | All-model tool tests. |
| `3175148c4` 2025-09-21 | Extractor matched the wrong Gemini slug | Code no longer exists (special case removed). | — |

## Fixed by a dependency bump or model-list config: only paid tests guard

These are the bugs a migration will most likely re-open, because the fix lives in LiteLLM or in a flag that only means something to LiteLLM:

- **OpenAI narration before a tool call split into two messages** (LiteLLM bug, fixed by upgrading to 1.105.6 in `6419e862e`): guarded only by `test_openai_narration_then_tool_call_paid`.
- **Claude 5.x native structured output** (`df707a20b`, bump to LiteLLM 1.102, no Python change): guarded only by the paid structured-output tests on Anthropic.
- **Opus 4.7/4.8 thinking** (`57fbcd4b4` also bumped LiteLLM): the request fields are LL-REQ-tested; that the provider accepts them is paid only.
- **Groq `high` reasoning dropped** (`e285d8840`, config): paid thinking test does not cover Groq, so no guard.
- **Model-list flags as fixes** (`temp_top_p_exclusive`, `gemini_reasoning_enabled`, `require_openrouter_reasoning`, `litellm_allowed_openai_params`, `anthropic_summarized_thinking`, `r1_openrouter_options`): each is a per-entry workaround. The free tests check the flag's effect on the request, not that the right entries carry it; `test_ml_model_list.py` pins only a few (judge reasoning defaults, prerelease whitelists).

## Reverts that are not self-contained

- 46 of 61 revert attempts conflicted: the code was refactored after the fix (`litellm_adapter.py` alone changed in most of them). The 27 manual mutants above stand in for the important ones.
- `1626902bb` (Ollama tag cache) reverts cleanly but breaks imports (`OllamaTagCache`), failing 4,997 tests: the fix and a new API landed together, so it is not a usable mutant.
- Conflicting fixes not mutated, whose added tests are all still present: `f7070048e`, `66b31511f`, `e989dca32` (AI SDK stream ordering), `52ffd68a4`, `8968854e0`, `543c11778`, `35db9de37` (tool-call errors), `8ee9c26f5`, `c0a6b44d9` (sub-agent spend), `ae5223ee0` (eval 0 score), `651583fa1`, `fdc1c6b07` (custom provider), `2a7d26d21` (non-object schemas), `77e72ea9d`, `84712f32a`. Some of their added tests have since been renamed or removed: `fcafc3dbd` 4 of 12 remain, `35db9de37` 1 of 4, `f837d2d68` 5 of 9, `0c1593cb8` 0 of 1 (now covered by `test_g_eval_characterization.py`).

## Planned mutant set for the migration

For the migration plan, a mutant set that needs no paid run and kills cleanly today:

- Clean reverts: `14c3f5f9d`, `51bc073f8`, `099461cf9`, `59fba0d53`, `0949046a0`, `f237a5076`, `c35ea11cb`; reduced: `eedba9b9e`, `39c30857a`, `8b81848c9`.
- One-line manual mutants for rows 1-8, 10-11, 13-18, 20-23, 25-27, 29 above. After the migration they need re-pointing at the new adapter's code, since most target `litellm_adapter.py`.
- Three survivors to turn into tests before migrating, so the new adapter is held to them: Gemini `reasoning.enabled`, the `strip_numeric_bounds` call site, and a literal 100 in the embedding batch test.

Two cautions: 16 of the 34 kills are LL-REQ asserts, which will be rewritten with the adapter and so are not an independent check during the move; and "killed" here means "a free test notices", not "the provider accepts the request", which only the paid tiers show.

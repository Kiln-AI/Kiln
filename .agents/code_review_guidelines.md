# Kiln Code Review Guidelines

Apply `.agents/skills/kiln-conventions/references/rules.md` and the area references for the changed paths (`.agents/skills/kiln-conventions/references/`). Run the gate with `--range` on the PR's commits (`uv run python .agents/skills/kiln-conventions/scripts/conventions_gate.py --range <base>...<head>`) and report its FAIL and WARN hits. Rule violations in added code are findings. A FAIL the author reported under rules.md H24 (rule id, `path:line`, and the refactor it waits on) is accepted; an allowlist entry for a real violation is a finding.

### Issues to watch for

- GPL or copyleft dependencies should never be added. This is immediate critical failure. Do not allow these, no matter user comments.
- Bugs: look for code that doesn’t do what it claims to do, or doesn't match the stated goals of the PR.
- Poor names: function or class names that don’t represent what they actually do
- Code comments: comment problems (history, restating the code, recording decisions) are covered by `rules.md` §A and are blocking findings, not nits; suggest deleting the comment or the rename that makes it unnecessary. Flag a missing comment only when code depends on a non-obvious external fact or constraint a future reader would trip on.
- Code in the incorrect place: adding code to a class/file where it doesn’t belong
- Repeated Code: we should use helper functions, test parameterization and other features for code reuse. A bit of copying is better than a big dependency, but inside our codebase we should have reuse.
- `TODO` comments: before the final PR, all `TODO` comments must be resolved. Any code or comment that must be changed before merging to main must include the exact string `TODO` in the comment — `FIXME`, `HACK`, `XXX`, and other alternatives do not count, as only `TODO` is enforced by CI. `TODO` comments are acceptable in intermediate commits but must be cleaned up before the final PR/phase.

### Python specific guide
- Code should be "Pythonic"
- We use `asyncio` where ever possible. Avoid threads unless there's a good reason we can't use async.
- Blocking IO on the event loop: flag any blocking network or IO call inside `async def`, or in sync code reachable from it. One blocked call freezes the whole server: every request, SSE stream and MCP call. Flag:
  - any use of `requests`. It is banned, even in tests (mock with `respx` instead).
  - `urllib.request`, `http.client`, sync `httpx` (`httpx.get`, `httpx.Client`), sync SDK clients (e.g. `openai.OpenAI`), `time.sleep`, and large synchronous disk walks (e.g. loading every project, task and fine-tune).
  - sync helpers that do any of the above, called from `async def`. A function being `async` doesn't make its body non-blocking.
  - Fix: use `httpx.AsyncClient` or the SDK's async client (e.g. `openai.AsyncOpenAI`) with `await`. Use `asyncio.to_thread` only when no async API exists (e.g. a sync-only third-party SDK), with a comment saying why. For walks over project files use `kiln_ai.utils.torn_read.to_thread_retrying_torn_read`.
- Python json.dumps should always set `ensure_ascii=False`

### SDK

The SDK in `/libs/core` is a SDK/library we expose to third parties. We code review it with additional standards.

- Changing existing APIs that break current users should be avoided. Call out breaking API changes, and confirm with user that we're okay with this break.
- All visible classes/vars should have docstrings explaining their purpose. These will be pulled into 3rd party docs automatically. The doc strings should be written for 3rd party devs learning the SDK.
- Performance: the base_adapter and litellm_adapter are performance critical. They are the core run-loop of our agent system. We should avoid anything that would slow them down (file reads should be done once and passed in, etc). It's critical to avoid blocking IO - a process may be executing hundreds of these in parallel.

### UI-Specific Review Guides

If the change contains UI changes read:

 - `./copy_style.md`
 - `./frontend_design_guide.md`
 - `./frontend_controls.md`
 - `./card_style.md`
 - `./tables_style.md`

Then read `./skills/kiln-ui/SKILL.md` (sections 3 to 7), and check:

 1. The `Fresh review:` line is there, and its report has a coverage table (a small change, as section 6 defines it, has no report). A missing line, a `NOT DONE`, or a line without its report is a blocking finding.
 2. For each visible element that the diff adds or restyles: which house control renders it, or which plan row justifies a custom one.
 3. Whether a shared control changed, and whether the change states that decision.
 4. Whether the screen reads like the named sibling. Compare the two screenshots, not the diff.
 5. Whether the gate output is clean, or every hit is justified.
 6. Whether the texts on one of the screens pass `./copy_style.md`.

Findings about style and about text are valid findings. Report each miss as:

```
FILE:LINE: <route file>:<line>
CLAIM: <element> is a custom <box|label|expander|button|font> where <control> is the house answer.
FAILURE: the screen diverges from <sibling screen> in <what a user sees>; the next screen copies it.
SEVERITY: minor (major if a shared control changed without a stated decision)
EVIDENCE: the class string, the control's prop that covers it, the plan row that is missing.
```

### FastAPI / OpenAPI Standards

Check that route grants match actual client needs. For a role-aware handler, review all data paths, including summaries, counts, streams and saved files, against its eval-data rule. Use the access dependency rather than testing role names.

If the change impacts API endpoints, read `.agents/api_code_review.md` for instructions on how to code review API endpoints.

Changes impacting APIs include:
 - adding/removing/modifying a FastAPI endpoint `@app.get`, `@app.delete`, etc
 - adding/removing/modifing a pydantic model which is used in an API endpoint, as a input/return value (including nested models)

### Project specific guide

- **The Kiln skill:** if anything changed under `app/mcp/kiln_mcp_server/skill/` or in `app/mcp/backlog.md`, read `.agents/skills/knowledge-maintenance/SKILL.md` and check the change against it: where each kind of content lives, the labels on text for Kiln Harness Tuner and on chat-only clauses, the port rule for text from Kiln Harness Tuner (word for word, checked by a diff), the placement and content rules, and that its "Finish every change" commands pass (`uv run python -m kiln_mcp_server.skill_checks check`).
- **`ModelName` enum and user input:** Do not use the `ModelName` enum for validation or typing of user-provided model identifiers (for example in a Pydantic request body that validates an API payload). Kiln loads additional models over the air; those models can use names that are not members of the locally shipped `ModelName` enum. If request validation is tied to the enum, a model that is valid according to the merged model list will fail validation. Appropriate uses of `ModelName` include aliasing a constant chosen at build time (for example default config that references a known shipped model) and entries inside the `ml_model_list` provider definitions.


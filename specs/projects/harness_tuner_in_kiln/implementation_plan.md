---
status: complete
---

# Implementation Plan: Harness Tuner in Kiln

The plan has two points where Kiln can ship. At the first, harness-tuner (HT) runs on its gateway. At the second, the gateway is gone. The work between them is on one branch, so main can ship at any time, with the gateway or without it.

"Spec phase" is the phase number of the [overview](project_overview.md) and the [functional spec](functional_spec.md).

## Phases

On main. Each phase merges on its own.

- [ ] Phase 1: **The move.** The trial run of HT's suite in the workspace first. Then HT's tree at one named commit, the workspace wiring, the lint fixes, the output function, the CI job and `checks.sh`, the docs. Spec phase 1. [move_and_packaging.md](components/move_and_packaging.md), sections 1 to 4.
- [ ] Phase 2: **The type check.** One commit: every diagnostic fixed, no change of behaviour. Spec phase 1b. [move_and_packaging.md](components/move_and_packaging.md), section 5.
- [ ] Phase 3: **Kiln APIs, measurement.** The fix of the exact test, the significance floor, the shared package `eval_measure`, `split` on the four summary routes, the detectability read, the paired comparison, `exclude_eval_sets` on the two run lists. Spec phase 2. [kiln_apis.md](components/kiln_apis.md), sections 2 to 5, 7, 8 and 12.
- [ ] Phase 4: **Kiln APIs, the rest.** The smell check, the skill bundle routes, the trace as text, the eval job without a judge for any judge kind. Then the generated files and the skill text for all of spec phase 2. [kiln_apis.md](components/kiln_apis.md), sections 6, 9 to 11, 13 and 14.
- [ ] Phase 5: **Roles in the API.** The role definitions, the declaration on every route with the test that fails the build, the guard, the shared helper, the handler rules, the memory tag rules. Spec phase 3. [roles.md](components/roles.md), sections 1 to 7 and 10, with their tests of section 12.
- [ ] Phase 6: **Roles on the MCP server.** The role URLs with `chat` as the default, the saved-files folders, the info route, the skill text, the README in `app/mcp`, the code review guidance, the release note. Spec phase 3. [roles.md](components/roles.md), sections 8, 9, 11 and 13, with their tests of section 12.

**Ship point A: with the gateway.** A Kiln release with the new APIs and the roles for every MCP client. HT is in the repository and runs on its gateway, as before. Phases 3 to 6 do not need phases 1 and 2, so they can go first or beside them.

On one branch. It merges only after phase 9 passes. No commit holds the gateway and the new path side by side.

- [ ] Phase 7: **Role files in Kiln's skill.** The sandbox check of the three agent CLIs first. Then the port of HT's role files to `references/client_guidance/harness_tuner/`, with the sentence diff and Kiln's skill checks. Spec phase 4, steps 1 and 3. [ht_on_kiln_mcp.md](components/ht_on_kiln_mcp.md), sections 1 and 3.
- [ ] Phase 8: **The switch.** The dispatch and the prompts go to the role URLs, with the loop code that takes the place of the gateway's rules and tools. The same change deletes the gateway and writes the role tests from its fence tests. Then the imports of shared code, and the removals. Spec phase 4, steps 2 and 4 to 6. [ht_on_kiln_mcp.md](components/ht_on_kiln_mcp.md), sections 2 and 4 to 9.
- [ ] Phase 9: **The check and the proof.** The coherence check, the audit against HT's core concepts, and the runs on the demo project by a person. The owner reads the record and decides. Then the branch merges. Spec phases 5 and 6. [ht_on_kiln_mcp.md](components/ht_on_kiln_mcp.md), sections 10 and 11.

**Ship point B: without the gateway.** If the proof fails and cannot be fixed, the branch does not merge, and Kiln keeps shipping from ship point A.

After ship point B, or after ship point A when the owner decides to stay on the gateway:

- [ ] Phase 10: **The launcher.** The trial builds first, then the owner chooses how Kiln's release runs HT. Then the launcher package `harness-tuner`, the build changes, and the Kiln release that holds HT. Last, by hand, the owner makes the old repository private. Spec phase 7. [move_and_packaging.md](components/move_and_packaging.md), sections 6 and 7.

## Notes

- A person does these steps, not an agent: the demo run of phase 1, the demo runs of phase 9, the choice of the mechanism in phase 10, the publish to PyPI, and the old repository made private.
- The warning check for the prompt generators is made at the merge of the branch (phase 9) and again at the end of the project (functional spec, section 8).

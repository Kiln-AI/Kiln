---
name: kiln-ui
description: Build or change anything a user sees under app/web_ui with Kiln's house controls, styles, and copy rules only. Invoke before touching any .svelte file or UI text in a .ts file, and before writing a spec, comp, or task that names a screen, dialog, card, form, button, header, or progress state, or that has UI text. Produces a component plan, a sibling-screen comparison, a gate run, a fresh review of every changed screen and its text, and a handback a reviewer can verify without looking at pixels.
allowed-tools: Read Grep Glob Bash
---

# kiln-ui: house controls or justify

Kiln screens are built from a small set of shared controls and DaisyUI classes. A screen assembled from Tailwind copied off a house control looks right in a screenshot and wrong next to the rest of the app, and the next screen copies it. Text goes wrong the same way: correct, and written like the docs. Three things prevent it: a plan that names the control and the text of each element before you code, the gate, and a review by someone who didn't build the screen.

For code structure (stores, API calls, module layout), also follow `kiln-conventions` → `references/web_ui.md` (`.agents/skills/kiln-conventions/references/web_ui.md`).

## 0. Read, every time

1. `.agents/copy_style.md`: every rule for text.
2. `.agents/frontend_design_guide.md`, `.agents/card_style.md`, and `.agents/tables_style.md`: every rule for looks and for buttons.
3. `.agents/frontend_controls.md`: the controls, and when each is the answer.

The rules are only there. This skill is how you work with them.

## 1. Reference screens

What "looks like Kiln" means: the Edit Task form (`routes/(app)/settings/edit_task/[project_id]/[task_id]/`), the Run page (`routes/(app)/run/+page.svelte`, including Rating and Feedback in `lib/ui/run_sidebar.svelte`), and the synthetic data flow (`routes/(app)/generate/[project_id]/[task_id]/synth_kiln_pro.svelte`). Do not take "house" from the nearest screen on your branch; take it from these. They are older than some controls and rules. Where a reference screen and a guide differ, such as on section titles, the guide wins.

## 2. Component plan, before code (required)

Write a component plan before the first edit (in the PR's Agentic PR Summary, or a `COMPONENT_PLAN.md` beside your notes; never committed to the app). One row per visible element on every screen state you touch:

```
| Element | House control used | Sibling screen it matches | Justification if custom |
|---|---|---|---|
| Step title "Case 3 of 10" | SettingsHeader | edit_task form section header | |
| Overview body | Output | run page Output block | |
| Agree / Disagree | rating.svelte classes | Rating and Feedback | |
| Hint under the reason box | Warning (default text_size) | eval_configs page advisory | |
```

Rules:
- No custom row without a justification that names the control you tried and the prop it lacks. "The control has no prop for X" is one; propose the prop as a separate shared-control change (section 4). "Looks better" and "the comp shows it" are not.
- List the states of each screen: empty, one item, many, selecting or editing, loading, error. For each, name the one primary button.
- Write each element's final text in its row, and check it against `copy_style.md` there.
- One row per screen for the gaps between sections: the container that owns them, and their values. The handback carries the measured distances next to the sibling's.
- Name ONE sibling screen the new screen must read like. The handback ships a side-by-side with it. If the task did not name the sibling, pick the nearest of the three reference screens and say so in the plan.
- A small change (section 6) needs one row for each text or element that it changes, and no states, gaps, or sibling.

## 3. When a spec, a comp, or the owner breaks a rule

The owner is whoever asked for the change.

- **An agent wrote it** in a spec or a comp, and the owner approved the whole: the rule holds, because nobody told them that it breaks one. Follow the guide where the difference is small. Where it isn't, show them both, name the rule, and ask.
- **The owner wrote it or decided it:** never change it without asking. Build it as they wrote it, and say in the handback which rule it breaks.

Until they answer, build what they asked for, and list the question in the handback. List what you changed on your own, too. Record the answer in the plan. If the owner keeps something that breaks a rule, also add it to that rule as an exception, the way `copy_style.md` has "View Eval": the next agent can't see your plan.

## 4. Shared controls are a separate change

Any change to a file under `lib/ui/`, `lib/components/`, `lib/utils/form_*`, `app_page.svelte`, or the shared synthetic-data components (`generate/[project_id]/[task_id]/kiln_pro_*.svelte`) is a change to every screen that uses the control. It is never folded into a feature change. It needs its own stated decision ("Warning gains prop X because Y"), its own commit, the list of call sites touched, and a review by the control's owner. A screen that was built from custom CSS often needs several: every hand-rolled element was a control that lacked something. Each is its own additive commit with a test that the existing render path is unchanged; never widen a control from a call site.

## 5. Gate, on the diff (required)

```
bash .agents/skills/kiln-ui/ui_gate.sh --range <base>..<tip>     # the branch's commits
bash .agents/skills/kiln-ui/ui_gate.sh --worktree                 # before committing, untracked files included
bash .agents/skills/kiln-ui/ui_gate.sh --files <file>...           # whole .svelte and .ts files
```

- FAIL: fix it. It stays only if it's a false hit, if a plan row names the prop that the control lacks (section 2), if it was there before and the screen isn't new or redesigned (list it in the handback), or if the owner decided it or still has to (section 3). Name it by file:line in the plan, with which of these it is.
- WARN: fix it, or give the reason in the plan. INFO hits are listed in the handback.
- The gate reads one line at a time, and finds only what a pattern can find. A clean run doesn't mean that the text is good or that the screen looks right. That's section 6.
- `ui_gate_allow.txt` is for house idioms already shipped on a reference screen. Do not add lines for the screen you are building.
- The three reference screens run at 0 FAIL.

## 6. Fresh review of the screens and the text (required)

Someone who didn't build the changed screens looks at each one in every state, and reads every word on it. Its builder can't: after an hour with a screen, everything on it seems obvious.

**Who:** a fresh subagent or session, with no other job. Give it `references/fresh_review.md` in this folder (the method and the form of its report), and only this:

- the screens, with their URL and route file, and the range of commits
- what each screen has to do, in a few lines
- how to reach a running app with data (the `playwright` skill)

Don't give it the component plan, your notes, or reasons for how things look, and don't tell it that something is approved.

**When:** after the gate is clean, for each change that a user can see. If the work has phases, review each phase's screens. At the end, compare only the names and the looks across all changed screens (steps 5 and 7 of the method).

**A small change** doesn't need this: one or two corrected texts or classes on one screen, with no new element or state, and no change to how a shared control looks. Its builder takes one screenshot of the changed state, reads the changed text with the title and the button beside it, and runs `wraps.js` (in this folder) on the page and the gate with `--files` on the changed file.

**What you do with the findings:**

- Text, classes, or the use of a house control: fix it now. Text inside a shared control gets its own commit, which names the other screens that show it.
- Old problems: on a new or redesigned screen, fix them in the same change; on any other change, list them in the handback.
- A new request to the server, a change to how a shared control works, a new name, a consent or legal text, or something the owner decided: don't build it. List it for the owner, with your recommendation.
- Reject a finding only with a reason, by file:line.
- Look at the changed states again after the fixes.

**The line in the handback.** One of these, always:

```
Fresh review: <n> screens in <n> states, <n> findings: <n> fixed, <n> for the owner, <n> rejected.
Fresh review: small change, checked by its builder: <file>.
Fresh review: NOT DONE, because <reason, such as no way to start a subagent here>.
```

If you can't start one, go through `references/fresh_review.md` yourself and fix what you find. The line stays `NOT DONE`. Put the brief for a fresh session in the handback: the screens with their URLs and route files, the range, and what each screen has to do.

`NOT DONE` means that someone still has to do it before the merge. What a reviewer of the diff checks is in `.agents/code_review_guidelines.md`.

## 7. Handback contract (the reviewer signs off on these, not on pixels)

The PR's Agentic PR Summary (never the human header above it) or the handback carries, in this order:
1. The component plan, final (every row resolved).
2. The gate output for `--range <base>..<tip>`, verbatim, with each FAIL/WARN mapped to a plan row.
3. The fresh review's line and its report, with what you did about each finding, and the old problems that you left.
4. A side-by-side screenshot: the new screen next to its named sibling, same window width. Not for a small change (section 6).
5. The list of shared controls touched (or "none"), each with the stated decision that authorised it.
6. For the owner: the questions, the texts of theirs that break a rule, and what you changed on your own (section 3).
7. Test counts and the usual checks.

A reviewer reads 1, 2, 3, and 5 before opening 4. A change whose gate output or fresh review is missing, or whose plan has an unjustified custom row, is not ready for review.

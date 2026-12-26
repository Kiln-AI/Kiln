---
status: complete
---

# Phase 6: Final Pass

## Overview

The three new end-to-end tests, the last search for old names and paths, and a screenshot for every line of `visual_review.md`. No screen changes.

`e2e` is `app/web_ui/tests/e2e`.

## Steps

### 1. One place for what the end-to-end tests share

`e2e/page_actions.ts` (new) has `FIRST_LOAD_TIMEOUT` and `pick(page, select, option)`. They move out of `run_configs_page.spec.ts` and `compare_page.spec.ts`. `eval_results_page.spec.ts` has the same timeout, and uses it too.

### 2. The three end-to-end tests

- `e2e/moved_pages.spec.ts` (new), one test for each of the six old paths, from one table: the heading of the new page, its path, and a query string that people use.
- `e2e/sidebar_navigation.spec.ts` (new), one test for each sidebar: wide (the Assistant panel is closed) and narrow (it's open).
- `e2e/run_configs_page.spec.ts`: from "Create an Eval" to the chart.

### 3. Old names and paths

The search in `architecture.md`, also for `/kiln_task/`, "Optimize" as the name of the list's page, "Fine Tune" as the name of the sidebar item, and Compare's charts. The redirects, the names inside the code, the API's paths, the copied articles in `references/docs/` and older specs stay. What's left to fix:

- `app/mcp/kiln_mcp_server/skill/references/knowledge/fine_tuning.md`: "Fine Tunes", the name in the sidebar, three times.
- `app/mcp/kiln_mcp_server/skill/references/client_guidance/chat/using_kiln_from_chat.md`: Compare has a table and a radar chart.
- `.agents/skills/playwright/references/seeded_project.md`: "Fine Tunes" in the list of screens.

The two skill files end with `skill_checks build`, as the `knowledge-maintenance` skill asks.

### 4. Screenshots

One image for each line of `visual_review.md`, in the scratchpad and not in the repo. Every state of a line is in its image. Real data where the sandbox can have it, and faked API responses only for what it can't, such as being logged in to Kiln. The boxes stay unticked.

## Tests

- Moved pages, for each old path: it opens the new page with its heading, the URL is the new path with the same query string, and Back goes to the page before the old link.
- Sidebar, wide and narrow: from Run, a click on each item in order opens its page. The items under Configs are clicked while they're unfolded. Assistant and Settings at the bottom are included, and Run at the end.
- Run Configs: a new task shows "Create an Eval" and no chart. The button opens Create Eval. Once run configs have scores, Configs in the sidebar opens the page with the chart and without the card.
- `skill_checks check` and `pytest app/mcp` for the skill.
- All of `checks.sh` and the whole Playwright suite.

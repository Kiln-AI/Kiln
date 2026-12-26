---
status: complete
---

# Phase 5: The Smaller Pages

## Overview

Sub-Agents gets its Task column, Add Tools its new layout, and the Assistant the Claude/Codex hint in place of its Beta badge. These are known feature changes 9 and 10, and the approved layout of Add Tools. The new names and the Synthetic Data button on Dataset are in already, from phases 1 and 2.

`(app)` is `app/web_ui/src/routes/(app)`, `lib` is `app/web_ui/src/lib`.

## Steps

### 1. Sub-Agents: `(app)/sub_agents/[project_id]/+page.svelte`

- A Task column between Name and When to Use It, with `task_name`.
- Task and When to Use It wrap to two lines, then cut off, with the full text in `title`. The name stays on one line, as today.
- The columns get the comp's proportions: `w-44 w-36 w-80 w-40 w-28`. Created At and Status are wide enough for "12/21/2026 10:00pm" and "Archived" when the Assistant panel is open.

### 2. Add Tools: `(app)/tools/[project_id]/add_tools/+page.svelte`

- Subtitle "Give your agents new abilities." The page is at most 1400px wide, like Tools and Sub-Agents.
- Two `OptionList`s, "Kiln Tools" and "Connect a Server". An option's id is the page it opens.
- "Example Tools": one bordered list, 256px wide. Each row is a button with a name, who made it and one text. The example data and its handlers stay.
- The texts are the comp's. An example's `description` also fills in the form on Local MCP, so Linux Sandbox keeps its long one for the form and gets a `short_description` for the list.
- Container queries on the page's content, not the window, because the Assistant panel narrows the page:

| Content | Layout |
|---|---|
| From 926px, as on Optimize | The cards in two columns, the list on their right |
| From 796px | The cards in two columns, the list under them |
| Below | One column: Kiln Tools, Connect a Server, Example Tools |

- 796px is where every card's text still fits on one line. Next to the list, that takes 1100px. Between 926px and 1100px some texts take two lines, so `two_line_descriptions` is on, and the rows line up.
- New icons in `lib/ui/icons/`: `cloud_icon`, `laptop_icon`, `search_icon`. The code icon is the one of code evals.

### 3. Assistant

- `lib/ui/kiln_copilot/connect_agent_hint.svelte` (new): "Or connect Claude/Codex to Kiln." The link opens `/settings/connect_agent`, which the file exports as `CONNECT_AGENT_HREF`.
- `(app)/assistant/chat_welcome.svelte`: no badge, and the hint under "Or just ask".
- `lib/ui/kiln_copilot/copilot_required_card.svelte` (shared control): a slot `below_buttons`, which renders nothing when it's empty. `assistant_pro_required.svelte` puts the hint in it. The other user, the evals builder, looks the same.
- `(app)/chat_bar.svelte`: in a small window the Assistant is a dialog over the page. It closes when the hint's page opens, or it would cover it.

### 4. Docs

`visual_review.md`: a line for the Assistant's dialog in a small window.

## Component plan

Siblings: Tools for the table, Add Data for the cards, Optimize for the layout. The page's grid owns the gaps on Add Tools: 48px around the list, 24px between the card columns, 32px when they stack, and 12px under a heading and between cards.

| Element | House control | Sibling | Custom |
|---|---|---|---|
| Table of sub-agents | Today's table | Tools | |
| Page title, subtitle, docs link | `AppPage` | Sub-Agents | |
| "Kiln Tools", "Connect a Server", "Example Tools" | `SettingsHeader` without its rule | Optimize | |
| Cards | `OptionList` | Add Data | |
| Example Tools | | Table frame, `rounded-lg border` | No control draws a list of rows with a name, an author and a text. `OptionList` draws one card per option. The comp shows it |
| Claude/Codex hint | | "Or just ask" on the welcome screen | One line of text with a `link` |

## Tests

- Sub-Agents `page.test.ts`: the five headers in order, the task's name, the full text of Task and When to Use It in `title`.
- Add Tools `page.test.ts` (new): every choice once and in order, where each of the six cards goes, an example opens Local MCP with its setup and the long description, Math Tools Demo turns the tools on and opens Tools, and an error says so and stays.
- `chat_welcome.test.ts` (new): the hint and its link under "Or just ask", no Beta badge, a suggestion still sends its prompt.
- `copilot_required_card.test.ts` (new): nothing below the buttons without the slot.
- Assistant `page.test.ts` and `chat_bar.test.ts` (new): the hint once, logged in and logged out, on the page, in the side panel and in the dialog. The dialog closes when the hint's page opens, and not for another page.
- Playwright: `tools-management` has the new names, and a card opens its page. `tools-kiln-task-servers` checks a listed sub-agent with its task.

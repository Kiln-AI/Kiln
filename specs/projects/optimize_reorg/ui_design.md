---
status: complete
---

# UI Design: Optimize Reorganization

What each page looks like. The comps in `comps/new/` are the reference. The states and texts are in `functional_spec.md`.

The owner has approved all of them: `run_configs`, `run_configs_no_scores`, `optimize`, `optimize_new_task`, `sub_agents`, `add_sub_agent`, `add_tools`, `dataset`, `assistant`, `assistant_signed_out` and `narrow_sidebar`.

Two known differences from the comps: they leave out the first breadcrumb ("Run Configs"), and the open Assistant panel in `narrow_sidebar` is missing the Claude/Codex hint.

The owner's first look at the built pages changed more: the sidebar's label "Run Configs", texts, section headers and empty states. Where they differ, this document and `functional_spec.md` are right, not the comps.

## Sidebar

**Wide.** Today's look, with the new order. The items nested under Run Configs keep today's smaller size and the line on their left. When they're folded away, Run Configs has a small gray arrow at its right end. The arrow isn't a separate button: clicking anywhere on Run Configs opens its page, and its items unfold.

**Narrow** (`narrow_sidebar`). One icon per item.

- When you're inside Run Configs, its seven icons show under it in a thin rounded frame, slightly smaller. The frame does the job of the line in the wide sidebar.
- It replaces today's divider and the tiny "OPTIMIZE" label. Optimize gets its own icon, like every other item.
- Every icon has its tooltip. Nested items use only their own name.

**Small window.** The slide-in menu shows the wide sidebar.

**Short window.** When the list doesn't fit, the sidebar scrolls as a whole, as today. The bottom items never cover the list.

**Icons.** Run Configs: the existing cube. Sub-Agents: a new one, three boxes in a small tree, in the same line style. The others keep theirs.

## Run Configs

`run_configs`, `run_configs_no_scores`

- Header: title, "Saved configs for running your task: model, prompt, tools, and more.", "Read the Docs", and the blue "Create Run Config".
- The chart's card, then the list, 24px apart. The chart's plot is 330px tall, so the list's title shows at 1440×900.
- With two or more run configs but without scores, the banner that Evals uses today takes the card's place, with the same chart drawing.
- With one run config, the list is alone on the page.
- With none, the page has the empty state of the other pages under Run Configs, with the sidebar's icon and one blue button. The header has no button then.

## Optimize

`optimize`, `optimize_new_task`

- **Section headers:** both sections have the app's standard one, above their cards, with 16px between them.
- **Harness Tuner section:** one card with a thin border and two columns, about 55% and 45%, with a line between them. Buttons sit at the bottom of each column, so they line up.
- **Narrow** (under 1024px of page width, such as with the Assistant panel open on a small laptop): the columns stack, left one first, and the line between them turns horizontal.
- **Steps:** a 24px circle, a title, one line of text, and a small button on the right when it's missing. The buttons have the same size. Done: green circle with a check. Missing: outlined circle with its number.
- **Commands:** today's read-only text block, with the blue button under it at full width.
- **Manual Tuning:** a grid of today's cards without the gray box behind them, and with their descriptions in the page's normal small text (`text-sm`): four in a row when there's room, then two, then one. Cards in a row have the same height.

### The experiment graphic

The one in the comps is a placeholder. The real one has to look like a piece cut from the Experiment Evolution page.

- Same squares, corner radius and colors, including squares that show two changes. Same black for the starting point. Same curves and line weights, drawn at 1.5 times the page's size.
- It tells one story, left to right: your agent today, a few experiments, two that merge, and two good endings.
- 10 to 14 squares. The lines that lead to the endings are dark. The dead ends are lighter, in the way the page dims them.
- Three labels, in the app's small gray text: "Today", "Best quality", "Cheapest".
- It scales down with the column, and never gets a scroll bar. It has one text for screen readers: "Experiments branch from your agent and merge into better versions."
- No animation.

It's the one item that needs a designer's eye. It's in `visual_review.md`, next to the real page.

## Sub-Agents

`sub_agents`, `add_sub_agent`

- The list uses today's table. The Task column sits between Name and When to Use It. Long texts wrap to two lines, then cut off, with the full text in a tooltip.
- The form is today's, one column, with the blue "Add Sub-Agent" across the bottom.

## Add Tools

`add_tools`

- Two columns of cards on the left, "Kiln Tools" and "Connect a Server", and a 256px bar on the right. The cards are the app's option list, with icons.
- **When it's narrow:** first the bar moves under the cards, then the two columns stack. The core choices always come first.
- The bar is one bordered list. Each row is a button with a name, who made it, and one line of text.

## Dataset

`dataset`: a gray "Generate Synthetic Data" button to the left of "Add Data". An empty dataset has neither in the header.

## Assistant

`assistant`, `assistant_signed_out`: small gray centered text with one link. In the side panel it's the same text and never pushes the message box off the screen.

## Design sprint: how people reach Compare

After the move, the word "Compare" isn't in the sidebar. So these ways in have to carry it.

**What changed the question:** the banner on Evals draws the Pareto chart, and today it opens the page that has it. After the move, it opens Compare without the chart, with one run config and an empty picker. That's the weakest state of the page, and it's not what the picture promises.

The owner chose **A**.

| Option | What it is | For | Against |
|---|---|---|---|
| **A. Point the banner at Run Configs** (`comps/compare_options/a_evals_banner.webp`) | The banner looks the same. It opens the page with the chart and the list, and Compare is one click further | The picture matches the page. People pick run configs first, so Compare opens with something to compare. The smallest change | One more click for someone who wants the table |
| **B. A button in the header of Evals** (`b_header_button.webp`) | "Compare Run Configs" next to "Create Eval", and no banner | The evals list starts higher. Same place on every page | Easier to miss than a banner. Opens the same weak state unless it also goes to Run Configs |
| **C. Tabs on Run Configs** (`c_tabs.webp`) | "Overview" and "Detailed Comparison" side by side | Both compare views in one place. The most visible | Moves Compare itself, with its path, breadcrumb and links. More than a re-org should do now |

A is one link, and it removes the weak landing. C is worth another look if people still don't find the detailed view.

## House controls

| Element | Control |
|---|---|
| Page headers, breadcrumbs, header buttons | `AppPage` |
| Headers of the sections on Optimize | `SettingsHeader` |
| Run Configs without run configs | `Intro` |
| Card shown before there are scores, banner on Evals | `Banner` |
| Commands | `Output` |
| Choices on Add Tools | `OptionList` |
| Done and missing steps, the two-column card, the graphic, the example bar | New markup. No house control draws them. The plan for each goes into the phase's component plan, as the `kiln-ui` skill asks |

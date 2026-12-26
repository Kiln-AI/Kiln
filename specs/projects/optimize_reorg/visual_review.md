# Visual Review Checklist

Everything this project changes on screen, for a person to look at in the final version.

- **Nothing ships while a box is unticked.** Every visible change gets at least one human look, side effects included.
- **Only a person ticks a box.** An agent can add a line, or prepare a screenshot for it. It never ticks one.
- **The list grows during the build.** Each phase adds a line for everything visible it changed, before the phase is done.
- **A ticked box gets unticked** when a later phase changes that screen again.

## Sidebar

- [ ] Wide sidebar: each main item, highlighted on its own page
- [ ] Wide sidebar: Configs unfolds when you're inside it, and folds when you leave
- [ ] Wide sidebar: each of the seven nested items, highlighted on its own page and on its sub-pages
- [ ] **Narrow sidebar** (open the Assistant panel): same items and order, icons, tooltips, highlight, and how the nested items show
- [ ] Small window: the menu that slides in, opened, scrolled and closed
- [ ] Short window with Configs unfolded: Assistant and Settings at the bottom don't cover or squeeze the list
- [ ] "Update Available" item, in both sidebars
- [ ] Jobs item with a job running, in both sidebars

## Breadcrumbs and page links

About 40 pages start their breadcrumb with "Optimize" today.

- [ ] One list page and one detail page in each of: Prompts, Models, Tools, Sub-Agents, Skills, Docs & Search, Fine Tunes
- [ ] Compare, Experiment Evolution, the run config page, and Create Run Config
- [ ] Where you land after creating a run config from Models, Prompts and Skills

## Run Configs

- [ ] A few run configs with scores
- [ ] 50 or more run configs, in the chart and the list
- [ ] Run configs with no evals, and a task with no run configs
- [ ] Very long names, and a run config that is a single MCP tool
- [ ] Selecting: none, one, two, and the maximum
- [ ] Chart: the hover card, both axis menus, log scale, and the "detailed comparison view" link
- [ ] Narrow window, and with the Assistant panel open
- [ ] Loading and error states

## Compare

- [ ] The page without the chart: filters, radar chart and table
- [ ] Opened with nothing selected, from the Evals banner and from the link on the chart
- [ ] The button to Experiment Evolution, with its new name
- [ ] The Compare banner on the Evals page

## Optimize

- [ ] Ready to tune
- [ ] New task, with both steps missing, then with only one missing
- [ ] No run config has a parent: "View Experiment Evolution" is hidden
- [ ] **The experiment graphic, next to the real Experiment Evolution page**: same colors, same style, good enough to ship
- [ ] The command box with long IDs, and after "Copy Commands"
- [ ] The seven Manual Tuning cards, and the page each one opens
- [ ] Narrow window, and with the Assistant panel open

## Experiment Evolution

- [ ] The page title and the empty state
- [ ] The "Show in…" menu item on a run config

## Sub-Agents

- [ ] The list, with an archived one and a long "When to Use It"
- [ ] The empty list
- [ ] Add Sub-Agent: empty, filled in, and with an error
- [ ] The page of one sub-agent
- [ ] Their row in the Tools list
- [ ] Their group in the tool picker on the Run page, with and without sub-agents

## Add Tools

- [ ] First screen on a laptop: all six core choices show without scrolling
- [ ] Narrow window: where the Example Tools bar goes
- [ ] Every card and every example opens the right page, with its setup filled in

## Assistant

The side panel shows the same screens as the Assistant page, so a change to one changes both.

- [ ] Assistant page, logged in: no Beta badge, the Claude/Codex hint
- [ ] Assistant page, logged out
- [ ] Assistant side panel, logged in and logged out

## Old links

- [ ] One old link for each page that moved lands on the new page, with no flash of an error
- [ ] An old Compare link still shows the run configs it names

## Outside the app

- [ ] Harness Tuner: the text that names the graph, and every link into Kiln
- [ ] The Harness Tuner README: the text and the screenshot of the graph
- [ ] The Kiln skill: names and links

## Browsers

- [ ] One pass over the pages above in Safari
- [ ] One pass in Chrome

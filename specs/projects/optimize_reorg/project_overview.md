---
status: complete
---

# Optimize Reorganization

Reorganize Kiln's sidebar and pages, so that people find our best screens.

## Read this first: this is a re-org

This project moves pages, changes the sidebar, and changes titles and labels. **It doesn't change how any feature works.**

- **Everything keeps working as it does today.** A page, list, form or chart that moves keeps its columns, sorting, options, actions, defaults and states.
- **The only exceptions are tagged [KNOWN FEATURE CHANGE].** Don't read anything without that tag as a request to change what something does. All of them are listed in one table below. If a change isn't in it, it's out of scope.
- **The comps in `comps/new/` are the approved designs.** Build the pages to look like them. They don't approve a change in behavior: only the tag does.
- **When in doubt, keep today's behavior and ask.**
- **Don't fix or improve things on the way.** Write the idea down for the owner instead.

This holds for every document and phase plan of this project.

## Problems

- **Compare is hard to find**, and it's one of our most important screens.
- **Compare mixes two things.** The tag filter and the choice of run configs apply to the radar chart and the table. The Compare Metrics chart ignores both, and shows every run config.
- **Evals, Optimize, Compare and the levers (prompts, models, tools and so on) overlap.**
- **The list of run configs is very important, and people don't look for it on Optimize.**
- **The app is built for manual optimization.** Harness Tuner, our main and best optimizer, isn't mentioned anywhere in the web app.
- **The Optimize homepage is weak.** The strategies push everything else down.

## Sidebar

| Item | Opens | Change |
|---|---|---|
| Run | Run | None |
| **Run Configs** | Run Configs | New item. Nested under it: Prompts, Models, Tools, Sub-Agents, Skills, Docs & Search, Fine Tunes |
| Evals | Evals | None |
| Optimize | Optimize | Nothing is nested under it anymore |
| Dataset | Dataset | Moves down. Synthetic Data moves in here, see below |
| Assistant | Assistant | Moves to the bottom, above Settings |
| Settings | Settings | None |

- The items nested under Run Configs show while you're inside it, and fold away when you're elsewhere.
- Compare has no sidebar item. People get to it from Run Configs and from Evals.
- The narrow sidebar, which shows when the Assistant panel is open, follows the same structure. So does the slide-in menu in a small window.
- The sidebar says "Run Configs", like the page. Everywhere else the name stays "run config".
- The Jobs and Update Available items stay.

## What moves

| What | From | To |
|---|---|---|
| List of run configs, with its Compare and Create Run Config buttons | Optimize | Run Configs |
| Compare Metrics chart | Compare | Top of Run Configs, above the list |
| The page of one run config, and Create Run Config | Under Optimize | Under Run Configs |
| Prompts, Models, Tools, Skills, Docs & Search, Fine Tunes | Under Optimize | Under Run Configs |
| List of Kiln tasks as tools, its add page and its detail page | Under Tools | Sub-Agents, under Run Configs |
| Synthetic Data | Sidebar, under Optimize | A button at the top of Dataset |

- **Sub-agents also stay in the Tools list and on Add Tools**, as today. Those entries open the Sub-Agents pages.
- **Compare keeps everything else**: its filters, radar chart and table. The Compare banner stays on Evals only, and opens Run Configs (feature change 11).
- **Paths move to match, and every old path redirects** to its new one, for good. A redirect keeps the query string. Old links live on in chats, reports, bookmarks and older Harness Tuner versions. Pages whose path is already at the top level (such as `/prompts`) keep it, and so does Compare.
- **Breadcrumbs match the sidebar.** About 40 pages start with "Optimize" today. They start with "Run Configs" instead.

## What gets a new name

| Today | New |
|---|---|
| "Run Configuration", on screens | "Run Config", everywhere |
| "Documents & Search" and "Model Library", the page titles | "Docs & Search" and "Models", as in the sidebar |
| "Compare Metrics", the chart | "Compare Overview". Subtitle: "Weigh quality against cost and speed. Compare in Detail". The last three words are a link to Compare |
| "Experiment Lineage", "experiment history" (app), "experiment graph" (Harness Tuner) | "Experiment Evolution", everywhere, including the Kiln skill. The dialog with a run config's relatives is "Parents and Children" |
| "Manage Kiln Tasks as Tools", the list page | "Sub-Agents" |
| "Create Tool from Kiln Task", the add page | "Add Sub-Agent". Subtitle: "Allow your tasks to call another task, as a sub-agent." |
| "Kiln Task as Tool", on Add Tools and on the detail page | "Kiln Task as Sub-Agent" on Add Tools, "Sub-Agent" on the detail page |
| "Kiln Tasks as Tools", in the Tools list and the tool picker | "Kiln Tasks as Sub-Agents" |
| "Tool Name" and "Tool Description", in the sub-agent list, form and detail page | "Name" and "When to Use It" |
| "Optimization Strategies" | "Manual Tuning" |
| "Compare Models", the card on Optimize | "Try Other Models" |
| "Input Transformer" | "Input Transform" |
| "Beta", on the Assistant | Removed |

## Approved designs

The owner has approved every design here. Each one names its comp in `comps/new/`.

### Run Configs: `run_configs.webp`

- The chart is at the top, and the list is below it. The chart is a bit shorter than today, so the list starts on the first screen.
- The chart keeps its default Y axis, the `core` tag. That's a decision: it must be stable, and show what the user cares about, not what has the most results.
- The list is today's list, with the same columns, sorting, stars, row menu and Compare button. Its title is "All Run Configs".
- "Create Run Config" moves to the top right. There's no Experiment Evolution button. The small text link to it above the list stays, when there's something to see there.

### Optimize: `optimize.webp`, `optimize_new_task.webp`

- The top half is Harness Tuner.
  - Left: what the tuner is, the experiment graphic, and the two grey buttons.
  - Right: "Ready to Tune", with what the tuner will use, the commands, and "Copy Commands". When something is missing, the steps to set it up show there instead.
- "Manual Tuning" is below, with one card for each of the seven items nested under Run Configs. The cards keep their score bars. There's no list of run configs.

### Sub-Agents: `sub_agents.webp`, `add_sub_agent.webp`

- The list has the columns Name, Task, When to Use It, Created At and Status. The ID stays under each name, because names aren't unique. The blue button is "Add Sub-Agent".
- The add page is today's form, with the new labels. It says "your tasks", not "this task", because a sub-agent belongs to the project and any of its tasks can use it.

### Add Tools: `add_tools.webp`

The same choices as today, each shown once, and each opening what it opens today.

- Left, all on the first screen: "Kiln Tools" (Search Tool (RAG), Code Tool, Kiln Task as Sub-Agent) and "Connect a Server" (Remote MCP Server, Local MCP Server, OpenEnv Server).
- Right, "Example Tools": Linux Sandbox, Web Search & Scrape, Run Python Code, Memory, Math Tools Demo.

### Assistant: `assistant.webp`, `assistant_signed_out.webp`

- No Beta badge, and a way to use Kiln from Claude or Codex on both screens. The side panel shows the same screens.

## Known feature changes

This is the full list. The owner has approved all of them.

| # | Where | [KNOWN FEATURE CHANGE] |
|---|---|---|
| 1 | Optimize | **The Harness Tuner section is new.** It says what the tuner is, and shows the commands to install and start it, with this project and task filled in |
| 2 | Optimize | **A graphic of an experiment graph**, in that section. The one in the comps is a placeholder. We expect higher quality, and a close match to the real Experiment Evolution page: small squares, colored by what changed (`CHANGE_KIND_COLORS` in `lib/utils/lineage/lineage_glyph.ts`) |
| 3 | Optimize | **Two grey buttons**, in that section. "Docs & Demo" opens the [Harness Tuner README](https://github.com/Kiln-AI/Kiln/tree/main/app/harness-tuner#readme) in a new window for now, with a `TODO` in the code to change it once there's a docs page. "View Experiment Evolution" shows only when at least one run config has a parent |
| 4 | Optimize | **Setup steps for a task that isn't ready to tune.** Harness Tuner needs a run config, and an active eval with a judge. When one is missing, the section shows both as steps, with a button on each missing one, in place of the commands. Older versions of Harness Tuner send people here to create a run config |
| 5 | Optimize | **"Add Tools" and "Add Sub-Agents" under Manual Tuning open the Tools and Sub-Agents pages in Kiln.** Today they open the docs site. The other five cards keep today's links |
| 6 | Run Configs | **The chart is hidden until two run configs have scores.** "Compare Your Run Configs" shows in its place, with a button to the next step, with the chart drawing that the banner on Evals uses. With one run config, that and the Compare button are hidden too. With none, the page only has an empty state that explains run configs and creates one |
| 7 | Run Configs | **Up to 10 run configs can be selected to compare**, not 6. Compare already takes 10 |
| 8 | Compare | **Hiding an eval no longer affects the chart.** It does today, while both are on one page |
| 9 | Sub-Agents | **The list gets a Task column.** The API already returns it |
| 10 | Assistant | **A way to use Kiln from your own agent**, which opens Settings → Connect Your Agent. The login screen gives two equal choices: "Connect Your Agent" first, then "Kiln Assistant". The welcome screen has one line, "Also in Claude, Codex" |
| 11 | Evals | **The Compare banner opens Run Configs**, not Compare. It draws the chart, and that's where the chart is now. Its look stays |
| 12 | Run Configs, Compare | **Links to Experiment Evolution only show when a run config has a parent.** Without one, that page is empty. Optimize does the same |
| 13 | Run Configs | **Compare shows from two selected run configs**, not from one. One alone opens a page with nothing to compare |
| 14 | Sub-Agents | **"Add Sub-Agent" shows at the end of the form once a task is picked.** Before that, it can't work |

## How people reach Compare

From the Compare button on the list of run configs, the link on the chart, and the banner on Evals, which opens Run Configs. The design sprint at the end of `ui_design.md` has the options that were considered. Compare's breadcrumb says Run Configs or Evals, depending on where you came from.

## Out of scope

- **A Home page.** It's the next project, see `home_page_ideas.md`.
- Running or watching Harness Tuner from the app.
- Scores, cost and latency in the list of run configs, and checkboxes that always show there. The owner decided to leave both out.
- Showing eval cases in Dataset.
- What Compare shows when it's opened without a selection.
- What happens after you add a sub-agent.
- Performance claims for Harness Tuner, such as "2.5x".

## Timing

The Compare Metrics chart hasn't been released yet. If it moves before the next release, no link that a released version made will break.

## Considered and dropped

| Idea | Why not |
|---|---|
| The chart on the Optimize homepage | Someone who looks for it under "Compare" won't find it, and Optimize no longer lists run configs |
| Compare in the sidebar, on its own or nested | On its own it overlaps with the other pages. As a single nested item that's always expanded, it looks wrong |
| Run configs inside Optimize, or Optimize inside Run Configs | People don't look for run configs in Optimize. The other way around, a core pillar becomes a button |
| "Build", "Library" or "Agent Configs" as the name | "Build" reads as a second way to optimize, "Library" splits the parts from the run configs they make up, and "Agent Configs" means renaming "run config" everywhere |
| "Config", singular | It reads like app settings, next to Settings |
| "Tools & Subagents" as one item | People look for sub-agents by name |
| Dataset nested under Run | Data also comes from Synthetic Data and feeds evals |

## Files

| File or folder | What it holds |
|---|---|
| `visual_review.md` | What a person must look at before this ships |
| `home_page_ideas.md` | Notes for the Home page, a later project |
| `comps/new/` | The approved designs |
| `comps/compare_options/` | The options from the design sprint |
| `comps/today/` | Optimize, Evals and Compare before this project |
| `comps/explored/` | An earlier idea for the Optimize homepage. Not chosen |

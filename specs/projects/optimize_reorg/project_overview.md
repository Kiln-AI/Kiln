---
status: draft
---

# Optimize Reorganization

Rethink how Kiln is organized, so that people find our best screens, and get from a bare task to a better agent.

**Agreed** sections record what the owner decided. **Proposed** marks an idea that nobody has confirmed yet. **Open** lists what still needs a decision. The comps are in `comps/new/`.

## Problems

- **Compare is hard to find.** It's one of the most important screens we have. Its only ways in are a banner on the Evals page and a button below the fold on Optimize.
- **There are two great compare views, and they don't belong on one page as they are.** The filters at the top of Compare apply to the radar chart and the table. The Compare Metrics chart (the Pareto front) ignores them: it shows every run config of the task.
- **Evals, Optimize, Compare and the levers overlap.** Evals and Optimize are our two core pillars, but evals are used to optimize, and building and comparing are both part of optimizing.
- **The app is built for manual optimization.** The sidebar and the Optimize homepage list every lever: prompts, models, tools and so on. Harness Tuner, our main and best optimizer, isn't mentioned anywhere in the web app.
- **The Optimize homepage is weak.** "Optimization Strategies" is huge, pushes everything else down, and is poor next to the rest of our UI. The list of run configs is very important, and people don't expect to find it here.
- **It has to work at both ends.** A new user has no evals and no run configs. A team of power users has many of each.
- **Most people never get to a comparison.** Going from only a task to evals, data and run configs is too hard, and nothing in the app shows the way.

## Agreed: structure

Each page has one job.

| Sidebar item | Job | Holds |
|---|---|---|
| Home | What to do next | Its own design discussion, see Open |
| Run | Try the task | Today's Run page |
| **Configs** | What my agent is made of | The Run Configs page. Nested: Prompts, Models, Tools, Sub-Agents, Skills, Docs & Search, Fine Tunes |
| **Evals** | How good it is | Today's Evals page, with the Compare banner |
| **Optimize** | Make it better | Harness Tuner, then Manual Tuning |
| Dataset | What examples I have | Today's Dataset page |
| Assistant, Settings | | At the bottom, Assistant above Settings |

- A run config is made of parts: one prompt, one model, and its tools and skills. So the list of run configs is the root page, and its parts are nested under it.
- The nested items show while you're inside Configs, and fold away when you're elsewhere.
- **Compare has no sidebar item.** People get to it from Run Configs and from Evals. A single nested item that is always expanded was tried, and looks wrong.
- **The narrow sidebar follows the same structure.** It shows when the Assistant panel is open.
- "Configs" is only the sidebar label. Everywhere else the name stays "run config", so nothing is renamed in the app, Harness Tuner or the Kiln skill.
- Routes move to match the new structure, and every old path redirects to its new one. A redirect keeps the query string, because a Compare link names its run configs there. The redirects stay for good: Harness Tuner is installed separately from the app, so older versions of it keep opening the old paths.

## Agreed: pages

### Run Configs

Comp: `run_configs.webp`

- **The Pareto chart is at the top**, above the list. Both show every run config of the task.
- The chart is renamed from "Compare Metrics" to **"Compare Overview"**. Its subtitle is "Use the detailed comparison view for analysis.", where "detailed comparison view" links to Compare. The wording can still be polished.
- The chart is shorter than today's, so the list starts on the first screen.
- The chart keeps its default Y axis: the `core` tag. It must be stable, and show what the user cares about, not what has the most results. When fewer than two run configs have a `core` score, it falls back to the score that most of them have, as today.
- The list is "All Run Configs": Name, Prompt, Model, the score on the chart's Y axis, Cost, Latency and Created At. Select some, then "Compare N" opens them in Compare.
- "Create Run Config" is the main button. There's no Experiment Evolution button here.

### Compare

- Keeps the radar chart and the table. The Compare Overview chart leaves this page, so the filters at the top apply to everything on it.
- The Compare banner stays on the Evals page only. Optimize doesn't get a copy.

### Optimize

Comps: `optimize.webp`, `optimize_new_task.webp`

- **The top half is Harness Tuner.**
  - Left: what it is, a small graphic of an experiment graph, and two grey buttons.
    - "Docs & Demo" opens the docs in a new browser window.
    - "View Experiment Evolution" shows only when at least one run config has a parent.
  - Right: what the tuner needs from this task, and the commands to install and start it, with this project and task filled in. A new task gets the missing steps instead (a run config, an eval with a judge), each with a button.
- **The graphic in the comps is a placeholder.** We expect higher quality in the real one, and a closer match to the colors and style of the real Experiment Evolution page. That page draws small squares, colored by what changed (`CHANGE_KIND_COLORS` in `lib/utils/lineage/lineage_glyph.ts`).
- **No performance claims** such as "2.5x" or "6x" on the page.
- **Below is "Manual Tuning"**: one card for each of the seven items nested under Configs, linking to its page. The cards keep their score bars.
- There's no list of run configs on this page.

### Experiment Evolution

- "Experiment Lineage" is renamed to **"Experiment Evolution"**, everywhere.
- That covers all three names in use today: "Experiment Lineage" and "experiment history" in the app, and "experiment graph" in Harness Tuner. The Kiln skill names it too.

### Sub-Agents

Comps: `sub_agents.webp`, `add_sub_agent.webp`

- **The list** shows the Kiln tasks that are set up as tools, like the Tools list but only those. Columns: Name, Task, When to Use It, Created At, Status. The blue button is "Add Sub-Agent".
- **The add page** is today's "Create Tool from Kiln Task" page, moved under Sub-Agents. Title: "Add Sub-Agent". Subtitle: "Allow your tasks to call another task, as a sub-agent." It says "your tasks", not "this task", because a sub-agent belongs to the project and any of its tasks can use it. Fields: Task, Run Configuration, Name, When to Use It.
- **Sub-agents also stay in the Tools list**, as they do today. The entry on Add Tools stays too, and opens this add page. It's renamed from "Kiln Task as Tool" to **"Kiln Task as Sub-Agent"**.

### Add Tools

Comp: `add_tools.webp`

Today third-party tools push the core choices below the fold, and Search Tool, Kiln Task as Tool and Code Tool each appear twice.

- **Left: the core choices**, all on the first screen. "Kiln Tools": Search Tool (RAG), Code Tool, Kiln Task as Sub-Agent. "Connect a Server": Remote MCP Server, Local MCP Server, OpenEnv Server.
- **Right: an "Example Tools" bar**: Linux Sandbox, Web Search & Scrape, Run Python Code, Memory, Math Tools Demo.
- Nothing appears twice.

### Assistant

Comps: `assistant.webp`, `assistant_signed_out.webp`

- Remove the "Beta" badge.
- The Assistant homepage gets the hint "Or connect Claude/Codex to Kiln", which links to Settings → Connect Your Agent.

## Agreed: nothing ships unseen

`visual_review.md` lists every visible change, for a person to look at in the final version. Side effects count, such as the narrow sidebar. Each phase adds what it changed, and nothing ships while a box is unticked.

## Proposed, not confirmed

- **Compare never opens empty.** Opened without a selection, it's one column and an empty picker today. It could start with the default run config and the best-scoring other one. This covers both the Evals banner and the link on the chart.
- **Select up to 10 run configs in the list.** Compare takes 10, but the list stops at 6 today.
- **Hide the chart until two run configs have scores**, and lead with "create an eval" instead. This depends on the first-run design below.
- **"Compare Models" on Optimize becomes "Try Other Models"**, because the card opens the list of models. The comps show this.
- **The Assistant hint also shows on the login screen.** The comps show this.
- **Say on Optimize where Harness Tuner runs:** Apple silicon Macs, Linux, and Windows inside WSL 2.
- **A part's page shows which run configs use it**, and how they score.
- **Use the new sub-agent name everywhere.** The Tools list and the tool picker say "Kiln Tasks as Tools", and the detail page says "Kiln Task as Tool". They would become "Kiln Tasks as Sub-Agents" and "Sub-Agent".
- **Synthetic Data moves into Dataset.** It's a sidebar item under Optimize today, and the new sidebar has no item for it.

## Open

1. **Home, and the path from a bare task to the first comparison.** Most users never get to evals, data and run configs, and they should. This gets its own discussion. It includes what each page shows before there's data, and whether the fast path can require Kiln Pro (the builder that writes evals does). Our usage events should show where people stop.
2. **Does Dataset also show eval cases?** It lists only saved runs today. Evals can also keep test cases in a separate store, which no screen lists.
3. **Where "Docs & Demo" goes.** We found no Harness Tuner page on docs.kiln.app. The README on GitHub has both the docs and the demo video.

## Queue: P2, to settle before the spec is done

- **Make Compare easy to reach from Run Configs and from Evals.** Moving the run configs out of Optimize already helps. The Evals banner is okay now, and could be better. Compare's breadcrumb and highlighted sidebar item are part of this.
- **What happens after you add a sub-agent.** It does nothing until a run config includes it, and the app doesn't say so.

## Keep in mind

- A run config can also be a single MCP tool, with no prompt or model. The list must handle that.
- Tools, sub-agents, skills and docs belong to the project, so a change to one affects other tasks. Nesting them under a task's Configs makes that easier to miss.
- About 40 pages start their breadcrumb with "Optimize" today. The ones nested under Configs have to change with the sidebar.
- The Assistant side panel shows the same screens as the Assistant page. The Beta badge and the hint change in both.
- Harness Tuner's link for "create a run config" opens Optimize. Older versions keep doing that, and land on the setup steps there.
- Every number on Compare and in the chart comes from eval runs, even cost and latency.

## Considered and dropped

| Idea | Why not |
|---|---|
| The Pareto chart on the Optimize homepage | Someone who looks for it under "Compare" won't find it, and Optimize no longer lists run configs |
| Compare as its own sidebar item, or nested under Optimize or Evals | It overlaps with the other pages, or is a single nested item |
| Run configs inside Optimize, or Optimize inside Run Configs | People don't look for run configs in Optimize. The other way around, a core pillar becomes a button |
| "Build" or "Library" for the levers | "Build" reads as a second way to optimize. The parts belong with the run configs they make up |
| "Agent Configs" as the name | It would mean renaming "run config" everywhere |
| "Config", singular, in the sidebar | It reads like app settings, next to Settings |
| Dataset nested under Run | Data also comes from Synthetic Data and feeds evals, and a new user who needs data won't look under Run |
| "Tools & Subagents" as one item | People look for sub-agents by name |
| Harness Tuner as the first card in a side-scrolling row | It now has the top half of the page |

## Out of scope

- Running or watching Harness Tuner from the app. A tuner GUI stays in the backlog.

## Timing

The Compare Metrics chart hasn't been released yet. If it moves before the next release, no link that a released version made will break.

## Reference material in this folder

| File or folder | What it holds |
|---|---|
| `visual_review.md` | The checklist for the human visual review |
| `comps/new/` | The pages above |
| `comps/today/` | Optimize, Evals, and Compare opened with no selection, before this project |
| `comps/explored/` | An earlier idea for the Optimize homepage, with the chart on it. Not chosen |

The comps use generated data and mostly the real components. They're rough: the text of this spec wins where they differ.

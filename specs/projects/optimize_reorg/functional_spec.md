---
status: complete
---

# Functional Spec: Optimize Reorganization

`project_overview.md` has the policy, the approved designs and the full list of feature changes. This document adds the exact behavior.

**The policy comes first:** this is a re-org. Everything that moves keeps working as it does today. The only changes in behavior are the ones tagged **[KNOWN FEATURE CHANGE]**, and each number here matches the overview's table. If this document seems to ask for any other change in behavior, that's a mistake in this document. Keep today's behavior and ask.

## Sidebar

From top to bottom:

1. Run
2. Run Configs, with Prompts, Models, Tools, Sub-Agents, Skills, Docs & Search and Fine Tunes nested under it
3. Evals
4. Optimize
5. Dataset
6. At the bottom: the progress widgets, App Update Available, Jobs, Assistant, Settings

- **Run Configs opens the page of that name.**
- **The nested items show** on Run Configs, on any page of a nested item, and on the pages under those. Everywhere else they're folded away, and Run Configs has a small arrow.
- **One item is highlighted at a time.** On a page of a nested item, that item is highlighted and Run Configs isn't.
- **Synthetic Data pages** highlight Dataset.
- **Compare** keeps today's highlight: Evals.
- **The narrow sidebar** has the same items, order, folding and highlight. It shows icons, with the name in a tooltip. "App Update Available" stays a dot on Settings there.
- When the progress widgets, App Update Available and Jobs show doesn't change.

## Paths

Only pages whose place changed get a new path. The pages of Prompts, Models, Tools, Skills, Docs & Search, Fine Tunes and Synthetic Data are already at the top level (such as `/prompts/…`), so they keep their paths. So does Compare: it's still one of the Evals pages, and links to it are everywhere.

`{p}` is the project and `{t}` the task.

| Page | Old path | New path |
|---|---|---|
| Run Configs | (was on `/optimize/{p}/{t}`) | `/run_configs/{p}/{t}` |
| Create Run Config | `/optimize/{p}/{t}/run_config/create` | `/run_configs/{p}/{t}/create` |
| One run config | `/optimize/{p}/{t}/run_config/{id}` | `/run_configs/{p}/{t}/{id}` |
| Experiment Evolution | `/optimize/{p}/{t}/experiment_lineage` | `/optimize/{p}/{t}/experiment_evolution` |
| Sub-Agents | `/tools/{p}/kiln_task_tools` | `/sub_agents/{p}` |
| Add Sub-Agent | `/tools/{p}/add_tools/kiln_task` | `/sub_agents/{p}/add` |
| One sub-agent | `/tools/{p}/kiln_task/{id}` | `/sub_agents/{p}/{id}` |

- **Every old path redirects** to its new path, and keeps the query string. The redirects stay for good. Old links live on in chats, reports, bookmarks and older Harness Tuner versions.
- After a redirect, Back goes to the page before the old link, not to the old link.
- `/optimize/{p}/{t}` still opens Optimize. An old link to it that meant "the list of run configs" lands on Optimize, one click from the list.
- **Kiln never uses an old path itself.** Every link in the app, Harness Tuner and the Kiln skill is updated.

### Links that carry `from`

- **Compare** shows Run Configs in its breadcrumb when `from` is `run_configs`, or `optimize` in an older link. Otherwise it shows Evals. New links use `run_configs`.
- **Prompts and Skills:** `from=optimize` also decides where you go after you save a prompt or a skill. It stays exactly as it is.

## Breadcrumbs

- Every page nested under Run Configs that starts its breadcrumb with "Optimize" today starts it with **"Run Configs"** instead, and links there. That's about 40 pages. The rest of each breadcrumb stays.
- The page of one run config: Run Configs. The Create Run Config page keeps today's: Models or Prompts when you came from there, else none.
- Experiment Evolution: Optimize.
- Add Sub-Agent and one sub-agent: Run Configs, Sub-Agents.
- The main Synthetic Data page: Dataset. It has no breadcrumb today, and is no longer in the sidebar.

## Pages

### Run Configs

Title "Run Configs", subtitle "Saved configs for running your task: model, prompt, tools, and more."

The chart, then the list.

**The list** is today's list from Optimize, unchanged except for:

- its title, "All Run Configs", and the link under it: "See Experiment Evolution". **[KNOWN FEATURE CHANGE 12]** That link, and "Show in Experiment Evolution" in a row's menu, only show when a run config of the task has a parent
- Create Run Config, which moves to the page header as the main button, and opens the same dialog. "Create Config" on Optimize opens this page with that dialog open. Reload, Back and Forward don't open it again. While you select run configs it's grey, because "Compare" is the blue button then.
- **[KNOWN FEATURE CHANGE 7]** 10 run configs can be selected, not 6. At 10, the count says "(max)" and the other checkboxes are off, as at 6 today.
- **[KNOWN FEATURE CHANGE 13]** Compare shows from two selected run configs, not from one

After you create a run config from the Create Run Config page or from Models, you land on Run Configs. That's where the list is.

**The chart** is today's Compare Metrics chart, unchanged except for:

- its title and subtitle. "Compare in Detail" opens Compare with `from=run_configs` and no selection, so Compare starts as it does today.
- its place, and a slightly smaller height
- **[KNOWN FEATURE CHANGE 8]** evals hidden on Compare no longer affect it, because it's not on that page

The chosen axes and scales stay in the page's URL, with the same parameter names as today. Reloading or sharing the link keeps them.

**[KNOWN FEATURE CHANGE 6]** What shows, by how many run configs the task has. It doesn't matter if they have scores:

| Run configs | Shows |
|---|---|
| None | Only an empty state: "No Run Configs Yet", "A run config defines how your task runs: its model, prompt, tools, skills, and settings." and "Save multiple configs to compare them and find the best one for your task." Its button, "Create Run Config", opens the dialog, and takes the place of the one in the header |
| One | The list, without its Compare button |
| Two or more | The list, and what the next table says above it |

While the run configs load, none of this shows. What shows above two or more:

| State | Shows |
|---|---|
| Scores are loading | The chart's card with its spinner, as today |
| Evals, specs or any run config's scores didn't load | The chart's card with its errors and Retry, as today |
| Fewer than two run configs have an eval score, and the task has no evals | A card: "Evals show which run config is best." Its button, "Create Eval", opens the Create Eval page |
| Fewer than two run configs have an eval score, and the task has evals | The same card: "Score two or more with an eval to see which is best." Its button, "Open Evals", opens Evals |
| Two or more run configs have an eval score | The chart |

A score counts once the eval has run on all its cases, as in the chart today. Cost and latency alone don't count. The two run configs don't need a score on the same eval: the chart already explains when the chosen axes have nothing to show.

### Compare

Title "Compare Run Configs", subtitle "Find the best run config for your task."

Today's page without the chart. The filters, radar chart, table and dialogs work as they do today, with new texts:

- **Radar chart:** "Eval scores of the selected run configs." Under it, when some scores are left out: "3 scores had no measurable change."
- **No selection:** "Select Run Configs to Compare", "See how they differ in quality, cost, and speed."
- **Header button:** "Experiment Evolution". **[KNOWN FEATURE CHANGE 12]** It only shows when a run config of the task has a parent.

### Evals

**[KNOWN FEATURE CHANGE 11]** The Compare banner opens Run Configs, not Compare. Its look stays. Its texts are "Compare Models, Prompts, Tools, and Fine-Tunes" and "See which run config is best for quality, cost, and speed.", and its button says "Compare Run Configs".

### Optimize

Title "Optimize", subtitle "Make your agent better, cheaper, or faster."

**[KNOWN FEATURE CHANGES 1 to 4] The Harness Tuner section.** Title "Kiln Harness Tuner", subtitle "Automatically optimizes your agent's tools, prompt, skills, model, and settings. Docs". "Docs" opens the [Harness Tuner README](https://github.com/Kiln-AI/Kiln/tree/main/app/harness-tuner#readme) in a new window, until there's a docs page.

One card with up to three parts, from top to bottom:

1. **What Harness Tuner needs**, as two steps. It always shows.
2. **"Run in Your Terminal"**: the commands and "Copy Commands". It shows when no step is missing.
3. **"Experiment Evolution"**: "Visualize how Harness Tuner experimented and optimized." and "Open Evolution". It shows only when at least one run config of the task has a parent that Experiment Evolution would draw a line to. So it never opens an empty page.

The steps:

| Step | Done when | Text when done | When missing |
|---|---|---|---|
| Run Config | The task has a run config | "Starts from {name}, your default." Without a default: "Starts from {name}, your newest." | "A config to start optimization from." Button "Create Config" opens Run Configs with the "Create Run Config" dialog open |
| Eval | An active eval has a default judge. An eval with no spec counts as active | "Uses the active evals of this task." | No active eval: "Tells the tuner what good looks like." Button "Create Eval" opens the Create Eval page. Active evals, none with a default judge: "None of your evals has a default judge." Button "Select Judge" opens the page where you choose the default judge of the first active eval: its Compare Judges page, or its Compare Run Configs page when it's a RAG eval |

These are Harness Tuner's own rules, except one: it also checks that Kiln can load each judge. The page doesn't. The tuner explains that itself when it starts.

| State | Title of the first part | "Run in Your Terminal" |
|---|---|---|
| Both done | "Ready to Tune" | Shows |
| One missing | "One Step Before You Can Tune" | Hidden |
| Both missing | "Two Steps Before You Can Tune" | Hidden |
| Evals or specs are loading | A spinner in place of the title and the steps | Hidden. The rest of the page shows |
| Evals or specs didn't load | "Ready to Tune", or "One Step…" without a run config | As above. The eval step says "Kiln couldn't check your evals. Harness Tuner checks them when it starts.", and never blocks the commands |

A done step shows a check mark. A missing step shows its number. The first missing step has the blue button.

The commands:

```
uv tool install harness-tuner
harness-tuner --project-id {p} --task-id {t}
```

- "Copy Commands" copies both lines, then says "Copied" for two seconds. If the browser refuses, an error says so. The text can also be selected by hand.
- An ID with any character other than letters, digits, `_`, `-` and `.` is quoted for the shell. IDs come from project files, which can be someone else's.

**Manual Tuning.** Subtitle "Improve one part of your agent at a time." Seven cards, in the order of the items under Run Configs, with today's score bars:

| Card | Text | Opens |
|---|---|---|
| Refine Prompt | "Rewrite it yourself, or generate a new one." | As today: the prompt generators, with `from=optimize` |
| Try Other Models | "Find the best mix of quality, cost, and speed." | As today: Models |
| Add Tools (MCP) | "Web search, code sandboxes, and more." | **[KNOWN FEATURE CHANGE 5]** Tools |
| Add Sub-Agents | "Hand off work to other tasks." | **[KNOWN FEATURE CHANGE 5]** Sub-Agents |
| Add Skills | "Reusable instructions, loaded only when needed." | As today: Create Skill, with `from=optimize` |
| Add Docs & Search (RAG) | "Answer from your own documents." | As today: Docs & Search |
| Fine-Tune | "Train a custom model for your task." | As today: Fine Tunes |

### Experiment Evolution

Only its names, texts and path change. Subtitle "See how your run configs evolved."

| Empty state | Shows |
|---|---|
| The task has no run configs | "No Run Configs Yet", "A run config defines how your task runs: its model, prompt, tools, skills, and settings." and "Clone one to try a change, and see here what changed at every step." Its button is "Create Run Config", as today |
| No run config has a parent | "See How Your Agent Evolves", "Clone a run config to try a change, and see here what changed at every step." Its button, "Open Run Configs", opens Run Configs |

The dialog with all the relatives of a run config is titled "Parents and Children".

### Sub-Agents

Title "Sub-Agents", subtitle "Hand off work to a sub-agent with its own context."

- **List:** today's, with **[KNOWN FEATURE CHANGE 9]** a Task column that shows the task's name. The order, the ID under each name, the status and what a click does stay.
- **Empty list:** the standard empty state. "Split Up Complex Work", "A sub-agent is a task your other tasks can call, with its own model, prompt, tools, and context." and "Hand off parts of a big job to keep each agent focused." Its button "Add Sub-Agent" takes the place of the one in the header, and "Docs & Guide" opens the docs.
- **Add Sub-Agent:** today's form with the new labels. Its checks, required fields, prefilled values when you clone, and "New Kiln Task" and new run config options stay. **[KNOWN FEATURE CHANGE 14]** The "Add Sub-Agent" button shows once a task is picked. "When to Use It" has at most 128 characters, the server's limit. After adding, you land on the list, as today. If the server refuses, the form stays, filled in, and says why.
- **One sub-agent:** today's page, titled "Sub-Agent", with the sub-agent's name as the subtitle. Its sections are "Properties", "Task" and "Run Config", and its properties are named as in the form: "Name" and "When to Use It". Clone, Archive and Unarchive stay, and show once it has loaded. If Archive or Unarchive fails, the page says why.
- **Tools list:** the row stays, renamed, and opens the Sub-Agents list.
- **Tool picker:** the group stays, renamed. "Add" opens Add Sub-Agent.

### Add Tools

- The choices and where each one goes don't change. Math Tools Demo still turns the demo tools on in one click. The other examples still open Local MCP with their setup filled in.
- Texts can be shorter. No choice is lost, and none appears twice.

### Dataset

- Subtitle "Browse past agent runs."
- The header gets a "Generate Synthetic Data" button. It's how you reach Synthetic Data now that it's not in the sidebar. An empty dataset doesn't have it, because the empty state has a button of the same name that opens the same page.
- The empty state says "To get started, generate some synthetic data or add data manually." under its title.
- When a tag filter matches nothing, "Nothing matches this filter." and a "Clear Filter" button take the table's place, and "Select" is hidden. Evals has the same.

### Assistant

- The Beta badge is gone from the welcome screen.
- **[KNOWN FEATURE CHANGE 10]** Both screens lead to Settings → Connect Your Agent:
  - **Welcome screen:** one line under "Or ask about any task in your project.": "Also in", then Claude and Codex with their logos, and a small arrow. The whole line is the link.
  - **Login screen:** two equal choices with "or" between them, in this order:

| Choice | Text | Button |
|---|---|---|
| Connect Your Agent, with the logos of Claude, Codex and OpenCode | "Let Claude or Codex optimize agents with Kiln." | "Connect MCP" opens Settings → Connect Your Agent |
| Kiln Assistant, with its icon | "Use Kiln's assistant in app, to build and optimize." | "Log In to Kiln" opens the login, as today |

- **Both screens also show in the side panel**, so the change shows in all four places. In a small window the Assistant is a dialog, which closes when Connect Your Agent opens.

## Names

The overview lists the new names. These places also have the old ones, and are easy to miss:

- **Run Config:** page and dialog titles, errors, tooltips, screen reader labels, the run config picker, the pages of evals and judges, Prompts, Fine Tunes and Create Task from Tool. The "Run Configuration" of a local MCP server is its command and arguments, not a run config, so that one stays.
- **Experiment Evolution:** the page's title, empty state and Assistant context; the button on Compare; the link above the run configs list; "Show in Experiment Evolution" in a run config's menu; the graph's screen reader label; Harness Tuner's run screen, its details panel, its README and its docs; the Kiln skill.
- **Sub-Agents:** the empty and error states, the archived warning, the breadcrumb, labels and "Back to Tools" on the detail page, the summary in the Tools list ("3 sub-agents available"), the tool picker's group, form errors ("Please enter a name.", "Please describe when to use it."), and the Kiln skill.
- **Compare Overview:** the chart's title, and the text that screen readers get.
- **Fine Tunes:** the sidebar says "Fine Tune" today, and the page says "Fine Tunes".

Names inside the code stay (`lineage_graph.ts`, `kiln_task_tools`, the API's paths and fields). One value of the API is shown to people, so it changes: the tool picker's group name.

## Harness Tuner and the Kiln skill

- Both use the new paths and names.
- **The Kiln skill must list Run Configs as a page that shows test scores.** Its rule is that an agent that improves a task never reads the test set, so it names every page that shows those scores. Compare is on that list today, and the chart takes its scores to Run Configs.

## What doesn't change

- The API's paths and data, except that one group name.
- Any screen not named here.
- Which data a page loads, except where the chart moves.
- Old Compare links, including the ones with chart axes: they open Compare, and the axes are ignored. No released version made such links.

## Done when

1. Every page can be reached by clicking from the new sidebar, in the wide sidebar, the narrow one, and the menu in a small window.
2. Every old path in the table lands on the right page with its query string.
3. No screen, link or tool in the repository uses an old path or an old name, apart from the redirects and names inside the code.
4. Every state in the tables above can be produced, and matches its comp.
5. All checks and end-to-end tests pass.
6. A person has ticked every box in `visual_review.md`.

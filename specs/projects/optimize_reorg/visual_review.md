# Visual Review Checklist

The real changes that are easy to forget. A person looks at each one in the final version. Nothing ships while a box is unticked.

- Only a person ticks a box.
- A phase adds a line when it makes a real visible change that someone could miss. Small things such as a breadcrumb or a label don't go here.

## Sidebar

- [ ] **Narrow sidebar**, with the Assistant panel open: the new items and order, and how the items under Run Configs show
- [ ] The slide-in menu in a small window
- [ ] Run Configs unfolding and folding, also in a short window

## Pages

- [ ] Run Configs, with scores: the chart above the list
- [ ] Run Configs, for a new task: the empty state that explains run configs, with one button
- [ ] Run Configs, with one run config: only the list, without a Compare button
- [ ] Run Configs, with two or more run configs but fewer than two scored: "Create Eval" for a task with no evals, "Open Evals" for a task with some
- [ ] Run Configs, while you select: only one blue button, and Compare from two selected
- [ ] Compare, without the chart
- [ ] Experiment Evolution, for a task where no run config has a parent: "Open Run Configs". Nothing in the app links to it then, so open it by its address
- [ ] Optimize, for a task that's ready to tune
- [ ] Optimize, for a new task: **no run config and no eval**, so both setup steps show
- [ ] Optimize, with a run config but **no eval with a judge**, so only that step is left
- [ ] Optimize, with an eval but **no run config**, so only that step is left
- [ ] Optimize, when no run config has a parent: "View Experiment Evolution" is hidden
- [ ] Optimize in a narrow page, such as with the Assistant panel open in a 1280px window: the tuner's two columns stack, and two cards show per row
- [ ] The Manual Tuning cards: the same outline as the Harness Tuner card, and a hover that shows they're buttons
- [ ] The experiment graphic, next to the real Experiment Evolution page: same colors and style, and good enough to ship
- [ ] Sub-Agents: the list, the empty state that explains sub-agents, the add page, and the page of one sub-agent
- [ ] Add Tools, on a laptop screen and in a narrow window
- [ ] Dataset, with the Generate Synthetic Data button, and an empty one without it in the header

## Easy to miss

- [ ] The Assistant page, logged out: two equal choices, "Connect Your Agent" on the left, and three logos of the same visual size
- [ ] The Assistant page, logged in: "Also in Claude, Codex" with logos, and no Beta badge
- [ ] The same in the **Assistant side panel**: logged in, and logged out with the two choices stacked
- [ ] The same in a small window, where the Assistant is a dialog: "Connect MCP" and "Also in" close it and open Connect Your Agent
- [ ] Sub-agents in the Tools list and in the tool picker
- [ ] Links from an older Harness Tuner: Compare opens with its run configs, and the graph opens
- [ ] The new name of the graph inside Harness Tuner

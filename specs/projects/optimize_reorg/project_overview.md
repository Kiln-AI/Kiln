---
status: draft
---

# Optimize Reorganization

Rethink how Kiln is organized, so that people find our best screens, and get from a bare task to a better agent.

The design is open. This page states the problems and the few points that are settled.

## Problems

- **Compare is hard to find.** It's one of the most important screens we have. Its only ways in are a banner on the Evals page and a button below the fold on Optimize. It has no sidebar item.
- **There are two great compare views, and they don't belong on one page as they are.** The filters at the top of Compare apply to the radar chart and the table. The Compare Metrics chart ignores them: it shows every run config of the task. If the chart moves away, someone who looks for it under "Compare" won't find it.
- **"Evals" and "Optimize" can be confusing.** They're our two core pillars, and evals are used to optimize.
- **The app is built for manual optimization.** The sidebar and the Optimize homepage list every lever: prompts, models, tools and so on. Harness Tuner, our main and best optimizer, isn't mentioned anywhere in the web app.
- **The Optimize homepage is weak.** "Optimization Strategies" is huge, pushes everything else down, and is poor next to the rest of our UI.
- **It has to work at both ends.** A new user has no evals and no run configs. A team of power users has many of each.
- **Most people never get to a comparison.** Going from only a task to evals, data and run configs is too hard, and nothing in the app shows the way.

## Settled

- The Compare Metrics chart keeps its default Y axis: the `core` tag. It must be stable, and show what the user cares about, not what has the most results.
- The Compare banner stays on the Evals page only.
- Routes move to match the new structure, and every old path redirects to its new one. A redirect keeps the query string, because a Compare link names its run configs there. The redirects stay for good: Harness Tuner is installed separately from the app, so older versions of it keep opening the old paths.
- The levers (prompts, models, tools, skills, docs, fine tunes) fold into one sidebar item.
- There's a Home page. It gets its own discussion once the hierarchy is settled.

## Open

- How to end the overlap between Evals, Optimize, Compare and the levers. Building and comparing are both part of optimizing, and evals are how to measure.
- Where the list of run configs lives. It's one of the most important lists in the app, and Optimize isn't where people look for it.
- Whether Assistant moves to the bottom of the sidebar, above Settings.
- Where the two compare views live, and the name and height of the chart.
- What the Optimize homepage holds, and how Harness Tuner is presented.
- The path from a bare task to the first comparison, and what a page shows before there's data.

## Out of scope

- Running or watching Harness Tuner from the app. A tuner GUI stays in the backlog.

## Timing

The Compare Metrics chart hasn't been released yet. If it moves, moving it before the next release doesn't break a link that a released version made.

## Reference material in this folder

| File | What it shows |
|---|---|
| `comps/explored/` | An earlier idea for the Optimize homepage, with the chart on it. Not chosen. |
| `comps/today/` | Optimize, Evals, and Compare opened with no selection, before this project. |

The comps use the real components and generated data.

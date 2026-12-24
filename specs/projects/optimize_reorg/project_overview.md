---
status: draft
---

# Optimize Reorganization

Make Compare easy to find, turn the Optimize homepage into a useful starting point, and give Harness Tuner a place in the app.

## Why

- **Compare is hard to find.** It's one of the most important screens we have. Today its only ways in are a banner on the Evals page and a button on the Run Configurations table, below the fold on Optimize. It has no sidebar item.
- **Compare mixes two concepts.** The filters at the top apply to the radar chart and the table, which work well together. The Compare Metrics chart doesn't fit: it shows every run config of the task, and ignores the selection and the filters.
- **The Optimize homepage is weak.** "Optimization Strategies" is huge and pushes everything else down the page.
- **"Optimization Strategies" is missing Harness Tuner,** our main and best optimizer. Nothing in the web app mentions it.

## What we're building

- **Compare in the sidebar,** as the first item under Optimize. Its URL doesn't change, because Harness Tuner, the Kiln skill and shared links use it.
- **"Optimization Strategies" as one side-scrolling row** of cards. The Impact, Cost Efficiency and Ease scores stay.
- **Kiln Harness Tuner as the first strategy card,** with the best scores. It opens a new page on using Harness Tuner.
- **The Compare Metrics chart on the Optimize homepage,** between the strategies and the Run Configurations table. It leaves the Compare page.

## Timing

Before the next release. The Compare Metrics chart hasn't been released yet, so moving it now doesn't break a link that a released version made.

## Out of scope

- Running or watching Harness Tuner from the app. A tuner GUI stays in the backlog.
- Any change to the filters, the radar chart or the table on Compare.

## Reference material in this folder

| File | What it shows |
|---|---|
| `comps/01_optimize_full.webp` | The proposed Optimize homepage. |
| `comps/02_optimize_first_screen.webp` | The part that fits on a 1440×900 screen. |
| `comps/today/` | Optimize, Evals, and Compare opened with no selection, before this project. |

The comps use the real components and generated data. The Y axis in them was picked by hand.

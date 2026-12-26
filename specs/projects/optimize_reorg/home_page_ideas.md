# Home Page: Ideas for a Later Project

Home is **not part of this project**. It's a large, new piece of work, and starts after the re-organization is done. This file keeps what came up, so it isn't lost.

## Decided

- We want a Home page. It gets its own spec.
- Until then the sidebar has no Home item, and Kiln keeps opening on Run.

## The problem

Most users never get from a bare task to having evals, data and run configs, and they should. A new user lands on Run today, and nothing says what comes next. Home also has to serve a team with many evals and run configs.

## Ideas

- **Two stages on one page.**
  - Setup: one next step at a time, until the task has a run config and a working eval. That's also what Harness Tuner needs before it can start.
  - Dashboard: after that, how the task is doing, and what to do next.
- **Look at the usage events first.** We already record creating a task, runs, steps in the eval builder, and eval runs. They should show where people stop.
- **A path that needs no Kiln Pro.** A user could connect Claude or Codex to Kiln, and let it build the evals.

## Open

- Can the fast path require Kiln Pro? The builder that writes evals does.
- What does each page show before it has any data?

---
status: draft
---

# Evals UI Overhaul

Our Evals UI needs an overhaul. Big time.

## Problems

**Core issue:** clicking evals leads to 2 totally separate screens.

- Eval builder: the issue description, followed by "Compare Run Configurations".
- Non eval builder: a totally different screen, with no "Compare Run Configurations" (important!).

**Critical**

- The eval builder's "Issue Description" field can be pages long. It isn't that important, and it pushes run configs (important) way down.
- For eval-builder evals, lots of the important functionality is hidden behind clicking "Eval ID", which is massively unintuitive.
  - Important things are missing from the main page: see judges.
  - Some things there don't make sense: "rate golden dataset" is offered for eval-builder evals, but the eval builder aligns the judge another way. We don't want golden ratings there.
- There are 2 separate "Compare Run Configurations" screens: on the eval builder's eval home, and under "Find the Best Way to Run this Task".

**Misc**

- "Description" in the sidebar can be huge, without truncation. Sentences generally don't work in the sidebar.
- The sidebar is too narrow. "Conversation History" is long, so 75% of the sidebar is the left column and the right one is too narrow.
- The breadcrumb of the compare run configs page is silly: "eval name > eval" is just Eval twice.
- The properties list is duplicated between the eval builder's main page and the manual eval page.
- Paths are `/specs/` but the UI says "Evals". Rename to evals, and redirect old URLs.

## Out of scope

The main evals list page. Another agent is working on it. This project is for the pages under it.

## Background

- We started with manual eval building, which has many steps. That led to the checkmark-based steps. This path still exists for non-pro users.
- We added the eval builder, which does it all for you.
- We never really fixed the UI, and these two are an ugly split.
- "Specs" were an idea that's basically dying. The eval builder now produces an entire eval. Fields are moving onto the eval, and associated specs are less and less important.

## What we want

A redesign that unifies it: clicking any eval gives the same UX.

- Eval builder users don't have to click into the "manual eval building steps" view for important info like judges. They shouldn't need to see those steps at all.
- The manual eval building steps are still there when needed, but maybe not on the top level page. They could be a Status + Continue card that launches the page.
- The top level page has "Compare Run Configurations" for all evals. It's the most important thing, along with core facts.
- A much better top level eval page: what info do people need here, and what do they dive deeper for? Think through the visual presentation.
- No loss in functionality.

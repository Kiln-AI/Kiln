---
status: complete
---

# Phase 2: Sidebar

## Overview

Both sidebars draw from one list, in the new order: Run, Configs with its seven items, Evals, Optimize, Dataset, and at the bottom Assistant and Settings. The items under Configs show only inside Configs. Synthetic Data leaves the sidebar for a button on Dataset. The interim highlight from Phase 1 (Optimize for `/run_configs`, Tools for `/sub_agents`) goes away.

`(app)` is `app/web_ui/src/routes/(app)`, `lib` is `app/web_ui/src/lib`.

## Steps

### 1. Sections and the list

- `lib/ui/section.ts`: add `RunConfigs` and `SubAgents`.
- `lib/ui/sidebar_nav.ts` (new), as in `architecture.md`:

```ts
export type SidebarItem = {
  label: string
  icon: ComponentType
  icon_props?: Record<string, unknown>
  sections: Section[]
  href: (project_id: string | null, task_id: string | null) => string
  children?: SidebarItem[]
}
export const SIDEBAR_ITEMS: SidebarItem[]
export const ASSISTANT_ITEM: SidebarItem
export function section_of(pathname: string): Section
export function is_open(item: SidebarItem, section: Section): boolean
```

- Today's links stay: Run opens `/`, Models `/models`, the others their path with the current project and task. Configs and Sub-Agents use `run_configs_link` and `sub_agents_link`.
- `section_of` compares the whole first part of the path, so `/run_configs` isn't `/run`. An unknown path is `Section.None`.
- Dataset has the sections `Dataset` and `Generate`.

### 2. Icons

New files in `lib/ui/icons/`, each filling its parent and using `currentColor`:

- `run_icon`, `prompts_icon`, `models_icon`: the shapes that are written into both sidebars today.
- `sub_agents_icon`: three boxes in a small tree, drawn from `comps/new/run_configs.webp`.
- `chevron_right_icon`: the arrow on Configs, the shape of `static/images/next.svg`.

### 3. Wide sidebar

- `(app)/sidebar_item.svelte` (new): one item, and its children when `is_open`. Props `item`, `section`, `nested`. Today's markup and classes. When an item has children and is closed, it shows the arrow at its right end.
- `(app)/+layout.svelte`: loops over `SIDEBAR_ITEMS`. The bottom part stays there, in the order progress widgets, App Update Available, Jobs, Assistant, Settings. `section_of` replaces the `if` chain.
- The font size rule for nested items moves from the layout's styles to the item.

### 4. Narrow sidebar

- `(app)/sidebar_rail_nav_item.svelte` (new): the same item, drawn with `SidebarRailItem`. Open children are in a thin rounded frame under it.
- `sidebar_rail_item.svelte`: new prop `nested`, for a slightly smaller item and icon.
- `sidebar_rail.svelte` loops over the same list, with Assistant between Jobs and Settings.
- Delete `sidebar_rail_optimize_group.svelte`.

### 5. Synthetic Data

- `(app)/dataset/[project_id]/[task_id]/+page.svelte`: a "Synthetic Data" button before "Add Data", also when the dataset is empty.
- `(app)/generate/[project_id]/[task_id]/+page.svelte`: the breadcrumb "Dataset".

## Component plan

| Element | House control | Sibling | Custom |
|---|---|---|---|
| Wide item and nested list | DaisyUI `menu`, today's classes | The sidebar today | |
| Arrow on Configs | None draws it | `comps/new/dataset.webp` | 12px icon, `text-gray-500`. It isn't a control, so `Collapse` doesn't fit |
| Narrow item | `SidebarRailItem` | The narrow sidebar today | |
| Frame around nested narrow items | None draws it | `comps/new/narrow_sidebar.webp` | `rounded-lg border`, approved in the comp |
| Synthetic Data button | `AppPage`, `action_buttons` | Add Data, next to it | |
| Dataset breadcrumb | `AppPage`, `breadcrumbs` | Add Data's page | |

## Tests

- `lib/ui/sidebar_nav.test.ts`:
  - `section_of`: the start of every path, on its own and with more after it, `/run` against `/run_configs`, Synthetic Data, unknown paths.
  - `is_open`: Run Configs, each nested section, other sections, and an item without children.
  - Each item's link, with the current project and task.
- `(app)/sidebars.test.ts`: renders the layout, once with the wide and once with the narrow sidebar.
  - The same items in the same order, folded and unfolded, with Jobs, Assistant and Settings at the bottom.
  - One highlighted item on every section's page: the nested item and not Configs, Dataset on Synthetic Data, Evals on Compare, none on an unknown page.
  - The arrow only shows when Configs is folded (wide).
- `sidebar_rail_item.test.ts`: `nested` is smaller.
- Dataset `page.test.ts`: both buttons in order and where they go, and Synthetic Data on an empty dataset.
- Synthetic Data `page.test.ts`: the breadcrumb.
- Playwright: update the specs that this breaks. The new sidebar test is part of Phase 6.

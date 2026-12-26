---
status: draft
---

# UI Design: Evals UI Overhaul

Mockups are in [comps/](comps/). All names, scores and counts in them are invented.

The mockups show layout, order and wording. The app's own controls decide the exact look. Where a mockup and `functional_spec.md` disagree, the spec wins.

## 1. Pages

```
Evals list
└── Eval page                      comps 01, 04, 07, 08
    ├── Full Description (dialog)  comp 02
    ├── Judge Details (dialog)     comp 03
    ├── Set Up Eval                comp 05
    ├── Judges                     comp 06
    │   └── Add Judge
    └── Run Results
```

Every page is at most one level below the eval page, except Add Judge. Breadcrumbs are `Evals >` or `Evals > {eval name} >`, never "Eval".

## 2. Eval page layout

Top to bottom, at full width:

1. **Header.** Name, up to two lines of description, Full Description link, Archive and Edit.
2. **Setup card.** Only when the eval can't score yet.
3. **Core facts.** Three equal columns: Judge, Data, Details. Each column's buttons sit under its rows.
4. **Compare Run Configurations.** The table, full width.

On a 1440×1000 window the facts end at about 450px and the table starts at about 560px, so several run configurations show without scrolling. Today, an eval with three example fields starts its table at about 1,020px.

### Why no sidebar

The width that matters is about 950px: a 1440px window with the Assistant open. A 288px sidebar and its gap take a third of that.

- **Narrow values.** Labels like "Conversation History" take most of the sidebar, so values wrap or get cut.
- **Narrow table.** It drops to about 615px, and with three scores its rows get about 60% taller. See `comps/alternative_sidebar.webp`.

Grouping fixes the labels too. Under a "Data" heading, "Validation Dataset" can just be "Validation".

### Rejected

| Option | Why not |
|---|---|
| Results left, sidebar right | Squeezes the table, as above |
| Tabs: Results, Judge, Data, Setup | Hides the judge again, which is today's main complaint |
| Setup steps inline on the eval page | Finished evals and builder evals would carry a checklist they don't need |
| Collapsed description above the table | Still takes space, and its closed state says less than the first two lines |
| Facts below the table | With many run configurations, the judge ends up off screen |

## 3. Components

| Element | Control | Notes |
|---|---|---|
| Header, breadcrumbs, buttons | `AppPage` | `subtitle` is the excerpt. `sub_subtitle_action` opens Full Description. No change to the control |
| Full Description | `Dialog` (wide) with `SpecPropertiesDisplay` | The fields' help text is written for authors ("Describe the issue…"), so it's hidden here |
| Setup card | The documented card style | One heading, one sentence, a progress line, one `btn-primary` |
| Fact groups | `PropertyList` ×3, each with its title | Existing link, tooltip, warning icon and custom slot support covers every row |
| Priority, Status, Tags | `EditablePriorityField`, `EditableStatusField`, `TagPicker` | In `PropertyList`'s custom slot |
| Fact buttons | `btn btn-sm` | |
| Judge Details | `Dialog` with `EvalConfigInstruction` | The same content as "See all" on the judges page |
| Judge select | `FormElement`, `fancy_select` | |
| Results table | `RunConfigComparisonTable` | Reworked in place. It has no other users once the pages merge |
| Run config cell | `RunConfigSummary` | One wrapped line for model, prompt, tools and skills, instead of four or five. Only this table uses it |
| Score cell | `format_score` and `ScoreRangeBar` from the Compare page | The bar shows with one or two scores. With more, only numbers |
| Setup steps | Today's DaisyUI `steps` list | Moved, not redesigned |

The implementation follows the `kiln-ui` skill, which needs a component plan and its gate for each UI change.

## 4. Wording

| Today | New |
|---|---|
| Eval: {name} | {name} |
| Automatically measures how well your task performs. | The eval's own description |
| Evaluator Properties, Properties | Judge, Data, Details |
| Golden Dataset, Rate Golden Dataset | Human Ratings, Rate Cases |
| Conversation History: Included | Evaluates: Full conversation |
| Not configured | None |
| 40% Complete | 4 of 10 |
| View Data | Results |
| Compare Judges (page title) | Judges |

## 5. States to build and check

| State | Comp |
|---|---|
| Eval Builder eval, ready | 01 |
| Long description | 01, 02 |
| Manual eval, no data and no judge | 04 |
| Judges added, no default yet: card and table together | None |
| Assistant open, three scores, two judges, partial and skipped cases, small-data warnings | 07 |
| Rule-based judge, no spec | 08 |
| RAG eval, no judge yet | None |
| Archived eval | None |
| Two dozen or more run configurations | None |

## 6. Narrow windows

- Below the `lg` breakpoint, the fact groups stack in one column and the header buttons shrink, as `AppPage` already does.
- The table scrolls sideways inside its frame. The page itself never does.

## Frontend Controls

On top of DaisyUI's CSS controls like btn, we have Svelte controls for a consistent style. Use the control itself. A screen that is built from its classes will drift.

Read the control's source before you use it: the props are the contract. Optionally search for an existing use to see it on a screen.

### App Specific Svelte Controls

Paths are under `app/web_ui/src/`. A name without a folder is in `lib/ui/`.

| Control | It is the answer when |
|---|---|
| `routes/(app)/app_page.svelte` | Every page: title, subtitle, breadcrumbs, and action buttons at the top right. |
| `settings_header.svelte` | A section title (see Fonts in `frontend_design_guide.md`), with an optional subtitle and actions. Also "Case 3 of 10". `show_divider={false}` when a card or a grid follows it. |
| `kiln_section.svelte` | A `settings_header.svelte` over a list of `settings_item.svelte` rows, for settings-style pages. |
| `intro.svelte` | A screen or section without data yet: icon, title, short paragraphs, and buttons. Teaches the concept and leads to the first action. |
| `output.svelte` | Any read-only text or JSON, with copy and pretty-printing: a plan, an overview, a trace, commands. |
| `see_all_dialog.svelte` | `dialog.svelte` + `output.svelte`: read-only content behind a button. |
| `property_list.svelte` | Name and value pairs in a grid, with optional tooltips and links. Its `title` is a part title. Where the page has section titles, leave it out and put a `settings_header.svelte` above. |
| `form_container.svelte`, `form_element.svelte`, `form_list.svelte`, in `lib/utils/` | Anything the user types or picks: labels, help text, validation, errors, spinners, the submit row. When field descriptions come from a schema someone else wrote, set `on_see_all_description` (on `FormElement`, or on `run_input_form.svelte` for every field): descriptions are cut to three lines with a See all link, and the callback gets the label and full text to show in a `SeeAllDialog` placed outside the form. |
| `dialog.svelte` | Any modal: title, content, close button, action buttons. |
| `edit_dialog.svelte` | Editing properties like name and description, with Save and Cancel. |
| `alert_dialog.svelte` | The app-wide replacement for `alert()`, mounted once in `routes/+layout.svelte`. Don't place it yourself: call `show_alert({ title, message })`, or `show_error_alert(title, e)` for a failed action, from `lib/stores/alert_dialog_store.ts`. |
| `warning.svelte` | A message with an icon: warning, info, success, error, or gray. |
| `info_tooltip.svelte` | An "i" with a tooltip. Uses floating_ui to not break doc flow. |
| `collapse.svelte` | Anything that expands. Never write `aria-expanded`, a chevron with `rotate-180`, or an `{#if expanded}` block by hand. |
| `banner.svelte` | A suggestion that links to another page: icon, title, one line, and a button. Its frame and its outline button are older than the guides, so don't copy them. |
| `option_list.svelte` | A list of big choices with an icon, a name, and a description, where a click picks one. |
| `table_action_menu.svelte`, `floating_menu.svelte` | Dropdown menus. The first has the "..." button, the second a trigger slot. Use them instead of DaisyUI's `dropdown-content` class, which breaks inside tables, dialogs, and scroll areas. |
| `float.svelte` | A low-level wrapper for `@floating-ui/dom`, for when no menu or tooltip above fits. |
| `run_config_component/` | The model, tools, skills, and run config pickers. Never rebuild a picker. |
| `analyzing_animation.svelte`, `conversation_animation.svelte`, `refining_animation.svelte`, in `lib/ui/animations/` | Progress and waiting screens. |
| `routes/(app)/run/rating.svelte` | A pick-one selection such as agree/disagree. When you can't use it directly, take the classes from `frontend_design_guide.md` (Buttons and actions), not from its source, which is older. |

### Tables and Cards

`tables_style.md` and `card_style.md` have an example of each.

### DaisyUI Controls

DaisyUI also has many controls. Feel free to use any of them, unless there's already a better app specific control for the task (like there are for forms and collapse), or a guide rules it out (`btn-ghost`, `card-bordered`). Examples include btn, loading, progress, etc.

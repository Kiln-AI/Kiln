## Design Guide

We highly value great design, both visual and user interaction design. Follow this design guide when building components.

### General Design Style

- We're a modern B2B SaaS app with a focus on great typography.
- We value modern design and minimalism.
- We highly value uniform design across the app (color palette, fonts, layouts, controls, etc). The same thing looks the same wherever it shows: a card, a badge, or a highlight has the same classes on every page and at every window width.
- We almost always use standard controls from our existing set: DaisyUI's, and the custom Svelte controls in `frontend_controls.md`.

### Text

`copy_style.md` has all the rules for text: what to say in a title, a button, or an empty screen, names, and punctuation.

### Color Palette

We use color sparingly, but with intent. Usually to call attention to primary action, or errors. You almost always should be using a named color from the pre-defined palette described here.

Our colors are named, a Daisy UI convention. For example the color "primary" could be applied to a button as `btn-primary` or to text as `text-primary`.

- `primary`: blue, for the primary action (see Buttons and actions)
- `success`, `error`, and `warning`: green, red, and yellow, for status messages. Use sparingly, only for important messages.
- `secondary`: black, used sparingly for more emphasis on a button or badge than the default gray
- Text: typically unset, which gives near black. `text-gray-500` is for secondary text
- Backgrounds: typically unset, which gives `bg-base-100` (white). `bg-base-200` is the light gray for blocks and table headers
- Chart and data colors: series and category colors come from `CHART_PALETTE` in `lib/utils/chart_palette.ts`. Pass it as an echarts chart's `color` option, and map other data colors (like the Experiment Evolution change kinds) to its entries. Don't hard-code hex colors for a chart's series or categories.

### Layout and containers

- We almost never draw a box. Content sits directly on the page, grouped by headers and spacing, the way the Edit Task form and the Run page do. Do not invent rounded, bordered, tinted, or shadowed containers to group content.
- The only boxes are the outline of `card_style.md`, which says what may have it, a `Warning` for a message, and `collapse.svelte` for hidden content.
- One container owns the gaps between the sections of a screen, with one or two values: 24px between the fields of a form, and one gap inside a block. The sections themselves carry no margins.
- Read-only content (a plan, a summary, an overview, a trace, a description) renders with `output.svelte`, under a title from the Fonts table. Not a tinted div.
- Every screen that asks the user for input is a form. Use `form_container.svelte` and `form_element.svelte` for the whole thing: section headers, labels, fields, help text, the submit row. Do not write `<label>`, `<textarea>`, `<input>`, or `<select>` by hand, and do not restate FormElement's label classes on a hand-written label.
- Optional settings that might confuse or intimidate inexperienced users go in an "Advanced" section, with `collapse.svelte`.
- A screen without data yet shows `intro.svelte`, in the middle of the page, with the icon that the sidebar has for it. Not a sentence in a table's place.
- A progress or waiting screen is the house animation control (`analyzing_animation.svelte` or `conversation_animation.svelte`) with its own title and description props, nothing else. If a count must be shown, it goes in the description string, not in an extra line under the animation with its own weight and size.
- Nothing looks interactive unless it is. A picture of the app is small and quiet enough that nobody tries to click it, and it's only there if it explains something faster than words.
- Text fits its place. In a window 1280px wide, with the Assistant panel closed and with it open, a button's label stays on one line, the button stays beside its title, also in a menu or a picker, and texts in a row of cards take the same number of lines without a single word on the last one. Shorten the text before you change the layout.

### Buttons and actions

- The default button is the plain grey `btn`. Use it for Previous, Cancel, Close, secondary actions, and anything that is not the one primary action. `btn-ghost` is not a house button: a button must still read as one on a tinted surface.
- **One primary button per screen, in every state.** Count the blue ones in each state, also when an action that brings its own button starts, such as selecting rows. The other one turns grey or goes away. An open dialog counts as its own screen. The round Assistant button and the Assistant's side panel don't count.
- **Equal choices look equal.** When the user picks one of several equal options, each one is `btn-outline btn-primary`, and none is filled.
- `btn-outline` has one other use, a selection (agree/disagree, pass/fail, yes/no), as in Rating and Feedback (`run/rating.svelte`). Unchosen is `btn btn-sm btn-outline` at full contrast, chosen is filled `btn btn-sm btn-secondary` (drop `btn-outline`: with both, it renders transparent and looks unchosen). Never `btn-success` or `btn-error` for a choice. Red and green are for errors and status, not for disagreement.
- **Buttons that belong together have the same size,** height and width, side by side or in a column. Labels of different lengths need a `min-w-*`. Buttons in a page's header and in a dialog keep the size that the control gives them.
- **Don't offer what can't work yet.** Hide an action, a link, or a whole section until it has something to act on or to show: no "Compare" with a single item. This holds for what the page already knows: don't add a request to the server only to find out whether to show something. A disabled button is for something that the user can fix right there. A disabled Previous is hidden.
- **Offer an action once per screen.** While an empty screen shows the button, the header doesn't.
- **A button goes straight to its action.** "Create" opens the form or the dialog, not a page where you have to find the button again.
- Pairs are named as pairs: "Previous" and "Next", never "Previous" and "Continue".

### Fonts

The controls own their type, so a new screen rarely sets any. A page has one style for each of these:

| Text | Style | Comes from |
|---|---|---|
| Page title | `text-2xl font-bold` | `app_page.svelte`. Only once per screen |
| Part title: a main part of a form, or of a page about one thing, such as a run, a tool, or an eval. "Input" and "Output" of a run, "Properties" of a tool, "Part 2" or "Step 2" of a long form | `text-xl font-bold` | `property_list.svelte` for its own title. Otherwise an `<h2>` with these two classes, and no others that change its text |
| Section title: everywhere else. A group on an overview or on a page of choices, a chart, a heading inside a dialog, a side panel that opens, a flow that shows one step at a time | `text-lg font-medium text-gray-900` | `settings_header.svelte`, never by hand |
| Title of a card that you can click, or of a block inside a card or panel | `text-base font-medium` | |
| Body | `text-sm` or `text-base`, `font-normal` | |
| Secondary text, such as a card's description | `text-sm text-gray-500` | |
| Label of a chart, a badge, or an ID | `text-xs` | Not for sentences |

- **Titles of the same level on one page have one style.** A title that you add gets the style of those that are there, also where the table says otherwise. The table decides on a new page, and on a page that mixes both.
- Never set a font-face, or a weight other than `font-medium` and `font-normal`. `font-bold` is only for a part title, and `font-light` comes with the controls that have it, such as `intro.svelte`.
- Never set a font size or weight on a shared control from the call site. If a control's default looks wrong on your screen, the screen is wrong, not the control.

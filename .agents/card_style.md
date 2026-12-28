## Card Styling

The app has one outline: `rounded-lg border`, in the default border color, without a shadow at rest. Cards, table frames, and panels all use it.

It goes around:

- an item that you can click, or an item in a list
- a table (see `tables_style.md`)
- one thing that works as a unit, such as a chart, or a list of setup steps with its result

It never groups content on a form or a review screen. Headers and spacing do that (see `frontend_design_guide.md`, Layout and containers).

A card that you can click:

```
<button
  type="button"
  class="flex flex-col items-stretch rounded-lg border p-4 text-left transition-all duration-200 hover:border-primary/50 hover:shadow-md"
  on:click={open}
>
  <span class="text-base font-medium">Title</span>
  <span class="mt-0.5 text-sm text-gray-500">What you get if you pick it.</span>
</button>
```

- The blue border and small shadow on hover are only for cards that you can click. Anything else has no hover style.
- Keep `items-stretch`. Without it, some versions of Safari shrink what's inside a button.
- Leave the background unset. If a card needs a darker one, use `bg-base-200`.
- The same kind of card has the same text sizes and padding on every page, and cards in one row have the same height.

**One page, one outline.** Older screens and some shared controls have a shadow at rest (`card card-bordered border-base-300 shadow-md`). Don't copy it. If the old one comes from a shared control, list it for the owner as a separate change (see the `kiln-ui` skill, section 4).

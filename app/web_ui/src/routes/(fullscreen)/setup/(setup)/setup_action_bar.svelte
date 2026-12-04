<!--
  Bottom button row for setup steps. Sticky so the next-step button stays on
  screen when a step's content is taller than a laptop viewport; when the
  content fits, it sits in normal flow and looks like a plain button row.
-->
<div
  class="flex-none sticky bottom-0 z-10 backdrop-blur bg-white/70 flex flex-col place-content-center md:flex-row gap-4 py-4"
>
  <slot />
</div>

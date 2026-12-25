<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import InfoTooltip from "$lib/ui/info_tooltip.svelte"

  export let open: boolean
  export let columns: number
  /** For a group inside a section. */
  export let nested: boolean = false
  /** What the section holds, in a tooltip beside its title. */
  export let info: string | null = null

  const dispatch = createEventDispatcher<{ toggle: { open: boolean } }>()

  function toggle() {
    open = !open
    dispatch("toggle", { open })
  }
</script>

<!-- A table row rather than a Collapse, so the rows it opens stay in the
     table's columns. -->
<tr>
  <th
    scope="rowgroup"
    colspan={columns}
    class="border-b bg-gray-50 p-0 font-normal"
  >
    <!-- Above the Eval column's sticky cells, which its tooltip can cover. -->
    <div class="sticky left-0 z-20 flex w-fit items-center">
      <button
        type="button"
        aria-expanded={open}
        class="flex items-center gap-2 text-left text-sm {nested
          ? 'py-2 pl-11 pr-6'
          : 'px-6 py-3 font-medium uppercase tracking-wide'}"
        on:click={toggle}
      >
        <svg
          class="h-3 w-3 flex-none text-gray-500"
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          stroke-width="1.5"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d={open ? "M2 4l4 4 4-4" : "M4 2l4 4-4 4"} />
        </svg>
        <span><slot /></span>
      </button>
      {#if info}
        <span class="-ml-4 flex text-gray-500">
          <InfoTooltip tooltip_text={info} position="top" />
        </span>
      {/if}
    </div>
  </th>
</tr>

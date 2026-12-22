<script lang="ts">
  import type { Placement } from "@floating-ui/dom"
  import FloatingMenu from "$lib/ui/floating_menu.svelte"
  import type { FloatingMenuItem } from "$lib/ui/floating_menu_types"

  /** What the menu picks. */
  export let label: string
  /** What is picked. */
  export let value: string
  export let items: FloatingMenuItem[]
  export let trigger_width: string = ""
  export let menu_width: string
  export let placement: Placement = "bottom-end"
  export let align_notes: boolean = false

  let trigger: HTMLButtonElement | null = null

  export function focus() {
    trigger?.focus()
  }

  // The item that was clicked goes away with the menu, and focus with it.
  $: menu_items = items.map((item) => ({
    ...item,
    onclick: () => {
      focus()
      item.onclick?.()
    },
  }))
</script>

<FloatingMenu
  items={menu_items}
  width={menu_width}
  {placement}
  {align_notes}
  scrollable={true}
>
  <button
    bind:this={trigger}
    slot="trigger"
    type="button"
    class="btn btn-sm {trigger_width} flex-nowrap justify-start"
  >
    <span class="font-normal leading-normal text-gray-500">{label}</span>
    <span class="min-w-0 flex-1 truncate text-left leading-normal">
      {value}
    </span>
    <svg
      class="h-3 w-3 flex-none"
      viewBox="0 0 12 12"
      fill="none"
      stroke="currentColor"
      stroke-width="1.5"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="M2 4l4 4 4-4" />
    </svg>
  </button>
</FloatingMenu>

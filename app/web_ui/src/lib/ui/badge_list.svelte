<script lang="ts">
  import { tick } from "svelte"
  import { badge_dialog_width } from "./badge_dialog_width"
  import Dialog from "./dialog.svelte"

  export let items: string | string[]
  export let links: (string | null)[] | undefined = undefined
  // When true and there is more than one item, only the first badge is shown
  // inline alongside a "+N more" badge that opens a modal with the full list.
  // Keeps long lists (e.g. tools/skills) from overflowing in tight spaces.
  export let collapse: boolean = false
  // Title shown on the "+N more" modal.
  export let modal_title: string = ""

  let dialog: Dialog | undefined
  // The dialog mounts on first open: a table can hold a thousand of these lists.
  let dialog_mounted = false

  async function show_all() {
    dialog_mounted = true
    await tick()
    dialog?.show()
  }

  $: all_items = Array.isArray(items) ? items : []
  $: should_collapse = collapse && all_items.length > 1
  $: visible_items = should_collapse ? all_items.slice(0, 1) : all_items
</script>

{#if Array.isArray(items)}
  <div class="flex flex-wrap gap-1 items-center">
    {#each visible_items as name, i}
      {@const link = links?.[i]}
      {#if link}
        <a
          href={link}
          class="badge badge-value max-w-60 hover:bg-gray-300"
          title={name}
          on:click|stopPropagation
        >
          <span class="truncate">{name}</span>
        </a>
      {:else}
        <span class="badge badge-value max-w-60" title={name}>
          <span class="truncate">{name}</span>
        </span>
      {/if}
    {/each}
    {#if should_collapse}
      <button
        class="badge badge-value whitespace-nowrap hover:bg-gray-300"
        on:click|stopPropagation={show_all}
      >
        +{all_items.length - 1} more
      </button>
    {/if}
  </div>

  {#if should_collapse && dialog_mounted}
    <div
      on:click|stopPropagation
      on:keydown|stopPropagation
      role="presentation"
    >
      <Dialog
        bind:this={dialog}
        title={modal_title}
        width={badge_dialog_width(all_items.length)}
        action_buttons={[{ label: "Close", isCancel: true }]}
      >
        <div class="flex flex-wrap gap-1">
          {#each all_items as name, i}
            {@const link = links?.[i]}
            {#if link}
              <a
                href={link}
                class="badge badge-value badge-wrap hover:bg-gray-300"
                on:click|stopPropagation
              >
                {name}
              </a>
            {:else}
              <span class="badge badge-value badge-wrap">{name}</span>
            {/if}
          {/each}
        </div>
      </Dialog>
    </div>
  {/if}
{:else}
  {items}
{/if}

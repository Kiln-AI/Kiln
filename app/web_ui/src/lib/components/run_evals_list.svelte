<script context="module" lang="ts">
  export type RunEvalsRow = {
    id: string
    name: string
    /** Shown at the right, or under the name if it's too long for that. */
    reason: string | null
    greyed?: boolean
  }
</script>

<script lang="ts">
  import CloseIcon from "$lib/ui/icons/close_icon.svelte"

  export let label: string
  export let rows: RunEvalsRow[]
  /** Gives each row a remove button, and scrolls a list of more than 9 rows. */
  export let on_remove: ((id: string) => void) | null = null
  export let empty_message: string = ""
</script>

<div class="overflow-hidden rounded-lg border text-sm">
  {#if rows.length === 0}
    <div class="px-4 py-6 text-gray-500">{empty_message}</div>
  {:else}
    <!-- 9 rows of 2.25rem. Snapping keeps a whole row at the bottom edge. -->
    <ul
      aria-label={label}
      class={on_remove
        ? "visible-scrollbar max-h-[20.25rem] snap-y snap-mandatory overflow-y-auto"
        : ""}
    >
      {#each rows as row (row.id)}
        <li
          class="flex min-h-9 snap-start flex-wrap items-center gap-x-3 border-b pl-4 last:border-b-0 {on_remove
            ? 'group py-1 pr-2 hover:bg-base-200'
            : 'py-2 pr-4'}"
        >
          <span
            class="min-w-0 flex-grow basis-1/2 truncate {row.greyed
              ? 'text-gray-500'
              : ''}"
            title={row.name}>{row.name}</span
          >
          {#if row.reason}
            <span class="min-w-0 break-words text-xs text-gray-500"
              >{row.reason}</span
            >
          {/if}
          {#if on_remove}
            <button
              type="button"
              class="btn btn-circle btn-ghost btn-xs text-gray-500 group-hover:bg-base-300 group-hover:text-base-content"
              aria-label={`Remove ${row.name}`}
              on:click={() => on_remove?.(row.id)}
            >
              <span class="h-4 w-4"><CloseIcon /></span>
            </button>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  /* No half row hints that there are more, so the scrollbar has to show, also
     on systems that hide it. Chrome only shows it if scrollbar-color isn't set. */
  .visible-scrollbar::-webkit-scrollbar {
    width: 10px;
  }
  .visible-scrollbar::-webkit-scrollbar-thumb {
    background-color: rgba(115, 115, 115, 0.5);
    background-clip: content-box;
    border: 2px solid transparent;
    border-radius: 20px;
  }
  @supports not selector(::-webkit-scrollbar) {
    .visible-scrollbar {
      scrollbar-width: thin;
      scrollbar-color: rgba(115, 115, 115, 0.5) transparent;
    }
  }
</style>

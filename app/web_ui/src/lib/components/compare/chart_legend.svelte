<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import type { ChartSeries } from "$lib/utils/compare/chart_series"

  export let series: ChartSeries[]
  export let hidden_ids: string[]

  const dispatch = createEventDispatcher<{
    toggle: { run_config_id: string }
    /** The run config under the pointer, or else the one in focus, if any. */
    highlight: { run_config_id: string | null }
  }>()

  let hovered_id: string | null = null
  let focused_id: string | null = null
  // An item that's removed gets no `mouseleave` or `blur`.
  $: if (!has_item(series, hovered_id)) hovered_id = null
  $: if (!has_item(series, focused_id)) focused_id = null
  $: dispatch("highlight", { run_config_id: hovered_id ?? focused_id })

  function has_item(series: ChartSeries[], id: string | null) {
    return series.some(({ run_config_id }) => run_config_id === id)
  }

  // A click focuses a button too, which would keep it highlighted after the
  // pointer has left.
  function on_focus(event: FocusEvent, run_config_id: string) {
    const button = event.currentTarget as HTMLElement
    if (button.matches(":focus-visible")) focused_id = run_config_id
  }
</script>

<!-- One column beside the chart, and two under it when there's room. -->
<ul
  class="grid grid-cols-[repeat(auto-fill,minmax(max(14rem,40%),1fr))] gap-x-8 gap-y-4"
>
  {#each series as { run_config_id, name, details, color, dashed } (run_config_id)}
    {@const is_hidden = hidden_ids.includes(run_config_id)}
    <li>
      <button
        type="button"
        class="-mx-2 -my-1 flex w-[calc(100%+1rem)] items-start gap-2 rounded px-2 py-1 text-left"
        aria-pressed={!is_hidden}
        title={is_hidden ? "Show on chart" : "Hide from chart"}
        on:click={() => dispatch("toggle", { run_config_id })}
        on:mouseenter={() => (hovered_id = run_config_id)}
        on:mouseleave={() => (hovered_id = null)}
        on:focus={(event) => on_focus(event, run_config_id)}
        on:blur={() => (focused_id = null)}
      >
        <svg
          viewBox="0 0 24 12"
          class="mt-1 h-3 w-6 flex-none {is_hidden ? 'fill-gray-300' : ''}"
          style={is_hidden ? "" : `fill: ${color}`}
          aria-hidden="true"
        >
          {#if dashed}
            <rect width="10" height="12" rx="3" />
            <rect x="14" width="10" height="12" rx="3" />
          {:else}
            <rect width="24" height="12" rx="3" />
          {/if}
        </svg>
        <span class="min-w-0 flex-1 break-words text-xs text-gray-500">
          <span class="block text-sm {is_hidden ? '' : 'text-base-content'}">
            {name}
          </span>
          {#each details as detail}
            <span class="block">{detail}</span>
          {/each}
        </span>
      </button>
    </li>
  {/each}
</ul>

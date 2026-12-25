<script lang="ts">
  export let tags: string[]
  export let on_show_all: (tags: string[]) => void

  $: sorted_tags = [...tags].sort()

  // The row behind the badge opens the eval.
  function show_all(event: Event) {
    event.stopPropagation()
    on_show_all(sorted_tags)
  }
</script>

{#if sorted_tags.length > 0}
  <div
    class="badge bg-gray-200 text-gray-500 py-3 px-3 max-w-full cursor-pointer hover:bg-gray-300"
    on:click={show_all}
    role="button"
    tabindex="0"
    on:keydown={(e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault()
        show_all(e)
      }
    }}
  >
    <span class="truncate">{sorted_tags[0]}</span>
    {#if sorted_tags.length > 1}
      <span class="ml-1 font-medium text-nowrap">
        +{sorted_tags.length - 1} more
      </span>
    {/if}
  </div>
{:else}
  <span class="text-gray-500">None</span>
{/if}

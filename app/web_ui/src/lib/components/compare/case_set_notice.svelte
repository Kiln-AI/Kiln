<script lang="ts">
  import Warning from "$lib/ui/warning.svelte"

  export let title: string
  export let description: string | null = null
  /** Whether the description says why the set couldn't be run. */
  export let is_error: boolean = false
  /** What went wrong with the set's run. */
  export let problems: string[] = []
</script>

<!-- Where a set's cases go when there are none to list. -->
<div
  class="flex min-h-64 flex-col items-center justify-center rounded-lg border px-6 py-12 text-center"
>
  <div class="font-medium">{title}</div>
  {#if description}
    <!-- A model provider's error can be very long. -->
    <div
      class="mt-1 line-clamp-3 max-w-full break-words text-sm {is_error
        ? 'text-error'
        : 'text-gray-500'}"
      title={is_error ? description : undefined}
    >
      {description}
    </div>
  {/if}
  {#if problems.length > 0}
    <div
      class="mt-4 flex max-w-md flex-col gap-2 text-left [overflow-wrap:anywhere]"
    >
      {#each problems as problem}
        <Warning warning_message={problem} />
      {/each}
    </div>
  {/if}
  <div class="mt-6 flex flex-col items-center gap-2 empty:hidden">
    <slot />
  </div>
</div>

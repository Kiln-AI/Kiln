<script lang="ts">
  export let open: boolean
  /** Columns of the table, which the head spans. */
  export let columns: number
  export let subtitle: string | null = null
</script>

<!-- A table row rather than a Collapse, so the rows it opens stay in the
     table's columns. -->
<tr>
  <th scope="rowgroup" colspan={columns} class="border-b bg-gray-50 p-0">
    <button
      type="button"
      aria-expanded={open}
      class="sticky left-0 flex w-fit max-w-[var(--visible-width)] items-start gap-2 px-6 py-3 text-left text-sm font-medium"
      on:click={() => (open = !open)}
    >
      <svg
        class="mt-1 h-3 w-3 flex-none text-gray-500"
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
      <span class="min-w-0">
        <span class="uppercase tracking-wide"><slot /></span>
        {#if subtitle}
          <span
            class="block truncate text-xs font-normal text-gray-500"
            title={subtitle}
          >
            {subtitle}
          </span>
        {/if}
      </span>
    </button>
  </th>
</tr>

<script lang="ts">
  export let on_clear: () => void
</script>

<div class="flex flex-col items-center gap-4 py-16">
  <div class="text-sm text-gray-500">Nothing matches this filter.</div>
  <button type="button" class="btn btn-mid" on:click={on_clear}>
    Clear Filter
  </button>
</div>

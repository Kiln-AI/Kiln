<script lang="ts">
  /** What couldn't be loaded, as a sentence. */
  export let title: string
  /** Why. */
  export let detail: string
  export let on_retry: () => void
  export let retry_button: HTMLButtonElement | null = null
</script>

<div class="text-center text-sm">
  <div class="text-error">{title}</div>
  <div class="mt-1 break-words text-gray-500">{detail}</div>
</div>
<button
  bind:this={retry_button}
  type="button"
  class="btn btn-sm"
  on:click={on_retry}
>
  Retry
</button>

<script lang="ts">
  // Stub for $lib/ui/dialog.svelte: jsdom does not implement <dialog>.showModal(),
  // so the stub tracks open state itself. The real dialog's slot is inside a
  // <dialog> the user cannot see until show(), so the stub only renders its
  // content once opened — a test that forgets to open it sees nothing.
  import { createEventDispatcher } from "svelte"

  export let title: string = ""
  export let action_buttons: Array<{
    label: string
    action: () => boolean
  }> = []
  export let width: string = "normal"
  // Referenced so svelte-check does not flag it unused; the page passes it.
  void width

  const dispatch = createEventDispatcher()
  let is_open = false
  export function show() {
    is_open = true
  }
  export function close() {
    if (!is_open) return
    is_open = false
    dispatch("close")
  }
</script>

<div data-testid="dialog-stub" data-title={title} data-open={is_open}>
  {#if is_open}
    <button type="button" data-testid="dialog-stub-close" on:click={close}
      >Close</button
    >
    <slot />
    {#each action_buttons as { label, action }}
      <button type="button" on:click={() => action() && close()}>{label}</button
      >
    {/each}
  {/if}
</div>

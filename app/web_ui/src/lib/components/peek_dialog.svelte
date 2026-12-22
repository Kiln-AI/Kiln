<script lang="ts">
  import Dialog from "$lib/ui/dialog.svelte"

  export let on_accept: () => void
  /** Any way out but Look Anyways: Cancel, ✕, Escape or a click outside. */
  export let on_cancel: () => void = () => {}
  /** For a page that can show the train set instead. */
  export let suggest_train: boolean = false

  let dialog: Dialog | null = null
  let is_accepted = false

  export function show() {
    is_accepted = false
    dialog?.show()
  }

  function accept(): boolean {
    is_accepted = true
    on_accept()
    return true
  }
</script>

<Dialog
  bind:this={dialog}
  title="Are you sure you want to view the test set?"
  on:close={() => {
    if (!is_accepted) on_cancel()
  }}
  action_buttons={[
    { label: "Cancel", isPrimary: true, action: () => true },
    { label: "Look Anyways", isError: true, action: accept },
  ]}
>
  <div class="flex flex-col gap-4 font-light">
    <div>
      It's best practice to withhold the test set (never look at it). Looking at
      it can taint future iteration.
    </div>
    {#if suggest_train}
      <div>We suggest viewing the train set instead.</div>
    {/if}
  </div>
</Dialog>

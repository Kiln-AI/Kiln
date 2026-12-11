<script lang="ts">
  import Dialog from "$lib/ui/dialog.svelte"
  import {
    alert_dialog,
    type AlertMessage,
  } from "$lib/stores/alert_dialog_store"

  const current = alert_dialog.current
  let dialog: Dialog | null = null
  let shown_id: number | null = null
  // Kept after dismiss so the text doesn't blank out while the dialog fades.
  let shown: AlertMessage = { title: "", message: "" }

  $: if (dialog && $current && $current.id !== shown_id) {
    shown_id = $current.id
    shown = { title: $current.title, message: $current.message }
    dialog.show()
  }
</script>

<Dialog
  bind:this={dialog}
  title={shown.title}
  action_buttons={[{ label: "OK", isPrimary: true, action: () => true }]}
  on:close={() => alert_dialog.dismiss()}
>
  <p class="whitespace-pre-line">{shown.message}</p>
</Dialog>

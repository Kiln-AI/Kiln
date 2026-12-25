<script lang="ts">
  // Test-only harness: Svelte slots cannot be passed through testing-library's props.
  import Dialog from "./dialog.svelte"
</script>

<Dialog title="Edit" action_buttons={[{ label: "Cancel", isCancel: true }]}>
  <svelte:fragment slot="actions_left">
    <button data-testid="clear">Clear</button>
  </svelte:fragment>
</Dialog>

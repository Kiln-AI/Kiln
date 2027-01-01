<script lang="ts">
  import FormContainer from "$lib/utils/form_container.svelte"
  import FormElement from "$lib/utils/form_element.svelte"

  export let focus_on_mount = false
  export let value = ""
  export let with_closed_dialog = false
  export let submit_disabled = false
</script>

<!-- A FormContainer takes its fields as a slot, which testing-library can't pass. -->
<FormContainer {focus_on_mount} {submit_disabled} on:submit>
  {#if with_closed_dialog}
    <dialog><input aria-label="In a closed dialog" /></dialog>
  {/if}
  <FormElement id="name" label="Name" inputType="input" {value} />
</FormContainer>

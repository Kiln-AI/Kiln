<script lang="ts">
  import FormContainer from "$lib/utils/form_container.svelte"
  import FormElement from "$lib/utils/form_element.svelte"
</script>

<!-- A FormContainer takes its fields as a slot, which testing-library can't pass. -->
<FormContainer focus_on_mount={false}>
  <FormElement id="name" label="Name" inputType="input" value="" />
</FormContainer>

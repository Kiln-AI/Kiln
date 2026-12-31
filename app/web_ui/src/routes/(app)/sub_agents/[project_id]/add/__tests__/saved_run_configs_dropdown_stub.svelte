<script lang="ts">
  export let selected_run_config_id: string | null = null
  export let description: string = ""
  export let empty_label: string = "Select an option"
</script>

<!-- Stands in for SavedRunConfigurationsDropdown, which loads the task's run
     configs, models and prompts over the network. -->
<div>{description}</div>
<button
  type="button"
  aria-label="Run Config"
  on:click={() => (selected_run_config_id = "rc_1")}
>
  {selected_run_config_id ?? empty_label}
</button>

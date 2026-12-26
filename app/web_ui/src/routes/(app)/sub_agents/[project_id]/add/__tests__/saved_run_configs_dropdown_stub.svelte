<script lang="ts">
  export let selected_run_config_id: string | null = null
  export let description: string = ""
</script>

<!-- Stands in for SavedRunConfigurationsDropdown, which loads the task's run
     configs, models and prompts over the network. -->
<div>{description}</div>
<button
  type="button"
  aria-label="Run Configuration"
  on:click={() => (selected_run_config_id = "rc_1")}
>
  {selected_run_config_id ?? "Select an option"}
</button>

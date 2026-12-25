<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import type { TaskRunConfig } from "$lib/types"

  export let new_run_config_created: (run_config: TaskRunConfig) => void
  // The rest of the real component's props go unused.
  $: void $$restProps

  const dispatch = createEventDispatcher<{ close: void }>()
  let shown = false

  export function show() {
    shown = true
  }

  function create() {
    new_run_config_created({ id: "rc_3" } as TaskRunConfig)
    close()
  }

  function close() {
    shown = false
    dispatch("close")
  }
</script>

<!-- Stands in for CreateNewRunConfigDialog, whose run config picker loads
     models and prompts over the network when it mounts. Creates rc_3. -->
{#if shown}
  <button on:click={create}>Create rc_3</button>
  <button on:click={close}>Close without creating</button>
{/if}

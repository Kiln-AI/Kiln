<script lang="ts">
  export let on_run_complete: () => void
  // The rest of the real component's props go unused.
  $: void $$restProps

  export function open() {
    on_run_complete()
  }
</script>

<!-- Stands in for RunEval, whose runs stream from the server. A run finishes as
     soon as it's opened. -->

<script context="module" lang="ts">
  export type EvalRunState =
    | "not_started"
    | "running"
    | "complete"
    | "complete_with_errors"
</script>

<script lang="ts">
  export let eval_state: EvalRunState = "not_started"
  /** What the button says before the run starts. */
  export let label: string
  export let btn_size: "normal" | "mid" | "small" | "xs" = "mid"
  export let btn_primary: boolean = true
  /** The grey default button instead of the outline one, when not primary. */
  export let btn_grey: boolean = false
  export let btn_class: string = ""

  const size_class = {
    normal: "",
    mid: "btn-mid",
    small: "btn-sm rounded-full",
    xs: "btn-xs rounded-full",
  }

  $: color_class = btn_primary ? "btn-primary" : btn_grey ? "" : "btn-outline"
</script>

{#if eval_state === "not_started"}
  <button
    class="btn {size_class[
      btn_size
    ]} {color_class} whitespace-nowrap {btn_class}"
    on:click>{label}</button
  >
{:else}
  <button
    class="btn {size_class[btn_size]} whitespace-nowrap {btn_class}"
    on:click
  >
    {#if eval_state === "running"}
      <div class="loading loading-spinner loading-xs"></div>
      Running...
    {:else if eval_state === "complete"}
      Eval Complete
    {:else if eval_state === "complete_with_errors"}
      Eval Errors
    {:else}
      Eval Status
    {/if}
  </button>
{/if}

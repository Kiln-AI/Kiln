<script lang="ts">
  import FormElement from "$lib/utils/form_element.svelte"

  export let axis: "X Axis" | "Y Axis"
  /** The setting, which stays when the axis can't have a log scale. */
  export let is_on: boolean
  export let allowed: boolean

  $: id = `${axis === "X Axis" ? "x" : "y"}_log_scale`
  $: aria_label = `Log scale, ${axis}`
</script>

<div class="mt-2">
  {#if allowed}
    <FormElement
      inputType="checkbox"
      label="Log scale"
      {id}
      {aria_label}
      bind:value={is_on}
    />
  {:else}
    <FormElement
      inputType="checkbox"
      label="Log scale"
      description="Off because a log scale can't show 0."
      {id}
      {aria_label}
      value={false}
      disabled
    />
  {/if}
</div>

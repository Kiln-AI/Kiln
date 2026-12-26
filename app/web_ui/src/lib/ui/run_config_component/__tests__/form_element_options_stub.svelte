<script lang="ts">
  import type { OptionGroup } from "$lib/ui/fancy_select_types"

  export let fancy_select_options: OptionGroup[] = []
  export let value: string[] = []
  export let unlisted_value_label: ((value: unknown) => string | null) | null =
    null
</script>

<!-- FancySelect renders its empty state when the OPTION GROUP list is empty, so the
     group count is exposed separately from the flattened option values: a picker can
     hold groups that contribute no options (the "Create New" kiln-task affordance). -->
<div
  data-testid="form-element-options"
  data-option-group-count={fancy_select_options.length}
  data-option-values={JSON.stringify(
    fancy_select_options.flatMap((group) =>
      group.options.map((option) => option.value),
    ),
  )}
  data-value={JSON.stringify(value)}
  data-unlisted-labels={JSON.stringify(
    value.map((v) => unlisted_value_label?.(v) ?? null),
  )}
>
  {#each fancy_select_options as { label, action_label, action_handler }}
    {#if action_handler}
      <button aria-label={`${label}: ${action_label}`} on:click={action_handler}
      ></button>
    {/if}
  {/each}
</div>

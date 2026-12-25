<script lang="ts" context="module">
  import type { Eval } from "$lib/types"
  import type { UiProperty } from "$lib/ui/property_list"
  import { target_type_for } from "$lib/utils/compare/target"

  /**
   * The row for the targets of an eval's scores. Its value is this component,
   * in the list's custom_value slot. Empty when no score can have a target.
   */
  export function score_target_properties(
    evaluator: Eval | null,
  ): UiProperty[] {
    const n_scores = (evaluator?.output_scores ?? []).filter(
      target_type_for,
    ).length
    if (n_scores === 0) return []
    return [
      {
        name: n_scores === 1 ? "Target" : "Targets",
        value: "",
        use_custom_slot: true,
      },
    ]
  }

  export function is_score_target_property(property: UiProperty): boolean {
    return property.name === "Target" || property.name === "Targets"
  }
</script>

<script lang="ts">
  import { score_display_name } from "$lib/utils/formatters"
  import {
    known_target,
    target_label,
    target_state,
  } from "$lib/utils/compare/target"

  export let evaluator: Eval
  export let on_edit: () => void

  $: scores = evaluator.output_scores.filter(target_type_for)

  function target_text(score: Eval["output_scores"][number]): string {
    const target = known_target(score)
    if (target) return target_label(target)
    return target_state(score) === "none" ? "None" : "Can't be read"
  }
</script>

<div
  class="flex {scores.length === 1
    ? 'flex-row flex-wrap gap-x-2'
    : 'flex-col items-start gap-1'}"
>
  {#each scores as score}
    <div>
      {#if scores.length > 1}{score_display_name(score)}:{/if}
      {target_text(score)}
    </div>
  {/each}
  <button
    type="button"
    class="link"
    aria-label={scores.length === 1 ? "Edit target" : "Edit targets"}
    on:click={on_edit}>Edit</button
  >
</div>

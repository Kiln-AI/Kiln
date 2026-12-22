<script lang="ts">
  import type { ComparisonFeature } from "$lib/utils/compare/eval_scores"

  export let comparisonFeatures: ComparisonFeature[]
  /** Only the radar chart is given the run configs that are selected. */
  export let selectedRunConfigIds: string[] | null = null
  // The rest of the real components' props go unused.
  $: void $$restProps
</script>

<!-- Stands in for the radar and scatter charts, which draw on a canvas. -->
<div
  data-testid={selectedRunConfigIds ? "radar-stub" : "scatter-stub"}
  data-run-configs={selectedRunConfigIds?.join(",") ?? ""}
  data-evals={comparisonFeatures.map((feature) => feature.eval_id).join(",")}
></div>

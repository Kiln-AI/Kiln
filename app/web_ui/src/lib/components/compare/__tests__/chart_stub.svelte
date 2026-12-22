<script lang="ts">
  import type { ComparisonFeature } from "$lib/utils/compare/eval_scores"

  export let comparisonFeatures: ComparisonFeature[]
  // The rest of the real component's props go unused.
  $: void $$restProps
</script>

<!-- Stands in for the scatter chart, which draws on a canvas. -->
<div
  data-testid="scatter-stub"
  data-evals={comparisonFeatures.map((feature) => feature.eval_id).join(",")}
></div>

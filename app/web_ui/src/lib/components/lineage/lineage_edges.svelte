<svelte:options namespace="svg" />

<script lang="ts">
  import type { EdgePaths } from "$lib/utils/lineage/lineage_layout"

  export let paths: { resting: EdgePaths; highlighted: EdgePaths }
</script>

<path
  d={paths.resting.primary}
  class="stroke-base-300"
  stroke-width="1"
  fill="none"
  vector-effect="non-scaling-stroke"
/>
<path
  d={paths.resting.extra}
  class="stroke-base-300/60"
  stroke-width="0.75"
  fill="none"
  vector-effect="non-scaling-stroke"
/>
<path
  d={paths.highlighted.primary + paths.highlighted.extra}
  class="stroke-secondary"
  stroke-width="1.5"
  fill="none"
  vector-effect="non-scaling-stroke"
  data-testid="lineage-highlighted-edges"
/>

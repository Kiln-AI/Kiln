<script lang="ts">
  import type { ChartSeries } from "$lib/utils/compare/chart_series"
  import type { RadarAxis } from "$lib/utils/compare/radar_axes"

  export let axes: RadarAxis[]
  export let series: ChartSeries[]
  export let hidden_ids: string[]
  export let highlighted_id: string | null
</script>

<!-- Stands in for the radar chart, which draws on a canvas. -->
<div
  data-testid="radar-stub"
  data-axes={axes.map(({ name }) => name).join(",")}
  data-series={series.map(({ run_config_id }) => run_config_id).join(",")}
  data-hidden={hidden_ids.join(",")}
  data-highlighted={highlighted_id ?? ""}
></div>

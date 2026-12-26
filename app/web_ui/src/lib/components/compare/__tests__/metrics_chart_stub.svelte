<script lang="ts">
  import type { ChartSeries } from "$lib/utils/compare/chart_series"
  import type { MetricsChart } from "$lib/utils/compare/pareto_front"

  export let chart: MetricsChart
  export let series: ChartSeries[]
</script>

<!-- Stands in for the Compare Overview chart, which draws on a canvas. -->
<div
  data-testid="metrics-stub"
  data-x={chart.x.title}
  data-y={chart.y.title}
  data-log={[chart.x_log && "x", chart.y_log && "y"].filter(Boolean).join(",")}
  data-points={chart.points
    .flatMap(({ run_config_ids }) => run_config_ids)
    .join(",")}
  data-series={series.map(({ run_config_id }) => run_config_id).join(",")}
></div>
